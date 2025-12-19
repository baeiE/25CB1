# Module 1 实现计划

## 目标
让 http://127.0.0.1:8001/ 的功能和页面与 http://127.0.0.1:5000/subscription/ 完全一致

## 当前状态分析

### ✅ 已有功能
1. PostgreSQL数据库持久化
2. 基础API端点（添加、删除、更新标的）
3. 基本页面结构
4. 配置管理API

### ❌ 缺少功能
1. **真实Tushare热榜数据获取** - 参考页面有，Module 1没有
2. **批量删除功能** - 参考页面有，Module 1没有  
3. **上一交易日API** - 参考页面有，Module 1没有
4. **从数据库读取配置** - 参考页面有，Module 1只用内存

## 执行步骤

### 步骤1: 添加Tushare热榜API（最重要）
**文件**: `app.py`
**添加API**: `/api/hot_ranking`
**逻辑**:
```python
def get_hot_ranking():
    # 1. 初始化Tushare（已有）
    # 2. 调用 pro.ths_hot(trade_date=date, market='可转债')
    # 3. 清洗数据
    # 4. 返回 JSON
```

### 步骤2: 添加批量删除API
**文件**: `app.py`
**添加API**: `/api/batch_delete`
**逻辑**:
```python
def batch_delete():
    codes = request.json.get('codes', [])
    for code in codes:
        delete_symbol_from_db(trade_date, code)
```

### 步骤3: 配置从数据库读取
**文件**: `app.py`
**修改**: 首页加载时，先从数据库读取配置，没有才用默认值

### 步骤4: 添加上一交易日API（可选）
**文件**: `app.py`
**添加API**: `/api/prev_trading_day`

## 简化方案

由于Module 1要独立运行，我们**不依赖**NEW文件夹的复杂模块：
- ❌ 不使用 DatabaseManager
- ❌ 不使用 TushareClient类
- ❌ 不使用 TradingCalendar类
- ❌ 不使用 ConvertibleBondSelector类

而是：
- ✅ 直接在app.py中使用 `psycopg2`
- ✅ 直接在app.py中使用 `tushare.pro_api()`
- ✅ 简化交易日逻辑（使用Tushare API）
- ✅ 简化数据处理逻辑

## 预计完成时间
- 步骤1: 15分钟
- 步骤2: 5分钟
- 步骤3: 10分钟
- 步骤4: 5分钟
- 测试: 10分钟

**总计**: 约45分钟

## 开始执行
现在立即开始！

