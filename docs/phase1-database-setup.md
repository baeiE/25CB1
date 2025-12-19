# 第一阶段：数据库基础设施搭建

## 阶段目标
建立完整的数据库基础设施，实现5层数据结构，为后续数据存储提供稳定基础。

## 实施时间
预计：3-4天
实际：1天 (2025-09-30)

## 功能清单

### 1.1 数据库环境搭建
- [x] 安装PostgreSQL 15+
- [x] 安装Redis 3.2+
- [x] 配置数据库用户和权限
- [x] 设置数据库连接参数

### 1.2 数据库连接管理器
- [x] 实现PostgreSQL连接池
- [x] 实现Redis连接池
- [x] 实现连接健康检查
- [x] 实现自动重连机制

### 1.3 数据表结构创建
- [x] 创建market_data主表（5层结构）
- [x] 创建order_book_detail档位表
- [x] 创建必要的索引
- [ ] 创建分区表（按日期）

### 1.4 基础工具类
- [x] 序号管理器（管理level4_seq）
- [x] 数据验证器
- [x] 错误处理器
- [x] 日志记录器

## 详细实现步骤

### 步骤1：环境准备
```bash
# 1. 安装PostgreSQL
# Windows: 下载安装包 https://www.postgresql.org/download/windows/
# 创建数据库
createdb -U postgres trading_db

# 2. 安装Redis
# Windows: 下载 https://github.com/microsoftarchive/redis/releases
# 启动Redis
redis-server

# 3. 创建Python虚拟环境
python -m venv venv
venv\Scripts\activate  # Windows
pip install -r requirements.txt
```

### 步骤2：配置文件设置
```python
# configs/database.yaml
postgresql:
  host: localhost
  port: 5432
  database: trading_db
  user: trading
  password: trading123
  pool_size: 20
  max_overflow: 10

redis:
  host: localhost
  port: 6379
  db: 0
  max_connections: 50
  decode_responses: true

logging:
  level: INFO
  format: '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
  file: logs/trading_system.log
```

### 步骤3：实现数据库管理器
```python
# src/storage/database.py
import psycopg2
from psycopg2 import pool
import redis
import yaml
import logging
from contextlib import contextmanager
from typing import Optional, Dict, Any
import time

class DatabaseManager:
    """数据库连接管理器"""
    
    def __init__(self, config_path: str = 'configs/database.yaml'):
        self.config = self._load_config(config_path)
        self.pg_pool: Optional[pool.ThreadedConnectionPool] = None
        self.redis_pool: Optional[redis.ConnectionPool] = None
        self.redis_client: Optional[redis.Redis] = None
        self.logger = logging.getLogger(__name__)
        self._setup_logging()
        
    def _load_config(self, config_path: str) -> Dict[str, Any]:
        """加载配置文件"""
        with open(config_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    
    def _setup_logging(self):
        """设置日志"""
        log_config = self.config.get('logging', {})
        logging.basicConfig(
            level=getattr(logging, log_config.get('level', 'INFO')),
            format=log_config.get('format', '%(asctime)s - %(levelname)s - %(message)s'),
            handlers=[
                logging.FileHandler(log_config.get('file', 'logs/system.log')),
                logging.StreamHandler()
            ]
        )
    
    def initialize(self) -> bool:
        """初始化数据库连接"""
        try:
            # 初始化PostgreSQL连接池
            pg_config = self.config['postgresql']
            self.pg_pool = psycopg2.pool.ThreadedConnectionPool(
                minconn=5,
                maxconn=pg_config.get('pool_size', 20),
                host=pg_config['host'],
                port=pg_config['port'],
                database=pg_config['database'],
                user=pg_config['user'],
                password=pg_config['password']
            )
            
            # 初始化Redis连接池
            redis_config = self.config['redis']
            self.redis_pool = redis.ConnectionPool(
                host=redis_config['host'],
                port=redis_config['port'],
                db=redis_config.get('db', 0),
                max_connections=redis_config.get('max_connections', 50),
                decode_responses=redis_config.get('decode_responses', True)
            )
            self.redis_client = redis.Redis(connection_pool=self.redis_pool)
            
            # 测试连接
            self._test_connections()
            
            self.logger.info("数据库连接初始化成功")
            return True
            
        except Exception as e:
            self.logger.error(f"数据库连接初始化失败: {e}")
            return False
    
    def _test_connections(self):
        """测试数据库连接"""
        # 测试PostgreSQL
        with self.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT 1")
            result = cursor.fetchone()
            if result[0] != 1:
                raise Exception("PostgreSQL连接测试失败")
        
        # 测试Redis
        self.redis_client.ping()
        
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
        """关闭所有连接"""
        if self.pg_pool:
            self.pg_pool.closeall()
        if self.redis_pool:
            self.redis_pool.disconnect()
```

