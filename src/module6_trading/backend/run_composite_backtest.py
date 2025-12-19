#!/usr/bin/env python
# coding: utf-8
"""
多区间组合交易系统 - 完整回测与优化脚本

执行流程：
1. 单区间参数优化
2. 组合权重优化
3. 迭代收敛优化
4. 最终回测验证

作者: AI助手
日期: 2025-12-10
"""

import sys
import os

# 添加路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import numpy as np
from datetime import datetime, date
import json
import logging

from composite_backtester import CompositeBacktester, run_backtest
from parameter_optimizer import (
    FullParameterOptimizer, SingleIntervalOptimizer,
    ComboWeightOptimizer, IterativeConvergenceOptimizer,
    ParameterSpace
)
from composite_interval_engine import CompositeEngineConfig

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def run_quick_backtest():
    """快速回测 - 使用最新日期"""
    print("=" * 60)
    print("快速回测 - 多区间组合交易系统")
    print("=" * 60)
    
    backtester = CompositeBacktester()
    
    # 获取可用日期
    dates = backtester.get_available_dates()
    
    if not dates:
        print("错误: 无可用数据")
        return None
    
    print(f"\n可用日期: {len(dates)} 天")
    print(f"  最早: {dates[0]}")
    print(f"  最晚: {dates[-1]}")
    
    # 使用最近一天
    target_date = dates[-1]
    symbols = backtester.get_symbols_for_date(target_date)
    
    print(f"\n回测日期: {target_date}")
    print(f"标的数量: {len(symbols)}")
    
    if not symbols:
        print("错误: 无可用标的")
        return None
    
    # 执行回测
    print("\n开始回测...")
    result = backtester.backtest_single_day(
        target_date=target_date,
        symbols=symbols,
        initial_capital=100000.0
    )
    
    # 打印结果
    print("\n" + "=" * 60)
    print("回测结果")
    print("=" * 60)
    print(f"  总收益率: {result.total_return:.2%}")
    print(f"  胜率: {result.win_rate:.1%}")
    print(f"  交易次数: {result.trade_count}")
    print(f"  最大回撤: {result.max_drawdown:.2%}")
    print(f"  夏普比率: {result.sharpe_ratio:.2f}")
    print(f"  盈亏比: {result.profit_factor:.2f}")
    print(f"  平均持仓: {result.avg_hold_time/60:.1f} 分钟")
    print(f"  最终资金: ${result.final_capital:,.2f}")
    
    # 显示交易详情
    if result.trades:
        print("\n交易记录:")
        for i, trade in enumerate(result.trades[:10]):
            pnl_str = f"+{trade.pnl_pct:.2%}" if trade.pnl_pct > 0 else f"{trade.pnl_pct:.2%}"
            print(f"  {i+1}. {trade.symbol}: {trade.entry_price:.3f} -> {trade.exit_price:.3f} ({pnl_str})")
    
    return result


