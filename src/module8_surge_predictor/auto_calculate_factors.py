#!/usr/bin/env python
# coding: utf-8
"""
自动启动Module3并计算因子
"""
import sys
import io
import time
import requests
import subprocess
from pathlib import Path
from datetime import datetime, timedelta

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

print("=" * 80)
print("自动计算因子")
print("=" * 80)

# 定义参数
MODULE3_URL = "http://localhost:8003"
SYMBOLS = ['110099.SH', '113628.SH', '113697.SH', '113699.SH', '123034.SZ']
FACTOR_NAMES = [
    'InstantReturn', 'Acceleration', 'PriceBreakout',
    'BigOrderInflow', 'VolumeConcentration', 'VPDivergence',
    'FollowStrength', 'ChaseRisk', 'RSI14', 'Momentum',
    'VWAP', 'BigOrderRatio', 'VolumeImpulse',
    'PulseIntensity', 'ExhaustionCounter', 
    'OrderEatingSpeed', 'OrderWallStability', 'BigOrderWithdraw'
]

# 时间范围: 最近7天
end_time = datetime.now()
start_time = end_time - timedelta(days=7)

print(f"\n配置:")
print(f"  标的: {len(SYMBOLS)} 个")
print(f"  因子: {len(FACTOR_NAMES)} 个")
print(f"  时间: {start_time.date()} ~ {end_time.date()}")

# 步骤1: 检查Module3是否运行
print(f"\n[1/4] 检查Module3状态...")

try:
    response = requests.get(f"{MODULE3_URL}/api/health", timeout=3)
    if response.status_code == 200:
        print("✓ Module3已在运行")
        module3_process = None
    else:
        raise Exception("Module3未响应")
except:
    print("⚠ Module3未运行,正在启动...")
    
    # 启动Module3
    module3_dir = Path(__file__).parent.parent / 'module3_factor'
    module3_process = subprocess.Popen(
        [sys.executable, 'app.py'],
        cwd=module3_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    
    # 等待启动
    print("  等待Module3启动...")
    max_wait = 30
    for i in range(max_wait):
        time.sleep(1)
        try:
            response = requests.get(f"{MODULE3_URL}/api/health", timeout=2)
            if response.status_code == 200:
                print(f"✓ Module3已启动 (用时 {i+1}秒)")
                break
        except:
            if i == max_wait - 1:
                print("✗ Module3启动超时")
                if module3_process:
                    module3_process.terminate()
                sys.exit(1)

# 步骤2: 触发因子计算
print(f"\n[2/4] 触发因子计算...")

payload = {
    'symbols': SYMBOLS,
    'factor_names': FACTOR_NAMES,
    'start_time': start_time.isoformat(),
    'end_time': end_time.isoformat()
}

try:
    response = requests.post(
        f"{MODULE3_URL}/api/calculate",
        json=payload,
        timeout=10
    )
    
    if response.status_code == 200:
        result = response.json()
        if result.get('success'):
            print("✓ 计算任务已启动")
        else:
            print(f"✗ 启动失败: {result.get('message')}")
            sys.exit(1)
    else:
        print(f"✗ API调用失败: {response.status_code}")
        sys.exit(1)
        
except Exception as e:
    print(f"✗ 请求失败: {e}")
    sys.exit(1)

# 步骤3: 监控计算进度
print(f"\n[3/4] 监控计算进度...")

last_progress = -1
while True:
    try:
        response = requests.get(
            f"{MODULE3_URL}/api/calculation/status",
            timeout=5
        )
        
        if response.status_code == 200:
            status = response.json()
            
            if not status.get('is_running'):
                print("\n✓ 计算完成")
                break
            
            progress = status.get('progress', 0)
            current = status.get('current_symbol', '')
            completed = status.get('completed_symbols', 0)
            total = status.get('total_symbols', 0)
            
            if progress != last_progress:
                print(f"  进度: {progress}% ({completed}/{total}) - {current}")
                last_progress = progress
        
        time.sleep(2)
        
    except KeyboardInterrupt:
        print("\n⚠ 用户中断")
        sys.exit(1)
    except Exception as e:
        print(f"⚠ 查询状态失败: {e}")
        time.sleep(2)

# 步骤4: 验证结果
print(f"\n[4/4] 验证因子数据...")

sys.path.insert(0, str(Path(__file__).parent))
from backend.db_manager import DatabaseManager

db = DatabaseManager()
conn = db.get_connection()

if conn:
    cursor = conn.cursor()
    cursor.execute("""
        SELECT COUNT(*)
        FROM factor_values
        WHERE timestamp >= %s AND timestamp <= %s
    """, (start_time, end_time))
    
    count = cursor.fetchone()[0]
    print(f"✓ 因子记录数: {count}")
    
    if count == 0:
        print("⚠ 警告: 没有生成因子数据")
    
    db.close()
else:
    print("⚠ 无法验证(数据库连接失败)")

print("\n" + "=" * 80)
print("因子计算完成")
print("=" * 80)
print("\n下一步: 运行训练和回测")
print("  python auto_train_backtest.py")

