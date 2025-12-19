-- ========================================
-- Module6 增强数据库表结构
-- 用于模拟交易和收益统计
-- ========================================

-- 1. 增强 trading_orders 表
-- 添加收益相关字段
ALTER TABLE trading_orders 
ADD COLUMN IF NOT EXISTS pnl DECIMAL(15,2) DEFAULT 0,
ADD COLUMN IF NOT EXISTS pnl_pct DECIMAL(10,4) DEFAULT 0,
ADD COLUMN IF NOT EXISTS hold_duration INTEGER DEFAULT 0,  -- 持仓时长（秒）
ADD COLUMN IF NOT EXISTS entry_time TIMESTAMP,
ADD COLUMN IF NOT EXISTS exit_time TIMESTAMP,
ADD COLUMN IF NOT EXISTS composite_score DECIMAL(5,2) DEFAULT 0,
ADD COLUMN IF NOT EXISTS order_side VARCHAR(10) DEFAULT 'buy';  -- buy/sell

-- 添加注释
COMMENT ON COLUMN trading_orders.pnl IS '盈亏金额（卖出时记录）';
COMMENT ON COLUMN trading_orders.pnl_pct IS '盈亏比例';
COMMENT ON COLUMN trading_orders.hold_duration IS '持仓时长（秒）';
COMMENT ON COLUMN trading_orders.composite_score IS 'Module8综合得分';

-- 2. 优化 positions 表
ALTER TABLE positions 
ADD COLUMN IF NOT EXISTS avg_price DECIMAL(10,3),
ADD COLUMN IF NOT EXISTS entry_price DECIMAL(10,3),
ADD COLUMN IF NOT EXISTS signal_source VARCHAR(50) DEFAULT 'unknown',
ADD COLUMN IF NOT EXISTS signal_strength DECIMAL(5,2) DEFAULT 0,
ADD COLUMN IF NOT EXISTS composite_score DECIMAL(5,2) DEFAULT 0,
ADD COLUMN IF NOT EXISTS status VARCHAR(20) DEFAULT 'open';  -- open/closed

-- 添加注释
COMMENT ON COLUMN positions.avg_price IS '平均成本价';
COMMENT ON COLUMN positions.entry_price IS '首次买入价';
COMMENT ON COLUMN positions.signal_source IS '信号来源';
COMMENT ON COLUMN positions.status IS '持仓状态：open/closed';

-- 3. 创建交易会话表
CREATE TABLE IF NOT EXISTS trading_sessions (
    id SERIAL PRIMARY KEY,
    session_id VARCHAR(50) UNIQUE NOT NULL,
    session_name VARCHAR(100),
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP,
    initial_capital DECIMAL(15,2) NOT NULL,
    final_capital DECIMAL(15,2),
    total_pnl DECIMAL(15,2) DEFAULT 0,
    total_return_pct DECIMAL(10,4) DEFAULT 0,
    total_trades INTEGER DEFAULT 0,
    winning_trades INTEGER DEFAULT 0,
    losing_trades INTEGER DEFAULT 0,
    max_drawdown DECIMAL(10,4) DEFAULT 0,
    sharpe_ratio DECIMAL(10,4) DEFAULT 0,
    session_type VARCHAR(20) DEFAULT 'live',  -- live/backtest
    status VARCHAR(20) DEFAULT 'active',  -- active/completed/stopped
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE trading_sessions IS '交易会话记录表';
COMMENT ON COLUMN trading_sessions.session_type IS '会话类型：live（实时）/backtest（回测）';

-- 4. 创建每日盈亏汇总视图
CREATE OR REPLACE VIEW v_daily_pnl AS
SELECT 
    DATE(created_at) as trade_date,
    COUNT(*) as total_trades,
    SUM(CASE WHEN order_side = 'buy' THEN 1 ELSE 0 END) as buy_count,
    SUM(CASE WHEN order_side = 'sell' THEN 1 ELSE 0 END) as sell_count,
    SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as winning_trades,
    SUM(CASE WHEN pnl < 0 THEN 1 ELSE 0 END) as losing_trades,
    SUM(pnl) as daily_pnl,
    AVG(pnl) as avg_pnl,
    MAX(pnl) as max_profit,
    MIN(pnl) as max_loss,
    SUM(CASE WHEN pnl > 0 THEN pnl ELSE 0 END) as total_profit,
    SUM(CASE WHEN pnl < 0 THEN ABS(pnl) ELSE 0 END) as total_loss,
    AVG(hold_duration) as avg_hold_duration
FROM trading_orders
WHERE order_side = 'sell'  -- 只统计卖出订单的盈亏
GROUP BY DATE(created_at)
ORDER BY trade_date DESC;

COMMENT ON VIEW v_daily_pnl IS '每日盈亏汇总视图';

-- 5. 创建交易统计视图
CREATE OR REPLACE VIEW v_trading_stats AS
SELECT 
    COUNT(*) as total_orders,
    SUM(CASE WHEN order_side = 'buy' THEN 1 ELSE 0 END) as total_buys,
    SUM(CASE WHEN order_side = 'sell' THEN 1 ELSE 0 END) as total_sells,
    SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as winning_trades,
    SUM(CASE WHEN pnl < 0 THEN 1 ELSE 0 END) as losing_trades,
    CASE 
        WHEN SUM(CASE WHEN order_side = 'sell' THEN 1 ELSE 0 END) > 0 
        THEN CAST(SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) AS DECIMAL) / 
             SUM(CASE WHEN order_side = 'sell' THEN 1 ELSE 0 END)
        ELSE 0 
    END as win_rate,
    SUM(pnl) as total_pnl,
    AVG(pnl) as avg_pnl_per_trade,
    MAX(pnl) as best_trade,
    MIN(pnl) as worst_trade,
    CASE 
        WHEN SUM(CASE WHEN pnl < 0 THEN ABS(pnl) ELSE 0 END) > 0 
        THEN SUM(CASE WHEN pnl > 0 THEN pnl ELSE 0 END) / 
             SUM(CASE WHEN pnl < 0 THEN ABS(pnl) ELSE 0 END)
        ELSE 0 
    END as profit_loss_ratio,
    AVG(hold_duration) as avg_hold_duration,
    AVG(composite_score) as avg_composite_score
