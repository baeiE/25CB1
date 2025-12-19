#!/usr/bin/env python
# coding: utf-8
"""
智能信号过滤器
基于多维度评估过滤低质量信号，提高交易胜率
"""
import logging
from typing import List, Dict, Optional
import numpy as np

logger = logging.getLogger(__name__)


class SignalFilter:
    """
    智能信号过滤器
    
    功能：
    1. 多维度信号质量评估
    2. 综合得分、置信度、因子强度联合过滤
    3. 基于历史胜率的动态阈值调整
    """
    
    def __init__(self, config: Dict):
        """
        初始化信号过滤器
        
        Args:
            config: 配置字典，包含 signal_monitor 配置
        """
        self.config = config.get('signal_monitor', {})
        
        # 基础阈值
        self.min_composite_score = self.config.get('min_composite_score', 75)
        self.min_confidence = self.config.get('buy_threshold', 0.75)
        self.min_signal_strength = self.config.get('min_signal_strength', 0.8)
        
        # 多因子确认
        self.require_multi_factor = self.config.get('require_multi_factor_confirm', True)
        self.min_strong_factors = self.config.get('min_strong_factors', 3)
        
        # 动态阈值调整参数
        self.enable_dynamic_threshold = False  # 暂时关闭，待收集足够数据后启用
        self.win_rate_history = []
        
        logger.info(f"信号过滤器初始化: 得分>={self.min_composite_score}, "
                   f"置信度>={self.min_confidence}, 信号强度>={self.min_signal_strength}")
    
    def filter_signals(self, signals: List[Dict]) -> List[Dict]:
        """
        过滤信号列表
        
        Args:
            signals: 原始信号列表
            
        Returns:
            过滤后的高质量信号列表
        """
        if not signals:
            return []
        
        filtered_signals = []
        filter_stats = {
            'total': len(signals),
            'passed': 0,
            'filtered_by_score': 0,
            'filtered_by_confidence': 0,
            'filtered_by_strength': 0,
            'filtered_by_factors': 0
        }
        
        for signal in signals:
            filter_result = self._evaluate_signal(signal)
            
            if filter_result['passed']:
                filtered_signals.append(signal)
                filter_stats['passed'] += 1
            else:
                # 记录过滤原因
                reason = filter_result['reason']
                if 'score' in reason:
                    filter_stats['filtered_by_score'] += 1
                elif 'confidence' in reason:
                    filter_stats['filtered_by_confidence'] += 1
                elif 'strength' in reason:
                    filter_stats['filtered_by_strength'] += 1
                elif 'factors' in reason:
                    filter_stats['filtered_by_factors'] += 1
        
        # 记录过滤统计
        if filter_stats['total'] > 0:
            pass_rate = filter_stats['passed'] / filter_stats['total'] * 100
            logger.info(f"信号过滤: 原始={filter_stats['total']}, "
                       f"通过={filter_stats['passed']} ({pass_rate:.1f}%), "
                       f"得分过滤={filter_stats['filtered_by_score']}, "
                       f"置信度过滤={filter_stats['filtered_by_confidence']}, "
                       f"强度过滤={filter_stats['filtered_by_strength']}, "
                       f"因子过滤={filter_stats['filtered_by_factors']}")
        
        return filtered_signals
    
    def _evaluate_signal(self, signal: Dict) -> Dict:
        """
        评估单个信号
        
        Args:
            signal: 信号字典
            
        Returns:
            {
                'passed': bool,
                'reason': str,
                'quality_score': float
            }
        """
        # 1. 检查综合得分
        composite_score = signal.get('composite_score', 0)
        if composite_score < self.min_composite_score:
            return {
                'passed': False,
                'reason': f'综合得分过低 ({composite_score:.2f} < {self.min_composite_score})',
                'quality_score': 0
            }
        
        # 2. 检查置信度
        confidence = signal.get('confidence', 0)
        if confidence < self.min_confidence:
            return {
                'passed': False,
                'reason': f'置信度过低 ({confidence:.2%} < {self.min_confidence:.2%})',
                'quality_score': 0
            }
        
        # 3. 检查信号强度
        signal_strength = signal.get('signal_strength', 0)
        if signal_strength < self.min_signal_strength:
            return {
                'passed': False,
                'reason': f'信号强度过低 ({signal_strength:.2f} < {self.min_signal_strength})',
                'quality_score': 0
            }
        
        # 4. 检查多因子确认（如果启用）
        if self.require_multi_factor:
            strong_factors_count = self._count_strong_factors(signal)
            if strong_factors_count < self.min_strong_factors:
                return {
                    'passed': False,
                    'reason': f'强因子数量不足 ({strong_factors_count} < {self.min_strong_factors})',
                    'quality_score': 0
                }
        
        # 5. 计算质量得分（0-100）
        quality_score = self._calculate_quality_score(signal)
        
        return {
            'passed': True,
            'reason': '通过所有过滤条件',
            'quality_score': quality_score
        }
    
    def _count_strong_factors(self, signal: Dict) -> int:
        """
        统计强因子数量
        
        Args:
            signal: 信号字典
            
        Returns:
            强因子数量
        """
        # 从 top_factors 或 score_breakdown 中统计
        top_factors = signal.get('top_factors', {})
        if not top_factors:
            # 如果没有 top_factors，尝试从 score_breakdown 获取
            score_breakdown = signal.get('score_breakdown', {})
            if score_breakdown:
                # 提取高分因子（假设分数 > 0.5 为强因子）
                strong_count = sum(1 for score in score_breakdown.values() if score > 0.5)
                return strong_count
        
        # top_factors 通常包含前N个因子
        # 假设 top_factors 中的因子都是强因子
        return len(top_factors) if top_factors else 0
    
    def _calculate_quality_score(self, signal: Dict) -> float:
        """
        计算信号质量得分
        
        综合考虑：
        - 综合得分（40%）
        - 置信度（30%）
        - 信号强度（20%）
        - 因子质量（10%）
        
        Args:
            signal: 信号字典
            
        Returns:
            质量得分（0-100）
        """
        # 1. 综合得分（已经是0-100）
        composite_score = signal.get('composite_score', 0)
        score_component = composite_score * 0.4
        
        # 2. 置信度（0-1转为0-100）
        confidence = signal.get('confidence', 0)
        confidence_component = confidence * 100 * 0.3
        
        # 3. 信号强度（0-1转为0-100）
        signal_strength = signal.get('signal_strength', 0)
        strength_component = signal_strength * 100 * 0.2
        
        # 4. 因子质量（基于强因子数量）
        strong_factors = self._count_strong_factors(signal)
        factor_quality = min(strong_factors / 5.0, 1.0)  # 最多5个因子
        factor_component = factor_quality * 100 * 0.1
        
        quality_score = score_component + confidence_component + strength_component + factor_component
        
        return round(quality_score, 2)
    
    def filter_buy_signals(self, signals: List[Dict]) -> List[Dict]:
        """
        过滤买入信号
        
        Args:
            signals: 原始信号列表
            
        Returns:
            过滤后的买入信号列表
        """
        # 先按信号类型筛选
        buy_signals = [s for s in signals if s.get('signal_type') == 'BUY']
        
        # 再应用质量过滤
        return self.filter_signals(buy_signals)
    
    def filter_sell_signals(self, signals: List[Dict]) -> List[Dict]:
        """
        过滤卖出信号
        
        Args:
            signals: 原始信号列表
            
        Returns:
            过滤后的卖出信号列表
        """
        # 卖出信号使用较低的阈值
        sell_signals = [s for s in signals if s.get('signal_type') == 'SELL']
        
        # 卖出信号通常要求较低，直接返回符合基本条件的
        sell_threshold = self.config.get('sell_threshold', 0.60)
        filtered = [
            s for s in sell_signals 
            if s.get('confidence', 0) >= sell_threshold
        ]
        
        return filtered
    
    def update_win_rate(self, win_rate: float):
        """
        更新胜率历史（用于动态阈值调整）
        
        Args:
            win_rate: 最新的胜率
        """
        self.win_rate_history.append(win_rate)
        
        # 只保留最近50次记录
        if len(self.win_rate_history) > 50:
            self.win_rate_history = self.win_rate_history[-50:]
        
        # 如果数据足够，可以考虑动态调整阈值
        if self.enable_dynamic_threshold and len(self.win_rate_history) >= 20:
            self._adjust_thresholds()
    
    def _adjust_thresholds(self):
        """
        根据历史胜率动态调整阈值
        """
        avg_win_rate = np.mean(self.win_rate_history[-20:])
        
        # 如果胜率低于50%，提高阈值
        if avg_win_rate < 0.50:
            self.min_composite_score = min(self.min_composite_score + 2, 90)
            self.min_confidence = min(self.min_confidence + 0.02, 0.90)
            logger.info(f"胜率偏低({avg_win_rate:.2%})，提高阈值: "
                       f"得分>={self.min_composite_score}, 置信度>={self.min_confidence:.2%}")
        
        # 如果胜率高于70%，可以略微降低阈值以增加交易机会
        elif avg_win_rate > 0.70:
            self.min_composite_score = max(self.min_composite_score - 1, 70)
            self.min_confidence = max(self.min_confidence - 0.01, 0.70)
            logger.info(f"胜率良好({avg_win_rate:.2%})，略微降低阈值: "
                       f"得分>={self.min_composite_score}, 置信度>={self.min_confidence:.2%}")
    
    def get_filter_stats(self) -> Dict:
        """
        获取过滤器统计信息
        
        Returns:
            统计信息字典
        """
        return {
            'min_composite_score': self.min_composite_score,
            'min_confidence': self.min_confidence,
            'min_signal_strength': self.min_signal_strength,
            'require_multi_factor': self.require_multi_factor,
            'min_strong_factors': self.min_strong_factors,
            'win_rate_history_count': len(self.win_rate_history),
            'avg_win_rate': np.mean(self.win_rate_history) if self.win_rate_history else 0
        }


