# 模块启动指南

## 问题诊断

之前Module 3和Module 5无法启动的原因：
- 使用了**硬编码的相对路径**来加载配置文件
- 例如：`'src/module3_factor/configs/module3_config.yaml'`
- 这只在**项目根目录**运行时有效，在模块目录运行时会失败

## 已修复

✅ **Module 3** 和 **Module 5** 已修复为使用 `Path(__file__).parent` 来定位配置文件
✅ 现在可以从**任何目录**启动模块

## 启动方式

### 方式1: 使用启动脚本（推荐）

在项目根目录 `D:\25CB1\` 下双击运行：

#### 启动单个模块
- `start_module3.bat` - 因子引擎
- `start_module4.bat` - 回测系统
- `start_module5.bat` - K线可视化
- `start_module6.bat` - 交易系统

#### 启动所有模块
- `start_all_modules.bat` - 一键启动所有6个模块

### 方式2: 命令行启动

打开**PowerShell**或**CMD**，执行：

```powershell
# Module 3
cd D:\25CB1\src\module3_factor
python app.py

# Module 4
cd D:\25CB1\src\module4_backtest
python app.py

# Module 5
cd D:\25CB1\src\module5_visualization
python app.py

# Module 6
cd D:\25CB1\src\module6_trading
python app.py
```

### 方式3: 直接运行app.py

进入对应模块目录，直接运行 `python app.py`

## 访问地址

启动成功后，访问以下URL：

| 模块 | 端口 | URL |
|------|------|-----|
| Module 1 | 8001 | http://localhost:8001 |
| Module 2 | 8002 | http://localhost:8002 |
| Module 3 | 8003 | http://localhost:8003 |
| Module 4 | 8004 | http://localhost:8004 |
| Module 5 | 8005 | http://localhost:8005 |
| Module 6 | 8006 | http://localhost:8006 |

## 验证启动成功

启动后应该看到类似的输出：

```
2025-10-18 XX:XX:XX - app - INFO - ✓ 配置文件加载成功
2025-10-18 XX:XX:XX - app - INFO - ✓ 组件初始化成功
 * Running on http://127.0.0.1:800X
```

## 故障排除

### 问题1: "Failed to fetch" 或连接失败
**原因**: 后端服务未启动
**解决**: 确保对应模块的 `python app.py` 正在运行

### 问题2: 端口被占用
**现象**: `Address already in use`
**解决**: 
1. 关闭已运行的该模块实例
2. 或修改配置文件中的端口号

### 问题3: 配置文件加载失败
**现象**: `✗ 加载配置文件失败`
**解决**: 
1. 确认配置文件存在：`src/moduleX_xxx/configs/moduleX_config.yaml`
2. 检查YAML格式是否正确

### 问题4: 数据库连接失败
**原因**: PostgreSQL未启动或配置错误
**解决**: 
1. 确认PostgreSQL服务运行中
2. 检查 `configs/database.yaml` 配置

## 依赖检查

确保安装了所有依赖：

```powershell
# 项目根目录
pip install -r requirements.txt

# 或单独模块
cd src/module3_factor
pip install -r requirements.txt
```

## 快速测试

测试所有模块是否可访问：

```powershell
# 在浏览器打开或使用curl
curl http://localhost:8001
curl http://localhost:8002
curl http://localhost:8003
curl http://localhost:8004
curl http://localhost:8005
curl http://localhost:8006
```

## 停止模块

- **Windows**: 关闭对应的命令行窗口
- **或**: 在窗口中按 `Ctrl+C`

