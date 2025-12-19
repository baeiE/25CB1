#!/usr/bin/env python
# coding: utf-8
"""
实时得分计算引擎（增强版 - 集成流式区间因子）

交易时间内自动计算所有标的的综合得分，
集成 Module 2.5 流式计算的区间因子数据
"""
import time
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

logger = logging.getLogger(__name__)

# Module 2.5 流式计算的因子列表
STREAMING_FACTORS = [
    'InstantReturn', 'BigOrderInflow', 'PulseIntensity', 
    'VWAP', 'BigOrderRatio', 'VolumeImpulse'
]

# 区间趋势因子（Module 3 批量计算或 Module 2.5 流式）
TREND_FACTORS = [
    'Trend_40s', 'Trend_90s', 'Trend_1m', 'Trend_5m', 'Trend_15m',
    'Trend_30m', 'Trend_1h', 'HierarchicalTrend',
    'Pullback_1m', 'Pullback_5m', 'Pullback_15m',
    'Pullback_40s', 'Pullback_90s', 'Pullback_30m', 'Pullback_1h'
]


class ScoreEngine:
    """
    实时得分计算引擎（增强版）
    
    功能：
    - 后台线程运行
    - 检测交易时间
    - 集成 Module 2.5 流式区间因子
    - 定期计算所有活跃标的的综合得分
    - 更新数据库
    - 发送高分信号通知
    """
    
    def __init__(
        self,
        predictor,
        db_manager,
        config: Dict[str, Any],
        signal_emitter=None
    ):
        """
        初始化得分引擎
        
        Args:
            predictor: 模型预测器
            db_manager: 数据库管理器
            config: 配置字典（scoring section）
            signal_emitter: 信号推送器（可选）
        """
        self.predictor = predictor
        self.db_manager = db_manager
        self.config = config
        self.signal_emitter = signal_emitter
        
        # 运行状态
        self.is_running = False
        self._stop_event = threading.Event()
        
        # 统计信息
        self.stats = {
            'total_calculations': 0,
            'successful_calculations': 0,
            'failed_calculations': 0,
            'last_calculation_time': None,
            'high_score_signals': 0,
            'streaming_factors_used': 0,  # 新增：使用流式因子的次数
            'trend_factors_used': 0        # 新增：使用趋势因子的次数
        }
        
        # 配置参数
        self.interval_seconds = config.get('interval_seconds', 30)
        self.min_score_threshold = config.get('min_score_threshold', 60)
        
        # 流式因子配置
        self.use_streaming_factors = config.get('use_streaming_factors', True)
        self.streaming_factor_max_age = config.get('streaming_factor_max_age', 30)  # 最大30秒
        
        # 初始化得分计算器
        from backend.score_calculator import ScoreCalculator
        self.score_calculator = ScoreCalculator(config)
        
        logger.info(f"得分引擎初始化完成，计算间隔: {self.interval_seconds}秒, 流式因子: {self.use_streaming_factors}")
    
    def start(self):
        """启动得分引擎"""
        logger.info("启动得分引擎...")
        self.is_running = True
        self._stop_event.clear()
        
        try:
            while not self._stop_event.is_set():
                # 检查是否在交易时间
                if self._is_trading_time():
                    logger.info("交易时间内，开始计算得分...")
                    self._calculate_all_scores()
                else:
                    logger.debug("非交易时间，跳过计算")
                
                # 等待下一个周期
                self._stop_event.wait(self.interval_seconds)
        
        except Exception as e:
            logger.error(f"得分引擎异常: {e}")
            import traceback
            traceback.print_exc()
        
        finally:
            self.is_running = False
            logger.info("得分引擎已停止")
    
    def stop(self):
        """停止得分引擎"""
        logger.info("停止得分引擎...")
        self._stop_event.set()
        self.is_running = False
    
    def _is_trading_time(self) -> bool:
        """检查是否在交易时间"""
        from backend.trading_time_filter import TradingTimeFilter
        return TradingTimeFilter.is_trading_time(datetime.now())
    
    def _calculate_all_scores(self):
        """计算所有活跃标的的得分"""
        try:
            start_time = time.time()
            
            # 获取活跃标的列表（最近有数据的）
            symbols = self._get_active_symbols()
            
            if not symbols:
                logger.warning("没有活跃标的")
                return
            
            logger.info(f"开始计算 {len(symbols)} 个标的的得分")
            
            # 并行处理
            with ThreadPoolExecutor(max_workers=10) as executor:
                futures = {
                    executor.submit(self._calculate_symbol_score, symbol): symbol
                    for symbol in symbols
                }
                
                for future in as_completed(futures):
                    symbol = futures[future]
                    try:
                        result = future.result()
                        if result is True:
                            self.stats['successful_calculations'] += 1
                        elif result is False:
                            self.stats['failed_calculations'] += 1
                    except Exception as e:
                        logger.error(f"计算标的 {symbol} 得分失败: {e}")
                        self.stats['failed_calculations'] += 1
            
            elapsed = time.time() - start_time
            self.stats['total_calculations'] += 1
            self.stats['last_calculation_time'] = datetime.now().isoformat()
            
            logger.info(f"得分计算完成，耗时: {elapsed:.2f}秒")
        
        except Exception as e:
            logger.error(f"批量计算得分失败: {e}")
            import traceback
            traceback.print_exc()
    
    def _get_active_symbols(self) -> List[str]:
        """获取活跃标的列表"""
        try:
            # 获取最近有因子数据的标的（最近5分钟）
            symbols = self.db_manager.get_available_symbols(days=1)
            
            # 限制数量（避免过载）
            max_symbols = self.config.get('max_symbols', 50)
            return symbols[:max_symbols]
        
        except Exception as e:
            logger.error(f"获取活跃标的失败: {e}")
            return []
    
    def _get_streaming_factors(self, symbol: str, max_age_seconds: int = 30) -> Dict[str, float]:
        """
        获取 Module 2.5 流式计算的区间因子
        
        Args:
            symbol: 标的代码
            max_age_seconds: 因子最大有效期（秒）
            
        Returns:
            Dict[str, float]: 因子名称 -> 因子值
        """
        factors = {}
        
        if not self.use_streaming_factors:
            return factors
        
        try:
            conn = self.db_manager.get_connection()
            if not conn:
                return factors
            
            # 查询最近的流式因子
            cursor = conn.cursor()
            
            # 获取流式因子 + 趋势因子
            all_factor_names = STREAMING_FACTORS + TREND_FACTORS
            
            cursor.execute("""
                SELECT DISTINCT ON (factor_name) 
                    factor_name, factor_value, timestamp
                FROM factor_values
                WHERE symbol = %s 
                  AND timestamp > NOW() - INTERVAL '%s seconds'
                  AND factor_name = ANY(%s)
                ORDER BY factor_name, timestamp DESC
            """, (symbol, max_age_seconds, all_factor_names))
            
            rows = cursor.fetchall()
            cursor.close()
            conn.commit()  # 防止事务挂起
            
            for row in rows:
                factor_name, factor_value, timestamp = row
                if factor_value is not None:
                    factors[factor_name] = float(factor_value)
            
            if factors:
                # 统计流式因子和趋势因子
                streaming_count = sum(1 for f in factors if f in STREAMING_FACTORS)
                trend_count = sum(1 for f in factors if f in TREND_FACTORS)
                
                if streaming_count > 0:
                    self.stats['streaming_factors_used'] += 1
                if trend_count > 0:
                    self.stats['trend_factors_used'] += 1
                
                logger.debug(f"[{symbol}] 获取到 {len(factors)} 个流式/趋势因子 "
                           f"(streaming={streaming_count}, trend={trend_count})")
            
            return factors
            
        except Exception as e:
            logger.error(f"获取流式因子失败 ({symbol}): {e}")
            try:
                conn = self.db_manager.get_connection()
                if conn:
                    conn.rollback()
            except:
                pass
            return factors
    
    def _calculate_symbol_score(self, symbol: str) -> bool:
        """
        计算单个标的的得分（增强版：集成流式区间因子）
        
        Args:
            symbol: 标的代码
        
        Returns:
            bool: 是否成功
        """
        try:
            # 获取最新的因子数据
            from backend.data.feature_builder import FeatureBuilder
            
            # 加载模型配置
            import yaml
            from pathlib import Path
            config_path = Path(__file__).parent.parent.parent / 'configs' / 'module8_config.yaml'
            with open(config_path, 'r', encoding='utf-8') as f:
                model_config = yaml.safe_load(f)
            
            # 构建特征
            feature_builder = FeatureBuilder(
                db_manager=self.db_manager,
                factor_names=model_config['factors']['core_factors'],
                seq_length=model_config['model']['seq_length']
            )
            
            # 加载scaler（如果有）
            scaler_path = Path(__file__).parent.parent.parent / 'models' / 'scaler.pkl'
            if scaler_path.exists():
                feature_builder.load_scaler(str(scaler_path))
            
            # 获取最近的特征数据
            end_time = datetime.now()
            start_time = end_time - timedelta(minutes=5)
            
            features, timestamps = feature_builder.build_features(
                symbol=symbol,
                start_time=start_time,
                end_time=end_time
            )
            
            if features is None or len(features) == 0:
                logger.debug(f"标的 {symbol} 没有足够的特征数据")
                return None
            
            # 使用最新的特征进行预测
            latest_features = features[-1]  # [seq_length, num_factors]
            
            # 模型预测
            prediction = self.predictor.predict_with_confidence(latest_features)
            
            # ========== 增强：获取核心因子 + 流式区间因子 ==========
            
            # 1. 获取核心因子（Module 3 批量计算）
            factor_data = self.db_manager.get_factor_data(
                symbol=symbol,
                start_time=end_time - timedelta(seconds=60),
                end_time=end_time,
                factor_names=model_config['factors']['core_factors']
            )
            
            # 转换为字典（最新的因子值）
            factors = {}
            if not factor_data.empty:
                latest_timestamp = factor_data['timestamp'].max()
                latest_factors = factor_data[factor_data['timestamp'] == latest_timestamp]
                for _, row in latest_factors.iterrows():
                    factors[row['factor_name']] = row['factor_value']
            
            # 2. 获取流式区间因子（Module 2.5 实时计算）
            streaming_factors = self._get_streaming_factors(
                symbol=symbol,
                max_age_seconds=self.streaming_factor_max_age
            )
            
            # 3. 合并因子（流式因子优先，更新鲜）
            for factor_name, factor_value in streaming_factors.items():
                factors[factor_name] = factor_value
            
            if not factors:
                logger.debug(f"标的 {symbol} 没有任何因子数据")
                return None
            
            # 计算综合得分
            prob_surge = prediction['probabilities'][1]
            signal_type = 'BUY' if prediction['class'] == 1 else 'SELL' if prediction['class'] == 2 else 'HOLD'
            
            # 增强：即使是 HOLD 信号，如果流式因子显示强势，也计算得分
            if signal_type == 'HOLD':
                # 检查流式因子是否显示强势
                instant_return = factors.get('InstantReturn', 0)
                big_order_inflow = factors.get('BigOrderInflow', 0)
                trend_5m = factors.get('Trend_5m', 0)
                
                # 如果有明显的流式因子信号，继续计算
                if instant_return > 1.5 or big_order_inflow > 1.5 or trend_5m > 1.0:
                    signal_type = 'BUY'  # 流式因子强制升级为买入信号
                    logger.info(f"[{symbol}] 流式因子强势，HOLD 升级为 BUY "
                              f"(InstantReturn={instant_return:.2f}, BigOrderInflow={big_order_inflow:.2f}, Trend_5m={trend_5m:.2f})")
                else:
                    logger.debug(f"标的 {symbol} 为 HOLD 信号，跳过综合得分计算")
                    return None
            
            score_result = self.score_calculator.calculate_composite_score(
                prob_surge=prob_surge,
                factors=factors,
                signal_type=signal_type
            )
            
            # 获取当前价格
            price_data = self.db_manager.get_market_data(
                symbol=symbol,
                start_time=end_time - timedelta(minutes=1),
                end_time=end_time
            )
            
            current_price = None
            if not price_data.empty:
                current_price = price_data['latest_price'].iloc[-1]
            
            # 保存到数据库
            pred_data = {
                'symbol': symbol,
                'timestamp': end_time,
                'probabilities': prediction['probabilities'],
                'predicted_label': prediction['class'],
                'current_price': current_price,
                'signal_type': signal_type,
                'signal_strength': prob_surge if signal_type == 'BUY' else prediction['probabilities'][2],
                'top_factors': factors,  # 包含流式因子
                'composite_score': score_result['composite_score'],
                'score_breakdown': score_result['breakdown']
            }
            
            if not self.db_manager.save_predictions([pred_data]):
                logger.error(f"保存标的 {symbol} 预测结果失败")
                return False
            
            # 如果得分很高，发送通知
            if score_result['composite_score'] >= 80 and self.signal_emitter:
                self.signal_emitter.emit_signal({
                    'type': 'high_score',
                    'symbol': symbol,
                    'score': score_result['composite_score'],
                    'signal_type': signal_type,
                    'timestamp': end_time.isoformat(),
                    'streaming_factors': {k: v for k, v in factors.items() if k in STREAMING_FACTORS}
                })
                self.stats['high_score_signals'] += 1
            
            # 增强日志：显示流式因子贡献
            streaming_count = sum(1 for k in factors if k in STREAMING_FACTORS)
            trend_count = sum(1 for k in factors if k in TREND_FACTORS)
            logger.info(f"[{symbol}] 得分: {score_result['composite_score']:.1f} "
                       f"(signal={signal_type}, factors={len(factors)}, "
                       f"streaming={streaming_count}, trend={trend_count})")
            
            return True
        
        except Exception as e:
            logger.error(f"计算标的 {symbol} 得分失败: {e}")
            import traceback
            logger.debug(traceback.format_exc())
            return False
    
    def get_status(self) -> Dict[str, Any]:
        """获取引擎状态"""
        return {
            'is_running': self.is_running,
            'interval_seconds': self.interval_seconds,
            'min_score_threshold': self.min_score_threshold,
            'use_streaming_factors': self.use_streaming_factors,
            'streaming_factor_max_age': self.streaming_factor_max_age,
            'stats': self.stats.copy()
        }
    
    def get_streaming_factor_status(self) -> Dict[str, Any]:
        """获取流式因子使用状态"""
        return {
            'enabled': self.use_streaming_factors,
            'max_age_seconds': self.streaming_factor_max_age,
            'streaming_factors': STREAMING_FACTORS,
            'trend_factors': TREND_FACTORS,
            'stats': {
                'streaming_factors_used': self.stats.get('streaming_factors_used', 0),
                'trend_factors_used': self.stats.get('trend_factors_used', 0)
            }
        }


if __name__ == '__main__':
    # 测试代码
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    print("得分引擎测试")
    print("注意：需要运行完整的Module8环境才能测试")

