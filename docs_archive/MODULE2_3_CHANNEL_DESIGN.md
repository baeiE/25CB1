# Module 2 三独立订阅架构设计

## 🎯 设计理念

将Module 2改造为**3个独立的订阅通道**，每个级别（L1/L2/L10）使用独立的：
- WebSocket连接
- 订阅命令
- 数据处理线程
- 统计计数

## 📐 架构设计

```
Module 2 主程序
├── L1订阅通道
│   ├── WebSocket连接 #1
│   ├── 订阅: all=lv1_113697,lv1_123207
│   ├── 解析器: L1专用
│   └── 统计: L1独立
│
├── L2订阅通道  
│   ├── WebSocket连接 #2
│   ├── 订阅: all=lv2_113697,lv2_123207
│   ├── 解析器: L2专用
│   └── 统计: L2独立
│
└── L10订阅通道
    ├── WebSocket连接 #3
    ├── 订阅: all=lv10_113697,lv10_123207
    ├── 解析器: L10专用
    └── 统计: L10独立
```

## 💡 优势

1. **独立性强**: 每个级别互不干扰
2. **调试清晰**: 问题定位精确到级别
3. **可靠性高**: 一个级别故障不影响其他级别
4. **扩展容易**: 可以单独启停某个级别
5. **性能优化**: 可以针对不同级别做专门优化（如L2快速通道）

## 🔧 实现方案

### 方案1：完全独立（推荐）

创建3个独立的订阅类：
```python
class LevelSubscriber:
    """单级别订阅器"""
    def __init__(self, level, symbols, config):
        self.level = level  # 'L1', 'L2', 'L10'
        self.symbols = symbols
        self.ws_client = None
        self.parser = None
        self.writer = None
        
    def start(self):
        """启动订阅"""
        # 1. 创建WebSocket连接
        # 2. 发送单级别订阅命令
        # 3. 启动数据处理线程
        
    def stop(self):
        """停止订阅"""

# 使用
l1_subscriber = LevelSubscriber('L1', symbols, config)
l2_subscriber = LevelSubscriber('L2', symbols, config)
l10_subscriber = LevelSubscriber('L10', symbols, config)
```

### 方案2：共享基础设施

3个订阅通道共享：
- 数据库连接池
- 配置管理
- 日志系统

但独立：
- WebSocket连接
- 消息队列
- 统计计数

## 📂 文件结构

```
src/module2_jvquant/
├── backend/
│   ├── level_subscriber.py      # 单级别订阅器基类
│   ├── l1_subscriber.py          # L1专用订阅器
│   ├── l2_subscriber.py          # L2专用订阅器
│   ├── l10_subscriber.py         # L10专用订阅器
│   ├── subscription_manager.py   # 管理3个订阅器
│   └── ... (保持原有文件)
└── app.py                        # 主程序（修改）
```

## 🔄 工作流程

1. **启动阶段**:
   ```
   用户点击"启动" 
   → 获取订阅标的
   → 为每个级别创建订阅器
   → 并发启动3个订阅器
   → 各自连接、订阅、接收数据
   ```

2. **运行阶段**:
   ```
   L1通道: 接收L1 → 解析L1 → 写入L1 (每3秒)
   L2通道: 接收L2 → 解析L2 → 写入L2 (每0.1秒快速)
   L10通道: 接收L10 → 解析L10 → 写入L10 (每3秒)
   
   三者独立并行，互不干扰
   ```

3. **监控阶段**:
   ```
   Web页面显示:
   - L1通道: 连接✓ 订阅✓ 解析2000条 写入2000条
   - L2通道: 连接✓ 订阅✓ 解析15000条 写入15000条
   - L10通道: 连接✓ 订阅✓ 解析150条 写入150条
   ```

## 📊 状态监控

### API返回格式
```json
{
  "status": "running",
  "channels": {
    "L1": {
      "connected": true,
      "subscribed": true,
      "received": 2000,
      "parsed": 2000,
      "written": 2000,
      "errors": 0
    },
    "L2": {
      "connected": true,
      "subscribed": true,
      "received": 15000,
      "parsed": 15000,
      "written": 15000,
      "errors": 0
    },
    "L10": {
      "connected": true,
      "subscribed": true,
      "received": 150,
      "parsed": 150,
      "written": 150,
      "errors": 0
    }
  }
}
```

## 🎨 前端显示

Web页面改为3列布局：

```
┌─────────┬─────────┬──────────┐
│ L1通道  │ L2通道  │ L10通道  │
├─────────┼─────────┼──────────┤
│ 连接✓   │ 连接✓   │ 连接✓    │
│ 订阅✓   │ 订阅✓   │ 订阅✓    │
│ 2000条  │ 15000条 │ 150条    │
│ 正常🟢  │ 正常🟢  │ 正常🟢   │
└─────────┴─────────┴──────────┘
```

## ⚙️ 配置示例

```yaml
jvquant:
  # 3独立订阅模式
  independent_channels: true
  
  channels:
    L1:
      enabled: true
      batch_size: 500
      flush_interval: 3
      
    L2:
      enabled: true
      batch_size: 100      # 小批次
      flush_interval: 0.1   # 快速刷新
      priority: high        # 高优先级
      
    L10:
      enabled: true
      batch_size: 500
      flush_interval: 3
```

## 🚀 实施步骤

1. ✅ 创建基础订阅器类
2. ✅ 实现L1/L2/L10专用订阅器
3. ✅ 创建订阅管理器
4. ✅ 修改app.py集成
5. ✅ 更新前端显示
6. ✅ 测试验证

## 📝 兼容性

- 保持现有API接口
- 数据库结构不变
- 配置文件向后兼容
- 可选：通过配置开启/关闭独立模式

---

**设计时间**: 2025-10-23 11:30
**预计工作量**: 2-3小时
**预期效果**: L10数据100%正常采集

