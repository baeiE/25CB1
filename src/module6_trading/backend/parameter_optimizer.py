#!/usr/bin/env python
# coding: utf-8
"""
参数优化器

实现三阶段优化：
1. 单区间参数优化（网格搜索）
2. 组合权重优化
3. 迭代收敛优化

作者: AI助手
日期: 2025-12-10
"""

import pandas as pd
import numpy as np
from typing import Optional, Dict, List, Tuple, Any, Callable
from dataclasses import dataclass, field
from itertools import product
import json
import os
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


@dataclass
class OptimizationResult:
    """优化结果"""
    params: Dict[str, Any]
    score: float
    metrics: Dict[str, float]
    iteration: int = 0
    
    def to_dict(self) -> Dict:
        return {
            'params': self.params,
            'score': self.score,
            'metrics': self.metrics,
            'iteration': self.iteration
        }


@dataclass
class ParameterSpace:
    """参数搜索空间"""
    name: str
    values: List[Any]
    current_value: Any = None
    best_value: Any = None
    
    def __post_init__(self):
        if self.current_value is None and self.values:
            self.current_value = self.values[len(self.values) // 2]


class GridSearchOptimizer:
    """
    网格搜索优化器
    
    用于单区间参数优化
    """
    
    def __init__(self, param_spaces: Dict[str, ParameterSpace],
                 objective_fn: Callable[[Dict], float],
                 maximize: bool = True):
        """
        Args:
            param_spaces: {参数名: ParameterSpace}
            objective_fn: 目标函数，接收参数字典，返回评分
            maximize: 是否最大化目标函数
        """
        self.param_spaces = param_spaces
        self.objective_fn = objective_fn
        self.maximize = maximize
        
        self.best_params: Optional[Dict] = None
        self.best_score: Optional[float] = None
        self.history: List[OptimizationResult] = []
    
    def optimize(self, max_iterations: Optional[int] = None) -> OptimizationResult:
        """
        执行网格搜索
        
        Args:
            max_iterations: 最大迭代次数（可选）
            
        Returns:
            OptimizationResult: 最优结果
        """
        # 生成所有参数组合
        param_names = list(self.param_spaces.keys())
        param_values = [self.param_spaces[name].values for name in param_names]
        
        all_combinations = list(product(*param_values))
        
        if max_iterations and len(all_combinations) > max_iterations:
            # 随机采样
            indices = np.random.choice(len(all_combinations), max_iterations, replace=False)
            all_combinations = [all_combinations[i] for i in indices]
        
        logger.info(f"网格搜索: {len(all_combinations)} 个参数组合")
        
        best_score = float('-inf') if self.maximize else float('inf')
        best_params = None
        best_metrics = {}
        
        for i, values in enumerate(all_combinations):
            # 构建参数字典
            params = dict(zip(param_names, values))
            
            try:
                # 评估
                result = self.objective_fn(params)
                
                if isinstance(result, dict):
                    score = result.get('score', 0.0)
                    metrics = result
                else:
                    score = float(result)
                    metrics = {'score': score}
                
                # 记录历史
                self.history.append(OptimizationResult(
                    params=params.copy(),
                    score=score,
                    metrics=metrics,
                    iteration=i
                ))
                
                # 更新最优
                is_better = (score > best_score) if self.maximize else (score < best_score)
                if is_better:
                    best_score = score
                    best_params = params.copy()
                    best_metrics = metrics.copy()
                    logger.info(f"  新最优: 迭代{i}, 评分={score:.4f}")
                
            except Exception as e:
                logger.warning(f"  迭代{i}失败: {e}")
                continue
            
            # 进度
            if (i + 1) % 10 == 0:
                logger.info(f"  进度: {i+1}/{len(all_combinations)}")
        
        self.best_params = best_params
        self.best_score = best_score
        
        # 更新参数空间的最优值
        if best_params:
            for name, value in best_params.items():
                if name in self.param_spaces:
                    self.param_spaces[name].best_value = value
        
        return OptimizationResult(
            params=best_params or {},
            score=best_score,
            metrics=best_metrics
        )


class SingleIntervalOptimizer:
    """
    单区间参数优化器
    
    优化单个时间区间的参数
    """
    
    # 默认参数搜索空间
    DEFAULT_PARAM_SPACES = {
        'buy_threshold': ParameterSpace('buy_threshold', [0.50, 0.55, 0.60, 0.65, 0.70]),
        'sell_threshold': ParameterSpace('sell_threshold', [0.35, 0.40, 0.45, 0.50]),
        'gain_speed_threshold': ParameterSpace('gain_speed_threshold', [0.2, 0.4, 0.6, 0.8, 1.0]),
        'volume_ratio_threshold': ParameterSpace('volume_ratio_threshold', [1.2, 1.5, 2.0, 2.5, 3.0]),
        'pullback_threshold': ParameterSpace('pullback_threshold', [0.3, 0.35, 0.4, 0.45, 0.5]),
    }
    
    def __init__(self, interval_name: str, backtest_fn: Callable,
                 param_spaces: Optional[Dict[str, ParameterSpace]] = None):
        """
        Args:
            interval_name: 区间名称（T1-T10）
            backtest_fn: 回测函数
            param_spaces: 自定义参数空间
        """
        self.interval_name = interval_name
        self.backtest_fn = backtest_fn
        self.param_spaces = param_spaces or self.DEFAULT_PARAM_SPACES.copy()
        
        self.optimizer: Optional[GridSearchOptimizer] = None
        self.best_result: Optional[OptimizationResult] = None
    
    def optimize(self, max_iterations: int = 100) -> OptimizationResult:
        """执行单区间优化"""
        logger.info(f"开始优化区间 {self.interval_name}")
        
        def objective(params: Dict) -> Dict:
            # 构建区间参数
            interval_params = {self.interval_name: params}
            
            # 执行回测
            result = self.backtest_fn(interval_params)
            
            # 计算综合评分
            returns = result.get('total_return', 0.0)
            win_rate = result.get('win_rate', 0.5)
            trade_count = result.get('trade_count', 0)
            max_drawdown = result.get('max_drawdown', 0.0)
            
            # 评分公式
            score = (
                returns * 100 * 0.4 +
                win_rate * 100 * 0.3 +
                min(trade_count, 20) * 0.2 +
                (1 - abs(max_drawdown)) * 100 * 0.1
            )
            
            return {
                'score': score,
                'total_return': returns,
                'win_rate': win_rate,
                'trade_count': trade_count,
                'max_drawdown': max_drawdown
            }
        
        self.optimizer = GridSearchOptimizer(
            param_spaces=self.param_spaces,
            objective_fn=objective,
            maximize=True
        )
        
        self.best_result = self.optimizer.optimize(max_iterations)
        
        logger.info(f"区间 {self.interval_name} 优化完成:")
        logger.info(f"  最优评分: {self.best_result.score:.4f}")
        logger.info(f"  最优参数: {self.best_result.params}")
        
        return self.best_result


class ComboWeightOptimizer:
    """
    组合权重优化器
    
    优化各区间的权重分配
    """
    
    def __init__(self, interval_names: List[str], backtest_fn: Callable,
                 weight_values: Optional[List[float]] = None):
        """
        Args:
            interval_names: 区间名称列表
            backtest_fn: 回测函数
            weight_values: 可选的权重值
        """
        self.interval_names = interval_names
        self.backtest_fn = backtest_fn
        self.weight_values = weight_values or [0.05, 0.08, 0.10, 0.12, 0.15, 0.20]
        
        self.best_weights: Optional[Dict[str, float]] = None
        self.best_score: Optional[float] = None
        self.history: List[Dict] = []
    
    def optimize(self, max_iterations: int = 500,
                 constraint_sum: float = 1.0) -> Dict[str, float]:
        """
        优化权重
        
        Args:
            max_iterations: 最大迭代次数
            constraint_sum: 权重总和约束
            
        Returns:
            最优权重字典
        """
        logger.info(f"开始权重优化: {len(self.interval_names)} 个区间")
        
        best_score = float('-inf')
        best_weights = {}
        
        # 随机采样权重组合
        for i in range(max_iterations):
            # 随机生成权重
            raw_weights = np.random.dirichlet(np.ones(len(self.interval_names)))
            weights = {name: w for name, w in zip(self.interval_names, raw_weights)}
            
            try:
                # 执行回测
                result = self.backtest_fn(weights)
                
                # 计算评分
                returns = result.get('total_return', 0.0)
                win_rate = result.get('win_rate', 0.5)
                trade_count = result.get('trade_count', 0)
                sharpe = result.get('sharpe_ratio', 0.0)
                
                score = (
                    returns * 100 * 0.35 +
                    win_rate * 100 * 0.25 +
                    sharpe * 10 * 0.25 +
                    min(trade_count, 30) * 0.15
                )
                
                self.history.append({
                    'weights': weights.copy(),
                    'score': score,
                    'metrics': result
                })
                
                if score > best_score:
                    best_score = score
                    best_weights = weights.copy()
                    logger.info(f"  新最优: 迭代{i}, 评分={score:.4f}")
                
            except Exception as e:
                logger.warning(f"  迭代{i}失败: {e}")
                continue
            
            if (i + 1) % 50 == 0:
                logger.info(f"  进度: {i+1}/{max_iterations}")
        
        self.best_weights = best_weights
        self.best_score = best_score
        
        logger.info(f"权重优化完成:")
        logger.info(f"  最优评分: {best_score:.4f}")
        logger.info(f"  最优权重: {best_weights}")
        
        return best_weights


class IterativeConvergenceOptimizer:
    """
    迭代收敛优化器
    
    使用衰减率进行精细调整
    """
    
    def __init__(self, initial_params: Dict[str, Any],
                 backtest_fn: Callable,
                 decay_rate: float = 0.5,
                 min_improvement: float = 0.001):
        """
        Args:
            initial_params: 初始参数
            backtest_fn: 回测函数
            decay_rate: 衰减率
            min_improvement: 最小改进阈值
        """
        self.current_params = initial_params.copy()
        self.backtest_fn = backtest_fn
        self.decay_rate = decay_rate
        self.min_improvement = min_improvement
        
        self.best_params: Optional[Dict] = None
        self.best_score: Optional[float] = None
        self.history: List[OptimizationResult] = []
    
    def optimize(self, max_iterations: int = 50) -> OptimizationResult:
        """
        执行迭代优化
        
        Args:
            max_iterations: 最大迭代次数
            
        Returns:
            最优结果
        """
        logger.info("开始迭代收敛优化")
        
        # 初始评估
        initial_result = self.backtest_fn(self.current_params)
        current_score = self._calculate_score(initial_result)
        
        self.best_params = self.current_params.copy()
        self.best_score = current_score
        
        adjustment_scale = 1.0
        no_improvement_count = 0
        
        for iteration in range(max_iterations):
            improved = False
            
            # 对每个参数进行微调
            for param_name, param_value in self.current_params.items():
                if not isinstance(param_value, (int, float)):
                    continue
                
                # 尝试增加和减少
                delta = abs(param_value) * 0.1 * adjustment_scale
                if delta < 0.001:
                    delta = 0.01
                
                for direction in [1, -1]:
                    new_value = param_value + direction * delta
                    
                    # 约束范围
                    if param_name.endswith('_threshold') and 'pct' not in param_name:
                        new_value = max(0.1, min(0.9, new_value))
                    elif 'pct' in param_name:
                        new_value = max(0.005, min(0.2, new_value))
                    
                    # 测试新参数
                    test_params = self.current_params.copy()
                    test_params[param_name] = new_value
                    
                    try:
                        result = self.backtest_fn(test_params)
                        score = self._calculate_score(result)
                        
                        if score > self.best_score + self.min_improvement:
                            self.best_score = score
                            self.best_params = test_params.copy()
                            self.current_params = test_params.copy()
                            improved = True
                            
                            self.history.append(OptimizationResult(
                                params=test_params.copy(),
                                score=score,
                                metrics=result,
                                iteration=iteration
                            ))
                            
                            logger.info(f"  迭代{iteration}: {param_name} -> {new_value:.4f}, 评分={score:.4f}")
                            break
                    
                    except Exception as e:
                        continue
                
                if improved:
                    break
            
            if not improved:
                no_improvement_count += 1
                if no_improvement_count >= 3:
                    # 减小调整幅度
                    adjustment_scale *= self.decay_rate
                    no_improvement_count = 0
                    logger.info(f"  调整幅度衰减至: {adjustment_scale:.4f}")
                    
                    if adjustment_scale < 0.01:
                        logger.info("  收敛完成")
                        break
        
        logger.info(f"迭代优化完成:")
        logger.info(f"  最优评分: {self.best_score:.4f}")
        logger.info(f"  最优参数: {self.best_params}")
        
        return OptimizationResult(
            params=self.best_params,
            score=self.best_score,
            metrics={}
        )
    
    def _calculate_score(self, result: Dict) -> float:
        """计算综合评分"""
        returns = result.get('total_return', 0.0)
        win_rate = result.get('win_rate', 0.5)
        trade_count = result.get('trade_count', 0)
        max_drawdown = result.get('max_drawdown', 0.0)
        
        score = (
            returns * 100 * 0.4 +
            win_rate * 100 * 0.3 +
            min(trade_count, 20) * 0.2 +
            (1 - abs(max_drawdown)) * 100 * 0.1
        )
        
        return score


class FullParameterOptimizer:
    """
    完整参数优化器
    
    组合三阶段优化流程
    """
    
    def __init__(self, backtest_fn: Callable,
                 interval_names: Optional[List[str]] = None,
                 output_dir: str = 'reports/optimization'):
        """
        Args:
            backtest_fn: 回测函数
            interval_names: 区间名称列表
            output_dir: 输出目录
        """
        self.backtest_fn = backtest_fn
        self.interval_names = interval_names or ['T1', 'T2', 'T3', 'T4', 'T5', 
                                                   'T6', 'T7', 'T8', 'T9', 'T10']
        self.output_dir = output_dir
        
        os.makedirs(output_dir, exist_ok=True)
        
        self.interval_params: Dict[str, Dict] = {}
        self.weights: Dict[str, float] = {}
        self.global_params: Dict[str, Any] = {}
        self.optimization_results: List[Dict] = []
    
    def run_full_optimization(self,
                             single_interval_iterations: int = 50,
                             weight_iterations: int = 200,
                             convergence_iterations: int = 30) -> Dict:
        """
        执行完整优化流程
        
        Args:
            single_interval_iterations: 单区间优化迭代次数
            weight_iterations: 权重优化迭代次数
            convergence_iterations: 收敛优化迭代次数
            
        Returns:
            最终优化结果
        """
        logger.info("=" * 60)
        logger.info("开始完整参数优化")
        logger.info("=" * 60)
        
        # 阶段1: 单区间优化
        logger.info("\n[阶段1] 单区间参数优化")
        for interval_name in self.interval_names:
            optimizer = SingleIntervalOptimizer(
                interval_name=interval_name,
                backtest_fn=lambda p: self.backtest_fn({'interval_params': p})
            )
            result = optimizer.optimize(max_iterations=single_interval_iterations)
            self.interval_params[interval_name] = result.params
            
            self.optimization_results.append({
                'stage': 'single_interval',
                'interval': interval_name,
                'params': result.params,
                'score': result.score,
                'metrics': result.metrics
            })
        
        # 阶段2: 组合权重优化
        logger.info("\n[阶段2] 组合权重优化")
        weight_optimizer = ComboWeightOptimizer(
            interval_names=self.interval_names,
            backtest_fn=lambda w: self.backtest_fn({
                'interval_params': self.interval_params,
                'weights': w
            })
        )
        self.weights = weight_optimizer.optimize(max_iterations=weight_iterations)
        
        self.optimization_results.append({
            'stage': 'weight_optimization',
            'weights': self.weights,
            'score': weight_optimizer.best_score
        })
        
        # 阶段3: 迭代收敛
        logger.info("\n[阶段3] 迭代收敛优化")
        
        # 合并所有参数
        all_params = {
            'min_buy_score': 60.0,
            'min_buy_intervals': 3,
            'min_sell_score': 50.0,
            'min_sell_intervals': 2,
            'stop_loss_pct': 0.02,
            'trailing_stop_pct': 0.015,
            'take_profit_pct': 0.05,
            'pullback_threshold': 0.4,
        }
        
        convergence_optimizer = IterativeConvergenceOptimizer(
            initial_params=all_params,
            backtest_fn=lambda p: self.backtest_fn({
                'interval_params': self.interval_params,
                'weights': self.weights,
                'global_params': p
            })
        )
        
        final_result = convergence_optimizer.optimize(max_iterations=convergence_iterations)
        self.global_params = final_result.params
        
        self.optimization_results.append({
            'stage': 'convergence',
            'params': final_result.params,
            'score': final_result.score
        })
        
        # 保存结果
        self._save_results()
        
        logger.info("\n" + "=" * 60)
        logger.info("优化完成!")
        logger.info("=" * 60)
        
        return {
            'interval_params': self.interval_params,
            'weights': self.weights,
            'global_params': self.global_params,
            'final_score': final_result.score,
            'optimization_history': self.optimization_results
        }
    
    def _save_results(self):
        """保存优化结果"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        result = {
            'timestamp': timestamp,
            'interval_params': self.interval_params,
            'weights': self.weights,
            'global_params': self.global_params,
            'optimization_history': self.optimization_results
        }
        
        filepath = os.path.join(self.output_dir, f'optimization_result_{timestamp}.json')
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2, ensure_ascii=False, default=str)
        
        logger.info(f"优化结果已保存至: {filepath}")
        
        # 同时保存最新结果
        latest_filepath = os.path.join(self.output_dir, 'latest_optimization.json')
        with open(latest_filepath, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2, ensure_ascii=False, default=str)


if __name__ == '__main__':
    print("参数优化器测试")
    
    # 模拟回测函数
    def mock_backtest(params: Dict) -> Dict:
        # 模拟回测结果
        np.random.seed(hash(str(params)) % 2**32)
        
        return {
            'total_return': np.random.uniform(-0.1, 0.2),
            'win_rate': np.random.uniform(0.4, 0.7),
            'trade_count': np.random.randint(5, 30),
            'max_drawdown': np.random.uniform(0.01, 0.1),
            'sharpe_ratio': np.random.uniform(-0.5, 2.0)
        }
    
    # 测试网格搜索
    print("\n1. 网格搜索测试")
    param_spaces = {
        'threshold': ParameterSpace('threshold', [0.5, 0.6, 0.7]),
        'window': ParameterSpace('window', [10, 20, 30])
    }
    
    optimizer = GridSearchOptimizer(
        param_spaces=param_spaces,
        objective_fn=lambda p: mock_backtest(p)['total_return'],
        maximize=True
    )
    result = optimizer.optimize()
    print(f"最优参数: {result.params}")
    print(f"最优评分: {result.score:.4f}")
    
    # 测试权重优化
    print("\n2. 权重优化测试")
    weight_optimizer = ComboWeightOptimizer(
        interval_names=['T1', 'T2', 'T3'],
        backtest_fn=mock_backtest
    )
    best_weights = weight_optimizer.optimize(max_iterations=50)
    print(f"最优权重: {best_weights}")
    
    # 测试迭代收敛
    print("\n3. 迭代收敛测试")
    initial_params = {'threshold': 0.5, 'window': 20}
    conv_optimizer = IterativeConvergenceOptimizer(
        initial_params=initial_params,
        backtest_fn=mock_backtest
    )
    final_result = conv_optimizer.optimize(max_iterations=20)
    print(f"最终参数: {final_result.params}")
    print(f"最终评分: {final_result.score:.4f}")
    
    print("\n测试完成!")

