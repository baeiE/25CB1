#!/usr/bin/env python
# coding: utf-8
"""
组合回测器

使用多区间组合引擎进行历史回测
支持：
1. 单日/多日回测
2. 多标的轮动回测
3. 详细收益报告生成

作者: AI助手
日期: 2025-12-10
"""

import pandas as pd
import numpy as np
from typing import Optional, Dict, List, Tuple, Any
from dataclasses import dataclass, field
from datetime import datetime, timedelta, date
import json
import os
import logging

# 优先使用psycopg3
try:
    import psycopg
    USING_PSYCOPG3 = True
except ImportError:
    import psycopg2 as psycopg
    USING_PSYCOPG3 = False

try:
    from .composite_interval_engine import (
        CompositeIntervalEngine, CompositeEngineConfig,
        TradeAction, TradeDecision, Position
    )
    from .interval_signal import DEFAULT_INTERVAL_CONFIGS
except ImportError:
    from composite_interval_engine import (
        CompositeIntervalEngine, CompositeEngineConfig,
        TradeAction, TradeDecision, Position
    )
    from interval_signal import DEFAULT_INTERVAL_CONFIGS

logger = logging.getLogger(__name__)


@dataclass
class BacktestTrade:
    """回测交易记录"""
    symbol: str
    entry_time: pd.Timestamp
    entry_price: float
    exit_time: Optional[pd.Timestamp] = None
    exit_price: Optional[float] = None
    quantity: float = 0.0
    pnl: float = 0.0
    pnl_pct: float = 0.0
    hold_seconds: float = 0.0
    entry_reason: str = ""
    exit_reason: str = ""
    
    def to_dict(self) -> Dict:
        return {
            'symbol': self.symbol,
            'entry_time': str(self.entry_time),
            'entry_price': self.entry_price,
            'exit_time': str(self.exit_time) if self.exit_time else None,
            'exit_price': self.exit_price,
            'quantity': self.quantity,
            'pnl': self.pnl,
            'pnl_pct': self.pnl_pct,
            'hold_seconds': self.hold_seconds,
            'entry_reason': self.entry_reason,
            'exit_reason': self.exit_reason
        }


@dataclass
class BacktestResult:
    """回测结果"""
    start_date: date
    end_date: date
    initial_capital: float
    final_capital: float
    total_return: float
    annual_return: float
    max_drawdown: float
    win_rate: float
    trade_count: int
    avg_hold_time: float
    sharpe_ratio: float
    profit_factor: float
    trades: List[BacktestTrade] = field(default_factory=list)
    daily_returns: List[Dict] = field(default_factory=list)
    
    def to_dict(self) -> Dict:
        return {
            'start_date': str(self.start_date),
            'end_date': str(self.end_date),
            'initial_capital': self.initial_capital,
            'final_capital': self.final_capital,
            'total_return': self.total_return,
            'annual_return': self.annual_return,
            'max_drawdown': self.max_drawdown,
            'win_rate': self.win_rate,
            'trade_count': self.trade_count,
            'avg_hold_time': self.avg_hold_time,
            'sharpe_ratio': self.sharpe_ratio,
            'profit_factor': self.profit_factor,
            'trades': [t.to_dict() for t in self.trades],
            'daily_returns': self.daily_returns
        }


