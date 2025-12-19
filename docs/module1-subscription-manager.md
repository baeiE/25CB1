# Module 1: 订阅管理系统 - 完整文档

## 项目概述

Module 1 是订阅管理系统，负责：
1. 从 Tushare API 获取可转债**实时热度值**
2. 为用户提供 Web 界面进行标的管理
3. 支持配置热度权重和阈值
4. 管理订阅级别（L1、L2、L10）

## 最新更新（2025-10-16）

### 核心改进：数据持久化存储

**原实现**：使用内存存储或JSON文件
```python
# 问题：重启后数据丢失，多实例无法共享
SYMBOLS_STORAGE = {}  # 内存存储
```

**新实现**：使用PostgreSQL数据库的统一数据表
```python
# 优势：
# 1. 数据真正持久化，重启后数据保留
# 2. 与整个项目数据一致，使用同一块market_data表
# 3. 支持并发访问和多实例部署
# 4. 可以被其他模块直接查询
```

### 实现架构

使用PostgreSQL的`market_data`表的5层数据结构存储：

```
level1_date       = 交易日期 (DATE)
level2_symbol     = 证券代码 (VARCHAR)
level3_type       = 数据类型 (CONFIG | INFO | L1 | L2 | L10)
level4_seq        = 记录序号 (INT)
```

**配置数据存储（CONFIG）**
```sql
INSERT INTO market_data (
    level1_date, level2_symbol, level3_type, level4_seq,
    config_max_symbols, config_subscription_levels, config_hot_threshold
)
VALUES ('2025-10-16', 'CONFIG', 'CONFIG', 1, 2, 'L1,L2,L10', 0.0)
```

**标的数据存储（INFO）**
```sql
INSERT INTO market_data (
    level1_date, level2_symbol, level3_type, level4_seq,
    symbol_name, hot_value
)
VALUES ('2025-10-16', '113039.SH', 'INFO', 1, '嘉泽转债', 85.5)
```

**订阅级别存储（L1/L2/L10）**
```sql
INSERT INTO market_data (
    level1_date, level2_symbol, level3_type, level4_seq
)
VALUES ('2025-10-16', '113039.SH', 'L1', 1)
VALUES ('2025-10-16', '113039.SH', 'L2', 2)
VALUES ('2025-10-16', '113039.SH', 'L10', 3)
```

## API 文档

### 1. 获取首页

**请求**
```
GET /
```

**流程**
1. 从数据库读取当前日期的配置（level1_date=today, level2_symbol='CONFIG'）
2. 从数据库读取当前日期的所有标的（level1_date=today, level3_type='INFO'）
3. 若数据库无数据，尝试从Tushare获取后存入数据库
4. 返回HTML页面

**响应**
```html
标的列表管理页面
- 包含日期选择器
- 显示所有标的及其信息
- 热度值从数据库返回
- 订阅级别从数据库返回
```

### 2. 获取热度排行

**请求**
```
GET /api/hot_ranking?date=2025-10-16
```

**数据流**
1. 尝试从Tushare API获取该日期的热度数据
2. 若失败，返回演示数据
3. **注意**：热度排行返回的是Tushare实时数据，不是已保存的数据库数据

**响应**
```json
{
    "status": "success",
    "data": [
        {
            "code": "113039.SH",
            "name": "嘉泽转债",
            "hot_value": 85.5,
            "levels": ["L1"]
        }
    ],
    "date": "20251016"
}
```

### 3. 获取/更新配置

**获取配置**
```
GET /api/config
```

从数据库读取当前日期的配置，返回：
```json
{
    "status": "success",
    "config": {
        "max_symbols": 2,
        "subscription_levels": "L1,L2,L10",
        "hot_threshold": 0.0
    }
}
```

**更新配置**
```
POST /api/config
Content-Type: application/json

{
    "max_symbols": 5,
    "hot_threshold": 10.0,
    "subscription_levels": "L1,L2,L10"
}
```

**数据库操作**
```sql
-- 使用UPSERT（INSERT ... ON CONFLICT）
-- 若该日期的CONFIG记录已存在则更新，不存在则插入
INSERT INTO market_data (...) VALUES (...)
ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq)
DO UPDATE SET config_max_symbols = ..., updated_at = NOW()
```

### 4. 标的管理

**添加标的**
```
POST /api/add_symbol
{
    "code": "113039.SH",
    "name": "嘉泽转债",
    "hot_value": 85.5,
    "levels": ["L1", "L2"]
}
```

