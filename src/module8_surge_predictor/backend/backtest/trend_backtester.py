#!/usr/bin/env python
# coding: utf-8
"""
多周期趋势策略回测器
基于HierarchicalTrendStrategy进行回测
"""
import pandas as pd
import numpy as np
from datetime import datetime, date, timedelta, time
from typing import Dict, List, Optional, Tuple
import logging
import json
import os

from .surge_backtester import SurgeBacktester
from ..strategies.hierarchical_trend_strategy import HierarchicalTrendStrategy, SignalType, Trade

logger = logging.getLogger(__name__)


class TrendBacktester(SurgeBacktester):
    """
    多周期趋势策略回测器

    扩展SurgeBacktester，支持层级趋势策略
    """

    def __init__(self, config: dict):
        """
        Args:
            config: 回测配置
        """
        # 调用父类初始化
        super().__init__(config)

        # 趋势策略特有配置
        trend_config = config.get('trend_strategy', {})

        # 初始化层级趋势策略
        self.trend_strategy = HierarchicalTrendStrategy(trend_config)

        # 回测参数
        self.min_data_points = trend_config.get('min_data_points', 100)  # 最少数据点
        self.signal_window_minutes = trend_config.get('signal_window_minutes', 15)  # 信号窗口(分钟)

        logger.info("趋势策略回测器初始化完成")
        logger.info(f"  最小数据点: {self.min_data_points}")
        logger.info(f"  信号窗口: {self.signal_window_minutes}分钟")

    def run_trend_backtest(
        self,
        symbols: List[str],
        start_date: date,
        end_date: date,
        db_manager
    ) -> Dict:
        """
        运行趋势策略回测

        Args:
            symbols: 标的列表
            start_date: 开始日期
            end_date: 结束日期
            db_manager: 数据库管理器

        Returns:
            dict: 回测结果
        """
        logger.info("=" * 80)
        logger.info("开始趋势策略回测")
        logger.info("=" * 80)

        # 重置策略状态
        self.trend_strategy.reset()

        all_daily_results = []
        all_signals = []

        current_date = start_date
        while current_date <= end_date:
            # 跳过周末
            if current_date.weekday() >= 5:
                current_date += timedelta(days=1)
                continue

            logger.info(f"\n回测日期: {current_date}")

            for symbol in symbols:
                try:
                    day_result = self._backtest_symbol_day(
                        symbol=symbol,
                        trade_date=current_date,
                        db_manager=db_manager
                    )

                    if day_result:
                        all_daily_results.append(day_result)
                        all_signals.extend(day_result.get('signals', []))
                        logger.info(f"  {symbol}: 交易{day_result.get('trades_count', 0)}次, "
                                  f"PnL={day_result.get('pnl_pct', 0)*100:.2f}%")

                except Exception as e:
                    logger.error(f"  {symbol} 回测失败: {e}")
                    continue

            current_date += timedelta(days=1)

        # 汇总结果
        summary = self._aggregate_trend_results(all_daily_results, all_signals)

        logger.info("=" * 80)
        logger.info("趋势策略回测完成")
        logger.info(f"  总交易日: {summary['total_days']}")
        logger.info(f"  总交易次数: {summary['total_trades']}")
        logger.info(f"  胜率: {summary['win_rate']*100:.1f}%")
        logger.info(f"  总收益率: {summary['total_return']*100:.2f}%")
        logger.info(f"  夏普比率: {summary['sharpe_ratio']:.2f}")
        logger.info("=" * 80)

        return {
            'summary': summary,
            'daily_results': all_daily_results,
            'signals': all_signals,
            'strategy_performance': self.trend_strategy.get_performance_summary()
        }

    def _backtest_symbol_day(
        self,
        symbol: str,
        trade_date: date,
        db_manager
    ) -> Optional[Dict]:
        """
        回测单个标的的单日数据

        Args:
            symbol: 标的代码
            trade_date: 交易日期
            db_manager: 数据库管理器

        Returns:
            dict: 当日回测结果
        """
        # 获取当日L1数据
        price_data = self._get_intraday_price_data(symbol, trade_date, db_manager)
        if price_data is None:
            logger.debug(f"  {symbol}: 无当日数据")
            return None

        if price_data is None or len(price_data) < self.min_data_points:
            logger.debug(f"  {symbol}: 数据不足({len(price_data) if price_data else 0} < {self.min_data_points})")
            return None

        # 初始化当日状态
        day_signals = []
        day_trades = []
        day_start_equity = self.cash

        logger.debug(f"  {symbol}: 处理{len(price_data)}个数据点")

        # 遍历每个时间点
        for idx in range(len(price_data)):
            current_row = price_data.iloc[idx]
            current_time = current_row['timestamp']
            current_price = current_row['price']

            # 生成策略信号
            try:
                signal = self.trend_strategy.generate_signal(
                    symbol=symbol,
                    price_data=price_data,
                    current_idx=idx,
                    current_price=current_price,
                    current_time=current_time
                )

                day_signals.append({
                    'timestamp': current_time,
                    'symbol': symbol,
                    'signal_type': signal.signal_type.value,
                    'score': signal.score,
                    'confidence': signal.confidence,
                    'price': current_price,
                    'reason': signal.reason
                })

                # 执行交易
                trade = self._execute_trend_trade(
                    symbol=symbol,
                    signal=signal,
                    current_price=current_price,
                    current_time=current_time
                )

                if trade:
                    day_trades.append(trade.to_dict())

            except Exception as e:
                logger.warning(f"    信号生成失败: {e}")
                continue

        # 计算当日盈亏
        day_end_equity = self._calculate_current_equity(price_data, len(price_data)-1)
        day_pnl_pct = (day_end_equity - day_start_equity) / day_start_equity if day_start_equity > 0 else 0

        return {
            'symbol': symbol,
            'trade_date': trade_date,
            'signals_count': len(day_signals),
            'trades_count': len(day_trades),
            'pnl_pct': day_pnl_pct,
            'start_equity': day_start_equity,
            'end_equity': day_end_equity,
            'signals': day_signals,
            'trades': day_trades
        }

    def _get_intraday_price_data(self, symbol: str, trade_date: date, db_manager) -> Optional[pd.DataFrame]:
        """
        获取日内价格数据

        Args:
            symbol: 标的代码
            trade_date: 交易日期
            db_manager: 数据库管理器

        Returns:
            DataFrame: 价格数据，包含timestamp和price列
        """
        try:
            # 查询L1数据
            query = """
                SELECT timestamp, price
                FROM market_data_l1
                WHERE symbol = %s
                  AND DATE(timestamp) = %s
                  AND timestamp >= %s
                  AND timestamp <= %s
                ORDER BY timestamp
            """

            start_time = datetime.combine(trade_date, time(9, 30))
            end_time = datetime.combine(trade_date, time(15, 0))

            data = db_manager.fetch_query(query, (symbol, trade_date, start_time, end_time))

            if not data:
                return None

            df = pd.DataFrame(data, columns=['timestamp', 'price'])
            df['timestamp'] = pd.to_datetime(df['timestamp'])
            df = df.sort_values('timestamp').reset_index(drop=True)

            return df

        except Exception as e:
            logger.error(f"获取价格数据失败: {e}")
            return None

    def _execute_trend_trade(
        self,
        symbol: str,
        signal,
        current_price: float,
        current_time: datetime
    ) -> Optional[Trade]:
        """
        执行趋势策略交易

        Args:
            symbol: 标的代码
            signal: 策略信号
            current_price: 当前价格
            current_time: 当前时间

        Returns:
            Trade: 交易记录
        """
        # 检查是否有持仓
        has_position = symbol in self.positions

        if has_position:
            # 持仓状态：检查卖出信号
            if self.trend_strategy.should_sell(signal):
                return self.trend_strategy.execute_sell(
                    symbol=symbol,
                    signal=signal,
                    current_price=current_price,
                    current_time=current_time
                )
            else:
                # 更新持仓盈亏
                if symbol in self.positions:
                    position = self.positions[symbol]
                    position.update(current_price, current_time)
                return None
        else:
            # 无持仓状态：检查买入信号
            if self.trend_strategy.should_buy(signal):
                available_capital = self.cash
                return self.trend_strategy.execute_buy(
                    symbol=symbol,
                    signal=signal,
                    available_capital=available_capital,
                    current_price=current_price,
                    current_time=current_time
                )

        return None

    def _calculate_current_equity(self, price_data: pd.DataFrame, current_idx: int) -> float:
        """
        计算当前权益

        Args:
            price_data: 价格数据
            current_idx: 当前索引

        Returns:
            float: 当前权益
        """
        equity = self.cash

        # 使用最新价格计算持仓价值
        if current_idx >= 0 and current_idx < len(price_data):
            current_price = price_data.iloc[current_idx]['price']

            for symbol, pos in self.positions.items():
                equity += pos['quantity'] * current_price

        return equity

    def _aggregate_trend_results(self, daily_results: List[Dict], all_signals: List[Dict]) -> Dict:
        """
        汇总趋势策略回测结果

        Args:
            daily_results: 每日结果列表
            all_signals: 所有信号列表

        Returns:
            dict: 汇总指标
        """
        if not daily_results:
            return self._empty_trend_summary()

        df = pd.DataFrame(daily_results)

        # 基本统计
        total_days = len(df)
        total_trades = df['trades_count'].sum()

        # 收益统计
        daily_returns = df['pnl_pct'].dropna()
        if len(daily_returns) > 0:
            total_return = (1 + daily_returns).prod() - 1
            avg_daily_return = daily_returns.mean()
            std_daily_return = daily_returns.std()
            sharpe_ratio = (avg_daily_return / std_daily_return * np.sqrt(252)) if std_daily_return > 0 else 0

            # 最大回撤
            cumulative_returns = (1 + daily_returns).cumprod()
            running_max = cumulative_returns.expanding().max()
            drawdown = (cumulative_returns - running_max) / running_max
            max_drawdown = drawdown.min()

            # 胜率
            winning_days = (daily_returns > 0).sum()
            win_rate = winning_days / len(daily_returns) if len(daily_returns) > 0 else 0
        else:
            total_return = 0
            sharpe_ratio = 0
            max_drawdown = 0
            win_rate = 0

        # 信号统计
        signal_stats = self._analyze_signals(all_signals)

        return {
            'total_days': total_days,
            'total_trades': int(total_trades),
            'total_return': float(total_return),
            'sharpe_ratio': float(sharpe_ratio),
            'max_drawdown': float(max_drawdown),
            'win_rate': float(win_rate),
            'avg_daily_return': float(avg_daily_return) if len(daily_returns) > 0 else 0,
            'std_daily_return': float(std_daily_return) if len(daily_returns) > 0 else 0,
            'best_day': float(daily_returns.max()) if len(daily_returns) > 0 else 0,
            'worst_day': float(daily_returns.min()) if len(daily_returns) > 0 else 0,
            'signal_stats': signal_stats
        }

    def _analyze_signals(self, signals: List[Dict]) -> Dict:
        """
        分析信号统计

        Args:
            signals: 信号列表

        Returns:
            dict: 信号统计
        """
        if not signals:
            return {}

        df_signals = pd.DataFrame(signals)

        # 按信号类型统计
        signal_counts = df_signals['signal_type'].value_counts().to_dict()

        # 信号置信度分析
        confidence_stats = df_signals.groupby('signal_type')['confidence'].agg([
            'mean', 'std', 'min', 'max', 'count'
        ]).to_dict()

        return {
            'signal_counts': signal_counts,
            'confidence_stats': confidence_stats,
            'total_signals': len(signals)
        }

    def _empty_trend_summary(self) -> Dict:
        """空汇总结果"""
        return {
            'total_days': 0,
            'total_trades': 0,
            'total_return': 0,
            'sharpe_ratio': 0,
            'max_drawdown': 0,
            'win_rate': 0,
            'avg_daily_return': 0,
            'std_daily_return': 0,
            'best_day': 0,
            'worst_day': 0,
            'signal_stats': {}
        }

    def save_results(self, results: Dict, output_file: str):
        """
        保存回测结果到文件

        Args:
            results: 回测结果
            output_file: 输出文件路径
        """
        # 创建输出目录
        output_dir = os.path.dirname(output_file)
        os.makedirs(output_dir, exist_ok=True)

        # 准备保存的数据
        save_data = {
            'summary': results['summary'],
            'strategy_performance': results.get('strategy_performance', {}),
            'timestamp': datetime.now().isoformat(),
            'config': {
                'initial_capital': self.initial_capital,
                'max_position_pct': self.max_position_pct,
                'commission_rate': self.commission_rate,
                'slippage': self.slippage
            }
        }

        # 保存为JSON
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(save_data, f, indent=2, ensure_ascii=False, default=str)

        logger.info(f"回测结果已保存到: {output_file}")

    def load_results(self, input_file: str) -> Dict:
        """
        从文件加载回测结果

        Args:
            input_file: 输入文件路径

        Returns:
            dict: 回测结果
        """
        if not os.path.exists(input_file):
            raise FileNotFoundError(f"文件不存在: {input_file}")

        with open(input_file, 'r', encoding='utf-8') as f:
            data = json.load(f)

        return data