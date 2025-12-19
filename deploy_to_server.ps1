# 部署脚本：将项目推送到服务器
# 使用方法：.\deploy_to_server.ps1 -ServerUser "your_username" -ServerIP "43.153.51.135"

param(
    [Parameter(Mandatory=$true)]
    [string]$ServerUser,
    
    [Parameter(Mandatory=$false)]
    [string]$ServerIP = "43.153.51.135",
    
    [Parameter(Mandatory=$false)]
    [string]$ServerPath = "~/projects/25CB1.git"
)

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "项目部署到服务器脚本" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# 检查是否在项目目录
if (-not (Test-Path ".git")) {
    Write-Host "错误：当前目录不是Git仓库！" -ForegroundColor Red
    Write-Host "请确保在项目根目录执行此脚本" -ForegroundColor Yellow
    exit 1
}

Write-Host "步骤1：检查Git状态..." -ForegroundColor Yellow
$status = git status --short
if ($status) {
    Write-Host "发现未提交的更改，正在添加..." -ForegroundColor Yellow
    git add .
    $commitMsg = Read-Host "请输入提交信息（直接回车使用默认信息）"
    if ([string]::IsNullOrWhiteSpace($commitMsg)) {
        $commitMsg = "Update: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
    }
    git commit -m $commitMsg
}

Write-Host ""
Write-Host "步骤2：检查远程仓库配置..." -ForegroundColor Yellow
$remote = git remote get-url origin 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "未配置远程仓库，正在添加..." -ForegroundColor Yellow
    $remoteUrl = "$ServerUser@${ServerIP}:$ServerPath"
    git remote add origin $remoteUrl
    Write-Host "已添加远程仓库: $remoteUrl" -ForegroundColor Green
} else {
    Write-Host "当前远程仓库: $remote" -ForegroundColor Green
    $update = Read-Host "是否更新远程仓库地址？(y/n)"
    if ($update -eq "y" -or $update -eq "Y") {
        $remoteUrl = "$ServerUser@${ServerIP}:$ServerPath"
        git remote set-url origin $remoteUrl
        Write-Host "已更新远程仓库: $remoteUrl" -ForegroundColor Green
    }
}

Write-Host ""
Write-Host "步骤3：准备推送代码..." -ForegroundColor Yellow
Write-Host "请确保服务器上已创建bare仓库：" -ForegroundColor Yellow
Write-Host "  ssh $ServerUser@${ServerIP}" -ForegroundColor Cyan
Write-Host "  mkdir -p $ServerPath" -ForegroundColor Cyan
Write-Host "  cd $ServerPath" -ForegroundColor Cyan
Write-Host "  git init --bare" -ForegroundColor Cyan
Write-Host ""

$confirm = Read-Host "服务器上的bare仓库已创建？(y/n)"
if ($confirm -ne "y" -and $confirm -ne "Y") {
    Write-Host "请先在服务器上创建bare仓库，然后重新运行此脚本" -ForegroundColor Yellow
    exit 0
}

Write-Host ""
Write-Host "步骤4：推送代码到服务器..." -ForegroundColor Yellow
try {
    git push -u origin master
    if ($LASTEXITCODE -eq 0) {
        Write-Host ""
        Write-Host "========================================" -ForegroundColor Green
        Write-Host "推送成功！" -ForegroundColor Green
        Write-Host "========================================" -ForegroundColor Green
        Write-Host ""
        Write-Host "在服务器上执行以下命令克隆项目：" -ForegroundColor Yellow
        Write-Host "  ssh $ServerUser@${ServerIP}" -ForegroundColor Cyan
        Write-Host "  cd ~" -ForegroundColor Cyan
        Write-Host "  git clone $ServerPath 25CB1" -ForegroundColor Cyan
        Write-Host "  cd 25CB1" -ForegroundColor Cyan
    } else {
        Write-Host "推送失败，请检查错误信息" -ForegroundColor Red
    }
} catch {
    Write-Host "推送过程中发生错误: $_" -ForegroundColor Red
}
