#!/usr/bin/env python
# coding: utf-8
"""
全量回测优化器

功能：
1. 从数据库有数据的第一天开始
2. 逐日回测并优化状态机参数
3. 输出详细报告
4. 支持Web端查看

报告输出目录：D:\25CB1\reports\backtest_optimization\
"""

import logging
import json
import csv
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from copy import deepcopy
import numpy as np
import pandas as pd
import psycopg2
import yaml

# 配置
REPORT_DIR = Path('D:/25CB1/reports/backtest_optimization')
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# 每日状态机参数目录
DAILY_PARAMS_DIR = REPORT_DIR / 'daily_params'
DAILY_PARAMS_DIR.mkdir(parents=True, exist_ok=True)

# 日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(REPORT_DIR / 'optimization.log', encoding='utf-8')
    ]
)
logger = logging.getLogger(__name__)


class FullBacktestOptimizer:
    """全量回测优化器"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        
        # 导入状态机相关模块
        sys.path.insert(0, str(Path(__file__).parent))
        from reverse_optimization_pipeline import (
            DEFAULT_THRESHOLDS, INTERVALS, DataScanner, Backtester,
            MultiIntervalEngine, FULL_POSITION_RISK_CONFIG
        )
        
        self.DEFAULT_THRESHOLDS = DEFAULT_THRESHOLDS
        self.INTERVALS = INTERVALS
        self.DataScanner = DataScanner
        self.Backtester = Backtester
        self.MultiIntervalEngine = MultiIntervalEngine
        
        # 当前最优参数（全局）
        self.global_best_thresholds = deepcopy(DEFAULT_THRESHOLDS)
        self.global_best_score = float('-inf')
        
        # 优化记录
        self.optimization_history = []
        
        # 调整幅度（迭代衰减）
        self.adjustment_rate = 0.15
        self.min_adjustment_rate = 0.02
        self.decay_rate = 0.90
    
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def get_available_dates(self) -> List[str]:
        """获取所有有数据的日期"""
        conn = self._get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute('''
                    SELECT DISTINCT level1_date 
                    FROM market_data 
                    WHERE COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                    ORDER BY level1_date ASC
                ''')
                return [str(row[0]) for row in cur.fetchall()]
        finally:
            conn.close()
    
    def backtest_date_with_params(self, date: str, thresholds: Dict) -> Dict:
        """用指定参数回测某一天"""
        backtester = self.Backtester(self.db_config)
        
        # 获取当天的单元
        scanner = self.DataScanner(self.db_config)
        all_units = scanner.scan_available_units()
        
        # 筛选当天的单元
        day_units = [u for u in all_units if str(u.date) == date]
        
        if not day_units:
            return {
                'success': False,
                'date': date,
                'message': '当天无有效数据'
            }
        
        # 回测
        results = backtester.backtest_all_with_state_machine(day_units, thresholds)
        
        # 统计
        successful = [r for r in results if r.get('success') and r.get('total_trades', 0) > 0]
        
        if not successful:
            return {
                'success': False,
                'date': date,
                'message': '无有效交易'
            }
        
        total_return = sum(r.get('return_pct', 0) for r in successful)
        avg_win_rate = np.mean([r.get('win_rate', 0) for r in successful])
        total_trades = sum(r.get('total_trades', 0) for r in successful)
        
        # 综合得分
        score = total_return * (0.5 + avg_win_rate) * np.log1p(total_trades)
        
        return {
            'success': True,
            'date': date,
            'units': len(day_units),
            'successful_units': len(successful),
            'total_trades': total_trades,
            'total_return': total_return,
            'avg_win_rate': avg_win_rate,
            'score': score
        }
    
    def optimize_single_date(self, date: str, base_thresholds: Dict, iterations: int = 10) -> Dict:
        """优化单日参数"""
        logger.info(f"优化日期: {date}")
        
        best_thresholds = deepcopy(base_thresholds)
        best_score = float('-inf')
        best_result = None
        
        # 先用基础参数测试
        base_result = self.backtest_date_with_params(date, base_thresholds)
        if base_result.get('success'):
            best_score = base_result['score']
            best_result = base_result
            best_thresholds = deepcopy(base_thresholds)
        
        # 迭代优化
        current_rate = self.adjustment_rate
        
        for i in range(iterations):
            # 生成候选参数
            candidate = self._mutate_thresholds(best_thresholds, current_rate)
            
            # 评估
            result = self.backtest_date_with_params(date, candidate)
            
            if result.get('success') and result['score'] > best_score:
                best_score = result['score']
                best_result = result
                best_thresholds = deepcopy(candidate)
                logger.info(f"  迭代{i+1}: 找到更优参数, score={best_score:.2f}")
            else:
                # 衰减调整幅度
                current_rate *= self.decay_rate
                current_rate = max(current_rate, self.min_adjustment_rate)
        
        # 保存当天最优参数
        self._save_daily_params(date, best_thresholds, best_result)
        
        return {
            'date': date,
            'base_score': base_result.get('score', 0) if base_result else 0,
            'best_score': best_score,
            'improvement': best_score - (base_result.get('score', 0) if base_result else 0),
            'best_thresholds': best_thresholds,
            'best_result': best_result,
            'iterations': iterations
        }
    
    def _save_daily_params(self, date: str, thresholds: Dict, result: Dict):
        """保存每日最优状态机参数"""
        params_file = DAILY_PARAMS_DIR / f'{date}.json'
        
        data = {
            'date': date,
            'thresholds': thresholds,
            'metrics': {
                'score': result.get('score', 0) if result else 0,
                'total_trades': result.get('total_trades', 0) if result else 0,
                'total_return': result.get('total_return', 0) if result else 0,
                'win_rate': result.get('avg_win_rate', 0) if result else 0,
            },
            'saved_at': datetime.now().isoformat()
        }
        
        with open(params_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False, default=str)
        
        logger.info(f"  已保存 {date} 状态机参数")
    
    def _mutate_thresholds(self, thresholds: Dict, rate: float) -> Dict:
        """微调参数"""
        result = {}
        
        for transition, intervals in thresholds.items():
            result[transition] = {}
            for interval, params in intervals.items():
                result[transition][interval] = {}
                for param, value in params.items():
                    if isinstance(value, (int, float)):
                        direction = np.random.choice([-1, 1])
                        adjustment = direction * rate * abs(value)
                        new_value = value + adjustment
                        
                        # 约束范围
                        if 'pct' in param:
                            new_value = max(0.1, min(10, new_value))
                        elif 'ratio' in param:
                            new_value = max(0.5, min(10, new_value))
                        elif 'acceleration' in param:
                            new_value = max(0.0001, min(0.01, new_value))
                        
                        result[transition][interval][param] = new_value
                    else:
                        result[transition][interval][param] = value
        
        return result
    
    def run_full_optimization(self, max_days: int = None) -> Dict:
        """运行全量优化"""
        logger.info("="*70)
        logger.info("全量回测优化开始")
        logger.info(f"报告输出目录: {REPORT_DIR}")
        logger.info("="*70)
        
        # 获取所有日期
        dates = self.get_available_dates()
        
        if max_days:
            dates = dates[:max_days]
        
        logger.info(f"共 {len(dates)} 个交易日待优化")
        
        if not dates:
            return {'success': False, 'message': '无可用数据'}
        
        # 逐日优化
        daily_results = []
        current_thresholds = deepcopy(self.DEFAULT_THRESHOLDS)
        
        for i, date in enumerate(dates):
            logger.info(f"\n[{i+1}/{len(dates)}] 处理日期: {date}")
            
            try:
                # 优化当天
                opt_result = self.optimize_single_date(date, current_thresholds, iterations=5)
                
                # 记录
                record = {
                    'date': date,
                    'base_score': opt_result['base_score'],
                    'best_score': opt_result['best_score'],
                    'improvement': opt_result['improvement'],
                    'total_trades': opt_result['best_result'].get('total_trades', 0) if opt_result['best_result'] else 0,
                    'total_return': opt_result['best_result'].get('total_return', 0) if opt_result['best_result'] else 0,
                    'win_rate': opt_result['best_result'].get('avg_win_rate', 0) if opt_result['best_result'] else 0,
                }
                
                daily_results.append(record)
                
                # 如果有改进，更新全局参数
                if opt_result['improvement'] > 0:
                    current_thresholds = deepcopy(opt_result['best_thresholds'])
                    logger.info(f"  更新全局参数, 改进: {opt_result['improvement']:.2f}")
                
                # 更新全局最优
                if opt_result['best_score'] > self.global_best_score:
                    self.global_best_score = opt_result['best_score']
                    self.global_best_thresholds = deepcopy(opt_result['best_thresholds'])
                
            except Exception as e:
                logger.error(f"  处理失败: {e}")
                daily_results.append({
                    'date': date,
                    'error': str(e)
                })
        
        # 生成报告
        self._generate_reports(daily_results, current_thresholds)
        
        # 汇总
        successful_days = [r for r in daily_results if 'error' not in r and r.get('best_score', 0) > 0]
        
        summary = {
            'success': True,
            'total_days': len(dates),
            'successful_days': len(successful_days),
            'total_improvement': sum(r.get('improvement', 0) for r in successful_days),
            'avg_return': np.mean([r.get('total_return', 0) for r in successful_days]) if successful_days else 0,
            'avg_win_rate': np.mean([r.get('win_rate', 0) for r in successful_days]) if successful_days else 0,
            'global_best_score': self.global_best_score,
            'report_dir': str(REPORT_DIR)
        }
        
        logger.info("\n" + "="*70)
        logger.info("全量优化完成")
        logger.info(f"处理天数: {summary['total_days']}")
        logger.info(f"成功天数: {summary['successful_days']}")
        logger.info(f"总改进: {summary['total_improvement']:.2f}")
        logger.info(f"平均收益: {summary['avg_return']:.2f}%")
        logger.info(f"平均胜率: {summary['avg_win_rate']*100:.1f}%")
        logger.info(f"报告目录: {REPORT_DIR}")
        logger.info("="*70)
        
        return summary
    
    def _generate_reports(self, daily_results: List[Dict], final_thresholds: Dict):
        """生成报告文件"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        # 1. CSV详细报告
        csv_file = REPORT_DIR / f'daily_optimization_{timestamp}.csv'
        with open(csv_file, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            writer.writerow([
                '日期', '原始得分', '优化后得分', '改进值', '改进率%',
                '交易次数', '收益率%', '胜率%', '状态', '说明'
            ])
            
            for r in daily_results:
                if 'error' in r:
                    writer.writerow([
                        r['date'], '', '', '', '', '', '', '', '失败', r['error']
                    ])
                else:
                    base = r.get('base_score', 0)
                    best = r.get('best_score', 0)
                    improvement = r.get('improvement', 0)
                    improvement_pct = (improvement / abs(base) * 100) if base != 0 else 0
                    
                    status = '改进' if improvement > 0 else ('持平' if improvement == 0 else '无改进')
                    note = f'参数调整有效' if improvement > 0 else '保持原参数'
                    
                    writer.writerow([
                        r['date'],
                        f"{base:.2f}",
                        f"{best:.2f}",
                        f"{improvement:.2f}",
                        f"{improvement_pct:.1f}",
                        r.get('total_trades', 0),
                        f"{r.get('total_return', 0):.2f}",
                        f"{r.get('win_rate', 0)*100:.1f}",
                        status,
                        note
                    ])
        
        logger.info(f"详细报告: {csv_file}")
        
        # 2. JSON汇总报告
        json_file = REPORT_DIR / f'optimization_summary_{timestamp}.json'
        summary = {
            'generated_at': datetime.now().isoformat(),
            'total_days': len(daily_results),
            'successful_days': len([r for r in daily_results if 'error' not in r]),
            'improved_days': len([r for r in daily_results if r.get('improvement', 0) > 0]),
            'daily_results': daily_results,
            'global_best_score': self.global_best_score,
            'final_thresholds': final_thresholds
        }
        
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump(summary, f, indent=2, ensure_ascii=False, default=str)
        
        logger.info(f"汇总报告: {json_file}")
        
        # 3. 保存最优参数
        params_file = REPORT_DIR / 'optimized_thresholds.json'
        with open(params_file, 'w', encoding='utf-8') as f:
            json.dump({
                'thresholds': final_thresholds,
                'score': self.global_best_score,
                'updated_at': datetime.now().isoformat()
            }, f, indent=2, ensure_ascii=False)
        
        logger.info(f"最优参数: {params_file}")
        
        # 4. 生成HTML报告（供Web查看）
        html_file = REPORT_DIR / 'optimization_report.html'
        self._generate_html_report(daily_results, html_file)
        logger.info(f"HTML报告: {html_file}")
    
    def _generate_html_report(self, daily_results: List[Dict], output_file: Path):
        """生成HTML报告"""
        html = '''<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>状态机优化报告</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.1.3/dist/css/bootstrap.min.css" rel="stylesheet">
    <style>
        body { padding: 20px; background: #f8f9fa; }
        .card { margin-bottom: 20px; }
        .improvement-positive { color: #28a745; font-weight: bold; }
        .improvement-negative { color: #dc3545; }
        .table th { position: sticky; top: 0; background: #343a40; color: white; }
        .summary-card { background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; }
    </style>
</head>
<body>
    <div class="container-fluid">
        <h1 class="mb-4">📊 状态机参数优化报告</h1>
        <p class="text-muted">生成时间: ''' + datetime.now().strftime('%Y-%m-%d %H:%M:%S') + '''</p>
        
        <!-- 汇总卡片 -->
        <div class="row mb-4">
            <div class="col-md-3">
                <div class="card summary-card">
                    <div class="card-body text-center">
                        <h5>处理天数</h5>
                        <h2>''' + str(len(daily_results)) + '''</h2>
                    </div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="card summary-card">
                    <div class="card-body text-center">
                        <h5>成功天数</h5>
                        <h2>''' + str(len([r for r in daily_results if 'error' not in r and r.get('best_score', 0) > 0])) + '''</h2>
                    </div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="card summary-card">
                    <div class="card-body text-center">
                        <h5>有改进天数</h5>
                        <h2>''' + str(len([r for r in daily_results if r.get('improvement', 0) > 0])) + '''</h2>
                    </div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="card summary-card">
                    <div class="card-body text-center">
                        <h5>总改进值</h5>
                        <h2>''' + f"{sum(r.get('improvement', 0) for r in daily_results):.1f}" + '''</h2>
                    </div>
                </div>
            </div>
        </div>
        
        <!-- 详细表格 -->
        <div class="card">
            <div class="card-header">
                <h5 class="mb-0">📅 每日优化详情</h5>
            </div>
            <div class="card-body" style="max-height: 600px; overflow-y: auto;">
                <table class="table table-striped table-hover">
                    <thead>
                        <tr>
                            <th>日期</th>
                            <th>原始得分</th>
                            <th>优化后得分</th>
                            <th>改进值</th>
                            <th>交易次数</th>
                            <th>收益率</th>
                            <th>胜率</th>
                            <th>状态</th>
                        </tr>
                    </thead>
                    <tbody>
'''
        
        for r in daily_results:
            if 'error' in r:
                html += f'''
                        <tr class="table-danger">
                            <td>{r['date']}</td>
                            <td colspan="6">错误: {r['error']}</td>
                            <td><span class="badge bg-danger">失败</span></td>
                        </tr>
'''
            else:
                improvement = r.get('improvement', 0)
                improvement_class = 'improvement-positive' if improvement > 0 else 'improvement-negative'
                status_badge = 'bg-success' if improvement > 0 else ('bg-secondary' if improvement == 0 else 'bg-warning')
                status_text = '改进' if improvement > 0 else ('持平' if improvement == 0 else '无改进')
                
                html += f'''
                        <tr>
                            <td>{r['date']}</td>
                            <td>{r.get('base_score', 0):.2f}</td>
                            <td>{r.get('best_score', 0):.2f}</td>
                            <td class="{improvement_class}">{improvement:+.2f}</td>
                            <td>{r.get('total_trades', 0)}</td>
                            <td>{r.get('total_return', 0):.2f}%</td>
                            <td>{r.get('win_rate', 0)*100:.1f}%</td>
                            <td><span class="badge {status_badge}">{status_text}</span></td>
                        </tr>
'''
        
        html += '''
                    </tbody>
                </table>
            </div>
        </div>
        
        <!-- 说明 -->
        <div class="card mt-4">
            <div class="card-header">
                <h5 class="mb-0">📝 优化说明</h5>
            </div>
            <div class="card-body">
                <ul>
                    <li><strong>原始得分</strong>: 使用上一日最优参数的回测得分</li>
                    <li><strong>优化后得分</strong>: 经过迭代优化后的最佳得分</li>
                    <li><strong>改进值</strong>: 优化后得分 - 原始得分</li>
                    <li><strong>得分计算</strong>: 收益率 × (0.5 + 胜率) × ln(交易次数+1)</li>
                    <li><strong>迭代方式</strong>: 采用递减幅度的随机搜索，初始幅度15%，衰减率90%</li>
                </ul>
                <p class="text-muted">
                    报告文件位置: <code>D:\\25CB1\\reports\\backtest_optimization\\</code>
                </p>
            </div>
        </div>
    </div>
    
    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.1.3/dist/js/bootstrap.bundle.min.js"></script>
</body>
</html>
'''
        
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(html)


def get_available_param_dates() -> List[str]:
    """获取所有已保存参数的日期列表"""
    dates = []
    for f in DAILY_PARAMS_DIR.glob('*.json'):
        date_str = f.stem  # 文件名就是日期
        dates.append(date_str)
    return sorted(dates)


def load_daily_params(date: str) -> Optional[Dict]:
    """加载指定日期的状态机参数"""
    params_file = DAILY_PARAMS_DIR / f'{date}.json'
    
    if not params_file.exists():
        return None
    
    with open(params_file, 'r', encoding='utf-8') as f:
        return json.load(f)


def load_latest_params() -> Optional[Dict]:
    """加载最新的状态机参数"""
    dates = get_available_param_dates()
    if not dates:
        return None
    return load_daily_params(dates[-1])


def main():
    """主函数"""
    # 加载配置
    config_path = Path(__file__).parent.parent / 'configs' / 'module6_config.yaml'
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    db_config = config['database']
    
    # 创建优化器并运行
    optimizer = FullBacktestOptimizer(db_config)
    
    # 运行全量优化（可指定max_days限制天数）
    result = optimizer.run_full_optimization(max_days=None)  # None表示处理所有日期
    
    print("\n" + "="*70)
    print("完成！")
    print(f"报告目录: {REPORT_DIR}")
    print("文件列表:")
    for f in REPORT_DIR.glob('*'):
        print(f"  - {f.name}")
    print("="*70)


if __name__ == '__main__':
    main()

