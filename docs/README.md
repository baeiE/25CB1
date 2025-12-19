# 可转债量化交易系统 - 文档中心

**最后更新**: 2025-11-09

---

## 📚 文档导航

### 🏗️ 架构设计
- [系统整体架构](../PLANS/项目中间再次规划.md) - 完整的系统架构说明
- [数据流设计](architecture/data-flow.md) - 数据在各模块间的流转
- [数据库设计](architecture/database-schema.md) - 数据库表结构说明

### 📦 模块文档

#### 核心模块
- [Module1 - 标的订阅管理](modules/module1-subscription.md)
- [Module2 - 实时数据采集](modules/module2-jvquant.md)
- [Module2.5 - 流式因子计算](modules/module2.5-streaming.md) 🆕
- [Module3 - 因子计算引擎](modules/module3-factor.md)
- [Module4 - 回测系统](modules/module4-backtest.md)
- [Module5 - K线可视化](modules/module5-visualization.md)
- [Module6 - 模拟交易](modules/module6-trading.md)
- [Module8 - 拉升预测引擎](modules/module8-surge-predictor.md)

#### 支持模块
- [通用工具库](modules/common-utils.md)
- [数据库管理](modules/database-manager.md)
- [配置管理](modules/config-management.md)

### 📖 使用指南
- [快速开始](guides/quick-start.md) - 5分钟快速上手
- [系统部署](guides/deployment.md) - 部署和运维指南
- [配置说明](guides/configuration.md) - 配置文件详解
- [API参考](guides/api-reference.md) - RESTful API文档
- [常见问题](guides/faq.md) - FAQ和故障排查

### 📊 开发文档
- [开发规范](guides/development-guidelines.md) - 代码规范和最佳实践
- [测试指南](guides/testing-guide.md) - 单元测试和集成测试
- [贡献指南](guides/contributing.md) - 如何参与开发

### 📜 历史记录
- [实施进度报告](../PLANS/实施进度报告_2025-11-09.md)
- [优化完成总结](../PLANS/项目优化完成总结_2025-11-09.md)
- [因子定义对应关系](../PLANS/因子定义对应关系.md)
- [历史版本记录](history/changelog.md)

---

## 🚀 快速链接

### 启动系统
```bash
# 后台启动所有模块
后台启动所有模块.bat

# 查看服务状态
查看服务状态.bat

# 关闭所有模块
关闭所有模块.bat
```

### 访问地址
- **统一导航页**: http://localhost:8000
- **Module1 订阅管理**: http://localhost:8001
- **Module2 数据采集**: http://localhost:8002
- **Module3 因子引擎**: http://localhost:8003
- **Module4 回测系统**: http://localhost:8004
- **Module5 K线可视化**: http://localhost:8005
- **Module6 模拟交易**: http://localhost:8006
- **Module8 拉升预测**: http://localhost:8008

---

## 📋 文档分类说明

### architecture/ - 架构设计文档
系统整体设计、技术选型、架构决策等文档

### modules/ - 各模块文档
每个模块的详细说明、API文档、使用示例

### guides/ - 使用指南
面向用户的操作指南、配置说明、最佳实践

### history/ - 历史记录
版本变更记录、实施报告、问题修复记录

---

## 🔍 查找文档

### 按功能查找
- **数据采集**: Module1, Module2
- **因子计算**: Module3, Module2.5
- **策略回测**: Module4
- **数据可视化**: Module5
- **交易执行**: Module6
- **预测分析**: Module8

### 按角色查找
- **新用户**: 快速开始 → 使用指南 → 常见问题
- **开发者**: 架构设计 → 模块文档 → 开发规范
- **运维人员**: 系统部署 → 配置说明 → 故障排查

---

## 📝 文档维护

### 如何更新文档
1. 修改对应的Markdown文件
2. 更新本文件的链接（如有新增）
3. 提交更改并注明更新内容

### 文档规范
- 使用Markdown格式
- 包含代码示例和截图
- 保持简洁清晰
- 定期更新

---

**维护人**: 项目团队  
**联系方式**: 见项目README
