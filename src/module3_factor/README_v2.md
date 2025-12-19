# MODULE3 因子管理系统 - 重构完成报告

## 📋 概述

MODULE3因子管理系统已完成全面重构，从简单的因子计算引擎升级为功能完整的因子管理平台。

## ✨ 新功能特性

### 1. 因子管理 (CRUD)
- ✅ **查看因子列表**: 按类别组织，支持折叠/展开
- ✅ **创建因子**: 通过图形界面创建新因子
- ✅ **编辑因子**: 修改现有因子的参数和配置
- ✅ **删除因子**: 软删除机制，保留数据
- ✅ **中文化**: 所有因子名称使用中文显示

### 2. 数据库存储
- ✅ **PostgreSQL表**: `factor_definitions`, `factor_groups`, `factor_group_mapping`
- ✅ **30个预置因子**: 涵盖价格、量能、技术、订单流、复合类
- ✅ **灵活参数**: JSON格式存储因子参数

### 3. 模块集成
- ✅ **MODULE2集成**: 一键从标的管理模块导入标的列表
- ✅ **MODULE5集成**: 点击按钮直接跳转到可视化界面

### 4. 现代化界面
- ✅ **响应式设计**: 适配各种屏幕尺寸
- ✅ **渐变色主题**: 紫色渐变，视觉美观
- ✅ **Tab标签页**: 因子管理、因子计算、因子查看三个模块
- ✅ **卡片式布局**: 清晰的模块划分
- ✅ **图标丰富**: Font Awesome图标增强用户体验

## 🗂️ 文件结构

```
src/module3_factor/
├── app.py                              # Flask主应用 (已扩展API)
├── backend/
│   ├── db_manager.py                   # 新增因子管理方法
│   └── factor_manager.py               # 因子计算管理
├── web/
│   ├── templates/
│   │   ├── index.html                  # 全新界面
│   │   └── index.html.backup           # 原界面备份
│   └── static/
│       └── js/
│           └── factor-manager.js       # 新增JS文件
├── scripts/
│   ├── init_postgres_tables.py         # PostgreSQL建表脚本
│   └── init_factor_tables.py           # SQLite建表脚本(备用)
├── sql/
│   └── factor_tables.sql               # SQL建表语句
└── test_api.py                         # API测试脚本
```

## 🚀 启动方式

### 1. 初始化数据库 (首次运行)

```bash
cd d:\25CB1
python src\module3_factor\scripts\init_postgres_tables.py
```

### 2. 启动服务

```bash
cd d:\25CB1
python src\module3_factor\app.py
```

### 3. 访问界面

打开浏览器访问: **http://127.0.0.1:8003**

## 📡 API接口

### 因子管理接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/factor_definitions` | 获取因子列表 |
| GET | `/api/factor_definitions/<id>` | 获取单个因子 |
| POST | `/api/factor_definitions` | 创建因子 |
| PUT | `/api/factor_definitions/<id>` | 更新因子 |
| DELETE | `/api/factor_definitions/<id>` | 删除因子 |
| GET | `/api/factor_groups` | 获取因子分组 |

### 集成接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/module2/symbols` | 从MODULE2获取标的 |
| GET | `/api/module5/url` | 获取MODULE5可视化URL |

