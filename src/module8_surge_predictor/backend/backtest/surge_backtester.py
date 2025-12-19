#!/usr/bin/env python
# coding: utf-8
"""
拉升专用回测器
基于预测信号进行模拟交易
"""
import pandas as pd
import numpy as np
from datetime import datetime, date, timedelta, time
from typing import Dict, List, Optional, Tuple
import logging

logger = logging.getLogger(__name__)


class SurgeBacktester:
    """
    拉升专用回测器
    """
    
    def __init__(self, config: dict):
        """
        Args:
            config: 回测配置
        """
        self.initial_capital = config.get('initial_capital', 100000)
        self.max_position_pct = config.get('max_position_pct', 0.30)
        self.stop_loss = config.get('stop_loss', -0.015)
        self.commission_rate = config.get('commission_rate', 0.0003)
        self.slippage = config.get('slippage', 0.0001)
        
        # 交易阈值
        self.surge_threshold = 0.70
        self.end_threshold = 0.60
        
        # 运行时状态
        self.cash = self.initial_capital
        self.position = {}  # {symbol: {'quantity': int, 'cost': float}}
        self.trades = []  # 交易记录
        self.equity_curve = []  # 权益曲线
        self.signals = []  # 信号记录（用于性能分析）
        self.true_labels = []  # 真实标签（用于信号分析）
        
        logger.info(f"回测器初始化:")
        logger.info(f"  初始资金: {self.initial_capital:,.0f}")
        logger.info(f"  最大仓位: {self.max_position_pct*100}%")
        logger.info(f"  止损线: {self.stop_loss*100}%")
    
    def run(
        self,
        predictor,
        features_data: Dict[str, np.ndarray],
        price_data: Dict[str, pd.DataFrame],
        timestamps: List[datetime]
    ) -> Dict:
        """
        运行回测
        
        Args:
            predictor: 预测器
            features_data: {symbol: features array}
            price_data: {symbol: DataFrame with price and timestamp}
            timestamps: 时间戳列表
        
        Returns:
            dict: 回测结果
        """
        logger.info("=" * 60)
        logger.info("开始回测")
        logger.info("=" * 60)
        
        # 重置状态
        self._reset()
        
        # 遍历每个时间点
        for i, ts in enumerate(timestamps):
            # 当前权益
            current_equity = self._calculate_equity(ts, price_data)
            self.equity_curve.append({
                'timestamp': ts,
                'equity': current_equity,
                'cash': self.cash
            })
            
            # 对每个标的进行预测和交易
            for symbol in features_data.keys():
                if i >= len(features_data[symbol]):
                    continue
                
                # 获取特征
                features = features_data[symbol][i]
                
                # 预测
                probs, _ = predictor.predict(features, return_attention=False)
                probs = probs[0]  # [3]
                
                # 获取当前价格
                price = self._get_price_at(symbol, ts, price_data)
                if price is None:
                    continue
                
                # 交易决策
                self._make_decision(symbol, probs, price, ts)
        
        # 计算性能指标
        metrics = self._calculate_metrics()
        
        logger.info("=" * 60)
        logger.info("回测完成")
        logger.info(f"  总收益率: {metrics['total_return']*100:.2f}%")
        logger.info(f"  夏普比率: {metrics['sharpe_ratio']:.2f}")
        logger.info(f"  最大回撤: {metrics['max_drawdown']*100:.2f}%")
        logger.info(f"  胜率: {metrics['win_rate']*100:.1f}%")
        logger.info(f"  总交易次数: {metrics['total_trades']}")
        logger.info("=" * 60)
        
        return {
            'metrics': metrics,
            'trades': self.trades,
            'equity_curve': self.equity_curve
        }
    
    def _reset(self):
        """重置状态"""
        self.cash = self.initial_capital
        self.position = {}
        self.trades = []
        self.equity_curve = []
        self.signals = []
        self.true_labels = []
    
    def _make_decision(
        self,
        symbol: str,
        probs: np.ndarray,
        price: float,
        timestamp: datetime,
        attention_weights=None,
        top_factors=None
    ):
        """
        交易决策
        
        Args:
            symbol: 标的代码
            probs: [平稳, 拉升, 结束]概率
            price: 当前价格
            timestamp: 时间戳
            attention_weights: 注意力权重（可选）
            top_factors: 重要因子（可选）
        """
        # 保存当前预测（供交易记录使用）
        self._current_prediction = {
            'prob_stable': float(probs[0]),
            'prob_surge': float(probs[1]),
            'prob_end': float(probs[2]),
            'attention_weights': attention_weights,
            'top_factors': top_factors
        }
        
        # 记录信号（用于后续分析）
        predicted_class = np.argmax(probs)
        self.signals.append({
            'timestamp': timestamp,
            'symbol': symbol,
            'probs': probs.copy(),
            'predicted_class': predicted_class,
            'price': price
        })
        
        # 检查是否持仓
        has_position = symbol in self.position
        
        if not has_position:
            # 买入信号：拉升概率高
            if probs[1] > self.surge_threshold:
                self._buy(symbol, price, timestamp)
        else:
            # 卖出信号：结束概率高
            if probs[2] > self.end_threshold:
                self._sell(symbol, price, timestamp, reason='end_signal')
            
            # 止损
            else:
                pnl_pct = (price - self.position[symbol]['cost']) / self.position[symbol]['cost']
                if pnl_pct < self.stop_loss:
                    self._sell(symbol, price, timestamp, reason='stop_loss')
    
    def _buy(self, symbol: str, price: float, timestamp: datetime):
        """买入"""
        # 计算可买数量（最大仓位限制）
        max_value = self.initial_capital * self.max_position_pct
        
        # 考虑滑点和手续费
        buy_price = price * (1 + self.slippage)
        quantity = int(max_value / (buy_price * 100)) * 100  # 100张为单位
        
        if quantity <= 0 or self.cash < quantity * buy_price:
            return
        
        # 执行买入
        cost = quantity * buy_price * (1 + self.commission_rate)
        
        self.cash -= cost
        self.position[symbol] = {
            'quantity': quantity,
            'cost': buy_price,
            'buy_time': timestamp
        }
        
        # 记录交易（包含信号信息）
        trade_record = {
            'symbol': symbol,
            'action': 'BUY',
            'price': buy_price,
            'quantity': quantity,
            'cost': cost,
            'timestamp': timestamp
        }
        
        # 添加触发信号信息（如果有）
        if hasattr(self, '_current_prediction'):
            trade_record['signal'] = {
                'prob_surge': self._current_prediction.get('prob_surge', 0),
                'prob_end': self._current_prediction.get('prob_end', 0),
                'prob_stable': self._current_prediction.get('prob_stable', 0),
                'top_factors': self._current_prediction.get('top_factors', {}),
                'attention_weights': self._current_prediction.get('attention_weights')
            }
        
        self.trades.append(trade_record)
        
        logger.debug(f"买入 {symbol} @ {buy_price:.2f}, 数量: {quantity}")
    
    def _sell(self, symbol: str, price: float, timestamp: datetime, reason: str = 'signal'):
        """卖出"""
        if symbol not in self.position:
            return
        
        pos = self.position[symbol]
        
        # 考虑滑点和手续费
        sell_price = price * (1 - self.slippage)
        quantity = pos['quantity']
        revenue = quantity * sell_price * (1 - self.commission_rate)
        
        self.cash += revenue
        
        # 计算盈亏
        pnl = revenue - (quantity * pos['cost'])
        pnl_pct = pnl / (quantity * pos['cost'])
        
        # 记录交易（包含信号信息）
        trade_record = {
            'symbol': symbol,
            'action': 'SELL',
            'price': sell_price,
            'quantity': quantity,
            'revenue': revenue,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'reason': reason,
            'timestamp': timestamp,
            'hold_duration': (timestamp - pos['buy_time']).total_seconds()
        }
        
        # 添加触发信号信息（如果有）
        if hasattr(self, '_current_prediction'):
            trade_record['signal'] = {
                'prob_surge': self._current_prediction.get('prob_surge', 0),
                'prob_end': self._current_prediction.get('prob_end', 0),
                'prob_stable': self._current_prediction.get('prob_stable', 0),
                'top_factors': self._current_prediction.get('top_factors', {}),
                'attention_weights': self._current_prediction.get('attention_weights')
            }
        
        self.trades.append(trade_record)
        
        # 移除持仓
        del self.position[symbol]
        
        logger.debug(f"卖出 {symbol} @ {sell_price:.2f}, 盈亏: {pnl_pct*100:.2f}%")
    
    def _get_price_at(
        self,
        symbol: str,
        timestamp: datetime,
        price_data: Dict[str, pd.DataFrame]
    ) -> Optional[float]:
        """获取指定时间的价格"""
        if symbol not in price_data:
            return None
        
        df = price_data[symbol]
        
        # 找到最接近的时间点
        df_ts = df[df['timestamp'] <= timestamp]
        
        if df_ts.empty:
            return None
        
        return df_ts.iloc[-1]['price']
    
    def _calculate_equity(
        self,
        timestamp: datetime,
        price_data: Dict[str, pd.DataFrame]
    ) -> float:
        """计算当前权益"""
        equity = self.cash
        
        for symbol, pos in self.position.items():
            price = self._get_price_at(symbol, timestamp, price_data)
            if price:
                equity += pos['quantity'] * price
        
        return equity
    
    def _calculate_metrics(self) -> Dict:
        """计算性能指标"""
        # 权益曲线
        equity_df = pd.DataFrame(self.equity_curve)
        
        if equity_df.empty:
            return self._empty_metrics()
        
        # 总收益率
        final_equity = equity_df.iloc[-1]['equity']
        total_return = (final_equity - self.initial_capital) / self.initial_capital
        
        # 最大回撤
        rolling_max = equity_df['equity'].expanding().max()
        drawdown = (equity_df['equity'] - rolling_max) / rolling_max
        max_drawdown = drawdown.min()
        
        # 夏普比率（假设无风险利率=0）
        returns = equity_df['equity'].pct_change().dropna()
        if len(returns) > 0 and returns.std() > 0:
            sharpe_ratio = returns.mean() / returns.std() * np.sqrt(252)  # 年化
        else:
            sharpe_ratio = 0
        
        # 索提诺比率（只考虑下行风险）
        if len(returns) > 0:
            downside_returns = returns[returns < 0]
            if len(downside_returns) > 0 and downside_returns.std() > 0:
                sortino_ratio = returns.mean() / downside_returns.std() * np.sqrt(252)
            else:
                sortino_ratio = 0
        else:
            sortino_ratio = 0
        
        # 交易统计
        if self.trades:
            sell_trades = [t for t in self.trades if t['action'] == 'SELL']
            
            if sell_trades:
                win_trades = [t for t in sell_trades if t['pnl'] > 0]
                loss_trades = [t for t in sell_trades if t['pnl'] < 0]
                win_rate = len(win_trades) / len(sell_trades)
                
                avg_win = np.mean([t['pnl_pct'] for t in win_trades]) if win_trades else 0
                avg_loss = np.mean([t['pnl_pct'] for t in loss_trades]) if loss_trades else 0
                
                profit_factor = abs(avg_win / avg_loss) if avg_loss != 0 else 0
                
                # 总盈亏
                total_pnl = sum([t['pnl'] for t in sell_trades])
                avg_hold_duration = np.mean([t['hold_duration'] for t in sell_trades])
            else:
                win_rate = 0
                profit_factor = 0
                total_pnl = 0
                avg_hold_duration = 0
        else:
            win_rate = 0
            profit_factor = 0
            total_pnl = 0
            avg_hold_duration = 0
        
        return {
            'total_return': total_return,
            'max_drawdown': max_drawdown,
            'sharpe_ratio': sharpe_ratio,
            'sortino_ratio': sortino_ratio,
            'win_rate': win_rate,
            'profit_factor': profit_factor,
            'total_trades': len([t for t in self.trades if t['action'] == 'BUY']),
            'final_equity': final_equity,
            'total_pnl': total_pnl,
            'avg_hold_duration': avg_hold_duration
        }
    
    def _empty_metrics(self) -> Dict:
        """空指标"""
        return {
            'total_return': 0,
            'max_drawdown': 0,
            'sharpe_ratio': 0,
            'sortino_ratio': 0,
            'win_rate': 0,
            'profit_factor': 0,
            'total_trades': 0,
            'final_equity': self.initial_capital,
            'total_pnl': 0,
            'avg_hold_duration': 0
        }
    
    def get_pnl_curve(self) -> pd.DataFrame:
        """
        获取PnL曲线
        
        Returns:
            DataFrame: 包含时间、权益、现金、持仓价值、累计盈亏
        """
        if not self.equity_curve:
            return pd.DataFrame()
        
        df = pd.DataFrame(self.equity_curve)
        df['holdings_value'] = df['equity'] - df['cash']
        df['cumulative_pnl'] = df['equity'] - self.initial_capital
        df['cumulative_pnl_pct'] = df['cumulative_pnl'] / self.initial_capital
        
        return df
    
    def get_signal_performance(self, true_labels: Optional[np.ndarray] = None) -> Dict:
        """
        获取信号性能分析
        
        Args:
            true_labels: 真实标签数组，形状为 (n_samples,)，可选
        
        Returns:
            dict: 信号性能指标
        """
        if not self.signals:
            return {
                'total_signals': 0,
                'surge_signals': 0,
                'end_signals': 0,
                'stable_signals': 0
            }
        
        # 统计各类信号数量
        surge_signals = [s for s in self.signals if s['predicted_class'] == 1]
        end_signals = [s for s in self.signals if s['predicted_class'] == 2]
        stable_signals = [s for s in self.signals if s['predicted_class'] == 0]
        
        result = {
            'total_signals': len(self.signals),
            'surge_signals': len(surge_signals),
            'end_signals': len(end_signals),
            'stable_signals': len(stable_signals),
            'surge_signal_pct': len(surge_signals) / len(self.signals) if self.signals else 0,
            'end_signal_pct': len(end_signals) / len(self.signals) if self.signals else 0,
        }
        
        # 如果提供了真实标签，计算精确率、召回率、F1
        if true_labels is not None and len(true_labels) == len(self.signals):
            from sklearn.metrics import precision_recall_fscore_support, confusion_matrix
            
            predicted = np.array([s['predicted_class'] for s in self.signals])
            
            # 计算每个类别的指标
            precision, recall, f1, support = precision_recall_fscore_support(
                true_labels, predicted, average=None, zero_division=0
            )
            
            # 混淆矩阵
            cm = confusion_matrix(true_labels, predicted)
            
            result.update({
                # 拉升信号（类别1）
                'surge_precision': float(precision[1]) if len(precision) > 1 else 0,
                'surge_recall': float(recall[1]) if len(recall) > 1 else 0,
                'surge_f1': float(f1[1]) if len(f1) > 1 else 0,
                
                # 结束信号（类别2）
                'end_precision': float(precision[2]) if len(precision) > 2 else 0,
                'end_recall': float(recall[2]) if len(recall) > 2 else 0,
                'end_f1': float(f1[2]) if len(f1) > 2 else 0,
                
                # 平稳信号（类别0）
                'stable_precision': float(precision[0]) if len(precision) > 0 else 0,
                'stable_recall': float(recall[0]) if len(recall) > 0 else 0,
                'stable_f1': float(f1[0]) if len(f1) > 0 else 0,
                
                # 混淆矩阵
                'confusion_matrix': cm.tolist(),
                
                # 总体准确率
                'accuracy': float(np.mean(predicted == true_labels))
            })
        
        # 信号响应时间分析（基于交易）
        if self.trades:
            buy_trades = [t for t in self.trades if t['action'] == 'BUY']
            sell_trades = [t for t in self.trades if t['action'] == 'SELL']
            
            # 计算信号到交易的平均时间（这里简化，实际可能需要更复杂的逻辑）
            result['trades_from_surge_signals'] = len(buy_trades)
            result['trades_from_end_signals'] = len([t for t in sell_trades if t.get('reason') == 'end_signal'])
            result['stop_loss_exits'] = len([t for t in sell_trades if t.get('reason') == 'stop_loss'])
        
        return result
    
    def get_trades_summary(self) -> Dict:
        """
        获取交易汇总（按标的分组）
        
        Returns:
            dict: {symbol: {total_trades, win_rate, total_pnl, ...}}
        """
        if not self.trades:
            return {}
        
        summary = {}
        sell_trades = [t for t in self.trades if t['action'] == 'SELL']
        
        for trade in sell_trades:
            symbol = trade['symbol']
            if symbol not in summary:
                summary[symbol] = {
                    'total_trades': 0,
                    'win_trades': 0,
                    'loss_trades': 0,
                    'total_pnl': 0,
                    'max_pnl': float('-inf'),
                    'min_pnl': float('inf')
                }
            
            summary[symbol]['total_trades'] += 1
            summary[symbol]['total_pnl'] += trade['pnl']
            
            if trade['pnl'] > 0:
                summary[symbol]['win_trades'] += 1
            else:
                summary[symbol]['loss_trades'] += 1
            
            summary[symbol]['max_pnl'] = max(summary[symbol]['max_pnl'], trade['pnl'])
            summary[symbol]['min_pnl'] = min(summary[symbol]['min_pnl'], trade['pnl'])
        
        # 计算胜率
        for symbol in summary:
            total = summary[symbol]['total_trades']
            summary[symbol]['win_rate'] = summary[symbol]['win_trades'] / total if total > 0 else 0
        
        return summary
    
    def backtest_by_days(
        self,
        symbols: List[str],
        start_date: date,
        end_date: date,
        predictor,
        feature_builder,
        strategy: str = 'intraday'
    ) -> Dict:
        """
        按天回测
        
        Args:
            symbols: 标的列表
            start_date: 开始日期
            end_date: 结束日期
            predictor: 预测器（LSTM或XGBoost）
            feature_builder: 特征构建器
            strategy: 策略类型
                - 'intraday': 日内秒级交易（保留原逻辑）
                - 'daily_open': 每天开盘买入，收盘卖出
        
        Returns:
            dict: 回测结果
        """
        logger.info("=" * 80)
        logger.info(f"按天回测 ({strategy})")
        logger.info("=" * 80)
        
        daily_results = []
        
        current_date = start_date
        while current_date <= end_date:
            # 跳过周末
            if current_date.weekday() >= 5:
                current_date += timedelta(days=1)
                continue
            
            logger.info(f"\n回测日期: {current_date}")
            
            for symbol in symbols:
                try:
                    day_result = self._backtest_single_day(
                        symbol=symbol,
                        trade_date=current_date,
                        predictor=predictor,
                        feature_builder=feature_builder,
                        strategy=strategy
                    )
                    
                    if day_result:
                        daily_results.append(day_result)
                        logger.info(f"  {symbol}: PnL={day_result['pnl_pct']*100:.2f}%")
                
                except Exception as e:
                    logger.error(f"  {symbol} 回测失败: {e}")
                    continue
            
            current_date += timedelta(days=1)
        
        # 汇总每日P&L
        summary = self._aggregate_daily_results(daily_results)
        
        logger.info("=" * 80)
        logger.info("按天回测完成")
        logger.info(f"  总交易日: {summary['total_days']}")
        logger.info(f"  总交易次数: {summary['total_trades']}")
        logger.info(f"  胜率: {summary['win_rate']*100:.1f}%")
        logger.info(f"  平均收益率: {summary['avg_return']*100:.2f}%")
        logger.info(f"  夏普比率: {summary['sharpe_ratio']:.2f}")
        logger.info("=" * 80)
        
        return {
            'summary': summary,
            'daily_results': daily_results
        }
    
    def _backtest_single_day(
        self,
        symbol: str,
        trade_date: date,
        predictor,
        feature_builder,
        strategy: str
    ) -> Optional[Dict]:
        """
        回测单个交易日
        
        Returns:
            dict: 当日回测结果或None
        """
        # 获取当天特征
        features, timestamps, segment_info = feature_builder.build_features_by_day_segments(
            symbol=symbol,
            trade_date=trade_date
        )
        
        if len(features) == 0:
            return None
        
        if strategy == 'daily_open':
            # 策略：开盘买入，收盘卖出
            return self._daily_open_close_strategy(
                symbol, trade_date, features, timestamps, predictor
            )
        else:
            # 策略：日内秒级交易
            return self._intraday_trading_strategy(
                symbol, trade_date, features, timestamps, predictor
            )
    
    def _daily_open_close_strategy(
        self,
        symbol: str,
        trade_date: date,
        features: np.ndarray,
        timestamps: List[datetime],
        predictor
    ) -> Optional[Dict]:
        """
        开盘买入、收盘卖出策略
        
        使用开盘30分钟内的信号平均值决定是否买入
        """
        # 只用开盘30分钟内的样本
        morning_cutoff = datetime.combine(trade_date, time(10, 0))
        morning_mask = np.array([ts < morning_cutoff for ts in timestamps])
        
        if morning_mask.sum() == 0:
            return None
        
        morning_features = features[morning_mask]
        
        # 预测
        try:
            # 根据预测器类型选择预测方法
            if hasattr(predictor, 'predict_batch'):
                # LSTM预测器
                import torch
                with torch.no_grad():
                    inputs = torch.FloatTensor(morning_features)
                    outputs = predictor.model(inputs)
                    probs = torch.softmax(outputs, dim=1).numpy()
            else:
                # XGBoost预测器（需要聚合特征）
                # 这里简化：直接返回None
                return None
            
            # 计算平均拉升概率
            avg_surge_prob = probs[:, 1].mean()
            
            logger.debug(f"    开盘信号平均拉升概率: {avg_surge_prob:.3f}")
            
            # 决策阈值
            if avg_surge_prob < 0.70:
                return None
            
            # 获取开盘价和收盘价
            entry_price = self._get_open_price(symbol, trade_date)
            exit_price = self._get_close_price(symbol, trade_date)
            
            if entry_price is None or exit_price is None:
                return None
            
            # 计算盈亏
            pnl_pct = (exit_price - entry_price) / entry_price
            
            result = {
                'symbol': symbol,
                'trade_date': trade_date,
                'entry_price': entry_price,
                'exit_price': exit_price,
                'pnl_pct': pnl_pct,
                'avg_surge_prob': avg_surge_prob,
                'strategy': 'daily_open_close'
            }
            
            return result
        
        except Exception as e:
            logger.error(f"    预测失败: {e}")
            return None
    
    def _intraday_trading_strategy(
        self,
        symbol: str,
        trade_date: date,
        features: np.ndarray,
        timestamps: List[datetime],
        predictor
    ) -> Optional[Dict]:
        """
        日内交易策略
        
        使用秒级信号进行日内交易，当天结束时平仓
        """
        # TODO: 实现日内交易逻辑
        # 这里需要实现完整的日内回测逻辑
        pass
    
    def _get_open_price(self, symbol: str, trade_date: date) -> Optional[float]:
        """获取开盘价"""
        start_time = datetime.combine(trade_date, time(9, 30))
        end_time = datetime.combine(trade_date, time(9, 35))
        
        conn = self.db.get_connection() if hasattr(self, 'db') else None
        if not conn:
            return None
        
        try:
            cursor = conn.cursor()
            
            query = """
                SELECT price
                FROM market_data_l1
                WHERE symbol = %s
                  AND timestamp >= %s
                  AND timestamp <= %s
                ORDER BY timestamp
                LIMIT 1
            """
            
            cursor.execute(query, (symbol, start_time, end_time))
            row = cursor.fetchone()
            
            return float(row[0]) if row else None
        
        except Exception as e:
            logger.error(f"获取开盘价失败: {e}")
            return None
    
    def _get_close_price(self, symbol: str, trade_date: date) -> Optional[float]:
        """获取收盘价"""
        start_time = datetime.combine(trade_date, time(14, 55))
        end_time = datetime.combine(trade_date, time(15, 0))
        
        conn = self.db.get_connection() if hasattr(self, 'db') else None
        if not conn:
            return None
        
        try:
            cursor = conn.cursor()
            
            query = """
                SELECT price
                FROM market_data_l1
                WHERE symbol = %s
                  AND timestamp >= %s
                  AND timestamp <= %s
                ORDER BY timestamp DESC
                LIMIT 1
            """
            
            cursor.execute(query, (symbol, start_time, end_time))
            row = cursor.fetchone()
            
            return float(row[0]) if row else None
        
        except Exception as e:
            logger.error(f"获取收盘价失败: {e}")
            return None
    
    def _aggregate_daily_results(self, daily_results: List[Dict]) -> Dict:
        """
        汇总每日回测结果
        
        Returns:
            dict: 汇总指标
        """
        if not daily_results:
            return {
                'total_days': 0,
                'total_trades': 0,
                'win_rate': 0,
                'avg_return': 0,
                'sharpe_ratio': 0,
                'max_drawdown': 0
            }
        
        df = pd.DataFrame(daily_results)
        
        # 基本统计
        total_days = len(df)
        total_trades = len(df)
        win_trades = (df['pnl_pct'] > 0).sum()
        win_rate = win_trades / total_trades if total_trades > 0 else 0
        
        # 收益统计
        avg_return = df['pnl_pct'].mean()
        std_return = df['pnl_pct'].std()
        
        # 夏普比率
        sharpe_ratio = (avg_return / std_return * np.sqrt(252)) if std_return > 0 else 0
        
        # 最大回撤
        cumulative_returns = (1 + df['pnl_pct']).cumprod()
        running_max = cumulative_returns.expanding().max()
        drawdown = (cumulative_returns - running_max) / running_max
        max_drawdown = drawdown.min()
        
        return {
            'total_days': total_days,
            'total_trades': total_trades,
            'win_trades': int(win_trades),
            'loss_trades': total_trades - int(win_trades),
            'win_rate': float(win_rate),
            'avg_return': float(avg_return),
            'std_return': float(std_return),
            'sharpe_ratio': float(sharpe_ratio),
            'max_drawdown': float(max_drawdown),
            'best_day': float(df['pnl_pct'].max()),
            'worst_day': float(df['pnl_pct'].min())
        }

