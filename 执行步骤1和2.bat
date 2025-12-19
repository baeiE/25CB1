@echo off
chcp 65001 >nul
echo ========================================
echo 步骤1：在服务器上创建bare仓库
echo ========================================
echo.
echo 正在执行SSH命令创建仓库...
echo 如果提示输入密码，请输入服务器密码
echo 如果提示确认主机密钥，输入 yes
echo.

ssh ubuntu@43.153.51.135 "mkdir -p ~/projects/25CB1.git && cd ~/projects/25CB1.git && git init --bare"

if %ERRORLEVEL% EQU 0 (
    echo.
    echo Step 1 completed: Server repository created successfully!
    echo.
) else (
    echo.
    echo Step 1 failed: Please check SSH connection and permissions
    echo.
    pause
    exit /b 1
)

echo ========================================
echo 步骤2：推送代码到服务器
echo ========================================
echo.
echo 正在推送代码...
echo 这可能需要一些时间，请耐心等待...
echo.

cd /d "%~dp0"
git push -u origin master

if %ERRORLEVEL% EQU 0 (
    echo.
    echo ========================================
    echo Step 2 completed: Code pushed successfully!
    echo ========================================
    echo.
    echo Next step: Clone project on server
    echo Execute the following commands:
    echo   ssh ubuntu@43.153.51.135
    echo   cd ~
    echo   git clone ~/projects/25CB1.git 25CB1
    echo   cd 25CB1
    echo.
) else (
    echo.
    echo Step 2 failed: Please check error messages
    echo.
)

pause
