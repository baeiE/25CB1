#!/usr/bin/env python
# coding: utf-8
"""
示例策略实现
"""
import pandas as pd
import numpy as np
from .strategy_base import Strategy
import logging

logger = logging.getLogger(__name__)


class FactorCompositeStrategy(Strategy):
    """
    因子综合策略
    基于多个因子加权生成交易信号
    """
    
    def __init__(self, params=None):
        """
        初始化
        
        Args:
            params: 策略参数
                - factor_weights: 因子权重字典
                - start_threshold: 开仓阈值
                - close_threshold: 平仓阈值
        """
        super().__init__("因子综合策略", params)
        self.factor_weights = params.get('factor_weights', {})
        self.start_threshold = params.get('start_threshold', 0.7)
        self.close_threshold = params.get('close_threshold', 0.6)
        
    def generate_signals(self, price_data, factor_data=None):
        """
        生成交易信号
        
        策略逻辑：
        1. 对所有因子进行标准化
        2. 按权重加权求和得到综合得分
        3. 得分 > start_threshold 时产生买入信号
        4. 得分 < -close_threshold 时产生卖出信号
        """
        if factor_data is None or factor_data.empty:
            logger.warning("未提供因子数据，无法生成信号")
            return pd.Series(0, index=price_data.index)
            
        # 确保索引为时间戳
        if not isinstance(factor_data.index, pd.DatetimeIndex):
            factor_data.index = pd.to_datetime(factor_data.index)
            
        # 对每个因子进行标准化（Z-score）
        normalized_factors = pd.DataFrame(index=factor_data.index)
        
        for factor_name in self.factor_weights.keys():
            if factor_name in factor_data.columns:
                factor_series = factor_data[factor_name]
                # 标准化
                mean = factor_series.mean()
                std = factor_series.std()
                if std > 0:
                    normalized_factors[factor_name] = (factor_series - mean) / std
                else:
                    normalized_factors[factor_name] = 0
                    
        # 加权求和
        composite_score = pd.Series(0.0, index=normalized_factors.index)
        total_weight = sum(self.factor_weights.values())
        
        for factor_name, weight in self.factor_weights.items():
            if factor_name in normalized_factors.columns:
                composite_score += normalized_factors[factor_name] * (weight / total_weight)
                
        # 生成信号
        signals = pd.Series(0, index=composite_score.index)
        signals[composite_score > self.start_threshold] = 1   # 买入
        signals[composite_score < -self.close_threshold] = -1  # 卖出
        
        # 对齐到价格数据的索引
        signals = signals.reindex(price_data.index, fill_value=0)
        
        logger.info(f"生成信号: 买入={sum(signals==1)}, 卖出={sum(signals==-1)}")
        
        return signals


class SimpleMAStrategy(Strategy):
    """
    简单均线策略
    快线上穿慢线买入，下穿卖出
    """
    
    def __init__(self, params=None):
        """
        初始化
        
        Args:
            params: 策略参数
                - fast_period: 快线周期
                - slow_period: 慢线周期
        """
        super().__init__("均线策略", params)
        self.fast_period = params.get('fast_period', 5)
        self.slow_period = params.get('slow_period', 20)
        
    def generate_signals(self, price_data, factor_data=None):
        """生成交易信号"""
        if 'latest_price' in price_data.columns:
            prices = price_data['latest_price']
        elif 'close' in price_data.columns:
            prices = price_data['close']
        else:
            logger.error("价格数据中未找到 'latest_price' 或 'close' 字段")
            return pd.Series(0, index=price_data.index)
            
        # 计算均线
        fast_ma = prices.rolling(window=self.fast_period).mean()
        slow_ma = prices.rolling(window=self.slow_period).mean()
        
        # 生成信号
        signals = pd.Series(0, index=price_data.index)
        
        # 快线上穿慢线：买入
        signals[(fast_ma > slow_ma) & (fast_ma.shift(1) <= slow_ma.shift(1))] = 1
        
        # 快线下穿慢线：卖出
        signals[(fast_ma < slow_ma) & (fast_ma.shift(1) >= slow_ma.shift(1))] = -1
        
        logger.info(f"均线策略信号: 买入={sum(signals==1)}, 卖出={sum(signals==-1)}")
        
        return signals


class MomentumStrategy(Strategy):
    """
    动量策略
    价格突破近期高点买入，跌破近期低点卖出
    """
    
    def __init__(self, params=None):
        """
        初始化
        
        Args:
            params: 策略参数
                - lookback_period: 回看周期
                - breakout_pct: 突破百分比阈值
        """
        super().__init__("动量策略", params)
        self.lookback_period = params.get('lookback_period', 20)
        self.breakout_pct = params.get('breakout_pct', 0.02)
        
    def generate_signals(self, price_data, factor_data=None):
        """生成交易信号"""
        if 'latest_price' in price_data.columns:
            prices = price_data['latest_price']
        elif 'close' in price_data.columns:
            prices = price_data['close']
        else:
            return pd.Series(0, index=price_data.index)
            
        # 计算近期高低点
        high = prices.rolling(window=self.lookback_period).max()
        low = prices.rolling(window=self.lookback_period).min()
        
        # 生成信号
        signals = pd.Series(0, index=price_data.index)
        
        # 突破高点：买入
        signals[prices > high.shift(1) * (1 + self.breakout_pct)] = 1
        
        # 跌破低点：卖出
        signals[prices < low.shift(1) * (1 - self.breakout_pct)] = -1
        
        logger.info(f"动量策略信号: 买入={sum(signals==1)}, 卖出={sum(signals==-1)}")
        
        return signals


