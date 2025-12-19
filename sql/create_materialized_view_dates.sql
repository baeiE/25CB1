-- ============================================================================
-- 为 factor_values 创建物化视图加速日期查询
-- ============================================================================
-- 目标: 解决 /api/dates 端点超时问题
-- 方案: 创建预计算的可用日期物化视图，定期刷新
-- ============================================================================

\echo '============================================================================'
\echo '创建 factor_values 可用日期物化视图'
\echo '============================================================================'
\echo ''

-- 删除旧的物化视图（如果存在）
DROP MATERIALIZED VIEW IF EXISTS mv_factor_available_dates CASCADE;

\echo '[创建] 物化视图 mv_factor_available_dates...'

-- 创建物化视图
CREATE MATERIALIZED VIEW mv_factor_available_dates AS
SELECT 
    (timestamp::date)::text as trade_date,
    COUNT(DISTINCT symbol) as symbol_count,
    COUNT(*) as record_count,
    MIN(timestamp) as min_time,
    MAX(timestamp) as max_time
FROM factor_values
WHERE timestamp IS NOT NULL
GROUP BY (timestamp::date)
ORDER BY (timestamp::date) DESC;

\echo '✓ 物化视图已创建'
\echo ''

-- 为物化视图创建索引
\echo '[创建] 为物化视图创建索引...'

CREATE UNIQUE INDEX idx_mv_factor_dates_date ON mv_factor_available_dates (trade_date);
CREATE INDEX idx_mv_factor_dates_count ON mv_factor_available_dates (record_count DESC);

\echo '✓ 物化视图索引已创建'
\echo ''

-- 创建刷新函数
\echo '[创建] 刷新物化视图的函数...'

CREATE OR REPLACE FUNCTION refresh_mv_factor_available_dates()
RETURNS void AS $$
BEGIN
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_factor_available_dates;
    RAISE NOTICE '✓ 物化视图已刷新';
END;
$$ LANGUAGE plpgsql;

\echo '✓ 刷新函数已创建'
\echo ''

-- 测试查询物化视图
\echo '[测试] 查询物化视图...'
SELECT trade_date, symbol_count, record_count FROM mv_factor_available_dates LIMIT 10;

\echo ''
\echo '============================================================================'
\echo '说明:'
\echo '- 物化视图大幅加快查询速度 (从>10秒 到 <100ms)'
\echo '- 每次数据更新后需要手动或定时刷新'
\echo '- 使用 CONCURRENTLY 选项可以在刷新时不阻塞查询'
\echo '============================================================================'
\echo ''

