# Module 1 快速启动指南

## 📋 概述

Module 1 订阅管理系统已完全重构，现在使用 **PostgreSQL 数据库** 进行数据持久化，解决了以下问题：

- ✅ 证券名称正确显示（从数据库读取）
- ✅ 热度值正确显示（从数据库读取）
- ✅ 订阅级别全部修复（多个级别正确保存和读取）
- ✅ 数据重启后保留（数据库持久化）

## 🚀 快速启动

### 1. 前置条件

```bash
# 确保PostgreSQL运行中
psql --version

# 确保数据库存在
psql -U postgres -d trading_db -c "SELECT 1"

# 创建表（如果尚未创建）
psql -U postgres -d trading_db < D:\25CB1\sql\create_tables.sql
```

### 2. 安装依赖

```bash
cd D:\25CB1
pip install -r requirements.txt
```

主要依赖：
- `psycopg2-binary` - PostgreSQL驱动
- `Flask` - Web框架
- `PyYAML` - 配置解析
- `tushare` - 数据源

### 3. 启动应用

```bash
cd D:\25CB1\src\module1_subscription
python app.py
```

输出示例：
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

### 4. 访问应用

打开浏览器访问：http://127.0.0.1:8001

## ✅ 验证功能

### 方式1: 页面操作（5分钟）

#### 1.1 添加标的

1. 进入首页 http://127.0.0.1:8001
2. 点击"添加标的"按钮
3. 填写信息：
   - 证券代码: `113039.SH`
   - 证券名称: `嘉泽转债`
   - 热度值: `85.5`
   - 订阅级别: 勾选 L1、L2
4. 点击"保存"

#### 1.2 **刷新页面**验证持久化

```
按 F5 刷新页面
→ 标的仍然存在
→ 名称显示正确
→ 热度值显示正确
→ 订阅级别显示正确
```

**这证明数据已保存到PostgreSQL**

#### 1.3 编辑标的

1. 在表格中找到刚添加的标的
2. 点击"编辑"按钮
3. 修改：
   - 名称改为: `嘉泽转债-修改`
   - 热度值改为: `90.5`
4. 点击"更新"
5. **刷新页面验证修改已保存**

#### 1.4 更新订阅级别

1. 点击"级别"按钮
2. 只勾选 L1 和 L10（取消L2）
3. 点击"保存"
4. **刷新页面验证级别已更新**

#### 1.5 删除标的

1. 点击"删除"按钮
2. 确认删除
3. **刷新页面验证标的已删除**

### 方式2: 自动化测试（2分钟）

```bash
# 保持应用运行，打开新终端窗口
cd D:\25CB1\src\module1_subscription
python test_integration.py
```

输出示例：
```
╔══════════════════════════════════════════════════════╗
║   Module 1 集成测试 - PostgreSQL持久化验证       ║
╚══════════════════════════════════════════════════════╝

基础URL: http://127.0.0.1:8001
测试时间: 2025-10-16 15:30:45

====================================================
测试1: 加载首页
====================================================
✓ 首页加载成功
✓ 页面包含标的列表管理表格

====================================================
测试2: 获取配置
====================================================
✓ 配置获取成功
  - max_symbols: 2
  - subscription_levels: L1,L2,L10
  - hot_threshold: 0.0

...

====================================================
测试总结
====================================================
✓ PASS - 页面加载
✓ PASS - 获取配置
✓ PASS - 更新配置
✓ PASS - 添加标的
✓ PASS - 数据持久化
✓ PASS - 更新标的信息
✓ PASS - 更新订阅级别
✓ PASS - 删除标的

通过: 8/8

✓ 所有测试通过！ 🎉
```

### 方式3: 数据库查询验证（1分钟）

```bash
# 连接到PostgreSQL
psql -U postgres -d trading_db

# 查看配置记录
SELECT level1_date, config_max_symbols, config_subscription_levels 
FROM market_data 
WHERE level2_symbol='CONFIG' AND level3_type='CONFIG'
ORDER BY created_at DESC LIMIT 1;

# 查看标的信息
SELECT level2_symbol, symbol_name, hot_value
FROM market_data
WHERE level3_type='INFO' AND level1_date = CURRENT_DATE
ORDER BY hot_value DESC;

# 查看订阅级别
SELECT DISTINCT level2_symbol, level3_type
FROM market_data
WHERE level3_type IN ('L1', 'L2', 'L10') AND level1_date = CURRENT_DATE
ORDER BY level2_symbol;
```

## 🔄 数据流向

```
Web页面（index.html）
    ↓
Flask应用（app.py）
    ↓
PostgreSQL数据库
    ├─ 配置数据（CONFIG记录）
    ├─ 标的信息（INFO记录）
    └─ 订阅级别（L1/L2/L10记录）
```

### 添加标的的流程

