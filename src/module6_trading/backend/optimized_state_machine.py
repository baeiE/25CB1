#!/usr/bin/env python
# coding: utf-8
"""
优化型状态机 - 整合L1/L2/L10三种数据类型
每个区间使用最适合的数据源
"""

import logging
import psycopg2
import pandas as pd
import numpy as np
import math
import json
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Any
import yaml
from .l2_factor_engine import L2FactorEngine
from .l10_factor_engine import L10FactorEngine
from .l1_factor_engine import L1FactorEngine

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def _json_safe(obj):
    """将包含datetime/Timestamp的结构转换为可JSON序列化的结构。"""
    if obj is None:
        return None
    # pandas Timestamp / datetime
    if hasattr(obj, "isoformat") and callable(getattr(obj, "isoformat")):
        try:
            return obj.isoformat(sep=' ', timespec='seconds')
        except TypeError:
            return obj.isoformat()
    if isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    return str(obj)

def _normalize_db_config(db_config: dict) -> dict:
    """psycopg2.connect(**kwargs) 不允许同时传 database 与 dbname。"""
    cfg = dict(db_config or {})
    if 'database' in cfg and 'dbname' in cfg:
        # 优先保留 database（与本项目其它模块一致）
        cfg.pop('dbname', None)
    return cfg


@dataclass
class Position:
    symbol: str
    buy_price: float
    buy_time: datetime
    quantity: int
    peak_price: float = 0.0


@dataclass
class TradeRecord:
    symbol: str
    buy_price: float
    buy_time: str
    sell_price: float
    sell_time: str
    return_pct: float
    sell_reason: str


class OptimizedStateMachine:
    """
    优化型状态机
    
    数据分配策略：
    - T1(20秒), T2(40秒): L2逐笔成交 - 检测大单、成交速度
    - T3(2分钟), T4(5分钟): L10十档挂单 - 检测挂单压力
    - T5(8分钟), T6(15分钟): L1基础行情 - 检测趋势
    """
    
    INTERVALS = {
        'T1': {'seconds': 20, 'weight': 0.20, 'data_source': 'L2'},
        'T2': {'seconds': 40, 'weight': 0.20, 'data_source': 'L2'},
        'T3': {'seconds': 120, 'weight': 0.20, 'data_source': 'L10'},
        'T4': {'seconds': 300, 'weight': 0.15, 'data_source': 'L10'},
        'T5': {'seconds': 480, 'weight': 0.15, 'data_source': 'L1'},
        'T6': {'seconds': 900, 'weight': 0.10, 'data_source': 'L1'},
    }
    
    def __init__(self, db_config: dict, params: dict = None):
        self.db_config = db_config
        
        # 可调参数
        self.params = params or {
            'min_confirm_intervals': 3,     # 买入最少确认区间数
            'buy_gain_threshold': 1.0,      # 买入涨幅阈值%
            'buy_volume_threshold': 1.5,    # 买入量比阈值
            'sell_gain_threshold': -0.5,    # 卖出跌幅阈值%
            'min_sell_intervals': 3,        # 卖出最少确认区间数（默认3，T1-only可设1）
            'use_fixed_profit_target': False,  # 是否使用固定止盈
            'profit_target': 5.0,           # 固定止盈%
            'fixed_stop_loss': -2.5,        # 固定止损%
            'trailing_stop_pct': 2.0,       # 移动止盈回落%
            'max_hold_seconds': 900,        # 最大持仓时间
        }
        
        self.position: Optional[Position] = None
        self.trades: List[TradeRecord] = []
        self.cash = 100000.0
        
    def _get_connection(self):
        return psycopg2.connect(**_normalize_db_config(self.db_config))
    
    def calculate_l2_metrics(self, df: pd.DataFrame, seconds: int) -> Dict:
        """L2逐笔成交数据指标 - 用于短区间"""
        if df.empty or len(df) < 5:
            return {}
        
        latest_time = df['time'].max()
        start_time = latest_time - timedelta(seconds=seconds)
        interval_df = df[df['time'] >= start_time]
        
        if len(interval_df) < 3:
            return {}
        
        prices = interval_df['price'].values
        volumes = interval_df['volume'].values
        amounts = prices * volumes
        
        # 基础指标
        gain_pct = (prices[-1] - prices[0]) / prices[0] * 100 if prices[0] > 0 else 0
        
        # 量比
        total_volume = volumes.sum()
        avg_volume = df['volume'].mean() if len(df) > 0 else 1
        volume_ratio = total_volume / (avg_volume * len(interval_df)) if avg_volume > 0 else 1
        
        # 大单检测（金额>3万）
        big_threshold = 30000
        big_trades = amounts[amounts > big_threshold]
        big_trade_ratio = big_trades.sum() / amounts.sum() if amounts.sum() > 0 else 0
        
        # 成交速度
        trade_speed = len(interval_df) / seconds * 10  # 每10秒笔数
        
        # 主买主卖（简单估计：价格上涨时的成交量为主买）
        price_up = np.diff(prices) > 0
        buy_volume = volumes[1:][price_up].sum() if len(price_up) > 0 else 0
        sell_volume = volumes[1:][~price_up].sum() if len(price_up) > 0 else 0
        buy_sell_ratio = buy_volume / sell_volume if sell_volume > 0 else 2
        
        # 连续上涨
        consecutive_up = 0
        for i in range(len(prices) - 1, 0, -1):
            if prices[i] >= prices[i-1]:
                consecutive_up += 1
            else:
                break
        
        return {
            'gain_pct': gain_pct,
            'volume_ratio': volume_ratio,
            'big_trade_ratio': big_trade_ratio,
            'trade_speed': trade_speed,
            'buy_sell_ratio': buy_sell_ratio,
            'consecutive_up': consecutive_up,
            'current_price': prices[-1],
            'signal_strength': gain_pct * volume_ratio * (1 + big_trade_ratio),
        }
    
    def calculate_l10_metrics(self, order_book: Dict, price_df: pd.DataFrame, seconds: int) -> Dict:
        """L10十档挂单数据指标 - 用于中区间"""
        if not order_book and price_df.empty:
            return {}
        
        # 从价格数据计算基础指标
        if not price_df.empty:
            latest_time = price_df['time'].max()
            start_time = latest_time - timedelta(seconds=seconds)
            interval_df = price_df[price_df['time'] >= start_time]
            
            if len(interval_df) >= 2:
                prices = interval_df['price'].values
                gain_pct = (prices[-1] - prices[0]) / prices[0] * 100
                current_price = prices[-1]
                volume_ratio = interval_df['volume'].sum() / max(1, price_df['volume'].mean() * len(interval_df))
            else:
                gain_pct = 0
                current_price = price_df['price'].iloc[-1] if not price_df.empty else 0
                volume_ratio = 1
        else:
            gain_pct = 0
            current_price = 0
            volume_ratio = 1
        
        # 挂单分析
        order_imbalance = 0
        big_bid_count = 0
        big_ask_count = 0
        
        if order_book:
            bid_total = order_book.get('bid_total', 0)
            ask_total = order_book.get('ask_total', 0)
            total = bid_total + ask_total
            order_imbalance = (bid_total - ask_total) / total if total > 0 else 0
            big_bid_count = order_book.get('big_bid_count', 0)
            big_ask_count = order_book.get('big_ask_count', 0)
        
        return {
            'gain_pct': gain_pct,
            'volume_ratio': volume_ratio,
            'order_imbalance': order_imbalance,
            'big_bid_count': big_bid_count,
            'big_ask_count': big_ask_count,
            'current_price': current_price,
            'signal_strength': gain_pct * (1 + order_imbalance) * volume_ratio,
        }
    
    def calculate_l1_metrics(self, df: pd.DataFrame, seconds: int) -> Dict:
        """L1基础行情数据指标 - 用于长区间"""
        if df.empty or len(df) < 2:
            return {}
        
        latest_time = df['time'].max()
        start_time = latest_time - timedelta(seconds=seconds)
        interval_df = df[df['time'] >= start_time]
        
        if len(interval_df) < 2:
            return {}
        
        prices = interval_df['price'].values
        volumes = interval_df['volume'].values if 'volume' in interval_df.columns else np.ones(len(prices))
        
        # 趋势指标
        gain_pct = (prices[-1] - prices[0]) / prices[0] * 100 if prices[0] > 0 else 0
        
        # 高低点
        high_price = prices.max()
        low_price = prices.min()
        price_position = (prices[-1] - low_price) / (high_price - low_price) if high_price > low_price else 0.5
        
        # 波动率
        volatility = prices.std() / prices.mean() * 100 if prices.mean() > 0 else 0
        
        # 量比
        volume_ratio = volumes.sum() / max(1, df['volume'].mean() * len(interval_df)) if 'volume' in df.columns else 1
        
        # MA趋势
        if len(prices) >= 10:
            ma5 = prices[-5:].mean()
            ma10 = prices[-10:].mean()
            ma_trend = (ma5 - ma10) / ma10 * 100 if ma10 > 0 else 0
        else:
            ma_trend = 0
        
        return {
            'gain_pct': gain_pct,
            'volume_ratio': volume_ratio,
            'price_position': price_position,
            'volatility': volatility,
            'ma_trend': ma_trend,
            'current_price': prices[-1],
            'signal_strength': gain_pct * volume_ratio,
        }
    
    def calculate_buy_signal(self, metrics: Dict[str, Dict]) -> Tuple[bool, float, str]:
        """计算买入信号 - 多区间确认"""
        if not metrics:
            return False, 0, "无数据"
        
        reasons = []
        score = 0
        confirmed_intervals = 0
        
        # 检查每个区间
        for interval, m in metrics.items():
            if not m:
                continue
            
            gain = m.get('gain_pct', 0)
            vol_ratio = m.get('volume_ratio', 1)
            
            # 区间确认条件
            if gain >= self.params['buy_gain_threshold'] and vol_ratio >= self.params['buy_volume_threshold']:
                confirmed_intervals += 1
                score += self.INTERVALS[interval]['weight'] * 100
                reasons.append(f"{interval}确认(+{gain:.1f}%,量{vol_ratio:.1f})")
            elif gain >= self.params['buy_gain_threshold'] * 0.5:
                score += self.INTERVALS[interval]['weight'] * 30
        
        # L2特有信号
        t1 = metrics.get('T1', {})
        t2 = metrics.get('T2', {})
        
        if t1.get('big_trade_ratio', 0) > 0.3:
            score += 10
            reasons.append("大单活跃")
        
        if t1.get('buy_sell_ratio', 1) > 1.5:
            score += 10
            reasons.append("主买强势")
        
        # L10特有信号
        t3 = metrics.get('T3', {})
        if t3.get('order_imbalance', 0) > 0.2:
            score += 10
            reasons.append("买盘压力")
        
        # 判断是否触发买入
        should_buy = confirmed_intervals >= self.params['min_confirm_intervals']
        
        return should_buy, score, "; ".join(reasons) if reasons else "无信号"
    
    def calculate_sell_signal(self, metrics: Dict[str, Dict], position: Position, current_time: datetime) -> Tuple[bool, str]:
        """计算卖出信号 - 多区间确认"""
        if not metrics or not position:
            return False, "无持仓"
        
        current_price = 0
        for m in metrics.values():
            if m and m.get('current_price', 0) > 0:
                current_price = m['current_price']
                break
        
        if current_price <= 0:
            return False, "无价格"
        
        # 收益计算
        return_pct = (current_price - position.buy_price) / position.buy_price * 100
        
        # 更新峰值
        if current_price > position.peak_price:
            position.peak_price = current_price
        
        from_peak = (current_price - position.peak_price) / position.peak_price * 100 if position.peak_price > 0 else 0
        
        reasons = []
        
        # 1. 固定止损（必须）
        if return_pct <= self.params['fixed_stop_loss']:
            return True, f"止损({return_pct:.2f}%)"
        
        # 2. 固定止盈（可选）
        if self.params['use_fixed_profit_target'] and return_pct >= self.params['profit_target']:
            return True, f"止盈({return_pct:.2f}%)"
        
        # 3. 移动止盈
        if return_pct > 1.0 and from_peak <= -self.params['trailing_stop_pct']:
            return True, f"移动止盈(从峰值-{abs(from_peak):.1f}%,盈利{return_pct:.1f}%)"
        
        # 4. 多区间卖出信号
        sell_intervals = 0
        for interval, m in metrics.items():
            if not m:
                continue
            gain = m.get('gain_pct', 0)
            if gain <= self.params['sell_gain_threshold']:
                sell_intervals += 1
                reasons.append(f"{interval}跌{gain:.1f}%")
        
        # 至少N个区间确认下跌才卖出（默认3；T1-only可降到1）
        min_sell_intervals = int(self.params.get('min_sell_intervals', 3) or 3)
        if sell_intervals >= min_sell_intervals:
            return True, f"多区间下跌({sell_intervals}个): " + "; ".join(reasons[:3])
        
        # 5. L2主卖信号
        t1 = metrics.get('T1', {})
        t2 = metrics.get('T2', {})
        if t1.get('buy_sell_ratio', 1) < 0.5 and t2.get('buy_sell_ratio', 1) < 0.5:
            if return_pct > 0:  # 有盈利时才根据主卖卖出
                return True, f"主卖压力(盈利{return_pct:.1f}%)"
        
        # 6. L10卖盘压力
        t3 = metrics.get('T3', {})
        if t3.get('order_imbalance', 0) < -0.3:
            if return_pct > 0:
                return True, f"卖盘压力(盈利{return_pct:.1f}%)"
        
        # 7. 持仓超时
        hold_seconds = (current_time - position.buy_time).total_seconds()
        if hold_seconds > self.params['max_hold_seconds']:
            return True, f"超时({int(hold_seconds)}秒,收益{return_pct:.1f}%)"
        
        return False, "继续持有"


