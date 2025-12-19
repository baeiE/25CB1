#!/usr/bin/env python
# coding: utf-8
"""
综合得分计算器（重构版）

重构说明：
- 因子已输出滚动Z-score，值域约[-3, +3]
- 降低model_confidence权重（因为模型需要足够数据才能可靠）
- 优化因子归一化：使用tanh而非sigmoid，保持对称性
- 增加因子共振检查：多因子同时为正时加分
"""
import numpy as np
import logging
from typing import Dict, List, Any, Optional

logger = logging.getLogger(__name__)


class ScoreCalculator:
    """
    综合得分计算器（重构版）
    
    得分组成（0-100分）：
    - 模型预测置信度（25%）：prob_surge * 25（降低依赖）
    - 价格动能因子（20%）：InstantReturn, Acceleration, PriceBreakout
    - 量能特征因子（20%）：BigOrderInflow, VolumeConcentration, VPDivergence
    - 订单流因子（15%）：OrderEatingSpeed, OrderWallStability, BigOrderRatio
    - 拉升专用因子（15%）：PulseIntensity, VolumeImpulse, ExhaustionCounter
    - 市场情绪因子（5%）：FollowStrength, ChaseRisk
    - 因子共振加分（最高+10分）
    """
    
    # 核心因子列表（含区间趋势因子）
    ALL_FACTORS = [
        'InstantReturn', 'Acceleration', 'PriceBreakout',  # 价格动能
        'BigOrderInflow', 'VolumeConcentration', 'VPDivergence',  # 量能特征
        'OrderEatingSpeed', 'OrderWallStability', 'BigOrderWithdraw',  # 订单流
        'FollowStrength', 'ChaseRisk',  # 市场情绪
        'PulseIntensity', 'ExhaustionCounter', 'VWAP', 'BigOrderRatio', 
        'VolumeImpulse', 'RSI14', 'Momentum',  # 拉升专用/技术指标
        # 区间趋势因子（新增）
        'Trend_40s', 'Trend_90s', 'Trend_1m', 'Trend_5m', 'Trend_15m',
        'Trend_30m', 'Trend_1h', 'HierarchicalTrend',
        'Pullback_1m', 'Pullback_5m', 'Pullback_15m'
    ]
    
    # 默认权重配置（含区间趋势因子）
    DEFAULT_GROUP_WEIGHTS = {
        'model_confidence': 0.20,  # 降低到20%
        'price_momentum': 0.15,    # 调整到15%
        'volume': 0.15,            # 调整到15%
        'order_flow': 0.12,        # 调整到12%
        'surge_factors': 0.13,     # 调整到13%
        'sentiment': 0.05,         # 保持5%
        'trend_factors': 0.20      # 区间趋势因子20%（新增）
    }
    
    # 因子分组（含区间趋势因子）
    DEFAULT_FACTOR_GROUPS = {
        'price_momentum': ['InstantReturn', 'Acceleration', 'PriceBreakout'],
        'volume': ['BigOrderInflow', 'VolumeConcentration', 'VPDivergence'],
        'order_flow': ['OrderEatingSpeed', 'OrderWallStability', 'BigOrderWithdraw', 'BigOrderRatio'],
        'surge_factors': ['PulseIntensity', 'VolumeImpulse', 'ExhaustionCounter', 'VWAP', 'RSI14', 'Momentum'],
        'sentiment': ['FollowStrength', 'ChaseRisk'],
        # 区间趋势因子（新增）
        'trend_factors': [
            'Trend_40s', 'Trend_90s', 'Trend_1m', 'Trend_5m', 'Trend_15m',
            'Trend_30m', 'Trend_1h', 'HierarchicalTrend',
            'Pullback_1m', 'Pullback_5m', 'Pullback_15m'
        ]
    }
    
    # 反向因子（负值表示买入信号）
    REVERSE_FACTORS = ['ChaseRisk', 'ExhaustionCounter', 'Pullback_1m', 'Pullback_5m', 'Pullback_15m']
    
    # 因子独立权重（含区间趋势因子）
    DEFAULT_FACTOR_WEIGHTS = {
        # 价格动能
        'InstantReturn': 0.05,
        'Acceleration': 0.05,
        'PriceBreakout': 0.05,
        # 量能特征
        'BigOrderInflow': 0.05,
        'VolumeConcentration': 0.05,
        'VPDivergence': 0.05,
        # 订单流
        'OrderEatingSpeed': 0.03,
        'OrderWallStability': 0.03,
        'BigOrderWithdraw': 0.03,
        'BigOrderRatio': 0.03,
        # 市场情绪
        'FollowStrength': 0.025,
        'ChaseRisk': 0.025,
        # 拉升专用
        'PulseIntensity': 0.03,
        'ExhaustionCounter': 0.025,
        'VWAP': 0.025,
        'VolumeImpulse': 0.03,
        'RSI14': 0.02,
        'Momentum': 0.02,
        # 区间趋势因子（新增）
        'Trend_40s': 0.015,
        'Trend_90s': 0.015,
        'Trend_1m': 0.025,
        'Trend_5m': 0.04,    # 核心确认周期，权重较高
        'Trend_15m': 0.03,
        'Trend_30m': 0.02,
        'Trend_1h': 0.015,
        'HierarchicalTrend': 0.04,  # 层级联动，权重较高
        'Pullback_1m': 0.01,
        'Pullback_5m': 0.01,
        'Pullback_15m': 0.01
    }
    
    def __init__(self, config: Optional[Dict] = None):
        """
        初始化得分计算器
        
        Args:
            config: 配置字典
        """
        self.use_factor_weights = config.get('use_factor_weights', False) if config else False
        
        if self.use_factor_weights:
            if config and 'factor_weights' in config:
                self.factor_weights = config['factor_weights'].copy()
            else:
                self.factor_weights = self.DEFAULT_FACTOR_WEIGHTS.copy()
            
            if 'model_confidence' not in self.factor_weights:
                self.factor_weights['model_confidence'] = 0.25
            
            self.factor_weights = self._normalize_factor_weights(self.factor_weights)
            logger.info(f"得分计算器初始化（独立权重模式）")
        else:
            if config and 'group_weights' in config:
                self.weights = config['group_weights']
            elif config and 'weights' in config:
                self.weights = config['weights']
            else:
                self.weights = self.DEFAULT_GROUP_WEIGHTS.copy()
            
            if config and 'factor_groups' in config:
                self.factor_groups = config['factor_groups']
            else:
                self.factor_groups = self.DEFAULT_FACTOR_GROUPS
            
            logger.info(f"得分计算器初始化（组权重模式），权重: {self.weights}")
        
        # 共振配置
        self.resonance_config = config.get('resonance', {}) if config else {}
        self.resonance_enabled = self.resonance_config.get('enabled', True)
        self.min_positive_factors = self.resonance_config.get('min_positive_factors', 3)
        self.min_factor_threshold = self.resonance_config.get('min_factor_threshold', 1.0)
    
    def calculate_composite_score(
        self,
        prob_surge: float,
        factors: Dict[str, float],
        signal_type: str = 'BUY'
    ) -> Dict[str, Any]:
        """
        计算综合得分（重构版）
        
        Args:
            prob_surge: 模型预测的拉升概率 (0-1)
            factors: 因子字典 {factor_name: factor_value}（Z-score，约-3到+3）
            signal_type: 信号类型 BUY/SELL
        
        Returns:
            dict: {
                'composite_score': 综合得分 (0-100),
                'breakdown': 得分明细,
                'resonance_bonus': 共振加分,
                'positive_factors_count': 正向因子数量
            }
        """
        # 1. 模型置信度得分
        model_weight = (self.factor_weights.get('model_confidence', 0.25) 
                       if self.use_factor_weights else self.weights.get('model_confidence', 0.25))
        model_score = prob_surge * 100 * model_weight
        
        breakdown = {'model_confidence': model_score}
        total_score = model_score
        
        # 2. 因子得分
        positive_factors = []  # 记录正向因子
        
        if self.use_factor_weights:
            for factor_name in self.ALL_FACTORS:
                if factor_name in factors and factor_name in self.factor_weights:
                    factor_value = factors[factor_name]
                    factor_weight = self.factor_weights[factor_name]
                    
                    # 处理反向因子
                    if factor_name in self.REVERSE_FACTORS:
                        factor_value = -factor_value
                    
                    # 记录正向因子
                    if factor_value >= self.min_factor_threshold:
                        positive_factors.append(factor_name)
                    
                    # Z-score转换为0-1（使用tanh保持对称性）
                    normalized = self._zscore_to_score(factor_value)
                    factor_score = normalized * 100 * factor_weight
                    
                    group_name = self._get_factor_group(factor_name)
                    if group_name:
                        if group_name not in breakdown:
                            breakdown[group_name] = 0.0
                        breakdown[group_name] += factor_score
                    total_score += factor_score
        else:
            for group_name, factor_names in self.factor_groups.items():
                group_values = []
                for factor_name in factor_names:
                    if factor_name in factors:
                        value = factors[factor_name]
                        
                        # 处理反向因子
                        if factor_name in self.REVERSE_FACTORS:
                            value = -value
                        
                        # 记录正向因子
                        if value >= self.min_factor_threshold:
                            positive_factors.append(factor_name)
                        
                        group_values.append(value)
                
                if group_values:
                    normalized = self._normalize_factor_group(group_values)
                    group_score = normalized * 100 * self.weights.get(group_name, 0)
                    breakdown[group_name] = group_score
                    total_score += group_score
                else:
                    breakdown[group_name] = 0.0
        
        # 3. 因子共振加分（多因子同时为正）
        resonance_bonus = 0.0
        if self.resonance_enabled and len(positive_factors) >= self.min_positive_factors:
            # 每多一个正向因子，加2分，最高10分
            extra_factors = len(positive_factors) - self.min_positive_factors
            resonance_bonus = min(10.0, (extra_factors + 1) * 2)
            total_score += resonance_bonus
        
        # 4. 限制总分在0-100
        total_score = max(0, min(100, total_score))
        
        result = {
            'composite_score': round(total_score, 2),
            'breakdown': {k: round(v, 2) for k, v in breakdown.items()},
            'resonance_bonus': round(resonance_bonus, 2),
            'positive_factors_count': len(positive_factors),
            'positive_factors': positive_factors
        }
        
        return result
    
    def _zscore_to_score(self, zscore: float) -> float:
        """
        将Z-score转换为0-1得分（重构版）
        
        使用tanh函数，保持对称性：
        - zscore = 0 -> score = 0.5
        - zscore = 3 -> score ≈ 0.995
        - zscore = -3 -> score ≈ 0.005
        
        相比sigmoid，tanh更好地保持Z-score的语义
        """
        if np.isnan(zscore):
            return 0.5
        
        # 使用tanh缩放到0-1
        # tanh(x)的范围是(-1, 1)，缩放到(0, 1)
        score = (np.tanh(zscore / 2) + 1) / 2
        
        return float(score)
    
    def _normalize_factor_group(self, values: List[float]) -> float:
        """
        归一化因子组的值到0-1范围（重构版）
        
        因子已经是Z-score，使用tanh映射
        """
        if not values:
            return 0.0
        
        valid_values = [v for v in values if not np.isnan(v)]
        if not valid_values:
            return 0.0
        
        avg_value = np.mean(valid_values)
        
        # 使用tanh映射
        return self._zscore_to_score(avg_value)
    
    def _get_factor_group(self, factor_name: str) -> Optional[str]:
        """获取因子所属的组"""
        for group_name, factor_names in self.factor_groups.items():
            if factor_name in factor_names:
                return group_name
        return None
    
    def _normalize_factor_weights(self, weights: Dict[str, float]) -> Dict[str, float]:
        """归一化因子权重"""
        model_weight = weights.get('model_confidence', 0.25)
        factor_weights = {k: v for k, v in weights.items() if k != 'model_confidence'}
        
        total = sum(factor_weights.values())
        if total == 0:
            num_factors = len(factor_weights)
            if num_factors > 0:
                factor_weights = {k: (1.0 - model_weight) / num_factors for k in factor_weights.keys()}
        else:
            factor_weights = {k: v / total * (1.0 - model_weight) for k, v in factor_weights.items()}
        
        normalized = factor_weights.copy()
        normalized['model_confidence'] = model_weight
        
        return normalized
    
    def set_factor_weights(self, factor_weights: Dict[str, float], use_factor_weights: bool = True):
        """设置因子权重"""
        self.use_factor_weights = use_factor_weights
        if use_factor_weights:
            self.factor_weights = self._normalize_factor_weights(factor_weights)
            logger.info(f"因子权重已更新")
    
    def set_group_weights(self, group_weights: Dict[str, float]):
        """设置因子组权重"""
        self.use_factor_weights = False
        self.weights = group_weights
        logger.info(f"组权重已更新: {self.weights}")
    
    def get_current_weights(self) -> Dict[str, Any]:
        """获取当前权重配置"""
        if self.use_factor_weights:
            return {
                'mode': 'factor_weights',
                'weights': self.factor_weights,
                'all_factors': self.ALL_FACTORS
            }
        else:
            return {
                'mode': 'group_weights',
                'weights': self.weights,
                'factor_groups': self.factor_groups
            }
    
    def calculate_batch_scores(
        self,
        predictions: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """批量计算综合得分"""
        results = []
        
        for pred in predictions:
            try:
                prob_surge = pred.get('probabilities', [0, 0, 0])[1]
                signal_type = pred.get('signal_type', 'BUY')
                
                factors = {}
                top_factors = pred.get('top_factors', {})
                
                if isinstance(top_factors, dict):
                    factors = top_factors
                elif isinstance(top_factors, str):
                    import json
                    try:
                        factors = json.loads(top_factors)
                    except:
                        factors = {}
                
                score_result = self.calculate_composite_score(
                    prob_surge=prob_surge,
                    factors=factors,
                    signal_type=signal_type
                )
                
                pred['composite_score'] = score_result['composite_score']
                pred['score_breakdown'] = score_result['breakdown']
                pred['resonance_bonus'] = score_result['resonance_bonus']
                pred['positive_factors_count'] = score_result['positive_factors_count']
                
                results.append(pred)
                
            except Exception as e:
                logger.error(f"计算得分失败: {e}")
                pred['composite_score'] = 0.0
                pred['score_breakdown'] = {}
                results.append(pred)
        
        return results
    
    def get_top_factors_contribution(
        self,
        factors: Dict[str, float],
        top_n: int = 5
    ) -> List[Dict[str, Any]]:
        """获取贡献最大的N个因子"""
        factor_contributions = []
        
        for factor_name, factor_value in factors.items():
            factor_group = self._get_factor_group(factor_name)
            
            if factor_group:
                # 处理反向因子
                display_value = factor_value
                if factor_name in self.REVERSE_FACTORS:
                    display_value = -factor_value
                
                normalized = self._zscore_to_score(display_value)
                contribution = normalized * 100 * self.weights.get(factor_group, 0)
                
                factor_contributions.append({
                    'factor_name': factor_name,
                    'value': round(factor_value, 2),
                    'zscore': round(factor_value, 2),
                    'group': factor_group,
                    'contribution': round(contribution, 2),
                    'is_positive': display_value >= self.min_factor_threshold
                })
        
        factor_contributions.sort(key=lambda x: abs(x['contribution']), reverse=True)
        
        return factor_contributions[:top_n]


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    
    calculator = ScoreCalculator()
    
    # 测试：使用Z-score格式的因子值
    test_factors = {
        'InstantReturn': 1.5,       # 1.5个标准差以上
        'Acceleration': 1.2,
        'PriceBreakout': 2.0,
        'BigOrderInflow': 1.8,
        'VolumeConcentration': 0.5,
        'VPDivergence': -0.3,
        'OrderEatingSpeed': 1.0,
        'OrderWallStability': 0.2,
        'BigOrderRatio': 1.5,
        'PulseIntensity': 2.2,
        'VolumeImpulse': 1.3,
        'ExhaustionCounter': -0.5,  # 反向因子，负值=好
        'FollowStrength': 0.8,
        'ChaseRisk': -1.0           # 反向因子，负值=好
    }
    
    result = calculator.calculate_composite_score(
        prob_surge=0.75,
        factors=test_factors,
        signal_type='BUY'
    )
    
    print("综合得分测试（重构版）:")
    print(f"  总分: {result['composite_score']}")
    print(f"  共振加分: {result['resonance_bonus']}")
    print(f"  正向因子数: {result['positive_factors_count']}")
    print(f"  正向因子: {result['positive_factors']}")
    print(f"  明细: {result['breakdown']}")
    
    top_factors = calculator.get_top_factors_contribution(test_factors, top_n=5)
    print("\n贡献最大的5个因子:")
    for f in top_factors:
        status = "✓" if f['is_positive'] else "✗"
        print(f"  {status} {f['factor_name']}: Z={f['zscore']:.1f}, 贡献={f['contribution']:.1f}")
