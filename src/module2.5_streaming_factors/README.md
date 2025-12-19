# Module 2.5: 流式因子计算器

## 概述

流式因子计算器是一个独立服务，订阅Module2的实时数据流，实现6个高频因子的增量计算，将因子计算延迟从5分钟降至1秒内，显著提升信号捕捉的及时性。

## 核心特性

### 1. 实时计算（6个高频因子）
- **InstantReturn** - 瞬时涨幅（从L10快照）
- **BigOrderInflow** - 大单流入率（从L2逐笔）
- **PulseIntensity** - 脉冲强度（检测连续大单）
- **VWAP** - 成交量加权均价
- **BigOrderRatio** - 大单占比
- **VolumeImpulse** - 量能脉冲（检测量能突增）

### 2. 滑动窗口缓冲
- 为每个标的维护30秒滑动窗口
- 自动清理过期数据
- 支持高效的增量计算

### 3. 批量写入优化
- 因子缓冲区批量写入数据库
- 减少IO开销，提升性能

### 4. 性能监控
- 实时统计处理tick数、计算次数
- 定期输出性能报告
- 支持Prometheus监控（可选）

## 架构设计

```
┌─────────────────────────────────────┐
│  Module2 数据采集                    │
│  └──> WebSocket推送 (待实现)         │
└──────────────┬──────────────────────┘
               │ L2逐笔 + L10快照
               ▼
┌─────────────────────────────────────┐
│  Module2.5 流式因子计算器            │
│  ┌──────────────────────────────┐   │
│  │  窗口管理器                   │   │
│  │  ├── 标的A: 30秒滑动窗口      │   │
│  │  ├── 标的B: 30秒滑动窗口      │   │
│  │  └── ...                      │   │
│  └──────────────────────────────┘   │
│  ┌──────────────────────────────┐   │
│  │  实时因子计算器               │   │
│  │  ├── InstantReturn            │   │
│  │  ├── BigOrderInflow           │   │
│  │  ├── PulseIntensity           │   │
│  │  ├── VWAP                     │   │
│  │  ├── BigOrderRatio            │   │
│  │  └── VolumeImpulse            │   │
│  └──────────────────────────────┘   │
│  ┌──────────────────────────────┐   │
│  │  因子缓冲区（批量写入）        │   │
│  └──────────────────────────────┘   │
└──────────────┬──────────────────────┘
               │
               ▼
┌─────────────────────────────────────┐
│  factor_values表                     │
│  (calculation_method='realtime')     │
└──────────────┬──────────────────────┘
               │
               ▼
┌─────────────────────────────────────┐
│  Module8 信号预测                    │
└─────────────────────────────────────┘
```

## 目录结构

```
module2.5_streaming_factors/
├── app.py                      # 主应用入口
├── backend/
│   ├── __init__.py
│   ├── streaming_calculator.py # 流式计算器
│   └── factor_buffer.py        # 滑动窗口和缓冲区
├── configs/
│   └── streaming_config.yaml   # 配置文件
├── logs/                       # 日志目录
├── requirements.txt            # 依赖
└── README.md                   # 本文件
```

## 安装与配置

### 1. 安装依赖

```bash
cd src/module2.5_streaming_factors
pip install -r requirements.txt
```

### 2. 配置数据库

编辑 `configs/streaming_config.yaml`：

```yaml
database:
  host: "localhost"
  port: 5432
  database: "trading_db"
  user: "postgres"
  password: "your_password"
```

### 3. 配置因子参数

```yaml
realtime_factors:
  factors:
    - name: "BigOrderInflow"
      big_order_threshold: 500000  # 大单阈值（可调整）
    - name: "PulseIntensity"
      threshold_amount: 500000     # 脉冲阈值
      consecutive: 3                # 连续大单笔数
```

## 启动服务

```bash
python app.py
```

服务将在 `http://localhost:8025` 启动

## API接口

### 1. 健康检查
```
GET /
```

