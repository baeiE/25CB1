#!/usr/bin/env python
# coding: utf-8
"""
检查实时数据流转情况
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

def print_section(title):
    print(f"\n{'='*70}")
    print(f"  {title}")
    print(f"{'='*70}\n")

def check_recent_data():
    """检查最近的数据"""
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        cursor = conn.cursor()
        
        # 1. 检查最近的 L1 行情数据
        print_section("1. 最近的 L1 行情数据 (market_data_l1)")
        
        cursor.execute("""
            SELECT symbol, MAX(timestamp) as last_time, COUNT(*) as count
            FROM market_data_l1
            WHERE timestamp >= NOW() - INTERVAL '1 hour'
            GROUP BY symbol
            ORDER BY last_time DESC
            LIMIT 10
        """)
        
        results = cursor.fetchall()
        if results:
            print("最近1小时有行情数据的标的:")
            for symbol, last_time, count in results:
                age = datetime.now() - last_time
                print(f"  {symbol}: 最后更新 {last_time} ({age.total_seconds():.0f}秒前), 数据量={count}")
        else:
            print("✗ 最近1小时无L1行情数据")
            print("  → Module2 可能未运行或未采集到数据")
        
        # 2. 检查最近的因子数据
        print_section("2. 最近的因子数据 (factor_values)")
        
        cursor.execute("""
            SELECT symbol, MAX(timestamp) as last_time, COUNT(*) as count,
                   COUNT(DISTINCT factor_name) as factor_count
            FROM factor_values
            WHERE timestamp >= NOW() - INTERVAL '1 hour'
            GROUP BY symbol
            ORDER BY last_time DESC
            LIMIT 10
        """)
        
        results = cursor.fetchall()
        if results:
            print("最近1小时有因子数据的标的:")
            for symbol, last_time, count, factor_count in results:
                age = datetime.now() - last_time
                print(f"  {symbol}: 最后更新 {last_time} ({age.total_seconds():.0f}秒前)")
                print(f"    → 数据量={count}, 因子种类={factor_count}")
        else:
            print("✗ 最近1小时无因子数据")
            print("  → Module3 可能未运行或Module2无数据输入")
        
        # 3. 检查特定标的的详细数据
        print_section("3. 检查特定标的详细情况")
        
        # 获取最近有数据的标的
        cursor.execute("""
            SELECT DISTINCT symbol
            FROM factor_values
            WHERE timestamp >= NOW() - INTERVAL '10 minutes'
            ORDER BY symbol
            LIMIT 3
        """)
        
        recent_symbols = [row[0] for row in cursor.fetchall()]
        
        if recent_symbols:
            print(f"最近10分钟有数据的标的: {', '.join(recent_symbols)}")
            
            for symbol in recent_symbols[:1]:  # 只检查第一个
                print(f"\n检查标的 {symbol} 的数据:")
                
                # 行情数据
                cursor.execute("""
                    SELECT timestamp, latest_price
                    FROM market_data_l1
                    WHERE symbol = %s
                      AND timestamp >= NOW() - INTERVAL '5 minutes'
                    ORDER BY timestamp DESC
                    LIMIT 5
                """, (symbol,))
                
                market_data = cursor.fetchall()
                if market_data:
                    print(f"  ✓ 最近5分钟有 {len(market_data)} 条行情数据")
                    for ts, price in market_data[:3]:
                        age = datetime.now() - ts
                        print(f"    - {ts} ({age.total_seconds():.0f}秒前): 价格={price}")
                else:
                    print(f"  ✗ 最近5分钟无行情数据")
                
                # 因子数据
                cursor.execute("""
                    SELECT timestamp, COUNT(DISTINCT factor_name) as factor_count
                    FROM factor_values
                    WHERE symbol = %s
                      AND timestamp >= NOW() - INTERVAL '5 minutes'
                    GROUP BY timestamp
                    ORDER BY timestamp DESC
                    LIMIT 5
                """, (symbol,))
                
                factor_data = cursor.fetchall()
                if factor_data:
                    print(f"  ✓ 最近5分钟有 {len(factor_data)} 个时间点的因子数据")
                    for ts, count in factor_data[:3]:
                        age = datetime.now() - ts
                        print(f"    - {ts} ({age.total_seconds():.0f}秒前): {count}个因子")
                else:
                    print(f"  ✗ 最近5分钟无因子数据")
                
                # 得分引擎需要的数据量
                cursor.execute("""
                    SELECT COUNT(DISTINCT timestamp) as time_points
                    FROM factor_values
                    WHERE symbol = %s
                      AND timestamp >= NOW() - INTERVAL '5 minutes'
                """, (symbol,))
                
                time_points = cursor.fetchone()[0]
                print(f"\n  数据充足性分析:")
                print(f"    - 5分钟内时间点数: {time_points}")
                print(f"    - 得分引擎需要: 至少30个时间点（seq_length=30）")
                
                if time_points >= 30:
                    print(f"    ✓ 数据充足，应该可以计算得分")
                else:
                    print(f"    ✗ 数据不足，无法计算得分")
                    print(f"      需要再等 {30 - time_points} 个数据点")
        else:
            print("✗ 最近10分钟完全无因子数据")
        
        # 4. 检查得分引擎查询的具体条件
        print_section("4. 得分引擎查询条件分析")
        
        print("得分引擎查询逻辑:")
        print("  1. 查询最近5分钟的因子数据")
        print("  2. 需要至少30个连续时间点（每秒1个）")
        print("  3. 需要18个核心因子完整")
        
        # 检查是否满足条件
        cursor.execute("""
            SELECT symbol, 
                   COUNT(DISTINCT timestamp) as time_points,
                   MAX(timestamp) as last_time
            FROM factor_values
            WHERE timestamp >= NOW() - INTERVAL '5 minutes'
            GROUP BY symbol
            HAVING COUNT(DISTINCT timestamp) >= 30
            ORDER BY last_time DESC
        """)
        
        qualified = cursor.fetchall()
        if qualified:
            print(f"\n✓ 有 {len(qualified)} 个标的满足计算条件:")
            for symbol, points, last_time in qualified:
                age = datetime.now() - last_time
                print(f"  {symbol}: {points}个时间点, 最后更新{age.total_seconds():.0f}秒前")
        else:
            print("\n✗ 没有标的满足计算条件")
            print("  原因: 数据点不足30个或数据太旧")
        
        # 5. 检查数据更新频率
        print_section("5. 数据更新频率")
        
        cursor.execute("""
            SELECT 
                EXTRACT(EPOCH FROM (MAX(timestamp) - MIN(timestamp))) / NULLIF(COUNT(DISTINCT timestamp) - 1, 0) as avg_interval
            FROM factor_values
            WHERE timestamp >= NOW() - INTERVAL '5 minutes'
        """)
        
        result = cursor.fetchone()
        if result and result[0]:
            avg_interval = result[0]
            print(f"平均数据间隔: {avg_interval:.1f}秒")
            
            if avg_interval <= 2:
                print("  ✓ 更新频率正常（约每秒）")
            else:
                print(f"  ⚠️  更新频率较慢（应该每秒更新）")
        else:
            print("  ✗ 无法计算数据间隔")
        
        cursor.close()
        conn.close()
        
    except Exception as e:
        print(f"✗ 检查失败: {e}")
        import traceback
        traceback.print_exc()

def check_module_status():
    """检查模块运行状态"""
    print_section("6. 模块运行状态检查")
    
    import requests
    
    modules = [
        ("Module2 (数据采集)", "http://localhost:8002", "/health"),
        ("Module3 (因子计算)", "http://localhost:8003", "/api/status"),
        ("Module8 (得分引擎)", "http://localhost:8008", "/health"),
    ]
    
    for name, base_url, path in modules:
        try:
            response = requests.get(f"{base_url}{path}", timeout=2)
            if response.status_code == 200:
                print(f"✓ {name}: 运行中")
            else:
                print(f"⚠️  {name}: HTTP {response.status_code}")
        except requests.exceptions.ConnectionError:
            print(f"✗ {name}: 未运行")
        except Exception as e:
            print(f"✗ {name}: 检查失败 ({e})")

def main():
    print("\n" + "="*70)
    print("  实时数据流转检查")
    print("="*70)
    
    check_recent_data()
    check_module_status()
    
    print_section("诊断结论")
    
    print("如果看到以下情况，说明数据链路正常:")
    print("  ✓ Module2 有最近1分钟内的行情数据")
    print("  ✓ Module3 有最近1分钟内的因子数据")
    print("  ✓ 因子数据时间点 >= 30个")
    print("  ✓ 所有模块都在运行")
    print("\n如果数据不足:")
    print("  1. 检查 Module2 是否正在采集（应该每秒更新）")
    print("  2. 检查 Module3 是否正在计算（接收Module2数据）")
    print("  3. 等待至少30秒让数据积累")
    print("\n" + "="*70)

if __name__ == '__main__':
    main()

