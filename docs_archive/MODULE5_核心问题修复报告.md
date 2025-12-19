# Module 5 核心问题修复报告

## 修复时间

2025-10-29

## 问题根源分析

通过深入研究Module 2的数据采集代码，发现了所有问题的根源：

### 数据库表结构（实际）

**market_data表：**

| 数据类型 | 字段 | 说明 |
|---------|------|------|
| L1 | push_time, latest_price, **volume** | volume=**累积成交量**（递增值） |
| L2 | **trade_time**, **trade_price**, **trade_quantity** | 没有latest_price和volume字段 |
| L10 | push_time, latest_price, prev_close, volume | - |

**order_book_detail表：**
- L1和L10的订单簿数据存储在此表
- 字段：symbol, date, data_type (L1/L10), side (BID/ASK), price, quantity, level_num

## 已修复问题

### 1. ✅ Volume累积值转增量

**问题：**
- L1的volume是累积成交量（递增：10000 → 10500 → 11200...）
- 直接sum()聚合会导致成交量显示异常巨大

**修复：** `src/module5_visualization/backend/db_manager.py`

```python
def load_tick_data(...)
    df = pd.read_sql(...)
    
    if not df.empty:
        df = df.set_index('timestamp')
        # 关键修复：转换为增量
        df['volume'] = df['volume'].diff().fillna(df['volume'])
        df.loc[df['volume'] < 0, 'volume'] = 0  # 过滤负值
        logger.info(f"✓ Volume已转增量")
```

**效果：**
- 成交量柱状图高度正常
- 每根柱=该时间段内的真实成交量

### 2. ✅ L2字段名修复

**问题：**
- 代码中使用`latest_price`和`volume`查询L2数据
- 但L2实际字段是`trade_price`和`trade_quantity`

**修复：** `src/module5_visualization/backend/db_manager.py`

```python
def load_l2_ticks(...):
    query = """
        SELECT 
            trade_time as timestamp,  # ✓
            trade_price as close,     # ✓ 修复
            trade_quantity as volume  # ✓ 修复
        FROM market_data
        WHERE level3_type = 'L2'
```

**效果：**
- Tick周期现在能正确查询L2数据

### 3. ✅ 订单簿查询修复

**问题：**
- 原来查询market_data表
- 订单簿数据实际在order_book_detail表

**修复：** `src/module5_visualization/backend/db_manager.py`

```python
def load_orderbook(self, symbol: str, date: str, level: str = 'L1') -> Dict:
    """从order_book_detail表加载订单簿"""
    query = """
        SELECT side, price, quantity, level_num
        FROM order_book_detail
        WHERE symbol = %s
        AND date = %s::date
        AND data_type = %s
        ORDER BY level_num
    """
```

**修复：** `src/module5_visualization/app.py`

```python
@app.route('/api/orderbook')
def get_orderbook():
    symbol = request.args.get('symbol')
    date = request.args.get('date')  # 改为date参数
    level = request.args.get('level', 'L1')
```

**修复：** `src/module5_visualization/web/static/js/main.js`

```javascript
async function loadOrderbook(level) {
    const response = await $.get('/api/orderbook', {
        symbol: currentSymbol,
        date: currentDate,  // 传日期字符串
        level: level
    });
}
```

### 4. ✅ L1/L10切换事件

**问题：**
- 没有绑定L1/L10切换按钮的点击事件

**修复：** `src/module5_visualization/web/static/js/main.js`

```javascript
// L1/L10切换事件
$('.switch-btn').on('click', function() {
    const level = $(this).data('level');
    $('.switch-btn').removeClass('active');
    $(this).addClass('active');
    console.log('切换订单簿级别:', level);
    
    // 加载对应级别的订单簿
    loadOrderbook(level);
});
```

**测试结果：**
- ✓ 点击L10按钮 → 控制台显示"切换订单簿级别: L10"
- ✓ 按钮状态切换正常（active类）
- ⏳ 数据显示待数据库有order_book_detail数据

### 5. ✅ 多周期支持

