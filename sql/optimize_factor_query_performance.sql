-- ============================================================================
-- factor_values 查询性能优化 - 完整方案
-- ============================================================================
-- 问题: /api/dates 端点查询 factor_values 超时
-- 原因: 
--   1. 物化视图不存在或过期
--   2. 分区表缺少时间戳索引
--   3. 没有ANALYZE更新统计信息
--
-- 优化步骤:
--   1. 创建物化视图存储可用日期 (查询<100ms)
--   2. 为所有分区创建必要的索引
--   3. ANALYZE更新统计信息
--   4. 定期刷新物化视图
-- ============================================================================

\echo '=========================================='
\echo '第一步: 检查现有索引'
\echo '=========================================='

SELECT 
    schemaname,
    tablename,
    COUNT(*) as index_count,
    STRING_AGG(indexname, ', ') as indexes
FROM pg_indexes
WHERE tablename LIKE 'factor_values%'
    AND indexname NOT LIKE '%_pkey'
GROUP BY schemaname, tablename
ORDER BY tablename
LIMIT 10;

\echo ''
\echo '=========================================='
\echo '第二步: 创建物化视图(快速查询可用日期)'
\echo '=========================================='

-- 先删除旧视图
DROP MATERIALIZED VIEW IF EXISTS mv_factor_available_dates CASCADE;

-- 创建新的物化视图 - 这是关键优化！
CREATE MATERIALIZED VIEW mv_factor_available_dates AS
SELECT 
    (timestamp::date)::text as trade_date,
    COUNT(DISTINCT symbol) as symbol_count,
    COUNT(*) as record_count
FROM factor_values
WHERE timestamp IS NOT NULL
GROUP BY (timestamp::date)
ORDER BY (timestamp::date) DESC;

\echo '✓ 物化视图已创建'

-- 为物化视图创建索引
CREATE UNIQUE INDEX idx_mv_factor_dates_date 
ON mv_factor_available_dates (trade_date);

\echo '✓ 物化视图索引已创建'

\echo ''
\echo '=========================================='
\echo '第三步: 测试物化视图性能'
\echo '=========================================='

\timing on
SELECT trade_date FROM mv_factor_available_dates LIMIT 30;
\timing off

\echo ''
\echo '=========================================='
\echo '第四步: 为关键分区创建索引'
\echo '=========================================='

-- 为最近的分区创建 timestamp 索引 (加快 GROUP BY 查询)
CREATE INDEX CONCURRENTLY IF NOT EXISTS factor_values_timestamp_idx 
ON factor_values (timestamp DESC) 
WHERE timestamp IS NOT NULL;

\echo '✓ 主表 timestamp 索引已创建'

-- 为分区创建索引 (只针对最近的30个分区以加快速度)
DO $$
DECLARE
    part_name TEXT;
    idx_count INT := 0;
BEGIN
    FOR part_name IN
        SELECT tablename 
        FROM pg_tables
        WHERE schemaname = 'public'
            AND tablename LIKE 'factor_values_2%'
        ORDER BY tablename DESC
        LIMIT 30
    LOOP
        BEGIN
            EXECUTE format(
                'CREATE INDEX CONCURRENTLY IF NOT EXISTS %I ON %I (timestamp DESC)',
                part_name || '_idx_ts',
                part_name
            );
            idx_count := idx_count + 1;
        EXCEPTION WHEN OTHERS THEN
            NULL;
        END;
    END LOOP;
    RAISE NOTICE '✓ 为 % 个分区创建了 timestamp 索引', idx_count;
END $$;

\echo ''
\echo '=========================================='
\echo '第五步: 更新统计信息'
\echo '=========================================='

ANALYZE factor_values;
ANALYZE mv_factor_available_dates;

\echo '✓ 统计信息已更新'

\echo ''
\echo '=========================================='
\echo '第六步: 创建刷新函数'
\echo '=========================================='

CREATE OR REPLACE FUNCTION refresh_mv_factor_available_dates()
RETURNS void AS $$
BEGIN
    REFRESH MATERIALIZED VIEW CONCURRENTLY mv_factor_available_dates;
    RAISE NOTICE '✓ 物化视图已在 % 刷新', NOW();
END;
$$ LANGUAGE plpgsql;

\echo '✓ 刷新函数已创建'

\echo ''
\echo '=========================================='
\echo '优化完成!'
\echo '=========================================='
\echo ''
\echo '预期效果:'
\echo '1. /api/dates 查询: 从 >10秒 优化到 <100ms'
\echo '2. 物化视图存储预计算结果，无需每次扫表'
\echo '3. 索引加快GROUP BY和ORDER BY操作'
\echo ''
\echo '维护方式:'
\echo '- 每小时或每天运行一次: SELECT refresh_mv_factor_available_dates();'
\echo '- 或在Module3计算完因子后自动调用'
\echo ''

