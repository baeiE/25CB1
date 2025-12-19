#!/usr/bin/env python
# coding: utf-8
"""
多周期趋势追踪因子

实现1分钟、5分钟、15分钟等多时间周期的趋势分析，
包括涨幅、回落幅度、趋势强度等指标，支持多周期映证。

作者: AI助手
日期: 2025-11-29
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Optional, Dict, Tuple
from dataclasses import dataclass
from .base import Factor

import logging
logger = logging.getLogger(__name__)


@dataclass
class TrendState:
    """单周期趋势状态"""
    period: str              # '40s', '90s', '1m', '5m', '15m', '30m', '1h'
    current_price: float     # 当前价格
    period_high: float       # 周期最高价
    period_low: float        # 周期最低价
    period_start: float      # 周期起始价
    surge_pct: float         # 涨幅百分比
    pullback_pct: float      # 回落百分比
    trend_strength: float    # 趋势强度
    is_active: bool          # 是否处于上涨趋势
    
    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            'period': self.period,
            'current_price': self.current_price,
            'period_high': self.period_high,
            'period_low': self.period_low,
            'period_start': self.period_start,
            'surge_pct': self.surge_pct,
            'pullback_pct': self.pullback_pct,
            'trend_strength': self.trend_strength,
            'is_active': self.is_active
        }


@dataclass
class LayerState:
    """层级趋势状态"""
    layer_name: str                      # 'micro', 'meso', 'macro'
    active_count: int                    # 活跃趋势数量
    total_count: int                     # 总趋势数量
    weighted_score: float                # 加权得分
    direction: str                       # 'UP', 'DOWN', 'NEUTRAL'
    pullback_pct: float                 # 平均回落百分比
    trend_states: Dict[str, TrendState]  # 各周期趋势状态
    
    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            'layer_name': self.layer_name,
            'active_count': self.active_count,
            'total_count': self.total_count,
            'weighted_score': self.weighted_score,
            'direction': self.direction,
            'pullback_pct': self.pullback_pct,
            'trend_states': {k: v.to_dict() for k, v in self.trend_states.items()}
        }


class MultiTimeframeTrendFactor(Factor):
    """
    多时间周期趋势因子基类
    
    提供通用的趋势计算方法，支持不同时间周期
    """
    
    def __init__(self, name: str, params: Optional[Dict] = None):
        super().__init__(name, params or {})
        self.category = 'trend'
        
        # 默认参数
        self.period_seconds = self.params.get('period_seconds', 60)  # 周期长度（秒）
        self.surge_threshold = self.params.get('surge_threshold', 0.005)  # 启动涨幅
        self.hold_tolerance = self.params.get('hold_tolerance', 0.002)  # 持有容忍回落
        self.stop_loss = self.params.get('stop_loss', 0.003)  # 止损回落
        self.enabled = self.params.get('enabled', True)
    
    def calculate_trend_state(
        self, 
        data: pd.DataFrame,
        current_idx: int
    ) -> Optional[TrendState]:
        """
        计算单个时间点的趋势状态
        
        Args:
            data: 价格数据DataFrame，必须包含 'price' 和 'timestamp' 列
            current_idx: 当前索引位置
            
        Returns:
            TrendState对象，如果数据不足则返回None
        """
        if not self.validate_data(data, ['price', 'timestamp']):
            return None
        
        # 确保timestamp为索引
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        
        df = df.sort_index()
        
        if current_idx >= len(df):
            return None
        
        current_time = df.index[current_idx]
        current_price = float(df.iloc[current_idx]['price'])
        
        # 计算周期起始时间
        period_start_time = current_time - timedelta(seconds=self.period_seconds)
        
        # 获取周期内数据
        period_data = df[
            (df.index >= period_start_time) & 
            (df.index <= current_time)
        ]
        
        if len(period_data) < 2:
            return None
        
        # 计算周期统计
        period_high = float(period_data['price'].max())
        period_low = float(period_data['price'].min())
        period_start_price = float(period_data.iloc[0]['price'])
        
        # 防止除零
        if period_start_price <= 0 or period_high <= 0:
            return None
        
        # 计算涨幅（相对周期起始价）
        surge_pct = (current_price - period_start_price) / period_start_price
        
        # 计算回落幅度（相对周期最高价）
        pullback_pct = (period_high - current_price) / period_high
        
        # 计算趋势强度（涨幅 / 回落，避免除零）
        trend_strength = surge_pct / (pullback_pct + 0.0001)
        
        # 判断是否处于活跃上涨趋势
        is_active = (
            surge_pct >= self.surge_threshold and
            pullback_pct <= self.hold_tolerance
        )
        
        return TrendState(
            period=self.name,
            current_price=current_price,
            period_high=period_high,
            period_low=period_low,
            period_start=period_start_price,
            surge_pct=surge_pct,
            pullback_pct=pullback_pct,
            trend_strength=trend_strength,
            is_active=is_active
        )
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算趋势因子值序列
        
        Returns:
            pd.Series: 趋势强度值，值域约[-3, +3]
        """
        if not self.validate_data(data, ['price', 'timestamp']):
            return pd.Series(dtype=float)
        
        # 确保timestamp为索引
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        
        df = df.sort_index()
        
        # 计算每个时间点的趋势强度
        trend_strengths = []
        
        for i in range(len(df)):
            trend_state = self.calculate_trend_state(data, i)
            if trend_state is not None:
                trend_strengths.append(trend_state.trend_strength)
            else:
                trend_strengths.append(np.nan)
        
        result = pd.Series(trend_strengths, index=df.index)
        
        # Z-score标准化
        result = self.rolling_zscore(result, window=60, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        """最小数据点数"""
        return max(10, int(self.period_seconds / 2))


class TrendFactor_1m(MultiTimeframeTrendFactor):
    """
    1分钟周期趋势因子
    
    用于捕捉快速拉升和短线交易机会
    
    参数：
    - 周期: 60秒
    - 启动涨幅: 0.5%
    - 持有容忍回落: 0.2%
    - 止损回落: 0.3%
    """
    
    def __init__(self, params: Optional[Dict] = None):
        default_params = {
            'period_seconds': 60,
            'surge_threshold': 0.005,   # 0.5%
            'hold_tolerance': 0.002,    # 0.2%
            'stop_loss': 0.003          # 0.3%
        }
        if params:
            default_params.update(params)
        
        super().__init__("Trend_1m", default_params)


class TrendFactor_5m(MultiTimeframeTrendFactor):
    """
    5分钟周期趋势因子
    
    用于确认中期趋势，过滤短期噪音
    
    参数：
    - 周期: 300秒
    - 启动涨幅: 1.0%
    - 持有容忍回落: 0.5%
    - 止损回落: 0.8%
    """
    
    def __init__(self, params: Optional[Dict] = None):
        default_params = {
            'period_seconds': 300,
            'surge_threshold': 0.010,   # 1.0%
            'hold_tolerance': 0.005,    # 0.5%
            'stop_loss': 0.008          # 0.8%
        }
        if params:
            default_params.update(params)
        
        super().__init__("Trend_5m", default_params)


class TrendFactor_15m(MultiTimeframeTrendFactor):
    """
    15分钟周期趋势因子
    
    用于验证长期方向，确认趋势持续性
    
    参数：
    - 周期: 900秒
    - 启动涨幅: 2.0%
    - 持有容忍回落: 1.0%
    - 止损回落: 1.5%
    """
    
    def __init__(self, params: Optional[Dict] = None):
        default_params = {
            'period_seconds': 900,
            'surge_threshold': 0.020,   # 2.0%
            'hold_tolerance': 0.010,    # 1.0%
            'stop_loss': 0.015          # 1.5%
        }
        if params:
            default_params.update(params)
        
        super().__init__("Trend_15m", default_params)


class PullbackFactor_1m(MultiTimeframeTrendFactor):
    """
    1分钟回落幅度因子
    
    输出当前价格相对1分钟最高点的回落幅度
    """
    
    def __init__(self, params: Optional[Dict] = None):
        default_params = {'period_seconds': 60}
        if params:
            default_params.update(params)
        super().__init__("Pullback_1m", default_params)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算回落幅度"""
        if not self.validate_data(data, ['price', 'timestamp']):
            return pd.Series(dtype=float)
        
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        
        df = df.sort_index()
        
        pullbacks = []
        for i in range(len(df)):
            trend_state = self.calculate_trend_state(data, i)
            if trend_state is not None:
                pullbacks.append(trend_state.pullback_pct * 100)  # 转为百分比
            else:
                pullbacks.append(np.nan)
        
        result = pd.Series(pullbacks, index=df.index)
        result.name = self.name
        return result


class PullbackFactor_5m(PullbackFactor_1m):
    """5分钟回落幅度因子"""
    
    def __init__(self, params: Optional[Dict] = None):
        default_params = {'period_seconds': 300}
        if params:
            default_params.update(params)
        super().__init__(default_params)
        self.name = "Pullback_5m"


class PullbackFactor_15m(PullbackFactor_1m):
    """15分钟回落幅度因子"""
    
    def __init__(self, params: Optional[Dict] = None):
        default_params = {'period_seconds': 900}
        if params:
            default_params.update(params)
        super().__init__(default_params)
        self.name = "Pullback_15m"


class TrendConfirmationFactor(Factor):
    """
    多周期趋势映证因子
    
    综合1分钟、5分钟、15分钟三个周期的趋势状态，
    计算映证得分，用于生成高质量交易信号。
    
    输出：
    - 映证得分: 0-1，越高表示多周期趋势越一致
    - 值域约[-3, +3]经过Z-score标准化
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("TrendConfirmation", params or {})
        self.category = 'trend'
        
        # 子因子实例
        self.trend_1m = TrendFactor_1m()
        self.trend_5m = TrendFactor_5m()
        self.trend_15m = TrendFactor_15m()
        
        # 映证权重
        self.weight_1m = self.params.get('weight_1m', 0.3)
        self.weight_5m = self.params.get('weight_5m', 0.4)
        self.weight_15m = self.params.get('weight_15m', 0.3)
    
    def calculate_confirmation_score(
        self,
        data: pd.DataFrame,
        current_idx: int
    ) -> float:
        """
        计算单个时间点的映证得分
        
        Returns:
            0-1之间的映证得分
        """
        # 获取各周期趋势状态
        state_1m = self.trend_1m.calculate_trend_state(data, current_idx)
        state_5m = self.trend_5m.calculate_trend_state(data, current_idx)
        state_15m = self.trend_15m.calculate_trend_state(data, current_idx)
        
        if not all([state_1m, state_5m, state_15m]):
            return 0.0
        
        # 计算各周期得分（0-1）
        def normalize_score(state: TrendState) -> float:
            """将趋势强度归一化到0-1"""
            if not state.is_active:
                return 0.0
            # 使用sigmoid函数平滑映射
            return 1 / (1 + np.exp(-state.trend_strength))
        
        score_1m = normalize_score(state_1m)
        score_5m = normalize_score(state_5m)
        score_15m = normalize_score(state_15m)
        
        # 加权平均
        composite_score = (
            score_1m * self.weight_1m +
            score_5m * self.weight_5m +
            score_15m * self.weight_15m
        )
        
        return composite_score
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算映证得分序列
        
        Returns:
            pd.Series: 映证得分，值域约[-3, +3]
        """
        if not self.validate_data(data, ['price', 'timestamp']):
            return pd.Series(dtype=float)
        
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        
        df = df.sort_index()
        
        # 计算每个时间点的映证得分
        scores = []
        for i in range(len(df)):
            score = self.calculate_confirmation_score(data, i)
            scores.append(score)
        
        result = pd.Series(scores, index=df.index)
        
        # Z-score标准化
        result = self.rolling_zscore(result, window=60, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_signal_strength(
        self,
        data: pd.DataFrame,
        current_idx: int
    ) -> Dict[str, any]:
        """
        获取详细的信号强度分析
        
        Returns:
            {
                'composite_score': float,  # 映证得分
                'active_trends': int,      # 活跃趋势数量
                'signal_type': str,        # BUY/HOLD/SELL
                'confidence': float,       # 信号置信度
                'details': {
                    '1m': dict,
                    '5m': dict,
                    '15m': dict
                }
            }
        """
        state_1m = self.trend_1m.calculate_trend_state(data, current_idx)
        state_5m = self.trend_5m.calculate_trend_state(data, current_idx)
        state_15m = self.trend_15m.calculate_trend_state(data, current_idx)
        
        if not all([state_1m, state_5m, state_15m]):
            return {
                'composite_score': 0.0,
                'active_trends': 0,
                'signal_type': 'HOLD',
                'confidence': 0.0,
                'details': {}
            }
        
        # 映证得分
        composite_score = self.calculate_confirmation_score(data, current_idx)
        
        # 活跃趋势数量
        active_trends = sum([
            state_1m.is_active,
            state_5m.is_active,
            state_15m.is_active
        ])
        
        # 判定信号类型
        signal_type = 'HOLD'
        confidence = 0.0
        
        if composite_score >= 0.7 and active_trends >= 2:
            signal_type = 'BUY'
            confidence = composite_score
        elif composite_score < 0.3 or active_trends == 0:
            signal_type = 'SELL'
            confidence = 1.0 - composite_score
        
        return {
            'composite_score': composite_score,
            'active_trends': active_trends,
            'signal_type': signal_type,
            'confidence': confidence,
            'details': {
                '1m': state_1m.to_dict(),
                '5m': state_5m.to_dict(),
                '15m': state_15m.to_dict()
            }
        }
    
    def get_min_periods(self) -> int:
        """最小数据点数（需要15分钟数据）"""
        return 900  # 15分钟


# ============ 扩展时间区间因子 ============

class TrendFactor_40s(MultiTimeframeTrendFactor):
    """
    40秒周期趋势因子（微观层）
    
    用于捕捉极短线瞬时冲击
    
    参数：
    - 周期: 40秒
    - 启动涨幅: 0.3%
    - 持有容忍回落: 0.1%
    - 止损回落: 0.2%
    """
    def __init__(self, params: Optional[Dict] = None):
        default_params = {
            'period_seconds': 40,
            'surge_threshold': 0.003,
            'hold_tolerance': 0.001,
            'stop_loss': 0.002
        }
        if params:
            default_params.update(params)
        super().__init__('Trend_40s', default_params)


class TrendFactor_90s(MultiTimeframeTrendFactor):
    """
    90秒周期趋势因子（微观层）
    
    用于捕捉快速拉升波段
    
    参数：
    - 周期: 90秒
    - 启动涨幅: 0.4%
    - 持有容忍回落: 0.15%
    - 止损回落: 0.25%
    """
    def __init__(self, params: Optional[Dict] = None):
        default_params = {
            'period_seconds': 90,
            'surge_threshold': 0.004,
            'hold_tolerance': 0.0015,
            'stop_loss': 0.0025
        }
        if params:
            default_params.update(params)
        super().__init__('Trend_90s', default_params)


class TrendFactor_30m(MultiTimeframeTrendFactor):
    """
    30分钟周期趋势因子（宏观层）
    
    用于确认中期趋势方向
    
    参数：
    - 周期: 1800秒（30分钟）
    - 启动涨幅: 3.0%
    - 持有容忍回落: 1.5%
    - 止损回落: 2.0%
    """
    def __init__(self, params: Optional[Dict] = None):
        default_params = {
            'period_seconds': 1800,
            'surge_threshold': 0.030,
            'hold_tolerance': 0.015,
            'stop_loss': 0.020
        }
        if params:
            default_params.update(params)
        super().__init__('Trend_30m', default_params)


class TrendFactor_1h(MultiTimeframeTrendFactor):
    """
    1小时周期趋势因子（宏观层）
    
    用于把握大级别趋势方向
    
    参数：
    - 周期: 3600秒（1小时）
    - 启动涨幅: 4.0%
    - 持有容忍回落: 2.0%
    - 止损回落: 3.0%
    """
    def __init__(self, params: Optional[Dict] = None):
        default_params = {
            'period_seconds': 3600,
            'surge_threshold': 0.040,
            'hold_tolerance': 0.020,
            'stop_loss': 0.030
        }
        if params:
            default_params.update(params)
        super().__init__('Trend_1h', default_params)


# ============ 扩展回落因子 ============

class PullbackFactor_40s(MultiTimeframeTrendFactor):
    """40秒周期回落因子"""
    def __init__(self, params: Optional[Dict] = None):
        default_params = {'period_seconds': 40}
        if params:
            default_params.update(params)
        super().__init__('Pullback_40s', default_params)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """返回回落幅度序列"""
        if not self.validate_data(data, ['price', 'timestamp']):
            return pd.Series(dtype=float)
        
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        df = df.sort_index()
        
        pullbacks = []
        for i in range(len(df)):
            state = self.calculate_trend_state(data, i)
            if state:
                pullbacks.append(state.pullback_pct)
            else:
                pullbacks.append(np.nan)
        
        result = pd.Series(pullbacks, index=df.index)
        result = self.rolling_zscore(result, window=60, clip_std=3.0)
        result.name = self.name
        return result


class PullbackFactor_90s(MultiTimeframeTrendFactor):
    """90秒周期回落因子"""
    def __init__(self, params: Optional[Dict] = None):
        default_params = {'period_seconds': 90}
        if params:
            default_params.update(params)
        super().__init__('Pullback_90s', default_params)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        if not self.validate_data(data, ['price', 'timestamp']):
            return pd.Series(dtype=float)
        
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        df = df.sort_index()
        
        pullbacks = []
        for i in range(len(df)):
            state = self.calculate_trend_state(data, i)
            if state:
                pullbacks.append(state.pullback_pct)
            else:
                pullbacks.append(np.nan)
        
        result = pd.Series(pullbacks, index=df.index)
        result = self.rolling_zscore(result, window=60, clip_std=3.0)
        result.name = self.name
        return result


class PullbackFactor_30m(MultiTimeframeTrendFactor):
    """30分钟周期回落因子"""
    def __init__(self, params: Optional[Dict] = None):
        default_params = {'period_seconds': 1800}
        if params:
            default_params.update(params)
        super().__init__('Pullback_30m', default_params)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        if not self.validate_data(data, ['price', 'timestamp']):
            return pd.Series(dtype=float)
        
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        df = df.sort_index()
        
        pullbacks = []
        for i in range(len(df)):
            state = self.calculate_trend_state(data, i)
            if state:
                pullbacks.append(state.pullback_pct)
            else:
                pullbacks.append(np.nan)
        
        result = pd.Series(pullbacks, index=df.index)
        result = self.rolling_zscore(result, window=60, clip_std=3.0)
        result.name = self.name
        return result


class PullbackFactor_1h(MultiTimeframeTrendFactor):
    """1小时周期回落因子"""
    def __init__(self, params: Optional[Dict] = None):
        default_params = {'period_seconds': 3600}
        if params:
            default_params.update(params)
        super().__init__('Pullback_1h', default_params)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        if not self.validate_data(data, ['price', 'timestamp']):
            return pd.Series(dtype=float)
        
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        df = df.sort_index()
        
        pullbacks = []
        for i in range(len(df)):
            state = self.calculate_trend_state(data, i)
            if state:
                pullbacks.append(state.pullback_pct)
            else:
                pullbacks.append(np.nan)
        
        result = pd.Series(pullbacks, index=df.index)
        result = self.rolling_zscore(result, window=60, clip_std=3.0)
        result.name = self.name
        return result


# ============ 层级联动因子 ============

class HierarchicalTrendFactor(Factor):
    """
    层级联动趋势因子
    
    三层金字塔架构：
    [微观层] 40s, 90s    → 快速响应，权重20%
    [中观层] 1m, 5m, 15m → 趋势确认，权重50%  
    [宏观层] 30m, 1h     → 方向验证，权重30%
    
    核心逻辑：
    - 计算各层的加权得分
    - 判断各层趋势方向
    - 生成层级联动信号
    """
    
    def __init__(self, params: Optional[Dict] = None):
        params = params or {}  # 确保 params 不为 None
        super().__init__('HierarchicalTrend', params)
        self.category = 'trend'
        
        # 初始化各时间区间因子
        self.trend_40s = TrendFactor_40s(params.get('Trend_40s', {}))
        self.trend_90s = TrendFactor_90s(params.get('Trend_90s', {}))
        self.trend_1m = TrendFactor_1m(params.get('Trend_1m', {}))
        self.trend_5m = TrendFactor_5m(params.get('Trend_5m', {}))
        self.trend_15m = TrendFactor_15m(params.get('Trend_15m', {}))
        self.trend_30m = TrendFactor_30m(params.get('Trend_30m', {}))
        self.trend_1h = TrendFactor_1h(params.get('Trend_1h', {}))
        
        # 层级权重配置
        layer_weights = params.get('layer_weights', {})
        self.micro_weight = layer_weights.get('micro', 0.20)  # 微观层
        self.meso_weight = layer_weights.get('meso', 0.50)   # 中观层
        self.macro_weight = layer_weights.get('macro', 0.30) # 宏观层
        
        # 各层内部权重
        micro_internal = params.get('micro_internal_weights', {})
        self.micro_40s_weight = micro_internal.get('40s', 0.5)
        self.micro_90s_weight = micro_internal.get('90s', 0.5)
        
        meso_internal = params.get('meso_internal_weights', {})
        self.meso_1m_weight = meso_internal.get('1m', 0.3)
        self.meso_5m_weight = meso_internal.get('5m', 0.4)
        self.meso_15m_weight = meso_internal.get('15m', 0.3)
        
        macro_internal = params.get('macro_internal_weights', {})
        self.macro_30m_weight = macro_internal.get('30m', 0.5)
        self.macro_1h_weight = macro_internal.get('1h', 0.5)
    
    def calculate_layer_state(
        self,
        data: pd.DataFrame,
        current_idx: int,
        layer: str
    ) -> Optional[LayerState]:
        """
        计算层级状态
        
        Args:
            data: 价格数据
            current_idx: 当前索引
            layer: 'micro', 'meso', 'macro'
        """
        if layer == 'micro':
            factors = [self.trend_40s, self.trend_90s]
            weights = [self.micro_40s_weight, self.micro_90s_weight]
            periods = ['40s', '90s']
        elif layer == 'meso':
            factors = [self.trend_1m, self.trend_5m, self.trend_15m]
            weights = [self.meso_1m_weight, self.meso_5m_weight, self.meso_15m_weight]
            periods = ['1m', '5m', '15m']
        elif layer == 'macro':
            factors = [self.trend_30m, self.trend_1h]
            weights = [self.macro_30m_weight, self.macro_1h_weight]
            periods = ['30m', '1h']
        else:
            return None
        
        # 计算各周期状态
        states = {}
        for factor, period in zip(factors, periods):
            state = factor.calculate_trend_state(data, current_idx)
            if state:
                states[period] = state
        
        if not states:
            return None
        
        # 计算层级统计
        active_count = sum(1 for s in states.values() if s.is_active)
        total_count = len(states)
        
        # 加权得分
        weighted_score = sum(
            (1.0 if states[p].is_active else 0.0) * w
            for p, w in zip(periods[:len(states)], weights[:len(states)])
        )
        
        # 平均回落
        avg_pullback = np.mean([s.pullback_pct for s in states.values()])
        
        # 判断方向
        if active_count >= total_count * 0.6:
            direction = 'UP'
        elif active_count <= total_count * 0.3:
            direction = 'DOWN'
        else:
            direction = 'NEUTRAL'
        
        return LayerState(
            layer_name=layer,
            active_count=active_count,
            total_count=total_count,
            weighted_score=weighted_score,
            direction=direction,
            pullback_pct=avg_pullback,
            trend_states=states
        )
    
    def calculate_hierarchical_score(
        self,
        data: pd.DataFrame,
        current_idx: int
    ) -> Tuple[float, Dict[str, LayerState]]:
        """
        计算层级联动得分
        
        Returns:
            (综合得分, {layer: LayerState})
        """
        # 计算各层状态
        micro_state = self.calculate_layer_state(data, current_idx, 'micro')
        meso_state = self.calculate_layer_state(data, current_idx, 'meso')
        macro_state = self.calculate_layer_state(data, current_idx, 'macro')
        
        layer_states = {}
        if micro_state:
            layer_states['micro'] = micro_state
        if meso_state:
            layer_states['meso'] = meso_state
        if macro_state:
            layer_states['macro'] = macro_state
        
        if not layer_states:
            return 0.0, {}
        
        # 计算综合得分
        total_score = 0.0
        if micro_state:
            total_score += micro_state.weighted_score * self.micro_weight
        if meso_state:
            total_score += meso_state.weighted_score * self.meso_weight
        if macro_state:
            total_score += macro_state.weighted_score * self.macro_weight
        
        return total_score, layer_states
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算层级联动因子值序列
        
        Returns:
            pd.Series: 层级得分，值域[0, 1]
        """
        if not self.validate_data(data, ['price', 'timestamp']):
            return pd.Series(dtype=float)
        
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        df = df.sort_index()
        
        scores = []
        for i in range(len(df)):
            score, _ = self.calculate_hierarchical_score(data, i)
            scores.append(score)
        
        result = pd.Series(scores, index=df.index)
        result.name = self.name
        return result
    
    def get_signal_strength(
        self,
        data: pd.DataFrame,
        current_idx: int
    ) -> Dict:
        """
        获取详细的层级信号分析
        
        Returns:
            {
                'hierarchical_score': float,
                'micro': LayerState.to_dict(),
                'meso': LayerState.to_dict(),
                'macro': LayerState.to_dict(),
                'signal_type': str,
                'confidence': float,
                'reason': str
            }
        """
        score, layer_states = self.calculate_hierarchical_score(data, current_idx)
        
        result = {
            'hierarchical_score': score,
            'layers': {k: v.to_dict() for k, v in layer_states.items()},
            'signal_type': 'HOLD',
            'confidence': 0.0,
            'reason': ''
        }
        
        # 判定信号类型
        micro = layer_states.get('micro')
        meso = layer_states.get('meso')
        macro = layer_states.get('macro')
        
        if micro and meso and macro:
            # STRONG_BUY: 三层共振
            if (micro.active_count >= 2 and 
                meso.active_count >= 2 and 
                macro.direction == 'UP' and
                score >= 0.8):
                result['signal_type'] = 'STRONG_BUY'
                result['confidence'] = score
                result['reason'] = '三层共振上涨'
            
            # BUY: 中观确认
            elif (meso.active_count >= 2 and
                  macro.direction != 'DOWN' and
                  score >= 0.6):
                result['signal_type'] = 'BUY'
                result['confidence'] = score
                result['reason'] = '中观趋势确立'
            
            # SELL: 止损或趋势反转
            elif (macro.direction == 'DOWN' or
                  score < 0.3 or
                  meso.pullback_pct > 0.010):
                result['signal_type'] = 'SELL'
                result['confidence'] = 1.0 - score
                result['reason'] = '趋势反转或止损'
            
            # HOLD: 保持现状
            else:
                result['signal_type'] = 'HOLD'
                result['confidence'] = score
                result['reason'] = '持有观望'
        
        return result
    
    def get_min_periods(self) -> int:
        """最小数据点数（需要1小时数据）"""
        return 3600
