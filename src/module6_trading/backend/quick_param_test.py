#!/usr/bin/env python
# coding: utf-8
"""
快速参数测试 - 验证关键参数对回测的影响
测试重点：
1. 买入确认区间数量
2. 止盈方式（固定vs多区间卖出）
3. L1/L2/L10数据使用情况
"""

import psycopg2
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from dataclasses import dataclass
from typing import Dict, List, Optional
import yaml

@dataclass
class Trade:
    symbol: str
    buy_price: float
    buy_time: str
    sell_price: float
    sell_time: str
    return_pct: float
    reason: str
    data_sources: str  # 记录使用了哪些数据源


class QuickStateMachine:
    """简化版状态机 - 用于快速参数测试"""
    
    def __init__(self, db_config: dict, min_confirm: int = 3, use_profit_target: bool = False, 
                 profit_target: float = 5.0, stop_loss: float = -2.0):
        self.db_config = db_config
        self.min_confirm = min_confirm
        self.use_profit_target = use_profit_target
        self.profit_target = profit_target
        self.stop_loss = stop_loss
        
        # 区间配置 - 指定数据源
        self.intervals = {
            'T1_20s': {'seconds': 20, 'source': 'L2'},
            'T2_40s': {'seconds': 40, 'source': 'L2'},
            'T3_2m': {'seconds': 120, 'source': 'L10'},
            'T4_5m': {'seconds': 300, 'source': 'L1'},
        }
        
        self.position = None
        self.trades = []
        self.data_usage = {'L1': 0, 'L2': 0, 'L10': 0}
        
    def _calc_interval_metrics(self, df: pd.DataFrame, seconds: int, source: str) -> Dict:
        """计算区间指标"""
        if df.empty or len(df) < 3:
            return {}
        
        latest_time = df['time'].max()
        start_time = latest_time - timedelta(seconds=seconds)
        interval_df = df[df['time'] >= start_time]
        
        if len(interval_df) < 2:
            return {}
        
        prices = interval_df['price'].values
        volumes = interval_df['volume'].values
        
        gain_pct = (prices[-1] - prices[0]) / prices[0] * 100 if prices[0] > 0 else 0
        volume_ratio = volumes.sum() / max(1, df['volume'].mean() * len(interval_df))
        
        # 动量
        if len(prices) >= 3:
            momentum = (prices[-1] - prices[-3]) / prices[-3] * 100 if prices[-3] > 0 else 0
        else:
            momentum = gain_pct
        
        self.data_usage[source] += 1
        
        return {
            'gain_pct': gain_pct,
            'volume_ratio': volume_ratio,
            'momentum': momentum,
            'current_price': prices[-1],
            'source': source
        }
    
    def check_buy_signal(self, all_metrics: Dict) -> tuple:
        """检查买入信号 - 需要min_confirm个区间确认"""
        confirmed = 0
        reasons = []
        sources = set()
        
        for interval, metrics in all_metrics.items():
            if not metrics:
                continue
            
            gain = metrics.get('gain_pct', 0)
            vol = metrics.get('volume_ratio', 1)
            
            # 确认条件：涨幅>0.8% 且 量比>1.2
            if gain >= 0.8 and vol >= 1.2:
                confirmed += 1
                reasons.append(f"{interval}涨{gain:.1f}%")
                sources.add(metrics.get('source', 'L1'))
        
        should_buy = confirmed >= self.min_confirm
        return should_buy, confirmed, "; ".join(reasons), ",".join(sources)
    
    def check_sell_signal(self, all_metrics: Dict, buy_price: float, peak_price: float) -> tuple:
        """检查卖出信号"""
        current_price = 0
        for m in all_metrics.values():
            if m and m.get('current_price', 0) > 0:
                current_price = m['current_price']
                break
        
        if current_price <= 0:
            return False, "无价格"
        
        return_pct = (current_price - buy_price) / buy_price * 100
        from_peak = (current_price - peak_price) / peak_price * 100 if peak_price > 0 else 0
        
        # 1. 固定止损
        if return_pct <= self.stop_loss:
            return True, f"止损({return_pct:.1f}%)"
        
        # 2. 固定止盈（可选）
        if self.use_profit_target and return_pct >= self.profit_target:
            return True, f"止盈({return_pct:.1f}%)"
        
        # 3. 移动止盈
        if return_pct > 1.0 and from_peak <= -1.5:
            return True, f"移动止盈(盈利{return_pct:.1f}%,从峰值-{abs(from_peak):.1f}%)"
        
        # 4. 多区间卖出条件
        sell_count = 0
        for interval, metrics in all_metrics.items():
            if not metrics:
                continue
            if metrics.get('gain_pct', 0) <= -0.5 or metrics.get('momentum', 0) < -0.3:
                sell_count += 1
        
        if sell_count >= 3:
            return True, f"多区间下跌({sell_count}个,盈利{return_pct:.1f}%)"
        
        return False, "持有"


