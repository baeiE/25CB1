# 部署到服务器指南

## 方案1：在服务器上创建Git仓库并推送（推荐）

### 步骤1：在服务器上创建bare仓库

在服务器 43.153.51.135 上执行：

```bash
# SSH登录到服务器
ssh user@43.153.51.135

# 创建项目目录
mkdir -p ~/projects/25CB1.git
cd ~/projects/25CB1.git

# 初始化bare仓库
git init --bare
```

### 步骤2：在本地添加远程仓库并推送

在本地Windows机器上执行：

```powershell
cd d:\25CB1

# 添加远程仓库（替换user为实际的用户名）
git remote add origin user@43.153.51.135:~/projects/25CB1.git

# 或者使用完整路径
# git remote add origin ssh://user@43.153.51.135/~/projects/25CB1.git

# 推送代码
git push -u origin master
```

### 步骤3：在服务器上克隆仓库

在服务器上执行：

```bash
cd ~
git clone ~/projects/25CB1.git 25CB1
cd 25CB1
```

---

## 方案2：直接使用scp传输（简单快速）

### 在本地Windows机器上执行：

```powershell
# 使用scp传输整个项目（排除.git目录）
scp -r d:\25CB1\* user@43.153.51.135:~/25CB1/

# 或者使用rsync（如果安装了）
# rsync -avz --exclude='.git' d:\25CB1\ user@43.153.51.135:~/25CB1/
```

---

## 方案3：使用Git托管平台（GitHub/GitLab/Gitee）

### 步骤1：推送到Git托管平台

```powershell
cd d:\25CB1
git remote add origin https://github.com/yourusername/25CB1.git
git push -u origin master
```

### 步骤2：在服务器上克隆

```bash
cd ~
git clone https://github.com/yourusername/25CB1.git
cd 25CB1
```

---

## 注意事项

1. **替换用户名**：将命令中的 `user` 替换为服务器上的实际用户名
2. **SSH密钥**：确保已配置SSH密钥认证，否则需要输入密码
3. **防火墙**：确保服务器22端口（SSH）已开放
4. **权限**：确保有写入权限

## 推荐使用方案1

方案1的优势：
- 版本控制完整
- 后续更新方便（git pull）
- 可以追踪所有变更历史
- 支持分支管理
