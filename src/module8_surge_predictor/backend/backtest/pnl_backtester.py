#!/usr/bin/env python
# coding: utf-8
"""
盈利导向回测器 (PnL Backtester)

核心特点：
1. 以实际盈亏为评估标准
2. 支持神经网络模型在线推理
3. 完整的交易模拟（含滑点、手续费）
4. 多维度评估指标
"""
import torch
import numpy as np
import pandas as pd
from datetime import datetime, timedelta, date, time
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field
import logging
import json
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class Trade:
    """交易记录"""
    symbol: str
    entry_time: datetime
    exit_time: datetime
    entry_price: float
    exit_price: float
    size: float  # 仓位比例
    direction: int  # 1=多, -1=空
    pnl: float  # 收益率
    pnl_amount: float  # 收益金额
    commission: float  # 手续费
    slippage: float  # 滑点成本
    reason: str  # 平仓原因
    expected_return: float  # 模型预期收益
    confidence: float  # 模型置信度
    
    def to_dict(self) -> Dict:
        return {
            'symbol': self.symbol,
            'entry_time': self.entry_time.isoformat(),
            'exit_time': self.exit_time.isoformat(),
            'entry_price': round(self.entry_price, 4),
            'exit_price': round(self.exit_price, 4),
            'size': round(self.size, 4),
            'direction': self.direction,
            'pnl': round(self.pnl, 6),
            'pnl_amount': round(self.pnl_amount, 2),
            'commission': round(self.commission, 4),
            'slippage': round(self.slippage, 4),
            'reason': self.reason,
            'expected_return': round(self.expected_return, 6),
            'confidence': round(self.confidence, 4),
            'hold_seconds': (self.exit_time - self.entry_time).total_seconds()
        }


@dataclass
class BacktestState:
    """回测状态"""
    capital: float = 100000.0  # 初始资金
    cash: float = 100000.0  # 可用现金
    equity: float = 100000.0  # 总权益
    positions: Dict = field(default_factory=dict)  # 持仓
    trades: List = field(default_factory=list)  # 交易记录
    equity_curve: List = field(default_factory=list)  # 权益曲线
    daily_returns: List = field(default_factory=list)  # 日收益


