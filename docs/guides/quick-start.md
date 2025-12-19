# 快速开始指南

本指南将帮助您在5分钟内启动可转债量化交易系统。

---

## 前置要求

### 软件环境
- ✅ Python 3.10+
- ✅ PostgreSQL 12+
- ✅ Git

### 硬件要求
- CPU: 4核以上
- 内存: 8GB以上
- 磁盘: 50GB以上

---

## 步骤1: 环境准备（2分钟）

### 1.1 检查Python版本
```bash
python --version
# 应该显示 Python 3.10.x 或更高版本
```

### 1.2 检查PostgreSQL
```bash
psql --version
# 应该显示 PostgreSQL 12.x 或更高版本
```

### 1.3 安装依赖
```bash
pip install -r requirements.txt
```

---

## 步骤2: 配置数据库（1分钟）

### 2.1 创建数据库
```sql
CREATE DATABASE trading_db;
```

### 2.2 修改配置文件
编辑 `configs/database.yaml`:
```yaml
database:
  postgresql:
    host: localhost
    port: 5432
    database: trading_db
    user: postgres
    password: your_password  # 修改为实际密码
```

### 2.3 初始化数据库表
```bash
psql -U postgres -d trading_db -f sql/create_tables.sql
```

---

## 步骤3: 启动系统（1分钟）

### 方法A: 一键启动（推荐）
```bash
# 双击运行
后台启动所有模块.bat
```

### 方法B: 手动启动
```bash
# 启动各个模块
start_module1.bat  # 订阅管理
start_module2.bat  # 数据采集
start_module3.bat  # 因子引擎
start_module5.bat  # K线可视化
start_module8.bat  # 拉升预测
```

---

## 步骤4: 验证运行（1分钟）

### 4.1 访问导航页
打开浏览器：http://localhost:8000

### 4.2 检查各模块状态
点击各模块链接，确认都能正常访问：
- ✅ Module1: http://localhost:8001
- ✅ Module2: http://localhost:8002  
- ✅ Module3: http://localhost:8003
- ✅ Module5: http://localhost:8005
- ✅ Module8: http://localhost:8008

---

## 步骤5: 开始使用

### 5.1 添加订阅标的
1. 访问 Module1: http://localhost:8001
2. 点击"HOT热榜"获取热门标的
3. 选择标的，点击"保存选中"

### 5.2 启动数据采集
1. 访问 Module2: http://localhost:8002
2. 确认订阅列表显示刚才添加的标的
3. 点击"启动采集"按钮

### 5.3 计算因子
1. 访问 Module3: http://localhost:8003
2. 选择标的和因子
3. 点击"开始计算"

### 5.4 查看预测
1. 访问 Module8: http://localhost:8008
2. 查看今日综合排名
3. 查看拉升预测信号

---

## 常见问题

### Q1: 数据库连接失败
**解决**: 检查PostgreSQL是否运行，密码是否正确

### Q2: 端口被占用
**解决**: 修改对应模块配置文件中的端口号

### Q3: 无法获取热榜数据
**解决**: 检查Tushare Token是否配置正确

---

## 下一步

- 📖 阅读[模块文档](../modules/) 了解详细功能
- 🔧 查看[配置说明](configuration.md) 自定义配置
- 💡 参考[使用指南](../README.md) 进阶使用

---

**完成！** 您已成功启动系统 🎉

