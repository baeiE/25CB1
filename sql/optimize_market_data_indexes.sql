-- 优化market_data表的查询索引
-- 解决查询卡死问题

-- 1. 创建复合索引（最常用的查询模式）
CREATE INDEX IF NOT EXISTS idx_market_data_symbol_type_date 
ON market_data(level2_symbol, level3_type, level1_date);

-- 2. 创建时间索引（用于时间范围查询）
CREATE INDEX IF NOT EXISTS idx_market_data_push_time 
ON market_data(push_time) 
WHERE push_time IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_market_data_trade_time 
ON market_data(trade_time) 
WHERE trade_time IS NOT NULL;

-- 3. 创建覆盖索引（包含常用查询字段）
CREATE INDEX IF NOT EXISTS idx_market_data_l1_covering 
ON market_data(level2_symbol, level3_type, level1_date, push_time, latest_price, volume, turnover)
WHERE level3_type = 'L1' AND latest_price IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_market_data_l2_covering 
ON market_data(level2_symbol, level3_type, level1_date, trade_time, trade_price, trade_quantity)
WHERE level3_type = 'L2' AND trade_price IS NOT NULL;

-- 4. 分析表统计信息（优化查询计划）
ANALYZE market_data;
ANALYZE order_book_detail;

-- 5. 检查索引使用情况
SELECT 
    schemaname,
    tablename,
    indexname,
    idx_scan as index_scans,
    idx_tup_read as tuples_read,
    idx_tup_fetch as tuples_fetched
FROM pg_stat_user_indexes
WHERE tablename IN ('market_data', 'order_book_detail')
ORDER BY tablename, indexname;

