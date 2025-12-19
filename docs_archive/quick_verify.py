#!/usr/bin/env python
# coding: utf-8
"""
快速验证修复效果
"""
import requests
import sys
import io

# Windows 编码设置
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

MODULE8_URL = "http://localhost:8008"
MODULE6_URL = "http://localhost:8006"

def print_header(title):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}\n")

def check_auto_start():
    """验证自动启动功能"""
    print_header("1. 验证自动启动配置")
    
    try:
        # 检查配置文件
        import yaml
        with open('src/module8_surge_predictor/configs/module8_config.yaml', 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
        
        auto_start = config.get('scoring', {}).get('auto_start', False)
        print(f"配置文件 auto_start: {auto_start}")
        
        if auto_start:
            print("✓ 自动启动配置已启用")
        else:
            print("✗ 自动启动配置未启用")
            print("  请检查 module8_config.yaml")
        
        return auto_start
    except Exception as e:
        print(f"✗ 检查配置失败: {e}")
        return False

def check_scoring_engine():
    """验证得分引擎状态"""
    print_header("2. 验证得分引擎状态")
    
    try:
        response = requests.get(f"{MODULE8_URL}/api/signals/scoring-status", timeout=3)
        data = response.json()
        
        if data.get('status') == 'success':
            scoring = data.get('scoring', {})
            is_running = scoring.get('is_running', False)
            
            print(f"得分引擎运行状态: {'✓ 运行中' if is_running else '✗ 未运行'}")
            
            if is_running:
                stats = scoring.get('stats', {})
                print(f"  总计算次数: {stats.get('total_calculations', 0)}")
                print(f"  成功计算: {stats.get('successful_calculations', 0)}")
                print(f"  失败计算: {stats.get('failed_calculations', 0)}")
                print(f"  高分信号: {stats.get('high_score_signals', 0)}")
            
            return is_running
        else:
            print(f"✗ 获取状态失败: {data.get('message')}")
            return False
    except Exception as e:
        print(f"✗ 检查失败: {e}")
        return False

def check_frontend_features():
    """验证前端功能"""
    print_header("3. 验证前端优化")
    
    # 检查 signal_ranking.js 是否包含新功能
    try:
        with open('src/module8_surge_predictor/web/static/js/signal_ranking.js', 'r', encoding='utf-8') as f:
            content = f.read()
        
        features = {
            'checkScoringEngineStatus': 'checkScoringEngineStatus' in content,
            'startScoringEngine': 'startScoringEngine' in content,
            '智能提示': '得分引擎未运行' in content or '当前非交易时间' in content,
        }
        
        all_ok = all(features.values())
        
        for feature, exists in features.items():
            status = '✓' if exists else '✗'
            print(f"{status} {feature}: {'已添加' if exists else '缺失'}")
        
        return all_ok
    except Exception as e:
        print(f"✗ 检查失败: {e}")
        return False

def check_module6_enhancements():
    """验证 Module6 优化"""
    print_header("4. 验证 Module6 优化")
    
    try:
        with open('src/module6_trading/web/static/js/main.js', 'r', encoding='utf-8') as f:
            content = f.read()
        
        features = {
            'Module8 等待提示': '等待 Module8 信号' in content,
            '详细原因说明': '得分引擎刚启动' in content or '正在计算得分' in content,
            '刷新按钮': 'loadSignals()' in content,
        }
        
        all_ok = all(features.values())
        
        for feature, exists in features.items():
            status = '✓' if exists else '✗'
            print(f"{status} {feature}: {'已添加' if exists else '缺失'}")
        
        return all_ok
    except Exception as e:
        print(f"✗ 检查失败: {e}")
        return False

def check_api_endpoints():
    """验证 API 端点"""
    print_header("5. 验证 API 端点")
    
    endpoints = [
        (f"{MODULE8_URL}/health", "Module8 健康检查"),
        (f"{MODULE8_URL}/api/signals/scoring-status", "得分引擎状态"),
        (f"{MODULE8_URL}/api/signals/today-ranking?min_score=0", "今日排名"),
        (f"{MODULE6_URL}/api/status", "Module6 状态"),
    ]
    
    all_ok = True
    for url, name in endpoints:
        try:
            response = requests.get(url, timeout=3)
            if response.status_code == 200:
                print(f"✓ {name}: 正常")
            else:
                print(f"✗ {name}: HTTP {response.status_code}")
                all_ok = False
        except requests.exceptions.ConnectionError:
            print(f"✗ {name}: 服务未运行")
            all_ok = False
        except Exception as e:
            print(f"✗ {name}: {e}")
            all_ok = False
    
    return all_ok

def test_data_availability():
    """测试数据可用性"""
    print_header("6. 检查数据可用性")
    
    try:
        # 检查排名数据
        response = requests.get(f"{MODULE8_URL}/api/signals/today-ranking?min_score=0", timeout=3)
        data = response.json()
        
        if data.get('status') == 'success':
            count = data.get('count', 0)
            print(f"今日信号数量: {count}")
            
            if count > 0:
                print("✓ 有信号数据")
                # 显示前3个
                for i, item in enumerate(data.get('data', [])[:3], 1):
                    symbol = item.get('symbol')
                    score = item.get('composite_score', 0)
                    price = item.get('current_price')
                    print(f"  {i}. {symbol}: 得分={score:.2f}, 价格={price if price else 'N/A'}")
                return True
            else:
                print("⚠️  暂无信号数据")
                print("  原因: 可能缺少因子数据或非交易时间")
                return False
        else:
            print(f"✗ 获取数据失败: {data.get('message')}")
            return False
    except Exception as e:
        print(f"✗ 检查失败: {e}")
        return False

def main():
    """主函数"""
    print("\n" + "="*60)
    print("  快速验证修复效果")
    print("="*60)
    
    results = {
        '自动启动配置': check_auto_start(),
        '得分引擎状态': check_scoring_engine(),
        '前端优化': check_frontend_features(),
        'Module6优化': check_module6_enhancements(),
        'API端点': check_api_endpoints(),
        '数据可用性': test_data_availability(),
    }
    
    # 总结
    print_header("验证总结")
    
    passed = sum(1 for v in results.values() if v)
    total = len(results)
    
    for name, result in results.items():
        status = '✓' if result else '✗'
        print(f"{status} {name}")
    
    print(f"\n通过率: {passed}/{total} ({passed/total*100:.0f}%)")
    
    if passed == total:
        print("\n🎉 所有验证通过！系统已完全修复。")
    else:
        print("\n⚠️  部分验证未通过，请查看上述详情。")
        
        if not results['数据可用性']:
            print("\n💡 提示：数据可用性测试未通过通常是因为：")
            print("   1. Module2 (数据采集) 未运行")
            print("   2. Module3 (因子计算) 未运行")
            print("   3. 当前非交易时间")
            print("   这不影响系统功能，启动数据采集后即可正常使用。")
    
    print("\n" + "="*60)

if __name__ == '__main__':
    main()

