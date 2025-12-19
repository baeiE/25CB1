# Module6 模拟交易系统 - 完整功能使用指南

## 🎯 系统概述

Module6 是一个功能完整的**模拟交易系统**，具备以下核心能力：

1. ✅ **自动交易**：基于 Module8 信号自动买卖
2. ✅ **实时监控**：Module8 打分系统自动启动和监控
3. ✅ **收益分析**：17+ 专业指标 + 4 个可视化图表
4. ✅ **历史回测**：验证策略效果
5. ✅ **智能恢复**：打分系统异常自动重启

---

## 📚 目录

1. [快速启动](#快速启动)
2. [核心功能](#核心功能)
3. [自动交易配置](#自动交易配置)
4. [Module8集成](#module8集成)
5. [收益分析](#收益分析)
6. [历史回测](#历史回测)
7. [API接口](#api接口)
8. [故障排查](#故障排查)

---

## 🚀 快速启动

### 前置要求

- ✅ PostgreSQL 运行中
- ✅ Module8 运行中（http://localhost:8008）
- ✅ 数据库表已创建

### 启动流程

#### 1. 执行数据库迁移（首次使用）

```bash
psql -U postgres -d trading_db -f sql/module6_enhanced_tables.sql
```

#### 2. 启动 Module6

```bash
cd d:\25CB1
python src/module6_trading/app.py
```

#### 3. 观察启动日志

应该看到：
```
✓ Module8信号客户端连接成功
尝试自动启动 Module8 实时打分...
✓ Module8 实时打分已自动启动
✓ 打分监控线程已启动
启动Module 6交易系统: http://0.0.0.0:8006
```

#### 4. 访问界面

浏览器打开：**http://localhost:8006**

#### 5. 启用自动交易

1. 检查"Module8 状态"面板：
   - Module8 状态：**已连接** ✅
   - 实时打分：**运行中** ✅

2. 打开 **信号监控** 开关

3. 打开 **自动交易** 开关

4. 完成！系统将自动交易

---

## 🎮 核心功能

### 功能 1：实时交易

**位置**：实时交易标签页

**功能说明**：
- 显示 Module8 实时信号
- 手动执行买卖
- 自动执行买卖（启用开关后）
- 实时持仓监控
- 资金统计

**操作说明**：
1. 信号会自动刷新（5秒间隔）
2. 点击信号卡片上的按钮可手动交易
3. 启用自动交易后，满足条件的信号会自动执行

### 功能 2：收益分析

**位置**：收益分析标签页

**功能说明**：
- **关键指标**：总资产、总收益、胜率、夏普比率
- **资金曲线图**：总资产和累计盈亏变化
- **每日盈亏图**：柱状图显示每日表现
- **得分分布图**：分析不同得分区间的效果
- **交易明细表**：查看所有交易记录

**操作说明**：
1. 切换到"收益分析"标签页
2. 数据自动加载
3. 可以滚动查看详细交易记录

### 功能 3：历史回测

**位置**：历史回测标签页

**功能说明**：
- 基于历史 Module8 信号模拟交易
- 验证策略效果
- 生成完整的绩效报告

**操作说明**：
1. 设置开始/结束日期
2. 配置最低得分（默认 70）
3. 配置最大持仓（默认 5）
4. 点击"开始回测"
5. 查看回测结果

### 功能 4：Module8 集成（新）

**位置**：实时交易标签页 - Module8 状态面板

**功能说明**：
- 自动启动 Module8 实时打分
- 后台监控打分系统健康（每30秒）
- 异常自动重启
- 手动控制打分系统

**操作说明**：
- **启动打分**：点击"启动打分"按钮
- **停止打分**：点击"停止打分"按钮
- **查看状态**：观察状态指示器

---

## ⚙️ 自动交易配置

### 配置文件位置

`src/module6_trading/configs/module6_config.yaml`

### 关键配置项

```yaml
# 自动交易配置
auto_trading:
  enabled: true              # 启用自动交易（在 UI 中控制）
  max_positions: 5           # 最大持仓数量
  position_size: 10000       # 单笔交易金额（元）
  
  # 自动买入条件
  auto_buy:
    enabled: true
    min_score: 80            # 综合得分 >= 80
    min_confidence: 0.70     # 置信度 >= 70%
    
  # 自动卖出条件
  auto_sell:
    enabled: true
    signal_triggered: true   # 收到 SELL 信号时卖出
```

### 买入条件详解

系统在以下所有条件满足时自动买入：

1. ✅ 信号监控：已启动
2. ✅ 自动交易：已启用
3. ✅ Module8 打分：运行中
4. ✅ 信号类型：BUY
5. ✅ 综合得分：>= 80（可配置）
6. ✅ 置信度：>= 70%（可配置）
7. ✅ 未持有该标的
8. ✅ 持仓数量：< 5（可配置）
9. ✅ 可用资金：足够（15%资金）

### 卖出条件详解

系统在以下所有条件满足时自动卖出：

1. ✅ 信号监控：已启动
2. ✅ 自动交易：已启用
3. ✅ Module8 打分：运行中
4. ✅ 信号类型：SELL
5. ✅ 置信度：>= 60%（可配置）
6. ✅ 已持有该标的

---

## 🔗 Module8 集成

### 自动启动机制

```
Module6 启动
   ↓
检查 Module8 连接
   ↓
调用 /api/signals/start-scoring
   ↓
Module8 开始实时打分
   ↓
启动后台监控线程
   ↓
每 30 秒健康检查
   ↓
异常时自动重启
```

### 配置项

```yaml
module8_integration:
  enabled: true                           # 启用集成
  module8_url: "http://localhost:8008"    # Module8 地址
  api_timeout: 5                          # API 超时（秒）
  fallback_to_local: true                 # 降级到本地信号
  auto_start_scoring: true                # 自动启动打分 ⭐
  scoring_health_check_interval: 30       # 健康检查间隔 ⭐
  auto_restart_on_failure: true           # 自动重启 ⭐
```

### 状态监控

**UI 显示**：
- 🟢 **已连接** - Module8 服务正常
- 🟢 **运行中** - 实时打分正在执行
- 🔴 **未连接** - Module8 服务不可用
- ⚪ **已停止** - 打分系统未运行

**后台日志**：
```
[打分监控] 打分系统运行正常              # 正常状态
[打分监控] 健康检查失败: 打分系统未运行  # 异常检测
[打分监控] 尝试自动重启打分系统...      # 自动恢复
[打分监控] ✓ 打分系统已自动重启         # 恢复成功
```

---

## 📊 收益分析

### 基础指标（10个）

| 指标 | 说明 |
|------|------|
| total_orders | 总交易次数 |
| total_buys | 买入次数 |
| total_sells | 卖出次数 |
| winning_trades | 盈利交易数 |
| losing_trades | 亏损交易数 |
| win_rate | 胜率 |
| total_pnl | 总盈亏 |
| avg_pnl | 平均盈亏 |
| best_trade | 最佳交易 |
| worst_trade | 最差交易 |

### 进阶指标（7个）

| 指标 | 说明 | 计算公式 |
|------|------|----------|
| profit_loss_ratio | 盈亏比 | 平均盈利 / 平均亏损 |
| max_drawdown | 最大回撤（金额） | max(峰值 - 谷值) |
| max_drawdown_pct | 最大回撤率 | 回撤 / 峰值 |
| sharpe_ratio | 夏普比率 | (年化收益 - 无风险利率) / 收益波动率 |
| calmar_ratio | 卡尔马比率 | 年化收益 / 最大回撤率 |
| avg_hold_duration | 平均持仓时长 | 秒数 |
| total_return_pct | 总收益率 | 总盈亏 / 初始资金 |

### 可视化图表

1. **资金曲线图**
   - X轴：时间
   - Y轴：总资产、累计盈亏
   - 类型：折线图 + 面积图

2. **每日盈亏图**
   - X轴：日期
   - Y轴：当日盈亏
   - 类型：柱状图（绿色=盈利，红色=亏损）

3. **得分分布图**
   - X轴：得分区间（<60, 60-70, 70-80, 80-90, 90+）
   - Y轴：交易次数、平均盈亏
   - 类型：柱状图 + 折线图组合

4. **交易明细表**
   - 显示最近50笔交易
   - 包含：时间、标的、方向、价格、盈亏、持仓时长

---

## 🔄 历史回测

### 使用场景

- 验证策略参数效果
- 对比不同得分阈值的表现
- 评估风险收益特征

### 回测参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| start_date | 开始日期 | - |
| end_date | 结束日期 | - |
| min_score | 最低综合得分 | 70 |
| max_positions | 最大持仓数 | 5 |

### 回测结果

执行完成后显示：
- 总交易次数
- 胜率
- 总收益
- 收益率
- 夏普比率
- 最大回撤

结果保存到数据库，可在"回测历史"中查看。

### 查看详细结果

点击回测记录的"查看"按钮，会跳转到收益分析页面展示该次回测的详细数据。

---

## 🔌 API 接口

### 交易控制 API

```bash
# 启动信号监控
POST /api/start

# 停止信号监控
POST /api/stop

# 获取系统状态
GET /api/status

# 启用/停用自动交易
POST /api/auto_trading/toggle
Content-Type: application/json
{"enabled": true}

# 手动执行交易
POST /api/execute_signal
Content-Type: application/json
{
  "symbol": "000001.SZ",
  "signal_type": "BUY",
  "score": 85.5,
  "confidence": 0.75,
  "price": 12.50
}
```

### Module8 集成 API（新）

```bash
# 启动 Module8 实时打分
POST /api/module8/start_scoring

# 停止 Module8 实时打分
POST /api/module8/stop_scoring

# 获取打分系统状态
GET /api/module8/scoring_status
```

### 收益分析 API

```bash
# 获取统计指标
GET /api/performance/stats

# 获取资金曲线
GET /api/performance/equity_curve

# 获取每日盈亏
GET /api/performance/daily_pnl?days=30

# 获取交易分析
GET /api/performance/trades_analysis?limit=100
```

### 回测 API

```bash
# 执行回测
POST /api/backtest/run
Content-Type: application/json
{
  "start_date": "2024-11-01",
  "end_date": "2024-11-13",
  "min_score": 70,
  "max_positions": 5
}

# 获取回测结果列表
GET /api/backtest/results
```

---

## 🎛️ 自动交易配置

### 推荐配置（保守型）

```yaml
auto_trading:
  max_positions: 3           # 最大持仓3个
  
  auto_buy:
    min_score: 85            # 得分 >= 85
    min_confidence: 0.75     # 置信度 >= 75%
    
  auto_sell:
    signal_triggered: true
```

### 推荐配置（激进型）

```yaml
auto_trading:
  max_positions: 8           # 最大持仓8个
  
  auto_buy:
    min_score: 70            # 得分 >= 70
    min_confidence: 0.65     # 置信度 >= 65%
    
  auto_sell:
    signal_triggered: true
```

### 推荐配置（均衡型，默认）

```yaml
auto_trading:
  max_positions: 5           # 最大持仓5个
  
  auto_buy:
    min_score: 80            # 得分 >= 80
    min_confidence: 0.70     # 置信度 >= 70%
    
  auto_sell:
    signal_triggered: true
```

---

## 🔍 故障排查

### 问题 1：信号显示"待计算"

**症状**：信号列表空或显示"待计算"

**原因**：Module8 实时打分未运行

**解决方案**：
1. 查看"Module8 状态"面板
2. 如果显示"已停止"，点击"启动打分"按钮
3. 或等待30秒，自动监控会重启

**验证**：
```bash
# 检查 Module8 打分状态
curl http://localhost:8008/api/signals/scoring-status

# 手动启动打分
curl -X POST http://localhost:8008/api/signals/start-scoring
```

### 问题 2：自动交易未执行

**症状**：有信号但不自动交易

**原因**：
- 信号未达阈值
- 已达最大持仓
- 资金不足

**解决方案**：
1. 查看日志：
   ```
   {symbol}: BUY信号未达标 (得分=75.00, 置信度=65.00%)
   ```
2. 降低阈值配置（如果合理）
3. 检查可用资金

### 问题 3：Module8 连接失败

**症状**：Module8 状态显示"未连接"

**原因**：Module8 服务未启动

**解决方案**：
```bash
# 启动 Module8
python src/module8_surge_predictor/app.py

# 检查端口
netstat -ano | findstr ":8008"
```

### 问题 4：打分系统频繁重启

**症状**：日志频繁显示重启信息

**原因**：
- Module8 不稳定
- 网络问题

**解决方案**：
1. 检查 Module8 日志
2. 增加健康检查间隔：
   ```yaml
   scoring_health_check_interval: 60  # 改为60秒
   ```
3. 或禁用自动重启：
   ```yaml
   auto_restart_on_failure: false
   ```

---

## 📋 日常使用检查清单

### 每日启动

- [ ] 启动 Module8：`python src/module8_surge_predictor/app.py`
- [ ] 启动 Module6：`python src/module6_trading/app.py`
- [ ] 访问界面：http://localhost:8006
- [ ] 检查 Module8 状态：已连接 + 运行中
- [ ] 启用信号监控
- [ ] 启用自动交易

### 定期检查

- [ ] 查看收益统计（每日）
- [ ] 检查交易明细（每日）
- [ ] 分析得分分布（每周）
- [ ] 执行历史回测（每周）
- [ ] 优化策略参数（每月）

### 异常处理

- [ ] 检查日志中的错误信息
- [ ] 验证数据库连接
- [ ] 重启相关服务
- [ ] 查看 Module8 状态

---

## 💡 使用技巧

### 技巧 1：优化买入阈值

通过回测找到最佳得分阈值：

1. 执行多次回测，使用不同的 `min_score`（70, 75, 80, 85, 90）
2. 对比收益率和夏普比率
3. 选择最优阈值

### 技巧 2：分析得分分布

在收益分析页面查看"得分分布图"：

- 如果 80-90 区间盈利最多 → 提高阈值到 80
- 如果 70-80 区间也稳定盈利 → 可以降低阈值到 70

### 技巧 3：控制持仓数量

根据市场情况调整 `max_positions`：

- 牛市：增加到 8-10
- 震荡市：保持 5
- 熊市：降低到 2-3

### 技巧 4：监控资金曲线

定期查看资金曲线图：

- 如果持续上升 → 策略有效
- 如果大幅波动 → 考虑增加风控
- 如果持续下降 → 暂停自动交易，优化策略

---

## 🎓 进阶功能

### 自定义会话

可以通过 API 指定 session_id 查看特定会话的数据：

```bash
# 查看特定回测会话的收益
curl http://localhost:8006/api/performance/stats?session_id=backtest_20241113_100000_abc123

# 查看特定会话的资金曲线
curl http://localhost:8006/api/performance/equity_curve?session_id=backtest_20241113_100000_abc123
```

### 导出数据

使用 SQL 导出交易记录：

```sql
-- 导出今日交易
COPY (
  SELECT symbol, order_side, price, quantity, pnl, pnl_pct, created_at
  FROM trading_orders
  WHERE DATE(created_at) = CURRENT_DATE
  ORDER BY created_at
) TO 'D:/25CB1/exports/trades_today.csv' WITH CSV HEADER;
```

---

## 📞 技术支持

### 日志文件

- **Module6 日志**：`logs/module6.log`
- **交易日志**：日志中搜索 `[自动交易]`
- **监控日志**：日志中搜索 `[打分监控]`

### 数据库检查

```sql
-- 检查表是否存在
SELECT tablename FROM pg_tables 
WHERE tablename IN ('trading_orders', 'trading_sessions', 'equity_curve', 'position_history');

-- 检查视图是否存在
SELECT viewname FROM pg_views 
WHERE viewname IN ('v_daily_pnl', 'v_trading_stats');

-- 检查数据量
SELECT 
  'trading_orders' as table_name, COUNT(*) as count FROM trading_orders
UNION ALL
SELECT 'positions', COUNT(*) FROM positions
UNION ALL
SELECT 'trading_sessions', COUNT(*) FROM trading_sessions
UNION ALL
SELECT 'equity_curve', COUNT(*) FROM equity_curve;
```

### 服务检查

```bash
# 检查端口占用
netstat -ano | findstr ":8006"
netstat -ano | findstr ":8008"

# 测试 API 连通性
curl http://localhost:8006/api/status
curl http://localhost:8008/api/realtime/status
```

---

## 🎉 总结

### 系统特点

- ✅ **全自动**：无需人工干预，自动执行买卖
- ✅ **高可用**：打分系统异常自动恢复
- ✅ **可视化**：完整的收益分析图表
- ✅ **可回测**：验证策略效果
- ✅ **可配置**：灵活的参数调整

### 核心优势

1. **智能监控**：后台自动检查和恢复
2. **实时反馈**：UI 状态实时更新
3. **完整记录**：所有交易保存到数据库
4. **专业分析**：17+ 专业绩效指标

### 下一步建议

1. 执行数据库迁移
2. 启动系统测试
3. 小额资金试运行
4. 根据收益情况优化参数
5. 逐步扩大交易规模

---

**文档版本**：v2.1  
**更新日期**：2024-11-13  
**系统版本**：Module6 v2.1 + Module8 自动集成

