# Module2 层级结构检查结果

## 检查时间
2025-10-24

## 检查结果

### ✅ 层级结构完全正确

数据库中的记录按照正确的4层结构存储：

```
level1_date     (日期层)      例如: 2025-10-24
  └─ level2_symbol  (标的层)      例如: 113697.SH
      └─ level3_type    (类型层)      例如: L1, L2, L10, INFO
          └─ level4_seq     (序号层)      例如: 0, 1, 2, 3...
```

### 📊 当前数据库状态

```
INFO :   2 条  (订阅标的信息)
L1   :   2 条  (level4_seq = 0, 占位记录)
L2   :   2 条  (level4_seq = 0, 占位记录)
L10  :   2 条  (level4_seq = 0, 占位记录)
```

### 🔍 详细说明

#### 1. INFO 记录（正常）
- 由 Module1 创建
- 包含标的基本信息：symbol_name, hot_value
- level4_seq = 0
- 用途：标的订阅配置

#### 2. L1/L2/L10 记录（占位记录）
- 由 Module1 创建订阅时生成
- level4_seq = 0
- **只有层级字段，无价格数据** ← 这是正常的
- 用途：标记该标的订阅了哪些级别

#### 3. 真正的行情数据
- 由 Module2 实时采集
- **level4_seq > 0** ← 关键区别
- 包含完整的价格数据
- 字段示例：
  - L1: `push_time`, `latest_price`, `change_rate`, `turnover`, `volume`
  - L2: `trade_time`, `trade_price`, `trade_quantity`
  - L10: `push_time`, bid/ask 10档数据

## 为什么当前看到的数据没有价格？

**原因**: 你看到的 `level4_seq=0` 的记录是**占位记录**，不是真正的行情数据。

**真正的行情数据特征**:
- `level4_seq > 0` （序号递增）
- 包含完整的价格数据字段
- 由 Module2 实时写入

## 如何获取真正的行情数据？

### 前提条件
1. ✅ Module2 服务运行中
2. ✅ 点击"启动采集"
3. ✅ 在交易时间内（9:30-15:00）
4. ⏰ 等待数据采集（建议5-10分钟）

### 验证查询

```sql
-- 查询真正的L1行情数据（有价格）
SELECT 
    level1_date,
    level2_symbol,
    level3_type,
    level4_seq,
    push_time,
    latest_price,
    change_rate,
    volume
FROM market_data
WHERE level1_date = CURRENT_DATE
  AND level3_type = 'L1'
  AND level4_seq > 0  -- 关键：排除占位记录
  AND latest_price IS NOT NULL  -- 关键：有价格数据
ORDER BY level4_seq DESC
LIMIT 10;
```

### 预期结果（采集一段时间后）

```
 level1_date | level2_symbol | level3_type | level4_seq | latest_price
-------------+---------------+-------------+------------+--------------
 2025-10-24  | 113697.SH     | L1          |     150    |    166.069
 2025-10-24  | 113697.SH     | L1          |     149    |    166.088
 2025-10-24  | 113697.SH     | L1          |     148    |    166.108
 2025-10-24  | 123166.SZ     | L1          |     145    |    125.340
 ...
```

## 数据解析器验证

已验证 `data_parser.py` 的 `_parse_l1_data()` 方法：

✅ **正确解析**以下字段：
- `level1_date`: 交易日期
- `level2_symbol`: 完整标的代码（如 113697.SH）
- `level3_type`: 'L1'
- `level4_seq`: 自动递增序号
- `push_time`: 推送时间
- `symbol_name`: 标的名称
- `latest_price`: 最新价格 ✓
- `change_rate`: 涨幅 ✓
- `turnover`: 成交额 ✓
- `volume`: 成交量 ✓
- `order_book`: 买卖5档数据 ✓

✅ **L2/L10 解析器**同样正确

## 批量写入器验证

已确认 `batch_writer` 会将解析器返回的所有字段写入数据库。

## 当前状态总结

| 项目 | 状态 | 说明 |
|------|------|------|
| 层级结构 | ✅ 正确 | 4层结构完全符合设计 |
| 数据解析 | ✅ 正确 | 解析器返回完整字段 |
| 数据写入 | ✅ 正确 | 批量写入器正常工作 |
| 当前数据 | ⚠️ 占位记录 | `level4_seq=0`，无价格数据 |
| 实时数据 | ⏰ 待采集 | 需要在交易时间启动采集 |

## 下一步

1. **确认当前时间**
   - 是否在交易时间内（9:30-15:00）？
   - 如果不是，需要等到下一个交易时段

2. **启动采集**
   - 访问 http://127.0.0.1:8002/
   - 点击"启动采集"按钮
   - 观察通道状态

3. **等待数据**
   - L1: 几秒钟后应该有数据
   - L2: 几秒钟后应该有数据
   - L10: 可能需要几分钟

4. **验证数据**
   ```sql
   SELECT COUNT(*) 
   FROM market_data 
   WHERE level1_date = CURRENT_DATE 
     AND level3_type = 'L1' 
     AND level4_seq > 0;
   ```
   
   如果返回 > 0，说明实时数据采集成功！

## 结论

✅ **层级结构完全正确**，不需要修改任何代码！

⏰ 只需要在交易时间启动采集，等待实时数据写入即可。

---

**检查完成时间**: 2025-10-24 11:30:00

