#!/usr/bin/env python
# coding: utf-8
"""
初始化因子管理数据库表
"""
import sqlite3
import sys
from pathlib import Path

# 添加项目路径
project_root = Path(__file__).parent.parent.parent.parent
sys.path.insert(0, str(project_root))

def init_factor_tables():
    """初始化因子管理表"""
    db_path = project_root / 'financial_data.db'
    
    print(f"数据库路径: {db_path}")
    
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    
    try:
        # 因子定义表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS factor_definitions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            factor_code VARCHAR(50) UNIQUE NOT NULL,
            factor_name_cn VARCHAR(100) NOT NULL,
            factor_category VARCHAR(50) NOT NULL,
            description TEXT,
            formula TEXT,
            parameters TEXT,
            is_active INTEGER DEFAULT 1,
            file_path VARCHAR(255),
            storage_type VARCHAR(20) DEFAULT 'database',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        print("[OK] 创建 factor_definitions 表")
        
        # 因子分组表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS factor_groups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_code VARCHAR(50) UNIQUE NOT NULL,
            group_name_cn VARCHAR(100) NOT NULL,
            parent_id INTEGER,
            sort_order INTEGER DEFAULT 0,
            icon VARCHAR(50),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        print("[OK] 创建 factor_groups 表")
        
        # 因子与分组关联表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS factor_group_mapping (
            factor_id INTEGER NOT NULL,
            group_id INTEGER NOT NULL,
            PRIMARY KEY (factor_id, group_id),
            FOREIGN KEY (factor_id) REFERENCES factor_definitions(id) ON DELETE CASCADE,
            FOREIGN KEY (group_id) REFERENCES factor_groups(id) ON DELETE CASCADE
        )
        ''')
        print("[OK] 创建 factor_group_mapping 表")
        
        # 创建索引
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_factor_category ON factor_definitions(factor_category)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_factor_active ON factor_definitions(is_active)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_factor_code ON factor_definitions(factor_code)')
        print("[OK] 创建索引")
        
        # 插入默认分组
        groups = [
            ('price', '价格类因子', 1, 'price'),
            ('volume', '量能类因子', 2, 'volume'),
            ('technical', '技术指标因子', 3, 'technical'),
            ('orderflow', '订单流因子', 4, 'orderflow'),
            ('composite', '复合类因子', 5, 'composite')
        ]
        
        for group in groups:
            cursor.execute('''
            INSERT OR IGNORE INTO factor_groups (group_code, group_name_cn, sort_order, icon) 
            VALUES (?, ?, ?, ?)
            ''', group)
        print(f"[OK] 插入 {len(groups)} 个默认分组")
        
        # 插入示例因子定义
        factors = [
            # 价格类
            ('last_price', '最新价', 'price', '最新成交价格', '{}'),
            ('bid_price', '买一价', 'price', '买盘一档价格', '{}'),
            ('ask_price', '卖一价', 'price', '卖盘一档价格', '{}'),
            ('mid_price', '中间价', 'price', '(买一价+卖一价)/2', '{}'),
            ('weighted_mid_price', '加权中间价', 'price', '买卖盘量加权中间价', '{}'),
            ('price_change', '价格变化', 'price', '价格变化量', '{"period": 1}'),
            ('price_change_rate', '价格变化率', 'price', '价格变化率(%)', '{"period": 1}'),
            
            # 量能类
            ('volume', '成交量', 'volume', '成交量', '{}'),
            ('turnover', '成交额', 'volume', '成交金额', '{}'),
            ('bid_volume', '买盘量', 'volume', '买一档挂单量', '{}'),
            ('ask_volume', '卖盘量', 'volume', '卖一档挂单量', '{}'),
            ('total_bid_volume', '总买盘量', 'volume', '五档总买盘量', '{}'),
            ('total_ask_volume', '总卖盘量', 'volume', '五档总卖盘量', '{}'),
            ('volume_ratio', '量比', 'volume', '成交量比率', '{"period": 5}'),
            ('vwap', '成交均价', 'volume', '成交额加权平均价', '{"period": 5}'),
            
            # 技术指标类
            ('ma', '移动平均线', 'technical', '简单移动平均', '{"period": 5}'),
            ('ema', '指数移动平均', 'technical', '指数移动平均', '{"period": 5}'),
            ('std', '标准差', 'technical', '价格标准差', '{"period": 20}'),
            ('volatility', '波动率', 'technical', '价格波动率', '{"period": 20}'),
            ('rsi', '相对强弱指标', 'technical', 'RSI技术指标', '{"period": 14}'),
            ('macd', 'MACD', 'technical', '指数平滑异同移动平均线', '{"fast": 12, "slow": 26, "signal": 9}'),
            ('bollinger_upper', '布林上轨', 'technical', '布林带上轨', '{"period": 20, "std_multiplier": 2}'),
            ('bollinger_lower', '布林下轨', 'technical', '布林带下轨', '{"period": 20, "std_multiplier": 2}'),
            
            # 订单流类
            ('bid_ask_spread', '买卖价差', 'orderflow', '卖一价-买一价', '{}'),
            ('bid_ask_spread_rate', '买卖价差率', 'orderflow', '价差/中间价', '{}'),
            ('order_imbalance', '委托失衡', 'orderflow', '(买量-卖量)/(买量+卖量)', '{}'),
            ('price_impact', '价格冲击', 'orderflow', '成交对价格的影响', '{"period": 1}'),
            
            # 复合类
            ('momentum', '动量因子', 'composite', '价格动量指标', '{"period": 5}'),
            ('mean_reversion', '均值回归', 'composite', '价格偏离均值程度', '{"period": 20}'),
            ('liquidity_score', '流动性评分', 'composite', '综合流动性指标', '{"period": 5}')
        ]
        
        for factor in factors:
            cursor.execute('''
            INSERT OR IGNORE INTO factor_definitions 
            (factor_code, factor_name_cn, factor_category, description, parameters, is_active, storage_type) 
            VALUES (?, ?, ?, ?, ?, 1, 'database')
            ''', factor)
        
        print(f"[OK] 插入 {len(factors)} 个示例因子")
        
        conn.commit()
        print("\n[SUCCESS] 因子管理表初始化完成!")
        
        # 验证
        cursor.execute('SELECT COUNT(*) FROM factor_definitions')
        count = cursor.fetchone()[0]
        print(f"[INFO] 当前共有 {count} 个因子定义")
        
        cursor.execute('SELECT COUNT(*) FROM factor_groups')
        count = cursor.fetchone()[0]
        print(f"[INFO] 当前共有 {count} 个因子分组")
        
    except Exception as e:
        print(f"[ERROR] 错误: {e}")
        conn.rollback()
        raise
    finally:
        conn.close()

if __name__ == '__main__':
    init_factor_tables()

