#!/bin/bash
# 停止可转债量化交易系统所有模块

echo "=========================================="
echo "停止可转债量化交易系统"
echo "=========================================="

# 杀死所有模块进程
pkill -f "python3 -m http.server 8000" 2>/dev/null && echo "✓ 导航页已停止"
pkill -f "module1_subscription.*app.py" 2>/dev/null && echo "✓ Module1 已停止"
pkill -f "module2_jvquant.*app.py" 2>/dev/null && echo "✓ Module2 已停止"
pkill -f "module3_factor.*app.py" 2>/dev/null && echo "✓ Module3 已停止"
pkill -f "module4_backtest.*app.py" 2>/dev/null && echo "✓ Module4 已停止"
pkill -f "module5_visualization.*app.py" 2>/dev/null && echo "✓ Module5 已停止"
pkill -f "module6_trading.*app.py" 2>/dev/null && echo "✓ Module6 已停止"
pkill -f "module8_surge_predictor.*app.py" 2>/dev/null && echo "✓ Module8 已停止"

sleep 1

# 检查是否全部停止
remaining=$(ss -tlnp | grep -c -E "800[0-8]" || echo 0)
if [ "$remaining" -eq 0 ]; then
    echo ""
    echo "=========================================="
    echo "✓ 所有模块已成功停止"
    echo "=========================================="
else
    echo ""
    echo "⚠ 仍有 $remaining 个服务在运行"
    ss -tlnp | grep -E "800[0-8]"
fi

