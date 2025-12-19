# 信号监控与回测综合系统使用指南

## 概述

信号监控与回测综合系统是Module8的核心功能之一，整合了实时信号追踪、历史信号分析和策略回测验证，实现信号→回测→决策的完整闭环。

## 功能特性

### ✅ 已实现功能

1. **信号分组展示**
   - 按标的分组统计买入/卖出信号
   - 显示信号数量、平均置信度
   - 支持展开查看详细信号时间线

2. **信号详情查看**
   - 点击任意信号查看18个核心因子
   - 因子雷达图可视化
   - Attention权重热力图

3. **一键策略回测**
   - 选择多个标的同时回测
   - 自定义止损线、最大仓位
   - 实时展示权益曲线

4. **交易信号关联**
   - 回测交易明细关联触发信号
   - 点击交易高亮对应信号
   - 查看信号触发时的因子状态

5. **信号表现评估**
   - 买入/卖出信号成功率
   - 平均收益率统计
   - 误报率分析

## 访问方式

### 启动Module8服务

```bash
cd src/module8_surge_predictor
python app.py
```

服务将在 `http://localhost:8008` 启动

### 访问综合页面

浏览器打开：`http://localhost:8008/trading-signals`

## 使用流程

### 步骤1：查询信号

1. 选择日期范围（默认最近7天）
2. （可选）选择信号类型过滤（买入/卖出）
3. （可选）输入标的代码搜索
4. 点击 "🔍 查询信号" 按钮

### 步骤2：查看信号详情

1. 左侧显示按标的分组的信号列表
2. 点击标的行展开查看该标的所有信号
3. 点击任意信号查看因子雷达图

### 步骤3：选择标的进行回测

1. 勾选需要回测的标的（支持多选）
2. 右侧设置回测参数：
   - 止损线（默认-1.5%）
   - 最大仓位（默认30%）
3. 点击 "▶️ 运行回测" 按钮

### 步骤4：分析回测结果

1. 查看总收益率、夏普比率等关键指标
2. 观察权益曲线走势
3. 浏览交易明细列表
4. 点击交易记录关联查看触发信号

## API接口说明

### 1. 获取分组信号

**请求**：
```
GET /api/signals/grouped?start_date=2025-11-01&end_date=2025-11-04&signal_types=BUY,SELL
```

**响应**：
```json
{
  "status": "success",
  "data": [
    {
      "symbol": "128130.SZ",
      "stats": {
        "total": 45,
        "buy": 23,
        "sell": 22,
        "avg_confidence": 0.78
      },
      "latest_signal_time": "2025-11-04T14:30:00",
      "first_signal_time": "2025-11-01T09:35:00"
    }
  ]
}
```

### 2. 获取标的详细信号

**请求**：
```
GET /api/signals/detail/128130.SZ?start_date=2025-11-01&end_date=2025-11-04
```

**响应**：
```json
{
  "status": "success",
  "symbol": "128130.SZ",
  "signals": [
    {
      "timestamp": "2025-11-04T10:15:23",
      "type": "BUY",
      "probability": 0.85,
      "price": 123.45,
      "top_factors": {
        "BigOrderInflow": 2.3,
        "InstantReturn": 1.8,
        "VolumeConcentration": 2.1
      },
      "attention_weights": [[...], [...]],
      "pnl_if_acted": 12.50
    }
  ]
}
```

### 3. 运行回测

**请求**：
```
POST /api/backtest/run
Content-Type: application/json

{
  "symbols": ["128130.SZ", "127070.SZ"],
  "start_date": "2025-11-01",
  "end_date": "2025-11-04",
  "stop_loss": -0.015,
  "max_position_pct": 0.30
}
```

**响应**：
```json
{
  "status": "success",
  "backtest_id": "abc123",
  "metrics": {
    "total_return": 0.0523,
    "sharpe_ratio": 1.25,
    "max_drawdown": -0.032
  }
}
```

### 4. 获取回测交易信号

**请求**：
```
GET /api/backtest/trade-signals/abc123
```

**响应**：
```json
{
  "status": "success",
  "trades": [
    {
      "action": "BUY",
      "symbol": "128130.SZ",
      "time": "2025-11-03 10:15:23",
      "price": 125.30,
      "signal": {
        "prob_surge": 0.82,
        "top_factors": {...},
        "attention_weights": [...]
      }
    }
  ]
}
```

### 5. 获取信号表现

**请求**：
```
GET /api/signals/performance
```

