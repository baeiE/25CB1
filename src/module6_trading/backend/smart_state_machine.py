#!/usr/bin/env python
# coding: utf-8
"""
智能状态机 V2 - 增强起爆识别 + 移动区间
优化点：
1. 移动区间 - 滑动窗口动态计算
2. 起爆增强识别 - 量比+加速度+大单+连涨
3. 智能追高 - 配合量比允许追高
"""

import psycopg2
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
from enum import Enum
import yaml


class State(Enum):
    """状态定义"""
    WATCH = "观望"      # 等待机会
    ALERT = "预警"      # 发现信号
    PUMP = "起爆"       # 确认拉升
    HOLD = "持仓"       # 持有中
    SLOW = "减速"       # 涨势减弱
    SELL = "卖出"       # 卖出信号


@dataclass
class PumpSignal:
    """起爆信号"""
    strength: float      # 信号强度 0-100
    gain_pct: float      # 涨幅
    volume_ratio: float  # 量比
    acceleration: float  # 加速度
    big_order_ratio: float  # 大单占比
    consecutive_up: int  # 连涨次数
    reasons: List[str]   # 原因


@dataclass
class Position:
    symbol: str
    buy_price: float
    buy_time: datetime
    peak_price: float
    state: State
    pump_signal: PumpSignal


@dataclass
class Trade:
    symbol: str
    buy_price: float
    buy_time: str
    sell_price: float
    sell_time: str
    return_pct: float
    reason: str
    pump_strength: float


