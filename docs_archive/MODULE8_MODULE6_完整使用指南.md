# Module8 & Module6 完整使用指南

**版本**: v2.0  
**更新日期**: 2025-11-10  
**适用场景**: 从零开始到完整运行

---

## 📋 系统概述

### 核心模块

| 模块 | 端口 | 功能 | 状态 |
|------|------|------|------|
| Module1 | 8001 | 订阅标的管理 | 必需 |
| Module2 | 8002 | 实时数据采集 | 必需 |
| Module3 | 8003 | 因子计算引擎 | 必需 |
| Module8 | 8008 | 拉升预测引擎 | 核心 |
| Module6 | 8006 | 模拟交易系统 | 核心 |

### 完整数据流

```
Module1(订阅) → Module2(采集L1/L2/L10) → Module3(计算25因子) → PostgreSQL
                                                                      ↓
                                                            Module8(训练+预测)
                                                                      ↓
                                                          生成信号→surge_predictions
                                                                      ↓
                                                            Module6(获取信号)
                                                                      ↓
                                                            显示并执行模拟交易
```

---

## 🚀 快速开始（5步骤）

### 步骤0：数据库迁移（一次性）

**如果遇到 "字段composite_score不存在" 错误**：

```bash
python migrate_database.py
```

等待提示 "[OK] 迁移完成！"

---

### 步骤1：检查训练数据

```bash
python check_training_data.py
```

**预期输出**：
```
[OK] 标的数量充足 (>= 5)
[OK] 行情数据充足
[OK] 因子数据充足
[OK] 数据充足，可以开始训练！
```

**如果数据不足**：
1. 启动Module1更新订阅
2. 启动Module2采集数据（等待几小时）
3. 启动Module3计算因子
4. 重新检查

---

### 步骤2：训练模型

#### 方式A：快速训练（推荐）

```bash
python train_model_quick.py
```

按提示输入 `y` 确认，等待训练完成（5-30分钟）。

#### 方式B：手动训练

```bash
cd src/module8_surge_predictor
python train.py --days 7 --max-symbols 10 --epochs 50
```

**训练完成标志**：
```
[OK] 训练完成！
模型已保存: models/surge_predictor_best.pth
```

---

### 步骤3：启动Module8（含得分引擎）

#### 方式A：使用启动脚本

```bash
# Windows
start_module8_complete.bat

# 或 Python脚本
python start_module8_complete.py
```

#### 方式B：手动启动

```bash
# 1. 启动Flask服务
cd src/module8_surge_predictor
python app.py

# 2. 等待8秒，然后启动得分引擎
curl -X POST http://localhost:8008/api/signals/start-scoring
```

**验证**：
- 访问 http://localhost:8008 应该看到界面
- 日志显示 "[OK] 模型加载成功"
- 得分引擎状态：`curl http://localhost:8008/api/signals/scoring-status`

---

### 步骤4：启动Module6

```bash
cd src/module6_trading
python app.py
```

**验证日志**：
```
[OK] Module8信号客户端连接成功
[OK] 所有组件初始化完成
启动Module 6交易系统: http://0.0.0.0:8006
```

---

### 步骤5：访问和使用

#### Module6主界面（推荐）

访问：**http://localhost:8006**

功能：
- 左侧：实时信号列表（自动刷新）
- 右侧：系统控制、资金统计、持仓管理
- 操作：
  1. 查看信号（得分、置信度、价格）
  2. 点击"执行买入/卖出"手动交易
  3. 启用"自动交易"开关自动执行

#### Module8信号页面

访问：**http://localhost:8008/signal-ranking**

功能：
- 今日信号排名（按得分排序）
- 查看得分明细
- 直接触发Module6交易

---

## 📊 功能说明

### 1. 信号生成机制

**得分引擎**（30秒间隔）：
- 获取所有订阅标的
- 读取最近因子数据
- 使用LSTM模型预测
- 计算综合得分（0-100）
- 保存到surge_predictions表

**综合得分组成**：
- 模型置信度: 40%
- 价格动能: 15%
- 量能特征: 15%
- 订单流: 15%
- 拉升因子: 10%
- 市场情绪: 5%

### 2. 信号类型

- **BUY信号**: 拉升概率>70%，建议买入
- **SELL信号**: 结束概率>60%，建议卖出
- **HOLD**: 平稳状态，观望

### 3. 自动交易策略

**买入条件**（同时满足）：
- 信号类型 = BUY
- 综合得分 >= 80
- 置信度 >= 70%
- 未持有该标的
- 资金充足

**卖出条件**：
- 信号类型 = SELL
- 持有该标的
- 置信度 >= 60%

---

## ⚙️ 配置调整

### 调整得分引擎参数

编辑 `src/module8_surge_predictor/configs/module8_config.yaml`：

```yaml
scoring:
  interval_seconds: 30      # 计算间隔（秒）
  min_score_threshold: 60   # 最低得分阈值
```

### 调整自动交易参数

编辑 `src/module6_trading/configs/module6_config.yaml`：

