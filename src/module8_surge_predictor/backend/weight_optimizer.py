#!/usr/bin/env python
# coding: utf-8
"""
因子权重优化器（重构版）

重构说明：
- 加入胜率约束（胜率必须>55%）
- 增加信号质量指标
- 优化评估函数，平衡捕获率和胜率
"""
import numpy as np
import logging
from typing import Dict, List, Any, Optional, Callable, Tuple
from copy import deepcopy
import json
from pathlib import Path

logger = logging.getLogger(__name__)


class WeightOptimizer:
    """
    因子权重优化器（重构版）
    
    优化目标：
    1. 捕获率：尽可能多地捕获拉升行情
    2. 胜率约束：必须达到最低胜率要求
    3. 风险控制：控制最大回撤
    """
    
    # 默认权重配置（含区间趋势因子）
    DEFAULT_WEIGHTS = {
        'model_confidence': 0.20,  # 降低到20%
        'price_momentum': 0.15,    # 调整到15%
        'volume': 0.15,            # 调整到15%
        'order_flow': 0.12,        # 调整到12%
        'surge_factors': 0.13,     # 调整到13%
        'sentiment': 0.05,         # 保持5%
        'trend_factors': 0.20      # 区间趋势因子20%（新增）
    }
    
    # 区间因子独立权重配置
    DEFAULT_TREND_FACTOR_WEIGHTS = {
        'Trend_40s': 0.015,
        'Trend_90s': 0.015,
        'Trend_1m': 0.025,
        'Trend_5m': 0.04,    # 核心确认周期
        'Trend_15m': 0.03,
        'Trend_30m': 0.02,
        'Trend_1h': 0.015,
        'HierarchicalTrend': 0.04  # 层级联动
    }
    
    def __init__(
        self,
        initial_weights: Optional[Dict[str, float]] = None,
        min_weight: float = 0.02,  # 提高最小权重
        max_weight: float = 0.50,  # 降低最大权重
        max_iterations: int = 20,
        convergence_threshold: float = 0.001,
        min_improvement: float = 0.001,
        min_iterations: int = 5,
        # 新增：约束条件
        min_win_rate: float = 0.55,  # 最低胜率要求
        min_trades: int = 10         # 最低交易次数
    ):
        """
        初始化权重优化器（重构版）
        
        Args:
            initial_weights: 初始权重配置
            min_weight: 单个权重的最小值
            max_weight: 单个权重的最大值
            max_iterations: 最大迭代次数
            convergence_threshold: 收敛阈值
            min_improvement: 最小改进阈值
            min_iterations: 最小迭代次数
            min_win_rate: 最低胜率要求（新增）
            min_trades: 最低交易次数（新增）
        """
        self.initial_weights = initial_weights or self.DEFAULT_WEIGHTS.copy()
        self.current_weights = deepcopy(self.initial_weights)
        self.min_weight = min_weight
        self.max_weight = max_weight
        self.max_iterations = max_iterations
        self.convergence_threshold = convergence_threshold
        self.min_improvement = min_improvement
        self.min_iterations = min_iterations
        
        # 约束条件
        self.min_win_rate = min_win_rate
        self.min_trades = min_trades
        
        # 优化历史
        self.optimization_history = []
        self.best_weights = deepcopy(self.initial_weights)
        self.best_score = -np.inf
        
        # 权重名称列表
        self.weight_names = list(self.initial_weights.keys())
        
        # 区间因子权重（新增）
        self.trend_factor_weights = deepcopy(self.DEFAULT_TREND_FACTOR_WEIGHTS)
        self.best_trend_weights = deepcopy(self.trend_factor_weights)
        
        logger.info(f"权重优化器初始化完成，初始权重: {self.initial_weights}")
        logger.info(f"区间因子权重: {self.trend_factor_weights}")
        logger.info(f"约束条件: 最低胜率={min_win_rate:.0%}, 最低交易次数={min_trades}")
    
    def normalize_weights(self, weights: Dict[str, float]) -> Dict[str, float]:
        """归一化权重，确保总和为1.0"""
        total = sum(weights.values())
        if total == 0:
            return {k: 1.0 / len(weights) for k in weights.keys()}
        
        normalized = {k: v / total for k, v in weights.items()}
        
        for k in normalized:
            normalized[k] = max(self.min_weight, min(self.max_weight, normalized[k]))
        
        total = sum(normalized.values())
        normalized = {k: v / total for k, v in normalized.items()}
        
        return normalized
    
    def generate_candidate_weights(
        self,
        base_weights: Dict[str, float],
        iteration: int,
        adjustment_rate: Optional[float] = None
    ) -> List[Dict[str, float]]:
        """生成候选权重配置"""
        if adjustment_rate is None:
            if iteration == 1:
                adjustment_rate = 0.10
            elif iteration == 2:
                adjustment_rate = 0.05
            elif iteration == 3:
                adjustment_rate = 0.02
            else:
                adjustment_rate = 0.01
        
        candidates = []
        
        # 策略1：对每个权重分别增加和减少
        for weight_name in self.weight_names:
            new_weights = deepcopy(base_weights)
            delta = base_weights[weight_name] * adjustment_rate
            new_weights[weight_name] = min(
                self.max_weight,
                base_weights[weight_name] + delta
            )
            other_total = sum(v for k, v in base_weights.items() if k != weight_name)
            if other_total > 0:
                for k in new_weights:
                    if k != weight_name:
                        new_weights[k] = base_weights[k] * (1 - delta / other_total)
            new_weights = self.normalize_weights(new_weights)
            candidates.append(new_weights)
            
            new_weights = deepcopy(base_weights)
            delta = base_weights[weight_name] * adjustment_rate
            new_weights[weight_name] = max(
                self.min_weight,
                base_weights[weight_name] - delta
            )
            other_total = sum(v for k, v in base_weights.items() if k != weight_name)
            if other_total > 0:
                for k in new_weights:
                    if k != weight_name:
                        new_weights[k] = base_weights[k] * (1 + delta / other_total)
            new_weights = self.normalize_weights(new_weights)
            candidates.append(new_weights)
        
        # 策略2：随机扰动
        for _ in range(3):
            new_weights = deepcopy(base_weights)
            for weight_name in self.weight_names:
                noise = np.random.uniform(-adjustment_rate * 0.5, adjustment_rate * 0.5)
                new_weights[weight_name] = max(
                    self.min_weight,
                    min(self.max_weight, base_weights[weight_name] * (1 + noise))
                )
            new_weights = self.normalize_weights(new_weights)
            candidates.append(new_weights)
        
        # 策略3（新增）：探索性调整，大幅改变单个权重
        if iteration <= 3:
            for weight_name in self.weight_names:
                # 尝试将某个权重设为最大
                new_weights = {k: self.min_weight for k in self.weight_names}
                new_weights[weight_name] = self.max_weight
                candidates.append(self.normalize_weights(new_weights))
        
        return candidates
    
    def evaluate_weights(
        self,
        weights: Dict[str, float],
        backtest_callback: Callable[[Dict[str, float]], Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        评估权重配置（重构版）
        
        新评分公式：
        - 如果不满足约束条件，给予惩罚
        - 综合得分 = 捕获率 * 0.5 + 胜率 * 0.3 + 交易质量 * 0.2
        """
        try:
            backtest_result = backtest_callback(weights)
            
            # 提取指标
            capture_rate = backtest_result.get('capture_rate', 0)
            win_rate = backtest_result.get('win_rate', 0)
            return_pct = backtest_result.get('total_return_pct', 0)
            sharpe_ratio = backtest_result.get('sharpe_ratio', 0)
            max_drawdown = abs(backtest_result.get('max_drawdown_pct', 0))
            total_trades = backtest_result.get('total_trades', 0)
            
            # 约束检查
            constraints_satisfied = True
            penalty = 0.0
            
            # 胜率约束
            if win_rate < self.min_win_rate:
                constraints_satisfied = False
                penalty += (self.min_win_rate - win_rate) * 2  # 惩罚系数
                logger.debug(f"胜率不满足约束: {win_rate:.2%} < {self.min_win_rate:.0%}")
            
            # 交易次数约束
            if total_trades < self.min_trades:
                constraints_satisfied = False
                penalty += (self.min_trades - total_trades) * 0.05  # 惩罚系数
                logger.debug(f"交易次数不满足约束: {total_trades} < {self.min_trades}")
            
            # 归一化指标
            normalized_capture = max(0, min(1, capture_rate))
            normalized_win_rate = max(0, min(1, win_rate))
            normalized_return = max(0, min(1, (return_pct + 0.1) / 0.2))
            normalized_sharpe = max(0, min(1, (sharpe_ratio + 2) / 4))
            normalized_drawdown = max(0, min(1, 1 - max_drawdown / 0.1))
            
            # 交易质量得分
            quality_score = (
                normalized_return * 0.4 +
                normalized_sharpe * 0.3 +
                normalized_drawdown * 0.3
            )
            
            # 综合得分（重构版：更平衡的权重）
            # 捕获率 50% + 胜率 30% + 交易质量 20%
            score = (
                normalized_capture * 0.50 +
                normalized_win_rate * 0.30 +
                quality_score * 0.20
            )
            
            # 应用惩罚
            score = max(0, score - penalty)
            
            return {
                'score': score,
                'constraints_satisfied': constraints_satisfied,
                'penalty': penalty,
                'metrics': {
                    'capture_rate': capture_rate,
                    'win_rate': win_rate,
                    'total_return_pct': return_pct,
                    'sharpe_ratio': sharpe_ratio,
                    'max_drawdown_pct': max_drawdown,
                    'total_trades': total_trades,
                    'avg_buy_timing': backtest_result.get('avg_buy_timing', 0),
                    'avg_sell_timing': backtest_result.get('avg_sell_timing', 0)
                },
                'weights': weights,
                'backtest_result': backtest_result
            }
        except Exception as e:
            logger.error(f"评估权重失败: {e}")
            return {
                'score': -np.inf,
                'constraints_satisfied': False,
                'metrics': {},
                'weights': weights,
                'error': str(e)
            }
    
    def optimize(
        self,
        backtest_callback: Callable[[Dict[str, float]], Dict[str, Any]],
        progress_callback: Optional[Callable[[int, Dict[str, Any]], None]] = None
    ) -> Dict[str, Any]:
        """执行权重优化"""
        self.current_weights = deepcopy(self.initial_weights)
        self.best_weights = deepcopy(self.initial_weights)
        self.best_score = -np.inf
        self.optimization_history = []
        
        # 跟踪满足约束的最佳结果
        best_constrained_result = None
        
        logger.info("开始权重优化...")
        
        # 评估初始权重
        initial_result = self.evaluate_weights(self.current_weights, backtest_callback)
        self.best_score = initial_result['score']
        
        if initial_result.get('constraints_satisfied', False):
            best_constrained_result = initial_result
        
        self.optimization_history.append({
            'iteration': 0,
            'weights': deepcopy(self.current_weights),
            'result': initial_result
        })
        
        if progress_callback:
            progress_callback(0, {
                'iteration': 0,
                'weights': self.current_weights,
                'score': initial_result['score'],
                'metrics': initial_result['metrics'],
                'constraints_satisfied': initial_result.get('constraints_satisfied', False)
            })
        
        # 迭代优化
        for iteration in range(1, self.max_iterations + 1):
            logger.info(f"迭代 {iteration}/{self.max_iterations}")
            
            candidates = self.generate_candidate_weights(
                self.current_weights,
                iteration
            )
            
            best_candidate = None
            best_candidate_score = -np.inf
            
            for candidate_weights in candidates:
                result = self.evaluate_weights(candidate_weights, backtest_callback)
                
                # 优先选择满足约束的候选
                if result['score'] > best_candidate_score:
                    best_candidate_score = result['score']
                    best_candidate = result
                
                # 跟踪满足约束的最佳结果
                if result.get('constraints_satisfied', False):
                    if best_constrained_result is None or result['score'] > best_constrained_result['score']:
                        best_constrained_result = result
            
            improvement = best_candidate_score - self.best_score
            
            if improvement > self.min_improvement:
                self.best_score = best_candidate_score
                self.best_weights = deepcopy(best_candidate['weights'])
                self.current_weights = deepcopy(best_candidate['weights'])
                
                constraints_status = "✓约束满足" if best_candidate.get('constraints_satisfied') else "✗约束不满足"
                logger.info(f"迭代 {iteration}: 找到更好的权重，得分: {best_candidate_score:.4f}, {constraints_status}")
            else:
                logger.info(f"迭代 {iteration}: 未找到更好的权重")
            
            self.optimization_history.append({
                'iteration': iteration,
                'weights': deepcopy(self.current_weights),
                'result': best_candidate,
                'improvement': improvement
            })
            
            if progress_callback:
                progress_callback(iteration, {
                    'iteration': iteration,
                    'weights': self.current_weights,
                    'score': best_candidate_score,
                    'metrics': best_candidate['metrics'] if best_candidate else {},
                    'improvement': improvement,
                    'best_score': self.best_score,
                    'constraints_satisfied': best_candidate.get('constraints_satisfied', False) if best_candidate else False
                })
            
            # 收敛检查
            if iteration >= self.min_iterations:
                prev_weights = self.optimization_history[-2]['weights']
                weight_change = sum(
                    abs(self.current_weights[k] - prev_weights[k])
                    for k in self.weight_names
                )
                
                if weight_change < self.convergence_threshold:
                    recent_improvements = [
                        h['improvement'] for h in self.optimization_history[-3:]
                    ]
                    if all(imp <= self.min_improvement for imp in recent_improvements):
                        logger.info(f"迭代 {iteration}: 权重已收敛")
                        break
            
            if iteration >= max(self.min_iterations, 5):
                recent_improvements = [
                    h['improvement'] for h in self.optimization_history[-5:]
                ]
                if all(imp <= self.min_improvement for imp in recent_improvements):
                    logger.info(f"迭代 {iteration}: 连续5轮无改进，停止优化")
                    break
        
        # 如果最佳结果不满足约束，但有满足约束的结果，使用后者
        final_result = self.optimization_history[-1]['result']
        if not final_result.get('constraints_satisfied', False) and best_constrained_result is not None:
            logger.info("最佳结果不满足约束，使用满足约束的最佳结果")
            self.best_weights = deepcopy(best_constrained_result['weights'])
            self.best_score = best_constrained_result['score']
        
        return {
            'best_weights': self.best_weights,
            'best_score': self.best_score,
            'initial_weights': self.initial_weights,
            'initial_score': initial_result['score'],
            'improvement': self.best_score - initial_result['score'],
            'iterations': len(self.optimization_history) - 1,
            'history': self.optimization_history,
            'constraints_satisfied': (best_constrained_result is not None),
            'final_metrics': self.optimization_history[-1]['result'].get('metrics', {})
        }
    
    def optimize_for_max_capture(
        self,
        start_date: str,
        end_date: str,
        symbols: List[str],
        multi_backtest_callback: Callable[[Dict[str, float], str, str, List[str]], Dict[str, Any]],
        max_iterations: int = 20,
        progress_callback: Optional[Callable[[int, Dict[str, Any]], None]] = None
    ) -> Dict[str, Any]:
        """针对最大捕获率进行权重优化"""
        self.max_iterations = max_iterations
        
        def backtest_wrapper(weights: Dict[str, float]) -> Dict[str, Any]:
            result = multi_backtest_callback(weights, start_date, end_date, symbols)
            
            if not result.get('success'):
                logger.warning(f"回测失败: {result.get('message', 'Unknown error')}")
                return {
                    'capture_rate': 0,
                    'win_rate': 0,
                    'total_return_pct': 0,
                    'sharpe_ratio': 0,
                    'max_drawdown_pct': 0.1,
                    'total_trades': 0,
                    'avg_buy_timing': 0,
                    'avg_sell_timing': 0
                }
            
            agg_stats = result.get('aggregate_stats', {})
            return {
                'capture_rate': agg_stats.get('avg_capture_rate', 0),
                'win_rate': agg_stats.get('avg_win_rate', 0),
                'total_return_pct': agg_stats.get('avg_return_pct', 0),
                'sharpe_ratio': agg_stats.get('avg_sharpe_ratio', 0),
                'max_drawdown_pct': agg_stats.get('avg_max_drawdown', 0),
                'total_trades': agg_stats.get('total_trades', 0),
                'avg_buy_timing': agg_stats.get('avg_buy_timing', 0),
                'avg_sell_timing': agg_stats.get('avg_sell_timing', 0),
                'total_symbols': result.get('total_symbols', 0),
                'successful_symbols': result.get('successful_symbols', 0)
            }
        
        return self.optimize(backtest_wrapper, progress_callback)
    
    def save_weights(self, filepath: str):
        """保存权重配置到文件"""
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump({
                'weights': self.best_weights,
                'score': self.best_score,
                'constraints': {
                    'min_win_rate': self.min_win_rate,
                    'min_trades': self.min_trades
                },
                'history': self.optimization_history
            }, f, indent=2, ensure_ascii=False)
        logger.info(f"权重配置已保存到: {filepath}")
    
    def load_weights(self, filepath: str):
        """从文件加载权重配置"""
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)
        self.best_weights = data['weights']
        self.best_score = data.get('score', 0)
        self.optimization_history = data.get('history', [])
        
        # 加载约束条件
        constraints = data.get('constraints', {})
        self.min_win_rate = constraints.get('min_win_rate', 0.55)
        self.min_trades = constraints.get('min_trades', 10)
        
        # 加载区间因子权重
        if 'trend_factor_weights' in data:
            self.trend_factor_weights = data['trend_factor_weights']
            self.best_trend_weights = deepcopy(self.trend_factor_weights)
        
        logger.info(f"权重配置已从文件加载: {filepath}")
    
    def optimize_trend_factors(
        self,
        backtest_func: Callable,
        trend_weight_ranges: Optional[Dict[str, Tuple[float, float]]] = None,
        n_trials: int = 20,
        progress_callback: Optional[Callable] = None
    ) -> Dict:
        """
        优化区间趋势因子权重
        
        Args:
            backtest_func: 回测函数，接收 trend_weights 参数，返回性能指标
            trend_weight_ranges: 各因子权重范围，如 {'Trend_5m': (0.02, 0.10)}
            n_trials: 随机搜索次数
            progress_callback: 进度回调函数
            
        Returns:
            优化结果字典
        """
        logger.info("=" * 60)
        logger.info("开始区间因子权重优化")
        logger.info("=" * 60)
        
        # 默认权重范围
        default_ranges = {
            'Trend_40s': (0.005, 0.03),
            'Trend_90s': (0.005, 0.03),
            'Trend_1m': (0.01, 0.05),
            'Trend_5m': (0.02, 0.08),   # 核心因子，范围更大
            'Trend_15m': (0.01, 0.05),
            'Trend_30m': (0.01, 0.04),
            'Trend_1h': (0.005, 0.03),
            'HierarchicalTrend': (0.02, 0.08)  # 综合因子，范围更大
        }
        
        ranges = trend_weight_ranges or default_ranges
        
        best_trend_weights = deepcopy(self.trend_factor_weights)
        best_score = -np.inf
        trial_results = []
        
        for trial in range(n_trials):
            # 随机采样权重
            candidate_weights = {}
            for factor_name, (min_w, max_w) in ranges.items():
                candidate_weights[factor_name] = np.random.uniform(min_w, max_w)
            
            # 归一化
            total = sum(candidate_weights.values())
            if total > 0:
                candidate_weights = {k: v / total * 0.20 for k, v in candidate_weights.items()}
            
            # 运行回测
            try:
                result = backtest_func(candidate_weights)
                
                # 计算综合得分
                win_rate = result.get('win_rate', 0)
                total_return = result.get('total_return_pct', 0)
                sharpe = result.get('sharpe_ratio', 0)
                total_trades = result.get('total_trades', 0)
                
                # 综合得分（胜率40% + 收益30% + 夏普30%）
                score = 0
                if total_trades >= self.min_trades:
                    if win_rate >= self.min_win_rate:
                        score = win_rate * 40 + max(0, total_return) * 30 + max(0, sharpe) * 30
                    else:
                        score = -100  # 胜率不达标，惩罚
                else:
                    score = -200  # 交易次数不足，更大惩罚
                
                trial_results.append({
                    'trial': trial + 1,
                    'weights': candidate_weights,
                    'score': score,
                    'metrics': result
                })
                
                if score > best_score:
                    best_score = score
                    best_trend_weights = deepcopy(candidate_weights)
                    logger.info(f"[{trial+1}/{n_trials}] ✓ 新最优: score={score:.2f}, "
                               f"win_rate={win_rate:.1%}, return={total_return:.2%}")
                
                if progress_callback:
                    progress_callback(trial + 1, n_trials, score)
            
            except Exception as e:
                logger.error(f"[{trial+1}/{n_trials}] 回测失败: {e}")
        
        # 更新最优权重
        self.best_trend_weights = best_trend_weights
        self.trend_factor_weights = deepcopy(best_trend_weights)
        
        # 生成报告
        optimization_result = {
            'best_trend_weights': best_trend_weights,
            'best_score': best_score,
            'n_trials': n_trials,
            'trial_results': sorted(trial_results, key=lambda x: x['score'], reverse=True)[:10],
            'weight_ranges': ranges
        }
        
        logger.info("\n" + "=" * 60)
        logger.info("区间因子权重优化完成")
        logger.info(f"最优权重: {best_trend_weights}")
        logger.info(f"最优得分: {best_score:.2f}")
        logger.info("=" * 60)
        
        return optimization_result
    
    def get_combined_weights(self) -> Dict:
        """获取组合权重（组权重 + 区间因子权重）"""
        return {
            'group_weights': self.best_weights,
            'trend_factor_weights': self.best_trend_weights
        }
    
    def save_all_weights(self, filepath: str):
        """保存所有权重配置到文件"""
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump({
                'weights': self.best_weights,
                'trend_factor_weights': self.best_trend_weights,
                'score': self.best_score,
                'constraints': {
                    'min_win_rate': self.min_win_rate,
                    'min_trades': self.min_trades
                },
                'history': self.optimization_history
            }, f, indent=2, ensure_ascii=False)
        logger.info(f"所有权重配置已保存到: {filepath}")


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    
    def mock_backtest(weights):
        import random
        # 模拟：model_confidence权重越低，胜率越高
        model_weight = weights.get('model_confidence', 0.5)
        base_win_rate = 0.6 - model_weight * 0.2  # model_confidence越低，胜率越高
        
        return {
            'capture_rate': random.uniform(0.3, 0.7),
            'win_rate': base_win_rate + random.uniform(-0.05, 0.05),
            'total_return_pct': random.uniform(-0.03, 0.05),
            'sharpe_ratio': random.uniform(-0.5, 1.5),
            'max_drawdown_pct': random.uniform(0, 0.08),
            'total_trades': random.randint(10, 30)
        }
    
    optimizer = WeightOptimizer(max_iterations=10, min_win_rate=0.55)
    result = optimizer.optimize(mock_backtest)
    
    print("\n优化结果:")
    print(f"最佳权重: {result['best_weights']}")
    print(f"最佳得分: {result['best_score']:.4f}")
    print(f"约束满足: {result.get('constraints_satisfied', 'N/A')}")
    print(f"改进: {result['improvement']:.4f}")
    print(f"迭代次数: {result['iterations']}")
