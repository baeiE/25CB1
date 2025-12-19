# 因子权重自动优化系统使用指南

## 📋 系统概述

因子权重自动优化系统通过迭代优化找到最佳权重配比，提升回测收益和胜率。

### 核心流程

```
初始权重 → 回测评估 → 调整权重 → 回测评估 → ... → 收敛到最优权重
```

### 优化策略

1. **迭代优化**：每次调整权重，执行回测，评估效果
2. **逐步收敛**：调整幅度随迭代次数递减（10% → 5% → 2% → 1%）
3. **多维度评估**：综合考虑胜率、收益率、夏普比率、最大回撤
4. **自动停止**：达到收敛条件或最大迭代次数时自动停止

## 🎯 功能特性

### 1. 权重可视化
- 显示当前各因子权重
- 实时显示权重调整过程
- 权重历史变化图表

### 2. 自动优化
- 一键启动优化流程
- 后台自动执行多轮回测
- 实时显示优化进度

### 3. 结果分析
- 最佳权重配置
- 优化前后对比
- 优化历史记录

## 🚀 使用方法

### API接口

#### 1. 获取当前权重
```bash
GET /api/weights/current
```

响应：
```json
{
  "status": "success",
  "weights": {
    "model_confidence": 0.50,
    "price_momentum": 0.15,
    "volume": 0.15,
    "order_flow": 0.12,
    "surge_factors": 0.06,
    "sentiment": 0.02
  },
  "total": 1.0
}
```

#### 2. 设置权重
```bash
POST /api/weights/set
Content-Type: application/json

{
  "weights": {
    "model_confidence": 0.50,
    "price_momentum": 0.15,
    "volume": 0.15,
    "order_flow": 0.12,
    "surge_factors": 0.06,
    "sentiment": 0.02
  }
}
```

#### 3. 开始优化
```bash
POST /api/weights/optimize/start
Content-Type: application/json

{
  "start_date": "2025-11-01",
  "end_date": "2025-11-21",
  "min_score": 70,
  "max_iterations": 20
}
```

#### 4. 获取优化状态
```bash
GET /api/weights/optimize/status
```

响应：
```json
{
  "status": "success",
  "optimization": {
    "is_running": true,
    "current_iteration": 5,
    "max_iterations": 20,
    "best_score": 0.65,
    "current_score": 0.63,
    "best_weights": {...},
    "current_weights": {...}
  }
}
```

#### 5. 停止优化
```bash
POST /api/weights/optimize/stop
```

#### 6. 获取优化历史
```bash
GET /api/weights/optimize/history
```

## 📊 权重说明

### 因子分组

| 分组 | 权重 | 包含因子 |
|------|------|----------|
| **模型置信度** | 50% | prob_surge (模型预测概率) |
| **价格动能** | 15% | InstantReturn, Acceleration, PriceBreakout |
| **量能特征** | 15% | BigOrderInflow, VolumeConcentration, VPDivergence |
| **订单流** | 12% | OrderEatingSpeed, OrderWallStability, BigOrderRatio |
| **拉升因子** | 6% | PulseIntensity, VolumeImpulse, ExhaustionCounter |
| **市场情绪** | 2% | FollowStrength, ChaseRisk |

### 权重约束

- 单个权重范围：1% - 70%
- 权重总和必须为：100%
- 系统会自动归一化

## 🔧 优化算法

### 调整策略

1. **第1轮**：±10%调整幅度
2. **第2轮**：±5%调整幅度
3. **第3轮**：±2%调整幅度
4. **第4轮及以后**：±1%调整幅度

### 评估指标

综合得分计算公式：
```
score = 胜率 × 0.4 + 收益率 × 0.3 + 夏普比率 × 0.2 + (1 - 最大回撤) × 0.1
```

### 收敛条件

1. **权重变化 < 0.1%**：权重基本稳定
2. **连续5轮无改进**：已找到局部最优
3. **达到最大迭代次数**：防止无限循环

## 📈 优化效果

### 预期改进

- **胜率**：从37.5%提升到50%+
- **收益率**：从负收益转为正收益
- **信号质量**：更准确的综合得分

### 优化历史

系统会记录每次迭代的：
- 权重配置
- 回测结果
- 综合得分
- 改进幅度

## ⚠️ 注意事项

1. **回测数据**：确保有足够的历史数据用于回测
2. **计算时间**：优化过程可能需要较长时间（取决于迭代次数）
3. **权重范围**：系统会自动限制权重范围，避免极端配置
4. **配置文件**：优化后的权重会自动保存到配置文件

## 🔄 与Module6集成

权重优化需要与Module6的回测功能集成：

1. **回测回调**：优化器调用Module6的回测API
2. **权重传递**：将权重配置传递给回测引擎
3. **结果返回**：回测结果用于评估权重效果

**TODO**: 需要实现Module6支持动态权重参数的回测接口。

## 📝 示例代码

### Python调用示例

```python
import requests

# 获取当前权重
response = requests.get('http://127.0.0.1:8008/api/weights/current')
weights = response.json()['weights']

# 开始优化
response = requests.post('http://127.0.0.1:8008/api/weights/optimize/start', json={
    'start_date': '2025-11-01',
    'end_date': '2025-11-21',
    'min_score': 70,
    'max_iterations': 20
})

# 查询优化状态
response = requests.get('http://127.0.0.1:8008/api/weights/optimize/status')
status = response.json()['optimization']
```

## 🎓 最佳实践

1. **初始权重**：从默认权重或历史最优权重开始
2. **迭代次数**：建议10-20次，平衡效果和时间
3. **回测范围**：使用足够长的历史数据（至少1个月）
4. **验证测试**：优化后使用新的历史数据验证效果
5. **定期优化**：市场变化时重新优化权重

