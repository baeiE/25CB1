#!/usr/bin/env python
# coding: utf-8
"""
多区间组合交易引擎

核心模块，整合所有区间信号生成最终买卖决策
支持：
1. 10个时间区间的信号计算
2. 动态区间权重
3. 多区间确认机制
4. 止损止盈管理

作者: AI助手
日期: 2025-12-10
"""

import pandas as pd
import numpy as np
from typing import Optional, Dict, List, Tuple, Any
from dataclasses import dataclass, field
from enum import Enum
import psycopg2
from datetime import datetime, timedelta
import json
import logging

try:
    from .new_factors import NewFactorCalculator, calculate_new_factors
    from .interval_signal import (
        IntervalSignalCalculator, MultiIntervalSignalManager,
        IntervalConfig, IntervalSignal, SignalType, DEFAULT_INTERVAL_CONFIGS
    )
except ImportError:
    from new_factors import NewFactorCalculator, calculate_new_factors
    from interval_signal import (
        IntervalSignalCalculator, MultiIntervalSignalManager,
        IntervalConfig, IntervalSignal, SignalType, DEFAULT_INTERVAL_CONFIGS
    )

logger = logging.getLogger(__name__)


class TradeAction(Enum):
    """交易动作"""
    HOLD = 0       # 持有/观望
    BUY = 1        # 买入
    SELL = -1      # 卖出


@dataclass
class Position:
    """持仓信息"""
    symbol: str
    entry_price: float
    entry_time: pd.Timestamp
    quantity: float
    peak_price: float = 0.0       # 持仓期间最高价
    current_price: float = 0.0
    unrealized_pnl: float = 0.0
    
    def update_price(self, price: float):
        """更新价格"""
        self.current_price = price
        if price > self.peak_price:
            self.peak_price = price
        self.unrealized_pnl = (price - self.entry_price) / self.entry_price


@dataclass
class TradeDecision:
    """交易决策"""
    action: TradeAction
    timestamp: pd.Timestamp
    symbol: str
    price: float
    score: float = 0.0
    confidence: float = 0.0
    confirmed_intervals: int = 0
    reason: str = ""
    interval_signals: Dict[str, IntervalSignal] = field(default_factory=dict)
    
    def to_dict(self) -> Dict:
        return {
            'action': self.action.name,
            'timestamp': str(self.timestamp),
            'symbol': self.symbol,
            'price': self.price,
            'score': self.score,
            'confidence': self.confidence,
            'confirmed_intervals': self.confirmed_intervals,
            'reason': self.reason,
            'intervals': {k: v.to_dict() for k, v in self.interval_signals.items()}
        }


@dataclass
class CompositeEngineConfig:
    """组合引擎配置"""
    # 买入条件
    min_buy_score: float = 60.0           # 最低买入评分
    min_buy_intervals: int = 3            # 最少买入确认区间数
    buy_score_weight: float = 0.6         # 评分权重
    buy_confirm_weight: float = 0.4       # 确认数权重
    
    # 卖出条件
    min_sell_score: float = 50.0          # 最低卖出评分
    min_sell_intervals: int = 2           # 最少卖出确认区间数
    
    # 风险管理
    stop_loss_pct: float = 0.02           # 固定止损 2%
    trailing_stop_pct: float = 0.015      # 追踪止损 1.5%
    take_profit_pct: float = 0.05         # 目标止盈 5%
    max_hold_seconds: int = 7200          # 最大持仓时间 2小时
    
    # 回撤参数
    pullback_threshold: float = 0.4       # 回撤阈值 (最高-最低)×40%
    
    # 信号过滤
    min_volume_ratio: float = 1.5         # 最低量比
    min_gain_speed: float = 0.3           # 最低涨速 %/秒
    
    def to_dict(self) -> Dict:
        return {
            'min_buy_score': self.min_buy_score,
            'min_buy_intervals': self.min_buy_intervals,
            'min_sell_score': self.min_sell_score,
            'min_sell_intervals': self.min_sell_intervals,
            'stop_loss_pct': self.stop_loss_pct,
            'trailing_stop_pct': self.trailing_stop_pct,
            'take_profit_pct': self.take_profit_pct,
            'pullback_threshold': self.pullback_threshold,
        }
    
    @classmethod
    def from_dict(cls, d: Dict) -> 'CompositeEngineConfig':
        return cls(**{k: v for k, v in d.items() if hasattr(cls, k)})


