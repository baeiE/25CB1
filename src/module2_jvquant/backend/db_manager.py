# coding: utf-8
"""
数据库管理器
复用Module 1的数据库连接
"""
import os
import sys
import psycopg2
from psycopg2.extras import RealDictCursor
import yaml
import logging
from datetime import datetime, date

# 设置日志
logger = logging.getLogger(__name__)

class DatabaseManager:
    """数据库管理器"""
    
    def __init__(self, config_path='../../configs/database.yaml'):
        """初始化数据库管理器"""
        self.config = self._load_config(config_path)
        self.conn = None
        logger.info("Database manager initialized")
    
    def _load_config(self, config_path):
        """加载数据库配置"""
        # 尝试多个可能的配置文件路径
        possible_paths = [
            config_path,
            'configs/database.yaml',
            '../../configs/database.yaml',
            '../../../configs/database.yaml'
        ]
        
        for path in possible_paths:
            try:
                if os.path.exists(path):
                    with open(path, 'r', encoding='utf-8') as f:
                        config = yaml.safe_load(f)
                        logger.info(f"✓ Loaded database config from: {path}")
                        # 支持两种配置格式
                        if 'database' in config:
                            if 'postgresql' in config['database']:
                                return config['database']['postgresql']
                            else:
                                return config['database']
                        return config
            except Exception as e:
                continue
        
        # 如果都失败，返回默认配置
        logger.warning("Using default database config")
        return {
            'host': 'localhost',
            'port': 5432,
            'database': 'financial_data',
            'user': 'postgres',
            'password': 'postgres'
        }
    
    def get_connection(self):
        """获取数据库连接"""
        try:
            if self.conn is None or self.conn.closed:
                self.conn = psycopg2.connect(
                    host=self.config['host'],
                    port=self.config['port'],
                    database=self.config['database'],
                    user=self.config['user'],
                    password=self.config['password']
                )
            return self.conn
        except Exception as e:
            logger.error(f"Failed to connect to database: {e}")
            return None
    
    def close(self):
        """关闭数据库连接"""
        if self.conn and not self.conn.closed:
            self.conn.close()
            logger.info("Database connection closed")
    
    def get_subscriptions(self, trade_date=None, auto_add_if_empty=False, config=None):
        """
        从Module 1数据库读取订阅列表
        
        Args:
            trade_date: 交易日期，默认今天
            auto_add_if_empty: 如果为空是否自动添加标的
            config: 配置字典（自动添加时需要）
        
        Returns:
            tuple: (subscriptions_list, auto_added_flag)
            - subscriptions_list: [{'symbol': '128130.SZ', 'name': '景兴转债', 'levels': ['L1', 'L2', 'L10']}, ...]
            - auto_added_flag: bool, 是否进行了自动添加
        """
        if trade_date is None:
            trade_date = date.today()
        
        conn = self.get_connection()
        if not conn:
            return [], False
        
        auto_added = False
        
        try:
            cursor = conn.cursor(cursor_factory=RealDictCursor)
            
            # 读取标的列表（INFO类型）
            cursor.execute("""
                SELECT DISTINCT ON (level2_symbol)
                    level2_symbol as symbol, symbol_name as name, hot_value
                FROM market_data
                WHERE level1_date = %s AND level3_type = 'INFO'
                ORDER BY level2_symbol, hot_value DESC
            """, (trade_date,))
            
            symbols = cursor.fetchall()
            
            # 如果为空且需要自动添加
            if not symbols and auto_add_if_empty and config:
                logger.info("今日无订阅标的，尝试自动添加...")
                
                try:
                    from .auto_add_symbols import AutoAddSymbols
                    auto_add = AutoAddSymbols(config)
                    result = auto_add.check_and_add_symbols(trade_date)
                    
                    if result['success'] and result['action'] == 'auto_added':
                        auto_added = True
                        logger.info(f"✓ 自动添加了 {result['count']} 个标的")
                        
                        # 重新查询
                        cursor.execute("""
                            SELECT DISTINCT ON (level2_symbol)
                                level2_symbol as symbol, symbol_name as name, hot_value
                            FROM market_data
                            WHERE level1_date = %s AND level3_type = 'INFO'
                            ORDER BY level2_symbol, hot_value DESC
                        """, (trade_date,))
                        
                        symbols = cursor.fetchall()
                except Exception as e:
                    logger.error(f"自动添加标的失败: {e}")
            
            # 为每个标的获取订阅级别（或使用默认级别）
            result = []
            for symbol_row in symbols:
                symbol = symbol_row['symbol']
                name = symbol_row['name']
                
                # 读取该标的的订阅级别
                cursor.execute("""
                    SELECT DISTINCT level3_type as level_type
                    FROM market_data
                    WHERE level1_date = %s 
                    AND level2_symbol = %s 
                    AND level3_type IN ('L1', 'L2', 'L10')
                """, (trade_date, symbol))
                
                levels = [row['level_type'] for row in cursor.fetchall()]
                
                # 如果没有订阅级别，使用默认值
                if not levels:
                    if config:
                        levels = config.get('jvquant', {}).get('subscription', {}).get('subscription_levels', ['L1', 'L2', 'L10'])
                    else:
                        levels = ['L1', 'L2', 'L10']
                
                result.append({
                    'symbol': symbol,
                    'name': name,
                    'levels': levels
                })
            
            logger.info(f"✓ Got {len(result)} subscriptions from database" + (" (auto-added)" if auto_added else ""))
            return result, auto_added
            
        except Exception as e:
            logger.error(f"Failed to get subscriptions: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return [], False

if __name__ == '__main__':
    # 测试数据库连接
    import sys
    import io
    # 设置标准输出为UTF-8编码
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    db = DatabaseManager()
    conn = db.get_connection()
    
    if conn:
        print("[OK] Database connection successful!")
        
        # 测试读取订阅列表
        subs = db.get_subscriptions()
        print(f"\n[OK] Found {len(subs)} subscriptions:")
        for sub in subs[:5]:  # 只显示前5个
            print(f"  - {sub['symbol']} ({sub['name']}): {sub['levels']}")
        
        db.close()
    else:
        print("[FAIL] Database connection failed!")

