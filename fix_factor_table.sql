-- 修复 factor_values 表结构
-- 添加 calculation_method 字段

ALTER TABLE factor_values 
ADD COLUMN IF NOT EXISTS calculation_method VARCHAR(20) DEFAULT 'batch';

-- 验证字段已添加
SELECT column_name, data_type, column_default
FROM information_schema.columns 
WHERE table_name = 'factor_values' AND column_name = 'calculation_method';

