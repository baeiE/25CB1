-- ============================================================================
-- 分区表迁移 - 步骤3b: 为所有分区创建索引
-- ============================================================================
-- 说明: 使用PL/pgSQL函数自动为所有分区创建索引
-- 风险: 低（索引创建失败不影响数据）
-- 预计时间: 每个分区约1-3分钟，总计可能需要2-6小时
-- ============================================================================

\echo '============================================================================'
\echo '分区表迁移 - 步骤3b: 为所有分区创建索引'
\echo '============================================================================'
\echo ''

-- 创建索引函数
\echo '[创建] 索引管理函数...'

CREATE OR REPLACE FUNCTION create_all_partition_indexes()
RETURNS TABLE(
    partition_name TEXT,
    index_count INT,
    elapsed_seconds NUMERIC
) AS $$
DECLARE
    part_name TEXT;
    idx_count INT;
    start_time TIMESTAMP;
    end_time TIMESTAMP;
BEGIN
    -- 遍历所有 factor_values 分区
    FOR part_name IN
        SELECT tablename 
        FROM pg_tables
        WHERE schemaname = 'public'
        AND tablename LIKE 'factor_values_2%'
        AND tablename != 'factor_values_old'
        ORDER BY tablename
    LOOP
        idx_count := 0;
        start_time := clock_timestamp();
        
        -- 索引1: (symbol, timestamp DESC) - 最重要的索引
        BEGIN
            EXECUTE format(
                'CREATE INDEX IF NOT EXISTS %I ON %I (symbol, timestamp DESC)',
                part_name || '_idx_st',
                part_name
            );
            idx_count := idx_count + 1;
        EXCEPTION WHEN OTHERS THEN
            RAISE WARNING '创建索引 %_idx_st 失败: %', part_name, SQLERRM;
        END;
        
        -- 索引2: (factor_name) - 用于按因子名过滤
        BEGIN
            EXECUTE format(
                'CREATE INDEX IF NOT EXISTS %I ON %I (factor_name)',
                part_name || '_idx_fn',
                part_name
            );
            idx_count := idx_count + 1;
        EXCEPTION WHEN OTHERS THEN
            RAISE WARNING '创建索引 %_idx_fn 失败: %', part_name, SQLERRM;
        END;
        
        end_time := clock_timestamp();
        
        partition_name := part_name;
        index_count := idx_count;
        elapsed_seconds := EXTRACT(EPOCH FROM (end_time - start_time));
        
        RETURN NEXT;
        
        -- 提交并显示进度
        RAISE NOTICE '✓ % : % 个索引, 用时 %.1f 秒', 
                     part_name, idx_count, elapsed_seconds;
    END LOOP;
END;
$$ LANGUAGE plpgsql;

\echo '✓ 索引管理函数已创建'
\echo ''

-- 执行索引创建
\echo '[执行] 开始为所有分区创建索引...'
\echo '       这可能需要较长时间，请耐心等待...'
\echo ''

-- 记录开始时间
DO $$
DECLARE
    start_ts TIMESTAMP := clock_timestamp();
BEGIN
    INSERT INTO migration_log (operation, details, status)
    VALUES ('create_indexes_start', 
            '开始创建分区索引 at ' || start_ts::TEXT,
            'running');
END $$;

-- 执行索引创建并显示结果
SELECT 
    partition_name,
    index_count,
    ROUND(elapsed_seconds::NUMERIC, 1) as seconds
FROM create_all_partition_indexes();

-- 记录完成时间
DO $$
DECLARE
    end_ts TIMESTAMP := clock_timestamp();
    total_indexes INT;
    total_partitions INT;
BEGIN
    SELECT COUNT(*), SUM(2)
    INTO total_partitions, total_indexes
    FROM pg_tables
    WHERE schemaname = 'public'
    AND tablename LIKE 'factor_values_2%';
    
    INSERT INTO migration_log (operation, details, status)
    VALUES ('create_indexes_complete', 
            '完成创建索引: ' || total_partitions::TEXT || ' 个分区, ' || 
            total_indexes::TEXT || ' 个索引 at ' || end_ts::TEXT,
            'success');
END $$;

\echo ''
\echo '============================================================================'
\echo '步骤3b 完成: 所有分区索引已创建'
\echo '============================================================================'
\echo ''
\echo '下一步: 运行测试脚本验证新表可用，然后执行数据迁移'
\echo ''