class CompositeBacktester:
    """
    组合回测器
    
    使用多区间组合引擎进行历史回测
    """
    
    def __init__(self, engine_config: Optional[CompositeEngineConfig] = None,
                 db_config: Optional[Dict] = None,
                 output_dir: str = 'reports/backtest'):
        """
        Args:
            engine_config: 引擎配置
            db_config: 数据库配置
            output_dir: 输出目录
        """
        self.engine_config = engine_config or CompositeEngineConfig()
        
        # 从配置文件加载数据库配置
        if db_config is None:
            try:
                import yaml
                config_path = os.path.join(os.path.dirname(__file__), '..', 'configs', 'module6_config.yaml')
                with open(config_path, 'r', encoding='utf-8') as f:
                    config = yaml.safe_load(f)
                db_cfg = config.get('database', {})
                # 转换dbname为database
                self.db_config = {
                    'host': db_cfg.get('host', 'localhost'),
                    'port': db_cfg.get('port', 5432),
                    'database': db_cfg.get('dbname', db_cfg.get('database', 'cbquant')),
                    'user': db_cfg.get('user', 'postgres'),
                    'password': db_cfg.get('password', 'Cz@123456')
                }
            except Exception as e:
                logger.warning(f"加载配置失败: {e}, 使用默认配置")
                self.db_config = {
                    'host': 'localhost',
                    'port': 5432,
                    'database': 'cbquant',
                    'user': 'postgres',
                    'password': 'Cz@123456'
                }
        else:
            self.db_config = db_config
        
        self.output_dir = output_dir
        
        os.makedirs(output_dir, exist_ok=True)
        
        # 创建引擎
        self.engine = CompositeIntervalEngine(
            config=self.engine_config,
            db_config=self.db_config
        )
    
    def _get_connection(self):
        """获取数据库连接"""
        host = self.db_config.get('host', 'localhost')
        port = self.db_config.get('port', 5432)
        dbname = self.db_config.get('database', self.db_config.get('dbname', 'trading_db'))
        user = self.db_config.get('user', 'postgres')
        password = self.db_config.get('password', 'postgres')
        
        dsn = f"host={host} port={port} dbname={dbname} user={user} password={password}"
        return psycopg.connect(dsn)
    
    def get_available_dates(self) -> List[date]:
        """获取可回测的日期列表"""
        try:
            conn = self._get_connection()
            cur = conn.cursor()
            cur.execute("""
                SELECT DISTINCT level1_date 
                FROM market_data 
                WHERE level3_type IN ('L1', 'L2')
                ORDER BY level1_date
            """)
            rows = cur.fetchall()
            cur.close()
            conn.close()
            
            return [row[0] if isinstance(row[0], date) else row[0].date() 
                    for row in rows]
        except Exception as e:
            logger.error(f"获取日期列表失败: {e}")
            return []
    
    def get_symbols_for_date(self, target_date: date) -> List[str]:
        """获取指定日期的标的列表"""
        try:
            conn = self._get_connection()
            cur = conn.cursor()
            cur.execute("""
                SELECT DISTINCT level2_symbol 
                FROM market_data 
                WHERE level1_date = %s AND level3_type IN ('L1', 'L2')
            """, (target_date,))
            rows = cur.fetchall()
            cur.close()
            conn.close()
            
            return [row[0] for row in rows]
        except Exception as e:
            logger.error(f"获取标的列表失败: {e}")
            return []
    
    def load_market_data(self, target_date: date, symbol: str) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """
        加载市场数据
        
        Returns:
            (l1_data, l2_data, l10_data)
        """
        try:
            conn = self._get_connection()
            
            # L1数据
            l1_query = """
                SELECT push_time as timestamp, latest_price, change_rate, 
                       turnover, volume
                FROM market_data
                WHERE level1_date = %s AND level2_symbol = %s AND level3_type = 'L1'
                ORDER BY push_time
            """
            l1_data = pd.read_sql(l1_query, conn, params=(target_date, symbol))
            
            # L2数据
            l2_query = """
                SELECT trade_time as timestamp, trade_price, trade_quantity
                FROM market_data
                WHERE level1_date = %s AND level2_symbol = %s AND level3_type = 'L2'
                ORDER BY trade_time
            """
            l2_data = pd.read_sql(l2_query, conn, params=(target_date, symbol))
            
            # L10数据
            l10_query = """
                SELECT m.push_time as timestamp, m.latest_price,
                       o.side, o.level5_position, o.price as order_price, o.quantity
                FROM market_data m
                JOIN order_book_detail o ON 
                    m.level1_date = o.level1_date AND
                    m.level2_symbol = o.level2_symbol AND
                    m.level3_type = o.level3_type AND
                    m.level4_seq = o.level4_seq
                WHERE m.level1_date = %s AND m.level2_symbol = %s AND m.level3_type = 'L10'
                ORDER BY m.push_time, o.level5_position
            """
            l10_raw = pd.read_sql(l10_query, conn, params=(target_date, symbol))
            
            conn.close()
            
            # 处理L10数据（转换为宽表）
            l10_data = self._process_l10_data(l10_raw)
            
            return l1_data, l2_data, l10_data
            
        except Exception as e:
            logger.error(f"加载市场数据失败: {e}")
            return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    
    def _process_l10_data(self, l10_raw: pd.DataFrame) -> pd.DataFrame:
        """处理L10原始数据为宽表格式"""
        if len(l10_raw) == 0:
            return pd.DataFrame()
        
        # 按时间戳分组
        result_rows = []
        
        for timestamp, group in l10_raw.groupby('timestamp'):
            row = {'timestamp': timestamp}
            
            if 'latest_price' in group.columns:
                row['latest_price'] = group['latest_price'].iloc[0]
            
            for _, item in group.iterrows():
                side = item.get('side', '')
                pos = item.get('level5_position', 0)
                
                if side == 'BID':
                    row[f'bid{pos}_price'] = item.get('order_price', 0)
                    row[f'bid{pos}_quantity'] = item.get('quantity', 0)
                elif side == 'ASK':
                    row[f'ask{pos}_price'] = item.get('order_price', 0)
                    row[f'ask{pos}_quantity'] = item.get('quantity', 0)
            
            result_rows.append(row)
        
        return pd.DataFrame(result_rows)
    
    def backtest_single_day(self, target_date: date, symbols: List[str],
                           initial_capital: float = 100000.0,
                           params: Optional[Dict] = None) -> BacktestResult:
        """
        单日回测
        
        Args:
            target_date: 回测日期
            symbols: 标的列表
            initial_capital: 初始资金
            params: 自定义参数
            
        Returns:
            BacktestResult
        """
        logger.info(f"开始单日回测: {target_date}, 标的数: {len(symbols)}")
        
        # 应用参数
        if params:
            self._apply_params(params)
        
        capital = initial_capital
        trades: List[BacktestTrade] = []
        current_trade: Optional[BacktestTrade] = None
        
        # 遍历每个标的
        for symbol in symbols:
            logger.info(f"  回测标的: {symbol}")
            
            # 加载数据
            l1_data, l2_data, l10_data = self.load_market_data(target_date, symbol)
            
            if len(l2_data) == 0 and len(l1_data) == 0:
                logger.warning(f"    无数据，跳过")
                continue
            
            # 使用L2或L1数据作为主时间轴
            main_data = l2_data if len(l2_data) > 0 else l1_data
            
            # 重置引擎
            self.engine.reset()
            
            # 遍历每个时间点
            for i in range(10, len(main_data)):
                timestamp = main_data['timestamp'].iloc[i]
                
                if pd.isna(timestamp):
                    continue
                
                # 截取到当前时间的数据
                l1_slice = l1_data[l1_data['timestamp'] <= timestamp] if len(l1_data) > 0 else None
                l2_slice = l2_data[l2_data['timestamp'] <= timestamp] if len(l2_data) > 0 else None
                l10_slice = l10_data[l10_data['timestamp'] <= timestamp] if len(l10_data) > 0 else None
                
                # 处理tick
                decision = self.engine.process_tick(
                    symbol=symbol,
                    timestamp=timestamp,
                    l1_data=l1_slice,
                    l2_data=l2_slice,
                    l10_data=l10_slice
                )
                
                # 执行交易
                if decision.action == TradeAction.BUY and current_trade is None:
                    # 买入
                    quantity = capital / decision.price
                    current_trade = BacktestTrade(
                        symbol=symbol,
                        entry_time=timestamp,
                        entry_price=decision.price,
                        quantity=quantity,
                        entry_reason=decision.reason
                    )
                    
                    # 更新引擎持仓
                    self.engine.position = Position(
                        symbol=symbol,
                        entry_price=decision.price,
                        entry_time=timestamp,
                        quantity=quantity,
                        peak_price=decision.price,
                        current_price=decision.price
                    )
                    
                elif decision.action == TradeAction.SELL and current_trade is not None:
                    # 卖出
                    current_trade.exit_time = timestamp
                    current_trade.exit_price = decision.price
                    current_trade.pnl_pct = (decision.price - current_trade.entry_price) / current_trade.entry_price
                    current_trade.pnl = capital * current_trade.pnl_pct
                    current_trade.hold_seconds = (timestamp - current_trade.entry_time).total_seconds()
                    current_trade.exit_reason = decision.reason
                    
                    trades.append(current_trade)
                    capital *= (1 + current_trade.pnl_pct)
                    
                    # 清空引擎持仓
                    self.engine.position = None
                    current_trade = None
            
            # 日内强制平仓
            if current_trade is not None:
                last_price = main_data.iloc[-1].get('trade_price') or main_data.iloc[-1].get('latest_price')
                last_time = main_data['timestamp'].iloc[-1]
                
                if last_price and last_price > 0:
                    current_trade.exit_time = last_time
                    current_trade.exit_price = float(last_price)
                    current_trade.pnl_pct = (last_price - current_trade.entry_price) / current_trade.entry_price
                    current_trade.pnl = capital * current_trade.pnl_pct
                    current_trade.hold_seconds = (last_time - current_trade.entry_time).total_seconds()
                    current_trade.exit_reason = "日内强制平仓"
                    
                    trades.append(current_trade)
                    capital *= (1 + current_trade.pnl_pct)
                    
                    self.engine.position = None
                    current_trade = None
        
        # 计算结果
        result = self._calculate_result(
            start_date=target_date,
            end_date=target_date,
            initial_capital=initial_capital,
            final_capital=capital,
            trades=trades
        )
        
        logger.info(f"单日回测完成: 收益率={result.total_return:.2%}, 交易数={result.trade_count}")
        
        return result
    
    def backtest_date_range(self, start_date: date, end_date: date,
                           initial_capital: float = 100000.0,
                           params: Optional[Dict] = None) -> BacktestResult:
        """
        多日回测
        
        Args:
            start_date: 开始日期
            end_date: 结束日期
            initial_capital: 初始资金
            params: 自定义参数
            
        Returns:
            BacktestResult
        """
        logger.info(f"开始多日回测: {start_date} ~ {end_date}")
        
        # 获取日期列表
        all_dates = self.get_available_dates()
        dates_in_range = [d for d in all_dates if start_date <= d <= end_date]
        
        if not dates_in_range:
            logger.warning("指定范围内无可回测日期")
            return BacktestResult(
                start_date=start_date,
                end_date=end_date,
                initial_capital=initial_capital,
                final_capital=initial_capital,
                total_return=0.0,
                annual_return=0.0,
                max_drawdown=0.0,
                win_rate=0.0,
                trade_count=0,
                avg_hold_time=0.0,
                sharpe_ratio=0.0,
                profit_factor=0.0
            )
        
        capital = initial_capital
        all_trades: List[BacktestTrade] = []
        daily_returns: List[Dict] = []
        
        for target_date in dates_in_range:
            # 获取当日标的
            symbols = self.get_symbols_for_date(target_date)
            
            if not symbols:
                continue
            
            # 单日回测
            day_result = self.backtest_single_day(
                target_date=target_date,
                symbols=symbols,
                initial_capital=capital,
                params=params
            )
            
            all_trades.extend(day_result.trades)
            
            daily_returns.append({
                'date': str(target_date),
                'return': day_result.total_return,
                'trade_count': day_result.trade_count,
                'capital': day_result.final_capital
            })
            
            capital = day_result.final_capital
        
        # 计算最终结果
        result = self._calculate_result(
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            final_capital=capital,
            trades=all_trades,
            daily_returns=daily_returns
        )
        
        # 保存报告
        self._save_report(result)
        
        return result
    
    def _apply_params(self, params: Dict):
        """应用参数到引擎"""
        if 'global_params' in params:
            gp = params['global_params']
            if 'min_buy_score' in gp:
                self.engine.config.min_buy_score = gp['min_buy_score']
            if 'min_buy_intervals' in gp:
                self.engine.config.min_buy_intervals = gp['min_buy_intervals']
            if 'stop_loss_pct' in gp:
                self.engine.config.stop_loss_pct = gp['stop_loss_pct']
            if 'trailing_stop_pct' in gp:
                self.engine.config.trailing_stop_pct = gp['trailing_stop_pct']
            if 'take_profit_pct' in gp:
                self.engine.config.take_profit_pct = gp['take_profit_pct']
            if 'pullback_threshold' in gp:
                self.engine.config.pullback_threshold = gp['pullback_threshold']
    
    def _calculate_result(self, start_date: date, end_date: date,
                         initial_capital: float, final_capital: float,
                         trades: List[BacktestTrade],
                         daily_returns: Optional[List[Dict]] = None) -> BacktestResult:
        """计算回测结果"""
        total_return = (final_capital - initial_capital) / initial_capital
        
        # 年化收益
        days = (end_date - start_date).days + 1
        annual_return = total_return * (252 / max(days, 1))
        
        # 胜率
        if trades:
            wins = sum(1 for t in trades if t.pnl_pct > 0)
            win_rate = wins / len(trades)
        else:
            win_rate = 0.0
        
        # 平均持仓时间
        if trades:
            avg_hold_time = np.mean([t.hold_seconds for t in trades])
        else:
            avg_hold_time = 0.0
        
        # 最大回撤
        if daily_returns:
            capitals = [initial_capital] + [d['capital'] for d in daily_returns]
            peaks = np.maximum.accumulate(capitals)
            drawdowns = (np.array(capitals) - peaks) / peaks
            max_drawdown = abs(min(drawdowns))
        else:
            max_drawdown = 0.0
        
        # 夏普比率
        if trades:
            returns = [t.pnl_pct for t in trades]
            if len(returns) > 1 and np.std(returns) > 0:
                sharpe_ratio = np.mean(returns) / np.std(returns) * np.sqrt(252)
            else:
                sharpe_ratio = 0.0
        else:
            sharpe_ratio = 0.0
        
        # 盈亏比
        if trades:
            profits = [t.pnl for t in trades if t.pnl > 0]
            losses = [abs(t.pnl) for t in trades if t.pnl < 0]
            profit_factor = sum(profits) / max(sum(losses), 1)
        else:
            profit_factor = 0.0
        
        return BacktestResult(
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            final_capital=final_capital,
            total_return=total_return,
            annual_return=annual_return,
            max_drawdown=max_drawdown,
            win_rate=win_rate,
            trade_count=len(trades),
            avg_hold_time=avg_hold_time,
            sharpe_ratio=sharpe_ratio,
            profit_factor=profit_factor,
            trades=trades,
            daily_returns=daily_returns or []
        )
    
    def _save_report(self, result: BacktestResult):
        """保存回测报告"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        # JSON报告
        json_path = os.path.join(
            self.output_dir,
            f'backtest_{result.start_date}_{result.end_date}_{timestamp}.json'
        )
        
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(result.to_dict(), f, indent=2, ensure_ascii=False, default=str)
        
        # HTML报告
        html_path = os.path.join(
            self.output_dir,
            f'backtest_{result.start_date}_{result.end_date}_{timestamp}.html'
        )
        
        html_content = self._generate_html_report(result)
        with open(html_path, 'w', encoding='utf-8') as f:
            f.write(html_content)
        
        logger.info(f"报告已保存: {json_path}")
        logger.info(f"HTML报告: {html_path}")
    
    def _generate_html_report(self, result: BacktestResult) -> str:
        """生成HTML报告"""
        html = f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>多区间组合回测报告</title>
    <style>
        body {{ font-family: 'Microsoft YaHei', sans-serif; margin: 20px; background: #f5f5f5; }}
        .container {{ max-width: 1200px; margin: 0 auto; background: white; padding: 20px; border-radius: 8px; }}
        h1 {{ color: #333; border-bottom: 2px solid #4CAF50; padding-bottom: 10px; }}
        h2 {{ color: #666; margin-top: 30px; }}
        .metrics {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 15px; margin: 20px 0; }}
        .metric {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; 
                   padding: 15px; border-radius: 8px; text-align: center; }}
        .metric.positive {{ background: linear-gradient(135deg, #11998e 0%, #38ef7d 100%); }}
        .metric.negative {{ background: linear-gradient(135deg, #eb3349 0%, #f45c43 100%); }}
        .metric-value {{ font-size: 24px; font-weight: bold; }}
        .metric-label {{ font-size: 12px; opacity: 0.9; }}
        table {{ width: 100%; border-collapse: collapse; margin: 15px 0; }}
        th, td {{ border: 1px solid #ddd; padding: 10px; text-align: left; }}
        th {{ background: #4CAF50; color: white; }}
        tr:nth-child(even) {{ background: #f9f9f9; }}
        .positive {{ color: #11998e; }}
        .negative {{ color: #eb3349; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>多区间组合交易回测报告</h1>
        
        <h2>概览</h2>
        <div class="metrics">
            <div class="metric {'positive' if result.total_return > 0 else 'negative'}">
                <div class="metric-value">{result.total_return:.2%}</div>
                <div class="metric-label">总收益率</div>
            </div>
            <div class="metric">
                <div class="metric-value">{result.win_rate:.1%}</div>
                <div class="metric-label">胜率</div>
            </div>
            <div class="metric">
                <div class="metric-value">{result.trade_count}</div>
                <div class="metric-label">交易次数</div>
            </div>
            <div class="metric negative">
                <div class="metric-value">{result.max_drawdown:.2%}</div>
                <div class="metric-label">最大回撤</div>
            </div>
        </div>
        
        <div class="metrics">
            <div class="metric">
                <div class="metric-value">{result.sharpe_ratio:.2f}</div>
                <div class="metric-label">夏普比率</div>
            </div>
            <div class="metric">
                <div class="metric-value">{result.profit_factor:.2f}</div>
                <div class="metric-label">盈亏比</div>
            </div>
            <div class="metric">
                <div class="metric-value">{result.avg_hold_time/60:.1f}分</div>
                <div class="metric-label">平均持仓</div>
            </div>
            <div class="metric">
                <div class="metric-value">${result.final_capital:,.0f}</div>
                <div class="metric-label">最终资金</div>
            </div>
        </div>
        
        <h2>基本信息</h2>
        <table>
            <tr><td>回测区间</td><td>{result.start_date} ~ {result.end_date}</td></tr>
            <tr><td>初始资金</td><td>${result.initial_capital:,.2f}</td></tr>
            <tr><td>最终资金</td><td>${result.final_capital:,.2f}</td></tr>
            <tr><td>年化收益</td><td>{result.annual_return:.2%}</td></tr>
        </table>
        
        <h2>交易记录</h2>
        <table>
            <tr>
                <th>标的</th>
                <th>买入时间</th>
                <th>买入价</th>
                <th>卖出时间</th>
                <th>卖出价</th>
                <th>收益</th>
                <th>持仓时间</th>
                <th>原因</th>
            </tr>
"""
        
        for trade in result.trades[:50]:  # 限制显示数量
            pnl_class = 'positive' if trade.pnl_pct > 0 else 'negative'
            html += f"""
            <tr>
                <td>{trade.symbol}</td>
                <td>{trade.entry_time}</td>
                <td>{trade.entry_price:.3f}</td>
                <td>{trade.exit_time}</td>
                <td>{trade.exit_price:.3f if trade.exit_price else '-'}</td>
                <td class="{pnl_class}">{trade.pnl_pct:.2%}</td>
                <td>{trade.hold_seconds/60:.1f}分</td>
                <td>{trade.exit_reason[:30]}</td>
            </tr>
"""
        
        html += """
        </table>
        
        <p style="color: #999; font-size: 12px; margin-top: 30px;">
            生成时间: """ + datetime.now().strftime('%Y-%m-%d %H:%M:%S') + """
        </p>
    </div>
</body>
</html>
"""
        return html


