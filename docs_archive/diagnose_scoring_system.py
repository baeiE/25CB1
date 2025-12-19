#!/usr/bin/env python
# coding: utf-8
"""
诊断得分系统状态
检查 Module8、Module6、得分引擎、数据采集等各模块状态
"""
import requests
import psycopg2
from datetime import datetime, timedelta
import sys
import io

# 设置 Windows 控制台编码
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

# 配置
MODULE8_URL = "http://localhost:8008"
MODULE6_URL = "http://localhost:8006"
DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'trading_db',  # 修正: 使用 trading_db
    'user': 'postgres',
    'password': 'postgres'
}

def print_section(title):
    """打印分节标题"""
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}\n")

def check_module8():
    """检查 Module8 服务状态"""
    print_section("检查 Module8 服务")
    
    try:
        response = requests.get(f"{MODULE8_URL}/health", timeout=3)
        if response.status_code == 200:
            data = response.json()
            print("✓ Module8 服务运行正常")
            print(f"  - 数据库连接: {'✓' if data.get('components', {}).get('database') else '✗'}")
            print(f"  - 模型加载: {'✓' if data.get('components', {}).get('model') else '✗'}")
            print(f"  - 信号推送器: {'✓' if data.get('components', {}).get('signal_emitter') else '✗'}")
            print(f"  - 实时预测: {'运行中' if data.get('components', {}).get('realtime') else '未运行'}")
            print(f"  - 得分引擎: {'运行中' if data.get('components', {}).get('scoring') else '未运行'}")
            return data
        else:
            print(f"✗ Module8 响应异常: {response.status_code}")
            return None
    except requests.exceptions.ConnectionError:
        print("✗ Module8 服务未运行 (无法连接)")
        print("  请先启动: cd src/module8_surge_predictor && python app.py")
        return None
    except Exception as e:
        print(f"✗ Module8 检查失败: {e}")
        return None

def check_scoring_engine():
    """检查得分引擎状态"""
    print_section("检查得分引擎")
    
    try:
        response = requests.get(f"{MODULE8_URL}/api/signals/scoring-status", timeout=3)
        if response.status_code == 200:
            data = response.json()
            scoring = data.get('scoring', {})
            is_running = scoring.get('is_running', False)
            
            if is_running:
                print("✓ 得分引擎运行中")
                print(f"  - 最后计算时间: {scoring.get('last_calculation_time', '未知')}")
                print(f"  - 总计算次数: {scoring.get('stats', {}).get('total_calculations', 0)}")
                print(f"  - 成功计算: {scoring.get('stats', {}).get('successful_calculations', 0)}")
                print(f"  - 失败计算: {scoring.get('stats', {}).get('failed_calculations', 0)}")
                print(f"  - 高分信号: {scoring.get('stats', {}).get('high_score_signals', 0)}")
            else:
                print("✗ 得分引擎未运行")
                print("  需要手动启动得分引擎")
                print(f"  启动命令: curl -X POST {MODULE8_URL}/api/signals/start-scoring")
            
            return is_running
        else:
            print(f"✗ 无法获取得分引擎状态: {response.status_code}")
            return False
    except Exception as e:
        print(f"✗ 检查得分引擎失败: {e}")
        return False

