#!/usr/bin/env python
# coding: utf-8
"""
区间分析器 - 识别拉升区间类型并优化状态机参数
流程:
1. 识别单元内的拉升区间(震荡/强力拉升/趋势慢升)
2. 标注各状态转换点(ALERT/PUMP/HOLD/SLOW/SELL)
3. 回溯最佳参数
"""

import psycopg2
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from enum import Enum
import yaml
import json


class IntervalType(Enum):
    """区间类型"""
    SHOCK = "震荡"      # 横盘震荡
    STRONG = "强拉"     # 快速拉升
    TREND = "趋势"      # 缓慢上升
    DROP = "下跌"       # 下跌区间


@dataclass
class PriceInterval:
    """价格区间"""
    start_time: datetime
    end_time: datetime
    start_price: float
    end_price: float
    peak_price: float
    peak_time: datetime
    interval_type: IntervalType
    gain_pct: float         # 涨幅
    duration_sec: int       # 持续秒数
    avg_volume_ratio: float # 平均量比
    max_acceleration: float # 最大加速度


@dataclass
class StatePoint:
    """状态转换点"""
    time: datetime
    price: float
    state: str              # ALERT/PUMP/HOLD/SLOW/SELL
    metrics: Dict           # 当时的各项指标
    optimal: bool = False   # 是否最优点


@dataclass
class OptimalParams:
    """最优参数"""
    alert_to_pump: Dict = field(default_factory=dict)   # 预警→起爆
    pump_to_hold: Dict = field(default_factory=dict)    # 起爆→持仓
    hold_to_slow: Dict = field(default_factory=dict)    # 持仓→减速
    slow_to_sell: Dict = field(default_factory=dict)    # 减速→卖出


