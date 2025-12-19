#!/usr/bin/env python
# coding: utf-8
"""
数据库管理器
负责从Module 2和Module 3读取数据
"""
import logging
import psycopg2
import psycopg2.extras
import pandas as pd
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from pathlib import Path
import sys
import requests

import redis

logger = logging.getLogger(__name__)

class DatabaseManager:
    """数据库管理器"""
    
    def __init__(self, config: dict):
        """初始化数据库管理器"""
        self.config = config
        self.conn: Optional[psycopg2.extensions.connection] = None
        self.redis = None
        self.cache_ttl = 60
        self._connect()
        self._connect_cache()

    def _connect_cache(self):
        cache_cfg = self.config.get('cache', {})
        if not cache_cfg.get('enabled', False):
            logger.info("模块五缓存功能未启用")
            return
        try:
            self.cache_ttl = cache_cfg.get('ttl_seconds', 60)
            self.redis = redis.Redis(
                host=cache_cfg.get('host', 'localhost'),
                port=cache_cfg.get('port', 6379),
                db=cache_cfg.get('db', 0),
                password=cache_cfg.get('password'),
                decode_responses=True
            )
            self.redis.ping()
            logger.info("✓ Redis缓存连接成功")
        except Exception as e:
            logger.error(f"✗ Redis缓存连接失败: {e}")
            self.redis = None
    
    def _connect(self):
        """建立数据库连接"""
        try:
            host = self.config.get('host', 'localhost')
            port = self.config.get('port', 5432)
            database = self.config.get('database', 'trading_db')
            user = self.config.get('user', 'postgres')
            password = self.config.get('password', 'postgres')
            
            logger.info(f"正在连接数据库: {host}:{port}/{database} (user: {user})")
            
            # 尝试连接数据库
            self.conn = psycopg2.connect(
                host=host,
                port=port,
                database=database,
                user=user,
                password=password,
                client_encoding='UTF8',
                connect_timeout=10  # 10秒连接超时
            )
            
            # 测试连接是否有效
            with self.conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
            
            logger.info("✓ 数据库连接成功并已验证")
            # 确保按日参数表存在
            self._ensure_daily_strategy_params_table()
        except psycopg2.OperationalError as e:
            error_msg = str(e)
            logger.error(f"✗ 数据库连接失败（操作错误）: {error_msg}")
            logger.error("请检查：")
            logger.error("  1. PostgreSQL服务是否运行")
            logger.error("  2. 连接参数是否正确（host, port, database, user, password）")
            logger.error("  3. 数据库是否存在")
            logger.error("  4. 网络是否可达")
            logger.error(f"  当前配置: host={host}, port={port}, database={database}, user={user}")
            raise
        except psycopg2.Error as e:
            logger.error(f"✗ 数据库连接失败（PostgreSQL错误）: {e}")
            import traceback
            logger.error(traceback.format_exc())
            raise

    def _ensure_daily_strategy_params_table(self):
        """确保 daily_strategy_params 表存在（用于按日参数可视化/回测）"""
        try:
            self._ensure_connection()
            with self.conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS daily_strategy_params (
                        trade_date DATE PRIMARY KEY,
                        params_json JSONB NOT NULL,
                        metrics_json JSONB,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                cur.execute("""
                    CREATE INDEX IF NOT EXISTS idx_daily_strategy_params_created_at
                    ON daily_strategy_params(created_at)
                """)
            self.conn.commit()
        except Exception as e:
            logger.warning(f"⚠ 无法确保 daily_strategy_params 表存在: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass

    def list_daily_strategy_param_dates(self) -> List[str]:
        """列出已有按日参数的日期"""
        self._ensure_connection()
        with self.conn.cursor() as cur:
            cur.execute("SELECT trade_date FROM daily_strategy_params ORDER BY trade_date ASC")
            return [str(r[0]) for r in cur.fetchall()]

    def get_daily_strategy_params(self, trade_date: str) -> Dict[str, Any]:
        """按日期读取策略参数记录"""
        try:
            self._ensure_connection()
            with self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(
                    "SELECT trade_date, params_json, metrics_json, created_at FROM daily_strategy_params WHERE trade_date=%s",
                    (trade_date,)
                )
                row = cur.fetchone()
                return dict(row) if row else {}
        except Exception as e:
            logger.error(f"✗ 获取策略参数失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return {}
    
    def _ensure_connection(self):
        """确保数据库连接有效，如果断开则重连"""
        try:
            if self.conn is None or self.conn.closed:
                logger.warning("数据库连接已断开，尝试重连...")
                self._connect()
                return
            # 测试连接是否有效
            with self.conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        except Exception as e:
            logger.warning(f"数据库连接检测失败: {e}，尝试重连...")
            try:
                if self.conn:
                    self.conn.close()
            except:
                pass
            self._connect()
    
    def load_tick_data(self, symbol: str, start_time: datetime, end_time: datetime) -> pd.DataFrame:
        """
        加载L1逐笔数据（用于聚合K线）
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
        
        Returns:
            DataFrame包含: timestamp, open, high, low, close, volume
        """
        try:
            self._ensure_connection()
            
            # 修改查询：使用 level1_date 进行日期筛选，并将时间转换为北京时区
            query = """
                SELECT 
                    COALESCE(
                        push_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai',
                        TO_TIMESTAMP(level1_date::text || ' 09:30:00', 'YYYY-MM-DD HH24:MI:SS')
                    ) as timestamp,
                    latest_price as close,
                    latest_price as open,
                    latest_price as high,
                    latest_price as low,
                    COALESCE(volume, 0) as volume,
                    COALESCE(turnover, 0) as amount
                FROM market_data
                WHERE level2_symbol = %s
                AND level3_type = 'L1'
                AND level1_date = %s::date
                AND level4_seq > 0
                AND latest_price IS NOT NULL
                ORDER BY level1_date, level4_seq
                LIMIT 50000
            """
            
            # 修复：只查询end_time的日期，避免时区转换导致的跨日查询
            target_date = end_time.date()
            
            # 设置查询超时
            with self.conn.cursor() as cur:
                cur.execute("SET statement_timeout = '10s'")
            
            try:
                df = pd.read_sql(
                    query,
                    self.conn,
                    params=(symbol, target_date),
                    parse_dates=['timestamp']
                )
            finally:
                # 重置超时
                try:
                    with self.conn.cursor() as cur:
                        cur.execute("SET statement_timeout = '0'")
                except:
                    pass
            
            if not df.empty:
                df = df.set_index('timestamp')
                
                # 关键修复：L1的volume是累积值，需要转换为增量
                if 'volume' in df.columns:
                    original_volume = df['volume'].head(5).tolist()
                    volume_series = df['volume'].copy()
                    volume_diff = volume_series.diff()
                    
                    # 检测清零点（当前值<前值，说明跨日清零了）
                    reset_points = volume_series < volume_series.shift(1)
                    # 在清零点使用当前值作为增量（重新开始累积）
                    volume_diff[reset_points] = volume_series[reset_points]
                    # 第一个值使用原值
                    volume_diff.fillna(volume_series, inplace=True)
                    # 过滤剩余的异常负值
                    volume_diff[volume_diff < 0] = 0
                    
                    df['volume'] = volume_diff
                    logger.info(f"✓ Volume转增量 - 原始前5条: {original_volume}, 转换后: {df['volume'].head(5).tolist()}")
                    logger.info(f"  检测到 {reset_points.sum()} 个清零点")
                
                logger.info(f"✓ 加载 {symbol} L1数据: {len(df)} 条")
            else:
                logger.warning(f"⚠ 未找到 {symbol} 在 {start_time.date()} ~ {end_time.date()} 的数据")
            
            return df
            
        except Exception as e:
            logger.error(f"✗ 加载逐笔数据失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return pd.DataFrame()
    
    def load_l2_ticks(self, symbol: str, start_time: datetime, end_time: datetime, limit: int = 10000, target_points: int = 5000) -> pd.DataFrame:
        """
        加载L2逐笔tick数据（用于分时图）
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
            limit: SQL查询限制条数
            target_points: 前端显示的目标点数（用于降采样）
        
        Returns:
            DataFrame包含: timestamp(index), close(price), volume
        """
        try:
            self._ensure_connection()
            
            # 如果请求的limit很大，说明是全量请求，需要放宽SQL限制以确保覆盖全天
            # 但为了防止OOM，仍设置一个上限（降低到10万条避免卡死）
            sql_limit = min(limit, 100000)
            if limit >= 50000:
                sql_limit = 100000  # 限制最大10万条避免卡死

            # L2数据使用trade_time, trade_price, trade_quantity字段
            query = """
                SELECT 
                    COALESCE(
                        trade_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai',
                        TO_TIMESTAMP(level1_date::text || ' 09:30:00', 'YYYY-MM-DD HH24:MI:SS')
                    ) as timestamp,
                    trade_price as close,
                    COALESCE(trade_quantity, 0) as volume
                FROM market_data
                WHERE level2_symbol = %s
                AND level3_type = 'L2'
                AND level1_date = %s::date
                AND level4_seq > 0
                AND trade_price IS NOT NULL
                AND trade_price > 0
                ORDER BY COALESCE(
                    trade_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai',
                    TO_TIMESTAMP(level1_date::text || ' 09:30:00', 'YYYY-MM-DD HH24:MI:SS')
                ), level4_seq
                LIMIT %s
            """
            
            # 修复：只查询end_time的日期，避免时区转换导致的跨日查询
            target_date = end_time.date()
            logger.info(f"查询L2 tick数据: symbol={symbol}, date={target_date}, limit={sql_limit}")
            
            # 设置查询超时
            with self.conn.cursor() as cur:
                cur.execute("SET statement_timeout = '15s'")
            
            try:
                df = pd.read_sql(
                    query,
                    self.conn,
                    params=(symbol, target_date, sql_limit),
                    parse_dates=['timestamp']
                )
            finally:
                # 重置超时
                try:
                    with self.conn.cursor() as cur:
                        cur.execute("SET statement_timeout = '0'")
                except:
                    pass
            
            if not df.empty:
                total_rows = len(df)
                # 如果数据量超过目标点数，进行降采样
                if total_rows > target_points:
                    step = total_rows // target_points
                    if step > 1:
                        df = df.iloc[::step].copy()
                        logger.info(f"  执行降采样: {total_rows} -> {len(df)} (step={step})")
                
                df = df.set_index('timestamp')
                logger.info(f"✓ 加载 {symbol} L2 tick数据: {len(df)} 条 (原始: {total_rows if 'total_rows' in locals() else len(df)})")
            else:
                logger.warning(f"⚠ 未找到 {symbol} 的L2 tick数据 (查询日期: {start_time.date()} ~ {end_time.date()})")
                # 额外诊断：查询该标的该日期是否有任何数据
                diag_query = "SELECT COUNT(*) FROM market_data WHERE level2_symbol = %s AND level1_date = %s::date"
                with self.conn.cursor() as cur:
                    cur.execute(diag_query, (symbol, start_time.date()))
                    total_count = cur.fetchone()[0]
                    logger.info(f"诊断: 该标的该日期共有 {total_count} 条数据（所有类型）")
            
            return df
            
        except Exception as e:
            logger.error(f"✗ 加载L2 tick数据失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return pd.DataFrame()
    
    def load_l2_for_kline(self, symbol: str, start_time: datetime, end_time: datetime) -> pd.DataFrame:
        """
        使用L2逐笔成交生成K线数据（真实OHLC）
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
        
        Returns:
            DataFrame包含: timestamp(index), price(作为close), volume
            注意：price字段会被aggregator用于生成真实的OHLC
        """
        try:
            self._ensure_connection()
            
            query = """
                SELECT 
                    COALESCE(
                        trade_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai',
                        TO_TIMESTAMP(level1_date::text || ' 09:30:00', 'YYYY-MM-DD HH24:MI:SS')
                    ) as timestamp,
                    trade_price as close,
                    trade_price as open,
                    trade_price as high,
                    trade_price as low,
                    COALESCE(trade_quantity, 0) as volume
                FROM market_data
                WHERE level2_symbol = %s
                AND level3_type = 'L2'
                AND level1_date = %s::date
                AND level4_seq > 0
                AND trade_price IS NOT NULL
                ORDER BY trade_time
                LIMIT 200000
            """
            
            # 修复：只查询end_time的日期，避免时区转换导致的跨日查询
            target_date = end_time.date()
            logger.info(f"查询L2数据用于K线聚合: symbol={symbol}, date={target_date}")
            
            # 设置查询超时
            with self.conn.cursor() as cur:
                cur.execute("SET statement_timeout = '15s'")
            
            try:
                df = pd.read_sql(
                    query,
                    self.conn,
                    params=(symbol, target_date),
                    parse_dates=['timestamp']
                )
            finally:
                # 重置超时
                try:
                    with self.conn.cursor() as cur:
                        cur.execute("SET statement_timeout = '0'")
                except:
                    pass
            
            if not df.empty:
                df = df.set_index('timestamp')
                # L2的trade_quantity已经是增量，无需diff转换
                logger.info(f"✓ 加载 {symbol} L2数据用于K线: {len(df)} 条 (时间范围: {df.index.min()} ~ {df.index.max()})")
                logger.info(f"  Volume范围: {df['volume'].min()} ~ {df['volume'].max()}, 总和: {df['volume'].sum()}")
            else:
                logger.warning(f"⚠ 未找到 {symbol} 的L2数据 (查询日期: {start_time.date()} ~ {end_time.date()})")
            
            return df
            
        except Exception as e:
            logger.error(f"✗ 加载L2数据用于K线失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return pd.DataFrame()
    
    def load_l2_trades(self, symbol: str, start_time: datetime, end_time: datetime, limit: int = 100) -> List[Dict]:
        """
        加载L2逐笔成交数据
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
            limit: 最多返回条数
        
        Returns:
            成交列表
        """
        try:
            query = """
                SELECT 
                    trade_time as timestamp,
                    trade_price as price,
                    trade_quantity as volume,
                    'B' as side
                FROM market_data
                WHERE level2_symbol = %s
                AND level3_type = 'L2'
                AND level4_seq > 0
                AND trade_time BETWEEN %s AND %s
                AND trade_time IS NOT NULL
                ORDER BY trade_time DESC
                LIMIT %s
            """
            
            with self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                # 设置查询超时，避免长时间卡死
                cur.execute("SET statement_timeout = '20s'")
                try:
                    cur.execute(query, (symbol, start_time, end_time, limit))
                    trades = cur.fetchall()
                finally:
                    # 重置超时设置
                    try:
                        cur.execute("SET statement_timeout = '0'")
                    except:
                        pass
            
            # 转换为字典列表
            result = []
            for trade in trades:
                result.append({
                    'timestamp': trade['timestamp'].isoformat(),
                    'price': float(trade['price']) if trade['price'] else 0,
                    'volume': int(trade['volume']) if trade['volume'] else 0,
                    'side': trade['side']  # 'B' or 'S'
                })
            
            logger.info(f"✓ 加载 {symbol} L2成交: {len(result)} 条")
            return result
            
        except Exception as e:
            logger.error(f"✗ 加载L2成交失败: {e}")
            return []

    def load_l2_trades_by_date(self, symbol: str, date: str, limit: int = 100) -> List[Dict]:
        """
        按交易日加载最近的 L2 逐笔成交（避免跨时区时间窗歧义）

        Args:
            symbol: 标的代码
            date: 交易日 (YYYY-MM-DD)
            limit: 返回条数上限

        Returns:
            成交列表（按时间倒序）
        """
        try:
            self._ensure_connection()
            
            query = """
                SELECT 
                    COALESCE(
                        trade_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai',
                        trade_time
                    ) AS ts_sh,
                    trade_price AS price,
                    COALESCE(trade_quantity, 0) AS volume,
                    'B' AS side
                FROM market_data
                WHERE level2_symbol = %s
                AND level3_type = 'L2'
                AND level1_date = %s::date
                AND level4_seq > 0
                AND trade_price IS NOT NULL
                ORDER BY trade_time DESC
                LIMIT %s
            """

            with self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute("SET statement_timeout = '10s'")
                try:
                    cur.execute(query, (symbol, date, limit))
                    rows = cur.fetchall()
                finally:
                    try:
                        cur.execute("SET statement_timeout = '0'")
                    except:
                        pass

            result: List[Dict[str, Any]] = []
            for row in rows:
                # ts_sh 可能为 datetime 或 None
                ts_val = row.get('ts_sh')
                ts_str = ts_val.isoformat() if ts_val else None
                result.append({
                    'timestamp': ts_str,
                    'price': float(row['price']) if row.get('price') is not None else 0.0,
                    'volume': int(row['volume']) if row.get('volume') is not None else 0,
                    'side': row.get('side', 'B')
                })

            logger.info(f"✓ 按日加载 {symbol} {date} L2成交: {len(result)} 条")
            return result

        except Exception as e:
            logger.error(f"✗ 按日加载L2成交失败: {e}")
            return []
    
    def load_l10_timeline_data(self, symbol: str, start_time: datetime, end_time: datetime, limit: int = 10000, target_points: int = 5000) -> pd.DataFrame:
        """
        加载L10分时数据（成交价、成交量）
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
            limit: SQL查询限制条数
            target_points: 前端显示的目标点数（用于降采样）
        
        Returns:
            DataFrame包含: timestamp(index), price, volume
        """
        try:
            self._ensure_connection()
            
            # 如果请求的limit很大，说明是全量请求（限制最大10万条避免卡死）
            sql_limit = min(limit, 100000)
            if limit >= 50000:
                sql_limit = 100000

            # 使用L10数据，获取成交价和成交量
            query = """
                SELECT 
                    COALESCE(
                        push_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai',
                        TO_TIMESTAMP(level1_date::text || ' 09:30:00', 'YYYY-MM-DD HH24:MI:SS')
                    ) as timestamp,
                    latest_price as price,
                    COALESCE(volume, 0) as volume
                FROM market_data
                WHERE level2_symbol = %s
                AND level3_type = 'L10'
                AND level1_date = %s::date
                AND level4_seq > 0
                AND latest_price IS NOT NULL
                AND latest_price > 0
                ORDER BY timestamp
                LIMIT %s
            """
            
            # 修复：只查询end_time的日期，避免时区转换导致的跨日查询
            target_date = end_time.date()
            
            # 设置查询超时
            with self.conn.cursor() as cur:
                cur.execute("SET statement_timeout = '15s'")
            
            try:
                df = pd.read_sql(
                    query,
                    self.conn,
                    params=(symbol, target_date, sql_limit),
                    parse_dates=['timestamp']
                )
            finally:
                # 重置超时
                try:
                    with self.conn.cursor() as cur:
                        cur.execute("SET statement_timeout = '0'")
                except:
                    pass
            
            if not df.empty:
                total_rows = len(df)
                
                # L10的volume是累积值，需要转换为增量（在降采样之前做）
                if 'volume' in df.columns:
                    # 先按原始数据计算差分
                    df['volume'] = df['volume'].diff().fillna(df['volume'])
                    # 过滤异常负值
                    df.loc[df['volume'] < 0, 'volume'] = 0

                # 降采样
                if total_rows > target_points:
                    step = total_rows // target_points
                    if step > 1:
                        df = df.iloc[::step].copy()
                        logger.info(f"  执行降采样: {total_rows} -> {len(df)} (step={step})")

                df = df.set_index('timestamp')
                
                logger.info(f"✓ 加载 {symbol} L10分时数据: {len(df)} 条 (原始: {total_rows})")
            else:
                logger.warning(f"⚠ 未找到 {symbol} 的L10分时数据")
            
            return df
            
        except Exception as e:
            logger.error(f"✗ 加载L10分时数据失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return pd.DataFrame()
    
    def load_l10_orderbook_at_time(self, symbol: str, timestamp: datetime) -> Dict:
        """
        加载指定时间点附近的L10订单簿数据
        
        Args:
            symbol: 标的代码
            timestamp: 时间点
        
        Returns:
            {'asks': [...], 'bids': [...], 'last_price': ..., 'trades': [...]}
        """
        try:
            self._ensure_connection()
            
            date_str = timestamp.strftime('%Y-%m-%d')
            
            # 加载订单簿
            orderbook = self.load_orderbook(symbol, date_str, 'L10')
            
            # 加载该时间点附近的L2成交（前后30秒）
            start_time = timestamp - timedelta(seconds=30)
            end_time = timestamp + timedelta(seconds=30)
            
            trades_query = """
                SELECT 
                    COALESCE(
                        trade_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai',
                        trade_time
                    ) AS ts_sh,
                    trade_price AS price,
                    COALESCE(trade_quantity, 0) AS volume,
                    'B' AS side
                FROM market_data
                WHERE level2_symbol = %s
                AND level3_type = 'L2'
                AND level4_seq > 0
                AND trade_time >= %s
                AND trade_time <= %s
                AND trade_price IS NOT NULL
                ORDER BY trade_time DESC
                LIMIT 10
            """
            
            with self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute("SET statement_timeout = '10s'")
                try:
                    cur.execute(trades_query, (symbol, start_time, end_time))
                    rows = cur.fetchall()
                finally:
                    try:
                        cur.execute("SET statement_timeout = '0'")
                    except:
                        pass
            
            trades = []
            for row in rows:
                ts_val = row.get('ts_sh')
                ts_str = ts_val.isoformat() if ts_val else None
                trades.append({
                    'timestamp': ts_str,
                    'price': float(row['price']) if row.get('price') is not None else 0.0,
                    'volume': int(row['volume']) if row.get('volume') is not None else 0,
                    'side': row.get('side', 'B')
                })
            
            result = {
                'asks': orderbook.get('asks', []),
                'bids': orderbook.get('bids', []),
                'last_price': orderbook.get('last_price', 0),
                'trades': trades
            }
            
            logger.info(f"✓ 加载 {symbol} {timestamp} L10快照: {len(result['bids'])}买 {len(result['asks'])}卖 {len(trades)}笔成交")
            return result
            
        except Exception as e:
            logger.error(f"✗ 加载L10时间点数据失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return {'bids': [], 'asks': [], 'last_price': 0, 'trades': []}
    
    def load_orderbook(self, symbol: str, date: str, level: str = 'L1') -> Dict:
        """
        从order_book_detail表加载订单簿数据
        
        Args:
            symbol: 标的代码（如 "113697.SH"）
            date: 日期字符串（如 "2025-10-28"）
            level: 'L1'(5档) 或 'L10'(10档)
        
        Returns:
            {'asks': [...], 'bids': [...], 'last_price': ...}
        """
        try:
            self._ensure_connection()
            
            # 直接查询order_book_detail表
            query = """
                SELECT 
                    side,
                    price,
                    quantity,
                    level5_position
                FROM order_book_detail
                WHERE level2_symbol = %s
                AND level1_date = %s::date
                AND level3_type = %s
                ORDER BY level5_position
                LIMIT 100
            """
            
            with self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute("SET statement_timeout = '10s'")
                try:
                    cur.execute(query, (symbol, date, level))
                    orders = cur.fetchall()
                finally:
                    try:
                        cur.execute("SET statement_timeout = '0'")
                    except:
                        pass
            
            # 分离买卖盘
            asks = []
            bids = []
            
            for order in orders:
                item = {
                    'price': float(order['price']),
                    'volume': int(order['quantity']),
                    'level': int(order['level5_position'])
                }
                
                if order['side'] == 'ASK':
                    asks.append(item)
                elif order['side'] == 'BID':
                    bids.append(item)
            
            # 获取最新价（从market_data的L1数据）
            last_price_query = """
                SELECT latest_price 
                FROM market_data 
                WHERE level2_symbol = %s 
                AND level1_date = %s::date
                AND level3_type = 'L1'
                AND level4_seq > 0
                AND latest_price IS NOT NULL
                ORDER BY level4_seq DESC 
                LIMIT 1
            """
            
            with self.conn.cursor() as cur:
                cur.execute("SET statement_timeout = '5s'")
                try:
                    cur.execute(last_price_query, (symbol, date))
                    row = cur.fetchone()
                    last_price = float(row[0]) if row and row[0] else 0
                finally:
                    try:
                        cur.execute("SET statement_timeout = '0'")
                    except:
                        pass
            
            # 限制档位数量
            max_levels = 10 if level == 'L10' else 5
            
            result = {
                'asks': asks[:max_levels],
                'bids': bids[:max_levels],
                'last_price': last_price
            }
            
            logger.info(f"✓ 加载 {symbol} {date} 订单簿({level}): {len(result['bids'])}买 {len(result['asks'])}卖")
            return result
            
        except Exception as e:
            logger.error(f"✗ 加载订单簿失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return {'bids': [], 'asks': [], 'last_price': 0}
    
    def _factor_cache_key(self, symbol: str, factor_names: List[str],
                          start_time: datetime, end_time: datetime,
                          normalize: bool, method: str) -> str:
        factor_sig = ','.join(sorted(factor_names))
        return f"factors:{symbol}:{start_time.date()}:{end_time.date()}:{factor_sig}:{normalize}:{method}"

    def load_factors(self, symbol: str, factor_names: List[str],
                     start_time: datetime, end_time: datetime,
                     normalize: bool = False, method: str = 'none') -> pd.DataFrame:
        """
        加载因子值
        
        Args:
            symbol: 标的代码
            factor_names: 因子名称列表
            start_time: 开始时间
            end_time: 结束时间
            normalize: 是否返回归一化值（默认False，因子已是Z-score）
            method: 归一化方法 ('none', 'clip', 'minmax', 'zscore', 'sigmoid')
        
        Returns:
            DataFrame，timestamp为索引，因子名为列
            因子值域约[-3, +3]（滚动Z-score）
        """
        try:
            self._ensure_connection()
            
            if not factor_names:
                logger.warning("load_factors: 因子名称列表为空")
                return pd.DataFrame()
            
            logger.info(f"加载因子值: symbol={symbol}, factors={factor_names}, start={start_time}, end={end_time}")

            cache_key = None
            if self.redis:
                cache_key = self._factor_cache_key(symbol, factor_names, start_time, end_time, normalize, method)
                cached = self.redis.get(cache_key)
                if cached:
                    try:
                        pivot_df = pd.read_json(cached, orient='split')
                        pivot_df.index = pd.to_datetime(pivot_df.index)
                        logger.debug(f"命中因子缓存: {cache_key}")
                        return pivot_df
                    except Exception:
                        logger.warning("因子缓存解析失败，忽略并重新查询", exc_info=True)
            
            placeholders = ','.join(['%s'] * len(factor_names))
            query = f"""
                SELECT 
                    timestamp,
                    factor_name,
                    factor_value
                FROM factor_values
                WHERE symbol = %s
                AND factor_name IN ({placeholders})
                AND timestamp BETWEEN %s AND %s
                ORDER BY timestamp
            """
            
            params = [symbol] + factor_names + [start_time, end_time]
            
            logger.debug(f"执行SQL查询: {query[:100]}... 参数: symbol={symbol}, factors={factor_names}, time_range=[{start_time}, {end_time}]")
            
            # 设置查询超时，避免长时间卡死
            try:
                with self.conn.cursor() as cur:
                    cur.execute("SET statement_timeout = '10s'")  # 10秒超时
                
                df = pd.read_sql(
                    query,
                    self.conn,
                    params=params,
                    parse_dates=['timestamp']
                )
                
                # 重置超时设置
                try:
                    with self.conn.cursor() as cur:
                        cur.execute("SET statement_timeout = '0'")  # 重置为无限制
                except:
                    pass
            except Exception as sql_error:
                logger.error(f"SQL查询失败: {sql_error}")
                # 重置超时设置
                try:
                    with self.conn.cursor() as cur:
                        cur.execute("SET statement_timeout = '0'")  # 重置为无限制
                except:
                    pass
                # 查询失败时返回空DataFrame，而不是抛出异常
                logger.warning(f"因子查询超时或失败，返回空数据")
                return pd.DataFrame()
            
            logger.info(f"查询结果: {len(df)} 条原始记录")
            
            if df.empty:
                # 检查是否有该标的的其他因子数据
                with self.conn.cursor() as cur:
                    cur.execute("""
                        SELECT DISTINCT factor_name, COUNT(*) as count
                        FROM factor_values
                        WHERE symbol = %s
                        AND timestamp BETWEEN %s AND %s
                        GROUP BY factor_name
                        ORDER BY count DESC
                        LIMIT 10
                    """, (symbol, start_time, end_time))
                    available_factors = cur.fetchall()
                    
                    if available_factors:
                        logger.warning(f"未找到请求的因子 {factor_names}，但该标的在该时间范围内有以下因子: {[f[0] for f in available_factors]}")
                    else:
                        # 检查该标的是否有任何因子数据
                        cur.execute("""
                            SELECT DISTINCT factor_name, COUNT(*) as count
                            FROM factor_values
                            WHERE symbol = %s
                            GROUP BY factor_name
                            ORDER BY count DESC
                            LIMIT 10
                        """, (symbol,))
                        all_factors = cur.fetchall()
                        
                        if all_factors:
                            logger.warning(f"该标的在其他时间有因子数据: {[f[0] for f in all_factors]}")
                        else:
                            logger.warning(f"该标的 {symbol} 没有任何因子数据")
                
                # 注意：实时计算因子可能会很慢，暂时禁用自动计算，避免页面加载时卡死
                # 用户可以通过点击"计算因子"按钮手动触发计算
                # 实时计算功能保留在 _calculate_factors_on_demand 方法中，供手动调用使用
                logger.debug(f"因子数据缺失，跳过自动计算（避免页面卡死）。用户可手动点击'计算因子'按钮")
                
                return pd.DataFrame()
            
            # 透视表：timestamp为索引，factor_name为列
            pivot_df = df.pivot(index='timestamp', columns='factor_name', values='factor_value')
            
            logger.info(f"透视后: {len(pivot_df)} 个时间点, {len(pivot_df.columns)} 个因子")
            logger.info(f"因子列: {list(pivot_df.columns)}")
            
            # 检查每个因子的数据量
            for col in pivot_df.columns:
                valid_count = pivot_df[col].notna().sum()
                logger.debug(f"因子 {col}: {valid_count}/{len(pivot_df)} 个有效值")
            
            # 确保时间顺序
            pivot_df = pivot_df.sort_index()
            
            # 归一化处理
            if normalize:
                pivot_df = self._normalize_factors(pivot_df, method)

            if self.redis and cache_key:
                try:
                    payload = pivot_df.copy()
                    payload.index = payload.index.astype(str)
                    self.redis.setex(
                        cache_key,
                        self.cache_ttl,
                        payload.to_json(orient='split', date_format='iso')
                    )
                except Exception:
                    logger.warning("写入因子缓存失败", exc_info=True)
            
            logger.info(f"✓ 加载 {symbol} 因子值: {len(pivot_df)} 条" + 
                       (f" (已归一化: {method})" if normalize else ""))
            
            return pivot_df
            
        except Exception as e:
            logger.error(f"✗ 加载因子值失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return pd.DataFrame()
    
    def _calculate_factors_on_demand(self, symbol: str, factor_names: List[str],
                                      start_time: datetime, end_time: datetime) -> pd.DataFrame:
        """
        实时计算因子（当数据库中没有因子值时）
        
        Args:
            symbol: 标的代码
            factor_names: 因子名称列表
            start_time: 开始时间
            end_time: 结束时间
        
        Returns:
            DataFrame，timestamp为索引，因子名为列
        """
        try:
            import yaml
            config_path = Path(__file__).parent.parent / 'configs' / 'module5_config.yaml'
            if not config_path.exists():
                logger.warning("配置文件不存在，无法实时计算因子")
                return pd.DataFrame()
            
            with open(config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
            
            module3_config = config.get('integrations', {}).get('module3', {})
            if not module3_config.get('enabled', False):
                logger.debug("Module 3集成未启用")
                return pd.DataFrame()
            
            module3_url = module3_config.get('url', 'http://127.0.0.1:8003')
            
            # 检查Module 3是否可用
            try:
                status_response = requests.get(f'{module3_url}/api/status', timeout=2)
                if status_response.status_code != 200:
                    logger.warning(f"Module 3不可用: HTTP {status_response.status_code}")
                    return pd.DataFrame()
            except Exception as e:
                logger.warning(f"无法连接到Module 3: {e}")
                return pd.DataFrame()
            
            # 尝试直接调用Module 3的因子计算逻辑（同步计算）
            # 方法1：调用Module 3的同步计算API（如果存在）
            # 方法2：直接集成Module 3的因子计算代码
            
            # 这里使用直接集成的方式，避免HTTP调用延迟
            try:
                # 添加Module 3到路径
                module3_path = Path(__file__).parent.parent.parent / 'module3_factor'
                if module3_path.exists():
                    sys.path.insert(0, str(module3_path))
                    
                    from backend.db_manager import DatabaseManager as Module3DB
                    from backend.factor_manager import FactorManager
                    import yaml as yaml_module3
                    
                    module3_config_path = module3_path / 'configs' / 'module3_config.yaml'
                    if module3_config_path.exists():
                        with open(module3_config_path, 'r', encoding='utf-8') as f:
                            module3_cfg = yaml_module3.safe_load(f)
                        
                        # 初始化Module 3的数据库和因子管理器
                        module3_db = Module3DB(module3_cfg['database'])
                        factor_manager = FactorManager(module3_db, module3_cfg)
                        
                        # 计算因子并保存到数据库
                        logger.info(f"开始实时计算因子: {symbol}, {factor_names}, {start_time} ~ {end_time}")
                        factors_df = factor_manager.calculate_factors(
                            symbol=symbol,
                            start_time=start_time,
                            end_time=end_time,
                            factor_names=factor_names,
                            save_to_db=True  # 保存到数据库，方便下次直接使用
                        )
                        
                        logger.info(f"✓ 实时计算完成: {len(factors_df)} 行, 列: {list(factors_df.columns)}")
                        logger.info(f"✓ 因子值已保存到数据库，下次查看时可直接使用")
                        return factors_df
                    else:
                        logger.warning("Module 3配置文件不存在")
                else:
                    logger.warning("Module 3路径不存在")
            except Exception as e:
                logger.error(f"直接集成计算失败: {e}", exc_info=True)
                # 降级：尝试HTTP调用
                try:
                    payload = {
                        'symbols': [symbol],
                        'factor_names': factor_names,
                        'start_time': start_time.isoformat(),
                        'end_time': end_time.isoformat()
                    }
                    # 注意：Module 3的/api/calculate是异步的，这里需要等待
                    # 更好的方式是使用同步计算接口，但如果没有，就返回空
                    logger.warning("Module 3只有异步计算接口，无法实时返回结果")
                except Exception as e2:
                    logger.error(f"HTTP调用也失败: {e2}")
            
            return pd.DataFrame()
            
        except Exception as e:
            logger.error(f"实时计算因子失败: {e}", exc_info=True)
            return pd.DataFrame()
    
    def _normalize_factors(self, factors_df: pd.DataFrame, method: str = 'none') -> pd.DataFrame:
        """
        归一化因子值（重构版）
        
        注意：因子本身已经输出滚动Z-score，默认不需要额外归一化
        
        Args:
            factors_df: 因子DataFrame
            method: 归一化方法
                - 'none': 不归一化，保持原始值（推荐，因子已是Z-score）
                - 'minmax': 映射到[0, 1]（不推荐，会压缩区分度）
                - 'zscore': 全局Z-score（不推荐，与因子内部Z-score重复）
                - 'sigmoid': sigmoid映射（不推荐）
                - 'clip': 仅截断到[-3, 3]范围
        
        Returns:
            处理后的DataFrame
        """
        import numpy as np
        
        if factors_df.empty:
            return factors_df
        
        # 默认：不归一化，因子本身已经是滚动Z-score
        if method == 'none' or method is None:
            return factors_df
        
        normalized_df = factors_df.copy()
        
        for col in normalized_df.columns:
            series = normalized_df[col]
            valid_series = series.dropna()
            
            if len(valid_series) == 0:
                continue
            
            if method == 'clip':
                # 仅截断到[-3, 3]范围，保持Z-score特性
                normalized_df[col] = series.clip(lower=-3, upper=3)
            
            elif method == 'minmax':
                # 不推荐：会压缩区分度
                min_val = valid_series.min()
                max_val = valid_series.max()
                if max_val == min_val:
                    normalized_df[col] = 0.5
                else:
                    normalized_df[col] = (series - min_val) / (max_val - min_val)
            
            elif method == 'zscore':
                # 不推荐：与因子内部Z-score重复
                mean = valid_series.mean()
                std = valid_series.std()
                if std == 0 or np.isnan(std):
                    normalized_df[col] = 0
                else:
                    normalized_df[col] = (series - mean) / std
            
            elif method == 'sigmoid':
                # 不推荐：会压缩到0.5附近
                mean = valid_series.mean()
                std = valid_series.std()
                if std == 0 or np.isnan(std):
                    normalized_df[col] = 0.5
                else:
                    zscore = (series - mean) / std
                    normalized_df[col] = 1.0 / (1.0 + np.exp(-zscore))
        
        return normalized_df
    
    def get_available_symbols(self) -> List[str]:
        """获取有数据的标的列表"""
        try:
            query = """
                SELECT DISTINCT level2_symbol
                FROM market_data
                WHERE level3_type = 'L1'
                AND level4_seq > 0
                AND level2_symbol != 'SYSTEM'
                AND latest_price IS NOT NULL
                ORDER BY level2_symbol
            """
            
            with self.conn.cursor() as cur:
                cur.execute(query)
                symbols = [row[0] for row in cur.fetchall()]
            
            logger.info(f"✓ 找到 {len(symbols)} 个标的")
            return symbols
            
        except Exception as e:
            logger.error(f"✗ 获取标的列表失败: {e}")
            return []
    
    def get_available_dates(self) -> List[str]:
        """
        获取所有有数据的日期列表（使用物化视图极速查询）
        
        Returns:
            日期列表 (YYYY-MM-DD 格式)，按日期倒序
        """
        try:
            self._ensure_connection()
            
            # 优先使用物化视图（查询时间<1ms）
            # 增加LIMIT到100，确保能显示更多历史日期
            query_mv = """
                SELECT trade_date 
                FROM mv_market_data_dates 
                ORDER BY trade_date DESC 
                LIMIT 100
            """
            
            dates = []
            using_view = False
            
            with self.conn.cursor() as cur:
                try:
                    cur.execute(query_mv)
                    rows = cur.fetchall()
                    dates = [str(row[0]) for row in rows]
                    using_view = True
                    logger.info(f"✓ 物化视图获得 {len(dates)} 个交易日")
                    
                    # 检查物化视图是否可能过期：如果日期数量很少（<10），可能物化视图没有刷新
                    # 或者检查最新日期是否太旧（超过3天），说明物化视图可能过期
                    if dates:
                        latest_date_str = dates[0]
                        try:
                            latest_date = datetime.strptime(latest_date_str, '%Y-%m-%d').date()
                            days_old = (datetime.now().date() - latest_date).days
                            if days_old > 3:
                                logger.warning(f"物化视图最新日期是 {latest_date_str}，已过期 {days_old} 天，可能未刷新")
                                # 不立即降级，先尝试补充遗漏的日期
                        except:
                            pass
                except Exception as mv_err:
                    logger.warning(f"物化视图查询失败，降级到直接查询: {mv_err}")
                    self.conn.rollback()
            
            # 关键修复：即使使用物化视图，也要检查是否有遗漏的日期
            # 物化视图可能没有刷新，导致新数据不显示
            # 检查最近60天是否有数据但不在物化视图中（扩大检查范围，确保包含更多历史日期）
            if using_view and dates:
                try:
                    # 获取最近60天的实际日期（从表查询）
                    # 如果物化视图的最新日期很旧，说明可能没有刷新，需要补充更多日期
                    latest_view_date = dates[0] if dates else None
                    if latest_view_date:
                        try:
                            latest_date_obj = datetime.strptime(latest_view_date, '%Y-%m-%d').date()
                            days_old = (datetime.now().date() - latest_date_obj).days
                            # 如果物化视图过期超过1天，扩大检查范围
                            check_days = 60 if days_old > 1 else 30
                        except:
                            check_days = 60
                    else:
                        check_days = 60
                    
                    recent_dates_query = f"""
                        SELECT DISTINCT level1_date::text as trade_date
                        FROM market_data
                        WHERE level1_date IS NOT NULL
                        AND level1_date >= CURRENT_DATE - INTERVAL '{check_days} days'
                        ORDER BY level1_date DESC
                    """
                    with self.conn.cursor() as cur:
                        cur.execute("SET statement_timeout = '5s'")
                        try:
                            cur.execute(recent_dates_query)
                            recent_dates = [str(row[0]) for row in cur.fetchall()]
                        finally:
                            try:
                                cur.execute("SET statement_timeout = '0'")
                            except:
                                pass
                    
                    # 补充遗漏的日期
                    missing_dates = [d for d in recent_dates if d not in dates]
                    if missing_dates:
                        logger.info(f"发现物化视图中遗漏的日期（最近{check_days}天）: {missing_dates}")
                        # 合并并去重，保持倒序
                        all_dates_set = set(dates + missing_dates)
                        dates = sorted(all_dates_set, reverse=True)[:100]  # 保持最多100个
                        logger.info(f"补充后共 {len(dates)} 个交易日")
                except Exception as e:
                    logger.warning(f"检查遗漏日期失败: {e}")
                    self.conn.rollback()
            
            # 无论是否使用视图，都检查今天是否有数据（确保今天的数据能显示）
            today_str = datetime.now().strftime('%Y-%m-%d')
            
            # 检查今天是否有数据
            check_today_query = "SELECT 1 FROM market_data WHERE level1_date = %s::date LIMIT 1"
            try:
                with self.conn.cursor() as cur:
                    cur.execute(check_today_query, (today_str,))
                    if cur.fetchone():
                        # 如果今天有数据但不在列表中，添加到最前面
                        if today_str not in dates:
                            logger.info(f"发现今天 ({today_str}) 有数据但不在日期列表中，手动添加到列表")
                            dates.insert(0, today_str)
                        elif dates and dates[0] != today_str:
                            # 如果今天在列表中但不是第一个，移到最前面
                            dates.remove(today_str)
                            dates.insert(0, today_str)
                            logger.info(f"将今天 ({today_str}) 移到日期列表最前面")
            except Exception as e:
                logger.warning(f"检查今天数据失败: {e}")
                self.conn.rollback()

            # 如果没有使用视图（降级模式），执行直接查询
            if not using_view:
                query_fallback = """
                    SELECT trade_date FROM (
                        SELECT DISTINCT level1_date as trade_date
                        FROM market_data
                        WHERE level1_date IS NOT NULL
                    ) sub
                    ORDER BY trade_date DESC
                    LIMIT 100
                """
                
                with self.conn.cursor() as cur:
                    cur.execute("SET statement_timeout = '10s'")
                    try:
                        cur.execute(query_fallback)
                        rows = cur.fetchall()
                        dates = [str(row[0]) for row in rows]
                    finally:
                        try:
                            cur.execute("SET statement_timeout = '0'")
                        except:
                            pass
                
                # 降级模式下也需要检查今天的数据
                today_str = datetime.now().strftime('%Y-%m-%d')
                check_today_query = "SELECT 1 FROM market_data WHERE level1_date = %s::date LIMIT 1"
                try:
                    with self.conn.cursor() as cur:
                        cur.execute(check_today_query, (today_str,))
                        if cur.fetchone():
                            if today_str not in dates:
                                logger.info(f"发现今天 ({today_str}) 有数据但不在日期列表中，手动添加到列表")
                                dates.insert(0, today_str)
                            elif dates and dates[0] != today_str:
                                dates.remove(today_str)
                                dates.insert(0, today_str)
                                logger.info(f"将今天 ({today_str}) 移到日期列表最前面")
                except Exception as e:
                    logger.warning(f"检查今天数据失败: {e}")
                    self.conn.rollback()
            
            logger.info(f"✓ 找到 {len(dates)} 个交易日: {dates[:3] if dates else '无'}")
            return dates
            
        except Exception as e:
            logger.error(f"✗ 获取日期列表失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return []
    
    def refresh_materialized_views(self) -> bool:
        """
        刷新物化视图，确保日期列表是最新的
        
        Returns:
            True if successful, False otherwise
        """
        try:
            self._ensure_connection()
            
            # 刷新市场数据日期物化视图
            with self.conn.cursor() as cur:
                try:
                    cur.execute("REFRESH MATERIALIZED VIEW mv_market_data_dates")
                    self.conn.commit()
                    logger.info("✓ 物化视图 mv_market_data_dates 已刷新")
                except Exception as e:
                    logger.warning(f"刷新物化视图失败（可能不存在）: {e}")
                    self.conn.rollback()
                    # 如果物化视图不存在，尝试创建它
                    try:
                        cur.execute("""
                            CREATE MATERIALIZED VIEW IF NOT EXISTS mv_market_data_dates AS
                            SELECT level1_date::text as trade_date, COUNT(*) as record_count
                            FROM market_data 
                            WHERE level1_date IS NOT NULL
                            GROUP BY level1_date 
                            ORDER BY level1_date DESC
                        """)
                        self.conn.commit()
                        logger.info("✓ 物化视图 mv_market_data_dates 已创建")
                    except Exception as create_err:
                        logger.error(f"创建物化视图失败: {create_err}")
                        self.conn.rollback()
                        return False
            
            return True
        except Exception as e:
            logger.error(f"✗ 刷新物化视图失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False
    
    def get_symbols_by_date(self, date: str) -> List[str]:
        """
        获取指定日期的标的列表（包含L1、L2、L10数据）
        
        Args:
            date: 日期字符串 (YYYY-MM-DD)
        
        Returns:
            该日期下的标的列表
        """
        try:
            self._ensure_connection()
            
            # 查询所有有数据的标的（L1、L2、L10都包含）
            query = """
                SELECT DISTINCT level2_symbol
                FROM market_data
                WHERE level1_date = %s::date
                AND level3_type IN ('L1', 'L2', 'L10')
                AND level4_seq > 0
                AND level2_symbol != 'SYSTEM'
                ORDER BY level2_symbol
                LIMIT 500
            """
            
            with self.conn.cursor() as cur:
                cur.execute("SET statement_timeout = '10s'")
                try:
                    cur.execute(query, (date,))
                    symbols = [row[0] for row in cur.fetchall()]
                finally:
                    try:
                        cur.execute("SET statement_timeout = '0'")
                    except:
                        pass
            
            logger.info(f"✓ 日期 {date} 找到 {len(symbols)} 个标的（包含L1/L2/L10数据）")
            return symbols
            
        except Exception as e:
            logger.error(f"✗ 获取日期标的列表失败: {e}")
            return []
    
    def close(self):
        """关闭数据库连接"""
        if self.conn:
            self.conn.close()
            logger.info("✓ 数据库连接已关闭")

