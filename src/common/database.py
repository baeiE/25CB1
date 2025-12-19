"""
数据库管理器
提供PostgreSQL和Redis连接管理
"""

import psycopg2
from psycopg2 import pool
import redis
import yaml
import logging
from contextlib import contextmanager
from typing import Optional, Dict, Any


class DatabaseManager:
    """数据库管理器"""
    
    def __init__(self, config_path: str = 'configs/database.yaml'):
        self.config_path = config_path
        self.config = self._load_config(config_path)
        self.pg_pool: Optional[pool.ThreadedConnectionPool] = None
        self.redis_client: Optional[redis.Redis] = None
        self.logger = logging.getLogger(__name__)
        
    def _load_config(self, config_path: str) -> Dict[str, Any]:
        """加载配置文件"""
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                return yaml.safe_load(f)
        except FileNotFoundError:
            self.logger.error(f"配置文件不存在: {config_path}")
            raise
    
    def initialize(self) -> bool:
        """初始化数据库连接"""
        try:
            # PostgreSQL连接池
            pg_config = self.config.get('database', {}).get('postgresql', {})
            self.pg_pool = psycopg2.pool.ThreadedConnectionPool(
                minconn=5,
                maxconn=pg_config.get('pool_size', 20),
                host=pg_config.get('host', 'localhost'),
                port=pg_config.get('port', 5432),
                database=pg_config.get('database', 'trading_db'),
                user=pg_config.get('user', 'postgres'),
                password=pg_config.get('password', 'postgres')
            )
            
            # Redis连接
            redis_config = self.config.get('database', {}).get('redis', {})
            self.redis_client = redis.Redis(
                host=redis_config.get('host', 'localhost'),
                port=redis_config.get('port', 6379),
                db=redis_config.get('db', 0),
                decode_responses=redis_config.get('decode_responses', True)
            )
            
            # 测试连接
            with self.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT 1")
                cursor.fetchone()
            
            self.redis_client.ping()
            
            self.logger.info("✅ 数据库连接初始化成功")
            return True
            
        except Exception as e:
            self.logger.error(f"❌ 数据库连接初始化失败: {e}")
            return False
    
    @contextmanager
    def get_db_connection(self):
        """获取数据库连接（上下文管理器）"""
        conn = None
        try:
            conn = self.pg_pool.getconn()
            yield conn
            conn.commit()
        except Exception as e:
            if conn:
                conn.rollback()
            self.logger.error(f"数据库操作失败: {e}")
            raise
        finally:
            if conn:
                self.pg_pool.putconn(conn)
    
    def close(self):
        """关闭连接"""
        if self.pg_pool:
            self.pg_pool.closeall()
        if self.redis_client:
            self.redis_client.close()
        self.logger.info("数据库连接已关闭")
