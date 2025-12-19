# 🚀 Module 1 Web 服务器启动说明

## 📌 快速启动（推荐）

### 1️⃣ 打开PowerShell或CMD

### 2️⃣ 运行启动命令
```bash
cd d:\25CB1
python src/module1_subscription/run_test.py
```

### 3️⃣ 看到以下输出表示成功启动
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

### 方式1：点击链接（推荐）
**在浏览器中打开：**
```
http://localhost:8001
```

### 方式2：手动输入
在浏览器地址栏输入上面的URL

---

## ✨ Web界面功能

### 左侧面板 - 配置管理
- 修改最大标的数量
- 调整热度阈值
- 选择订阅级别 (L1, L2, L10)
- 配置权重参数
- 点击"保存配置"

### 右侧面板 - 状态显示
- 模块运行状态
- 上次运行时间
- 已订阅标的数量
- 点击"立即执行"运行数据采集
- 查看当前订阅标的列表

---

## 🧪 快速测试

### 测试1：加载Web界面
✅ 打开 http://localhost:8001
✅ 看到配置管理面板
✅ 看到状态显示面板

### 测试2：修改配置
1. 修改"最大标的数量"为 3
2. 点击"保存配置"
3. 看到 ✅ 配置保存成功 提示

### 测试3：执行数据采集
1. 点击"立即执行"
2. 弹出确认对话框
3. 点击"确定"
4. 看到 ✅ 数据收集完成 提示

### 测试4：查看已订阅标的
✅ 在右侧面板看到标的列表
✅ 显示标的代码和热度值

---

## 🔌 API 测试

### 获取模块状态
```bash
curl http://localhost:8001/api/status
```

### 执行数据采集
```bash
curl -X POST http://localhost:8001/api/run
```

### 获取已订阅标的
```bash
curl http://localhost:8001/api/symbols
```

---

## ⏹️ 停止服务器

在运行Web服务器的终端中按：
```
Ctrl + C
```

---

## 📚 更多文档

| 文档 | 说明 |
|-----|------|
| `MODULE1_TEST_GUIDE.md` | 详细测试指南 |
| `MODULE1_CHEATSHEET.md` | 快速参考 |
| `docs/module1-completion.md` | 完成报告 |
| `docs/module1-subscription-manager.md` | 详细说明 |

---

## 🎯 完成！

🎉 Module 1 Web功能已完全实现！

**下一步：**
- 测试所有功能
- 查看详细文档
- 开始开发Module 2

---

*启动指南 - 2025-10-16*