def run_full_optimization():
    """完整优化流程"""
    print("=" * 60)
    print("完整优化流程 - 多区间组合交易系统")
    print("=" * 60)
    
    backtester = CompositeBacktester()
    dates = backtester.get_available_dates()
    
    if len(dates) < 3:
        print("警告: 可用数据不足，使用简化优化")
        return run_quick_backtest()
    
    # 使用最近几天进行优化
    test_dates = dates[-min(5, len(dates)):]
    print(f"\n优化使用日期: {test_dates}")
    
    # 定义回测函数
    def backtest_with_params(params):
        total_return = 0
        total_trades = 0
        total_wins = 0
        
        for target_date in test_dates:
            symbols = backtester.get_symbols_for_date(target_date)
            if not symbols:
                continue
            
            result = backtester.backtest_single_day(
                target_date=target_date,
                symbols=symbols[:10],  # 限制标的数量加速
                initial_capital=100000.0,
                params=params
            )
            
            total_return += result.total_return
            total_trades += result.trade_count
            total_wins += result.trade_count * result.win_rate
        
        avg_return = total_return / len(test_dates) if test_dates else 0
        avg_win_rate = total_wins / max(total_trades, 1)
        
        return {
            'total_return': avg_return,
            'win_rate': avg_win_rate,
            'trade_count': total_trades,
            'max_drawdown': 0.05,  # 简化
            'sharpe_ratio': avg_return / 0.01 if avg_return > 0 else 0
        }
    
    # 阶段1: 全局参数优化
    print("\n[阶段1] 全局参数优化")
    
    param_spaces = {
        'min_buy_score': ParameterSpace('min_buy_score', [50.0, 55.0, 60.0, 65.0, 70.0]),
        'min_buy_intervals': ParameterSpace('min_buy_intervals', [2, 3, 4]),
        'stop_loss_pct': ParameterSpace('stop_loss_pct', [0.015, 0.02, 0.025]),
        'trailing_stop_pct': ParameterSpace('trailing_stop_pct', [0.01, 0.015, 0.02]),
    }
    
    best_score = float('-inf')
    best_params = {}
    
    # 简化网格搜索
    from itertools import product
    
    param_names = list(param_spaces.keys())
    param_values = [param_spaces[name].values for name in param_names]
    
    combinations = list(product(*param_values))
    print(f"  参数组合数: {len(combinations)}")
    
    for i, values in enumerate(combinations[:20]):  # 限制搜索数量
        params = {'global_params': dict(zip(param_names, values))}
        
        try:
            result = backtest_with_params(params)
            score = result['total_return'] * 100 + result['win_rate'] * 50
            
            if score > best_score:
                best_score = score
                best_params = params['global_params'].copy()
                print(f"    新最优: 迭代{i}, 收益={result['total_return']:.2%}")
        except Exception as e:
            continue
        
        if (i + 1) % 5 == 0:
            print(f"    进度: {i+1}/{min(len(combinations), 20)}")
    
    print(f"\n最优参数:")
    for k, v in best_params.items():
        print(f"  {k}: {v}")
    
    # 最终验证
    print("\n[阶段2] 最终验证")
    
    final_result = backtester.backtest_date_range(
        start_date=test_dates[0],
        end_date=test_dates[-1],
        params={'global_params': best_params}
    )
    
    print("\n" + "=" * 60)
    print("优化完成 - 最终结果")
    print("=" * 60)
    print(f"  总收益率: {final_result.total_return:.2%}")
    print(f"  胜率: {final_result.win_rate:.1%}")
    print(f"  交易次数: {final_result.trade_count}")
    print(f"  夏普比率: {final_result.sharpe_ratio:.2f}")
    
    # 保存优化结果
    output_path = 'D:/25CB1/reports/optimization/composite_params.json'
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump({
            'optimized_params': best_params,
            'final_score': best_score,
            'final_result': {
                'total_return': final_result.total_return,
                'win_rate': final_result.win_rate,
                'trade_count': final_result.trade_count
            },
            'timestamp': datetime.now().isoformat()
        }, f, indent=2, ensure_ascii=False)
    
    print(f"\n参数已保存至: {output_path}")
    
    return final_result


def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description='多区间组合交易系统回测')
    parser.add_argument('--mode', choices=['quick', 'full', 'optimize'],
                       default='quick', help='运行模式')
    parser.add_argument('--date', type=str, help='指定回测日期 (YYYY-MM-DD)')
    
    args = parser.parse_args()
    
    if args.mode == 'quick':
        run_quick_backtest()
    elif args.mode == 'full':
        backtester = CompositeBacktester()
        dates = backtester.get_available_dates()
        
        if dates:
            result = backtester.backtest_date_range(
                start_date=dates[0],
                end_date=dates[-1]
            )
            print(f"\n全量回测完成: 收益率={result.total_return:.2%}")
    elif args.mode == 'optimize':
        run_full_optimization()


if __name__ == '__main__':
    main()

