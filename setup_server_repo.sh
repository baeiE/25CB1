#!/bin/bash
# 在服务器上执行此脚本来创建bare仓库
# 使用方法：将此文件上传到服务器后执行 bash setup_server_repo.sh

echo "========================================"
echo "在服务器上设置Git仓库"
echo "========================================"
echo ""

# 创建项目目录
echo "步骤1：创建项目目录..."
mkdir -p ~/projects/25CB1.git
cd ~/projects/25CB1.git

# 初始化bare仓库
echo "步骤2：初始化bare仓库..."
git init --bare

echo ""
echo "========================================"
echo "仓库创建成功！"
echo "========================================"
echo ""
echo "仓库路径: ~/projects/25CB1.git"
echo ""
echo "现在可以在本地执行推送："
echo "  git push -u origin master"
echo ""
echo "然后在服务器上克隆："
echo "  cd ~"
echo "  git clone ~/projects/25CB1.git 25CB1"
echo "  cd 25CB1"
