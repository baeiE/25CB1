#!/usr/bin/env python
# coding: utf-8
"""
快速检查数据可用性
"""
import sys
import io
from pathlib import Path

# 设置控制台输出为UTF-8
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, str(Path(__file__).parent))

from backend.db_manager import DatabaseManager
from datetime import datetime, timedelta

print("=" * 60)
print("快速数据检查")
print("=" * 60)

db = DatabaseManager()
conn = db.get_connection()

if not conn:
    print("✗ 数据库连接失败")
    sys.exit(1)

print("✓ 数据库连接成功\n")

# 检查标的
symbols = db.get_available_symbols(days=7)
print(f"可用标的: {len(symbols)} 个")
if symbols:
    print(f"  示例: {symbols[:3]}")

# 检查因子数据
print(f"\n检查因子数据...")
end_time = datetime.now()
start_time = end_time - timedelta(days=3)

if symbols:
    test_symbol = symbols[0]
    print(f"测试标的: {test_symbol}")
    
    # 检查factor_values表
    cursor = conn.cursor()
    cursor.execute("""
        SELECT COUNT(*), 
               COUNT(DISTINCT factor_name),
               MIN(timestamp),
               MAX(timestamp)
        FROM factor_values
        WHERE symbol = %s
          AND timestamp >= %s
    """, (test_symbol, start_time))
    
    row = cursor.fetchone()
    if row:
        count, factors, min_time, max_time = row
        print(f"\n因子数据统计:")
        print(f"  记录数: {count}")
        print(f"  因子数: {factors}")
        print(f"  时间范围: {min_time} ~ {max_time}")
        
        if count == 0:
            print("\n⚠️ 警告: 没有因子数据!")
            print("需要先在Module3中计算因子:")
            print("  1. 启动Module3: cd ../module3_factor && python app.py")
            print("  2. 访问 http://localhost:8003")
            print("  3. 选择标的和时间范围，计算因子")
        else:
            # 检查具体有哪些因子
            cursor.execute("""
                SELECT DISTINCT factor_name
                FROM factor_values
                WHERE symbol = %s
                  AND timestamp >= %s
                ORDER BY factor_name
            """, (test_symbol, start_time))
            
            available_factors = [row[0] for row in cursor.fetchall()]
            print(f"\n可用因子 ({len(available_factors)}个):")
            for f in available_factors[:10]:
                print(f"  - {f}")
            if len(available_factors) > 10:
                print(f"  ... 还有 {len(available_factors)-10} 个")
    
    # 检查市场数据
    cursor.execute("""
        SELECT COUNT(*),
               MIN(push_time),
               MAX(push_time)
        FROM market_data
        WHERE level2_symbol = %s
          AND level3_type = 'L1'
          AND push_time >= %s
    """, (test_symbol, start_time))
    
    row = cursor.fetchone()
    if row:
        count, min_time, max_time = row
        print(f"\n市场数据统计 (L1):")
        print(f"  记录数: {count}")
        print(f"  时间范围: {min_time} ~ {max_time}")

db.close()

print("\n" + "=" * 60)
print("检查完成")
print("=" * 60)

