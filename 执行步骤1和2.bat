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
    echo ✓ 步骤1完成：服务器仓库创建成功！
    echo.
) else (
    echo.
    echo ✗ 步骤1失败：请检查SSH连接和权限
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
    echo ✓ 步骤2完成：代码推送成功！
    echo ========================================
    echo.
    echo 下一步：在服务器上克隆项目
    echo 执行以下命令：
    echo   ssh ubuntu@43.153.51.135
    echo   cd ~
    echo   git clone ~/projects/25CB1.git 25CB1
    echo   cd 25CB1
    echo.
) else (
    echo.
    echo ✗ 步骤2失败：请检查错误信息
    echo.
)

pause
