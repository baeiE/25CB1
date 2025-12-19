#!/bin/bash
# 启动可转债量化交易系统所有模块

PROJECT_DIR="/home/ubuntu/25CB1"
cd $PROJECT_DIR

echo "=========================================="
echo "启动可转债量化交易系统"
echo "=========================================="

# 创建日志目录
mkdir -p logs

# 启动导航页 (端口8000)
echo "[1/8] 启动导航页 :8000..."
nohup python3 -m http.server 8000 --directory $PROJECT_DIR/navigation > logs/nav.log 2>&1 &
sleep 1

# 启动 Module1 (端口8001)
echo "[2/8] 启动 Module1 订阅管理 :8001..."
(cd $PROJECT_DIR/src/module1_subscription && nohup python3 app.py > $PROJECT_DIR/logs/module1.log 2>&1 &)
sleep 1

# 启动 Module2 (端口8002)
echo "[3/8] 启动 Module2 数据采集 :8002..."
(cd $PROJECT_DIR/src/module2_jvquant && nohup python3 app.py > $PROJECT_DIR/logs/module2.log 2>&1 &)
sleep 1

# 启动 Module3 (端口8003)
echo "[4/8] 启动 Module3 因子引擎 :8003..."
(cd $PROJECT_DIR/src/module3_factor && nohup python3 app.py > $PROJECT_DIR/logs/module3.log 2>&1 &)
sleep 1

# 启动 Module4 (端口8004)
echo "[5/8] 启动 Module4 回测系统 :8004..."
(cd $PROJECT_DIR/src/module4_backtest && nohup python3 app.py > $PROJECT_DIR/logs/module4.log 2>&1 &)
sleep 1

# 启动 Module5 (端口8005)
echo "[6/8] 启动 Module5 K线可视化 :8005..."
(cd $PROJECT_DIR/src/module5_visualization && nohup python3 app.py > $PROJECT_DIR/logs/module5.log 2>&1 &)
sleep 1

# 启动 Module6 (端口8006)
echo "[7/8] 启动 Module6 交易系统 :8006..."
(cd $PROJECT_DIR/src/module6_trading && nohup python3 app.py > $PROJECT_DIR/logs/module6.log 2>&1 &)
sleep 1

# 启动 Module8 (端口8008)
echo "[8/8] 启动 Module8 拉升预测 :8008..."
(cd $PROJECT_DIR/src/module8_surge_predictor && nohup python3 app.py > $PROJECT_DIR/logs/module8.log 2>&1 &)
sleep 3

echo ""
echo "=========================================="
echo "启动完成! 检查端口状态..."
echo "=========================================="

ss -tlnp | grep -E "800[0-9]" | while read line; do
    port=$(echo "$line" | awk '{print $4}' | sed 's/.*://')
    case $port in
        8000) echo "✓ 导航页      :8000" ;;
        8001) echo "✓ Module1 订阅管理   :8001" ;;
        8002) echo "✓ Module2 数据采集   :8002" ;;
        8003) echo "✓ Module3 因子引擎   :8003" ;;
        8004) echo "✓ Module4 回测系统   :8004" ;;
        8005) echo "✓ Module5 K线可视化  :8005" ;;
        8006) echo "✓ Module6 交易系统   :8006" ;;
        8008) echo "✓ Module8 拉升预测   :8008" ;;
    esac
done

echo ""
echo "访问导航页: http://localhost:8000"
echo "=========================================="