def check_database_signals():
    """检查数据库中的信号数据"""
    print_section("检查数据库信号数据")
    
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        cursor = conn.cursor()
        
        # 检查信号总数
        cursor.execute("SELECT COUNT(*) FROM surge_predictions")
        total_signals = cursor.fetchone()[0]
        print(f"总信号数: {total_signals}")
        
        # 检查最近的信号
        cursor.execute("""
            SELECT 
                symbol,
                timestamp,
                signal_type,
                composite_score,
                current_price
            FROM surge_predictions
            ORDER BY timestamp DESC
            LIMIT 5
        """)
        
        recent_signals = cursor.fetchall()
        
        if recent_signals:
            print("\n最近5条信号:")
            for sig in recent_signals:
                symbol, ts, sig_type, score, price = sig
                print(f"  - {symbol}: {sig_type}, 得分={score if score else 'NULL'}, "
                      f"价格={price if price else 'NULL'}, 时间={ts}")
            
            # 检查最新信号时间
            latest_time = recent_signals[0][1]
            time_diff = datetime.now() - latest_time
            
            print(f"\n最新信号时间: {latest_time}")
            print(f"距现在: {time_diff}")
            
            if time_diff > timedelta(minutes=5):
                print("⚠️  警告: 最新信号超过5分钟，可能得分引擎未运行")
        else:
            print("✗ 数据库中没有信号数据")
        
        # 检查今日有得分的信号
        today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        cursor.execute("""
            SELECT COUNT(*) 
            FROM surge_predictions
            WHERE timestamp >= %s 
              AND composite_score IS NOT NULL
              AND composite_score > 0
        """, (today_start,))
        
        today_scored = cursor.fetchone()[0]
        print(f"\n今日有得分的信号数: {today_scored}")
        
        cursor.close()
        conn.close()
        
        return total_signals > 0
        
    except psycopg2.OperationalError as e:
        print(f"✗ 数据库连接失败: {e}")
        return False
    except Exception as e:
        print(f"✗ 检查数据库失败: {e}")
        return False

