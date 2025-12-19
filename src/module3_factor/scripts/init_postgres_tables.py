#!/usr/bin/env python
# coding: utf-8
"""
在PostgreSQL中创建因子管理表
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

def init_postgres_factor_tables():
    """在PostgreSQL中初始化因子管理表"""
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
        
        # 因子定义表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS factor_definitions (
            id SERIAL PRIMARY KEY,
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

        # 迁移：增补缺失列（PostgreSQL 9.6+ 支持 IF NOT EXISTS）
        cursor.execute("ALTER TABLE factor_definitions ADD COLUMN IF NOT EXISTS data_source VARCHAR(50)")
        cursor.execute("ALTER TABLE factor_definitions ADD COLUMN IF NOT EXISTS data_requirements TEXT")
        print("[OK] 因子定义表列检查/迁移完成")
        
        # 因子分组表
        cursor.execute('''
        CREATE TABLE IF NOT EXISTS factor_groups (
            id SERIAL PRIMARY KEY,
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
            INSERT INTO factor_groups (group_code, group_name_cn, sort_order, icon) 
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (group_code) DO NOTHING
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
            INSERT INTO factor_definitions 
            (factor_code, factor_name_cn, factor_category, description, parameters, is_active, storage_type) 
            VALUES (%s, %s, %s, %s, %s, 1, 'database')
            ON CONFLICT (factor_code) DO NOTHING
            ''', factor)
        
        print(f"[OK] 插入 {len(factors)} 个示例因子")

        # 回填数据源映射（L1/L2/L10），若已有值则不覆盖
        ds_updates = {
            # 价格类（L1）
            'last_price': 'L1',
            'bid_price': 'L1',
            'ask_price': 'L1',
            'mid_price': 'L1',
            'weighted_mid_price': 'L1',
            'price_change': 'L1',
            'price_change_rate': 'L1',
            # 量能类（L1）
            'volume': 'L1',
            'turnover': 'L1',
            'bid_volume': 'L10',
            'ask_volume': 'L10',
            'total_bid_volume': 'L10',
            'total_ask_volume': 'L10',
            'volume_ratio': 'L1',
            'vwap': 'L1',
            # 技术（L1）
            'ma': 'L1',
            'ema': 'L1',
            'std': 'L1',
            'volatility': 'L1',
            'rsi': 'L1',
            'macd': 'L1',
            'bollinger_upper': 'L1',
            'bollinger_lower': 'L1',
            # 订单流（L10 优选）
            'bid_ask_spread': 'L10',
            'bid_ask_spread_rate': 'L10',
            'order_imbalance': 'L10',
            'price_impact': 'L2',
            # 复合
            'momentum': 'L1',
            'mean_reversion': 'L1',
            'liquidity_score': 'L1',
            # 新增派生因子（默认L1）
            'VPR_15s': 'L1',
            'VPR_1m': 'L1',
            'VPR_z': 'L1',
            'NVPR': 'L1',
            'VPR_delta3': 'L1',
            'RealizedVol': 'L1',
            'VWAP_Slippage': 'L1',
            'JumpFlag': 'L1'
        }

        for code, ds in ds_updates.items():
            cursor.execute(
                """
                UPDATE factor_definitions 
                SET data_source = COALESCE(data_source, %s) 
                WHERE factor_code = %s
                """,
                (ds, code)
            )
        print("[OK] 回填数据源映射完成")

        # 插入新增派生因子定义（若不存在）
        new_factors = [
            ('VPR_15s', 'VPR(15秒)', 'volume', '15秒窗口的量价比', '{}'),
            ('VPR_1m', 'VPR(1分钟)', 'volume', '1分钟窗口的量价比', '{}'),
            ('VPR_z', 'VPR标准化', 'volume', 'VPR滚动Z分数', '{"z_window":100}'),
            ('NVPR', '归一化VPR', 'volume', 'VPR/实现波动率', '{"vol_window":100}'),
            ('VPR_delta3', 'VPR斜率(3窗)', 'volume', '最近3个窗口VPR变化总和', '{}'),
            ('RealizedVol', '实现波动率', 'technical', '滚动收益率标准差', '{"period":30}'),
            ('VWAP_Slippage', 'VWAP贴水', 'composite', '(价格-VWAP)/价格', '{"vwap_window":20}'),
            ('JumpFlag', '跳变标记', 'technical', '1{|ret|>k·std(ret)}', '{"period":30,"k":3.0}')
        ]
        for f in new_factors:
            cursor.execute('''
            INSERT INTO factor_definitions 
            (factor_code, factor_name_cn, factor_category, description, parameters, is_active, storage_type) 
            VALUES (%s, %s, %s, %s, %s, 1, 'database')
            ON CONFLICT (factor_code) DO NOTHING
            ''', f)
        print("[OK] 新增派生因子定义插入完成")
        
        conn.commit()
        print("\n[SUCCESS] 因子管理表初始化完成!")
        
        # 验证
        cursor.execute('SELECT COUNT(*) FROM factor_definitions')
        count = cursor.fetchone()[0]
        print(f"[INFO] 当前共有 {count} 个因子定义")
        
        cursor.execute('SELECT COUNT(*) FROM factor_groups')
        count = cursor.fetchone()[0]
        print(f"[INFO] 当前共有 {count} 个因子分组")
        
        cursor.close()
        conn.close()
        
    except Exception as e:
        print(f"[ERROR] 错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == '__main__':
    init_postgres_factor_tables()

