-- ====================================
-- 创建缺失的数据库表
-- ====================================

-- 1. factor_values (因子值表)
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

CREATE INDEX IF NOT EXISTS idx_factor_symbol_time ON factor_values(symbol, timestamp);
CREATE INDEX IF NOT EXISTS idx_factor_name ON factor_values(factor_name);
CREATE INDEX IF NOT EXISTS idx_factor_timestamp ON factor_values(timestamp);

COMMENT ON TABLE factor_values IS '因子计算结果表';

-- 2. backtest_results (回测结果表)
CREATE TABLE IF NOT EXISTS backtest_results (
    id SERIAL PRIMARY KEY,
    backtest_name VARCHAR(100) NOT NULL,
    symbol VARCHAR(20),
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    strategy_name VARCHAR(100),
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

CREATE INDEX IF NOT EXISTS idx_backtest_date ON backtest_results(created_at);
CREATE INDEX IF NOT EXISTS idx_backtest_symbol ON backtest_results(symbol);

COMMENT ON TABLE backtest_results IS '回测结果表';

-- 3. trading_orders (交易订单表 - 模拟交易用)
CREATE TABLE IF NOT EXISTS trading_orders (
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

CREATE INDEX IF NOT EXISTS idx_order_status ON trading_orders(status);
CREATE INDEX IF NOT EXISTS idx_order_time ON trading_orders(created_at);
CREATE INDEX IF NOT EXISTS idx_order_symbol ON trading_orders(symbol);

COMMENT ON TABLE trading_orders IS '模拟交易订单表';

-- 4. positions (持仓表 - 模拟交易用)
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

CREATE INDEX IF NOT EXISTS idx_position_symbol ON positions(symbol);

COMMENT ON TABLE positions IS '模拟交易持仓表';

-- 验证表创建
SELECT table_name, 
       (SELECT COUNT(*) FROM information_schema.columns WHERE table_name = t.table_name) as column_count
FROM information_schema.tables t
WHERE table_schema = 'public' 
  AND table_name IN ('factor_values', 'backtest_results', 'trading_orders', 'positions')
ORDER BY table_name;

