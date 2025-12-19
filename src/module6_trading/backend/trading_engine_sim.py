#!/usr/bin/env python
# coding: utf-8
"""
模拟交易引擎 - 不对接实盘券商
支持信号记录、持久化和风控
"""
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional
import psycopg2
from psycopg2.extras import RealDictCursor
import uuid

logger = logging.getLogger(__name__)


class SimulationTradingEngine:
    """模拟交易引擎（增强版）"""
    
    def __init__(self, config, db_config=None, db_manager=None):
        """
        初始化
        
        Args:
            config: 交易配置
            db_config: 数据库配置（可选，用于持久化）
            db_manager: 数据库管理器（可选）
        """
        self.initial_capital = config['initial_capital']
        self.cash = self.initial_capital
        self.commission_rate = config['commission_rate']
        self.slippage = config['slippage']
        
        self.positions: Dict[str, dict] = {}  # 持仓
        self.trades: List[dict] = []  # 交易记录
        
        # 数据库配置（用于持久化）
        self.db_config = db_config
        self.db_conn = None
        self.db_manager = db_manager
        
        # 会话管理
        self.session_id = f"live_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        self.session_start_time = datetime.now()
        
        # 风控统计（增强）
        self.stats = {
            'total_trades': 0,
            'winning_trades': 0,
            'losing_trades': 0,
            'total_pnl': 0,
            'max_drawdown': 0,
            'start_time': datetime.now(),
            'completed_round_trips': []  # 完整交易记录（买入-卖出对）
        }
        
        # 创建交易会话
        if self.db_manager:
            self._create_trading_session()
        
        logger.info(f"✓ 模拟交易引擎初始化完成，初始资金: ¥{self.initial_capital:,.2f}")
        
    def get_capital(self):
        """获取当前总资金"""
        total = self.cash
        for pos in self.positions.values():
            total += pos['quantity'] * pos['current_price']
        return total
        
    def get_positions(self):
        """获取当前持仓"""
        return list(self.positions.values())
        
    def get_today_trades(self):
        """获取今日交易"""
        today = datetime.now().date()
        return [t for t in self.trades if datetime.fromisoformat(t['time']).date() == today]
        
    def get_trades_by_date(self, date_str):
        """获取指定日期的交易"""
        from datetime import datetime
        target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        return [t for t in self.trades if datetime.fromisoformat(t['time']).date() == target_date]
        
    def execute_buy(self, symbol, price, signal_info):
        """
        执行买入（增强版）
        
        Args:
            symbol: 标的代码
            price: 价格
            signal_info: 信号信息，包含:
                - signal: 信号类型
                - strength/confidence: 置信度
                - composite_score: 综合得分（可选）
                - source: 信号来源（可选）
        """
        # 检查是否已有持仓
        if symbol in self.positions:
            logger.warning(f"已持有{symbol}，跳过买入")
            return {'success': False, 'message': '已持有该标的'}
            
        # 计算买入数量（使用15%资金）
        buy_amount = self.cash * 0.15
        actual_price = price * (1 + self.slippage)
        quantity = int(buy_amount / actual_price / 100) * 100  # 向下取整到手
        
        if quantity <= 0:
            logger.warning(f"资金不足，无法买入{symbol}")
            return {'success': False, 'message': '资金不足'}
            
        # 计算成本
        cost = quantity * actual_price
        commission = cost * self.commission_rate
        total_cost = cost + commission
        
        if total_cost > self.cash:
            logger.warning(f"资金不足: 需要{total_cost:.2f}，当前{self.cash:.2f}")
            return {'success': False, 'message': f'资金不足：需要{total_cost:.2f}'}
            
        # 更新现金和持仓
        self.cash -= total_cost
        
        now = datetime.now()
        self.positions[symbol] = {
            'symbol': symbol,
            'quantity': quantity,
            'avg_price': actual_price,
            'avg_cost': actual_price,  # 新增：平均成本
            'current_price': actual_price,
            'entry_time': now.isoformat(),
            'signal_strength': signal_info.get('strength') or signal_info.get('confidence', 0),
            'composite_score': signal_info.get('composite_score', 0),
            'signal_source': signal_info.get('source', 'unknown'),
            'unrealized_pnl': 0,
            'pnl_pct': 0
        }
        
        # 记录交易
        trade = {
            'time': now.isoformat(),
            'symbol': symbol,
            'type': 'buy',
            'quantity': quantity,
            'price': actual_price,
            'cost': total_cost,
            'commission': commission,
            'signal_strength': signal_info.get('strength') or signal_info.get('confidence', 0),
            'composite_score': signal_info.get('composite_score', 0),
            'signal_source': signal_info.get('source', 'unknown')
        }
        self.trades.append(trade)
        
        # 更新统计
        self.stats['total_trades'] += 1
        
        # 持久化到数据库（如果配置了）
        if self.db_config:
            self._save_trade_to_db(trade)
        
        logger.info(f"✓ 买入: {symbol} x {quantity} @ ¥{actual_price:.2f}, 成本: ¥{total_cost:.2f}, 来源: {trade['signal_source']}")
        
        return {
            'success': True,
            'trade': trade,
            'remaining_cash': self.cash
        }
        
    def execute_sell(self, symbol, price, signal_info):
        """
        执行卖出（增强版）
        
        Args:
            symbol: 标的代码
            price: 价格
            signal_info: 信号信息
        """
        if symbol not in self.positions:
            logger.warning(f"未持有{symbol}，跳过卖出")
            return {'success': False, 'message': '未持有该标的'}
            
        position = self.positions[symbol]
        actual_price = price * (1 - self.slippage)
        
        # 计算收入
        revenue = position['quantity'] * actual_price
        commission = revenue * self.commission_rate
        net_revenue = revenue - commission
        
        # 计算盈亏
        cost = position['quantity'] * position['avg_price']
        pnl = net_revenue - cost
        pnl_pct = pnl / cost if cost > 0 else 0
        
        # 计算持仓时长
        now = datetime.now()
        entry_time = position.get('entry_time')
        if isinstance(entry_time, str):
            entry_time = datetime.fromisoformat(entry_time)
        hold_duration = int((now - entry_time).total_seconds()) if entry_time else 0
        
        # 更新现金
        self.cash += net_revenue
        
        # 记录交易
        trade = {
            'time': now.isoformat(),
            'symbol': symbol,
            'type': 'sell',
            'quantity': position['quantity'],
            'price': actual_price,
            'revenue': net_revenue,
            'commission': commission,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'signal_strength': signal_info.get('strength') or signal_info.get('confidence', 0),
            'composite_score': signal_info.get('composite_score', 0),
            'signal_source': signal_info.get('source', 'unknown'),
            'entry_time': entry_time.isoformat() if entry_time else None,
            'exit_time': now.isoformat(),
            'hold_duration': hold_duration
        }
        self.trades.append(trade)
        
        # 记录完整交易对（用于胜率统计）
        round_trip = {
            'symbol': symbol,
            'buy_time': entry_time.isoformat() if entry_time else None,
            'buy_price': position['avg_price'],
            'sell_time': now.isoformat(),
            'sell_price': actual_price,
            'quantity': position['quantity'],
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'buy_signal_score': position.get('signal_score', 0),
            'sell_signal_score': signal_info.get('composite_score', 0),
            'holding_period': hold_duration
        }
        self.stats['completed_round_trips'].append(round_trip)
        
        # 更新统计
        self.stats['total_trades'] += 1
        if pnl > 0:
            self.stats['winning_trades'] += 1
        elif pnl < 0:
            self.stats['losing_trades'] += 1
        self.stats['total_pnl'] += pnl
        
        # 持久化到数据库（如果配置了）
        if self.db_manager:
            self._save_trade_to_db(trade)
            self._update_trading_session()
        
        # 移除持仓
        del self.positions[symbol]
        
        logger.info(f"✓ 卖出: {symbol} x {position['quantity']} @ ¥{actual_price:.2f}, 盈亏: ¥{pnl:.2f} ({pnl_pct:.2%})")
        
        return {
            'success': True,
            'trade': trade,
            'pnl': pnl,
            'pnl_pct': pnl_pct
        }
        
    def update_positions(self):
        """更新持仓价格和盈亏（从数据库获取最新价格）"""
        if not self.db_manager:
            # 如果没有数据库管理器，保持当前价格
            for symbol, pos in self.positions.items():
                current_value = pos['quantity'] * pos['current_price']
                cost = pos['quantity'] * pos['avg_cost']
                pos['unrealized_pnl'] = current_value - cost
                pos['pnl_pct'] = pos['unrealized_pnl'] / cost if cost > 0 else 0
            return
        
        try:
            # 从数据库获取最新价格
            for symbol, pos in list(self.positions.items()):
                market_data = self.db_manager.get_latest_market_data(symbol, seconds=10)
                
                if not market_data.empty:
                    # 更新当前价格
                    latest_price = float(market_data.iloc[-1]['latest_price'])
                    pos['current_price'] = latest_price
                    
                    # 计算未实现盈亏
                    current_value = pos['quantity'] * latest_price
                    cost = pos['quantity'] * pos['avg_cost']
                    pos['unrealized_pnl'] = current_value - cost
                    pos['pnl_pct'] = pos['unrealized_pnl'] / cost if cost > 0 else 0
                else:
                    # 无最新数据，使用现有价格
                    current_value = pos['quantity'] * pos['current_price']
                    cost = pos['quantity'] * pos['avg_cost']
                    pos['unrealized_pnl'] = current_value - cost
                    pos['pnl_pct'] = pos['unrealized_pnl'] / cost if cost > 0 else 0
                    
        except Exception as e:
            logger.error(f"更新持仓失败: {e}")
        
    def check_risk_controls(self):
        """检查并执行风控规则"""
        # 这里可以实现：
        # 1. 止损止盈检查
        # 2. 持仓时间限制
        # 3. 最大回撤控制
        # 当前版本：简化处理
        pass
    
    def _save_trade_to_db(self, trade: dict):
        """
        将交易记录保存到数据库（增强版）
        
        Args:
            trade: 交易记录字典
        """
        if not self.db_manager:
            return
            
        try:
            conn = self.db_manager.conn
            cursor = conn.cursor()
            
            # 插入到trading_orders表（使用增强的字段）
            cursor.execute("""
                INSERT INTO trading_orders (
                    symbol, order_side, quantity, price, 
                    commission, status, created_at,
                    signal_strength, composite_score, signal_source,
                    pnl, pnl_pct, hold_duration, entry_time, exit_time
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
            """, (
                trade['symbol'],
                trade['type'],
                trade['quantity'],
                trade['price'],
                trade['commission'],
                'filled',
                trade['time'],
                trade.get('signal_strength', 0),
                trade.get('composite_score', 0),
                trade.get('signal_source', 'unknown'),
                trade.get('pnl', 0),
                trade.get('pnl_pct', 0),
                trade.get('hold_duration', 0),
                trade.get('entry_time'),
                trade.get('exit_time')
            ))
            
            conn.commit()
            cursor.close()
            logger.debug(f"交易记录已保存到数据库: {trade['symbol']} {trade['type']}")
            
        except Exception as e:
            logger.error(f"保存交易记录到数据库失败: {e}")
            import traceback
            traceback.print_exc()
            if self.db_manager and self.db_manager.conn:
                self.db_manager.conn.rollback()
    
    def _create_trading_session(self):
        """创建交易会话记录"""
        if not self.db_manager:
            return
            
        try:
            conn = self.db_manager.conn
            cursor = conn.cursor()
            
            cursor.execute("""
                INSERT INTO trading_sessions (
                    session_id, session_name, session_type, status,
                    start_time, initial_capital
                ) VALUES (%s, %s, %s, %s, %s, %s)
            """, (
                self.session_id,
                f"实时交易 {self.session_start_time.strftime('%Y-%m-%d %H:%M')}",
                'live',
                'active',
                self.session_start_time,
                self.initial_capital
            ))
            
            conn.commit()
            cursor.close()
            logger.info(f"交易会话已创建: {self.session_id}")
            
        except Exception as e:
            logger.error(f"创建交易会话失败: {e}")
            if self.db_manager and self.db_manager.conn:
                self.db_manager.conn.rollback()
    
    def _update_trading_session(self):
        """更新交易会话统计"""
        if not self.db_manager:
            return
            
        try:
            stats = self.get_stats()
            conn = self.db_manager.conn
            cursor = conn.cursor()
            
            cursor.execute("""
                UPDATE trading_sessions
                SET final_capital = %s,
                    total_pnl = %s,
                    total_return_pct = %s,
                    total_trades = %s,
                    updated_at = %s
                WHERE session_id = %s
            """, (
                stats['current_capital'],
                stats['total_pnl'],
                stats['return_rate'],
                stats['total_trades'],
                datetime.now(),
                self.session_id
            ))
            
            conn.commit()
            cursor.close()
            
        except Exception as e:
            logger.error(f"更新交易会话失败: {e}")
            if self.db_manager and self.db_manager.conn:
                self.db_manager.conn.rollback()
    
    def get_stats(self) -> dict:
        """获取统计信息（增强版 - 包含胜率）"""
        total_pnl = sum(t.get('pnl', 0) for t in self.trades if 'pnl' in t)
        
        # 计算胜率
        completed_trips = self.stats['completed_round_trips']
        win_rate = 0
        avg_win = 0
        avg_loss = 0
        profit_factor = 0
        
        if completed_trips:
            winning_trips = [t for t in completed_trips if t['pnl'] > 0]
            losing_trips = [t for t in completed_trips if t['pnl'] <= 0]
            
            win_rate = len(winning_trips) / len(completed_trips) if completed_trips else 0
            
            if winning_trips:
                avg_win = sum(t['pnl'] for t in winning_trips) / len(winning_trips)
            
            if losing_trips:
                avg_loss = sum(t['pnl'] for t in losing_trips) / len(losing_trips)
            
            # 盈亏比
            if avg_loss != 0:
                profit_factor = abs(avg_win / avg_loss)
        
        return {
            'initial_capital': self.initial_capital,
            'current_capital': self.get_capital(),
            'cash': self.cash,
            'total_trades': len(self.trades),
            'buy_trades': sum(1 for t in self.trades if t['type'] == 'buy'),
            'sell_trades': sum(1 for t in self.trades if t['type'] == 'sell'),
            'total_pnl': total_pnl,
            'return_rate': total_pnl / self.initial_capital if self.initial_capital > 0 else 0,
            'positions_count': len(self.positions),
            'unrealized_pnl': sum(pos['unrealized_pnl'] for pos in self.positions.values()),
            # 新增胜率统计
            'completed_round_trips': len(completed_trips),
            'win_rate': win_rate,
            'winning_trades': len([t for t in completed_trips if t['pnl'] > 0]),
            'losing_trades': len([t for t in completed_trips if t['pnl'] <= 0]),
            'avg_win': avg_win,
            'avg_loss': avg_loss,
            'profit_factor': profit_factor
        }
    
    def get_win_rate_stats_by_score(self) -> dict:
        """
        按信号得分区间统计胜率
        
        Returns:
            {
                '70-75': {'win_rate': 0.55, 'count': 10},
                '75-80': {'win_rate': 0.62, 'count': 15},
                '80-85': {'win_rate': 0.70, 'count': 8},
                '85-90': {'win_rate': 0.75, 'count': 5},
                '90+': {'win_rate': 0.80, 'count': 2}
            }
        """
        completed_trips = self.stats['completed_round_trips']
        
        # 定义得分区间
        score_ranges = [
            (70, 75, '70-75'),
            (75, 80, '75-80'),
            (80, 85, '80-85'),
            (85, 90, '85-90'),
            (90, 100, '90+')
        ]
        
        result = {}
        
        for min_score, max_score, label in score_ranges:
            # 筛选该区间的交易
            trips_in_range = [
                t for t in completed_trips 
                if min_score <= t.get('buy_signal_score', 0) < max_score
            ]
            
            if trips_in_range:
                winning = len([t for t in trips_in_range if t['pnl'] > 0])
                win_rate = winning / len(trips_in_range)
                avg_pnl = sum(t['pnl'] for t in trips_in_range) / len(trips_in_range)
                
                result[label] = {
                    'win_rate': win_rate,
                    'count': len(trips_in_range),
                    'winning': winning,
                    'losing': len(trips_in_range) - winning,
                    'avg_pnl': avg_pnl
                }
            else:
                result[label] = {
                    'win_rate': 0,
                    'count': 0,
                    'winning': 0,
                    'losing': 0,
                    'avg_pnl': 0
                }
        
        return result

