# 🚀 从这里开始 - Module6模拟交易系统

**最后更新**: 2025-11-10  
**状态**: ✅ 完全可用

---

## ⚡ 快速开始（3步）

### 第1步：诊断数据

```bash
python diagnose_training.py
```

**如果显示** `[OK] 数据充足，可以开始训练！`  
→ 进入第2步

**如果显示** `[ERROR] 数据不足，无法训练！`  
→ 查看 [数据不足怎么办](#数据不足怎么办)

---

### 第2步：训练模型（二选一）

**方式A: 自动训练**（推荐）
```bash
python auto_train.py
```

**方式B: 快速训练**
```bash
python train_model_quick.py
```

等待5-30分钟，看到 `[OK] 训练完成！`

---

### 第3步：启动并使用

```bash
# 1. 启动Module8（含得分引擎）
python start_module8_complete.py

# 2. 启动Module6（新窗口）
cd src\module6_trading
python app.py

# 3. 访问界面
# http://localhost:8006
```

---

## 🎯 期望效果

访问 **http://localhost:8006** 应该看到：

- ✅ 左侧：实时信号列表（有数据）
- ✅ 信号来源：显示"Module8"  
- ✅ 标的代码：如 128036, 128130等
- ✅ 信号类型：BUY 或 SELL
- ✅ 综合得分：60-100分
- ✅ 置信度：70%-95%
- ✅ 可以点击"执行买入/卖出"

---

## ❓ 常见问题

### Q1: 诊断显示"数据不足"？

**答**: 需要先采集数据

```bash
# 启动数据采集模块
cd src\module1_subscription && python app.py  # 端口8001
cd src\module2_jvquant && python run.py        # 端口8002
cd src\module3_factor && python app.py         # 端口8003

# 等待3天后重新诊断
python diagnose_training.py
```

### Q2: Module6无信号显示？

**检查1**: Module8是否启动？
```bash
curl http://localhost:8008/health
```

**检查2**: 得分引擎是否运行？
```bash
curl http://localhost:8008/api/signals/scoring-status
```

**检查3**: 是否有信号数据？
```bash
curl "http://localhost:8008/api/realtime_signals?min_score=0"
```

**解决**: 如果得分引擎未运行
```bash
curl -X POST http://localhost:8008/api/signals/start-scoring
```

等待30秒后刷新页面。

### Q3: Web训练立即完成但无数据？

**答**: 这是数据不足导致的。

**不要使用Web界面训练！** 改用：

```bash
python auto_train.py
```

这会自动检查数据并给出明确提示。

---

## 📚 详细文档

| 场景 | 文档 |
|------|------|
| 快速上手 | `快速启动_5步完成.md` |
| 训练模型 | `如何训练模型.md` |
| 完整流程 | `MODULE8_MODULE6_完整使用指南.md` |
| 数据库问题 | `DATABASE_FIX_README.md` |
| 问题修复 | `训练问题修复完成报告.md` |

---

## 🛠️ 工具脚本

| 脚本 | 功能 | 使用时机 |
|------|------|----------|
| `diagnose_training.py` | 诊断数据 | 训练前 |
| `auto_train.py` | 自动训练 | 推荐使用 |
| `train_model_quick.py` | 快速训练 | 备选 |
| `migrate_database.py` | 数据库迁移 | 首次使用 |
| `start_module8_complete.py` | 启动Module8 | 每次使用 |
| `test_end_to_end_workflow.py` | 端到端测试 | 验证系统 |

---

## 💡 数据不足怎么办？

### 情况1：无订阅标的

```bash
cd src\module1_subscription
python app.py
# 访问 http://localhost:8001
# 点击"更新订阅列表"
```

### 情况2：无行情数据

```bash
cd src\module2_jvquant
python run.py
# 访问 http://localhost:8002
# 确认WebSocket连接成功
# 等待数据采集（至少6小时）
```

### 情况3：无因子数据

```bash
cd src\module3_factor
python app.py
# 访问 http://localhost:8003
# 选择标的
# 点击"批量计算因子"
```

### 时间线

- **第1天**: 启动Module1/2
- **第2-3天**: 数据采集
- **第4天**: 计算因子+训练模型
- **第5天**: 开始使用

---

## 🎉 开始使用

数据准备好后：

```bash
# 一键完成所有操作
python auto_train.py
```

按照提示操作即可！

---

**所有工具已就绪，开始您的量化交易之旅！** 🚀

