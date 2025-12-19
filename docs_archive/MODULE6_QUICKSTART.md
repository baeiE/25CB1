# Module6 模拟交易系统 - 快速启动指南

## 📋 系统概述

Module6 (端口8006) 已成功对接Module8 (端口8008)，实现了：
- ✅ 实时信号获取和显示
- ✅ 基于Module8信号的自动/手动模拟交易
- ✅ 双界面支持（Module6 + Module8）

---

## 🚀 快速启动

### 1. 启动Module8（必需）

```bash
cd src/module8_surge_predictor
python app.py
```

等待看到：
```
✓ 模型加载成功
启动Module 8拉升预测引擎: http://0.0.0.0:8008
```

### 2. 启动Module6

```bash
cd src/module6_trading
python app.py
```

等待看到：
```
✓ Module8信号客户端连接成功
✓ 所有组件初始化完成
启动Module 6交易系统: http://0.0.0.0:8006
```

### 3. 访问界面

#### 主界面（推荐）
打开浏览器访问：**http://localhost:8006**

功能：
- 查看实时信号（来自Module8）
- 手动执行模拟交易
- 启用/停用自动交易
- 查看持仓和统计

#### Module8信号页面
访问：**http://localhost:8008/trading-signals**

功能：
- 查看信号列表和回测
- 直接触发Module6模拟交易
- 查看Module6连接状态

---

## 🎯 基本操作

### 方式1：手动交易（Module6界面）

1. 打开 http://localhost:8006
2. 查看左侧实时信号列表
3. 点击信号卡片上的"执行买入/卖出"按钮
4. 确认交易
5. 查看右侧持仓更新

### 方式2：手动交易（Module8界面）

1. 打开 http://localhost:8008/trading-signals
2. 查询信号（选择日期范围）
3. 展开标的查看信号详情
4. 点击"Module6 模拟买入/卖出"按钮
5. 确认交易

### 方式3：自动交易

1. 打开 http://localhost:8006
2. 启用"信号监控"开关
3. 启用"自动交易"开关
4. 系统将自动执行符合条件的交易：
   - BUY信号：得分≥80 且 置信度≥70%
   - SELL信号：持仓中且收到卖出信号

---

## ⚙️ 配置调整

编辑 `src/module6_trading/configs/module6_config.yaml`：

### 调整自动交易阈值

```yaml
auto_trading:
  auto_buy:
    min_score: 80           # 改为85提高买入标准
    min_confidence: 0.70    # 改为0.75更保守
```

### 调整信号过滤

```yaml
signal_monitor:
  min_composite_score: 70   # 最低得分要求
  buy_threshold: 0.70       # 买入置信度
  sell_threshold: 0.60      # 卖出置信度
```

修改后重启Module6生效。

---

## 🧪 测试验证

运行集成测试：

```bash
python test_module6_module8_integration.py
```

预期输出：
```
============================================================
              Module6 & Module8 集成测试
============================================================

测试1: Module8服务连接
✓ Module8连接成功

测试2: Module6服务连接
✓ Module6连接成功

...

总测试数: 7
通过: 7
失败: 0

✓ 所有测试通过！
```

---

## 📊 监控和统计

### 实时监控

在Module6界面（右侧）查看：
- 总资产
- 持仓数量
- 今日盈亏
- 今日交易次数

### 持仓详情

显示每个持仓的：
- 标的代码
- 持仓数量
- 成本价格
- 当前盈亏

### 交易记录

点击"今日交易"可查看：
- 交易时间
- 买入/卖出
- 价格和数量
- 盈亏情况
- 信号来源

---

## ⚠️ 注意事项

1. **仅模拟交易**
   - 所有交易仅在内存中模拟
   - 不对接实盘券商
   - 不产生实际资金变动

2. **信号依赖**
   - Module6需要Module8提供信号
   - 如果Module8未启动，会降级到本地信号生成器
   - 信号来源会显示为"local"而非"module8"

3. **交易时间**
   - 系统仅在交易时间内生成信号
   - 非交易时间可能无信号显示

4. **资金限制**
   - 初始资金：¥1,000,000
   - 单笔最大：15%资金
   - 资金不足时无法买入

---

## 🔧 故障排查

### 问题1：Module6显示"Module8未连接"

**解决方案**：
1. 确认Module8已启动：`http://localhost:8008`
2. 检查端口是否被占用
3. 查看Module6日志中的连接错误

### 问题2：信号列表为空

**可能原因**：
1. 非交易时间
2. Module8未生成信号（需要先运行模型）
3. 信号得分低于阈值被过滤

**解决方案**：
- 降低 `min_composite_score` 阈值
- 等待交易时间
- 检查Module8是否有预测数据

### 问题3：自动交易不执行

**检查清单**：
- [ ] 监控开关已开启
- [ ] 自动交易开关已开启
- [ ] 信号得分和置信度达到阈值
- [ ] 资金充足
- [ ] 未重复持有同一标的

---

## 📚 更多文档

- [完整对接报告](docs/MODULE6_MODULE8_INTEGRATION.md)
- [Module6详细文档](src/module6_trading/README.md)
- [配置文件说明](src/module6_trading/configs/module6_config.yaml)
- [测试脚本](test_module6_module8_integration.py)

---

## 🎉 开始使用

1. 启动Module8和Module6
2. 访问 http://localhost:8006
3. 查看实时信号
4. 选择手动或自动交易模式
5. 监控持仓和盈亏

**祝交易顺利！** 🚀

---

**最后更新**: 2025-11-10

