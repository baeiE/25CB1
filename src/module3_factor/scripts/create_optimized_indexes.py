#!/usr/bin/env python
# coding: utf-8
"""
创建优化的数据库索引
解决查询卡死问题
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import psycopg2
import yaml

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
    
    cursor = conn.cursor()
    
    try:
        print("\n创建优化索引...")
        
        # 1. 复合索引
        print("1. 创建复合索引 idx_market_data_symbol_type_date...")
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_market_data_symbol_type_date 
            ON market_data(level2_symbol, level3_type, level1_date)
        """)
        print("   完成")
        
        # 2. 时间索引
        print("2. 创建时间索引...")
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_market_data_push_time 
            ON market_data(push_time) 
            WHERE push_time IS NOT NULL
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_market_data_trade_time 
            ON market_data(trade_time) 
            WHERE trade_time IS NOT NULL
        """)
        print("   完成")
        
        # 3. 覆盖索引（L1）
        print("3. 创建L1覆盖索引...")
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_market_data_l1_covering 
            ON market_data(level2_symbol, level3_type, level1_date, push_time, latest_price, volume, turnover)
            WHERE level3_type = 'L1' AND latest_price IS NOT NULL
        """)
        print("   完成")
        
        # 4. 覆盖索引（L2）
        print("4. 创建L2覆盖索引...")
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_market_data_l2_covering 
            ON market_data(level2_symbol, level3_type, level1_date, trade_time, trade_price, trade_quantity)
            WHERE level3_type = 'L2' AND trade_price IS NOT NULL
        """)
        print("   完成")
        
        # 5. 分析表
        print("5. 分析表统计信息...")
        cursor.execute("ANALYZE market_data")
        cursor.execute("ANALYZE order_book_detail")
        print("   完成")
        
        # 提交
        conn.commit()
        print("\n所有索引创建完成！")
        
        # 检查索引
        print("\n检查创建的索引...")
        cursor.execute("""
            SELECT indexname, indexdef
            FROM pg_indexes
            WHERE tablename = 'market_data'
            AND indexname LIKE '%symbol%type%'
            ORDER BY indexname
        """)
        indexes = cursor.fetchall()
        for idx_name, idx_def in indexes:
            print(f"  {idx_name}")
        
    except Exception as e:
        print(f"\n错误: {e}")
        conn.rollback()
        import traceback
        traceback.print_exc()
    finally:
        cursor.close()
        conn.close()

if __name__ == '__main__':
    main()

