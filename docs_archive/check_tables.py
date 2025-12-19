#!/usr/bin/env python
# coding: utf-8
import psycopg2
import sys
import io

if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

conn = psycopg2.connect(
    host='localhost',
    port=5432,
    database='trading_db',
    user='postgres',
    password='postgres'
)

cursor = conn.cursor()

# 查询所有表
cursor.execute("""
    SELECT table_name 
    FROM information_schema.tables 
    WHERE table_schema = 'public'
    ORDER BY table_name
""")

print("数据库 trading_db 中的所有表:")
print("="*50)
for row in cursor.fetchall():
    table_name = row[0]
    
    # 查询每个表的记录数
    cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
    count = cursor.fetchone()[0]
    
    print(f"{table_name:30s} | {count:10d} 条记录")

print("="*50)

# 查询 factor_values 表的最新数据
print("\nfactor_values 表最近数据:")
cursor.execute("""
    SELECT symbol, MAX(timestamp) as last_time, COUNT(*) as count
    FROM factor_values
    GROUP BY symbol
    ORDER BY last_time DESC
    LIMIT 5
""")

for symbol, last_time, count in cursor.fetchall():
    from datetime import datetime
    age = datetime.now() - last_time if last_time else None
    age_str = f"{age.total_seconds():.0f}秒前" if age else "N/A"
    print(f"  {symbol}: {last_time} ({age_str}), 共{count}条")

cursor.close()
conn.close()

