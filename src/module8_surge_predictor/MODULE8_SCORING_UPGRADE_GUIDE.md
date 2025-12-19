# Module8 综合得分系统升级完成报告

**升级日期**: 2025-11-06  
**版本**: v2.0.0  
**状态**: ✅ 核心功能已完成

---

## 📋 升级概述

本次升级为Module8添加了基于18个因子的综合得分系统，实现了交易时间内的实时排名功能。

### 新增功能

1. ✅ **综合得分计算** - 基于模型预测和18个因子的多维度评分
2. ✅ **今日排名页面** - 实时显示所有标的按得分排序
3. ✅ **自动化引擎** - 交易时间内每30秒自动计算得分
4. ✅ **得分明细** - 可视化展示各因子贡献度
5. ✅ **交易时间过滤** - 只显示交易时间内的信号

---

## 🎯 综合得分算法

### 得分组成（0-100分）

```
综合得分 = 
    模型置信度 × 40% +
    价格动能   × 15% +
    量能特征   × 15% +
    订单流     × 15% +
    拉升因子   × 10% +
    市场情绪   × 5%
```

### 因子分组

| 组别 | 权重 | 因子列表 |
|------|------|----------|
| 模型置信度 | 40% | prob_surge (模型预测概率) |
| 价格动能 | 15% | InstantReturn, Acceleration, PriceBreakout |
| 量能特征 | 15% | BigOrderInflow, VolumeConcentration, VPDivergence |
| 订单流 | 15% | OrderEatingSpeed, OrderWallStability, BigOrderRatio |
| 拉升因子 | 10% | PulseIntensity, VolumeImpulse, ExhaustionCounter |
| 市场情绪 | 5% | FollowStrength, ChaseRisk |

---

## 📁 新增文件清单

### 后端文件

1. **score_calculator.py** - 综合得分计算器
   - 路径: `src/module8_surge_predictor/backend/score_calculator.py`
   - 功能: 实现多维度得分计算逻辑

2. **score_engine.py** - 实时得分引擎
   - 路径: `src/module8_surge_predictor/backend/realtime/score_engine.py`
   - 功能: 后台自动计算所有标的得分

### 前端文件

3. **signal_ranking.html** - 排名页面
   - 路径: `src/module8_surge_predictor/web/templates/signal_ranking.html`
   - 功能: 展示今日信号排名

4. **signal_ranking.js** - 页面交互
   - 路径: `src/module8_surge_predictor/web/static/js/signal_ranking.js`
   - 功能: 实现自动刷新、详情展示等功能

### 修改文件

5. **app.py** - 添加新API端点
   - `/api/signals/today-ranking` - 获取今日排名
   - `/api/signals/start-scoring` - 启动得分引擎
   - `/api/signals/stop-scoring` - 停止得分引擎
   - `/api/signals/scoring-status` - 查询引擎状态
   - `/signal-ranking` - 排名页面路由

6. **db_manager.py** - 数据库升级
   - 添加 `composite_score` 字段
   - 添加 `score_breakdown` 字段
   - 创建 `idx_composite_score` 索引

7. **module8_config.yaml** - 配置更新
   - 添加 `scoring` 配置section
   - 定义权重和因子分组

8. **所有HTML页面** - 导航更新
   - 添加"📊 今日排名"链接

---

## 🚀 快速开始

### 1. 启动Module8服务

```bash
cd src/module8_surge_predictor
python app.py
```

服务将在 `http://localhost:8008` 启动

### 2. 访问排名页面

浏览器打开: `http://localhost:8008/signal-ranking`

### 3. 启动得分引擎（可选）

得分引擎可以在交易时间内自动计算：

```bash
# 通过API启动
curl -X POST http://localhost:8008/api/signals/start-scoring

# 或在页面中查看自动计算的结果
```

---

## 🎨 功能演示

### 排名页面界面

```
┌─────────────────────────────────────────────────────────┐
│ 🎯 今日买入信号排名 | 🟢 交易中                         │
├─────────────────────────────────────────────────────────┤
│ [最低得分: 60▼] [自动刷新: ON] [刷新间隔: 30秒▼]       │
├─────────────────────────────────────────────────────────┤
│ 排名 | 标的      | 综合得分 | 信号概率 | 当前价格 |      │
├─────────────────────────────────────────────────────────┤
│  #1  | 128130.SZ | 89.5    | BUY 92%  | ¥125.30 | 详情 │
│  #2  | 110099.SH | 86.2    | BUY 88%  | ¥185.60 | 详情 │
│  #3  | 127070.SZ | 82.8    | BUY 85%  | ¥210.45 | 详情 │
└─────────────────────────────────────────────────────────┘
```

### 得分明细弹窗

点击"详情"按钮显示：
- 综合得分大数字显示
- 信号基本信息（类型、概率、时间、价格）
- 得分明细表格（各组件贡献）
- 雷达图可视化
- 一键回测按钮

---

## 📊 API文档

### 1. 获取今日排名

