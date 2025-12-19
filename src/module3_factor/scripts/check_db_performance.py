#!/usr/bin/env python
# coding: utf-8
"""
检查数据库查询性能
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import psycopg2
import pandas as pd
from datetime import datetime
import time
import yaml

def check_indexes(conn):
    """检查索引"""
    print("\n" + "="*60)
    print("检查索引...")
    print("="*60)
    
    query = """
        SELECT 
            tablename,
            indexname,
            indexdef
        FROM pg_indexes
        WHERE schemaname = 'public'
        AND tablename IN ('market_data', 'order_book_detail')
        ORDER BY tablename, indexname
    """
    
    df = pd.read_sql(query, conn)
    print(f"\n找到 {len(df)} 个索引:")
    for idx, row in df.iterrows():
        print(f"  {row['tablename']}.{row['indexname']}")
        print(f"    {row['indexdef']}")
    
    return df

def check_table_stats(conn):
    """检查表统计信息"""
    print("\n" + "="*60)
    print("检查表统计信息...")
    print("="*60)
    
    query = """
        SELECT 
            schemaname,
            tablename,
            n_live_tup as row_count,
            n_dead_tup as dead_rows,
            last_vacuum,
            last_autovacuum,
            last_analyze,
            last_autoanalyze
        FROM pg_stat_user_tables
        WHERE tablename IN ('market_data', 'order_book_detail')
        ORDER BY tablename
    """
    
    df = pd.read_sql(query, conn)
    for idx, row in df.iterrows():
        print(f"\n{row['tablename']}:")
        print(f"  行数: {row['row_count']:,}")
        print(f"  死行: {row['dead_rows']:,}")
        print(f"  最后分析: {row['last_autoanalyze']}")
    
    return df

def test_query_performance(conn, symbol='113575.SH', test_date='2025-11-21'):
    """测试查询性能"""
    print("\n" + "="*60)
    print("测试查询性能...")
    print("="*60)
    
    # 测试1: 简单查询（带索引）
    print("\n测试1: 简单查询（应该很快）")
    start = time.time()
    query1 = """
        SELECT COUNT(*) as cnt
        FROM market_data
        WHERE level2_symbol = %s
        AND level3_type = 'L1'
        AND level1_date = %s::date
        LIMIT 1
    """
    try:
        cursor = conn.cursor()
        cursor.execute(query1, (symbol, test_date))
        result = cursor.fetchone()
        cursor.close()
        elapsed = time.time() - start
        print(f"  结果: {result[0]} 条记录")
        print(f"  耗时: {elapsed:.3f} 秒")
        if elapsed > 5:
            print(f"  ⚠️ 查询太慢！")
    except Exception as e:
        print(f"  ✗ 失败: {e}")
    
    # 测试2: EXPLAIN ANALYZE
    print("\n测试2: 查询计划分析")
    query2 = """
        EXPLAIN ANALYZE
        SELECT 
            push_time,
            latest_price,
            volume
        FROM market_data
        WHERE level2_symbol = %s
        AND level3_type = 'L1'
        AND level1_date = %s::date
        AND latest_price IS NOT NULL
        ORDER BY level4_seq
        LIMIT 1000
    """
    try:
        cursor = conn.cursor()
        cursor.execute(query2, (symbol, test_date))
        plan = cursor.fetchall()
        cursor.close()
        print("  查询计划:")
        for row in plan:
            print(f"    {row[0]}")
    except Exception as e:
        print(f"  ✗ 失败: {e}")

def check_locks(conn):
    """检查锁等待"""
    print("\n" + "="*60)
    print("检查锁等待...")
    print("="*60)
    
    query = """
        SELECT 
            pid,
            state,
            wait_event_type,
            wait_event,
            query_start,
            state_change,
            LEFT(query, 100) as query_preview
        FROM pg_stat_activity
        WHERE datname = current_database()
        AND state != 'idle'
        ORDER BY query_start
    """
    
    df = pd.read_sql(query, conn)
    if df.empty:
        print("  没有活动查询")
    else:
        print(f"  找到 {len(df)} 个活动查询:")
        for idx, row in df.iterrows():
            print(f"    PID {row['pid']}: {row['state']} - {row['wait_event_type']} - {row['wait_event']}")
            print(f"      查询: {row['query_preview']}")

def main():
    # 加载配置
    config_path = os.path.join(os.path.dirname(__file__), '..', 'configs', 'module3_config.yaml')
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    db_config = config.get('database', {})
    
    # 连接数据库
    print("连接数据库...")
    conn = psycopg2.connect(
        host=db_config.get('host', 'localhost'),
        port=db_config.get('port', 5432),
        database=db_config.get('database', 'trading_db'),
        user=db_config.get('user', 'postgres'),
        password=db_config.get('password', 'postgres'),
        connect_timeout=10
    )
    
    try:
        # 设置查询超时
        cursor = conn.cursor()
        cursor.execute("SET statement_timeout = '30s'")
        cursor.close()
        
        # 检查索引
        check_indexes(conn)
        
        # 检查表统计
        check_table_stats(conn)
        
        # 检查锁
        check_locks(conn)
        
        # 测试查询性能
        test_query_performance(conn)
        
    finally:
        conn.close()

if __name__ == '__main__':
    main()

