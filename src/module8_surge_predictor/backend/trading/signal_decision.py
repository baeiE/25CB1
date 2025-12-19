#!/usr/bin/env python
# coding: utf-8
"""
交易信号决策模块 (Signal Decision Module)

将神经网络的多任务输出转化为具体的交易决策
包含：
1. 信号过滤器
2. 仓位管理
3. 风险控制
4. 信号聚合
"""
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple, NamedTuple
from dataclasses import dataclass, field
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class SignalType(Enum):
    """信号类型"""
    NONE = 0
    BUY = 1
    SELL = 2
    STRONG_BUY = 3
    STRONG_SELL = 4


@dataclass
class TradingSignal:
    """交易信号数据类"""
    timestamp: datetime
    symbol: str
    signal_type: SignalType
    expected_return: float
    volatility: float
    confidence: float
    risk_reward_ratio: float
    position_size: float = 1.0
    stop_loss: float = 0.0
    take_profit: float = 0.0
    metadata: Dict = field(default_factory=dict)
    
    def to_dict(self) -> Dict:
        return {
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
            'symbol': self.symbol,
            'signal_type': self.signal_type.name,
            'expected_return': round(self.expected_return, 6),
            'volatility': round(self.volatility, 6),
            'confidence': round(self.confidence, 4),
            'risk_reward_ratio': round(self.risk_reward_ratio, 4),
            'position_size': round(self.position_size, 4),
            'stop_loss': round(self.stop_loss, 6),
            'take_profit': round(self.take_profit, 6),
            'metadata': self.metadata
        }


@dataclass
class Position:
    """持仓信息"""
    symbol: str
    entry_time: datetime
    entry_price: float
    size: float
    direction: int  # 1=多, -1=空
    stop_loss: float
    take_profit: float
    max_price: float = 0.0
    min_price: float = float('inf')
    unrealized_pnl: float = 0.0


