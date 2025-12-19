#!/usr/bin/env python
# coding: utf-8
"""
多标的并行回测器
支持对多个可转债并行执行回测
"""
import pandas as pd
import numpy as np
from datetime import datetime, date
from typing import Dict, List, Any, Optional
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
import sys
import os

# 添加路径以导入其他模块
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../../module6_trading/backend'))

logger = logging.getLogger(__name__)


class MultiSymbolBacktester:
    """多标的并行回测器"""
    
    def __init__(self, db_manager, config: dict):
        """
        初始化
        
        Args:
            db_manager: 数据库管理器
            config: 配置字典
        """
        self.db = db_manager
        self.config = config
        
        logger.info("多标的回测器初始化完成")
    
    def get_all_subscribed_symbols(self) -> List[str]:
        """
        从数据库获取所有已订阅的标的列表
        
        Returns:
            标的代码列表
        """
        try:
            conn = self.db.conn
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT DISTINCT level2_symbol
                FROM market_data
                WHERE level3_type = 'INFO'
                ORDER BY level2_symbol
            """)
            
            symbols = [row[0] for row in cursor.fetchall()]
            cursor.close()
            
            logger.info(f"获取到 {len(symbols)} 个已订阅标的")
            return symbols
            
        except Exception as e:
            logger.error(f"获取订阅标的列表失败: {e}")
            return []
    
    def run_multi_backtest(
        self,
        symbols: List[str],
        start_date: str,
        end_date: str,
        weights: Dict[str, float],
        min_score: float = 70,
        max_workers: int = 4,
        progress_callback: Optional[callable] = None
    ) -> Dict[str, Any]:
        """
        对多个标的并行执行回测
        
        Args:
            symbols: 标的列表,如果为['all']则获取所有订阅标的
            start_date: 开始日期 YYYY-MM-DD
            end_date: 结束日期 YYYY-MM-DD
            weights: 因子权重配置
            min_score: 最低综合得分
            max_workers: 最大并行线程数
            progress_callback: 进度回调函数
            
        Returns:
            {
                'success': bool,
                'total_capture_rate': 整体捕获率,
                'symbol_results': {symbol: 详细结果},
                'aggregate_stats': 汇总统计,
                'weights': 使用的权重配置
            }
        """
        try:
            logger.info(f"开始多标的回测: {start_date} 至 {end_date}")
            
            # 处理symbols参数
            if symbols == ['all'] or symbols == 'all':
                symbols = self.get_all_subscribed_symbols()
                if not symbols:
                    return {
                        'success': False,
                        'message': '未找到任何订阅标的',
                        'symbol_results': {},
                        'aggregate_stats': {}
                    }
            
            total_symbols = len(symbols)
            logger.info(f"回测标的数量: {total_symbols}")
            
            if progress_callback:
                progress_callback(0, f'准备回测 {total_symbols} 个标的...')
            
            # 导入回测引擎
            from historical_backtest import HistoricalBacktester
            
            # 结果容器
            symbol_results = {}
            failed_symbols = []
            completed_count = 0
            
            # 使用线程池并行回测
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                # 提交所有任务
                future_to_symbol = {}
                for symbol in symbols:
                    # 为每个标的创建独立的回测器实例
                    backtester = HistoricalBacktester(self.db, self.config)
                    
                    # 提交回测任务
                    future = executor.submit(
                        backtester.run_backtest,
                        start_date=start_date,
                        end_date=end_date,
                        min_score=min_score,
                        signal_type=None,
                        max_positions=5,
                        symbol=symbol,
                        progress_callback=None  # 单个标的不需要进度回调
                    )
                    future_to_symbol[future] = symbol
                
                # 收集结果
                for future in as_completed(future_to_symbol):
                    symbol = future_to_symbol[future]
                    completed_count += 1
                    
                    try:
                        result = future.result(timeout=300)  # 5分钟超时
                        symbol_results[symbol] = result
                        
                        if result.get('success'):
                            logger.info(f"✓ {symbol} 回测完成: {result.get('trades_count', 0)} 笔交易")
                        else:
                            logger.warning(f"✗ {symbol} 回测失败: {result.get('message', 'Unknown error')}")
                            failed_symbols.append(symbol)
                            
                    except Exception as e:
                        logger.error(f"✗ {symbol} 回测异常: {e}")
                        failed_symbols.append(symbol)
                        symbol_results[symbol] = {
                            'success': False,
                            'message': str(e)
                        }
                    
                    # 更新进度
                    if progress_callback:
                        progress = int((completed_count / total_symbols) * 100)
                        progress_callback(
                            progress,
                            f'已完成 {completed_count}/{total_symbols} 个标的 (失败: {len(failed_symbols)})'
                        )
            
            # 汇总统计
            aggregate_stats = self._aggregate_results(symbol_results)
            
            logger.info(f"多标的回测完成: 成功 {total_symbols - len(failed_symbols)}/{total_symbols}")
            
            return {
                'success': True,
                'total_symbols': total_symbols,
                'successful_symbols': total_symbols - len(failed_symbols),
                'failed_symbols': failed_symbols,
                'symbol_results': symbol_results,
                'aggregate_stats': aggregate_stats,
                'weights': weights,
                'start_date': start_date,
                'end_date': end_date
            }
            
        except Exception as e:
            logger.error(f"多标的回测失败: {e}")
            import traceback
            traceback.print_exc()
            return {
                'success': False,
                'message': str(e),
                'symbol_results': {},
                'aggregate_stats': {}
            }
    
    def _aggregate_results(self, symbol_results: Dict[str, Dict]) -> Dict[str, Any]:
        """
        汇总所有标的的回测结果
        
        Args:
            symbol_results: {symbol: 回测结果} 字典
            
        Returns:
            汇总统计
        """
        try:
            # 过滤出成功的结果
            successful_results = [
                res for res in symbol_results.values()
                if res.get('success') and res.get('stats')
            ]
            
            if not successful_results:
                return {
                    'total_trades': 0,
                    'total_pnl': 0,
                    'avg_win_rate': 0,
                    'avg_return_pct': 0,
                    'avg_capture_rate': 0,
                    'avg_sharpe_ratio': 0,
                    'avg_max_drawdown': 0,
                    'avg_buy_timing': 0,
                    'avg_sell_timing': 0
                }
            
            # 提取所有统计指标
            all_stats = [res['stats'] for res in successful_results]
            
            # 汇总计算
            total_trades = sum(s.get('total_trades', 0) for s in all_stats)
            total_pnl = sum(s.get('total_pnl', 0) for s in all_stats)
            
            # 加权平均(按交易次数加权)
            weights = [s.get('total_trades', 0) for s in all_stats]
            total_weight = sum(weights) if sum(weights) > 0 else 1
            
            def weighted_avg(key):
                values = [s.get(key, 0) * w for s, w in zip(all_stats, weights)]
                return sum(values) / total_weight if total_weight > 0 else 0
            
            return {
                'total_symbols': len(successful_results),
                'total_trades': total_trades,
                'total_pnl': round(total_pnl, 2),
                'avg_win_rate': round(weighted_avg('win_rate'), 4),
                'avg_return_pct': round(weighted_avg('total_return_pct'), 4),
                'avg_capture_rate': round(weighted_avg('capture_rate'), 4),
                'avg_sharpe_ratio': round(weighted_avg('sharpe_ratio'), 4),
                'avg_max_drawdown': round(weighted_avg('max_drawdown_pct'), 4),
                'avg_buy_timing': round(weighted_avg('avg_buy_timing'), 4),
                'avg_sell_timing': round(weighted_avg('avg_sell_timing'), 4),
                
                # 最佳/最差表现
                'best_symbol': self._find_best_symbol(symbol_results),
                'worst_symbol': self._find_worst_symbol(symbol_results),
                
                # 分布统计
                'win_rate_distribution': self._calculate_distribution(all_stats, 'win_rate'),
                'capture_rate_distribution': self._calculate_distribution(all_stats, 'capture_rate')
            }
            
        except Exception as e:
            logger.error(f"汇总结果失败: {e}")
            return {}
    
    def _find_best_symbol(self, symbol_results: Dict[str, Dict]) -> Optional[Dict]:
        """找出表现最好的标的"""
        try:
            best_score = -float('inf')
            best_symbol = None
            best_stats = None
            
            for symbol, result in symbol_results.items():
                if not result.get('success') or not result.get('stats'):
                    continue
                
                stats = result['stats']
                # 综合得分 = 捕获率 * 0.5 + 胜率 * 0.3 + 收益率 * 0.2
                score = (
                    stats.get('capture_rate', 0) * 0.5 +
                    stats.get('win_rate', 0) * 0.3 +
                    stats.get('total_return_pct', 0) * 0.2
                )
                
                if score > best_score:
                    best_score = score
                    best_symbol = symbol
                    best_stats = stats
            
            if best_symbol:
                return {
                    'symbol': best_symbol,
                    'score': round(best_score, 4),
                    'stats': best_stats
                }
            return None
            
        except Exception as e:
            logger.error(f"查找最佳标的失败: {e}")
            return None
    
    def _find_worst_symbol(self, symbol_results: Dict[str, Dict]) -> Optional[Dict]:
        """找出表现最差的标的"""
        try:
            worst_score = float('inf')
            worst_symbol = None
            worst_stats = None
            
            for symbol, result in symbol_results.items():
                if not result.get('success') or not result.get('stats'):
                    continue
                
                stats = result['stats']
                score = (
                    stats.get('capture_rate', 0) * 0.5 +
                    stats.get('win_rate', 0) * 0.3 +
                    stats.get('total_return_pct', 0) * 0.2
                )
                
                if score < worst_score:
                    worst_score = score
                    worst_symbol = symbol
                    worst_stats = stats
            
            if worst_symbol:
                return {
                    'symbol': worst_symbol,
                    'score': round(worst_score, 4),
                    'stats': worst_stats
                }
            return None
            
        except Exception as e:
            logger.error(f"查找最差标的失败: {e}")
            return None
    
    def _calculate_distribution(self, all_stats: List[Dict], key: str) -> Dict:
        """计算指标分布"""
        try:
            values = [s.get(key, 0) for s in all_stats if s.get(key) is not None]
            
            if not values:
                return {}
            
            return {
                'min': round(min(values), 4),
                'max': round(max(values), 4),
                'mean': round(np.mean(values), 4),
                'median': round(np.median(values), 4),
                'std': round(np.std(values), 4)
            }
            
        except Exception as e:
            logger.error(f"计算分布失败: {e}")
            return {}

