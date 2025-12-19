#!/usr/bin/env python
# coding: utf-8
"""
单区间信号计算模块

为每个时间区间计算买入/卖出信号
支持不同区间使用不同数据源和因子组合

作者: AI助手
日期: 2025-12-10
"""

import pandas as pd
import numpy as np
from typing import Optional, Dict, List, Tuple
from dataclasses import dataclass, field
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class SignalType(Enum):
    """信号类型"""
    NONE = 0
    BUY = 1
    SELL = -1


@dataclass
class IntervalConfig:
    """区间配置"""
    name: str                          # 区间名称 T1-T10
    duration_seconds: int              # 区间时长(秒)
    data_sources: List[str]            # 数据源 ['L1', 'L2', 'L10']
    factors: List[str]                 # 使用的因子列表
    weight: float = 0.1                # 区间权重
    buy_threshold: float = 0.6         # 买入阈值
    sell_threshold: float = 0.4        # 卖出阈值
    enabled: bool = True


@dataclass
class IntervalSignal:
    """区间信号结果"""
    interval_name: str
    timestamp: pd.Timestamp
    buy_score: float = 0.0             # 买入评分 0-1
    sell_score: float = 0.0            # 卖出评分 0-1
    signal_type: SignalType = SignalType.NONE
    factor_values: Dict[str, float] = field(default_factory=dict)
    metrics: Dict[str, float] = field(default_factory=dict)
    
    def to_dict(self) -> Dict:
        return {
            'interval': self.interval_name,
            'timestamp': self.timestamp,
            'buy_score': self.buy_score,
            'sell_score': self.sell_score,
            'signal': self.signal_type.name,
            'factors': self.factor_values,
            'metrics': self.metrics
        }


# 默认区间配置
DEFAULT_INTERVAL_CONFIGS = [
    IntervalConfig(
        name='T1',
        duration_seconds=10,
        data_sources=['L2'],
        factors=['PulseIntensity', 'OrderEatingSpeed', 'InstantReturn', 'TickDirection', 'TradeSizeCluster'],
        weight=0.08,
        buy_threshold=0.65,
        sell_threshold=0.35
    ),
    IntervalConfig(
        name='T2',
        duration_seconds=30,
        data_sources=['L2'],
        factors=['Acceleration', 'PriceBreakout', 'VolumeImpulse', 'VPIN', 'TradeImbalance'],
        weight=0.10,
        buy_threshold=0.60,
        sell_threshold=0.40
    ),
    IntervalConfig(
        name='T3',
        duration_seconds=60,
        data_sources=['L2', 'L10'],
        factors=['OFI', 'DepthImbalance', 'FollowStrength', 'BigOrderInflow', 'MicroPrice'],
        weight=0.12,
        buy_threshold=0.55,
        sell_threshold=0.45
    ),
    IntervalConfig(
        name='T4',
        duration_seconds=180,
        data_sources=['L10'],
        factors=['OrderWallStability', 'SpreadChange', 'OrderBookSlope', 'BigOrderRatio'],
        weight=0.12,
        buy_threshold=0.55,
        sell_threshold=0.45
    ),
    IntervalConfig(
        name='T5',
        duration_seconds=300,
        data_sources=['L10', 'L1'],
        factors=['PriceBreakout', 'VolumeConcentration', 'PriceImpact', 'Momentum'],
        weight=0.12,
        buy_threshold=0.55,
        sell_threshold=0.45
    ),
    IntervalConfig(
        name='T6',
        duration_seconds=900,
        data_sources=['L1', 'L10'],
        factors=['ChaseRisk', 'VPDivergence', 'RSI14', 'BigOrderWithdraw'],
        weight=0.12,
        buy_threshold=0.50,
        sell_threshold=0.50
    ),
    IntervalConfig(
        name='T7',
        duration_seconds=1800,
        data_sources=['L1'],
        factors=['ExhaustionCounter', 'VPDivergence', 'Momentum', 'VWAP'],
        weight=0.10,
        buy_threshold=0.50,
        sell_threshold=0.50
    ),
    IntervalConfig(
        name='T8',
        duration_seconds=3600,
        data_sources=['L1'],
        factors=['Momentum', 'RSI14', 'VolumeConcentration'],
        weight=0.10,
        buy_threshold=0.50,
        sell_threshold=0.50
    ),
    IntervalConfig(
        name='T9',
        duration_seconds=5400,
        data_sources=['L1'],
        factors=['Momentum', 'PriceBreakout', 'VolumeConcentration'],
        weight=0.08,
        buy_threshold=0.50,
        sell_threshold=0.50
    ),
    IntervalConfig(
        name='T10',
        duration_seconds=7200,
        data_sources=['L1'],
        factors=['Momentum', 'VolumeConcentration', 'VPDivergence'],
        weight=0.06,
        buy_threshold=0.50,
        sell_threshold=0.50
    ),
]


