@echo off
chcp 65001 >nul
REM 后台静默启动所有模块
cd /d %~dp0

echo ========================================
echo 后台启动所有模块 - 无窗口模式
echo ========================================
echo.

REM 创建logs目录
if not exist logs mkdir logs

REM 清除旧的PID文件
if exist logs\pids.txt del /q logs\pids.txt

echo 正在后台启动所有模块（无窗口）...
echo.

REM 使用Python进程管理器启动各模块
echo [1/8] 启动 Module1 (订阅管理)...
python scripts\process_manager.py start Module1 src\module1_subscription 8001
if %errorlevel%==0 (
    echo   ✓ Module1 启动成功
) else (
    echo   ✗ Module1 启动失败
)

timeout /t 3 >nul

echo [2/8] 启动 Module2 (数据采集)...
python scripts\process_manager.py start Module2 src\module2_jvquant 8002
if %errorlevel%==0 (
    echo   ✓ Module2 启动成功
) else (
    echo   ✗ Module2 启动失败
)

timeout /t 3 >nul

echo [3/8] 启动 Module2.5 (流式因子)...
python scripts\process_manager.py start Module2.5 src\module2.5_streaming_factors 8025
if %errorlevel%==0 (
    echo   ✓ Module2.5 启动成功
) else (
    echo   ✗ Module2.5 启动失败
)

timeout /t 3 >nul

echo [4/8] 启动 Module3 (因子计算)...
python scripts\process_manager.py start Module3 src\module3_factor 8003
if %errorlevel%==0 (
    echo   ✓ Module3 启动成功
) else (
    echo   ✗ Module3 启动失败
)

timeout /t 3 >nul

echo [5/8] 启动 Module4 (回测系统)...
python scripts\process_manager.py start Module4 src\module4_backtest 8004
if %errorlevel%==0 (
    echo   ✓ Module4 启动成功
) else (
    echo   ✗ Module4 启动失败
)

timeout /t 3 >nul

echo [6/8] 启动 Module5 (可视化)...
python scripts\process_manager.py start Module5 src\module5_visualization 8005
if %errorlevel%==0 (
    echo   ✓ Module5 启动成功
) else (
    echo   ✗ Module5 启动失败
)

timeout /t 3 >nul

echo [7/8] 启动 Module6 (交易系统)...
python scripts\process_manager.py start Module6 src\module6_trading 8006
if %errorlevel%==0 (
    echo   ✓ Module6 启动成功
) else (
    echo   ✗ Module6 启动失败
)

timeout /t 3 >nul

echo [8/8] 启动 Module8 (信号预测)...
python scripts\process_manager.py start Module8 src\module8_surge_predictor 8008
if %errorlevel%==0 (
    echo   ✓ Module8 启动成功
) else (
    echo   ✗ Module8 启动失败
)

echo.
echo ========================================
echo ✓ 所有模块已在后台启动（无窗口）
echo ========================================
echo.
echo 等待10秒让服务完全启动...
timeout /t 10 >nul
echo.
echo ========================================
echo 服务访问地址：
echo ========================================
echo   Module1 订阅:   http://localhost:8001
echo   Module2 监控:   http://localhost:8002
echo   Module2.5 流式: http://localhost:8025
echo   Module3 因子:   http://localhost:8003
echo   Module4 回测:   http://localhost:8004
echo   Module5 可视化: http://localhost:8005
echo   Module6 交易:   http://localhost:8006
echo   Module8 预测:   http://localhost:8008
echo.
echo ========================================
echo 核心功能页面：
echo ========================================
echo   信号综合排名: http://localhost:8008/signal-ranking
echo   信号+回测:    http://localhost:8008/trading-signals
echo   数据监控:     http://localhost:8002
echo.
echo ========================================
echo 管理命令：
echo ========================================
echo   查看服务状态:  双击 "查看服务状态.bat"
echo   关闭所有服务:  双击 "关闭所有模块.bat"
echo   查看日志:      logs\moduleX.log
echo.
echo 提示：所有服务已在后台运行，可以关闭此窗口
echo ========================================
echo.

pause

