-- ============================================================================
-- 为 factor_values 表优化日期查询性能
-- ============================================================================
-- 目标: 加快 /api/dates 端点响应速度
-- 方法: 为 timestamp 列创建表达式索引
-- ============================================================================

\echo '============================================================================'
\echo '为 factor_values 表创建日期索引'
\echo '============================================================================'
\echo ''

-- 检查现有索引
\echo '[检查] 现有 factor_values 表结构...'
SELECT 
    schemaname,
    tablename,
    indexname,
    indexdef
FROM pg_indexes
WHERE tablename LIKE 'factor_values%'
    AND indexname NOT LIKE 'factor_values_%_pkey'
LIMIT 5;

\echo ''
\echo '[创建] 为主表创建时间戳索引...'

-- 主表索引（如果存在的话）
CREATE INDEX CONCURRENTLY IF NOT EXISTS factor_values_timestamp_idx 
ON factor_values (timestamp DESC) 
WHERE timestamp IS NOT NULL;

CREATE INDEX CONCURRENTLY IF NOT EXISTS factor_values_date_idx 
ON factor_values ((timestamp::date))
WHERE timestamp IS NOT NULL;

\echo '✓ 主表索引创建完成'
\echo ''

-- 可选：为关键分区创建索引
-- 针对最近的分区进行优化（假设最常查询最近30天的数据）
\echo '[创建] 为最近分区创建索引...'

DO $$
DECLARE
    part_name TEXT;
    idx_count INT := 0;
BEGIN
    -- 获取最近的30个分区，为其创建索引
    FOR part_name IN
        SELECT tablename 
        FROM pg_tables
        WHERE schemaname = 'public'
            AND tablename LIKE 'factor_values_%'
            AND tablename ~ '\d{8}$'  -- 匹配日期格式 YYYYMMDD
        ORDER BY tablename DESC
        LIMIT 30
    LOOP
        BEGIN
            -- 为每个分区创建日期索引
            EXECUTE format(
                'CREATE INDEX CONCURRENTLY IF NOT EXISTS %I ON %I ((timestamp::date)) WHERE timestamp IS NOT NULL',
                part_name || '_date_idx',
                part_name
            );
            idx_count := idx_count + 1;
        EXCEPTION WHEN OTHERS THEN
            RAISE WARNING '分区 % 索引创建失败: %', part_name, SQLERRM;
        END;
    END LOOP;
    
    RAISE NOTICE '✓ 为 % 个最近分区创建了日期索引', idx_count;
END $$;

\echo ''
\echo '✓ 索引创建完成'
\echo ''
\echo '说明:'
\echo '- timestamp::date 索引用于 GROUP BY (timestamp::date) 查询'
\echo '- 应该能将查询时间从 >10秒 降低到 1-2秒'
\echo '- 如果仍然很慢，可考虑创建物化视图存储可用日期'
\echo ''

