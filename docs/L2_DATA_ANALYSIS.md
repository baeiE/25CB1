# L2数据检查和调用逻辑分析

**分析时间**: 2025-11-22  
**状态**: ✅ 已完成

---

## 数据库检查结果

### 1. 数据统计

| 数据类型 | 记录数 | 日期范围 |
|---------|--------|---------|
| L2 | 4,370,717条 | 2025-09-30 ~ 2025-11-22 |
| L1 | 146,497条 | 2025-09-30 ~ 2025-11-22 |
| L10 | 177,266条 | 2025-09-30 ~ 2025-11-22 |

### 2. L2数据字段完整性

- ✅ `trade_time`: 4,365,359条（99.9%）
- ✅ `trade_price`: 4,365,359条（99.9%）
- ✅ `trade_quantity`: 4,365,359条（99.9%）
- ✅ 有效价格(>0): 4,365,359条（100%）

### 3. 2025-11-21的L2数据

| 标的 | L2数据条数 | trade_time | trade_price | 时间范围 |
|------|-----------|-----------|-------------|---------|
| 113575.SH | 68,411条 | 68,410 | 68,410 | 09:38:57 ~ 13:29:08 |
| 127070.SZ | 39,626条 | 39,625 | 39,625 | 09:36:42 ~ 13:29:09 |

### 4. 000001的数据检查

- ❌ L1数据: 0条
- ❌ L2数据: 0条
- ❌ L10数据: 0条

**结论**: `000001` 在 `2025-11-21` 确实没有任何数据。

---

## Module2写入逻辑检查

### 写入字段映射

**文件**: `src/module2_jvquant/backend/data_parser.py` (第495-504行)

```python
trade_data = {
    'level1_date': trade_date,
    'level2_symbol': full_symbol,
    'level3_type': 'L2',
    'level4_seq': next_seq,
    'trade_time': trade_time,        # ✅ 正确
    'trade_id': values[1],
    'trade_price': float(values[2]), # ✅ 正确
    'trade_quantity': int(values[3]) # ✅ 正确
}
```

**结论**: Module2写入逻辑正确，字段名匹配。

---

## Module5查询逻辑检查

### 查询SQL

**文件**: `src/module5_visualization/backend/db_manager.py` (第167-183行)

```sql
SELECT 
    COALESCE(
        trade_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai',
        TO_TIMESTAMP(level1_date::text || ' 09:30:00', 'YYYY-MM-DD HH24:MI:SS')
    ) as timestamp,
    trade_price as close,
    COALESCE(trade_quantity, 0) as volume
FROM market_data
WHERE level2_symbol = %s
AND level3_type = 'L2'
AND level1_date = %s::date
AND trade_price IS NOT NULL
AND trade_price > 0
ORDER BY timestamp
LIMIT %s
```

**字段映射**:
- ✅ `trade_time` → `timestamp` (正确)
- ✅ `trade_price` → `close` (正确)
- ✅ `trade_quantity` → `volume` (正确)

**结论**: Module5查询逻辑正确，字段名匹配。

---

## 测试结果

### 测试1: 查询有L2数据的标的 (113575.SH)
```
查询结果: 10 条数据
列名: ['close', 'volume']
索引: timestamp
前3条数据:
  2025-11-21 09:38:57+00:00, 242.23, 3
  2025-11-21 09:38:57+00:00, 242.23, 1
  2025-11-21 09:38:57+00:00, 242.23, 8
```

✅ **查询逻辑正确，能正确返回L2数据**

### 测试2: 查询没有L2数据的标的 (000001)
```
查询结果: 0 条数据
```

✅ **查询逻辑正确，正确返回空结果**

---

## 问题分析

### 问题1: 为什么000001没有数据？

**原因**: `000001` 在 `2025-11-21` 确实没有任何数据（L1、L2、L10都没有）。

**解决方法**:
1. 选择有数据的标的（如 `113575.SH` 或 `127070.SZ`）
2. 或者选择其他有数据的日期

### 问题2: Module5是否正确调用L2数据？

**结论**: ✅ Module5的调用逻辑完全正确。

1. **字段映射正确**: `trade_time` → `timestamp`, `trade_price` → `close`, `trade_quantity` → `volume`
2. **查询条件正确**: 使用 `level2_symbol`, `level3_type = 'L2'`, `level1_date`
3. **数据过滤正确**: 过滤 `trade_price IS NOT NULL AND trade_price > 0`
4. **时区处理正确**: 使用 `AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai'`

---

## 建议

1. **前端改进**: 在选择标的时，只显示有数据的标的
2. **错误提示**: 当选择的标的没有数据时，提示用户选择其他标的
3. **数据验证**: 在加载数据前，先检查该标的该日期是否有数据

---

**分析完成**: 2025-11-22  
**结论**: Module2写入逻辑和Module5查询逻辑都正确，问题在于选择的标的没有数据。






























































