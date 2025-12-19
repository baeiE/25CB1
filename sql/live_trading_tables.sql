-- ====================================
-- 实盘交易系统数据库表
-- Module 7: Live Trading System
-- ====================================

-- 1. 账户信息表
CREATE TABLE IF NOT EXISTS trading_accounts (
    account_id SERIAL PRIMARY KEY,
    broker VARCHAR(50) NOT NULL,              -- 券商名称（东方财富等）
    account_no VARCHAR(100) NOT NULL,         -- 账户号
    account_name VARCHAR(100),                -- 账户名称
    counter_address VARCHAR(200),             -- 柜台地址
    api_key VARCHAR(200),                     -- API密钥（加密存储）
    api_secret VARCHAR(200),                  -- API密钥（加密存储）
    status VARCHAR(20) DEFAULT 'active',      -- active/inactive/suspended
    balance DECIMAL(15,2) DEFAULT 0,          -- 可用资金
    total_asset DECIMAL(15,2) DEFAULT 0,      -- 总资产
    last_sync_time TIMESTAMP,                 -- 最后同步时间
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_account_broker ON trading_accounts(broker);
CREATE INDEX IF NOT EXISTS idx_account_status ON trading_accounts(status);

COMMENT ON TABLE trading_accounts IS '实盘交易账户信息表';

-- 2. 实盘订单表
CREATE TABLE IF NOT EXISTS live_orders (
    order_id VARCHAR(50) PRIMARY KEY,
    account_id INT REFERENCES trading_accounts(account_id),
    symbol VARCHAR(20) NOT NULL,
    side VARCHAR(10) NOT NULL,                -- BUY/SELL
    order_type VARCHAR(20) NOT NULL,          -- LIMIT/MARKET
    price DECIMAL(10,3),
    quantity INT NOT NULL,
    filled_quantity INT DEFAULT 0,
    avg_filled_price DECIMAL(10,3),
    status VARCHAR(20) NOT NULL,              -- PENDING/SUBMITTED/PARTIAL_FILLED/FILLED/CANCELLED/REJECTED
    signal_source VARCHAR(100),               -- 信号来源
    signal_score DECIMAL(10,2),               -- 信号得分
    submit_time TIMESTAMP,
    filled_time TIMESTAMP,
    broker_order_id VARCHAR(100),             -- 券商订单号
    error_msg TEXT,
    commission DECIMAL(10,2),                 -- 手续费
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_live_order_account ON live_orders(account_id);
CREATE INDEX IF NOT EXISTS idx_live_order_symbol ON live_orders(symbol);
CREATE INDEX IF NOT EXISTS idx_live_order_status ON live_orders(status);
CREATE INDEX IF NOT EXISTS idx_live_order_time ON live_orders(created_at);

COMMENT ON TABLE live_orders IS '实盘交易订单表';

-- 3. 实盘持仓表
CREATE TABLE IF NOT EXISTS live_positions (
    position_id SERIAL PRIMARY KEY,
    account_id INT REFERENCES trading_accounts(account_id),
    symbol VARCHAR(20) NOT NULL,
    quantity INT NOT NULL,
    available_quantity INT,                   -- 可用数量
    avg_cost DECIMAL(10,3),                   -- 成本价
    current_price DECIMAL(10,3),              -- 最新价
    market_value DECIMAL(15,2),               -- 市值
    profit_loss DECIMAL(15,2),                -- 浮动盈亏
    profit_loss_ratio DECIMAL(10,2),          -- 盈亏比例
    update_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(account_id, symbol)
);

CREATE INDEX IF NOT EXISTS idx_live_position_account ON live_positions(account_id);
CREATE INDEX IF NOT EXISTS idx_live_position_symbol ON live_positions(symbol);

COMMENT ON TABLE live_positions IS '实盘持仓表';

-- 4. 因子监控配置表
CREATE TABLE IF NOT EXISTS factor_monitor_config (
    config_id SERIAL PRIMARY KEY,
    config_name VARCHAR(100) NOT NULL UNIQUE,
    description TEXT,
    enabled BOOLEAN DEFAULT true,
    factors JSONB NOT NULL,                   -- 因子及权重配置 {"MA5": 0.2, "RSI14": 0.3, ...}
    threshold DECIMAL(10,2),                  -- 触发阈值
    action VARCHAR(50),                       -- 触发动作 (alert/auto_trade)
    priority INT DEFAULT 0,                   -- 优先级
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_monitor_config_enabled ON factor_monitor_config(enabled);

COMMENT ON TABLE factor_monitor_config IS '因子监控配置表';

-- 5. 监控预警记录表
CREATE TABLE IF NOT EXISTS monitor_alerts (
    alert_id SERIAL PRIMARY KEY,
    config_id INT REFERENCES factor_monitor_config(config_id),
    symbol VARCHAR(20) NOT NULL,
    composite_score DECIMAL(10,2),            -- 复合得分
    prediction_level VARCHAR(20),             -- 预测级别
    triggered_factors JSONB,                  -- 触发的因子详情
    action_taken VARCHAR(50),                 -- 已执行动作
    order_id VARCHAR(50),                     -- 关联订单号
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_alert_symbol ON monitor_alerts(symbol);
CREATE INDEX IF NOT EXISTS idx_alert_time ON monitor_alerts(created_at);

COMMENT ON TABLE monitor_alerts IS '监控预警记录表';

-- 6. 交易日志表
CREATE TABLE IF NOT EXISTS trading_logs (
    log_id SERIAL PRIMARY KEY,
    account_id INT REFERENCES trading_accounts(account_id),
    log_type VARCHAR(50),                     -- connect/login/order/query/error
    action VARCHAR(100),
    details TEXT,
    status VARCHAR(20),
    error_msg TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_trading_log_account ON trading_logs(account_id);
CREATE INDEX IF NOT EXISTS idx_trading_log_time ON trading_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_trading_log_type ON trading_logs(log_type);

COMMENT ON TABLE trading_logs IS '交易操作日志表';

-- 验证所有实盘交易表
SELECT 'Created tables:' as info;
SELECT table_name, 
       (SELECT COUNT(*) FROM information_schema.columns WHERE table_name = t.table_name) as columns
FROM information_schema.tables t
WHERE table_schema = 'public' 
  AND table_name IN ('trading_accounts', 'live_orders', 'live_positions', 
                     'factor_monitor_config', 'monitor_alerts', 'trading_logs')
ORDER BY table_name;

