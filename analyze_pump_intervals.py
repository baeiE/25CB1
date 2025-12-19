# -*- coding: utf-8 -*-
"""分析历史快速拉升区间时间分布 - 修正版"""

import psycopg2
import pandas as pd
import numpy as np

def find_pump_intervals(prices, times, min_gain=0.5, max_window=600):
    """
    找快速拉升区间：
    1. 找到局部最高点
    2. 从最高点往回追溯，找到拉升起点
    3. 要求起点到最高点的涨幅 >= min_gain%
    """
    n = len(prices)
    if n < 20:
        return []
    
    intervals = []
    
    # 找局部峰值（比前后5个点都高）
    for i in range(10, n-10):
        is_peak = True
        for j in range(i-5, i+6):
            if j != i and prices[j] >= prices[i]:
                is_peak = False
                break
        
        if not is_peak:
            continue
        
        peak_price = prices[i]
        peak_time = times[i]
        
        # 从峰值往回找起点
        # 起点定义：价格开始连续上涨的点
        best_start = i - 1
        best_gain = 0
        
        for start in range(max(0, i-max_window//5), i):  # 最多往回找max_window秒
            start_price = prices[start]
            gain = (peak_price - start_price) / start_price * 100
            
            if gain >= min_gain:
                # 检查是否是合理的起点（之前价格相对平稳或更低）
                if start > 0 and prices[start-1] <= start_price * 1.002:
                    if gain > best_gain:
                        best_gain = gain
                        best_start = start
        
        if best_gain >= min_gain:
            duration = (peak_time - times[best_start]).total_seconds()
            if 5 <= duration <= 1800:  # 5秒到30分钟
                intervals.append({
                    'gain_pct': best_gain,
                    'duration_sec': duration,
                    'start_idx': best_start,
                    'peak_idx': i,
                    'start_time': times[best_start],
                    'peak_time': peak_time
                })
    
    # 去除重叠的区间
    if not intervals:
        return []
    
    intervals.sort(key=lambda x: x['gain_pct'], reverse=True)
    filtered = []
    used_peaks = set()
    
    for iv in intervals:
        # 检查是否与已选区间重叠
        overlap = False
        for used in filtered:
            if abs(iv['peak_idx'] - used['peak_idx']) < 20:
                overlap = True
                break
        
        if not overlap:
            filtered.append(iv)
            used_peaks.add(iv['peak_idx'])
    
    return filtered


def main():
    conn = psycopg2.connect(
        host='localhost', port=5432, 
        dbname='trading_db', user='postgres', password='postgres'
    )
    
    print("=" * 70)
    print("历史快速拉升区间分析（修正版）")
    print("=" * 70)
    
    cur = conn.cursor()
    cur.execute('''
        SELECT DISTINCT level1_date, level2_symbol
        FROM market_data
        WHERE COALESCE(NULLIF(latest_price, 0), trade_price) > 0
        ORDER BY level1_date DESC
        LIMIT 30
    ''')
    units = cur.fetchall()
    cur.close()
    
    print(f"\n分析 {len(units)} 个交易单元...")
    
    all_intervals = []
    
    for idx, (date, symbol) in enumerate(units):
        df = pd.read_sql('''
            SELECT push_time, COALESCE(NULLIF(latest_price, 0), trade_price) as price
            FROM market_data
            WHERE level2_symbol = %s AND level1_date = %s
              AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
            ORDER BY push_time
        ''', conn, params=(symbol, str(date)))
        
        if len(df) < 100:
            continue
        
        df['push_time'] = pd.to_datetime(df['push_time'])
        df = df.set_index('push_time').sort_index()
        df = df.resample('5s').last().ffill().dropna()
        
        prices = df['price'].values
        times = df.index
        
        intervals = find_pump_intervals(prices, times, min_gain=0.5, max_window=600)
        
        for iv in intervals:
            all_intervals.append({
                'date': str(date),
                'symbol': symbol,
                'gain_pct': iv['gain_pct'],
                'duration_sec': iv['duration_sec'],
                'start_time': str(iv['start_time']),
                'peak_time': str(iv['peak_time'])
            })
        
        if (idx + 1) % 10 == 0:
            print(f"  已处理 {idx+1}/{len(units)}...")
    
    conn.close()
    
    print(f"\n找到 {len(all_intervals)} 个快速拉升区间")
    
    if not all_intervals:
        print("没有找到符合条件的区间")
        return
    
    df = pd.DataFrame(all_intervals)
    
    print("\n" + "=" * 50)
    print("涨幅分布")
    print("=" * 50)
    print(f"最小涨幅: {df['gain_pct'].min():.2f}%")
    print(f"最大涨幅: {df['gain_pct'].max():.2f}%")
    print(f"平均涨幅: {df['gain_pct'].mean():.2f}%")
    print(f"中位涨幅: {df['gain_pct'].median():.2f}%")
    
    print("\n" + "=" * 50)
    print("快速拉升持续时间分布")
    print("=" * 50)
    print(f"最短: {df['duration_sec'].min():.0f}秒")
    print(f"最长: {df['duration_sec'].max():.0f}秒")
    print(f"平均: {df['duration_sec'].mean():.0f}秒")
    print(f"中位: {df['duration_sec'].median():.0f}秒")
    
    # 详细分段
    bins = [0, 15, 30, 60, 120, 180, 300, 600, 1800]
    labels = ['<15s', '15-30s', '30s-1m', '1-2m', '2-3m', '3-5m', '5-10m', '>10m']
    df['duration_bin'] = pd.cut(df['duration_sec'], bins=bins, labels=labels)
    
    print("\n持续时间分段:")
    counts = df['duration_bin'].value_counts().sort_index()
    for label in labels:
        if label in counts.index:
            pct = counts[label] / len(df) * 100
            print(f"  {label:>10}: {counts[label]:>5} ({pct:.1f}%)")
    
    # 按涨幅分级分析
    print("\n" + "=" * 50)
    print("按涨幅分级的持续时间")
    print("=" * 50)
    
    gain_levels = [
        (0.5, 1.0, "小涨(0.5-1%)"),
        (1.0, 2.0, "中涨(1-2%)"),
        (2.0, 5.0, "大涨(2-5%)"),
        (5.0, 100, "暴涨(>5%)")
    ]
    
    for low, high, name in gain_levels:
        subset = df[(df['gain_pct'] >= low) & (df['gain_pct'] < high)]
        if len(subset) > 0:
            print(f"\n{name}: {len(subset)}个")
            print(f"  持续时间: 平均{subset['duration_sec'].mean():.0f}秒, 中位{subset['duration_sec'].median():.0f}秒")
            print(f"  分布: ", end="")
            dist = subset['duration_bin'].value_counts().sort_index()
            parts = []
            for label in labels:
                if label in dist.index and dist[label] > 0:
                    parts.append(f"{label}:{dist[label]}")
            print(", ".join(parts))
    
    # 给出区间建议
    print("\n" + "=" * 50)
    print("区间设计建议")
    print("=" * 50)
    
    median = df['duration_sec'].median()
    p25 = df['duration_sec'].quantile(0.25)
    p75 = df['duration_sec'].quantile(0.75)
    
    print(f"持续时间分位数: P25={p25:.0f}s, P50={median:.0f}s, P75={p75:.0f}s")
    print("")
    print("建议区间设置:")
    print("  1. 微观区间 (捕捉起爆瞬间)")
    print(f"     - {max(15, int(p25/4))}s : 超短线确认")
    print(f"     - {max(30, int(p25/2))}s : 短线确认")
    print("  2. 短期区间 (确认拉升趋势)")
    print(f"     - {int(median/2)}s : 趋势形成")
    print(f"     - {int(median)}s : 主趋势周期")
    print("  3. 中期区间 (判断大方向)")
    print(f"     - {int(p75)}s : 长周期确认")
    print(f"     - {min(1800, int(p75*1.5))}s : 超长周期")

if __name__ == '__main__':
    main()
