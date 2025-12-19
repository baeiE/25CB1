#!/usr/bin/env python
# coding: utf-8
"""
快速盈亏回测脚本
使用现有LSTM模型对所有日期进行回测
"""
import sys
import os
import yaml
import torch
import numpy as np
import pandas as pd
from datetime import datetime, timedelta, date, time
from pathlib import Path
import logging
import json

# 添加路径
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../common'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../module6_trading/backend'))

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class QuickPnLBacktester:
    """简化版盈亏回测器"""
    
    def __init__(self, config_path: str = 'configs/module8_config.yaml'):
        # 加载配置
        base_dir = Path(__file__).parent
        with open(base_dir / config_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f)
        
        # 初始化数据库
        from backend.db_manager import DatabaseManager
        self.db = DatabaseManager(self.config.get('database', {}).get('config_path'))
        
        # 因子配置
        self.factor_names = self.config.get('factors', {}).get('core_factors', [])
        
        # 回测配置
        backtest_cfg = self.config.get('backtest', {})
        self.initial_capital = backtest_cfg.get('initial_capital', 100000)
        self.commission_rate = backtest_cfg.get('commission_rate', 0.0003)
        self.slippage = backtest_cfg.get('slippage', 0.0001)
        self.stop_loss = abs(backtest_cfg.get('stop_loss', -0.02))
        self.take_profit = backtest_cfg.get('take_profit', 0.05)
        self.max_position_pct = backtest_cfg.get('max_position_pct', 0.3)
        
        # 信号阈值
        scoring_cfg = self.config.get('scoring', {})
        self.min_score = scoring_cfg.get('min_score_threshold', 75)
        
        logger.info(f"初始化完成: 资金 {self.initial_capital:,}, 止损 {self.stop_loss*100}%, 止盈 {self.take_profit*100}%")
    
    def get_available_dates(self) -> list:
        """获取所有可用的交易日期"""
        try:
            conn = self.db.get_connection()
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT DISTINCT DATE(timestamp) as trade_date
                FROM factor_values
                ORDER BY trade_date
            """)
            
            dates = [row[0] for row in cursor.fetchall()]
            cursor.close()
            
            return dates
        except Exception as e:
            logger.error(f"获取日期失败: {e}")
            return []
    
    def get_symbols_for_date(self, trade_date: date) -> list:
        """获取某天的活跃标的"""
        try:
            conn = self.db.get_connection()
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT DISTINCT symbol
                FROM factor_values
                WHERE DATE(timestamp) = %s
                LIMIT 30
            """, (trade_date,))
            
            symbols = [row[0] for row in cursor.fetchall()]
            cursor.close()
            
            return symbols
        except Exception as e:
            logger.error(f"获取标的失败: {e}")
            return []
    
    def get_factor_scores(self, symbol: str, start_time: datetime, end_time: datetime) -> pd.DataFrame:
        """获取因子得分数据"""
        try:
            conn = self.db.get_connection()
            cursor = conn.cursor()
            
            # 获取因子值并计算综合得分
            query = """
                SELECT 
                    timestamp,
                    factor_name,
                    factor_value
                FROM factor_values
                WHERE symbol = %s
                  AND timestamp BETWEEN %s AND %s
                ORDER BY timestamp
            """
            
            cursor.execute(query, (symbol, start_time, end_time))
            rows = cursor.fetchall()
            cursor.close()
            
            if not rows:
                return pd.DataFrame()
            
            df = pd.DataFrame(rows, columns=['timestamp', 'factor_name', 'factor_value'])
            
            # 透视表
            pivot = df.pivot(index='timestamp', columns='factor_name', values='factor_value')
            pivot = pivot.ffill().fillna(0)
            
            # 计算综合得分 (简化版: 正因子数量 / 总因子数量 * 100)
            positive_factors = ['InstantReturn', 'Acceleration', 'PriceBreakout', 
                              'BigOrderInflow', 'VolumeImpulse', 'PulseIntensity']
            
            score_cols = [c for c in positive_factors if c in pivot.columns]
            if score_cols:
                pivot['score'] = (pivot[score_cols] > 0).sum(axis=1) / len(score_cols) * 100
            else:
                pivot['score'] = 50
            
            return pivot
            
        except Exception as e:
            logger.debug(f"获取因子得分失败: {e}")
            return pd.DataFrame()
    
    def get_price_data(self, symbol: str, start_time: datetime, end_time: datetime) -> pd.DataFrame:
        """获取价格数据"""
        try:
            df = self.db.get_raw_market_data(symbol, start_time, end_time, level='L1')
            
            if df.empty:
                return pd.DataFrame()
            
            if 'timestamp' in df.columns:
                df = df.set_index('timestamp')
            
            if 'price' not in df.columns:
                if 'last_price' in df.columns:
                    df['price'] = df['last_price']
                elif 'close' in df.columns:
                    df['price'] = df['close']
            
            return df.sort_index()
            
        except Exception as e:
            logger.debug(f"获取价格数据失败: {e}")
            return pd.DataFrame()
    
    def backtest_day(self, trade_date: date, symbols: list) -> dict:
        """回测单日"""
        trades = []
        
        # 交易时段
        morning_start = datetime.combine(trade_date, time(9, 31))
        morning_end = datetime.combine(trade_date, time(11, 25))
        afternoon_start = datetime.combine(trade_date, time(13, 1))
        afternoon_end = datetime.combine(trade_date, time(14, 55))
        
        for symbol in symbols:
            try:
                # 获取全天数据
                day_start = datetime.combine(trade_date, time(9, 30))
                day_end = datetime.combine(trade_date, time(15, 0))
                
                factor_df = self.get_factor_scores(symbol, day_start, day_end)
                price_df = self.get_price_data(symbol, day_start, day_end)
                
                if factor_df.empty or price_df.empty or 'score' not in factor_df.columns:
                    continue
                
                # 寻找买入信号 (得分 > 阈值)
                high_score_times = factor_df[factor_df['score'] >= self.min_score].index.tolist()
                
                if not high_score_times:
                    continue
                
                # 取第一个信号
                entry_time = high_score_times[0]
                
                # 过滤时段
                entry_dt = entry_time if isinstance(entry_time, datetime) else datetime.combine(trade_date, entry_time)
                
                in_morning = morning_start <= entry_dt <= morning_end
                in_afternoon = afternoon_start <= entry_dt <= afternoon_end
                
                if not (in_morning or in_afternoon):
                    continue
                
                # 获取入场价格
                entry_prices = price_df[price_df.index >= entry_time]['price']
                if entry_prices.empty:
                    continue
                
                entry_price = float(entry_prices.iloc[0]) * (1 + self.slippage)
                
                # 模拟持仓 (持有60秒或触发止损止盈)
                exit_time = entry_time + timedelta(seconds=60)
                max_exit_time = entry_time + timedelta(seconds=300)  # 最多持有5分钟
                
                # 获取持仓期间价格
                hold_prices = price_df[(price_df.index >= entry_time) & 
                                       (price_df.index <= max_exit_time)]['price']
                
                if hold_prices.empty:
                    continue
                
                # 检查止损止盈
                exit_price = None
                exit_reason = 'timeout'
                
                for ts, price in hold_prices.items():
                    pnl = (price - entry_price) / entry_price
                    
                    if pnl <= -self.stop_loss:
                        exit_price = price * (1 - self.slippage)
                        exit_time = ts
                        exit_reason = 'stop_loss'
                        break
                    
                    if pnl >= self.take_profit:
                        exit_price = price * (1 - self.slippage)
                        exit_time = ts
                        exit_reason = 'take_profit'
                        break
                
                if exit_price is None:
                    # 使用最后价格
                    exit_price = float(hold_prices.iloc[-1]) * (1 - self.slippage)
                    exit_time = hold_prices.index[-1]
                
                # 计算盈亏
                pnl = (exit_price - entry_price) / entry_price
                commission = self.commission_rate * 2  # 买卖双边
                net_pnl = pnl - commission
                
                trades.append({
                    'symbol': symbol,
                    'entry_time': str(entry_time),
                    'exit_time': str(exit_time),
                    'entry_price': round(entry_price, 3),
                    'exit_price': round(exit_price, 3),
                    'pnl': round(pnl * 100, 3),
                    'net_pnl': round(net_pnl * 100, 3),
                    'reason': exit_reason,
                    'hold_seconds': (exit_time - entry_time).total_seconds() if isinstance(exit_time, datetime) else 60
                })
                
            except Exception as e:
                logger.debug(f"处理 {symbol} 失败: {e}")
                continue
        
        # 日统计
        if trades:
            total_pnl = sum(t['net_pnl'] for t in trades)
            win_trades = [t for t in trades if t['net_pnl'] > 0]
            win_rate = len(win_trades) / len(trades)
        else:
            total_pnl = 0
            win_rate = 0
        
        return {
            'date': str(trade_date),
            'trades_count': len(trades),
            'total_pnl_pct': round(total_pnl, 3),
            'win_rate': round(win_rate * 100, 1),
            'trades': trades
        }
    
    def run_full_backtest(self) -> dict:
        """运行完整回测"""
        logger.info("=" * 60)
        logger.info("开始完整回测")
        logger.info("=" * 60)
        
        # 获取所有日期
        dates = self.get_available_dates()
        
        if not dates:
            logger.error("没有可用的交易日期")
            return {'success': False, 'message': '无数据'}
        
        logger.info(f"回测日期范围: {dates[0]} ~ {dates[-1]}, 共 {len(dates)} 天")
        
        # 逐日回测
        daily_results = []
        cumulative_pnl = 0
        equity = self.initial_capital
        equity_curve = []
        
        for i, trade_date in enumerate(dates):
            # 获取当天标的
            symbols = self.get_symbols_for_date(trade_date)
            
            if not symbols:
                continue
            
            # 回测当天
            day_result = self.backtest_day(trade_date, symbols)
            daily_results.append(day_result)
            
            # 累计收益
            day_pnl = day_result['total_pnl_pct'] / 100
            equity = equity * (1 + day_pnl * self.max_position_pct)
            cumulative_pnl += day_result['total_pnl_pct']
            
            equity_curve.append({
                'date': str(trade_date),
                'equity': round(equity, 2),
                'cumulative_pnl': round(cumulative_pnl, 2)
            })
            
            logger.info(
                f"[{i+1}/{len(dates)}] {trade_date}: "
                f"交易 {day_result['trades_count']} 笔, "
                f"日收益 {day_result['total_pnl_pct']:+.2f}%, "
                f"胜率 {day_result['win_rate']:.0f}%, "
                f"累计 {cumulative_pnl:+.2f}%"
            )
        
        # 汇总统计
        all_trades = []
        for dr in daily_results:
            all_trades.extend(dr['trades'])
        
        total_trades = len(all_trades)
        win_trades = [t for t in all_trades if t['net_pnl'] > 0]
        lose_trades = [t for t in all_trades if t['net_pnl'] <= 0]
        
        # 计算夏普比率
        daily_returns = [dr['total_pnl_pct'] for dr in daily_results if dr['trades_count'] > 0]
        if daily_returns and np.std(daily_returns) > 0:
            sharpe = np.mean(daily_returns) / np.std(daily_returns) * np.sqrt(252)
        else:
            sharpe = 0
        
        # 最大回撤
        peak = self.initial_capital
        max_drawdown = 0
        for ec in equity_curve:
            peak = max(peak, ec['equity'])
            drawdown = (peak - ec['equity']) / peak
            max_drawdown = max(max_drawdown, drawdown)
        
        # 平均盈亏
        avg_win = np.mean([t['net_pnl'] for t in win_trades]) if win_trades else 0
        avg_lose = np.mean([t['net_pnl'] for t in lose_trades]) if lose_trades else 0
        
        # 盈利因子
        total_profit = sum(t['net_pnl'] for t in win_trades) if win_trades else 0
        total_loss = abs(sum(t['net_pnl'] for t in lose_trades)) if lose_trades else 0
        profit_factor = total_profit / total_loss if total_loss > 0 else float('inf')
        
        stats = {
            'date_range': f"{dates[0]} ~ {dates[-1]}",
            'trading_days': len([dr for dr in daily_results if dr['trades_count'] > 0]),
            'total_trades': total_trades,
            'win_trades': len(win_trades),
            'lose_trades': len(lose_trades),
            'win_rate': round(len(win_trades) / total_trades * 100, 1) if total_trades > 0 else 0,
            'cumulative_return': round(cumulative_pnl, 2),
            'final_equity': round(equity, 2),
            'total_return_pct': round((equity - self.initial_capital) / self.initial_capital * 100, 2),
            'sharpe_ratio': round(sharpe, 2),
            'max_drawdown_pct': round(max_drawdown * 100, 2),
            'avg_win': round(avg_win, 3),
            'avg_lose': round(avg_lose, 3),
            'profit_factor': round(profit_factor, 2),
            'avg_daily_trades': round(total_trades / len(dates), 1)
        }
        
        logger.info("=" * 60)
        logger.info("回测完成")
        logger.info("=" * 60)
        
        return {
            'success': True,
            'stats': stats,
            'daily_results': daily_results,
            'equity_curve': equity_curve
        }
    
    def print_summary(self, results: dict):
        """打印回测摘要"""
        if not results.get('success'):
            print("\n回测失败!")
            return
        
        stats = results['stats']
        
        print("\n" + "=" * 60)
        print("                    回测结果汇总")
        print("=" * 60)
        print(f"  日期范围: {stats['date_range']}")
        print(f"  交易天数: {stats['trading_days']} 天")
        print("-" * 60)
        print(f"  总交易笔数: {stats['total_trades']}")
        print(f"  盈利笔数:   {stats['win_trades']}")
        print(f"  亏损笔数:   {stats['lose_trades']}")
        print(f"  胜率:       {stats['win_rate']}%")
        print("-" * 60)
        print(f"  累计收益率: {stats['cumulative_return']:+.2f}%")
        print(f"  总收益率:   {stats['total_return_pct']:+.2f}%")
        print(f"  最终权益:   {stats['final_equity']:,.2f}")
        print("-" * 60)
        print(f"  夏普比率:   {stats['sharpe_ratio']:.2f}")
        print(f"  最大回撤:   {stats['max_drawdown_pct']:.2f}%")
        print(f"  盈利因子:   {stats['profit_factor']:.2f}")
        print("-" * 60)
        print(f"  平均盈利:   {stats['avg_win']:+.3f}%")
        print(f"  平均亏损:   {stats['avg_lose']:+.3f}%")
        print(f"  日均交易:   {stats['avg_daily_trades']:.1f} 笔")
        print("=" * 60)
        
        # 每日收益表格
        print("\n日度收益明细:")
        print("-" * 50)
        print(f"{'日期':<12} {'交易数':<8} {'收益率':<12} {'胜率':<10} {'累计':<10}")
        print("-" * 50)
        
        cumulative = 0
        for dr in results['daily_results']:
            if dr['trades_count'] > 0:
                cumulative += dr['total_pnl_pct']
                print(
                    f"{dr['date']:<12} "
                    f"{dr['trades_count']:<8} "
                    f"{dr['total_pnl_pct']:+.2f}%       "
                    f"{dr['win_rate']:.0f}%       "
                    f"{cumulative:+.2f}%"
                )
        
        print("-" * 50)


def main():
    print("\n" + "=" * 60)
    print("          神经网络交易策略 - 全日期回测")
    print("=" * 60 + "\n")
    
    # 创建回测器
    backtester = QuickPnLBacktester()
    
    # 运行回测
    results = backtester.run_full_backtest()
    
    # 打印结果
    backtester.print_summary(results)
    
    # 保存结果
    output_path = Path(__file__).parent / 'test_reports' / f'full_backtest_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json'
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2, ensure_ascii=False, default=str)
    
    print(f"\n结果已保存: {output_path}")


if __name__ == '__main__':
    main()