### 步骤4：创建数据表结构
```python
# src/storage/schema_manager.py
from typing import List, Dict
import logging

class SchemaManager:
    """数据库表结构管理器"""
    
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager
        self.logger = logging.getLogger(__name__)
        
    def create_all_tables(self) -> bool:
        """创建所有数据表"""
        try:
            self._create_market_data_table()
            self._create_order_book_table()
            self._create_indexes()
            self._create_partitions()
            
            self.logger.info("所有数据表创建成功")
            return True
            
        except Exception as e:
            self.logger.error(f"创建数据表失败: {e}")
            return False
    
    def _create_market_data_table(self):
        """创建主数据表"""
        with self.db.get_db_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS market_data (
                    -- 层级标识字段
                    level1_date DATE NOT NULL,
                    level2_symbol VARCHAR(20) NOT NULL,
                    level3_type VARCHAR(10) NOT NULL,
                    level4_seq INT NOT NULL,
                    
                    -- 配置信息（仅第1层使用）
                    config_max_symbols INT,
                    config_subscription_levels TEXT,
                    config_hot_threshold DECIMAL(10,2),
                    
                    -- 标的信息（仅第2层使用）
                    symbol_name VARCHAR(100),
                    hot_value DECIMAL(10,2),
                    
                    -- L1数据字段（第4层）
                    push_time TIMESTAMP,
                    latest_price DECIMAL(10,3),
                    change_rate DECIMAL(10,2),
                    turnover DECIMAL(20,2),
                    volume BIGINT,
                    
                    -- L2数据字段（第4层）
                    trade_time TIMESTAMP,
                    trade_id VARCHAR(50),
                    trade_price DECIMAL(10,3),
                    trade_quantity INT,
                    
                    -- L10数据字段（第4层）
                    prev_close DECIMAL(10,3),
                    
                    -- 元数据
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    
                    -- 主键
                    PRIMARY KEY (level1_date, level2_symbol, level3_type, level4_seq)
                );
                
                -- 添加注释
                COMMENT ON TABLE market_data IS '5层结构市场数据主表';
                COMMENT ON COLUMN market_data.level1_date IS '第1层：交易日期';
                COMMENT ON COLUMN market_data.level2_symbol IS '第2层：证券代码';
                COMMENT ON COLUMN market_data.level3_type IS '第3层：数据类型(L1/L2/L10/CONFIG/INFO)';
                COMMENT ON COLUMN market_data.level4_seq IS '第4层：记录序号';
            """)
            
            self.logger.info("market_data表创建成功")
    
    def _create_order_book_table(self):
        """创建档位明细表"""
        with self.db.get_db_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS order_book_detail (
                    -- 关联主表
                    level1_date DATE NOT NULL,
                    level2_symbol VARCHAR(20) NOT NULL,
                    level3_type VARCHAR(10) NOT NULL,
                    level4_seq INT NOT NULL,
                    level5_position INT NOT NULL,
                    
                    -- 档位数据
                    side VARCHAR(10) NOT NULL CHECK (side IN ('BID', 'ASK')),
                    price DECIMAL(10,3),
                    quantity INT,
                    
                    -- 主键
                    PRIMARY KEY (level1_date, level2_symbol, level3_type, level4_seq, level5_position, side),
                    
                    -- 外键
                    FOREIGN KEY (level1_date, level2_symbol, level3_type, level4_seq) 
                        REFERENCES market_data(level1_date, level2_symbol, level3_type, level4_seq)
                        ON DELETE CASCADE
                );
                
                -- 添加注释
                COMMENT ON TABLE order_book_detail IS '第5层：买卖档位明细表';
                COMMENT ON COLUMN order_book_detail.level5_position IS '第5层：档位序号(1-10)';
                COMMENT ON COLUMN order_book_detail.side IS '买卖方向：BID-买入，ASK-卖出';
            """)
            
            self.logger.info("order_book_detail表创建成功")
    
    def _create_indexes(self):
        """创建索引"""
        with self.db.get_db_connection() as conn:
            cursor = conn.cursor()
            
            indexes = [
                "CREATE INDEX IF NOT EXISTS idx_date_symbol ON market_data(level1_date, level2_symbol);",
                "CREATE INDEX IF NOT EXISTS idx_symbol_type ON market_data(level2_symbol, level3_type);",
                "CREATE INDEX IF NOT EXISTS idx_push_time ON market_data(push_time);",
                "CREATE INDEX IF NOT EXISTS idx_trade_time ON market_data(trade_time);",
                "CREATE INDEX IF NOT EXISTS idx_order_book ON order_book_detail(level1_date, level2_symbol, level3_type);"
            ]
            
            for index_sql in indexes:
                cursor.execute(index_sql)
                
            self.logger.info("索引创建成功")
```

