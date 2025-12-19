# 技术决策记录

## 决策1: 模块2连接模式选择

**日期**: 2025-10-27  
**背景**: 模块2数据采集架构设计  

### 问题
需要采集L1/L2/L10三种级别的实时数据，有两种架构选择：
1. 三通道独立架构（3个WebSocket连接）
2. 单连接架构（1个WebSocket连接）

### 调研结果

#### 三通道独立架构
**优势**:
- 完全故障隔离
- L2高频数据独立优化
- 易于监控和维护

**劣势**:
- 需要3个并发WebSocket连接
- jvQuant配额要求: 300点（每100点=1个连接）

**当前状态**: 账户配额不足，无法支持3个连接

#### 单连接架构
**优势**:
- 只需1个WebSocket连接
- 配额需求低（100点）
- 代码已实现且验证

**劣势**:
- 无故障隔离
- 三个级别共享连接

**当前状态**: 可用，配额支持

### 决策

**当前使用**: 单连接架构（unified_subscriber.py）

**原因**:
1. 账户配额限制（当前 < 300点）
2. 单连接已验证可用
3. 能满足基本功能需求

**未来规划**:
- 保留三通道代码（已完成）
- 配额充足后可切换
- 在配置文件中添加模式开关

### 实施

**代码状态**:
- ✅ 三通道架构已实现（core/ + channels/）
- ✅ 单连接架构保留（unified_subscriber.py）
- ✅ app.py当前使用单连接模式
- ✅ 配置支持两种模式

**切换方式**:
```python
# 单连接模式（当前）
from backend.subscription_manager import SubscriptionManager
manager = SubscriptionManager(config, parser, writer)

# 三通道模式（未来）
from backend.subscription_manager_v2 import SubscriptionManagerV2
manager = SubscriptionManagerV2(config, parser, writer, db)
```

---

## 决策2: 热度值计算方式

**日期**: 2025-10-27  
**背景**: 模块1标的筛选优化  

### 问题
热度值是自己计算还是使用Tushare返回值？

### 调研结果

**方案A: 自己计算**
- 复杂的加权算法（70行代码）
- 需要成交量、涨跌幅、成交额等数据
- 计算开销大

**方案B: 使用Tushare**
- Tushare ths_hot接口直接返回hot字段
- 数据权威，无需计算
- 简化代码

### 决策

**采用方案B**: 直接使用Tushare的hot字段

**原因**:
1. Tushare数据更权威
2. 减少计算开销
3. 简化代码维护

**实施**:
- ✅ 已删除_calculate_hot_value方法
- ✅ 已删除_normalize_percentile方法
- ✅ 已移除numpy依赖

---

## 决策3: 数据库表结构

**日期**: 2025-10-27  
**背景**: 支持模块1-7的完整功能  

### 决策

创建16个数据库表，分为三类：

**核心业务表** (6个):
1. market_data - 市场数据（5层结构）
2. order_book_detail - 盘口档位
3. factor_values - 因子值
4. backtest_results - 回测结果
5. trading_orders - 模拟订单
6. positions - 模拟持仓

**实盘交易表** (6个):
7. trading_accounts - 交易账户
8. live_orders - 实盘订单
9. live_positions - 实盘持仓
10. factor_monitor_config - 监控配置
11. monitor_alerts - 预警记录
12. trading_logs - 交易日志

**系统表** (4个):
13. factor_definitions - 因子定义
14. factor_groups - 因子分组
15. factor_group_mapping - 分组映射
16. system_config - 系统配置

**状态**: 前12个表已创建，后4个由模块3管理

---

## 决策4: 实盘交易券商选择

**日期**: 2025-10-27  
**背景**: 模块7需要对接券商交易接口  

### 决策

**选择**: 东方财富证券（通过jvQuant接口）

**原因**:
1. jvQuant提供标准化接口
2. 文档完整
3. 支持测试环境

**实施**:
- ✅ 已实现BrokerClient基类
- ✅ 已实现DongCaiClient
- ✅ 已实现AccountManager

**接入文档**: https://jvquant.com/wiki/券商交易接口/交易接入.html

---

## 技术栈总结

### 后端
- Python 3.9+
- Flask (Web框架)
- PostgreSQL (主数据库)
- websocket-client (WebSocket客户端)
- psycopg2 (数据库驱动)
- APScheduler (定时任务)
- Tushare (数据源)

### 前端
- Bootstrap 5
- Chart.js (图表)
- Socket.IO (实时推送)

### 架构模式
- 数据库中心架构
- 模块独立部署
- 零耦合通信

---

**最后更新**: 2025-10-27 09:30

