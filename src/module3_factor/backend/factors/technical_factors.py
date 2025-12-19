#!/usr/bin/env python
# coding: utf-8
"""
技术类因子实现
包括：RSI, MACD, 布林带, KDJ
"""
import pandas as pd
import numpy as np
from .base import TechnicalFactor

class RSIFactor(TechnicalFactor):
    """
    RSI - 相对强弱指标
    
    标注：应该调用L10数据更及时更快
    """
    
    def __init__(self, period: int = 14):
        super().__init__("RSI14", {'period': period})
        self.period = period
    
    def get_required_sources(self) -> list:
        """优先使用L10数据，更及时更快"""
        return ['L10', 'L1']  # L10优先，L1作为备选
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算RSI
        
        RSI = 100 - (100 / (1 + RS))
        RS = 平均涨幅 / 平均跌幅
        """
        if not self.validate_data(data, ['price']):
            return pd.Series(dtype=float)
        
        # 计算价格变化
        delta = data['price'].diff()
        
        # 分离涨跌
        gain = delta.where(delta > 0, 0)
        loss = -delta.where(delta < 0, 0)
        
        # 计算平均涨跌幅（使用EMA）
        avg_gain = gain.ewm(span=self.period, adjust=False).mean()
        avg_loss = loss.ewm(span=self.period, adjust=False).mean()
        
        # 计算RS和RSI
        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        
        return rsi
    
    def get_min_periods(self) -> int:
        return self.period + 1


class MACDFactor(TechnicalFactor):
    """MACD - 指数平滑移动平均"""
    
    def __init__(self, fast_period: int = 12, slow_period: int = 26, signal_period: int = 9):
        super().__init__("MACD", {
            'fast_period': fast_period,
            'slow_period': slow_period,
            'signal_period': signal_period
        })
        self.fast_period = fast_period
        self.slow_period = slow_period
        self.signal_period = signal_period
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算MACD
        
        返回MACD柱状图值（DIF - DEA）
        """
        if not self.validate_data(data, ['price']):
            return pd.Series(dtype=float)
        
        # 计算快线和慢线EMA
        ema_fast = data['price'].ewm(span=self.fast_period, adjust=False).mean()
        ema_slow = data['price'].ewm(span=self.slow_period, adjust=False).mean()
        
        # DIF线（MACD线）
        dif = ema_fast - ema_slow
        
        # DEA线（信号线）
        dea = dif.ewm(span=self.signal_period, adjust=False).mean()
        
        # MACD柱状图
        macd_histogram = dif - dea
        
        return macd_histogram
    
    def get_min_periods(self) -> int:
        return self.slow_period + self.signal_period


class BollingerBandsFactor(TechnicalFactor):
    """布林带因子"""
    
    def __init__(self, period: int = 20, num_std: float = 2.0):
        super().__init__("BB20", {
            'period': period,
            'num_std': num_std
        })
        self.period = period
        self.num_std = num_std
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算布林带位置
        
        返回：(当前价 - 中轨) / (上轨 - 下轨)
        值在[-1, 1]区间，接近1表示接近上轨，接近-1表示接近下轨
        """
        if not self.validate_data(data, ['price']):
            return pd.Series(dtype=float)
        
        # 中轨（SMA）
        middle_band = data['price'].rolling(window=self.period).mean()
        
        # 标准差
        std = data['price'].rolling(window=self.period).std()
        
        # 上下轨
        upper_band = middle_band + (std * self.num_std)
        lower_band = middle_band - (std * self.num_std)
        
        # 计算价格在布林带中的相对位置
        # 归一化到[-1, 1]
        band_width = upper_band - lower_band
        bb_position = (data['price'] - middle_band) / band_width.replace(0, np.nan)
        
        return bb_position
    
    def get_min_periods(self) -> int:
        return self.period


class KDJFactor(TechnicalFactor):
    """KDJ - 随机指标"""
    
    def __init__(self, n: int = 9, m1: int = 3, m2: int = 3):
        super().__init__("KDJ", {
            'n': n,
            'm1': m1,
            'm2': m2
        })
        self.n = n
        self.m1 = m1
        self.m2 = m2
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算KDJ的J值
        
        J值最敏感，常用于买卖信号
        """
        if not self.validate_data(data, ['price', 'high_price', 'low_price']):
            # 如果没有high/low，使用price代替
            if 'price' in data.columns:
                df = data.copy()
                df['high_price'] = df['price']
                df['low_price'] = df['price']
            else:
                return pd.Series(dtype=float)
        else:
            df = data.copy()
        
        # 计算RSV（未成熟随机值）
        low_n = df['low_price'].rolling(window=self.n).min()
        high_n = df['high_price'].rolling(window=self.n).max()
        
        rsv = (df['price'] - low_n) / (high_n - low_n).replace(0, np.nan) * 100
        
        # 计算K值和D值（使用SMA平滑）
        k = rsv.ewm(span=self.m1, adjust=False).mean()
        d = k.ewm(span=self.m2, adjust=False).mean()
        
        # 计算J值
        j = 3 * k - 2 * d
        
        return j
    
    def get_min_periods(self) -> int:
        return self.n + max(self.m1, self.m2)


class RealizedVolFactor(TechnicalFactor):
    """
    实现波动率（滚动窗口价格收益率标准差）
    """
    def __init__(self, period: int = 30):
        super().__init__("RealizedVol", {'period': period})
        self.period = period

    def calculate(self, data: pd.DataFrame) -> pd.Series:
        if not self.validate_data(data, ['price']):
            return pd.Series(dtype=float)
        ret = data['price'].pct_change()
        rv = ret.rolling(self.period).std()
        return rv

    def get_min_periods(self) -> int:
        return self.period + 1


class JumpFlagFactor(TechnicalFactor):
    """
    跳变标记：1{|ret| > k * rolling_std}
    """
    def __init__(self, period: int = 30, k: float = 3.0):
        super().__init__("JumpFlag", {'period': period, 'k': k})
        self.period = period
        self.k = k

    def calculate(self, data: pd.DataFrame) -> pd.Series:
        if not self.validate_data(data, ['price']):
            return pd.Series(dtype=float)
        ret = data['price'].pct_change()
        std = ret.rolling(self.period).std().replace(0, np.nan)
        flag = (ret.abs() > (self.k * std)).astype(float)
        return flag

    def get_min_periods(self) -> int:
        return self.period + 1