class SmartStateMachine:
    """智能状态机 - 移动区间 + 起爆增强"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        
        # 移动区间配置 (基础秒数, 权重)
        self.base_intervals = [
            (10, 0.15),   # 超短 - 抓瞬时爆发
            (20, 0.20),   # 短
            (40, 0.25),   # 中短
            (90, 0.20),   # 中
            (180, 0.15),  # 中长
            (300, 0.05),  # 长
        ]
        
        # 起爆识别参数
        self.pump_params = {
            # 涨幅阈值
            'min_gain': 0.5,           # 最小涨幅%
            'strong_gain': 1.5,        # 强势涨幅%
            'super_gain': 2.5,         # 超强涨幅%
            
            # 量比阈值
            'min_volume_ratio': 1.5,   # 最小量比
            'strong_volume_ratio': 3.0, # 强势量比
            'super_volume_ratio': 5.0,  # 超强量比
            
            # 加速度阈值
            'min_acceleration': 0.3,   # 最小加速度
            'strong_acceleration': 1.0, # 强加速
            
            # 大单阈值
            'big_order_amount': 50000, # 大单金额
            'min_big_ratio': 0.2,      # 最小大单占比
            'strong_big_ratio': 0.4,   # 强大单占比
            
            # 连涨
            'min_consecutive': 3,      # 最小连涨次数
            
            # 追高条件
            'chase_max_gain': 5.0,     # 最大追高涨幅%
            'chase_min_volume': 2.0,   # 追高最小量比
        }
        
        # 卖出参数
        self.sell_params = {
            'stop_loss': -2.0,         # 止损
            'trailing_start': 1.0,     # 开始移动止盈的盈利
            'trailing_stop': 1.2,      # 移动止盈回落%
            'min_sell_signals': 3,     # 最小卖出信号数
        }
        
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def calc_moving_interval(self, df: pd.DataFrame, current_time, base_seconds: int) -> Dict:
        """计算移动区间指标 - 滑动窗口"""
        # 动态调整窗口 - 根据波动率
        volatility = df['price'].pct_change().std() * 100 if len(df) > 10 else 1
        
        # 高波动时缩短窗口，低波动时延长
        adjust_factor = max(0.5, min(2.0, 1.0 / max(0.1, volatility)))
        actual_seconds = int(base_seconds * adjust_factor)
        
        start_time = current_time - timedelta(seconds=actual_seconds)
        interval_df = df[(df['time'] >= start_time) & (df['time'] <= current_time)]
        
        if len(interval_df) < 3:
            return {'valid': False}
        
        prices = interval_df['price'].values
        volumes = interval_df['volume'].values
        amounts = prices * volumes
        
        # 基础指标
        gain_pct = (prices[-1] - prices[0]) / prices[0] * 100 if prices[0] > 0 else 0
        
        # 量比 - 与全局平均比较
        total_volume = volumes.sum()
        avg_volume = df['volume'].mean() if len(df) > 0 else 1
        expected_volume = avg_volume * len(interval_df)
        volume_ratio = total_volume / expected_volume if expected_volume > 0 else 1
        
        # 加速度 - 涨幅的二阶导数
        if len(prices) >= 5:
            mid = len(prices) // 2
            first_half_gain = (prices[mid] - prices[0]) / prices[0] * 100 if prices[0] > 0 else 0
            second_half_gain = (prices[-1] - prices[mid]) / prices[mid] * 100 if prices[mid] > 0 else 0
            acceleration = second_half_gain - first_half_gain
        else:
            acceleration = 0
        
        # 大单检测
        big_threshold = self.pump_params['big_order_amount']
        big_amount = amounts[amounts > big_threshold].sum()
        total_amount = amounts.sum()
        big_order_ratio = big_amount / total_amount if total_amount > 0 else 0
        
        # 连涨计数
        consecutive_up = 0
        for i in range(len(prices) - 1, 0, -1):
            if prices[i] >= prices[i-1]:
                consecutive_up += 1
            else:
                break
        
        # 动量 (最近vs之前)
        if len(prices) >= 4:
            recent_gain = (prices[-1] - prices[-2]) / prices[-2] * 100 if prices[-2] > 0 else 0
            prev_gain = (prices[-3] - prices[-4]) / prices[-4] * 100 if prices[-4] > 0 else 0
            momentum = recent_gain - prev_gain
        else:
            momentum = 0
        
        return {
            'valid': True,
            'seconds': actual_seconds,
            'gain_pct': gain_pct,
            'volume_ratio': volume_ratio,
            'acceleration': acceleration,
            'big_order_ratio': big_order_ratio,
            'consecutive_up': consecutive_up,
            'momentum': momentum,
            'current_price': prices[-1],
        }
    
    def detect_pump(self, df: pd.DataFrame, current_time, l10_data: Dict = None) -> PumpSignal:
        """检测起爆信号 - 多维度综合判断"""
        reasons = []
        score = 0
        
        # 计算各区间指标
        interval_metrics = []
        for base_sec, weight in self.base_intervals:
            m = self.calc_moving_interval(df, current_time, base_sec)
            if m.get('valid'):
                m['weight'] = weight
                interval_metrics.append(m)
        
        if not interval_metrics:
            return PumpSignal(0, 0, 1, 0, 0, 0, [])
        
        # 综合涨幅 (加权)
        total_gain = sum(m['gain_pct'] * m['weight'] for m in interval_metrics)
        
        # 综合量比
        total_volume_ratio = sum(m['volume_ratio'] * m['weight'] for m in interval_metrics)
        
        # 综合加速度
        total_acceleration = sum(m['acceleration'] * m['weight'] for m in interval_metrics)
        
        # 大单占比
        total_big_ratio = sum(m['big_order_ratio'] * m['weight'] for m in interval_metrics)
        
        # 连涨 (取最大)
        max_consecutive = max(m['consecutive_up'] for m in interval_metrics)
        
        # === 起爆评分 ===
        
        # 1. 涨幅评分 (0-30分)
        p = self.pump_params
        if total_gain >= p['super_gain']:
            score += 30
            reasons.append(f"超强涨幅{total_gain:.1f}%")
        elif total_gain >= p['strong_gain']:
            score += 20
            reasons.append(f"强势涨幅{total_gain:.1f}%")
        elif total_gain >= p['min_gain']:
            score += 10
            reasons.append(f"涨幅{total_gain:.1f}%")
        
        # 2. 量比评分 (0-25分)
        if total_volume_ratio >= p['super_volume_ratio']:
            score += 25
            reasons.append(f"超强量比{total_volume_ratio:.1f}")
        elif total_volume_ratio >= p['strong_volume_ratio']:
            score += 18
            reasons.append(f"强量比{total_volume_ratio:.1f}")
        elif total_volume_ratio >= p['min_volume_ratio']:
            score += 10
            reasons.append(f"量比{total_volume_ratio:.1f}")
        
        # 3. 加速度评分 (0-20分)
        if total_acceleration >= p['strong_acceleration']:
            score += 20
            reasons.append("强加速")
        elif total_acceleration >= p['min_acceleration']:
            score += 10
            reasons.append("加速中")
        
        # 4. 大单评分 (0-15分)
        if total_big_ratio >= p['strong_big_ratio']:
            score += 15
            reasons.append(f"大单活跃{total_big_ratio*100:.0f}%")
        elif total_big_ratio >= p['min_big_ratio']:
            score += 8
            reasons.append(f"有大单{total_big_ratio*100:.0f}%")
        
        # 5. 连涨评分 (0-10分)
        if max_consecutive >= 5:
            score += 10
            reasons.append(f"连涨{max_consecutive}次")
        elif max_consecutive >= p['min_consecutive']:
            score += 5
            reasons.append(f"连涨{max_consecutive}")
        
        # 6. L10买盘加分 (0-10分)
        if l10_data and l10_data.get('buy_ratio', 0.5) > 0.6:
            score += 10
            reasons.append("L10买盘强")
        elif l10_data and l10_data.get('buy_ratio', 0.5) > 0.55:
            score += 5
            reasons.append("L10买盘优")
        
        # 7. 多区间确认加分
        up_intervals = sum(1 for m in interval_metrics if m['gain_pct'] >= p['min_gain'])
        if up_intervals >= 4:
            score += 10
            reasons.append(f"{up_intervals}区间确认")
        elif up_intervals >= 2:
            score += 5
            reasons.append(f"{up_intervals}区间确认")
        
        # === 追高保护机制 ===
        current_price = interval_metrics[0]['current_price'] if interval_metrics else 0
        
        # 1. 涨幅过大衰减
        if total_gain > p['chase_max_gain']:
            if total_volume_ratio >= p['chase_min_volume'] * 1.5 and total_acceleration > 0.5:
                reasons.append("超强量比追高")
            else:
                score = score * 0.4  # 强衰减
                reasons.append("涨幅过大风险")
        elif total_gain > 2.0:
            # 中等涨幅需要量比配合
            if total_volume_ratio < 1.5:
                score = score * 0.7
                reasons.append("涨幅量比不匹配")
        
        # 2. 高强度信号追高保护 (强度>75时额外检查)
        if score > 75:
            # 必须有加速度支撑
            if total_acceleration < 0.3:
                score = score * 0.8
                reasons.append("高位无加速")
            # 必须有足够量比
            if total_volume_ratio < 2.0:
                score = score * 0.8
                reasons.append("高位量比不足")
        
        return PumpSignal(
            strength=min(100, score),
            gain_pct=total_gain,
            volume_ratio=total_volume_ratio,
            acceleration=total_acceleration,
            big_order_ratio=total_big_ratio,
            consecutive_up=max_consecutive,
            reasons=reasons
        )
    
    def detect_sell_signal(self, df: pd.DataFrame, current_time, position: Position) -> Tuple[bool, str]:
        """检测卖出信号"""
        # 计算各区间指标
        interval_metrics = []
        for base_sec, weight in self.base_intervals:
            m = self.calc_moving_interval(df, current_time, base_sec)
            if m.get('valid'):
                m['weight'] = weight
                interval_metrics.append(m)
        
        if not interval_metrics:
            return False, "无数据"
        
        current_price = interval_metrics[0]['current_price']
        return_pct = (current_price - position.buy_price) / position.buy_price * 100
        
        # 更新峰值
        if current_price > position.peak_price:
            position.peak_price = current_price
        
        from_peak = (current_price - position.peak_price) / position.peak_price * 100
        
        # 1. 止损
        if return_pct <= self.sell_params['stop_loss']:
            return True, f"止损({return_pct:.1f}%)"
        
        # 2. 移动止盈
        if return_pct >= self.sell_params['trailing_start']:
            if from_peak <= -self.sell_params['trailing_stop']:
                return True, f"移动止盈(盈{return_pct:.1f}%,回落{abs(from_peak):.1f}%)"
        
        # 3. 多区间下跌信号
        sell_signals = 0
        for m in interval_metrics:
            if m['gain_pct'] <= -0.3:  # 区间下跌
                sell_signals += 1
            if m['momentum'] < -0.2:    # 动量转负
                sell_signals += 0.5
            if m['volume_ratio'] < 0.8: # 缩量
                sell_signals += 0.3
        
        if sell_signals >= self.sell_params['min_sell_signals']:
            return True, f"多信号卖出({sell_signals:.1f}个,盈{return_pct:.1f}%)"
        
        # 4. 加速度转负且盈利
        total_acceleration = sum(m['acceleration'] * m['weight'] for m in interval_metrics)
        if total_acceleration < -0.5 and return_pct > 0.5:
            return True, f"减速卖出(加速度{total_acceleration:.1f},盈{return_pct:.1f}%)"
        
        return False, "持有"
    
    def load_l10_data(self, symbol: str, date: str) -> Dict:
        """加载L10数据"""
        conn = self._get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute('''
                    SELECT side, SUM(quantity) as total
                    FROM order_book_detail
                    WHERE level2_symbol = %s AND level1_date = %s
                    GROUP BY side
                ''', (symbol, date))
                
                result = {'bid': 0, 'ask': 0}
                for row in cur.fetchall():
                    if row[0] == 'BID':
                        result['bid'] = row[1] or 0
                    else:
                        result['ask'] = row[1] or 0
                
                total = result['bid'] + result['ask']
                result['buy_ratio'] = result['bid'] / total if total > 0 else 0.5
                return result
        except:
            return {'buy_ratio': 0.5}
        finally:
            conn.close()


def run_smart_backtest():
    """运行智能回测"""
    print("="*70)
    print("智能状态机 V2 - 移动区间 + 起爆增强")
    print("="*70)
    
    with open('../configs/module6_config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    db_config = config['database']
    
    engine = SmartStateMachine(db_config)
    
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
    
    print(f"测试日期: {dates}")
    print(f"起爆阈值: 50分(弱) / 65分(中) / 80分(强)")
    print()
    
    all_trades = []
    daily_results = []
    
    # 起爆阈值 - 可调 (55太低交易太多,65更稳)
    PUMP_THRESHOLD = 65  # 起爆买入阈值
    
    for date in dates:
        print(f"\n{'='*50}")
        print(f"回测 {date}")
        print(f"{'='*50}")
        
        conn = psycopg2.connect(**db_config)
        
        with conn.cursor() as cur:
            cur.execute('''
                SELECT level2_symbol, COUNT(*) as cnt
                FROM market_data
                WHERE level1_date = %s AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                GROUP BY level2_symbol HAVING COUNT(*) > 500
                ORDER BY cnt DESC LIMIT 5
            ''', (date,))
            symbols = [r[0] for r in cur.fetchall()]
        
        if not symbols:
            conn.close()
            continue
        
        # 加载数据
        all_data = {}
        for symbol in symbols:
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
        
        # L10数据
        l10_data = {s: engine.load_l10_data(s, date) for s in all_data.keys()}
        
        # 合并时间点 (采样)
        all_times = set()
        for df in all_data.values():
            all_times.update(df['time'].tolist()[::5])
        all_times = sorted(all_times)
        
        print(f"标的: {list(all_data.keys())}, 时间点: {len(all_times)}")
        
        # 回测
        trades = []
        position = None
        
        for i, current_time in enumerate(all_times):
            if i % 500 == 0:
                print(f"  进度: {i}/{len(all_times)}", end="\r")
            
            if position:
                # 有持仓 - 检查卖出
                symbol = position.symbol
                df = all_data.get(symbol)
                if df is None:
                    continue
                
                window = df[df['time'] <= current_time].tail(500)
                if len(window) < 20:
                    continue
                
                should_sell, reason = engine.detect_sell_signal(window, current_time, position)
                
                if should_sell:
                    sell_price = window['price'].iloc[-1]
                    return_pct = (sell_price - position.buy_price) / position.buy_price * 100
                    
                    trade = Trade(
                        symbol=symbol,
                        buy_price=position.buy_price,
                        buy_time=position.buy_time.strftime('%H:%M:%S'),
                        sell_price=sell_price,
                        sell_time=current_time.strftime('%H:%M:%S'),
                        return_pct=return_pct,
                        reason=reason,
                        pump_strength=position.pump_signal.strength
                    )
                    trades.append(trade)
                    all_trades.append(trade)
                    
                    status = "✓" if return_pct > 0 else "✗"
                    print(f"  {status} 卖出 {symbol} @ {sell_price:.2f} 收益:{return_pct:.1f}% ({reason})")
                    
                    position = None
            else:
                # 无持仓 - 找起爆信号
                best_signal = None
                best_symbol = None
                
                for symbol, df in all_data.items():
                    window = df[df['time'] <= current_time].tail(500)
                    if len(window) < 50:
                        continue
                    
                    l10 = l10_data.get(symbol, {})
                    signal = engine.detect_pump(window, current_time, l10)
                    
                    if signal.strength >= PUMP_THRESHOLD:
                        if not best_signal or signal.strength > best_signal.strength:
                            best_signal = signal
                            best_symbol = symbol
                
                if best_signal and best_symbol:
                    df = all_data[best_symbol]
                    window = df[df['time'] <= current_time].tail(100)
                    buy_price = window['price'].iloc[-1]
                    
                    position = Position(
                        symbol=best_symbol,
                        buy_price=buy_price,
                        buy_time=current_time,
                        peak_price=buy_price,
                        state=State.PUMP,
                        pump_signal=best_signal
                    )
                    
                    print(f"  ▶ 买入 {best_symbol} @ {buy_price:.2f} 强度:{best_signal.strength:.0f}")
                    print(f"    原因: {'; '.join(best_signal.reasons[:4])}")
        
        # 收盘平仓
        if position:
            symbol = position.symbol
            df = all_data.get(symbol)
            if df is not None:
                sell_price = df['price'].iloc[-1]
                return_pct = (sell_price - position.buy_price) / position.buy_price * 100
                trade = Trade(
                    symbol=symbol,
                    buy_price=position.buy_price,
                    buy_time=position.buy_time.strftime('%H:%M:%S'),
                    sell_price=sell_price,
                    sell_time="15:00",
                    return_pct=return_pct,
                    reason="收盘",
                    pump_strength=position.pump_signal.strength
                )
                trades.append(trade)
                all_trades.append(trade)
                print(f"  📍 收盘 {symbol} @ {sell_price:.2f} 收益:{return_pct:.1f}%")
        
        # 日统计
        day_return = sum(t.return_pct for t in trades)
        day_wins = sum(1 for t in trades if t.return_pct > 0)
        daily_results.append({
            'date': date,
            'trades': len(trades),
            'wins': day_wins,
            'return': day_return
        })
        
        print(f"\n  日结: {len(trades)}笔, 胜{day_wins}, 收益{day_return:.2f}%")
    
    # === 总结 ===
    print("\n" + "="*70)
    print("回测结果汇总")
    print("="*70)
    
    total_trades = len(all_trades)
    total_wins = sum(1 for t in all_trades if t.return_pct > 0)
    total_return = sum(t.return_pct for t in all_trades)
    
    print(f"总交易数: {total_trades}")
    print(f"胜率: {total_wins/total_trades*100:.1f}%" if total_trades > 0 else "无交易")
    print(f"累计收益: {total_return:.2f}%")
    print(f"盈利天数: {sum(1 for d in daily_results if d['return'] > 0)}/{len(daily_results)}")
    
    print("\n日期明细:")
    for d in daily_results:
        win_rate = d['wins']/d['trades']*100 if d['trades'] > 0 else 0
        status = "✓" if d['return'] > 0 else "✗"
        print(f"  {status} {d['date']}: {d['trades']}笔, 胜率{win_rate:.0f}%, 收益{d['return']:.2f}%")
    
    if all_trades:
        print("\n交易详情 (最后10笔):")
        for t in all_trades[-10:]:
            status = "+" if t.return_pct > 0 else "-"
            print(f"  {status} {t.symbol} 买:{t.buy_price:.2f} 卖:{t.sell_price:.2f} "
                  f"收益:{t.return_pct:.2f}% 强度:{t.pump_strength:.0f} ({t.reason})")
    
    # 按起爆强度分析
    if all_trades:
        print("\n起爆强度分析:")
        for threshold in [50, 60, 70, 80]:
            filtered = [t for t in all_trades if t.pump_strength >= threshold]
            if filtered:
                avg_return = sum(t.return_pct for t in filtered) / len(filtered)
                win_rate = sum(1 for t in filtered if t.return_pct > 0) / len(filtered) * 100
                print(f"  强度≥{threshold}: {len(filtered)}笔, 胜率{win_rate:.0f}%, 平均收益{avg_return:.2f}%")
    
    return {'total_return': total_return, 'trades': total_trades}


if __name__ == '__main__':
    run_smart_backtest()

