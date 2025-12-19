#!/usr/bin/env python
# coding: utf-8
"""
自适应状态机 - 根据区间类型动态调整参数
基于interval_analyzer的分析结果
"""

import psycopg2
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import Dict, List, Optional
from enum import Enum
import yaml
import json


class IntervalType(Enum):
    STRONG = "强拉"
    TREND = "趋势"
    SHOCK = "震荡"
    UNKNOWN = "未知"


class State(Enum):
    WATCH = "观望"
    ALERT = "预警"
    PUMP = "起爆"
    HOLD = "持仓"
    SLOW = "减速"
    SELL = "卖出"


@dataclass
class Position:
    symbol: str
    buy_price: float
    buy_time: datetime
    peak_price: float
    interval_type: IntervalType
    state: State


@dataclass
class Trade:
    symbol: str
    buy_price: float
    sell_price: float
    return_pct: float
    interval_type: str
    reason: str


class AdaptiveStateMachine:
    """自适应状态机"""
    
    # 基于分析推导的参数
    PARAMS = {
        IntervalType.STRONG: {
            'alert_to_pump': {
                'min_gain_10s': 0.3,
                'min_gain_20s': 0.5,
                'min_volume_ratio': 1.5,
                'min_acceleration': 0.2,
            },
            'hold_to_slow': {
                'momentum_drop': -0.1,
                'acceleration_drop': 0.0,
            },
            'slow_to_sell': {
                'from_peak_drop': -0.8,
            }
        },
        IntervalType.TREND: {
            'alert_to_pump': {
                'min_gain_20s': 0.3,
                'min_gain_40s': 0.5,
                'min_volume_ratio': 1.2,
                'min_consecutive': 5,
            },
            'hold_to_slow': {
                'momentum_drop': -0.05,
                'volume_drop': 0.8,
            },
            'slow_to_sell': {
                'from_peak_drop': -1.0,
            }
        },
        IntervalType.SHOCK: {
            'alert_to_pump': {
                'min_gain_10s': 0.5,      # 提高
                'min_gain_20s': 0.8,      # 提高
                'min_volume_ratio': 2.0,  # 提高
                'min_acceleration': 0.15, # 需要加速
            },
            'hold_to_slow': {
                'momentum_drop': -0.03,
            },
            'slow_to_sell': {
                'from_peak_drop': -0.3,   # 更快止盈
            }
        }
    }
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
    
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def detect_interval_type(self, df: pd.DataFrame, window_sec: int = 60) -> IntervalType:
        """检测当前区间类型"""
        if len(df) < 20:
            return IntervalType.UNKNOWN
        
        prices = df['price'].values[-100:]
        volumes = df['volume'].values[-100:]
        
        # 计算近期指标
        if len(prices) < 20:
            return IntervalType.UNKNOWN
        
        # 短期涨幅
        gain_20 = (prices[-1] - prices[-20]) / prices[-20] * 100 if prices[-20] > 0 else 0
        gain_60 = (prices[-1] - prices[0]) / prices[0] * 100 if prices[0] > 0 else 0
        
        # 波动率
        volatility = np.std(np.diff(prices) / prices[:-1]) * 100 if len(prices) > 1 else 0
        
        # 加速度
        if len(prices) >= 40:
            first_gain = (prices[-20] - prices[-40]) / prices[-40] * 100 if prices[-40] > 0 else 0
            second_gain = (prices[-1] - prices[-20]) / prices[-20] * 100 if prices[-20] > 0 else 0
            acceleration = second_gain - first_gain
        else:
            acceleration = 0
        
        # 判断类型
        if gain_20 > 1.5 and acceleration > 0.3:
            return IntervalType.STRONG
        elif gain_60 > 1.0 and volatility < 0.3:
            return IntervalType.TREND
        else:
            return IntervalType.SHOCK
    
    def calc_metrics(self, df: pd.DataFrame) -> Dict:
        """计算指标"""
        if len(df) < 10:
            return {}
        
        prices = df['price'].values
        volumes = df['volume'].values
        avg_vol = volumes.mean()
        
        metrics = {}
        
        # 各时段涨幅
        for n, sec in [(5, 10), (10, 20), (20, 40), (30, 60)]:
            if len(prices) > n:
                metrics[f'gain_{sec}s'] = (prices[-1] - prices[-n-1]) / prices[-n-1] * 100 if prices[-n-1] > 0 else 0
        
        # 量比
        recent_vol = volumes[-10:].mean() if len(volumes) >= 10 else volumes.mean()
        metrics['volume_ratio'] = recent_vol / avg_vol if avg_vol > 0 else 1
        
        # 加速度
        if len(prices) >= 15:
            first = (prices[-8] - prices[-15]) / prices[-15] * 100 if prices[-15] > 0 else 0
            second = (prices[-1] - prices[-8]) / prices[-8] * 100 if prices[-8] > 0 else 0
            metrics['acceleration'] = second - first
        else:
            metrics['acceleration'] = 0
        
        # 动量
        if len(prices) >= 4:
            metrics['momentum'] = (prices[-1] - prices[-2]) - (prices[-3] - prices[-4])
        else:
            metrics['momentum'] = 0
        
        # 连涨
        consecutive = 0
        for i in range(len(prices) - 1, 0, -1):
            if prices[i] >= prices[i-1]:
                consecutive += 1
            else:
                break
        metrics['consecutive'] = consecutive
        
        metrics['price'] = prices[-1]
        
        return metrics
    
    def check_pump_signal(self, metrics: Dict, interval_type: IntervalType) -> tuple:
        """检查起爆信号"""
        params = self.PARAMS.get(interval_type, self.PARAMS[IntervalType.SHOCK])
        alert_params = params['alert_to_pump']
        
        score = 0
        reasons = []
        
        # 涨幅检查
        for key in ['min_gain_10s', 'min_gain_20s', 'min_gain_40s']:
            metric_key = key.replace('min_', '')
            if key in alert_params and metric_key in metrics:
                if metrics[metric_key] >= alert_params[key]:
                    score += 25
                    reasons.append(f"{metric_key}={metrics[metric_key]:.2f}%")
        
        # 量比检查
        if 'min_volume_ratio' in alert_params:
            if metrics.get('volume_ratio', 1) >= alert_params['min_volume_ratio']:
                score += 25
                reasons.append(f"量比{metrics['volume_ratio']:.1f}")
        
        # 加速度检查
        if 'min_acceleration' in alert_params:
            if metrics.get('acceleration', 0) >= alert_params['min_acceleration']:
                score += 25
                reasons.append("加速")
        
        # 连涨检查
        if 'min_consecutive' in alert_params:
            if metrics.get('consecutive', 0) >= alert_params['min_consecutive']:
                score += 15
                reasons.append(f"连涨{metrics['consecutive']}")
        
        should_pump = score >= 50
        return should_pump, score, "; ".join(reasons)
    
    def check_sell_signal(self, metrics: Dict, position: Position, current_price: float) -> tuple:
        """检查卖出信号"""
        params = self.PARAMS.get(position.interval_type, self.PARAMS[IntervalType.SHOCK])
        
        return_pct = (current_price - position.buy_price) / position.buy_price * 100
        
        # 更新峰值
        if current_price > position.peak_price:
            position.peak_price = current_price
        
        from_peak = (current_price - position.peak_price) / position.peak_price * 100
        
        # 1. 止损
        if return_pct <= -2.0:
            return True, f"止损({return_pct:.1f}%)"
        
        # 2. 从峰值回落
        slow_params = params.get('slow_to_sell', {})
        drop_threshold = slow_params.get('from_peak_drop', -1.0)
        if from_peak <= drop_threshold and return_pct > 0:
            return True, f"移动止盈(盈{return_pct:.1f}%,回落{abs(from_peak):.1f}%)"
        
        # 3. 减速信号
        hold_params = params.get('hold_to_slow', {})
        momentum_threshold = hold_params.get('momentum_drop', -0.1)
        if metrics.get('momentum', 0) < momentum_threshold:
            if return_pct > 0.5:
                return True, f"减速卖出(盈{return_pct:.1f}%)"
        
        return False, "持有"


