# 数据库查询优化方案

**问题**: 查询market_data表时卡死，即使是少量数据也会卡死

---

## 一、问题分析

### 可能的原因

1. **索引不完整**
   - 现有索引：`idx_date_symbol(level1_date, level2_symbol)`
   - 但查询条件包含`level3_type`，索引可能不够优化

2. **查询顺序不优化**
   - 查询条件顺序与索引顺序不匹配
   - 应该先过滤`level2_symbol`和`level3_type`，再过滤日期

3. **数据量问题**
   - 即使单日数据，如果记录数很多（几万条），全表扫描会很慢

4. **查询超时未设置**
   - 没有设置`statement_timeout`，查询可能无限等待

---

## 二、优化方案

### 1. 创建优化索引

```sql
-- 复合索引（最常用的查询模式）
CREATE INDEX IF NOT EXISTS idx_market_data_symbol_type_date 
ON market_data(level2_symbol, level3_type, level1_date);

-- 覆盖索引（包含常用查询字段，避免回表）
CREATE INDEX IF NOT EXISTS idx_market_data_l1_covering 
ON market_data(level2_symbol, level3_type, level1_date, push_time, latest_price, volume, turnover)
WHERE level3_type = 'L1' AND latest_price IS NOT NULL;
```

### 2. 优化查询语句

**优化前**:
```sql
WHERE level2_symbol = %s
AND level3_type = 'L1'
AND level1_date >= %s::date
AND level1_date <= %s::date
```

**优化后**（单日查询优先）:
```sql
-- 单日查询：使用等值查询，更高效
WHERE level2_symbol = %s
AND level3_type = 'L1'
AND level1_date = %s::date

-- 跨日查询：使用范围查询
WHERE level2_symbol = %s
AND level3_type = 'L1'
AND level1_date >= %s::date
AND level1_date <= %s::date
```

### 3. 添加查询超时

```python
# 设置查询超时（30秒）
cursor.execute("SET statement_timeout = '30s'")
```

### 4. 分批查询

对于大数据量，使用分批查询：
- 按日期分批查询
- 每批限制记录数（如10000条）
- 合并结果

### 5. 使用LIMIT限制

即使有索引，也要添加LIMIT避免返回过多数据：
```sql
LIMIT 50000  -- L1数据
LIMIT 100000 -- L2数据
```

---

## 三、实施步骤

### 步骤1: 创建优化索引

执行 `sql/optimize_market_data_indexes.sql`

### 步骤2: 修改查询代码

1. 修改`db_manager.py`中的查询方法
2. 添加查询超时设置
3. 优化查询条件顺序
4. 单日查询优先使用等值查询

### 步骤3: 使用分批查询（可选）

对于大数据量场景，使用`OptimizedDatabaseManager`

---

## 四、验证方法

### 1. 检查索引

```sql
SELECT 
    indexname,
    indexdef
FROM pg_indexes
WHERE tablename = 'market_data'
AND indexname LIKE '%symbol%type%';
```

### 2. 分析查询计划

```sql
EXPLAIN ANALYZE
SELECT ...
FROM market_data
WHERE level2_symbol = '113575.SH'
AND level3_type = 'L1'
AND level1_date = '2025-11-21'::date;
```

应该看到：
- `Index Scan` 而不是 `Seq Scan`
- 使用我们创建的索引

### 3. 测试查询性能

```python
import time
start = time.time()
df = db_manager.load_l1_data(symbol, start_time, end_time)
elapsed = time.time() - start
print(f"查询耗时: {elapsed:.2f} 秒")
```

---

## 五、预期效果

- **查询时间**: 从几十秒/卡死 → 1-5秒
- **索引使用**: 从全表扫描 → 索引扫描
- **稳定性**: 添加超时保护，避免无限等待

---

**创建时间**: 2025-11-22  
**状态**: 待实施

