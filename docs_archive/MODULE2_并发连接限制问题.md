# Module2 并发连接限制问题诊断报告

## 问题现象
Module2启动后，Web界面显示所有通道（L1、L2、L10）状态为"断开"：
- 连接: ✗
- 接收: 0
- 解析: 0
- 写入: 0

## 问题原因
通过详细的WebSocket连接测试，发现服务器返回错误信息：
```
-1#账户连接数已达并发上限。提升账户积分可提升连接额度。
计算公式: 每 100 余额，可增加 1 个并发连接额度。
汇入积分: https://jvquant.com/home.html#charge
```

**根本原因**：
- Module2当前架构使用3个独立的WebSocket连接（每个级别一个）
- jvQuant账户的并发连接数有限制（可能只允许1-2个并发连接）
- 3个连接同时尝试连接时，超出了账户的并发限制

## 解决方案

### 方案1：修改为单连接架构（推荐）
**优点**：
- 不需要额外费用
- 更高效（单个连接处理所有数据）
- 符合jvQuant官方推荐的使用方式

**实施步骤**：
1. 修改`subscription_manager.py`，改为创建单个WebSocket连接
2. 在单个连接中订阅所有级别的所有标的
3. 根据数据前缀（lv1_/lv2_/lv10_）分发到不同的解析器

**修改点**：
- `src/module2_jvquant/backend/subscription_manager.py`: 改为单连接架构
- `src/module2_jvquant/backend/level_subscriber.py`: 改为数据分发器而非独立连接

### 方案2：账户充值增加并发额度
- 访问 https://jvquant.com/home.html#charge
- 充值余额（每100余额可增加1个并发连接）
- 需要至少200-300余额来支持3个并发连接

### 方案3：临时单通道测试
- 修改启动脚本，只启动一个通道（如L2）
- 用于验证其他功能是否正常

## 临时解决方案（单连接版本）

### 快速实现步骤
1. 创建一个统一的WebSocket订阅器
2. 在一个连接中发送所有订阅命令（L1+L2+L10）
3. 根据消息前缀路由到对应的处理器

### 代码修改建议
```python
# 原来：3个独立连接
subscriber_l1 = LevelSubscriber('L1', symbols, ...)
subscriber_l2 = LevelSubscriber('L2', symbols, ...)
subscriber_l10 = LevelSubscriber('L10', symbols, ...)

# 修改为：1个连接订阅所有
unified_subscriber = UnifiedSubscriber(['L1', 'L2', 'L10'], symbols, ...)
```

## 检查清单
- [x] 确认网络连接正常（端口21966可达）
- [x] 确认Token有效
- [x] 确认服务器地址正确
- [x] 确认问题根源：并发连接限制
- [ ] 实施解决方案
- [ ] 验证数据收集正常

## 相关文件
- `src/module2_jvquant/backend/subscription_manager.py`
- `src/module2_jvquant/backend/level_subscriber.py`
- `src/module2_jvquant/app.py`

## 时间
- 发现时间：2025-10-24 14:25
- 状态：已诊断，待实施解决方案

