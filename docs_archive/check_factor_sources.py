#!/usr/bin/env python
# coding: utf-8
"""
因子数据源监控脚本
检查batch和realtime因子的数据量、来源分布、新鲜度等
"""
import psycopg2
import yaml
from datetime import datetime, timedelta
from pathlib import Path
from collections import defaultdict

def load_db_config():
    """加载数据库配置"""
    config_path = Path("configs/database.yaml")
    with open(config_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)

def connect_db():
    """连接数据库"""
    config = load_db_config()
    return psycopg2.connect(
        host=config['host'],
        port=config['port'],
        database=config['database'],
        user=config['user'],
        password=config['password']
    )

def check_calculation_method_field():
    """检查calculation_method字段是否存在"""
    conn = connect_db()
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT column_name 
        FROM information_schema.columns 
        WHERE table_name = 'factor_values' 
          AND column_name = 'calculation_method'
    """)
    
    exists = cursor.fetchone() is not None
    cursor.close()
    conn.close()
    
    return exists

def get_factor_source_stats(hours=1):
    """获取因子来源统计"""
    conn = connect_db()
    cursor = conn.cursor()
    
    time_threshold = datetime.now() - timedelta(hours=hours)
    
    # 检查是否有calculation_method字段
    has_cm_field = check_calculation_method_field()
    
    if has_cm_field:
        # 按来源统计
        cursor.execute("""
            SELECT 
                calculation_method,
                COUNT(*) as count,
                COUNT(DISTINCT symbol) as symbols,
                MIN(timestamp) as earliest,
                MAX(timestamp) as latest
            FROM factor_values
            WHERE timestamp >= %s
            GROUP BY calculation_method
            ORDER BY calculation_method
        """, (time_threshold,))
        
        sources = cursor.fetchall()
        
        print(f"=" * 70)
        print(f"因子数据源统计 (最近{hours}小时)")
        print(f"=" * 70)
        
        total_count = 0
        for source, count, symbols, earliest, latest in sources:
            print(f"\n📊 {source or '未标记'} 因子:")
            print(f"   数据量: {count:,} 条")
            print(f"   标的数: {symbols} 个")
            print(f"   时间范围: {earliest.strftime('%H:%M:%S')} ~ {latest.strftime('%H:%M:%S')}")
            
            age = (datetime.now() - latest).total_seconds()
            if age < 60:
                freshness = f"{int(age)}秒前 ✓"
            elif age < 300:
                freshness = f"{int(age/60)}分钟前 ⚠"
            else:
                freshness = f"{int(age/60)}分钟前 ✗"
            print(f"   最新数据: {freshness}")
            
            total_count += count
        
        print(f"\n总计: {total_count:,} 条因子数据")
        
        # 各标的的因子来源分布
        print(f"\n" + "=" * 70)
        print("各标的因子来源分布")
        print("=" * 70)
        
        cursor.execute("""
            SELECT 
                symbol,
                calculation_method,
                COUNT(*) as count,
                MAX(timestamp) as latest
            FROM factor_values
            WHERE timestamp >= %s
            GROUP BY symbol, calculation_method
            ORDER BY symbol, calculation_method
        """, (time_threshold,))
        
        symbol_sources = defaultdict(dict)
        for symbol, method, count, latest in cursor.fetchall():
            symbol_sources[symbol][method or '未标记'] = {
                'count': count,
                'latest': latest
            }
        
        for symbol in sorted(symbol_sources.keys()):
            sources = symbol_sources[symbol]
            print(f"\n{symbol}:")
            for method, data in sources.items():
                age = (datetime.now() - data['latest']).total_seconds()
                print(f"  {method}: {data['count']:,}条, {int(age)}秒前")
    
    else:
        print(f"⚠ calculation_method字段不存在,显示总体统计")
        print(f"=" * 70)
        print(f"因子数据统计 (最近{hours}小时)")
        print(f"=" * 70)
        
        cursor.execute("""
            SELECT 
                COUNT(*) as count,
                COUNT(DISTINCT symbol) as symbols,
                MIN(timestamp) as earliest,
                MAX(timestamp) as latest
            FROM factor_values
            WHERE timestamp >= %s
        """, (time_threshold,))
        
        row = cursor.fetchone()
        if row:
            count, symbols, earliest, latest = row
            print(f"\n总数据量: {count:,} 条")
            print(f"标的数量: {symbols} 个")
            print(f"时间范围: {earliest.strftime('%H:%M:%S')} ~ {latest.strftime('%H:%M:%S')}")
            
            age = (datetime.now() - latest).total_seconds()
            print(f"最新数据: {int(age)}秒前")
    
    cursor.close()
    conn.close()

def check_data_gap():
    """检查数据中断(超过2分钟无新数据)"""
    conn = connect_db()
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT symbol, MAX(timestamp) as latest
        FROM factor_values
        WHERE timestamp >= NOW() - INTERVAL '1 hour'
        GROUP BY symbol
        HAVING MAX(timestamp) < NOW() - INTERVAL '2 minutes'
    """)
    
    gaps = cursor.fetchall()
    
    if gaps:
        print(f"\n" + "=" * 70)
        print("⚠ 数据中断检测 (超过2分钟无新数据)")
        print("=" * 70)
        
        for symbol, latest in gaps:
            age = (datetime.now() - latest).total_seconds()
            print(f"  {symbol}: {int(age/60)}分钟前 (最后更新: {latest.strftime('%H:%M:%S')})")
    else:
        print(f"\n✓ 所有标的数据更新正常(<2分钟)")
    
    cursor.close()
    conn.close()

def add_calculation_method_field():
    """添加calculation_method字段到factor_values表"""
    print("\n正在添加calculation_method字段...")
    
    conn = connect_db()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            ALTER TABLE factor_values 
            ADD COLUMN IF NOT EXISTS calculation_method VARCHAR(20) DEFAULT 'batch'
        """)
        
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_factor_calc_method 
            ON factor_values(calculation_method)
        """)
        
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_factor_symbol_time_method
            ON factor_values(symbol, timestamp, calculation_method)
        """)
        
        conn.commit()
        print("✓ calculation_method字段添加成功")
        print("✓ 相关索引创建成功")
        
    except Exception as e:
        conn.rollback()
        print(f"✗ 添加字段失败: {e}")
    
    finally:
        cursor.close()
        conn.close()

def main():
    print("=" * 70)
    print("因子数据源监控系统")
    print(f"执行时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 70)
    
    # 检查并添加calculation_method字段
    if not check_calculation_method_field():
        print("\n⚠ 检测到factor_values表缺少calculation_method字段")
        response = input("是否添加此字段? (y/n): ")
        if response.lower() == 'y':
            add_calculation_method_field()
        else:
            print("跳过添加字段")
    
    # 显示统计信息
    get_factor_source_stats(hours=1)
    
    # 检查数据中断
    check_data_gap()
    
    print(f"\n" + "=" * 70)
    print("监控完成")
    print("=" * 70)

if __name__ == '__main__':
    main()