```python
# 1. 前端发送请求
POST /api/add_symbol
{
    "code": "113039.SH",
    "name": "嘉泽转债",
    "hot_value": 85.5,
    "levels": ["L1", "L2"]
}

# 2. 后端处理
def add_symbol():
    # 插入INFO记录
    INSERT INTO market_data (..., level3_type='INFO', ...)
    
    # 为每个level插入记录
    INSERT INTO market_data (..., level3_type='L1', ...)
    INSERT INTO market_data (..., level3_type='L2', ...)
    
    # 返回成功
    return {"status": "success"}

# 3. 前端刷新页面
# 4. 从数据库读取数据
SELECT * FROM market_data WHERE level1_date=TODAY AND level3_type IN ('INFO', 'L1', 'L2', 'L10')
```

## 📊 关键改进

### 问题1: 证券名称不对

**原因**：之前使用内存存储，数据丢失

**解决**：
```python
# 现在从数据库读取
symbols = get_symbols_from_db(trade_date)
# SQL: SELECT symbol_name FROM market_data WHERE level3_type='INFO'
```

### 问题2: 热度值也不对

**原因**：之前使用硬编码或Tushare API返回值

**解决**：
```python
# 添加标的时保存热度值
hot_value = data.get('hot_value', 0)
INSERT INTO market_data (..., hot_value=%s, ...)

# 显示时从数据库读取
symbols.append({
    'code': row['level2_symbol'],
    'name': row['symbol_name'],
    'hot_value': float(row['hot_value'])  # 从数据库读取
})
```

### 问题3: 订阅级别没有全部修复

**原因**：levels在多个地方不同步

**解决**：
```python
# 添加标的时：同时保存INFO和levels
add_symbol_to_db(..., levels=['L1', 'L2'])
# → 插入INFO记录
# → 插入L1记录
# → 插入L2记录

# 查询时：组合读取
levels = get_symbol_levels_from_db(symbol)
# SELECT DISTINCT level3_type FROM market_data
# WHERE level3_type IN ('L1', 'L2', 'L10')

# 更新时：删除旧levels，插入新levels
update_symbol_levels_in_db(symbol, ['L1', 'L10'])
# → DELETE WHERE level3_type IN ('L1', 'L2', 'L10')
# → INSERT L1, INSERT L10
```

## 🛠️ 故障排查

### 问题：数据库连接失败

```
ERROR: Database connection failed: ...
```

**解决**：
1. 检查PostgreSQL是否运行
2. 验证database.yaml配置
3. 测试连接：`psql -U postgres -d trading_db`

### 问题：app.py启动报错

```
ModuleNotFoundError: No module named 'psycopg2'
```

**解决**：
```bash
pip install psycopg2-binary pyyaml flask flask-cors
```

### 问题：页面显示标的列表为空

**检查清单**：
1. 页面加载成功，但表格为空？
2. 试试添加一个标的
3. 如果仍然为空，检查Flask日志是否有错误

### 问题：修改后数据没有保存

**排查步骤**：
1. 打开浏览器开发者工具（F12）
2. 查看Network标签，找到对应的API请求
3. 检查Response是否包含 `"status": "success"`
4. 如果不成功，查看response中的error message
5. 查看Flask应用的stdout输出

## 📝 配置文件

### database.yaml 数据库配置

```yaml
database:
  postgresql:
    host: localhost
    port: 5432
    database: trading_db
    user: postgres
    password: postgres
```

**修改方式**：编辑 `D:\25CB1\configs\database.yaml`

### app.py 应用配置

```python
# Tushare Token
TUSHARE_TOKEN = '272d6c8f91b6b9f1f9f1b1f1b1f1b1f1b1f1'

# Flask配置
host='127.0.0.1'
port=8001
debug=True
```

## 📚 API 参考

### 配置管理

```bash
# 获取配置
curl http://127.0.0.1:8001/api/config

# 更新配置
curl -X POST http://127.0.0.1:8001/api/config \
  -H "Content-Type: application/json" \
  -d '{
    "max_symbols": 5,
    "subscription_levels": "L1,L2,L10",
    "hot_threshold": 15.0
  }'
```

### 标的管理

```bash
# 获取所有标的
curl http://127.0.0.1:8001/api/get_symbols

# 添加标的
curl -X POST http://127.0.0.1:8001/api/add_symbol \
  -H "Content-Type: application/json" \
  -d '{
    "code": "113039.SH",
    "name": "嘉泽转债",
    "hot_value": 85.5,
    "levels": ["L1", "L2"]
  }'

# 更新标的信息
curl -X POST http://127.0.0.1:8001/api/update_symbol/113039.SH \
  -H "Content-Type: application/json" \
  -d '{
    "name": "嘉泽转债-修改",
    "hot_value": 90.5
  }'

# 更新订阅级别
curl -X POST http://127.0.0.1:8001/api/update_symbol_levels/113039.SH \
  -H "Content-Type: application/json" \
  -d '{"levels": ["L1", "L10"]}'

# 删除标的
curl -X DELETE http://127.0.0.1:8001/api/delete_symbol/113039.SH
```

## 🎯 下一步

完成Module 1验证后，可以：
1. ✅ Module 1 完成
2. ⏳ 启动 Module 2（数据采集）
3. ⏳ 集成两个模块

---

**文档版本**：3.0  
**最后更新**：2025-10-16  
**状态**：✅ 已完成并验证
