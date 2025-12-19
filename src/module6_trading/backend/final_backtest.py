#!/usr/bin/env python
# coding: utf-8
"""
最终版回测 - 整合所有优化
基于测试结论:
1. 买入: 2-3区间确认（平衡收益和稳定性）
2. 卖出: 不用固定止盈，等多区间下跌
3. 数据: 整合L1/L2/L10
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


class FinalStateMachine:
    """最终优化版状态机"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        
        # 基于测试的最优参数
        self.params = {
            'min_buy_confirm': 2,       # 买入最少确认区间
            'buy_gain_threshold': 0.8,  # 区间涨幅阈值
            'buy_volume_ratio': 1.2,    # 量比阈值
            'stop_loss': -2.0,          # 止损
            'trailing_stop': 1.5,       # 移动止盈回落%
            'min_sell_confirm': 3,      # 卖出最少下跌区间
            'sell_drop_threshold': -0.5,# 区间跌幅阈值
        }
        
        # 区间配置 (秒)
        self.intervals = [20, 40, 120, 300]
        
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def load_l10_signals(self, symbol: str, date: str) -> Dict:
        """加载L10挂单信号"""
        conn = self._get_connection()
        try:
            with conn.cursor() as cur:
                # 获取买卖盘压力
                cur.execute('''
                    SELECT 
                        side,
                        SUM(quantity) as total,
                        SUM(CASE WHEN quantity > 10000 THEN quantity ELSE 0 END) as big_qty
                    FROM order_book_detail
                    WHERE level2_symbol = %s AND level1_date = %s
                    GROUP BY side
                ''', (symbol, date))
                
                result = {'bid_pressure': 0, 'ask_pressure': 0, 'big_bid': 0, 'big_ask': 0}
                for row in cur.fetchall():
                    if row[0] == 'BID':
                        result['bid_pressure'] = row[1] or 0
                        result['big_bid'] = row[2] or 0
                    else:
                        result['ask_pressure'] = row[1] or 0
                        result['big_ask'] = row[2] or 0
                
                # 计算买卖压力比
                total = result['bid_pressure'] + result['ask_pressure']
                if total > 0:
                    result['buy_ratio'] = result['bid_pressure'] / total
                else:
                    result['buy_ratio'] = 0.5
                
                return result
        except:
            return {'bid_pressure': 0, 'ask_pressure': 0, 'buy_ratio': 0.5, 'big_bid': 0, 'big_ask': 0}
        finally:
            conn.close()
    
    def calc_interval_signals(self, df: pd.DataFrame, current_time) -> List[Dict]:
        """计算各区间信号"""
        signals = []
        
        for seconds in self.intervals:
            start_time = current_time - timedelta(seconds=seconds)
            interval_df = df[(df['time'] >= start_time) & (df['time'] <= current_time)]
            
            if len(interval_df) < 3:
                signals.append({'up': False, 'down': False, 'gain': 0, 'volume_ratio': 1})
                continue
            
            prices = interval_df['price'].values
            volumes = interval_df['volume'].values
            
            gain = (prices[-1] - prices[0]) / prices[0] * 100 if prices[0] > 0 else 0
            vol_ratio = volumes.sum() / max(1, df['volume'].mean() * len(interval_df))
            
            is_up = gain >= self.params['buy_gain_threshold'] and vol_ratio >= self.params['buy_volume_ratio']
            is_down = gain <= self.params['sell_drop_threshold']
            
            signals.append({
                'up': is_up,
                'down': is_down,
                'gain': gain,
                'volume_ratio': vol_ratio
            })
        
        return signals
    
    def check_buy(self, signals: List[Dict], l10: Dict = None) -> tuple:
        """检查买入信号"""
        up_count = sum(1 for s in signals if s['up'])
        
        # L10加成
        l10_bonus = False
        if l10 and l10.get('buy_ratio', 0.5) > 0.55:
            l10_bonus = True
        
        # 如果有L10买盘优势，降低确认要求
        required = self.params['min_buy_confirm']
        if l10_bonus:
            required = max(1, required - 1)
        
        should_buy = up_count >= required
        
        reasons = []
        if should_buy:
            reasons.append(f"{up_count}区间确认")
            if l10_bonus:
                reasons.append("L10买盘强")
        
        return should_buy, "; ".join(reasons)
    
    def check_sell(self, signals: List[Dict], buy_price: float, current_price: float, 
                   peak_price: float, l10: Dict = None) -> tuple:
        """检查卖出信号"""
        return_pct = (current_price - buy_price) / buy_price * 100
        from_peak = (current_price - peak_price) / peak_price * 100 if peak_price > 0 else 0
        
        # 1. 止损
        if return_pct <= self.params['stop_loss']:
            return True, f"止损({return_pct:.1f}%)"
        
        # 2. 移动止盈
        if return_pct > 1.0 and from_peak <= -self.params['trailing_stop']:
            return True, f"移动止盈(盈{return_pct:.1f}%,回落{abs(from_peak):.1f}%)"
        
        # 3. 多区间下跌
        down_count = sum(1 for s in signals if s['down'])
        
        # L10卖盘压力
        if l10 and l10.get('buy_ratio', 0.5) < 0.45:
            down_count += 1  # 相当于额外一个区间确认
        
        if down_count >= self.params['min_sell_confirm']:
            return True, f"多区间下跌({down_count}个,盈{return_pct:.1f}%)"
        
        return False, "持有"