def run_backtest(params: Optional[Dict] = None,
                start_date: Optional[date] = None,
                end_date: Optional[date] = None) -> Dict:
    """
    便捷回测函数
    
    用于参数优化器调用
    """
    backtester = CompositeBacktester()
    
    if start_date is None:
        dates = backtester.get_available_dates()
        if dates:
            start_date = dates[-1]
            end_date = dates[-1]
        else:
            return {'total_return': 0.0, 'win_rate': 0.0, 'trade_count': 0}
    
    if end_date is None:
        end_date = start_date
    
    result = backtester.backtest_date_range(
        start_date=start_date,
        end_date=end_date,
        params=params
    )
    
    return {
        'total_return': result.total_return,
        'win_rate': result.win_rate,
        'trade_count': result.trade_count,
        'max_drawdown': result.max_drawdown,
        'sharpe_ratio': result.sharpe_ratio,
        'profit_factor': result.profit_factor
    }


if __name__ == '__main__':
    print("组合回测器测试")
    
    # 创建回测器
    backtester = CompositeBacktester()
    
    # 获取可用日期
    dates = backtester.get_available_dates()
    print(f"可用日期: {len(dates)} 天")
    
    if dates:
        print(f"最早: {dates[0]}, 最晚: {dates[-1]}")
        
        # 测试单日回测
        target_date = dates[-1]
        symbols = backtester.get_symbols_for_date(target_date)
        print(f"\n{target_date} 标的数: {len(symbols)}")
        
        if symbols:
            result = backtester.backtest_single_day(
                target_date=target_date,
                symbols=symbols[:5],  # 限制标的数量
                initial_capital=100000.0
            )
            
            print(f"\n回测结果:")
            print(f"  总收益: {result.total_return:.2%}")
            print(f"  胜率: {result.win_rate:.1%}")
            print(f"  交易数: {result.trade_count}")
            print(f"  最大回撤: {result.max_drawdown:.2%}")
    
    print("\n测试完成!")

