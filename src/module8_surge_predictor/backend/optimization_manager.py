#!/usr/bin/env python
# coding: utf-8
"""
优化任务管理器
管理因子权重优化任务的后台执行
"""
import logging
import threading
import time
from datetime import datetime
from typing import Dict, List, Any, Optional, Callable
from copy import deepcopy
import json
from pathlib import Path

from backend.weight_optimizer import WeightOptimizer
from backend.multi_symbol_backtester import MultiSymbolBacktester

logger = logging.getLogger(__name__)


class OptimizationManager:
    """优化任务管理器"""
    
    def __init__(self, db_manager, score_calculator, config: dict):
        """
        初始化
        
        Args:
            db_manager: 数据库管理器
            score_calculator: 打分计算器
            config: 配置字典
        """
        self.db = db_manager
        self.score_calculator = score_calculator
        self.config = config
        
        # 创建优化器和回测器
        self.optimizer = None
        self.backtester = MultiSymbolBacktester(db_manager, config)
        
        # 优化状态
        self.optimization_state = {
            'is_running': False,
            'current_iteration': 0,
            'max_iterations': 0,
            'best_weights': None,
            'best_score': 0,
            'current_weights': None,
            'current_score': 0,
            'history': [],
            'start_time': None,
            'end_time': None,
            'error': None,
            'progress_message': ''
        }
        
        # 优化线程
        self.optimization_thread = None
        self.stop_flag = threading.Event()
        
        # 优化参数
        self.optimization_params = None
        
        # 优化历史记录保存路径
        self.history_dir = Path('optimization_history')
        self.history_dir.mkdir(exist_ok=True)
        
        logger.info("优化任务管理器初始化完成")
    
    def start_optimization(
        self,
        start_date: str,
        end_date: str,
        symbols: List[str],
        min_score: float = 70,
        max_iterations: int = 20,
        initial_weights: Optional[Dict[str, float]] = None
    ) -> Dict[str, Any]:
        """
        启动优化任务
        
        Args:
            start_date: 开始日期 YYYY-MM-DD
            end_date: 结束日期 YYYY-MM-DD
            symbols: 标的列表
            min_score: 最低综合得分
            max_iterations: 最大迭代次数
            initial_weights: 初始权重配置
            
        Returns:
            启动结果
        """
        try:
            # 检查是否已有任务在运行
            if self.optimization_state['is_running']:
                return {
                    'success': False,
                    'message': '已有优化任务正在运行'
                }
            
            # 重置状态
            self.optimization_state = {
                'is_running': True,
                'current_iteration': 0,
                'max_iterations': max_iterations,
                'best_weights': None,
                'best_score': 0,
                'current_weights': initial_weights,
                'current_score': 0,
                'history': [],
                'start_time': datetime.now().isoformat(),
                'end_time': None,
                'error': None,
                'progress_message': '正在初始化优化任务...'
            }
            
            # 保存优化参数
            self.optimization_params = {
                'start_date': start_date,
                'end_date': end_date,
                'symbols': symbols,
                'min_score': min_score,
                'max_iterations': max_iterations,
                'initial_weights': initial_weights
            }
            
            # 重置停止标志
            self.stop_flag.clear()
            
            # 启动后台线程
            self.optimization_thread = threading.Thread(
                target=self._run_optimization_thread,
                daemon=True
            )
            self.optimization_thread.start()
            
            logger.info(f"优化任务已启动: {start_date} 至 {end_date}, {len(symbols)} 个标的")
            
            return {
                'success': True,
                'message': '优化任务已启动',
                'state': self.get_status()
            }
            
        except Exception as e:
            logger.error(f"启动优化任务失败: {e}")
            self.optimization_state['is_running'] = False
            self.optimization_state['error'] = str(e)
            return {
                'success': False,
                'message': str(e)
            }
    
    def _run_optimization_thread(self):
        """后台优化线程"""
        try:
            params = self.optimization_params
            
            # 创建优化器
            self.optimizer = WeightOptimizer(
                initial_weights=params['initial_weights'],
                max_iterations=params['max_iterations']
            )
            
            # 定义多标的回测回调
            def multi_backtest_callback(weights, start_date, end_date, symbols):
                # 检查是否需要停止
                if self.stop_flag.is_set():
                    logger.info("优化任务被用户停止")
                    raise InterruptedError("用户停止优化")
                
                # 更新状态
                self.optimization_state['current_weights'] = weights
                self.optimization_state['progress_message'] = f'正在回测权重配置...'
                
                # 执行多标的回测
                result = self.backtester.run_multi_backtest(
                    symbols=symbols,
                    start_date=start_date,
                    end_date=end_date,
                    weights=weights,
                    min_score=params['min_score'],
                    max_workers=4
                )
                
                return result
            
            # 定义进度回调
            def progress_callback(iteration, result):
                # 检查是否需要停止
                if self.stop_flag.is_set():
                    raise InterruptedError("用户停止优化")
                
                # 更新状态
                self.optimization_state['current_iteration'] = iteration
                self.optimization_state['current_score'] = result.get('score', 0)
                self.optimization_state['current_weights'] = result.get('weights')
                
                if result.get('score', 0) > self.optimization_state['best_score']:
                    self.optimization_state['best_score'] = result.get('score', 0)
                    self.optimization_state['best_weights'] = result.get('weights')
                
                # 记录历史
                history_entry = {
                    'iteration': iteration,
                    'timestamp': datetime.now().isoformat(),
                    'score': result.get('score', 0),
                    'weights': result.get('weights'),
                    'metrics': result.get('metrics', {}),
                    'improvement': result.get('improvement', 0)
                }
                self.optimization_state['history'].append(history_entry)
                
                # 更新进度消息
                progress_pct = int((iteration / params['max_iterations']) * 100)
                self.optimization_state['progress_message'] = (
                    f'迭代 {iteration}/{params["max_iterations"]} ({progress_pct}%) - '
                    f'当前得分: {result.get("score", 0):.4f}, '
                    f'最佳得分: {self.optimization_state["best_score"]:.4f}'
                )
                
                logger.info(self.optimization_state['progress_message'])
            
            # 执行优化
            logger.info("开始执行权重优化...")
            result = self.optimizer.optimize_for_max_capture(
                start_date=params['start_date'],
                end_date=params['end_date'],
                symbols=params['symbols'],
                multi_backtest_callback=multi_backtest_callback,
                max_iterations=params['max_iterations'],
                progress_callback=progress_callback
            )
            
            # 更新最终状态
            self.optimization_state['best_weights'] = result['best_weights']
            self.optimization_state['best_score'] = result['best_score']
            self.optimization_state['end_time'] = datetime.now().isoformat()
            self.optimization_state['progress_message'] = '优化完成'
            
            # 保存优化历史
            self._save_optimization_history()
            
            logger.info(f"优化任务完成: 最佳得分 {result['best_score']:.4f}")
            
        except InterruptedError:
            logger.info("优化任务被中断")
            self.optimization_state['end_time'] = datetime.now().isoformat()
            self.optimization_state['progress_message'] = '优化已停止'
            self.optimization_state['error'] = '用户停止'
            
        except Exception as e:
            logger.error(f"优化任务异常: {e}")
            import traceback
            traceback.print_exc()
            self.optimization_state['end_time'] = datetime.now().isoformat()
            self.optimization_state['error'] = str(e)
            self.optimization_state['progress_message'] = f'优化失败: {str(e)}'
            
        finally:
            self.optimization_state['is_running'] = False
    
    def stop_optimization(self) -> Dict[str, Any]:
        """
        停止优化任务
        
        Returns:
            停止结果
        """
        try:
            if not self.optimization_state['is_running']:
                return {
                    'success': False,
                    'message': '没有正在运行的优化任务'
                }
            
            # 设置停止标志
            self.stop_flag.set()
            
            # 等待线程结束(最多10秒)
            if self.optimization_thread and self.optimization_thread.is_alive():
                self.optimization_thread.join(timeout=10)
            
            logger.info("优化任务已停止")
            
            return {
                'success': True,
                'message': '优化任务已停止',
                'state': self.get_status()
            }
            
        except Exception as e:
            logger.error(f"停止优化任务失败: {e}")
            return {
                'success': False,
                'message': str(e)
            }
    
    def get_status(self) -> Dict[str, Any]:
        """
        获取优化状态
        
        Returns:
            状态字典
        """
        return deepcopy(self.optimization_state)
    
    def get_history(self) -> List[Dict[str, Any]]:
        """
        获取优化历史
        
        Returns:
            历史记录列表
        """
        return deepcopy(self.optimization_state['history'])
    
    def _save_optimization_history(self):
        """保存优化历史到文件"""
        try:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filepath = self.history_dir / f'optimization_{timestamp}.json'
            
            history_data = {
                'timestamp': datetime.now().isoformat(),
                'params': self.optimization_params,
                'state': self.optimization_state,
                'best_weights': self.optimization_state['best_weights'],
                'best_score': self.optimization_state['best_score']
            }
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(history_data, f, indent=2, ensure_ascii=False)
            
            logger.info(f"优化历史已保存: {filepath}")
            
        except Exception as e:
            logger.error(f"保存优化历史失败: {e}")
    
    def load_optimization_history(self, filepath: str) -> Dict[str, Any]:
        """
        加载历史优化记录
        
        Args:
            filepath: 历史文件路径
            
        Returns:
            历史记录
        """
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                history_data = json.load(f)
            
            logger.info(f"历史优化记录已加载: {filepath}")
            return history_data
            
        except Exception as e:
            logger.error(f"加载历史优化记录失败: {e}")
            return {}
    
    def list_history_files(self) -> List[Dict[str, Any]]:
        """
        列出所有历史文件
        
        Returns:
            历史文件列表
        """
        try:
            history_files = []
            
            for filepath in sorted(self.history_dir.glob('optimization_*.json'), reverse=True):
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    
                    history_files.append({
                        'filename': filepath.name,
                        'filepath': str(filepath),
                        'timestamp': data.get('timestamp'),
                        'best_score': data.get('best_score'),
                        'params': data.get('params', {})
                    })
                except Exception as e:
                    logger.warning(f"读取历史文件失败 {filepath}: {e}")
            
            return history_files
            
        except Exception as e:
            logger.error(f"列出历史文件失败: {e}")
            return []
    
    def apply_weights(self, weights: Dict[str, float]) -> Dict[str, Any]:
        """
        应用权重配置到系统
        
        Args:
            weights: 权重配置
            
        Returns:
            应用结果
        """
        try:
            # 更新打分计算器的权重
            if hasattr(self.score_calculator, 'update_weights'):
                self.score_calculator.update_weights(weights)
                logger.info(f"权重已应用到打分计算器: {weights}")
            
            # 保存权重到配置文件
            config_path = Path('configs/factor_weights.json')
            config_path.parent.mkdir(exist_ok=True)
            
            with open(config_path, 'w', encoding='utf-8') as f:
                json.dump({
                    'weights': weights,
                    'updated_at': datetime.now().isoformat()
                }, f, indent=2, ensure_ascii=False)
            
            logger.info(f"权重配置已保存: {config_path}")
            
            return {
                'success': True,
                'message': '权重已成功应用',
                'weights': weights
            }
            
        except Exception as e:
            logger.error(f"应用权重失败: {e}")
            return {
                'success': False,
                'message': str(e)
            }