class DataLoader:
    """数据加载器 - 分类型加载"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
    
    def _get_connection(self):
        return psycopg2.connect(**_normalize_db_config(self.db_config))
    
    def load_price_data(self, symbol: str, date: str) -> pd.DataFrame:
        """加载价格数据（L1+L2合并）"""
        conn = self._get_connection()
        try:
            df = pd.read_sql(f'''
                SELECT 
                    COALESCE(push_time, trade_time) as time,
                    COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                    COALESCE(volume, trade_quantity, 1) as volume,
                    level3_type as data_type
                FROM market_data
                WHERE level2_symbol = %s AND level1_date = %s
                  AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                ORDER BY COALESCE(push_time, trade_time)
            ''', conn, params=(symbol, date))
            
            if not df.empty:
                df['time'] = pd.to_datetime(df['time'])
            return df
        finally:
            conn.close()
    
    def load_order_book(self, symbol: str, date: str) -> Dict:
        """加载十档挂单数据"""
        conn = self._get_connection()
        try:
            with conn.cursor() as cur:
                # 获取最新挂单
                cur.execute('''
                    SELECT side, SUM(quantity) as total_qty, 
                           SUM(CASE WHEN quantity > 10000 THEN 1 ELSE 0 END) as big_count
                    FROM order_book_detail
                    WHERE level2_symbol = %s AND level1_date = %s
                      AND level4_seq = (
                          SELECT MAX(level4_seq) FROM order_book_detail
                          WHERE level2_symbol = %s AND level1_date = %s
                      )
                    GROUP BY side
                ''', (symbol, date, symbol, date))
                
                result = {'bid_total': 0, 'ask_total': 0, 'big_bid_count': 0, 'big_ask_count': 0}
                for row in cur.fetchall():
                    if row[0] == 'BID':
                        result['bid_total'] = row[1]
                        result['big_bid_count'] = row[2]
                    else:
                        result['ask_total'] = row[1]
                        result['big_ask_count'] = row[2]
                
                return result
        except:
            return {}
        finally:
            conn.close()

    def load_l1_series(self, symbol: str, date: str) -> pd.DataFrame:
        """加载L1聚合序列（time, price, volume）"""
        conn = self._get_connection()
        try:
            df = pd.read_sql(
                """
                SELECT push_time as time,
                       COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                       COALESCE(volume, trade_quantity, 0) as volume
                FROM market_data
                WHERE level2_symbol = %s AND level1_date = %s AND level3_type = 'L1'
                  AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                ORDER BY push_time
                """,
                conn,
                params=(symbol, date)
            )
            if not df.empty:
                df['time'] = pd.to_datetime(df['time'])
            return df
        finally:
            conn.close()

    def load_l2_series(self, symbol: str, date: str) -> pd.DataFrame:
        """加载L2逐笔成交序列（time, price, volume）"""
        conn = self._get_connection()
        try:
            df = pd.read_sql(
                """
                SELECT trade_time as time,
                       trade_price as price,
                       trade_quantity as volume,
                       trade_id
                FROM market_data
                WHERE level2_symbol = %s AND level1_date = %s AND level3_type = 'L2'
                  AND trade_price > 0
                ORDER BY trade_time, level4_seq
                """,
                conn,
                params=(symbol, date)
            )
            if not df.empty:
                df['time'] = pd.to_datetime(df['time'])
            return df
        finally:
            conn.close()

    def load_l10_series(self, symbol: str, date: str) -> pd.DataFrame:
        """加载L10盘口序列（宽表：time, bid1_quantity, ask1_quantity, bid_total, ask_total）"""
        conn = self._get_connection()
        try:
            df = pd.read_sql(
                """
                SELECT m.push_time as time,
                       SUM(CASE WHEN o.side='BID' AND o.level5_position=1 THEN o.quantity ELSE 0 END) as bid1_quantity,
                       SUM(CASE WHEN o.side='ASK' AND o.level5_position=1 THEN o.quantity ELSE 0 END) as ask1_quantity,
                       SUM(CASE WHEN o.side='BID' THEN o.quantity ELSE 0 END) as bid_total,
                       SUM(CASE WHEN o.side='ASK' THEN o.quantity ELSE 0 END) as ask_total
                FROM market_data m
                JOIN order_book_detail o ON
                    m.level1_date=o.level1_date AND
                    m.level2_symbol=o.level2_symbol AND
                    m.level3_type=o.level3_type AND
                    m.level4_seq=o.level4_seq
                WHERE m.level2_symbol=%s AND m.level1_date=%s AND m.level3_type='L10'
                GROUP BY m.push_time, m.level4_seq
                ORDER BY m.push_time, m.level4_seq
                """,
                conn,
                params=(symbol, date)
            )
            if not df.empty:
                df['time'] = pd.to_datetime(df['time'])
            return df
        finally:
            conn.close()


def run_backtest_with_params(db_config: dict, params: dict, dates: List[str]) -> Dict:
    """用指定参数回测"""
    loader = DataLoader(db_config)
    
    total_return = 0
    total_trades = 0
    wins = 0
    all_trades = []
    
    for date in dates:
        # 获取标的
        conn = psycopg2.connect(**db_config)
        with conn.cursor() as cur:
            cur.execute('''
                SELECT level2_symbol, COUNT(*) 
                FROM market_data
                WHERE level1_date = %s AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                GROUP BY level2_symbol HAVING COUNT(*) > 500
            ''', (date,))
            symbols = [row[0] for row in cur.fetchall()]
        conn.close()
        
        if not symbols:
            continue
        
        # 加载数据
        all_data = {}
        for symbol in symbols:
            df = loader.load_price_data(symbol, date)
            if not df.empty and len(df) > 100:
                all_data[symbol] = df
        
        if not all_data:
            continue
        
        # 创建状态机
        engine = OptimizedStateMachine(db_config, params)
        
        # 合并时间点
        all_times = set()
        for df in all_data.values():
            all_times.update(df['time'].tolist())
        all_times = sorted(all_times)
        
        # 遍历
        for current_time in all_times:
            if engine.position:
                # 有持仓
                symbol = engine.position.symbol
                if symbol in all_data:
                    df = all_data[symbol]
                    window_df = df[df['time'] <= current_time].tail(500)
                    
                    # 计算各区间指标
                    metrics = {}
                    for interval, config in engine.INTERVALS.items():
                        if config['data_source'] == 'L2':
                            l2_df = window_df[window_df['data_type'] == 'L2'] if 'data_type' in window_df.columns else window_df
                            metrics[interval] = engine.calculate_l2_metrics(l2_df if not l2_df.empty else window_df, config['seconds'])
                        elif config['data_source'] == 'L10':
                            order_book = loader.load_order_book(symbol, date)
                            metrics[interval] = engine.calculate_l10_metrics(order_book, window_df, config['seconds'])
                        else:
                            l1_df = window_df[window_df['data_type'] == 'L1'] if 'data_type' in window_df.columns else window_df
                            metrics[interval] = engine.calculate_l1_metrics(l1_df if not l1_df.empty else window_df, config['seconds'])
                    
                    should_sell, reason = engine.calculate_sell_signal(metrics, engine.position, current_time)
                    
                    if should_sell:
                        price = metrics.get('T1', {}).get('current_price', 0) or window_df['price'].iloc[-1]
                        return_pct = (price - engine.position.buy_price) / engine.position.buy_price * 100
                        
                        trade = TradeRecord(
                            symbol=symbol,
                            buy_price=engine.position.buy_price,
                            buy_time=engine.position.buy_time.strftime('%H:%M:%S'),
                            sell_price=price,
                            sell_time=current_time.strftime('%H:%M:%S'),
                            return_pct=return_pct,
                            sell_reason=reason
                        )
                        engine.trades.append(trade)
                        all_trades.append(trade)
                        engine.position = None
            else:
                # 无持仓，找买入机会
                best_symbol = None
                best_score = 0
                best_price = 0
                best_reason = ""
                
                for symbol, df in all_data.items():
                    window_df = df[df['time'] <= current_time].tail(500)
                    if len(window_df) < 50:
                        continue
                    
                    # 计算各区间指标
                    metrics = {}
                    for interval, config in engine.INTERVALS.items():
                        if config['data_source'] == 'L2':
                            metrics[interval] = engine.calculate_l2_metrics(window_df, config['seconds'])
                        elif config['data_source'] == 'L10':
                            order_book = loader.load_order_book(symbol, date)
                            metrics[interval] = engine.calculate_l10_metrics(order_book, window_df, config['seconds'])
                        else:
                            metrics[interval] = engine.calculate_l1_metrics(window_df, config['seconds'])
                    
                    should_buy, score, reason = engine.calculate_buy_signal(metrics)
                    
                    if should_buy and score > best_score:
                        best_score = score
                        best_symbol = symbol
                        best_price = metrics.get('T1', {}).get('current_price', 0) or window_df['price'].iloc[-1]
                        best_reason = reason
                
                if best_symbol and best_price > 0:
                    engine.position = Position(
                        symbol=best_symbol,
                        buy_price=best_price,
                        buy_time=current_time,
                        quantity=int(engine.cash / best_price),
                        peak_price=best_price
                    )
        
        # 收盘平仓
        if engine.position:
            symbol = engine.position.symbol
            if symbol in all_data:
                price = all_data[symbol]['price'].iloc[-1]
                return_pct = (price - engine.position.buy_price) / engine.position.buy_price * 100
                trade = TradeRecord(
                    symbol=symbol,
                    buy_price=engine.position.buy_price,
                    buy_time=engine.position.buy_time.strftime('%H:%M:%S'),
                    sell_price=price,
                    sell_time="15:00",
                    return_pct=return_pct,
                    sell_reason="收盘"
                )
                engine.trades.append(trade)
                all_trades.append(trade)
        
        # 统计
        day_return = sum(t.return_pct for t in engine.trades)
        total_return += day_return
        total_trades += len(engine.trades)
        wins += sum(1 for t in engine.trades if t.return_pct > 0)
    
    return {
        'total_return': total_return,
        'total_trades': total_trades,
        'win_rate': wins / total_trades if total_trades > 0 else 0,
        'trades': all_trades
    }


def run_t1_single_symbol_grid(
    db_config: dict,
    date: str,
    symbol: str,
    buy_gain_grid: List[float] = None,
    buy_volume_grid: List[float] = None,
    sell_gain_grid: List[float] = None,
    trailing_stop_grid: List[float] = None,
    fixed_stop_loss: float = -2.5,
    max_hold_seconds: int = 900,
    max_points: int = 20000
) -> Dict:
    """
    T1-only：使用OptimizedStateMachine的正式买卖逻辑，对单日单标做网格回测。
    - 仅计算/使用 T1 (L2) 指标
    - min_confirm_intervals=1, min_sell_intervals=1（单区间模式）
    - 输出最佳参数与买卖点时间、当时T1指标快照
    """
    buy_gain_grid = buy_gain_grid or [0.2, 0.5, 1.0, 1.5]
    buy_volume_grid = buy_volume_grid or [1.0, 1.5, 2.0]
    sell_gain_grid = sell_gain_grid or [-0.2, -0.5, -1.0]
    trailing_stop_grid = trailing_stop_grid or [1.0, 1.5, 2.0]

    loader = DataLoader(db_config)
    df = loader.load_price_data(symbol, date)
    if df.empty or len(df) < 50:
        return {'success': False, 'message': 'no data', 'date': date, 'symbol': symbol}

    if 'data_type' in df.columns:
        l2_df = df[df['data_type'] == 'L2'].copy()
        if l2_df.empty:
            l2_df = df.copy()
    else:
        l2_df = df.copy()

    l2_df = l2_df.sort_values('time')
    times = l2_df['time'].dropna().unique().tolist()
    if not times:
        return {'success': False, 'message': 'no time points', 'date': date, 'symbol': symbol}

    # 限制点数避免极端逐笔过大
    if max_points and len(times) > max_points:
        step = max(1, len(times) // max_points)
        times = times[::step]

    def backtest_one(params: dict) -> Dict:
        engine = OptimizedStateMachine(db_config, params)
        # 仅使用 T1
        engine.INTERVALS = {'T1': engine.INTERVALS['T1']}

        position = None
        trades = []

        for t in times:
            window_df = l2_df[l2_df['time'] <= t].tail(5000)
            metrics_t1 = engine.calculate_l2_metrics(window_df, engine.INTERVALS['T1']['seconds'])
            metrics = {'T1': metrics_t1} if metrics_t1 else {}

            if position is None:
                should_buy, score, reason = engine.calculate_buy_signal(metrics)
                if should_buy and metrics_t1 and metrics_t1.get('current_price', 0) > 0:
                    position = Position(
                        symbol=symbol,
                        buy_price=float(metrics_t1['current_price']),
                        buy_time=t,
                        quantity=1,
                        peak_price=float(metrics_t1['current_price'])
                    )
                    trades.append({
                        'type': 'BUY',
                        'time': t.isoformat(sep=' ', timespec='seconds'),
                        'price': float(metrics_t1['current_price']),
                        'reason': reason,
                        'score': float(score),
                        't1': metrics_t1
                    })
            else:
                should_sell, reason = engine.calculate_sell_signal(metrics, position, t)
                if should_sell and metrics_t1 and metrics_t1.get('current_price', 0) > 0:
                    sell_price = float(metrics_t1['current_price'])
                    return_pct = (sell_price - position.buy_price) / position.buy_price * 100
                    trades.append({
                        'type': 'SELL',
                        'time': t.isoformat(sep=' ', timespec='seconds'),
                        'price': sell_price,
                        'reason': reason,
                        'return_pct': float(return_pct),
                        't1': metrics_t1
                    })
                    position = None

        # 强制平仓
        if position is not None:
            last_price = float(l2_df['price'].iloc[-1])
            return_pct = (last_price - position.buy_price) / position.buy_price * 100
            trades.append({
                'type': 'SELL',
                'time': l2_df['time'].iloc[-1].isoformat(sep=' ', timespec='seconds'),
                'price': last_price,
                'reason': 'close',
                'return_pct': float(return_pct),
                't1': {}
            })
            position = None

        pnl_list = [x.get('return_pct', 0.0) for x in trades if x['type'] == 'SELL']
        total_return = (np.prod([1 + p/100 for p in pnl_list]) - 1) if pnl_list else 0.0
        wins = sum(1 for p in pnl_list if p > 0)
        return {
            'total_return': float(total_return),
            'trade_count': int(len(pnl_list)),
            'win_rate': float(wins / len(pnl_list)) if pnl_list else 0.0,
            'trades': trades
        }

    best = None
    all_results = []

    for bg in buy_gain_grid:
        for bv in buy_volume_grid:
            for sg in sell_gain_grid:
                for ts in trailing_stop_grid:
                    params = {
                        'min_confirm_intervals': 1,
                        'min_sell_intervals': 1,
                        'buy_gain_threshold': float(bg),
                        'buy_volume_threshold': float(bv),
                        'sell_gain_threshold': float(sg),
                        'use_fixed_profit_target': False,
                        'profit_target': 5.0,
                        'fixed_stop_loss': float(fixed_stop_loss),
                        'trailing_stop_pct': float(ts),
                        'max_hold_seconds': int(max_hold_seconds),
                    }
                    metrics = backtest_one(params)
                    record = {'params': params, 'metrics': metrics}
                    all_results.append(record)
                    if best is None or metrics['total_return'] > best['metrics']['total_return']:
                        best = record

    return {
        'success': True,
        'date': date,
        'symbol': symbol,
        'best': best,
        'results': all_results
    }


def run_t1_t2_single_symbol_grid_state_machine(
    db_config: dict,
    date: str,
    symbol: str,
    buy_score_grid: List[float] = None,
    sell_score_grid: List[float] = None,
    fee_rate: float = 0.0002,  # 万2
    big_amount_threshold: float = 500000.0,
    max_ticks: int = 0
) -> Dict:
    """
    逐笔全跑：T1(20s)+T2(40s) 的L2因子快照 -> 打分 -> 买卖（状态机风格）
    输出最佳买阈/卖阈，以及买卖点时间与当时T1/T2因子快照。
    """
    buy_score_grid = buy_score_grid or [30, 40, 50, 60, 70]
    sell_score_grid = sell_score_grid or [20, 30, 40, 50]

    loader = DataLoader(db_config)
    df = loader.load_price_data(symbol, date)
    if df.empty:
        return {'success': False, 'message': 'no data', 'date': date, 'symbol': symbol}

    # 只用L2逐笔（若没有data_type列则默认全是逐笔）
    if 'data_type' in df.columns:
        l2_df = df[df['data_type'] == 'L2'].copy()
        if l2_df.empty:
            l2_df = df.copy()
    else:
        l2_df = df.copy()

    l2_df = l2_df.sort_values('time')
    if max_ticks and len(l2_df) > max_ticks:
        l2_df = l2_df.iloc[:max_ticks]

    def score_from_snapshot(s: Dict[str, Any]) -> float:
        """
        将因子快照映射到0-100分（可调权重，先用稳健版本）
        启动信号：动能、加速度、大单流入、成交速度、脉冲
        结束信号：追涨风险、回落强度（作为扣分）
        """
        if not s:
            return 0.0
        # 归一化（经验范围，可后续优化/按分位）
        m = max(0.0, min(1.0, (s.get('price_momentum_10s', 0.0) + 0.005) / 0.02))
        a = max(0.0, min(1.0, (s.get('acceleration_10s', 0.0) + 0.001) / 0.004))
        b_in = max(0.0, min(1.0, s.get('big_trade_inflow_ratio', 0.0) / 0.6))
        b_out = max(0.0, min(1.0, s.get('big_trade_outflow_ratio', 0.0) / 0.6))
        bs = s.get('buy_sell_amount_ratio', 1.0)
        bs_norm = max(0.0, min(1.0, (math.log(max(bs, 1e-9)) + 2.0) / 4.0))  # log比值映射到0-1
        sp = max(0.0, min(1.0, s.get('trade_speed', 0.0) / 50.0))
        pu = max(0.0, min(1.0, s.get('pulse_intensity', 0.0)))
        # 风险扣分
        risk = max(0.0, min(1.0, abs(s.get('chase_risk', 0.0)) / 5.0))
        pb = max(0.0, min(1.0, abs(s.get('pullback_speed', 0.0)) / 0.01))

        score = (
            m * 30 +
            a * 15 +
            b_in * 20 +
            bs_norm * 10 -
            b_out * 25 +
            sp * 15 +
            pu * 15 -
            risk * 20 -
            pb * 20
        )
        return float(max(0.0, min(100.0, score)))

    def backtest_one(buy_th: float, sell_th: float) -> Dict:
        engine = L2FactorEngine(big_amount_threshold=big_amount_threshold)
        cash = 100000.0
        pos_qty = 0.0
        entry_price = 0.0
        entry_time = None
        below_sell_streak = 0
        trades = []

        # itertuples快于iterrows
        cols = set(l2_df.columns)
        has_vol = 'volume' in cols
        for row in l2_df.itertuples(index=False):
            t = getattr(row, 'time')
            price = float(getattr(row, 'price'))
            qty = float(getattr(row, 'volume')) if has_vol else 1.0

            engine.update(t, price, qty)
            t1, t2 = engine.snapshot()
            s1 = score_from_snapshot(t1)
            s2 = score_from_snapshot(t2)
            # 组合：T1更敏感，T2确认
            combo = 0.6 * s1 + 0.4 * s2

            if pos_qty == 0.0:
                if combo >= buy_th:
                    # 买入（手续费万2）
                    cash_after_fee = cash * (1 - fee_rate)
                    pos_qty = cash_after_fee / price
                    entry_price = price
                    entry_time = t
                    below_sell_streak = 0
                    cash = 0.0
                    trades.append({
                        'type': 'BUY',
                        'time': _json_safe(t),
                        'price': price,
                        'score_t1': s1,
                        'score_t2': s2,
                        'score': combo,
                        't1': _json_safe(t1),
                        't2': _json_safe(t2)
                    })
            else:
                # 卖出：避免同一秒抖动，要求最小持仓>=1s 且 连续N笔低于卖阈
                if combo <= sell_th:
                    below_sell_streak += 1
                else:
                    below_sell_streak = 0

                min_hold_ok = True
                if entry_time is not None:
                    min_hold_ok = (t - entry_time).total_seconds() >= 1.0

                if min_hold_ok and below_sell_streak >= 3:
                    # 卖出（手续费万2）
                    cash = pos_qty * price * (1 - fee_rate)
                    return_pct = (price - entry_price) / entry_price * 100
                    trades.append({
                        'type': 'SELL',
                        'time': _json_safe(t),
                        'price': price,
                        'return_pct': float(return_pct),
                        'score_t1': s1,
                        'score_t2': s2,
                        'score': combo,
                        't1': _json_safe(t1),
                        't2': _json_safe(t2)
                    })
                    pos_qty = 0.0
                    entry_price = 0.0
                    entry_time = None
                    below_sell_streak = 0

        # 收盘平仓
        if pos_qty != 0.0:
            price = float(l2_df['price'].iloc[-1])
            t = l2_df['time'].iloc[-1]
            cash = pos_qty * price * (1 - fee_rate)
            return_pct = (price - entry_price) / entry_price * 100 if entry_price > 0 else 0
            trades.append({
                'type': 'SELL',
                'time': _json_safe(t),
                'price': price,
                'return_pct': float(return_pct),
                'reason': 'close',
                't1': {},
                't2': {}
            })
            pos_qty = 0.0
            entry_time = None

        total_return = (cash - 100000.0) / 100000.0
        sell_returns = [x.get('return_pct', 0.0) for x in trades if x['type'] == 'SELL']
        win_rate = (sum(1 for r in sell_returns if r > 0) / len(sell_returns)) if sell_returns else 0.0
        return {
            'total_return': float(total_return),
            'trade_count': int(len(sell_returns)),
            'win_rate': float(win_rate),
            'trades': trades
        }

    best = None
    results = []
    for bt in buy_score_grid:
        for st in sell_score_grid:
            if st >= bt:
                continue
            metrics = backtest_one(bt, st)
            rec = {'buy_threshold': bt, 'sell_threshold': st, 'metrics': metrics}
            results.append(rec)
            if best is None or metrics['total_return'] > best['metrics']['total_return']:
                best = rec

    return {'success': True, 'date': date, 'symbol': symbol, 'best': best, 'results': results}


def run_multi_day_validation_t1t2(
    db_config: dict,
    symbol: str,
    dates: List[str],
    buy_threshold: float,
    sell_threshold: float,
    fee_rate: float = 0.0002,
    big_amount_threshold: float = 500000.0,
    max_ticks: int = 0
) -> Dict:
    """
    多日验证：固定(buy_threshold, sell_threshold)在多天上逐笔回测。
    输出逐日指标与总体汇总（总收益按复利）。
    """
    daily = []
    equity = 1.0
    total_trades = 0
    total_wins = 0

    for d in dates:
        res = run_t1_t2_single_symbol_grid_state_machine(
            db_config=db_config,
            date=d,
            symbol=symbol,
            buy_score_grid=[buy_threshold],
            sell_score_grid=[sell_threshold],
            fee_rate=fee_rate,
            big_amount_threshold=big_amount_threshold,
            max_ticks=max_ticks
        )
        best = res.get('best') or {}
        metrics = (best.get('metrics') or {})
        day_ret = float(metrics.get('total_return', 0.0))
        trade_count = int(metrics.get('trade_count', 0))
        win_rate = float(metrics.get('win_rate', 0.0))

        equity *= (1.0 + day_ret)
        total_trades += trade_count
        total_wins += int(round(win_rate * trade_count)) if trade_count > 0 else 0

        daily.append({
            'date': d,
            'total_return': day_ret,
            'trade_count': trade_count,
            'win_rate': win_rate
        })

    summary = {
        'symbol': symbol,
        'buy_threshold': buy_threshold,
        'sell_threshold': sell_threshold,
        'days': len(dates),
        'compound_return': float(equity - 1.0),
        'total_trades': total_trades,
        'win_rate': float(total_wins / total_trades) if total_trades else 0.0
    }
    return {'success': True, 'summary': summary, 'daily': daily}


def run_multi_day_multi_symbol_validation_t1t2(
    db_config: dict,
    dates: List[str],
    buy_threshold: float,
    sell_threshold: float,
    fee_rate: float = 0.0002,
    big_amount_threshold: float = 500000.0,
    max_ticks: int = 0,
    max_symbols_per_day: int = 5,
    min_rows_per_symbol: int = 300,
    aggregation: str = "best_of_day"  # best_of_day | equal_weight
) -> Dict:
    """
    多标的多日验证（每日标的可不同）：
    - 每日从market_data中选取逐笔数据量较多的标的（按行数倒序）
    - 对每个标的跑固定(buy_threshold, sell_threshold)逐笔回测
    - 按日聚合：
        - best_of_day: 每天只取收益最高的一个标的作为当日交易结果（更贴近单账户）
        - equal_weight: 每天对选中的标的等权平均收益（更像同时多标）
    """
    import psycopg2

    db = _normalize_db_config(db_config)
    daily = []
    equity = 1.0
    total_trades = 0
    total_wins = 0

    for d in dates:
        conn = psycopg2.connect(**db)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    '''
                    SELECT level2_symbol, COUNT(*) AS n
                    FROM market_data
                    WHERE level1_date = %s
                      AND level3_type IN ('L2','L1')
                      AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                    GROUP BY level2_symbol
                    HAVING COUNT(*) >= %s
                    ORDER BY n DESC
                    LIMIT %s
                    ''',
                    (d, int(min_rows_per_symbol), int(max_symbols_per_day))
                )
                symbols = [row[0] for row in cur.fetchall()]
        finally:
            conn.close()

        if not symbols:
            daily.append({'date': d, 'symbols_tested': 0, 'day_return': 0.0, 'trade_count': 0, 'win_rate': 0.0, 'picked': None, 'per_symbol': []})
            continue

        per_symbol = []
        for sym in symbols:
            res = run_t1_t2_single_symbol_grid_state_machine(
                db_config=db,
                date=d,
                symbol=sym,
                buy_score_grid=[buy_threshold],
                sell_score_grid=[sell_threshold],
                fee_rate=fee_rate,
                big_amount_threshold=big_amount_threshold,
                max_ticks=max_ticks
            )
            best = res.get('best') or {}
            m = best.get('metrics') or {}
            per_symbol.append({
                'symbol': sym,
                'total_return': float(m.get('total_return', 0.0)),
                'trade_count': int(m.get('trade_count', 0)),
                'win_rate': float(m.get('win_rate', 0.0)),
            })

        # 按日聚合
        if aggregation == "equal_weight":
            day_ret = float(np.mean([x['total_return'] for x in per_symbol])) if per_symbol else 0.0
            day_trades = int(sum(x['trade_count'] for x in per_symbol))
            # 等权模式下胜率按成交笔数加权
            wins = sum(int(round(x['win_rate'] * x['trade_count'])) for x in per_symbol if x['trade_count'] > 0)
            day_win_rate = float(wins / day_trades) if day_trades else 0.0
            picked = None
        else:
            # best_of_day
            best_sym = max(per_symbol, key=lambda x: x['total_return'])
            day_ret = float(best_sym['total_return'])
            day_trades = int(best_sym['trade_count'])
            day_win_rate = float(best_sym['win_rate'])
            picked = best_sym['symbol']

        equity *= (1.0 + day_ret)
        total_trades += day_trades
        total_wins += int(round(day_win_rate * day_trades)) if day_trades else 0

        daily.append({
            'date': d,
            'symbols_tested': len(symbols),
            'aggregation': aggregation,
            'picked': picked,
            'day_return': day_ret,
            'trade_count': day_trades,
            'win_rate': day_win_rate,
            'per_symbol': per_symbol
        })

    summary = {
        'buy_threshold': buy_threshold,
        'sell_threshold': sell_threshold,
        'days': len(dates),
        'compound_return': float(equity - 1.0),
        'total_trades': total_trades,
        'win_rate': float(total_wins / total_trades) if total_trades else 0.0,
        'aggregation': aggregation,
        'max_symbols_per_day': max_symbols_per_day,
        'min_rows_per_symbol': min_rows_per_symbol
    }
    return {'success': True, 'summary': summary, 'daily': daily}


def run_daily_rotation_backtest_t1t2(
    db_config: dict,
    buy_threshold: float,
    sell_threshold: float,
    fee_rate: float = 0.0002,
    big_amount_threshold: float = 500000.0,
    min_ticks_per_symbol: int = 200,
    min_span_seconds: int = 60,
    sell_streak_required: int = 3,
    min_hold_seconds: float = 1.0,
    max_dates: int = 0,
    max_ticks_per_symbol: int = 0
) -> Dict:
    """
    以日为单位的“单账户轮动”逐笔回测：
    - 每日使用该日所有有足够L2逐笔数据的标的（不做topN筛选）
    - 同一时刻仅持有一只标的
    - 无仓位时：在“当前时刻”所有标的中选择组合分最高且>=buy_threshold者买入
    - 有仓位时：按卖出阈值（<=sell_threshold连续sell_streak_required笔）触发卖出
    - 卖出后继续寻找最强标的买入
    - 每笔买卖计入万2手续费（买入扣一次，卖出扣一次）
    输出每日收益表与总复利。
    """
    import psycopg2

    db = _normalize_db_config(db_config)

    # 取全日期（按升序）
    conn = psycopg2.connect(**db)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT level1_date
                FROM market_data
                WHERE COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                ORDER BY level1_date ASC
                """
            )
            dates = [str(r[0]) for r in cur.fetchall()]
    finally:
        conn.close()

    if max_dates and len(dates) > max_dates:
        dates = dates[-max_dates:]

    loader = DataLoader(db)
    equity = 1.0
    daily_rows = []

    for d in dates:
        # 获取当日所有标的
        conn = psycopg2.connect(**db)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT DISTINCT level2_symbol
                    FROM market_data
                    WHERE level1_date = %s AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                    ORDER BY level2_symbol
                    """,
                    (d,)
                )
                symbols = [r[0] for r in cur.fetchall()]
        finally:
            conn.close()

        # 加载逐笔数据
        per_symbol_df = {}
        for sym in symbols:
            df = loader.load_price_data(sym, d)
            if df.empty:
                continue
            if 'data_type' in df.columns:
                l2_df = df[df['data_type'] == 'L2'].copy()
                if l2_df.empty:
                    continue
            else:
                # 没有类型列时默认当作逐笔
                l2_df = df.copy()

            l2_df = l2_df.sort_values('time')
            if max_ticks_per_symbol and len(l2_df) > max_ticks_per_symbol:
                l2_df = l2_df.iloc[:max_ticks_per_symbol]

            if len(l2_df) < min_ticks_per_symbol:
                continue
            span = (l2_df['time'].iloc[-1] - l2_df['time'].iloc[0]).total_seconds()
            if span < min_span_seconds:
                continue

            per_symbol_df[sym] = l2_df[['time', 'price', 'volume']].copy()

        if not per_symbol_df:
            daily_rows.append({
                'date': d,
                'symbols': 0,
                'day_return': 0.0,
                'trade_count': 0,
                'win_rate': 0.0
            })
            continue

        # 合并全市场时间序列（逐笔）
        all_ticks = []
        for sym, df in per_symbol_df.items():
            # itertuples较快
            for row in df.itertuples(index=False):
                all_ticks.append((row.time, sym, float(row.price), float(row.volume) if row.volume is not None else 1.0))
        all_ticks.sort(key=lambda x: x[0])

        # 每个标的一个增量引擎，保存最新分数
        engines = {sym: L2FactorEngine(big_amount_threshold=big_amount_threshold) for sym in per_symbol_df.keys()}
        latest_score = {sym: 0.0 for sym in per_symbol_df.keys()}
        latest_price = {sym: 0.0 for sym in per_symbol_df.keys()}
        latest_time = {sym: None for sym in per_symbol_df.keys()}

        def score_from_snapshot(s: Dict[str, Any]) -> float:
            # 与 run_t1_t2_single_symbol_grid_state_machine 同口径（保持一致）
            if not s:
                return 0.0
            m = max(0.0, min(1.0, (s.get('price_momentum_10s', 0.0) + 0.005) / 0.02))
            a = max(0.0, min(1.0, (s.get('acceleration_10s', 0.0) + 0.001) / 0.004))
            b_in = max(0.0, min(1.0, s.get('big_trade_inflow_ratio', 0.0) / 0.6))
            b_out = max(0.0, min(1.0, s.get('big_trade_outflow_ratio', 0.0) / 0.6))
            bs = s.get('buy_sell_amount_ratio', 1.0)
            bs_norm = max(0.0, min(1.0, (math.log(max(bs, 1e-9)) + 2.0) / 4.0))
            sp = max(0.0, min(1.0, s.get('trade_speed', 0.0) / 50.0))
            pu = max(0.0, min(1.0, s.get('pulse_intensity', 0.0)))
            risk = max(0.0, min(1.0, abs(s.get('chase_risk', 0.0)) / 5.0))
            pb = max(0.0, min(1.0, abs(s.get('pullback_speed', 0.0)) / 0.01))
            score = (
                m * 30 +
                a * 15 +
                b_in * 20 +
                bs_norm * 10 -
                b_out * 25 +
                sp * 15 +
                pu * 15 -
                risk * 20 -
                pb * 20
            )
            return float(max(0.0, min(100.0, score)))

        cash = 100000.0
        pos_sym = None
        pos_qty = 0.0
        entry_price = 0.0
        entry_time = None
        below_sell_streak = 0
        trade_returns = []

        for t, sym, price, vol in all_ticks:
            eng = engines[sym]
            eng.update(t, price, vol)
            t1, t2 = eng.snapshot()
            s1 = score_from_snapshot(t1)
            s2 = score_from_snapshot(t2)
            combo = 0.6 * s1 + 0.4 * s2

            latest_score[sym] = combo
            latest_price[sym] = price
            latest_time[sym] = t

            if pos_sym is None:
                # 选择当前时刻最强且达阈值的标的
                # 为避免在同一时刻反复切换，仅在触发点进行选择
                # 这里用最新分数扫描所有标的（标的数很少）
                best_sym = None
                best_score = buy_threshold
                for s in latest_score.keys():
                    sc = latest_score[s]
                    if sc >= buy_threshold and sc > best_score:
                        best_score = sc
                        best_sym = s
                if best_sym is not None and latest_price[best_sym] > 0:
                    px = latest_price[best_sym]
                    cash_after_fee = cash * (1 - fee_rate)
                    pos_sym = best_sym
                    pos_qty = cash_after_fee / px
                    entry_price = px
                    entry_time = latest_time[best_sym]
                    below_sell_streak = 0
                    cash = 0.0
            else:
                if sym != pos_sym:
                    continue
                # 只用持仓标的的分数触发卖出
                cur_score = latest_score[pos_sym]
                if cur_score <= sell_threshold:
                    below_sell_streak += 1
                else:
                    below_sell_streak = 0

                hold_ok = True
                if entry_time is not None:
                    hold_ok = (t - entry_time).total_seconds() >= min_hold_seconds

                if hold_ok and below_sell_streak >= sell_streak_required:
                    px = latest_price[pos_sym]
                    cash = pos_qty * px * (1 - fee_rate)
                    r = (px - entry_price) / entry_price
                    trade_returns.append(r)
                    pos_sym = None
                    pos_qty = 0.0
                    entry_price = 0.0
                    entry_time = None
                    below_sell_streak = 0

        # 收盘平仓（按最后一笔持仓标的价格）
        if pos_sym is not None:
            px = latest_price.get(pos_sym, 0.0)
            if px > 0:
                cash = pos_qty * px * (1 - fee_rate)
                r = (px - entry_price) / entry_price if entry_price > 0 else 0.0
                trade_returns.append(r)
            pos_sym = None

        day_return = (cash - 100000.0) / 100000.0
        equity *= (1.0 + day_return)
        trade_count = len(trade_returns)
        win_rate = (sum(1 for r in trade_returns if r > 0) / trade_count) if trade_count else 0.0

        daily_rows.append({
            'date': d,
            'symbols': len(per_symbol_df),
            'day_return': float(day_return),
            'trade_count': int(trade_count),
            'win_rate': float(win_rate)
        })

    return {
        'success': True,
        'params': {
            'buy_threshold': buy_threshold,
            'sell_threshold': sell_threshold,
            'fee_rate': fee_rate,
            'big_amount_threshold': big_amount_threshold,
            'min_ticks_per_symbol': min_ticks_per_symbol,
            'min_span_seconds': min_span_seconds,
            'sell_streak_required': sell_streak_required,
            'min_hold_seconds': min_hold_seconds,
        },
        'summary': {
            'days': len(daily_rows),
            'compound_return': float(equity - 1.0),
        },
        'daily': daily_rows
    }


def run_daily_rotation_backtest_t1t2_one_day(
    db_config: dict,
    date: str,
    buy_threshold: float,
    sell_threshold: float,
    fee_rate: float = 0.0002,
    big_amount_threshold: float = 500000.0,
    min_ticks_per_symbol: int = 200,
    min_span_seconds: int = 60,
    sell_streak_required: int = 3,
    min_hold_seconds: float = 1.0,
    max_ticks_per_symbol: int = 0,
    heartbeat_seconds: float = 0.0,
    strategy_params: Optional[Dict[str, Any]] = None,
    return_trades: bool = False,
    symbol: Optional[str] = None,
    prepared_data: Optional[Dict[str, Any]] = None
) -> Dict:
    """日内轮动逐笔回测：只跑单日，便于分批/断点续跑。"""
    import psycopg2
    import time as _time

    db = _normalize_db_config(db_config)
    loader = DataLoader(db)

    # --------- 可选：使用预加载数据（用于多次trial避免重复读库）---------
    if prepared_data is not None:
        # 约定字段：
        # - per_symbol_l2: Dict[sym, DataFrame(time,price,volume)]
        # - per_symbol_l10: Dict[sym, DataFrame]
        # - per_symbol_l1: Dict[sym, DataFrame(time,price,volume)]
        # - all_ticks: List[(time,sym,price,vol)]
        per_symbol_l2 = prepared_data.get("per_symbol_l2") or {}
        per_symbol_l10 = prepared_data.get("per_symbol_l10") or {}
        per_symbol_l1 = prepared_data.get("per_symbol_l1") or {}
        all_ticks = prepared_data.get("all_ticks") or []
        if not per_symbol_l2 or not all_ticks:
            return {
                'date': date,
                'symbols': 0,
                'day_return': 0.0,
                'trade_count': 0,
                'win_rate': 0.0,
                'return_vol': 0.0,
                'max_drawdown': 0.0,
                'max_loss_streak': 0,
                'used_params': {'alpha_t1': float(strategy_params.get("alpha_t1", 0.6)) if strategy_params else 0.6}
            }
        # 覆盖symbol限制：prepared_data为单标时已提前过滤；轮动时all_ticks包含多标
    else:
        # 获取当日所有标的（或指定单标）
        if symbol:
            symbols = [symbol]
        else:
            conn = psycopg2.connect(**db)
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT DISTINCT level2_symbol
                        FROM market_data
                        WHERE level1_date = %s AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                        ORDER BY level2_symbol
                        """,
                        (date,)
                    )
                    symbols = [r[0] for r in cur.fetchall()]
            finally:
                conn.close()

        # 加载逐笔数据 + L10/L1（可为空）
        per_symbol_l2 = {}
        per_symbol_l10 = {}
        per_symbol_l1 = {}
        for sym in symbols:
            l2_df = loader.load_l2_series(sym, date)
            if l2_df.empty:
                continue
            l2_df = l2_df.sort_values('time')
            if max_ticks_per_symbol and len(l2_df) > max_ticks_per_symbol:
                l2_df = l2_df.iloc[:max_ticks_per_symbol]

            if len(l2_df) < min_ticks_per_symbol:
                continue
            span = (l2_df['time'].iloc[-1] - l2_df['time'].iloc[0]).total_seconds()
            if span < min_span_seconds:
                continue

            per_symbol_l2[sym] = l2_df[['time', 'price', 'volume']].copy()
            # L10/L1 尝试加载（允许为空）
            l10_df = loader.load_l10_series(sym, date)
            if not l10_df.empty:
                per_symbol_l10[sym] = l10_df
            l1_df = loader.load_l1_series(sym, date)
            if not l1_df.empty:
                per_symbol_l1[sym] = l1_df[['time', 'price', 'volume']].copy()

        if not per_symbol_l2:
            return {
                'date': date,
                'symbols': 0,
                'day_return': 0.0,
                'trade_count': 0,
                'win_rate': 0.0,
                'return_vol': 0.0,
                'max_drawdown': 0.0,
                'max_loss_streak': 0,
                'used_params': {'alpha_t1': float(strategy_params.get("alpha_t1", 0.6)) if strategy_params else 0.6}
            }

        # 合并全市场时间序列（逐笔）
        all_ticks = []
        for sym, df in per_symbol_l2.items():
            for row in df.itertuples(index=False):
                all_ticks.append((row.time, sym, float(row.price), float(row.volume) if row.volume is not None else 1.0))
        all_ticks.sort(key=lambda x: x[0])

    l2_eng = {sym: L2FactorEngine(big_amount_threshold=big_amount_threshold) for sym in per_symbol_l2.keys()}
    l10_eng = {sym: L10FactorEngine() for sym in per_symbol_l2.keys()}
    l1_eng = {sym: L1FactorEngine() for sym in per_symbol_l2.keys()}

    # 指针：按当前tick时间推进L10/L1序列（允许误差<=1s/<=3s）
    l10_idx = {sym: 0 for sym in per_symbol_l2.keys()}
    l1_idx = {sym: 0 for sym in per_symbol_l2.keys()}

    latest_score = {sym: 0.0 for sym in per_symbol_l2.keys()}
    latest_price = {sym: 0.0 for sym in per_symbol_l2.keys()}
    latest_time = {sym: None for sym in per_symbol_l2.keys()}
    latest_t3 = {sym: {} for sym in per_symbol_l2.keys()}
    latest_t4 = {sym: {} for sym in per_symbol_l2.keys()}
    latest_t5 = {sym: {} for sym in per_symbol_l2.keys()}
    latest_t6 = {sym: {} for sym in per_symbol_l2.keys()}

    # ---- learnable params (defaults) ----
    sp = strategy_params or {}
    l2_w_t1 = sp.get("l2_weights_t1") or sp.get("l2_weights") or {}
    l2_w_t2 = sp.get("l2_weights_t2") or sp.get("l2_weights") or {}
    # 默认权重：保持现有口径，并补一个breakout_strength（默认0，后续可学习）
    default_l2_w = {
        "m": 30.0,
        "a": 15.0,
        "b_in": 20.0,
        "bs": 10.0,
        "b_out": -25.0,
        "sp": 15.0,
        "pu": 15.0,
        "risk": -20.0,
        "pb": -20.0,
        "br": 0.0,
    }
    for k, v in default_l2_w.items():
        if k not in l2_w_t1:
            l2_w_t1[k] = v
        if k not in l2_w_t2:
            l2_w_t2[k] = v

    alpha_t1 = float(sp.get("alpha_t1", 0.6))
    alpha_t1 = max(0.0, min(1.0, alpha_t1))

    # 过滤阈值（可学习）
    l10_max_surge = float(sp.get("l10_max_sell_wall_surge", 0.15))
    l10_min_imb = float(sp.get("l10_min_order_imbalance", -0.25))
    l1_min_slope = float(sp.get("l1_min_trend_slope", 0.0))
    l1_min_pos = float(sp.get("l1_min_price_position", 0.4))

    # L10/L1 soft score（默认0，可学习）
    l10_w = sp.get("l10_weights") or {}
    default_l10_w = {"imb": 0.0, "surge": 0.0}
    for k, v in default_l10_w.items():
        if k not in l10_w:
            l10_w[k] = v
    l1_w = sp.get("l1_weights") or {}
    default_l1_w = {"trend": 0.0, "pos": 0.0, "vol": 0.0}
    for k, v in default_l1_w.items():
        if k not in l1_w:
            l1_w[k] = v

    def score_l2_snapshot(s: Dict[str, Any], l2_w: Dict[str, Any]) -> float:
        """T1/T2 L2快照 -> 0~100（权重可学习）"""
        if not s:
            return 0.0
        m_ = max(0.0, min(1.0, (s.get('price_momentum_10s', 0.0) + 0.005) / 0.02))
        a_ = max(0.0, min(1.0, (s.get('acceleration_10s', 0.0) + 0.001) / 0.004))
        b_in_ = max(0.0, min(1.0, s.get('big_trade_inflow_ratio', 0.0) / 0.6))
        b_out_ = max(0.0, min(1.0, s.get('big_trade_outflow_ratio', 0.0) / 0.6))
        bs_ratio = s.get('buy_sell_amount_ratio', 1.0)
        bs_ = max(0.0, min(1.0, (math.log(max(bs_ratio, 1e-9)) + 2.0) / 4.0))
        sp_ = max(0.0, min(1.0, s.get('trade_speed', 0.0) / 50.0))
        pu_ = max(0.0, min(1.0, s.get('pulse_intensity', 0.0)))
        risk_ = max(0.0, min(1.0, abs(s.get('chase_risk', 0.0)) / 5.0))
        pb_ = max(0.0, min(1.0, abs(s.get('pullback_speed', 0.0)) / 0.01))
        br_raw = float(s.get("breakout_strength", 1.0) or 1.0)  # ratio ~ [0,1]
        br_ = max(0.0, min(1.0, (br_raw - 0.98) / 0.03))  # 0.98~1.01映射到0~1

        raw = (
            float(l2_w["m"]) * m_ +
            float(l2_w["a"]) * a_ +
            float(l2_w["b_in"]) * b_in_ +
            float(l2_w["bs"]) * bs_ +
            float(l2_w["b_out"]) * b_out_ +
            float(l2_w["sp"]) * sp_ +
            float(l2_w["pu"]) * pu_ +
            float(l2_w["risk"]) * risk_ +
            float(l2_w["pb"]) * pb_ +
            float(l2_w["br"]) * br_
        )
        return float(max(0.0, min(100.0, raw)))

    def score_l10_snapshot(s: Dict[str, Any]) -> float:
        """L10快照 -> 0~100（默认权重为0，不影响；可学习作为soft score）"""
        if not s:
            return 0.0
        imb = float(s.get("order_imbalance", 0.0) or 0.0)  # [-1,1]
        surge = float(s.get("sell_wall_surge", 0.0) or 0.0)  # >=0
        imb_ = max(0.0, min(1.0, (imb + 1.0) / 2.0))
        surge_ = max(0.0, min(1.0, surge / 0.5))
        raw = float(l10_w["imb"]) * imb_ - float(l10_w["surge"]) * surge_
        return float(max(0.0, min(100.0, raw)))

    def score_l1_snapshot(s: Dict[str, Any]) -> float:
        """L1快照 -> 0~100（默认权重为0，不影响；可学习作为soft score）"""
        if not s:
            return 0.0
        trend = float(s.get("trend_slope", 0.0) or 0.0)
        pos = float(s.get("price_position", 0.5) or 0.5)
        volat = float(s.get("volatility", 0.0) or 0.0)
        trend_ = max(0.0, min(1.0, (trend + 0.002) / 0.004))  # 经验映射
        pos_ = max(0.0, min(1.0, pos))
        vol_ = max(0.0, min(1.0, volat / 0.01))
        raw = float(l1_w["trend"]) * trend_ + float(l1_w["pos"]) * pos_ - float(l1_w["vol"]) * vol_
        return float(max(0.0, min(100.0, raw)))

    cash = 100000.0
    pos_sym = None
    pos_qty = 0.0
    entry_price = 0.0
    entry_time = None
    below_sell_streak = 0
    trade_returns = []
    trades = []
    _last_hb = _time.time()
    _processed = 0

    for t, sym, price, vol in all_ticks:
        _processed += 1
        if heartbeat_seconds and heartbeat_seconds > 0:
            now = _time.time()
            if now - _last_hb >= heartbeat_seconds:
                # 轻量心跳：让长回测不至于“无输出像卡死”
                print(json.dumps({
                    "hb": True,
                    "date": date,
                    "processed_ticks": _processed,
                    "total_ticks": len(all_ticks),
                    "pos": pos_sym,
                    "cash": float(cash),
                    "buy": float(buy_threshold),
                    "sell": float(sell_threshold),
                }, ensure_ascii=False))
                _last_hb = now
        # 更新L2
        eng2 = l2_eng[sym]
        eng2.update(t, price, vol)
        t1, t2 = eng2.snapshot()

        # 推进L10（<=t的快照）
        if sym in per_symbol_l10:
            df10 = per_symbol_l10[sym]
            i = l10_idx[sym]
            while i < len(df10) and df10['time'].iloc[i] <= t:
                row = df10.iloc[i]
                l10_eng[sym].update(
                    row['time'],
                    float(row.get('bid1_quantity', 0) or 0),
                    float(row.get('ask1_quantity', 0) or 0),
                    float(row.get('bid_total', 0) or 0),
                    float(row.get('ask_total', 0) or 0),
                )
                i += 1
            l10_idx[sym] = i
        t3, t4 = l10_eng[sym].snapshot()
        latest_t3[sym] = t3
        latest_t4[sym] = t4

        # 推进L1（<=t的快照）
        if sym in per_symbol_l1:
            df1 = per_symbol_l1[sym]
            j = l1_idx[sym]
            while j < len(df1) and df1['time'].iloc[j] <= t:
                row = df1.iloc[j]
                l1_eng[sym].update(row['time'], float(row['price']), float(row.get('volume', 0) or 0))
                j += 1
            l1_idx[sym] = j
        t5, t6 = l1_eng[sym].snapshot()
        latest_t5[sym] = t5
        latest_t6[sym] = t6
        s1 = score_l2_snapshot(t1, l2_w_t1)
        s2 = score_l2_snapshot(t2, l2_w_t2)
        s10 = score_l10_snapshot(t3)
        s1m = score_l1_snapshot(t5)
        combo = alpha_t1 * s1 + (1.0 - alpha_t1) * s2 + 0.2 * s10 + 0.2 * s1m
        combo = float(max(0.0, min(100.0, combo)))

        # 多区间过滤（先用简单版本，后续收敛调参）
        # L10：卖墙突增过大、或订单簿严重偏卖，则不买
        l10_ok = True
        if latest_t3[sym]:
            if latest_t3[sym].get('sell_wall_surge', 0) > l10_max_surge:
                l10_ok = False
            if latest_t3[sym].get('order_imbalance', 0) < l10_min_imb:
                l10_ok = False
        # L1：趋势过滤（trend_slope为负且价格位置偏低则不买）
        l1_ok = True
        if latest_t5[sym]:
            if latest_t5[sym].get('trend_slope', 0) < l1_min_slope and latest_t5[sym].get('price_position', 0.5) < l1_min_pos:
                l1_ok = False

        latest_score[sym] = combo
        latest_price[sym] = price
        latest_time[sym] = t

        if pos_sym is None:
            best_sym = None
            best_score = buy_threshold
            for s in latest_score.keys():
                sc = latest_score[s]
                # 必须通过L10/L1过滤
                if not (latest_t3[s] is not None):
                    pass
                # 过滤条件
                if sc >= buy_threshold and sc > best_score:
                    # 针对候选s做过滤
                    # L10/L1 过滤都通过才可选
                    ok = True
                    if latest_t3[s]:
                        if latest_t3[s].get('sell_wall_surge', 0) > l10_max_surge or latest_t3[s].get('order_imbalance', 0) < l10_min_imb:
                            ok = False
                    if latest_t5[s]:
                        if latest_t5[s].get('trend_slope', 0) < l1_min_slope and latest_t5[s].get('price_position', 0.5) < l1_min_pos:
                            ok = False
                    if not ok:
                        continue
                    best_score = sc
                    best_sym = s
            if best_sym is not None and latest_price[best_sym] > 0:
                px = latest_price[best_sym]
                cash_after_fee = cash * (1 - fee_rate)
                pos_sym = best_sym
                pos_qty = cash_after_fee / px
                entry_price = px
                entry_time = latest_time[best_sym]
                below_sell_streak = 0
                cash = 0.0
                if return_trades:
                    trades.append({
                        "type": "BUY",
                        "time": _json_safe(entry_time),
                        "symbol": pos_sym,
                        "price": float(entry_price),
                        "score": float(latest_score[pos_sym]),
                        "t1": _json_safe(t1),
                        "t2": _json_safe(t2),
                        "t3": _json_safe(latest_t3.get(pos_sym) or {}),
                        "t5": _json_safe(latest_t5.get(pos_sym) or {}),
                    })
        else:
            if sym != pos_sym:
                continue
            cur_score = latest_score[pos_sym]
            if cur_score <= sell_threshold:
                below_sell_streak += 1
            else:
                below_sell_streak = 0

            hold_ok = True
            if entry_time is not None:
                hold_ok = (t - entry_time).total_seconds() >= min_hold_seconds

            if hold_ok and below_sell_streak >= sell_streak_required:
                px = latest_price[pos_sym]
                cash = pos_qty * px * (1 - fee_rate)
                r = (px - entry_price) / entry_price
                trade_returns.append(r)
                if return_trades:
                    trades.append({
                        "type": "SELL",
                        "time": _json_safe(t),
                        "symbol": pos_sym,
                        "price": float(px),
                        "ret": float(r),
                        "score": float(latest_score[pos_sym]),
                    })
                pos_sym = None
                pos_qty = 0.0
                entry_price = 0.0
                entry_time = None
                below_sell_streak = 0

    if pos_sym is not None:
        px = latest_price.get(pos_sym, 0.0)
        if px > 0:
            cash = pos_qty * px * (1 - fee_rate)
            r = (px - entry_price) / entry_price if entry_price > 0 else 0.0
            trade_returns.append(r)
            if return_trades:
                trades.append({
                    "type": "SELL_EOD",
                    "time": _json_safe(latest_time.get(pos_sym)),
                    "symbol": pos_sym,
                    "price": float(px),
                    "ret": float(r),
                })
        pos_sym = None

    # 风险指标：用逐笔交易收益构造权益曲线，计算最大回撤/波动/最大连亏
    equity_curve = [1.0]
    eq = 1.0
    max_loss_streak = 0
    cur_loss_streak = 0
    for r in trade_returns:
        eq *= (1.0 + float(r))
        equity_curve.append(eq)
        if r < 0:
            cur_loss_streak += 1
            max_loss_streak = max(max_loss_streak, cur_loss_streak)
        else:
            cur_loss_streak = 0
    peak = 1.0
    max_dd = 0.0
    for v in equity_curve:
        peak = max(peak, v)
        if peak > 0:
            max_dd = max(max_dd, (peak - v) / peak)
    return_vol = float(np.std(trade_returns)) if len(trade_returns) >= 2 else 0.0

    day_return = (cash - 100000.0) / 100000.0
    trade_count = len(trade_returns)
    win_rate = (sum(1 for r in trade_returns if r > 0) / trade_count) if trade_count else 0.0

    return {
        'date': date,
        'symbols': len(per_symbol_l2),
        'day_return': float(day_return),
        'trade_count': int(trade_count),
        'win_rate': float(win_rate),
        'return_vol': float(return_vol),
        'max_drawdown': float(max_dd),
        'max_loss_streak': int(max_loss_streak),
        'used_params': {
            'alpha_t1': alpha_t1,
            'l2_weights_t1': l2_w_t1,
            'l2_weights_t2': l2_w_t2,
            'l10_weights': l10_w,
            'l1_weights': l1_w,
            'l10_max_sell_wall_surge': l10_max_surge,
            'l10_min_order_imbalance': l10_min_imb,
            'l1_min_trend_slope': l1_min_slope,
            'l1_min_price_position': l1_min_pos,
        },
        **({'trades': trades} if return_trades else {})
    }


