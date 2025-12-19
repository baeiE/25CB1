#!/usr/bin/env python
# coding: utf-8
"""
执行因子配比优化和回测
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

print('=' * 60)
print('步骤1: 使用历史数据 (2025-11-18) 进行因子配比优化')
print('=' * 60)
print('标的: 127070.SZ')
print('方法: 渐进式优化')
print()

# 执行优化
result = backtester.optimize_weights(
    symbol='127070.SZ',
    date='2025-11-18',
    method='progressive',
    iterations=30,
    use_global_best=True,
    auto_calculate_factors=False  # 历史数据已有因子
)

if result['success']:
    print(f'✓ 优化成功！')
    print(f'  基准得分: {result["baseline_score"]:.2f}')
    print(f'  最佳得分: {result["best_score"]:.2f}')
    print(f'  提升: {result["improvement"]:.1f}%')
    print(f'  迭代次数: {result["iteration_num"]}')
    print(f'  调整幅度: {result["adjustment_rate"]*100:.1f}% -> {result["new_adjustment_rate"]*100:.1f}%')
    print(f'  全局最佳已更新: {result["global_updated"]}')
    print()
    print('最佳配置统计:')
    stats = result['best_stats']
    print(f'  交易次数: {stats.get("total_trades", 0)}')
    print(f'  胜率: {stats.get("win_rate", 0)*100:.1f}%')
    print(f'  收益率: {stats.get("total_return_pct", 0)*100:.2f}%')
    print(f'  夏普比率: {stats.get("sharpe_ratio", 0):.2f}')
    print()
    
    # 获取优化后的全局最佳权重
    best_weights = backtester.get_global_best()['weights']
    
    print('=' * 60)
    print('步骤2: 使用优化后的权重对今日数据进行回测')
    print('=' * 60)
    
    # 今日标的
    today_symbols = ['113575.SH', '113672.SH']
    today = datetime.now().strftime('%Y-%m-%d')
    
    for symbol in today_symbols:
        print(f'\n处理标的: {symbol}')
        
        # 检查并计算因子
        check_result = backtester.check_and_calculate_factors(symbol, today)
        if check_result['success']:
            if check_result.get('calculated'):
                print(f'  ✓ 因子已计算: {check_result["factor_types"]} 种因子')
            else:
                print(f'  ✓ 因子数据充足: {check_result["factor_types"]} 种因子')
            
            # 应用优化后的权重进行回测
            apply_result = backtester.apply_optimized_weights(symbol, today, best_weights)
            
            if apply_result['success']:
                stats = apply_result['stats']
                print(f'  回测结果:')
                print(f'    交易次数: {stats.get("total_trades", 0)}')
                print(f'    胜率: {stats.get("win_rate", 0)*100:.1f}%')
                print(f'    收益率: {stats.get("total_return_pct", 0)*100:.2f}%')
                print(f'    夏普比率: {stats.get("sharpe_ratio", 0):.2f}')
                
                # 显示交易信号
                signals = apply_result.get('signals', [])
                if signals:
                    print(f'    交易信号: {len(signals)} 个')
                    for s in signals[:5]:  # 只显示前5个
                        print(f'      {s["timestamp"][11:19]} {s["signal"]} @ ¥{s["price"]:.2f} (得分:{s["score"]:.1f})')
            else:
                print(f'  ✗ 回测失败: {apply_result.get("message")}')
        else:
            print(f'  ✗ 因子检查失败: {check_result.get("message")}')
    
    print()
    print('=' * 60)
    print('优化完成！')
    print('=' * 60)
    print(f'全局最佳得分: {backtester.get_global_best()["score"]:.2f}')
    print(f'迭代次数: {backtester.get_global_best()["iteration"]}')
    print(f'当前调整幅度: {backtester.get_global_best()["adjustment_rate"]*100:.1f}%')
    
else:
    print(f'✗ 优化失败: {result.get("message")}')

