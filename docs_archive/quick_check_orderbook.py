#!/usr/bin/env python
# coding: utf-8
import psycopg2
import sys
import io
from datetime import datetime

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

# 查看 order_book_detail 表结构
cursor.execute("""
    SELECT column_name 
    FROM information_schema.columns
    WHERE table_name = 'order_book_detail'
    ORDER BY ordinal_position
""")

columns = [r[0] for r in cursor.fetchall()]
print("order_book_detail 字段:")
print(", ".join(columns))

# 找时间字段
time_col = None
for col in columns:
    if 'time' in col.lower() or 'date' in col.lower():
        time_col = col
        break

print(f"\n使用时间字段: {time_col}")

# 查询最新数据
if time_col:
    cursor.execute(f"""
        SELECT code, {time_col}
        FROM order_book_detail
        ORDER BY {time_col} DESC
        LIMIT 5
    """)
    
    print("\n最新5条数据:")
    for code, ts in cursor.fetchall():
        if ts:
            age = datetime.now() - ts
            print(f"  {code}: {ts} ({age.total_seconds():.0f}秒前)")
        else:
            print(f"  {code}: {ts}")

cursor.close()
conn.close()

