#!/usr/bin/env python
# coding: utf-8
"""
价格类因子实现（重构版）

重构目标：
- InstantReturn：对数收益率 * 放大系数，值域扩大
- Acceleration：二阶差分的滚动Z-score
- PriceBreakout：突破幅度（百分比）而非简单计数

输出值域目标：约 [-3, +3]
"""
import pandas as pd
import numpy as np
from typing import Optional, Dict
from .base import PriceFactor

import logging
logger = logging.getLogger(__name__)


class MA_Factor(PriceFactor):
    """移动平均线因子"""
    
    def __init__(self, period: int = 20):
        super().__init__(f"MA{period}", {'period': period})
        self.period = period
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算移动平均线
        
        Args:
            data: DataFrame包含 price 列
        
        Returns:
            MA值序列
        """
        if not self.validate_data(data, ['price']):
            return pd.Series(dtype=float)
        
        return data['price'].rolling(window=self.period, min_periods=self.period).mean()
    
    def get_min_periods(self) -> int:
        return self.period


class PriceBreakoutFactor(PriceFactor):
    """
    突破强度因子（重构版）
    
    改进：从简单计数改为突破幅度百分比
    输出：突破幅度的滚动Z-score，值域约[-3, +3]
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("PriceBreakout", params)
        self._apply_params()
    
    def _apply_params(self):
        """应用参数到实例属性"""
        self.window = self.params.get('window', 20)
        self.zscore_window = self.params.get('zscore_window', 60)
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        """优先使用L10数据，L10更及时更快"""
        return ['L10', 'L1']
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算突破强度（重构版）
        
        新逻辑：
        1. 计算当前价格相对于滚动最高价的位置
        2. 当创新高时，计算突破幅度（超过前高的百分比）
        3. 使用滚动Z-score标准化
        
        输出：值域约[-3, +3]，正值表示突破，负值表示远离高点
        """
        if not self.validate_data(data, ['price']):
            return pd.Series(dtype=float)
        
        prices = data['price']
        
        # 计算滚动最高价（不含当前点，避免前瞻偏差）
        rolling_max = prices.shift(1).rolling(window=self.window, min_periods=1).max()
        
        # 计算相对位置：(当前价 - 滚动最高价) / 滚动最高价
        # 正值表示突破创新高，负值表示低于前高
        relative_position = self.safe_divide(
            prices - rolling_max,
            rolling_max,
            fill_value=0.0
        )
        
        # 放大系数（1%突破 -> 1.0）
        amplified = relative_position * 100
        
        # 滚动Z-score标准化
        result = self.rolling_zscore(amplified, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return self.window


class InstantReturnFactor(PriceFactor):
    """
    瞬时涨幅因子（重构版）
    
    改进：
    1. 使用对数收益率（更好的统计特性）
    2. 放大系数让值域扩大
    3. 滚动Z-score标准化
    
    输出：值域约[-3, +3]
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("InstantReturn", params)
        self._apply_params()
    
    def _apply_params(self):
        """应用参数到实例属性"""
        self.lookback_seconds = self.params.get('lookback_seconds', 10)
        self.zscore_window = self.params.get('zscore_window', 60)
        self.amplification = self.params.get('amplification', 100.0)  # 1% -> 1.0
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        """优先使用L2数据，L2更及时更快"""
        return ['L2', 'L1']
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算瞬时涨幅（重构版）
        
        新公式：
        1. 对数收益率 = ln(当前价/N秒前价)
        2. 放大100倍（1%变化 -> 1.0）
        3. 滚动Z-score标准化
        
        输出：值域约[-3, +3]
        """
        if not self.validate_data(data, ['price', 'timestamp']):
            return pd.Series(dtype=float)
        
        # 确保timestamp为索引
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        
        df = df.sort_index()
        prices = df['price']
        
        # 计算N秒前的价格
        time_delta = pd.Timedelta(seconds=self.lookback_seconds)
        
        log_returns = []
        for idx in df.index:
            past_time = idx - time_delta
            past_price_idx = df.index.asof(past_time)
            
            if past_price_idx is pd.NaT or past_price_idx not in df.index:
                log_returns.append(np.nan)
            else:
                past_price = prices.loc[past_price_idx]
                current_price = prices.loc[idx]
                
                if past_price <= 0 or pd.isna(past_price) or current_price <= 0:
                    log_returns.append(np.nan)
                else:
                    # 对数收益率
                    log_ret = np.log(current_price / past_price)
                    log_returns.append(log_ret)
        
        log_return_series = pd.Series(log_returns, index=df.index)
        
        # 放大系数（让1%收益率 = 1.0）
        amplified = log_return_series * self.amplification
        
        # 滚动Z-score标准化
        result = self.rolling_zscore(amplified, window=self.zscore_window, clip_std=3.0)
        
        # 恢复原始索引
        result.index = data.index if 'timestamp' in data.columns else result.index
        result.name = self.name
        
        return result
    
    def get_min_periods(self) -> int:
        return 2


class AccelerationFactor(PriceFactor):
    """
    加速度因子（重构版）
    
    改进：
    1. 计算收益率的变化率（二阶导数）
    2. 使用更短的窗口捕捉快速变化
    3. 滚动Z-score标准化
    
    输出：值域约[-3, +3]，正值表示加速上涨，负值表示加速下跌
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("Acceleration", params)
        self._apply_params()
    
    def _apply_params(self):
        """应用参数到实例属性"""
        self.window = self.params.get('window', 5)  # 缩短窗口，捕捉快速变化
        self.zscore_window = self.params.get('zscore_window', 60)
        self.amplification = self.params.get('amplification', 10000.0)  # 二阶导数更小，需要更大放大
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        """优先使用L2数据，L2更及时更快"""
        return ['L2', 'L1']
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算加速度（重构版）
        
        新公式：
        1. 计算对数收益率
        2. 计算收益率的一阶差分（加速度 = Δ收益率）
        3. 短期平滑
        4. 放大并Z-score标准化
        
        输出：值域约[-3, +3]
        """
        if not self.validate_data(data, ['price', 'timestamp']):
            return pd.Series(dtype=float)
        
        # 确保timestamp为索引
        df = data.copy()
        if 'timestamp' in df.columns:
            df = df.set_index('timestamp')
        
        df = df.sort_index()
        
        # 计算对数收益率（一阶导数）
        log_returns = np.log(df['price'] / df['price'].shift(1))
        
        # 计算加速度（二阶导数）= 收益率的变化
        acceleration_raw = log_returns.diff()
        
        # 短期平滑（减少噪音但保持灵敏度）
        acceleration_smooth = acceleration_raw.rolling(window=self.window, min_periods=1).mean()
        
        # 放大系数
        amplified = acceleration_smooth * self.amplification
        
        # 滚动Z-score标准化
        result = self.rolling_zscore(amplified, window=self.zscore_window, clip_std=3.0)
        
        # 恢复原始索引
        result.index = data.index if 'timestamp' in data.columns else result.index
        result.name = self.name
        
        return result
    
    def get_min_periods(self) -> int:
        return self.window + 1


class MomentumFactor(PriceFactor):
    """
    动量因子（重构版）
    
    计算N期累积收益率的滚动Z-score
    
    输出：值域约[-3, +3]
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("Momentum", params)
        self._apply_params()
    
    def _apply_params(self):
        """应用参数到实例属性"""
        self.lookback = self.params.get('lookback', 20)  # 动量计算周期
        self.zscore_window = self.params.get('zscore_window', 60)
        self.amplification = self.params.get('amplification', 100.0)
        self.enabled = self.params.get('enabled', True)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算动量
        
        公式：
        1. 累积收益率 = (当前价 - N期前价) / N期前价
        2. 放大并Z-score标准化
        
        输出：值域约[-3, +3]
        """
        if not self.validate_data(data, ['price']):
            return pd.Series(dtype=float)
        
        prices = data['price']
        
        # N期累积收益率
        past_price = prices.shift(self.lookback)
        momentum_raw = self.safe_divide(prices - past_price, past_price, fill_value=0.0)
        
        # 放大系数
        amplified = momentum_raw * self.amplification
        
        # 滚动Z-score标准化
        result = self.rolling_zscore(amplified, window=self.zscore_window, clip_std=3.0)
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return self.lookback + 1


class RSI14Factor(PriceFactor):
    """
    RSI相对强弱因子（重构版）
    
    改进：输出转换为[-3, +3]范围，而非[0, 100]
    - RSI > 70 -> 正值（超买）
    - RSI < 30 -> 负值（超卖）
    - RSI = 50 -> 0
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("RSI14", params)
        self._apply_params()
    
    def _apply_params(self):
        """应用参数到实例属性"""
        self.period = self.params.get('period', 14)
        self.enabled = self.params.get('enabled', True)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算RSI（重构版）
        
        1. 计算传统RSI (0-100)
        2. 线性变换到[-3, +3]：(RSI - 50) / 50 * 3
        
        输出：-3表示极度超卖，+3表示极度超买
        """
        if not self.validate_data(data, ['price']):
            return pd.Series(dtype=float)
        
        prices = data['price']
        
        # 计算价格变化
        delta = prices.diff()
        
        # 分离上涨和下跌
        gain = delta.where(delta > 0, 0)
        loss = (-delta).where(delta < 0, 0)
        
        # 指数移动平均
        avg_gain = gain.ewm(span=self.period, min_periods=self.period).mean()
        avg_loss = loss.ewm(span=self.period, min_periods=self.period).mean()
        
        # 计算RS和RSI
        rs = self.safe_divide(avg_gain, avg_loss, fill_value=100)
        rsi = 100 - (100 / (1 + rs))
        
        # 线性变换到[-3, +3]
        # RSI=0 -> -3, RSI=50 -> 0, RSI=100 -> +3
        result = (rsi - 50) / 50 * 3.0
        
        result.name = self.name
        return result
    
    def get_min_periods(self) -> int:
        return self.period + 1