if __name__ == '__main__':
    # 测试代码
    logging.basicConfig(level=logging.INFO)
    
    # 测试配置
    test_config = {
        'signal_monitor': {
            'min_composite_score': 75,
            'buy_threshold': 0.75,
            'min_signal_strength': 0.8,
            'require_multi_factor_confirm': True,
            'min_strong_factors': 3
        }
    }
    
    # 创建过滤器
    filter = SignalFilter(test_config)
    
    # 测试信号
    test_signals = [
        {
            'symbol': '600000.SH',
            'signal_type': 'BUY',
            'composite_score': 80.5,
            'confidence': 0.78,
            'signal_strength': 0.85,
            'top_factors': {'factor1': 0.9, 'factor2': 0.85, 'factor3': 0.80}
        },
        {
            'symbol': '600001.SH',
            'signal_type': 'BUY',
            'composite_score': 72.0,  # 过低
            'confidence': 0.78,
            'signal_strength': 0.85,
            'top_factors': {'factor1': 0.9}
        },
        {
            'symbol': '600002.SH',
            'signal_type': 'BUY',
            'composite_score': 80.0,
            'confidence': 0.68,  # 过低
            'signal_strength': 0.85,
            'top_factors': {'factor1': 0.9, 'factor2': 0.85}
        }
    ]
    
    # 执行过滤
    filtered = filter.filter_signals(test_signals)
    
    print(f"\n原始信号数量: {len(test_signals)}")
    print(f"过滤后信号数量: {len(filtered)}")
    
    for sig in filtered:
        print(f"\n通过的信号: {sig['symbol']}")
        print(f"  综合得分: {sig['composite_score']:.2f}")
        print(f"  置信度: {sig['confidence']:.2%}")
        print(f"  信号强度: {sig['signal_strength']:.2f}")

