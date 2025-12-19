# Module2 数据采集问题根本原因和修复

## 问题现象

虽然Module2显示通道已连接、正在接收和解析数据（L1=83条，L2=950条，L10=106条），但数据库只有占位记录（level4_seq=0，无价格数据），没有真实的行情数据。

## 根本原因

**批量写入器调用参数错误！**

### 错误的调用方式

在 `level_subscriber.py` 中：

```python
# ❌ 错误
self.batch_writer.add_data(result, 'L1')
```

### 正确的方法签名

在 `batch_writer_fixed.py` 中：

```python
def add_data(self, table_name: str, data: dict, data_type: str = None):
    """
    Args:
        table_name: 表名 ('market_data' 或 'order_book_detail')
        data: 数据字典
        data_type: 数据类型 ('L1', 'L2', 'L10')
    """
```

### 问题分析

- 错误调用传入的是 `(result, 'L1')`
- `result` 是一个包含 `{'type': 'L1', 'main_data': {...}, 'order_book': [...]}`  的字典
- 但方法期望的第一个参数是 `table_name` 字符串
- 导致 `table_name = result`（一个字典），`data = 'L1'`（一个字符串）
- 后续逻辑判断 `if table_name == 'market_data'` 永远为 False
- **数据被丢弃，没有写入数据库！**

## 修复方案

### 修复后的调用方式

#### L1数据

```python
# ✅ 正确
result = self.data_parser._parse_l1_data(data_str)
if result:
    # 写入主数据
    self.batch_writer.add_data('market_data', result['main_data'], 'L1')
    # 写入订单簿数据
    for order in result.get('order_book', []):
        self.batch_writer.add_data('order_book_detail', order)
```

#### L2数据

```python
# ✅ 正确
result = self.data_parser._parse_l2_data(data_str)
if result:
    trades = result.get('trades', [])
    for trade in trades:
        self.batch_writer.add_data('market_data', trade, 'L2')
```

#### L10数据

```python
# ✅ 正确
result = self.data_parser._parse_l10_data(data_str)
if result:
    # 写入主数据
    self.batch_writer.add_data('market_data', result['main_data'], 'L10')
    # 写入订单簿数据
    for order in result.get('order_book', []):
        self.batch_writer.add_data('order_book_detail', order)
```

## 修复文件

- `src/module2_jvquant/backend/level_subscriber.py` (第257, 269-271, 279-282行)

## 修复验证

### 修复前

```
数据库统计:
  标的           类型     总数     最大seq    有价格
  --------------------------------------------------
  113697.SH    L1     1      0        0        ← 只有占位记录
  113697.SH    L2     1      0        0
  113697.SH    L10    1      0        0
```

### 修复后

```
数据库统计:
  标的           类型     总数     最大seq    有价格     最新时间
  ------------------------------------------------------------------
  113697.SH    L1     5      5        5        11:25:34  ← 真实数据！
  113697.SH    L2     176    176      0        -
  113697.SH    L10    4      4        4        11:25:34  ← 真实数据！
  123166.SZ    L1     5      5        5        11:25:35  ← 真实数据！
  123166.SZ    L10    4      4        4        11:25:34  ← 真实数据！
```

### 批量写入器统计

```
修复前: L1写入=0, L2写入=0, L10写入=0  ← 没有真正写入
修复后: L1写入=10, L2写入=181, L10写入=8  ← 正在写入！
```

## 其他发现

### L2数据的价格字段

L2数据虽然有176条记录（max_seq=176），但 `latest_price` 都是NULL。这是正常的，因为L2表示逐笔成交，价格字段是 `trade_price` 而不是 `latest_price`。

### 调试日志的重要性

添加的调试日志帮助诊断问题：

```python
# data_parser.py
if next_seq <= 3:
    logger.info(f"[DEBUG] L1数据解析: {full_symbol} seq={next_seq} price={values[2]}")

# batch_writer_fixed.py  
logger.info(f"[DEBUG] 尝试写入L1数据: {len(data_list)}条")
```

## 总结

1. ✅ **问题根因**: 批量写入器调用参数顺序错误
2. ✅ **修复方案**: 修正参数顺序，正确传入 `(table_name, data, data_type)`
3. ✅ **验证结果**: 数据成功写入，L1/L10有真实价格数据
4. ✅ **Module5可用**: 现在可以用Module5可视化今天采集的数据

## Module2 和 Module5 已完全打通

访问：
- **Module2监控**: http://127.0.0.1:8002/
- **Module5可视化**: http://127.0.0.1:8005/

选择日期 **2025-10-24**，选择标的 **113697.SH** 或 **123166.SZ**，即可看到K线图和订单簿！

---

**修复完成时间**: 2025-10-24 11:26  
**关键文件**: `src/module2_jvquant/backend/level_subscriber.py`  
**bug类型**: 函数调用参数错误  
**严重程度**: 严重（导致数据完全无法写入）