```yaml
auto_trading:
  enabled: false            # 改为true启用
  auto_buy:
    min_score: 80           # 买入得分阈值
    min_confidence: 0.70    # 买入置信度阈值
```

修改后重启服务生效。

---

## 🔍 监控和维护

### 查看运行状态

```bash
# Module8得分引擎状态
curl http://localhost:8008/api/signals/scoring-status

# Module6系统状态
curl http://localhost:8006/api/status

# 自动交易状态
curl http://localhost:8006/api/auto_trading/status
```

### 查看信号数据

```bash
# Module8信号
curl "http://localhost:8008/api/realtime_signals?min_score=60&limit=10"

# Module6信号
curl http://localhost:8006/api/signals
```

### 数据库查询

```sql
-- 查看最近的信号
SELECT symbol, timestamp, signal_type, composite_score, prob_surge
FROM surge_predictions
WHERE timestamp > NOW() - INTERVAL '1 hour'
ORDER BY composite_score DESC
LIMIT 10;

-- 查看今日信号统计
SELECT 
    signal_type,
    COUNT(*) as count,
    AVG(composite_score) as avg_score
FROM surge_predictions
WHERE DATE(timestamp) = CURRENT_DATE
GROUP BY signal_type;
```

---

## 🧪 测试工具

### 1. 端到端测试

```bash
python test_end_to_end_workflow.py
```

检查所有模块连接、模型文件、信号数据等。

### 2. 数据检查

```bash
python check_training_data.py
```

检查是否有足够数据进行训练。

### 3. 集成测试

```bash
python test_module6_module8_integration.py
```

测试Module6和Module8的API对接。

---

## 🛠️ 常见问题

### Q1: Module6无信号显示

**检查清单**：
- [ ] Module8是否启动：`http://localhost:8008`
- [ ] 得分引擎是否运行：`curl http://localhost:8008/api/signals/scoring-status`
- [ ] 是否有信号数据：`curl http://localhost:8008/api/realtime_signals?min_score=0`
- [ ] 是否在交易时间：9:30-11:30, 13:00-15:00

**解决方案**：
1. 如果得分引擎未运行：`curl -X POST http://localhost:8008/api/signals/start-scoring`
2. 如果无信号数据：等待30秒让得分引擎生成
3. 如果非交易时间：等待或降低阈值测试

### Q2: 模型训练失败

**可能原因**：
- 因子数据不足（少于1000条）
- 标的数量太少（少于5个）
- 数据时间跨度不够（少于3天）

**解决方案**：
1. 运行 `python check_training_data.py` 检查
2. 启动Module2采集更多数据
3. 启动Module3计算因子
4. 等待数据积累后重新训练

### Q3: 自动交易不执行

**检查清单**：
- [ ] 监控开关已开启
- [ ] 自动交易开关已开启
- [ ] 配置中 `auto_trading.enabled = true`
- [ ] 信号得分达到阈值（默认80分）
- [ ] 信号置信度达到阈值（默认70%）

**调试方法**：
1. 查看Module6日志中的"自动买入/卖出"信息
2. 降低阈值测试：修改 `module6_config.yaml`
3. 手动执行交易验证功能

### Q4: 数据库字段错误

**错误信息**：`字段 "composite_score" 不存在`

**解决方案**：
```bash
python migrate_database.py
```

---

## 📈 性能优化建议

### 1. 数据采集优化
- Module2：保持三通道连接稳定
- 定期清理旧数据（30天以上）

### 2. 因子计算优化
- Module3：使用批量计算
- 建立因子数据索引

### 3. 模型优化
- 定期重新训练（每周一次）
- 使用最近数据增量训练
- 监控模型准确率

### 4. 信号过滤优化
- 根据实际效果调整得分阈值
- 记录信号准确率
- 优化因子权重

---

## 📚 脚本和工具清单

| 脚本 | 功能 | 使用场景 |
|------|------|----------|
| `migrate_database.py` | 数据库迁移 | 首次使用或升级 |
| `check_training_data.py` | 数据检查 | 训练前 |
| `train_model_quick.py` | 快速训练 | 模型训练 |
| `start_module8_complete.bat/.py` | Module8完整启动 | 每次启动 |
| `test_end_to_end_workflow.py` | 端到端测试 | 验证系统 |
| `test_module6_module8_integration.py` | 集成测试 | 对接验证 |

---

## 🎯 典型使用场景

### 场景1：首次部署

```bash
# 1. 数据库迁移
python migrate_database.py

# 2. 检查数据
python check_training_data.py

# 3. 如果数据不足，启动数据采集
cd src/module1_subscription && python app.py  # 端口8001
cd src/module2_jvquant && python run.py        # 端口8002
cd src/module3_factor && python app.py         # 端口8003

# 4. 等待数据积累（至少3天）

# 5. 训练模型
python train_model_quick.py

# 6. 启动Module8
python start_module8_complete.py

# 7. 启动Module6
cd src/module6_trading && python app.py

# 8. 访问 http://localhost:8006
```

### 场景2：日常使用

```bash
# 1. 启动Module8（包括得分引擎）
start_module8_complete.bat

# 2. 启动Module6
cd src/module6_trading && python app.py

# 3. 访问界面开始交易
http://localhost:8006
```

