# 阶段0：基础设施搭建

## 阶段目标
搭建完整的开发基础设施，包括数据库、通用组件、配置管理。

## 实施时间
预计：1天

## 前置条件
- [x] PostgreSQL 15+ 已安装
- [x] Redis 7+ 已安装
- [x] Python 3.9+ 已安装
- [x] Git 已安装

## 功能清单

### 数据库
- [ ] 创建数据库 trading_db
- [ ] 创建所有表结构（7个表）
- [ ] 创建索引
- [ ] 验证表是否可用

### 通用组件
- [ ] 数据库管理器（DatabaseManager）
- [ ] 配置加载器（ConfigLoader）
- [ ] 日志系统（Logger）

### 环境配置
- [ ] Python虚拟环境
- [ ] requirements.txt 依赖
- [ ] 配置文件

## 快速开始

### 1. 创建PostgreSQL数据库

```bash
# 以postgres用户连接
psql -U postgres

# 执行以下SQL
CREATE DATABASE trading_db ENCODING 'UTF8';
\c trading_db

# 创建所有表（见下面的完整SQL）
```

### 2. 创建Python环境

```bash
# 创建虚拟环境
python -m venv venv

# 激活虚拟环境
source venv/bin/activate  # Linux/Mac
venv\Scripts\activate      # Windows

# 安装依赖
pip install -r requirements.txt
```

### 3. 配置数据库

```bash
# 复制配置模板
cp configs/database.yaml.example configs/database.yaml

# 编辑配置文件
vim configs/database.yaml
```

### 4. 验证安装

```bash
# 测试连接
python tests/test_infrastructure.py
```

## 数据库完整SQL

```sql
-- 1. market_data 表（5层结构）
CREATE TABLE market_data (
    level1_date DATE NOT NULL,
    level2_symbol VARCHAR(20) NOT NULL,
    level3_type VARCHAR(10) NOT NULL,
    level4_seq INT NOT NULL,
    
    config_max_symbols INT,
    config_subscription_levels TEXT,
    config_hot_threshold DECIMAL(10,2),
    
    symbol_name VARCHAR(100),
    hot_value DECIMAL(10,2),
    
    push_time TIMESTAMP,
    latest_price DECIMAL(10,3),
    change_rate DECIMAL(10,2),
    turnover DECIMAL(20,2),
    volume BIGINT,
    
    trade_time TIMESTAMP,
    trade_id VARCHAR(50),
    trade_price DECIMAL(10,3),
    trade_quantity INT,
    
    prev_close DECIMAL(10,3),
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (level1_date, level2_symbol, level3_type, level4_seq)
);

-- 2. order_book_detail 表（第5层）
CREATE TABLE order_book_detail (
    level1_date DATE NOT NULL,
    level2_symbol VARCHAR(20) NOT NULL,
    level3_type VARCHAR(10) NOT NULL,
    level4_seq INT NOT NULL,
    level5_position INT NOT NULL,
    
    side VARCHAR(10) NOT NULL CHECK (side IN ('BID', 'ASK')),
    price DECIMAL(10,3),
    quantity INT,
    
    PRIMARY KEY (level1_date, level2_symbol, level3_type, level4_seq, level5_position, side),
    FOREIGN KEY (level1_date, level2_symbol, level3_type, level4_seq) 
        REFERENCES market_data ON DELETE CASCADE
);

-- 3. factor_values 表
CREATE TABLE factor_values (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(20) NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    factor_name VARCHAR(50) NOT NULL,
    factor_value DECIMAL(15,6),
    factor_category VARCHAR(20),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(symbol, timestamp, factor_name)
);

-- 4. backtest_results 表
CREATE TABLE backtest_results (
    id SERIAL PRIMARY KEY,
    backtest_name VARCHAR(100) NOT NULL,
    symbol VARCHAR(20),
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    strategy_config TEXT,
    total_return DECIMAL(10,2),
    annual_return DECIMAL(10,2),
    sharpe_ratio DECIMAL(10,2),
    max_drawdown DECIMAL(10,2),
    win_rate DECIMAL(10,2),
    total_trades INT,
    trades_detail TEXT,
    equity_curve TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 5. trading_orders 表
CREATE TABLE trading_orders (
    id SERIAL PRIMARY KEY,
    order_id VARCHAR(50) UNIQUE NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    side VARCHAR(10) NOT NULL,
    order_type VARCHAR(20) NOT NULL,
    price DECIMAL(10,3),
    quantity INT NOT NULL,
    status VARCHAR(20) NOT NULL,
    filled_price DECIMAL(10,3),
    filled_quantity INT,
    signal_source VARCHAR(50),
    signal_strength DECIMAL(5,2),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    filled_at TIMESTAMP
);

-- 6. positions 表
CREATE TABLE positions (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(20) UNIQUE NOT NULL,
    quantity INT NOT NULL,
    avg_cost DECIMAL(10,3) NOT NULL,
    current_price DECIMAL(10,3),
    unrealized_pnl DECIMAL(15,2),
    realized_pnl DECIMAL(15,2),
    first_buy_time TIMESTAMP,
    last_update_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 7. system_config 表
CREATE TABLE system_config (
    id SERIAL PRIMARY KEY,
    module_name VARCHAR(50) NOT NULL,
    config_key VARCHAR(100) NOT NULL,
    config_value TEXT,
    config_type VARCHAR(20),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(module_name, config_key)
);

-- 创建索引
CREATE INDEX idx_date_symbol ON market_data(level1_date, level2_symbol);
CREATE INDEX idx_type ON market_data(level3_type);
CREATE INDEX idx_push_time ON market_data(push_time);
CREATE INDEX idx_trade_time ON market_data(trade_time);
CREATE INDEX idx_factor_symbol_time ON factor_values(symbol, timestamp);
CREATE INDEX idx_factor_name ON factor_values(factor_name);
CREATE INDEX idx_backtest_date ON backtest_results(created_at);
CREATE INDEX idx_order_status ON trading_orders(status);
CREATE INDEX idx_order_time ON trading_orders(created_at);
```

