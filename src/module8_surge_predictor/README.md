# Module 8: 拉升预测引擎

基于LSTM+Attention的可转债拉升实时监控与预测系统

## 功能特性

### 核心功能
- **18个核心因子**: 价格动能、量能特征、订单流、市场情绪、特殊指标
- **LSTM+Attention模型**: 轻量级架构，CPU优化
- **自动标签标注**: 基于涨幅和量能规则
- **实时预测**: 5秒更新，<10ms推理延迟
- **回测验证**: 完整的策略回测和性能评估

### 技术特点
- CPU训练和推理（轻量级32维隐藏层）
- 自动处理类别不平衡
- 注意力权重可视化
- 模型量化加速（可选）

## 快速开始

### 1. 安装依赖

```bash
cd src/module8_surge_predictor
pip install -r requirements.txt
```

### 2. 确保数据准备

确保Module2已采集数据，Module3已计算因子：

```bash
# 检查可用标的
python backend/db_manager.py

# 检查因子数据（在Module3中）
cd ../module3_factor
python app.py  # 访问 http://localhost:8003
```

### 3. 训练模型

```bash
# 使用最近7天数据训练
python train.py --days 7 --max-symbols 10

# 指定特定标的
python train.py --symbols "128130.SZ,113039.SH" --days 14

# 查看所有参数
python train.py --help
```

训练输出：
- `models/surge_predictor_best.pth`: 最佳模型
- `models/scaler.pkl`: 特征标准化器
- `models/training_report.json`: 训练报告

### 4. 启动Web服务

```bash
python app.py
```

访问: `http://localhost:8008`

## 模型架构

```
输入 [batch, 30秒, 18因子]
  ↓
LSTM层 (32维隐藏层)
  ↓
Attention层 (加权聚合)
  ↓
分类器 (16维 → 3类)
  ↓
输出 [平稳/拉升/结束]
```

**参数量**: ~15K (CPU友好)

## 18个核心因子

### 价格动能（3个）
- `InstantReturn`: 瞬时涨幅
- `Acceleration`: 加速度
- `PriceBreakout`: 突破强度

### 量能特征（3个）
- `BigOrderInflow`: 大单流入率
- `VolumeConcentration`: 量能聚集度
- `VPDivergence`: 量价背离度

### 订单流（3个，需L10数据）
- `OrderEatingSpeed`: 吃单速度
- `OrderWallStability`: 挂单墙稳定性
- `BigOrderWithdraw`: 大单撤离率

### 市场情绪（2个）
- `FollowStrength`: 跟风盘强度
- `ChaseRisk`: 追涨风险值

### 特殊指标（7个）
- `PulseIntensity`: 脉冲强度（新）
- `ExhaustionCounter`: 衰竭计数器（新）
- `VWAP`: 成交量加权均价（新）
- `BigOrderRatio`: 大单占比（新）
- `VolumeImpulse`: 量能脉冲（新）
- `RSI14`: 相对强弱指标
- `Momentum`: 动量

## 标签规则

### 拉升启动 (label=1)
```
未来60秒内：
  涨幅 > 0.5% AND 量能 > 历史均值 * 2.0
```

### 拉升结束 (label=2)
```
未来60秒内：
  从高点回落 > 0.3% OR 衰竭计数 >= 3
```

### 平稳 (label=0)
- 其他情况

## Web界面

### 监控界面 (`/`)
- 实时预测状态
- 概率可视化
- 注意力权重热力图
- 历史信号记录

### 训练界面 (`/training`)
- 数据准备
- 训练配置
- 实时训练曲线
- 模型评估
- 模型管理

## API接口

### 训练相关
- `POST /api/train/start`: 启动训练
- `GET /api/train/status`: 训练状态
- `GET /api/model/info`: 模型信息

### 预测相关
- `GET /api/predict/realtime`: 实时预测列表
- `POST /api/predict/single`: 单次预测
- `GET /api/predict/history`: 历史预测

