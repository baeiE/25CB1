#!/usr/bin/env python
# coding: utf-8
"""
拉升专用因子（重构版）

重构目标：
- PulseIntensity：从0/1二值改为连续强度值
- VolumeImpulse：对数量比的滚动Z-score
- ExhaustionCounter：改为连续的衰竭程度指标

输出值域目标：约 [-3, +3]
"""
import pandas as pd
import numpy as np
from typing import Optional, Dict
from .base import Factor, VolumeFactor, PriceFactor, OrderFlowFactor, CompositeFactor
import logging

logger = logging.getLogger(__name__)


class PulseIntensityFactor(VolumeFactor):
    """
    脉冲强度因子（重构版）
    
    改进：从0/1二值改为连续强度值
    - 计算大单的连续程度和金额规模
    - 输出滚动Z-score
    
    输出：值域约[-3, +3]
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("PulseIntensity", params)
        self._apply_params()
    
    def _apply_params(self):
        """应用参数到实例属性"""
        self.threshold = self.params.get('threshold_amount', 300000)  # 降低阈值
        self.interval = self.params.get('interval_sec', 3)  # 放宽间隔
        self.window = self.params.get('window', 30)  # 滚动窗口
        self.zscore_window = self.params.get('zscore_window', 60)
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        return ['L2']
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算脉冲强度（重构版）
        
        新逻辑：
        1. 计算每笔成交的"脉冲贡献"= 成交金额 / 阈值
        2. 对大单成交的贡献加权
        3. 计算滚动窗口内的累积脉冲强度
        4. 滚动Z-score标准化
        
        输出：值域约[-3, +3]，正值表示脉冲强
        """
        # 兼容不同列名
        price_col = 'l2_price' if 'l2_price' in data.columns else 'price'
        volume_col = 'l2_volume' if 'l2_volume' in data.columns else 'volume'
        timestamp_col = 'timestamp' if 'timestamp' in data.columns else None
        
        required_cols = [price_col, volume_col]
        if not self.validate_data(data, required_cols):
            return pd.Series(dtype=float, index=data.index)
        
        if len(data) < 5:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        df = data.copy()
        
        # 处理时间索引
        if timestamp_col and timestamp_col in df.columns:
            df = df.set_index(timestamp_col)
        elif not isinstance(df.index, pd.DatetimeIndex):
            # 如果没有时间索引，使用简单窗口
            df['amount'] = df[price_col] * df[volume_col]
            df['pulse_contrib'] = (df['amount'] / self.threshold).clip(0, 5)
            pulse_sum = df['pulse_contrib'].rolling(window=self.window, min_periods=1).sum()
            result = self.rolling_zscore(pulse_sum, window=self.zscore_window, clip_std=3.0)
            result.name = self.name
            return result
        
        df = df.sort_index()
        
        # 计算每笔成交金额
        df['amount'] = df[price_col] * df[volume_col]
        
        # 脉冲贡献：成交金额/阈值，大单贡献更大
        df['pulse_contrib'] = (df['amount'] / self.threshold).clip(0, 5)
        
        # 额外奖励：如果是大单，贡献翻倍
        df['is_big'] = (df['amount'] >= self.threshold).astype(float)
        df['pulse_contrib'] = df['pulse_contrib'] * (1 + df['is_big'])
        
        # 滚动窗口累积
        pulse_sum = df['pulse_contrib'].rolling(f'{self.window}S', min_periods=1).sum()
        
        # 对数变换减少偏态
        pulse_log = np.log1p(pulse_sum)
        
        # 滚动Z-score
        result = self.rolling_zscore(pulse_log, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return 5


class ExhaustionCounterFactor(CompositeFactor):
    """
    衰竭计数器因子（重构版）
    
    改进：从离散计数改为连续衰竭程度指标
    
    衰竭特征：
    1. 价格创新高但量能萎缩
    2. 涨幅收窄
    3. 大单减少
    
    输出：值域约[-3, +3]，正值表示衰竭程度高
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("ExhaustionCounter", params)
        self._apply_params()
    
    def _apply_params(self):
        """应用参数到实例属性"""
        self.window = self.params.get('window_seconds', 30)
        self.zscore_window = self.params.get('zscore_window', 60)
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        return ['L10', 'L2', 'L1']
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算衰竭程度（重构版）
        
        新逻辑：
        1. 计算价格动量（是否还在上涨）
        2. 计算量能动量（是否在萎缩）
        3. 衰竭度 = 价格动量正 + 量能动量负 的组合
        4. 滚动Z-score标准化
        
        输出：值域约[-3, +3]，正值表示衰竭
        """
        required_cols = ['timestamp', 'price', 'volume']
        if not self.validate_data(data, required_cols):
            return pd.Series(dtype=float, index=data.index)
        
        if len(data) < 10:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        
        df = df.sort_index()
        
        # 重采样到固定窗口
        try:
            resampled = df.resample(f'{self.window}S').agg({
                'price': ['first', 'last', 'max'],
                'volume': 'sum'
            }).dropna()
            
            if len(resampled) < 3:
                return pd.Series(0.0, index=data.index, name=self.name)
            
            resampled.columns = ['open', 'close', 'high', 'volume']
        except Exception as e:
            logger.warning(f"ExhaustionCounter resample failed: {e}")
            return pd.Series(0.0, index=data.index, name=self.name)
        
        # 价格动量：是否在上涨
        price_momentum = (resampled['close'] - resampled['open']) / resampled['open']
        
        # 量能动量：成交量变化率
        volume_momentum = resampled['volume'].pct_change()
        
        # 是否创新高
        rolling_high = resampled['high'].rolling(3, min_periods=1).max()
        is_near_high = (resampled['close'] >= rolling_high * 0.99).astype(float)
        
        # 衰竭度 = 价格在高位 + 量能萎缩
        # 正价格动量 + 负量能动量 = 衰竭
        exhaustion_raw = is_near_high * (price_momentum.clip(0, None) - volume_momentum.clip(None, 0))
        
        # 滚动Z-score
        exhaustion_zscore = self.rolling_zscore(exhaustion_raw, window=min(20, len(exhaustion_raw)), clip_std=3.0)
        
        # 映射回原始时间
        result = pd.Series(index=df.index, dtype=float)
        for i, (ts, val) in enumerate(exhaustion_zscore.items()):
            if i < len(resampled) - 1:
                next_ts = resampled.index[i + 1]
                mask = (df.index >= ts) & (df.index < next_ts)
            else:
                mask = df.index >= ts
            result.loc[mask] = val
        
        result = result.fillna(0)
        result.index = data.index
        result.name = self.name
        
        return result
    
    def get_min_periods(self) -> int:
        return 10


class VolumeImpulseFactor(VolumeFactor):
    """
    量能脉冲因子（重构版）
    
    当前窗口量能 / 历史基准量能
    输出：滚动Z-score，值域约[-3, +3]
    """
    
    def __init__(self, window_sec: int = 10, baseline_sec: int = 300,
                 zscore_window: int = 60):
        super().__init__("VolumeImpulse", {
            'window_sec': window_sec,
            'baseline_sec': baseline_sec,
            'zscore_window': zscore_window
        })
        self.window = window_sec
        self.baseline = baseline_sec
        self.zscore_window = zscore_window
    
    def get_required_sources(self) -> list:
        return ['L2']
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算量能脉冲（重构版）
        
        公式：
        1. 短期量能 / 长期平均量能
        2. 对数变换减少偏态
        3. 滚动Z-score
        
        输出：值域约[-3, +3]
        """
        required_cols = ['timestamp', 'volume']
        if not self.validate_data(data, required_cols):
            return pd.Series(dtype=float, index=data.index)
        
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        
        df = df.sort_index()
        
        # 短期量能
        current_vol = df['volume'].rolling(f'{self.window}S').sum()
        
        # 长期基准量能
        baseline_vol = df['volume'].rolling(f'{self.baseline}S').mean()
        
        # 量能倍数
        impulse = self.safe_divide(current_vol, baseline_vol * self.window + 1e-9, fill_value=1.0)
        
        # 对数变换
        impulse_log = np.log1p(impulse - 1)  # impulse=1时，log=0
        
        # 滚动Z-score
        result = self.rolling_zscore(impulse_log, window=self.zscore_window, clip_std=3.0)
        
        result.index = data.index
        result.name = self.name
        
        return result
    
    def get_min_periods(self) -> int:
        return int(self.baseline / 2)


class OrderFlowDivergenceFactor(OrderFlowFactor):
    """
    订单流背离因子（重构版）
    
    买盘厚度变化与价格变化的背离度
    输出：滚动Z-score，值域约[-3, +3]
    """
    
    def __init__(self, window: int = 20, zscore_window: int = 60):
        super().__init__("OrderFlowDiverge", {
            'window': window,
            'zscore_window': zscore_window
        })
        self.window = window
        self.zscore_window = zscore_window
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算订单流背离（重构版）
        
        需要L10数据：买一档quantity和价格
        
        输出：值域约[-3, +3]
        """
        required_cols = ['timestamp', 'price']
        if not self.validate_data(data, required_cols):
            return pd.Series(dtype=float, index=data.index)
        
        # 如果没有买一档数据，返回0
        if 'bid_quantity_1' not in data.columns:
            logger.debug(f"{self.name}: 缺少L10数据，返回0")
            return pd.Series(0.0, index=data.index, name=self.name)
        
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        
        df = df.sort_index()
        
        # 价格变化率
        price_change = df['price'].pct_change(self.window)
        
        # 买盘厚度变化率
        bid_change = df['bid_quantity_1'].pct_change(self.window)
        
        # 背离度 = 价格上涨幅度 - 买盘变化幅度
        # 价格涨但买盘减 -> 正值（背离）
        divergence_raw = price_change - bid_change
        
        # 滚动Z-score
        result = self.rolling_zscore(divergence_raw, window=self.zscore_window, clip_std=3.0)
        
        result = result.fillna(0)
        result.index = data.index
        result.name = self.name
        
        return result
    
    def get_min_periods(self) -> int:
        return self.window + 1


class OrderEatingSpeedFactor(OrderFlowFactor):
    """
    吃单速度因子（重构版）
    
    单位时间内的成交速度
    输出：滚动Z-score，值域约[-3, +3]
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("OrderEatingSpeed", params)
        self._apply_params()
    
    def _apply_params(self):
        self.window = self.params.get('window', 10)
        self.zscore_window = self.params.get('zscore_window', 60)
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        return ['L2', 'L1']
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算吃单速度（重构版）
        
        公式：
        1. 计算单位时间成交笔数
        2. 对数变换
        3. 滚动Z-score
        
        输出：值域约[-3, +3]
        """
        if not self.validate_data(data, ['volume']):
            return pd.Series(dtype=float, index=data.index)
        
        # 成交笔数（每行代表一笔成交）
        trade_count = pd.Series(1, index=data.index)
        
        # 滚动窗口内的成交笔数
        rolling_count = trade_count.rolling(window=self.window, min_periods=1).sum()
        
        # 对数变换
        speed_log = np.log1p(rolling_count)
        
        # 滚动Z-score
        result = self.rolling_zscore(speed_log, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return self.window


class OrderWallStabilityFactor(OrderFlowFactor):
    """
    订单墙稳定性因子（重构版）
    
    买卖档位的稳定程度
    输出：滚动Z-score，值域约[-3, +3]
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("OrderWallStability", params)
        self._apply_params()
    
    def _apply_params(self):
        self.window = self.params.get('window', 20)
        self.zscore_window = self.params.get('zscore_window', 60)
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        return ['L10', 'L1']
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算订单墙稳定性（重构版）
        
        使用价格波动率的倒数作为稳定性指标
        
        输出：值域约[-3, +3]，正值表示稳定
        """
        if not self.validate_data(data, ['price']):
            return pd.Series(dtype=float, index=data.index)
        
        # 价格波动率
        price_std = data['price'].rolling(window=self.window).std()
        price_mean = data['price'].rolling(window=self.window).mean()
        
        # 变异系数（波动率/均值）
        cv = self.safe_divide(price_std, price_mean, fill_value=0.01)
        
        # 稳定性 = 波动率的倒数（对数变换）
        stability = -np.log1p(cv * 100)  # 波动越大，稳定性越低（负值）
        
        # 滚动Z-score
        result = self.rolling_zscore(stability, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return self.window


class BigOrderWithdrawFactor(OrderFlowFactor):
    """
    大单撤单因子（重构版）
    
    模拟大单撤单行为（由于没有真实撤单数据）
    使用成交量的突然减少作为代理
    
    输出：滚动Z-score，值域约[-3, +3]
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("BigOrderWithdraw", params)
        self._apply_params()
    
    def _apply_params(self):
        self.window = self.params.get('window', 10)
        self.zscore_window = self.params.get('zscore_window', 60)
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        return ['L2', 'L10']
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算大单撤单代理指标（重构版）
        
        使用成交量的负向变化作为撤单的代理
        
        输出：值域约[-3, +3]
        """
        if not self.validate_data(data, ['volume']):
            return pd.Series(dtype=float, index=data.index)
        
        # 成交量变化率
        volume_change = data['volume'].pct_change(self.window)
        
        # 只关注负向变化（成交量减少 -> 可能撤单）
        withdraw_signal = (-volume_change).clip(lower=0)
        
        # 滚动Z-score
        result = self.rolling_zscore(withdraw_signal, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return self.window + 1


class FollowStrengthFactor(CompositeFactor):
    """
    跟随强度因子（重构版）
    
    衡量市场跟随主力的程度
    输出：滚动Z-score，值域约[-3, +3]
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("FollowStrength", params)
        self._apply_params()
    
    def _apply_params(self):
        self.window = self.params.get('window', 20)
        self.zscore_window = self.params.get('zscore_window', 60)
        self.enabled = self.params.get('enabled', True)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算跟随强度（重构版）
        
        公式：量价同向变化的程度
        
        输出：值域约[-3, +3]
        """
        if not self.validate_data(data, ['price', 'volume']):
            return pd.Series(dtype=float, index=data.index)
        
        # 价格变化
        price_change = data['price'].pct_change()
        # 成交量变化
        volume_change = data['volume'].pct_change()
        
        # 滚动相关系数（量价同向）
        follow_strength = price_change.rolling(window=self.window).corr(volume_change)
        
        # 滚动Z-score
        result = self.rolling_zscore(follow_strength, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return self.window


class ChaseRiskFactor(CompositeFactor):
    """
    追涨风险因子（重构版）
    
    衡量当前追涨的风险程度
    输出：滚动Z-score，值域约[-3, +3]
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("ChaseRisk", params)
        self._apply_params()
    
    def _apply_params(self):
        self.window = self.params.get('window', 20)
        self.zscore_window = self.params.get('zscore_window', 60)
        self.enabled = self.params.get('enabled', True)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算追涨风险（重构版）
        
        风险指标 = 已涨幅度 * 量能萎缩程度
        
        输出：值域约[-3, +3]，正值表示风险高
        """
        if not self.validate_data(data, ['price', 'volume']):
            return pd.Series(dtype=float, index=data.index)
        
        # 累计涨幅
        price_change = data['price'].pct_change(self.window)
        
        # 量能变化（负值表示萎缩）
        volume_change = data['volume'].pct_change(self.window)
        
        # 追涨风险 = 涨幅大 + 量能萎缩
        # 涨幅为正时，量能萎缩增加风险
        chase_risk = price_change.clip(lower=0) * (-volume_change).clip(lower=0)
        
        # 滚动Z-score
        result = self.rolling_zscore(chase_risk, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return self.window
