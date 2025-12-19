# Module6 收益分析与回测系统 - 使用指南

## 概述

Module6 模拟交易系统现已增强，新增以下核心功能：
1. **自动交易**：基于 Module8 信号自动执行买卖
2. **历史回测**：基于历史信号生成交易数据
3. **收益分析**：完整的收益统计指标和可视化图表

## 一、系统架构

### 数据库表结构

系统新增/增强了以下数据库表：

- `trading_orders`：交易记录表（已增强，添加盈亏、持仓时长等字段）
- `positions`：持仓表（已优化）
- `trading_sessions`：交易会话表（新增）
- `equity_curve`：资金曲线表（新增）
- `position_history`：持仓历史表（新增）
- `v_daily_pnl`：每日盈亏视图（新增）
- `v_trading_stats`：交易统计视图（新增）

### 后端组件

- `PerformanceAnalyzer`：收益分析服务
- `HistoricalBacktester`：历史回测引擎
- `SimulationTradingEngine`：增强的模拟交易引擎

## 二、初始化设置

### 1. 执行数据库迁移

首先需要执行 SQL 脚本创建新表：

```bash
# 进入 PostgreSQL
psql -U postgres -d trading_db

# 执行 SQL 脚本
\i sql/module6_enhanced_tables.sql
```

或使用 Python：

```python
import psycopg2

conn = psycopg2.connect(
    host="localhost",
    port=5432,
    dbname="trading_db",
    user="postgres",
    password="postgres"
)

with open('sql/module6_enhanced_tables.sql', 'r', encoding='utf-8') as f:
    sql = f.read()
    cursor = conn.cursor()
    cursor.execute(sql)
    conn.commit()
    cursor.close()

conn.close()
print("✓ 数据库表结构创建完成")
```

### 2. 启动 Module6

```bash
cd d:\25CB1
python src\module6_trading\app.py
```

或使用批处理文件：

```bash
start_module6.bat
```

### 3. 访问系统

打开浏览器访问：http://localhost:8006

## 三、功能使用

### 1. 实时交易（第一个标签页）

#### 启用自动交易

1. **启动信号监控**：点击"信号监控"开关
2. **启用自动交易**：点击"自动交易"开关

#### 配置参数

在 `src/module6_trading/configs/module6_config.yaml` 中配置：

```yaml
auto_trading:
  enabled: true              # 启用自动交易
  max_positions: 5           # 最大持仓数
  position_size: 10000       # 单笔交易金额
  
  auto_buy:
    enabled: true
    min_score: 80            # 综合得分 >= 80 自动买入
    min_confidence: 0.70     # 置信度 >= 70%
    
  auto_sell:
    enabled: true
    signal_triggered: true   # 收到 SELL 信号时卖出
```

#### 手动执行交易

- 在信号卡片上点击"执行买入"或"执行卖出"按钮
- 系统会确认后执行交易

### 2. 收益分析（第二个标签页）

#### 关键指标

顶部卡片显示：
- **总资产**：当前总资金（现金 + 持仓市值）
- **总收益**：累计盈亏金额和收益率
- **胜率**：盈利交易占比
- **夏普比率**：风险调整后收益

#### 资金曲线图

- 展示总资产和累计盈亏的时间序列变化
- 可直观看到资金增长趋势

#### 每日盈亏图

- 柱状图显示每日盈亏
- 绿色表示盈利，红色表示亏损

#### 得分分布图

- 显示不同得分范围的交易次数和平均盈亏
- 帮助分析哪个得分区间的信号质量最好

#### 交易明细表

- 列出最近的交易记录
- 包括时间、标的、方向、价格、盈亏等信息

### 3. 历史回测（第三个标签页）

#### 执行回测

1. **设置参数**：
   - 开始日期：回测起始日期
   - 结束日期：回测结束日期
   - 最低得分：信号过滤阈值（默认 70）
   - 最大持仓：同时持有的最大标的数（默认 5）

2. **点击"开始回测"**

3. **查看结果**：
   - 回测完成后会显示汇总信息
   - 结果会保存到数据库

#### 回测历史

- 表格显示所有历史回测记录
- 点击"查看"按钮可在收益分析页面查看详细数据

## 四、API 接口说明

### 收益分析 API

#### 1. 获取收益统计

```
GET /api/performance/stats?session_id=xxx
```

