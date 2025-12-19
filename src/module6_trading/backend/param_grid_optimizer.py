#!/usr/bin/env python
# coding: utf-8
"""
参数网格优化器

实现：
1. 网格搜索最优参数
2. 日期迭代优化（逐日收敛）
3. 全量参数优化
4. 参数记录与存储

作者: AI助手
日期: 2025-12-11
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import json
import itertools
from datetime import date, datetime
from typing import Dict, List, Tuple, Any, Optional
from dataclasses import dataclass, asdict
from pathlib import Path
import logging
from decimal import Decimal


def decimal_to_float(obj):
    """将Decimal转换为float，用于JSON序列化"""
    if isinstance(obj, Decimal):
        return float(obj)
    elif isinstance(obj, dict):
        return {k: decimal_to_float(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [decimal_to_float(item) for item in obj]
    return obj

# 优先使用psycopg3
try:
    import psycopg
except ImportError:
    import psycopg2 as psycopg

import pandas as pd
import numpy as np
import yaml

logger = logging.getLogger(__name__)

# 报告目录
REPORTS_DIR = Path('D:/25CB1/reports/optimization')
DAILY_PARAMS_DIR = REPORTS_DIR / 'daily_params'
ITERATION_LOGS_DIR = REPORTS_DIR / 'iteration_logs'

# 确保目录存在
DAILY_PARAMS_DIR.mkdir(parents=True, exist_ok=True)
ITERATION_LOGS_DIR.mkdir(parents=True, exist_ok=True)


@dataclass
class StateMachineParams:
    """状态机参数"""
    # 买入条件
    min_buy_score: float = 60.0        # 最低买入评分
    min_buy_intervals: int = 3          # 需要确认的区间数
    buy_gain_threshold: float = 0.003   # 买入涨幅阈值
    buy_volume_ratio: float = 1.5       # 买入量比阈值
    
    # 卖出条件
    min_sell_score: float = 50.0       # 最低卖出评分
    min_sell_intervals: int = 2         # 卖出确认区间数
    sell_drop_threshold: float = 0.002  # 卖出跌幅阈值
    
    # 风控参数
    stop_loss_pct: float = 0.02        # 固定止损
    trailing_stop_pct: float = 0.015   # 追踪止损
    take_profit_pct: float = 0.05      # 止盈
    
    # 区间权重
    interval_weights: Dict[str, float] = None
    
    def __post_init__(self):
        if self.interval_weights is None:
            self.interval_weights = {
                'T1': 0.08, 'T2': 0.10, 'T3': 0.12, 'T4': 0.12, 'T5': 0.12,
                'T6': 0.12, 'T7': 0.10, 'T8': 0.10, 'T9': 0.08, 'T10': 0.06
            }
    
    def to_dict(self) -> Dict:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, d: Dict) -> 'StateMachineParams':
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class OptimizationResult:
    """优化结果"""
    target_date: date
    params: StateMachineParams
    metrics: Dict[str, float]
    iteration: int = 0
    grid_tested: int = 0
    best_score: float = 0.0


class ParameterGridOptimizer:
    """
    参数网格优化器
    
    使用网格搜索找到最优状态机参数
    """
    
    # 参数搜索空间
    PARAM_GRID = {
        'min_buy_score': [50, 55, 60, 65, 70],
        'min_buy_intervals': [2, 3, 4],
        'buy_gain_threshold': [0.002, 0.003, 0.004, 0.005],
        'buy_volume_ratio': [1.2, 1.5, 2.0, 2.5],
        'stop_loss_pct': [0.015, 0.02, 0.025, 0.03],
        'trailing_stop_pct': [0.01, 0.015, 0.02],
    }
    
    # 快速搜索空间（用于测试）
    PARAM_GRID_FAST = {
        'min_buy_score': [40, 50, 60],
        'min_buy_intervals': [1, 2],
        'buy_gain_threshold': [0.001, 0.002, 0.003],
        'stop_loss_pct': [0.02, 0.03],
        'trailing_stop_pct': [0.015, 0.02],
    }
    
    def __init__(self, config_path: str = None):
        """初始化优化器"""
        if config_path is None:
            config_path = os.path.join(
                os.path.dirname(__file__), 
                '..', 'configs', 'module6_config.yaml'
            )
        
        with open(config_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f)
        
        self.db_config = self.config['database']
        self.current_params = StateMachineParams()
        self.optimization_history: List[OptimizationResult] = []
    
    def _get_connection(self):
        """获取数据库连接"""
        host = self.db_config.get('host', 'localhost')
        port = self.db_config.get('port', 5432)
        dbname = self.db_config.get('database', self.db_config.get('dbname', 'trading_db'))
        user = self.db_config.get('user', 'postgres')
        password = self.db_config.get('password', 'postgres')
        
        dsn = f"host={host} port={port} dbname={dbname} user={user} password={password}"
        return psycopg.connect(dsn)
    
    def get_available_dates(self) -> List[date]:
        """获取可用日期列表"""
        conn = self._get_connection()
        try:
            cur = conn.execute("""
                SELECT DISTINCT level1_date 
                FROM market_data 
                WHERE level3_type = 'L1'
                ORDER BY level1_date
            """)
            return [row[0] for row in cur.fetchall()]
        finally:
            conn.close()
    
    def get_symbols_for_date(self, target_date: date) -> List[str]:
        """获取指定日期的标的列表"""
        conn = self._get_connection()
        try:
            cur = conn.execute("""
                SELECT DISTINCT level2_symbol 
                FROM market_data 
                WHERE level1_date = %s AND level3_type = 'L1'
                ORDER BY level2_symbol
            """, (target_date,))
            return [row[0] for row in cur.fetchall()]
        finally:
            conn.close()
    
    def _load_market_data(self, target_date: date, symbol: str) -> pd.DataFrame:
        """加载市场数据"""
        conn = self._get_connection()
        try:
            query = """
                SELECT push_time, latest_price, volume, turnover
                FROM market_data
                WHERE level1_date = %s AND level2_symbol = %s AND level3_type = 'L1'
                    AND latest_price > 0
                ORDER BY push_time
            """
            cur = conn.execute(query, (target_date, symbol))
            rows = cur.fetchall()
            
            if not rows:
                return pd.DataFrame()
            
            df = pd.DataFrame(rows, columns=['time', 'price', 'volume', 'turnover'])
            df['time'] = pd.to_datetime(df['time'])
            return df
        finally:
            conn.close()
    
    def _simulate_trading(self, data: pd.DataFrame, params: StateMachineParams) -> Dict:
        """
        模拟交易
        
        基于给定参数模拟交易，返回收益指标
        """
        if data.empty or len(data) < 10:
            return {'return': 0, 'trades': 0, 'wins': 0}
        
        # 计算指标
        data = data.copy()
        data['return_1m'] = data['price'].pct_change(periods=6)  # 约1分钟
        data['return_5m'] = data['price'].pct_change(periods=30)  # 约5分钟
        data['volume_ma'] = data['volume'].rolling(30).mean()
        data['volume_ratio'] = data['volume'] / data['volume_ma'].replace(0, 1)
        
        data = data.dropna()
        
        if data.empty:
            return {'return': 0, 'trades': 0, 'wins': 0}
        
        # 模拟状态机交易
        position = 0
        entry_price = 0
        peak_price = 0
        cash = 100000
        trades = []
        
        for i, row in data.iterrows():
            price = row['price']
            
            if position == 0:
                # 买入条件
                gain = row['return_5m'] if pd.notna(row['return_5m']) else 0
                vol_ratio = row['volume_ratio'] if pd.notna(row['volume_ratio']) else 1
                
                # 计算买入评分
                score = 50
                if gain > params.buy_gain_threshold:
                    score += 15
                if vol_ratio > params.buy_volume_ratio:
                    score += 15
                if gain > 0:
                    score += 10
                
                # 判断是否买入
                if score >= params.min_buy_score:
                    position = cash / price
                    entry_price = price
                    peak_price = price
                    cash = 0
                    
            else:
                # 更新峰值
                if price > peak_price:
                    peak_price = price
                
                # 止损/止盈检查
                loss_from_entry = (price - entry_price) / entry_price
                loss_from_peak = (price - peak_price) / peak_price
                
                should_sell = False
                
                # 固定止损
                if loss_from_entry < -params.stop_loss_pct:
                    should_sell = True
                
                # 追踪止损
                if loss_from_peak < -params.trailing_stop_pct:
                    should_sell = True
                
                # 止盈
                if loss_from_entry > params.take_profit_pct:
                    should_sell = True
                
                if should_sell:
                    pnl = (price - entry_price) / entry_price
                    trades.append({
                        'entry': entry_price,
                        'exit': price,
                        'pnl': pnl
                    })
                    cash = position * price
                    position = 0
        
        # 强制平仓
        if position > 0:
            price = data['price'].iloc[-1]
            pnl = (price - entry_price) / entry_price
            trades.append({
                'entry': entry_price,
                'exit': price,
                'pnl': pnl
            })
            cash = position * price
        
        total_return = (cash - 100000) / 100000
        wins = sum(1 for t in trades if t['pnl'] > 0)
        
        return {
            'return': total_return,
            'trades': len(trades),
            'wins': wins
        }
    
    def _evaluate_params(self, target_date: date, symbols: List[str], 
                         params: StateMachineParams) -> Dict:
        """
        评估参数在指定日期的表现
        """
        total_return = 0
        total_trades = 0
        total_wins = 0
        
        for symbol in symbols[:5]:  # 限制标的数
            try:
                data = self._load_market_data(target_date, symbol)
                result = self._simulate_trading(data, params)
                total_return += result['return']
                total_trades += result['trades']
                total_wins += result['wins']
            except Exception as e:
                logger.warning(f"Evaluate {symbol} failed: {e}")
                continue
        
        win_rate = total_wins / max(total_trades, 1)
        
        # 计算综合得分
        score = float(total_return) * 100 + float(win_rate) * 20 - total_trades * 0.1
        
        return {
            'total_return': total_return,
            'trade_count': total_trades,
            'win_rate': win_rate,
            'score': score
        }
    
    def grid_search(self, target_date: date, symbols: List[str], 
                    use_fast: bool = True) -> OptimizationResult:
        """
        网格搜索最优参数
        
        Args:
            target_date: 目标日期
            symbols: 标的列表
            use_fast: 是否使用快速搜索空间
        """
        grid = self.PARAM_GRID_FAST if use_fast else self.PARAM_GRID
        
        # 生成参数组合
        keys = list(grid.keys())
        values = list(grid.values())
        combinations = list(itertools.product(*values))
        
        print(f"  Grid search: {len(combinations)} combinations")
        
        best_score = float('-inf')
        best_params = StateMachineParams()
        best_metrics = {}
        
        for i, combo in enumerate(combinations):
            # 构建参数
            param_dict = dict(zip(keys, combo))
            params = StateMachineParams(**param_dict)
            
            # 评估
            metrics = self._evaluate_params(target_date, symbols, params)
            
            if metrics['score'] > best_score:
                best_score = metrics['score']
                best_params = params
                best_metrics = metrics
            
            if (i + 1) % 10 == 0:
                print(f"    Progress: {i+1}/{len(combinations)}, Best: {best_score:.2f}")
        
        return OptimizationResult(
            target_date=target_date,
            params=best_params,
            metrics=best_metrics,
            grid_tested=len(combinations),
            best_score=best_score
        )
    
    def optimize_by_date(self, dates: List[date] = None, 
                         decay_rate: float = 0.8) -> List[OptimizationResult]:
        """
        按日期迭代优化
        
        使用迭代收敛法，每天的初始参数基于前一天最优结果
        """
        if dates is None:
            dates = self.get_available_dates()
        
        results = []
        prev_params = StateMachineParams()  # 初始参数
        
        print(f"Starting date-by-date optimization for {len(dates)} days")
        print("=" * 60)
        
        for i, target_date in enumerate(dates):
            print(f"\n[{i+1}/{len(dates)}] Optimizing {target_date}...")
            
            symbols = self.get_symbols_for_date(target_date)
            if not symbols:
                print("  No symbols, skipping")
                continue
            
            # 网格搜索
            result = self.grid_search(target_date, symbols, use_fast=True)
            result.iteration = i + 1
            
            # 迭代收敛：与前一天参数混合
            if i > 0:
                result.params = self._blend_params(
                    prev_params, result.params, decay_rate
                )
            
            # 保存结果
            self._save_daily_params(result)
            results.append(result)
            
            print(f"  Best score: {result.best_score:.2f}")
            print(f"  Return: {result.metrics['total_return']*100:.2f}%")
            print(f"  Win rate: {result.metrics['win_rate']*100:.1f}%")
            
            prev_params = result.params
        
        return results
    
    def _blend_params(self, old: StateMachineParams, new: StateMachineParams, 
                      decay: float) -> StateMachineParams:
        """混合新旧参数"""
        blended = StateMachineParams()
        
        # 数值参数混合
        blended.min_buy_score = old.min_buy_score * decay + new.min_buy_score * (1 - decay)
        blended.min_buy_intervals = round(old.min_buy_intervals * decay + new.min_buy_intervals * (1 - decay))
        blended.buy_gain_threshold = old.buy_gain_threshold * decay + new.buy_gain_threshold * (1 - decay)
        blended.buy_volume_ratio = old.buy_volume_ratio * decay + new.buy_volume_ratio * (1 - decay)
        blended.stop_loss_pct = old.stop_loss_pct * decay + new.stop_loss_pct * (1 - decay)
        blended.trailing_stop_pct = old.trailing_stop_pct * decay + new.trailing_stop_pct * (1 - decay)
        
        return blended
    
    def optimize_full(self, dates: List[date] = None) -> OptimizationResult:
        """
        全量参数优化
        
        使用所有历史数据找到全局最优参数
        """
        if dates is None:
            dates = self.get_available_dates()
        
        print(f"Starting full optimization across {len(dates)} days")
        print("=" * 60)
        
        grid = self.PARAM_GRID_FAST
        keys = list(grid.keys())
        values = list(grid.values())
        combinations = list(itertools.product(*values))
        
        print(f"Testing {len(combinations)} parameter combinations")
        
        best_score = float('-inf')
        best_params = StateMachineParams()
        best_total_metrics = {}
        
        for i, combo in enumerate(combinations):
            param_dict = dict(zip(keys, combo))
            params = StateMachineParams(**param_dict)
            
            # 在所有日期上评估
            all_returns = []
            all_trades = 0
            all_wins = 0
            
            for target_date in dates[-10:]:  # 使用最近10天
                symbols = self.get_symbols_for_date(target_date)
                if not symbols:
                    continue
                
                metrics = self._evaluate_params(target_date, symbols, params)
                all_returns.append(metrics['total_return'])
                all_trades += metrics['trade_count']
                all_wins += int(metrics['trade_count'] * metrics['win_rate'])
            
            avg_return = float(np.mean(all_returns)) if all_returns else 0
            win_rate = float(all_wins / max(all_trades, 1))
            score = float(avg_return) * 100 + float(win_rate) * 20
            
            if score > best_score:
                best_score = score
                best_params = params
                best_total_metrics = {
                    'avg_return': avg_return,
                    'total_trades': all_trades,
                    'win_rate': win_rate,
                    'score': score
                }
            
            if (i + 1) % 5 == 0:
                print(f"  Progress: {i+1}/{len(combinations)}, Best: {best_score:.2f}")
        
        result = OptimizationResult(
            target_date=date.today(),
            params=best_params,
            metrics=best_total_metrics,
            grid_tested=len(combinations),
            best_score=best_score
        )
        
        # 保存全量参数
        self._save_full_params(result)
        
        print(f"\nFull optimization complete!")
        print(f"Best score: {best_score:.2f}")
        print(f"Avg return: {best_total_metrics.get('avg_return', 0)*100:.2f}%")
        
        return result
    
    def _save_daily_params(self, result: OptimizationResult):
        """保存日期参数"""
        filepath = DAILY_PARAMS_DIR / f"{result.target_date}_params.json"
        
        record = {
            'date': str(result.target_date),
            'iteration': result.iteration,
            'grid_tested': result.grid_tested,
            'best_score': float(result.best_score),
            'params': decimal_to_float(result.params.to_dict()),
            'metrics': decimal_to_float(result.metrics),
            'saved_at': datetime.now().isoformat()
        }
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(record, f, indent=2, ensure_ascii=False)
        
        print(f"  Saved to: {filepath}")
    
    def _save_full_params(self, result: OptimizationResult):
        """保存全量参数"""
        filepath = REPORTS_DIR / 'full_params.json'
        
        record = {
            'type': 'full',
            'optimized_at': datetime.now().isoformat(),
            'grid_tested': result.grid_tested,
            'best_score': float(result.best_score),
            'params': decimal_to_float(result.params.to_dict()),
            'metrics': decimal_to_float(result.metrics)
        }
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(record, f, indent=2, ensure_ascii=False)
        
        # 同时更新latest
        latest_path = REPORTS_DIR / 'latest_params.json'
        with open(latest_path, 'w', encoding='utf-8') as f:
            json.dump(record, f, indent=2, ensure_ascii=False)
        
        print(f"Saved full params to: {filepath}")
    
    def load_params_for_date(self, target_date: date) -> Optional[StateMachineParams]:
        """加载指定日期的参数"""
        filepath = DAILY_PARAMS_DIR / f"{target_date}_params.json"
        
        if not filepath.exists():
            return None
        
        with open(filepath, 'r', encoding='utf-8') as f:
            record = json.load(f)
        
        return StateMachineParams.from_dict(record['params'])
    
    def load_full_params(self) -> Optional[StateMachineParams]:
        """加载全量参数"""
        filepath = REPORTS_DIR / 'full_params.json'
        
        if not filepath.exists():
            return None
        
        with open(filepath, 'r', encoding='utf-8') as f:
            record = json.load(f)
        
        return StateMachineParams.from_dict(record['params'])
    
    def backtest_with_params(self, target_date: date, params: StateMachineParams,
                             label: str = "") -> Dict:
        """
        使用指定参数回测指定日期
        """
        symbols = self.get_symbols_for_date(target_date)
        if not symbols:
            return {'success': False, 'message': 'No symbols'}
        
        metrics = self._evaluate_params(target_date, symbols, params)
        
        result = {
            'success': True,
            'date': str(target_date),
            'label': label,
            'params': params.to_dict(),
            'metrics': metrics
        }
        
        return result


def run_optimization_pipeline():
    """运行完整优化流程"""
    print("=" * 60)
    print("Multi-Interval Parameter Optimization Pipeline")
    print("=" * 60)
    
    optimizer = ParameterGridOptimizer()
    
    # 获取可用日期
    dates = optimizer.get_available_dates()
    print(f"Available dates: {len(dates)}")
    
    if len(dates) < 2:
        print("Not enough data for optimization")
        return
    
    # 阶段1: 日期迭代优化
    print("\n" + "=" * 60)
    print("PHASE 1: Date-by-Date Optimization")
    print("=" * 60)
    
    daily_results = optimizer.optimize_by_date(dates[-5:])  # 最近5天
    
    # 阶段2: 全量优化
    print("\n" + "=" * 60)
    print("PHASE 2: Full Optimization")
    print("=" * 60)
    
    full_result = optimizer.optimize_full(dates[-10:])  # 最近10天
    
    # 阶段3: 回测对比
    print("\n" + "=" * 60)
    print("PHASE 3: Backtest Comparison")
    print("=" * 60)
    
    if len(dates) >= 2:
        test_date = dates[-1]  # 最后一天用于测试
        prev_date = dates[-2]  # 前一天
        
        print(f"Testing on {test_date} with params from {prev_date} vs full params")
        
        # 加载参数
        prev_params = optimizer.load_params_for_date(prev_date)
        full_params = optimizer.load_full_params()
        
        if prev_params:
            result1 = optimizer.backtest_with_params(test_date, prev_params, f"{prev_date} params")
            print(f"\n{prev_date} params on {test_date}:")
            print(f"  Return: {result1['metrics']['total_return']*100:.2f}%")
            print(f"  Win rate: {result1['metrics']['win_rate']*100:.1f}%")
        
        if full_params:
            result2 = optimizer.backtest_with_params(test_date, full_params, "Full params")
            print(f"\nFull params on {test_date}:")
            print(f"  Return: {result2['metrics']['total_return']*100:.2f}%")
            print(f"  Win rate: {result2['metrics']['win_rate']*100:.1f}%")
    
    print("\n" + "=" * 60)
    print("Optimization Complete!")
    print("=" * 60)
    print(f"Daily params saved to: {DAILY_PARAMS_DIR}")
    print(f"Full params saved to: {REPORTS_DIR / 'full_params.json'}")


if __name__ == '__main__':
    run_optimization_pipeline()