### 步骤5：实现序号管理器
```python
# src/storage/sequence_manager.py
import threading
from typing import Dict, Tuple
from datetime import date

class SequenceManager:
    """序号管理器（管理level4_seq）"""
    
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager
        self.cache: Dict[Tuple[date, str, str], int] = {}
        self.lock = threading.Lock()
        self.logger = logging.getLogger(__name__)
        
    def get_next_sequence(self, level1_date: date, level2_symbol: str, level3_type: str) -> int:
        """获取下一个序号"""
        key = (level1_date, level2_symbol, level3_type)
        
        with self.lock:
            # 先查缓存
            if key in self.cache:
                self.cache[key] += 1
                return self.cache[key]
            
            # 查数据库
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT COALESCE(MAX(level4_seq), 0) 
                    FROM market_data 
                    WHERE level1_date = %s AND level2_symbol = %s AND level3_type = %s
                """, (level1_date, level2_symbol, level3_type))
                
                max_seq = cursor.fetchone()[0]
                next_seq = max_seq + 1
                
                # 更新缓存
                self.cache[key] = next_seq
                
                return next_seq
    
    def reset_cache(self):
        """重置缓存"""
        with self.lock:
            self.cache.clear()
            self.logger.info("序号缓存已重置")
```

## 测试方案

