# 完成步骤1和步骤2的PowerShell脚本
# 使用方法：.\完成步骤1和2.ps1

$ServerUser = "ubuntu"
$ServerIP = "43.153.51.135"
$ServerPath = "~/projects/25CB1.git"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "完成步骤1和步骤2" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# 步骤1：在服务器上创建bare仓库
Write-Host "步骤1：在服务器上创建bare仓库..." -ForegroundColor Yellow
Write-Host "需要SSH连接到服务器，请输入密码" -ForegroundColor Gray
Write-Host ""

$step1Cmd = "mkdir -p ~/projects/25CB1.git && cd ~/projects/25CB1.git && git init --bare"

try {
    # 使用ssh命令，会提示输入密码
    $result = & ssh "${ServerUser}@${ServerIP}" $step1Cmd 2>&1
    
    if ($LASTEXITCODE -eq 0) {
        Write-Host "✓ 步骤1完成：服务器仓库创建成功！" -ForegroundColor Green
        Write-Host ""
    } else {
        Write-Host "⚠ 步骤1可能失败，但继续尝试步骤2..." -ForegroundColor Yellow
        Write-Host "如果步骤2也失败，请手动执行步骤1" -ForegroundColor Yellow
        Write-Host ""
    }
} catch {
    Write-Host "⚠ 无法自动执行步骤1，请手动执行：" -ForegroundColor Yellow
    Write-Host "  ssh ${ServerUser}@${ServerIP}" -ForegroundColor Cyan
    Write-Host "  mkdir -p ~/projects/25CB1.git" -ForegroundColor Cyan
    Write-Host "  cd ~/projects/25CB1.git" -ForegroundColor Cyan
    Write-Host "  git init --bare" -ForegroundColor Cyan
    Write-Host ""
    $continue = Read-Host "是否继续尝试步骤2？(y/n)"
    if ($continue -ne "y" -and $continue -ne "Y") {
        exit 0
    }
}

# 步骤2：推送代码
Write-Host "步骤2：推送代码到服务器..." -ForegroundColor Yellow
Write-Host "需要SSH连接到服务器，请输入密码" -ForegroundColor Gray
Write-Host "这可能需要一些时间，请耐心等待..." -ForegroundColor Gray
Write-Host ""

cd $PSScriptRoot

try {
    # 推送代码，会提示输入密码
    git push -u origin master 2>&1 | ForEach-Object {
        Write-Host $_ -ForegroundColor Gray
    }
    
    if ($LASTEXITCODE -eq 0) {
        Write-Host ""
        Write-Host "========================================" -ForegroundColor Green
        Write-Host "✓ 步骤2完成：代码推送成功！" -ForegroundColor Green
        Write-Host "========================================" -ForegroundColor Green
        Write-Host ""
        Write-Host "下一步：在服务器上克隆项目" -ForegroundColor Yellow
        Write-Host "执行以下命令：" -ForegroundColor Yellow
        Write-Host "  ssh ${ServerUser}@${ServerIP}" -ForegroundColor Cyan
        Write-Host "  cd ~" -ForegroundColor Cyan
        Write-Host "  git clone ~/projects/25CB1.git 25CB1" -ForegroundColor Cyan
        Write-Host "  cd 25CB1" -ForegroundColor Cyan
        Write-Host ""
        Write-Host "然后在Cursor中打开 ~/25CB1 目录即可！" -ForegroundColor Green
    } else {
        Write-Host ""
        Write-Host "========================================" -ForegroundColor Red
        Write-Host "✗ 步骤2失败" -ForegroundColor Red
        Write-Host "========================================" -ForegroundColor Red
        Write-Host ""
        Write-Host "可能的原因：" -ForegroundColor Yellow
        Write-Host "1. 服务器上还没有创建bare仓库（需要先完成步骤1）" -ForegroundColor Yellow
        Write-Host "2. SSH密码输入错误" -ForegroundColor Yellow
        Write-Host "3. 权限问题" -ForegroundColor Yellow
        Write-Host ""
        Write-Host "请手动执行：" -ForegroundColor Yellow
        Write-Host "  ssh ${ServerUser}@${ServerIP}" -ForegroundColor Cyan
        Write-Host "  mkdir -p ~/projects/25CB1.git" -ForegroundColor Cyan
        Write-Host "  cd ~/projects/25CB1.git" -ForegroundColor Cyan
        Write-Host "  git init --bare" -ForegroundColor Cyan
        Write-Host "  exit" -ForegroundColor Cyan
        Write-Host ""
        Write-Host "然后再次运行此脚本" -ForegroundColor Yellow
    }
} catch {
    Write-Host "推送过程中发生错误: $_" -ForegroundColor Red
}

Write-Host ""
Read-Host "按Enter键退出"