class L10Analyzer:
    """
    L10挂单数据分析器
    
    分析十档挂单数据，计算：
    1. 买卖压力比
    2. 大单挂入检测
    3. 撤单监控
    """
    
    def __init__(self, params: Optional[Dict] = None):
        self.params = params or {}
        self.big_order_threshold = self.params.get('big_order_threshold', 100000)  # 10万
        self.levels = self.params.get('levels', 10)
        
        # 历史挂单缓存（用于撤单检测）
        self.prev_bid_orders: Dict[float, int] = {}
        self.prev_ask_orders: Dict[float, int] = {}
    
    def analyze(self, l10_data: pd.DataFrame) -> Dict[str, float]:
        """
        分析L10数据
        
        Args:
            l10_data: 包含十档挂单数据的DataFrame
            
        Returns:
            分析结果字典
        """
        if len(l10_data) == 0:
            return self._empty_result()
        
        latest = l10_data.iloc[-1] if len(l10_data) > 0 else None
        
        # 计算买卖盘总量
        bid_total = 0
        ask_total = 0
        bid_orders = {}
        ask_orders = {}
        big_bid_count = 0
        big_ask_count = 0
        
        for i in range(1, self.levels + 1):
            bid_price_col = f'bid{i}_price'
            bid_qty_col = f'bid{i}_quantity'
            ask_price_col = f'ask{i}_price'
            ask_qty_col = f'ask{i}_quantity'
            
            if bid_qty_col in l10_data.columns and latest is not None:
                qty = latest.get(bid_qty_col, 0) or 0
                price = latest.get(bid_price_col, 0) or 0
                bid_total += qty
                if price > 0:
                    bid_orders[price] = qty
                    # 大单检测
                    if qty * price > self.big_order_threshold:
                        big_bid_count += 1
            
            if ask_qty_col in l10_data.columns and latest is not None:
                qty = latest.get(ask_qty_col, 0) or 0
                price = latest.get(ask_price_col, 0) or 0
                ask_total += qty
                if price > 0:
                    ask_orders[price] = qty
                    if qty * price > self.big_order_threshold:
                        big_ask_count += 1
        
        # 买卖压力比
        pressure_ratio = bid_total / max(ask_total, 1)
        
        # 撤单检测
        bid_withdraw = self._detect_withdrawals(self.prev_bid_orders, bid_orders)
        ask_withdraw = self._detect_withdrawals(self.prev_ask_orders, ask_orders)
        
        # 更新缓存
        self.prev_bid_orders = bid_orders.copy()
        self.prev_ask_orders = ask_orders.copy()
        
        # 深度不平衡
        total_depth = bid_total + ask_total
        depth_imbalance = (bid_total - ask_total) / max(total_depth, 1)
        
        return {
            'pressure_ratio': pressure_ratio,
            'bid_total': bid_total,
            'ask_total': ask_total,
            'big_bid_count': big_bid_count,
            'big_ask_count': big_ask_count,
            'big_order_net': big_bid_count - big_ask_count,
            'bid_withdraw': bid_withdraw,
            'ask_withdraw': ask_withdraw,
            'withdraw_net': ask_withdraw - bid_withdraw,  # 正值表示卖盘撤单多
            'depth_imbalance': depth_imbalance,
        }
    
    def _detect_withdrawals(self, prev_orders: Dict[float, int],
                           curr_orders: Dict[float, int]) -> float:
        """检测撤单量"""
        withdrawn = 0
        for price, qty in prev_orders.items():
            if price in curr_orders:
                diff = qty - curr_orders[price]
                if diff > 0:
                    withdrawn += diff
            else:
                withdrawn += qty
        return withdrawn
    
    def _empty_result(self) -> Dict[str, float]:
        return {
            'pressure_ratio': 1.0,
            'bid_total': 0,
            'ask_total': 0,
            'big_bid_count': 0,
            'big_ask_count': 0,
            'big_order_net': 0,
            'bid_withdraw': 0,
            'ask_withdraw': 0,
            'withdraw_net': 0,
            'depth_imbalance': 0,
        }


