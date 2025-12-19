-- ========================================
-- 可转债量化交易系统 - 数据库表结构
-- ========================================

-- 1. market_data 主数据表（5层结构）
CREATE TABLE IF NOT EXISTS market_data (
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

-- 2. order_book_detail 表（第5层：买卖档位）
CREATE TABLE IF NOT EXISTS order_book_detail (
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
        REFERENCES market_data(level1_date, level2_symbol, level3_type, level4_seq)
        ON DELETE CASCADE
);

-- 3. factor_values 表
CREATE TABLE IF NOT EXISTS factor_values (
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
CREATE TABLE IF NOT EXISTS backtest_results (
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
CREATE TABLE IF NOT EXISTS trading_orders (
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
CREATE TABLE IF NOT EXISTS positions (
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
CREATE TABLE IF NOT EXISTS system_config (
    id SERIAL PRIMARY KEY,
    module_name VARCHAR(50) NOT NULL,
    config_key VARCHAR(100) NOT NULL,
    config_value TEXT,
    config_type VARCHAR(20),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(module_name, config_key)
);

-- ========================================
-- 创建索引
-- ========================================

CREATE INDEX IF NOT EXISTS idx_date_symbol ON market_data(level1_date, level2_symbol);
CREATE INDEX IF NOT EXISTS idx_type ON market_data(level3_type);
CREATE INDEX IF NOT EXISTS idx_push_time ON market_data(push_time);
CREATE INDEX IF NOT EXISTS idx_trade_time ON market_data(trade_time);
CREATE INDEX IF NOT EXISTS idx_factor_symbol_time ON factor_values(symbol, timestamp);
CREATE INDEX IF NOT EXISTS idx_factor_name ON factor_values(factor_name);
CREATE INDEX IF NOT EXISTS idx_backtest_date ON backtest_results(created_at);
CREATE INDEX IF NOT EXISTS idx_order_status ON trading_orders(status);
CREATE INDEX IF NOT EXISTS idx_order_time ON trading_orders(created_at);

-- 完成
SELECT 'All tables created successfully!' as status;
