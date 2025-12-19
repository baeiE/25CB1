#!/usr/bin/env python
# coding: utf-8
"""
检查 Module2 写入的实时数据
"""
import psycopg2
from datetime import datetime, timedelta
import sys
import io

if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'trading_db',
    'user': 'postgres',
    'password': 'postgres'
}

def check_all_market_tables():
    """检查所有行情相关表"""
    conn = psycopg2.connect(**DB_CONFIG)
    cursor = conn.cursor()
    
    print("="*70)
    print("  检查 Module2 写入的表")
    print("="*70)
    
    # 所有可能的行情表
    tables = [
        'market_data',
        'market_data_l1', 
        'market_data_l2',
        'market_data_l10',
        'order_book_detail',
        'market_data_p202511',  # 分区表
    ]
    
    for table in tables:
        try:
            # 检查表是否存在
            cursor.execute(f"""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables 
                    WHERE table_name = '{table}'
                )
            """)
            
            exists = cursor.fetchone()[0]
            if not exists:
                continue
            
            print(f"\n表: {table}")
            print("-" * 70)
            
            # 获取最新数据
            cursor.execute(f"""
                SELECT symbol, MAX(timestamp) as last_time, COUNT(*) as recent_count
                FROM {table}
                WHERE timestamp >= NOW() - INTERVAL '10 minutes'
                GROUP BY symbol
                ORDER BY last_time DESC
                LIMIT 5
            """)
            
            results = cursor.fetchall()
            if results:
                print("✓ 最近10分钟有数据:")
                for symbol, last_time, count in results:
                    age = datetime.now() - last_time
                    print(f"  {symbol}: {last_time} ({age.total_seconds():.0f}秒前), {count}条")
            else:
                # 检查表中最新的数据
                cursor.execute(f"""
                    SELECT symbol, MAX(timestamp) as last_time
                    FROM {table}
                    GROUP BY symbol
                    ORDER BY last_time DESC
                    LIMIT 3
                """)
                old_results = cursor.fetchall()
                if old_results:
                    print("✗ 最近10分钟无数据，表中最新数据:")
                    for symbol, last_time in old_results:
                        age = datetime.now() - last_time if last_time else None
                        age_str = f"({age.total_seconds()/3600:.1f}小时前)" if age else "N/A"
                        print(f"  {symbol}: {last_time} {age_str}")
                else:
                    print("✗ 表为空")
                    
        except Exception as e:
            print(f"✗ 检查失败: {e}")
    
    cursor.close()
    conn.close()

def check_factor_calculation():
    """检查因子计算情况"""
    conn = psycopg2.connect(**DB_CONFIG)
    cursor = conn.cursor()
    
    print("\n" + "="*70)
    print("  检查 Module3 因子计算")
    print("="*70)
    
    # 检查最近的因子数据
    cursor.execute("""
        SELECT symbol, MAX(timestamp) as last_time, COUNT(*) as count
        FROM factor_values
        WHERE timestamp >= NOW() - INTERVAL '10 minutes'
        GROUP BY symbol
        ORDER BY last_time DESC
        LIMIT 5
    """)
    
    results = cursor.fetchall()
    if results:
        print("\n✓ 最近10分钟有因子计算:")
        for symbol, last_time, count in results:
            age = datetime.now() - last_time
            print(f"  {symbol}: {last_time} ({age.total_seconds():.0f}秒前), {count}条")
    else:
        print("\n✗ 最近10分钟无因子计算")
        
        # 检查 Module3 是否在运行
        import requests
        try:
            resp = requests.get('http://localhost:8003/api/status', timeout=2)
            if resp.status_code == 200:
                print("  Module3 服务运行中，但未生成新因子")
                print("  可能原因:")
                print("    1. Module3 未订阅正确的标的")
                print("    2. Module3 未连接到 Module2")
                print("    3. Module3 配置问题")
            else:
                print("  Module3 服务异常")
        except:
            print("  Module3 服务未运行")
    
    cursor.close()
    conn.close()

def main():
    print("\n" + "="*70)
    print("  Module2 数据流检查")
    print("="*70)
    
    check_all_market_tables()
    check_factor_calculation()
    
    print("\n" + "="*70)
    print("  诊断结论")
    print("="*70)
    print("""
如果 market_data、order_book_detail 或分区表有最近数据：
  → Module2 正常工作 ✓
  
如果 factor_values 无最近数据：
  → Module3 未接收到 Module2 数据或未运行 ✗
  → 需要检查 Module3 配置和订阅
    """)

if __name__ == '__main__':
    main()

