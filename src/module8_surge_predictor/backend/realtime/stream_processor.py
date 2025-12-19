#!/usr/bin/env python
# coding: utf-8
"""
实时数据流处理器
定期从数据库获取最新因子值，进行预测
"""
import time
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from collections import deque
import numpy as np

logger = logging.getLogger(__name__)


class StreamProcessor:
    """
    实时数据流处理器
    """
    
    def __init__(self, predictor, db_manager, feature_builder, config: dict, signal_emitter=None):
        """
        Args:
            predictor: RealtimePredictor实例
            db_manager: 数据库管理器
            feature_builder: 特征构建器
            config: 实时配置
            signal_emitter: 信号推送器（可选）
        """
        self.predictor = predictor
        self.db = db_manager
        self.feature_builder = feature_builder
        self.signal_emitter = signal_emitter
        
        self.update_interval = config.get('update_interval', 5)
        self.surge_threshold = config['prediction_threshold']['surge_prob']
        self.end_threshold = config['prediction_threshold']['end_prob']
        self.max_symbols = config.get('max_concurrent_symbols', 30)
        
        # 特征缓冲区：{symbol: deque([特征向量])}
        self.feature_buffer = {}
        self.buffer_size = config.get('feature_cache_size', 100)
        
        # 运行状态
        self.is_running = False
        self.monitored_symbols = []
        
        # 统计
        self.prediction_count = 0
        self.signal_count = {'surge': 0, 'end': 0}
        
        logger.info(f"StreamProcessor初始化:")
        logger.info(f"  更新间隔: {self.update_interval}秒")
        logger.info(f"  拉升阈值: {self.surge_threshold}")
        logger.info(f"  结束阈值: {self.end_threshold}")
    
    def start(self, symbols: Optional[List[str]] = None):
        """
        启动实时处理
        
        Args:
            symbols: 监控标的列表，None则自动获取
        """
        logger.info("=" * 60)
        logger.info("启动实时拉升预测")
        logger.info("=" * 60)
        
        self.is_running = True
        
        # 获取监控标的
        if symbols:
            self.monitored_symbols = symbols
        else:
            self.monitored_symbols = self.db.get_available_symbols(days=1)
        
        # 限制数量
        if len(self.monitored_symbols) > self.max_symbols:
            logger.warning(f"标的数量({len(self.monitored_symbols)})超过限制，截取前{self.max_symbols}个")
            self.monitored_symbols = self.monitored_symbols[:self.max_symbols]
        
        logger.info(f"✓ 监控标的: {len(self.monitored_symbols)} 个")
        logger.info(f"  {self.monitored_symbols[:5]}...")
        
        # 主循环
        try:
            while self.is_running:
                loop_start = time.time()
                
                # 批量更新和预测
                predictions = self._update_and_predict()
                
                # 检查信号
                for pred in predictions:
                    self._check_and_emit_signal(pred)
                
                # 统计
                self.prediction_count += len(predictions)
                
                # 等待下一次更新
                elapsed = time.time() - loop_start
                sleep_time = max(0, self.update_interval - elapsed)
                
                if sleep_time > 0:
                    time.sleep(sleep_time)
                else:
                    logger.warning(f"处理时间({elapsed:.2f}s)超过更新间隔({self.update_interval}s)")
        
        except KeyboardInterrupt:
            logger.info("收到中断信号，停止处理...")
        except Exception as e:
            logger.error(f"处理异常: {e}")
            import traceback
            traceback.print_exc()
        finally:
            self.stop()
    
    def stop(self):
        """停止处理"""
        self.is_running = False
        logger.info("✓ StreamProcessor已停止")
        logger.info(f"统计: 总预测{self.prediction_count}次, "
                   f"拉升信号{self.signal_count['surge']}次, "
                   f"结束信号{self.signal_count['end']}次")
    
    def _update_and_predict(self) -> List[Dict]:
        """
        更新特征并进行预测
        
        Returns:
            List[Dict]: 预测结果列表
        """
        predictions = []
        current_time = datetime.now()
        
        for symbol in self.monitored_symbols:
            try:
                # 获取最新特征
                features = self._get_latest_features(symbol, current_time)
                
                if features is None:
                    continue
                
                # 预测
                result = self.predictor.predict_with_confidence(features)
                
                # 添加标的和时间信息
                result['symbol'] = symbol
                result['timestamp'] = current_time
                
                predictions.append(result)
                
            except Exception as e:
                logger.debug(f"{symbol} 预测失败: {e}")
                continue
        
        return predictions
    
    def _get_latest_features(self, symbol: str, current_time: datetime) -> Optional[np.ndarray]:
        """
        获取最新特征向量
        
        Args:
            symbol: 标的代码
            current_time: 当前时间
        
        Returns:
            features: [seq_length, num_factors] or None
        """
        # 计算需要的时间范围（序列长度）
        seq_length_sec = self.feature_builder.seq_length
        start_time = current_time - timedelta(seconds=seq_length_sec + 10)  # 多取10秒缓冲
        
        # 从数据库读取因子值
        factor_data = self.db.get_factor_data(
            symbol, start_time, current_time, self.feature_builder.factor_names
        )
        
        if factor_data.empty:
            return None
        
        # 透视为宽表
        pivot = factor_data.pivot(index='timestamp', columns='factor_name', values='factor_value')
        pivot = pivot.sort_index()
        
        # 确保因子完整
        for factor in self.feature_builder.factor_names:
            if factor not in pivot.columns:
                pivot[factor] = 0
        
        pivot = pivot[self.feature_builder.factor_names]
        
        # 缺失值填充
        pivot = pivot.fillna(method='ffill').fillna(0)
        
        # 检查数据量
        if len(pivot) < seq_length_sec:
            return None
        
        # 取最近seq_length秒
        recent_data = pivot.iloc[-seq_length_sec:]
        
        # 标准化
        if self.feature_builder.is_fitted:
            scaled = self.feature_builder.scaler.transform(recent_data)
        else:
            # 如果scaler未拟合，返回原始数据（不推荐）
            logger.warning(f"{symbol}: Scaler未拟合")
            scaled = recent_data.values
        
        return scaled
    
    def _check_and_emit_signal(self, prediction: Dict):
        """
        检查预测结果并发送信号
        
        Args:
            prediction: 预测结果字典
        """
        symbol = prediction['symbol']
        probs = prediction['probabilities']
        
        # 检查拉升信号
        if probs[1] > self.surge_threshold:
            signal = {
                'type': 'SURGE_START',
                'symbol': symbol,
                'timestamp': prediction['timestamp'].isoformat(),
                'probabilities': probs,
                'confidence': prediction['confidence'],
                'attention_weights': prediction.get('attention_weights', [])
            }
            
            self._emit_signal(signal)
            self.signal_count['surge'] += 1
            
            logger.info(f"🚀 拉升信号: {symbol} (概率:{probs[1]:.2%})")
        
        # 检查结束信号
        elif probs[2] > self.end_threshold:
            signal = {
                'type': 'SURGE_END',
                'symbol': symbol,
                'timestamp': prediction['timestamp'].isoformat(),
                'probabilities': probs,
                'confidence': prediction['confidence'],
                'attention_weights': prediction.get('attention_weights', [])
            }
            
            self._emit_signal(signal)
            self.signal_count['end'] += 1
            
            logger.info(f"🛑 结束信号: {symbol} (概率:{probs[2]:.2%})")
    
    def _emit_signal(self, signal: Dict):
        """
        发送信号
        
        Args:
            signal: 信号字典
        """
        if self.signal_emitter:
            try:
                self.signal_emitter.emit(signal)
            except Exception as e:
                logger.error(f"信号推送失败: {e}")
        
        # 保存到数据库
        try:
            self.db.save_predictions([{
                'symbol': signal['symbol'],
                'timestamp': datetime.fromisoformat(signal['timestamp']),
                'probabilities': signal['probabilities'],
                'predicted_label': 1 if signal['type'] == 'SURGE_START' else 2,
                'current_price': None,
                'attention_weights': str(signal.get('attention_weights', []))
            }])
        except Exception as e:
            logger.error(f"保存预测失败: {e}")
    
    def get_status(self) -> Dict:
        """
        获取运行状态
        
        Returns:
            dict: 状态信息
        """
        return {
            'is_running': self.is_running,
            'monitored_symbols': self.monitored_symbols,
            'prediction_count': self.prediction_count,
            'signal_count': self.signal_count,
            'update_interval': self.update_interval
        }