返回：
```json
{
  "success": true,
  "data": {
    "total_orders": 100,
    "total_buys": 50,
    "total_sells": 50,
    "winning_trades": 35,
    "losing_trades": 15,
    "win_rate": 0.7,
    "total_pnl": 12500.50,
    "avg_pnl": 250.01,
    "best_trade": 1500.00,
    "worst_trade": -500.00,
    "profit_loss_ratio": 2.5,
    "max_drawdown": 2500.00,
    "max_drawdown_pct": 0.025,
    "sharpe_ratio": 1.8,
    "avg_hold_duration": 1800,
    "total_return_pct": 0.125
  }
}
```

#### 2. 获取资金曲线

```
GET /api/performance/equity_curve?session_id=xxx
```

#### 3. 获取每日盈亏

```
GET /api/performance/daily_pnl?days=30&session_id=xxx
```

#### 4. 获取交易分析

```
GET /api/performance/trades_analysis?limit=100&session_id=xxx
```

### 回测 API

#### 1. 执行回测

```
POST /api/backtest/run
Content-Type: application/json

{
  "start_date": "2024-11-01",
  "end_date": "2024-11-13",
  "min_score": 70,
  "signal_type": null,
  "max_positions": 5
}
```

#### 2. 获取回测结果列表

```
GET /api/backtest/results
```

## 五、数据流程

### 自动交易流程

```
Module8 生成信号
    ↓
Module6 监控循环获取信号
    ↓
判断是否启用自动交易
    ↓
检查信号阈值（得分、置信度）
    ↓
执行交易（买入/卖出）
    ↓
保存到 trading_orders 表
    ↓
更新 trading_sessions 表
```

### 历史回测流程

```
用户设置回测参数
    ↓
从 surge_predictions 表获取历史信号
    ↓
按时间顺序模拟交易
    ↓
计算盈亏和绩效指标
    ↓
保存结果到数据库
    ↓
展示回测摘要
```

### 收益分析流程

```
用户切换到收益分析标签页
    ↓
前端调用 API 接口
    ↓
PerformanceAnalyzer 从数据库查询数据
    ↓
计算统计指标
    ↓
返回 JSON 数据
    ↓
ECharts 渲染图表
```

## 六、常见问题

### 1. 回测无数据

**原因**：surge_predictions 表中没有对应时间段的数据

**解决方案**：
- 确保 Module8 已经运行并生成了历史预测数据
- 调整回测日期范围

### 2. 自动交易未执行

**原因**：
- 自动交易未启用
- 信号未达到阈值
- 资金不足

**排查步骤**：
1. 检查"自动交易"开关是否开启
2. 查看日志确认信号得分和置信度
3. 检查可用资金

### 3. 收益分析图表不显示

**原因**：
- 没有交易记录
- trading_orders 表中缺少必要字段

**解决方案**：
- 确保已执行数据库迁移脚本
- 执行至少一笔交易

### 4. 持仓价格不更新

**原因**：
- 数据库管理器未正确初始化
- market_data 表无最新数据

**解决方案**：
- 确保 Module2 正在运行并采集数据
- 检查 `update_positions()` 方法是否被调用

## 七、性能优化建议

1. **数据库索引**：SQL 脚本已自动创建必要索引
2. **定期清理**：定期归档历史交易记录
3. **资金曲线**：回测时每笔交易都记录资金曲线点，大量交易时可调整采样频率

## 八、日志说明

### 日志级别

- `INFO`：正常交易活动
- `DEBUG`：详细调试信息
- `WARNING`：警告（如资金不足、信号未达标）
- `ERROR`：错误信息

### 日志示例

```
[自动交易] 买入信号触发: 000001.SZ, 得分=85.50, 置信度=75.00%, 价格=¥12.50
[自动交易] ✓ 买入成功: 000001.SZ, 数量=800
[自动交易] 卖出信号触发: 000001.SZ, 置信度=65.00%, 价格=¥13.20
[自动交易] ✓ 卖出成功: 000001.SZ, 盈亏=¥560.00
```

## 九、下一步计划

可继续增强的功能：
- [ ] 实时推送交易通知
- [ ] 导出交易报告（PDF/Excel）
- [ ] 多策略回测对比
- [ ] 风控规则可视化配置
- [ ] 交易复盘分析工具

## 十、技术支持

如遇到问题，请查看：
1. 日志文件：`logs/module6.log`
2. 数据库连接：确保 PostgreSQL 正在运行
3. Module8 连接：确保 Module8 服务可访问

---

**更新日期**：2024-11-13  
**版本**：v2.0  
**作者**：AI Assistant

