#!/usr/bin/env python
# coding: utf-8
"""
历史回测引擎
基于历史 Module8 信号生成模拟交易数据
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Callable
import logging
import uuid

logger = logging.getLogger(__name__)


class HistoricalBacktester:
    """历史回测引擎"""
    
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
        self.initial_capital = config.get('trading', {}).get('simulation', {}).get('initial_capital', 1000000)
        self.commission_rate = config.get('trading', {}).get('simulation', {}).get('commission_rate', 0.0003)
        self.slippage = config.get('trading', {}).get('simulation', {}).get('slippage', 0.0001)
        
        # 回测状态
        self.session_id = None
        self.cash = self.initial_capital
        self.positions = {}  # {symbol: {quantity, avg_price, entry_time, ...}}
        self.trades = []
        self.equity_curve = []
        
        # 价格缓存（避免重复查询）
        self._price_cache = {}
        
    def run_backtest(self, 
                     start_date: str,
                     end_date: str,
                     min_score: float = 70,
                     signal_type: Optional[str] = None,
                     max_positions: int = 5,
                     symbol: Optional[str] = None,
                     progress_callback: Optional[Callable[[int, str], None]] = None) -> Dict[str, Any]:
        """
        运行历史回测
        
        Args:
            start_date: 开始日期 YYYY-MM-DD
            end_date: 结束日期 YYYY-MM-DD
            min_score: 最低综合得分
            signal_type: 信号类型过滤（None表示全部）
            max_positions: 最大持仓数
            symbol: 标的代码（None表示所有标的）
            progress_callback: 进度回调函数 (progress, message)
            
        Returns:
            dict: 回测结果
        """
        try:
            # 确保参数不被修改
            _start_date = str(start_date).strip()
            _end_date = str(end_date).strip()
            
            # 调试日志：记录接收到的参数
            logger.info(f"HistoricalBacktester.run_backtest 接收参数:")
            logger.info(f"  start_date: '{_start_date}' (type: {type(_start_date)})")
            logger.info(f"  end_date: '{_end_date}' (type: {type(_end_date)})")
            logger.info(f"  min_score: {min_score}")
            logger.info(f"  signal_type: {signal_type}")
            logger.info(f"  max_positions: {max_positions}")
            
            logger.info(f"开始历史回测: {_start_date} 至 {_end_date}")
            
            if progress_callback:
                logger.info(f"调用进度回调: 10% - 正在初始化回测...")
                try:
                    progress_callback(10, '正在初始化回测...')
                    logger.info(f"进度回调调用成功")
                except Exception as e:
                    logger.error(f"进度回调调用失败: {e}")
                    import traceback
                    traceback.print_exc()
            else:
                logger.warning("progress_callback 为 None，无法更新进度")
            
            # 创建会话ID
            self.session_id = f"backtest_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
            
            # 重置状态
            self.cash = self.initial_capital
            self.positions = {}
            self.trades = []
            self.equity_curve = []
            
            if progress_callback:
                progress_callback(20, '正在获取历史信号数据...')
            
            # 获取历史信号（使用局部变量确保不被修改，传入进度回调）
            signals_df = self._fetch_historical_signals(
                _start_date, 
                _end_date, 
                min_score, 
                signal_type,
                symbol,  # 传入symbol参数
                progress_callback  # 传入进度回调，让查询过程也能更新进度
            )
            
            if progress_callback:
                progress_callback(25, f'已获取 {len(signals_df)} 条历史信号，正在验证...')
            
            if signals_df.empty:
                logger.warning("未找到符合条件的历史信号")
                
                # 调试日志：记录查询参数（使用局部变量）
                logger.info(f"查询历史信号 - start_date: '{_start_date}', end_date: '{_end_date}', min_score: {min_score}")
                
                # 获取数据库统计信息以提供更有用的反馈
                stats = self._get_database_stats()
                
                # 构建详细的错误消息（使用局部变量确保正确）
                error_msg = f"未找到 {_start_date} 至 {_end_date} 期间的历史信号数据。\n\n"
                
                if stats['total_signals'] == 0:
                    error_msg += "数据库中没有任何历史信号记录。\n\n"
                    error_msg += "建议：\n"
                    error_msg += "1. 运行批量处理脚本生成历史信号：\n"
                    error_msg += "   cd src/module8_surge_predictor\n"
                    error_msg += "   python generate_historical_signals.py --days 30\n"
                    error_msg += "2. 或启动 Module8 实时打分系统积累新数据"
                else:
                    error_msg += f"数据库统计：\n"
                    error_msg += f"  - 总信号数：{stats['total_signals']} 条\n"
                    error_msg += f"  - 时间范围：{stats['min_date']} 至 {stats['max_date']}\n"
                    error_msg += f"  - 标的数量：{stats['symbols_count']} 个\n"
                    if stats['avg_score']:
                        error_msg += f"  - 平均得分：{stats['avg_score']:.2f}\n"
                    error_msg += f"\n您的查询条件：\n"
                    error_msg += f"  - 日期范围：{_start_date} 至 {_end_date}\n"
                    error_msg += f"  - 最低得分：{min_score}\n"
                    if signal_type:
                        error_msg += f"  - 信号类型：{signal_type}\n"
                    error_msg += f"\n建议：\n"
                    error_msg += f"1. 调整回测日期范围至 {stats['min_date']} ~ {stats['max_date']}\n"
                    error_msg += f"2. 降低最低得分要求（当前：{min_score}）\n"
                    if signal_type:
                        error_msg += f"3. 移除信号类型过滤\n"
                
                return {
                    'success': False,
                    'message': error_msg,
                    'session_id': self.session_id,
                    'stats': stats
                }
            
            logger.info(f"获取到 {len(signals_df)} 条历史信号")
            
            if progress_callback:
                progress_callback(30, f'已获取 {len(signals_df)} 条历史信号，开始处理...')
            
            # 按时间排序
            signals_df = signals_df.sort_values('timestamp')
            
            # 逐条处理信号
            total_signals = len(signals_df)
            processed = 0
            for idx, signal in signals_df.iterrows():
                self._process_signal(signal, max_positions)
                processed += 1
                if progress_callback and total_signals > 0:
                    progress = 30 + int((processed / total_signals) * 50)
                    progress_callback(progress, f'正在处理信号 {processed}/{total_signals}...')
            
            if progress_callback:
                progress_callback(85, '正在平仓所有持仓...')
            
            # 平仓所有持仓（回测结束）
            self._close_all_positions(end_date)
            
            if progress_callback:
                progress_callback(90, '正在保存回测结果...')
            
            # 保存回测结果到数据库
            self._save_backtest_results()
            
            if progress_callback:
                progress_callback(95, '正在计算统计指标...')
            
            # 计算统计指标
            stats = self._calculate_stats()
            
            logger.info(f"回测完成: 总收益={stats['total_pnl']:.2f}, 收益率={stats['total_return_pct']:.2%}")
            
            return {
                'success': True,
                'session_id': self.session_id,
                'stats': stats,
                'trades_count': len(self.trades),
                'signals_count': len(signals_df)
            }
            
        except Exception as e:
            logger.error(f"回测失败: {e}")
            import traceback
            traceback.print_exc()
            return {
                'success': False,
                'message': str(e),
                'session_id': self.session_id
            }
    
    def _fetch_historical_signals(self, 
                                  start_date: str,
                                  end_date: str,
                                  min_score: float,
                                  signal_type: Optional[str],
                                  symbol: Optional[str] = None,
                                  progress_callback: Optional[Callable[[int, str], None]] = None,
                                  custom_weights: Optional[Dict[str, float]] = None) -> pd.DataFrame:
        """
        从数据库获取历史信号
        
        Args:
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)
            min_score: 最低得分
            signal_type: 信号类型
            
        Returns:
            DataFrame: 历史信号
        """
        import time
        import psycopg2
        from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
        
        # 创建独立连接（避免全局连接冲突）
        query_conn = None
        
        try:
            # 调试日志：记录接收到的参数
            logger.info(f"[查询历史信号] 接收参数:")
            logger.info(f"  start_date: {start_date} (type: {type(start_date)})")
            logger.info(f"  end_date: {end_date} (type: {type(end_date)})")
            logger.info(f"  min_score: {min_score}")
            logger.info(f"  signal_type: {signal_type}")
            
            # 转换日期格式，确保结束日期包含当天的所有时间
            start_datetime_obj = pd.to_datetime(start_date)
            end_datetime_obj = pd.to_datetime(end_date) + pd.Timedelta(days=1)
            start_datetime_str = start_datetime_obj.strftime('%Y-%m-%d 00:00:00')
            end_datetime_str = end_datetime_obj.strftime('%Y-%m-%d 00:00:00')
            
            logger.info(f"[查询历史信号] 转换后的日期时间:")
            logger.info(f"  start_datetime: {start_datetime_str}")
            logger.info(f"  end_datetime: {end_datetime_str}")
            
            # 更新进度：开始连接数据库
            if progress_callback:
                try:
                    progress_callback(21, '正在连接数据库...')
                except Exception as e:
                    logger.error(f"进度回调失败: {e}")
            
            # 创建独立数据库连接（避免全局连接冲突）
            db_config = self.db.config
            
            # 处理不同的配置格式
            if isinstance(db_config, dict):
                # 直接配置字典
                host = db_config.get('host', 'localhost')
                port = db_config.get('port', 5432)
                dbname = db_config.get('dbname') or db_config.get('database', 'trading_db')
                user = db_config.get('user', 'postgres')
                password = db_config.get('password', 'postgres')
            else:
                # 默认值
                host = 'localhost'
                port = 5432
                dbname = 'trading_db'
                user = 'postgres'
                password = 'postgres'
            
            query_conn = psycopg2.connect(
                host=host,
                port=port,
                dbname=dbname,
                user=user,
                password=password,
                connect_timeout=10  # 连接超时10秒
            )
            logger.info("[查询历史信号] 独立数据库连接已创建")
            
            # 数据完整性检查：查询前先检查数据是否存在
            if progress_callback:
                try:
                    progress_callback(21, '正在检查数据完整性...')
                except Exception as e:
                    logger.error(f"进度回调失败: {e}")
            
            check_cursor = query_conn.cursor()
            check_cursor.execute("""
                SELECT COUNT(*) 
                FROM surge_predictions
                WHERE timestamp >= %s
                  AND timestamp < %s
                  AND composite_score >= %s
            """, (start_datetime_str, end_datetime_str, min_score))
            
            data_count = check_cursor.fetchone()[0]
            check_cursor.close()
            
            logger.info(f"[查询历史信号] 数据完整性检查: 找到 {data_count} 条符合条件的记录")
            
            if data_count == 0:
                logger.warning(f"[查询历史信号] 未找到符合条件的数据")
                if progress_callback:
                    try:
                        progress_callback(22, f'未找到 {start_date} 至 {end_date} 的数据')
                    except Exception as e:
                        logger.error(f"进度回调失败: {e}")
                return pd.DataFrame()
            
            # 构建查询SQL
            type_filter = ""
            if signal_type:
                type_filter = f"AND signal_type = '{signal_type}'"
            
            symbol_filter = ""
            if symbol:
                symbol_filter = f"AND symbol = '{symbol}'"
            
            # 如果提供了自定义权重，需要重新计算得分
            if custom_weights:
                # 查询原始数据（包括因子数据），然后重新计算得分
                query_sql = f"""
                    SELECT 
                        sp.symbol,
                        sp.timestamp,
                        sp.signal_type,
                        sp.signal_strength,
                        sp.prob_surge,
                        sp.prob_end,
                        sp.current_price,
                        sp.composite_score as original_score,
                        sp.predicted_label,
                        sp.score_breakdown
                    FROM surge_predictions sp
                    WHERE sp.timestamp >= %s
                      AND sp.timestamp < %s
                      {type_filter}
                      {symbol_filter}
                    ORDER BY sp.timestamp ASC
                """
            else:
                # 使用原始查询
                query_sql = f"""
                    SELECT 
                        symbol,
                        timestamp,
                        signal_type,
                        signal_strength,
                        prob_surge,
                        prob_end,
                        current_price,
                        composite_score,
                        predicted_label
                    FROM surge_predictions
                    WHERE timestamp >= %s
                      AND timestamp < %s
                      AND composite_score >= %s
                      {type_filter}
                      {symbol_filter}
                    ORDER BY timestamp ASC, composite_score DESC
                """
            
            logger.info(f"[查询历史信号] 执行SQL查询")
            logger.info(f"  参数: start={start_datetime_str}, end={end_datetime_str}, min_score={min_score}")
            logger.info(f"  预期结果数: {data_count}")
            
            # 更新进度：执行查询
            if progress_callback:
                try:
                    progress_callback(22, f'正在执行数据库查询（预计 {data_count} 条）...')
                except Exception as e:
                    logger.error(f"进度回调失败: {e}")
            
            query_start_time = time.time()
            query_timeout = 60  # 查询超时60秒
            
            def execute_query():
                """在单独线程中执行查询"""
                query_cursor = None
                try:
                    # 在同一连接和cursor上设置timeout（不提前关闭cursor）
                    query_cursor = query_conn.cursor()
                    query_cursor.execute("SET statement_timeout = '60s'")
                    logger.debug("[查询历史信号] statement_timeout已设置为60秒")
                    
                    # 执行查询（使用日期时间范围参数）
                    # 注意：pd.read_sql()不支持timeout参数，超时由ThreadPoolExecutor和PostgreSQL statement_timeout控制
                    df = pd.read_sql(
                        query_sql,
                        query_conn,
                        params=(start_datetime_str, end_datetime_str, min_score)
                    )
                    
                    if query_cursor:
                        query_cursor.close()
                    
                    return df
                except Exception as e:
                    logger.error(f"[查询历史信号] 查询执行异常: {e}")
                    import traceback
                    traceback.print_exc()
                    if query_cursor:
                        query_cursor.close()
                    raise
            
            # 使用线程池执行查询，带超时控制
            df = None
            query_error = None
            try:
                with ThreadPoolExecutor(max_workers=1) as executor:
                    future = executor.submit(execute_query)
                    try:
                        df = future.result(timeout=query_timeout)
                    except FutureTimeoutError:
                        query_time = time.time() - query_start_time
                        logger.error(f"[查询历史信号] 数据库查询超时（{query_timeout}秒），实际耗时: {query_time:.2f}秒")
                        if progress_callback:
                            try:
                                progress_callback(22, f'数据库查询超时（{query_timeout}秒），请检查数据量或优化查询')
                            except Exception as e:
                                logger.error(f"进度回调失败: {e}")
                        return pd.DataFrame()
                    except Exception as e:
                        query_error = e
                        query_time = time.time() - query_start_time
                        logger.error(f"[查询历史信号] 数据库查询失败: {e}，耗时: {query_time:.2f}秒")
                        import traceback
                        traceback.print_exc()
                        if progress_callback:
                            try:
                                error_msg = str(e)[:100]  # 限制错误消息长度
                                progress_callback(22, f'数据库查询失败: {error_msg}...')
                            except Exception as e2:
                                logger.error(f"进度回调失败: {e2}")
                        return pd.DataFrame()
            except Exception as e:
                query_time = time.time() - query_start_time
                logger.error(f"[查询历史信号] 查询执行框架异常: {e}，耗时: {query_time:.2f}秒")
                import traceback
                traceback.print_exc()
                if progress_callback:
                    try:
                        progress_callback(22, f'查询执行异常: {str(e)[:50]}...')
                    except Exception as e2:
                        logger.error(f"进度回调失败: {e2}")
                return pd.DataFrame()
            
            # 如果查询失败，返回空DataFrame
            if df is None:
                logger.warning("[查询历史信号] 查询返回None，返回空DataFrame")
                return pd.DataFrame()
            
            query_time = time.time() - query_start_time
            logger.info(f"[查询历史信号] 数据库查询完成，耗时: {query_time:.2f}秒，结果数: {len(df)}")
            
            # 更新进度：查询完成
            if progress_callback:
                try:
                    progress_callback(23, f'数据库查询完成（{len(df)} 条），正在处理结果...')
                except Exception as e:
                    logger.error(f"进度回调失败: {e}")
            
            # 确保返回的是DataFrame
            if not isinstance(df, pd.DataFrame):
                logger.warning(f"[查询历史信号] 查询结果不是DataFrame类型: {type(df)}")
                # 如果是生成器，转换为DataFrame
                if hasattr(df, '__iter__'):
                    try:
                        chunks = []
                        for chunk in df:
                            chunks.append(chunk)
                        df = pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()
                        logger.info(f"[查询历史信号] 从生成器转换为DataFrame，共 {len(df)} 条记录")
                    except Exception as e:
                        logger.error(f"[查询历史信号] 转换生成器失败: {e}")
                        df = pd.DataFrame()
                else:
                    df = pd.DataFrame()
            
            logger.info(f"[查询历史信号] 查询结果: {len(df)} 条记录")
            
            # 更新进度：结果处理完成
            if progress_callback:
                try:
                    progress_callback(24, f'已获取 {len(df)} 条历史信号')
                except Exception as e:
                    logger.error(f"进度回调失败: {e}")
            
            return df
            
        except Exception as e:
            logger.error(f"[查询历史信号] 获取历史信号失败: {e}")
            import traceback
            traceback.print_exc()
            if progress_callback:
                try:
                    progress_callback(20, f'查询失败: {str(e)[:50]}...')
                except Exception as e2:
                    logger.error(f"进度回调失败: {e2}")
            return pd.DataFrame()
        finally:
            # 确保独立连接正确关闭
            if query_conn:
                try:
                    query_conn.close()
                    logger.debug("[查询历史信号] 独立数据库连接已关闭")
                except Exception as e:
                    logger.error(f"[查询历史信号] 关闭连接失败: {e}")
    
    def _get_market_price(self, symbol: str, timestamp) -> Optional[float]:
        """
        从market_data表获取指定时间点的实际价格
        
        Args:
            symbol: 标的代码
            timestamp: 时间戳（datetime或字符串）
            
        Returns:
            float: 价格，如果未找到返回None
        """
        try:
            # 转换时间戳
            if isinstance(timestamp, str):
                timestamp = pd.to_datetime(timestamp)
            
            # 检查缓存
            cache_key = f"{symbol}_{timestamp.strftime('%Y%m%d_%H%M%S')}"
            if cache_key in self._price_cache:
                return self._price_cache[cache_key]
            
            # 确保连接有效
            conn = self.db.get_connection() if hasattr(self.db, 'get_connection') else self.db.conn
            if conn is None:
                logger.error(f"数据库连接不可用")
                return None
            cursor = conn.cursor()
            
            # 查询指定时间点之前最近的价格
            cursor.execute("""
                SELECT latest_price
                FROM market_data
                WHERE level2_symbol = %s
                  AND level3_type = 'L1'
                  AND push_time <= %s
                  AND latest_price > 0
                ORDER BY push_time DESC
                LIMIT 1
            """, (symbol, timestamp))
            
            row = cursor.fetchone()
            cursor.close()
            
            if row and row[0]:
                price = float(row[0])
                self._price_cache[cache_key] = price
                return price
            else:
                logger.warning(f"无法获取 {symbol} 在 {timestamp} 的价格")
                return None
                
        except Exception as e:
            logger.error(f"获取市场价格失败 {symbol} @ {timestamp}: {e}")
            return None
    
    def _get_latest_price_before(self, symbol: str, end_date: str) -> Optional[float]:
        """
        获取指定日期之前最后一条K线的收盘价（用于平仓）
        
        Args:
            symbol: 标的代码
            end_date: 结束日期（YYYY-MM-DD）
            
        Returns:
            float: 价格，如果未找到返回None
        """
        try:
            end_time = pd.to_datetime(end_date)
            # 确保连接有效
            conn = self.db.get_connection() if hasattr(self.db, 'get_connection') else self.db.conn
            if conn is None:
                logger.error(f"数据库连接不可用")
                return None
            cursor = conn.cursor()
            
            # 查询结束日期当天最后一条L1数据
            cursor.execute("""
                SELECT latest_price
                FROM market_data
                WHERE level2_symbol = %s
                  AND level3_type = 'L1'
                  AND level1_date <= %s
                  AND latest_price > 0
                ORDER BY level1_date DESC, push_time DESC
                LIMIT 1
            """, (symbol, end_time.date()))
            
            row = cursor.fetchone()
            cursor.close()
            
            if row and row[0]:
                return float(row[0])
            else:
                logger.warning(f"无法获取 {symbol} 在 {end_date} 的收盘价")
                return None
                
        except Exception as e:
            logger.error(f"获取收盘价失败 {symbol} @ {end_date}: {e}")
            return None
    
    def _process_signal(self, signal: pd.Series, max_positions: int):
        """
        处理单个信号
        
        Args:
            signal: 信号数据
            max_positions: 最大持仓数
        """
        try:
            symbol = signal['symbol']
            signal_type = signal['signal_type']
            price = float(signal['current_price']) if signal['current_price'] else 0
            timestamp = signal['timestamp']
            
            if price <= 0:
                return
            
            # 处理买入信号
            if signal_type == 'BUY':
                # 检查是否已持有
                if symbol in self.positions:
                    return
                
                # 检查持仓数量限制
                if len(self.positions) >= max_positions:
                    return
                
                # 执行买入
                self._execute_buy(signal)
            
            # 处理卖出信号
            elif signal_type == 'SELL':
                # 检查是否持有
                if symbol not in self.positions:
                    return
                
                # 执行卖出
                self._execute_sell(signal)
                
        except Exception as e:
            logger.error(f"处理信号失败: {e}")
    
    def _execute_buy(self, signal: pd.Series):
        """执行买入"""
        try:
            symbol = signal['symbol']
            timestamp = signal['timestamp']
            
            # ✅ 从数据库获取实际K线价格
            price = self._get_market_price(symbol, timestamp)
            
            # 如果无法获取实际价格，回退到信号价格
            if price is None:
                price = float(signal['current_price']) if signal['current_price'] else 0
                if price <= 0:
                    logger.warning(f"买入信号 {symbol} @ {timestamp}: 无法获取价格，跳过")
                    return
                logger.warning(f"买入信号 {symbol} @ {timestamp}: 使用信号价格 {price:.2f}（非实际K线价格）")
            
            if price <= 0:
                return
            
            # 计算买入金额（使用15%资金）
            buy_amount = self.cash * 0.15
            actual_price = price * (1 + self.slippage)
            
            # 计算数量（向下取整到100股）
            quantity = int(buy_amount / actual_price / 100) * 100
            
            if quantity <= 0:
                return
            
            # 计算成本
            cost = quantity * actual_price
            commission = cost * self.commission_rate
            total_cost = cost + commission
            
            if total_cost > self.cash:
                return
            
            # 更新现金
            self.cash -= total_cost
            
            # 记录持仓
            self.positions[symbol] = {
                'symbol': symbol,
                'quantity': quantity,
                'avg_price': actual_price,
                'entry_price': actual_price,
                'entry_time': timestamp,
                'signal_strength': float(signal['signal_strength']) if signal['signal_strength'] else 0,
                'composite_score': float(signal['composite_score']) if signal['composite_score'] else 0
            }
            
            # 记录交易
            trade = {
                'session_id': self.session_id,
                'symbol': symbol,
                'order_side': 'buy',
                'price': actual_price,
                'quantity': quantity,
                'commission': commission,
                'signal_strength': float(signal['signal_strength']) if signal['signal_strength'] else 0,
                'composite_score': float(signal['composite_score']) if signal['composite_score'] else 0,
                'signal_source': 'module8_backtest',
                'created_at': timestamp,
                'entry_time': timestamp,
                'pnl': 0,
                'pnl_pct': 0,
                'hold_duration': 0
            }
            self.trades.append(trade)
            
            # 记录资金曲线
            self._record_equity(timestamp)
            
            logger.debug(f"买入: {symbol} x {quantity} @ ¥{actual_price:.2f}")
            
        except Exception as e:
            logger.error(f"执行买入失败: {e}")
    
    def _execute_sell(self, signal: pd.Series):
        """执行卖出"""
        try:
            symbol = signal['symbol']
            timestamp = signal['timestamp']
            
            position = self.positions.get(symbol)
            if not position:
                return
            
            # ✅ 从数据库获取实际K线价格
            price = self._get_market_price(symbol, timestamp)
            
            # 如果无法获取实际价格，回退到信号价格
            if price is None:
                price = float(signal['current_price']) if signal['current_price'] else 0
                if price <= 0:
                    logger.warning(f"卖出信号 {symbol} @ {timestamp}: 无法获取价格，跳过")
                    return
                logger.warning(f"卖出信号 {symbol} @ {timestamp}: 使用信号价格 {price:.2f}（非实际K线价格）")
            
            if price <= 0:
                return
            
            actual_price = price * (1 - self.slippage)
            quantity = position['quantity']
            
            # 计算收入
            revenue = quantity * actual_price
            commission = revenue * self.commission_rate
            net_revenue = revenue - commission
            
            # 计算盈亏
            cost = quantity * position['avg_price']
            pnl = net_revenue - cost
            pnl_pct = pnl / cost if cost > 0 else 0
            
            # 计算持仓时长
            entry_time = position['entry_time']
            if isinstance(entry_time, str):
                entry_time = pd.to_datetime(entry_time)
            if isinstance(timestamp, str):
                timestamp = pd.to_datetime(timestamp)
            hold_duration = int((timestamp - entry_time).total_seconds())
            
            # 更新现金
            self.cash += net_revenue
            
            # 记录交易
            trade = {
                'session_id': self.session_id,
                'symbol': symbol,
                'order_side': 'sell',
                'price': actual_price,
                'quantity': quantity,
                'commission': commission,
                'signal_strength': float(signal['signal_strength']) if signal['signal_strength'] else 0,
                'composite_score': float(signal['composite_score']) if signal['composite_score'] else 0,
                'signal_source': 'module8_backtest',
                'created_at': timestamp,
                'exit_time': timestamp,
                'entry_time': position['entry_time'],
                'pnl': pnl,
                'pnl_pct': pnl_pct,
                'hold_duration': hold_duration
            }
            self.trades.append(trade)
            
            # 移除持仓
            del self.positions[symbol]
            
            # 记录资金曲线
            self._record_equity(timestamp)
            
            logger.debug(f"卖出: {symbol} x {quantity} @ ¥{actual_price:.2f}, 盈亏: ¥{pnl:.2f} ({pnl_pct:.2%})")
            
        except Exception as e:
            logger.error(f"执行卖出失败: {e}")
    
    def _close_all_positions(self, end_date: str):
        """平仓所有持仓（回测结束时）"""
        try:
            if not self.positions:
                return
            
            end_time = pd.to_datetime(end_date)
            
            for symbol, position in list(self.positions.items()):
                # ✅ 从数据库获取结束日期的实际收盘价
                price = self._get_latest_price_before(symbol, end_date)
                
                # 如果无法获取，尝试获取该时间点的价格
                if price is None:
                    price = self._get_market_price(symbol, end_time)
                
                # 最后手段：使用买入价（但会记录警告）
                if price is None:
                    price = position['avg_price']
                    logger.warning(f"平仓 {symbol} @ {end_date}: 无法获取收盘价，使用买入价 {price:.2f}（盈亏将为0）")
                else:
                    logger.debug(f"平仓 {symbol} @ {end_date}: 使用收盘价 {price:.2f}")
                
                quantity = position['quantity']
                revenue = quantity * price
                commission = revenue * self.commission_rate
                net_revenue = revenue - commission
                
                cost = quantity * position['avg_price']
                pnl = net_revenue - cost
                pnl_pct = pnl / cost if cost > 0 else 0
                
                entry_time = position['entry_time']
                if isinstance(entry_time, str):
                    entry_time = pd.to_datetime(entry_time)
                hold_duration = int((end_time - entry_time).total_seconds())
                
                self.cash += net_revenue
                
                trade = {
                    'session_id': self.session_id,
                    'symbol': symbol,
                    'order_side': 'sell',
                    'price': price,
                    'quantity': quantity,
                    'commission': commission,
                    'signal_strength': position['signal_strength'],
                    'composite_score': position['composite_score'],
                    'signal_source': 'module8_backtest_close',
                    'created_at': end_time,
                    'exit_time': end_time,
                    'entry_time': entry_time,
                    'pnl': pnl,
                    'pnl_pct': pnl_pct,
                    'hold_duration': hold_duration
                }
                self.trades.append(trade)
                
            self.positions.clear()
            
        except Exception as e:
            logger.error(f"平仓所有持仓失败: {e}")
    
    def _record_equity(self, timestamp):
        """记录资金曲线点"""
        try:
            # ✅ 使用当前市价计算持仓市值
            position_value = 0
            for symbol, position in self.positions.items():
                # 获取当前市价
                current_price = self._get_market_price(symbol, timestamp)
                if current_price:
                    position_value += position['quantity'] * current_price
                else:
                    # 回退到买入价（但会失真）
                    position_value += position['quantity'] * position['avg_price']
            
            total_equity = self.cash + position_value
            cumulative_pnl = total_equity - self.initial_capital
            cumulative_return_pct = cumulative_pnl / self.initial_capital
            
            self.equity_curve.append({
                'session_id': self.session_id,
                'timestamp': timestamp,
                'cash': self.cash,
                'position_value': position_value,
                'total_equity': total_equity,
                'cumulative_pnl': cumulative_pnl,
                'cumulative_return_pct': cumulative_return_pct
            })
            
        except Exception as e:
            logger.error(f"记录资金曲线失败: {e}")
    
    def _save_backtest_results(self):
        """保存回测结果到数据库"""
        try:
            conn = self.db.get_connection() if hasattr(self.db, 'get_connection') else self.db.conn
            if conn is None:
                logger.error("数据库连接不可用，无法保存回测结果")
                return
            cursor = conn.cursor()
            
            # 保存交易记录
            for trade in self.trades:
                cursor.execute("""
                    INSERT INTO trading_orders (
                        symbol, order_side, price, quantity, commission,
                        signal_strength, composite_score, signal_source,
                        created_at, entry_time, exit_time, pnl, pnl_pct, hold_duration
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                """, (
                    trade['symbol'],
                    trade['order_side'],
                    trade['price'],
                    trade['quantity'],
                    trade['commission'],
                    trade.get('signal_strength', 0),
                    trade.get('composite_score', 0),
                    trade['signal_source'],
                    trade['created_at'],
                    trade.get('entry_time'),
                    trade.get('exit_time'),
                    trade.get('pnl', 0),
                    trade.get('pnl_pct', 0),
                    trade.get('hold_duration', 0)
                ))
            
            # 保存资金曲线
            for point in self.equity_curve:
                cursor.execute("""
                    INSERT INTO equity_curve (
                        session_id, timestamp, cash, position_value,
                        total_equity, cumulative_pnl, cumulative_return_pct
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (session_id, timestamp) DO NOTHING
                """, (
                    point['session_id'],
                    point['timestamp'],
                    point['cash'],
                    point['position_value'],
                    point['total_equity'],
                    point['cumulative_pnl'],
                    point['cumulative_return_pct']
                ))
            
            # 保存会话信息
            stats = self._calculate_stats()
            cursor.execute("""
                INSERT INTO trading_sessions (
                    session_id, session_name, session_type, status,
                    start_time, end_time, initial_capital, final_capital,
                    total_pnl, total_return_pct, total_trades,
                    winning_trades, losing_trades, max_drawdown, sharpe_ratio
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                )
            """, (
                self.session_id,
                f"历史回测 {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                'backtest',
                'completed',
                self.equity_curve[0]['timestamp'] if self.equity_curve else datetime.now(),
                self.equity_curve[-1]['timestamp'] if self.equity_curve else datetime.now(),
                self.initial_capital,
                self.cash + sum(pos['quantity'] * pos['avg_price'] for pos in self.positions.values()),
                stats['total_pnl'],
                stats['total_return_pct'],
                stats['total_trades'],
                stats['winning_trades'],
                stats['losing_trades'],
                stats['max_drawdown_pct'],
                stats['sharpe_ratio']
            ))
            
            conn.commit()
            cursor.close()
            
            logger.info("回测结果已保存到数据库")
            
        except Exception as e:
            logger.error(f"保存回测结果失败: {e}")
            if conn:
                conn.rollback()
    
    def _get_database_stats(self) -> Dict[str, Any]:
        """
        获取数据库中历史信号的统计信息
        
        Returns:
            dict: 包含总信号数、时间范围、标的数量等统计信息
        """
        try:
            conn = self.db.get_connection() if hasattr(self.db, 'get_connection') else self.db.conn
            if conn is None:
                logger.error("数据库连接不可用")
                return {'error': '数据库连接不可用'}
            cursor = conn.cursor()
            
            # 查询总体统计
            cursor.execute("""
                SELECT 
                    COUNT(*) as total,
                    COUNT(DISTINCT symbol) as symbols,
                    MIN(timestamp) as min_time,
                    MAX(timestamp) as max_time,
                    AVG(composite_score) as avg_score
                FROM surge_predictions
            """)
            
            row = cursor.fetchone()
            
            if row and row[0] > 0:
                total, symbols_count, min_time, max_time, avg_score = row
                return {
                    'total_signals': total,
                    'symbols_count': symbols_count,
                    'min_date': str(min_time.date()) if min_time else None,
                    'max_date': str(max_time.date()) if max_time else None,
                    'avg_score': float(avg_score) if avg_score else None
                }
            else:
                return {
                    'total_signals': 0,
                    'symbols_count': 0,
                    'min_date': None,
                    'max_date': None,
                    'avg_score': None
                }
        
        except Exception as e:
            logger.error(f"获取数据库统计失败: {e}")
            return {
                'total_signals': 0,
                'symbols_count': 0,
                'min_date': None,
                'max_date': None,
                'avg_score': None
            }
    
    def _calculate_daily_max_gain(self, symbol: str, trade_date) -> float:
        """
        计算标的当天的最大涨幅(从开盘到最高点)
        
        Args:
            symbol: 标的代码
            trade_date: 交易日期 (date或datetime对象)
            
        Returns:
            最大涨幅百分比 (例如: 0.05表示5%)
        """
        try:
            # 确保日期格式
            if isinstance(trade_date, str):
                trade_date = pd.to_datetime(trade_date).date()
            elif isinstance(trade_date, datetime):
                trade_date = trade_date.date()
            
            conn = self.db.get_connection() if hasattr(self.db, 'get_connection') else self.db.conn
            if conn is None:
                logger.error("数据库连接不可用")
                return 0.0
            cursor = conn.cursor()
            
            # 获取当天的所有L1价格数据
            cursor.execute("""
                SELECT latest_price
                FROM market_data
                WHERE level2_symbol = %s
                  AND level3_type = 'L1'
                  AND level1_date = %s
                  AND latest_price > 0
                ORDER BY push_time ASC
            """, (symbol, trade_date))
            
            prices = [float(row[0]) for row in cursor.fetchall()]
            cursor.close()
            
            if not prices or len(prices) < 2:
                return 0.0
            
            # 开盘价(第一个价格)
            open_price = prices[0]
            # 最高价
            high_price = max(prices)
            
            # 计算最大涨幅
            max_gain = (high_price - open_price) / open_price if open_price > 0 else 0.0
            
            return max_gain
            
        except Exception as e:
            logger.error(f"计算日内最大涨幅失败 {symbol} @ {trade_date}: {e}")
            return 0.0
    
    def _calculate_intraday_price_range(self, symbol: str, trade_date) -> tuple:
        """
        计算当天的价格范围
        
        Args:
            symbol: 标的代码
            trade_date: 交易日期
            
        Returns:
            (open_price, high_price, low_price, close_price)
        """
        try:
            if isinstance(trade_date, str):
                trade_date = pd.to_datetime(trade_date).date()
            elif isinstance(trade_date, datetime):
                trade_date = trade_date.date()
            
            conn = self.db.get_connection() if hasattr(self.db, 'get_connection') else self.db.conn
            if conn is None:
                logger.error("数据库连接不可用")
                return (0, 0, 0, 0)
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT latest_price
                FROM market_data
                WHERE level2_symbol = %s
                  AND level3_type = 'L1'
                  AND level1_date = %s
                  AND latest_price > 0
                ORDER BY push_time ASC
            """, (symbol, trade_date))
            
            prices = [float(row[0]) for row in cursor.fetchall()]
            cursor.close()
            
            if not prices:
                return (0, 0, 0, 0)
            
            open_price = prices[0]
            high_price = max(prices)
            low_price = min(prices)
            close_price = prices[-1]
            
            return (open_price, high_price, low_price, close_price)
            
        except Exception as e:
            logger.error(f"计算价格范围失败 {symbol} @ {trade_date}: {e}")
            return (0, 0, 0, 0)
    
    def _calculate_capture_rate(self) -> Dict[str, float]:
        """
        计算涨幅捕获率
        
        遍历所有交易,对比实际盈利和当日理论最大盈利
        
        Returns:
            {
                'capture_rate': 总捕获率,
                'avg_buy_timing': 平均买入时机,
                'avg_sell_timing': 平均卖出时机
            }
        """
        try:
            if not self.trades:
                return {
                    'capture_rate': 0.0,
                    'avg_buy_timing': 0.0,
                    'avg_sell_timing': 0.0
                }
            
            trades_df = pd.DataFrame(self.trades)
            
            # 只计算已完成的交易对(买入+卖出)
            buy_trades = trades_df[trades_df['order_side'] == 'buy'].copy()
            sell_trades = trades_df[trades_df['order_side'] == 'sell'].copy()
            
            total_actual_gain = 0.0
            total_max_gain = 0.0
            buy_timing_scores = []
            sell_timing_scores = []
            
            for _, sell_trade in sell_trades.iterrows():
                symbol = sell_trade['symbol']
                entry_time = sell_trade.get('entry_time')
                exit_time = sell_trade.get('exit_time')
                
                if not entry_time or not exit_time:
                    continue
                
                # 转换为datetime
                if isinstance(entry_time, str):
                    entry_time = pd.to_datetime(entry_time)
                if isinstance(exit_time, str):
                    exit_time = pd.to_datetime(exit_time)
                
                trade_date = entry_time.date()
                
                # 获取当天价格范围
                open_price, high_price, low_price, close_price = self._calculate_intraday_price_range(symbol, trade_date)
                
                if high_price <= 0 or low_price <= 0:
                    continue
                
                # 理论最大涨幅(从最低价买入到最高价卖出)
                max_gain_pct = (high_price - low_price) / low_price if low_price > 0 else 0
                
                # 实际收益率
                actual_gain_pct = sell_trade.get('pnl_pct', 0)
                
                # 累计
                total_max_gain += max_gain_pct
                total_actual_gain += actual_gain_pct
                
                # 计算买入时机得分(买入价格相对于当日最低价的位置)
                # 1.0 = 在最低价买入, 0.0 = 在最高价买入
                buy_price = None
                matching_buy = buy_trades[(buy_trades['symbol'] == symbol) & 
                                         (buy_trades['created_at'] <= entry_time)]
                if not matching_buy.empty:
                    buy_price = matching_buy.iloc[-1]['price']
                    if high_price > low_price:
                        buy_timing = 1.0 - (buy_price - low_price) / (high_price - low_price)
                        buy_timing_scores.append(max(0, min(1, buy_timing)))
                
                # 计算卖出时机得分(卖出价格相对于当日最高价的位置)
                # 1.0 = 在最高价卖出, 0.0 = 在最低价卖出
                sell_price = sell_trade['price']
                if high_price > low_price:
                    sell_timing = (sell_price - low_price) / (high_price - low_price)
                    sell_timing_scores.append(max(0, min(1, sell_timing)))
            
            # 计算捕获率
            capture_rate = (total_actual_gain / total_max_gain) if total_max_gain > 0 else 0.0
            
            # 计算平均时机得分
            avg_buy_timing = np.mean(buy_timing_scores) if buy_timing_scores else 0.0
            avg_sell_timing = np.mean(sell_timing_scores) if sell_timing_scores else 0.0
            
            return {
                'capture_rate': round(capture_rate, 4),
                'avg_buy_timing': round(avg_buy_timing, 4),
                'avg_sell_timing': round(avg_sell_timing, 4)
            }
            
        except Exception as e:
            logger.error(f"计算捕获率失败: {e}")
            return {
                'capture_rate': 0.0,
                'avg_buy_timing': 0.0,
                'avg_sell_timing': 0.0
            }
    
    def _calculate_stats(self) -> Dict[str, Any]:
        """计算回测统计指标"""
        try:
            if not self.trades:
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
                    'capture_rate': 0,
                    'avg_buy_timing': 0,
                    'avg_sell_timing': 0
                }
            
            trades_df = pd.DataFrame(self.trades)
            sell_trades = trades_df[trades_df['order_side'] == 'sell']
            
            total_trades = len(sell_trades)
            winning_trades = len(sell_trades[sell_trades['pnl'] > 0])
            losing_trades = len(sell_trades[sell_trades['pnl'] < 0])
            win_rate = winning_trades / total_trades if total_trades > 0 else 0
            
            total_pnl = sell_trades['pnl'].sum()
            total_return_pct = total_pnl / self.initial_capital
            
            # 计算最大回撤
            equity_df = pd.DataFrame(self.equity_curve)
            if not equity_df.empty:
                equity = equity_df['total_equity'].values
                running_max = np.maximum.accumulate(equity)
                drawdown = (running_max - equity) / running_max
                max_drawdown_pct = drawdown.max()
            else:
                max_drawdown_pct = 0
            
            # 简化夏普比率计算
            if total_trades > 1:
                returns = sell_trades['pnl_pct'].values
                sharpe_ratio = (np.mean(returns) / np.std(returns)) * np.sqrt(252) if np.std(returns) > 0 else 0
            else:
                sharpe_ratio = 0
            
            # 计算捕获率和时机得分
            capture_metrics = self._calculate_capture_rate()
            
            return {
                'total_trades': total_trades,
                'winning_trades': winning_trades,
                'losing_trades': losing_trades,
                'win_rate': round(win_rate, 4),
                'total_pnl': round(total_pnl, 2),
                'total_return_pct': round(total_return_pct, 4),
                'max_drawdown_pct': round(max_drawdown_pct, 4),
                'sharpe_ratio': round(sharpe_ratio, 4),
                'avg_pnl': round(total_pnl / total_trades, 2) if total_trades > 0 else 0,
                'capture_rate': capture_metrics['capture_rate'],
                'avg_buy_timing': capture_metrics['avg_buy_timing'],
                'avg_sell_timing': capture_metrics['avg_sell_timing']
            }
            
        except Exception as e:
            logger.error(f"计算统计指标失败: {e}")
            return {}