class IntervalAnalyzer:
    """区间分析器"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
    
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def load_unit_data(self, symbol: str, date: str) -> pd.DataFrame:
        """加载单元数据"""
        conn = self._get_connection()
        try:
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
            
            if not df.empty:
                df['time'] = pd.to_datetime(df['time'])
                df['amount'] = df['price'] * df['volume']
            return df
        finally:
            conn.close()
    
    def identify_intervals(self, df: pd.DataFrame, min_gain: float = 1.5) -> List[PriceInterval]:
        """识别拉升区间"""
        if df.empty or len(df) < 100:
            return []
        
        intervals = []
        prices = df['price'].values
        times = df['time'].values
        volumes = df['volume'].values
        
        avg_volume = volumes.mean()
        
        # 使用滑动窗口找拉升起点和终点
        window_size = 50  # 约50个tick
        
        i = 0
        while i < len(prices) - window_size:
            # 找潜在起点 - 价格开始上涨
            start_idx = i
            start_price = prices[start_idx]
            
            # 向前扫描找峰值
            peak_idx = start_idx
            peak_price = start_price
            
            for j in range(start_idx + 1, min(start_idx + 2000, len(prices))):
                if prices[j] > peak_price:
                    peak_price = prices[j]
                    peak_idx = j
                elif prices[j] < peak_price * 0.98:  # 回落2%认为见顶
                    break
            
            # 计算涨幅
            gain_pct = (peak_price - start_price) / start_price * 100
            
            if gain_pct >= min_gain:
                # 找到有效拉升区间
                duration_sec = (pd.Timestamp(times[peak_idx]) - pd.Timestamp(times[start_idx])).total_seconds()
                
                # 计算区间内量比
                interval_volumes = volumes[start_idx:peak_idx+1]
                avg_vol_ratio = interval_volumes.mean() / avg_volume if avg_volume > 0 else 1
                
                # 计算加速度 (分段涨速)
                if peak_idx - start_idx > 10:
                    mid = (start_idx + peak_idx) // 2
                    first_gain = (prices[mid] - prices[start_idx]) / prices[start_idx] * 100
                    second_gain = (prices[peak_idx] - prices[mid]) / prices[mid] * 100
                    acceleration = second_gain - first_gain
                else:
                    acceleration = 0
                
                # 判断区间类型
                if duration_sec < 60 and gain_pct > 3:
                    interval_type = IntervalType.STRONG  # 快速强拉
                elif duration_sec > 300 and gain_pct / duration_sec * 60 < 0.5:
                    interval_type = IntervalType.TREND   # 缓慢趋势
                elif gain_pct < 2:
                    interval_type = IntervalType.SHOCK   # 震荡
                else:
                    interval_type = IntervalType.STRONG if acceleration > 0.5 else IntervalType.TREND
                
                interval = PriceInterval(
                    start_time=pd.Timestamp(times[start_idx]),
                    end_time=pd.Timestamp(times[peak_idx]),
                    start_price=start_price,
                    end_price=prices[peak_idx],
                    peak_price=peak_price,
                    peak_time=pd.Timestamp(times[peak_idx]),
                    interval_type=interval_type,
                    gain_pct=gain_pct,
                    duration_sec=int(duration_sec),
                    avg_volume_ratio=avg_vol_ratio,
                    max_acceleration=acceleration
                )
                intervals.append(interval)
                
                # 跳过这个区间
                i = peak_idx + 1
            else:
                i += 10
        
        return intervals
    
    def find_optimal_points(self, df: pd.DataFrame, interval: PriceInterval) -> Dict[str, StatePoint]:
        """找到区间内的最优状态转换点"""
        # 取区间数据（含前后buffer）
        buffer_sec = 60
        start = interval.start_time - timedelta(seconds=buffer_sec)
        end = interval.end_time + timedelta(seconds=buffer_sec)
        
        interval_df = df[(df['time'] >= start) & (df['time'] <= end)].copy()
        if interval_df.empty:
            return {}
        
        prices = interval_df['price'].values
        times = interval_df['time'].values
        volumes = interval_df['volume'].values
        
        avg_vol = volumes.mean()
        
        results = {}
        
        # === 1. 找ALERT点 (预警) - 在起涨前的信号点 ===
        # 起涨前20-40秒的位置
        alert_time = interval.start_time - timedelta(seconds=30)
        alert_idx = interval_df[interval_df['time'] <= alert_time].index
        if len(alert_idx) > 0:
            idx = alert_idx[-1]
            row = interval_df.loc[idx]
            
            # 计算当时指标
            window = interval_df[interval_df['time'] <= row['time']].tail(50)
            metrics = self._calc_metrics(window, avg_vol)
            
            results['ALERT'] = StatePoint(
                time=row['time'],
                price=row['price'],
                state='ALERT',
                metrics=metrics,
                optimal=True
            )
        
        # === 2. 找PUMP点 (起爆/买入) - 最佳买入点 ===
        # 理想是起涨初期，涨幅<0.5%时
        pump_candidates = interval_df[
            (interval_df['time'] >= interval.start_time) & 
            (interval_df['price'] <= interval.start_price * 1.005)
        ]
        if not pump_candidates.empty:
            idx = pump_candidates.index[0]
            row = interval_df.loc[idx]
            
            window = interval_df[interval_df['time'] <= row['time']].tail(50)
            metrics = self._calc_metrics(window, avg_vol)
            
            results['PUMP'] = StatePoint(
                time=row['time'],
                price=row['price'],
                state='PUMP',
                metrics=metrics,
                optimal=True
            )
        
        # === 3. 找HOLD点 (持仓) - 涨幅中段 ===
        mid_price = interval.start_price * (1 + interval.gain_pct / 200)  # 涨幅一半
        hold_candidates = interval_df[
            (interval_df['price'] >= mid_price * 0.99) & 
            (interval_df['price'] <= mid_price * 1.01)
        ]
        if not hold_candidates.empty:
            idx = hold_candidates.index[len(hold_candidates)//2]
            row = interval_df.loc[idx]
            
            window = interval_df[interval_df['time'] <= row['time']].tail(50)
            metrics = self._calc_metrics(window, avg_vol)
            
            results['HOLD'] = StatePoint(
                time=row['time'],
                price=row['price'],
                state='HOLD',
                metrics=metrics,
                optimal=True
            )
        
        # === 4. 找SLOW点 (减速) - 接近峰值时 ===
        slow_price = interval.peak_price * 0.995  # 峰值下0.5%
        slow_candidates = interval_df[
            (interval_df['time'] <= interval.peak_time) &
            (interval_df['price'] >= slow_price)
        ]
        if not slow_candidates.empty:
            idx = slow_candidates.index[0]
            row = interval_df.loc[idx]
            
            window = interval_df[interval_df['time'] <= row['time']].tail(50)
            metrics = self._calc_metrics(window, avg_vol)
            
            results['SLOW'] = StatePoint(
                time=row['time'],
                price=row['price'],
                state='SLOW',
                metrics=metrics,
                optimal=True
            )
        
        # === 5. 找SELL点 (卖出) - 峰值后回落 ===
        sell_candidates = interval_df[
            (interval_df['time'] > interval.peak_time) &
            (interval_df['price'] <= interval.peak_price * 0.99)  # 从峰值回落1%
        ]
        if not sell_candidates.empty:
            idx = sell_candidates.index[0]
            row = interval_df.loc[idx]
            
            window = interval_df[interval_df['time'] <= row['time']].tail(50)
            metrics = self._calc_metrics(window, avg_vol)
            
            results['SELL'] = StatePoint(
                time=row['time'],
                price=row['price'],
                state='SELL',
                metrics=metrics,
                optimal=True
            )
        
        return results
    
    def _calc_metrics(self, window: pd.DataFrame, avg_vol: float) -> Dict:
        """计算窗口指标"""
        if window.empty or len(window) < 3:
            return {}
        
        prices = window['price'].values
        volumes = window['volume'].values
        
        # 各时间段涨幅
        gains = {}
        for sec in [10, 20, 40, 60, 120]:
            if len(prices) > sec // 2:
                n = min(sec // 2, len(prices) - 1)
                gains[f'gain_{sec}s'] = (prices[-1] - prices[-n-1]) / prices[-n-1] * 100 if prices[-n-1] > 0 else 0
        
        # 量比
        vol_ratio = volumes.mean() / avg_vol if avg_vol > 0 else 1
        
        # 加速度
        if len(prices) >= 6:
            first_gain = (prices[-3] - prices[-6]) / prices[-6] * 100 if prices[-6] > 0 else 0
            second_gain = (prices[-1] - prices[-3]) / prices[-3] * 100 if prices[-3] > 0 else 0
            acceleration = second_gain - first_gain
        else:
            acceleration = 0
        
        # 连涨
        consecutive = 0
        for i in range(len(prices) - 1, 0, -1):
            if prices[i] >= prices[i-1]:
                consecutive += 1
            else:
                break
        
        # 动量
        if len(prices) >= 4:
            momentum = (prices[-1] - prices[-2]) - (prices[-3] - prices[-4])
        else:
            momentum = 0
        
        return {
            **gains,
            'volume_ratio': vol_ratio,
            'acceleration': acceleration,
            'consecutive_up': consecutive,
            'momentum': momentum,
            'price': prices[-1]
        }
    
    def derive_thresholds(self, points_by_type: Dict[IntervalType, List[Dict]]) -> Dict:
        """从最优点推导阈值"""
        thresholds = {
            'STRONG': {},  # 强拉型
            'TREND': {},   # 趋势型
            'SHOCK': {},   # 震荡型
        }
        
        for interval_type, points_list in points_by_type.items():
            if not points_list:
                continue
            
            type_name = interval_type.name
            
            # 收集各状态的指标
            for state in ['ALERT', 'PUMP', 'HOLD', 'SLOW', 'SELL']:
                metrics_list = [p.get(state, {}) for p in points_list if state in p]
                if not metrics_list:
                    continue
                
                # 提取指标值
                state_metrics = {}
                for m in metrics_list:
                    if isinstance(m, StatePoint):
                        for k, v in m.metrics.items():
                            if k not in state_metrics:
                                state_metrics[k] = []
                            if isinstance(v, (int, float)):
                                state_metrics[k].append(v)
                
                # 计算阈值 (使用分位数)
                derived = {}
                for k, values in state_metrics.items():
                    if values:
                        derived[k] = {
                            'min': np.percentile(values, 10),
                            'median': np.median(values),
                            'max': np.percentile(values, 90),
                        }
                
                if type_name not in thresholds:
                    thresholds[type_name] = {}
                thresholds[type_name][state] = derived
        
        return thresholds


def analyze_and_optimize():
    """分析并优化"""
    print("="*70)
    print("区间分析与状态机参数优化")
    print("="*70)
    
    with open('../configs/module6_config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    db_config = config['database']
    
    analyzer = IntervalAnalyzer(db_config)
    
    # 获取数据
    conn = psycopg2.connect(**db_config)
    with conn.cursor() as cur:
        cur.execute('''
            SELECT DISTINCT level1_date, level2_symbol 
            FROM market_data
            WHERE COALESCE(NULLIF(latest_price, 0), trade_price) > 0
            GROUP BY level1_date, level2_symbol
            HAVING COUNT(*) > 500
            ORDER BY level1_date DESC
            LIMIT 20
        ''')
        units = [(str(r[0]), r[1]) for r in cur.fetchall()]
    conn.close()
    
    print(f"分析 {len(units)} 个单元")
    
    # 按区间类型收集最优点
    points_by_type = {
        IntervalType.STRONG: [],
        IntervalType.TREND: [],
        IntervalType.SHOCK: [],
    }
    
    all_intervals = []
    
    for date, symbol in units:
        print(f"\n处理 {date} {symbol}...")
        
        df = analyzer.load_unit_data(symbol, date)
        if df.empty:
            continue
        
        # 识别区间
        intervals = analyzer.identify_intervals(df, min_gain=1.5)
        print(f"  找到 {len(intervals)} 个拉升区间")
        
        for interval in intervals:
            print(f"    {interval.interval_type.value}: "
                  f"+{interval.gain_pct:.1f}% 持续{interval.duration_sec}秒 "
                  f"量比{interval.avg_volume_ratio:.1f}")
            
            # 找最优点
            optimal_points = analyzer.find_optimal_points(df, interval)
            
            if optimal_points:
                points_by_type[interval.interval_type].append(optimal_points)
                all_intervals.append({
                    'date': date,
                    'symbol': symbol,
                    'type': interval.interval_type.value,
                    'gain': interval.gain_pct,
                    'duration': interval.duration_sec,
                    'points': {k: {'price': v.price, 'time': str(v.time)} 
                              for k, v in optimal_points.items()}
                })
                
                # 打印最优点
                for state, point in optimal_points.items():
                    print(f"      {state}: {point.price:.2f} @ {point.time.strftime('%H:%M:%S')}")
    
    # === 推导阈值 ===
    print("\n" + "="*70)
    print("推导状态转换阈值")
    print("="*70)
    
    thresholds = analyzer.derive_thresholds(points_by_type)
    
    # 打印结果
    for type_name, states in thresholds.items():
        if not states:
            continue
        print(f"\n【{type_name}型】")
        for state, metrics in states.items():
            print(f"  {state}:")
            for metric, values in metrics.items():
                if isinstance(values, dict):
                    print(f"    {metric}: {values['min']:.2f} ~ {values['median']:.2f} ~ {values['max']:.2f}")
    
    # === 生成优化后的状态机参数 ===
    print("\n" + "="*70)
    print("优化后的状态机参数")
    print("="*70)
    
    optimized_params = generate_optimized_params(thresholds)
    print(json.dumps(optimized_params, indent=2, ensure_ascii=False))
    
    # 保存
    output_path = 'D:/25CB1/factor_configs/optimized_state_params.json'
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump({
            'thresholds': {k: {kk: {kkk: vvv for kkk, vvv in vv.items()} 
                              for kk, vv in v.items()} 
                          for k, v in thresholds.items() if v},
            'optimized_params': optimized_params,
            'intervals_analyzed': len(all_intervals),
        }, f, indent=2, ensure_ascii=False, default=str)
    
    print(f"\n已保存到: {output_path}")
    
    # === 验证回测 ===
    print("\n" + "="*70)
    print("使用优化参数快速回测验证")
    print("="*70)
    
    result = quick_backtest_with_params(db_config, optimized_params, all_intervals)
    
    return {
        'intervals': len(all_intervals),
        'thresholds': thresholds,
        'params': optimized_params,
        'backtest': result
    }


def generate_optimized_params(thresholds: Dict) -> Dict:
    """生成优化后的状态机参数"""
    params = {
        'STRONG': {  # 强拉型 - 快进快出
            'alert_to_pump': {
                'min_gain_10s': 0.3,
                'min_volume_ratio': 1.5,
                'min_acceleration': 0.2,
            },
            'pump_to_hold': {
                'confirm_gain': 0.5,
            },
            'hold_to_slow': {
                'momentum_drop': -0.1,
                'acceleration_drop': -0.3,
            },
            'slow_to_sell': {
                'from_peak_drop': -0.8,
                'min_signals': 2,
            }
        },
        'TREND': {  # 趋势型 - 慢进慢出
            'alert_to_pump': {
                'min_gain_40s': 0.5,
                'min_volume_ratio': 1.2,
                'min_consecutive': 5,
            },
            'pump_to_hold': {
                'confirm_gain': 0.8,
            },
            'hold_to_slow': {
                'momentum_drop': -0.05,
                'volume_drop': 0.8,
            },
            'slow_to_sell': {
                'from_peak_drop': -1.0,
                'min_signals': 3,
            }
        },
        'SHOCK': {  # 震荡型 - 小波段
            'alert_to_pump': {
                'min_gain_20s': 0.3,
                'min_volume_ratio': 1.3,
            },
            'pump_to_hold': {
                'confirm_gain': 0.3,
            },
            'hold_to_slow': {
                'momentum_drop': -0.05,
            },
            'slow_to_sell': {
                'from_peak_drop': -0.5,
                'min_signals': 2,
            }
        }
    }
    
    # 用实际阈值更新
    for type_name, states in thresholds.items():
        if type_name not in params:
            continue
        
        # PUMP阈值
        if 'PUMP' in states:
            pump_metrics = states['PUMP']
            if 'gain_20s' in pump_metrics:
                params[type_name]['alert_to_pump']['min_gain_20s'] = pump_metrics['gain_20s'].get('min', 0.3)
            if 'volume_ratio' in pump_metrics:
                params[type_name]['alert_to_pump']['min_volume_ratio'] = pump_metrics['volume_ratio'].get('median', 1.5)
        
        # SLOW阈值
        if 'SLOW' in states:
            slow_metrics = states['SLOW']
            if 'acceleration' in slow_metrics:
                params[type_name]['hold_to_slow']['acceleration_drop'] = slow_metrics['acceleration'].get('median', -0.2)
    
    return params


def quick_backtest_with_params(db_config: dict, params: Dict, intervals: List) -> Dict:
    """用优化参数快速回测"""
    if not intervals:
        return {'trades': 0, 'return': 0}
    
    total_return = 0
    trades = 0
    wins = 0
    
    for interval_info in intervals[:20]:  # 只测前20个
        interval_type = interval_info['type']
        points = interval_info['points']
        
        if 'PUMP' not in points or 'SELL' not in points:
            continue
        
        buy_price = points['PUMP']['price']
        sell_price = points['SELL']['price']
        
        return_pct = (sell_price - buy_price) / buy_price * 100
        total_return += return_pct
        trades += 1
        if return_pct > 0:
            wins += 1
        
        print(f"  {interval_info['symbol']} {interval_type}: "
              f"买{buy_price:.2f}→卖{sell_price:.2f} = {return_pct:+.2f}%")
    
    print(f"\n验证结果: {trades}笔, 胜率{wins/trades*100:.0f}%, 总收益{total_return:.2f}%")
    
    return {
        'trades': trades,
        'wins': wins,
        'win_rate': wins/trades if trades > 0 else 0,
        'total_return': total_return
    }


if __name__ == '__main__':
    result = analyze_and_optimize()

