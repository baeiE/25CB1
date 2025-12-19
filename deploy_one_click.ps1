# 一键部署脚本 - 自动完成所有步骤
# 使用方法：.\deploy_one_click.ps1

param(
    [string]$ServerUser = "ubuntu",
    [string]$ServerIP = "43.153.51.135",
    [string]$ServerPath = "~/projects/25CB1.git"
)

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "一键部署到服务器" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "服务器: $ServerUser@${ServerIP}" -ForegroundColor Yellow
Write-Host ""

# 检查Git仓库
if (-not (Test-Path ".git")) {
    Write-Host "错误：当前目录不是Git仓库！" -ForegroundColor Red
    exit 1
}

# 步骤1：在服务器上创建bare仓库
Write-Host "步骤1：在服务器上创建bare仓库..." -ForegroundColor Yellow
$createRepoCmd = "mkdir -p ~/projects/25CB1.git && cd ~/projects/25CB1.git && git init --bare"
Write-Host "执行命令: ssh $ServerUser@${ServerIP} `"$createRepoCmd`"" -ForegroundColor Gray

try {
    $result = ssh "$ServerUser@${ServerIP}" $createRepoCmd 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host "✓ 服务器仓库创建成功" -ForegroundColor Green
    } else {
        Write-Host "⚠ 创建仓库时可能出现问题，但继续尝试推送..." -ForegroundColor Yellow
        Write-Host "输出: $result" -ForegroundColor Gray
    }
} catch {
    Write-Host "⚠ 无法自动创建仓库，请手动执行：" -ForegroundColor Yellow
    Write-Host "  ssh $ServerUser@${ServerIP}" -ForegroundColor Cyan
    Write-Host "  mkdir -p ~/projects/25CB1.git" -ForegroundColor Cyan
    Write-Host "  cd ~/projects/25CB1.git" -ForegroundColor Cyan
    Write-Host "  git init --bare" -ForegroundColor Cyan
    Write-Host ""
    $continue = Read-Host "是否继续尝试推送？(y/n)"
    if ($continue -ne "y" -and $continue -ne "Y") {
        exit 0
    }
}

Write-Host ""

# 步骤2：配置远程仓库
Write-Host "步骤2：配置远程仓库..." -ForegroundColor Yellow
$remoteUrl = "$ServerUser@${ServerIP}:$ServerPath"
$existingRemote = git remote get-url origin 2>$null

if ($LASTEXITCODE -ne 0) {
    git remote add origin $remoteUrl
    Write-Host "✓ 已添加远程仓库: $remoteUrl" -ForegroundColor Green
} else {
    if ($existingRemote -ne $remoteUrl) {
        git remote set-url origin $remoteUrl
        Write-Host "✓ 已更新远程仓库: $remoteUrl" -ForegroundColor Green
    } else {
        Write-Host "✓ 远程仓库已配置: $remoteUrl" -ForegroundColor Green
    }
}

Write-Host ""

# 步骤3：检查并提交未提交的更改
Write-Host "步骤3：检查Git状态..." -ForegroundColor Yellow
$status = git status --short
if ($status) {
    Write-Host "发现未提交的更改，正在提交..." -ForegroundColor Yellow
    git add .
    git commit -m "Auto commit before push: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
    Write-Host "✓ 已提交更改" -ForegroundColor Green
} else {
    Write-Host "✓ 工作区干净，无需提交" -ForegroundColor Green
}

Write-Host ""

# 步骤4：推送代码
Write-Host "步骤4：推送代码到服务器..." -ForegroundColor Yellow
Write-Host "这可能需要一些时间，请耐心等待..." -ForegroundColor Gray
Write-Host ""

try {
    git push -u origin master 2>&1 | ForEach-Object {
        Write-Host $_ -ForegroundColor Gray
    }
    
    if ($LASTEXITCODE -eq 0) {
        Write-Host ""
        Write-Host "========================================" -ForegroundColor Green
        Write-Host "✓ 推送成功！" -ForegroundColor Green
        Write-Host "========================================" -ForegroundColor Green
        Write-Host ""
        Write-Host "下一步：在服务器上克隆项目" -ForegroundColor Yellow
        Write-Host "执行以下命令：" -ForegroundColor Yellow
        Write-Host "  ssh $ServerUser@${ServerIP}" -ForegroundColor Cyan
        Write-Host "  cd ~" -ForegroundColor Cyan
        Write-Host "  git clone ~/projects/25CB1.git 25CB1" -ForegroundColor Cyan
        Write-Host "  cd 25CB1" -ForegroundColor Cyan
        Write-Host ""
        Write-Host "然后在Cursor中打开 ~/25CB1 目录即可！" -ForegroundColor Green
    } else {
        Write-Host ""
        Write-Host "========================================" -ForegroundColor Red
        Write-Host "✗ 推送失败" -ForegroundColor Red
        Write-Host "========================================" -ForegroundColor Red
        Write-Host ""
        Write-Host "可能的原因：" -ForegroundColor Yellow
        Write-Host "1. 服务器上还没有创建bare仓库" -ForegroundColor Yellow
        Write-Host "2. SSH连接问题（需要先手动连接一次接受主机密钥）" -ForegroundColor Yellow
        Write-Host "3. 权限问题" -ForegroundColor Yellow
        Write-Host ""
        Write-Host "请查看上面的错误信息，或参考 完整部署步骤.md" -ForegroundColor Yellow
    }
} catch {
    Write-Host "推送过程中发生错误: $_" -ForegroundColor Red
}
