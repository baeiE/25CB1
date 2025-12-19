#!/usr/bin/env python
# coding: utf-8
"""
收益分析服务
计算交易系统的各项绩效指标
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
import logging

logger = logging.getLogger(__name__)


class PerformanceAnalyzer:
    """收益分析器"""
    
    def __init__(self, db_manager):
        """
        初始化
        
        Args:
            db_manager: 数据库管理器实例
        """
        self.db = db_manager
        
    def get_basic_stats(self, session_id: Optional[str] = None) -> Dict[str, Any]:
        """
        获取基础统计指标
        
        Args:
            session_id: 交易会话ID（可选）
            
        Returns:
            dict: 基础统计指标
        """
        try:
            conn = self.db.conn
            
            # 构建查询条件
            where_clause = ""
            if session_id:
                where_clause = f"WHERE session_id = '{session_id}'"
            
            # 查询交易统计
            query = f"""
                SELECT 
                    COUNT(*) as total_orders,
                    SUM(CASE WHEN order_side = 'buy' THEN 1 ELSE 0 END) as total_buys,
                    SUM(CASE WHEN order_side = 'sell' THEN 1 ELSE 0 END) as total_sells,
                    SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as winning_trades,
                    SUM(CASE WHEN pnl < 0 THEN 1 ELSE 0 END) as losing_trades,
                    SUM(pnl) as total_pnl,
                    AVG(pnl) as avg_pnl,
                    MAX(pnl) as best_trade,
                    MIN(pnl) as worst_trade
                FROM trading_orders
                {where_clause}
            """
            
            df = pd.read_sql(query, conn)
            
            if df.empty or df.iloc[0]['total_orders'] == 0:
                return {
                    'total_orders': 0,
                    'total_buys': 0,
                    'total_sells': 0,
                    'winning_trades': 0,
                    'losing_trades': 0,
                    'win_rate': 0,
                    'total_pnl': 0,
                    'avg_pnl': 0,
                    'best_trade': 0,
                    'worst_trade': 0
                }
            
            row = df.iloc[0]
            total_sells = int(row['total_sells']) if row['total_sells'] else 0
            winning_trades = int(row['winning_trades']) if row['winning_trades'] else 0
            
            win_rate = (winning_trades / total_sells) if total_sells > 0 else 0
            
            return {
                'total_orders': int(row['total_orders']) if row['total_orders'] else 0,
                'total_buys': int(row['total_buys']) if row['total_buys'] else 0,
                'total_sells': total_sells,
                'winning_trades': winning_trades,
                'losing_trades': int(row['losing_trades']) if row['losing_trades'] else 0,
                'win_rate': round(win_rate, 4),
                'total_pnl': float(row['total_pnl']) if row['total_pnl'] else 0,
                'avg_pnl': float(row['avg_pnl']) if row['avg_pnl'] else 0,
                'best_trade': float(row['best_trade']) if row['best_trade'] else 0,
                'worst_trade': float(row['worst_trade']) if row['worst_trade'] else 0
            }
            
        except Exception as e:
            logger.error(f"获取基础统计失败: {e}")
            return {}
    
    def get_advanced_metrics(self, session_id: Optional[str] = None) -> Dict[str, Any]:
        """
        获取进阶指标
        
        Args:
            session_id: 交易会话ID（可选）
            
        Returns:
            dict: 进阶指标
        """
        try:
            # 获取交易记录
            trades_df = self._get_trades_df(session_id)
            
            if trades_df.empty:
                return {
                    'profit_loss_ratio': 0,
                    'max_drawdown': 0,
                    'max_drawdown_pct': 0,
                    'sharpe_ratio': 0,
                    'calmar_ratio': 0,
                    'avg_hold_duration': 0,
                    'total_return_pct': 0
                }
            
            # 计算盈亏比
            profit_trades = trades_df[trades_df['pnl'] > 0]['pnl']
            loss_trades = trades_df[trades_df['pnl'] < 0]['pnl'].abs()
            
            avg_profit = profit_trades.mean() if len(profit_trades) > 0 else 0
            avg_loss = loss_trades.mean() if len(loss_trades) > 0 else 1
            profit_loss_ratio = avg_profit / avg_loss if avg_loss > 0 else 0
            
            # 计算最大回撤
            equity_curve = self._calculate_equity_curve(trades_df)
            max_drawdown, max_drawdown_pct = self._calculate_max_drawdown(equity_curve)
            
            # 计算夏普比率
            sharpe_ratio = self._calculate_sharpe_ratio(trades_df)
            
            # 计算卡尔马比率
            calmar_ratio = self._calculate_calmar_ratio(trades_df, max_drawdown_pct)
            
            # 平均持仓时长
            avg_hold_duration = trades_df['hold_duration'].mean() if 'hold_duration' in trades_df.columns else 0
            
            # 总收益率
            total_pnl = trades_df['pnl'].sum()
            initial_capital = 1000000  # 从配置或会话中获取
            total_return_pct = (total_pnl / initial_capital) if initial_capital > 0 else 0
            
            return {
                'profit_loss_ratio': round(profit_loss_ratio, 4),
                'max_drawdown': round(max_drawdown, 2),
                'max_drawdown_pct': round(max_drawdown_pct, 4),
                'sharpe_ratio': round(sharpe_ratio, 4),
                'calmar_ratio': round(calmar_ratio, 4),
                'avg_hold_duration': int(avg_hold_duration) if avg_hold_duration else 0,
                'total_return_pct': round(total_return_pct, 4)
            }
            
        except Exception as e:
            logger.error(f"获取进阶指标失败: {e}")
            return {}
    
    def get_equity_curve(self, session_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        获取资金曲线数据
        
        Args:
            session_id: 交易会话ID（可选）
            
        Returns:
            list: 资金曲线数据点列表
        """
        try:
            trades_df = self._get_trades_df(session_id)
            
            if trades_df.empty:
                return []
            
            equity_curve = self._calculate_equity_curve(trades_df)
            
            # 转换为前端需要的格式
            result = []
            for idx, row in equity_curve.iterrows():
                result.append({
                    'timestamp': row['timestamp'].isoformat() if isinstance(row['timestamp'], datetime) else str(row['timestamp']),
                    'equity': float(row['equity']),
                    'cumulative_pnl': float(row['cumulative_pnl']),
                    'cumulative_return_pct': float(row['cumulative_return_pct'])
                })
            
            return result
            
        except Exception as e:
            logger.error(f"获取资金曲线失败: {e}")
            return []
    
    def get_daily_pnl(self, days: int = 30, session_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        获取每日盈亏数据
        
        Args:
            days: 天数
            session_id: 交易会话ID（可选）
            
        Returns:
            list: 每日盈亏数据
        """
        try:
            conn = self.db.conn
            
            where_clause = "WHERE order_side = 'sell'"
            if session_id:
                where_clause += f" AND session_id = '{session_id}'"
            
            query = f"""
                SELECT 
                    DATE(created_at) as trade_date,
                    COUNT(*) as trades_count,
                    SUM(pnl) as daily_pnl,
                    SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as winning_trades,
                    SUM(CASE WHEN pnl < 0 THEN 1 ELSE 0 END) as losing_trades
                FROM trading_orders
                {where_clause}
                    AND created_at >= CURRENT_DATE - INTERVAL '{days} days'
                GROUP BY DATE(created_at)
                ORDER BY trade_date
            """
            
            df = pd.read_sql(query, conn)
            
            if df.empty:
                return []
            
            result = []
            for idx, row in df.iterrows():
                result.append({
                    'date': row['trade_date'].strftime('%Y-%m-%d') if hasattr(row['trade_date'], 'strftime') else str(row['trade_date']),
                    'trades_count': int(row['trades_count']),
                    'daily_pnl': float(row['daily_pnl']) if row['daily_pnl'] else 0,
                    'winning_trades': int(row['winning_trades']) if row['winning_trades'] else 0,
                    'losing_trades': int(row['losing_trades']) if row['losing_trades'] else 0
                })
            
            return result
            
        except Exception as e:
            logger.error(f"获取每日盈亏失败: {e}")
            return []
    
    def get_trades_analysis(self, session_id: Optional[str] = None, limit: int = 100) -> Dict[str, Any]:
        """
        获取交易分析数据
        
        Args:
            session_id: 交易会话ID（可选）
            limit: 返回记录数限制
            
        Returns:
            dict: 交易分析数据
        """
        try:
            trades_df = self._get_trades_df(session_id, limit)
            
            if trades_df.empty:
                return {
                    'recent_trades': [],
                    'symbol_stats': [],
                    'score_distribution': []
                }
            
            # 最近交易记录
            recent_trades = []
            for idx, row in trades_df.head(limit).iterrows():
                recent_trades.append({
                    'id': int(row['id']) if 'id' in row else idx,
                    'symbol': row['symbol'],
                    'side': row['order_side'],
                    'price': float(row['price']) if row['price'] else 0,
                    'quantity': int(row['quantity']) if row['quantity'] else 0,
                    'pnl': float(row['pnl']) if row['pnl'] else 0,
                    'pnl_pct': float(row['pnl_pct']) if row['pnl_pct'] else 0,
                    'hold_duration': int(row['hold_duration']) if 'hold_duration' in row and row['hold_duration'] else 0,
                    'created_at': row['created_at'].isoformat() if isinstance(row['created_at'], datetime) else str(row['created_at'])
                })
            
            # 按标的统计
            symbol_stats = trades_df.groupby('symbol').agg({
                'pnl': ['sum', 'count', 'mean'],
                'quantity': 'sum'
            }).reset_index()
            
            symbol_list = []
            for idx, row in symbol_stats.iterrows():
                symbol_list.append({
                    'symbol': row['symbol'],
                    'total_pnl': float(row['pnl']['sum']),
                    'trades_count': int(row['pnl']['count']),
                    'avg_pnl': float(row['pnl']['mean'])
                })
            
            # 得分分布（如果有composite_score）
            score_distribution = []
            if 'composite_score' in trades_df.columns:
                score_bins = [0, 60, 70, 80, 90, 100]
                score_labels = ['<60', '60-70', '70-80', '80-90', '90+']
                trades_df['score_range'] = pd.cut(trades_df['composite_score'], bins=score_bins, labels=score_labels, include_lowest=True)
                
                score_dist = trades_df.groupby('score_range').agg({
                    'pnl': ['sum', 'count', 'mean']
                }).reset_index()
                
                for idx, row in score_dist.iterrows():
                    score_distribution.append({
                        'range': str(row['score_range']),
                        'count': int(row['pnl']['count']),
                        'total_pnl': float(row['pnl']['sum']),
                        'avg_pnl': float(row['pnl']['mean'])
                    })
            
            return {
                'recent_trades': recent_trades,
                'symbol_stats': symbol_list,
                'score_distribution': score_distribution
            }
            
        except Exception as e:
            logger.error(f"获取交易分析失败: {e}")
            return {
                'recent_trades': [],
                'symbol_stats': [],
                'score_distribution': []
            }
    
    # ========== 私有辅助方法 ==========
    
    def _get_trades_df(self, session_id: Optional[str] = None, limit: Optional[int] = None) -> pd.DataFrame:
        """获取交易记录DataFrame"""
        try:
            conn = self.db.conn
            
            where_clause = "WHERE 1=1"
            if session_id:
                where_clause += f" AND session_id = '{session_id}'"
            
            limit_clause = f"LIMIT {limit}" if limit else ""
            
            query = f"""
                SELECT *
                FROM trading_orders
                {where_clause}
                ORDER BY created_at DESC
                {limit_clause}
            """
            
            df = pd.read_sql(query, conn)
            
            # 确保数值类型正确
            if not df.empty:
                numeric_cols = ['pnl', 'pnl_pct', 'price', 'quantity', 'hold_duration', 'composite_score']
                for col in numeric_cols:
                    if col in df.columns:
                        df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)
            
            return df
            
        except Exception as e:
            logger.error(f"获取交易记录失败: {e}")
            return pd.DataFrame()
    
    def _calculate_equity_curve(self, trades_df: pd.DataFrame, initial_capital: float = 1000000) -> pd.DataFrame:
        """计算资金曲线"""
        try:
            # 按时间排序
            trades_df = trades_df.sort_values('created_at')
            
            # 计算累计盈亏
            trades_df['cumulative_pnl'] = trades_df['pnl'].cumsum()
            trades_df['equity'] = initial_capital + trades_df['cumulative_pnl']
            trades_df['cumulative_return_pct'] = trades_df['cumulative_pnl'] / initial_capital
            
            # 只保留需要的列
            equity_curve = trades_df[['created_at', 'equity', 'cumulative_pnl', 'cumulative_return_pct']].copy()
            equity_curve.columns = ['timestamp', 'equity', 'cumulative_pnl', 'cumulative_return_pct']
            
            return equity_curve
            
        except Exception as e:
            logger.error(f"计算资金曲线失败: {e}")
            return pd.DataFrame()
    
    def _calculate_max_drawdown(self, equity_curve: pd.DataFrame) -> tuple:
        """
        计算最大回撤
        
        Returns:
            tuple: (最大回撤金额, 最大回撤比例)
        """
        try:
            if equity_curve.empty:
                return 0, 0
            
            equity = equity_curve['equity'].values
            
            # 计算每个点之前的最高点
            running_max = np.maximum.accumulate(equity)
            
            # 计算回撤
            drawdown = running_max - equity
            drawdown_pct = drawdown / running_max
            
            max_drawdown = drawdown.max()
            max_drawdown_pct = drawdown_pct.max()
            
            return float(max_drawdown), float(max_drawdown_pct)
            
        except Exception as e:
            logger.error(f"计算最大回撤失败: {e}")
            return 0, 0
    
    def _calculate_sharpe_ratio(self, trades_df: pd.DataFrame, risk_free_rate: float = 0.03) -> float:
        """
        计算夏普比率
        
        Args:
            trades_df: 交易记录
            risk_free_rate: 无风险利率（年化）
            
        Returns:
            float: 夏普比率
        """
        try:
            if trades_df.empty or len(trades_df) < 2:
                return 0
            
            # 计算每笔交易的收益率
            returns = trades_df['pnl_pct'].values
            
            if len(returns) == 0:
                return 0
            
            # 计算平均收益和标准差
            avg_return = np.mean(returns)
            std_return = np.std(returns)
            
            if std_return == 0:
                return 0
            
            # 假设交易频率为日度，转换为年化
            # 这里简化处理，实际应根据交易频率调整
            annualized_return = avg_return * 252  # 假设一年252个交易日
            annualized_std = std_return * np.sqrt(252)
            
            sharpe = (annualized_return - risk_free_rate) / annualized_std if annualized_std > 0 else 0
            
            return float(sharpe)
            
        except Exception as e:
            logger.error(f"计算夏普比率失败: {e}")
            return 0
    
    def _calculate_calmar_ratio(self, trades_df: pd.DataFrame, max_drawdown_pct: float) -> float:
        """
        计算卡尔马比率
        
        Args:
            trades_df: 交易记录
            max_drawdown_pct: 最大回撤比例
            
        Returns:
            float: 卡尔马比率
        """
        try:
            if trades_df.empty or max_drawdown_pct == 0:
                return 0
            
            # 计算年化收益率
            total_return = trades_df['pnl'].sum()
            initial_capital = 1000000  # 应从配置获取
            total_return_pct = total_return / initial_capital
            
            # 假设交易周期，这里简化为年化
            annualized_return = total_return_pct  # 实际应根据时间跨度调整
            
            calmar = annualized_return / max_drawdown_pct if max_drawdown_pct > 0 else 0
            
            return float(calmar)
            
        except Exception as e:
            logger.error(f"计算卡尔马比率失败: {e}")
            return 0

