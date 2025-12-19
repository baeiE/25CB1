-- 添加缺失的字段到 surge_predictions 表
-- 用于修复 "字段 composite_score 不存在" 错误

DO $$ 
BEGIN
    -- 添加 composite_score 字段
    BEGIN
        ALTER TABLE surge_predictions 
        ADD COLUMN IF NOT EXISTS composite_score DECIMAL(10,4);
        RAISE NOTICE 'Added column composite_score';
    EXCEPTION WHEN duplicate_column THEN 
        RAISE NOTICE 'Column composite_score already exists';
    END;
    
    -- 添加 score_breakdown 字段
    BEGIN
        ALTER TABLE surge_predictions 
        ADD COLUMN IF NOT EXISTS score_breakdown JSONB;
        RAISE NOTICE 'Added column score_breakdown';
    EXCEPTION WHEN duplicate_column THEN 
        RAISE NOTICE 'Column score_breakdown already exists';
    END;
    
    -- 创建索引（如果不存在）
    IF NOT EXISTS (
        SELECT 1 FROM pg_indexes 
        WHERE indexname = 'idx_composite_score'
    ) THEN
        CREATE INDEX idx_composite_score 
        ON surge_predictions(composite_score DESC, timestamp DESC);
        RAISE NOTICE 'Created index idx_composite_score';
    ELSE
        RAISE NOTICE 'Index idx_composite_score already exists';
    END IF;
END $$;

-- 为现有数据填充默认值（基于 signal_strength）
UPDATE surge_predictions 
SET composite_score = signal_strength * 100
WHERE composite_score IS NULL 
  AND signal_strength IS NOT NULL;

-- 显示结果
SELECT 
    COUNT(*) as total_records,
    COUNT(composite_score) as records_with_score,
    COUNT(*) - COUNT(composite_score) as records_without_score
FROM surge_predictions;

-- 完成提示
DO $$
BEGIN
    RAISE NOTICE '=================================';
    RAISE NOTICE 'Migration completed successfully!';
    RAISE NOTICE '=================================';
END $$;

