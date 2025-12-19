#!/usr/bin/env python
# coding: utf-8
"""
因子配比调优回测引擎（渐进式优化版）

功能：
- 基于 factor_values 表的历史因子数据
- 对单日单标的进行因子配比调优
- 渐进式优化：维护全局最佳配置和日期最佳配置
- 迭代调整幅度逐渐减小，逼近最优解
"""
import numpy as np
import pandas as pd
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Callable, Tuple
import json
from copy import deepcopy
from pathlib import Path

logger = logging.getLogger(__name__)

# 全局配置文件路径
CONFIG_DIR = Path(__file__).parent.parent.parent.parent / 'factor_configs'
GLOBAL_BEST_FILE = CONFIG_DIR / 'global_best_weights.json'
DAILY_BEST_DIR = CONFIG_DIR / 'daily_best'

# 可调优的核心因子列表（基于数据库中实际存在的因子）
TUNABLE_FACTORS = [
    # === 实时流式因子 ===
    'InstantReturn',      # 即时收益率
    'BigOrderInflow',     # 大单流入
    'VolumeImpulse',      # 成交量冲击
    'VolumeRatio',        # 成交量比率
    'VolumeConcentration',# 成交量集中度
    'ChaseRisk',          # 追涨风险
    'FollowStrength',     # 跟随强度
    
    # === 动量/趋势因子 ===
    'Momentum',           # 动量
    'Acceleration',       # 加速度
    'PriceAccelRate',     # 价格加速率
    'PriceBreakout',      # 价格突破
    
    # === 技术指标因子 ===
    'RSI14',              # RSI(14)
    'KDJ',                # KDJ指标
    'MACD',               # MACD
    'MA5',                # 5周期均线
    'MA10',               # 10周期均线
    'MA20',               # 20周期均线
    'BB20',               # 布林带(20)
    'RealizedVol',        # 已实现波动率
    
    # === 订单流因子 ===
    'BidAskRatio',        # 买卖比率
    'OrderFlowDiverge',   # 订单流背离
    'OrderEatingSpeed',   # 订单吃单速度
    'OrderWallStability', # 订单墙稳定性
    'BigOrderWithdraw',   # 大单撤单
    'MoneyFlow',          # 资金流向
    
    # === 成交量价格因子 ===
    'VPR',                # 量价比
    'VPR_1m',             # 1分钟量价比
    'VPDivergence',       # 量价背离
    'NVPR',               # 标准化量价比
    
    # === 其他因子 ===
    'JumpFlag',           # 跳跃标志
    'ExhaustionCounter',  # 衰竭计数器
]

# 因子分组（用于优化策略）
FACTOR_GROUPS = {
    'realtime': ['InstantReturn', 'BigOrderInflow', 'VolumeImpulse', 'VolumeRatio', 'VolumeConcentration', 'ChaseRisk', 'FollowStrength'],
    'momentum': ['Momentum', 'Acceleration', 'PriceAccelRate', 'PriceBreakout'],
    'technical': ['RSI14', 'KDJ', 'MACD', 'MA5', 'MA10', 'MA20', 'BB20', 'RealizedVol'],
    'orderflow': ['BidAskRatio', 'OrderFlowDiverge', 'OrderEatingSpeed', 'OrderWallStability', 'BigOrderWithdraw', 'MoneyFlow'],
    'volume_price': ['VPR', 'VPR_1m', 'VPDivergence', 'NVPR'],
    'signal': ['JumpFlag', 'ExhaustionCounter'],
}

# 默认因子权重（总和为1.0）
DEFAULT_FACTOR_WEIGHTS = {
    # 实时因子（25%）
    'InstantReturn': 0.05,
    'BigOrderInflow': 0.05,
    'VolumeImpulse': 0.04,
    'VolumeRatio': 0.03,
    'VolumeConcentration': 0.03,
    'ChaseRisk': 0.025,
    'FollowStrength': 0.025,
    
    # 动量因子（20%）
    'Momentum': 0.06,
    'Acceleration': 0.05,
    'PriceAccelRate': 0.05,
    'PriceBreakout': 0.04,
    
    # 技术指标（20%）
    'RSI14': 0.03,
    'KDJ': 0.03,
    'MACD': 0.04,
    'MA5': 0.025,
    'MA10': 0.025,
    'MA20': 0.02,
    'BB20': 0.02,
    'RealizedVol': 0.02,
    
    # 订单流因子（20%）
    'BidAskRatio': 0.04,
    'OrderFlowDiverge': 0.035,
    'OrderEatingSpeed': 0.035,
    'OrderWallStability': 0.03,
    'BigOrderWithdraw': 0.03,
    'MoneyFlow': 0.03,
    
    # 量价因子（10%）
    'VPR': 0.03,
    'VPR_1m': 0.025,
    'VPDivergence': 0.025,
    'NVPR': 0.02,
    
    # 信号因子（5%）
    'JumpFlag': 0.025,
    'ExhaustionCounter': 0.025,
}