def run_final_backtest():
    """运行最终回测"""
    print("="*70)
    print("最终优化版回测")
    print("="*70)
    
    # 加载配置
    with open('../configs/module6_config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    db_config = config['database']
    
    engine = FinalStateMachine(db_config)
    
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
    print(f"参数: {engine.params}")
    print()
    
    all_trades = []
    daily_results = []
    
    for date in dates:
        print(f"\n回测 {date}...")
        
        conn = psycopg2.connect(**db_config)
        
        # 获取标的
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
        
        # 加载L10数据
        l10_data = {}
        for symbol in all_data.keys():
            l10_data[symbol] = engine.load_l10_signals(symbol, date)
        
        # 合并时间点 (采样加速)
        all_times = set()
        for df in all_data.values():
            times = df['time'].tolist()
            all_times.update(times[::5])  # 每5个取1个
        all_times = sorted(all_times)
        
        print(f"  标的: {list(all_data.keys())}, 时间点: {len(all_times)}")
        
        # 回测
        trades = []
        position = None
        peak_price = 0
        cash = 100000
        
        for i, current_time in enumerate(all_times):
            if i % 500 == 0:
                print(f"  进度: {i}/{len(all_times)}")
            
            if position:
                # 有持仓
                symbol = position['symbol']
                df = all_data.get(symbol)
                if df is None:
                    continue
                
                window = df[df['time'] <= current_time].tail(300)
                if len(window) < 10:
                    continue
                
                current_price = window['price'].iloc[-1]
                if current_price > peak_price:
                    peak_price = current_price
                
                signals = engine.calc_interval_signals(window, current_time)
                l10 = l10_data.get(symbol, {})
                
                should_sell, reason = engine.check_sell(
                    signals, position['price'], current_price, peak_price, l10
                )
                
                if should_sell:
                    return_pct = (current_price - position['price']) / position['price'] * 100
                    trade = Trade(
                        symbol=symbol,
                        buy_price=position['price'],
                        buy_time=position['time'].strftime('%H:%M:%S'),
                        sell_price=current_price,
                        sell_time=current_time.strftime('%H:%M:%S'),
                        return_pct=return_pct,
                        reason=reason
                    )
                    trades.append(trade)
                    all_trades.append(trade)
                    
                    # 更新资金
                    cash = cash * (1 + return_pct / 100)
                    position = None
                    peak_price = 0
            else:
                # 无持仓
                best = None
                for symbol, df in all_data.items():
                    window = df[df['time'] <= current_time].tail(300)
                    if len(window) < 50:
                        continue
                    
                    signals = engine.calc_interval_signals(window, current_time)
                    l10 = l10_data.get(symbol, {})
                    
                    should_buy, reason = engine.check_buy(signals, l10)
                    
                    if should_buy:
                        price = window['price'].iloc[-1]
                        up_count = sum(1 for s in signals if s['up'])
                        if not best or up_count > best['count']:
                            best = {
                                'symbol': symbol,
                                'price': price,
                                'time': current_time,
                                'count': up_count,
                                'reason': reason
                            }
                
                if best:
                    position = {
                        'symbol': best['symbol'],
                        'price': best['price'],
                        'time': best['time']
                    }
                    peak_price = best['price']
                    print(f"  买入 {best['symbol']} @ {best['price']:.2f} ({best['reason']})")
        
        # 收盘平仓
        if position:
            symbol = position['symbol']
            df = all_data.get(symbol)
            if df is not None and not df.empty:
                price = df['price'].iloc[-1]
                return_pct = (price - position['price']) / position['price'] * 100
                trade = Trade(
                    symbol=symbol,
                    buy_price=position['price'],
                    buy_time=position['time'].strftime('%H:%M:%S'),
                    sell_price=price,
                    sell_time="15:00",
                    return_pct=return_pct,
                    reason="收盘"
                )
                trades.append(trade)
                all_trades.append(trade)
                cash = cash * (1 + return_pct / 100)
        
        # 日统计
        day_return = sum(t.return_pct for t in trades)
        day_wins = sum(1 for t in trades if t.return_pct > 0)
        daily_results.append({
            'date': date,
            'trades': len(trades),
            'wins': day_wins,
            'return': day_return
        })
        
        print(f"  {date}: {len(trades)}笔, 胜{day_wins}, 收益{day_return:.2f}%")
    
    # 总结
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
        print(f"  {d['date']}: {d['trades']}笔, 胜率{win_rate:.0f}%, 收益{d['return']:.2f}%")
    
    if all_trades:
        print("\n交易详情:")
        for i, t in enumerate(all_trades[-10:], 1):
            print(f"  {i}. {t.symbol} 买:{t.buy_price:.2f} 卖:{t.sell_price:.2f} 收益:{t.return_pct:.2f}% ({t.reason})")
    
    return {
        'total_trades': total_trades,
        'win_rate': total_wins/total_trades*100 if total_trades > 0 else 0,
        'total_return': total_return,
        'daily_results': daily_results
    }


if __name__ == '__main__':
    result = run_final_backtest()

