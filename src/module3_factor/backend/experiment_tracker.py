# coding: utf-8
"""
因子参数效果追踪系统
记录参数调整和回测结果，支持效果对比
"""
import yaml
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional

class FactorExperimentTracker:
    """因子参数实验追踪器"""
    
    def __init__(self, config_file: str = "configs/factor_experiments.yaml"):
        self.config_file = Path(config_file)
        self.experiments = self._load_experiments()
    
    def _load_experiments(self) -> Dict:
        """加载实验记录"""
        if self.config_file.exists():
            with open(self.config_file, 'r', encoding='utf-8') as f:
                return yaml.safe_load(f) or {'experiments': []}
        return {'experiments': []}
    
    def _save_experiments(self):
        """保存实验记录"""
        self.config_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.config_file, 'w', encoding='utf-8') as f:
            yaml.dump(self.experiments, f, allow_unicode=True, default_flow_style=False)
    
    def create_experiment(self, description: str, params: Dict) -> str:
        """
        创建新实验
        
        Args:
            description: 实验描述
            params: 参数配置字典
        
        Returns:
            实验ID
        """
        exp_id = f"exp_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        
        experiment = {
            'id': exp_id,
            'description': description,
            'created_at': datetime.now().isoformat(),
            'params': params,
            'results': {
                'backtest_return': None,
                'win_rate': None,
                'sharpe_ratio': None,
                'max_drawdown': None,
                'total_trades': None
            },
            'status': 'running',
            'notes': ''
        }
        
        self.experiments['experiments'].append(experiment)
        self._save_experiments()
        
        return exp_id
    
    def update_experiment_results(self, exp_id: str, results: Dict):
        """
        更新实验结果
        
        Args:
            exp_id: 实验ID
            results: 结果字典 {
                'backtest_return': float,
                'win_rate': float,
                'sharpe_ratio': float,
                'max_drawdown': float,
                'total_trades': int
            }
        """
        for exp in self.experiments['experiments']:
            if exp['id'] == exp_id:
                exp['results'].update(results)
                exp['status'] = 'completed'
                exp['completed_at'] = datetime.now().isoformat()
                self._save_experiments()
                return True
        return False
    
    def get_experiment(self, exp_id: str) -> Optional[Dict]:
        """获取实验详情"""
        for exp in self.experiments['experiments']:
            if exp['id'] == exp_id:
                return exp
        return None
    
    def list_experiments(self, status: Optional[str] = None) -> List[Dict]:
        """
        列出所有实验
        
        Args:
            status: 过滤状态 ('running', 'completed')
        """
        exps = self.experiments['experiments']
        if status:
            exps = [e for e in exps if e['status'] == status]
        return sorted(exps, key=lambda x: x['created_at'], reverse=True)
    
    def get_best_experiment(self) -> Optional[Dict]:
        """获取最佳实验（按收益率排序）"""
        completed = self.list_experiments('completed')
        if not completed:
            return None
        
        # 按收益率排序
        completed.sort(
            key=lambda x: x['results'].get('backtest_return', -999),
            reverse=True
        )
        return completed[0] if completed else None

# 全局实例
_tracker = None

def get_tracker() -> FactorExperimentTracker:
    """获取全局追踪器实例"""
    global _tracker
    if _tracker is None:
        _tracker = FactorExperimentTracker()
    return _tracker

