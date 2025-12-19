#!/usr/bin/env python
# coding: utf-8
"""
优化记录器

记录调优参数变化，支持：
1. 全量优化记录
2. 迭代优化记录
3. 日期式存储
4. Web端查看

作者: AI助手
日期: 2025-12-11
"""

import json
import os
from datetime import datetime, date
from typing import Optional, Dict, List, Any
from pathlib import Path
import logging

logger = logging.getLogger(__name__)

# 报告目录
REPORTS_DIR = Path('D:/25CB1/reports/optimization')
DAILY_PARAMS_DIR = REPORTS_DIR / 'daily_params'
ITERATION_LOGS_DIR = REPORTS_DIR / 'iteration_logs'
BACKTEST_DIR = Path('D:/25CB1/reports/backtest/composite')

# 确保目录存在
DAILY_PARAMS_DIR.mkdir(parents=True, exist_ok=True)
ITERATION_LOGS_DIR.mkdir(parents=True, exist_ok=True)
BACKTEST_DIR.mkdir(parents=True, exist_ok=True)


class OptimizationRecorder:
    """
    优化记录器
    
    记录全量优化和迭代优化的参数变化
    """
    
    def __init__(self):
        self.current_params: Dict[str, Any] = {}
        self.load_latest_params()
    
    def load_latest_params(self) -> Dict[str, Any]:
        """加载最新参数"""
        latest_file = REPORTS_DIR / 'latest_params.json'
        if latest_file.exists():
            try:
                with open(latest_file, 'r', encoding='utf-8') as f:
                    self.current_params = json.load(f)
            except Exception as e:
                logger.warning(f"加载最新参数失败: {e}")
                self.current_params = self._default_params()
        else:
            self.current_params = self._default_params()
        return self.current_params
    
    def _default_params(self) -> Dict[str, Any]:
        """默认参数"""
        return {
            'version': '1.0',
            'created_at': datetime.now().isoformat(),
            'type': 'default',
            'global_params': {
                'min_buy_score': 60.0,
                'min_buy_intervals': 3,
                'min_sell_score': 50.0,
                'min_sell_intervals': 2,
                'stop_loss_pct': 0.02,
                'trailing_stop_pct': 0.015,
                'take_profit_pct': 0.05,
                'pullback_threshold': 0.4
            },
            'interval_weights': {
                'T1': 0.08, 'T2': 0.10, 'T3': 0.12, 'T4': 0.12, 'T5': 0.12,
                'T6': 0.12, 'T7': 0.10, 'T8': 0.10, 'T9': 0.08, 'T10': 0.06
            },
            'factor_thresholds': {},
            'metrics': {
                'total_return': 0.0,
                'win_rate': 0.5,
                'trade_count': 0,
                'score': 0.0
            }
        }
    
    def save_full_optimization(self, params: Dict[str, Any], metrics: Dict[str, float]) -> str:
        """
        保存全量优化结果
        
        Args:
            params: 优化后的参数
            metrics: 性能指标
            
        Returns:
            保存的文件路径
        """
        today = date.today().isoformat()
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        record = {
            'version': '1.0',
            'type': 'full',
            'date': today,
            'timestamp': timestamp,
            'created_at': datetime.now().isoformat(),
            'params': params,
            'metrics': metrics,
            'changes': self._calculate_changes(params)
        }
        
        # 保存日期文件
        filename = f'{today}_full_{timestamp}.json'
        filepath = DAILY_PARAMS_DIR / filename
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(record, f, indent=2, ensure_ascii=False)
        
        # 更新最新参数
        self._update_latest(record)
        
        logger.info(f"全量优化结果已保存: {filepath}")
        return str(filepath)
    
    def save_iteration(self, iteration: int, params: Dict[str, Any], 
                       metrics: Dict[str, float], adjustment_scale: float) -> str:
        """
        保存迭代优化结果
        
        Args:
            iteration: 迭代次数
            params: 当前参数
            metrics: 性能指标
            adjustment_scale: 调整幅度
            
        Returns:
            保存的文件路径
        """
        today = date.today().isoformat()
        timestamp = datetime.now().strftime('%H%M%S')
        
        record = {
            'version': '1.0',
            'type': 'iteration',
            'date': today,
            'iteration': iteration,
            'timestamp': timestamp,
            'adjustment_scale': adjustment_scale,
            'params': params,
            'metrics': metrics,
            'improvement': self._calculate_improvement(metrics)
        }
        
        # 保存到迭代日志
        log_file = ITERATION_LOGS_DIR / f'{today}_iterations.json'
        
        # 追加到日志
        logs = []
        if log_file.exists():
            try:
                with open(log_file, 'r', encoding='utf-8') as f:
                    logs = json.load(f)
            except:
                logs = []
        
        logs.append(record)
        
        with open(log_file, 'w', encoding='utf-8') as f:
            json.dump(logs, f, indent=2, ensure_ascii=False)
        
        logger.info(f"迭代{iteration}结果已保存")
        return str(log_file)
    
    def _calculate_changes(self, new_params: Dict) -> Dict:
        """计算参数变化"""
        changes = {}
        old_params = self.current_params.get('global_params', {})
        new_global = new_params.get('global_params', new_params)
        
        for key, new_val in new_global.items():
            old_val = old_params.get(key)
            if old_val is not None and old_val != new_val:
                changes[key] = {
                    'old': old_val,
                    'new': new_val,
                    'delta': new_val - old_val if isinstance(new_val, (int, float)) else 'changed'
                }
        
        return changes
    
    def _calculate_improvement(self, metrics: Dict) -> Dict:
        """计算性能改进"""
        old_metrics = self.current_params.get('metrics', {})
        improvement = {}
        
        for key in ['total_return', 'win_rate', 'score']:
            old_val = old_metrics.get(key, 0)
            new_val = metrics.get(key, 0)
            improvement[key] = new_val - old_val
        
        return improvement
    
    def _update_latest(self, record: Dict):
        """更新最新参数"""
        self.current_params = {
            'version': record['version'],
            'type': record['type'],
            'date': record['date'],
            'updated_at': datetime.now().isoformat(),
            'global_params': record['params'].get('global_params', record['params']),
            'interval_weights': record['params'].get('interval_weights', {}),
            'metrics': record['metrics']
        }
        
        latest_file = REPORTS_DIR / 'latest_params.json'
        with open(latest_file, 'w', encoding='utf-8') as f:
            json.dump(self.current_params, f, indent=2, ensure_ascii=False)
    
    def get_available_dates(self) -> List[str]:
        """获取所有可用的优化日期"""
        dates = set()
        
        # 从daily_params获取
        for f in DAILY_PARAMS_DIR.glob('*.json'):
            parts = f.stem.split('_')
            if len(parts) >= 1:
                dates.add(parts[0])
        
        return sorted(list(dates), reverse=True)
    
    def get_params_for_date(self, target_date: str) -> Optional[Dict]:
        """获取指定日期的参数"""
        # 找到该日期最新的文件
        files = list(DAILY_PARAMS_DIR.glob(f'{target_date}_*.json'))
        
        if not files:
            return None
        
        # 按时间戳排序取最新
        latest_file = sorted(files)[-1]
        
        with open(latest_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    
    def get_iteration_logs(self, target_date: str) -> List[Dict]:
        """获取指定日期的迭代日志"""
        log_file = ITERATION_LOGS_DIR / f'{target_date}_iterations.json'
        
        if not log_file.exists():
            return []
        
        with open(log_file, 'r', encoding='utf-8') as f:
            return json.load(f)
    
    def get_all_records(self) -> List[Dict]:
        """获取所有优化记录摘要"""
        records = []
        
        for f in sorted(DAILY_PARAMS_DIR.glob('*.json'), reverse=True):
            try:
                with open(f, 'r', encoding='utf-8') as file:
                    data = json.load(file)
                    records.append({
                        'filename': f.name,
                        'date': data.get('date', ''),
                        'type': data.get('type', ''),
                        'metrics': data.get('metrics', {}),
                        'created_at': data.get('created_at', '')
                    })
            except Exception as e:
                logger.warning(f"读取{f}失败: {e}")
        
        return records


class BacktestReporter:
    """
    回测报告生成器
    """
    
    def __init__(self):
        self.reports: List[Dict] = []
    
    def add_daily_result(self, target_date: date, result: Dict):
        """添加每日回测结果"""
        self.reports.append({
            'date': str(target_date),
            'total_return': result.get('total_return', 0),
            'win_rate': result.get('win_rate', 0),
            'trade_count': result.get('trade_count', 0),
            'max_drawdown': result.get('max_drawdown', 0),
            'trades': result.get('trades', [])
        })
    
    def generate_report(self) -> Dict:
        """生成完整报告"""
        if not self.reports:
            return {'success': False, 'message': '无回测数据'}
        
        # 计算汇总统计
        total_return = 1.0
        total_trades = 0
        total_wins = 0
        
        for r in self.reports:
            total_return *= (1 + r['total_return'])
            total_trades += r['trade_count']
            total_wins += int(r['trade_count'] * r['win_rate'])
        
        total_return -= 1
        
        summary = {
            'start_date': self.reports[0]['date'],
            'end_date': self.reports[-1]['date'],
            'total_days': len(self.reports),
            'total_return': total_return,
            'avg_daily_return': total_return / len(self.reports),
            'total_trades': total_trades,
            'overall_win_rate': total_wins / max(total_trades, 1),
        }
        
        return {
            'success': True,
            'summary': summary,
            'daily_results': self.reports
        }
    
    def save_report(self, filename: Optional[str] = None) -> str:
        """保存报告"""
        report = self.generate_report()
        
        if filename is None:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f'backtest_report_{timestamp}.json'
        
        filepath = BACKTEST_DIR / filename
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        
        # 同时生成HTML报告
        html_path = filepath.with_suffix('.html')
        self._generate_html_report(report, html_path)
        
        logger.info(f"回测报告已保存: {filepath}")
        return str(filepath)
    
    def _generate_html_report(self, report: Dict, filepath: Path):
        """生成HTML报告"""
        summary = report.get('summary', {})
        daily = report.get('daily_results', [])
        
        html = f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>多区间组合交易 - 全量回测报告</title>
    <style>
        body {{ font-family: 'Microsoft YaHei', sans-serif; margin: 20px; background: #1a1a2e; color: #eee; }}
        .container {{ max-width: 1200px; margin: 0 auto; }}
        h1 {{ color: #00d4ff; border-bottom: 2px solid #00d4ff; padding-bottom: 10px; }}
        h2 {{ color: #a855f7; margin-top: 30px; }}
        .summary {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 15px; margin: 20px 0; }}
        .metric {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); 
                   padding: 20px; border-radius: 10px; text-align: center; }}
        .metric.positive {{ background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%); }}
        .metric.negative {{ background: linear-gradient(135deg, #eb3349 0%, #f45c43 100%); }}
        .metric-value {{ font-size: 28px; font-weight: bold; }}
        .metric-label {{ font-size: 12px; opacity: 0.9; margin-top: 5px; }}
        table {{ width: 100%; border-collapse: collapse; margin: 15px 0; }}
        th, td {{ border: 1px solid #333; padding: 10px; text-align: center; }}
        th {{ background: #2a2a4a; color: #00d4ff; }}
        tr:nth-child(even) {{ background: #1e1e3f; }}
        .positive {{ color: #38ef7d; }}
        .negative {{ color: #f45c43; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>多区间组合交易 - 全量回测报告</h1>
        
        <h2>概览</h2>
        <div class="summary">
            <div class="metric {'positive' if summary.get('total_return', 0) >= 0 else 'negative'}">
                <div class="metric-value">{summary.get('total_return', 0)*100:.2f}%</div>
                <div class="metric-label">累计收益率</div>
            </div>
            <div class="metric">
                <div class="metric-value">{summary.get('overall_win_rate', 0)*100:.1f}%</div>
                <div class="metric-label">总胜率</div>
            </div>
            <div class="metric">
                <div class="metric-value">{summary.get('total_trades', 0)}</div>
                <div class="metric-label">总交易次数</div>
            </div>
            <div class="metric">
                <div class="metric-value">{summary.get('total_days', 0)}</div>
                <div class="metric-label">回测天数</div>
            </div>
        </div>
        
        <p>回测区间: {summary.get('start_date', '-')} ~ {summary.get('end_date', '-')}</p>
        <p>日均收益: {summary.get('avg_daily_return', 0)*100:.3f}%</p>
        
        <h2>每日明细</h2>
        <table>
            <tr>
                <th>日期</th>
                <th>收益率</th>
                <th>胜率</th>
                <th>交易次数</th>
                <th>最大回撤</th>
            </tr>
"""
        
        for day in daily:
            ret_class = 'positive' if day['total_return'] >= 0 else 'negative'
            html += f"""
            <tr>
                <td>{day['date']}</td>
                <td class="{ret_class}">{day['total_return']*100:.2f}%</td>
                <td>{day['win_rate']*100:.1f}%</td>
                <td>{day['trade_count']}</td>
                <td class="negative">{day['max_drawdown']*100:.2f}%</td>
            </tr>
"""
        
        html += f"""
        </table>
        
        <p style="color: #666; font-size: 12px; margin-top: 30px;">
            生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
        </p>
    </div>
</body>
</html>
"""
        
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(html)


# 全局实例
recorder = OptimizationRecorder()


def get_recorder() -> OptimizationRecorder:
    """获取全局记录器"""
    return recorder


if __name__ == '__main__':
    print("优化记录器测试")
    
    rec = OptimizationRecorder()
    
    # 测试保存全量优化
    params = {
        'global_params': {
            'min_buy_score': 65.0,
            'min_buy_intervals': 3
        }
    }
    metrics = {
        'total_return': 0.05,
        'win_rate': 0.6,
        'trade_count': 10,
        'score': 75.0
    }
    
    filepath = rec.save_full_optimization(params, metrics)
    print(f"保存到: {filepath}")
    
    # 测试获取日期
    dates = rec.get_available_dates()
    print(f"可用日期: {dates}")
    
    print("测试完成!")

