#!/usr/bin/env python
# coding: utf-8
"""
策略基类
"""
from abc import ABC, abstractmethod
import pandas as pd
import logging

logger = logging.getLogger(__name__)


class Strategy(ABC):
    """策略基类"""
    
    def __init__(self, name, params=None):
        """
        初始化策略
        
        Args:
            name: 策略名称
            params: 策略参数字典
        """
        self.name = name
        self.params = params or {}
        
    @abstractmethod
    def generate_signals(self, price_data, factor_data=None):
        """
        生成交易信号
        
        Args:
            price_data: DataFrame，价格数据
            factor_data: DataFrame，因子数据（可选）
            
        Returns:
            Series: 交易信号序列，索引为时间戳
                   1 = 买入信号
                   -1 = 卖出信号
                   0 = 持有
        """
        pass
        
    def get_description(self):
        """获取策略描述"""
        return f"{self.name} - {self.__class__.__name__}"


