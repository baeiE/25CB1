# 可转债量化交易系统 - 总体架构设计

## 文档版本
- 版本：2.0（重构版）
- 日期：2025-10-16
- 状态：架构设计

## 架构理念

### 核心原则
1. **数据库中心** - 数据库是唯一的数据交换中心
2. **模块独立** - 每个模块完全独立，可单独启动/停止
3. **零耦合** - 模块之间不直接调用，只通过数据库通信
4. **独立Web** - 每个模块有自己的Web管理界面

### 架构图

```
                    ┌──────────────────────────────────────┐
                    │    【核心：统一数据库】               │
                    │  PostgreSQL (主存储)                 │
                    │  Redis (缓存/队列)                   │
                    └──────────────────────────────────────┘
                              ▲  ▲  ▲  ▲  ▲  ▲
                              │  │  │  │  │  │
        ┌─────────────────────┴──┴──┴──┴──┴──┴─────────────────┐
        │          所有模块只通过数据库通信，互不依赖            │
        └───────────────────────────────────────────────────────┘

┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐
│   模块1         │  │   模块2         │  │   模块3         │
│  标的订阅管理    │  │  jvQuant实时    │  │  因子计算引擎    │
│  :8001          │  │  数据采集:8002  │  │  :8003          │
└─────────────────┘  └─────────────────┘  └─────────────────┘

┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐
│   模块4         │  │   模块5         │  │   模块6         │
│  回测系统       │  │  数据可视化      │  │  实时交易系统    │
│  :8004          │  │  :8005          │  │  :8006          │
└─────────────────┘  └─────────────────┘  └─────────────────┘

                    ┌─────────────────────┐
                    │  导航页面 (可选)     │
                    │  :8000              │
                    └─────────────────────┘
```

## 数据库设计（统一版本）

### PostgreSQL表结构

#### 1. market_data (主数据表 - 5层结构)
```sql
CREATE TABLE market_data (
    -- 5层标识字段
    level1_date DATE NOT NULL,                    -- 第1层：交易日期
    level2_symbol VARCHAR(20) NOT NULL,           -- 第2层：证券代码
    level3_type VARCHAR(10) NOT NULL,             -- 第3层：数据类型
    level4_seq INT NOT NULL,                      -- 第4层：记录序号
    
    -- 配置信息（level3_type='CONFIG'）
    config_max_symbols INT,
    config_subscription_levels TEXT,
    config_hot_threshold DECIMAL(10,2),
    
    -- 标的信息（level3_type='INFO'）
    symbol_name VARCHAR(100),
    hot_value DECIMAL(10,2),
    
    -- L1数据字段（level3_type='L1'）
    push_time TIMESTAMP,
    latest_price DECIMAL(10,3),
    change_rate DECIMAL(10,2),
    turnover DECIMAL(20,2),
    volume BIGINT,
    
    -- L2数据字段（level3_type='L2'）
    trade_time TIMESTAMP,
    trade_id VARCHAR(50),
    trade_price DECIMAL(10,3),
    trade_quantity INT,
    
    -- L10数据字段（level3_type='L10'）
    prev_close DECIMAL(10,3),
    
    -- 元数据
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (level1_date, level2_symbol, level3_type, level4_seq)
);

-- 索引
CREATE INDEX idx_date_symbol ON market_data(level1_date, level2_symbol);
CREATE INDEX idx_type ON market_data(level3_type);
CREATE INDEX idx_push_time ON market_data(push_time);
```

#### 2. order_book_detail (档位明细表 - 第5层)
```sql
CREATE TABLE order_book_detail (
    level1_date DATE NOT NULL,
    level2_symbol VARCHAR(20) NOT NULL,
    level3_type VARCHAR(10) NOT NULL,
    level4_seq INT NOT NULL,
    level5_position INT NOT NULL,                 -- 第5层：档位序号(1-10)
    
    side VARCHAR(10) NOT NULL,                    -- BID/ASK
    price DECIMAL(10,3),
    quantity INT,
    
    PRIMARY KEY (level1_date, level2_symbol, level3_type, level4_seq, level5_position, side),
    FOREIGN KEY (level1_date, level2_symbol, level3_type, level4_seq) 
        REFERENCES market_data ON DELETE CASCADE
);
```

#### 3. factor_values (因子值表)
```sql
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

CREATE INDEX idx_factor_symbol_time ON factor_values(symbol, timestamp);
CREATE INDEX idx_factor_name ON factor_values(factor_name);
```

