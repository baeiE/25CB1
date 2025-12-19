#!/usr/bin/env python
# coding: utf-8
"""
对比回测脚本

用12.9号参数和全量参数，回测12.10号数据
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from param_grid_optimizer import ParameterGridOptimizer, StateMachineParams
from datetime import date
import json

def run_comparison():
    """运行对比回测"""
    print("=" * 70)
    print("State Machine Parameter Comparison Backtest")
    print("=" * 70)
    
    optimizer = ParameterGridOptimizer()
    
    # 测试日期
    test_date = date(2025, 12, 10)
    
    # 加载12.9号参数
    params_1209 = optimizer.load_params_for_date(date(2025, 12, 9))
    
    # 加载全量参数
    params_full = optimizer.load_full_params()
    
    # 默认参数
    params_default = StateMachineParams()
    
    print(f"\nTest date: {test_date}")
    print("\n" + "=" * 70)
    
    # 对比回测
    results = []
    
    if params_1209:
        print("\n[1] Testing with 2025-12-09 parameters...")
        print(f"    min_buy_score: {params_1209.min_buy_score}")
        print(f"    buy_gain_threshold: {params_1209.buy_gain_threshold}")
        print(f"    stop_loss_pct: {params_1209.stop_loss_pct}")
        
        result = optimizer.backtest_with_params(test_date, params_1209, "2025-12-09 params")
        print(f"    Return: {result['metrics']['total_return']*100:.2f}%")
        print(f"    Trades: {result['metrics']['trade_count']}")
        print(f"    Win Rate: {result['metrics']['win_rate']*100:.1f}%")
        print(f"    Score: {result['metrics']['score']:.2f}")
        results.append(("2025-12-09 params", result['metrics']))
    
    if params_full:
        print("\n[2] Testing with Full optimization parameters...")
        print(f"    min_buy_score: {params_full.min_buy_score}")
        print(f"    buy_gain_threshold: {params_full.buy_gain_threshold}")
        print(f"    stop_loss_pct: {params_full.stop_loss_pct}")
        
        result = optimizer.backtest_with_params(test_date, params_full, "Full params")
        print(f"    Return: {result['metrics']['total_return']*100:.2f}%")
        print(f"    Trades: {result['metrics']['trade_count']}")
        print(f"    Win Rate: {result['metrics']['win_rate']*100:.1f}%")
        print(f"    Score: {result['metrics']['score']:.2f}")
        results.append(("Full params", result['metrics']))
    
    print("\n[3] Testing with Default parameters...")
    print(f"    min_buy_score: {params_default.min_buy_score}")
    print(f"    buy_gain_threshold: {params_default.buy_gain_threshold}")
    print(f"    stop_loss_pct: {params_default.stop_loss_pct}")
    
    result = optimizer.backtest_with_params(test_date, params_default, "Default params")
    print(f"    Return: {result['metrics']['total_return']*100:.2f}%")
    print(f"    Trades: {result['metrics']['trade_count']}")
    print(f"    Win Rate: {result['metrics']['win_rate']*100:.1f}%")
    print(f"    Score: {result['metrics']['score']:.2f}")
    results.append(("Default params", result['metrics']))
    
    # 结果对比表
    print("\n" + "=" * 70)
    print("COMPARISON SUMMARY")
    print("=" * 70)
    print(f"{'Parameter Set':<25} {'Return':>12} {'Trades':>10} {'Win Rate':>12} {'Score':>10}")
    print("-" * 70)
    
    for name, metrics in results:
        ret = metrics.get('total_return', 0) * 100
        trades = metrics.get('trade_count', 0)
        win = metrics.get('win_rate', 0) * 100
        score = metrics.get('score', 0)
        print(f"{name:<25} {ret:>11.2f}% {trades:>10} {win:>11.1f}% {score:>10.2f}")
    
    # 保存对比报告
    report = {
        'test_date': str(test_date),
        'results': [
            {'label': name, 'metrics': {k: float(v) for k, v in m.items()}}
            for name, m in results
        ],
        'best': max(results, key=lambda x: x[1].get('score', 0))[0]
    }
    
    report_path = 'D:/25CB1/reports/optimization/comparison_report.json'
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    
    print(f"\nReport saved to: {report_path}")
    print(f"Best performing: {report['best']}")


if __name__ == '__main__':
    run_comparison()

