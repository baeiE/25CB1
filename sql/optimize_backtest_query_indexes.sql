-- 优化回测查询的索引
-- 用于提升历史回测的数据库查询性能

-- 1. 创建timestamp范围查询索引（用于日期范围查询）
CREATE INDEX IF NOT EXISTS idx_surge_predictions_timestamp_range 
ON surge_predictions(timestamp ASC, composite_score DESC);

-- 2. 创建composite_score过滤索引（如果不存在）
CREATE INDEX IF NOT EXISTS idx_surge_predictions_composite_score 
ON surge_predictions(composite_score DESC, timestamp ASC);

-- 3. 创建组合索引（timestamp范围 + composite_score过滤 + signal_type过滤）
CREATE INDEX IF NOT EXISTS idx_surge_predictions_query_optimized 
ON surge_predictions(timestamp ASC, composite_score DESC, signal_type);

-- 4. 分析表以更新统计信息（帮助查询优化器选择最佳索引）
ANALYZE surge_predictions;

-- 5. 显示索引信息
SELECT 
    indexname,
    indexdef
FROM pg_indexes
WHERE tablename = 'surge_predictions'
ORDER BY indexname;

