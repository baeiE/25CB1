#!/usr/bin/env python
# coding: utf-8
"""
层级联动趋势策略回测器

支持多周期趋势策略的历史回测和性能评估

作者: AI助手
日期: 2025-11-29
"""
import pandas as pd
import numpy as np
from datetime import datetime, date, timedelta, time
from typing import Dict, List, Optional, Tuple, Any
import logging
import json
from pathlib import Path

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))))

from src.module8_surge_predictor.backend.strategies.hierarchical_trend_strategy import (
    HierarchicalTrendStrategy, SignalType, StrategySignal, Trade, Position
)

logger = logging.getLogger(__name__)


class HierarchicalBacktester:
    """
    层级联动趋势策略回测器
    
    功能：
    - 历史数据回测
    - 多标的并行回测
    - 性能指标计算
    - 回测报告生成
    """
    
    def __init__(self, config: Dict[str, Any]):
        """
        初始化回测器
        
        Args:
            config: 回测配置
        """
        # 资金配置
        self.initial_capital = config.get('initial_capital', 100000)
        self.commission_rate = config.get('commission_rate', 0.0003)
        self.slippage = config.get('slippage', 0.0001)
        
        # 策略配置
        self.strategy = HierarchicalTrendStrategy(config)
        
        # 运行时状态
        self.cash = self.initial_capital
        self.equity_curve: List[Dict] = []
        self.trade_history: List[Dict] = []
        self.signal_history: List[Dict] = []
        
        # 统计
        self.stats = {
            'start_time': None,
            'end_time': None,
            'total_days': 0,
            'trading_days': 0
        }
        
        logger.info(f"层级回测器初始化:")
        logger.info(f"  初始资金: {self.initial_capital:,.0f}")
        logger.info(f"  佣金率: {self.commission_rate*100:.2f}%")
        logger.info(f"  滑点: {self.slippage*100:.3f}%")
    
    def run(
        self,
        price_data: Dict[str, pd.DataFrame],
        start_date: Optional[date] = None,
        end_date: Optional[date] = None
    ) -> Dict:
        """
        运行回测
        
        Args:
            price_data: {symbol: DataFrame with 'price', 'timestamp', 'volume'}
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            回测结果字典
        """
        logger.info("=" * 60)
        logger.info("开始层级趋势策略回测")
        logger.info("=" * 60)
        
        # 重置状态
        self._reset()
        
        # 合并所有时间戳
        all_timestamps = self._merge_timestamps(price_data, start_date, end_date)
        
        if not all_timestamps:
            logger.warning("没有可用的时间戳数据")
            return self._generate_empty_report()
        
        self.stats['start_time'] = all_timestamps[0]
        self.stats['end_time'] = all_timestamps[-1]
        
        logger.info(f"回测区间: {all_timestamps[0]} ~ {all_timestamps[-1]}")
        logger.info(f"时间点数: {len(all_timestamps)}")
        logger.info(f"标的数量: {len(price_data)}")
        
        # 按时间遍历
        for ts in all_timestamps:
            # 记录权益
            current_equity = self._calculate_equity(ts, price_data)
            self.equity_curve.append({
                'timestamp': ts,
                'equity': current_equity,
                'cash': self.cash,
                'positions': len(self.strategy.positions)
            })
            
            # 处理每个标的
            for symbol, df in price_data.items():
                self._process_symbol(symbol, df, ts)
        
        # 收盘处理：清仓所有持仓
        self._close_all_positions(all_timestamps[-1], price_data)
        
        # 生成报告
        report = self._generate_report()
        
        logger.info("=" * 60)
        logger.info("回测完成")
        logger.info(f"  总收益率: {report['metrics']['total_return']*100:.2f}%")
        logger.info(f"  年化收益: {report['metrics']['annual_return']*100:.2f}%")
        logger.info(f"  夏普比率: {report['metrics']['sharpe_ratio']:.2f}")
        logger.info(f"  最大回撤: {report['metrics']['max_drawdown']*100:.2f}%")
        logger.info(f"  胜率: {report['metrics']['win_rate']*100:.1f}%")
        logger.info(f"  盈亏比: {report['metrics']['profit_ratio']:.2f}")
        logger.info(f"  总交易次数: {report['metrics']['total_trades']}")
        logger.info("=" * 60)
        
        return report
    
    def _reset(self):
        """重置状态"""
        self.cash = self.initial_capital
        self.equity_curve = []
        self.trade_history = []
        self.signal_history = []
        self.strategy.reset()
    
    def _merge_timestamps(
        self,
        price_data: Dict[str, pd.DataFrame],
        start_date: Optional[date],
        end_date: Optional[date]
    ) -> List[datetime]:
        """合并所有标的的时间戳"""
        all_ts = set()
        
        for symbol, df in price_data.items():
            if 'timestamp' in df.columns:
                ts_series = pd.to_datetime(df['timestamp'])
            elif df.index.name == 'timestamp':
                ts_series = df.index
            else:
                continue
            
            for ts in ts_series:
                # 日期筛选
                if start_date and ts.date() < start_date:
                    continue
                if end_date and ts.date() > end_date:
                    continue
                    
                # 只保留交易时间
                if self._is_trading_time(ts):
                    all_ts.add(ts)
        
        return sorted(list(all_ts))
    
    def _is_trading_time(self, ts: datetime) -> bool:
        """检查是否在交易时间"""
        if ts.weekday() >= 5:
            return False
        
        t = ts.time()
        morning = time(9, 30) <= t <= time(11, 30)
        afternoon = time(13, 0) <= t <= time(15, 0)
        
        return morning or afternoon
    
    def _process_symbol(self, symbol: str, df: pd.DataFrame, ts: datetime):
        """处理单个标的"""
        # 确保时间戳列存在
        if 'timestamp' in df.columns:
            df_ts = df.set_index('timestamp')
        else:
            df_ts = df
        
        # 查找当前时间点
        if ts not in df_ts.index:
            return
        
        current_idx = list(df_ts.index).index(ts)
        current_price = float(df_ts.loc[ts, 'price'])
        
        # 生成信号
        signal = self.strategy.generate_signal(
            symbol=symbol,
            price_data=df.reset_index() if 'timestamp' not in df.columns else df,
            current_idx=current_idx,
            current_price=current_price,
            current_time=ts
        )
        
        # 记录信号
        self.signal_history.append(signal.to_dict())
        
        # 执行交易
        if self.strategy.should_buy(signal):
            trade = self.strategy.execute_buy(
                symbol=symbol,
                signal=signal,
                available_capital=self.cash,
                current_price=current_price * (1 + self.slippage),  # 买入滑点
                current_time=ts
            )
            if trade:
                # 扣除资金和佣金
                cost = trade.quantity * trade.price * (1 + self.commission_rate)
                self.cash -= cost
                self.trade_history.append(trade.to_dict())
        
        elif self.strategy.should_sell(signal):
            trade = self.strategy.execute_sell(
                symbol=symbol,
                signal=signal,
                current_price=current_price * (1 - self.slippage),  # 卖出滑点
                current_time=ts
            )
            if trade:
                # 回收资金
                proceeds = trade.quantity * trade.price * (1 - self.commission_rate)
                self.cash += proceeds
                self.trade_history.append(trade.to_dict())
    
    def _calculate_equity(self, ts: datetime, price_data: Dict[str, pd.DataFrame]) -> float:
        """计算当前权益"""
        equity = self.cash
        
        for symbol, position in self.strategy.positions.items():
            if symbol in price_data:
                df = price_data[symbol]
                if 'timestamp' in df.columns:
                    df_ts = df.set_index('timestamp')
                else:
                    df_ts = df
                
                if ts in df_ts.index:
                    current_price = float(df_ts.loc[ts, 'price'])
                    equity += position.quantity * current_price
        
        return equity
    
    def _close_all_positions(self, ts: datetime, price_data: Dict[str, pd.DataFrame]):
        """收盘清仓"""
        for symbol in list(self.strategy.positions.keys()):
            if symbol in price_data:
                df = price_data[symbol]
                if 'timestamp' in df.columns:
                    df_ts = df.set_index('timestamp')
                else:
                    df_ts = df
                
                if ts in df_ts.index:
                    current_price = float(df_ts.loc[ts, 'price'])
                    
                    # 创建清仓信号
                    close_signal = StrategySignal(
                        signal_type=SignalType.SELL,
                        score=0,
                        confidence=1.0,
                        timestamp=ts,
                        symbol=symbol,
                        price=current_price,
                        reason='回测结束清仓',
                        layer_states={}
                    )
                    
                    trade = self.strategy.execute_sell(
                        symbol=symbol,
                        signal=close_signal,
                        current_price=current_price * (1 - self.slippage),
                        current_time=ts
                    )
                    
                    if trade:
                        proceeds = trade.quantity * trade.price * (1 - self.commission_rate)
                        self.cash += proceeds
                        self.trade_history.append(trade.to_dict())
    
    def _generate_report(self) -> Dict:
        """生成回测报告"""
        # 基础统计
        total_trades = len([t for t in self.trade_history if t['side'] == 'SELL'])
        
        if not total_trades:
            return self._generate_empty_report()
        
        # 收益统计
        sell_trades = [t for t in self.trade_history if t['side'] == 'SELL']
        wins = [t for t in sell_trades if t['pnl'] > 0]
        losses = [t for t in sell_trades if t['pnl'] <= 0]
        
        win_rate = len(wins) / total_trades if total_trades > 0 else 0
        
        avg_win = np.mean([t['pnl_pct'] for t in wins]) if wins else 0
        avg_loss = abs(np.mean([t['pnl_pct'] for t in losses])) if losses else 0.0001
        profit_ratio = avg_win / avg_loss if avg_loss > 0 else 0
        
        # 权益曲线分析
        equity_df = pd.DataFrame(self.equity_curve)
        equity_df['returns'] = equity_df['equity'].pct_change()
        
        total_return = (equity_df['equity'].iloc[-1] - self.initial_capital) / self.initial_capital
        
        # 年化收益
        if self.stats['start_time'] and self.stats['end_time']:
            days = (self.stats['end_time'] - self.stats['start_time']).days
            annual_return = (1 + total_return) ** (365 / max(days, 1)) - 1
        else:
            annual_return = 0
        
        # 夏普比率
        returns_std = equity_df['returns'].std()
        sharpe_ratio = (equity_df['returns'].mean() / returns_std * np.sqrt(252)) if returns_std > 0 else 0
        
        # 最大回撤
        equity_df['peak'] = equity_df['equity'].cummax()
        equity_df['drawdown'] = (equity_df['equity'] - equity_df['peak']) / equity_df['peak']
        max_drawdown = abs(equity_df['drawdown'].min())
        
        # 按信号类型统计
        signal_stats = {}
        for t in sell_trades:
            sig_type = t.get('signal_type', 'UNKNOWN')
            if sig_type not in signal_stats:
                signal_stats[sig_type] = {'count': 0, 'wins': 0, 'total_pnl_pct': 0}
            signal_stats[sig_type]['count'] += 1
            if t['pnl'] > 0:
                signal_stats[sig_type]['wins'] += 1
            signal_stats[sig_type]['total_pnl_pct'] += t['pnl_pct']
        
        # 计算各信号胜率
        for sig_type in signal_stats:
            count = signal_stats[sig_type]['count']
            signal_stats[sig_type]['win_rate'] = signal_stats[sig_type]['wins'] / count if count > 0 else 0
            signal_stats[sig_type]['avg_pnl_pct'] = signal_stats[sig_type]['total_pnl_pct'] / count if count > 0 else 0
        
        return {
            'metrics': {
                'initial_capital': self.initial_capital,
                'final_equity': equity_df['equity'].iloc[-1],
                'total_return': total_return,
                'annual_return': annual_return,
                'sharpe_ratio': sharpe_ratio,
                'max_drawdown': max_drawdown,
                'win_rate': win_rate,
                'profit_ratio': profit_ratio,
                'total_trades': total_trades,
                'winning_trades': len(wins),
                'losing_trades': len(losses),
                'avg_win_pct': avg_win * 100,
                'avg_loss_pct': avg_loss * 100,
                'avg_hold_duration': np.mean([t['hold_duration'] for t in sell_trades]) / 60,  # 分钟
            },
            'signal_stats': signal_stats,
            'equity_curve': self.equity_curve,
            'trades': self.trade_history,
            'config': {
                'initial_capital': self.initial_capital,
                'commission_rate': self.commission_rate,
                'slippage': self.slippage
            },
            'period': {
                'start': self.stats['start_time'].isoformat() if self.stats['start_time'] else None,
                'end': self.stats['end_time'].isoformat() if self.stats['end_time'] else None
            }
        }
    
    def _generate_empty_report(self) -> Dict:
        """生成空报告"""
        return {
            'metrics': {
                'initial_capital': self.initial_capital,
                'final_equity': self.initial_capital,
                'total_return': 0,
                'annual_return': 0,
                'sharpe_ratio': 0,
                'max_drawdown': 0,
                'win_rate': 0,
                'profit_ratio': 0,
                'total_trades': 0,
                'winning_trades': 0,
                'losing_trades': 0
            },
            'signal_stats': {},
            'equity_curve': [],
            'trades': [],
            'config': {
                'initial_capital': self.initial_capital,
                'commission_rate': self.commission_rate,
                'slippage': self.slippage
            },
            'period': {'start': None, 'end': None}
        }
    
    def save_report(self, report: Dict, output_path: str):
        """保存回测报告"""
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2, default=str)
        logger.info(f"回测报告已保存: {output_path}")
    
    def optimize_parameters(
        self,
        price_data: Dict[str, pd.DataFrame],
        param_grid: Dict[str, List[Any]],
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        metric: str = 'sharpe_ratio'
    ) -> Dict:
        """
        参数网格搜索优化
        
        Args:
            price_data: 价格数据
            param_grid: 参数网格，例如:
                {
                    'trend_5m_weight': [0.02, 0.04, 0.06],
                    'min_confirm_count': [2, 3, 4],
                    'buy_threshold': [0.6, 0.7, 0.8]
                }
            start_date: 回测开始日期
            end_date: 回测结束日期
            metric: 优化目标指标 ('sharpe_ratio', 'total_return', 'win_rate')
            
        Returns:
            优化结果字典
        """
        import itertools
        
        logger.info("=" * 60)
        logger.info("开始参数优化")
        logger.info(f"参数网格: {param_grid}")
        logger.info(f"优化目标: {metric}")
        logger.info("=" * 60)
        
        # 生成参数组合
        param_names = list(param_grid.keys())
        param_values = list(param_grid.values())
        param_combinations = list(itertools.product(*param_values))
        
        logger.info(f"参数组合数: {len(param_combinations)}")
        
        results = []
        best_result = None
        best_metric_value = float('-inf')
        
        for i, combo in enumerate(param_combinations):
            params = dict(zip(param_names, combo))
            
            logger.info(f"\n[{i+1}/{len(param_combinations)}] 测试参数: {params}")
            
            # 应用参数到策略
            self._apply_params(params)
            
            # 运行回测
            try:
                report = self.run(price_data, start_date, end_date)
                metric_value = report['metrics'].get(metric, 0)
                
                result = {
                    'params': params,
                    'metrics': report['metrics'],
                    metric: metric_value
                }
                results.append(result)
                
                # 更新最优
                if metric_value > best_metric_value:
                    best_metric_value = metric_value
                    best_result = result
                    logger.info(f"  ✓ 新最优: {metric}={metric_value:.4f}")
                
            except Exception as e:
                logger.error(f"  ✗ 回测失败: {e}")
                results.append({
                    'params': params,
                    'error': str(e)
                })
        
        # 生成优化报告
        optimization_report = {
            'best_params': best_result['params'] if best_result else None,
            'best_metrics': best_result['metrics'] if best_result else None,
            f'best_{metric}': best_metric_value,
            'total_combinations': len(param_combinations),
            'all_results': results,
            'param_grid': param_grid,
            'optimization_metric': metric
        }
        
        logger.info("\n" + "=" * 60)
        logger.info("参数优化完成")
        if best_result:
            logger.info(f"最优参数: {best_result['params']}")
            logger.info(f"最优 {metric}: {best_metric_value:.4f}")
            logger.info(f"胜率: {best_result['metrics']['win_rate']*100:.1f}%")
            logger.info(f"收益率: {best_result['metrics']['total_return']*100:.2f}%")
        logger.info("=" * 60)
        
        return optimization_report
    
    def _apply_params(self, params: Dict):
        """应用参数到策略"""
        # 重置状态
        self._reset()
        
        # 应用趋势因子权重
        trend_weight_params = {k: v for k, v in params.items() if k.startswith('trend_') and k.endswith('_weight')}
        if trend_weight_params:
            for param_name, value in trend_weight_params.items():
                # 提取因子名称：trend_5m_weight -> Trend_5m
                factor_name = param_name.replace('trend_', 'Trend_').replace('_weight', '')
                if hasattr(self.strategy, 'trend_weights'):
                    self.strategy.trend_weights[factor_name] = value
        
        # 应用趋势确认参数
        if 'min_confirm_count' in params:
            if hasattr(self.strategy, 'min_confirm_count'):
                self.strategy.min_confirm_count = params['min_confirm_count']
        
        # 应用买入阈值
        if 'buy_threshold' in params:
            if hasattr(self.strategy, 'buy_threshold'):
                self.strategy.buy_threshold = params['buy_threshold']
        
        # 应用卖出阈值
        if 'sell_threshold' in params:
            if hasattr(self.strategy, 'sell_threshold'):
                self.strategy.sell_threshold = params['sell_threshold']
        
        # 应用止损参数
        if 'stop_loss' in params:
            if hasattr(self.strategy, 'stop_loss'):
                self.strategy.stop_loss = params['stop_loss']
    
    def evaluate_trend_factors(
        self,
        price_data: Dict[str, pd.DataFrame],
        factor_data: Dict[str, pd.DataFrame],
        start_date: Optional[date] = None,
        end_date: Optional[date] = None
    ) -> Dict:
        """
        评估区间因子对信号质量的贡献
        
        Args:
            price_data: 价格数据
            factor_data: 因子数据 {symbol: DataFrame with factor columns}
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            因子评估报告
        """
        logger.info("=" * 60)
        logger.info("开始区间因子评估")
        logger.info("=" * 60)
        
        # 因子列表
        trend_factors = [
            'Trend_40s', 'Trend_90s', 'Trend_1m', 'Trend_5m', 'Trend_15m',
            'Trend_30m', 'Trend_1h', 'HierarchicalTrend'
        ]
        
        factor_stats = {}
        
        for factor_name in trend_factors:
            factor_stats[factor_name] = {
                'buy_signal_count': 0,
                'correct_predictions': 0,
                'avg_value_when_buy': [],
                'avg_return_after': []
            }
        
        # 遍历信号
        for symbol, price_df in price_data.items():
            if symbol not in factor_data:
                continue
            
            factor_df = factor_data[symbol]
            
            # 找出所有买入信号
            for i, signal in enumerate(self.signal_history):
                if signal.get('symbol') != symbol:
                    continue
                if signal.get('signal_type') not in ['STRONG_BUY', 'BUY']:
                    continue
                
                signal_time = signal.get('timestamp')
                
                # 获取信号时刻的因子值
                for factor_name in trend_factors:
                    if factor_name in factor_df.columns:
                        # 找到最近的因子值
                        mask = factor_df['timestamp'] <= signal_time
                        if mask.any():
                            factor_value = factor_df.loc[mask, factor_name].iloc[-1]
                            factor_stats[factor_name]['avg_value_when_buy'].append(factor_value)
                            factor_stats[factor_name]['buy_signal_count'] += 1
        
        # 计算统计
        for factor_name in factor_stats:
            values = factor_stats[factor_name]['avg_value_when_buy']
            if values:
                factor_stats[factor_name]['avg_value'] = np.mean(values)
                factor_stats[factor_name]['std_value'] = np.std(values)
            else:
                factor_stats[factor_name]['avg_value'] = 0
                factor_stats[factor_name]['std_value'] = 0
        
        return {
            'factor_stats': factor_stats,
            'evaluation_time': datetime.now().isoformat()
        }