#### 4. backtest_results (回测结果表)
```sql
CREATE TABLE backtest_results (
    id SERIAL PRIMARY KEY,
    backtest_name VARCHAR(100) NOT NULL,
    symbol VARCHAR(20),
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    
    strategy_config TEXT,
    
    -- 性能指标
    total_return DECIMAL(10,2),
    annual_return DECIMAL(10,2),
    sharpe_ratio DECIMAL(10,2),
    max_drawdown DECIMAL(10,2),
    win_rate DECIMAL(10,2),
    total_trades INT,
    
    -- 详细数据
    trades_detail TEXT,
    equity_curve TEXT,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_backtest_date ON backtest_results(created_at);
```

#### 5. trading_orders (交易订单表)
```sql
CREATE TABLE trading_orders (
    id SERIAL PRIMARY KEY,
    order_id VARCHAR(50) UNIQUE NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    
    side VARCHAR(10) NOT NULL,                    -- BUY/SELL
    order_type VARCHAR(20) NOT NULL,              -- LIMIT/MARKET
    price DECIMAL(10,3),
    quantity INT NOT NULL,
    
    status VARCHAR(20) NOT NULL,                  -- PENDING/FILLED/CANCELLED
    filled_price DECIMAL(10,3),
    filled_quantity INT,
    
    signal_source VARCHAR(50),
    signal_strength DECIMAL(5,2),
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    filled_at TIMESTAMP
);

CREATE INDEX idx_order_status ON trading_orders(status);
CREATE INDEX idx_order_time ON trading_orders(created_at);
```

#### 6. positions (持仓表)
```sql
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
```

#### 7. system_config (系统配置表)
```sql
CREATE TABLE system_config (
    id SERIAL PRIMARY KEY,
    module_name VARCHAR(50) NOT NULL,
    config_key VARCHAR(100) NOT NULL,
    config_value TEXT,
    config_type VARCHAR(20),
    
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    UNIQUE(module_name, config_key)
);
```

### Redis结构

```
# 实时数据缓存
realtime:{symbol} → JSON (最新行情数据)

# 因子缓存
factor:{symbol}:{factor_name} → VALUE

# 配置缓存
config:{module_name} → JSON

# 信号队列
signal:queue → LIST

# 序号管理
sequence:{date}:{symbol}:{type} → INT
```

## 模块清单

| 模块 | 名称 | 端口 | 文档 | 状态 |
|-----|------|------|------|------|
| 模块1 | 标的订阅管理 | 8001 | module1-subscription-manager.md | 待开发 |
| 模块2 | jvQuant实时采集 | 8002 | module2-jvquant-collector.md | 待开发 |
| 模块3 | 因子计算引擎 | 8003 | module3-factor-engine.md | 待开发 |
| 模块4 | 回测系统 | 8004 | module4-backtest-system.md | 待开发 |
| 模块5 | 数据可视化 | 8005 | module5-visualization.md | 待开发 |
| 模块6 | 实时交易系统 | 8006 | module6-trading-system.md | 待开发 |

## 开发顺序

### 阶段0：基础设施（必须先完成）
- [x] 数据库表结构创建
- [ ] 数据库连接管理器
- [ ] 配置管理工具
- [ ] 日志系统

### 阶段1：数据采集（并行开发）
- [ ] 模块1：标的订阅管理（1天）
- [ ] 模块2：jvQuant实时采集（2天）

### 阶段2：数据处理（依赖阶段1）
- [ ] 模块3：因子计算引擎（2天）

### 阶段3：分析系统（依赖阶段2）
- [ ] 模块4：回测系统（2天）
- [ ] 模块5：数据可视化（2天）

### 阶段4：交易执行（依赖阶段3）
- [ ] 模块6：实时交易系统（3天）

## 项目结构