FROM trading_orders
WHERE order_side = 'sell';

COMMENT ON VIEW v_trading_stats IS '交易统计汇总视图';

-- 6. 创建持仓历史表（用于记录已平仓的持仓）
CREATE TABLE IF NOT EXISTS position_history (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(20) NOT NULL,
    quantity INT NOT NULL,
    avg_cost DECIMAL(10,3) NOT NULL,
    entry_price DECIMAL(10,3),
    exit_price DECIMAL(10,3),
    entry_time TIMESTAMP NOT NULL,
    exit_time TIMESTAMP NOT NULL,
    hold_duration INTEGER,  -- 秒
    pnl DECIMAL(15,2),
    pnl_pct DECIMAL(10,4),
    signal_source VARCHAR(50),
    signal_strength DECIMAL(5,2),
    composite_score DECIMAL(5,2),
    exit_reason VARCHAR(50),  -- signal/stop_loss/take_profit/manual
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE position_history IS '持仓历史记录表';
COMMENT ON COLUMN position_history.exit_reason IS '退出原因：signal（信号）/stop_loss（止损）/take_profit（止盈）/manual（手动）';

-- 7. 创建资金曲线表
CREATE TABLE IF NOT EXISTS equity_curve (
    id SERIAL PRIMARY KEY,
    session_id VARCHAR(50) NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    cash DECIMAL(15,2) NOT NULL,
    position_value DECIMAL(15,2) NOT NULL,
    total_equity DECIMAL(15,2) NOT NULL,
    cumulative_pnl DECIMAL(15,2) NOT NULL,
    cumulative_return_pct DECIMAL(10,4) NOT NULL,
    drawdown DECIMAL(10,4) DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(session_id, timestamp)
);

COMMENT ON TABLE equity_curve IS '资金曲线记录表';

CREATE INDEX IF NOT EXISTS idx_equity_session_time ON equity_curve(session_id, timestamp);

-- 8. 创建索引优化查询性能
CREATE INDEX IF NOT EXISTS idx_orders_created_at ON trading_orders(created_at);
CREATE INDEX IF NOT EXISTS idx_orders_symbol ON trading_orders(symbol);
CREATE INDEX IF NOT EXISTS idx_orders_side ON trading_orders(order_side);
CREATE INDEX IF NOT EXISTS idx_orders_pnl ON trading_orders(pnl);
CREATE INDEX IF NOT EXISTS idx_positions_status ON positions(status);
CREATE INDEX IF NOT EXISTS idx_position_history_symbol ON position_history(symbol);
CREATE INDEX IF NOT EXISTS idx_position_history_time ON position_history(exit_time);
CREATE INDEX IF NOT EXISTS idx_sessions_type ON trading_sessions(session_type);
CREATE INDEX IF NOT EXISTS idx_sessions_status ON trading_sessions(status);

-- 完成
SELECT 'Module6 enhanced tables created successfully!' as status;
