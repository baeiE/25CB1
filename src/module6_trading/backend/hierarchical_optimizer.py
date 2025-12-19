#!/usr/bin/env python
# coding: utf-8
"""
层级细分调参优化器

从底到上的层级优化：
Level 1: 单因子参数优化
Level 2: 因子组合权重优化  
Level 3: 单区间信号参数优化
Level 4: 区间组合权重优化
Level 5: 风控参数优化
Level 6: 全量验证

作者: AI助手
日期: 2025-12-11
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import json
import itertools
from datetime import date, datetime, timedelta
from typing import Dict, List, Tuple, Any, Optional
from dataclasses import dataclass, asdict, field
from pathlib import Path
import logging
from decimal import Decimal

try:
    import psycopg
except ImportError:
    import psycopg2 as psycopg

import pandas as pd
import numpy as np
import yaml

logger = logging.getLogger(__name__)

# 报告目录
REPORTS_DIR = Path('D:/25CB1/reports/optimization/hierarchical')
REPORTS_DIR.mkdir(parents=True, exist_ok=True)


def to_float(val):
    """转换为float"""
    if isinstance(val, Decimal):
        return float(val)
    return val


# ============================================================
# Level 1: 单因子定义
# ============================================================

@dataclass
class FactorConfig:
    """单因子配置"""
    name: str
    category: str  # momentum, volume, orderflow, surge
    
    # 买入方向阈值
    buy_threshold: float = 0.0
    buy_weight: float = 1.0
    
    # 卖出方向阈值
    sell_threshold: float = 0.0
    sell_weight: float = 1.0
    
    # 计算窗口
    window: int = 6  # 数据点数
    
    def to_dict(self) -> Dict:
        return asdict(self)


# 默认因子配置
DEFAULT_FACTORS = {
    # 动量类
    'return_1m': FactorConfig('return_1m', 'momentum', buy_threshold=0.002, sell_threshold=-0.001, window=6),
    'return_5m': FactorConfig('return_5m', 'momentum', buy_threshold=0.005, sell_threshold=-0.002, window=30),
    'acceleration': FactorConfig('acceleration', 'momentum', buy_threshold=0.0001, sell_threshold=-0.0001, window=12),
    # 新增：趋势斜率（近似“最大收益折线”斜率）
    'trend_slope': FactorConfig('trend_slope', 'momentum', buy_threshold=0.0003, sell_threshold=-0.0003, window=30),
    
    # 量能类
    'volume_ratio': FactorConfig('volume_ratio', 'volume', buy_threshold=1.5, sell_threshold=0.5, window=30),
    'volume_surge': FactorConfig('volume_surge', 'volume', buy_threshold=2.0, sell_threshold=0.3, window=10),
    
    # 价格类
    'price_position': FactorConfig('price_position', 'price', buy_threshold=0.7, sell_threshold=0.3, window=60),
    'high_break': FactorConfig('high_break', 'price', buy_threshold=1.0, sell_threshold=0.0, window=60),
}


# ============================================================
# Level 2: 因子组合
# ============================================================

@dataclass
class FactorGroup:
    """因子组合"""
    name: str
    factors: List[str]
    weights: Dict[str, float] = field(default_factory=dict)
    group_weight: float = 1.0
    
    def __post_init__(self):
        if not self.weights:
            # 默认等权重
            self.weights = {f: 1.0/len(self.factors) for f in self.factors}


DEFAULT_GROUPS = {
    'momentum': FactorGroup('momentum', ['return_1m', 'return_5m', 'acceleration', 'trend_slope'], group_weight=0.4),
    'volume': FactorGroup('volume', ['volume_ratio', 'volume_surge'], group_weight=0.35),
    'price': FactorGroup('price', ['price_position', 'high_break'], group_weight=0.25),
}


# ============================================================
# Level 3: 单区间配置
# ============================================================

@dataclass
class IntervalConfig:
    """单区间配置"""
    name: str
    duration_sec: int
    data_source: str  # L1, L2, L10
    
    # 信号生成参数
    buy_score_threshold: float = 30.0
    sell_score_threshold: float = 25.0
    
    # 因子组权重
    group_weights: Dict[str, float] = field(default_factory=dict)
    
    def __post_init__(self):
        if not self.group_weights:
            self.group_weights = {'momentum': 0.4, 'volume': 0.35, 'price': 0.25}


DEFAULT_INTERVALS = {
    # 按原设计：T1=20s，T2=40s，T3=60s，均用L2
    'T1': IntervalConfig('T1', 20, 'L2', group_weights={'momentum': 0.45, 'volume': 0.45, 'price': 0.10}),
    'T2': IntervalConfig('T2', 40, 'L2', group_weights={'momentum': 0.4, 'volume': 0.45, 'price': 0.15}),
    'T3': IntervalConfig('T3', 60, 'L2', group_weights={'momentum': 0.38, 'volume': 0.42, 'price': 0.20}),
    'T4': IntervalConfig('T4', 180, 'L10', group_weights={'momentum': 0.4, 'volume': 0.35, 'price': 0.25}),
    'T5': IntervalConfig('T5', 300, 'L10', group_weights={'momentum': 0.4, 'volume': 0.35, 'price': 0.25}),
    'T6': IntervalConfig('T6', 900, 'L1', group_weights={'momentum': 0.42, 'volume': 0.28, 'price': 0.30}),
    'T7': IntervalConfig('T7', 1800, 'L1', group_weights={'momentum': 0.45, 'volume': 0.20, 'price': 0.35}),
    'T8': IntervalConfig('T8', 3600, 'L1', group_weights={'momentum': 0.45, 'volume': 0.18, 'price': 0.37}),
    'T9': IntervalConfig('T9', 5400, 'L1', group_weights={'momentum': 0.45, 'volume': 0.18, 'price': 0.37}),
    'T10': IntervalConfig('T10', 7200, 'L1', group_weights={'momentum': 0.45, 'volume': 0.18, 'price': 0.37}),
}

# 各区间可用因子（分段差异化）
ALLOWED_FACTORS_PER_INTERVAL = {
    # 短周期：脉冲/即时动量与量能
    'T1': {'return_1m', 'acceleration', 'volume_ratio', 'volume_surge'},
    'T2': {'return_1m', 'acceleration', 'volume_ratio', 'volume_surge'},
    'T3': {'return_1m', 'acceleration', 'return_5m', 'volume_ratio', 'volume_surge'},
    # 中周期：加入中期动量与价格位置
    'T4': {'return_1m', 'return_5m', 'acceleration', 'volume_ratio', 'volume_surge', 'price_position'},
    'T5': {'return_1m', 'return_5m', 'acceleration', 'volume_ratio', 'volume_surge', 'price_position'},
    'T6': {'return_1m', 'return_5m', 'acceleration', 'volume_ratio', 'volume_surge', 'price_position', 'trend_slope'},
    # 长周期：趋势/价格为主，量能辅助
    'T7': {'return_5m', 'trend_slope', 'price_position', 'high_break', 'volume_ratio'},
    'T8': {'return_5m', 'trend_slope', 'price_position', 'high_break', 'volume_ratio'},
    'T9': {'return_5m', 'trend_slope', 'price_position', 'high_break', 'volume_ratio'},
    'T10': {'return_5m', 'trend_slope', 'price_position', 'high_break', 'volume_ratio'},
}


# ============================================================
# Level 4: 区间组合配置
# ============================================================

@dataclass
class CompositeConfig:
    """区间组合配置"""
    interval_weights: Dict[str, float] = field(default_factory=dict)
    
    # 买入需要确认的最少区间数
    min_buy_intervals: int = 1
    min_buy_total_score: float = 30.0
    
    # 卖出需要确认的最少区间数
    min_sell_intervals: int = 1
    min_sell_total_score: float = 20.0
    
    def __post_init__(self):
        if not self.interval_weights:
            self.interval_weights = {
                'T1': 0.08, 'T2': 0.10, 'T3': 0.12, 'T4': 0.12, 'T5': 0.12,
                'T6': 0.12, 'T7': 0.10, 'T8': 0.10, 'T9': 0.08, 'T10': 0.06
            }


# ============================================================
# Level 5: 风控配置
# ============================================================

@dataclass
class RiskConfig:
    """风控配置"""
    stop_loss_pct: float = 0.02
    trailing_stop_pct: float = 0.015
    take_profit_pct: float = 0.05
    max_hold_minutes: int = 60
    
    def to_dict(self) -> Dict:
        return asdict(self)


# ============================================================
# 层级优化器
# ============================================================

class HierarchicalOptimizer:
    """层级细分调参优化器"""
    
    def __init__(self, config_path: str = None):
        if config_path is None:
            config_path = os.path.join(
                os.path.dirname(__file__), 
                '..', 'configs', 'module6_config.yaml'
            )
        
        with open(config_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f)
        
        self.db_config = self.config['database']
        
        # 各层级配置
        self.factors = {k: FactorConfig(**asdict(v)) for k, v in DEFAULT_FACTORS.items()}
        self.groups = {k: FactorGroup(v.name, v.factors, dict(v.weights), v.group_weight) 
                       for k, v in DEFAULT_GROUPS.items()}
        self.intervals = {k: IntervalConfig(**asdict(v)) for k, v in DEFAULT_INTERVALS.items()}
        self.composite = CompositeConfig()
        self.risk = RiskConfig()
        
        # 优化结果
        self.optimization_log = []
    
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
        """获取可用日期"""
        conn = self._get_connection()
        try:
            cur = conn.execute("""
                SELECT DISTINCT level1_date 
                FROM market_data 
                WHERE level3_type = 'L1' AND latest_price > 0
                ORDER BY level1_date
            """)
            return [row[0] for row in cur.fetchall()]
        finally:
            conn.close()
    
    def get_symbols_for_date(self, target_date: date) -> List[str]:
        """获取日期的标的"""
        conn = self._get_connection()
        try:
            cur = conn.execute("""
                SELECT DISTINCT level2_symbol 
                FROM market_data 
                WHERE level1_date = %s AND level3_type = 'L1' AND latest_price > 0
                ORDER BY level2_symbol
            """, (target_date,))
            return [row[0] for row in cur.fetchall()]
        finally:
            conn.close()
    
    def _load_data(self, target_date: date, symbol: str) -> pd.DataFrame:
        """加载市场数据
        
        优先使用 L2（更高频，供 T1/T2/T3），若无则回退 L1。
        不做重采样，保留逐笔（按 push_time 排序）。"""
        conn = self._get_connection()
        try:
            for level in ['L2', 'L1']:
                cur = conn.execute("""
                    SELECT push_time, latest_price, volume, turnover
                    FROM market_data
                    WHERE level1_date = %s AND level2_symbol = %s 
                        AND level3_type = %s AND latest_price > 0
                    ORDER BY push_time
                """, (target_date, symbol, level))
                rows = cur.fetchall()
                if rows:
                    break
            else:
                return pd.DataFrame()
            
            df = pd.DataFrame(rows, columns=['time', 'price', 'volume', 'turnover'])
            df['time'] = pd.to_datetime(df['time'])
            df['price'] = df['price'].astype(float)
            df['volume'] = df['volume'].astype(float)
            df['turnover'] = df['turnover'].astype(float)
            return df
        finally:
            conn.close()
    
    def _calculate_factors(self, data: pd.DataFrame) -> pd.DataFrame:
        """计算所有因子值"""
        if data.empty or len(data) < 10:
            return data
        
        df = data.copy()
        
        # 转换为float避免Decimal问题
        df['price'] = df['price'].astype(float)
        df['volume'] = df['volume'].astype(float)
        
        # 动量因子
        df['return_1m'] = df['price'].pct_change(periods=6)
        df['return_5m'] = df['price'].pct_change(periods=30)
        df['acceleration'] = df['return_1m'].diff()
        
        # 量能因子
        df['volume_ma'] = df['volume'].rolling(30).mean()
        df['volume_ratio'] = df['volume'] / df['volume_ma'].replace(0, 1)
        df['volume_surge'] = df['volume'] / df['volume'].rolling(10).mean().replace(0, 1)
        
        # 价格位置因子
        df['price_high'] = df['price'].rolling(60).max()
        df['price_low'] = df['price'].rolling(60).min()
        price_range = df['price_high'] - df['price_low']
        df['price_position'] = (df['price'] - df['price_low']) / price_range.replace(0, 1)
        df['high_break'] = (df['price'] >= df['price_high']).astype(float)

        # 趋势斜率因子（线性回归斜率/价格均值）
        def _slope(arr):
            x = np.arange(len(arr))
            slope = np.polyfit(x, arr, 1)[0] if len(arr) > 1 else 0.0
            denom = np.mean(arr) if np.mean(arr) != 0 else 1.0
            return slope / denom
        df['trend_slope'] = df['price'].rolling(30).apply(_slope, raw=True)
        
        return df.dropna()

    def _calculate_factors_on_window(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        针对滑窗数据重新计算因子，避免使用窗外信息。
        仅用价格/成交量可计算的因子（L2 可用）。
        """
        if data.empty:
            return data
        
        df = data.copy()
        df['price'] = df['price'].astype(float)
        df['volume'] = df['volume'].astype(float)
        
        # 动量
        df['return_1m'] = df['price'].pct_change(6)
        df['return_5m'] = df['price'].pct_change(30)
        df['acceleration'] = df['return_1m'].diff()
        
        # 量能
        df['volume_ma_30'] = df['volume'].rolling(30).mean()
        df['volume_ma_10'] = df['volume'].rolling(10).mean()
        df['volume_ratio'] = df['volume'] / df['volume_ma_30'].replace(0, 1)
        df['volume_surge'] = df['volume'] / df['volume_ma_10'].replace(0, 1)
        
        # 价格位置/突破
        df['price_high_30'] = df['price'].rolling(30).max()
        df['price_low_30'] = df['price'].rolling(30).min()
        price_range = df['price_high_30'] - df['price_low_30']
        df['price_position'] = (df['price'] - df['price_low_30']) / price_range.replace(0, 1)
        df['price_breakout'] = df['price'] / df['price_high_30'].replace(0, 1) - 1
        
        # 脉冲/衰竭
        df['pulse_intensity'] = df['return_1m'].abs() * df['volume_ratio'].replace([np.inf, -np.inf], 0)
        df['exhaustion_counter'] = -df['return_1m'].rolling(5).sum() * df['return_1m'].rolling(5).std()
        
        # 简单填充
        df = df.fillna(method='ffill').fillna(0)
        return df
    
    def _calculate_factor_score(self, row: pd.Series, factor_name: str, 
                                direction: str = 'buy') -> float:
        """计算单因子得分"""
        if factor_name not in self.factors:
            return 0.0
        
        factor = self.factors[factor_name]
        value = row.get(factor_name, 0)
        
        if pd.isna(value):
            return 0.0
        
        value = to_float(value)
        
        if direction == 'buy':
            threshold = factor.buy_threshold
            # 超过阈值得分为正，越高越好
            if value >= threshold:
                score = min(100, 50 + (value - threshold) / max(abs(threshold), 0.001) * 50)
            else:
                score = max(0, 50 * value / max(abs(threshold), 0.001))
        else:
            threshold = factor.sell_threshold
            # 低于阈值得分为正
            if value <= threshold:
                score = min(100, 50 + (threshold - value) / max(abs(threshold), 0.001) * 50)
            else:
                score = max(0, 50 * (1 - value / max(abs(threshold), 0.001)))
        
        return float(score)
    
    def _calculate_group_score(self, row: pd.Series, group_name: str,
                               direction: str = 'buy',
                               allowed_factors: Optional[set] = None) -> float:
        """计算因子组得分"""
        if group_name not in self.groups:
            return 0.0
        
        group = self.groups[group_name]
        total_score = 0.0
        total_weight = 0.0
        
        for factor_name in group.factors:
            if allowed_factors is not None and factor_name not in allowed_factors:
                continue
            weight = group.weights.get(factor_name, 1.0 / len(group.factors))
            score = self._calculate_factor_score(row, factor_name, direction)
            total_score += score * weight
            total_weight += weight
        
        return total_score / max(total_weight, 0.001)
    
    def _calculate_interval_signal(self, data: pd.DataFrame, 
                                   interval_name: str) -> Tuple[float, float]:
        """
        计算单区间买卖信号
        
        Returns:
            (buy_score, sell_score)
        """
        if data.empty:
            return 0.0, 0.0
        
        if interval_name not in self.intervals:
            return 0.0, 0.0
        
        interval = self.intervals[interval_name]
        allowed_factors = ALLOWED_FACTORS_PER_INTERVAL.get(interval_name)
        
        # 取最后一行计算
        row = data.iloc[-1]
        
        buy_score = 0.0
        sell_score = 0.0
        
        for group_name, weight in interval.group_weights.items():
            buy_score += self._calculate_group_score(row, group_name, 'buy', allowed_factors) * weight
            sell_score += self._calculate_group_score(row, group_name, 'sell', allowed_factors) * weight
        
        return buy_score, sell_score
    
    def _simulate_trading(self, data: pd.DataFrame) -> Dict:
        """模拟交易"""
        if data.empty or len(data) < 30:
            return {'return': 0, 'trades': 0, 'wins': 0}
        
        # 计算因子（全局，用于非窗口模式的回退）
        df = self._calculate_factors(data)
        
        if df.empty:
            return {'return': 0, 'trades': 0, 'wins': 0}
        
        # 使用时间索引，方便按区间时长切片
        if 'time' in df.columns:
            df = df.set_index('time').sort_index()
        
        position = 0
        entry_price = 0
        peak_price = 0
        cash = 100000
        trades = []
        
        for i in range(30, len(df)):
            row = df.iloc[i]
            price = to_float(row['price'])
            current_time = df.index[i]
            
            # 计算综合信号
            buy_scores = []
            sell_scores = []
            
            for interval_name, interval in self.intervals.items():
                # 按时间窗口切片，使用最近 duration_sec 的数据
                window_start = current_time - timedelta(seconds=interval.duration_sec)
                window_raw = data.set_index('time').sort_index().loc[window_start:current_time]
                
                if window_raw.empty:
                    buy_s = sell_s = 0.0
                else:
                    # 在滑窗内重新计算因子，避免使用窗外信息
                    window_factored = self._calculate_factors_on_window(window_raw.reset_index())
                    buy_s, sell_s = self._calculate_interval_signal(window_factored, interval_name)
                
                weight = self.composite.interval_weights.get(interval_name, 0.1)
                buy_scores.append((buy_s, weight, interval))
                sell_scores.append((sell_s, weight, interval))
            
            # 加权买入得分
            total_buy = sum(s * w for s, w, _ in buy_scores)
            buy_count = sum(1 for s, _, interval in buy_scores if s >= interval.buy_score_threshold)
            
            # 加权卖出得分
            total_sell = sum(s * w for s, w, _ in sell_scores)
            sell_count = sum(1 for s, _, interval in sell_scores if s >= interval.sell_score_threshold)
            
            if position == 0:
                # 买入条件
                if (total_buy >= self.composite.min_buy_total_score and 
                    buy_count >= self.composite.min_buy_intervals):
                    position = cash / price
                    entry_price = price
                    peak_price = price
                    cash = 0
            else:
                # 更新峰值
                if price > peak_price:
                    peak_price = price
                
                # 风控检查
                loss_from_entry = (price - entry_price) / entry_price
                loss_from_peak = (price - peak_price) / peak_price
                
                should_sell = False
                reason = ""
                
                # 止损
                if loss_from_entry < -self.risk.stop_loss_pct:
                    should_sell = True
                    reason = "stop_loss"
                
                # 追踪止损
                elif loss_from_peak < -self.risk.trailing_stop_pct:
                    should_sell = True
                    reason = "trailing_stop"
                
                # 止盈
                elif loss_from_entry > self.risk.take_profit_pct:
                    should_sell = True
                    reason = "take_profit"
                
                # 信号卖出
                elif (total_sell >= self.composite.min_sell_total_score and
                      sell_count >= self.composite.min_sell_intervals):
                    should_sell = True
                    reason = "signal"
                
                if should_sell:
                    pnl = (price - entry_price) / entry_price
                    trades.append({'pnl': pnl, 'reason': reason})
                    cash = position * price
                    position = 0
        
        # 强制平仓
        if position > 0:
            price = to_float(df['price'].iloc[-1])
            pnl = (price - entry_price) / entry_price
            trades.append({'pnl': pnl, 'reason': 'close'})
            cash = position * price
        
        total_return = (cash - 100000) / 100000
        wins = sum(1 for t in trades if t['pnl'] > 0)
        
        return {
            'return': float(total_return),
            'trades': len(trades),
            'wins': wins
        }
    
    def _evaluate_on_dates(self, dates: List[date], max_symbols: int = 3) -> Dict:
        """在多个日期上评估"""
        total_return = 0.0
        total_trades = 0
        total_wins = 0
        return_list = []
        
        for target_date in dates:
            symbols = self.get_symbols_for_date(target_date)[:max_symbols]
            
            for symbol in symbols:
                try:
                    data = self._load_data(target_date, symbol)
                    result = self._simulate_trading(data)
                    total_return += result['return']
                    total_trades += result['trades']
                    total_wins += result['wins']
                    return_list.append(result['return'])
                except Exception as e:
                    logger.warning(f"Evaluate {symbol} on {target_date} failed: {e}")
        
        win_rate = total_wins / max(total_trades, 1)
        return_vol = float(np.std(return_list)) if return_list else 0.0
        
        # 简易回撤与连亏评估（基于逐标的收益序列）
        equity = 1.0
        peak = 1.0
        max_dd = 0.0
        loss_streak = 0
        max_loss_streak = 0
        for r in return_list:
            equity *= (1 + r)
            peak = max(peak, equity)
            if peak > 0:
                max_dd = max(max_dd, (peak - equity) / peak)
            if r < 0:
                loss_streak += 1
                max_loss_streak = max(max_loss_streak, loss_streak)
            else:
                loss_streak = 0
        
        # 调整评分：收益/胜率为主，轻微奖励交易次数，惩罚高频、波动和连亏
        trade_bonus = min(total_trades, 40) * 0.015
        high_freq_penalty = max(0, total_trades - 70) * 0.025
        stability_penalty = return_vol * 40
        drawdown_penalty = max_dd * 60
        loss_streak_penalty = max_loss_streak * 1.5
        
        score = (
            total_return * 170
            + win_rate * 80
            + trade_bonus
            - high_freq_penalty
            - stability_penalty
            - drawdown_penalty
            - loss_streak_penalty
        )
        
        return {
            'total_return': total_return,
            'trade_count': total_trades,
            'win_rate': win_rate,
            'score': score,
            'return_vol': return_vol,
            'max_drawdown': max_dd,
            'max_loss_streak': max_loss_streak
        }
    
    # ============================================================
    # Level 1: 单因子优化
    # ============================================================
    
    def optimize_level1_factors(self, dates: List[date]) -> Dict:
        """Level 1: 优化单因子参数"""
        print("\n" + "=" * 60)
        print("LEVEL 1: Single Factor Optimization")
        print("=" * 60)
        
        # 因子阈值搜索空间
        factor_grids = {
            'return_1m': {'buy_threshold': [0.0002, 0.0005, 0.001, 0.002, 0.003, 0.005]},
            'return_5m': {'buy_threshold': [0.0015, 0.0025, 0.0035, 0.005, 0.008, 0.01]},
            'acceleration': {'buy_threshold': [5e-5, 1e-4, 2e-4, 3e-4]},
            'trend_slope': {'buy_threshold': [0.0001, 0.0002, 0.0003, 0.0005, 0.001]},
            'volume_ratio': {'buy_threshold': [0.8, 1.0, 1.2, 1.5, 2.0, 2.5]},
            'volume_surge': {'buy_threshold': [1.0, 1.2, 1.5, 2.0, 3.0]},
            'price_position': {'buy_threshold': [0.6, 0.65, 0.7, 0.75, 0.8]},
        }
        
        best_factors = {}
        
        for factor_name, grid in factor_grids.items():
            print(f"\nOptimizing {factor_name}...")
            
            best_score = float('-inf')
            best_threshold = self.factors[factor_name].buy_threshold
            
            for threshold in grid['buy_threshold']:
                # 临时设置阈值
                self.factors[factor_name].buy_threshold = threshold
                
                # 评估
                metrics = self._evaluate_on_dates(dates[:3], max_symbols=2)
                
                if metrics['score'] > best_score:
                    best_score = metrics['score']
                    best_threshold = threshold
                
                print(f"  {factor_name} threshold={threshold:.4f}: score={metrics['score']:.2f}")
            
            # 保存最佳
            self.factors[factor_name].buy_threshold = best_threshold
            best_factors[factor_name] = {
                'threshold': best_threshold,
                'score': best_score
            }
            print(f"  Best: threshold={best_threshold:.4f}, score={best_score:.2f}")
        
        # 保存结果
        result = {
            'level': 1,
            'optimized_at': datetime.now().isoformat(),
            'factors': best_factors
        }
        
        self._save_level_result(1, result)
        return result
    
    # ============================================================
    # Level 2: 因子组合优化
    # ============================================================
    
    def optimize_level2_groups(self, dates: List[date]) -> Dict:
        """Level 2: 优化因子组合权重"""
        print("\n" + "=" * 60)
        print("LEVEL 2: Factor Group Optimization")
        print("=" * 60)
        
        # 组权重搜索空间
        weight_options = [
            {'momentum': 0.5, 'volume': 0.3, 'price': 0.2},
            {'momentum': 0.4, 'volume': 0.4, 'price': 0.2},
            {'momentum': 0.4, 'volume': 0.35, 'price': 0.25},
            {'momentum': 0.35, 'volume': 0.45, 'price': 0.2},
            {'momentum': 0.3, 'volume': 0.5, 'price': 0.2},
        ]
        
        best_score = float('-inf')
        best_weights = weight_options[0]
        
        for weights in weight_options:
            # 设置组权重
            for group_name, weight in weights.items():
                if group_name in self.groups:
                    self.groups[group_name].group_weight = weight
            
            # 更新区间配置
            for interval in self.intervals.values():
                interval.group_weights = weights
            
            # 评估
            metrics = self._evaluate_on_dates(dates[:3], max_symbols=2)
            
            print(f"  Weights {weights}: score={metrics['score']:.2f}, ret={metrics['total_return']*100:.2f}%")
            
            if metrics['score'] > best_score:
                best_score = metrics['score']
                best_weights = weights
        
        # 保存最佳
        for group_name, weight in best_weights.items():
            if group_name in self.groups:
                self.groups[group_name].group_weight = weight
        for interval in self.intervals.values():
            interval.group_weights = best_weights
        
        print(f"\nBest group weights: {best_weights}")
        print(f"Score: {best_score:.2f}")
        
        result = {
            'level': 2,
            'optimized_at': datetime.now().isoformat(),
            'group_weights': best_weights,
            'score': best_score
        }
        
        self._save_level_result(2, result)
        return result
    
    # ============================================================
    # Level 3: 单区间优化
    # ============================================================
    
    def optimize_level3_intervals(self, dates: List[date]) -> Dict:
        """Level 3: 优化单区间信号参数"""
        print("\n" + "=" * 60)
        print("LEVEL 3: Interval Signal Optimization")
        print("=" * 60)
        
        # 区间买入阈值搜索
        threshold_options = [15, 20, 25, 30, 35, 40, 45, 50]
        
        best_results = {}
        
        for interval_name in ['T1', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'T8', 'T9', 'T10']:
            print(f"\nOptimizing {interval_name}...")
            
            best_score = float('-inf')
            best_threshold = 60
            
            for threshold in threshold_options:
                self.intervals[interval_name].buy_score_threshold = threshold
                
                metrics = self._evaluate_on_dates(dates[:2], max_symbols=2)
                
                if metrics['score'] > best_score:
                    best_score = metrics['score']
                    best_threshold = threshold
            
            self.intervals[interval_name].buy_score_threshold = best_threshold
            best_results[interval_name] = {
                'buy_threshold': best_threshold,
                'score': best_score
            }
            print(f"  {interval_name}: threshold={best_threshold}, score={best_score:.2f}")
        
        result = {
            'level': 3,
            'optimized_at': datetime.now().isoformat(),
            'intervals': best_results
        }
        
        self._save_level_result(3, result)
        return result
    
    # ============================================================
    # Level 4: 区间组合优化
    # ============================================================
    
    def optimize_level4_composite(self, dates: List[date]) -> Dict:
        """Level 4: 优化区间组合"""
        print("\n" + "=" * 60)
        print("LEVEL 4: Composite Optimization")
        print("=" * 60)
        
        # 搜索空间
        buy_interval_options = [1, 2, 3]
        buy_score_options = [20, 30, 40, 50]
        
        best_score = float('-inf')
        best_params = {}
        
        for min_intervals in buy_interval_options:
            for min_score in buy_score_options:
                self.composite.min_buy_intervals = min_intervals
                self.composite.min_buy_total_score = min_score
                
                metrics = self._evaluate_on_dates(dates[:3], max_symbols=2)
                
                if metrics['score'] > best_score:
                    best_score = metrics['score']
                    best_params = {
                        'min_buy_intervals': min_intervals,
                        'min_buy_total_score': min_score
                    }
        
        print(f"Best: {best_params}, score={best_score:.2f}")
        
        # 应用最佳参数
        self.composite.min_buy_intervals = best_params['min_buy_intervals']
        self.composite.min_buy_total_score = best_params['min_buy_total_score']
        
        result = {
            'level': 4,
            'optimized_at': datetime.now().isoformat(),
            'composite_params': best_params,
            'score': best_score
        }
        
        self._save_level_result(4, result)
        return result
    
    # ============================================================
    # Level 5: 风控优化
    # ============================================================
    
    def optimize_level5_risk(self, dates: List[date]) -> Dict:
        """Level 5: 优化风控参数"""
        print("\n" + "=" * 60)
        print("LEVEL 5: Risk Control Optimization")
        print("=" * 60)
        
        # 搜索空间
        stop_loss_options = [0.015, 0.02, 0.025, 0.03]
        trailing_options = [0.01, 0.015, 0.02]
        profit_options = [0.03, 0.05, 0.08]
        
        best_score = float('-inf')
        best_params = {}
        
        for sl in stop_loss_options:
            for ts in trailing_options:
                for tp in profit_options:
                    self.risk.stop_loss_pct = sl
                    self.risk.trailing_stop_pct = ts
                    self.risk.take_profit_pct = tp
                    
                    metrics = self._evaluate_on_dates(dates[:3], max_symbols=2)
                    
                    if metrics['score'] > best_score:
                        best_score = metrics['score']
                        best_params = {
                            'stop_loss_pct': sl,
                            'trailing_stop_pct': ts,
                            'take_profit_pct': tp
                        }
        
        print(f"Best risk params: {best_params}")
        print(f"Score: {best_score:.2f}")
        
        # 应用
        self.risk.stop_loss_pct = best_params['stop_loss_pct']
        self.risk.trailing_stop_pct = best_params['trailing_stop_pct']
        self.risk.take_profit_pct = best_params['take_profit_pct']
        
        result = {
            'level': 5,
            'optimized_at': datetime.now().isoformat(),
            'risk_params': best_params,
            'score': best_score
        }
        
        self._save_level_result(5, result)
        return result
    
    # ============================================================
    # Level 6: 全量验证
    # ============================================================
    
    def validate_level6(self, dates: List[date]) -> Dict:
        """Level 6: 全量验证"""
        print("\n" + "=" * 60)
        print("LEVEL 6: Full Validation")
        print("=" * 60)
        
        # 在所有日期上验证
        metrics = self._evaluate_on_dates(dates, max_symbols=5)
        
        print(f"Full validation results:")
        print(f"  Total return: {metrics['total_return']*100:.2f}%")
        print(f"  Trade count: {metrics['trade_count']}")
        print(f"  Win rate: {metrics['win_rate']*100:.1f}%")
        print(f"  Score: {metrics['score']:.2f}")
        
        result = {
            'level': 6,
            'validated_at': datetime.now().isoformat(),
            'metrics': metrics,
            'final_config': self._export_config()
        }
        
        self._save_level_result(6, result)
        self._save_final_config()
        
        return result
    
    def _save_level_result(self, level: int, result: Dict):
        """保存层级结果"""
        filepath = REPORTS_DIR / f'level{level}_result.json'
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2, ensure_ascii=False, default=str)
        print(f"Saved: {filepath}")
    
    def _export_config(self) -> Dict:
        """导出当前配置"""
        return {
            'factors': {k: v.to_dict() for k, v in self.factors.items()},
            'groups': {k: {'name': v.name, 'factors': v.factors, 
                          'weights': v.weights, 'group_weight': v.group_weight}
                      for k, v in self.groups.items()},
            'composite': asdict(self.composite),
            'risk': self.risk.to_dict()
        }
    
    def _save_final_config(self):
        """保存最终配置"""
        config = self._export_config()
        filepath = REPORTS_DIR / 'final_optimized_config.json'
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        print(f"Final config saved: {filepath}")
    
    def run_full_optimization(self):
        """运行完整层级优化"""
        print("=" * 60)
        print("HIERARCHICAL OPTIMIZATION PIPELINE")
        print("=" * 60)
        
        dates = self.get_available_dates()
        print(f"Available dates: {len(dates)}")
        
        if len(dates) < 3:
            print("Not enough data!")
            return
        
        # 使用全量+分段日期：降低只看近10天的偏差
        opt_dates = dates
        mid_idx = max(1, len(dates) // 2)
        early_dates = dates[:mid_idx]
        recent_dates = dates[-max(10, len(dates) // 3):]
        print(f"Optimization dates (full): {len(opt_dates)}")
        print(f"Early segment: {len(early_dates)} dates, Recent segment: {len(recent_dates)} dates")
        
        # 逐层优化：底层用全量，组合/风控偏重近期，验证用全量
        self.optimize_level1_factors(opt_dates)
        self.optimize_level2_groups(opt_dates)
        self.optimize_level3_intervals(opt_dates)
        self.optimize_level4_composite(recent_dates)
        self.optimize_level5_risk(recent_dates)
        self.validate_level6(opt_dates)
        
        print("\n" + "=" * 60)
        print("OPTIMIZATION COMPLETE!")
        print("=" * 60)
        print(f"Results saved to: {REPORTS_DIR}")


if __name__ == '__main__':
    optimizer = HierarchicalOptimizer()
    optimizer.run_full_optimization()