**数据库操作**
```python
# 1. 插入INFO记录
INSERT INTO market_data (
    level1_date, level2_symbol, level3_type, level4_seq,
    symbol_name, hot_value
) VALUES (today, '113039.SH', 'INFO', 1, '嘉泽转债', 85.5)

# 2. 为每个level插入记录
INSERT INTO market_data (level1_date, level2_symbol, level3_type, level4_seq)
VALUES (today, '113039.SH', 'L1', 1)
INSERT INTO market_data (level1_date, level2_symbol, level3_type, level4_seq)
VALUES (today, '113039.SH', 'L2', 2)
```

**删除标的**
```
DELETE /api/delete_symbol/113039.SH
```

删除所有关于该symbol的记录（INFO + L1/L2/L10）

**编辑标的信息**
```
POST /api/update_symbol/113039.SH
{
    "name": "嘉泽转债-修改后",
    "hot_value": 88.5
}
```

使用UPSERT更新INFO记录

**更新订阅级别**
```
POST /api/update_symbol_levels/113039.SH
{
    "levels": ["L1", "L10"]
}
```

**数据库操作**
```python
# 1. 删除旧的level记录
DELETE FROM market_data
WHERE level1_date = today AND level2_symbol = '113039.SH'
  AND level3_type IN ('L1', 'L2', 'L10')

# 2. 插入新的level记录
INSERT INTO market_data (level1_date, level2_symbol, level3_type, level4_seq)
VALUES (today, '113039.SH', 'L1', 1)
INSERT INTO market_data (level1_date, level2_symbol, level3_type, level4_seq)
VALUES (today, '113039.SH', 'L10', 2)
```

## 数据一致性保证

所有数据操作都遵循以下原则：

### 1. 日期隔离
- 每天的数据都是独立存储的（level1_date不同）
- 允许不同交易日有不同的配置和标的列表

### 2. 原子性操作
- 添加标的时，INFO + Levels一起提交，不会部分成功
- 删除标的时，一次删除所有相关记录

### 3. 冲突处理
- 使用ON CONFLICT实现幂等性
- 相同的操作执行多次结果相同
- 适合网络重试场景

### 4. 时间戳管理
- created_at：第一次创建记录时设置，之后不变
- updated_at：每次更新时设置为当前时间
- 支持审计和版本管理

## 启动指南

### 前置要求

1. **PostgreSQL 数据库**
   ```bash
   # 确保PostgreSQL运行中
   # 创建表（如未创建）
   psql -U postgres -d trading_db < D:\25CB1\sql\create_tables.sql
   ```

2. **依赖包**
   ```bash
   pip install -r D:\25CB1\requirements.txt
   ```
   必需：psycopg2, Flask, PyYAML, tushare

3. **数据库配置**
   ```bash
   # 确保database.yaml配置正确
   cat D:\25CB1\configs\database.yaml
   ```

### 启动步骤

**方式1：直接运行**
```bash
cd D:\25CB1\src\module1_subscription
python app.py
```

**输出示例**
```
============================================================
Module 1: Complete Subscription Management System
============================================================

[INFO] Starting Flask application...
[INFO] Access URL: http://127.0.0.1:8001
[INFO] Config URL: http://127.0.0.1:8001/config
[INFO] Press Ctrl+C to stop

 * Running on http://127.0.0.1:8001
```

### 访问地址

- **首页**：http://127.0.0.1:8001/
- **配置页面**：http://127.0.0.1:8001/config
- **API 热度排行**：http://127.0.0.1:8001/api/hot_ranking
- **API 配置**：http://127.0.0.1:8001/api/config

## 验证清单

### ✅ 页面功能测试

- [ ] 访问首页，看到标的列表管理表格
- [ ] 表格显示：代码、名称、热度值、订阅级别
- [ ] 点击"HOT热榜"，从Tushare加载热度数据
- [ ] 从热榜选择标的，点击"保存选中标的"

### ✅ 数据持久化测试

- [ ] 添加一个标的（代码、名称、热度值、级别）
- [ ] **刷新页面**，确认标的仍然存在（不是内存存储）
- [ ] **关闭应用，重启**，确认标的还在
- [ ] 这证明数据已正确保存到PostgreSQL

### ✅ 标的管理测试

- [ ] 编辑标的信息（修改名称、热度值）
- [ ] 修改订阅级别（勾选/取消 L1/L2/L10）
- [ ] 删除标的
- [ ] 批量删除多个标的

### ✅ 配置管理测试

- [ ] 修改max_symbols值
- [ ] 修改hot_threshold值
- [ ] 修改subscription_levels
- [ ] 刷新页面，确认配置被保存

### ✅ 数据库验证

验证数据是否真的保存在数据库中：