### 计算接口 (保留原有)

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/calculate` | 启动因子计算 |
| GET | `/api/calculation/status` | 查询计算状态 |
| POST | `/api/calculation/stop` | 停止计算 |
| GET | `/api/factor_values` | 查询因子值 |

## 🗃️ 数据库表结构

### factor_definitions (因子定义表)

| 字段 | 类型 | 说明 |
|------|------|------|
| id | SERIAL | 主键 |
| factor_code | VARCHAR(50) | 因子代码(英文) |
| factor_name_cn | VARCHAR(100) | 因子中文名称 |
| factor_category | VARCHAR(50) | 类别 |
| description | TEXT | 描述 |
| formula | TEXT | 计算公式 |
| parameters | TEXT | 参数(JSON) |
| is_active | INTEGER | 是否启用 |
| storage_type | VARCHAR(20) | 存储类型 |
| created_at | TIMESTAMP | 创建时间 |
| updated_at | TIMESTAMP | 更新时间 |

### factor_groups (因子分组表)

| 字段 | 类型 | 说明 |
|------|------|------|
| id | SERIAL | 主键 |
| group_code | VARCHAR(50) | 分组代码 |
| group_name_cn | VARCHAR(100) | 分组中文名 |
| parent_id | INTEGER | 父分组ID |
| sort_order | INTEGER | 排序 |
| icon | VARCHAR(50) | 图标 |

## 📊 预置因子列表

### 价格类 (7个)
- 最新价 (last_price)
- 买一价 (bid_price)
- 卖一价 (ask_price)
- 中间价 (mid_price)
- 加权中间价 (weighted_mid_price)
- 价格变化 (price_change)
- 价格变化率 (price_change_rate)

### 量能类 (8个)
- 成交量 (volume)
- 成交额 (turnover)
- 买盘量 (bid_volume)
- 卖盘量 (ask_volume)
- 总买盘量 (total_bid_volume)
- 总卖盘量 (total_ask_volume)
- 量比 (volume_ratio)
- 成交均价 (vwap)

### 技术指标类 (8个)
- 移动平均线 (ma)
- 指数移动平均 (ema)
- 标准差 (std)
- 波动率 (volatility)
- 相对强弱指标 (rsi)
- MACD (macd)
- 布林上轨 (bollinger_upper)
- 布林下轨 (bollinger_lower)

### 订单流类 (4个)
- 买卖价差 (bid_ask_spread)
- 买卖价差率 (bid_ask_spread_rate)
- 委托失衡 (order_imbalance)
- 价格冲击 (price_impact)

### 复合类 (3个)
- 动量因子 (momentum)
- 均值回归 (mean_reversion)
- 流动性评分 (liquidity_score)

## 🧪 测试

运行API测试:

```bash
cd d:\25CB1
python src\module3_factor\test_api.py
```

## 📝 使用说明

### 因子管理

1. 进入 **因子管理** 标签页
2. 点击分组标题展开/折叠因子列表
3. 点击 **新建因子** 按钮创建新因子
4. 点击因子旁边的 **编辑** 按钮修改因子
5. 点击 **删除** 按钮删除因子(软删除)

### 因子计算

1. 进入 **因子计算** 标签页
2. 在 **因子管理** 中选择要计算的因子(复选框)
3. 输入标的代码或点击 **从MODULE2导入**
4. 设置时间范围
5. 点击 **开始计算**
6. 查看进度条和状态

### 因子查看

1. 进入 **因子查看** 标签页
2. 输入标的代码
3. 选择时间范围
4. 在因子管理中选择要查看的因子
5. 点击 **查询** 查看表格
6. 点击 **可视化** 在弹窗中打开MODULE5图表

## 🔧 配置

配置文件: `src/module3_factor/configs/module3_config.yaml`

```yaml
database:
  host: localhost
  port: 5432
  database: financial_data
  user: postgres
  password: your_password

web:
  host: 0.0.0.0
  port: 8003
  debug: true
```

## 🎯 未来计划

### 待开发功能 (TODO)

- [ ] **动态因子加载器**: 从数据库动态加载和执行因子代码
- [ ] **改造FactorManager**: 支持数据库因子的实际计算
- [ ] **因子性能分析**: 显示IC、IR、夏普比率等指标
- [ ] **因子回测**: 集成MODULE4进行因子回测
- [ ] **因子组合**: 创建和管理因子组合
- [ ] **文件上传**: 支持上传.py文件作为因子
- [ ] **代码编辑器**: 集成CodeMirror进行在线编辑
- [ ] **版本控制**: 因子历史版本管理

## ⚠️ 注意事项

1. **数据库连接**: 确保PostgreSQL正在运行且配置正确
2. **MODULE2/MODULE5**: 如需使用集成功能，确保对应模块正在运行
3. **端口冲突**: 默认端口8003，如有冲突请修改配置
4. **因子计算**: 当前因子计算仍使用原有代码，数据库因子暂时仅用于展示

## 🐛 已知问题

1. 动态因子加载器尚未实现，新创建的因子暂时无法参与计算
2. 因子公式编辑器需要更好的验证机制
3. MODULE2/MODULE5的API接口需要根据实际情况调整

## 📞 技术支持

如有问题，请查看日志文件或联系开发团队。

---

**版本**: v2.0
**更新日期**: 2025-10-18
**作者**: AI Assistant

