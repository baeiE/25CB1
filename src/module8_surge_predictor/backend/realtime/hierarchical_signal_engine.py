#!/usr/bin/env python
# coding: utf-8
"""
层级联动趋势信号引擎

集成三层金字塔趋势策略到Module8实时信号生成流程

作者: AI助手
日期: 2025-11-29
"""
import time
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
import numpy as np

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))))

from src.module8_surge_predictor.backend.strategies.hierarchical_trend_strategy import (
    HierarchicalTrendStrategy, SignalType, StrategySignal
)

logger = logging.getLogger(__name__)


class HierarchicalSignalEngine:
    """
    层级联动趋势信号引擎
    
    功能：
    - 后台线程运行
    - 检测交易时间
    - 计算所有活跃标的的层级趋势信号
    - 生成买入/卖出/持有建议
    - 发送高分信号通知
    """
    
    def __init__(
        self,
        db_manager,
        config: Dict[str, Any],
        signal_emitter=None
    ):
        """
        初始化信号引擎
        
        Args:
            db_manager: 数据库管理器
            config: 配置字典
            signal_emitter: 信号推送器（可选）
        """
        self.db_manager = db_manager
        self.config = config
        self.signal_emitter = signal_emitter
        
        # 初始化策略
        self.strategy = HierarchicalTrendStrategy(config)
        
        # 运行状态
        self.is_running = False
        self._stop_event = threading.Event()
        self._thread = None
        
        # 信号缓存
        self.latest_signals: Dict[str, StrategySignal] = {}
        self.signal_history: List[Dict] = []
        self.max_history = 1000
        
        # 统计信息
        self.stats = {
            'total_calculations': 0,
            'buy_signals': 0,
            'sell_signals': 0,
            'hold_signals': 0,
            'last_calculation_time': None,
            'symbols_processed': 0
        }
        
        # 配置参数（优化：缩短计算间隔）
        self.interval_seconds = config.get('interval_seconds', 5)  # 缩短到5秒
        self.lookback_minutes = config.get('lookback_minutes', 60)  # 回看数据时长
        
        # 区间因子配置
        self.use_factor_values = config.get('use_factor_values', True)  # 从factor_values表读取
        self.trend_factors = [
            'Trend_40s', 'Trend_90s', 'Trend_1m', 'Trend_5m', 'Trend_15m',
            'Trend_30m', 'Trend_1h', 'HierarchicalTrend',
            'Pullback_1m', 'Pullback_5m', 'Pullback_15m'
        ]
        
        logger.info(f"层级信号引擎初始化完成，计算间隔: {self.interval_seconds}秒, 使用factor_values: {self.use_factor_values}")
    
    def start(self, background: bool = True):
        """
        启动信号引擎
        
        Args:
            background: 是否后台运行
        """
        if self.is_running:
            logger.warning("信号引擎已在运行")
            return
        
        logger.info("启动层级信号引擎...")
        self.is_running = True
        self._stop_event.clear()
        
        if background:
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
            logger.info("层级信号引擎已在后台启动")
        else:
            self._run_loop()
    
    def stop(self):
        """停止信号引擎"""
        logger.info("停止层级信号引擎...")
        self._stop_event.set()
        self.is_running = False
        
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)
        
        logger.info("层级信号引擎已停止")
    
    def _run_loop(self):
        """运行主循环"""
        try:
            while not self._stop_event.is_set():
                # 检查是否在交易时间
                if self._is_trading_time():
                    logger.debug("交易时间内，计算层级趋势信号...")
                    self._calculate_all_signals()
                else:
                    logger.debug("非交易时间，跳过计算")
                
                # 等待下一个周期
                self._stop_event.wait(self.interval_seconds)
        
        except Exception as e:
            logger.error(f"层级信号引擎异常: {e}")
            import traceback
            traceback.print_exc()
        
        finally:
            self.is_running = False
            logger.info("层级信号引擎主循环结束")
    
    def _is_trading_time(self) -> bool:
        """检查是否在交易时间"""
        now = datetime.now()
        
        # 周末不交易
        if now.weekday() >= 5:
            return False
        
        # 交易时段
        morning_start = now.replace(hour=9, minute=30, second=0, microsecond=0)
        morning_end = now.replace(hour=11, minute=30, second=0, microsecond=0)
        afternoon_start = now.replace(hour=13, minute=0, second=0, microsecond=0)
        afternoon_end = now.replace(hour=15, minute=0, second=0, microsecond=0)
        
        return (morning_start <= now <= morning_end) or (afternoon_start <= now <= afternoon_end)
    
    def _get_active_symbols(self) -> List[str]:
        """获取活跃标的列表"""
        conn = None
        try:
            # 从数据库获取最近有数据的标的
            query = """
                SELECT DISTINCT symbol 
                FROM l1_tick_data 
                WHERE timestamp > %s
                ORDER BY symbol
            """
            lookback_time = datetime.now() - timedelta(minutes=self.lookback_minutes)
            
            conn = self.db_manager.get_connection()
            if not conn:
                return []
            
            df = pd.read_sql(query, conn, params=(lookback_time,))
            conn.commit()  # 防止事务挂起
            return df['symbol'].tolist() if not df.empty else []
        
        except Exception as e:
            logger.error(f"获取活跃标的失败: {e}")
            return []
        finally:
            # 注意：这里不关闭连接，因为 db_manager 使用单例连接模式
            pass
    
    def _get_price_data(self, symbol: str, lookback_minutes: int = None) -> Optional[pd.DataFrame]:
        """获取标的价格数据"""
        lookback = lookback_minutes or self.lookback_minutes
        
        try:
            query = """
                SELECT timestamp, last_price as price, volume
                FROM l1_tick_data 
                WHERE symbol = %s AND timestamp > %s
                ORDER BY timestamp
            """
            lookback_time = datetime.now() - timedelta(minutes=lookback)
            
            conn = self.db_manager.get_connection()
            if not conn:
                return None
            
            df = pd.read_sql(query, conn, params=(symbol, lookback_time))
            conn.commit()  # 防止事务挂起
            
            if df.empty:
                return None
            
            df['timestamp'] = pd.to_datetime(df['timestamp'])
            return df
        
        except Exception as e:
            logger.error(f"获取 {symbol} 价格数据失败: {e}")
            return None
    
    def _get_factor_values(self, symbol: str, lookback_seconds: int = 300) -> Dict[str, float]:
        """
        从 factor_values 表获取区间因子数据
        
        Args:
            symbol: 标的代码
            lookback_seconds: 回看秒数
            
        Returns:
            因子字典 {factor_name: factor_value}
        """
        factors = {}
        
        if not self.use_factor_values:
            return factors
        
        try:
            # 获取最近的因子值
            query = """
                SELECT factor_name, factor_value, timestamp
                FROM factor_values
                WHERE symbol = %s 
                AND timestamp > NOW() - INTERVAL '%s seconds'
                AND factor_name = ANY(%s)
                ORDER BY timestamp DESC
            """
            
            conn = self.db_manager.get_connection()
            if not conn:
                return factors
            
            cursor = conn.cursor()
            cursor.execute(query, (symbol, lookback_seconds, self.trend_factors))
            rows = cursor.fetchall()
            cursor.close()
            
            # 取每个因子的最新值
            seen_factors = set()
            for row in rows:
                factor_name, factor_value, _ = row
                if factor_name not in seen_factors:
                    factors[factor_name] = float(factor_value) if factor_value is not None else 0.0
                    seen_factors.add(factor_name)
            
            return factors
        
        except Exception as e:
            logger.error(f"获取 {symbol} 因子数据失败: {e}")
            return factors
    
    def _calculate_trend_score(self, factors: Dict[str, float]) -> float:
        """
        基于区间因子计算趋势得分
        
        Args:
            factors: 因子字典
            
        Returns:
            趋势得分 (0-100)
        """
        if not factors:
            return 50.0  # 默认中性
        
        # 趋势因子权重
        trend_weights = {
            'Trend_40s': 0.05,
            'Trend_90s': 0.05,
            'Trend_1m': 0.10,
            'Trend_5m': 0.20,   # 核心确认
            'Trend_15m': 0.15,
            'Trend_30m': 0.10,
            'Trend_1h': 0.10,
            'HierarchicalTrend': 0.25  # 层级联动
        }
        
        # 回落因子（负向）
        pullback_weights = {
            'Pullback_1m': 0.03,
            'Pullback_5m': 0.04,
            'Pullback_15m': 0.03
        }
        
        score = 50.0  # 基础分
        total_weight = 0.0
        
        # 趋势因子加分
        for factor_name, weight in trend_weights.items():
            if factor_name in factors:
                value = factors[factor_name]
                # Z-score 转换为得分贡献
                if not np.isnan(value):
                    contribution = np.tanh(value / 2) * 25 * weight  # 最多贡献 ±25分
                    score += contribution
                    total_weight += weight
        
        # 回落因子减分（回落越大减分越多）
        for factor_name, weight in pullback_weights.items():
            if factor_name in factors:
                value = factors[factor_name]
                if not np.isnan(value) and value > 0:
                    penalty = min(value * 2, 10) * weight  # 最多减 10 分
                    score -= penalty
        
        return max(0, min(100, score))
    
    def _calculate_all_signals(self):
        """计算所有活跃标的的信号"""
        try:
            start_time = time.time()
            
            # 获取活跃标的
            symbols = self._get_active_symbols()
            
            if not symbols:
                logger.debug("没有活跃标的")
                return
            
            logger.info(f"开始计算 {len(symbols)} 个标的的层级趋势信号")
            
            buy_count = 0
            sell_count = 0
            hold_count = 0
            
            # 并行处理
            with ThreadPoolExecutor(max_workers=5) as executor:
                futures = {
                    executor.submit(self._calculate_symbol_signal, symbol): symbol
                    for symbol in symbols
                }
                
                for future in as_completed(futures):
                    symbol = futures[future]
                    try:
                        signal = future.result()
                        if signal:
                            self.latest_signals[symbol] = signal
                            
                            # 统计
                            if signal.signal_type in [SignalType.STRONG_BUY, SignalType.BUY]:
                                buy_count += 1
                            elif signal.signal_type in [SignalType.SELL, SignalType.STOP_LOSS]:
                                sell_count += 1
                            else:
                                hold_count += 1
                            
                            # 发送高分信号
                            if signal.signal_type in [SignalType.STRONG_BUY, SignalType.BUY]:
                                self._emit_signal(signal)
                    
                    except Exception as e:
                        logger.error(f"计算 {symbol} 信号失败: {e}")
            
            elapsed = time.time() - start_time
            
            # 更新统计
            self.stats['total_calculations'] += 1
            self.stats['buy_signals'] += buy_count
            self.stats['sell_signals'] += sell_count
            self.stats['hold_signals'] += hold_count
            self.stats['symbols_processed'] = len(symbols)
            self.stats['last_calculation_time'] = datetime.now().isoformat()
            
            logger.info(f"信号计算完成: BUY={buy_count}, SELL={sell_count}, HOLD={hold_count}, 耗时: {elapsed:.2f}秒")
        
        except Exception as e:
            logger.error(f"计算所有信号失败: {e}")
            import traceback
            traceback.print_exc()
    
    def _calculate_symbol_signal(self, symbol: str) -> Optional[StrategySignal]:
        """计算单个标的的信号（增强版：整合区间因子）"""
        try:
            # 获取价格数据
            price_data = self._get_price_data(symbol)
            
            if price_data is None or len(price_data) < 100:
                return None
            
            # 获取当前价格和时间
            current_idx = len(price_data) - 1
            current_price = float(price_data.iloc[current_idx]['price'])
            current_time = price_data.iloc[current_idx]['timestamp']
            
            # 获取区间因子数据
            factor_values = self._get_factor_values(symbol)
            trend_score = self._calculate_trend_score(factor_values)
            
            # 生成基础信号
            signal = self.strategy.generate_signal(
                symbol=symbol,
                price_data=price_data,
                current_idx=current_idx,
                current_price=current_price,
                current_time=current_time
            )
            
            if signal:
                # 整合区间因子得分到信号
                if factor_values:
                    # 更新信号得分（原得分60% + 趋势得分40%）
                    original_score = signal.score
                    enhanced_score = original_score * 0.6 + trend_score * 0.4
                    signal.score = enhanced_score
                    
                    # 更新层级状态，添加因子信息
                    signal.layer_states['trend_factors'] = factor_values
                    signal.layer_states['trend_score'] = trend_score
                    signal.layer_states['original_score'] = original_score
                    
                    # 根据趋势得分调整信号类型
                    if trend_score >= 70 and signal.signal_type == SignalType.BUY:
                        signal.signal_type = SignalType.STRONG_BUY
                        signal.reason = f"{signal.reason} [趋势强确认: {trend_score:.1f}]"
                    elif trend_score < 40 and signal.signal_type in [SignalType.STRONG_BUY, SignalType.BUY]:
                        signal.signal_type = SignalType.HOLD
                        signal.reason = f"趋势过滤: 趋势得分 {trend_score:.1f} < 40"
            
            return signal
        
        except Exception as e:
            logger.error(f"计算 {symbol} 信号异常: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def _emit_signal(self, signal: StrategySignal):
        """发送信号（增强版：包含区间因子数据）"""
        # 添加到历史
        signal_dict = signal.to_dict()
        
        # 增强信号数据：添加区间因子摘要
        trend_factors = signal.layer_states.get('trend_factors', {})
        trend_score = signal.layer_states.get('trend_score', 0)
        
        signal_dict['trend_score'] = trend_score
        signal_dict['trend_factors_summary'] = {
            'Trend_5m': trend_factors.get('Trend_5m', 0),
            'Trend_15m': trend_factors.get('Trend_15m', 0),
            'HierarchicalTrend': trend_factors.get('HierarchicalTrend', 0)
        }
        
        self.signal_history.append(signal_dict)
        
        if len(self.signal_history) > self.max_history:
            self.signal_history.pop(0)
        
        # 通过推送器发送
        if self.signal_emitter:
            try:
                emit_data = {
                    'type': 'hierarchical_trend_signal',
                    'data': signal_dict,
                    'timestamp': datetime.now().isoformat(),
                    'source': 'hierarchical_signal_engine'
                }
                self.signal_emitter.emit(emit_data)
            except Exception as e:
                logger.error(f"发送信号失败: {e}")
        
        # 保存到数据库
        self._save_signal_to_db(signal, signal_dict)
        
        # 日志记录
        trend_info = f"趋势:{trend_score:.1f}" if trend_score else ""
        logger.info(f"📊 [{signal.signal_type.value}] {signal.symbol} @ {signal.price:.3f} "
                   f"得分:{signal.score:.2f} {trend_info} - {signal.reason}")
    
    def _save_signal_to_db(self, signal: StrategySignal, signal_dict: Dict):
        """保存信号到数据库"""
        try:
            conn = self.db_manager.get_connection()
            if not conn:
                return
            
            cursor = conn.cursor()
            
            # 插入到 surge_predictions 表
            cursor.execute("""
                INSERT INTO surge_predictions (
                    symbol, timestamp, signal_type, composite_score, confidence,
                    top_factors, prediction_source
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (symbol, timestamp) DO UPDATE SET
                    signal_type = EXCLUDED.signal_type,
                    composite_score = EXCLUDED.composite_score,
                    confidence = EXCLUDED.confidence,
                    top_factors = EXCLUDED.top_factors
            """, (
                signal.symbol,
                signal.timestamp,
                signal.signal_type.value,
                signal.score,
                signal.confidence,
                str(signal_dict.get('trend_factors_summary', {})),
                'hierarchical_engine'
            ))
            
            conn.commit()
            cursor.close()
        except Exception as e:
            # 回滚防止事务挂起
            try:
                conn = self.db_manager.get_connection()
                if conn:
                    conn.rollback()
            except:
                pass
            logger.debug(f"保存信号到数据库失败（可忽略）: {e}")
    
    def get_latest_signals(self, signal_type: Optional[str] = None) -> List[Dict]:
        """
        获取最新信号
        
        Args:
            signal_type: 筛选信号类型 (STRONG_BUY/BUY/SELL/HOLD)
        """
        signals = list(self.latest_signals.values())
        
        if signal_type:
            signals = [s for s in signals if s.signal_type.value == signal_type]
        
        # 按得分排序
        signals.sort(key=lambda x: x.score, reverse=True)
        
        return [s.to_dict() for s in signals]
    
    def get_buy_candidates(self, top_n: int = 10) -> List[Dict]:
        """获取买入候选"""
        buy_signals = [
            s for s in self.latest_signals.values()
            if s.signal_type in [SignalType.STRONG_BUY, SignalType.BUY]
        ]
        buy_signals.sort(key=lambda x: (x.signal_type == SignalType.STRONG_BUY, x.score), reverse=True)
        return [s.to_dict() for s in buy_signals[:top_n]]
    
    def get_stats(self) -> Dict:
        """获取统计信息"""
        return {
            **self.stats,
            'is_running': self.is_running,
            'strategy_performance': self.strategy.get_performance_summary(),
            'active_positions': len(self.strategy.positions),
            'latest_signals_count': len(self.latest_signals)
        }
    
    def calculate_signal_now(self, symbol: str) -> Optional[Dict]:
        """
        立即计算指定标的的信号
        
        Args:
            symbol: 标的代码
            
        Returns:
            信号字典
        """
        signal = self._calculate_symbol_signal(symbol)
        if signal:
            self.latest_signals[symbol] = signal
            return signal.to_dict()
        return None