class IntervalSignalCalculator:
    """
    单区间信号计算器
    
    根据区间配置计算买入/卖出信号
    """
    
    def __init__(self, config: IntervalConfig, params: Optional[Dict] = None):
        self.config = config
        self.params = params or {}
        
        # 因子阈值配置
        self.factor_thresholds = self.params.get('factor_thresholds', {})
        
        # 买入条件权重
        self.buy_conditions = self.params.get('buy_conditions', {
            'price_breakout': 0.25,      # 突破窗口最高
            'gain_rate': 0.20,           # 涨速达标
            'volume_surge': 0.20,        # 量能放大
            'factor_confirm': 0.35       # 因子确认
        })
        
        # 卖出条件权重
        self.sell_conditions = self.params.get('sell_conditions', {
            'price_pullback': 0.30,      # 回撤达标
            'gain_reverse': 0.25,        # 涨速转负
            'factor_warn': 0.25,         # 因子警告
            'exhaustion': 0.20           # 衰竭信号
        })
        
        # 区间内数据缓存
        self.window_data: Optional[pd.DataFrame] = None
        self.window_high: float = 0.0
        self.window_low: float = float('inf')
        self.window_open: float = 0.0
        self.last_update: Optional[pd.Timestamp] = None
    
    def reset_window(self):
        """重置窗口数据"""
        self.window_data = None
        self.window_high = 0.0
        self.window_low = float('inf')
        self.window_open = 0.0
        self.last_update = None
    
    def update(self, data: pd.DataFrame, current_time: pd.Timestamp,
               factor_values: Dict[str, float]) -> IntervalSignal:
        """
        更新区间状态并计算信号
        
        Args:
            data: 区间内的市场数据
            current_time: 当前时间
            factor_values: 当前因子值
            
        Returns:
            IntervalSignal: 区间信号
        """
        # 过滤区间内数据
        window_start = current_time - pd.Timedelta(seconds=self.config.duration_seconds)
        
        if 'timestamp' in data.columns:
            mask = data['timestamp'] >= window_start
        elif isinstance(data.index, pd.DatetimeIndex):
            mask = data.index >= window_start
        else:
            mask = pd.Series(True, index=data.index)
        
        window_data = data[mask]
        
        if len(window_data) == 0:
            return IntervalSignal(
                interval_name=self.config.name,
                timestamp=current_time
            )
        
        # 获取价格
        price = self._get_current_price(window_data)
        
        if price is None:
            return IntervalSignal(
                interval_name=self.config.name,
                timestamp=current_time
            )
        
        # 更新窗口统计
        prices = self._get_price_series(window_data)
        if prices is not None and len(prices) > 0:
            self.window_high = prices.max()
            self.window_low = prices.min()
            self.window_open = prices.iloc[0]
        
        # 计算区间指标
        metrics = self._calculate_metrics(window_data, price, factor_values)
        
        # 计算买入评分
        buy_score = self._calculate_buy_score(price, metrics, factor_values)
        
        # 计算卖出评分
        sell_score = self._calculate_sell_score(price, metrics, factor_values)
        
        # 确定信号类型
        signal_type = SignalType.NONE
        if buy_score >= self.config.buy_threshold:
            signal_type = SignalType.BUY
        elif sell_score >= self.config.sell_threshold:
            signal_type = SignalType.SELL
        
        self.last_update = current_time
        
        return IntervalSignal(
            interval_name=self.config.name,
            timestamp=current_time,
            buy_score=buy_score,
            sell_score=sell_score,
            signal_type=signal_type,
            factor_values={k: v for k, v in factor_values.items() if k in self.config.factors},
            metrics=metrics
        )
    
    def _get_current_price(self, data: pd.DataFrame) -> Optional[float]:
        """获取当前价格"""
        for col in ['trade_price', 'latest_price', 'price', 'close']:
            if col in data.columns:
                return data[col].iloc[-1]
        return None
    
    def _get_price_series(self, data: pd.DataFrame) -> Optional[pd.Series]:
        """获取价格序列"""
        for col in ['trade_price', 'latest_price', 'price', 'close']:
            if col in data.columns:
                return data[col]
        return None
    
    def _calculate_metrics(self, data: pd.DataFrame, current_price: float,
                          factor_values: Dict[str, float]) -> Dict[str, float]:
        """计算区间指标"""
        metrics = {}
        
        # 价格相关指标
        if self.window_open > 0:
            metrics['gain_pct'] = (current_price - self.window_open) / self.window_open
        else:
            metrics['gain_pct'] = 0.0
        
        if self.window_high > self.window_low:
            metrics['price_position'] = (current_price - self.window_low) / (self.window_high - self.window_low)
            metrics['pullback_pct'] = (self.window_high - current_price) / (self.window_high - self.window_low)
        else:
            metrics['price_position'] = 0.5
            metrics['pullback_pct'] = 0.0
        
        metrics['is_breakout'] = 1.0 if current_price >= self.window_high * 0.999 else 0.0
        
        # 成交量相关
        vol_col = None
        for col in ['trade_quantity', 'volume', 'l2_volume']:
            if col in data.columns:
                vol_col = col
                break
        
        if vol_col:
            volume = data[vol_col]
            recent_vol = volume.tail(min(10, len(volume))).sum()
            avg_vol = volume.mean() * 10 if len(volume) >= 10 else volume.sum()
            metrics['volume_ratio'] = recent_vol / max(avg_vol, 1)
        else:
            metrics['volume_ratio'] = 1.0
        
        # 涨速
        prices = self._get_price_series(data)
        if prices is not None and len(prices) >= 2:
            # 最近N秒涨速
            n = min(5, len(prices))
            metrics['gain_speed'] = (prices.iloc[-1] - prices.iloc[-n]) / max(prices.iloc[-n], 1) / n * 100
        else:
            metrics['gain_speed'] = 0.0
        
        return metrics
    
    def _calculate_buy_score(self, price: float, metrics: Dict[str, float],
                            factor_values: Dict[str, float]) -> float:
        """计算买入评分"""
        score = 0.0
        
        # 1. 突破窗口最高点
        breakout_score = metrics.get('is_breakout', 0.0)
        score += breakout_score * self.buy_conditions.get('price_breakout', 0.25)
        
        # 2. 涨速达标
        gain_speed = metrics.get('gain_speed', 0.0)
        gain_threshold = self.params.get('gain_speed_threshold', 0.6)  # 0.6%
        gain_score = min(1.0, max(0.0, gain_speed / gain_threshold)) if gain_threshold > 0 else 0.0
        score += gain_score * self.buy_conditions.get('gain_rate', 0.20)
        
        # 3. 量能放大
        volume_ratio = metrics.get('volume_ratio', 1.0)
        volume_threshold = self.params.get('volume_ratio_threshold', 1.5)
        volume_score = min(1.0, max(0.0, (volume_ratio - 1) / (volume_threshold - 1))) if volume_threshold > 1 else 0.0
        score += volume_score * self.buy_conditions.get('volume_surge', 0.20)
        
        # 4. 因子确认
        factor_score = self._calculate_factor_buy_score(factor_values)
        score += factor_score * self.buy_conditions.get('factor_confirm', 0.35)
        
        return min(1.0, max(0.0, score))
    
    def _calculate_sell_score(self, price: float, metrics: Dict[str, float],
                             factor_values: Dict[str, float]) -> float:
        """计算卖出评分"""
        score = 0.0
        
        # 1. 回撤达标
        pullback = metrics.get('pullback_pct', 0.0)
        pullback_threshold = self.params.get('pullback_threshold', 0.4)  # 40%回撤
        pullback_score = min(1.0, pullback / pullback_threshold) if pullback_threshold > 0 else 0.0
        score += pullback_score * self.sell_conditions.get('price_pullback', 0.30)
        
        # 2. 涨速转负
        gain_speed = metrics.get('gain_speed', 0.0)
        reverse_score = 1.0 if gain_speed < -0.2 else 0.0
        score += reverse_score * self.sell_conditions.get('gain_reverse', 0.25)
        
        # 3. 因子警告
        factor_score = self._calculate_factor_sell_score(factor_values)
        score += factor_score * self.sell_conditions.get('factor_warn', 0.25)
        
        # 4. 衰竭信号
        exhaustion = factor_values.get('ExhaustionCounter', 0.0)
        exhaustion_score = min(1.0, max(0.0, exhaustion / 2.0)) if exhaustion > 0 else 0.0
        score += exhaustion_score * self.sell_conditions.get('exhaustion', 0.20)
        
        return min(1.0, max(0.0, score))
    
    def _calculate_factor_buy_score(self, factor_values: Dict[str, float]) -> float:
        """计算因子买入评分"""
        if not factor_values:
            return 0.0
        
        # 正向因子（值越高越好买）
        positive_factors = [
            'PulseIntensity', 'VolumeImpulse', 'OFI', 'BigOrderInflow',
            'FollowStrength', 'Momentum', 'PriceBreakout', 'TickDirection',
            'TradeSizeCluster', 'DepthImbalance', 'TradeImbalance'
        ]
        
        scores = []
        for factor in self.config.factors:
            if factor in factor_values:
                value = factor_values[factor]
                if factor in positive_factors:
                    # 正向因子：Z-score > 0 加分
                    scores.append(min(1.0, max(0.0, (value + 1) / 2)))
                else:
                    # 负向因子（如ChaseRisk）：Z-score < 0 加分
                    scores.append(min(1.0, max(0.0, (1 - value) / 2)))
        
        return np.mean(scores) if scores else 0.0
    
    def _calculate_factor_sell_score(self, factor_values: Dict[str, float]) -> float:
        """计算因子卖出评分"""
        if not factor_values:
            return 0.0
        
        # 负向因子（值越低越该卖）
        negative_factors = [
            'PulseIntensity', 'VolumeImpulse', 'OFI', 'BigOrderInflow',
            'FollowStrength', 'Momentum', 'TickDirection', 'DepthImbalance'
        ]
        
        # 风险因子（值越高越该卖）
        risk_factors = ['ChaseRisk', 'ExhaustionCounter', 'VPDivergence', 'BigOrderWithdraw']
        
        scores = []
        for factor in self.config.factors:
            if factor in factor_values:
                value = factor_values[factor]
                if factor in negative_factors:
                    # 负向因子：Z-score < 0 加分
                    scores.append(min(1.0, max(0.0, (1 - value) / 2)))
                elif factor in risk_factors:
                    # 风险因子：Z-score > 0 加分
                    scores.append(min(1.0, max(0.0, (value + 1) / 2)))
        
        return np.mean(scores) if scores else 0.0


