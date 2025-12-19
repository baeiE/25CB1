@echo off
chcp 65001 >nul
REM 关闭所有后台运行的模块
cd /d %~dp0

echo ========================================
echo 关闭所有模块
echo ========================================
echo.

REM 检查PID文件是否存在
if not exist logs\pids.txt (
    echo ⚠ 未找到PID文件 (logs\pids.txt)
    echo.
    echo 可能的原因：
    echo   1. 服务未通过"后台启动"脚本启动
    echo   2. PID文件已被删除
    echo.
    echo 尝试通过端口查找进程...
    echo.
    
    REM 备用方案：通过端口查找并终止进程
    call :kill_by_port 8001 Module1
    call :kill_by_port 8002 Module2
    call :kill_by_port 8025 Module2.5
    call :kill_by_port 8003 Module3
    call :kill_by_port 8004 Module4
    call :kill_by_port 8005 Module5
    call :kill_by_port 8006 Module6
    call :kill_by_port 8008 Module8
    
    goto :end
)

echo 使用Python进程管理器关闭所有模块...
echo.

python scripts\process_manager.py stop_all

echo.
echo ========================================
echo ✓ 所有模块关闭命令已执行
echo ========================================
echo.
echo 等待5秒确认进程已终止...
timeout /t 5 >nul
echo.
echo 验证端口状态...

REM 检查端口是否还在监听
call :check_port 8001 Module1
call :check_port 8002 Module2
call :check_port 8025 Module2.5
call :check_port 8003 Module3
call :check_port 8004 Module4
call :check_port 8005 Module5
call :check_port 8006 Module6
call :check_port 8008 Module8

echo.
echo 提示：如果有端口仍在监听，请手动检查任务管理器
echo.

goto :end

:kill_by_port
setlocal
set PORT=%1
set NAME=%2

for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":%PORT% " ^| findstr "LISTENING"') do (
    echo 终止 %NAME% 进程 (PID: %%a, Port: %PORT%)
    taskkill /F /PID %%a >nul 2>&1
)
endlocal
exit /b 0

:check_port
setlocal
set PORT=%1
set NAME=%2

netstat -ano | findstr ":%PORT% " | findstr "LISTENING" >nul
if %errorlevel%==0 (
    echo   ✗ %NAME% 端口 %PORT% 仍在监听
) else (
    echo   ✓ %NAME% 端口 %PORT% 已释放
)
endlocal
exit /b 0

:end
pause