class SignalDecisionEngine:
    """
    交易信号决策引擎
    
    将模型输出转化为可执行的交易信号
    """
    
    def __init__(self, config: Optional[Dict] = None):
        """
        Args:
            config: 决策引擎配置
        """
        if config is None:
            config = {}
        
        # 信号阈值
        self.min_expected_return = config.get('min_expected_return', 0.002)  # 0.2%
        self.max_volatility = config.get('max_volatility', 0.015)  # 1.5%
        self.min_confidence = config.get('min_confidence', 0.6)  # 60%
        self.min_risk_reward = config.get('min_risk_reward', 1.5)
        
        # 强信号阈值
        self.strong_return_threshold = config.get('strong_return_threshold', 0.005)  # 0.5%
        self.strong_confidence_threshold = config.get('strong_confidence_threshold', 0.8)  # 80%
        
        # 仓位管理
        self.max_position_pct = config.get('max_position_pct', 0.3)  # 单标的最大仓位30%
        self.max_total_positions = config.get('max_total_positions', 5)  # 最多持有5个标的
        
        # 止损止盈
        self.default_stop_loss = config.get('default_stop_loss', 0.01)  # 1%止损
        self.default_take_profit = config.get('default_take_profit', 0.03)  # 3%止盈
        self.trailing_stop = config.get('trailing_stop', 0.005)  # 0.5%追踪止损
        
        # 冷却期
        self.cooldown_seconds = config.get('cooldown_seconds', 60)  # 信号冷却60秒
        
        # 状态
        self.positions: Dict[str, Position] = {}
        self.last_signal_time: Dict[str, datetime] = {}
        self.signal_history: List[TradingSignal] = []
        
        logger.info("信号决策引擎初始化完成")
        logger.info(f"  最小预期收益: {self.min_expected_return*100}%")
        logger.info(f"  最小置信度: {self.min_confidence*100}%")
    
    def process_model_output(
        self,
        symbol: str,
        timestamp: datetime,
        model_output: Dict
    ) -> Optional[TradingSignal]:
        """
        处理模型输出，生成交易信号
        
        Args:
            symbol: 标的代码
            timestamp: 时间戳
            model_output: 模型输出字典
        
        Returns:
            TradingSignal or None
        """
        # 提取模型输出
        expected_return = float(model_output.get('expected_return', 0))
        volatility = float(model_output.get('volatility', 0.01))
        confidence = float(model_output.get('confidence', 0))
        action_probs = model_output.get('action_probs', [0.33, 0.33, 0.34])
        
        # 计算风险收益比
        risk_reward = abs(expected_return) / (volatility + 1e-8)
        
        # 检查冷却期
        if not self._check_cooldown(symbol, timestamp):
            return None
        
        # 检查是否已有持仓
        has_position = symbol in self.positions
        
        # 生成信号
        signal_type = self._determine_signal_type(
            expected_return, volatility, confidence, risk_reward,
            action_probs, has_position
        )
        
        if signal_type == SignalType.NONE:
            return None
        
        # 计算仓位大小
        position_size = self._calculate_position_size(
            expected_return, volatility, confidence
        )
        
        # 计算止损止盈
        stop_loss, take_profit = self._calculate_stops(
            expected_return, volatility, signal_type
        )
        
        # 创建信号
        signal = TradingSignal(
            timestamp=timestamp,
            symbol=symbol,
            signal_type=signal_type,
            expected_return=expected_return,
            volatility=volatility,
            confidence=confidence,
            risk_reward_ratio=risk_reward,
            position_size=position_size,
            stop_loss=stop_loss,
            take_profit=take_profit,
            metadata={
                'action_probs': [float(p) for p in action_probs],
                'has_position': has_position
            }
        )
        
        # 记录信号
        self._record_signal(signal)
        
        return signal
    
    def _determine_signal_type(
        self,
        expected_return: float,
        volatility: float,
        confidence: float,
        risk_reward: float,
        action_probs: List[float],
        has_position: bool
    ) -> SignalType:
        """
        确定信号类型
        """
        buy_prob = action_probs[1] if len(action_probs) > 1 else 0
        sell_prob = action_probs[2] if len(action_probs) > 2 else 0
        
        # 强买入条件
        if (expected_return > self.strong_return_threshold and
            confidence > self.strong_confidence_threshold and
            volatility < self.max_volatility and
            risk_reward > self.min_risk_reward * 1.5):
            return SignalType.STRONG_BUY
        
        # 买入条件
        if (expected_return > self.min_expected_return and
            confidence > self.min_confidence and
            volatility < self.max_volatility and
            risk_reward > self.min_risk_reward and
            buy_prob > 0.5):
            return SignalType.BUY
        
        # 卖出条件（针对持仓）
        if has_position:
            if (expected_return < -self.min_expected_return or
                sell_prob > 0.6 or
                confidence > self.min_confidence and expected_return < 0):
                return SignalType.SELL
        
        # 强卖出条件
        if (expected_return < -self.strong_return_threshold and
            confidence > self.strong_confidence_threshold):
            return SignalType.STRONG_SELL
        
        return SignalType.NONE
    
    def _calculate_position_size(
        self,
        expected_return: float,
        volatility: float,
        confidence: float
    ) -> float:
        """
        计算仓位大小（Kelly公式变体）
        """
        # 简化Kelly公式
        # f* = (bp - q) / b
        # 其中 b = 赔率, p = 胜率, q = 1-p
        
        # 用预期收益作为赔率估计
        odds = abs(expected_return) / (volatility + 1e-8)
        
        # 用置信度作为胜率估计
        win_prob = confidence
        lose_prob = 1 - win_prob
        
        # Kelly比例
        kelly = (odds * win_prob - lose_prob) / odds if odds > 0 else 0
        
        # 限制仓位
        kelly = max(0, min(kelly, 1.0))
        
        # 使用一半Kelly（更保守）
        position_size = kelly * 0.5 * self.max_position_pct
        
        # 最小仓位限制
        if position_size < 0.05:
            return 0
        
        return min(position_size, self.max_position_pct)
    
    def _calculate_stops(
        self,
        expected_return: float,
        volatility: float,
        signal_type: SignalType
    ) -> Tuple[float, float]:
        """
        计算止损止盈价位
        
        Returns:
            (stop_loss, take_profit) 比例
        """
        # 基于波动率的动态止损
        atr_multiplier = 2.0  # ATR倍数
        stop_loss = max(volatility * atr_multiplier, self.default_stop_loss)
        
        # 基于预期收益的止盈
        take_profit = max(abs(expected_return) * 1.5, self.default_take_profit)
        
        # 强信号使用更激进的止盈
        if signal_type in [SignalType.STRONG_BUY, SignalType.STRONG_SELL]:
            take_profit *= 1.5
        
        return stop_loss, take_profit
    
    def _check_cooldown(self, symbol: str, timestamp: datetime) -> bool:
        """检查是否在冷却期内"""
        if symbol not in self.last_signal_time:
            return True
        
        elapsed = (timestamp - self.last_signal_time[symbol]).total_seconds()
        return elapsed >= self.cooldown_seconds
    
    def _record_signal(self, signal: TradingSignal):
        """记录信号"""
        self.signal_history.append(signal)
        self.last_signal_time[signal.symbol] = signal.timestamp
        
        # 限制历史长度
        if len(self.signal_history) > 10000:
            self.signal_history = self.signal_history[-5000:]
    
    def update_position(
        self,
        symbol: str,
        current_price: float,
        timestamp: datetime
    ) -> Optional[TradingSignal]:
        """
        更新持仓并检查止损止盈
        
        Returns:
            卖出信号（如果触发止损止盈）
        """
        if symbol not in self.positions:
            return None
        
        position = self.positions[symbol]
        
        # 更新最高最低价
        position.max_price = max(position.max_price, current_price)
        position.min_price = min(position.min_price, current_price)
        
        # 计算未实现盈亏
        price_change = (current_price - position.entry_price) / position.entry_price
        position.unrealized_pnl = price_change * position.direction
        
        # 检查止损
        if position.unrealized_pnl < -position.stop_loss:
            logger.info(f"触发止损: {symbol}, 亏损 {position.unrealized_pnl*100:.2f}%")
            return TradingSignal(
                timestamp=timestamp,
                symbol=symbol,
                signal_type=SignalType.SELL,
                expected_return=position.unrealized_pnl,
                volatility=0,
                confidence=1.0,
                risk_reward_ratio=0,
                metadata={'reason': 'stop_loss'}
            )
        
        # 检查止盈
        if position.unrealized_pnl > position.take_profit:
            logger.info(f"触发止盈: {symbol}, 盈利 {position.unrealized_pnl*100:.2f}%")
            return TradingSignal(
                timestamp=timestamp,
                symbol=symbol,
                signal_type=SignalType.SELL,
                expected_return=position.unrealized_pnl,
                volatility=0,
                confidence=1.0,
                risk_reward_ratio=0,
                metadata={'reason': 'take_profit'}
            )
        
        # 检查追踪止损
        if position.unrealized_pnl > 0:
            max_profit = (position.max_price - position.entry_price) / position.entry_price
            drawdown = max_profit - position.unrealized_pnl
            
            if drawdown > self.trailing_stop and max_profit > self.trailing_stop:
                logger.info(f"触发追踪止损: {symbol}, 回撤 {drawdown*100:.2f}%")
                return TradingSignal(
                    timestamp=timestamp,
                    symbol=symbol,
                    signal_type=SignalType.SELL,
                    expected_return=position.unrealized_pnl,
                    volatility=0,
                    confidence=1.0,
                    risk_reward_ratio=0,
                    metadata={'reason': 'trailing_stop'}
                )
        
        return None
    
    def open_position(
        self,
        symbol: str,
        entry_price: float,
        entry_time: datetime,
        size: float,
        stop_loss: float,
        take_profit: float
    ):
        """开仓"""
        self.positions[symbol] = Position(
            symbol=symbol,
            entry_time=entry_time,
            entry_price=entry_price,
            size=size,
            direction=1,
            stop_loss=stop_loss,
            take_profit=take_profit,
            max_price=entry_price,
            min_price=entry_price
        )
        logger.info(f"开仓: {symbol} @ {entry_price}, 仓位 {size*100:.1f}%")
    
    def close_position(self, symbol: str, exit_price: float) -> Optional[float]:
        """平仓，返回盈亏比例"""
        if symbol not in self.positions:
            return None
        
        position = self.positions[symbol]
        pnl = (exit_price - position.entry_price) / position.entry_price * position.direction
        
        del self.positions[symbol]
        
        logger.info(f"平仓: {symbol} @ {exit_price}, 盈亏 {pnl*100:.2f}%")
        
        return pnl
    
    def get_active_positions(self) -> Dict[str, Position]:
        """获取当前持仓"""
        return self.positions.copy()
    
    def get_signal_statistics(self) -> Dict:
        """获取信号统计"""
        if not self.signal_history:
            return {}
        
        signals = self.signal_history
        
        buy_signals = [s for s in signals if s.signal_type in [SignalType.BUY, SignalType.STRONG_BUY]]
        sell_signals = [s for s in signals if s.signal_type in [SignalType.SELL, SignalType.STRONG_SELL]]
        
        return {
            'total_signals': len(signals),
            'buy_signals': len(buy_signals),
            'sell_signals': len(sell_signals),
            'avg_expected_return': np.mean([s.expected_return for s in buy_signals]) if buy_signals else 0,
            'avg_confidence': np.mean([s.confidence for s in signals]),
            'avg_risk_reward': np.mean([s.risk_reward_ratio for s in buy_signals]) if buy_signals else 0
        }