class FactorTuningBacktester:
    """因子配比调优回测引擎（渐进式优化版）"""
    
    def __init__(self, db_manager, config: dict):
        """
        初始化
        
        Args:
            db_manager: 数据库管理器
            config: 配置字典
        """
        self.db = db_manager
        self.config = config
        
        # 回测参数
        self.initial_capital = config.get('trading', {}).get('simulation', {}).get('initial_capital', 100000)
        self.commission_rate = config.get('trading', {}).get('simulation', {}).get('commission_rate', 0.0003)
        self.slippage = config.get('trading', {}).get('simulation', {}).get('slippage', 0.0001)
        
        # 信号生成参数
        self.buy_threshold = 55   # 买入阈值分数（降低以增加交易机会）
        self.sell_threshold = 45  # 卖出阈值分数
        
        # 优化参数
        self.min_weight = 0.02
        self.max_weight = 0.40
        
        # 确保配置目录存在
        CONFIG_DIR.mkdir(exist_ok=True)
        DAILY_BEST_DIR.mkdir(exist_ok=True)
        
        # 加载全局最佳配置
        self.global_best = self._load_global_best()
        
        # 优化历史记录
        self.optimization_history = []
        
        logger.info("因子配比调优回测引擎初始化完成（渐进式优化版）")
    
    def _load_global_best(self) -> Dict[str, Any]:
        """加载全局最佳配置"""
        if GLOBAL_BEST_FILE.exists():
            try:
                with open(GLOBAL_BEST_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    logger.info(f"加载全局最佳配置: score={data.get('score', 0):.2f}, iteration={data.get('iteration', 0)}")
                    return data
            except Exception as e:
                logger.error(f"加载全局最佳配置失败: {e}")
        
        # 默认配置
        return {
            'weights': DEFAULT_FACTOR_WEIGHTS.copy(),
            'score': 0,
            'iteration': 0,
            'adjustment_rate': 0.15,  # 初始调整幅度 15%
            'history': [],
            'created_at': None,
            'updated_at': None
        }
    
    def _save_global_best(self):
        """保存全局最佳配置"""
        try:
            self.global_best['updated_at'] = datetime.now().isoformat()
            with open(GLOBAL_BEST_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.global_best, f, indent=2, ensure_ascii=False)
            logger.info(f"全局最佳配置已保存: score={self.global_best['score']:.2f}")
        except Exception as e:
            logger.error(f"保存全局最佳配置失败: {e}")
    
    def _load_daily_best(self, date: str) -> Optional[Dict[str, Any]]:
        """加载指定日期的最佳配置"""
        filepath = DAILY_BEST_DIR / f"{date}_best.json"
        if filepath.exists():
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"加载日期最佳配置失败: {e}")
        return None
    
    def _save_daily_best(self, date: str, config: Dict[str, Any]):
        """保存指定日期的最佳配置"""
        try:
            filepath = DAILY_BEST_DIR / f"{date}_best.json"
            config['date'] = date
            config['saved_at'] = datetime.now().isoformat()
            
            # 转换不可序列化的类型
            def convert_value(v):
                if hasattr(v, 'isoformat'):  # datetime/Timestamp
                    return v.isoformat()
                elif isinstance(v, (np.integer, np.floating)):
                    return float(v)
                elif isinstance(v, np.ndarray):
                    return v.tolist()
                return v
            
            def convert_dict(d):
                if isinstance(d, dict):
                    return {k: convert_dict(v) for k, v in d.items()}
                elif isinstance(d, list):
                    return [convert_dict(v) for v in d]
                else:
                    return convert_value(d)
            
            config = convert_dict(config)
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(config, f, indent=2, ensure_ascii=False)
            logger.info(f"日期最佳配置已保存: {date}, score={config.get('score', 0):.2f}")
        except Exception as e:
            logger.error(f"保存日期最佳配置失败: {e}")
    
    def get_global_best(self) -> Dict[str, Any]:
        """获取全局最佳配置"""
        return {
            'weights': self.global_best.get('weights', DEFAULT_FACTOR_WEIGHTS),
            'score': self.global_best.get('score', 0),
            'iteration': self.global_best.get('iteration', 0),
            'adjustment_rate': self.global_best.get('adjustment_rate', 0.15),
            'updated_at': self.global_best.get('updated_at'),
            'history_count': len(self.global_best.get('history', []))
        }
    
    def get_daily_best_list(self) -> List[Dict[str, Any]]:
        """获取所有日期最佳配置列表"""
        results = []
        for filepath in sorted(DAILY_BEST_DIR.glob("*_best.json"), reverse=True):
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    results.append({
                        'date': data.get('date'),
                        'score': data.get('score', 0),
                        'return_pct': data.get('stats', {}).get('total_return_pct', 0),
                        'win_rate': data.get('stats', {}).get('win_rate', 0),
                        'trades': data.get('stats', {}).get('total_trades', 0),
                        'saved_at': data.get('saved_at')
                    })
            except:
                pass
        return results[:30]  # 最多返回30条
    
    def get_available_dates(self, symbol: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        获取有因子数据的可用日期列表
        
        Args:
            symbol: 可选，指定标的
            
        Returns:
            可用日期列表，包含数据统计
        """
        try:
            conn = self.db.get_connection() if hasattr(self.db, 'get_connection') else self.db.conn
            cursor = conn.cursor()
            
            # 查询有因子数据的日期
            if symbol:
                cursor.execute("""
                    SELECT 
                        DATE(timestamp) as date,
                        COUNT(*) as factor_count,
                        COUNT(DISTINCT factor_name) as factor_types,
                        MIN(timestamp) as first_time,
                        MAX(timestamp) as last_time
                    FROM factor_values
                    WHERE symbol = %s
                    GROUP BY DATE(timestamp)
                    ORDER BY date DESC
                    LIMIT 60
                """, (symbol,))
            else:
                cursor.execute("""
                    SELECT 
                        DATE(timestamp) as date,
                        COUNT(*) as factor_count,
                        COUNT(DISTINCT symbol) as symbol_count,
                        COUNT(DISTINCT factor_name) as factor_types
                    FROM factor_values
                    GROUP BY DATE(timestamp)
                    ORDER BY date DESC
                    LIMIT 60
                """)
            
            rows = cursor.fetchall()
            cursor.close()
            
            dates = []
            for row in rows:
                if symbol:
                    dates.append({
                        'date': str(row[0]),
                        'factor_count': row[1],
                        'factor_types': row[2],
                        'first_time': row[3].isoformat() if row[3] else None,
                        'last_time': row[4].isoformat() if row[4] else None
                    })
                else:
                    dates.append({
                        'date': str(row[0]),
                        'factor_count': row[1],
                        'symbol_count': row[2],
                        'factor_types': row[3]
                    })
            
            return dates
            
        except Exception as e:
            logger.error(f"获取可用日期失败: {e}")
            return []
    
    def get_available_symbols(self, date: str) -> List[Dict[str, Any]]:
        """
        获取指定日期有因子数据的标的列表
        
        Args:
            date: 日期 (YYYY-MM-DD)
            
        Returns:
            标的列表，包含数据统计
        """
        try:
            conn = self.db.get_connection() if hasattr(self.db, 'get_connection') else self.db.conn
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT 
                    fv.symbol,
                    COUNT(*) as factor_count,
                    COUNT(DISTINCT fv.factor_name) as factor_types,
                    MIN(fv.timestamp) as first_time,
                    MAX(fv.timestamp) as last_time,
                    -- 关联市场数据获取价格变化
                    COALESCE(
                        (SELECT MAX(latest_price) - MIN(latest_price) 
                         FROM market_data 
                         WHERE level2_symbol = fv.symbol 
                           AND level1_date = %s 
                           AND latest_price > 0),
                        0
                    ) as price_range
                FROM factor_values fv
                WHERE DATE(fv.timestamp) = %s
                GROUP BY fv.symbol
                HAVING COUNT(DISTINCT fv.factor_name) >= 3
                ORDER BY factor_count DESC
            """, (date, date))
            
            rows = cursor.fetchall()
            cursor.close()
            
            symbols = []
            for row in rows:
                symbols.append({
                    'symbol': row[0],
                    'factor_count': row[1],
                    'factor_types': row[2],
                    'first_time': row[3].isoformat() if row[3] else None,
                    'last_time': row[4].isoformat() if row[4] else None,
                    'price_range': float(row[5]) if row[5] else 0
                })
            
            return symbols
            
        except Exception as e:
            logger.error(f"获取标的列表失败: {e}")
            return []
    
    def load_factor_data(self, symbol: str, date: str) -> pd.DataFrame:
        """
        加载指定日期和标的的因子数据
        
        Args:
            symbol: 标的代码
            date: 日期 (YYYY-MM-DD)
            
        Returns:
            因子数据DataFrame（透视后，时间戳为索引，因子名为列）
        """
        try:
            conn = self.db.get_connection() if hasattr(self.db, 'get_connection') else self.db.conn
            
            # 查询因子数据
            query = """
                SELECT 
                    timestamp,
                    factor_name,
                    factor_value
                FROM factor_values
                WHERE symbol = %s
                  AND DATE(timestamp) = %s
                ORDER BY timestamp
            """
            
            df = pd.read_sql(query, conn, params=(symbol, date))
            
            if df.empty:
                logger.warning(f"未找到 {symbol} 在 {date} 的因子数据")
                return pd.DataFrame()
            
            # 透视表：时间戳为索引，因子名为列
            pivot_df = df.pivot_table(
                index='timestamp',
                columns='factor_name',
                values='factor_value',
                aggfunc='last'  # 同一时间戳多个值取最后一个
            )
            
            logger.info(f"加载 {symbol} 在 {date} 的因子数据: {len(pivot_df)} 条, {len(pivot_df.columns)} 个因子")
            
            return pivot_df
            
        except Exception as e:
            logger.error(f"加载因子数据失败: {e}")
            return pd.DataFrame()
    
    def load_price_data(self, symbol: str, date: str) -> pd.DataFrame:
        """
        加载指定日期和标的的价格数据
        
        Args:
            symbol: 标的代码
            date: 日期 (YYYY-MM-DD)
            
        Returns:
            价格数据DataFrame
        """
        try:
            conn = self.db.get_connection() if hasattr(self.db, 'get_connection') else self.db.conn
            
            query = """
                SELECT 
                    push_time as timestamp,
                    latest_price as price,
                    volume,
                    turnover as amount
                FROM market_data
                WHERE level2_symbol = %s
                  AND level1_date = %s
                  AND level3_type = 'L1'
                  AND latest_price > 0
                ORDER BY push_time
            """
            
            df = pd.read_sql(query, conn, params=(symbol, date))
            
            if df.empty:
                logger.warning(f"未找到 {symbol} 在 {date} 的价格数据")
                return pd.DataFrame()
            
            df.set_index('timestamp', inplace=True)
            
            logger.info(f"加载 {symbol} 在 {date} 的价格数据: {len(df)} 条")
            
            return df
            
        except Exception as e:
            logger.error(f"加载价格数据失败: {e}")
            return pd.DataFrame()
    
    def normalize_factors(self, factor_df: pd.DataFrame) -> pd.DataFrame:
        """
        归一化因子值到 0-100 分数
        
        Args:
            factor_df: 因子数据DataFrame
            
        Returns:
            归一化后的DataFrame
        """
        normalized = factor_df.copy()
        
        for col in normalized.columns:
            values = normalized[col].dropna()
            if len(values) == 0:
                continue
            
            # 使用百分位数归一化
            min_val = values.quantile(0.05)
            max_val = values.quantile(0.95)
            
            if max_val > min_val:
                normalized[col] = (normalized[col] - min_val) / (max_val - min_val) * 100
                normalized[col] = normalized[col].clip(0, 100)
            else:
                normalized[col] = 50  # 无变化时设为中间值
        
        return normalized
    
    def calculate_score(
        self, 
        factor_row: pd.Series, 
        weights: Dict[str, float]
    ) -> float:
        """
        根据因子值和权重计算综合得分
        
        Args:
            factor_row: 单行因子数据
            weights: 因子权重字典
            
        Returns:
            综合得分 (0-100)
        """
        total_weight = 0
        weighted_sum = 0
        
        for factor_name, weight in weights.items():
            if factor_name in factor_row.index and pd.notna(factor_row[factor_name]):
                weighted_sum += factor_row[factor_name] * weight
                total_weight += weight
        
        if total_weight > 0:
            return weighted_sum / total_weight
        return 50  # 默认中间分
    
    def generate_signals(
        self, 
        factor_df: pd.DataFrame,
        price_df: pd.DataFrame,
        weights: Dict[str, float],
        buy_threshold: float = 70,
        sell_threshold: float = 50
    ) -> pd.DataFrame:
        """
        根据因子数据和权重生成买卖信号
        
        Args:
            factor_df: 归一化后的因子数据
            price_df: 价格数据
            weights: 因子权重
            buy_threshold: 买入阈值
            sell_threshold: 卖出阈值
            
        Returns:
            信号DataFrame
        """
        signals = []
        
        # 对齐时间戳
        common_times = factor_df.index.intersection(price_df.index)
        
        if len(common_times) == 0:
            logger.warning("因子数据和价格数据没有共同的时间戳")
            return pd.DataFrame()
        
        factor_aligned = factor_df.loc[common_times]
        price_aligned = price_df.loc[common_times]
        
        # 计算每个时间点的得分
        for timestamp in common_times:
            factor_row = factor_aligned.loc[timestamp]
            if isinstance(factor_row, pd.DataFrame):
                factor_row = factor_row.iloc[0]  # 取第一行
            score = self.calculate_score(factor_row, weights)
            
            price_value = price_aligned.loc[timestamp, 'price']
            if isinstance(price_value, pd.Series):
                price_value = float(price_value.iloc[0])  # 取第一个值
            else:
                price_value = float(price_value)
            
            signals.append({
                'timestamp': timestamp,
                'score': score,
                'price': price_value,
                'signal': 'BUY' if score >= buy_threshold else ('SELL' if score <= sell_threshold else 'HOLD')
            })
        
        signals_df = pd.DataFrame(signals)
        
        # 过滤连续相同信号，只保留状态变化点
        if not signals_df.empty:
            signals_df['signal_change'] = signals_df['signal'] != signals_df['signal'].shift(1)
            signals_df = signals_df[signals_df['signal_change'] | (signals_df['signal'] != 'HOLD')]
        
        return signals_df
    
    def run_backtest(
        self,
        signals_df: pd.DataFrame,
        price_df: pd.DataFrame,
        initial_capital: float = None
    ) -> Dict[str, Any]:
        """
        执行回测
        
        Args:
            signals_df: 信号DataFrame
            price_df: 价格数据
            initial_capital: 初始资金
            
        Returns:
            回测结果字典
        """
        capital = initial_capital or self.initial_capital
        cash = capital
        position = 0
        entry_price = 0
        
        trades = []
        equity_curve = []
        
        for idx, signal in signals_df.iterrows():
            timestamp = signal['timestamp']
            price = signal['price']
            action = signal['signal']
            score = signal['score']
            
            if action == 'BUY' and position == 0 and cash > 0:
                # 买入
                actual_price = price * (1 + self.slippage)
                quantity = int(cash * 0.95 / actual_price / 10) * 10  # 取整到10股
                
                if quantity > 0:
                    cost = quantity * actual_price
                    commission = cost * self.commission_rate
                    
                    if cost + commission <= cash:
                        cash -= (cost + commission)
                        position = quantity
                        entry_price = actual_price
                        
                        trades.append({
                            'type': 'BUY',
                            'timestamp': timestamp,
                            'price': actual_price,
                            'quantity': quantity,
                            'commission': commission,
                            'score': score
                        })
            
            elif action == 'SELL' and position > 0:
                # 卖出
                actual_price = price * (1 - self.slippage)
                revenue = position * actual_price
                commission = revenue * self.commission_rate
                
                pnl = revenue - commission - (position * entry_price)
                pnl_pct = pnl / (position * entry_price) if entry_price > 0 else 0
                
                cash += (revenue - commission)
                
                trades.append({
                    'type': 'SELL',
                    'timestamp': timestamp,
                    'price': actual_price,
                    'quantity': position,
                    'commission': commission,
                    'pnl': pnl,
                    'pnl_pct': pnl_pct,
                    'score': score
                })
                
                position = 0
                entry_price = 0
            
            # 记录资金曲线
            position_value = position * price if position > 0 else 0
            total_equity = cash + position_value
            equity_curve.append({
                'timestamp': timestamp,
                'equity': total_equity,
                'cash': cash,
                'position_value': position_value
            })
        
        # 如果回测结束还有持仓，强制平仓
        if position > 0 and not price_df.empty:
            last_price = price_df.iloc[-1]['price']
            revenue = position * last_price * (1 - self.slippage)
            commission = revenue * self.commission_rate
            pnl = revenue - commission - (position * entry_price)
            cash += (revenue - commission)
            
            trades.append({
                'type': 'SELL',
                'timestamp': price_df.index[-1],
                'price': last_price,
                'quantity': position,
                'commission': commission,
                'pnl': pnl,
                'pnl_pct': pnl / (position * entry_price) if entry_price > 0 else 0,
                'score': 0,
                'forced_close': True
            })
        
        # 计算统计指标
        return self._calculate_stats(trades, equity_curve, capital)
    
    def _calculate_stats(
        self, 
        trades: List[Dict], 
        equity_curve: List[Dict],
        initial_capital: float
    ) -> Dict[str, Any]:
        """计算回测统计指标"""
        sell_trades = [t for t in trades if t['type'] == 'SELL']
        
        if not sell_trades:
            return {
                'total_trades': 0,
                'winning_trades': 0,
                'losing_trades': 0,
                'win_rate': 0,
                'total_pnl': 0,
                'total_return_pct': 0,
                'max_drawdown_pct': 0,
                'sharpe_ratio': 0,
                'avg_pnl': 0,
                'trades': [],
                'equity_curve': equity_curve
            }
        
        winning = [t for t in sell_trades if t.get('pnl', 0) > 0]
        losing = [t for t in sell_trades if t.get('pnl', 0) < 0]
        
        total_pnl = sum(t.get('pnl', 0) for t in sell_trades)
        total_return_pct = total_pnl / initial_capital
        
        # 计算最大回撤
        max_drawdown_pct = 0
        if equity_curve:
            equity_values = [e['equity'] for e in equity_curve]
            running_max = np.maximum.accumulate(equity_values)
            drawdowns = (running_max - equity_values) / running_max
            max_drawdown_pct = max(drawdowns) if len(drawdowns) > 0 else 0
        
        # 计算夏普比率
        returns = [t.get('pnl_pct', 0) for t in sell_trades]
        sharpe_ratio = 0
        if len(returns) > 1:
            avg_return = np.mean(returns)
            std_return = np.std(returns)
            if std_return > 0:
                sharpe_ratio = avg_return / std_return * np.sqrt(252)
        
        return {
            'total_trades': len(sell_trades),
            'winning_trades': len(winning),
            'losing_trades': len(losing),
            'win_rate': len(winning) / len(sell_trades) if sell_trades else 0,
            'total_pnl': total_pnl,
            'total_return_pct': total_return_pct,
            'max_drawdown_pct': max_drawdown_pct,
            'sharpe_ratio': sharpe_ratio,
            'avg_pnl': total_pnl / len(sell_trades) if sell_trades else 0,
            'trades': trades,
            'equity_curve': equity_curve
        }
    
    def normalize_weights(self, weights: Dict[str, float]) -> Dict[str, float]:
        """归一化权重，确保总和为1.0"""
        total = sum(weights.values())
        if total == 0:
            return {k: 1.0 / len(weights) for k in weights.keys()}
        return {k: max(self.min_weight, min(self.max_weight, v / total)) for k, v in weights.items()}
    
    def check_and_calculate_factors(
        self,
        symbol: str,
        date: str,
        progress_callback: Optional[Callable[[int, str, Dict], None]] = None
    ) -> Dict[str, Any]:
        """
        检查并计算缺失的因子数据
        
        Args:
            symbol: 标的代码
            date: 日期
            progress_callback: 进度回调
            
        Returns:
            {'success': bool, 'message': str, 'factor_count': int, 'calculated': bool}
        """
        logger.info(f"检查因子数据: {symbol} @ {date}")
        
        if progress_callback:
            progress_callback(5, f'检查 {symbol} 在 {date} 的因子数据...', None)
        
        # 检查现有因子数据
        try:
            conn = self.db.get_connection() if hasattr(self.db, 'get_connection') else self.db.conn
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT COUNT(*), COUNT(DISTINCT factor_name)
                FROM factor_values
                WHERE symbol = %s AND DATE(timestamp) = %s
            """, (symbol, date))
            
            row = cursor.fetchone()
            factor_count = row[0] if row else 0
            factor_types = row[1] if row else 0
            cursor.close()
            
            logger.info(f"现有因子数据: {factor_count} 条, {factor_types} 种因子")
            
            # 如果有足够的因子数据（至少3种因子，每种至少100条）
            if factor_types >= 3 and factor_count >= 300:
                return {
                    'success': True,
                    'message': f'因子数据充足: {factor_types} 种因子, {factor_count} 条数据',
                    'factor_count': factor_count,
                    'factor_types': factor_types,
                    'calculated': False
                }
            
            # 需要计算因子
            logger.info(f"因子数据不足，开始计算...")
            if progress_callback:
                progress_callback(10, f'因子数据不足（{factor_types}种），开始计算因子...', None)
            
            # 检查是否有市场数据
            cursor = conn.cursor()
            cursor.execute("""
                SELECT COUNT(*), MIN(push_time), MAX(push_time)
                FROM market_data
                WHERE level2_symbol = %s AND level1_date = %s AND level3_type = 'L1'
            """, (symbol, date))
            
            market_row = cursor.fetchone()
            market_count = market_row[0] if market_row else 0
            cursor.close()
            
            if market_count < 100:
                return {
                    'success': False,
                    'message': f'市场数据不足: 只有 {market_count} 条，无法计算因子',
                    'factor_count': 0,
                    'calculated': False
                }
            
            # 调用 Module 3 计算因子
            calculated = self._calculate_factors_for_date(symbol, date, progress_callback)
            
            if calculated:
                # 重新检查因子数量
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT COUNT(*), COUNT(DISTINCT factor_name)
                    FROM factor_values
                    WHERE symbol = %s AND DATE(timestamp) = %s
                """, (symbol, date))
                row = cursor.fetchone()
                new_factor_count = row[0] if row else 0
                new_factor_types = row[1] if row else 0
                cursor.close()
                
                return {
                    'success': True,
                    'message': f'因子计算完成: {new_factor_types} 种因子, {new_factor_count} 条数据',
                    'factor_count': new_factor_count,
                    'factor_types': new_factor_types,
                    'calculated': True
                }
            else:
                return {
                    'success': False,
                    'message': '因子计算失败',
                    'factor_count': 0,
                    'calculated': False
                }
                
        except Exception as e:
            logger.error(f"检查因子数据失败: {e}")
            import traceback
            traceback.print_exc()
            return {
                'success': False,
                'message': f'检查因子数据失败: {str(e)}',
                'factor_count': 0,
                'calculated': False
            }
    
    def _calculate_factors_for_date(
        self,
        symbol: str,
        date: str,
        progress_callback: Optional[Callable[[int, str, Dict], None]] = None
    ) -> bool:
        """
        调用 Module 3 计算指定日期的因子
        
        Returns:
            是否计算成功
        """
        try:
            import sys
            from pathlib import Path
            
            # 添加 Module 3 路径
            module3_path = Path(__file__).parent.parent.parent / 'module3_factor'
            if str(module3_path) not in sys.path:
                sys.path.insert(0, str(module3_path))
            
            from backend.factor_manager import FactorManager
            from backend.db_manager import DatabaseManager as Module3DBManager
            
            if progress_callback:
                progress_callback(15, '初始化因子管理器...', None)
            
            # 初始化 Module 3 组件
            db_config = self.config.get('database', {})
            module3_db = Module3DBManager(db_config)
            factor_manager = FactorManager(module3_db)
            
            # 解析日期
            date_obj = datetime.strptime(date, '%Y-%m-%d')
            start_time = datetime.combine(date_obj.date(), datetime.min.time().replace(hour=9, minute=15))
            end_time = datetime.combine(date_obj.date(), datetime.min.time().replace(hour=15, minute=0))
            
            if progress_callback:
                progress_callback(20, f'开始计算 {symbol} 的因子 ({start_time.strftime("%H:%M")} ~ {end_time.strftime("%H:%M")})...', None)
            
            logger.info(f"计算因子: {symbol}, {start_time} ~ {end_time}")
            
            # 计算因子
            result_df = factor_manager.calculate_factors(
                symbol=symbol,
                start_time=start_time,
                end_time=end_time,
                factor_names=None,  # 计算所有因子
                save_to_db=True
            )
            
            if progress_callback:
                progress_callback(25, f'因子计算完成，共 {len(result_df) if result_df is not None else 0} 条数据', None)
            
            logger.info(f"因子计算完成: {len(result_df) if result_df is not None else 0} 条")
            
            return result_df is not None and len(result_df) > 0
            
        except Exception as e:
            logger.error(f"计算因子失败: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def optimize_weights(
        self,
        symbol: str,
        date: str,
        method: str = 'progressive',  # 'progressive'(渐进式), 'grid', 'random'
        iterations: int = 20,
        progress_callback: Optional[Callable[[int, str, Dict], None]] = None,
        use_global_best: bool = True,  # 是否基于全局最佳配置开始
        auto_calculate_factors: bool = True  # 自动计算缺失因子
    ) -> Dict[str, Any]:
        """
        优化因子权重配比（支持渐进式优化）
        
        Args:
            symbol: 标的代码
            date: 日期
            method: 优化方法 ('progressive' 渐进式, 'grid' 网格搜索, 'random' 随机搜索)
            iterations: 迭代次数
            progress_callback: 进度回调 (progress_pct, message, current_result)
            use_global_best: 是否基于全局最佳配置开始优化
            auto_calculate_factors: 自动计算缺失因子
            
        Returns:
            优化结果
        """
        logger.info(f"开始因子配比调优: {symbol} @ {date}, method={method}")
        
        # 步骤1: 检查并计算因子（如果需要）
        if auto_calculate_factors:
            check_result = self.check_and_calculate_factors(symbol, date, progress_callback)
            if not check_result['success']:
                return {
                    'success': False,
                    'message': check_result['message'],
                    'factor_check': check_result
                }
            
            if check_result.get('calculated'):
                logger.info("因子数据已自动计算")
        
        if progress_callback:
            progress_callback(30, '加载因子数据...', None)
        
        # 加载数据
        factor_df = self.load_factor_data(symbol, date)
        if factor_df.empty:
            return {'success': False, 'message': '没有因子数据（加载失败）'}
        
        price_df = self.load_price_data(symbol, date)
        if price_df.empty:
            return {'success': False, 'message': '没有价格数据'}
        
        # 归一化因子
        normalized_factors = self.normalize_factors(factor_df)
        
        # 获取可用因子列表
        available_factors = [f for f in TUNABLE_FACTORS if f in normalized_factors.columns]
        if len(available_factors) < 3:
            return {'success': False, 'message': f'可用因子数量不足: {len(available_factors)}'}
        
        logger.info(f"可用因子: {len(available_factors)} 个")
        
        # 确定起始权重
        if use_global_best and self.global_best.get('score', 0) > 0:
            # 基于全局最佳配置
            base_weights = {f: self.global_best['weights'].get(f, 0.05) for f in available_factors}
            adjustment_rate = self.global_best.get('adjustment_rate', 0.15)
            iteration_num = self.global_best.get('iteration', 0) + 1
            logger.info(f"基于全局最佳配置优化, 第 {iteration_num} 次迭代, 调整幅度 {adjustment_rate*100:.1f}%")
        else:
            # 使用默认配置
            base_weights = {f: DEFAULT_FACTOR_WEIGHTS.get(f, 0.05) for f in available_factors}
            adjustment_rate = 0.15
            iteration_num = 1
            logger.info("使用默认权重配置")
        
        base_weights = self.normalize_weights(base_weights)
        
        # 存储优化历史
        optimization_history = []
        best_result = None
        best_score = -np.inf
        
        def evaluate_weights(weights: Dict[str, float]) -> Dict[str, Any]:
            """评估单个权重配置"""
            signals = self.generate_signals(
                normalized_factors, 
                price_df, 
                weights,
                buy_threshold=self.buy_threshold,
                sell_threshold=self.sell_threshold
            )
            
            if signals.empty:
                return {'score': -np.inf, 'stats': {}}
            
            stats = self.run_backtest(signals, price_df)
            
            # 计算综合得分
            win_rate = stats.get('win_rate', 0)
            return_pct = stats.get('total_return_pct', 0)
            max_dd = stats.get('max_drawdown_pct', 0)
            total_trades = stats.get('total_trades', 0)
            
            # 综合得分公式
            if total_trades == 0:
                score = -np.inf
            else:
                score = (
                    return_pct * 100 * 0.4 +    # 收益率权重40%
                    win_rate * 100 * 0.3 +       # 胜率权重30%
                    (1 - max_dd) * 100 * 0.2 +   # 回撤控制权重20%
                    min(total_trades, 10) * 1.0  # 交易次数奖励（最多10分）
                )
            
            return {
                'score': score,
                'stats': stats,
                'weights': weights
            }
        
        # 生成候选权重
        if method == 'progressive':
            # 渐进式优化：在当前最佳配置基础上小幅调整
            candidates = self._generate_progressive_candidates(
                available_factors, 
                base_weights, 
                adjustment_rate, 
                iterations
            )
        elif method == 'grid':
            candidates = self._generate_grid_candidates(available_factors, iterations)
        else:
            candidates = self._generate_random_candidates(available_factors, iterations)
        
        # 评估基准（当前最佳权重）
        baseline = evaluate_weights(base_weights)
        baseline['iteration'] = 0
        baseline['method'] = 'baseline'
        optimization_history.append(baseline)
        
        if baseline['score'] > best_score:
            best_score = baseline['score']
            best_result = baseline
        
        # 评估候选权重
        for i, candidate_weights in enumerate(candidates):
            if progress_callback:
                progress = int((i + 1) / len(candidates) * 100)
                progress_callback(progress, f'评估第 {i+1}/{len(candidates)} 组权重', best_result)
            
            result = evaluate_weights(candidate_weights)
            result['iteration'] = i + 1
            result['method'] = method
            optimization_history.append(result)
            
            if result['score'] > best_score:
                best_score = result['score']
                best_result = result
                logger.info(f"发现更优配置: score={best_score:.2f}, return={result['stats'].get('total_return_pct', 0)*100:.2f}%")
        
        # 检查是否需要更新全局最佳配置
        global_updated = False
        new_adjustment_rate = adjustment_rate
        
        if best_score > self.global_best.get('score', 0):
            # 有改进，更新全局最佳配置
            global_updated = True
            new_adjustment_rate = adjustment_rate  # 保持调整幅度
            
            self.global_best['weights'] = best_result['weights']
            self.global_best['score'] = best_score
            self.global_best['iteration'] = iteration_num
            self.global_best['adjustment_rate'] = new_adjustment_rate
            self.global_best['last_improvement_date'] = date
            
            # 记录历史
            if 'history' not in self.global_best:
                self.global_best['history'] = []
            self.global_best['history'].append({
                'date': date,
                'score': best_score,
                'return_pct': best_result['stats'].get('total_return_pct', 0),
                'iteration': iteration_num,
                'adjustment_rate': new_adjustment_rate
            })
            
            if not self.global_best.get('created_at'):
                self.global_best['created_at'] = datetime.now().isoformat()
            
            self._save_global_best()
            logger.info(f"全局最佳配置已更新: score {self.global_best.get('score', 0):.2f}")
        else:
            # 无改进，减小调整幅度（学习率衰减）
            new_adjustment_rate = max(0.02, adjustment_rate * 0.8)  # 衰减20%，最小2%
            self.global_best['adjustment_rate'] = new_adjustment_rate
            self.global_best['iteration'] = iteration_num
            self._save_global_best()
            logger.info(f"本次无改进，调整幅度衰减至 {new_adjustment_rate*100:.1f}%")
        
        # 保存日期最佳配置
        self._save_daily_best(date, {
            'symbol': symbol,
            'weights': best_result['weights'] if best_result else base_weights,
            'score': best_score,
            'stats': best_result['stats'] if best_result else {},
            'iteration': iteration_num
        })
        
        # 整理结果
        return {
            'success': True,
            'symbol': symbol,
            'date': date,
            'best_weights': best_result['weights'] if best_result else base_weights,
            'best_score': best_score,
            'best_stats': best_result['stats'] if best_result else {},
            'baseline_score': baseline['score'],
            'baseline_stats': baseline['stats'],
            'improvement': ((best_score - baseline['score']) / abs(baseline['score']) * 100) if baseline['score'] != 0 else 0,
            'optimization_history': optimization_history,
            'available_factors': available_factors,
            'iterations': len(candidates),
            # 渐进式优化信息
            'global_updated': global_updated,
            'iteration_num': iteration_num,
            'adjustment_rate': adjustment_rate,
            'new_adjustment_rate': new_adjustment_rate,
            'global_best_score': self.global_best.get('score', 0)
        }
    
    def _generate_progressive_candidates(
        self, 
        factors: List[str], 
        base_weights: Dict[str, float],
        adjustment_rate: float,
        max_candidates: int
    ) -> List[Dict[str, float]]:
        """生成渐进式优化候选权重（在当前最佳基础上小幅调整）"""
        candidates = []
        
        # 策略1：单因子微调（增加/减少）
        for factor in factors:
            # 增加
            weights = deepcopy(base_weights)
            delta = base_weights.get(factor, 0.05) * adjustment_rate
            weights[factor] = min(self.max_weight, weights.get(factor, 0.05) + delta)
            candidates.append(self.normalize_weights(weights))
            
            # 减少
            weights = deepcopy(base_weights)
            weights[factor] = max(self.min_weight, weights.get(factor, 0.05) - delta)
            candidates.append(self.normalize_weights(weights))
        
        # 策略2：双因子联动（一增一减）
        important_factors = ['Trend_5m', 'Trend_15m', 'BigOrderInflow', 'InstantReturn', 'HierarchicalTrend']
        important_available = [f for f in important_factors if f in factors]
        
        for i, f1 in enumerate(important_available):
            for f2 in important_available[i+1:]:
                weights = deepcopy(base_weights)
                delta = adjustment_rate * 0.5
                weights[f1] = min(self.max_weight, weights.get(f1, 0.05) * (1 + delta))
                weights[f2] = max(self.min_weight, weights.get(f2, 0.05) * (1 - delta))
                candidates.append(self.normalize_weights(weights))
                
                # 反向
                weights = deepcopy(base_weights)
                weights[f1] = max(self.min_weight, weights.get(f1, 0.05) * (1 - delta))
                weights[f2] = min(self.max_weight, weights.get(f2, 0.05) * (1 + delta))
                candidates.append(self.normalize_weights(weights))
        
        # 策略3：小幅随机扰动
        for _ in range(min(5, max_candidates // 4)):
            weights = deepcopy(base_weights)
            for f in factors:
                noise = np.random.uniform(-adjustment_rate * 0.3, adjustment_rate * 0.3)
                weights[f] = max(self.min_weight, min(self.max_weight, weights.get(f, 0.05) * (1 + noise)))
            candidates.append(self.normalize_weights(weights))
        
        # 去重
        unique_candidates = []
        seen = set()
        for c in candidates:
            key = tuple(sorted([(k, round(v, 4)) for k, v in c.items()]))
            if key not in seen:
                seen.add(key)
                unique_candidates.append(c)
        
        return unique_candidates[:max_candidates]
    
    def reset_global_best(self) -> Dict[str, Any]:
        """重置全局最佳配置"""
        self.global_best = {
            'weights': DEFAULT_FACTOR_WEIGHTS.copy(),
            'score': 0,
            'iteration': 0,
            'adjustment_rate': 0.15,
            'history': [],
            'created_at': None,
            'updated_at': None
        }
        self._save_global_best()
        logger.info("全局最佳配置已重置")
        return self.get_global_best()
    
    def _generate_grid_candidates(
        self, 
        factors: List[str], 
        max_candidates: int
    ) -> List[Dict[str, float]]:
        """生成网格搜索候选权重（基于因子分组）"""
        candidates = []
        
        # 获取各分组中可用的因子
        available_groups = {}
        for group_name, group_factors in FACTOR_GROUPS.items():
            group_available = [f for f in group_factors if f in factors]
            if group_available:
                available_groups[group_name] = group_available
        
        # 策略1：分组增强 - 增强某一组因子
        for group_name, group_factors in available_groups.items():
            weights = {f: 0.02 for f in factors}  # 基础权重
            boost = 0.50 / len(group_factors)  # 增强权重分配给该组
            for f in group_factors:
                weights[f] = boost
            candidates.append(self.normalize_weights(weights))
        
        # 策略2：趋势因子组合（微观+中观+宏观）
        if 'micro_trend' in available_groups and 'meso_trend' in available_groups:
            for micro_weight in [0.3, 0.4, 0.5]:
                for meso_weight in [0.3, 0.4, 0.5]:
                    if micro_weight + meso_weight <= 0.9:
                        weights = {f: 0.01 for f in factors}
                        for f in available_groups.get('micro_trend', []):
                            weights[f] = micro_weight / len(available_groups.get('micro_trend', [1]))
                        for f in available_groups.get('meso_trend', []):
                            weights[f] = meso_weight / len(available_groups.get('meso_trend', [1]))
                        candidates.append(self.normalize_weights(weights))
        
        # 策略3：实时因子 + 中观趋势组合（常用策略）
        if 'realtime' in available_groups and 'meso_trend' in available_groups:
            for realtime_ratio in [0.3, 0.4, 0.5]:
                for meso_ratio in [0.3, 0.4, 0.5]:
                    weights = {f: 0.02 for f in factors}
                    for f in available_groups['realtime']:
                        weights[f] = realtime_ratio / len(available_groups['realtime'])
                    for f in available_groups['meso_trend']:
                        weights[f] = meso_ratio / len(available_groups['meso_trend'])
                    candidates.append(self.normalize_weights(weights))
        
        # 策略4：层级联动增强
        if 'hierarchical' in available_groups:
            weights = {f: 0.03 for f in factors}
            for f in available_groups['hierarchical']:
                weights[f] = 0.20
            candidates.append(self.normalize_weights(weights))
        
        # 策略5：单因子增强（针对核心因子）
        core_factors = ['Trend_5m', 'Trend_15m', 'BigOrderInflow', 'InstantReturn', 'HierarchicalTrend']
        for factor in core_factors:
            if factor in factors:
                weights = {f: 0.03 for f in factors}
                weights[factor] = 0.35  # 增强单个因子
                candidates.append(self.normalize_weights(weights))
        
        # 策略6：回落因子增强（用于优化卖出时机）
        if 'pullback' in available_groups:
            weights = {f: 0.03 for f in factors}
            for f in available_groups['pullback']:
                weights[f] = 0.40 / len(available_groups['pullback'])
            candidates.append(self.normalize_weights(weights))
        
        # 策略7：随机扰动
        while len(candidates) < max_candidates:
            weights = {}
            for f in factors:
                weights[f] = np.random.uniform(0.02, 0.20)
            candidates.append(self.normalize_weights(weights))
        
        # 去重
        unique_candidates = []
        seen = set()
        for c in candidates:
            key = tuple(sorted([(k, round(v, 3)) for k, v in c.items()]))
            if key not in seen:
                seen.add(key)
                unique_candidates.append(c)
        
        return unique_candidates[:max_candidates]
    
    def _generate_random_candidates(
        self, 
        factors: List[str], 
        count: int
    ) -> List[Dict[str, float]]:
        """生成随机候选权重"""
        candidates = []
        
        for _ in range(count):
            weights = {}
            for f in factors:
                weights[f] = np.random.uniform(0.05, 0.35)
            candidates.append(self.normalize_weights(weights))
        
        return candidates
    
    def apply_optimized_weights(
        self,
        symbol: str,
        date: str,
        weights: Dict[str, float]
    ) -> Dict[str, Any]:
        """
        应用优化后的权重生成信号
        
        Args:
            symbol: 标的代码
            date: 日期
            weights: 优化后的权重
            
        Returns:
            包含信号和回测结果的字典
        """
        factor_df = self.load_factor_data(symbol, date)
        price_df = self.load_price_data(symbol, date)
        
        if factor_df.empty or price_df.empty:
            return {'success': False, 'message': '数据不可用'}
        
        normalized_factors = self.normalize_factors(factor_df)
        signals = self.generate_signals(
            normalized_factors,
            price_df,
            weights,
            buy_threshold=self.buy_threshold,
            sell_threshold=self.sell_threshold
        )
        
        stats = self.run_backtest(signals, price_df)
        
        # 转换信号为可序列化格式
        signal_list = []
        for idx, row in signals.iterrows():
            if row['signal'] != 'HOLD':
                signal_list.append({
                    'timestamp': row['timestamp'].isoformat() if hasattr(row['timestamp'], 'isoformat') else str(row['timestamp']),
                    'signal': row['signal'],
                    'score': row['score'],
                    'price': row['price']
                })
        
        return {
            'success': True,
            'symbol': symbol,
            'date': date,
            'weights': weights,
            'signals': signal_list,
            'stats': stats
        }
    
    def save_optimized_config(
        self,
        symbol: str,
        date: str,
        weights: Dict[str, float],
        stats: Dict[str, Any]
    ) -> str:
        """
        保存优化后的配置
        
        Args:
            symbol: 标的代码
            date: 日期
            weights: 优化后的权重
            stats: 回测统计
            
        Returns:
            配置文件路径
        """
        from pathlib import Path
        import json
        
        config = {
            'symbol': symbol,
            'date': date,
            'created_at': datetime.now().isoformat(),
            'weights': weights,
            'stats': {
                'total_trades': stats.get('total_trades', 0),
                'win_rate': stats.get('win_rate', 0),
                'total_return_pct': stats.get('total_return_pct', 0),
                'sharpe_ratio': stats.get('sharpe_ratio', 0),
                'max_drawdown_pct': stats.get('max_drawdown_pct', 0)
            }
        }
        
        # 保存到配置目录
        config_dir = Path(__file__).parent.parent.parent.parent / 'factor_configs'
        config_dir.mkdir(exist_ok=True)
        
        filename = f"{date}_{symbol.replace('.', '_')}_optimized.json"
        filepath = config_dir / filename
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        
        logger.info(f"优化配置已保存: {filepath}")
        
        return str(filepath)

