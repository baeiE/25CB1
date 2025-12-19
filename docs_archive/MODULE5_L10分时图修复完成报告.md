# MODULE5 L10分时图修复完成报告

## 修复时间
2025-11-02

## 修复内容

### 1. ✅ 修复L10分时图鼠标悬停事件

**问题**：原来的鼠标事件监听只针对 `candlestick` 类型，L10分时图使用 `line` 类型无法触发事件。

**修复位置**：`src/module5_visualization/web/static/js/echarts-manager.js`

**修复内容**：
- 将 `mouseover` 事件监听改为通用方式，支持所有 `series` 类型
- 根据图表模式（`isL10Timeline`）触发不同的自定义事件
- 移除了 `formatL10TimelineTooltip` 中重复的事件触发代码

```javascript
// 修复后的代码
this.chart.on('mouseover', (params) => {
    if (params.componentType === 'series') {
        const dataIndex = params.dataIndex;
        if (this.rawData && this.rawData[dataIndex]) {
            const data = this.rawData[dataIndex];
            
            // 根据图表类型触发不同事件
            if (this.isL10Timeline) {
                $(document).trigger('chart:hover:l10', {...});
            } else {
                $(document).trigger('chart:hover', {...});
            }
        }
    }
});
```

### 2. ✅ 优化L10订单簿加载逻辑

**问题**：每次鼠标移动都会触发API请求，导致频繁的网络请求和数据库查询。

**修复位置**：`src/module5_visualization/web/static/js/main.js`

**修复内容**：
- 添加防抖变量 `l10HoverDebounceTimer`
- 使用200ms防抖机制，避免频繁请求
- 移除了不必要的 `isHoveringChart` 限制

```javascript
// 防抖优化后的代码
$(document).on('chart:hover:l10', function(e, data) {
    if (l10HoverDebounceTimer) {
        clearTimeout(l10HoverDebounceTimer);
    }
    
    l10HoverDebounceTimer = setTimeout(() => {
        isHoveringChart = true;
        loadL10SnapshotAtTime(data.time);
    }, 200);
});
```

### 3. ✅ 添加数据诊断API

**新增位置**：`src/module5_visualization/app.py`

**API端点**：`GET /api/debug/tick-data?symbol=xxx&date=yyyy-mm-dd`

**功能**：诊断L2和L10数据的完整性

**返回数据**：
```json
{
    "success": true,
    "data": {
        "L2": {
            "total_count": 1234,
            "unique_times": 1234,
            "first_time": "2025-11-02 09:30:01",
            "last_time": "2025-11-02 15:00:00",
            "null_prices": 0,
            "null_volumes": 0
        },
        "L10": {
            "total_count": 5678,
            "first_time": "2025-11-02 09:30:01",
            "last_time": "2025-11-02 15:00:00"
        }
    }
}
```

### 4. ✅ 增强L2 Tick数据加载日志

**修复位置**：`src/module5_visualization/backend/db_manager.py`

**改进内容**：
- 添加查询参数日志输出
- 显示实际查询到的数据时间范围
- 当查询结果为空时，额外诊断该标的是否有任何数据
- 便于快速定位是查询问题还是数据问题

## 测试步骤

### 步骤1：启动MODULE5

```bash
cd D:\25CB1
python src/module5_visualization/app.py
```

### 步骤2：访问页面

打开浏览器访问：http://127.0.0.1:8005/

### 步骤3：测试L10分时图悬停功能

1. 选择日期和标的（例如：`128130.SZ`）
2. 点击"分时"周期按钮
3. 点击"加载数据"按钮
4. 鼠标悬停在分时图上，观察右侧面板：
   - ✅ L10十档订单簿应该实时更新
   - ✅ L2逐笔成交应该显示该时间点附近的成交数据
   - ✅ 数据更新应该有200ms防抖，不会过于频繁

### 步骤4：诊断Tick数据

#### 方法A：使用诊断API

在浏览器中访问：
```
http://127.0.0.1:8005/api/debug/tick-data?symbol=128130.SZ&date=2025-11-02
```

查看返回的统计信息，判断：
- L2数据是否存在
- 数据量是否合理（一天通常有数千到数万条）
- 是否有空值字段