def run_test(db_config: dict, min_confirm: int, use_profit_target: bool, 
             profit_target: float = 5.0, dates: List[str] = None) -> Dict:
    """运行单次测试"""
    engine = QuickStateMachine(db_config, min_confirm, use_profit_target, profit_target)
    
    total_return = 0
    total_trades = 0
    wins = 0
    trades = []
    
    for date in dates:
        conn = psycopg2.connect(**db_config)
        
        # 获取标的
        with conn.cursor() as cur:
            cur.execute('''
                SELECT level2_symbol, COUNT(*) 
                FROM market_data
                WHERE level1_date = %s AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                GROUP BY level2_symbol HAVING COUNT(*) > 500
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
        
        # 合并时间点
        all_times = set()
        for df in all_data.values():
            all_times.update(df['time'].tolist())
        all_times = sorted(all_times)
        
        # 状态
        position = None
        peak_price = 0
        
        # 遍历
        for current_time in all_times:
            if position:
                # 有持仓
                symbol = position['symbol']
                if symbol in all_data:
                    df = all_data[symbol]
                    window = df[df['time'] <= current_time].tail(500)
                    
                    metrics = {}
                    for interval, cfg in engine.intervals.items():
                        metrics[interval] = engine._calc_interval_metrics(window, cfg['seconds'], cfg['source'])
                    
                    price = None
                    for m in metrics.values():
                        if m and m.get('current_price', 0) > 0:
                            price = m['current_price']
                            break
                    
                    if price and price > peak_price:
                        peak_price = price
                    
                    should_sell, reason = engine.check_sell_signal(metrics, position['buy_price'], peak_price)
                    
                    if should_sell and price:
                        return_pct = (price - position['buy_price']) / position['buy_price'] * 100
                        trade = Trade(
                            symbol=symbol,
                            buy_price=position['buy_price'],
                            buy_time=position['buy_time'].strftime('%H:%M:%S'),
                            sell_price=price,
                            sell_time=current_time.strftime('%H:%M:%S'),
                            return_pct=return_pct,
                            reason=reason,
                            data_sources=position.get('sources', '')
                        )
                        trades.append(trade)
                        position = None
                        peak_price = 0
            else:
                # 无持仓 - 找买入机会
                best = None
                for symbol, df in all_data.items():
                    window = df[df['time'] <= current_time].tail(500)
                    if len(window) < 50:
                        continue
                    
                    metrics = {}
                    for interval, cfg in engine.intervals.items():
                        metrics[interval] = engine._calc_interval_metrics(window, cfg['seconds'], cfg['source'])
                    
                    should_buy, confirmed, reasons, sources = engine.check_buy_signal(metrics)
                    
                    if should_buy:
                        price = None
                        for m in metrics.values():
                            if m and m.get('current_price', 0) > 0:
                                price = m['current_price']
                                break
                        
                        if price and (not best or confirmed > best['confirmed']):
                            best = {
                                'symbol': symbol,
                                'price': price,
                                'time': current_time,
                                'confirmed': confirmed,
                                'sources': sources
                            }
                
                if best:
                    position = {
                        'symbol': best['symbol'],
                        'buy_price': best['price'],
                        'buy_time': best['time'],
                        'sources': best['sources']
                    }
                    peak_price = best['price']
        
        # 收盘平仓
        if position:
            symbol = position['symbol']
            if symbol in all_data:
                price = all_data[symbol]['price'].iloc[-1]
                return_pct = (price - position['buy_price']) / position['buy_price'] * 100
                trade = Trade(
                    symbol=symbol,
                    buy_price=position['buy_price'],
                    buy_time=position['buy_time'].strftime('%H:%M:%S'),
                    sell_price=price,
                    sell_time="15:00",
                    return_pct=return_pct,
                    reason="收盘",
                    data_sources=position.get('sources', '')
                )
                trades.append(trade)
    
    # 统计
    total_return = sum(t.return_pct for t in trades)
    total_trades = len(trades)
    wins = sum(1 for t in trades if t.return_pct > 0)
    
    return {
        'total_return': total_return,
        'total_trades': total_trades,
        'win_rate': wins / total_trades * 100 if total_trades > 0 else 0,
        'wins': wins,
        'data_usage': engine.data_usage,
        'trades': trades
    }


def main():
    print("="*80)
    print("快速参数测试 - 验证关键参数")
    print("="*80)
    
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
        dates = [str(r[0]) for r in cur.fetchall()]
    conn.close()
    
    print(f"测试日期: {dates}")
    print()
    
    # 测试不同参数
    tests = [
        # 确认区间数测试
        {'name': '2区间确认+无止盈', 'min_confirm': 2, 'use_profit': False},
        {'name': '3区间确认+无止盈', 'min_confirm': 3, 'use_profit': False},
        {'name': '4区间确认+无止盈', 'min_confirm': 4, 'use_profit': False},
        
        # 止盈方式测试
        {'name': '3区间+5%止盈', 'min_confirm': 3, 'use_profit': True, 'target': 5.0},
        {'name': '3区间+3%止盈', 'min_confirm': 3, 'use_profit': True, 'target': 3.0},
        {'name': '3区间+无止盈', 'min_confirm': 3, 'use_profit': False},
    ]
    
    print(f"{'配置':<25} {'交易':<8} {'胜率':<10} {'收益':<12} {'L1':<8} {'L2':<8} {'L10':<8}")
    print("-"*80)
    
    results = []
    
    for t in tests:
        result = run_test(
            db_config,
            min_confirm=t['min_confirm'],
            use_profit_target=t['use_profit'],
            profit_target=t.get('target', 5.0),
            dates=dates
        )
        
        usage = result['data_usage']
        print(f"{t['name']:<25} {result['total_trades']:<8} {result['win_rate']:<10.1f}% {result['total_return']:<12.2f}% {usage['L1']:<8} {usage['L2']:<8} {usage['L10']:<8}")
        
        results.append({
            'name': t['name'],
            'trades': result['total_trades'],
            'win_rate': result['win_rate'],
            'return': result['total_return'],
            'usage': usage
        })
    
    print("-"*80)
    
    # 找最优
    best = max(results, key=lambda x: x['return'])
    print(f"\n最优配置: {best['name']}")
    print(f"累计收益: {best['return']:.2f}%, 胜率: {best['win_rate']:.1f}%, 交易数: {best['trades']}")
    print(f"数据使用 - L1: {best['usage']['L1']}, L2: {best['usage']['L2']}, L10: {best['usage']['L10']}")
    
    # 详细分析
    print("\n" + "="*80)
    print("分析结论")
    print("="*80)
    
    # 区间确认数分析
    confirm_results = [r for r in results if '无止盈' in r['name'] and '区间确认' in r['name']]
    if confirm_results:
        best_confirm = max(confirm_results, key=lambda x: x['return'])
        print(f"1. 区间确认数: {best_confirm['name']} 最优")
    
    # 止盈方式分析
    profit_results = [r for r in results if '3区间' in r['name']]
    if profit_results:
        best_profit = max(profit_results, key=lambda x: x['return'])
        print(f"2. 止盈方式: {best_profit['name']} 最优")
    
    # 数据使用分析
    total_l1 = sum(r['usage']['L1'] for r in results)
    total_l2 = sum(r['usage']['L2'] for r in results)
    total_l10 = sum(r['usage']['L10'] for r in results)
    total = total_l1 + total_l2 + total_l10
    print(f"3. 数据使用比例: L1={total_l1/total*100:.0f}%, L2={total_l2/total*100:.0f}%, L10={total_l10/total*100:.0f}%")


if __name__ == '__main__':
    main()


