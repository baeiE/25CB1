#!/usr/bin/env python
# coding: utf-8
"""
信号生成器 - 基于因子生成交易信号
增强版：支持多周期趋势确认 + 现有因子组合
"""
import pandas as pd
import numpy as np
import logging
from typing import Dict, Optional, Tuple

logger = logging.getLogger(__name__)


class SignalGenerator:
    """
    信号生成器
    
    组合逻辑：
    1. 多周期趋势确认（1m/5m/15m 共振）
    2. 现有因子加权计算复合得分
    3. 回落过滤（回落幅度在容忍范围内）
    """
    
    def __init__(self, config):
        """
        初始化
        
        Args:
            config: 配置字典
        """
        signal_config = config.get('signal_monitor', {})
        self.factor_weights = signal_config.get('factor_weights', {})
        self.surge_threshold = signal_config.get('surge_threshold', 0.5)
        self.exit_threshold = signal_config.get('exit_threshold', 0.3)
        
        # 趋势确认配置
        trend_config = signal_config.get('trend_confirmation', {})
        self.enable_trend_filter = trend_config.get('enabled', True)
        self.min_trend_confirm = trend_config.get('min_confirm_count', 2)  # 至少2个周期确认
        self.trend_periods = trend_config.get('periods', ['Trend_1m', 'Trend_5m', 'Trend_15m'])
        
        # 回落容忍配置
        pullback_config = signal_config.get('pullback_tolerance', {})
        self.enable_pullback_filter = pullback_config.get('enabled', True)
        self.max_pullback_1m = pullback_config.get('max_1m', 0.005)    # 1分钟最大回落 0.5%
        self.max_pullback_5m = pullback_config.get('max_5m', 0.010)    # 5分钟最大回落 1.0%
        
        # 区间因子权重（新增）
        self.trend_factor_weights = signal_config.get('trend_factor_weights', {
            'Trend_40s': 0.05,
            'Trend_90s': 0.05,
            'Trend_1m': 0.10,
            'Trend_5m': 0.15,
            'Trend_15m': 0.10,
            'Trend_30m': 0.05,
            'HierarchicalTrend': 0.10
        })
        
        logger.info(f"信号生成器初始化: 趋势过滤={self.enable_trend_filter}, "
                   f"回落过滤={self.enable_pullback_filter}")
        
    def _check_trend_confirmation(self, factors: Dict) -> Tuple[str, int, float]:
        """
        检查多周期趋势是否一致
        
        Args:
            factors: 因子值字典
            
        Returns:
            (trend_direction, confirm_count, avg_strength)
            - trend_direction: 'STRONG_UP', 'UP', 'NEUTRAL', 'DOWN', 'STRONG_DOWN'
            - confirm_count: 确认的周期数量
            - avg_strength: 平均趋势强度
        """
        up_count = 0
        down_count = 0
        strengths = []
        
        for period in self.trend_periods:
            value = factors.get(period, 0)
            if pd.notna(value):
                strengths.append(abs(value))
                if value > 0.5:  # 阈值：Z-score > 0.5 视为上涨
                    up_count += 1
                elif value < -0.5:  # 阈值：Z-score < -0.5 视为下跌
                    down_count += 1
        
        avg_strength = np.mean(strengths) if strengths else 0
        
        # 判断趋势方向
        if up_count >= 3:
            return 'STRONG_UP', up_count, avg_strength
        elif up_count >= 2:
            return 'UP', up_count, avg_strength
        elif down_count >= 3:
            return 'STRONG_DOWN', down_count, avg_strength
        elif down_count >= 2:
            return 'DOWN', down_count, avg_strength
        else:
            return 'NEUTRAL', 0, avg_strength
    
    def _check_pullback_tolerance(self, factors: Dict) -> Tuple[bool, float]:
        """
        检查回落幅度是否在容忍范围内
        
        Args:
            factors: 因子值字典
            
        Returns:
            (is_acceptable, max_pullback)
            - is_acceptable: 是否在容忍范围内
            - max_pullback: 最大回落幅度
        """
        pullback_1m = factors.get('Pullback_1m', 0)
        pullback_5m = factors.get('Pullback_5m', 0)
        
        # 转换为百分比（因子值已经是百分比形式的 Z-score，需要还原）
        # 假设原始回落值范围 [0, 0.05]，Z-score 后大约在 [-3, 3]
        # 这里使用因子值直接判断
        
        max_pullback = max(abs(pullback_1m), abs(pullback_5m))
        
        # 检查是否在容忍范围内
        is_acceptable = True
        if pullback_1m > 1.5:  # Z-score > 1.5 表示回落较大
            is_acceptable = False
        if pullback_5m > 2.0:  # Z-score > 2.0 表示回落过大
            is_acceptable = False
            
        return is_acceptable, max_pullback
    
    def _calculate_trend_score(self, factors: Dict) -> float:
        """
        计算区间趋势因子的加权得分
        
        Args:
            factors: 因子值字典
            
        Returns:
            趋势得分 [-1, 1]
        """
        score = 0
        total_weight = sum(self.trend_factor_weights.values())
        
        if total_weight == 0:
            return 0
            
        for factor_name, weight in self.trend_factor_weights.items():
            value = factors.get(factor_name, 0)
            if pd.notna(value):
                # 标准化到 [-1, 1]
                normalized = np.clip(value / 3.0, -1, 1)
                score += normalized * (weight / total_weight)
        
        return score
        
    def generate_signal(self, factor_data):
        """
        生成交易信号（增强版）
        
        组合逻辑：
        1. 计算现有因子复合得分
        2. 检查多周期趋势确认
        3. 检查回落容忍度
        4. 综合判断生成信号
        
        Args:
            factor_data: DataFrame，因子数据
            
        Returns:
            dict: {
                'signal': 'buy'/'sell'/'hold',
                'strength': float,          # 信号强度
                'composite_score': float,   # 复合得分
                'trend_direction': str,     # 趋势方向
                'trend_confirm_count': int, # 趋势确认数
                'pullback_ok': bool,        # 回落是否可接受
                'factors': dict             # 因子值
            }
        """
        default_result = {
            'signal': 'hold',
            'strength': 0,
            'composite_score': 0,
            'trend_direction': 'NEUTRAL',
            'trend_confirm_count': 0,
            'pullback_ok': True,
            'factors': {}
        }
        
        if factor_data.empty:
            return default_result
            
        try:
            # 获取最新一行因子
            latest_factors = factor_data.iloc[-1]
            factors_dict = dict(latest_factors)
            
            # 1. 计算现有因子复合得分
            normalized_scores = {}
            base_score = 0
            total_weight = sum(self.factor_weights.values()) if self.factor_weights else 1
            
            for factor_name, weight in self.factor_weights.items():
                if factor_name in latest_factors.index:
                    value = latest_factors[factor_name]
                    if pd.notna(value):
                        # 标准化：假设因子值在[-3, 3]范围
                        normalized = np.clip(value / 3.0, -1, 1)
                        normalized_scores[factor_name] = normalized
                        base_score += normalized * (weight / total_weight)
            
            # 2. 计算区间趋势因子得分
            trend_score = self._calculate_trend_score(factors_dict)
            
            # 3. 检查多周期趋势确认
            trend_direction, confirm_count, trend_strength = self._check_trend_confirmation(factors_dict)
            
            # 4. 检查回落容忍度
            pullback_ok, max_pullback = self._check_pullback_tolerance(factors_dict)
            
            # 5. 综合计算复合得分（现有因子70% + 趋势因子30%）
            composite_score = base_score * 0.7 + trend_score * 0.3
            
            # 6. 生成信号（带趋势过滤）
            signal = 'hold'
            
            # 买入条件：
            # - 复合得分超过阈值
            # - 趋势确认（如果启用）
            # - 回落在容忍范围内（如果启用）
            if composite_score > self.surge_threshold:
                can_buy = True
                
                # 趋势过滤
                if self.enable_trend_filter:
                    if trend_direction not in ['STRONG_UP', 'UP']:
                        can_buy = False
                        logger.debug(f"买入被趋势过滤: {trend_direction}, 确认数={confirm_count}")
                    elif confirm_count < self.min_trend_confirm:
                        can_buy = False
                        logger.debug(f"买入被趋势确认数过滤: {confirm_count} < {self.min_trend_confirm}")
                
                # 回落过滤
                if self.enable_pullback_filter and not pullback_ok:
                    can_buy = False
                    logger.debug(f"买入被回落过滤: max_pullback={max_pullback:.4f}")
                
                if can_buy:
                    signal = 'buy'
            
            # 卖出条件（OR 逻辑）：
            # - 复合得分低于负阈值
            # - 趋势反转（大周期向下）
            # - 回落超过止损阈值
            elif composite_score < -self.exit_threshold:
                signal = 'sell'
            elif trend_direction in ['STRONG_DOWN', 'DOWN'] and confirm_count >= 2:
                signal = 'sell'
                logger.debug(f"趋势反转卖出: {trend_direction}, 确认数={confirm_count}")
            elif not pullback_ok and max_pullback > 2.5:  # 严重回落触发卖出
                signal = 'sell'
                logger.debug(f"止损卖出: max_pullback={max_pullback:.4f}")
            
            return {
                'signal': signal,
                'strength': abs(composite_score),
                'composite_score': composite_score,
                'trend_score': trend_score,
                'trend_direction': trend_direction,
                'trend_confirm_count': confirm_count,
                'trend_strength': trend_strength,
                'pullback_ok': pullback_ok,
                'max_pullback': max_pullback,
                'factors': factors_dict
            }
            
        except Exception as e:
            logger.error(f"生成信号失败: {e}")
            import traceback
            traceback.print_exc()
            return default_result
    
    def generate_signal_batch(self, factor_data: pd.DataFrame) -> pd.DataFrame:
        """
        批量生成信号（用于回测）
        
        Args:
            factor_data: DataFrame，因子数据，索引为时间戳
            
        Returns:
            DataFrame，包含每个时间点的信号
        """
        signals = []
        
        for i in range(len(factor_data)):
            # 使用到当前时间点的数据
            current_data = factor_data.iloc[:i+1]
            result = self.generate_signal(current_data)
            
            signals.append({
                'timestamp': factor_data.index[i],
                'signal': result['signal'],
                'strength': result['strength'],
                'composite_score': result.get('composite_score', 0),
                'trend_direction': result.get('trend_direction', 'NEUTRAL'),
                'trend_confirm_count': result.get('trend_confirm_count', 0),
                'pullback_ok': result.get('pullback_ok', True)
            })
        
        return pd.DataFrame(signals).set_index('timestamp')
