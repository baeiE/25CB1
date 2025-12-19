#!/usr/bin/env python
# coding: utf-8
"""
全量回测脚本

从数据库有数据的日期开始进行全日期回测，
生成回测报告并保存优化参数。
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from composite_backtester import CompositeBacktester, BacktestResult
from optimization_recorder import OptimizationRecorder, BacktestReporter
from datetime import date
import json

def run_full_backtest():
    """运行全量回测"""
    print("=" * 60)
    print("Multi-Interval Composite Trading System - Full Backtest")
    print("=" * 60)
    
    # 初始化
    backtester = CompositeBacktester()
    recorder = OptimizationRecorder()
    reporter = BacktestReporter()
    
    # 获取所有可用日期
    dates = backtester.get_available_dates()
    print(f"Available dates: {len(dates)}")
    
    if not dates:
        print("ERROR: No data available")
        return
    
    total_return = 0.0
    total_trades = 0
    total_wins = 0
    processed_days = 0
    
    # 遍历每一天
    for i, target_date in enumerate(dates):
        print(f"\n[{i+1}/{len(dates)}] Processing {target_date}...", end=" ")
        
        try:
            symbols = backtester.get_symbols_for_date(target_date)
            
            if not symbols:
                print("No symbols")
                continue
            
            # 限制标的数量
            symbols = symbols[:5]
            
            result = backtester.backtest_single_day(
                target_date=target_date,
                symbols=symbols,
                initial_capital=100000.0
            )
            
            # 记录结果
            reporter.add_daily_result(target_date, {
                'total_return': result.total_return,
                'win_rate': result.win_rate,
                'trade_count': result.trade_count,
                'max_drawdown': result.max_drawdown,
                'trades': [t.to_dict() for t in result.trades[:3]]
            })
            
            total_return += result.total_return
            total_trades += result.trade_count
            if result.trade_count > 0:
                total_wins += int(result.trade_count * result.win_rate)
            processed_days += 1
            
            print(f"Return: {result.total_return*100:.2f}%, Trades: {result.trade_count}")
            
        except Exception as e:
            print(f"Error: {e}")
            continue
    
    # 生成并保存报告
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Processed days: {processed_days}")
    print(f"Total trades: {total_trades}")
    print(f"Total return: {total_return*100:.2f}%")
    print(f"Avg daily return: {(total_return/max(processed_days, 1))*100:.3f}%")
    print(f"Overall win rate: {(total_wins/max(total_trades, 1))*100:.1f}%")
    
    # 保存报告
    report_path = reporter.save_report()
    print(f"\nReport saved: {report_path}")
    
    # 保存优化参数
    metrics = {
        'total_return': total_return,
        'win_rate': total_wins / max(total_trades, 1),
        'trade_count': total_trades,
        'score': total_return * 100
    }
    
    params = recorder.current_params.get('global_params', recorder._default_params()['global_params'])
    param_path = recorder.save_full_optimization({'global_params': params}, metrics)
    print(f"Params saved: {param_path}")
    
    print("\nDone!")
    
    return reporter.generate_report()


if __name__ == '__main__':
    run_full_backtest()