class CompositeIntervalEngine:
    """
    多区间组合交易引擎
    
    整合所有区间信号，生成最终交易决策
    """
    
    def __init__(self, config: Optional[CompositeEngineConfig] = None,
                 interval_configs: Optional[List[IntervalConfig]] = None,
                 db_config: Optional[Dict] = None):
        self.config = config or CompositeEngineConfig()
        self.db_config = db_config or {
            'host': 'localhost',
            'port': 5432,
            'database': 'cbquant',
            'user': 'postgres',
            'password': 'Cz@123456'
        }
        
        # 初始化组件
        self.interval_manager = MultiIntervalSignalManager(
            configs=interval_configs or DEFAULT_INTERVAL_CONFIGS
        )
        self.new_factor_calculator = NewFactorCalculator()
        self.l10_analyzer = L10Analyzer()
        
        # 状态
        self.position: Optional[Position] = None
        self.session_start: Optional[pd.Timestamp] = None
        self.trade_history: List[Dict] = []
        
        # 缓存
        self.factor_cache: Dict[str, float] = {}
        self.l10_cache: Dict[str, float] = {}
    
    def reset(self):
        """重置引擎状态"""
        self.position = None
        self.session_start = None
        self.interval_manager.reset_all()
        self.factor_cache = {}
        self.l10_cache = {}
    
    def process_tick(self, symbol: str, timestamp: pd.Timestamp,
                     l1_data: Optional[pd.DataFrame] = None,
                     l2_data: Optional[pd.DataFrame] = None,
                     l10_data: Optional[pd.DataFrame] = None,
                     factor_values: Optional[Dict[str, float]] = None) -> TradeDecision:
        """
        处理一个tick数据
        
        Args:
            symbol: 标的代码
            timestamp: 当前时间戳
            l1_data: L1快照数据
            l2_data: L2逐笔数据
            l10_data: L10十档数据
            factor_values: 已计算的因子值（可选）
            
        Returns:
            TradeDecision: 交易决策
        """
        # 初始化session
        if self.session_start is None:
            self.session_start = timestamp
        
        # 合并数据
        merged_data = self._merge_data(l1_data, l2_data, l10_data)
        
        if len(merged_data) == 0:
            return self._hold_decision(symbol, timestamp, 0.0, "无数据")
        
        # 获取当前价格
        current_price = self._get_current_price(merged_data)
        if current_price is None:
            return self._hold_decision(symbol, timestamp, 0.0, "无价格数据")
        
        # 更新持仓价格
        if self.position is not None:
            self.position.update_price(current_price)
        
        # 计算因子值
        if factor_values is None:
            factor_values = self._calculate_factors(merged_data, l10_data)
        self.factor_cache = factor_values.copy()
        
        # 分析L10数据
        if l10_data is not None and len(l10_data) > 0:
            self.l10_cache = self.l10_analyzer.analyze(l10_data)
        
        # 计算可用时间（用于动态权重）
        elapsed_seconds = (timestamp - self.session_start).total_seconds()
        
        # 获取所有区间信号
        interval_signals = self.interval_manager.update_all(
            merged_data, timestamp, factor_values
        )
        
        # 获取动态权重
        weights = self.interval_manager.get_interval_weights(int(elapsed_seconds))
        
        # 检查止损止盈
        if self.position is not None:
            stop_decision = self._check_stop_conditions(
                symbol, timestamp, current_price, interval_signals
            )
            if stop_decision.action == TradeAction.SELL:
                return stop_decision
        
        # 综合评估买卖信号
        decision = self._evaluate_signals(
            symbol, timestamp, current_price,
            interval_signals, weights, factor_values
        )
        
        return decision
    
    def _merge_data(self, l1_data: Optional[pd.DataFrame],
                    l2_data: Optional[pd.DataFrame],
                    l10_data: Optional[pd.DataFrame]) -> pd.DataFrame:
        """合并不同来源的数据"""
        dfs = []
        
        if l2_data is not None and len(l2_data) > 0:
            df = l2_data.copy()
            if 'trade_price' in df.columns:
                df['price'] = df['trade_price']
            if 'trade_quantity' in df.columns:
                df['volume'] = df['trade_quantity']
            if 'trade_time' in df.columns and 'timestamp' not in df.columns:
                df['timestamp'] = df['trade_time']
            dfs.append(df)
        
        if l1_data is not None and len(l1_data) > 0:
            df = l1_data.copy()
            if 'latest_price' in df.columns:
                df['price'] = df['latest_price']
            if 'push_time' in df.columns and 'timestamp' not in df.columns:
                df['timestamp'] = df['push_time']
            dfs.append(df)
        
        if l10_data is not None and len(l10_data) > 0:
            df = l10_data.copy()
            if 'push_time' in df.columns and 'timestamp' not in df.columns:
                df['timestamp'] = df['push_time']
            dfs.append(df)
        
        if not dfs:
            return pd.DataFrame()
        
        # 简单合并（取最新的）
        if len(dfs) == 1:
            return dfs[0]
        
        # 多个数据源，选择数据最多的
        return max(dfs, key=len)
    
    def _get_current_price(self, data: pd.DataFrame) -> Optional[float]:
        """获取当前价格"""
        for col in ['trade_price', 'latest_price', 'price', 'close']:
            if col in data.columns:
                price = data[col].iloc[-1]
                if pd.notna(price) and price > 0:
                    return float(price)
        return None
    
    def _calculate_factors(self, merged_data: pd.DataFrame,
                          l10_data: Optional[pd.DataFrame]) -> Dict[str, float]:
        """计算因子值"""
        factors = {}
        
        # 计算新增因子
        new_factors = self.new_factor_calculator.calculate_all(merged_data)
        for name, series in new_factors.items():
            if len(series) > 0:
                factors[name] = float(series.iloc[-1])
        
        # 如果有L10数据，添加L10相关因子
        if l10_data is not None and len(l10_data) > 0:
            l10_metrics = self.l10_analyzer.analyze(l10_data)
            factors['L10_PressureRatio'] = l10_metrics['pressure_ratio']
            factors['L10_DepthImbalance'] = l10_metrics['depth_imbalance']
            factors['L10_BigOrderNet'] = l10_metrics['big_order_net']
        
        return factors
    
    def _check_stop_conditions(self, symbol: str, timestamp: pd.Timestamp,
                               current_price: float,
                               interval_signals: Dict[str, IntervalSignal]) -> TradeDecision:
        """检查止损止盈条件"""
        if self.position is None:
            return self._hold_decision(symbol, timestamp, current_price, "无持仓")
        
        entry_price = self.position.entry_price
        peak_price = self.position.peak_price
        
        # 1. 固定止损
        loss_pct = (current_price - entry_price) / entry_price
        if loss_pct <= -self.config.stop_loss_pct:
            return TradeDecision(
                action=TradeAction.SELL,
                timestamp=timestamp,
                symbol=symbol,
                price=current_price,
                score=100.0,
                confidence=1.0,
                reason=f"固定止损触发: {loss_pct:.2%}",
                interval_signals=interval_signals
            )
        
        # 2. 追踪止损
        if peak_price > entry_price:
            pullback_from_peak = (peak_price - current_price) / peak_price
            if pullback_from_peak >= self.config.trailing_stop_pct:
                return TradeDecision(
                    action=TradeAction.SELL,
                    timestamp=timestamp,
                    symbol=symbol,
                    price=current_price,
                    score=100.0,
                    confidence=1.0,
                    reason=f"追踪止损触发: 从高点回撤{pullback_from_peak:.2%}",
                    interval_signals=interval_signals
                )
        
        # 3. 目标止盈
        gain_pct = (current_price - entry_price) / entry_price
        if gain_pct >= self.config.take_profit_pct:
            return TradeDecision(
                action=TradeAction.SELL,
                timestamp=timestamp,
                symbol=symbol,
                price=current_price,
                score=100.0,
                confidence=1.0,
                reason=f"目标止盈触发: {gain_pct:.2%}",
                interval_signals=interval_signals
            )
        
        # 4. 持仓超时
        hold_seconds = (timestamp - self.position.entry_time).total_seconds()
        if hold_seconds >= self.config.max_hold_seconds:
            return TradeDecision(
                action=TradeAction.SELL,
                timestamp=timestamp,
                symbol=symbol,
                price=current_price,
                score=80.0,
                confidence=0.8,
                reason=f"持仓超时: {hold_seconds:.0f}秒",
                interval_signals=interval_signals
            )
        
        return self._hold_decision(symbol, timestamp, current_price, "持仓中")
    
    def _evaluate_signals(self, symbol: str, timestamp: pd.Timestamp,
                         current_price: float,
                         interval_signals: Dict[str, IntervalSignal],
                         weights: Dict[str, float],
                         factor_values: Dict[str, float]) -> TradeDecision:
        """
        综合评估买卖信号
        
        Args:
            symbol: 标的代码
            timestamp: 时间戳
            current_price: 当前价格
            interval_signals: 各区间信号
            weights: 区间权重
            factor_values: 因子值
            
        Returns:
            TradeDecision
        """
        # 计算买入评分
        buy_score = 0.0
        buy_confirms = 0
        
        for name, signal in interval_signals.items():
            weight = weights.get(name, 0.0)
            if weight > 0:
                buy_score += signal.buy_score * weight * 100
                if signal.signal_type == SignalType.BUY:
                    buy_confirms += 1
        
        # 计算卖出评分
        sell_score = 0.0
        sell_confirms = 0
        
        for name, signal in interval_signals.items():
            weight = weights.get(name, 0.0)
            if weight > 0:
                sell_score += signal.sell_score * weight * 100
                if signal.signal_type == SignalType.SELL:
                    sell_confirms += 1
        
        # L10信号加成
        if self.l10_cache:
            pressure_ratio = self.l10_cache.get('pressure_ratio', 1.0)
            big_order_net = self.l10_cache.get('big_order_net', 0)
            
            # 买入加成
            if pressure_ratio > 1.3:
                buy_score += 5
            if big_order_net > 0:
                buy_score += 3 * min(big_order_net, 3)
            
            # 卖出加成
            if pressure_ratio < 0.7:
                sell_score += 5
            if big_order_net < 0:
                sell_score += 3 * min(-big_order_net, 3)
        
        # 判断交易动作
        if self.position is None:
            # 无持仓，判断是否买入
            if (buy_score >= self.config.min_buy_score and 
                buy_confirms >= self.config.min_buy_intervals):
                confidence = min(1.0, buy_score / 100 * 0.6 + buy_confirms / 5 * 0.4)
                return TradeDecision(
                    action=TradeAction.BUY,
                    timestamp=timestamp,
                    symbol=symbol,
                    price=current_price,
                    score=buy_score,
                    confidence=confidence,
                    confirmed_intervals=buy_confirms,
                    reason=f"买入信号: 评分{buy_score:.1f}, {buy_confirms}区间确认",
                    interval_signals=interval_signals
                )
        else:
            # 有持仓，判断是否卖出
            if (sell_score >= self.config.min_sell_score and 
                sell_confirms >= self.config.min_sell_intervals):
                confidence = min(1.0, sell_score / 100 * 0.6 + sell_confirms / 5 * 0.4)
                return TradeDecision(
                    action=TradeAction.SELL,
                    timestamp=timestamp,
                    symbol=symbol,
                    price=current_price,
                    score=sell_score,
                    confidence=confidence,
                    confirmed_intervals=sell_confirms,
                    reason=f"卖出信号: 评分{sell_score:.1f}, {sell_confirms}区间确认",
                    interval_signals=interval_signals
                )
        
        return self._hold_decision(symbol, timestamp, current_price, "观望")
    
    def _hold_decision(self, symbol: str, timestamp: pd.Timestamp,
                       price: float, reason: str) -> TradeDecision:
        """生成持有决策"""
        return TradeDecision(
            action=TradeAction.HOLD,
            timestamp=timestamp,
            symbol=symbol,
            price=price,
            reason=reason
        )
    
    def execute_decision(self, decision: TradeDecision, capital: float) -> Dict:
        """
        执行交易决策
        
        Args:
            decision: 交易决策
            capital: 可用资金
            
        Returns:
            执行结果
        """
        result = {
            'action': decision.action.name,
            'timestamp': str(decision.timestamp),
            'symbol': decision.symbol,
            'price': decision.price,
            'success': False,
            'message': ''
        }
        
        if decision.action == TradeAction.BUY:
            if self.position is not None:
                result['message'] = "已有持仓，无法买入"
                return result
            
            # 全仓买入
            quantity = capital / decision.price
            self.position = Position(
                symbol=decision.symbol,
                entry_price=decision.price,
                entry_time=decision.timestamp,
                quantity=quantity,
                peak_price=decision.price,
                current_price=decision.price
            )
            
            result['success'] = True
            result['quantity'] = quantity
            result['message'] = f"买入成功: {quantity:.2f}股 @ {decision.price:.3f}"
            
            self.trade_history.append({
                'action': 'BUY',
                'timestamp': str(decision.timestamp),
                'symbol': decision.symbol,
                'price': decision.price,
                'quantity': quantity,
                'reason': decision.reason
            })
            
        elif decision.action == TradeAction.SELL:
            if self.position is None:
                result['message'] = "无持仓，无法卖出"
                return result
            
            # 全仓卖出
            quantity = self.position.quantity
            pnl = (decision.price - self.position.entry_price) / self.position.entry_price
            
            result['success'] = True
            result['quantity'] = quantity
            result['pnl'] = pnl
            result['message'] = f"卖出成功: {quantity:.2f}股 @ {decision.price:.3f}, 收益{pnl:.2%}"
            
            self.trade_history.append({
                'action': 'SELL',
                'timestamp': str(decision.timestamp),
                'symbol': decision.symbol,
                'price': decision.price,
                'quantity': quantity,
                'pnl': pnl,
                'reason': decision.reason
            })
            
            self.position = None
        
        return result
    
    def get_status(self) -> Dict:
        """获取引擎状态"""
        return {
            'has_position': self.position is not None,
            'position': {
                'symbol': self.position.symbol,
                'entry_price': self.position.entry_price,
                'current_price': self.position.current_price,
                'unrealized_pnl': self.position.unrealized_pnl
            } if self.position else None,
            'trade_count': len(self.trade_history),
            'config': self.config.to_dict(),
            'factor_cache': self.factor_cache,
            'l10_cache': self.l10_cache
        }