def check_trading_time():
    """检查当前是否在交易时间"""
    print_section("检查交易时间")
    
    now = datetime.now()
    current_time = now.time()
    weekday = now.weekday()
    
    # 交易时间：周一至周五 09:30-11:30, 13:00-15:00
    is_weekday = weekday < 5
    morning_session = current_time >= datetime.strptime("09:30", "%H:%M").time() and \
                     current_time <= datetime.strptime("11:30", "%H:%M").time()
    afternoon_session = current_time >= datetime.strptime("13:00", "%H:%M").time() and \
                       current_time <= datetime.strptime("15:00", "%H:%M").time()
    
    is_trading = is_weekday and (morning_session or afternoon_session)
    
    print(f"当前时间: {now.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"星期: {'周一至周五' if is_weekday else '周末'}")
    print(f"交易状态: {'✓ 交易时间' if is_trading else '✗ 非交易时间'}")
    
    if not is_trading:
        print("  注意: 得分引擎在非交易时间不会计算得分")
    
    return is_trading

def check_module6():
    """检查 Module6 服务状态"""
    print_section("检查 Module6 服务")
    
    try:
        response = requests.get(f"{MODULE6_URL}/api/status", timeout=3)
        if response.status_code == 200:
            data = response.json()
            print("✓ Module6 服务运行正常")
            if data.get('success'):
                status_data = data.get('data', {})
                print(f"  - 监控状态: {'运行中' if status_data.get('monitoring') else '未启动'}")
                print(f"  - 模式: {status_data.get('mode', '未知')}")
                print(f"  - 持仓数: {status_data.get('positions_count', 0)}")
                print(f"  - 今日交易数: {status_data.get('today_trades', 0)}")
            return True
        else:
            print(f"✗ Module6 响应异常: {response.status_code}")
            return False
    except requests.exceptions.ConnectionError:
        print("✗ Module6 服务未运行 (无法连接)")
        print("  请先启动: cd src/module6_trading && python app.py")
        return False
    except Exception as e:
        print(f"✗ Module6 检查失败: {e}")
        return False

def check_module6_signals():
    """检查 Module6 是否能获取信号"""
    print_section("检查 Module6 信号获取")
    
    try:
        response = requests.get(f"{MODULE6_URL}/api/signals", timeout=5)
        if response.status_code == 200:
            data = response.json()
            if data.get('success'):
                signals = data.get('data', [])
                source = data.get('source', 'unknown')
                
                print(f"信号源: {source}")
                print(f"信号数量: {len(signals)}")
                
                if signals:
                    print("\n前3个信号:")
                    for sig in signals[:3]:
                        print(f"  - {sig.get('symbol')}: {sig.get('signal_type', sig.get('signal'))}, "
                              f"得分={sig.get('composite_score', 'N/A')}, "
                              f"来源={sig.get('source', 'N/A')}")
                    return True
                else:
                    print("✗ 没有信号数据")
                    if source == 'module8':
                        print("  原因可能是: Module8 得分引擎未运行或无符合条件的信号")
                    return False
            else:
                print(f"✗ 获取信号失败: {data.get('message')}")
                return False
        else:
            print(f"✗ 请求失败: {response.status_code}")
            return False
    except Exception as e:
        print(f"✗ 检查 Module6 信号失败: {e}")
        return False

def check_data_collection():
    """检查数据采集状态 (Module2/Module3)"""
    print_section("检查数据采集状态")
    
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        cursor = conn.cursor()
        
        # 检查最近的行情数据
        cursor.execute("""
            SELECT COUNT(DISTINCT symbol)
            FROM market_data
            WHERE timestamp >= NOW() - INTERVAL '5 minutes'
        """)
        recent_market_symbols = cursor.fetchone()[0]
        print(f"最近5分钟有行情数据的标的数: {recent_market_symbols}")
        
        # 检查最近的因子数据
        cursor.execute("""
            SELECT COUNT(DISTINCT symbol)
            FROM factor_values
            WHERE timestamp >= NOW() - INTERVAL '5 minutes'
        """)
        recent_factor_symbols = cursor.fetchone()[0]
        print(f"最近5分钟有因子数据的标的数: {recent_factor_symbols}")
        
        if recent_market_symbols > 0:
            print("✓ Module2 (行情采集) 正常运行")
        else:
            print("✗ Module2 可能未运行或无数据")
        
        if recent_factor_symbols > 0:
            print("✓ Module3 (因子计算) 正常运行")
        else:
            print("✗ Module3 可能未运行或无数据")
        
        cursor.close()
        conn.close()
        
        return recent_market_symbols > 0 and recent_factor_symbols > 0
        
    except Exception as e:
        print(f"✗ 检查数据采集失败: {e}")
        return False

def provide_recommendations():
    """提供修复建议"""
    print_section("修复建议")
    
    print("如果得分引擎未运行，执行以下命令启动:")
    print(f"  curl -X POST {MODULE8_URL}/api/signals/start-scoring")
    print("\n或访问控制台页面:")
    print(f"  {MODULE8_URL}/console")
    print("\n然后等待30-60秒，刷新以下页面查看结果:")
    print(f"  - Module8 排名: {MODULE8_URL}/signal-ranking")
    print(f"  - Module6 信号: {MODULE6_URL}")

def main():
    """主函数"""
    print("\n" + "="*60)
    print("  得分系统诊断工具")
    print("="*60)
    
    # 执行各项检查
    m8_status = check_module8()
    if not m8_status:
        print("\n[致命错误] Module8 未运行，无法继续诊断")
        sys.exit(1)
    
    scoring_running = check_scoring_engine()
    db_signals = check_database_signals()
    is_trading = check_trading_time()
    m6_status = check_module6()
    
    if m6_status:
        check_module6_signals()
    
    check_data_collection()
    
    # 总结
    print_section("诊断总结")
    
    issues = []
    if not scoring_running:
        issues.append("得分引擎未运行")
    if not db_signals:
        issues.append("数据库无信号数据")
    if not m6_status:
        issues.append("Module6 未运行")
    
    if issues:
        print("发现以下问题:")
        for i, issue in enumerate(issues, 1):
            print(f"  {i}. {issue}")
        
        provide_recommendations()
    else:
        print("✓ 所有检查通过，系统运行正常")
    
    print("\n" + "="*60)

if __name__ == '__main__':
    main()