```
25CB1/
├── docs/                              # 文档目录
│   ├── architecture-overview.md       # 本文档
│   ├── module1-subscription-manager.md
│   ├── module2-jvquant-collector.md
│   ├── module3-factor-engine.md
│   ├── module4-backtest-system.md
│   ├── module5-visualization.md
│   └── module6-trading-system.md
│
├── configs/                           # 配置文件
│   ├── database.yaml
│   ├── module1_config.yaml
│   ├── module2_config.yaml
│   ├── module3_config.yaml
│   ├── module4_config.yaml
│   ├── module5_config.yaml
│   └── module6_config.yaml
│
├── src/
│   ├── common/                        # 公共模块
│   │   ├── database.py               # 数据库管理器
│   │   ├── logger.py                 # 日志系统
│   │   └── config_loader.py          # 配置加载器
│   │
│   ├── module1_subscription/         # 模块1
│   │   ├── backend/                  # 后台服务
│   │   ├── web/                      # Web界面
│   │   └── run.py                    # 启动脚本
│   │
│   ├── module2_jvquant/              # 模块2
│   │   ├── backend/
│   │   ├── web/
│   │   └── run.py
│   │
│   ├── module3_factor/               # 模块3
│   │   ├── backend/
│   │   ├── web/
│   │   └── run.py
│   │
│   ├── module4_backtest/             # 模块4
│   │   ├── backend/
│   │   ├── web/
│   │   └── run.py
│   │
│   ├── module5_visualization/        # 模块5
│   │   ├── backend/
│   │   ├── web/
│   │   └── run.py
│   │
│   └── module6_trading/              # 模块6
│       ├── backend/
│       ├── web/
│       └── run.py
│
├── tests/                            # 测试目录
│   ├── test_module1.py
│   ├── test_module2.py
│   └── ...
│
├── logs/                             # 日志目录
├── data/                             # 数据目录
└── requirements.txt                  # Python依赖
```

## 通用组件

### 1. 数据库管理器 (src/common/database.py)
所有模块共用，提供：
- PostgreSQL连接池
- Redis连接池
- 统一的查询接口
- 事务管理

### 2. 配置管理器 (src/common/config_loader.py)
- 加载YAML配置
- 环境变量支持
- 配置热更新

### 3. 日志系统 (src/common/logger.py)
- 统一日志格式
- 按模块分类
- 日志轮转

## 启动方式

### 方式1：单独启动
```bash
# 启动模块1
cd src/module1_subscription
python run.py

# 启动模块2
cd src/module2_jvquant
python run.py

# ... 其他模块同理
```

### 方式2：批量启动（开发环境）
```bash
python start_all.py
```

### 方式3：生产环境（systemd/supervisor）
```bash
# 使用systemd管理各个模块
systemctl start module1
systemctl start module2
# ...
```

## 通信协议

### 模块间通信（通过数据库）

#### 模块1 → 模块2
```
模块1写入: market_data (level3_type='INFO')
模块2读取: 获取订阅标的列表
```

#### 模块2 → 模块3
```
模块2写入: market_data (level3_type='L1','L2','L10')
模块3读取: 获取行情数据计算因子
```

#### 模块3 → 模块4
```
模块3写入: factor_values
模块4读取: 获取因子值进行回测
```

#### 模块3 → 模块6
```
模块3写入: factor_values
模块6读取: 获取因子值生成交易信号
```

#### 所有模块 → 模块5
```
模块5只读: 读取所有表进行可视化展示
```

## 开发规范

### 1. 代码规范
- Python版本：3.9+
- 代码风格：PEP 8
- 类型提示：使用Type Hints
- 文档字符串：Google Style

### 2. 提交规范
```
feat: 新功能
fix: 修复bug
docs: 文档更新
refactor: 重构
test: 测试
```

### 3. 分支管理
```
main: 主分支
develop: 开发分支
module1: 模块1开发分支
module2: 模块2开发分支
...
```

## 测试策略

### 单元测试
每个模块独立测试，覆盖率 > 80%

### 集成测试
测试模块间通过数据库的数据流转

### 性能测试
- 数据库查询性能
- 实时数据处理吞吐量
- Web界面响应时间

## 部署方案

### 开发环境
- 本地运行所有模块
- SQLite + Redis

### 测试环境
- Docker Compose
- PostgreSQL + Redis

### 生产环境
- K8s / Docker Swarm
- PostgreSQL主从
- Redis集群

## 监控告警

### 系统监控
- 各模块运行状态
- 数据库连接池状态
- Redis内存使用

### 业务监控
- 数据采集延迟
- 因子计算耗时
- 交易执行成功率

## 常见问题

### Q1: 模块启动顺序？
A: 除了数据库必须先启动，其他模块无严格顺序。建议：模块1 → 模块2 → 其他

### Q2: 模块崩溃怎么办？
A: 单个模块崩溃不影响其他模块，重启即可。数据在数据库中不会丢失。

### Q3: 如何添加新模块？
A: 1) 定义数据库表结构
   2) 创建模块目录
   3) 实现后台服务和Web界面
   4) 通过数据库与其他模块通信

### Q4: 配置如何管理？
A: 优先级：system_config表 > YAML文件 > 环境变量

## 下一步

1. 阅读各模块详细文档
2. 搭建开发环境
3. 按顺序开发各模块
4. 编写测试用例
5. 集成测试
6. 部署上线

---
*文档版本：2.0*  
*更新日期：2025-10-16*  
*维护者：开发团队*