## Python通用组件

### src/common/database.py

```python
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
        self.config = self._load_config(config_path)
        self.pg_pool: Optional[pool.ThreadedConnectionPool] = None
        self.redis_client: Optional[redis.Redis] = None
        self.logger = logging.getLogger(__name__)
        
    def _load_config(self, config_path: str) -> Dict[str, Any]:
        """加载配置文件"""
        with open(config_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    
    def initialize(self) -> bool:
        """初始化数据库连接"""
        try:
            # PostgreSQL连接池
            pg_config = self.config['database']['postgresql']
            self.pg_pool = psycopg2.pool.ThreadedConnectionPool(
                minconn=5,
                maxconn=pg_config.get('pool_size', 20),
                host=pg_config['host'],
                port=pg_config['port'],
                database=pg_config['database'],
                user=pg_config['user'],
                password=pg_config['password']
            )
            
            # Redis连接
            redis_config = self.config['database']['redis']
            self.redis_client = redis.Redis(
                host=redis_config['host'],
                port=redis_config['port'],
                db=redis_config.get('db', 0),
                decode_responses=redis_config.get('decode_responses', True)
            )
            
            # 测试连接
            self.redis_client.ping()
            
            self.logger.info("数据库连接初始化成功")
            return True
            
        except Exception as e:
            self.logger.error(f"数据库连接初始化失败: {e}")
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
        self.logger.info("数据库连接已关闭")
```

## 依赖包 (requirements.txt)

```txt
# 数据库
psycopg2-binary>=2.9.0
redis>=4.5.0

# Web框架
flask>=2.3.0
flask-cors>=4.0.0

# 数据处理
pandas>=1.5.0
numpy>=1.23.0

# 配置管理
pyyaml>=6.0
python-dotenv>=0.21.0

# 日期时间
python-dateutil>=2.8.0

# API和网络
requests>=2.28.0
websocket-client>=1.5.0

# 任务调度
schedule>=1.1.0

# 数据分析
scikit-learn>=1.1.0
scipy>=1.9.0

# 其他
tushare>=1.2.89
```

## 配置文件模板 (configs/database.yaml)

```yaml
database:
  postgresql:
    host: localhost
    port: 5432
    database: trading_db
    user: postgres
    password: postgres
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
  file: 'logs/system.log'
  max_bytes: 10485760
  backup_count: 5
```

## 验收清单

完成以下检查：

- [ ] PostgreSQL数据库 `trading_db` 已创建
- [ ] 7个表都已成功创建
- [ ] 所有索引都已创建
- [ ] Python虚拟环境已创建
- [ ] 依赖包已安装
- [ ] 配置文件已配置
- [ ] 数据库连接测试通过

---
*文档版本：1.0*  
*更新日期：2025-10-16*
