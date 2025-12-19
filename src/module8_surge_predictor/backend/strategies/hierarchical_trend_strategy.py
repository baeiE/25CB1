#!/usr/bin/env python
# coding: utf-8
"""
层级联动趋势策略

三层金字塔架构：
[微观层] 40s, 90s    → 快速响应，捕捉瞬时冲击
[中观层] 1m, 5m, 15m → 趋势确认，过滤噪音
[宏观层] 30m, 1h     → 方向验证，控制回撤

作者: AI助手
日期: 2025-11-29
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field
from enum import Enum
import logging
import yaml
import os

# 导入趋势因子
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))))
from src.module3_factor.backend.factors.trend_factors import (
    HierarchicalTrendFactor,
    TrendFactor_40s, TrendFactor_90s,
    TrendFactor_1m, TrendFactor_5m, TrendFactor_15m,
    TrendFactor_30m, TrendFactor_1h,
    PullbackFactor_40s, PullbackFactor_90s,
    PullbackFactor_1m, PullbackFactor_5m, PullbackFactor_15m,
    PullbackFactor_30m, PullbackFactor_1h,
    TrendState, LayerState
)

logger = logging.getLogger(__name__)


class SignalType(Enum):
    """信号类型枚举"""
    STRONG_BUY = "STRONG_BUY"   # 强买入 - 三层共振
    BUY = "BUY"                  # 买入 - 中观确认
    HOLD = "HOLD"               # 持有
    SELL = "SELL"               # 卖出
    STOP_LOSS = "STOP_LOSS"     # 止损


@dataclass
class StrategySignal:
    """策略信号"""
    signal_type: SignalType
    score: float                # 层级得分
    confidence: float           # 置信度
    timestamp: datetime
    symbol: str
    price: float
    reason: str
    layer_states: Dict          # 各层状态
    
    def to_dict(self) -> dict:
        return {
            'signal_type': self.signal_type.value,
            'score': self.score,
            'confidence': self.confidence,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
            'symbol': self.symbol,
            'price': self.price,
            'reason': self.reason,
            'layer_states': self.layer_states
        }


@dataclass
class Position:
    """持仓信息"""
    symbol: str
    quantity: int
    entry_price: float
    entry_time: datetime
    entry_signal: StrategySignal
    highest_price: float = 0.0      # 持仓期间最高价
    unrealized_pnl: float = 0.0     # 未实现盈亏
    hold_duration: float = 0.0      # 持仓时长(秒)
    
    def update(self, current_price: float, current_time: datetime):
        """更新持仓状态"""
        self.highest_price = max(self.highest_price, current_price)
        self.unrealized_pnl = (current_price - self.entry_price) / self.entry_price
        self.hold_duration = (current_time - self.entry_time).total_seconds()


@dataclass
class Trade:
    """交易记录"""
    symbol: str
    side: str                   # 'BUY' or 'SELL'
    quantity: int
    price: float
    timestamp: datetime
    signal: StrategySignal
    pnl: float = 0.0           # 平仓盈亏
    pnl_pct: float = 0.0       # 盈亏百分比
    hold_duration: float = 0.0  # 持仓时长
    
    def to_dict(self) -> dict:
        return {
            'symbol': self.symbol,
            'side': self.side,
            'quantity': self.quantity,
            'price': self.price,
            'timestamp': self.timestamp.isoformat() if self.timestamp else None,
            'signal_type': self.signal.signal_type.value,
            'pnl': self.pnl,
            'pnl_pct': self.pnl_pct,
            'hold_duration': self.hold_duration,
            'reason': self.signal.reason
        }


class HierarchicalTrendStrategy:
    """
    层级联动趋势策略
    
    核心逻辑:
    1. 买入条件 (优先级从高到低):
       - STRONG_BUY: 微观>=2活跃 AND 中观>=2活跃 AND 宏观向上
       - BUY: 中观>=2活跃 AND 宏观不反向
       
    2. 持有条件:
       - 中观层回落 < 容忍阈值
       - 宏观层趋势向上
       
    3. 卖出条件:
       - 止损: 任一层回落超限
       - 趋势衰弱: 得分 < 阈值
       - 方向反转: 宏观层转向下
    """
    
    def __init__(self, config: Optional[Dict] = None):
        """
        初始化策略
        
        Args:
            config: 策略配置，如果不提供则使用默认配置
        """
        self.config = config or self._load_default_config()
        
        # 初始化层级因子
        self.hierarchical_factor = HierarchicalTrendFactor(
            self.config.get('hierarchical_factor', {})
        )
        
        # 策略参数
        strategy_config = self.config.get('hierarchical_strategy', {})
        
        # 层级权重
        self.layer_weights = strategy_config.get('layer_weights', {
            'micro': 0.20,
            'meso': 0.50,
            'macro': 0.30
        })
        
        # 买入条件
        buy_config = strategy_config.get('buy_signal', {})
        self.strong_buy_config = buy_config.get('strong_buy', {
            'micro_min_active': 2,
            'meso_min_active': 2,
            'macro_direction': 'UP',
            'min_score': 0.8
        })
        self.normal_buy_config = buy_config.get('normal_buy', {
            'meso_min_active': 2,
            'macro_not_down': True,
            'min_score': 0.6
        })
        
        # 持有条件
        hold_config = strategy_config.get('hold_signal', {})
        self.hold_config = {
            'meso_max_pullback': hold_config.get('meso_max_pullback', 0.005),
            'macro_direction_up': hold_config.get('macro_direction_up', True),
            'min_score': hold_config.get('min_score', 0.3)
        }
        
        # 卖出条件
        sell_config = strategy_config.get('sell_signal', {})
        self.stop_loss_config = sell_config.get('stop_loss', {
            'micro_pullback': 0.003,
            'meso_pullback': 0.010,
            'macro_pullback': 0.020
        })
        
        # 风控参数
        risk_config = strategy_config.get('risk_control', {})
        self.max_daily_trades = risk_config.get('max_daily_trades', 15)
        self.max_position_pct = risk_config.get('max_position_pct', 0.30)
        self.min_hold_seconds = risk_config.get('min_hold_seconds', 30)
        self.max_hold_minutes = risk_config.get('max_hold_minutes', 60)
        self.daily_loss_limit = risk_config.get('daily_loss_limit', 0.03)
        
        # 运行时状态
        self.positions: Dict[str, Position] = {}
        self.trades: List[Trade] = []
        self.daily_trades_count = 0
        self.daily_pnl = 0.0
        self.last_trade_date: Optional[datetime] = None
        
        logger.info("层级联动策略初始化完成")
        logger.info(f"  层级权重: {self.layer_weights}")
        logger.info(f"  强买入条件: {self.strong_buy_config}")
        logger.info(f"  普通买入条件: {self.normal_buy_config}")
    
    def _load_default_config(self) -> Dict:
        """加载默认配置"""
        config_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))),
            'configs', 'trend_strategy_config.yaml'
        )
        
        if os.path.exists(config_path):
            with open(config_path, 'r', encoding='utf-8') as f:
                return yaml.safe_load(f)
        
        # 默认配置
        return {
            'hierarchical_strategy': {
                'layer_weights': {'micro': 0.20, 'meso': 0.50, 'macro': 0.30},
                'buy_signal': {
                    'strong_buy': {'micro_min_active': 2, 'meso_min_active': 2, 'macro_direction': 'UP', 'min_score': 0.8},
                    'normal_buy': {'meso_min_active': 2, 'macro_not_down': True, 'min_score': 0.6}
                },
                'hold_signal': {'meso_max_pullback': 0.005, 'min_score': 0.3},
                'sell_signal': {
                    'stop_loss': {'micro_pullback': 0.003, 'meso_pullback': 0.010, 'macro_pullback': 0.020}
                },
                'risk_control': {
                    'max_daily_trades': 15,
                    'max_position_pct': 0.30,
                    'min_hold_seconds': 30,
                    'max_hold_minutes': 60
                }
            }
        }
    
    def _reset_daily_counters(self, current_date: datetime):
        """重置每日计数器"""
        if self.last_trade_date is None or self.last_trade_date.date() != current_date.date():
            self.daily_trades_count = 0
            self.daily_pnl = 0.0
            self.last_trade_date = current_date
    
    def generate_signal(
        self,
        symbol: str,
        price_data: pd.DataFrame,
        current_idx: int,
        current_price: float,
        current_time: datetime
    ) -> StrategySignal:
        """
        生成交易信号
        
        Args:
            symbol: 标的代码
            price_data: 价格数据，需要包含 'price' 和 'timestamp' 列
            current_idx: 当前数据索引
            current_price: 当前价格
            current_time: 当前时间
            
        Returns:
            StrategySignal: 策略信号
        """
        # 获取层级信号
        signal_info = self.hierarchical_factor.get_signal(price_data, current_idx)
        
        score = signal_info['score']
        micro = signal_info['micro']
        meso = signal_info['meso']
        macro = signal_info['macro']
        
        micro_active = micro.get('active_count', 0)
        meso_active = meso.get('active_count', 0)
        macro_dir = macro.get('direction', 'NEUTRAL')
        micro_pullback = micro.get('avg_pullback', 0)
        meso_pullback = meso.get('avg_pullback', 0)
        macro_pullback = macro.get('avg_pullback', 0)
        
        # 默认信号
        signal_type = SignalType.HOLD
        confidence = 0.5
        reason = '观望'
        
        # 检查是否已有持仓
        has_position = symbol in self.positions
        
        if has_position:
            # 持仓状态下的信号判断
            position = self.positions[symbol]
            position.update(current_price, current_time)
            
            # 止损检测
            if micro_pullback > self.stop_loss_config['micro_pullback']:
                signal_type = SignalType.STOP_LOSS
                confidence = 0.95
                reason = f'微观层止损：回落{micro_pullback*100:.2f}%'
            elif meso_pullback > self.stop_loss_config['meso_pullback']:
                signal_type = SignalType.STOP_LOSS
                confidence = 0.90
                reason = f'中观层止损：回落{meso_pullback*100:.2f}%'
            elif macro_pullback > self.stop_loss_config['macro_pullback']:
                signal_type = SignalType.STOP_LOSS
                confidence = 0.85
                reason = f'宏观层止损：回落{macro_pullback*100:.2f}%'
            # 最大持仓时间检测
            elif position.hold_duration > self.max_hold_minutes * 60:
                signal_type = SignalType.SELL
                confidence = 0.80
                reason = f'超时平仓：持仓{position.hold_duration/60:.1f}分钟'
            # 方向反转检测
            elif macro_dir == 'DOWN':
                signal_type = SignalType.SELL
                confidence = 0.85
                reason = '宏观层方向反转'
            # 趋势衰弱检测
            elif score < self.hold_config['min_score']:
                signal_type = SignalType.SELL
                confidence = 1.0 - score
                reason = f'趋势衰弱：得分{score:.2f}'
            # 持有条件
            elif (meso_pullback <= self.hold_config['meso_max_pullback'] and
                  (macro_dir == 'UP' or not self.hold_config['macro_direction_up'])):
                signal_type = SignalType.HOLD
                confidence = score
                reason = '符合持有条件'
            else:
                signal_type = SignalType.SELL
                confidence = 0.70
                reason = '不满足持有条件'
        else:
            # 无持仓状态下的信号判断
            
            # 风控检查
            self._reset_daily_counters(current_time)
            
            if self.daily_trades_count >= self.max_daily_trades:
                signal_type = SignalType.HOLD
                reason = f'已达每日交易上限({self.max_daily_trades}次)'
            elif self.daily_pnl < -self.daily_loss_limit:
                signal_type = SignalType.HOLD
                reason = f'已达每日亏损限制({self.daily_loss_limit*100}%)'
            # 强买入条件
            elif (micro_active >= self.strong_buy_config['micro_min_active'] and
                  meso_active >= self.strong_buy_config['meso_min_active'] and
                  macro_dir == self.strong_buy_config['macro_direction'] and
                  score >= self.strong_buy_config['min_score']):
                signal_type = SignalType.STRONG_BUY
                confidence = min(1.0, score + 0.1)
                reason = f'三层共振：微观{micro_active}活跃，中观{meso_active}活跃，宏观{macro_dir}'
            # 普通买入条件
            elif (meso_active >= self.normal_buy_config['meso_min_active'] and
                  (macro_dir != 'DOWN' if self.normal_buy_config['macro_not_down'] else True) and
                  score >= self.normal_buy_config['min_score']):
                signal_type = SignalType.BUY
                confidence = score
                reason = f'中观确认：{meso_active}个周期活跃，得分{score:.2f}'
        
        return StrategySignal(
            signal_type=signal_type,
            score=score,
            confidence=confidence,
            timestamp=current_time,
            symbol=symbol,
            price=current_price,
            reason=reason,
            layer_states={'micro': micro, 'meso': meso, 'macro': macro}
        )
    
    def should_buy(self, signal: StrategySignal) -> bool:
        """判断是否应该买入"""
        return signal.signal_type in [SignalType.STRONG_BUY, SignalType.BUY]
    
    def should_sell(self, signal: StrategySignal) -> bool:
        """判断是否应该卖出"""
        return signal.signal_type in [SignalType.SELL, SignalType.STOP_LOSS]
    
    def should_hold(self, signal: StrategySignal) -> bool:
        """判断是否应该持有"""
        return signal.signal_type == SignalType.HOLD
    
    def execute_buy(
        self,
        symbol: str,
        signal: StrategySignal,
        available_capital: float,
        current_price: float,
        current_time: datetime
    ) -> Optional[Trade]:
        """
        执行买入
        
        Args:
            symbol: 标的代码
            signal: 策略信号
            available_capital: 可用资金
            current_price: 当前价格
            current_time: 当前时间
            
        Returns:
            Trade: 交易记录，如果未执行则返回None
        """
        if symbol in self.positions:
            logger.warning(f"{symbol} 已有持仓，跳过买入")
            return None
        
        # 计算买入数量
        max_amount = available_capital * self.max_position_pct
        quantity = int(max_amount / current_price / 100) * 100  # 取整到100股
        
        if quantity <= 0:
            logger.warning(f"资金不足，无法买入 {symbol}")
            return None
        
        # 创建持仓
        position = Position(
            symbol=symbol,
            quantity=quantity,
            entry_price=current_price,
            entry_time=current_time,
            entry_signal=signal,
            highest_price=current_price
        )
        self.positions[symbol] = position
        
        # 创建交易记录
        trade = Trade(
            symbol=symbol,
            side='BUY',
            quantity=quantity,
            price=current_price,
            timestamp=current_time,
            signal=signal
        )
        self.trades.append(trade)
        self.daily_trades_count += 1
        
        logger.info(f"买入 {symbol}: {quantity}股 @ {current_price:.3f}, 原因: {signal.reason}")
        
        return trade
    
    def execute_sell(
        self,
        symbol: str,
        signal: StrategySignal,
        current_price: float,
        current_time: datetime
    ) -> Optional[Trade]:
        """
        执行卖出
        
        Args:
            symbol: 标的代码
            signal: 策略信号
            current_price: 当前价格
            current_time: 当前时间
            
        Returns:
            Trade: 交易记录，如果未执行则返回None
        """
        if symbol not in self.positions:
            logger.warning(f"{symbol} 无持仓，跳过卖出")
            return None
        
        position = self.positions[symbol]
        
        # 检查最小持仓时间
        hold_duration = (current_time - position.entry_time).total_seconds()
        if hold_duration < self.min_hold_seconds and signal.signal_type != SignalType.STOP_LOSS:
            logger.debug(f"{symbol} 持仓时间不足 {self.min_hold_seconds}秒，暂不卖出")
            return None
        
        # 计算盈亏
        pnl = (current_price - position.entry_price) * position.quantity
        pnl_pct = (current_price - position.entry_price) / position.entry_price
        
        # 创建交易记录
        trade = Trade(
            symbol=symbol,
            side='SELL',
            quantity=position.quantity,
            price=current_price,
            timestamp=current_time,
            signal=signal,
            pnl=pnl,
            pnl_pct=pnl_pct,
            hold_duration=hold_duration
        )
        self.trades.append(trade)
        self.daily_trades_count += 1
        self.daily_pnl += pnl_pct
        
        # 清除持仓
        del self.positions[symbol]
        
        logger.info(f"卖出 {symbol}: {position.quantity}股 @ {current_price:.3f}, "
                   f"盈亏: {pnl_pct*100:.2f}%, 原因: {signal.reason}")
        
        return trade
    
    def get_performance_summary(self) -> Dict:
        """
        获取策略性能摘要
        
        Returns:
            Dict: 性能指标
        """
        if not self.trades:
            return {
                'total_trades': 0,
                'win_rate': 0.0,
                'profit_ratio': 0.0,
                'total_pnl': 0.0,
                'avg_hold_duration': 0.0
            }
        
        # 筛选卖出交易
        sell_trades = [t for t in self.trades if t.side == 'SELL']
        
        if not sell_trades:
            return {
                'total_trades': len(self.trades),
                'win_rate': 0.0,
                'profit_ratio': 0.0,
                'total_pnl': 0.0,
                'avg_hold_duration': 0.0
            }
        
        # 计算指标
        wins = [t for t in sell_trades if t.pnl > 0]
        losses = [t for t in sell_trades if t.pnl <= 0]
        
        win_rate = len(wins) / len(sell_trades) if sell_trades else 0
        
        avg_win = np.mean([t.pnl_pct for t in wins]) if wins else 0
        avg_loss = abs(np.mean([t.pnl_pct for t in losses])) if losses else 0.0001
        profit_ratio = avg_win / avg_loss if avg_loss > 0 else 0
        
        total_pnl = sum(t.pnl for t in sell_trades)
        avg_hold_duration = np.mean([t.hold_duration for t in sell_trades])
        
        # 按信号类型统计
        signal_stats = {}
        for t in sell_trades:
            sig_type = t.signal.signal_type.value
            if sig_type not in signal_stats:
                signal_stats[sig_type] = {'count': 0, 'win': 0, 'total_pnl': 0}
            signal_stats[sig_type]['count'] += 1
            if t.pnl > 0:
                signal_stats[sig_type]['win'] += 1
            signal_stats[sig_type]['total_pnl'] += t.pnl_pct
        
        return {
            'total_trades': len(self.trades),
            'completed_trades': len(sell_trades),
            'win_rate': win_rate,
            'profit_ratio': profit_ratio,
            'total_pnl': total_pnl,
            'total_pnl_pct': sum(t.pnl_pct for t in sell_trades),
            'avg_hold_duration': avg_hold_duration,
            'avg_hold_duration_min': avg_hold_duration / 60,
            'signal_stats': signal_stats,
            'open_positions': len(self.positions)
        }
    
    def reset(self):
        """重置策略状态"""
        self.positions.clear()
        self.trades.clear()
        self.daily_trades_count = 0
        self.daily_pnl = 0.0
        self.last_trade_date = None
        logger.info("策略状态已重置")