def create_default_engine(db_config: Optional[Dict] = None) -> CompositeIntervalEngine:
    """创建默认配置的引擎"""
    config = CompositeEngineConfig()
    return CompositeIntervalEngine(config=config, db_config=db_config)


if __name__ == '__main__':
    print("多区间组合引擎测试")
    
    # 创建引擎
    engine = create_default_engine()
    
    # 创建模拟数据
    n = 100
    np.random.seed(42)
    
    timestamps = pd.date_range('2025-01-01 09:30:00', periods=n, freq='3s')
    prices = 100 + np.cumsum(np.random.randn(n) * 0.05)
    
    l2_data = pd.DataFrame({
        'timestamp': timestamps,
        'trade_price': prices,
        'trade_quantity': np.random.randint(100, 5000, n),
    })
    
    l10_data = pd.DataFrame({
        'timestamp': timestamps,
        'bid1_price': prices - 0.01,
        'ask1_price': prices + 0.01,
        'bid1_quantity': np.random.randint(1000, 50000, n),
        'ask1_quantity': np.random.randint(1000, 50000, n),
        'bid2_quantity': np.random.randint(500, 30000, n),
        'ask2_quantity': np.random.randint(500, 30000, n),
    })
    
    # 模拟处理
    capital = 100000.0
    
    for i in range(10, len(timestamps)):
        decision = engine.process_tick(
            symbol='TEST001',
            timestamp=timestamps[i],
            l2_data=l2_data.iloc[:i+1],
            l10_data=l10_data.iloc[:i+1]
        )
        
        if decision.action != TradeAction.HOLD:
            print(f"\n{decision.timestamp}: {decision.action.name}")
            print(f"  评分: {decision.score:.1f}, 确认区间: {decision.confirmed_intervals}")
            print(f"  原因: {decision.reason}")
            
            result = engine.execute_decision(decision, capital)
            print(f"  结果: {result['message']}")
            
            if result.get('pnl'):
                capital *= (1 + result['pnl'])
    
    print(f"\n最终资金: {capital:.2f}")
    print(f"交易次数: {len(engine.trade_history)}")
    print("\n测试完成！")

