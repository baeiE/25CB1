#!/usr/bin/env python
# coding: utf-8
"""
为因子表添加数据源字段并更新现有因子
"""
import psycopg2
import sys
import yaml
from pathlib import Path

def load_config():
    """加载配置"""
    config_path = Path(__file__).parent.parent / 'configs' / 'module3_config.yaml'
    with open(config_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)

def update_factor_tables():
    """更新因子表结构并分类数据源"""
    try:
        config = load_config()
        db_config = config['database']
        
        print(f"[INFO] 连接PostgreSQL: {db_config['host']}:{db_config['port']}/{db_config['database']}")
        
        conn = psycopg2.connect(
            host=db_config['host'],
            port=db_config['port'],
            database=db_config['database'],
            user=db_config['user'],
            password=db_config['password']
        )
        
        cursor = conn.cursor()
        
        # 1. 添加数据源字段
        print("\n[STEP 1] 添加数据源字段...")
        cursor.execute('''
        ALTER TABLE factor_definitions 
        ADD COLUMN IF NOT EXISTS data_source VARCHAR(20) DEFAULT 'L1'
        ''')
        print("[OK] 添加 data_source 字段")
        
        cursor.execute('''
        ALTER TABLE factor_definitions 
        ADD COLUMN IF NOT EXISTS data_requirements TEXT
        ''')
        print("[OK] 添加 data_requirements 字段")
        
        conn.commit()
        
        # 2. 识别和更新现有因子的数据源
        print("\n[STEP 2] 更新现有因子的数据源...")
        
        # L1数据因子 (基础行情)
        l1_factors = [
            'last_price',      # 最新价
            'price_change',    # 价格变化
            'price_change_rate',  # 价格变化率
            'volume',          # 成交量
            'turnover',        # 成交额
            'vwap',           # 成交均价
            'volume_ratio',    # 量比
            'ma',             # 移动平均
            'ema',            # 指数移动平均
            'std',            # 标准差
            'volatility',     # 波动率
            'rsi',            # RSI
            'macd',           # MACD
            'bollinger_upper', # 布林上轨
            'bollinger_lower', # 布林下轨
            'momentum',       # 动量
            'mean_reversion'  # 均值回归
        ]
        
        cursor.execute('''
        UPDATE factor_definitions 
        SET data_source = 'L1',
            data_requirements = '{"fields": ["latest_price", "volume", "turnover"]}'
        WHERE factor_code = ANY(%s)
        ''', (l1_factors,))
        print(f"[OK] 更新 {len(l1_factors)} 个L1数据因子")
        
        # L2数据因子 (逐笔成交)
        l2_factors = [
            'price_impact'    # 价格冲击
        ]
        
        cursor.execute('''
        UPDATE factor_definitions 
        SET data_source = 'L2',
            data_requirements = '{"fields": ["price", "volume", "trade_type"]}'
        WHERE factor_code = ANY(%s)
        ''', (l2_factors,))
        print(f"[OK] 更新 {len(l2_factors)} 个L2数据因子")
        
        # L10数据因子 (五档/十档委托)
        l10_factors = [
            'bid_price',          # 买一价
            'ask_price',          # 卖一价
            'mid_price',          # 中间价
            'bid_volume',         # 买盘量
            'ask_volume',         # 卖盘量
            'total_bid_volume',   # 总买盘量
            'total_ask_volume',   # 总卖盘量
            'bid_ask_spread',     # 买卖价差
            'bid_ask_spread_rate', # 买卖价差率
            'order_imbalance'     # 委托失衡
        ]
        
        cursor.execute('''
        UPDATE factor_definitions 
        SET data_source = 'L10',
            data_requirements = '{"fields": ["bid_price_1_10", "ask_price_1_10", "bid_volume_1_10", "ask_volume_1_10"]}'
        WHERE factor_code = ANY(%s)
        ''', (l10_factors,))
        print(f"[OK] 更新 {len(l10_factors)} 个L10数据因子")
        
        # L1+L10组合因子
        l1_l10_factors = [
            'weighted_mid_price',  # 加权中间价
            'liquidity_score'      # 流动性评分
        ]
        
        cursor.execute('''
        UPDATE factor_definitions 
        SET data_source = 'L1+L10',
            data_requirements = '{"L1": ["latest_price", "volume"], "L10": ["bid_price_1", "ask_price_1", "bid_volume_1", "ask_volume_1"]}'
        WHERE factor_code = ANY(%s)
        ''', (l1_l10_factors,))
        print(f"[OK] 更新 {len(l1_l10_factors)} 个L1+L10组合因子")
        
        conn.commit()
        
        # 3. 验证更新结果
        print("\n[STEP 3] 验证更新结果...")
        cursor.execute('''
        SELECT data_source, COUNT(*) as count
        FROM factor_definitions
        GROUP BY data_source
        ORDER BY data_source
        ''')
        
        results = cursor.fetchall()
        print("\n数据源分布:")
        for source, count in results:
            print(f"  - {source}: {count} 个因子")
        
        # 4. 显示每个数据源的因子列表
        print("\n[STEP 4] 各数据源因子列表:")
        for source, _ in results:
            cursor.execute('''
            SELECT factor_code, factor_name_cn
            FROM factor_definitions
            WHERE data_source = %s
            ORDER BY factor_code
            ''', (source,))
            
            factors = cursor.fetchall()
            print(f"\n{source} 数据源因子 ({len(factors)}个):")
            for code, name in factors:
                print(f"  - {name} ({code})")
        
        cursor.close()
        conn.close()
        
        print("\n" + "="*60)
        print("[SUCCESS] 数据源分类更新完成!")
        print("="*60)
        
    except Exception as e:
        print(f"[ERROR] 错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == '__main__':
    update_factor_tables()

