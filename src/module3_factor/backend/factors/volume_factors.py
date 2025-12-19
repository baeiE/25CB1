#!/usr/bin/env python
# coding: utf-8
"""
量能类因子实现（重构版）

重构目标：
- BigOrderInflow：对数比率的滚动Z-score
- VolumeConcentration：变异系数的滚动Z-score
- VPDivergence：量价相关性的滚动Z-score

输出值域目标：约 [-3, +3]
"""
import pandas as pd
import numpy as np
from typing import Optional, Dict
from .base import VolumeFactor

import logging
logger = logging.getLogger(__name__)


class VPRFactor(VolumeFactor):
    """
    VPR - 量价比因子（Volume Price Ratio）
    核心思路：巨大的成交量如果只引起微小的价格变动，说明该价位阻力/支撑强
    
    重构：输出滚动Z-score，值域约[-3, +3]
    """
    
    def __init__(self, window_seconds: int = 30, min_price_change: float = 0.001, 
                 quantile_clip: float = 0.99, zscore_window: int = 60):
        super().__init__("VPR", {
            'window_seconds': window_seconds,
            'min_price_change': min_price_change,
            'quantile_clip': quantile_clip,
            'zscore_window': zscore_window
        })
        self.window_seconds = window_seconds
        self.min_price_change = min_price_change
        self.quantile_clip = quantile_clip
        self.zscore_window = zscore_window
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算VPR因子（重构版）
        
        输出：滚动Z-score，值域约[-3, +3]
        """
        if not self.validate_data(data, ['timestamp', 'price', 'volume']):
            return pd.Series(dtype=float)
        
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        
        if 'amount' not in df.columns:
            df['amount'] = df['price'] * df['volume']
        
        window_str = f'{self.window_seconds}S'
        
        resampled = df.resample(window_str).agg({
            'price': ['first', 'last'],
            'volume': 'sum'
        })
        
        resampled.columns = ['open', 'close', 'sum_volume']
        resampled = resampled.dropna()
        
        if len(resampled) < 2:
            return pd.Series(dtype=float, index=data.index)
        
        abs_price_change = (resampled['close'] - resampled['open']).abs()
        abs_price_change = abs_price_change.replace(0, self.min_price_change)
        
        # 使用对数VPR，减少偏态
        vpr = np.log1p(resampled['sum_volume'] / abs_price_change)
        
        # 滚动Z-score
        vpr_zscore = self.rolling_zscore(vpr, window=self.zscore_window, clip_std=3.0)
        
        # 映射回原始时间轴
        result = pd.Series(index=df.index, dtype=float)
        for window_time, val in vpr_zscore.items():
            mask = (df.index >= window_time) & (df.index < window_time + pd.Timedelta(seconds=self.window_seconds))
            result.loc[mask] = val
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return 10


class VolumeRatioFactor(VolumeFactor):
    """
    量比因子（重构版）
    
    当前成交量 / 历史平均成交量
    输出：滚动Z-score，值域约[-3, +3]
    """
    
    def __init__(self, window: int = 20, zscore_window: int = 60):
        super().__init__("VolumeRatio", {'window': window, 'zscore_window': zscore_window})
        self.window = window
        self.zscore_window = zscore_window
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算量比（重构版）"""
        if not self.validate_data(data, ['volume']):
            return pd.Series(dtype=float)
        
        avg_volume = data['volume'].rolling(window=self.window, min_periods=self.window).mean()
        
        # 量比，使用对数减少偏态
        volume_ratio = np.log1p(self.safe_divide(data['volume'], avg_volume, fill_value=1.0))
        
        # 滚动Z-score
        result = self.rolling_zscore(volume_ratio, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return self.window


class BigOrderInflowFactor(VolumeFactor):
    """
    大单流入率因子（重构版）
    
    改进：
    1. 计算大单占比的对数比率
    2. 滚动Z-score标准化
    
    输出：值域约[-3, +3]，正值表示大单买入强，负值表示弱
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("BigOrderInflow", params)
        self._apply_params()
    
    def _apply_params(self):
        """应用参数到实例属性"""
        self.big_order_threshold = self.params.get('big_order_threshold', 300000)  # 降低阈值，更敏感
        self.window = self.params.get('window', 20)
        self.zscore_window = self.params.get('zscore_window', 60)
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        return ['L2']
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算大单流入率（重构版）
        
        新逻辑：
        1. 计算大单占比（大单成交量/总成交量）
        2. 使用logit变换扩大区分度：log(p/(1-p))
        3. 滚动Z-score标准化
        
        输出：值域约[-3, +3]
        """
        if not self.validate_data(data, ['volume', 'price']):
            return pd.Series(dtype=float)
        
        df = data.copy()
        df['amount'] = df['price'] * df['volume']
        
        # 判断大单
        df['is_big_order'] = (df['amount'] >= self.big_order_threshold).astype(int)
        
        # 如果有trade_type，只计算买入大单
        if 'trade_type' in df.columns:
            df['big_buy_volume'] = np.where(
                (df['is_big_order'] == 1) & (df['trade_type'] == 'B'),
                df['volume'],
                0
            )
        else:
            df['big_buy_volume'] = np.where(df['is_big_order'] == 1, df['volume'], 0)
        
        # 滚动窗口统计
        big_buy_sum = df['big_buy_volume'].rolling(window=self.window).sum()
        total_volume = df['volume'].rolling(window=self.window).sum()
        
        # 大单占比
        ratio = self.safe_divide(big_buy_sum, total_volume, fill_value=0.5)
        
        # 限制在(0.01, 0.99)避免logit无穷大
        ratio_clipped = ratio.clip(lower=0.01, upper=0.99)
        
        # Logit变换扩大区分度
        logit_ratio = np.log(ratio_clipped / (1 - ratio_clipped))
        
        # 滚动Z-score
        result = self.rolling_zscore(logit_ratio, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return self.window


class VolumeConcentrationFactor(VolumeFactor):
    """
    量能聚集度因子（重构版）
    
    成交量的变异系数（CV = std/mean）
    输出：滚动Z-score，值域约[-3, +3]
    
    高值表示成交量波动大（可能有主力行为），低值表示成交量稳定
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("VolumeConcentration", params)
        self._apply_params()
    
    def _apply_params(self):
        """应用参数到实例属性"""
        self.window = self.params.get('window', 20)
        self.zscore_window = self.params.get('zscore_window', 60)
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        return ['L10', 'L2', 'L1']
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算量能聚集度（重构版）
        
        新逻辑：
        1. 计算滚动窗口内成交量的变异系数
        2. 对数变换减少偏态
        3. 滚动Z-score标准化
        
        输出：值域约[-3, +3]
        """
        if not self.validate_data(data, ['volume']):
            return pd.Series(dtype=float)
        
        vol_mean = data['volume'].rolling(window=self.window).mean()
        vol_std = data['volume'].rolling(window=self.window).std()
        
        # 变异系数
        cv = self.safe_divide(vol_std, vol_mean, fill_value=0)
        
        # 对数变换
        cv_log = np.log1p(cv)
        
        # 滚动Z-score
        result = self.rolling_zscore(cv_log, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return self.window


class VPDivergenceFactor(VolumeFactor):
    """
    量价背离度因子（重构版）
    
    改进：使用滚动相关系数
    - 正相关：量价同向（健康趋势）
    - 负相关：量价背离（趋势可能反转）
    
    输出：值域约[-3, +3]
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("VPDivergence", params)
        self._apply_params()
    
    def _apply_params(self):
        """应用参数到实例属性"""
        self.window = self.params.get('window', 20)
        self.zscore_window = self.params.get('zscore_window', 60)
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        return ['L10', 'L2', 'L1']
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算量价背离度（重构版）
        
        新逻辑：
        1. 计算价格变化率和成交量变化率
        2. 计算滚动相关系数
        3. 反转符号（负相关->正值表示背离）
        4. 滚动Z-score标准化
        
        输出：值域约[-3, +3]，正值表示背离（警示），负值表示同向（健康）
        """
        if not self.validate_data(data, ['price', 'volume']):
            return pd.Series(dtype=float)
        
        # 计算变化率
        price_change = data['price'].pct_change()
        volume_change = data['volume'].pct_change()
        
        # 滚动相关系数
        rolling_corr = price_change.rolling(window=self.window).corr(volume_change)
        
        # 反转符号：负相关（背离）-> 正值
        divergence = -rolling_corr
        
        # 滚动Z-score
        result = self.rolling_zscore(divergence, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return self.window


class VWAPFactor(VolumeFactor):
    """
    VWAP因子（重构版）
    
    输出当前价格相对于VWAP的偏离度
    正值表示价格在VWAP上方，负值表示下方
    
    输出：值域约[-3, +3]
    """
    
    def __init__(self, window_seconds: int = 60, zscore_window: int = 60):
        super().__init__("VWAP", {
            'window_seconds': window_seconds,
            'zscore_window': zscore_window
        })
        self.window = window_seconds
        self.zscore_window = zscore_window
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算价格相对VWAP的偏离度（重构版）
        
        公式：
        1. VWAP = sum(price * volume) / sum(volume)
        2. 偏离度 = (price - VWAP) / VWAP * 100
        3. 滚动Z-score
        
        输出：值域约[-3, +3]
        """
        # 兼容不同列名
        price_col = 'l2_price' if 'l2_price' in data.columns else 'price'
        volume_col = 'l2_volume' if 'l2_volume' in data.columns else 'volume'
        timestamp_col = 'timestamp' if 'timestamp' in data.columns else None
        
        required_cols = [price_col, volume_col]
        if not self.validate_data(data, required_cols):
            return pd.Series(dtype=float, index=data.index)
        
        df = data.copy()
        
        if timestamp_col and timestamp_col in df.columns:
            df = df.set_index(timestamp_col)
        elif not isinstance(df.index, pd.DatetimeIndex):
            self.logger.warning(f"{self.name}: 无法确定时间戳")
            return pd.Series(dtype=float, index=data.index)
        
        df = df.sort_index()
        
        # 计算成交额
        df['amount'] = df[price_col] * df[volume_col]
        
        # 滚动VWAP
        rolling_amount = df['amount'].rolling(f'{self.window}S').sum()
        rolling_volume = df[volume_col].rolling(f'{self.window}S').sum()
        
        vwap = self.safe_divide(rolling_amount, rolling_volume, fill_value=df[price_col])
        
        # 价格相对VWAP的偏离度（百分比）
        deviation = self.safe_divide(df[price_col] - vwap, vwap, fill_value=0) * 100
        
        # 滚动Z-score
        result = self.rolling_zscore(deviation, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return 2


class BigOrderRatioFactor(VolumeFactor):
    """
    大单占比因子（重构版）
    
    单笔大额成交占总成交的比例
    输出：滚动Z-score，值域约[-3, +3]
    """
    
    def __init__(self, window_seconds: int = 30, threshold_amount: int = 300000,
                 zscore_window: int = 60):
        super().__init__("BigOrderRatio", {
            'window_seconds': window_seconds,
            'threshold_amount': threshold_amount,
            'zscore_window': zscore_window
        })
        self.window = window_seconds
        self.threshold = threshold_amount
        self.zscore_window = zscore_window
    
    def get_required_sources(self) -> list:
        return ['L2']
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算大单占比（重构版）
        
        输出：滚动Z-score，值域约[-3, +3]
        """
        price_col = 'l2_price' if 'l2_price' in data.columns else 'price'
        volume_col = 'l2_volume' if 'l2_volume' in data.columns else 'volume'
        timestamp_col = 'timestamp' if 'timestamp' in data.columns else None
        
        required_cols = [price_col, volume_col]
        if not self.validate_data(data, required_cols):
            return pd.Series(dtype=float, index=data.index)
        
        df = data.copy()
        
        if timestamp_col and timestamp_col in df.columns:
            df = df.set_index(timestamp_col)
        elif not isinstance(df.index, pd.DatetimeIndex):
            self.logger.warning(f"{self.name}: 无法确定时间戳")
            return pd.Series(dtype=float, index=data.index)
        
        df = df.sort_index()
        
        # 计算成交额
        df['amount'] = df[price_col] * df[volume_col]
        
        # 标记大单
        df['is_big_order'] = (df['amount'] >= self.threshold).astype(int)
        df['big_order_volume'] = df[volume_col] * df['is_big_order']
        
        # 滚动统计
        rolling_big_vol = df['big_order_volume'].rolling(f'{self.window}S').sum()
        rolling_total_vol = df[volume_col].rolling(f'{self.window}S').sum()
        
        ratio = self.safe_divide(rolling_big_vol, rolling_total_vol, fill_value=0)
        ratio = ratio.clip(0.01, 0.99)
        
        # Logit变换
        logit_ratio = np.log(ratio / (1 - ratio))
        
        # 滚动Z-score
        result = self.rolling_zscore(logit_ratio, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return 2
