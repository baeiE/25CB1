-- 按日参数（用于日内轮动/多区间联动策略）
CREATE TABLE IF NOT EXISTS daily_strategy_params (
    trade_date DATE PRIMARY KEY,
    params_json JSONB NOT NULL,
    metrics_json JSONB,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_daily_strategy_params_created_at
ON daily_strategy_params(created_at);



