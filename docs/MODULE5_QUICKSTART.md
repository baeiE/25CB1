# Module 5 快速开始指南

**更新时间**: 2025-11-22

---

## 🚀 快速开始

### 前置条件检查清单

在使用 Module 5 之前，请确保：

- [ ] **PostgreSQL 数据库服务已启动**
- [ ] **Module 2 已采集数据**（至少有一个交易日的数据）
- [ ] **Module 3 已计算因子**（可选，但推荐）

---

## 📋 完整使用流程

### 1. 启动数据库服务

确保 PostgreSQL 服务正在运行：

```bash
# Windows (以管理员身份运行)
net start postgresql-x64-14

# 或检查服务状态
sc query postgresql-x64-14
```

### 2. 启动 Module 2（数据采集）

```bash
cd src/module2_data_collector
python app.py
```

访问 http://127.0.0.1:8002/ 确认 Module 2 正常运行。

**重要**：确保 Module 2 已经采集了至少一个交易日的数据（L1/L2/L10）。

### 3. 启动 Module 3（因子计算，可选但推荐）

```bash
cd src/module3_factor
python app.py
```

访问 http://127.0.0.1:8003/ 确认 Module 3 正常运行。

**重要**：运行因子计算，确保因子值已存储到数据库。

### 4. 启动 Module 5（可视化）

```bash
cd src/module5_visualization
python app.py
```

**检查启动日志**：
- ✅ 看到 "✓ 数据库连接成功" 表示数据库连接正常
- ✅ 看到 "✓ 所有组件初始化完成" 表示初始化成功
- ❌ 如果看到 "数据库管理器未初始化"，请检查数据库配置和连接

### 5. 访问 Web 界面

打开浏览器访问：http://127.0.0.1:8005/

---

## 🎯 使用步骤（Web界面）

### 步骤1: 选择日期

1. 点击顶部控制栏的 **"日期"** 下拉框
2. 选择一个有数据的日期
   - ✅ **如果看到日期列表**：说明数据库中有数据，可以继续
   - ❌ **如果显示"加载中..."或"无数据"**：
     - 检查数据库是否有数据：`SELECT DISTINCT level1_date FROM market_data LIMIT 10;`
     - 如果没有数据，先运行 Module 2 采集数据

### 步骤2: 选择标的

1. 选择日期后，**"标的"** 下拉框会自动加载该日期的标的列表
2. 选择一个标的（如：113575.SH）

### 步骤3: 选择因子（可选）

1. 在左侧因子面板勾选要显示的因子
2. 默认已选择3个重要因子：InstantReturn, BigOrderInflow, VWAP
3. 可以选择"数值模式"：
   - **原始值**：显示因子的实际计算值
   - **归一化值 (Min-Max)**：映射到[0,1]范围
   - **归一化值 (Z-Score)**：标准化显示
   - **归一化值 (Sigmoid)**：平滑映射

### 步骤4: 加载数据

1. 点击 **"加载数据"** 按钮
2. 等待数据加载完成
3. 图表会显示K线和因子曲线

---

## ⚠️ 常见问题

### 问题1: "加载日期列表失败: 数据库管理器未初始化"

**原因**：数据库连接失败或配置错误

**解决方法**：
1. 检查 `src/module5_visualization/configs/module5_config.yaml` 中的数据库配置
2. 确认 PostgreSQL 服务正在运行
3. 检查数据库连接信息是否正确：
   ```yaml
   database:
     host: "localhost"
     port: 5432
     database: "trading_db"
     user: "postgres"
     password: "postgres"
   ```
4. 重启 Module 5 服务

### 问题2: "数据库中没有日期数据"

**原因**：Module 2 还没有采集数据

**解决方法**：
1. 启动 Module 2：`cd src/module2_data_collector && python app.py`
2. 访问 http://127.0.0.1:8002/
3. 配置标的并开始采集数据
4. 等待至少一个交易日的数据采集完成
5. 刷新 Module 5 页面

### 问题3: 日期列表为空

**原因**：数据库中没有 L1 数据

**解决方法**：
1. 检查数据库是否有数据：
   ```sql
   SELECT DISTINCT level1_date 
   FROM market_data 
   WHERE level3_type = 'L1' 
   AND level1_date IS NOT NULL
   ORDER BY level1_date DESC;
   ```
2. 如果没有数据，运行 Module 2 采集数据
3. 如果有数据但日期列表仍为空，检查 Module 5 的数据库连接

### 问题4: 因子列表加载失败

**原因**：Module 3 不可用或配置错误

**解决方法**：
1. 检查 Module 3 是否运行：访问 http://127.0.0.1:8003/api/status
2. 检查 Module 5 配置：
   ```yaml
   integrations:
     module3:
       enabled: true
       url: "http://127.0.0.1:8003"
   ```
3. 如果 Module 3 不可用，Module 5 会自动使用本地配置（`configs/factors.yaml`）

---

## 🔍 验证数据是否存在

### 方法1: 通过 SQL 查询

```sql
-- 检查日期数据
SELECT DISTINCT level1_date 
FROM market_data 
WHERE level3_type = 'L1' 
ORDER BY level1_date DESC 
LIMIT 10;

-- 检查标的数据
SELECT DISTINCT level2_symbol 
FROM market_data 
WHERE level3_type = 'L1' 
LIMIT 10;

-- 检查因子数据
SELECT DISTINCT factor_name 
FROM factor_values 
LIMIT 10;
```

### 方法2: 通过 API 测试

```bash
# 测试日期列表API
curl http://127.0.0.1:8005/api/dates

# 测试标的列表API（需要指定日期）
curl "http://127.0.0.1:8005/api/symbols?date=2025-11-21"

# 测试因子列表API
curl http://127.0.0.1:8005/api/factors/list
```

---

## 📊 推荐启动顺序

1. **PostgreSQL** → 启动数据库服务
2. **Module 2** → 采集市场数据（L1/L2/L10）
3. **Module 3** → 计算因子值（可选）
4. **Module 5** → 可视化展示

---

## ✅ 成功标志

当一切正常时，你应该看到：

1. ✅ Module 5 启动日志显示 "✓ 数据库连接成功"
2. ✅ Web界面日期下拉框有日期可选
3. ✅ 选择日期后，标的下拉框自动加载标的列表
4. ✅ 点击"加载数据"后，图表正常显示K线和因子曲线

---

**文档创建时间**: 2025-11-22  
**状态**: ✅ 已更新