def test_parameters():
    """测试不同参数组合"""
    # 加载配置
    with open('../configs/module6_config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    db_config = config['database']
    
    # 获取日期
    conn = psycopg2.connect(**db_config)
    with conn.cursor() as cur:
        cur.execute('''
            SELECT DISTINCT level1_date FROM market_data
            WHERE COALESCE(NULLIF(latest_price, 0), trade_price) > 0
            ORDER BY level1_date DESC LIMIT 5
        ''')
        dates = [str(row[0]) for row in cur.fetchall()]
    conn.close()
    
    print(f"测试日期: {dates}")
    print()
    
    # 参数组合测试
    test_configs = [
        # 确认区间数测试
        {'name': '2区间确认', 'params': {'min_confirm_intervals': 2, 'use_fixed_profit_target': False}},
        {'name': '3区间确认', 'params': {'min_confirm_intervals': 3, 'use_fixed_profit_target': False}},
        {'name': '4区间确认', 'params': {'min_confirm_intervals': 4, 'use_fixed_profit_target': False}},
        
        # 止盈方式测试
        {'name': '无固定止盈', 'params': {'min_confirm_intervals': 3, 'use_fixed_profit_target': False}},
        {'name': '5%固定止盈', 'params': {'min_confirm_intervals': 3, 'use_fixed_profit_target': True, 'profit_target': 5.0}},
        {'name': '3%固定止盈', 'params': {'min_confirm_intervals': 3, 'use_fixed_profit_target': True, 'profit_target': 3.0}},
        
        # 买入阈值测试
        {'name': '涨0.5%买入', 'params': {'min_confirm_intervals': 3, 'buy_gain_threshold': 0.5}},
        {'name': '涨1.0%买入', 'params': {'min_confirm_intervals': 3, 'buy_gain_threshold': 1.0}},
        {'name': '涨1.5%买入', 'params': {'min_confirm_intervals': 3, 'buy_gain_threshold': 1.5}},
        
        # 卖出阈值测试
        {'name': '跌0.3%卖出', 'params': {'min_confirm_intervals': 3, 'sell_gain_threshold': -0.3}},
        {'name': '跌0.5%卖出', 'params': {'min_confirm_intervals': 3, 'sell_gain_threshold': -0.5}},
        {'name': '跌1.0%卖出', 'params': {'min_confirm_intervals': 3, 'sell_gain_threshold': -1.0}},
    ]
    
    print("="*80)
    print(f"{'配置':<20} {'交易数':<10} {'胜率':<12} {'累计收益':<15} {'评价'}")
    print("="*80)
    
    results = []
    
    for cfg in test_configs:
        # 合并默认参数
        params = {
            'min_confirm_intervals': 3,
            'buy_gain_threshold': 1.0,
            'buy_volume_threshold': 1.5,
            'sell_gain_threshold': -0.5,
            'use_fixed_profit_target': False,
            'profit_target': 5.0,
            'fixed_stop_loss': -2.5,
            'trailing_stop_pct': 2.0,
            'max_hold_seconds': 900,
        }
        params.update(cfg['params'])
        
        result = run_backtest_with_params(db_config, params, dates)
        
        trade_count = result['total_trades']
        win_rate = result['win_rate'] * 100
        total_return = result['total_return']
        
        # 评价
        if total_return > 3 and win_rate > 40:
            rating = "⭐⭐⭐ 优秀"
        elif total_return > 1 and win_rate > 30:
            rating = "⭐⭐ 良好"
        elif total_return > 0:
            rating = "⭐ 及格"
        else:
            rating = "❌ 差"
        
        print(f"{cfg['name']:<20} {trade_count:<10} {win_rate:<12.1f}% {total_return:<15.2f}% {rating}")
        
        results.append({
            'name': cfg['name'],
            'params': params,
            'trades': trade_count,
            'win_rate': win_rate,
            'return': total_return,
        })
    
    print("="*80)
    
    # 找出最优配置
    best = max(results, key=lambda x: x['return'])
    print(f"\n最优配置: {best['name']}")
    print(f"累计收益: {best['return']:.2f}%, 胜率: {best['win_rate']:.1f}%, 交易数: {best['trades']}")
    print(f"参数: {best['params']}")
    
    return best


if __name__ == '__main__':
    best_config = test_parameters()


