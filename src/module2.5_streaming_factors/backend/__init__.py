# coding: utf-8
"""
Module 2.5: 流式因子计算器
实时计算高频因子，提升信号捕捉及时性
"""

__version__ = '1.0.0'
__author__ = 'AI Assistant'

from .streaming_calculator import StreamingFactorCalculator
from .factor_buffer import FactorWindow, FactorBuffer

__all__ = [
    'StreamingFactorCalculator',
    'FactorWindow',
    'FactorBuffer'
]

