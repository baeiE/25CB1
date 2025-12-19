#!/usr/bin/env python
# coding: utf-8
"""修复数据库 - 添加字段并清理连接"""
import psycopg2
import sys

# 设置超时
conn = psycopg2.connect(
    host='localhost',
    port=5432,
    database='trading_db',
    user='postgres',
    password='postgres',
    connect_timeout=5,
    options='-c statement_timeout=10000'  # 10秒超时
)
conn.autocommit = True  # 避免事务锁
cur = conn.cursor()

print('1. 添加 calculation_method 字段...')
try:
    cur.execute("ALTER TABLE factor_values ADD COLUMN IF NOT EXISTS calculation_method VARCHAR(20) DEFAULT 'batch'")
    print('   字段添加成功')
except Exception as e:
    print(f'   字段可能已存在: {e}')

print('2. 清理阻塞连接...')
try:
    cur.execute("""
        SELECT pg_terminate_backend(pid) 
        FROM pg_stat_activity 
        WHERE datname = 'trading_db' 
        AND state LIKE 'idle in transaction%'
        AND pid != pg_backend_pid()
    """)
    print(f'   终止了 {cur.rowcount} 个阻塞连接')
except Exception as e:
    print(f'   清理失败: {e}')

print('3. 检查连接数...')
try:
    cur.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = 'trading_db'")
    print(f'   当前连接数: {cur.fetchone()[0]}')
except Exception as e:
    print(f'   查询失败: {e}')

cur.close()
conn.close()
print('\n完成!')

