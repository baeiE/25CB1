#!/bin/bash
# 检查可转债量化交易系统状态

echo "=========================================="
echo "可转债量化交易系统 - 状态检查"
echo "=========================================="
echo ""

# 检查端口
check_port() {
    local port=$1
    local name=$2
    if ss -tlnp | grep -q ":$port"; then
        echo "✓ $name :$port - 运行中"
        return 0
    else
        echo "✗ $name :$port - 未运行"
        return 1
    fi
}

online=0
total=8

check_port 8000 "导航页" && ((online++))
check_port 8001 "Module1 订阅管理" && ((online++))
check_port 8002 "Module2 数据采集" && ((online++))
check_port 8003 "Module3 因子引擎" && ((online++))
check_port 8004 "Module4 回测系统" && ((online++))
check_port 8005 "Module5 K线可视化" && ((online++))
check_port 8006 "Module6 交易系统" && ((online++))
check_port 8008 "Module8 拉升预测" && ((online++))

echo ""
echo "=========================================="
echo "在线模块: $online / $total"
echo "=========================================="

# 检查数据库
echo ""
echo "数据库状态:"
if PGPASSWORD=postgres psql -h localhost -U postgres -d trading_db -c "SELECT 1" >/dev/null 2>&1; then
    echo "✓ PostgreSQL 运行中"
else
    echo "✗ PostgreSQL 未连接"
fi

echo ""
echo "访问地址:"
echo "  导航页: http://localhost:8000"
echo "  Module1: http://localhost:8001"
echo "  Module2: http://localhost:8002"
echo "  Module3: http://localhost:8003"
echo "  Module4: http://localhost:8004"
echo "  Module5: http://localhost:8005"
echo "  Module6: http://localhost:8006"
echo "  Module8: http://localhost:8008"
echo "=========================================="