class MultiIntervalSignalManager:
    """
    多区间信号管理器
    
    管理所有区间的信号计算
    """
    
    def __init__(self, configs: Optional[List[IntervalConfig]] = None,
                 params: Optional[Dict] = None):
        self.configs = configs or DEFAULT_INTERVAL_CONFIGS
        self.params = params or {}
        
        # 初始化各区间计算器
        self.calculators: Dict[str, IntervalSignalCalculator] = {}
        for config in self.configs:
            if config.enabled:
                interval_params = self.params.get(config.name, {})
                self.calculators[config.name] = IntervalSignalCalculator(config, interval_params)
    
    def update_all(self, data: pd.DataFrame, current_time: pd.Timestamp,
                   factor_values: Dict[str, float]) -> Dict[str, IntervalSignal]:
        """
        更新所有区间信号
        
        Args:
            data: 市场数据
            current_time: 当前时间
            factor_values: 当前因子值
            
        Returns:
            {区间名: IntervalSignal}
        """
        results = {}
        
        for name, calculator in self.calculators.items():
            try:
                signal = calculator.update(data, current_time, factor_values)
                results[name] = signal
            except Exception as e:
                logger.warning(f"区间 {name} 信号计算失败: {e}")
                results[name] = IntervalSignal(
                    interval_name=name,
                    timestamp=current_time
                )
        
        return results
    
    def reset_all(self):
        """重置所有区间"""
        for calculator in self.calculators.values():
            calculator.reset_window()
    
    def get_interval_weights(self, available_time_seconds: int) -> Dict[str, float]:
        """
        根据可用时间动态调整区间权重
        
        开盘初期只有短区间有数据，权重需要重新分配
        
        Args:
            available_time_seconds: 开盘后经过的秒数
            
        Returns:
            {区间名: 权重}
        """
        weights = {}
        total_weight = 0.0
        
        for config in self.configs:
            if not config.enabled:
                continue
            
            # 只有当可用时间超过区间时长时才启用
            if available_time_seconds >= config.duration_seconds:
                weights[config.name] = config.weight
                total_weight += config.weight
            else:
                weights[config.name] = 0.0
        
        # 归一化权重
        if total_weight > 0:
            for name in weights:
                weights[name] /= total_weight
        
        return weights


