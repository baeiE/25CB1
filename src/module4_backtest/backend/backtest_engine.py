#!/usr/bin/env python
# coding: utf-8
"""
回测引擎 - 核心逻辑
"""
import pandas as pd
import numpy as np
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class BacktestEngine:
    """回测引擎"""
    
    def __init__(self, config):
        """
        初始化回测引擎
        
        Args:
            config: 回测配置字典
        """
        self.config = config
        self.initial_capital = config['initial_capital']
        self.commission_rate = config['commission_rate']
        self.slippage = config['slippage']
        self.max_position = config['max_position']
        self.stop_loss = config['stop_loss']
        
        # 运行时状态
        self.cash = self.initial_capital
        self.position = 0  # 持仓数量
        self.position_price = 0  # 持仓成本
        self.trades = []  # 交易记录
        self.equity_curve = []  # 资金曲线
        
    def run_backtest(self, price_data, signal_data, strategy_name="default"):
        """
        运行回测
        
        Args:
            price_data: DataFrame，包含时间、价格等
            signal_data: DataFrame，包含交易信号（1=买入，-1=卖出，0=持有）
            strategy_name: 策略名称
            
        Returns:
            dict: 回测结果
        """
        logger.info(f"开始回测: {strategy_name}")
        
        # 重置状态
        self._reset()
        
        # 合并价格和信号数据
        if isinstance(signal_data, pd.Series):
            signal_data = signal_data.to_frame('signal')
            
        data = pd.merge(
            price_data,
            signal_data,
            left_index=True,
            right_index=True,
            how='left'
        )
        
        # 填充缺失信号为0
        data['signal'] = data['signal'].fillna(0)
        
        # 遍历每个时间点
        for timestamp, row in data.iterrows():
            price = row.get('latest_price', row.get('close', 0))
            signal = row['signal']
            
            # 计算当前权益
            current_equity = self.cash + self.position * price
            self.equity_curve.append({
                'timestamp': timestamp,
                'equity': current_equity,
                'cash': self.cash,
                'position_value': self.position * price
            })
            
            # 执行交易逻辑
            if signal > 0 and self.position == 0:
                # 买入信号
                self._execute_buy(timestamp, price)
                
            elif signal < 0 and self.position > 0:
                # 卖出信号
                self._execute_sell(timestamp, price)
                
            # 检查止损
            if self.position > 0:
                pnl_pct = (price - self.position_price) / self.position_price
                if pnl_pct <= self.stop_loss:
                    logger.info(f"触发止损: {timestamp}, 亏损={pnl_pct:.2%}")
                    self._execute_sell(timestamp, price, reason='stop_loss')
        
        # 平仓（如果最后还有持仓）
        if self.position > 0 and len(data) > 0:
            last_price = data.iloc[-1].get('latest_price', data.iloc[-1].get('close', 0))
            last_time = data.index[-1]
            self._execute_sell(last_time, last_price, reason='force_close')
        
        # 计算性能指标
        metrics = self._calculate_metrics()
        
        logger.info(f"回测完成: 收益率={metrics['total_return']:.2%}, 夏普={metrics['sharpe_ratio']:.2f}")
        
        return {
            'strategy_name': strategy_name,
            'metrics': metrics,
            'trades': self.trades,
            'equity_curve': self.equity_curve
        }
        
    def _reset(self):
        """重置引擎状态"""
        self.cash = self.initial_capital
        self.position = 0
        self.position_price = 0
        self.trades = []
        self.equity_curve = []
        
    def _execute_buy(self, timestamp, price, reason='signal'):
        """
        执行买入
        
        Args:
            timestamp: 时间戳
            price: 价格
            reason: 原因
        """
        # 计算可买数量（使用最大仓位限制）
        max_value = self.initial_capital * self.max_position
        buy_value = min(self.cash, max_value)
        
        # 考虑滑点
        actual_price = price * (1 + self.slippage)
        
        # 计算买入数量（向下取整到手）
        qty = int(buy_value / actual_price / 100) * 100
        
        if qty <= 0:
            return
            
        # 计算实际成本
        cost = qty * actual_price
        commission = cost * self.commission_rate
        total_cost = cost + commission
        
        if total_cost > self.cash:
            return
            
        # 更新状态
        self.position = qty
        self.position_price = actual_price
        self.cash -= total_cost
        
        # 记录交易
        trade = {
            'timestamp': timestamp,
            'type': 'buy',
            'price': actual_price,
            'qty': qty,
            'cost': total_cost,
            'commission': commission,
            'reason': reason,
            'cash_after': self.cash
        }
        self.trades.append(trade)
        
        logger.debug(f"买入: {timestamp}, 价格={actual_price:.2f}, 数量={qty}, 成本={total_cost:.2f}")
        
    def _execute_sell(self, timestamp, price, reason='signal'):
        """
        执行卖出
        
        Args:
            timestamp: 时间戳
            price: 价格
            reason: 原因
        """
        if self.position <= 0:
            return
            
        # 考虑滑点
        actual_price = price * (1 - self.slippage)
        
        # 计算卖出收入
        revenue = self.position * actual_price
        commission = revenue * self.commission_rate
        net_revenue = revenue - commission
        
        # 计算盈亏
        cost = self.position * self.position_price
        pnl = net_revenue - cost
        pnl_pct = pnl / cost
        
        # 更新状态
        self.cash += net_revenue
        qty = self.position
        self.position = 0
        self.position_price = 0
        
        # 记录交易
        trade = {
            'timestamp': timestamp,
            'type': 'sell',
            'price': actual_price,
            'qty': qty,
            'revenue': net_revenue,
            'commission': commission,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'reason': reason,
            'cash_after': self.cash
        }
        self.trades.append(trade)
        
        logger.debug(f"卖出: {timestamp}, 价格={actual_price:.2f}, 数量={qty}, 盈亏={pnl:.2f}({pnl_pct:.2%})")
        
    def _calculate_metrics(self):
        """计算性能指标"""
        # 基本指标
        final_equity = self.cash
        total_return = (final_equity - self.initial_capital) / self.initial_capital
        
        if not self.equity_curve:
            return {
                'total_return': 0,
                'sharpe_ratio': 0,
                'max_drawdown': 0,
                'win_rate': 0,
                'total_trades': 0,
                'win_trades': 0,
                'lose_trades': 0,
                'avg_win': 0,
                'avg_loss': 0,
                'profit_factor': 0
            }
        
        # 提取权益曲线
        equity_series = pd.Series([e['equity'] for e in self.equity_curve])
        
        # 计算收益率序列
        returns = equity_series.pct_change().dropna()
        
        # 夏普比率
        if len(returns) > 1 and returns.std() > 0:
            risk_free_rate = self.config.get('risk_free_rate', 0.03)
            trading_days = self.config.get('trading_days_per_year', 250)
            sharpe_ratio = (returns.mean() - risk_free_rate / trading_days) / returns.std() * np.sqrt(trading_days)
        else:
            sharpe_ratio = 0
            
        # 最大回撤
        cummax = equity_series.cummax()
        drawdown = (equity_series - cummax) / cummax
        max_drawdown = drawdown.min()
        
        # 交易统计
        sell_trades = [t for t in self.trades if t['type'] == 'sell']
        win_trades = [t for t in sell_trades if t['pnl'] > 0]
        lose_trades = [t for t in sell_trades if t['pnl'] <= 0]
        
        total_trades = len(sell_trades)
        win_count = len(win_trades)
        lose_count = len(lose_trades)
        win_rate = win_count / total_trades if total_trades > 0 else 0
        
        # 平均盈亏
        avg_win = np.mean([t['pnl'] for t in win_trades]) if win_trades else 0
        avg_loss = np.mean([t['pnl'] for t in lose_trades]) if lose_trades else 0
        
        # 盈亏比
        total_win = sum([t['pnl'] for t in win_trades])
        total_loss = abs(sum([t['pnl'] for t in lose_trades]))
        profit_factor = total_win / total_loss if total_loss > 0 else 0
        
        return {
            'total_return': total_return,
            'sharpe_ratio': sharpe_ratio,
            'max_drawdown': max_drawdown,
            'win_rate': win_rate,
            'total_trades': total_trades,
            'win_trades': win_count,
            'lose_trades': lose_count,
            'avg_win': avg_win,
            'avg_loss': avg_loss,
            'profit_factor': profit_factor
        }