### 2. 获取统计信息
```
GET /api/stats

响应：
{
  "status": "success",
  "stats": {
    "total_ticks": 12345,
    "factors_calculated": 67890,
    "factors_saved": 1000,
    "active_symbols": 50,
    "buffer_size": 25,
    "errors": 0
  }
}
```

### 3. 获取活跃标的
```
GET /api/active-symbols

响应：
{
  "status": "success",
  "symbols": ["128130.SZ", "127070.SZ", ...],
  "count": 50
}
```

### 4. 手动刷新因子
```
POST /api/flush
```

### 5. 测试接口（开发用）

**测试L2 Tick处理**：
```bash
POST /api/test/l2-tick
Content-Type: application/json

{
  "symbol": "128130.SZ",
  "price": 123.45,
  "volume": 100,
  "trade_type": "B"
}
```

**测试L10快照处理**：
```bash
POST /api/test/l10-snapshot
Content-Type: application/json

{
  "symbol": "128130.SZ",
  "price": 123.50,
  "change_rate": 0.01
}
```

## 与Module2集成（待实现）

### Module2需要添加WebSocket推送

在 `src/module2_jvquant/app.py` 中添加：

```python
from flask_socketio import SocketIO, emit

socketio = SocketIO(app, cors_allowed_origins="*")

@socketio.on('subscribe')
def handle_subscribe(data):
    """客户端订阅数据流"""
    pass

# 在数据写入时推送
def on_data_received(symbol, data_type, data):
    socketio.emit('tick_data', {
        'symbol': symbol,
        'type': data_type,
        'data': data
    })
```

### Module2.5订阅数据流

```python
import socketio

sio = socketio.Client()

@sio.on('tick_data')
def on_tick(data):
    symbol = data['symbol']
    data_type = data['type']
    
    if data_type == 'L2':
        calculator.on_l2_tick(symbol, data['data'])
    elif data_type == 'L10':
        calculator.on_l10_snapshot(symbol, data['data'])

sio.connect('http://localhost:8002')
```

## 性能指标

### 预期性能
- **计算延迟**: < 1秒
- **吞吐量**: 1000 ticks/秒
- **内存占用**: < 1GB（100个标的）
- **CPU占用**: < 20%（稳态）

### 实际测试（待验证）
- [ ] 单标的计算延迟
- [ ] 多标的并发性能
- [ ] 长时间运行稳定性

## 监控与日志

### 日志文件
- 位置: `logs/streaming_factors.log`
- 级别: INFO
- 轮转: 10MB/文件，保留5个

### 统计输出
每分钟输出一次统计信息：
```
流式因子计算器统计:
  处理Tick数: 12345
  计算因子次数: 67890
  保存因子数: 1000
  活跃标的数: 50
  缓冲区大小: 25
  错误次数: 0
```

## 故障排查

### Q1: 服务启动失败
**A**: 检查数据库连接配置，确保trading_db存在

### Q2: 因子未保存到数据库
**A**: 检查 `factor_values` 表是否存在，database manager是否初始化成功

### Q3: 内存持续增长
**A**: 检查窗口清理是否正常，可能需要调整 `max_symbols` 参数

## 开发计划

### Phase 1: 基础功能（已完成）✅
- [x] 滑动窗口数据结构
- [x] 6个高频因子计算器
- [x] 因子缓冲区和批量写入
- [x] Flask API服务

### Phase 2: 数据流对接（待实现）
- [ ] Module2 WebSocket推送
- [ ] Module2.5订阅客户端
- [ ] 数据流连接管理

### Phase 3: 并行测试（待实现）
- [ ] 与批量计算对比
- [ ] 因子值一致性验证
- [ ] 性能压测

### Phase 4: 生产部署（待实现）
- [ ] 配置优化
- [ ] 监控告警
- [ ] 灰度发布

## 贡献者

- AI Assistant

## 更新日志

### v1.0.0 (2025-11-04)
- 初始版本
- 实现6个高频因子的增量计算
- 滑动窗口缓冲机制
- Flask API服务

---

**下一步**: 实现Module2的WebSocket数据推送接口

