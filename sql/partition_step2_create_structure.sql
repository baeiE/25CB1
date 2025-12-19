-- ============================================================================
-- 分区表迁移 - 步骤2: 创建分区主表结构
-- ============================================================================
-- 说明: 创建按日期分区的 factor_values 主表（仅结构，不含数据）
-- 风险: 低（只创建结构）
-- 前置条件: 步骤1已完成（factor_values 已重命名为 factor_values_old）
-- ============================================================================

\echo '============================================================================'
\echo '分区表迁移 - 步骤2: 创建分区主表结构'
\echo '============================================================================'
\echo ''

-- 验证前置条件
\echo '[检查] 验证 factor_values_old 存在...'
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'factor_values_old') THEN
        RAISE EXCEPTION 'factor_values_old 表不存在！请先执行步骤1';
    END IF;
END $$;
\echo '✓ factor_values_old 存在'

\echo '[检查] 验证 factor_values 不存在...'
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'factor_values' AND table_type = 'BASE TABLE') THEN
        RAISE EXCEPTION 'factor_values 表已存在！请先删除或重命名';
    END IF;
END $$;
\echo '✓ factor_values 表名可用'

-- 创建ID序列（分区表不能使用SERIAL）
\echo ''
\echo '[创建] ID序列...'
CREATE SEQUENCE IF NOT EXISTS factor_values_id_seq;
\echo '✓ 序列已创建'

-- 创建分区主表
\echo ''
\echo '[创建] 分区主表 factor_values (PARTITION BY RANGE timestamp)...'
CREATE TABLE factor_values (
    id BIGINT NOT NULL DEFAULT nextval('factor_values_id_seq'),
    symbol VARCHAR(20) NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    factor_name VARCHAR(50) NOT NULL,
    factor_value DOUBLE PRECISION,
    factor_category VARCHAR(20),
    calculation_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (timestamp, symbol, factor_name)  -- 主键必须包含分区键
) PARTITION BY RANGE (timestamp);

\echo '✓ 分区主表已创建'

-- 添加表注释
COMMENT ON TABLE factor_values IS '因子值表（按日期分区）- 迁移于 ' || NOW()::TEXT;
COMMENT ON COLUMN factor_values.timestamp IS '时间戳（分区键）';
COMMENT ON COLUMN factor_values.symbol IS '标的代码';
COMMENT ON COLUMN factor_values.factor_name IS '因子名称';

-- 记录操作
INSERT INTO migration_log (operation, details)
VALUES ('create_structure', 'Created partitioned table factor_values');

-- 验证表结构
\echo ''
\echo '[验证] 表结构:'
\d factor_values

\echo ''
\echo '============================================================================'
\echo '步骤2 完成: 分区主表已创建'
\echo '============================================================================'
\echo ''
\echo '下一步: 执行 partition_step3_create_partitions.sql'
\echo '       或运行 generate_partitions.py 自动生成分区创建SQL'
\echo ''

