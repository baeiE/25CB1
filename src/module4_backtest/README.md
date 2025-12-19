# Module 4: 回测系统

## 模块信息
- **模块名称**: 回测系统 (Backtest System)
- **端口**: 8004
- **依赖模块**: Module 2 (行情数据), Module 3 (因子值)

## 功能概述

基于历史行情数据和因子值进行策略回测，评估策略性能。

### ✅ 已实现功能

#### 后端
1. **数据库管理器** (`backend/db_manager.py`)
   - 读取L1/L2行情数据
   - 读取因子值
   - 保存回测结果
   - 查询可用标的和时间范围

2. **回测引擎** (`backend/backtest_engine.py`)
   - 模拟交易执行（买入/卖出）
   - 佣金和滑点计算
   - 仓位管理
   - 止损机制
   - 性能指标计算

3. **策略框架** (`backend/strategy_base.py`, `backend/strategies.py`)
   - 策略基类
   - 因子综合策略
   - 简单均线策略
   - 动量策略

#### 前端
1. **配置界面**
   - 标的选择
   - 时间范围设置
   - 策略选择和参数配置

2. **结果展示**
   - 8个核心性能指标
   - 交易明细表（占位）
   - 资金曲线图（占位）

3. **运行日志**
   - 实时显示回测进度

## 性能指标

| 指标名称 | 说明 |
|---------|------|
| 总收益率 | (最终权益 - 初始资金) / 初始资金 |
| 夏普比率 | 风险调整后收益 |
| 最大回撤 | 资金曲线的最大跌幅 |
| 胜率 | 盈利交易次数 / 总交易次数 |
| 盈亏比 | 总盈利 / 总亏损 |

## 启动方法

### 1. 安装依赖
```bash
cd src/module4_backtest
pip install -r requirements.txt
```

### 2. 配置数据库
编辑 `configs/module4_config.yaml`，确认数据库连接信息。

### 3. 启动服务
```bash
python app.py
```

### 4. 访问
打开浏览器：`http://localhost:8004`

## 配置说明

### 回测参数 (`configs/module4_config.yaml`)

```yaml
backtest:
  initial_capital: 1000000    # 初始资金
  commission_rate: 0.0003     # 佣金费率
  slippage: 0.0001            # 滑点
  max_position: 0.3           # 单标的最大仓位
  stop_loss: -0.015           # 止损线（-1.5%）
```

### 因子权重（因子综合策略）

```yaml
strategy:
  surge_monitor:
    factor_weights:
      instant_return: 1.8
      acceleration: 1.6
      big_order_inflow: 1.8
      # ... 其他因子
```

## 使用流程

1. **选择标的**: 从下拉列表中选择要回测的标的
2. **设置时间**: 系统会自动加载该标的的数据范围
3. **选择策略**: 选择一个回测策略
4. **调整参数**: 根据需要调整策略参数
5. **运行回测**: 点击"运行回测"按钮
6. **查看结果**: 查看性能指标和交易明细

## 内置策略

### 1. 因子综合策略
- **说明**: 基于多个因子加权生成交易信号
- **依赖**: Module 3的因子计算结果
- **参数**:
  - `start_threshold`: 开仓阈值（默认0.7）
  - `close_threshold`: 平仓阈值（默认0.6）

### 2. 简单均线策略
- **说明**: 快线上穿慢线买入，下穿卖出
- **参数**:
  - `fast_period`: 快线周期（默认5）
  - `slow_period`: 慢线周期（默认20）

### 3. 动量策略
- **说明**: 价格突破近期高点买入
- **参数**:
  - `lookback_period`: 回看周期（默认20）
  - `breakout_pct`: 突破百分比（默认0.02）

## 数据库表结构

### backtest_results（回测结果表）

```sql
CREATE TABLE IF NOT EXISTS backtest_results (
    id SERIAL PRIMARY KEY,
    backtest_name VARCHAR(200),
    symbol VARCHAR(20),
    start_date TIMESTAMP,
    end_date TIMESTAMP,
    initial_capital DECIMAL(15,2),
    final_capital DECIMAL(15,2),
    total_return DECIMAL(10,4),
    sharpe_ratio DECIMAL(10,4),
    max_drawdown DECIMAL(10,4),
    win_rate DECIMAL(10,4),
    total_trades INTEGER,
    win_trades INTEGER,
    lose_trades INTEGER,
    avg_win DECIMAL(15,2),
    avg_loss DECIMAL(15,2),
    profit_factor DECIMAL(10,4),
    config_json TEXT,
    trades_json TEXT,
    equity_curve_json TEXT,
    created_at TIMESTAMP
);
```

## API接口

| 接口 | 方法 | 说明 |
|-----|------|------|
| `/api/symbols` | GET | 获取可用标的列表 |
| `/api/date_range?symbol=XXX` | GET | 获取标的数据时间范围 |
| `/api/strategies` | GET | 获取可用策略列表 |
| `/api/run_backtest` | POST | 运行回测 |
| `/api/backtest_result/<id>` | GET | 获取历史回测结果 |

## 待完善功能

- [ ] 资金曲线图可视化（ECharts/Chart.js）
- [ ] 交易明细完整展示
- [ ] 历史回测结果查询
- [ ] 策略对比功能
- [ ] 参数优化功能
- [ ] 报告导出（HTML/Excel）

## 注意事项

1. **数据依赖**: 需要Module 2先采集行情数据
2. **因子依赖**: 因子综合策略需要Module 3先计算因子
3. **数据量**: 大量数据回测可能需要较长时间
4. **参数调整**: 不同市场环境需要调整策略参数

## 常见问题

### 问题1：未找到价格数据
**原因**: Module 2未采集该标的数据  
**解决**: 先在Module 1添加标的订阅，然后在Module 2采集数据

### 问题2：未找到因子数据
**原因**: Module 3未计算该标的的因子  
**解决**: 先在Module 3运行因子计算

### 问题3：回测时间过长
**原因**: 数据量太大  
**解决**: 缩小时间范围或使用数据采样

---

## 总结

Module 4提供了一个完整的回测框架：

✅ **回测引擎**: 模拟交易、性能计算  
✅ **策略框架**: 可扩展的策略基类  
✅ **Web界面**: 配置运行、结果展示  
✅ **数据库集成**: 读取行情/因子，保存结果

**下一步**: 完善可视化，开发更多策略！🚀


