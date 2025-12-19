#!/bin/bash

# Cursor Linux 安装脚本
# 适用于腾讯云VNC环境

set -e

echo "=========================================="
echo "Cursor Linux 安装脚本"
echo "=========================================="

# 检查是否为root用户
if [ "$EUID" -eq 0 ]; then 
    INSTALL_DIR="/opt/cursor"
    BIN_DIR="/usr/local/bin"
    DESKTOP_DIR="/usr/share/applications"
    ICON_DIR="/usr/share/pixmaps"
else
    INSTALL_DIR="$HOME/.local/share/cursor"
    BIN_DIR="$HOME/.local/bin"
    DESKTOP_DIR="$HOME/.local/share/applications"
    ICON_DIR="$HOME/.local/share/pixmaps"
    echo "注意: 未使用root权限，将安装到用户目录"
fi

# 创建必要的目录
echo "创建安装目录..."
mkdir -p "$INSTALL_DIR"
mkdir -p "$BIN_DIR"
mkdir -p "$DESKTOP_DIR"
mkdir -p "$ICON_DIR"

# 检测系统架构
ARCH=$(uname -m)
case "$ARCH" in
    x86_64)
        ARCH_TYPE="x86_64"
        ;;
    aarch64|arm64)
        ARCH_TYPE="arm64"
        ;;
    *)
        echo "错误: 不支持的架构 $ARCH"
        exit 1
        ;;
esac

echo "检测到系统架构: $ARCH_TYPE"

# 获取最新版本信息
echo "正在获取最新版本信息..."
CURSOR_VERSION=$(curl -s https://www.cursor.com/api/download/version 2>/dev/null || echo "")

if [ -z "$CURSOR_VERSION" ]; then
    echo "无法自动获取版本，使用最新稳定版..."
    CURSOR_VERSION="latest"
fi

# 下载Cursor AppImage
echo "正在下载 Cursor..."
CURSOR_URL="https://downloader.cursor.sh/linux/appImage/$ARCH_TYPE"

cd "$INSTALL_DIR"
if [ -f "cursor.AppImage" ]; then
    echo "发现已存在的 cursor.AppImage，备份为 cursor.AppImage.bak"
    mv cursor.AppImage cursor.AppImage.bak
fi

# 下载文件
if command -v wget &> /dev/null; then
    wget -O cursor.AppImage "$CURSOR_URL" --progress=bar:force 2>&1 | grep -E "(saving|%)" || true
elif command -v curl &> /dev/null; then
    curl -L -o cursor.AppImage "$CURSOR_URL" --progress-bar
else
    echo "错误: 需要 wget 或 curl 来下载文件"
    exit 1
fi

# 检查下载是否成功
if [ ! -f "cursor.AppImage" ] || [ ! -s "cursor.AppImage" ]; then
    echo "错误: 下载失败，尝试备用方法..."
    
    # 备用下载方法：从GitHub releases获取
    echo "尝试从官方下载页面获取..."
    echo "请访问 https://cursor.sh/downloads 手动下载AppImage文件"
    echo "下载后，请将文件保存为: $INSTALL_DIR/cursor.AppImage"
    echo "然后运行: chmod +x $INSTALL_DIR/cursor.AppImage"
    exit 1
fi

# 设置执行权限
chmod +x cursor.AppImage

# 创建启动脚本
echo "创建启动脚本..."
cat > "$BIN_DIR/cursor" << 'EOF'
#!/bin/bash
INSTALL_DIR="/opt/cursor"
if [ ! -f "$INSTALL_DIR/cursor.AppImage" ]; then
    INSTALL_DIR="$HOME/.local/share/cursor"
fi
exec "$INSTALL_DIR/cursor.AppImage" "$@"
EOF

chmod +x "$BIN_DIR/cursor"

# 下载图标（如果可能）
echo "设置图标..."
ICON_URL="https://cursor.sh/favicon.ico"
if command -v wget &> /dev/null; then
    wget -q -O "$ICON_DIR/cursor.png" "$ICON_URL" 2>/dev/null || true
elif command -v curl &> /dev/null; then
    curl -s -o "$ICON_DIR/cursor.png" "$ICON_URL" 2>/dev/null || true
fi

# 创建桌面文件
echo "创建桌面快捷方式..."
cat > "$DESKTOP_DIR/cursor.desktop" << EOF
[Desktop Entry]
Name=Cursor
Comment=AI-first code editor
Exec=$BIN_DIR/cursor %F
Icon=$ICON_DIR/cursor.png
Terminal=false
Type=Application
Categories=Development;TextEditor;
MimeType=text/plain;inode/directory;
StartupNotify=true
EOF

# 确保PATH包含bin目录
if [[ ":$PATH:" != *":$BIN_DIR:"* ]]; then
    echo ""
    echo "=========================================="
    echo "重要提示: 需要将 $BIN_DIR 添加到PATH"
    echo "=========================================="
    echo "请执行以下命令之一："
    echo ""
    echo "对于 bash:"
    echo "  echo 'export PATH=\"\$PATH:$BIN_DIR\"' >> ~/.bashrc"
    echo "  source ~/.bashrc"
    echo ""
    echo "对于 zsh:"
    echo "  echo 'export PATH=\"\$PATH:$BIN_DIR\"' >> ~/.zshrc"
    echo "  source ~/.zshrc"
    echo ""
fi

echo ""
echo "=========================================="
echo "安装完成！"
echo "=========================================="
echo ""
echo "Cursor 已安装到: $INSTALL_DIR"
echo ""
echo "使用方法:"
echo "  1. 在终端运行: cursor"
echo "  2. 打开文件: cursor /path/to/file"
echo "  3. 打开目录: cursor /path/to/directory"
echo ""
echo "如果 'cursor' 命令不可用，请确保 $BIN_DIR 在PATH中"
echo "或者直接运行: $INSTALL_DIR/cursor.AppImage"
echo ""






