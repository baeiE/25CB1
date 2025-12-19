#!/usr/bin/env python
# coding: utf-8
"""
模块6和模块8系统诊断脚本
检查系统状态、数据库连接、模块间数据流等
"""
import sys
import os
import psycopg2
import requests
import yaml
from pathlib import Path
from datetime import datetime, timedelta
import pandas as pd

# 设置Windows控制台编码
if sys.platform == 'win32':
    try:
        import codecs
        sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'strict')
        sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer, 'strict')
    except:
        pass

class SystemDiagnostic:
    """系统诊断工具"""
    
    def __init__(self):
        self.results = {
            'database': {},
            'module6': {},
            'module8': {},
            'data_flow': {},
            'issues': [],
            'recommendations': []
        }
        
    def check_database(self):
        """检查数据库连接和表结构"""
        print("\n" + "="*60)
        print("1. 数据库连接检查")
        print("="*60)
        
        try:
            conn = psycopg2.connect(
                host='localhost',
                port=5432,
                dbname='trading_db',
                user='postgres',
                password='postgres'
            )
            print("[OK] 数据库连接成功")
            self.results['database']['connected'] = True
            
            # 检查关键表
            cursor = conn.cursor()
            tables_to_check = [
                'market_data',
                'factor_values',
                'surge_predictions',
                'trading_orders',
                'positions',
                'trading_sessions'
            ]
            
            print("\n检查关键表:")
            for table in tables_to_check:
                cursor.execute("""
                    SELECT EXISTS (
                        SELECT FROM information_schema.tables 
                        WHERE table_schema = 'public' 
                        AND table_name = %s
                    )
                """, (table,))
                exists = cursor.fetchone()[0]
                status = "[OK]" if exists else "[X]"
                print(f"  {status} {table}: {'存在' if exists else '不存在'}")
                
                if not exists:
                    self.results['issues'].append(f"表 {table} 不存在")
            
            # 检查数据量
            print("\n检查数据量:")
            try:
                cursor.execute("""
                    WITH latest AS (
                        SELECT MAX(level1_date) AS trade_date
                        FROM market_data
                        WHERE level3_type = 'INFO'
                    )
                    SELECT COUNT(DISTINCT md.level2_symbol)
                    FROM market_data md
                    JOIN latest lt ON md.level1_date = lt.trade_date
                    WHERE md.level3_type = 'INFO'
                """)
                sub_count = cursor.fetchone()[0]
                print(f"  最近订阅标的数: {sub_count}")
                
                cursor.execute("""
                    SELECT COUNT(DISTINCT level2_symbol) 
                    FROM market_data 
                    WHERE push_time >= NOW() - INTERVAL '1 day'
                """)
                market_count = cursor.fetchone()[0]
                print(f"  今日行情数据标的数: {market_count}")
                
                cursor.execute("""
                    SELECT COUNT(DISTINCT symbol) 
                    FROM factor_values 
                    WHERE timestamp >= NOW() - INTERVAL '1 day'
                """)
                factor_count = cursor.fetchone()[0]
                print(f"  今日因子数据标的数: {factor_count}")
                
                cursor.execute("""
                    SELECT COUNT(*) 
                    FROM surge_predictions 
                    WHERE timestamp >= NOW() - INTERVAL '1 day'
                """)
                signal_count = cursor.fetchone()[0]
                print(f"  今日信号数: {signal_count}")
                
            except Exception as e:
                print(f"  ⚠ 数据量检查失败: {e}")
            
            cursor.close()
            conn.close()
            
        except Exception as e:
            print(f"[X] 数据库连接失败: {e}")
            self.results['database']['connected'] = False
            self.results['issues'].append(f"数据库连接失败: {e}")
    
    def check_module6(self):
        """检查Module6状态"""
        print("\n" + "="*60)
        print("2. Module6 交易系统检查")
        print("="*60)
        
        try:
            response = requests.get('http://localhost:8006/api/status', timeout=3)
            if response.status_code == 200:
                data = response.json()
                print("[OK] Module6服务运行中")
                print(f"  监控状态: {'运行中' if data.get('data', {}).get('monitoring') else '已停止'}")
                print(f"  交易模式: {data.get('data', {}).get('mode')}")
                print(f"  当前资金: {data.get('data', {}).get('capital', 0):,.2f}")
                print(f"  持仓数量: {data.get('data', {}).get('positions_count', 0)}")
                print(f"  今日交易: {data.get('data', {}).get('today_trades', 0)}")
                self.results['module6']['running'] = True
                self.results['module6']['status'] = data.get('data', {})
            else:
                print(f"[X] Module6服务异常: HTTP {response.status_code}")
                self.results['module6']['running'] = False
                self.results['issues'].append(f"Module6服务异常: HTTP {response.status_code}")
        except requests.exceptions.ConnectionError:
            print("[X] Module6服务未运行（无法连接）")
            self.results['module6']['running'] = False
            self.results['issues'].append("Module6服务未运行")
        except Exception as e:
            print(f"[X] Module6检查失败: {e}")
            self.results['module6']['running'] = False
            self.results['issues'].append(f"Module6检查失败: {e}")
        
        # 检查Module8连接状态
        try:
            response = requests.get('http://localhost:8006/api/module8/scoring_status', timeout=3)
            if response.status_code == 200:
                data = response.json()
                print("\nModule8集成状态:")
                print(f"  Module8连接: {'[OK] 已连接' if data.get('module8_connected') else '[X] 未连接'}")
                print(f"  打分系统: {'[OK] 运行中' if data.get('scoring_active') else '[X] 未运行'}")
                self.results['module6']['module8_integration'] = data
        except Exception as e:
            print(f"  [WARN] Module8集成状态检查失败: {e}")
    
    def check_module8(self):
        """检查Module8状态"""
        print("\n" + "="*60)
        print("3. Module8 预测引擎检查")
        print("="*60)
        
        try:
            response = requests.get('http://localhost:8008/api/realtime/status', timeout=3)
            if response.status_code == 200:
                data = response.json()
                print("[OK] Module8服务运行中")
                realtime = data.get('realtime', {})
                print(f"  实时预测: {'运行中' if realtime.get('is_running') else '已停止'}")
                self.results['module8']['running'] = True
                self.results['module8']['realtime'] = realtime
            else:
                print(f"[X] Module8服务异常: HTTP {response.status_code}")
                self.results['module8']['running'] = False
        except requests.exceptions.ConnectionError:
            print("[X] Module8服务未运行（无法连接）")
            self.results['module8']['running'] = False
            self.results['issues'].append("Module8服务未运行")
        except Exception as e:
            print(f"[X] Module8检查失败: {e}")
            self.results['module8']['running'] = False
        
        # 检查模型状态
        try:
            response = requests.get('http://localhost:8008/api/model/info', timeout=3)
            if response.status_code == 200:
                data = response.json()
                if data.get('status') == 'success':
                    model_info = data.get('model', {})
                    print("\n模型状态:")
                    print(f"  模型名称: {model_info.get('name')}")
                    print(f"  输入维度: {model_info.get('input_dim')}")
                    print(f"  隐藏层维度: {model_info.get('hidden_dim')}")
                    print(f"  设备: {model_info.get('device')}")
                    self.results['module8']['model'] = model_info
                else:
                    print("  [WARN] 模型未加载")
                    self.results['issues'].append("Module8模型未加载")
        except Exception as e:
            print(f"  [WARN] 模型状态检查失败: {e}")
        
        # 检查得分引擎状态
        try:
            response = requests.get('http://localhost:8008/api/signals/scoring-status', timeout=3)
            if response.status_code == 200:
                data = response.json()
                scoring = data.get('scoring', {})
                print("\n得分引擎状态:")
                print(f"  运行状态: {'[OK] 运行中' if scoring.get('is_running') else '[X] 未运行'}")
                if scoring.get('is_running'):
                    print(f"  处理标的数: {scoring.get('symbols_processed', 0)}")
                    print(f"  上次更新时间: {scoring.get('last_update_time', 'N/A')}")
                self.results['module8']['scoring'] = scoring
        except Exception as e:
            print(f"  [WARN] 得分引擎状态检查失败: {e}")
    
    def check_data_flow(self):
        """检查模块间数据流"""
        print("\n" + "="*60)
        print("4. 模块间数据流检查")
        print("="*60)
        
        try:
            conn = psycopg2.connect(
                host='localhost',
                port=5432,
                dbname='trading_db',
                user='postgres',
                password='postgres'
            )
            
            # 检查数据时间范围
            print("\n数据时间范围:")
            
            # Module2数据
            cursor = conn.cursor()
            cursor.execute("""
                SELECT MIN(push_time), MAX(push_time), COUNT(*)
                FROM market_data
                WHERE push_time >= NOW() - INTERVAL '7 days'
            """)
            row = cursor.fetchone()
            if row[0]:
                print(f"  Module2行情数据: {row[0]} ~ {row[1]} ({row[2]}条)")
            else:
                print("  Module2行情数据: 无数据")
                self.results['issues'].append("Module2最近7天无数据")
            
            # Module3数据
            cursor.execute("""
                SELECT MIN(timestamp), MAX(timestamp), COUNT(*)
                FROM factor_values
                WHERE timestamp >= NOW() - INTERVAL '7 days'
            """)
            row = cursor.fetchone()
            if row[0]:
                print(f"  Module3因子数据: {row[0]} ~ {row[1]} ({row[2]}条)")
            else:
                print("  Module3因子数据: 无数据")
                self.results['issues'].append("Module3最近7天无数据")
            
            # Module8数据
            cursor.execute("""
                SELECT MIN(timestamp), MAX(timestamp), COUNT(*)
                FROM surge_predictions
                WHERE timestamp >= NOW() - INTERVAL '7 days'
            """)
            row = cursor.fetchone()
            if row[0]:
                print(f"  Module8信号数据: {row[0]} ~ {row[1]} ({row[2]}条)")
            else:
                print("  Module8信号数据: 无数据")
                self.results['issues'].append("Module8最近7天无信号")
            
            # 检查数据一致性
            print("\n数据一致性检查:")
            
            # 检查是否有因子数据但无信号
            cursor.execute("""
                SELECT COUNT(DISTINCT fv.symbol)
                FROM factor_values fv
                WHERE fv.timestamp >= NOW() - INTERVAL '1 day'
                AND NOT EXISTS (
                    SELECT 1 FROM surge_predictions sp
                    WHERE sp.symbol = fv.symbol
                    AND sp.timestamp >= NOW() - INTERVAL '1 day'
                )
            """)
            missing_signals = cursor.fetchone()[0]
            if missing_signals > 0:
                print(f"  [WARN] 有因子数据但无信号的标的数: {missing_signals}")
                self.results['issues'].append(f"{missing_signals}个标的有因子数据但无信号")
            else:
                print("  [OK] 因子数据和信号数据一致")
            
            cursor.close()
            conn.close()
            
        except Exception as e:
            print(f"[X] 数据流检查失败: {e}")
            self.results['issues'].append(f"数据流检查失败: {e}")
    
    def check_config_files(self):
        """检查配置文件"""
        print("\n" + "="*60)
        print("5. 配置文件检查")
        print("="*60)
        
        configs = [
            ('Module6', 'src/module6_trading/configs/module6_config.yaml'),
            ('Module8', 'src/module8_surge_predictor/configs/module8_config.yaml')
        ]
        
        for name, path in configs:
            config_path = Path(path)
            if config_path.exists():
                try:
                    with open(config_path, 'r', encoding='utf-8') as f:
                        config = yaml.safe_load(f)
                    print(f"[OK] {name}配置文件存在且有效")
                except Exception as e:
                    print(f"[X] {name}配置文件解析失败: {e}")
                    self.results['issues'].append(f"{name}配置文件解析失败: {e}")
            else:
                print(f"[X] {name}配置文件不存在: {path}")
                self.results['issues'].append(f"{name}配置文件不存在")
    
    def generate_recommendations(self):
        """生成建议"""
        print("\n" + "="*60)
        print("6. 诊断建议")
        print("="*60)
        
        if not self.results['database'].get('connected'):
            self.results['recommendations'].append("检查PostgreSQL服务是否运行")
        
        if not self.results['module6'].get('running'):
            self.results['recommendations'].append("启动Module6服务: python src/module6_trading/app.py")
        
        if not self.results['module8'].get('running'):
            self.results['recommendations'].append("启动Module8服务: python src/module8_surge_predictor/app.py")
        
        if not self.results['module8'].get('scoring', {}).get('is_running'):
            self.results['recommendations'].append("启动Module8得分引擎: POST http://localhost:8008/api/signals/start-scoring")
        
        if len(self.results['issues']) == 0:
            print("[OK] 未发现明显问题，系统运行正常")
        else:
            print(f"发现 {len(self.results['issues'])} 个问题:")
            for i, issue in enumerate(self.results['issues'], 1):
                print(f"  {i}. {issue}")
        
        if self.results['recommendations']:
            print(f"\n建议 ({len(self.results['recommendations'])}条):")
            for i, rec in enumerate(self.results['recommendations'], 1):
                print(f"  {i}. {rec}")
    
    def run_all_checks(self):
        """执行所有检查"""
        print("="*60)
        print("模块6和模块8系统诊断")
        print(f"诊断时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*60)
        
        self.check_database()
        self.check_module6()
        self.check_module8()
        self.check_data_flow()
        self.check_config_files()
        self.generate_recommendations()
        
        print("\n" + "="*60)
        print("诊断完成")
        print("="*60)
        
        return self.results


if __name__ == '__main__':
    diagnostic = SystemDiagnostic()
    results = diagnostic.run_all_checks()
    
    # 保存结果到文件
    import json
    output_file = Path('diagnostic_results.json')
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2, default=str)
    print(f"\n诊断结果已保存到: {output_file}")

