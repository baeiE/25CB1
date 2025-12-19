-- ============================================================================
-- 分区表迁移 - 步骤1: 备份现有表
-- ============================================================================
-- 说明: 将 factor_values 重命名为 factor_values_old 作为备份
-- 风险: 低（仅重命名，不删除数据）
-- 可回滚: 是（重命名回来即可）
-- ============================================================================

\echo '============================================================================'
\echo '分区表迁移 - 步骤1: 备份现有表'
\echo '============================================================================'
\echo ''

-- 检查表是否存在
\echo '[检查] 验证 factor_values 表存在...'
SELECT 
    CASE 
        WHEN EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'factor_values')
        THEN '✓ factor_values 表存在'
        ELSE '✗ 错误: factor_values 表不存在！'
    END as status;

-- 显示当前表统计
\echo ''
\echo '[统计] 当前表信息:'
SELECT 
    COUNT(*) as total_rows,
    COUNT(DISTINCT symbol) as symbols,
    COUNT(DISTINCT factor_name) as factors,
    MIN(timestamp) as min_time,
    MAX(timestamp) as max_time,
    pg_size_pretty(pg_total_relation_size('factor_values')) as table_size
FROM factor_values;

-- 检查是否已经备份过
\echo ''
\echo '[检查] 是否已存在备份表...'
SELECT 
    CASE 
        WHEN EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'factor_values_old')
        THEN '⚠ 警告: factor_values_old 已存在，请先处理'
        ELSE '✓ 可以继续备份'
    END as backup_status;

-- 如果已存在 factor_values_old，需要先删除或重命名
-- 这里选择重命名为带时间戳的表名
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'factor_values_old') THEN
        EXECUTE 'ALTER TABLE factor_values_old RENAME TO factor_values_old_' || 
                TO_CHAR(NOW(), 'YYYYMMDD_HH24MISS');
        RAISE NOTICE '已将旧的备份表重命名为 factor_values_old_%', 
                     TO_CHAR(NOW(), 'YYYYMMDD_HH24MISS');
    END IF;
END $$;

-- 创建迁移日志表
\echo ''
\echo '[创建] 迁移日志表...'
CREATE TABLE IF NOT EXISTS migration_log (
    id SERIAL PRIMARY KEY,
    operation VARCHAR(50) NOT NULL,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    details TEXT,
    status VARCHAR(20) DEFAULT 'success'
);

\echo '✓ 迁移日志表已创建'

-- 重命名表
\echo ''
\echo '[执行] 重命名 factor_values 为 factor_values_old...'
ALTER TABLE factor_values RENAME TO factor_values_old;

\echo '✓ 表已重命名'

-- 记录备份操作
INSERT INTO migration_log (operation, details)
SELECT 
    'backup',
    'Renamed factor_values to factor_values_old. Rows: ' || COUNT(*)::TEXT ||
    ', Date range: ' || MIN(timestamp)::TEXT || ' to ' || MAX(timestamp)::TEXT
FROM factor_values_old;

-- 验证备份
\echo ''
\echo '[验证] 备份表验证:'
SELECT 
    COUNT(*) as rows_in_backup,
    pg_size_pretty(pg_total_relation_size('factor_values_old')) as backup_size
FROM factor_values_old;

-- 检查原表名是否已释放
\echo ''
\echo '[验证] 原表名是否可用:'
SELECT 
    CASE 
        WHEN NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'factor_values')
        THEN '✓ factor_values 表名已可用于创建新分区表'
        ELSE '✗ 错误: factor_values 表名仍被占用！'
    END as name_available;

\echo ''
\echo '============================================================================'
\echo '步骤1 完成: 备份已创建'
\echo '============================================================================'
\echo ''
\echo '下一步: 执行 partition_step2_create_structure.sql'
\echo ''