#### 方法B：查看后端日志

在MODULE5启动的控制台中，查看日志输出：
```
查询L2 tick数据: symbol=128130.SZ, date_range=2025-11-02 ~ 2025-11-02, limit=10000
✓ 加载 128130.SZ L2 tick数据: 8765 条 (时间范围: 2025-11-02 09:30:01 ~ 2025-11-02 14:59:58)
```

如果日志显示：
```
⚠ 未找到 128130.SZ 的L2 tick数据
诊断: 该标的该日期共有 0 条数据（所有类型）
```
说明是MODULE2没有采集到数据。

#### 方法C：直接查询数据库

```sql
-- 查询L2数据统计
SELECT 
    level2_symbol,
    level1_date,
    COUNT(*) as count,
    MIN(trade_time) as first_time,
    MAX(trade_time) as last_time
FROM market_data
WHERE level3_type = 'L2'
AND level1_date = '2025-11-02'
GROUP BY level2_symbol, level1_date
ORDER BY count DESC;
```

## Tick数据不全的可能原因

### 原因1：MODULE2没有采集L2数据

**检查方法**：
1. 查看MODULE2是否正在运行
2. 查看MODULE2的配置是否启用了L2通道
3. 查看MODULE2的日志是否有L2数据解析和写入记录

**解决方法**：
- 确保MODULE2配置文件中 `jvquant.channels.L2.enabled: true`
- 重启MODULE2，确保L2通道正常运行

### 原因2：数据库写入问题

**检查方法**：
查看MODULE2日志中是否有类似错误：
```
[L2] Parse error: ...
[L2] Message processing error: ...
```

**解决方法**：
- 检查数据库连接是否正常
- 检查批量写入器是否正常工作
- 查看数据库磁盘空间是否充足

### 原因3：时区问题

**检查方法**：
L2数据的 `trade_time` 字段可能存储为UTC时间，查询时需要转换：
```sql
SELECT 
    trade_time,
    trade_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai' as shanghai_time
FROM market_data
WHERE level3_type = 'L2'
LIMIT 10;
```

**解决方法**：
- MODULE5已经在查询中处理了时区转换
- 确保MODULE2写入时使用正确的时区

### 原因4：数据过滤条件太严格

**当前查询条件**：
```sql
AND trade_price IS NOT NULL
```

**检查方法**：
去掉 `IS NOT NULL` 条件，看是否能查到更多数据

**解决方法**：
如果确实存在大量 `trade_price` 为 NULL 的记录，需要检查MODULE2的解析逻辑

## 预期效果

修复完成后：

1. ✅ **L10分时图悬停功能正常**
   - 鼠标移动到图表任意点，右侧L10十档实时更新
   - 显示对应时间点前后30秒的L2成交数据
   - 200ms防抖，流畅不卡顿

2. ✅ **Tick数据诊断完善**
   - 可通过API快速诊断数据完整性
   - 日志输出详细，便于排查问题
   - 能够区分是查询问题还是数据源问题

3. ✅ **代码质量提升**
   - 事件监听更加通用，支持多种图表类型
   - 防抖优化，减少不必要的请求
   - 日志完善，便于维护和调试

## 后续建议

1. **如果Tick数据仍然不全**，建议：
   - 运行诊断API确认数据库中的数据量
   - 检查MODULE2的L2通道是否正常工作
   - 查看MODULE2日志确认数据采集和解析是否成功

2. **性能优化建议**：
   - 如果L10快照查询较慢，可以考虑添加索引
   - 可以在前端增加加载指示器，提升用户体验

3. **功能扩展建议**：
   - 可以添加点击固定功能，点击某个点后锁定显示该时间点数据
   - 可以添加播放功能，自动按时间轴播放L10数据变化

## 文件修改清单

- ✅ `src/module5_visualization/web/static/js/echarts-manager.js` - 修复鼠标事件监听
- ✅ `src/module5_visualization/web/static/js/main.js` - 添加防抖优化
- ✅ `src/module5_visualization/app.py` - 添加诊断API
- ✅ `src/module5_visualization/backend/db_manager.py` - 增强日志输出

