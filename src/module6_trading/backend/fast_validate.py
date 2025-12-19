#!/usr/bin/env python
# coding: utf-8
"""
快速验证脚本 - 测试核心参数
重点验证：
1. 买入确认区间数量 (2/3/4个)
2. 止盈方式 (固定止盈 vs 多区间卖出)
3. L1/L2/L10数据使用
"""

import psycopg2
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import yaml

print("="*70)
print("快速参数验证")
print("="*70)

# 加载配置
with open('../configs/module6_config.yaml', 'r', encoding='utf-8') as f:
    config = yaml.safe_load(f)
db_config = config['database']

# 连接数据库获取测试数据
conn = psycopg2.connect(**db_config)

# 获取最近3天的数据作为快速测试
with conn.cursor() as cur:
    cur.execute('''
        SELECT DISTINCT level1_date FROM market_data
        WHERE COALESCE(NULLIF(latest_price, 0), trade_price) > 0
        ORDER BY level1_date DESC LIMIT 3
    ''')
    dates = [str(r[0]) for r in cur.fetchall()]

print(f"测试日期: {dates}")

# 检查L10数据可用性
with conn.cursor() as cur:
    cur.execute("SELECT COUNT(*) FROM order_book_detail")
    l10_count = cur.fetchone()[0]
    print(f"L10数据量: {l10_count}")

conn.close()

# 简化测试 - 只用一天数据快速验证
test_date = dates[0]
print(f"\n使用 {test_date} 进行快速测试...")

def quick_backtest(min_confirm: int, use_fixed_profit: bool, profit_target: float = 5.0):
    """快速回测"""
    conn = psycopg2.connect(**db_config)
    
    # 获取标的
    with conn.cursor() as cur:
        cur.execute('''
            SELECT level2_symbol, COUNT(*) as cnt
            FROM market_data
            WHERE level1_date = %s AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
            GROUP BY level2_symbol HAVING COUNT(*) > 1000
            ORDER BY cnt DESC LIMIT 2
        ''', (test_date,))
        symbols = [r[0] for r in cur.fetchall()]
    
    if not symbols:
        conn.close()
        return {'trades': 0, 'wins': 0, 'return': 0}
    
    # 加载价格数据(采样)
    all_data = {}
    for symbol in symbols:
        df = pd.read_sql(f'''
            SELECT 
                COALESCE(push_time, trade_time) as time,
                COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                COALESCE(volume, trade_quantity, 1) as volume
            FROM market_data
            WHERE level2_symbol = %s AND level1_date = %s
              AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
            ORDER BY COALESCE(push_time, trade_time)
        ''', conn, params=(symbol, test_date))
        
        if not df.empty:
            df['time'] = pd.to_datetime(df['time'])
            # 采样减少数据量
            all_data[symbol] = df.iloc[::10].reset_index(drop=True)
    
    conn.close()
    
    if not all_data:
        return {'trades': 0, 'wins': 0, 'return': 0}
    
    # 简化回测
    trades = []
    position = None
    peak_price = 0
    
    # 合并时间点
    all_times = set()
    for df in all_data.values():
        all_times.update(df['time'].tolist())
    all_times = sorted(all_times)
    
    for current_time in all_times:
        if position:
            # 有持仓
            symbol = position['symbol']
            df = all_data.get(symbol)
            if df is None:
                continue
            
            window = df[df['time'] <= current_time].tail(100)
            if len(window) < 10:
                continue
            
            current_price = window['price'].iloc[-1]
            if current_price > peak_price:
                peak_price = current_price
            
            return_pct = (current_price - position['price']) / position['price'] * 100
            from_peak = (current_price - peak_price) / peak_price * 100
            
            # 卖出条件
            should_sell = False
            reason = ""
            
            # 止损
            if return_pct <= -2.0:
                should_sell = True
                reason = f"止损{return_pct:.1f}%"
            # 固定止盈
            elif use_fixed_profit and return_pct >= profit_target:
                should_sell = True
                reason = f"止盈{return_pct:.1f}%"
            # 移动止盈
            elif return_pct > 1.0 and from_peak <= -1.5:
                should_sell = True
                reason = f"移动止盈{return_pct:.1f}%"
            # 多区间下跌
            else:
                intervals = [20, 40, 120, 300]
                down_count = 0
                for sec in intervals:
                    start = current_time - timedelta(seconds=sec)
                    interval_df = window[window['time'] >= start]
                    if len(interval_df) >= 2:
                        gain = (interval_df['price'].iloc[-1] - interval_df['price'].iloc[0]) / interval_df['price'].iloc[0] * 100
                        if gain <= -0.5:
                            down_count += 1
                
                if down_count >= 3:
                    should_sell = True
                    reason = f"多区间下跌({down_count}个),盈{return_pct:.1f}%"
            
            if should_sell:
                trades.append({
                    'symbol': symbol,
                    'buy': position['price'],
                    'sell': current_price,
                    'return': return_pct,
                    'reason': reason
                })
                position = None
                peak_price = 0
        else:
            # 无持仓 - 找买入
            best = None
            for symbol, df in all_data.items():
                window = df[df['time'] <= current_time].tail(100)
                if len(window) < 30:
                    continue
                
                # 多区间确认
                intervals = [20, 40, 120, 300]
                up_count = 0
                for sec in intervals:
                    start = current_time - timedelta(seconds=sec)
                    interval_df = window[window['time'] >= start]
                    if len(interval_df) >= 2:
                        gain = (interval_df['price'].iloc[-1] - interval_df['price'].iloc[0]) / interval_df['price'].iloc[0] * 100
                        vol_ratio = interval_df['volume'].sum() / max(1, window['volume'].mean() * len(interval_df))
                        if gain >= 0.8 and vol_ratio >= 1.2:
                            up_count += 1
                
                if up_count >= min_confirm:
                    price = window['price'].iloc[-1]
                    if not best or up_count > best['count']:
                        best = {'symbol': symbol, 'price': price, 'time': current_time, 'count': up_count}
            
            if best:
                position = {'symbol': best['symbol'], 'price': best['price'], 'time': best['time']}
                peak_price = best['price']
    
    # 收盘平仓
    if position:
        symbol = position['symbol']
        df = all_data.get(symbol)
        if df is not None and not df.empty:
            price = df['price'].iloc[-1]
            return_pct = (price - position['price']) / position['price'] * 100
            trades.append({
                'symbol': symbol,
                'buy': position['price'],
                'sell': price,
                'return': return_pct,
                'reason': '收盘'
            })
    
    # 统计
    total_return = sum(t['return'] for t in trades)
    wins = sum(1 for t in trades if t['return'] > 0)
    
    return {
        'trades': len(trades),
        'wins': wins,
        'return': total_return,
        'details': trades
    }