### 回测相关
- `POST /api/backtest/run`: 运行回测
- `GET /api/backtest/results`: 回测结果

### WebSocket
- `WS /ws/signals`: 实时信号推送

## 配置说明

编辑 `configs/module8_config.yaml`:

### 模型配置
```yaml
model:
  input_dim: 18
  hidden_dim: 32  # 增大可提升性能，但训练更慢
  num_layers: 1
  dropout: 0.2
  seq_length: 30  # 输入序列长度（秒）
```

### 训练配置
```yaml
training:
  batch_size: 32
  learning_rate: 0.001
  epochs: 50
  early_stopping_patience: 10
```

### 标签配置
```yaml
labeling:
  surge_threshold: 0.005      # 拉升阈值
  volume_surge_ratio: 2.0     # 量能倍数
  end_retreat_threshold: 0.003 # 结束回落
  lookforward_window: 60      # 前瞻窗口（秒）
```

### 实时预测配置
```yaml
realtime:
  update_interval: 5  # 更新间隔（秒）
  prediction_threshold:
    surge_prob: 0.70   # 拉升触发阈值
    end_prob: 0.60     # 结束触发阈值
```

## 性能指标

### 训练性能
- CPU训练: 50 epochs约1-2小时（取决于数据量）
- GPU训练: 约15-30分钟

### 推理性能
- 单样本推理: <10ms
- 30标的并发: <200ms
- 内存占用: <2GB

### 预期效果
- 测试集准确率: >65%（三分类）
- 启动信号准确率: >75%
- 结束信号准确率: >70%
- 回测夏普比率: >0.5

## 使用示例

### Python API

```python
from backend.model.predictor import RealtimePredictor
from backend.model.lstm_attention import SurgePredictor
import numpy as np

# 加载模型
predictor = RealtimePredictor.load_from_checkpoint(
    'models/surge_predictor_best.pth',
    SurgePredictor,
    device='cpu'
)

# 准备特征（30秒 × 18因子）
features = np.random.randn(30, 18)

# 预测
result = predictor.predict_with_confidence(features)

print(f"预测类别: {result['class_name']}")
print(f"概率分布: {result['probabilities']}")
print(f"置信度: {result['confidence']:.2%}")
```

### 命令行

```bash
# 训练
python train.py --days 7 --max-symbols 10

# 测试模型
python -m backend.model.lstm_attention

# 测试预测器
python -m backend.model.predictor
```

## 故障排查

### 1. 数据不足
**问题**: "没有特征数据"

**解决**:
- 确认Module2正在采集数据
- 确认Module3已计算因子
- 检查时间范围是否正确

### 2. 标签不平衡
**问题**: "拉升或结束样本数量过少"

**解决**:
- 增加训练天数 `--days`
- 增加标的数量 `--max-symbols`
- 调整标签阈值（配置文件）
- 使用 `--force` 强制训练

### 3. 训练过慢
**解决**:
- 减少标的数量
- 减少训练天数
- 减小batch_size
- 如有GPU，设置 `device='cuda'`

### 4. 准确率低
**解决**:
- 增加训练数据
- 调整模型参数（hidden_dim）
- 优化标签规则
- 检查因子质量

## 依赖模块

- **Module2**: 实时数据采集
- **Module3**: 因子计算引擎

## 下一步

训练完成后，可以：
1. 启动实时监控
2. 接入Module6交易系统
3. 进行策略回测
4. 优化模型参数

## 常见问题

**Q: 为什么使用CPU而不是GPU？**
A: 轻量级模型（15K参数）在CPU上已足够快（<10ms），方便部署。

**Q: 如何提升准确率？**
A: 1) 增加训练数据 2) 优化标签规则 3) 增大模型容量 4) 特征工程

**Q: 可以实时训练吗？**
A: 可以，定期用新数据微调模型（在线学习）。

**Q: 如何处理新标的？**
A: 模型泛化能力强，可直接用于新标的，但建议用新标的数据微调。

---

最后更新: 2025-11-03

