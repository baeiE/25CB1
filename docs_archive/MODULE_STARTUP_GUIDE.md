# Module 3/4/5/6 快速启动指南

## ✅ Module 3 当前状态

**服务状态**: ✅ 运行中  
**端口**: 8003  
**模式**: 降级模式（数据库未连接）  
**访问**: http://localhost:8003

## 🚀 启动所有模块

### 方法1: 一键启动所有模块

在项目根目录 `D:\25CB1\` 双击：
```
start_all_modules.bat
```

### 方法2: 单独启动各个模块

#### Module 3 - 因子引擎 (端口8003)
```powershell
cd D:\25CB1\src\module3_factor
python app.py
```

#### Module 4 - 回测系统 (端口8004)
```powershell
cd D:\25CB1\src\module4_backtest
python app.py
```

#### Module 5 - K线可视化 (端口8005)
```powershell
cd D:\25CB1\src\module5_visualization
python app.py
```

#### Module 6 - 交易系统 (端口8006)
```powershell
cd D:\25CB1\src\module6_trading
python app.py
```

## 📊 访问地址

| 模块 | 端口 | URL | 说明 |
|------|------|-----|------|
| Module 1 | 8001 | http://localhost:8001 | 订阅管理 |
| Module 2 | 8002 | http://localhost:8002 | 数据采集 |
| Module 3 | 8003 | http://localhost:8003 | 因子引擎 |
| Module 4 | 8004 | http://localhost:8004 | 回测系统 |
| Module 5 | 8005 | http://localhost:8005 | K线可视化 |
| Module 6 | 8006 | http://localhost:8006 | 交易系统 |

## 🔧 数据库连接问题

### 当前状态
- 所有模块都已修复编码问题
- 添加了 `client_encoding='UTF8'` 参数
- 即使数据库未连接，Web UI也能正常访问

### 检查PostgreSQL状态
```powershell
# 检查服务状态
sc query postgresql*

# 或在Windows服务中查看
services.msc
```

### 如果PostgreSQL未运行
模块仍会启动，但：
- ✅ Web界面正常
- ⚠️ API返回503错误
- ⚠️ 数据功能不可用

## 🛠️ 故障排除

### 端口被占用
```powershell
# 查看端口占用
netstat -ano | findstr :800X

# 终止进程
taskkill /F /PID <进程ID>
```

### 检查模块状态
```powershell
# Module 3示例
curl http://localhost:8003/api/status
```

### 查看日志
启动时的控制台会显示详细日志

## 📝 便捷脚本

项目根目录已创建：
- `start_module3.bat` - 启动Module 3
- `start_module4.bat` - 启动Module 4
- `start_module5.bat` - 启动Module 5
- `start_module6.bat` - 启动Module 6
- `start_all_modules.bat` - 一键启动所有模块
- `restart_module3.bat` - 重启Module 3
- `start_module3_debug.bat` - 调试模式启动

## 🎯 推荐工作流

1. 启动Module 1（订阅管理）
2. 启动Module 2（数据采集）
3. 启动Module 3-6（分析和交易）

或使用 `start_all_modules.bat` 一键启动！