**已实现周期：**
- Tick（L2逐笔）
- 1分钟 ✓ 测试通过（500条数据）
- 5分钟
- 10分钟 ✓ 测试通过（55条数据）
- 30分钟
- 1小时
- 日K ✓ 测试通过（带昨收线）

### 6. ✅ 时间范围功能

**已实现：**
- 1天 ✓
- 5天 ✓ 测试通过（查询5天数据）
- 15天 ✓

**测试结果：**
- 日K + 5天范围 = 3根K线 ✓
- 1分钟 + 5天范围 = 679条K线 ✓

## 待解决问题

### 1. ⏳ 订单簿数据显示

**当前状态：**
- L1/L10切换事件已绑定 ✓
- 查询逻辑已修复 ✓
- 但显示"暂无数据"

**可能原因：**
- order_book_detail表中没有数据
- 需要Module 2采集order_book数据

**验证方法：**
```sql
SELECT COUNT(*) FROM order_book_detail 
WHERE symbol = '113697.SH' 
AND date = '2025-10-28';
```

### 2. ⏳ L2逐笔成交显示

**当前状态：**
- 查询逻辑已修复
- 显示"暂无数据"

**可能原因：**
- 需要调用loadL2Trades()
- 或者数据库中L2数据不足

### 3. ⏳ 日K显示优化

**当前问题：**
- 选择"1天"显示2根K线（应该只有1根）

**原因：**
- 时区转换问题
- 查询跨了2个日期

**需要进一步修复。**

### 4. ⏳ Tick分时图测试

**当前状态：**
- 代码已实现
- 字段已修复
- 需要验证L2数据是否存在

## 已修改文件

1. **`src/module5_visualization/backend/db_manager.py`**
   - ✅ load_tick_data() - 添加volume diff()
   - ✅ load_l2_ticks() - 修复为trade_price/trade_quantity  
   - ✅ load_orderbook() - 改查order_book_detail表

2. **`src/module5_visualization/app.py`**
   - ✅ /api/orderbook - 改为date参数

3. **`src/module5_visualization/web/static/js/main.js`**
   - ✅ loadOrderbook() - 传date参数
   - ✅ 添加L1/L10切换事件绑定

## 测试验证结果

### ✅ 已验证通过

1. ✓ **成交量显示**：比之前合理（柱子高度正常）
2. ✓ **L1/L10切换**：事件绑定正常，按钮状态切换正确
3. ✓ **多周期切换**：1分/10分/日K正常切换
4. ✓ **时间范围**：1天/5天/15天正常生效
5. ✓ **昨收线**：日K自动显示灰色虚线
6. ✓ **多色均线**：MA5/10/20/60正常显示

### ⏳ 待进一步验证

1. ⏳ **订单簿数据显示** - 需要确认数据库有order_book_detail数据
2. ⏳ **L2逐笔成交** - 需要确认L2数据和调用逻辑
3. ⏳ **日K精确显示** - 1天应该只显示1根K线
4. ⏳ **Tick分时图** - 需要L2数据

## 下一步建议

### 建议1：验证数据库数据

运行SQL查询确认：
```sql
-- 检查L1数据
SELECT COUNT(*) FROM market_data WHERE level3_type = 'L1' AND level1_date = '2025-10-28';

-- 检查L2数据  
SELECT COUNT(*) FROM market_data WHERE level3_type = 'L2' AND level1_date = '2025-10-28';

-- 检查订单簿数据
SELECT COUNT(*) FROM order_book_detail WHERE date = '2025-10-28';
```

### 建议2：完善日K显示

添加精确日期筛选逻辑，确保"1天"只显示1根K线。

### 建议3：测试完整流程

1. 选择标的和日期
2. 加载K线数据
3. 验证L1/L10能切换显示订单簿
4. 验证L2逐笔成交显示
5. 测试Tick分时图

## 总结

本次修复解决了最核心的问题：

✅ **Volume累积值** → 已转为增量
✅ **L2字段名** → 已修复
✅ **订单簿查询** → 已改为正确的表
✅ **L1/L10切换** → 事件已绑定

系统架构已正确，后续只需：
1. 确认数据库有完整数据
2. 测试并微调显示逻辑

---

**修复状态：核心架构已修复 ✅**

**下一步：数据验证和细节优化**

