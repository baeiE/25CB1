#!/usr/bin/env python
# coding: utf-8
"""
训练诊断脚本 - 详细检查为什么训练失败
"""
import yaml
import psycopg2
from pathlib import Path
from datetime import datetime, timedelta
import sys

def load_db_config():
    """加载数据库配置"""
    config_path = Path('configs/database.yaml')
    
    with open(config_path, 'r', encoding='utf-8') as f:
        full_config = yaml.safe_load(f)
    
    # 提取PostgreSQL配置
    if 'database' in full_config and 'postgresql' in full_config['database']:
        pg_config = full_config['database']['postgresql']
        db_config = {
            'host': pg_config.get('host', 'localhost'),
            'port': pg_config.get('port', 5432),
            'dbname': pg_config.get('database', 'trading_db'),
            'user': pg_config.get('user', 'postgres'),
            'password': pg_config.get('password', 'postgres')
        }
    else:
        db_config = {
            'host': full_config.get('host', 'localhost'),
            'port': full_config.get('port', 5432),
            'dbname': full_config.get('database', full_config.get('dbname', 'trading_db')),
            'user': full_config.get('user', 'postgres'),
            'password': full_config.get('password', 'postgres')
        }
    
    return db_config

def diagnose():
    """诊断训练问题"""
    print("=" * 80)
    print("训练诊断报告".center(80))
    print("=" * 80)
    print()
    
    issues = []
    warnings = []
    can_train = True
    
    # 连接数据库
    print("[1/7] 数据库连接...")
    try:
        config = load_db_config()
        conn = psycopg2.connect(**config)
        cursor = conn.cursor()
        print(f"      [OK] 已连接到 {config['dbname']} @ {config['host']}:{config['port']}")
    except Exception as e:
        print(f"      [ERROR] 连接失败: {e}")
        print("\n[诊断结论] 数据库连接失败，无法继续")
        return False
    
    try:
        # 检查订阅标的
        print("\n[2/7] 订阅标的...")
        cursor.execute("""
            SELECT COUNT(DISTINCT symbol) 
            FROM subscription_targets 
            WHERE is_active = true
        """)
        active_symbols = cursor.fetchone()[0]
        
        cursor.execute("""
            SELECT symbol, hot_rank 
            FROM subscription_targets 
            WHERE is_active = true 
            ORDER BY hot_rank DESC 
            LIMIT 10
        """)
        top_symbols = cursor.fetchall()
        
        if active_symbols == 0:
            print(f"      [ERROR] 无活跃订阅标的")
            issues.append("没有订阅标的")
            can_train = False
        elif active_symbols < 5:
            print(f"      [WARN] 订阅标的仅 {active_symbols} 个（建议>=5）")
            warnings.append(f"订阅标的较少: {active_symbols}个")
            print(f"      提示: 访问 http://localhost:8001 增加订阅")
        else:
            print(f"      [OK] 订阅标的: {active_symbols} 个")
        
        if top_symbols:
            print(f"      前5个标的: {', '.join([s[0] for s in top_symbols[:5]])}")
        
        # 检查行情数据
        print("\n[3/7] 行情数据 (Module2)...")
        days = 7
        start_time = datetime.now() - timedelta(days=days)
        
        cursor.execute("""
            SELECT 
                COUNT(DISTINCT symbol) as symbols,
                COUNT(*) as records,
                MIN(timestamp) as earliest,
                MAX(timestamp) as latest
            FROM market_data
            WHERE timestamp >= %s
        """, (start_time,))
        
        market_symbols, market_records, earliest, latest = cursor.fetchone()
        
        if market_records == 0:
            print(f"      [ERROR] 无行情数据")
            issues.append("无行情数据")
            can_train = False
        elif market_records < 500:
            print(f"      [WARN] 行情数据较少: {market_records}条")
            warnings.append(f"行情数据少于500条: {market_records}条")
            print(f"      提示: 启动Module2采集更多数据")
        else:
            print(f"      [OK] 行情数据: {market_records:,}条, 标的数: {market_symbols}")
            if earliest and latest:
                time_span = (latest - earliest).days
                print(f"      时间跨度: {time_span}天 ({earliest.date()} ~ {latest.date()})")
        
        # 检查因子数据
        print("\n[4/7] 因子数据 (Module3)...")
        
        cursor.execute("""
            SELECT 
                COUNT(DISTINCT symbol) as symbols,
                COUNT(*) as records,
                COUNT(DISTINCT factor_name) as factors
            FROM factor_values
            WHERE timestamp >= %s
        """, (start_time,))
        
        factor_symbols, factor_records, factor_count = cursor.fetchone()
        
        if factor_records == 0:
            print(f"      [ERROR] 无因子数据")
            issues.append("无因子数据")
            can_train = False
            print(f"      解决: 访问 http://localhost:8003 计算因子")
        elif factor_records < 500:
            print(f"      [WARN] 因子数据较少: {factor_records}条")
            warnings.append(f"因子数据少于500条: {factor_records}条")
        else:
            print(f"      [OK] 因子数据: {factor_records:,}条, 标的数: {factor_symbols}")
            print(f"      因子种类数: {factor_count}")
        
        # 检查18个核心因子
        print("\n[5/7] 核心因子完整性...")
        required_factors = [
            'InstantReturn', 'Acceleration', 'PriceBreakout',
            'BigOrderInflow', 'VolumeConcentration', 'VPDivergence',
            'OrderEatingSpeed', 'OrderWallStability', 'BigOrderWithdraw',
            'FollowStrength', 'ChaseRisk', 'PulseIntensity',
            'ExhaustionCounter', 'VWAP', 'BigOrderRatio',
            'VolumeImpulse', 'RSI14', 'Momentum'
        ]
        
        cursor.execute("""
            SELECT DISTINCT factor_name 
            FROM factor_values
            WHERE timestamp >= %s
        """, (start_time,))
        
        available_factors = [row[0] for row in cursor.fetchall()]
        missing_factors = [f for f in required_factors if f not in available_factors]
        
        if len(missing_factors) == 0:
            print(f"      [OK] 18个核心因子完整")
        elif len(missing_factors) <= 3:
            print(f"      [WARN] 缺少 {len(missing_factors)} 个因子:")
            print(f"      {', '.join(missing_factors)}")
            warnings.append(f"缺少因子: {', '.join(missing_factors)}")
        else:
            print(f"      [ERROR] 缺少 {len(missing_factors)} 个因子")
            print(f"      {', '.join(missing_factors)}")
            issues.append(f"缺少{len(missing_factors)}个核心因子")
            can_train = False
        
        # 检查数据量分布
        print("\n[6/7] 数据量分布...")
        if top_symbols:
            print(f"      前5个标的的数据详情:")
            for symbol, _ in top_symbols[:5]:
                cursor.execute("""
                    SELECT 
                        COUNT(*) as factor_records,
                        COUNT(DISTINCT DATE(timestamp)) as days,
                        MIN(timestamp) as first_time,
                        MAX(timestamp) as last_time
                    FROM factor_values
                    WHERE symbol = %s
                      AND timestamp >= %s
                """, (symbol, start_time))
                
                factor_records, days, first_time, last_time = cursor.fetchone()
                
                if factor_records == 0:
                    print(f"      - {symbol}: [ERROR] 无因子数据")
                elif factor_records < 100:
                    print(f"      - {symbol}: [WARN] {factor_records}条, {days}天")
                else:
                    print(f"      - {symbol}: [OK] {factor_records}条, {days}天")
        
        # 检查模型文件
        print("\n[7/7] 检查现有模型...")
        model_path = Path('src/module8_surge_predictor/models/surge_predictor_best.pth')
        scaler_path = Path('src/module8_surge_predictor/models/scaler.pkl')
        
        if model_path.exists():
            print(f"      [OK] 模型文件存在")
            print(f"      位置: {model_path}")
        else:
            print(f"      [INFO] 模型文件不存在（需要训练）")
        
        if scaler_path.exists():
            print(f"      [OK] 归一化器存在")
        else:
            print(f"      [INFO] 归一化器不存在（需要训练）")
        
        # 打印诊断结论
        print("\n" + "=" * 80)
        print("诊断结论".center(80))
        print("=" * 80)
        print()
        
        if can_train:
            print("[OK] 数据充足，可以开始训练！\n")
            print("推荐训练命令:")
            print("  cd src/module8_surge_predictor")
            
            if top_symbols and len(top_symbols) >= 3:
                symbols_str = ','.join([s[0] for s in top_symbols[:10]])
                print(f"  python train.py --symbols \"{symbols_str}\" --days 7 --epochs 50")
            else:
                print(f"  python train.py --days 7 --max-symbols 10 --epochs 50")
            
            print("\n或使用快速训练:")
            print("  python train_model_quick.py")
            
        else:
            print("[ERROR] 数据不足，无法训练！\n")
            print("发现的问题:")
            for i, issue in enumerate(issues, 1):
                print(f"  {i}. {issue}")
            
            print("\n解决方案:")
            print("  1. 启动Module1订阅标的: cd src/module1_subscription && python app.py")
            print("     访问 http://localhost:8001 添加订阅")
            print()
            print("  2. 启动Module2采集数据: cd src/module2_jvquant && python run.py")
            print("     访问 http://localhost:8002 开始采集")
            print()
            print("  3. 启动Module3计算因子: cd src/module3_factor && python app.py")
            print("     访问 http://localhost:8003 计算因子")
            print()
            print("  4. 等待数据积累（建议至少3天）")
            print()
            print("  5. 重新运行诊断: python diagnose_training.py")
        
        if warnings:
            print("\n注意事项:")
            for w in warnings:
                print(f"  - {w}")
        
        print("\n" + "=" * 80)
        
        return can_train
        
    except Exception as e:
        print(f"\n[ERROR] 诊断失败: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        cursor.close()
        conn.close()

if __name__ == '__main__':
    try:
        can_train = diagnose()
        sys.exit(0 if can_train else 1)
    except KeyboardInterrupt:
        print("\n\n诊断被用户中断")
        sys.exit(1)

