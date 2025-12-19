#!/usr/bin/env python
# coding: utf-8
"""运行轮动回测"""

import sys
sys.path.insert(0, '.')

from reverse_optimization_pipeline import DataScanner, RotationBacktester, FULL_POSITION_RISK_CONFIG
import yaml

# 加载配置
with open('../configs/module6_config.yaml', 'r', encoding='utf-8') as f:
    config = yaml.safe_load(f)

db_config = config['database']

# 扫描可用单元
print("扫描可用数据...")
scanner = DataScanner(db_config)
units = scanner.scan_available_units()

# 获取所有日期
dates = sorted(set(str(u.date) for u in units))
print(f"找到 {len(dates)} 个可用日期")

# 轮动回测多个日期
print("\n开始轮动回测...")
backtester = RotationBacktester(db_config)

# 汇总结果
total_return = 0
total_trades = 0
wins = 0
all_results = []

print("\n" + "="*70)
print(f"{'日期':<12} {'标的数':<8} {'交易数':<8} {'胜率':<10} {'收益率':<12} {'最终资金':<15}")
print("="*70)

for date_str in dates[-10:]:  # 最近10天
    result = backtester.backtest_date(date_str, max_symbols=50)
    
    if result.get('success', False) or result.get('total_trades', 0) > 0:
        symbol_count = result.get('symbol_count', 0)
        trade_count = result.get('total_trades', 0)
        win_rate = result.get('win_rate', 0) * 100
        return_pct = result.get('return_pct', 0)
        final_cap = result.get('final_capital', 100000)
        
        print(f"{date_str:<12} {symbol_count:<8} {trade_count:<8} {win_rate:<10.1f}% {return_pct:<12.2f}% {final_cap:<15,.2f}")
        
        total_return += return_pct
        total_trades += trade_count
        if return_pct > 0:
            wins += 1
        
        all_results.append(result)

print("="*70)
print(f"总计: {total_trades} 笔交易, 累计收益: {total_return:.2f}%, 盈利天数: {wins}/{len(all_results)}")
print("="*70)

print()
print('=' * 50)
print('轮动回测结果')
print('=' * 50)
print(f"日期: {date_str}")
print(f"标的数: {result.get('symbol_count', 0)}")
print(f"交易数: {result.get('total_trades', 0)}")
print(f"轮动次数: {result.get('rotation_count', 0)}")
print(f"胜率: {result.get('win_rate', 0)*100:.1f}%")
print(f"收益率: {result.get('return_pct', 0):.2f}%")
print(f"最终资金: {result.get('final_capital', 100000):.2f}")
print(f"最大盈利: {result.get('max_profit', 0):.2f}%")
print(f"最大亏损: {result.get('max_loss', 0):.2f}%")
print('=' * 50)

# 显示交易记录
if 'trades' in result and result['trades']:
    print("\n交易记录:")
    for i, t in enumerate(result['trades'][:10], 1):
        print(f"  {i}. {t.get('symbol', '')} 买:{t.get('buy_price', 0):.2f} 卖:{t.get('sell_price', 0):.2f} 收益:{t.get('return_pct', 0):.2f}% 原因:{t.get('sell_reason', '')}")

