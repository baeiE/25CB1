#!/usr/bin/env python
# coding: utf-8
"""
增强型状态机交易引擎
加入多种市场特征识别机制
"""

import logging
import psycopg2
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from enum import Enum
import yaml

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class State(Enum):
    WATCH = "观望"
    ALERT = "预警"
    PUMP = "起爆"
    HOLD = "持仓"
    SLOW = "减速"
    SELL = "卖出"


@dataclass
class Position:
    """持仓信息"""
    symbol: str
    buy_price: float
    buy_time: datetime
    quantity: int
    peak_price: float = 0.0
    stop_loss_price: float = 0.0
    trailing_stop_price: float = 0.0


@dataclass
class TradeRecord:
    """交易记录"""
    symbol: str
    buy_price: float
    buy_time: str
    sell_price: float
    sell_time: str
    quantity: int
    return_pct: float
    sell_reason: str


class EnhancedStateMachine:
    """增强型多区间状态机"""
    
    # 区间配置
    INTERVALS = {
        'T1': {'seconds': 20, 'weight': 0.15},   # 超短期
        'T2': {'seconds': 40, 'weight': 0.20},   # 短期
        'T3': {'seconds': 120, 'weight': 0.25},  # 2分钟
        'T4': {'seconds': 300, 'weight': 0.20},  # 5分钟
        'T5': {'seconds': 480, 'weight': 0.12},  # 8分钟
        'T6': {'seconds': 900, 'weight': 0.08},  # 15分钟
    }
    
    # 买入条件阈值
    BUY_THRESHOLDS = {
        'min_gain_pct': 1.5,          # 最小涨幅
        'min_volume_ratio': 2.0,       # 最小量比
        'min_acceleration': 0.0005,    # 最小加速度
        'min_momentum_score': 60,      # 最小动量得分
        'min_intervals_confirm': 3,    # 最少确认区间数
        'consecutive_up_ticks': 5,     # 连续上涨tick数
        'volume_surge_ratio': 3.0,     # 放量突增倍数
    }
    
    # 卖出条件阈值
    SELL_THRESHOLDS = {
        'fixed_stop_loss': -2.0,       # 固定止损
        'trailing_stop_pct': 1.5,      # 移动止盈回落比例
        'profit_target': 5.0,          # 目标止盈
        'max_hold_seconds': 600,       # 最大持仓时间
        'momentum_reverse': -0.3,      # 动量反转阈值
        'volume_dry_ratio': 0.3,       # 缩量阈值
    }
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        self.states = {}  # symbol -> State
        self.interval_data = {}  # symbol -> {interval -> data}
        self.position: Optional[Position] = None
        self.trades: List[TradeRecord] = []
        self.cash = 100000.0
        
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def calculate_interval_metrics(self, df: pd.DataFrame, seconds: int) -> Dict:
        """计算区间指标"""
        if df.empty or len(df) < 2:
            return {}
        
        # 时间过滤
        latest_time = df['time'].max()
        start_time = latest_time - timedelta(seconds=seconds)
        interval_df = df[df['time'] >= start_time]
        
        if interval_df.empty or len(interval_df) < 2:
            return {}
        
        prices = interval_df['price'].values
        volumes = interval_df['volume'].values if 'volume' in interval_df.columns else np.ones(len(prices))
        
        # 基础指标
        start_price = prices[0]
        end_price = prices[-1]
        high_price = prices.max()
        low_price = prices.min()
        
        gain_pct = (end_price - start_price) / start_price * 100 if start_price > 0 else 0
        
        # 量比
        avg_volume = volumes.mean() if len(volumes) > 0 else 1
        recent_volume = volumes[-min(5, len(volumes)):].mean() if len(volumes) > 0 else 1
        volume_ratio = recent_volume / avg_volume if avg_volume > 0 else 1
        
        # 加速度（价格变化的变化率）
        if len(prices) >= 3:
            changes = np.diff(prices)
            acceleration = np.diff(changes).mean() if len(changes) > 1 else 0
        else:
            acceleration = 0
        
        # 动量（价格变化速度）
        momentum = (end_price - start_price) / len(prices) if len(prices) > 0 else 0
        
        # 连续上涨tick数
        consecutive_up = 0
        for i in range(len(prices) - 1, 0, -1):
            if prices[i] > prices[i-1]:
                consecutive_up += 1
            else:
                break
        
        # RSI
        if len(prices) >= 14:
            deltas = np.diff(prices)
            gains = deltas[deltas > 0].sum()
            losses = abs(deltas[deltas < 0].sum())
            rs = gains / losses if losses > 0 else 100
            rsi = 100 - (100 / (1 + rs))
        else:
            rsi = 50
        
        # 价格位置（相对于区间高低点）
        price_position = (end_price - low_price) / (high_price - low_price) if high_price > low_price else 0.5
        
        # 波动率
        volatility = prices.std() / prices.mean() * 100 if prices.mean() > 0 else 0
        
        return {
            'gain_pct': gain_pct,
            'volume_ratio': volume_ratio,
            'acceleration': acceleration,
            'momentum': momentum,
            'consecutive_up': consecutive_up,
            'rsi': rsi,
            'price_position': price_position,
            'volatility': volatility,
            'high_price': high_price,
            'low_price': low_price,
            'current_price': end_price,
            'data_points': len(interval_df),
        }
    
    def calculate_buy_score(self, metrics_by_interval: Dict) -> Tuple[float, str]:
        """计算买入得分"""
        if not metrics_by_interval:
            return 0, "无数据"
        
        score = 0
        reasons = []
        
        # 1. 多区间涨幅确认
        up_intervals = sum(1 for m in metrics_by_interval.values() 
                         if m.get('gain_pct', 0) > self.BUY_THRESHOLDS['min_gain_pct'] * 0.5)
        if up_intervals >= self.BUY_THRESHOLDS['min_intervals_confirm']:
            score += 25
            reasons.append(f"多区间上涨({up_intervals}个)")
        
        # 2. 短期区间强势
        t1_metrics = metrics_by_interval.get('T1', {})
        t2_metrics = metrics_by_interval.get('T2', {})
        
        if t1_metrics.get('gain_pct', 0) > self.BUY_THRESHOLDS['min_gain_pct']:
            score += 20
            reasons.append(f"T1涨幅{t1_metrics['gain_pct']:.2f}%")
        
        if t2_metrics.get('gain_pct', 0) > self.BUY_THRESHOLDS['min_gain_pct']:
            score += 15
            reasons.append(f"T2涨幅{t2_metrics['gain_pct']:.2f}%")
        
        # 3. 放量确认
        volume_confirm = sum(1 for m in metrics_by_interval.values()
                           if m.get('volume_ratio', 0) > self.BUY_THRESHOLDS['min_volume_ratio'])
        if volume_confirm >= 2:
            score += 15
            reasons.append(f"放量确认({volume_confirm}个区间)")
        
        # 4. 加速度
        avg_acceleration = np.mean([m.get('acceleration', 0) for m in metrics_by_interval.values()])
        if avg_acceleration > self.BUY_THRESHOLDS['min_acceleration']:
            score += 10
            reasons.append("价格加速上涨")
        
        # 5. 连续上涨
        max_consecutive = max(m.get('consecutive_up', 0) for m in metrics_by_interval.values())
        if max_consecutive >= self.BUY_THRESHOLDS['consecutive_up_ticks']:
            score += 10
            reasons.append(f"连续上涨{max_consecutive}tick")
        
        # 6. RSI适中（不超买）
        avg_rsi = np.mean([m.get('rsi', 50) for m in metrics_by_interval.values()])
        if 40 < avg_rsi < 70:
            score += 5
            reasons.append(f"RSI适中({avg_rsi:.0f})")
        
        return score, "; ".join(reasons) if reasons else "无信号"
    
    def calculate_sell_score(self, metrics_by_interval: Dict, position: Position, current_time: datetime) -> Tuple[float, str]:
        """计算卖出得分"""
        if not metrics_by_interval or not position:
            return 0, "无持仓"
        
        score = 0
        reasons = []
        
        current_price = list(metrics_by_interval.values())[0].get('current_price', position.buy_price)
        return_pct = (current_price - position.buy_price) / position.buy_price * 100
        
        # 更新峰值
        if current_price > position.peak_price:
            position.peak_price = current_price
        
        from_peak_pct = (current_price - position.peak_price) / position.peak_price * 100 if position.peak_price > 0 else 0
        
        # 1. 固定止损
        if return_pct <= self.SELL_THRESHOLDS['fixed_stop_loss']:
            score += 100
            reasons.append(f"触发止损({return_pct:.2f}%)")
            return score, "; ".join(reasons)
        
        # 2. 移动止盈
        if from_peak_pct <= -self.SELL_THRESHOLDS['trailing_stop_pct'] and return_pct > 0:
            score += 80
            reasons.append(f"移动止盈(从峰值回落{abs(from_peak_pct):.2f}%)")
        
        # 3. 目标止盈
        if return_pct >= self.SELL_THRESHOLDS['profit_target']:
            score += 70
            reasons.append(f"达到目标({return_pct:.2f}%)")
        
        # 4. 持仓超时
        hold_seconds = (current_time - position.buy_time).total_seconds()
        if hold_seconds > self.SELL_THRESHOLDS['max_hold_seconds']:
            score += 30
            reasons.append(f"持仓超时({hold_seconds:.0f}秒)")
        
        # 5. 动量反转
        t1_metrics = metrics_by_interval.get('T1', {})
        t2_metrics = metrics_by_interval.get('T2', {})
        
        if t1_metrics.get('gain_pct', 0) < self.SELL_THRESHOLDS['momentum_reverse']:
            score += 25
            reasons.append("T1动量反转")
        
        if t2_metrics.get('gain_pct', 0) < self.SELL_THRESHOLDS['momentum_reverse']:
            score += 20
            reasons.append("T2动量反转")
        
        # 6. 缩量
        volume_dry = sum(1 for m in metrics_by_interval.values()
                        if m.get('volume_ratio', 1) < self.SELL_THRESHOLDS['volume_dry_ratio'])
        if volume_dry >= 2:
            score += 15
            reasons.append("多区间缩量")
        
        # 7. RSI超买回落
        avg_rsi = np.mean([m.get('rsi', 50) for m in metrics_by_interval.values()])
        if avg_rsi > 80:
            score += 10
            reasons.append(f"RSI超买({avg_rsi:.0f})")
        
        return score, "; ".join(reasons) if reasons else "继续持有"
    
    def process_tick(self, symbol: str, df: pd.DataFrame, current_time: datetime) -> Dict:
        """处理单个tick"""
        # 计算各区间指标
        metrics = {}
        for interval_name, config in self.INTERVALS.items():
            m = self.calculate_interval_metrics(df, config['seconds'])
            if m:
                metrics[interval_name] = m
        
        if not metrics:
            return {'action': 'hold', 'reason': '数据不足'}
        
        # 获取当前价格
        current_price = list(metrics.values())[0].get('current_price', 0)
        
        # 判断买卖
        if self.position is None:
            # 无持仓，判断是否买入
            buy_score, buy_reason = self.calculate_buy_score(metrics)
            
            if buy_score >= self.BUY_THRESHOLDS['min_momentum_score']:
                return {
                    'action': 'buy',
                    'price': current_price,
                    'score': buy_score,
                    'reason': buy_reason
                }
        else:
            # 有持仓，判断是否卖出
            sell_score, sell_reason = self.calculate_sell_score(metrics, self.position, current_time)
            
            if sell_score >= 50:  # 卖出阈值
                return {
                    'action': 'sell',
                    'price': current_price,
                    'score': sell_score,
                    'reason': sell_reason
                }
        
        return {'action': 'hold', 'reason': '观望'}
    
    def execute_buy(self, symbol: str, price: float, time: datetime, reason: str):
        """执行买入"""
        quantity = int(self.cash / price)
        if quantity <= 0:
            return
        
        cost = quantity * price * 1.0003  # 含手续费
        self.cash -= cost
        
        self.position = Position(
            symbol=symbol,
            buy_price=price,
            buy_time=time,
            quantity=quantity,
            peak_price=price
        )
        
        logger.info(f"买入 {symbol} @ {price:.2f}, 数量: {quantity}, 原因: {reason}")
    
    def execute_sell(self, price: float, time: datetime, reason: str):
        """执行卖出"""
        if not self.position:
            return
        
        revenue = self.position.quantity * price * 0.9997  # 含手续费
        self.cash += revenue
        
        return_pct = (price - self.position.buy_price) / self.position.buy_price * 100
        
        trade = TradeRecord(
            symbol=self.position.symbol,
            buy_price=self.position.buy_price,
            buy_time=self.position.buy_time.strftime('%H:%M:%S'),
            sell_price=price,
            sell_time=time.strftime('%H:%M:%S'),
            quantity=self.position.quantity,
            return_pct=return_pct,
            sell_reason=reason
        )
        self.trades.append(trade)
        
        logger.info(f"卖出 {self.position.symbol} @ {price:.2f}, 收益: {return_pct:.2f}%, 原因: {reason}")
        
        self.position = None