```http
GET /api/signals/today-ranking

参数:
  - min_score: 最低得分（默认60）
  - signal_type: BUY/SELL（默认BUY）
  - limit: 返回数量（默认50）

返回示例:
{
  "status": "success",
  "is_trading_time": true,
  "data": [
    {
      "symbol": "128130.SZ",
      "composite_score": 89.5,
      "signal_type": "BUY",
      "probability": 0.92,
      "current_price": 125.30,
      "timestamp": "2025-11-06T10:35:12",
      "score_breakdown": {
        "model_confidence": 36.8,
        "price_momentum": 13.2,
        "volume": 14.5,
        "order_flow": 12.8,
        "surge_factors": 9.1,
        "sentiment": 3.1
      },
      "top_factors": {...}
    },
    ...
  ],
  "count": 15
}
```

### 2. 启动得分引擎

```http
POST /api/signals/start-scoring

返回:
{
  "status": "success",
  "message": "得分引擎已启动"
}
```

### 3. 停止得分引擎

```http
POST /api/signals/stop-scoring

返回:
{
  "status": "success",
  "message": "得分引擎已停止"
}
```

### 4. 查询引擎状态

```http
GET /api/signals/scoring-status

返回:
{
  "status": "success",
  "scoring": {
    "is_running": true,
    "interval_seconds": 30,
    "min_score_threshold": 60,
    "stats": {
      "total_calculations": 45,
      "successful_calculations": 43,
      "failed_calculations": 2,
      "last_calculation_time": "2025-11-06T10:35:00",
      "high_score_signals": 3
    }
  }
}
```

---

## 🎮 使用场景

### 场景1: 交易时间内实时监控

1. 打开排名页面
2. 开启自动刷新（默认30秒）
3. 观察得分排名变化
4. 发现高分标的
5. 点击详情查看因子贡献
6. 一键回测验证

### 场景2: 筛选优质信号

1. 设置最低得分为80分
2. 只看买入信号
3. 限制显示前20名
4. 重点关注前3名（金银铜牌）

### 场景3: 分析信号质量

1. 点击标的查看详情
2. 查看得分明细表格
3. 观察雷达图
4. 分析哪些因子贡献最大
5. 判断信号可靠性

---

## ⚙️ 配置说明

### 权重配置

在 `configs/module8_config.yaml` 中修改：

```yaml
scoring:
  weights:
    model_confidence: 0.40  # 调整为0.50可提高模型影响
    price_momentum: 0.15
    volume: 0.15
    order_flow: 0.15
    surge_factors: 0.10
    sentiment: 0.05
```

**注意**: 所有权重之和应为1.0

### 计算间隔配置

```yaml
scoring:
  interval_seconds: 30  # 改为60可减少计算频率
```

### 得分阈值配置

```yaml
scoring:
  min_score_threshold: 60  # 低于此分数不显示
```

---

## 🔍 故障排查

### Q1: 排名页面显示"暂无信号数据"

**可能原因**:
1. 数据库中没有预测记录
2. 没有计算综合得分
3. 得分低于阈值

**解决方案**:
1. 确保模型已训练并加载
2. 启动得分引擎: `POST /api/signals/start-scoring`
3. 降低最低得分筛选条件
4. 检查是否有因子数据

### Q2: 得分都是0

**可能原因**:
- 因子数据缺失
- ScoreCalculator配置错误

**解决方案**:
1. 检查Module3是否计算了18个因子
2. 查看日志: `logs/module8.log`
3. 验证因子数据: `SELECT * FROM factor_values LIMIT 10`

### Q3: 非交易时间看不到数据

**说明**: 这是正常的，系统只显示交易时间内的信号

**解决方案**:
- 等待交易时间（9:30-11:30, 13:00-15:00）
- 或修改API查询去掉时间过滤（不推荐）

### Q4: 自动刷新不工作

**检查**:
1. 确认"自动刷新"开关已开启
2. 检查浏览器控制台是否有错误
3. 验证API是否可访问

---

## 📈 性能优化建议

### 数据库优化

1. 定期清理旧数据
```sql
DELETE FROM surge_predictions 
WHERE timestamp < NOW() - INTERVAL '7 days';
```

2. 定期重建索引
```sql
REINDEX INDEX idx_composite_score;
```

### 计算优化

1. 调整计算间隔（避免过于频繁）
2. 限制并发标的数量（默认50）
3. 使用数据库连接池

---

## 🎉 总结

### 已完成

- ✅ 综合得分计算算法
- ✅ 实时得分引擎
- ✅ 今日排名页面
- ✅ 得分明细可视化
- ✅ 交易时间过滤
- ✅ 自动刷新功能
- ✅ 导航链接集成

### 技术亮点

1. **多维度评分** - 6大类因子综合考虑
2. **实时更新** - 交易时间自动计算
3. **可视化** - 雷达图直观展示
4. **高性能** - 索引优化 + 并发计算
5. **灵活配置** - 权重可调整

### 业务价值

1. 快速发现高质量买入机会
2. 量化评估信号强度
3. 提高决策效率
4. 降低人工分析成本

---

## 📞 技术支持

### 相关文档

- 综合得分算法: `backend/score_calculator.py`
- 实时引擎设计: `backend/realtime/score_engine.py`
- API接口文档: 本文档API部分

### 日志位置

- 主日志: `logs/module8.log`
- 数据库日志: PostgreSQL日志

### 配置文件

- 主配置: `configs/module8_config.yaml`

---

**升级完成！** 🎊

现在可以在交易时间内访问 `http://localhost:8008/signal-ranking` 查看实时排名。

