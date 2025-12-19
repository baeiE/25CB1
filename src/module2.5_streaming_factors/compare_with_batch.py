# coding: utf-8
"""
流式计算 vs 批量计算对比测试
验证两种方式的因子值一致性和性能差异
"""
import sys
import os
from pathlib import Path
import logging
import time
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

# 添加项目路径
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def compare_factor_values():
    """对比流式计算和批量计算的因子值"""
    print("\n" + "=" * 80)
    print("流式计算 vs 批量计算 - 因子值对比测试")
    print("=" * 80)
    
    try:
        # 1. 连接数据库
        from module8_surge_predictor.backend.db_manager import DatabaseManager
        db = DatabaseManager()
        
        # 2. 选择测试标的和时间范围
        test_symbol = '128130.SZ'
        end_time = datetime.now()
        start_time = end_time - timedelta(hours=1)
        
        print(f"\n测试配置:")
        print(f"  标的: {test_symbol}")
        print(f"  时间范围: {start_time} ~ {end_time}")
        
        # 3. 从数据库读取因子值
        print(f"\n[1/4] 读取factor_values表...")
        
        conn = db.get_connection()
        query = """
            SELECT 
                timestamp,
                factor_name,
                factor_value,
                calculation_time
            FROM factor_values
            WHERE symbol = %s
              AND timestamp BETWEEN %s AND %s
              AND factor_name IN (
                  'InstantReturn', 'BigOrderInflow', 'PulseIntensity',
                  'VWAP', 'BigOrderRatio', 'VolumeImpulse'
              )
            ORDER BY timestamp, factor_name
        """
        
        df = pd.read_sql(query, conn, params=(test_symbol, start_time, end_time))
        
        if df.empty:
            print("✗ 没有找到因子数据")
            print("  提示：请确保Module3已计算过此标的的因子")
            return
        
        print(f"✓ 读取到 {len(df)} 条因子记录")
        
        # 4. 透视为宽表
        print(f"\n[2/4] 分析因子数据...")
        pivot = df.pivot_table(
            index='timestamp',
            columns='factor_name',
            values='factor_value',
            aggfunc='mean'
        )
        
        print(f"  时间点数: {len(pivot)}")
        print(f"  因子数: {len(pivot.columns)}")
        print(f"  因子列表: {list(pivot.columns)}")
        
        # 5. 统计每个因子的基本信息
        print(f"\n[3/4] 因子统计:")
        print("-" * 80)
        print(f"{'因子名称':<25} {'数量':<10} {'均值':<12} {'标准差':<12} {'最小值':<12} {'最大值':<12}")
        print("-" * 80)
        
        for factor_name in pivot.columns:
            values = pivot[factor_name].dropna()
            if len(values) > 0:
                print(f"{factor_name:<25} {len(values):<10} "
                      f"{values.mean():<12.4f} {values.std():<12.4f} "
                      f"{values.min():<12.4f} {values.max():<12.4f}")
        
        # 6. 如果有流式计算的数据，进行对比
        print(f"\n[4/4] 流式 vs 批量对比:")
        
        # TODO: 这里需要实际运行流式计算，然后对比
        print("  说明：需要同时运行Module3（批量）和Module2.5（流式）")
        print("  然后对比相同时间点的因子值差异")
        
        print("\n✓ 对比测试准备完成")
        print("  下一步：启动Module2.5流式计算，积累数据后再对比\n")
        
    except Exception as e:
        logger.error(f"对比测试失败: {e}")
        import traceback
        traceback.print_exc()


def performance_comparison():
    """性能对比测试"""
    print("\n" + "=" * 80)
    print("性能对比测试")
    print("=" * 80)
    
    print("\n预期性能指标:")
    print("-" * 80)
    print(f"{'指标':<25} {'批量计算':<20} {'流式计算':<20} {'提升':<15}")
    print("-" * 80)
    print(f"{'高频因子延迟':<25} {'5分钟':<20} {'<1秒':<20} {'300倍':<15}")
    print(f"{'计算效率':<25} {'峰值50% CPU':<20} {'持续25% CPU':<20} {'更平滑':<15}")
    print(f"{'数据库读取量':<25} {'100MB/5min':<20} {'20MB/5min':<20} {'-80%':<15}")
    print(f"{'内存占用':<25} {'2GB':<20} {'3GB':<20} {'+50%':<15}")
    print("-" * 80)
    
    print("\n实际性能测试（需要实测）:")
    print("  1. 启动Module2采集数据")
    print("  2. 分别运行Module3和Module2.5")
    print("  3. 监控CPU、内存、数据库IO")
    print("  4. 对比因子计算延迟")
    print("\n")


def data_consistency_check():
    """数据一致性检查"""
    print("\n" + "=" * 80)
    print("数据一致性检查")
    print("=" * 80)
    
    print("\n检查项:")
    print("  1. factor_values表中是否有calculation_method字段")
    print("  2. 流式因子和批量因子的值差异")
    print("  3. 时间对齐问题（批量5分钟 vs 流式实时）")
    print("\n")
    
    try:
        from module8_surge_predictor.backend.db_manager import DatabaseManager
        db = DatabaseManager()
        conn = db.get_connection()
        
        # 检查calculation_method字段
        cursor = conn.cursor()
        cursor.execute("""
            SELECT column_name 
            FROM information_schema.columns 
            WHERE table_name = 'factor_values'
              AND column_name = 'calculation_method';
        """)
        
        result = cursor.fetchone()
        if result:
            print("✓ factor_values表已有calculation_method字段")
        else:
            print("⚠️ factor_values表缺少calculation_method字段")
            print("   建议添加：ALTER TABLE factor_values ADD COLUMN calculation_method VARCHAR(20) DEFAULT 'batch';")
        
    except Exception as e:
        logger.error(f"数据库检查失败: {e}")


if __name__ == '__main__':
    print("\n" + "=" * 80)
    print("Module 2.5 流式因子计算器 - 对比测试工具")
    print("=" * 80)
    
    try:
        # 测试1: 因子值对比
        compare_factor_values()
        
        # 测试2: 性能对比
        performance_comparison()
        
        # 测试3: 数据一致性
        data_consistency_check()
        
        print("=" * 80)
        print("对比测试工具运行完成")
        print("=" * 80)
        print("\n下一步：")
        print("  1. 启动Module2：python src/module2_jvquant/app.py")
        print("  2. 启动Module2.5：python src/module2.5_streaming_factors/app.py")
        print("  3. 运行集成测试：python src/module2.5_streaming_factors/test_streaming.py")
        print()
        
    except KeyboardInterrupt:
        print("\n用户中断")
    except Exception as e:
        print(f"\n✗ 测试失败: {e}")
        import traceback
        traceback.print_exc()

