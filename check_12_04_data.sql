-- 快速检查12.04的数据和物化视图状态

-- 1. 检查12.04是否有数据
SELECT 
    COUNT(*) as total_records,
    COUNT(DISTINCT level2_symbol) as symbol_count,
    MIN(level1_date) as min_date,
    MAX(level1_date) as max_date
FROM market_data 
WHERE level1_date = '2024-12-04'::date;

-- 2. 检查物化视图是否存在
SELECT EXISTS (
    SELECT 1 FROM pg_matviews 
    WHERE matviewname = 'mv_market_data_dates'
) as view_exists;

-- 3. 如果物化视图存在，检查12.04是否在其中
SELECT trade_date 
FROM mv_market_data_dates 
WHERE trade_date = '2024-12-04';

-- 4. 查看物化视图中的日期数量
SELECT COUNT(*) as date_count FROM mv_market_data_dates;

-- 5. 直接查询market_data表的所有日期（前50个）
SELECT DISTINCT level1_date as trade_date
FROM market_data
WHERE level1_date IS NOT NULL
ORDER BY level1_date DESC
LIMIT 50;

