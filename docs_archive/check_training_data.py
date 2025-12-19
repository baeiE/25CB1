#!/usr/bin/env python
# coding: utf-8
"""
训练数据完整性检查脚本
检查是否有足够的数据进行模型训练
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

def check_training_data():
    """检查训练数据完整性"""
    print("=" * 70)
    print("训练数据完整性检查".center(70))
    print("=" * 70)
    print()
    
    # 连接数据库
    print("1. 连接数据库...")
    try:
        config = load_db_config()
        conn = psycopg2.connect(**config)
        cursor = conn.cursor()
        print(f"   [OK] 已连接到 {config['dbname']}")
        print()
    except Exception as e:
        print(f"   [X] 连接失败: {e}")
        return False
    
    try:
        # 检查订阅标的
        print("2. 检查订阅标的...")
        cursor.execute("""
            SELECT COUNT(DISTINCT symbol) 
            FROM subscription_targets 
            WHERE is_active = true
        """)
        active_symbols = cursor.fetchone()[0]
        
        cursor.execute("""
            SELECT symbol 
            FROM subscription_targets 
            WHERE is_active = true 
            ORDER BY hot_rank 
            LIMIT 10
        """)
        top_symbols = [row[0] for row in cursor.fetchall()]
        
        print(f"   活跃订阅标的数: {active_symbols}")
        if active_symbols >= 5:
            print(f"   [OK] 标的数量充足 (>= 5)")
        else:
            print(f"   [WARN] 标的数量不足，建议至少5个")
        
        if top_symbols:
            print(f"   前5个标的: {', '.join(top_symbols[:5])}")
        print()
        
        # 检查行情数据
        print("3. 检查行情数据 (Module2)...")
        days_to_check = 7
        start_time = datetime.now() - timedelta(days=days_to_check)
        
        cursor.execute("""
            SELECT 
                COUNT(DISTINCT symbol) as symbol_count,
                COUNT(*) as total_records,
                MIN(timestamp) as earliest,
                MAX(timestamp) as latest
            FROM market_data
            WHERE timestamp >= %s
        """, (start_time,))
        
        result = cursor.fetchone()
        symbol_count, total_records, earliest, latest = result
        
        print(f"   最近{days_to_check}天数据:")
        print(f"   - 标的数量: {symbol_count}")
        print(f"   - 总记录数: {total_records:,}")
        if earliest and latest:
            print(f"   - 时间范围: {earliest} 到 {latest}")
            time_span = (latest - earliest).days
            print(f"   - 时间跨度: {time_span} 天")
        
        if total_records >= 1000:
            print(f"   [OK] 行情数据充足")
        else:
            print(f"   [WARN] 行情数据较少，可能影响训练效果")
        print()
        
        # 检查因子数据
        print("4. 检查因子数据 (Module3)...")
        
        # 获取18个核心因子列表
        required_factors = [
            'InstantReturn', 'Acceleration', 'PriceBreakout',
            'BigOrderInflow', 'VolumeConcentration', 'VPDivergence',
            'OrderEatingSpeed', 'OrderWallStability', 'BigOrderWithdraw',
            'FollowStrength', 'ChaseRisk', 'PulseIntensity',
            'ExhaustionCounter', 'VWAP', 'BigOrderRatio',
            'VolumeImpulse', 'RSI14', 'Momentum'
        ]
        
        cursor.execute("""
            SELECT 
                COUNT(DISTINCT symbol) as symbol_count,
                COUNT(*) as total_records,
                MIN(timestamp) as earliest,
                MAX(timestamp) as latest
            FROM factor_values
            WHERE timestamp >= %s
        """, (start_time,))
        
        result = cursor.fetchone()
        factor_symbol_count, factor_records, factor_earliest, factor_latest = result
        
        print(f"   最近{days_to_check}天因子数据:")
        print(f"   - 标的数量: {factor_symbol_count}")
        print(f"   - 总记录数: {factor_records:,}")
        
        if factor_records >= 1000:
            print(f"   [OK] 因子数据充足")
        else:
            print(f"   [WARN] 因子数据较少")
            print(f"   [提示] 请访问 http://localhost:8003 计算因子")
        
        # 检查因子完整性
        if factor_symbol_count > 0 and top_symbols:
            print(f"\n   检查因子完整性（前3个标的）...")
            for symbol in top_symbols[:3]:
                cursor.execute("""
                    SELECT factor_name, COUNT(*) as cnt
                    FROM factor_values
                    WHERE symbol = %s
                      AND timestamp >= %s
                    GROUP BY factor_name
                    ORDER BY factor_name
                """, (symbol, start_time))
                
                available_factors = {row[0]: row[1] for row in cursor.fetchall()}
                missing = [f for f in required_factors if f not in available_factors]
                
                if not missing:
                    print(f"   - {symbol}: [OK] 18个因子完整")
                else:
                    print(f"   - {symbol}: [WARN] 缺少 {len(missing)} 个因子")
                    if len(missing) <= 5:
                        print(f"     缺失: {', '.join(missing)}")
        print()
        
        # 检查数据量（每个标的）
        print("5. 检查数据量分布...")
        if top_symbols:
            print(f"   前5个标的的数据量:")
            for symbol in top_symbols[:5]:
                cursor.execute("""
                    SELECT 
                        COUNT(DISTINCT DATE(timestamp)) as days,
                        COUNT(*) as records
                    FROM factor_values
                    WHERE symbol = %s
                      AND timestamp >= %s
                """, (symbol, start_time))
                
                days, records = cursor.fetchone()
                status = "[OK]" if days >= 3 and records >= 100 else "[WARN]"
                print(f"   - {symbol}: {days}天, {records}条记录 {status}")
        print()
        
        # 总结和建议
        print("6. 训练建议...")
        print("=" * 70)
        
        can_train = True
        warnings = []
        
        if active_symbols < 5:
            warnings.append("订阅标的少于5个")
            can_train = False
        
        if total_records < 1000:
            warnings.append("行情数据不足1000条")
            can_train = False
        
        if factor_records < 1000:
            warnings.append("因子数据不足1000条")
            can_train = False
        
        if can_train:
            print("[OK] 数据充足，可以开始训练！")
            print()
            print("推荐训练命令:")
            print(f"  cd src/module8_surge_predictor")
            if len(top_symbols) >= 3:
                symbols_str = ','.join(top_symbols[:10])
                print(f"  python train.py --symbols \"{symbols_str}\" --days 7 --epochs 50")
            else:
                print(f"  python train.py --days 7 --max-symbols 10 --epochs 50")
        else:
            print("[WARN] 数据不足，建议先准备数据")
            print()
            print("问题清单:")
            for i, w in enumerate(warnings, 1):
                print(f"  {i}. {w}")
            print()
            print("解决方案:")
            print("  1. 启动Module1更新订阅: http://localhost:8001")
            print("  2. 启动Module2采集数据: http://localhost:8002")
            print("  3. 启动Module3计算因子: http://localhost:8003")
            print("  4. 等待数据积累（建议至少3天）")
        
        print("=" * 70)
        
        return can_train
        
    except Exception as e:
        print(f"[X] 检查失败: {e}")
        import traceback
        traceback.print_exc()
        return False
    finally:
        cursor.close()
        conn.close()

if __name__ == '__main__':
    try:
        success = check_training_data()
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n\n检查被用户中断")
        sys.exit(1)

