-- Module 4: 回测系统数据表

-- 回测结果表
CREATE TABLE IF NOT EXISTS backtest_results (
    id SERIAL PRIMARY KEY,
    backtest_name VARCHAR(200) NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    start_date TIMESTAMP NOT NULL,
    end_date TIMESTAMP NOT NULL,
    
    -- 资金指标
    initial_capital DECIMAL(15,2) NOT NULL,
    final_capital DECIMAL(15,2) NOT NULL,
    total_return DECIMAL(10,4),
    
    -- 风险指标
    sharpe_ratio DECIMAL(10,4),
    max_drawdown DECIMAL(10,4),
    
    -- 交易统计
    win_rate DECIMAL(10,4),
    total_trades INTEGER,
    win_trades INTEGER,
    lose_trades INTEGER,
    avg_win DECIMAL(15,2),
    avg_loss DECIMAL(15,2),
    profit_factor DECIMAL(10,4),
    
    -- 详细数据（JSON格式）
    config_json TEXT,
    trades_json TEXT,
    equity_curve_json TEXT,
    
    -- 元数据
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- 索引
    CONSTRAINT backtest_results_unique UNIQUE (backtest_name)
);

-- 创建索引
CREATE INDEX IF NOT EXISTS idx_backtest_symbol ON backtest_results(symbol);
CREATE INDEX IF NOT EXISTS idx_backtest_date ON backtest_results(start_date, end_date);
CREATE INDEX IF NOT EXISTS idx_backtest_created ON backtest_results(created_at);

-- 注释
COMMENT ON TABLE backtest_results IS '回测结果存储表';
COMMENT ON COLUMN backtest_results.backtest_name IS '回测名称（唯一）';
COMMENT ON COLUMN backtest_results.symbol IS '标的代码';
COMMENT ON COLUMN backtest_results.total_return IS '总收益率';
COMMENT ON COLUMN backtest_results.sharpe_ratio IS '夏普比率';
COMMENT ON COLUMN backtest_results.max_drawdown IS '最大回撤';
COMMENT ON COLUMN backtest_results.win_rate IS '胜率';
COMMENT ON COLUMN backtest_results.profit_factor IS '盈亏比';
COMMENT ON COLUMN backtest_results.config_json IS '回测配置（JSON）';
COMMENT ON COLUMN backtest_results.trades_json IS '交易明细（JSON）';
COMMENT ON COLUMN backtest_results.equity_curve_json IS '资金曲线（JSON）';


