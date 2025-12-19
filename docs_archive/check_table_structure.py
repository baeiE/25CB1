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

# 查看 market_data 和 order_book_detail 表结构
for table in ['market_data', 'order_book_detail']:
    print(f"\n表: {table}")
    print("="*70)
    
    cursor.execute(f"""
        SELECT column_name, data_type 
        FROM information_schema.columns
        WHERE table_name = '{table}'
        ORDER BY ordinal_position
        LIMIT 15
    """)
    
    print("字段:")
    for col, dtype in cursor.fetchall():
        print(f"  {col:30s} {dtype}")
    
    # 查询最新5条记录
    print(f"\n最新5条记录:")
    cursor.execute(f"SELECT * FROM {table} ORDER BY timestamp DESC LIMIT 5")
    
    rows = cursor.fetchall()
    if rows:
        # 获取列名
        colnames = [desc[0] for desc in cursor.description]
        print(f"  列: {', '.join(colnames[:5])}...")
        
        for row in rows:
            # 只显示前几个字段
            print(f"  {row[:5]}...")
    else:
        print("  无数据")

cursor.close()
conn.close()

