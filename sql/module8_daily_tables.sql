-- ========================================
-- Module8 日级架构优化 - 数据库表创建脚本
-- ========================================

-- 1. 创建每日交易会话表
CREATE TABLE IF NOT EXISTS daily_trading_sessions (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(20) NOT NULL,
    trade_date DATE NOT NULL,
    session_start TIMESTAMP,
    session_end TIMESTAMP,
    total_ticks INTEGER DEFAULT 0,              -- 总tick数
    valid_segments INTEGER DEFAULT 0,           -- 有效片段数(>=3分钟)
    data_completeness DECIMAL(5,2) DEFAULT 0,   -- 数据完整度(0-100)
    factor_coverage DECIMAL(5,2) DEFAULT 0,     -- 因子覆盖率
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(symbol, trade_date)
);

-- 创建索引
CREATE INDEX IF NOT EXISTS idx_daily_sessions_symbol_date 
    ON daily_trading_sessions(symbol, trade_date);

CREATE INDEX IF NOT EXISTS idx_daily_sessions_date 
    ON daily_trading_sessions(trade_date DESC);

CREATE INDEX IF NOT EXISTS idx_daily_sessions_completeness 
    ON daily_trading_sessions(data_completeness DESC);

-- 2. 创建每日数据片段表
CREATE TABLE IF NOT EXISTS daily_data_segments (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(20) NOT NULL,
    trade_date DATE NOT NULL,
    segment_start TIMESTAMP NOT NULL,
    segment_end TIMESTAMP NOT NULL,
    duration_seconds INTEGER,                   -- 片段长度(秒)
    tick_count INTEGER DEFAULT 0,               -- tick数量
    is_valid BOOLEAN DEFAULT FALSE,             -- 是否>=3分钟
    gap_before_seconds INTEGER DEFAULT 0,       -- 前一片段间隔(秒)
    created_at TIMESTAMP DEFAULT NOW()
);

-- 创建索引
CREATE INDEX IF NOT EXISTS idx_segments_symbol_date 
    ON daily_data_segments(symbol, trade_date);

CREATE INDEX IF NOT EXISTS idx_segments_valid 
    ON daily_data_segments(is_valid, trade_date DESC);

CREATE INDEX IF NOT EXISTS idx_segments_duration 
    ON daily_data_segments(duration_seconds DESC);

-- 3. 添加注释
COMMENT ON TABLE daily_trading_sessions IS '每日交易会话统计表';
COMMENT ON COLUMN daily_trading_sessions.total_ticks IS '当天总tick数量';
COMMENT ON COLUMN daily_trading_sessions.valid_segments IS '>=3分钟的有效数据段数量';
COMMENT ON COLUMN daily_trading_sessions.data_completeness IS '数据完整度百分比(0-100)';
COMMENT ON COLUMN daily_trading_sessions.factor_coverage IS '因子数据覆盖率(0-100)';

COMMENT ON TABLE daily_data_segments IS '每日数据片段明细表';
COMMENT ON COLUMN daily_data_segments.duration_seconds IS '片段持续时长(秒)';
COMMENT ON COLUMN daily_data_segments.is_valid IS '是否为有效片段(>=180秒)';
COMMENT ON COLUMN daily_data_segments.gap_before_seconds IS '与前一片段的时间间隔';

-- 4. 创建辅助函数
CREATE OR REPLACE FUNCTION update_daily_sessions_timestamp()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- 创建触发器
DROP TRIGGER IF EXISTS trigger_update_daily_sessions_timestamp ON daily_trading_sessions;
CREATE TRIGGER trigger_update_daily_sessions_timestamp
    BEFORE UPDATE ON daily_trading_sessions
    FOR EACH ROW
    EXECUTE FUNCTION update_daily_sessions_timestamp();

-- 5. 查询视图 - 数据质量概览
CREATE OR REPLACE VIEW v_data_quality_overview AS
SELECT 
    symbol,
    trade_date,
    total_ticks,
    valid_segments,
    data_completeness,
    factor_coverage,
    CASE 
        WHEN data_completeness >= 80 THEN 'Excellent'
        WHEN data_completeness >= 50 THEN 'Good'
        WHEN data_completeness >= 30 THEN 'Fair'
        WHEN data_completeness >= 10 THEN 'Poor'
        ELSE 'Very Poor'
    END as quality_level
FROM daily_trading_sessions
ORDER BY trade_date DESC, data_completeness DESC;

COMMENT ON VIEW v_data_quality_overview IS '数据质量概览视图';

-- 6. 统计信息查询
CREATE OR REPLACE VIEW v_daily_segment_stats AS
SELECT 
    symbol,
    trade_date,
    COUNT(*) as total_segments,
    COUNT(*) FILTER (WHERE is_valid = TRUE) as valid_segments,
    SUM(duration_seconds) as total_duration_seconds,
    AVG(duration_seconds) as avg_segment_duration,
    MAX(duration_seconds) as max_segment_duration,
    MIN(duration_seconds) as min_segment_duration
FROM daily_data_segments
GROUP BY symbol, trade_date
ORDER BY trade_date DESC;

COMMENT ON VIEW v_daily_segment_stats IS '每日数据片段统计视图';

-- 完成
SELECT '✓ Module8日级表创建完成' as status;
SELECT 'Tables: daily_trading_sessions, daily_data_segments' as tables_created;
SELECT 'Views: v_data_quality_overview, v_daily_segment_stats' as views_created;