if __name__ == '__main__':
    print("区间信号模块测试")
    
    # 创建测试数据
    n = 200
    np.random.seed(42)
    
    test_data = pd.DataFrame({
        'timestamp': pd.date_range('2025-01-01 09:30:00', periods=n, freq='1s'),
        'trade_price': 100 + np.cumsum(np.random.randn(n) * 0.05),
        'trade_quantity': np.random.randint(100, 5000, n),
    })
    
    # 模拟因子值
    factor_values = {
        'PulseIntensity': 0.5,
        'VolumeImpulse': 0.3,
        'OFI': 0.8,
        'Acceleration': 0.2,
        'Momentum': 0.4,
    }
    
    # 测试单区间计算
    config = DEFAULT_INTERVAL_CONFIGS[0]  # T1
    calculator = IntervalSignalCalculator(config)
    
    current_time = test_data['timestamp'].iloc[-1]
    signal = calculator.update(test_data, current_time, factor_values)
    
    print(f"\n区间 {signal.interval_name} 信号:")
    print(f"  买入评分: {signal.buy_score:.3f}")
    print(f"  卖出评分: {signal.sell_score:.3f}")
    print(f"  信号类型: {signal.signal_type.name}")
    print(f"  指标: {signal.metrics}")
    
    # 测试多区间管理器
    manager = MultiIntervalSignalManager()
    all_signals = manager.update_all(test_data, current_time, factor_values)
    
    print("\n所有区间信号:")
    for name, sig in all_signals.items():
        print(f"  {name}: buy={sig.buy_score:.3f}, sell={sig.sell_score:.3f}, signal={sig.signal_type.name}")
    
    # 测试动态权重
    weights_30s = manager.get_interval_weights(30)
    weights_5m = manager.get_interval_weights(300)
    weights_1h = manager.get_interval_weights(3600)
    
    print("\n动态权重:")
    print(f"  30秒后: {weights_30s}")
    print(f"  5分钟后: {weights_5m}")
    print(f"  1小时后: {weights_1h}")
    
    print("\n测试完成！")