class PnLBacktester:
    """
    盈利导向回测器
    
    使用神经网络模型进行在线推理回测
    """
    
    def __init__(
        self,
        model: torch.nn.Module,
        db_manager,
        feature_builder,
        config: Optional[Dict] = None
    ):
        """
        Args:
            model: 训练好的神经网络模型
            db_manager: 数据库管理器
            feature_builder: 特征构建器
            config: 回测配置
        """
        self.model = model
        self.db = db_manager
        self.feature_builder = feature_builder
        
        if config is None:
            config = {}
        
        # 资金配置
        self.initial_capital = config.get('initial_capital', 100000)
        
        # 交易成本
        self.commission_rate = config.get('commission_rate', 0.0003)  # 万三
        self.slippage = config.get('slippage', 0.0001)  # 1BP滑点
        
        # 仓位管理
        self.max_position_pct = config.get('max_position_pct', 0.3)  # 单标的最大30%
        self.max_total_positions = config.get('max_total_positions', 5)
        
        # 风险控制
        self.stop_loss = config.get('stop_loss', 0.01)  # 1%止损
        self.take_profit = config.get('take_profit', 0.03)  # 3%止盈
        self.trailing_stop = config.get('trailing_stop', 0.005)  # 0.5%追踪止损
        
        # 信号阈值
        self.min_expected_return = config.get('min_expected_return', 0.002)
        self.min_confidence = config.get('min_confidence', 0.6)
        self.max_volatility = config.get('max_volatility', 0.015)
        
        # 设备
        self.device = config.get('device', 'cpu')
        self.model.to(self.device)
        self.model.eval()
        
        logger.info("PnL回测器初始化完成")
        logger.info(f"  初始资金: {self.initial_capital:,}")
        logger.info(f"  手续费率: {self.commission_rate*10000:.1f}BP")
    
    def run_backtest(
        self,
        symbols: List[str],
        start_date: str,
        end_date: str,
        progress_callback: Optional[callable] = None
    ) -> Dict:
        """
        运行回测
        
        Args:
            symbols: 标的列表
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)
            progress_callback: 进度回调
        
        Returns:
            回测结果
        """
        logger.info("=" * 60)
        logger.info(f"开始回测: {start_date} ~ {end_date}")
        logger.info(f"标的数量: {len(symbols)}")
        logger.info("=" * 60)
        
        # 初始化状态
        state = BacktestState(
            capital=self.initial_capital,
            cash=self.initial_capital,
            equity=self.initial_capital
        )
        
        # 解析日期
        start_dt = datetime.strptime(start_date, '%Y-%m-%d').date()
        end_dt = datetime.strptime(end_date, '%Y-%m-%d').date()
        
        # 生成交易日列表
        current_date = start_dt
        trading_days = []
        while current_date <= end_dt:
            if current_date.weekday() < 5:  # 周一到周五
                trading_days.append(current_date)
            current_date += timedelta(days=1)
        
        total_days = len(trading_days)
        
        # 逐日回测
        for day_idx, trade_date in enumerate(trading_days):
            if progress_callback:
                progress_callback(
                    int((day_idx + 1) / total_days * 100),
                    f'回测 {trade_date}'
                )
            
            day_result = self._backtest_day(state, symbols, trade_date)
            
            # 记录日收益
            if state.equity > 0:
                daily_return = (state.equity - state.capital) / state.capital
                state.daily_returns.append({
                    'date': trade_date.isoformat(),
                    'equity': state.equity,
                    'return': daily_return,
                    'trades': day_result.get('trades_count', 0)
                })
            
            logger.info(
                f"  {trade_date}: 权益 {state.equity:,.0f}, "
                f"日收益 {(state.equity/state.capital-1)*100:.2f}%, "
                f"交易 {day_result.get('trades_count', 0)} 笔"
            )
        
        # 计算统计指标
        stats = self._calculate_statistics(state)
        
        logger.info("=" * 60)
        logger.info("回测完成")
        logger.info(f"  总收益: {stats['total_return']*100:.2f}%")
        logger.info(f"  夏普比率: {stats['sharpe_ratio']:.2f}")
        logger.info(f"  最大回撤: {stats['max_drawdown']*100:.2f}%")
        logger.info(f"  胜率: {stats['win_rate']*100:.1f}%")
        logger.info("=" * 60)
        
        return {
            'success': True,
            'stats': stats,
            'trades': [t.to_dict() for t in state.trades],
            'equity_curve': state.equity_curve,
            'daily_returns': state.daily_returns,
            'config': {
                'start_date': start_date,
                'end_date': end_date,
                'symbols': symbols,
                'initial_capital': self.initial_capital
            }
        }
    
    def _backtest_day(
        self,
        state: BacktestState,
        symbols: List[str],
        trade_date: date
    ) -> Dict:
        """
        回测单日
        """
        trades_count = 0
        
        # 交易时段
        morning_start = datetime.combine(trade_date, time(9, 30))
        morning_end = datetime.combine(trade_date, time(11, 30))
        afternoon_start = datetime.combine(trade_date, time(13, 0))
        afternoon_end = datetime.combine(trade_date, time(15, 0))
        
        # 模拟5秒级别的tick
        for session_start, session_end in [(morning_start, morning_end), (afternoon_start, afternoon_end)]:
            current_time = session_start
            
            while current_time < session_end:
                # 对每个标的进行处理
                for symbol in symbols:
                    try:
                        # 1. 检查现有持仓
                        self._check_position(state, symbol, current_time)
                        
                        # 2. 如果没有持仓，寻找入场机会
                        if symbol not in state.positions:
                            if len(state.positions) < self.max_total_positions:
                                signal = self._get_model_signal(symbol, current_time)
                                
                                if signal and self._should_enter(signal):
                                    self._open_position(state, symbol, signal, current_time)
                                    trades_count += 1
                    
                    except Exception as e:
                        logger.debug(f"处理 {symbol} @ {current_time} 失败: {e}")
                
                # 更新权益曲线
                self._update_equity(state, current_time)
                
                # 下一个时间点（5秒）
                current_time += timedelta(seconds=5)
        
        # 收盘平仓
        self._close_all_positions(state, afternoon_end, 'end_of_day')
        
        return {'trades_count': trades_count}
    
    def _get_model_signal(
        self,
        symbol: str,
        timestamp: datetime
    ) -> Optional[Dict]:
        """
        获取模型信号
        """
        try:
            # 获取特征（需要往前取seq_length的数据）
            start_time = timestamp - timedelta(seconds=60)  # 假设seq_length=30，多取一些
            
            features, timestamps = self.feature_builder.build_features(
                symbol, start_time, timestamp
            )
            
            if len(features) == 0:
                return None
            
            # 取最后一个样本
            x = torch.FloatTensor(features[-1:]).to(self.device)  # [1, seq_len, num_factors]
            
            # 模型推理
            with torch.no_grad():
                outputs = self.model(x)
            
            # 提取输出
            signal = {
                'expected_return': float(outputs['expected_return'][0]),
                'volatility': float(outputs['volatility'][0]),
                'confidence': float(outputs['confidence'][0]),
                'action_probs': outputs['action_probs'][0].cpu().numpy().tolist()
            }
            
            return signal
            
        except Exception as e:
            logger.debug(f"获取信号失败 {symbol}: {e}")
            return None
    
    def _should_enter(self, signal: Dict) -> bool:
        """判断是否应该入场"""
        expected_return = signal['expected_return']
        volatility = signal['volatility']
        confidence = signal['confidence']
        action_probs = signal['action_probs']
        
        # 买入概率
        buy_prob = action_probs[1] if len(action_probs) > 1 else 0
        
        # 入场条件
        return (
            expected_return > self.min_expected_return and
            volatility < self.max_volatility and
            confidence > self.min_confidence and
            buy_prob > 0.5
        )
    
    def _open_position(
        self,
        state: BacktestState,
        symbol: str,
        signal: Dict,
        timestamp: datetime
    ):
        """开仓"""
        # 获取当前价格
        price = self._get_current_price(symbol, timestamp)
        if price <= 0:
            return
        
        # 计算仓位大小
        position_size = min(
            self.max_position_pct,
            signal['confidence'] * self.max_position_pct
        )
        
        # 计算买入金额和股数
        buy_amount = state.cash * position_size
        
        # 扣除手续费和滑点
        actual_price = price * (1 + self.slippage)
        commission = buy_amount * self.commission_rate
        
        # 记录持仓
        state.positions[symbol] = {
            'entry_time': timestamp,
            'entry_price': actual_price,
            'size': position_size,
            'amount': buy_amount - commission,
            'max_price': actual_price,
            'expected_return': signal['expected_return'],
            'confidence': signal['confidence'],
            'stop_loss': actual_price * (1 - self.stop_loss),
            'take_profit': actual_price * (1 + self.take_profit)
        }
        
        # 更新现金
        state.cash -= buy_amount
        
        logger.debug(f"开仓 {symbol} @ {actual_price:.2f}, 仓位 {position_size*100:.1f}%")
    
    def _check_position(
        self,
        state: BacktestState,
        symbol: str,
        timestamp: datetime
    ):
        """检查持仓，判断是否需要平仓"""
        if symbol not in state.positions:
            return
        
        position = state.positions[symbol]
        current_price = self._get_current_price(symbol, timestamp)
        
        if current_price <= 0:
            return
        
        # 更新最高价
        position['max_price'] = max(position['max_price'], current_price)
        
        # 计算收益
        pnl = (current_price - position['entry_price']) / position['entry_price']
        
        # 检查止损
        if current_price <= position['stop_loss']:
            self._close_position(state, symbol, current_price, timestamp, 'stop_loss')
            return
        
        # 检查止盈
        if current_price >= position['take_profit']:
            self._close_position(state, symbol, current_price, timestamp, 'take_profit')
            return
        
        # 检查追踪止损
        if pnl > 0:
            max_profit = (position['max_price'] - position['entry_price']) / position['entry_price']
            drawdown = max_profit - pnl
            
            if drawdown > self.trailing_stop and max_profit > self.trailing_stop:
                self._close_position(state, symbol, current_price, timestamp, 'trailing_stop')
                return
    
    def _close_position(
        self,
        state: BacktestState,
        symbol: str,
        exit_price: float,
        timestamp: datetime,
        reason: str
    ):
        """平仓"""
        if symbol not in state.positions:
            return
        
        position = state.positions[symbol]
        
        # 计算滑点和手续费
        actual_exit_price = exit_price * (1 - self.slippage)
        
        # 计算收益
        pnl = (actual_exit_price - position['entry_price']) / position['entry_price']
        pnl_amount = position['amount'] * pnl
        commission = position['amount'] * self.commission_rate
        
        # 更新现金
        state.cash += position['amount'] * (1 + pnl) - commission
        
        # 记录交易
        trade = Trade(
            symbol=symbol,
            entry_time=position['entry_time'],
            exit_time=timestamp,
            entry_price=position['entry_price'],
            exit_price=actual_exit_price,
            size=position['size'],
            direction=1,
            pnl=pnl,
            pnl_amount=pnl_amount,
            commission=commission * 2,  # 买入+卖出
            slippage=self.slippage * 2,
            reason=reason,
            expected_return=position['expected_return'],
            confidence=position['confidence']
        )
        state.trades.append(trade)
        
        # 删除持仓
        del state.positions[symbol]
        
        logger.debug(f"平仓 {symbol} @ {actual_exit_price:.2f}, 收益 {pnl*100:.2f}%, 原因: {reason}")
    
    def _close_all_positions(
        self,
        state: BacktestState,
        timestamp: datetime,
        reason: str
    ):
        """平掉所有持仓"""
        symbols = list(state.positions.keys())
        for symbol in symbols:
            price = self._get_current_price(symbol, timestamp)
            if price > 0:
                self._close_position(state, symbol, price, timestamp, reason)
    
    def _get_current_price(self, symbol: str, timestamp: datetime) -> float:
        """获取当前价格"""
        try:
            df = self.db.get_raw_market_data(
                symbol,
                timestamp - timedelta(seconds=5),
                timestamp,
                level='L1'
            )
            
            if df.empty:
                return 0
            
            if 'price' in df.columns:
                return float(df['price'].iloc[-1])
            elif 'last_price' in df.columns:
                return float(df['last_price'].iloc[-1])
            else:
                return 0
                
        except Exception:
            return 0
    
    def _update_equity(self, state: BacktestState, timestamp: datetime):
        """更新权益"""
        # 计算持仓市值
        position_value = 0
        for symbol, position in state.positions.items():
            price = self._get_current_price(symbol, timestamp)
            if price > 0:
                current_value = position['amount'] * (price / position['entry_price'])
                position_value += current_value
            else:
                position_value += position['amount']
        
        # 总权益
        state.equity = state.cash + position_value
        
        # 记录权益曲线
        state.equity_curve.append({
            'timestamp': timestamp.isoformat(),
            'equity': state.equity,
            'cash': state.cash,
            'position_value': position_value
        })
    
    def _calculate_statistics(self, state: BacktestState) -> Dict:
        """计算统计指标"""
        trades = state.trades
        
        if not trades:
            return {
                'total_return': 0,
                'sharpe_ratio': 0,
                'max_drawdown': 0,
                'win_rate': 0,
                'total_trades': 0,
                'avg_pnl': 0,
                'profit_factor': 0
            }
        
        # 基础统计
        total_trades = len(trades)
        win_trades = [t for t in trades if t.pnl > 0]
        lose_trades = [t for t in trades if t.pnl <= 0]
        
        win_rate = len(win_trades) / total_trades if total_trades > 0 else 0
        
        # 收益统计
        total_return = (state.equity - state.capital) / state.capital
        pnls = [t.pnl for t in trades]
        avg_pnl = np.mean(pnls)
        
        # 盈利因子
        total_profit = sum(t.pnl for t in win_trades) if win_trades else 0
        total_loss = abs(sum(t.pnl for t in lose_trades)) if lose_trades else 0
        profit_factor = total_profit / total_loss if total_loss > 0 else float('inf')
        
        # 夏普比率
        if len(state.daily_returns) > 1:
            daily_rets = [d['return'] for d in state.daily_returns[1:]]  # 排除第一天
            if len(daily_rets) > 0 and np.std(daily_rets) > 0:
                sharpe_ratio = np.mean(daily_rets) / np.std(daily_rets) * np.sqrt(252)
            else:
                sharpe_ratio = 0
        else:
            sharpe_ratio = 0
        
        # 最大回撤
        equity_curve = [e['equity'] for e in state.equity_curve]
        if equity_curve:
            peak = equity_curve[0]
            max_drawdown = 0
            for eq in equity_curve:
                peak = max(peak, eq)
                drawdown = (peak - eq) / peak
                max_drawdown = max(max_drawdown, drawdown)
        else:
            max_drawdown = 0
        
        # 持仓时间统计
        hold_times = [(t.exit_time - t.entry_time).total_seconds() for t in trades]
        avg_hold_time = np.mean(hold_times) if hold_times else 0
        
        return {
            'total_return': total_return,
            'total_return_pct': round(total_return * 100, 2),
            'sharpe_ratio': round(sharpe_ratio, 2),
            'max_drawdown': round(max_drawdown, 4),
            'max_drawdown_pct': round(max_drawdown * 100, 2),
            'win_rate': round(win_rate, 4),
            'win_rate_pct': round(win_rate * 100, 1),
            'total_trades': total_trades,
            'win_trades': len(win_trades),
            'lose_trades': len(lose_trades),
            'avg_pnl': round(avg_pnl, 6),
            'avg_pnl_pct': round(avg_pnl * 100, 3),
            'profit_factor': round(profit_factor, 2),
            'avg_hold_time': round(avg_hold_time, 0),
            'final_equity': round(state.equity, 2),
            'total_commission': round(sum(t.commission for t in trades), 2),
            'expected_vs_actual': {
                'avg_expected': round(np.mean([t.expected_return for t in trades]), 6),
                'avg_actual': round(avg_pnl, 6),
                'correlation': self._calculate_correlation(trades)
            }
        }
    
    def _calculate_correlation(self, trades: List[Trade]) -> float:
        """计算预期收益与实际收益的相关性"""
        if len(trades) < 5:
            return 0
        
        expected = [t.expected_return for t in trades]
        actual = [t.pnl for t in trades]
        
        try:
            corr = np.corrcoef(expected, actual)[0, 1]
            return round(corr, 4) if not np.isnan(corr) else 0
        except:
            return 0
    
    def save_results(self, results: Dict, filepath: str):
        """保存回测结果"""
        filepath = Path(filepath)
        filepath.parent.mkdir(parents=True, exist_ok=True)
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=2, ensure_ascii=False, default=str)
        
        logger.info(f"回测结果已保存: {filepath}")


