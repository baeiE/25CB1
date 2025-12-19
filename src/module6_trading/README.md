# Module 6: 实时交易系统（模拟）

## ⚠️ 重要说明
**本模块仅用于模拟交易，不对接实盘券商接口。**
**所有交易均在内存中模拟执行，不会产生实际资金变动。**

## 模块信息
- **模块名称**: 实时交易系统（Simulation Trading System）
- **端口**: 8006
- **模式**: 仅模拟（Simulation Only）
- **依赖模块**: Module 2 (实时数据), Module 3 (因子计算)

## 功能概述

基于实时行情和因子值，自动监控拉升信号并模拟执行交易。

### ✅ 已实现功能

1. **信号监控**
   - 从Module 1读取订阅标的列表
   - 从Module 2读取实时L1行情数据
   - 从Module 3读取最新因子值
   - 基于因子权重计算综合信号

2. **模拟交易引擎**
   - 买入/卖出执行
   - 佣金和滑点计算
   - 持仓管理
   - 盈亏计算

3. **Web监控界面**
   - 实时信号展示
   - 持仓查看
   - 交易记录
   - 资金统计

### ❌ 未实现功能

- 券商接口对接（东财等）
- 实盘交易执行
- 完整风控系统
- 止损止盈自动触发
- 交易日志持久化

## 启动方法

### 1. 安装依赖
```bash
cd src/module6_trading
pip install -r requirements.txt
```

### 2. 配置参数
编辑 `configs/module6_config.yaml`

### 3. 启动服务
```bash
python app.py
```

### 4. 访问
打开浏览器：`http://localhost:8006`

## 配置说明

### 信号监控 (`signal_monitor`)
```yaml
surge_threshold: 0.7      # 买入信号阈值（拉升概率>70%）
exit_threshold: 0.6       # 卖出信号阈值
update_interval: 1        # 监控更新间隔（秒）
```

### 模拟交易 (`trading.simulation`)
```yaml
initial_capital: 1000000  # 初始资金
commission_rate: 0.0003   # 佣金费率
slippage: 0.0001          # 滑点
```

## 使用流程

1. **准备工作**
   - 确保Module 1已添加订阅标的
   - 确保Module 2正在采集数据
   - 确保Module 3已计算因子

2. **启动监控**
   - 访问 http://localhost:8006
   - 点击"启动监控"按钮

3. **查看结果**
   - 实时信号：左侧面板
   - 当前持仓：右上方
   - 交易记录：右下方

## 核心逻辑

### 信号生成
```python
# 1. 获取最新因子值（Module 3）
factor_data = db_manager.get_latest_factors(symbol, seconds=300)

# 2. 计算综合得分
composite_score = Σ (normalized_factor * weight)

# 3. 生成信号
if composite_score > 0.7:
    signal = 'buy'
elif composite_score < -0.6:
    signal = 'sell'
else:
    signal = 'hold'
```

### 买入逻辑
```python
# 1. 检查是否已有持仓
if symbol in positions:
    return

# 2. 使用15%资金买入
buy_amount = cash * 0.15
quantity = int(buy_amount / price / 100) * 100  # 向下取整到手

# 3. 计算成本（含佣金和滑点）
actual_price = price * (1 + slippage)
cost = quantity * actual_price + commission

# 4. 更新持仓
positions[symbol] = {...}
cash -= cost
```

### 卖出逻辑
```python
# 1. 检查持仓
if symbol not in positions:
    return

# 2. 计算收入（含佣金和滑点）
actual_price = price * (1 - slippage)
revenue = quantity * actual_price - commission

# 3. 计算盈亏
pnl = revenue - cost

# 4. 更新现金，移除持仓
cash += revenue
del positions[symbol]
```

## API接口

| 接口 | 方法 | 说明 |
|-----|------|------|
| `/api/status` | GET | 获取系统状态 |
| `/api/start` | POST | 启动信号监控 |
| `/api/stop` | POST | 停止信号监控 |
| `/api/signals` | GET | 获取实时信号 |
| `/api/positions` | GET | 获取当前持仓 |
| `/api/trades?date=YYYY-MM-DD` | GET | 获取交易记录 |

## 注意事项

### ⚠️ 模拟交易限制
1. **不执行实盘**：所有交易仅在内存中模拟
2. **数据延迟**：依赖Module 2的数据更新频率
3. **成交假设**：假设所有订单100%成交
4. **价格模拟**：使用最新价+滑点模拟成交价

### 📌 数据依赖
- **Module 1**: 订阅标的列表
- **Module 2**: 实时L1行情数据
- **Module 3**: 实时因子计算结果

### 🔒 风险提示
- 本系统仅供学习和研究使用
- 不对模拟结果的准确性做任何保证
- 实盘交易有风险，请谨慎操作

## 下一步扩展

如需实盘交易功能，需要：
1. 对接券商API（东财/华泰等）
2. 实现完整风控系统
3. 增加订单状态管理（挂单/撤单）
4. 实时仓位监控
5. 交易日志持久化到数据库

---

**总结**: Module 6提供了一个完整的模拟交易框架，可用于策略验证和信号监控，但不执行实盘交易。🤖

