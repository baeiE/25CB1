# 按日期+标的的权重优化系统使用指南

## 📋 系统概述

按日期+标的的权重优化系统，每个标的一天为一个迭代单位，最终得到该日期的权重配比。

### 核心流程

```
选择日期 → 获取该日期的标的列表 → 
  对每个标的：
    当前权重 → 回测该标的这一天 → 评估结果 → 调整权重 →
  所有标的完成后 → 得到该日期的最终权重配比 → 
  保存为"日期_配比" → 可用于后续回测和应用
```

### 特点

- **按日期训练**：每次训练指定一个日期
- **按标的迭代**：该日期内的每个标的作为一次迭代单位
- **保存配比**：每个日期的最终权重配比以日期命名保存
- **选择应用**：回测和应用时可选择使用哪个日期的配比

## 🎯 功能特性

### 1. 日期训练
- 选择指定日期进行权重优化
- 自动获取该日期的所有标的
- 对每个标的执行回测和权重调整

### 2. 权重配比管理
- 保存每个日期的权重配比（以日期命名）
- 列出所有可用的权重配比
- 删除不需要的配比
- 应用指定配比到当前系统

### 3. 配比选择应用
- 回测时选择使用哪个日期的配比
- 实时应用时选择使用哪个日期的配比

## 🚀 API接口

### 1. 开始日期权重优化

```bash
POST /api/weights/optimize/start
Content-Type: application/json

{
  "date": "2025-11-21",
  "min_score": 70
}
```

响应：
```json
{
  "status": "success",
  "message": "权重优化已启动，日期: 2025-11-21，标的数量: 2",
  "date": "2025-11-21",
  "symbol_count": 2
}
```

### 2. 获取优化状态

```bash
GET /api/weights/optimize/status
```

响应：
```json
{
  "status": "success",
  "optimization": {
    "is_running": true,
    "date": "2025-11-21",
    "symbols": ["113575.SH", "127070.SZ"],
    "total_symbols": 2,
    "current_index": 1,
    "current_symbol": "127070.SZ",
    "current_weights": {...},
    "current_result": {...}
  }
}
```

### 3. 列出所有权重配比

```bash
GET /api/weights/profiles
```

响应：
```json
{
  "status": "success",
  "profiles": [
    {
      "profile_name": "2025-11-21_weights",
      "date": "2025-11-21",
      "weights": {
        "model_confidence": 0.52,
        "price_momentum": 0.14,
        "volume": 0.15,
        "order_flow": 0.12,
        "surge_factors": 0.05,
        "sentiment": 0.02
      },
      "created_at": "2025-11-21T10:30:00",
      "symbol_count": 2
    }
  ],
  "count": 1
}
```

### 4. 获取指定权重配比

```bash
GET /api/weights/profiles/2025-11-21_weights
```

响应：
```json
{
  "status": "success",
  "profile": {
    "profile_name": "2025-11-21_weights",
    "weights": {...},
    "created_at": "2025-11-21T10:30:00",
    "metadata": {
      "date": "2025-11-21",
      "symbols": ["113575.SH", "127070.SZ"],
      "symbol_results": [...],
      "initial_weights": {...},
      "final_weights": {...}
    }
  }
}
```

### 5. 应用权重配比

```bash
POST /api/weights/profiles/2025-11-21_weights/apply
```

响应：
```json
{
  "status": "success",
  "message": "权重配置已更新",
  "weights": {...},
  "source": "2025-11-21_weights"
}
```

### 6. 删除权重配比

```bash
DELETE /api/weights/profiles/2025-11-21_weights
```

### 7. 停止优化

```bash
POST /api/weights/optimize/stop
```

## 📊 权重调整策略

### 调整逻辑

对每个标的的回测结果：
- **得分 > 0.6**：表现好，增加模型置信度权重
- **得分 ≤ 0.6**：表现差，增加其他因子权重

### 调整幅度

默认每次调整幅度为5%，可根据需要调整。

### 权重约束

- 单个权重范围：1% - 70%
- 权重总和必须为：100%
- 系统会自动归一化

## 🔄 使用流程

### 1. 训练权重配比

```python
import requests

# 开始优化
response = requests.post('http://127.0.0.1:8008/api/weights/optimize/start', json={
    'date': '2025-11-21',
    'min_score': 70
})

# 监控进度
while True:
    response = requests.get('http://127.0.0.1:8008/api/weights/optimize/status')
    status = response.json()['optimization']
    
    if not status['is_running']:
        break
    
    print(f"进度: {status['current_index']}/{status['total_symbols']} - {status['current_symbol']}")
    time.sleep(2)
```

### 2. 查看配比列表

```python
response = requests.get('http://127.0.0.1:8008/api/weights/profiles')
profiles = response.json()['profiles']

for profile in profiles:
    print(f"{profile['date']}: {profile['weights']}")
```

### 3. 应用配比

```python
# 应用指定日期的配比
response = requests.post('http://127.0.0.1:8008/api/weights/profiles/2025-11-21_weights/apply')
```

### 4. 回测时使用配比

在回测前先应用配比，然后执行回测：

```python
# 1. 应用配比
requests.post('http://127.0.0.1:8008/api/weights/profiles/2025-11-21_weights/apply')

# 2. 执行回测（会使用当前应用的权重）
requests.post('http://127.0.0.1:8006/api/backtest/run', json={
    'start_date': '2025-11-22',
    'end_date': '2025-11-22',
    'min_score': 70
})
```

## 📁 配比存储

权重配比保存在：`configs/weight_profiles/`

文件命名格式：`{日期}_weights.json`

例如：`2025-11-21_weights.json`

## ⚠️ 注意事项

1. **数据依赖**：确保指定日期有足够的标的和信号数据
2. **计算时间**：每个标的的回测需要一定时间，标的数量多时总时间较长
3. **权重范围**：系统会自动限制权重范围，避免极端配置
4. **配比选择**：不同日期的配比可能不同，选择最合适的日期配比
5. **定期更新**：市场变化时重新训练新的日期配比

## 🎓 最佳实践

1. **选择代表性日期**：选择市场特征明显的日期进行训练
2. **多日期训练**：训练多个日期的配比，对比效果
3. **验证测试**：使用新日期验证配比效果
4. **定期更新**：根据市场变化定期更新配比
5. **配比管理**：删除效果不好的旧配比，保留最佳配比

## 🔧 与Module6集成

权重优化需要Module6支持：

1. **获取标的列表**：`GET /api/backtest/symbols-by-date?date=YYYY-MM-DD`
2. **单日单标的回测**：`POST /api/backtest/run-single`（支持权重参数）

Module6已实现这些接口，可以直接使用。