**响应**：
```json
{
  "status": "success",
  "buy_signal_performance": {
    "total_signals": 150,
    "avg_confidence": 0.75,
    "win_rate": 0.68,
    "avg_pnl": 8.50
  },
  "sell_signal_performance": {
    "total_signals": 120,
    "avg_confidence": 0.72,
    "success_rate": 0.65
  }
}
```

## 数据库表结构

### surge_predictions（增强版）

```sql
CREATE TABLE surge_predictions (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(20) NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    
    -- 概率预测
    prob_stable DECIMAL(5,4),
    prob_surge DECIMAL(5,4),
    prob_end DECIMAL(5,4),
    predicted_label INT,
    
    -- 价格信息
    current_price DECIMAL(10,3),
    trigger_price DECIMAL(10,3),
    
    -- 信号信息（新增）
    signal_type VARCHAR(10),        -- 'BUY' / 'SELL' / 'HOLD'
    signal_strength DECIMAL(5,4),   -- 信号强度
    top_factors JSONB,               -- 前N重要因子
    attention_weights TEXT,          -- 注意力权重
    pnl_if_acted DECIMAL(10,2),     -- 假如执行的盈亏
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(symbol, timestamp)
);

-- 索引
CREATE INDEX idx_signal_type_time ON surge_predictions(signal_type, timestamp DESC);
CREATE INDEX idx_symbol_time ON surge_predictions(symbol, timestamp DESC);
```

### daily_signal_summary（物化视图）

```sql
CREATE MATERIALIZED VIEW daily_signal_summary AS
SELECT 
    symbol,
    DATE(timestamp) as trade_date,
    COUNT(*) FILTER (WHERE signal_type='BUY') as buy_signals,
    COUNT(*) FILTER (WHERE signal_type='SELL') as sell_signals,
    AVG(prob_surge) FILTER (WHERE signal_type='BUY') as avg_buy_confidence,
    jsonb_agg(...) as signal_timeline
FROM surge_predictions
WHERE predicted_label IN (1,2)
GROUP BY symbol, DATE(timestamp);
```

## 因子说明

### 18个核心因子分类

**价格动能（3个）**
- `InstantReturn`: 瞬时涨幅
- `Acceleration`: 加速度
- `PriceBreakout`: 突破强度

**量能特征（3个）**
- `BigOrderInflow`: 大单流入率
- `VolumeConcentration`: 量能聚集度
- `VPDivergence`: 量价背离度

**订单流（3个）**
- `OrderEatingSpeed`: 吃单速度
- `OrderWallStability`: 挂单墙稳定性
- `BigOrderWithdraw`: 大单撤离率

**市场情绪（2个）**
- `FollowStrength`: 跟风盘强度
- `ChaseRisk`: 追涨风险值

**拉升专用（7个）**
- `PulseIntensity`: 脉冲强度
- `ExhaustionCounter`: 衰竭计数器
- `VWAP`: 成交量加权均价
- `BigOrderRatio`: 大单占比
- `VolumeImpulse`: 量能脉冲
- `RSI14`: 相对强弱指标
- `Momentum`: 动量

## 常见问题

### Q1: 没有显示信号

**A**: 请检查：
1. Module2是否正常采集数据
2. Module3是否计算了因子
3. 是否有运行模型进行预测

### Q2: 回测运行失败

**A**: 可能原因：
1. 选择的日期范围内没有因子数据
2. 模型未加载（需先运行 `train.py`）
3. 标的代码不存在

### Q3: 因子雷达图显示异常

**A**: 检查：
1. 信号是否包含 `top_factors` 字段
2. 因子名称是否在 `FACTOR_CONFIG` 中定义
3. 浏览器控制台是否有JavaScript错误

## 性能优化建议

1. **使用物化视图**
   ```sql
   REFRESH MATERIALIZED VIEW daily_signal_summary;
   ```
   建议每日凌晨定时刷新

2. **添加数据库索引**
   - 已自动创建信号类型、时间戳索引
   - 如查询慢，可添加复合索引

3. **分页加载**
   - 当信号数量>1000时，考虑实现分页

4. **缓存策略**
   - 相同查询条件可缓存5分钟
   - 使用Redis缓存热点数据

## 下一步计划

- [ ] 实现信号高亮联动（点击交易→高亮信号）
- [ ] 添加信号导出Excel功能
- [ ] 支持WebSocket实时信号推送
- [ ] 实现因子对比分析（多个信号对比）
- [ ] 添加策略参数优化工具

## 相关文档

- [Module8 实施完成报告](../../MODULE8_实施完成报告.md)
- [Module8 API文档](./README.md)
- [因子计算说明](../module3_factor/README.md)

---

**更新时间**: 2025-11-04  
**版本**: 1.0.0

