#!/usr/bin/env python
# coding: utf-8
import psycopg2
import sys
import io
from datetime import datetime, date

if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

conn = psycopg2.connect(
    host='localhost',
    port=5432,
    database='trading_db',
    user='postgres',
    password='postgres'
)

cursor = conn.cursor()

print("="*70)
print("  检查今日实时数据")
print("="*70)

today = date.today()

# 1. 检查 order_book_detail 今日数据
cursor.execute("""
    SELECT level1_date, level2_symbol, price, side
    FROM order_book_detail
    WHERE level1_date = %s
    ORDER BY level4_seq DESC
    LIMIT 5
""", (today,))

print(f"\norder_book_detail 今日数据 ({today}):")
rows = cursor.fetchall()
if rows:
    for dt, sym, price, side in rows:
        print(f"  {sym} | {side} | ¥{price}")
    
    # 统计今日总量
    cursor.execute("SELECT COUNT(*) FROM order_book_detail WHERE level1_date = %s", (today,))
    count = cursor.fetchone()[0]
    print(f"  ✓ 今日共 {count} 条")
else:
    print("  ✗ 今日无数据")

# 2. 检查 factor_values 今日数据
cursor.execute("""
    SELECT symbol, MAX(timestamp) as last_time
    FROM factor_values
    WHERE DATE(timestamp) = %s
    GROUP BY symbol
    ORDER BY last_time DESC
    LIMIT 5
""", (today,))

print(f"\nfactor_values 今日数据:")
rows2 = cursor.fetchall()
if rows2:
    for sym, last_time in rows2:
        age = datetime.now() - last_time
        print(f"  {sym}: {last_time} ({age.total_seconds():.0f}秒前)")
    
    cursor.execute("SELECT COUNT(*) FROM factor_values WHERE DATE(timestamp) = %s", (today,))
    count2 = cursor.fetchone()[0]
    print(f"  ✓ 今日共 {count2} 条")
else:
    print("  ✗ 今日无数据")

print("\n" + "="*70)
print("结论:")
if rows and not rows2:
    print("  ✓ Module2 正在采集数据写入 order_book_detail")
    print("  ✗ Module3 未计算因子或未写入 factor_values")
    print("  → 问题在 Module2 → Module3 的数据流转")
elif not rows:
    print("  ✗ Module2 未写入今日数据到 order_book_detail")
    print("  可能写入了其他表（如分区表）")
else:
    print("  ✓ Module2 和 Module3 都有今日数据")

cursor.close()
conn.close()