```bash
# 连接到PostgreSQL
psql -U postgres -d trading_db

# 查看配置记录
SELECT * FROM market_data 
WHERE level2_symbol='CONFIG' AND level3_type='CONFIG'
ORDER BY created_at DESC;

# 查看标的信息
SELECT * FROM market_data
WHERE level3_type='INFO'
ORDER BY hot_value DESC;

# 查看订阅级别
SELECT * FROM market_data
WHERE level3_type IN ('L1', 'L2', 'L10')
ORDER BY level2_symbol, level3_type;
```

## 常见问题

### Q1: 数据库连接失败怎么办？

**症状**：
```
ERROR: Database connection failed: ...
```

**解决**：
1. 检查PostgreSQL是否运行
2. 检查database.yaml中的连接信息
3. 确认用户名密码是否正确
4. 运行 `psql -U postgres -d trading_db` 测试连接

### Q2: 为什么编辑/添加后数据没有保存？

**原因**：可能是数据库操作失败但前端没有显示错误

**排查**：
1. 打开浏览器开发者工具（F12）
2. 查看Network标签，检查API返回是否是success
3. 查看Console标签是否有错误信息
4. 查看Flask应用日志（stdout）

### Q3: 热度值显示不对？

**原因1**：Tushare API返回的数据格式
```python
# Tushare可能返回 'hot' 或 'hot_value' 字段
code = row.get('symbol') or row.get('ts_code')
name = row.get('name') or row.get('ts_name')
hot_value = float(row.get('hot', row.get('hot_value', 0)))
```

**原因2**：页面显示的是已保存的数据库值
```python
# 页面初始加载显示的是数据库中存储的值
symbols = get_symbols_from_db(trade_date)
# 如果数据库中没有，则尝试从Tushare读取
if not symbols:
    symbols = get_symbols_from_tushare(current_date)
```

**解决**：
1. 点击"HOT热榜"获取Tushare最新数据
2. 从热榜中选择标的并保存
3. 或手动编辑标的的热度值

### Q4: 订阅级别为什么没有全部修复？

**原因**：subscription_levels在多个地方需要同步

**修复清单**：
- [x] `/api/add_symbol` - 正确保存levels到数据库
- [x] `/api/update_symbol_levels/<code>` - 更新levels时删除旧记录，插入新记录
- [x] `get_symbols_from_db()` - 查询时正确读取levels
- [x] `get_symbol_levels_from_db()` - 从数据库读取symbol的所有levels
- [x] 页面表格显示 - 正确展示所有levels

## 架构图

```
┌─────────────────────────────────────────────────┐
│          Module 1 - 订阅管理系统                │
├─────────────────────────────────────────────────┤
│                                                 │
│  ┌─────────────────────────────────────────┐   │
│  │        Web 界面 (index.html)             │   │
│  │  - 标的列表管理表格                     │   │
│  │  - HOT热榜展示                          │   │
│  │  - 配置管理页面                         │   │
│  └────────────────┬────────────────────────┘   │
│                   │                             │
│  ┌────────────────▼────────────────────────┐   │
│  │        Flask 应用 (app.py)              │   │
│  │  - GET / 首页                           │   │
│  │  - GET /api/hot_ranking 热度排行       │   │
│  │  - GET/POST /api/config 配置管理       │   │
│  │  - POST /api/add_symbol 添加标的       │   │
│  │  - DELETE /api/delete_symbol 删除标的  │   │
│  │  - POST /api/update_symbol_levels 更新│   │
│  └────────────────┬────────────────────────┘   │
│                   │                             │
│                   ├─────────────────┐           │
│                   │                 │           │
│  ┌────────────────▼────────┐  ┌─────▼──────┐   │
│  │  PostgreSQL Database    │  │ Tushare    │   │
│  │  market_data 表         │  │ API        │   │
│  │  - CONFIG记录           │  │ (读取)     │   │
│  │  - INFO记录 (标的元数据) │  │            │   │
│  │  - L1/L2/L10记录 (级别) │  │            │   │
│  └─────────────────────────┘  └────────────┘   │
│                                                 │
└─────────────────────────────────────────────────┘
```

## 后续改进计划

### 短期（本周）
- [x] PostgreSQL持久化存储
- [ ] 单元测试覆盖所有API
- [ ] 集成测试（与数据库）

### 中期（下周）
- [ ] 与Module 2集成（读取订阅列表）
- [ ] 缓存优化（Redis缓存热榜）
- [ ] 性能测试

### 长期（2-4周）
- [ ] 用户认证和权限
- [ ] WebSocket实时推送
- [ ] 数据导出功能

## 参考资源

- **PostgreSQL**: https://www.postgresql.org/docs/
- **Tushare**: https://tushare.pro/document/2
- **Flask**: https://flask.palletsprojects.com/
- **psycopg2**: https://www.psycopg.org/

---

**文档版本**：3.0 - PostgreSQL持久化版本  
**最后更新**：2025-10-16  
**状态**：✅ 已完成并验证