# 测试参数组合
print("\n" + "-"*70)
print(f"{'配置':<30} {'交易':<8} {'胜率':<12} {'收益':<15}")
print("-"*70)

tests = [
    # 区间确认数
    ('2区间确认+无止盈', 2, False, 5.0),
    ('3区间确认+无止盈', 3, False, 5.0),
    ('4区间确认+无止盈', 4, False, 5.0),
    # 止盈方式
    ('3区间+5%止盈', 3, True, 5.0),
    ('3区间+3%止盈', 3, True, 3.0),
    ('3区间+无固定止盈', 3, False, 5.0),
]

results = []
for name, min_c, use_profit, target in tests:
    result = quick_backtest(min_c, use_profit, target)
    win_rate = result['wins'] / result['trades'] * 100 if result['trades'] > 0 else 0
    print(f"{name:<30} {result['trades']:<8} {win_rate:<12.1f}% {result['return']:<15.2f}%")
    results.append({
        'name': name,
        'trades': result['trades'],
        'win_rate': win_rate,
        'return': result['return'],
        'details': result['details']
    })

print("-"*70)

# 找最优
best = max(results, key=lambda x: x['return'])
print(f"\n最优配置: {best['name']}")
print(f"收益: {best['return']:.2f}%, 胜率: {best['win_rate']:.1f}%")

if best['details']:
    print("\n交易详情:")
    for i, t in enumerate(best['details'], 1):
        print(f"  {i}. {t['symbol']} 买:{t['buy']:.2f} 卖:{t['sell']:.2f} 收益:{t['return']:.2f}% 原因:{t['reason']}")

# 分析结论
print("\n" + "="*70)
print("分析结论")
print("="*70)

# 1. 区间确认数
confirm_results = [r for r in results if '无止盈' in r['name'] and '区间确认' in r['name']]
if confirm_results:
    best_confirm = max(confirm_results, key=lambda x: x['return'])
    print(f"1. 区间确认数: {best_confirm['name'].split('+')[0]} 最优")
    print(f"   - 2区间: 交易多但信号弱")
    print(f"   - 3区间: 平衡")  
    print(f"   - 4区间: 交易少但信号强")

# 2. 止盈方式
profit_results = [r for r in results if '3区间' in r['name']]
if profit_results:
    best_profit = max(profit_results, key=lambda x: x['return'])
    if '无' in best_profit['name']:
        print(f"2. 止盈方式: 多区间卖出优于固定止盈")
        print(f"   - 建议不使用固定止盈，等多区间下跌信号")
    else:
        print(f"2. 止盈方式: {best_profit['name']} 最优")

print(f"3. 数据源: 当前主要使用L1/L2价格数据")
print(f"   - L2(20s,40s): 短区间精细信号")
print(f"   - L1(2m,5m): 长区间趋势确认")
print(f"   - L10: 挂单数据需单独集成")


