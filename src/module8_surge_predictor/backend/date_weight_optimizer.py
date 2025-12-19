#!/usr/bin/env python
# coding: utf-8
"""
按日期+标的的权重优化器
每个标的一天为一个迭代单位，最终得到该日期的权重配比
"""
import numpy as np
import logging
from typing import Dict, List, Any, Optional, Callable
from copy import deepcopy
import json
from pathlib import Path
from datetime import datetime

logger = logging.getLogger(__name__)


class DateWeightOptimizer:
    """
    按日期+标的的权重优化器
    
    优化流程：
    1. 选择日期 → 获取该日期的标的列表
    2. 对每个标的：
       - 当前权重 → 回测该标的这一天 → 评估结果 → 调整权重
    3. 所有标的完成后 → 得到该日期的最终权重配比
    4. 保存为"日期_配比"，可用于后续回测和应用
    """
    
    # 默认权重配置
    DEFAULT_WEIGHTS = {
        'model_confidence': 0.50,
        'price_momentum': 0.15,
        'volume': 0.15,
        'order_flow': 0.12,
        'surge_factors': 0.06,
        'sentiment': 0.02
    }
    
    def __init__(
        self,
        weights_storage_path: str = 'configs/weight_profiles',
        min_weight: float = 0.01,
        max_weight: float = 0.70,
        adjustment_rate: float = 0.05  # 每次调整幅度5%
    ):
        """
        初始化日期权重优化器
        
        Args:
            weights_storage_path: 权重配比存储路径
            min_weight: 单个权重的最小值
            max_weight: 单个权重的最大值
            adjustment_rate: 每次调整幅度（相对于当前权重）
        """
        self.weights_storage_path = Path(weights_storage_path)
        self.weights_storage_path.mkdir(parents=True, exist_ok=True)
        self.min_weight = min_weight
        self.max_weight = max_weight
        self.adjustment_rate = adjustment_rate
        
        # 权重名称列表
        self.weight_names = list(self.DEFAULT_WEIGHTS.keys())
        
        logger.info(f"日期权重优化器初始化完成，存储路径: {self.weights_storage_path}")
    
    def normalize_weights(self, weights: Dict[str, float]) -> Dict[str, float]:
        """归一化权重，确保总和为1.0"""
        total = sum(weights.values())
        if total == 0:
            return {k: 1.0 / len(weights) for k in weights.keys()}
        
        normalized = {k: v / total for k, v in weights.items()}
        
        # 确保每个权重在范围内
        for k in normalized:
            normalized[k] = max(self.min_weight, min(self.max_weight, normalized[k]))
        
        # 再次归一化
        total = sum(normalized.values())
        normalized = {k: v / total for k, v in normalized.items()}
        
        return normalized
    
    def adjust_weights(
        self,
        current_weights: Dict[str, float],
        symbol_result: Dict[str, Any],
        adjustment_rate: Optional[float] = None
    ) -> Dict[str, float]:
        """
        根据单个标的的回测结果调整权重
        
        Args:
            current_weights: 当前权重
            symbol_result: 标的回测结果，包含：
                - win_rate: 胜率
                - return_pct: 收益率
                - sharpe_ratio: 夏普比率
                - max_drawdown_pct: 最大回撤
            adjustment_rate: 调整幅度（如果为None则使用默认值）
            
        Returns:
            调整后的权重
        """
        if adjustment_rate is None:
            adjustment_rate = self.adjustment_rate
        
        new_weights = deepcopy(current_weights)
        
        # 计算综合得分
        win_rate = symbol_result.get('win_rate', 0)
        return_pct = symbol_result.get('total_return_pct', 0)
        sharpe_ratio = symbol_result.get('sharpe_ratio', 0)
        
        # 归一化指标到[0, 1]
        normalized_win_rate = max(0, min(1, win_rate))
        normalized_return = max(0, min(1, (return_pct + 0.1) / 0.2))
        normalized_sharpe = max(0, min(1, (sharpe_ratio + 2) / 4))
        
        score = normalized_win_rate * 0.4 + normalized_return * 0.3 + normalized_sharpe * 0.3
        
        # 如果得分高，增加模型置信度权重；如果得分低，增加其他因子权重
        if score > 0.6:
            # 表现好，增加模型置信度权重
            delta = current_weights['model_confidence'] * adjustment_rate
            new_weights['model_confidence'] = min(
                self.max_weight,
                current_weights['model_confidence'] + delta
            )
            # 从其他权重中按比例减少
            other_total = sum(v for k, v in current_weights.items() if k != 'model_confidence')
            if other_total > 0:
                for k in new_weights:
                    if k != 'model_confidence':
                        new_weights[k] = current_weights[k] * (1 - delta / other_total)
        else:
            # 表现差，增加其他因子权重
            # 根据哪个因子组表现好来调整（这里简化处理，平均增加）
            delta = current_weights['model_confidence'] * adjustment_rate * 0.5
            new_weights['model_confidence'] = max(
                self.min_weight,
                current_weights['model_confidence'] - delta
            )
            # 向其他权重按比例增加
            other_total = sum(v for k, v in current_weights.items() if k != 'model_confidence')
            if other_total > 0:
                for k in new_weights:
                    if k != 'model_confidence':
                        new_weights[k] = current_weights[k] * (1 + delta / other_total)
        
        return self.normalize_weights(new_weights)
    
    def optimize_for_date(
        self,
        date: str,
        symbols: List[str],
        initial_weights: Optional[Dict[str, float]] = None,
        backtest_callback: Optional[Callable[[str, str, Dict[str, float]], Dict[str, Any]]] = None,
        progress_callback: Optional[Callable[[str, int, int, Dict[str, Any]], None]] = None
    ) -> Dict[str, Any]:
        """
        为指定日期优化权重
        
        Args:
            date: 日期 (YYYY-MM-DD)
            symbols: 标的列表
            initial_weights: 初始权重（如果为None则使用默认权重）
            backtest_callback: 回测回调函数 (date, symbol, weights) -> result
            progress_callback: 进度回调函数 (symbol, current_index, total, result)
            
        Returns:
            优化结果字典
        """
        if initial_weights is None:
            initial_weights = self.DEFAULT_WEIGHTS.copy()
        
        current_weights = deepcopy(initial_weights)
        symbol_results = []
        
        logger.info(f"开始为日期 {date} 优化权重，标的数量: {len(symbols)}")
        
        # 对每个标的进行回测和权重调整
        for idx, symbol in enumerate(symbols):
            logger.info(f"处理标的 {idx+1}/{len(symbols)}: {symbol}")
            
            try:
                # 使用当前权重回测该标的
                if backtest_callback:
                    result = backtest_callback(date, symbol, current_weights)
                else:
                    # 默认回测结果
                    result = {
                        'win_rate': 0.5,
                        'total_return_pct': 0.0,
                        'sharpe_ratio': 0.0,
                        'max_drawdown_pct': 0.05,
                        'total_trades': 0
                    }
                
                # 记录结果
                symbol_results.append({
                    'symbol': symbol,
                    'weights': deepcopy(current_weights),
                    'result': result
                })
                
                # 根据结果调整权重
                current_weights = self.adjust_weights(current_weights, result)
                
                # 进度回调
                if progress_callback:
                    progress_callback(symbol, idx + 1, len(symbols), {
                        'weights': current_weights,
                        'result': result
                    })
                
            except Exception as e:
                logger.error(f"处理标的 {symbol} 失败: {e}")
                continue
        
        # 保存该日期的权重配比
        profile_name = f"{date}_weights"
        self.save_weight_profile(profile_name, current_weights, {
            'date': date,
            'symbols': symbols,
            'symbol_results': symbol_results,
            'initial_weights': initial_weights,
            'final_weights': current_weights
        })
        
        logger.info(f"日期 {date} 权重优化完成，最终权重: {current_weights}")
        
        return {
            'date': date,
            'profile_name': profile_name,
            'initial_weights': initial_weights,
            'final_weights': current_weights,
            'symbol_count': len(symbols),
            'symbol_results': symbol_results
        }
    
    def save_weight_profile(
        self,
        profile_name: str,
        weights: Dict[str, float],
        metadata: Optional[Dict[str, Any]] = None
    ):
        """
        保存权重配比
        
        Args:
            profile_name: 配比名称（如 "2025-11-21_weights"）
            weights: 权重配置
            metadata: 元数据（日期、标的列表、结果等）
        """
        filepath = self.weights_storage_path / f"{profile_name}.json"
        
        data = {
            'profile_name': profile_name,
            'weights': weights,
            'created_at': datetime.now().isoformat(),
            'metadata': metadata or {}
        }
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        logger.info(f"权重配比已保存: {filepath}")
    
    def load_weight_profile(self, profile_name: str) -> Optional[Dict[str, Any]]:
        """
        加载权重配比
        
        Args:
            profile_name: 配比名称
            
        Returns:
            配比数据字典，如果不存在返回None
        """
        filepath = self.weights_storage_path / f"{profile_name}.json"
        
        if not filepath.exists():
            return None
        
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        return data
    
    def list_weight_profiles(self) -> List[Dict[str, Any]]:
        """
        列出所有权重配比
        
        Returns:
            配比列表，每个包含 profile_name, date, weights, created_at
        """
        profiles = []
        
        for filepath in self.weights_storage_path.glob("*.json"):
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                profiles.append({
                    'profile_name': data.get('profile_name', filepath.stem),
                    'date': data.get('metadata', {}).get('date', ''),
                    'weights': data.get('weights', {}),
                    'created_at': data.get('created_at', ''),
                    'symbol_count': len(data.get('metadata', {}).get('symbols', []))
                })
            except Exception as e:
                logger.error(f"加载配比文件失败 {filepath}: {e}")
                continue
        
        # 按日期排序（最新的在前）
        profiles.sort(key=lambda x: x.get('date', ''), reverse=True)
        
        return profiles
    
    def delete_weight_profile(self, profile_name: str) -> bool:
        """
        删除权重配比
        
        Args:
            profile_name: 配比名称
            
        Returns:
            是否成功删除
        """
        filepath = self.weights_storage_path / f"{profile_name}.json"
        
        if filepath.exists():
            filepath.unlink()
            logger.info(f"权重配比已删除: {filepath}")
            return True
        else:
            logger.warning(f"权重配比不存在: {filepath}")
            return False