class SignalAggregator:
    """
    多标的信号聚合器
    用于管理多个标的的信号并进行优先级排序
    """
    
    def __init__(self, config: Optional[Dict] = None):
        if config is None:
            config = {}
        
        self.max_concurrent_signals = config.get('max_concurrent_signals', 5)
        self.min_diversification = config.get('min_diversification', 0.7)
        
        self.pending_signals: List[TradingSignal] = []
    
    def add_signal(self, signal: TradingSignal):
        """添加待处理信号"""
        self.pending_signals.append(signal)
    
    def get_prioritized_signals(self, current_time: datetime) -> List[TradingSignal]:
        """
        获取优先级排序后的信号
        
        Returns:
            排序后的信号列表（按优先级降序）
        """
        # 过滤过期信号
        valid_signals = [
            s for s in self.pending_signals
            if (current_time - s.timestamp).total_seconds() < 30
        ]
        
        if not valid_signals:
            return []
        
        # 计算综合得分
        for signal in valid_signals:
            signal.metadata['priority_score'] = self._calculate_priority(signal)
        
        # 按优先级排序
        sorted_signals = sorted(
            valid_signals,
            key=lambda x: x.metadata.get('priority_score', 0),
            reverse=True
        )
        
        # 限制数量
        return sorted_signals[:self.max_concurrent_signals]
    
    def _calculate_priority(self, signal: TradingSignal) -> float:
        """计算信号优先级得分"""
        score = 0
        
        # 预期收益权重
        score += signal.expected_return * 100  # 0.5% -> 50分
        
        # 置信度权重
        score += signal.confidence * 20  # 0.8 -> 16分
        
        # 风险收益比权重
        score += min(signal.risk_reward_ratio, 5) * 5  # 最高25分
        
        # 强信号加分
        if signal.signal_type == SignalType.STRONG_BUY:
            score += 20
        
        # 低波动率加分
        if signal.volatility < 0.01:
            score += 10
        
        return score
    
    def clear_processed_signals(self):
        """清除已处理信号"""
        self.pending_signals = []


