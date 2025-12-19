# 🔴 重要：重启Module 1应用

如果你看到"证券名称、热度值、订阅级别还是不对"，说明 **Flask应用仍在运行旧代码**！

---

## ⚠️ 问题原因

Python应用只在启动时加载代码。即使文件已更新，正在运行的应用仍使用旧代码。

---

## ✅ 解决步骤（只需5分钟）

### 步骤1: 关闭旧的Flask应用

在当前运行Flask的终端窗口中：
```
按 Ctrl+C
```

等待应用完全关闭，看到 `[notice] ... has stopped.` 或 `Shutdown complete` 提示。

### 步骤2: 运行诊断脚本（可选）

打开新的终端，运行诊断脚本检查状态：

```bash
cd D:\25CB1\src\module1_subscription
python VERIFY_CURRENT_STATE.py
```

预期输出：
```
✓ app.py已更新为PostgreSQL版本
✓ PostgreSQL连接成功
✓ market_data表存在
✓ 诊断完成
```

### 步骤3: 重新启动新的Flask应用

```bash
cd D:\25CB1\src\module1_subscription
python app.py
```

你应该看到：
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

### 步骤4: 清除浏览器缓存

**Chrome/Edge/Firefox**:
- 按 `Ctrl + Shift + Delete`
- 选择"全部时间"
- 勾选"Cookies和其他网站数据"
- 勾选"缓存的图片和文件"
- 点击"清除数据"

或者在浏览器地址栏中按 `Ctrl + F5`（强制刷新）

### 步骤5: 重新访问网站

访问：http://127.0.0.1:8001

现在开始测试：

1. **点击"添加标的"按钮**
2. 填写信息：
   - 代码: `113039.SH`
   - 名称: `嘉泽转债`
   - 热度值: `85.5`
   - 级别: 勾选 L1、L2
3. **点击保存**

### 步骤6: 刷新页面验证

```
按 F5 刷新页面
```

现在应该看到：
- ✅ **证券名称**: `嘉泽转债` 正确显示
- ✅ **热度值**: `85.5` 正确显示
- ✅ **订阅级别**: `L1 L2` 正确显示

---

## 🛠️ 如果还是不对？

### 检查清单

- [ ] 确实按了 Ctrl+C 关闭了旧应用？
- [ ] 重新启动了新的 `python app.py`？
- [ ] 清除了浏览器缓存？
- [ ] 用 Ctrl+Shift+Delete 或 Ctrl+F5 强制刷新？
- [ ] 打开浏览器开发者工具（F12），看Network和Console标签是否有错误？

### 运行诊断脚本

```bash
cd D:\25CB1\src\module1_subscription
python VERIFY_CURRENT_STATE.py
```

查看输出，确认：
- ✓ app.py已更新
- ✓ PostgreSQL连接成功
- ✓ market_data表存在

### 检查PostgreSQL

```bash
# 连接数据库
psql -U postgres -d trading_db

# 查看是否有你添加的标的
SELECT level2_symbol, symbol_name, hot_value 
FROM market_data 
WHERE level3_type='INFO';

# 查看是否有级别数据
SELECT level2_symbol, level3_type 
FROM market_data 
WHERE level3_type IN ('L1','L2','L10');
```

---

## 🔧 特殊情况

### 情况1: 端口被占用

如果看到 `Address already in use`：

```bash
# 查找占用8001端口的进程
netstat -ano | findstr :8001

# 杀死进程（PID替换为实际的）
taskkill /PID <PID> /F

# 重新启动Flask
python app.py
```

### 情况2: PostgreSQL未运行

如果看到 `Database connection failed`：

```bash
# 检查PostgreSQL状态
psql --version

# 启动PostgreSQL（如果是Windows服务）
net start postgresql-x64-14  # 版本号可能不同
```

### 情况3: 表不存在

```bash
# 重建表
psql -U postgres -d trading_db < D:\25CB1\sql\create_tables.sql
```

---

## 📝 说明

新的 `app.py` 实现了：
- ✅ 所有数据存储在PostgreSQL中
- ✅ 证券名称、热度值、订阅级别都会正确保存
- ✅ 数据重启后保留
- ✅ 页面刷新后保留

这些改变**只有重启应用后才会生效**。

---

**最后更新**: 2025-10-16  
**关键词**: 重启 Python Flask 应用 必须