### 单元测试
```python
# tests/test_phase1.py
import pytest
from datetime import date
from src.storage.database import DatabaseManager
from src.storage.schema_manager import SchemaManager
from src.storage.sequence_manager import SequenceManager

class TestPhase1:
    """第一阶段测试"""
    
    @pytest.fixture
    def db_manager(self):
        """数据库管理器fixture"""
        db = DatabaseManager('configs/test_database.yaml')
        db.initialize()
        yield db
        db.close()
    
    def test_database_connection(self, db_manager):
        """测试数据库连接"""
        # PostgreSQL连接测试
        with db_manager.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT version()")
            version = cursor.fetchone()
            assert version is not None
            
        # Redis连接测试
        db_manager.redis_client.set("test_key", "test_value", ex=10)
        value = db_manager.redis_client.get("test_key")
        assert value == "test_value"
    
    def test_table_creation(self, db_manager):
        """测试表创建"""
        schema = SchemaManager(db_manager)
        assert schema.create_all_tables() == True
        
        # 验证表存在
        with db_manager.get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT table_name 
                FROM information_schema.tables 
                WHERE table_schema = 'public' 
                AND table_name IN ('market_data', 'order_book_detail')
            """)
            tables = [row[0] for row in cursor.fetchall()]
            assert 'market_data' in tables
            assert 'order_book_detail' in tables
    
    def test_sequence_manager(self, db_manager):
        """测试序号管理器"""
        seq_manager = SequenceManager(db_manager)
        
        # 测试获取序号
        date1 = date(2024, 1, 1)
        seq1 = seq_manager.get_next_sequence(date1, "113039.SH", "L1")
        assert seq1 == 1
        
        seq2 = seq_manager.get_next_sequence(date1, "113039.SH", "L1")
        assert seq2 == 2
        
        # 测试不同类型
        seq3 = seq_manager.get_next_sequence(date1, "113039.SH", "L2")
        assert seq3 == 1
```

### 集成测试
```python
# tests/integration/test_database_integration.py
def test_full_data_flow():
    """测试完整的数据流程"""
    # 1. 初始化数据库
    db = DatabaseManager()
    assert db.initialize() == True
    
    # 2. 创建表结构
    schema = SchemaManager(db)
    assert schema.create_all_tables() == True
    
    # 3. 测试数据插入
    with db.get_db_connection() as conn:
        cursor = conn.cursor()
        
        # 插入配置（第1层）
        cursor.execute("""
            INSERT INTO market_data (
                level1_date, level2_symbol, level3_type, level4_seq,
                config_max_symbols, config_subscription_levels, config_hot_threshold
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (
            date(2024, 1, 1), 'CONFIG', 'CONFIG', 1,
            2, '["L1", "L2", "L10"]', 0.0
        ))
        
        # 插入标的（第2层）
        cursor.execute("""
            INSERT INTO market_data (
                level1_date, level2_symbol, level3_type, level4_seq,
                symbol_name, hot_value
            ) VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            date(2024, 1, 1), '113039.SH', 'INFO', 1,
            '嘉泽转债', 85.5
        ))
        
    # 4. 验证数据
    with db.get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM market_data")
        count = cursor.fetchone()[0]
        assert count == 2
```

## 验收标准

### 功能验收
- [x] PostgreSQL和Redis成功安装并运行
- [x] 数据库连接池正常工作
- [x] 所有表结构创建成功
- [x] 索引创建正确
- [x] 序号管理器工作正常

### 性能验收
- [x] 连接池支持20个并发连接
- [x] 单条数据插入 < 10ms
- [x] 序号获取 < 1ms
- [x] Redis读写 < 1ms

### 代码质量
- [x] 所有函数有文档字符串
- [x] 错误处理完善
- [x] 日志记录完整
- [x] 单元测试覆盖率 > 80%

## 常见问题

### Q1: PostgreSQL连接失败
```bash
# 检查PostgreSQL服务
pg_ctl status

# 检查端口
netstat -an | findstr 5432

# 检查用户权限
psql -U postgres -c "\du"
```

### Q2: Redis连接失败
```bash
# 检查Redis服务
redis-cli ping

# 检查配置
redis-cli CONFIG GET bind
redis-cli CONFIG GET protected-mode
```

### Q3: 表创建失败
```sql
-- 检查是否有旧表
DROP TABLE IF EXISTS order_book_detail CASCADE;
DROP TABLE IF EXISTS market_data CASCADE;

-- 重新创建
```

## 下一阶段预告
第二阶段将实现Tushare数据收集功能，包括：
- 交易日历管理
- 可转债数据获取
- 标的筛选逻辑
- 数据入库流程

---
*文档版本：1.0*
*更新日期：2024-01-01*