class EnhancedRotationBacktester:
    """增强型轮动回测器"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def load_price_data(self, symbol: str, date: str) -> pd.DataFrame:
        """加载价格数据"""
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
            
            return df
        finally:
            conn.close()
    
    def get_available_symbols(self, date: str) -> List[str]:
        """获取可用标的"""
        conn = self._get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute('''
                    SELECT level2_symbol, COUNT(*) as cnt
                    FROM market_data
                    WHERE level1_date = %s
                      AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                    GROUP BY level2_symbol
                    HAVING COUNT(*) > 500
                    ORDER BY cnt DESC
                ''', (date,))
                return [row[0] for row in cur.fetchall()]
        finally:
            conn.close()
    
    def backtest_date(self, date: str, initial_capital: float = 100000) -> Dict:
        """回测单日"""
        logger.info(f"回测日期: {date}")
        
        # 获取标的
        symbols = self.get_available_symbols(date)
        if not symbols:
            return {'success': False, 'message': '无可用标的'}
        
        logger.info(f"找到 {len(symbols)} 个标的")
        
        # 加载所有数据
        all_data = {}
        for symbol in symbols:
            df = self.load_price_data(symbol, date)
            if not df.empty and len(df) > 100:
                all_data[symbol] = df
        
        if not all_data:
            return {'success': False, 'message': '数据不足'}
        
        # 创建状态机
        engine = EnhancedStateMachine(self.db_config)
        engine.cash = initial_capital
        
        # 合并所有时间点
        all_times = set()
        for df in all_data.values():
            all_times.update(df['time'].tolist())
        all_times = sorted(all_times)
        
        logger.info(f"共 {len(all_times)} 个时间点")
        
        # 时间窗口数据
        window_size = 900  # 15分钟窗口
        
        # 遍历时间点
        processed = 0
        for current_time in all_times:
            if processed % 1000 == 0:
                logger.info(f"处理进度: {processed}/{len(all_times)}")
            processed += 1
            
            # 如果有持仓，只处理持仓标的
            if engine.position:
                symbol = engine.position.symbol
                if symbol in all_data:
                    df = all_data[symbol]
                    # 获取窗口数据
                    window_df = df[df['time'] <= current_time].tail(500)
                    
                    if not window_df.empty:
                        result = engine.process_tick(symbol, window_df, current_time)
                        
                        if result['action'] == 'sell':
                            engine.execute_sell(result['price'], current_time, result['reason'])
            else:
                # 无持仓，找最强标的
                best_symbol = None
                best_score = 0
                best_result = None
                
                for symbol, df in all_data.items():
                    # 获取窗口数据
                    window_df = df[df['time'] <= current_time].tail(500)
                    
                    if len(window_df) < 50:
                        continue
                    
                    result = engine.process_tick(symbol, window_df, current_time)
                    
                    if result['action'] == 'buy' and result.get('score', 0) > best_score:
                        best_score = result['score']
                        best_symbol = symbol
                        best_result = result
                
                # 买入最强标的
                if best_symbol and best_result:
                    engine.execute_buy(best_symbol, best_result['price'], current_time, best_result['reason'])
        
        # 收盘强制平仓
        if engine.position:
            symbol = engine.position.symbol
            if symbol in all_data:
                last_price = all_data[symbol]['price'].iloc[-1]
                engine.execute_sell(last_price, all_times[-1], "收盘平仓")
        
        # 统计结果
        total_trades = len(engine.trades)
        wins = sum(1 for t in engine.trades if t.return_pct > 0)
        total_return = sum(t.return_pct for t in engine.trades)
        
        return {
            'success': True,
            'date': date,
            'symbol_count': len(all_data),
            'total_trades': total_trades,
            'win_rate': wins / total_trades if total_trades > 0 else 0,
            'return_pct': total_return,
            'final_capital': engine.cash,
            'max_profit': max((t.return_pct for t in engine.trades), default=0),
            'max_loss': min((t.return_pct for t in engine.trades), default=0),
            'trades': [{'symbol': t.symbol, 'buy_price': t.buy_price, 'sell_price': t.sell_price,
                       'return_pct': t.return_pct, 'sell_reason': t.sell_reason} for t in engine.trades]
        }


def main():
    """主函数"""
    # 加载配置
    with open('../configs/module6_config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    db_config = config['database']
    
    # 创建回测器
    backtester = EnhancedRotationBacktester(db_config)
    
    # 获取可用日期
    conn = psycopg2.connect(**db_config)
    with conn.cursor() as cur:
        cur.execute('''
            SELECT DISTINCT level1_date FROM market_data
            WHERE COALESCE(NULLIF(latest_price, 0), trade_price) > 0
            ORDER BY level1_date DESC
            LIMIT 10
        ''')
        dates = [str(row[0]) for row in cur.fetchall()]
    conn.close()
    
    print(f"找到 {len(dates)} 个可用日期")
    
    # 回测
    print("\n" + "="*80)
    print(f"{'日期':<12} {'标的数':<8} {'交易数':<8} {'胜率':<10} {'收益率':<12} {'最终资金':<15}")
    print("="*80)
    
    total_return = 0
    total_trades = 0
    wins = 0
    
    for date in dates[:5]:  # 回测最近5天
        result = backtester.backtest_date(date)
        
        if result.get('success'):
            trade_count = result.get('total_trades', 0)
            win_rate = result.get('win_rate', 0) * 100
            return_pct = result.get('return_pct', 0)
            final_cap = result.get('final_capital', 100000)
            
            print(f"{date:<12} {result.get('symbol_count', 0):<8} {trade_count:<8} {win_rate:<10.1f}% {return_pct:<12.2f}% {final_cap:<15,.2f}")
            
            total_return += return_pct
            total_trades += trade_count
            if return_pct > 0:
                wins += 1
            
            # 显示交易详情
            if result.get('trades'):
                print("  交易详情:")
                for i, t in enumerate(result['trades'][:5], 1):
                    print(f"    {i}. {t['symbol']} 买:{t['buy_price']:.2f} 卖:{t['sell_price']:.2f} 收益:{t['return_pct']:.2f}% 原因:{t['sell_reason']}")
            print()
    
    print("="*80)
    print(f"总计: {total_trades} 笔交易, 累计收益: {total_return:.2f}%, 盈利天数: {wins}/5")
    print("="*80)


if __name__ == '__main__':
    main()

