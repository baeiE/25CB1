#!/usr/bin/env python
# coding: utf-8
"""
执行多轮渐进式因子配比优化
"""
import sys
sys.path.insert(0, 'src/module6_trading')
import yaml
from datetime import datetime

# 加载配置
with open('src/module6_trading/configs/module6_config.yaml', 'r', encoding='utf-8') as f:
    config = yaml.safe_load(f)

from backend.db_manager import DatabaseManager
from backend.factor_tuning_backtester import FactorTuningBacktester

db = DatabaseManager(config['database'])
backtester = FactorTuningBacktester(db, config)

print('=' * 70)
print('多轮渐进式因子配比优化')
print('=' * 70)

# 历史数据日期和标的
test_data = [
    ('127070.SZ', '2025-11-18'),
    ('127019.SZ', '2025-11-18'),
    ('127070.SZ', '2025-11-13'),
    ('127019.SZ', '2025-11-13'),
]

# 多轮优化
for round_num in range(1, 4):  # 3轮优化
    print(f'\n{"="*70}')
    print(f'第 {round_num} 轮优化')
    print(f'{"="*70}')
    
    for symbol, date in test_data:
        print(f'\n优化: {symbol} @ {date}')
        
        global_info = backtester.get_global_best()
        print(f'  当前全局最佳: {global_info["score"]:.2f}, 迭代{global_info["iteration"]}, 幅度{global_info["adjustment_rate"]*100:.1f}%')
        
        result = backtester.optimize_weights(
            symbol=symbol,
            date=date,
            method='progressive',
            iterations=25,
            use_global_best=True,
            auto_calculate_factors=False
        )
        
        if result['success']:
            status = '✓ 更新' if result['global_updated'] else '- 未超越'
            print(f'  {status} | 得分: {result["baseline_score"]:.2f} → {result["best_score"]:.2f}')
            print(f'  统计: {result["best_stats"].get("total_trades", 0)}笔, 胜率{result["best_stats"].get("win_rate", 0)*100:.1f}%, 收益{result["best_stats"].get("total_return_pct", 0)*100:.2f}%')
        else:
            print(f'  ✗ 失败: {result.get("message")}')

# 最终结果
print('\n' + '=' * 70)
print('优化完成！最终全局最佳配置')
print('=' * 70)
global_best = backtester.get_global_best()
print(f'综合得分: {global_best["score"]:.2f}')
print(f'迭代次数: {global_best["iteration"]}')
print(f'调整幅度: {global_best["adjustment_rate"]*100:.1f}%')

print('\n最佳权重配比:')
weights = global_best['weights']
sorted_weights = sorted(weights.items(), key=lambda x: x[1], reverse=True)
for name, weight in sorted_weights[:10]:
    print(f'  {name}: {weight*100:.1f}%')

# 用最佳配置回测今日数据
print('\n' + '=' * 70)
print('使用最佳配置回测今日数据')
print('=' * 70)

today = datetime.now().strftime('%Y-%m-%d')
today_symbols = ['113575.SH', '113672.SH']

for symbol in today_symbols:
    print(f'\n{symbol}:')
    result = backtester.apply_optimized_weights(symbol, today, global_best['weights'])
    
    if result['success']:
        stats = result['stats']
        print(f'  交易: {stats.get("total_trades", 0)}笔')
        print(f'  胜率: {stats.get("win_rate", 0)*100:.1f}%')
        print(f'  收益: {stats.get("total_return_pct", 0)*100:.2f}%')
        
        if result.get('signals'):
            buy_count = sum(1 for s in result['signals'] if s['signal'] == 'BUY')
            sell_count = sum(1 for s in result['signals'] if s['signal'] == 'SELL')
            print(f'  信号: {buy_count} 买入, {sell_count} 卖出')
    else:
        print(f'  失败: {result.get("message")}')

