#!/usr/bin/env python
# coding: utf-8
"""
复合因子实现
包括：动量, 买卖比, 资金流向, 跟风盘强度, 追涨风险值
"""
import pandas as pd
import numpy as np
from .base import CompositeFactor

class MomentumFactor(CompositeFactor):
    """
    动量因子
    价格动量 = N期收益率
    
    标注：应该调用L10数据更及时更快
    """
    
    def __init__(self, period: int = 20):
        super().__init__("Momentum", {'period': period})
        self.period = period
    
    def get_required_sources(self) -> list:
        """优先使用L10数据，更及时更快"""
        return ['L10', 'L1']  # L10优先，L1作为备选
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算动量"""
        if not self.validate_data(data, ['price']):
            return pd.Series(dtype=float)
        
        # 计算N期收益率
        momentum = data['price'].pct_change(periods=self.period)
        
        return momentum
    
    def get_min_periods(self) -> int:
        return self.period + 1


class BidAskRatioFactor(CompositeFactor):
    """
    买卖比因子
    买盘力量 / 卖盘力量
    """
    
    def __init__(self, window: int = 20):
        super().__init__("BidAskRatio", {'window': window})
        self.window = window
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算买卖比
        
        需要订单簿数据或L2数据
        """
        # 方法1：使用订单簿数据
        bid_cols = [col for col in data.columns if 'bid' in col.lower() and 'volume' in col.lower()]
        ask_cols = [col for col in data.columns if 'ask' in col.lower() and 'volume' in col.lower()]
        
        if bid_cols and ask_cols:
            # 计算买卖盘总量
            total_bid = data[bid_cols].sum(axis=1)
            total_ask = data[ask_cols].sum(axis=1)
            
            # 买卖比
            bid_ask_ratio = total_bid / total_ask.replace(0, np.nan)
            
        # 方法2：使用L2逐笔数据的trade_type
        elif 'trade_type' in data.columns and 'volume' in data.columns:
            df = data.copy()
            
            # 买入量和卖出量
            df['buy_volume'] = np.where(df['trade_type'] == 'B', df['volume'], 0)
            df['sell_volume'] = np.where(df['trade_type'] == 'S', df['volume'], 0)
            
            # 计算滚动窗口内的买卖比
            buy_sum = df['buy_volume'].rolling(window=self.window).sum()
            sell_sum = df['sell_volume'].rolling(window=self.window).sum()
            
            bid_ask_ratio = buy_sum / sell_sum.replace(0, np.nan)
        else:
            self.logger.warning("缺少买卖盘数据")
            return pd.Series(dtype=float, index=data.index if hasattr(data, 'index') else None)
        
        return bid_ask_ratio
    
    def get_min_periods(self) -> int:
        return self.window


class MoneyFlowFactor(CompositeFactor):
    """
    资金流向因子
    主动买入资金 - 主动卖出资金
    """
    
    def __init__(self, window: int = 20):
        super().__init__("MoneyFlow", {'window': window})
        self.window = window
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算资金流向
        
        需要L2数据，包含 trade_type, volume, price
        """
        if not self.validate_data(data, ['volume', 'price']):
            return pd.Series(dtype=float)
        
        df = data.copy()
        
        # 计算成交额
        if 'amount' not in df.columns:
            df['amount'] = df['volume'] * df['price']
        
        # 根据trade_type判断资金流向
        if 'trade_type' in df.columns:
            df['buy_amount'] = np.where(df['trade_type'] == 'B', df['amount'], 0)
            df['sell_amount'] = np.where(df['trade_type'] == 'S', df['amount'], 0)
        else:
            # 如果没有trade_type，使用价格变化判断
            price_change = df['price'].diff()
            df['buy_amount'] = np.where(price_change > 0, df['amount'], 0)
            df['sell_amount'] = np.where(price_change < 0, df['amount'], 0)
        
        # 计算滚动窗口内的净流入
        buy_sum = df['buy_amount'].rolling(window=self.window).sum()
        sell_sum = df['sell_amount'].rolling(window=self.window).sum()
        
        money_flow = buy_sum - sell_sum
        
        return money_flow
    
    def get_min_periods(self) -> int:
        return self.window


class FollowStrengthFactor(CompositeFactor):
    """
    跟风盘强度因子
    中小单买入占比
    
    标注：应该调用L2数据或L10
    """
    
    def __init__(self, small_order_threshold: float = 50000, window: int = 20):
        super().__init__("FollowStrength", {
            'small_order_threshold': small_order_threshold,
            'window': window
        })
        self.small_order_threshold = small_order_threshold
        self.window = window
    
    def get_required_sources(self) -> list:
        """优先使用L2或L10数据"""
        return ['L2', 'L10', 'L1']  # L2/L10优先，L1作为备选
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算跟风盘强度
        
        跟风盘 = 中小单（<5万）的买入量占比
        """
        if not self.validate_data(data, ['volume', 'price']):
            return pd.Series(dtype=float)
        
        df = data.copy()
        
        # 计算成交额
        if 'amount' not in df.columns:
            df['amount'] = df['volume'] * df['price']
        
        # 判断是否为中小单
        df['is_small_order'] = (df['amount'] < self.small_order_threshold).astype(int)
        
        # 判断是否为买入
        if 'trade_type' in df.columns:
            df['is_buy'] = (df['trade_type'] == 'B').astype(int)
        else:
            # 使用价格变化判断
            df['is_buy'] = (df['price'].diff() > 0).astype(int)
        
        # 中小单买入量
        df['small_buy_volume'] = df['is_small_order'] * df['is_buy'] * df['volume']
        
        # 计算滚动窗口内的占比
        small_buy_sum = df['small_buy_volume'].rolling(window=self.window).sum()
        total_volume = df['volume'].rolling(window=self.window).sum()
        
        follow_strength = small_buy_sum / total_volume.replace(0, np.nan)
        
        return follow_strength
    
    def get_min_periods(self) -> int:
        return self.window