class RiskManager:
    """
    风险管理器
    负责整体风险控制
    """
    
    def __init__(self, config: Optional[Dict] = None):
        if config is None:
            config = {}
        
        self.max_daily_loss = config.get('max_daily_loss', 0.03)  # 日最大亏损3%
        self.max_position_loss = config.get('max_position_loss', 0.01)  # 单笔最大亏损1%
        self.max_drawdown = config.get('max_drawdown', 0.05)  # 最大回撤5%
        
        self.daily_pnl = 0
        self.peak_equity = 1.0
        self.current_equity = 1.0
        self.trading_enabled = True
    
    def check_can_trade(self) -> bool:
        """检查是否可以交易"""
        if not self.trading_enabled:
            return False
        
        # 检查日亏损
        if self.daily_pnl < -self.max_daily_loss:
            logger.warning(f"触发日亏损限制: {self.daily_pnl*100:.2f}%")
            return False
        
        # 检查回撤
        drawdown = (self.peak_equity - self.current_equity) / self.peak_equity
        if drawdown > self.max_drawdown:
            logger.warning(f"触发回撤限制: {drawdown*100:.2f}%")
            return False
        
        return True
    
    def update_equity(self, pnl: float):
        """更新权益"""
        self.daily_pnl += pnl
        self.current_equity *= (1 + pnl)
        self.peak_equity = max(self.peak_equity, self.current_equity)
    
    def reset_daily(self):
        """每日重置"""
        self.daily_pnl = 0
    
    def check_position_risk(self, signal: TradingSignal) -> bool:
        """检查单笔交易风险"""
        max_loss = signal.position_size * signal.stop_loss
        
        if max_loss > self.max_position_loss:
            logger.warning(f"单笔风险过高: {max_loss*100:.2f}% > {self.max_position_loss*100:.2f}%")
            return False
        
        return True