class WalkForwardBacktester(PnLBacktester):
    """
    滚动回测器
    
    使用滚动窗口进行训练和测试，避免前视偏差
    """
    
    def __init__(
        self,
        model_class,
        model_config: Dict,
        db_manager,
        feature_builder,
        label_generator,
        config: Optional[Dict] = None
    ):
        """
        Args:
            model_class: 模型类
            model_config: 模型配置
            label_generator: 标签生成器
        """
        # 不调用父类__init__，因为我们需要动态创建模型
        self.model_class = model_class
        self.model_config = model_config
        self.db = db_manager
        self.feature_builder = feature_builder
        self.label_generator = label_generator
        
        if config is None:
            config = {}
        
        # 滚动窗口配置
        self.train_days = config.get('train_days', 30)  # 训练窗口30天
        self.test_days = config.get('test_days', 5)  # 测试窗口5天
        self.retrain_interval = config.get('retrain_interval', 5)  # 每5天重新训练
        
        # 继承其他配置
        self.initial_capital = config.get('initial_capital', 100000)
        self.commission_rate = config.get('commission_rate', 0.0003)
        self.slippage = config.get('slippage', 0.0001)
        self.max_position_pct = config.get('max_position_pct', 0.3)
        self.max_total_positions = config.get('max_total_positions', 5)
        self.stop_loss = config.get('stop_loss', 0.01)
        self.take_profit = config.get('take_profit', 0.03)
        self.trailing_stop = config.get('trailing_stop', 0.005)
        self.min_expected_return = config.get('min_expected_return', 0.002)
        self.min_confidence = config.get('min_confidence', 0.6)
        self.max_volatility = config.get('max_volatility', 0.015)
        
        self.device = config.get('device', 'cpu')
        
        logger.info("滚动回测器初始化完成")
        logger.info(f"  训练窗口: {self.train_days}天")
        logger.info(f"  测试窗口: {self.test_days}天")
    
    def run_walk_forward(
        self,
        symbols: List[str],
        start_date: str,
        end_date: str,
        progress_callback: Optional[callable] = None
    ) -> Dict:
        """
        运行滚动回测
        """
        logger.info("=" * 60)
        logger.info(f"开始滚动回测: {start_date} ~ {end_date}")
        logger.info("=" * 60)
        
        start_dt = datetime.strptime(start_date, '%Y-%m-%d').date()
        end_dt = datetime.strptime(end_date, '%Y-%m-%d').date()
        
        all_results = []
        current_model = None
        
        # 滚动窗口
        window_start = start_dt
        
        while window_start < end_dt:
            # 训练期
            train_end = window_start + timedelta(days=self.train_days)
            
            # 测试期
            test_start = train_end
            test_end = min(test_start + timedelta(days=self.test_days), end_dt)
            
            if test_start >= end_dt:
                break
            
            logger.info(f"\n滚动窗口: 训练 {window_start}~{train_end}, 测试 {test_start}~{test_end}")
            
            # 训练模型
            current_model = self._train_model(symbols, window_start, train_end)
            
            if current_model is None:
                logger.warning("模型训练失败，跳过此窗口")
                window_start = test_end
                continue
            
            # 测试
            self.model = current_model
            self.model.eval()
            
            result = self.run_backtest(
                symbols,
                test_start.strftime('%Y-%m-%d'),
                test_end.strftime('%Y-%m-%d'),
                progress_callback=None
            )
            
            result['window'] = {
                'train_start': window_start.isoformat(),
                'train_end': train_end.isoformat(),
                'test_start': test_start.isoformat(),
                'test_end': test_end.isoformat()
            }
            
            all_results.append(result)
            
            # 移动窗口
            window_start = test_end
        
        # 汇总结果
        summary = self._summarize_walk_forward_results(all_results)
        
        return {
            'success': True,
            'summary': summary,
            'window_results': all_results
        }
    
    def _train_model(
        self,
        symbols: List[str],
        start_date: date,
        end_date: date
    ) -> Optional[torch.nn.Module]:
        """训练模型"""
        try:
            from ..model.profit_predictor import ProfitPredictorNet
            from ..model.trainer import ModelTrainer
            from ..data.data_loader import DataLoaderFactory
            
            # 收集训练数据
            all_features = []
            all_labels = []
            
            for symbol in symbols:
                try:
                    start_time = datetime.combine(start_date, time(9, 30))
                    end_time = datetime.combine(end_date, time(15, 0))
                    
                    features, timestamps = self.feature_builder.build_features(
                        symbol, start_time, end_time
                    )
                    
                    if len(features) == 0:
                        continue
                    
                    labels = self.label_generator.generate_labels(
                        symbol, timestamps
                    )
                    
                    # 过滤有效样本
                    valid_mask = labels['valid_mask']
                    all_features.append(features[valid_mask])
                    
                    # 组合标签
                    for i in range(valid_mask.sum()):
                        all_labels.append({
                            'future_return': labels['future_return'][valid_mask][i],
                            'future_volatility': labels['future_volatility'][valid_mask][i],
                            'action_label': labels['action_label'][valid_mask][i]
                        })
                        
                except Exception as e:
                    logger.debug(f"处理 {symbol} 数据失败: {e}")
                    continue
            
            if not all_features:
                return None
            
            # 合并数据
            features = np.concatenate(all_features, axis=0)
            
            # 创建模型
            model = ProfitPredictorNet(**self.model_config)
            
            # 这里简化处理，实际应该完整训练
            # TODO: 实现完整训练流程
            
            return model
            
        except Exception as e:
            logger.error(f"模型训练失败: {e}")
            return None
    
    def _summarize_walk_forward_results(self, results: List[Dict]) -> Dict:
        """汇总滚动回测结果"""
        if not results:
            return {}
        
        successful_results = [r for r in results if r.get('success')]
        
        if not successful_results:
            return {'total_windows': len(results), 'successful_windows': 0}
        
        all_stats = [r['stats'] for r in successful_results]
        
        return {
            'total_windows': len(results),
            'successful_windows': len(successful_results),
            'avg_return': np.mean([s['total_return'] for s in all_stats]),
            'avg_sharpe': np.mean([s['sharpe_ratio'] for s in all_stats]),
            'avg_win_rate': np.mean([s['win_rate'] for s in all_stats]),
            'avg_max_drawdown': np.mean([s['max_drawdown'] for s in all_stats]),
            'total_trades': sum(s['total_trades'] for s in all_stats),
            'cumulative_return': np.prod([1 + s['total_return'] for s in all_stats]) - 1
        }
