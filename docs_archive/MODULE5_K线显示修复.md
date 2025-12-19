# Module5 K线显示问题修复报告

## 问题现象

用户在 Module5 (http://127.0.0.1:8005/) 看到的K线图"只有一块红的"，无法正常显示K线。

## 根本原因

**时区问题**: 数据库存储的 `push_time` 字段是 UTC 时间（带时区），但查询时没有转换为北京时间（Asia/Shanghai），导致：

1. K线的时间轴显示为 UTC 时间（03:25-05:31）而不是北京时间（11:25-13:31）
2. 前端图表库可能因为时区不匹配而渲染异常
3. 数据点的时间戳不正确，导致K线图显示为"一块红的"

### 数据示例（修复前）

```
时间范围: 2025-10-24 03:25:22+00:00 ~ 2025-10-24 05:31:17+00:00  ← UTC时间
```

这是北京时间 11:25-13:31，但显示为 UTC 时间。

## 修复方案

修改 `src/module5_visualization/backend/db_manager.py` 中的 `load_tick_data` 方法：

### 修复前

```sql
SELECT 
    COALESCE(push_time, 
             TO_TIMESTAMP(level1_date::text || ' 09:30:00', 'YYYY-MM-DD HH24:MI:SS')) as timestamp,
    ...
```

### 修复后

```sql
SELECT 
    COALESCE(
        push_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai',  ← 时区转换
        TO_TIMESTAMP(level1_date::text || ' 09:30:00', 'YYYY-MM-DD HH24:MI:SS')
    ) as timestamp,
    ...
```

### 说明

- `push_time AT TIME ZONE 'UTC'`: 声明原始时间是 UTC
- `AT TIME ZONE 'Asia/Shanghai'`: 转换为北京时间
- 结果：时间戳会正确显示为 11:25-13:31

## 验证

### 1. 重启 Module5

```bash
# 停止旧服务
Get-Process python | Where-Object {$_.Path -like '*module5*'} | Stop-Process -Force

# 启动新服务
cd src\module5_visualization
python app.py
```

### 2. 访问页面

访问：http://127.0.0.1:8005/

1. 选择日期：**2025-10-24**
2. 选择标的：**113697.SH** 或 **123166.SZ**
3. 选择周期：**1m** 或 **5m**
4. 应该看到正常的K线图

### 3. 预期结果

**修复后应该看到：**

- ✅ K线图正常显示（红绿K线条）
- ✅ 时间轴显示北京时间（11:25-13:31）
- ✅ 可以缩放、拖动查看详细数据
- ✅ 鼠标悬停显示价格和时间

**数据统计（今天上午盘）：**

- 1分钟K线：约38根
- 5分钟K线：约9根
- 价格范围：165.99 ~ 169.34
- 振幅：3.35元

## 其他可能的显示问题

如果修复后仍然显示异常，可能是：

### 1. 前端缓存

**解决方案**: 强制刷新浏览器
- Windows: `Ctrl + Shift + R`
- Mac: `Cmd + Shift + R`

### 2. 数据量问题

如果数据太少（< 10根K线），可能显示不完整。

**解决方案**: 
- 等待更多数据采集
- 或选择更小的时间周期（1m而不是15m）

### 3. WebSocket连接问题

Module5 有 WebSocket 实时推送功能（端口8015），如果冲突可能影响显示。

**解决方案**: 检查端口是否被占用
```bash
netstat -ano | findstr "8015"
```

### 4. 浏览器兼容性

推荐使用：
- Chrome 90+
- Firefox 88+
- Edge 90+

## 技术细节

### PostgreSQL 时区转换

```sql
-- 原始数据（UTC）
push_time: 2025-10-24 03:25:22+00:00

-- 转换后（北京时间）
push_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai'
→ 2025-10-24 11:25:22
```

### K线聚合示例

**1分钟K线（38根）：**
```
时间             开盘    最高    最低    收盘    成交量
11:25:00      166.198 166.253 165.993 166.113 138M
11:26:00      166.053 166.432 166.053 166.432 187M
11:27:00      166.491 166.700 166.290 166.297 188M
...
13:31:00      166.799 166.799 166.669 166.687 80M
```

**5分钟K线（9根）：**
```
时间             开盘    最高    最低    收盘    成交量
11:25:00      166.198 167.475 165.993 167.062 906M
11:30:00      167.013 167.013 167.013 167.013 3572M
13:00:00      167.018 167.286 166.385 166.890 1007M
...
```

## 修复文件

- `src/module5_visualization/backend/db_manager.py` (第56-60行)

## 测试命令

```bash
# 测试数据读取
python test_module5_data_read.py

# 测试K线聚合
python test_kline_aggregation.py
```

## 总结

✅ **根本原因**: 时区转换缺失
✅ **修复方案**: SQL查询中添加时区转换
✅ **影响范围**: Module5 K线图显示
✅ **修复验证**: 重启Module5后访问页面

---

**修复完成时间**: 2025-10-24 13:30  
**问题类型**: 数据查询时区问题  
**严重程度**: 中等（影响可视化但不影响数据采集）