def run_adaptive_backtest():
    """运行自适应回测"""
    print("="*70)
    print("自适应状态机回测")
    print("="*70)
    
    with open('../configs/module6_config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    db_config = config['database']
    
    engine = AdaptiveStateMachine(db_config)
    
    # 获取日期
    conn = psycopg2.connect(**db_config)
    with conn.cursor() as cur:
        cur.execute('''
            SELECT DISTINCT level1_date FROM market_data
            WHERE COALESCE(NULLIF(latest_price, 0), trade_price) > 0
            ORDER BY level1_date DESC LIMIT 5
        ''')
        dates = [str(r[0]) for r in cur.fetchall()]
    conn.close()
    
    print(f"测试日期: {dates}\n")
    
    all_trades = []
    
    for date in dates:
        print(f"回测 {date}...")
        
        conn = psycopg2.connect(**db_config)
        with conn.cursor() as cur:
            cur.execute('''
                SELECT level2_symbol FROM market_data
                WHERE level1_date = %s AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                GROUP BY level2_symbol HAVING COUNT(*) > 500
            ''', (date,))
            symbols = [r[0] for r in cur.fetchall()]
        
        if not symbols:
            conn.close()
            continue
        
        # 加载数据
        all_data = {}
        for symbol in symbols[:3]:  # 限制3个标的
            df = pd.read_sql('''
                SELECT 
                    COALESCE(push_time, trade_time) as time,
                    COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                    COALESCE(volume, trade_quantity, 1) as volume
                FROM market_data
                WHERE level2_symbol = %s AND level1_date = %s
                  AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                ORDER BY COALESCE(push_time, trade_time)
            ''', conn, params=(symbol, date))
            
            if not df.empty and len(df) > 100:
                df['time'] = pd.to_datetime(df['time'])
                all_data[symbol] = df
        
        conn.close()
        
        if not all_data:
            continue
        
        # 合并时间点（大步采样）
        all_times = set()
        for df in all_data.values():
            all_times.update(df['time'].tolist()[::10])
        all_times = sorted(all_times)
        
        # 回测
        trades = []
        position = None
        last_sell_time = None
        cooldown_sec = 120  # 卖出后冷却2分钟
        
        for current_time in all_times:
            # 冷却期检查
            if last_sell_time and (current_time - last_sell_time).total_seconds() < cooldown_sec:
                continue
            if position:
                # 有持仓
                symbol = position.symbol
                df = all_data.get(symbol)
                if df is None:
                    continue
                
                window = df[df['time'] <= current_time].tail(100)
                if len(window) < 20:
                    continue
                
                metrics = engine.calc_metrics(window)
                current_price = metrics.get('price', 0)
                
                if current_price <= 0:
                    continue
                
                should_sell, reason = engine.check_sell_signal(metrics, position, current_price)
                
                if should_sell:
                    return_pct = (current_price - position.buy_price) / position.buy_price * 100
                    trade = Trade(
                        symbol=symbol,
                        buy_price=position.buy_price,
                        sell_price=current_price,
                        return_pct=return_pct,
                        interval_type=position.interval_type.value,
                        reason=reason
                    )
                    trades.append(trade)
                    all_trades.append(trade)
                    
                    status = "✓" if return_pct > 0 else "✗"
                    print(f"  {status} {symbol}[{position.interval_type.value}] "
                          f"{position.buy_price:.2f}→{current_price:.2f} = {return_pct:+.2f}% ({reason})")
                    position = None
                    last_sell_time = current_time  # 更新冷却时间
            else:
                # 无持仓
                best = None
                
                for symbol, df in all_data.items():
                    window = df[df['time'] <= current_time].tail(100)
                    if len(window) < 30:
                        continue
                    
                    # 检测区间类型
                    interval_type = engine.detect_interval_type(window)
                    
                    # 只做强拉和趋势，跳过震荡
                    if interval_type == IntervalType.SHOCK:
                        continue
                    
                    # 计算指标
                    metrics = engine.calc_metrics(window)
                    
                    # 检查起爆信号
                    should_pump, score, reasons = engine.check_pump_signal(metrics, interval_type)
                    
                    if should_pump:
                        price = metrics.get('price', 0)
                        if price > 0 and (not best or score > best['score']):
                            best = {
                                'symbol': symbol,
                                'price': price,
                                'time': current_time,
                                'score': score,
                                'interval_type': interval_type,
                                'reasons': reasons
                            }
                
                if best:
                    position = Position(
                        symbol=best['symbol'],
                        buy_price=best['price'],
                        buy_time=best['time'],
                        peak_price=best['price'],
                        interval_type=best['interval_type'],
                        state=State.PUMP
                    )
                    print(f"  ▶ 买入 {best['symbol']}[{best['interval_type'].value}] @ {best['price']:.2f} ({best['reasons']})")
        
        # 收盘平仓
        if position:
            symbol = position.symbol
            df = all_data.get(symbol)
            if df is not None:
                price = df['price'].iloc[-1]
                return_pct = (price - position.buy_price) / position.buy_price * 100
                trade = Trade(
                    symbol=symbol,
                    buy_price=position.buy_price,
                    sell_price=price,
                    return_pct=return_pct,
                    interval_type=position.interval_type.value,
                    reason="收盘"
                )
                trades.append(trade)
                all_trades.append(trade)
                print(f"  📍 收盘 {symbol} {position.buy_price:.2f}→{price:.2f} = {return_pct:+.2f}%")
        
        day_return = sum(t.return_pct for t in trades)
        print(f"  日收益: {day_return:.2f}%\n")
    
    # 总结
    print("="*70)
    print("回测汇总")
    print("="*70)
    
    total_return = sum(t.return_pct for t in all_trades)
    wins = sum(1 for t in all_trades if t.return_pct > 0)
    
    print(f"总交易: {len(all_trades)}笔")
    print(f"胜率: {wins/len(all_trades)*100:.0f}%" if all_trades else "无交易")
    print(f"累计收益: {total_return:.2f}%")
    
    # 按类型统计
    print("\n按区间类型:")
    for it in ['强拉', '趋势', '震荡']:
        type_trades = [t for t in all_trades if t.interval_type == it]
        if type_trades:
            type_return = sum(t.return_pct for t in type_trades)
            type_wins = sum(1 for t in type_trades if t.return_pct > 0)
            print(f"  {it}: {len(type_trades)}笔, 胜率{type_wins/len(type_trades)*100:.0f}%, 收益{type_return:.2f}%")
    
    return {'trades': len(all_trades), 'return': total_return}


if __name__ == '__main__':
    run_adaptive_backtest()