### 场景3：模型重训练

```bash
# 1. 停止Module8和Module6

# 2. 检查新数据
python check_training_data.py

# 3. 重新训练
python train_model_quick.py

# 4. 重启服务
python start_module8_complete.py
cd src/module6_trading && python app.py
```

---

## 📊 监控指标

### Module8监控

访问 http://localhost:8008

- 实时预测状态
- 得分引擎统计
- 模型性能指标
- 信号生成数量

### Module6监控

访问 http://localhost:8006

- 系统监控状态
- 自动交易状态
- 资金和持仓
- 今日交易统计

---

## ⚠️ 重要提示

### 1. 仅模拟交易

- 所有交易仅在内存中模拟
- 不对接实盘券商
- 不产生实际资金变动
- 适合策略测试和验证

### 2. 交易时间限制

- 得分引擎只在交易时间运行
- 交易时间：9:30-11:30, 13:00-15:00
- 非交易时间可能无信号

### 3. 数据依赖

- Module8依赖Module3的因子数据
- 因子数据依赖Module2的行情数据
- 确保数据采集链路完整

### 4. 模型更新

- 建议每周重新训练一次
- 使用最近数据保持模型准确性
- 监控模型性能指标

---

## 📞 故障排查

### 1. 模块无法启动

**检查**：
- 端口是否被占用
- Python依赖是否安装
- 配置文件是否正确

**工具**：
```bash
# 查看端口占用
netstat -ano | findstr ":8006"
netstat -ano | findstr ":8008"
```

### 2. 无信号数据

**原因排查**：
1. 得分引擎未启动
2. 非交易时间
3. 模型文件不存在
4. 因子数据不足

**解决**：
```bash
# 检查得分引擎
curl http://localhost:8008/api/signals/scoring-status

# 启动得分引擎
curl -X POST http://localhost:8008/api/signals/start-scoring

# 检查信号
curl "http://localhost:8008/api/realtime_signals?min_score=0"
```

### 3. Module6显示"Module8未连接"

**检查**：
- Module8是否启动
- 端口8008是否可访问
- 防火墙设置

**测试**：
```bash
curl http://localhost:8008/health
```

---

## 📝 文档索引

| 文档 | 内容 |
|------|------|
| `DATABASE_FIX_README.md` | 数据库错误快速修复 |
| `docs/DATABASE_MIGRATION_GUIDE.md` | 数据库迁移详细指南 |
| `docs/MODULE6_MODULE8_INTEGRATION.md` | 对接技术文档 |
| `docs/MODULE6_MODULE8_FIX_REPORT.md` | 问题修复报告 |
| `MODULE6_QUICKSTART.md` | Module6快速启动 |
| `QUICK_FIX_SUMMARY.md` | 修复摘要 |
| `数据库迁移完成报告.md` | 迁移报告 |

---

## 🎓 学习资源

### Module8文档
- `src/module8_surge_predictor/README.md` - 完整功能说明
- `src/module8_surge_predictor/QUICKSTART_SCORING.md` - 得分系统说明
- `src/module8_surge_predictor/MODULE8_SCORING_UPGRADE_GUIDE.md` - 升级指南

### Module6文档
- `src/module6_trading/README.md` - 模拟交易说明

---

## 🎉 成功标志

当一切正常运行时，您应该看到：

### Module8 (http://localhost:8008)
- ✅ 主页显示实时监控数据
- ✅ /signal-ranking 显示今日排名
- ✅ 得分引擎状态：运行中
- ✅ 有标的信号数据

### Module6 (http://localhost:8006)
- ✅ 左侧显示实时信号列表
- ✅ 信号来源显示"Module8"
- ✅ 有BUY/SELL信号卡片
- ✅ 可以执行买入/卖出
- ✅ 持仓和统计正常更新

---

## 🚦 使用流程示例

### 1. 手动交易流程

```
1. 访问 http://localhost:8006
2. 查看左侧信号列表
3. 选择一个BUY信号（得分>80）
4. 点击"执行买入"
5. 确认交易
6. 右侧持仓列表更新
7. 该标的BUY信号消失
8. 等待SELL信号出现
9. 点击"执行卖出"
10. 查看盈亏
```

### 2. 自动交易流程

```
1. 访问 http://localhost:8006
2. 开启"信号监控"开关
3. 开启"自动交易"开关
4. 系统自动执行：
   - BUY信号（得分>=80, 置信度>=70%）
   - SELL信号（持仓中，置信度>=60%）
5. 实时查看持仓和交易记录
6. 监控盈亏情况
```

---

## 📅 维护计划

### 每日
- 查看交易统计
- 检查持仓盈亏
- 验证信号准确性

### 每周
- 重新训练模型（使用最新数据）
- 调整策略参数
- 分析交易表现

### 每月
- 数据库清理（删除30天以上旧数据）
- 性能优化
- 策略回测验证

---

**祝交易顺利！** 🎉

如有问题，请参考相关文档或检查日志文件。

---

**编制**: AI Assistant  
**最后更新**: 2025-11-10

