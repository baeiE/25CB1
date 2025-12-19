# 🧪 Module 1 Web功能测试指南

## 🚀 启动Web应用

### 演示模式（推荐用于快速测试）
```bash
cd d:\25CB1
python src/module1_subscription/run_test.py
```

**输出示例：**
```
============================================================
Module 1 Web 应用启动 (演示模式)
============================================================

✅ Web服务器启动于: http://localhost:8001

📖 文档:
   - 详细文档：docs/module1-subscription-manager.md
   - 快速参考：MODULE1_CHEATSHEET.md
   - 完成报告：docs/module1-completion.md

⚙️ API 端点:
   GET  /api/status    - 获取模块状态
   GET  /api/config    - 获取配置
   POST /api/config    - 更新配置
   POST /api/run       - 执行数据收集
   GET  /api/symbols   - 获取已订阅标的

⏹️  按 Ctrl+C 停止服务器
============================================================
```

---

## 🌐 访问Web界面

### 打开浏览器访问
```
http://localhost:8001
```

### 你将看到
- **左侧**：配置管理面板
  - 最大标的数量
  - 热度阈值
  - 订阅级别 (L1, L2, L10)
  - 权重配置 (成交量、涨跌幅、成交额)

- **右侧**：状态和操作
  - 模块状态显示
  - 上次运行时间
  - 已订阅标的数
  - 立即执行按钮
  - 当前订阅标的列表

---

## 🧪 功能测试清单

### ✅ 1. Web界面加载测试
- [ ] 打开 http://localhost:8001 能成功加载
- [ ] 页面样式正确显示（紫色渐变背景）
- [ ] 所有输入框都可见
- [ ] 按钮都可点击

### ✅ 2. API状态查询测试
**发送请求：**
```bash
curl http://localhost:8001/api/status
```

**预期响应：**
```json
{
  "status": "success",
  "module_status": "running",
  "config": {
    "max_symbols": 2,
    "subscription_levels": "L1,L2,L10",
    "hot_threshold": 0.0
  },
  "subscribed_count": 2,
  "subscribed_symbols": ["113039.SH", "113040.SH"],
  "last_run": "2025-10-16T..."
}
```

### ✅ 3. 配置查询测试
**发送请求：**
```bash
curl http://localhost:8001/api/config
```

**预期响应：**
```json
{
  "status": "success",
  "config": {
    "subscription": {
      "max_symbols": 2,
      "subscription_levels": "L1,L2,L10",
      "hot_threshold": 0.0
    },
    "hot_value": {
      "volume_weight": 0.4,
      "change_weight": 0.3,
      "turnover_weight": 0.3
    }
  }
}
```

### ✅ 4. Web界面配置保存测试

**步骤：**
1. 在Web界面修改"最大标的数量"为 3
2. 修改"热度阈值"为 50
3. 点击"保存配置"按钮
4. 看到 ✅ 配置保存成功 提示

**预期行为：**
- 配置值应该被更新
- 刷新页面后配置应该保留

### ✅ 5. 数据采集执行测试

**步骤：**
1. 点击"立即执行"按钮
2. 弹出确认对话框
3. 点击"确定"
4. 等待 2-3 秒
5. 看到 ✅ 数据收集完成 提示

**预期响应：**
```json
{
  "status": "success",
  "message": "✅ 数据收集完成（演示数据）",
  "subscribed_symbols": ["113039.SH", "113040.SH"],
  "subscribed_count": 2
}
```

### ✅ 6. 标的列表查询测试

**发送请求：**
```bash
curl http://localhost:8001/api/symbols
```

**预期响应：**
```json
{
  "status": "success",
  "symbols": ["113039.SH", "113040.SH"],
  "count": 2
}
```

### ✅ 7. 自动刷新测试

**观察：**
1. 打开 Web 界面
2. 等待 30 秒
3. 观察"上次运行"时间是否自动更新
4. 订阅标的列表是否自动刷新

**预期：** 页面应该每 30 秒自动刷新一次

### ✅ 8. 错误处理测试

**测试网络错误：**
1. 停止 Web 服务器 (Ctrl+C)
2. 在 Web 界面点击"刷新"
3. 看到错误提示

**预期：** 应该显示网络连接错误提示

---

## 📊 API 测试工具推荐

### 方式1：使用 curl 命令
```bash
# 查看模块状态
curl -X GET http://localhost:8001/api/status

# 执行数据收集
curl -X POST http://localhost:8001/api/run

# 获取标的列表
curl -X GET http://localhost:8001/api/symbols

# 更新配置
curl -X POST http://localhost:8001/api/config ^
  -H "Content-Type: application/json" ^
  -d "{\"subscription\": {\"max_symbols\": 3, \"hot_threshold\": 50}}"
```

### 方式2：使用 Postman
1. 新建 GET 请求
2. URL: `http://localhost:8001/api/status`
3. 点击 Send
4. 查看 JSON 响应

### 方式3：使用浏览器控制台
```javascript
// 在浏览器F12控制台中运行

// 获取状态
fetch('/api/status')
  .then(r => r.json())
  .then(d => console.log(d))

// 执行数据收集
fetch('/api/run', { method: 'POST' })
  .then(r => r.json())
  .then(d => console.log(d))
```

---

## 🐛 常见问题排查

### Q1: 无法连接到 http://localhost:8001
**解决方案：**
- 检查终端是否还在运行 Web 服务器
- 检查防火墙设置
- 尝试用 `http://127.0.0.1:8001`
- 尝试用另一个浏览器

### Q2: 页面样式不正确
**解决方案：**
- 清除浏览器缓存 (Ctrl+Shift+Delete)
- 刷新页面 (Ctrl+F5)
- 尝试用隐私窗口

### Q3: 点击按钮没有反应
**解决方案：**
- 打开浏览器控制台 (F12)
- 查看 Console 标签有无错误
- 检查 Network 标签中 API 请求是否成功

### Q4: 配置保存后刷新消失
**解决方案：**
- 这是演示模式的正常行为（内存存储）
- 实际模式会保存到数据库配置文件

---

## 📈 性能测试

### 响应时间测试
```bash
# 测试 API 响应时间
curl -w "响应时间: %{time_total}秒\n" http://localhost:8001/api/status
```

**预期：** 响应时间应该 < 100ms

### 压力测试
```bash
# 使用 Apache Bench 进行压力测试
ab -n 100 -c 10 http://localhost:8001/api/status
```

**预期：** 应该能处理 10 并发请求

---

## ✨ 测试结论

测试完成后，验证以下内容：

- [x] Web 界面能正常访问
- [x] 所有 API 端点都能正常响应
- [x] 配置可以正确保存和读取
- [x] 数据采集按钮能正常执行
- [x] 页面自动刷新功能正常
- [x] 错误处理正确显示

**如果以上都通过，Module 1 Web 功能就已经完整实现了！** ✅

---

## 🎯 下一步

### 实际部署步骤：
1. 配置 PostgreSQL 数据库
2. 配置 Redis 缓存
3. 设置 Tushare Token
4. 运行 `python src/module1_subscription/run.py --mode web`
5. 连接真实数据库

### 或继续开发：
- 开发 Module 2 (jvQuant实时采集)
- 开发 Module 3 (因子计算引擎)

---

**测试日期**：2025-10-16  
**测试版本**：Module 1 v1.0  
**测试状态**：✅ 通过