class ChaseRiskFactor(CompositeFactor):
    """
    追涨风险值因子
    (现价 - VWAP) / ATR
    
    标注：应该调用L10加L2数据更及时更快
    """
    
    def __init__(self, atr_period: int = 14, vwap_window: int = 20):
        super().__init__("ChaseRisk", {
            'atr_period': atr_period,
            'vwap_window': vwap_window
        })
        self.atr_period = atr_period
        self.vwap_window = vwap_window
    
    def get_required_sources(self) -> list:
        """优先使用L10+L2数据，更及时更快"""
        return ['L10', 'L2', 'L1']  # L10+L2优先，L1作为备选
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算追涨风险值
        
        风险值越高，说明当前价格偏离成交密集区越远
        """
        if not self.validate_data(data, ['price', 'volume']):
            return pd.Series(dtype=float)
        
        df = data.copy()
        
        # 计算VWAP（成交量加权平均价）
        if 'amount' not in df.columns:
            df['amount'] = df['price'] * df['volume']
        
        vwap = (
            df['amount'].rolling(window=self.vwap_window).sum() /
            df['volume'].rolling(window=self.vwap_window).sum()
        )
        
        # 计算ATR（平均真实波幅）
        if 'high_price' in df.columns and 'low_price' in df.columns:
            # 使用高低价计算真实波幅
            df['prev_close'] = df['price'].shift(1)
            df['tr1'] = df['high_price'] - df['low_price']
            df['tr2'] = (df['high_price'] - df['prev_close']).abs()
            df['tr3'] = (df['low_price'] - df['prev_close']).abs()
            
            df['tr'] = df[['tr1', 'tr2', 'tr3']].max(axis=1)
        else:
            # 使用价格变化计算
            df['tr'] = df['price'].diff().abs()
        
        atr = df['tr'].rolling(window=self.atr_period).mean()
        
        # 计算追涨风险值
        chase_risk = (df['price'] - vwap) / atr.replace(0, np.nan)
        
        return chase_risk
    
    def get_min_periods(self) -> int:
        return max(self.atr_period, self.vwap_window) + 1


class VWAPSlippageFactor(CompositeFactor):
    """
    VWAP贴水/溢价： (price - VWAP) / price
    """
    def __init__(self, vwap_window: int = 20):
        super().__init__("VWAP_Slippage", {'vwap_window': vwap_window})
        self.vwap_window = vwap_window

    def calculate(self, data: pd.DataFrame) -> pd.Series:
        if not self.validate_data(data, ['price', 'volume']):
            return pd.Series(dtype=float)
        df = data.copy()
        if 'amount' not in df.columns:
            df['amount'] = df['price'] * df['volume']
        vwap = (
            df['amount'].rolling(window=self.vwap_window).sum() /
            df['volume'].rolling(window=self.vwap_window).sum()
        )
        slippage = (df['price'] - vwap) / df['price'].replace(0, np.nan)
        return slippage

    def get_min_periods(self) -> int:
        return self.vwap_window

