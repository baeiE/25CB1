#!/usr/bin/env python
# coding: utf-8
"""
简易数据检查 - 快速验证数据可用性
"""
import sys
import io
from pathlib import Path

# UTF-8输出
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, str(Path(__file__).parent))

print("=" * 60)
print("快速数据检查")
print("=" * 60)

try:
    from backend.db_manager import DatabaseManager
    
    db = DatabaseManager()
    conn = db.get_connection()
    
    if not conn:
        print("X 数据库连接失败")
        print("\n请检查:")
        print("  1. PostgreSQL是否运行")
        print("  2. configs/database.yaml配置是否正确")
        sys.exit(1)
    
    print("√ 数据库连接成功\n")
    
    # 快速检查
    cursor = conn.cursor()
    
    # 1. 检查标的
    cursor.execute("""
        SELECT COUNT(DISTINCT level2_symbol)
        FROM market_data
        WHERE level1_date >= CURRENT_DATE - 7
    """)
    symbol_count = cursor.fetchone()[0]
    print(f"1. 可用标的: {symbol_count} 个")
    
    # 2. 检查因子数据
    cursor.execute("""
        SELECT COUNT(*)
        FROM factor_values
        WHERE timestamp >= NOW() - INTERVAL '7 days'
    """)
    factor_count = cursor.fetchone()[0]
    print(f"2. 因子记录: {factor_count} 条")
    
    # 3. 检查市场数据
    cursor.execute("""
        SELECT COUNT(*)
        FROM market_data
        WHERE level3_type = 'L1'
          AND push_time >= NOW() - INTERVAL '7 days'
    """)
    market_count = cursor.fetchone()[0]
    print(f"3. 市场数据: {market_count} 条 (L1)")
    
    db.close()
    
    print("\n" + "=" * 60)
    print("检查结果")
    print("=" * 60)
    
    if symbol_count == 0:
        print("⚠ 无可用标的")
        print("\n建议: 启动Module2采集数据")
        print("  cd ../module2_jvquant")
        print("  python app.py")
    elif factor_count == 0:
        print("⚠ 无因子数据")
        print("\n建议: 在Module3中计算因子")
        print("  cd ../module3_factor")
        print("  python app.py")
        print("  访问 http://localhost:8003")
    elif factor_count < 100:
        print("⚠ 因子数据较少")
        print("\n建议: 继续积累数据或使用 --force 参数训练")
    else:
        print("√ 数据充足，可以开始训练!")
        print("\n运行训练:")
        print("  python train.py --days 7 --max-symbols 5 --force")
    
    print("=" * 60)

except Exception as e:
    print(f"\nX 检查失败: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

