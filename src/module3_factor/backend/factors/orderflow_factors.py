#!/usr/bin/env python
# coding: utf-8
"""
订单流因子实现
包括：吃单速度, 挂单墙稳定性, 大单撤离率

注意：这些因子需要L10订单簿数据
"""
import pandas as pd
import numpy as np
from typing import Optional, Dict
from .base import OrderFlowFactor

class OrderEatingSpeedFactor(OrderFlowFactor):
    """
    吃单速度因子
    卖一档厚度减少的笔数/秒
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("OrderEatingSpeed", params)
        self._apply_params()
    
    def _apply_params(self):
        """应用参数到实例属性"""
        self.window = self.params.get('window', 10)
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        return ['L10']  # 需要订单簿数据
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算吃单速度
        
        需要订单簿数据，包含 ask1_volume（卖一量）
        """
        if 'ask1_volume' not in data.columns:
            self.logger.warning("缺少ask1_volume列，尝试从订单簿数据构建")
            return pd.Series(dtype=float, index=data.index if hasattr(data, 'index') else None)
        
        df = data.copy()
        
        # 计算卖一档厚度的变化
        ask1_change = df['ask1_volume'].diff()
        
        # 减少为负值，表示被吃单
        eating = (-ask1_change).clip(lower=0)
        
        # 计算滚动窗口内的吃单次数
        eating_count = (eating > 0).astype(int).rolling(window=self.window).sum()
        
        # 计算时间间隔（秒）
        if 'timestamp' in df.columns or df.index.name == 'timestamp':
            if 'timestamp' not in df.columns:
                df['timestamp'] = df.index
            
            time_diff = df['timestamp'].diff().dt.total_seconds()
            window_time = time_diff.rolling(window=self.window).sum()
            
            # 吃单速度 = 吃单次数 / 时间（笔/秒）
            eating_speed = eating_count / window_time.replace(0, np.nan)
        else:
            # 如果没有时间信息，返回吃单次数
            eating_speed = eating_count
        
        return eating_speed
    
    def get_min_periods(self) -> int:
        return self.window


class OrderWallStabilityFactor(OrderFlowFactor):
    """
    挂单墙稳定性因子
    买一档厚度的波动率
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("OrderWallStability", params)
        self._apply_params()
    
    def _apply_params(self):
        """应用参数到实例属性"""
        self.window = self.params.get('window', 20)
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        return ['L10']  # 需要订单簿数据
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算挂单墙稳定性
        
        稳定性 = 买一档厚度的标准差 / 均值
        值越小，挂单墙越稳定
        """
        if 'bid1_volume' not in data.columns:
            self.logger.warning("缺少bid1_volume列")
            return pd.Series(dtype=float, index=data.index if hasattr(data, 'index') else None)
        
        # 计算买一档厚度的变异系数
        bid1_mean = data['bid1_volume'].rolling(window=self.window).mean()
        bid1_std = data['bid1_volume'].rolling(window=self.window).std()
        
        # 变异系数（越小越稳定）
        stability = bid1_std / bid1_mean.replace(0, np.nan)
        
        # 取倒数，使得值越大表示越稳定
        stability_score = 1 / (stability + 0.01)  # 加0.01避免除以0
        
        return stability_score
    
    def get_min_periods(self) -> int:
        return self.window


class BigOrderWithdrawFactor(OrderFlowFactor):
    """
    大单撤离率因子
    百万级卖单的突增量
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("BigOrderWithdraw", params)
        self._apply_params()
    
    def _apply_params(self):
        """应用参数到实例属性"""
        self.big_order_threshold = self.params.get('big_order_threshold', 1000000)
        self.window = self.params.get('window', 10)
        self.enabled = self.params.get('enabled', True)
    
    def get_required_sources(self) -> list:
        return ['L10']  # 需要订单簿数据
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算大单撤离率
        
        监控卖盘（ask侧）的大单变化
        """
        # 尝试多种列名组合
        ask_cols = [col for col in data.columns if 'ask' in col.lower() and 'volume' in col.lower()]
        
        if not ask_cols:
            self.logger.warning("未找到卖盘挂单量列")
            return pd.Series(dtype=float, index=data.index if hasattr(data, 'index') else None)
        
        df = data.copy()
        
        # 计算卖盘总挂单量（前5档或前10档）
        total_ask_volume = df[ask_cols].sum(axis=1)
        
        # 计算卖盘挂单量的变化
        ask_change = total_ask_volume.diff()
        
        # 突增（正值表示卖盘增加，可能是大单压盘或准备撤离）
        ask_increase = ask_change.clip(lower=0)
        
        # 判断是否为大单突增
        is_big_increase = (ask_increase > self.big_order_threshold / 1000).astype(int)  # 除以1000因为通常volume是股数
        
        # 计算滚动窗口内的大单突增次数
        withdraw_count = is_big_increase.rolling(window=self.window).sum()
        
        return withdraw_count
    
    def get_min_periods(self) -> int:
        return self.window


