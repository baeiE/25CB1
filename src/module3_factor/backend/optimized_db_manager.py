#!/usr/bin/env python
# coding: utf-8
"""
优化的数据库管理器
使用分批查询和索引优化，避免查询卡死
"""
import logging
import psycopg2
import psycopg2.extras
import pandas as pd
from pandas.api.types import is_datetime64tz_dtype
from datetime import datetime, timedelta
from typing import Optional
import time

logger = logging.getLogger(__name__)

class OptimizedDatabaseManager:
    """优化的数据库管理器 - 使用分批查询避免卡死"""
    
    def __init__(self, config: dict):
        self.config = config
        self.market_conn: Optional[psycopg2.extensions.connection] = None
        self._connect_market()
        self._set_query_timeout()
    
    def _connect_market(self):
        """建立市场数据连接"""
        try:
            self.market_conn = psycopg2.connect(
                host=self.config.get('host', 'localhost'),
                port=self.config.get('port', 5432),
                database=self.config.get('database', 'trading_db'),
                user=self.config.get('user', 'postgres'),
                password=self.config.get('password', 'postgres'),
                client_encoding='UTF8',
                connect_timeout=10
            )
            logger.info("✓ 市场数据连接成功")
        except Exception as e:
            logger.error(f"✗ 市场数据连接失败: {e}")
            raise
    
    def _set_query_timeout(self, seconds: int = 30):
        """设置查询超时"""
        if self.market_conn:
            try:
                cursor = self.market_conn.cursor()
                cursor.execute(f"SET statement_timeout = '{seconds}s'")
                cursor.close()
                logger.info(f"✓ 查询超时设置为 {seconds} 秒")
            except Exception as e:
                logger.warning(f"设置查询超时失败: {e}")
    
    def load_l1_data_optimized(
        self, 
        symbol: str, 
        start_time: datetime, 
        end_time: datetime,
        batch_size: int = 10000
    ) -> pd.DataFrame:
        """
        优化的L1数据加载 - 分批查询避免卡死
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
            batch_size: 每批查询的记录数
        
        Returns:
            DataFrame
        """
        logger.info(f"开始加载L1数据: {symbol} ({start_time.date()} - {end_time.date()})")
        
        all_data = []
        current_date = start_time.date()
        end_date = end_time.date()
        
        while current_date <= end_date:
            logger.info(f"  查询日期: {current_date}")
            start_query = time.time()
            
            try:
                # 单日查询，使用索引友好的查询
                query = """
                    SELECT 
                        COALESCE(
                            push_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai',
                            TO_TIMESTAMP(level1_date::text || ' 09:30:00', 'YYYY-MM-DD HH24:MI:SS')
                        ) as timestamp,
                        latest_price as price,
                        COALESCE(volume, 0) as volume,
                        COALESCE(turnover, 0) as amount
                    FROM market_data
                    WHERE level2_symbol = %s
                    AND level3_type = 'L1'
                    AND level1_date = %s::date
                    AND latest_price IS NOT NULL
                    ORDER BY level4_seq
                    LIMIT %s
                """
                
                df = pd.read_sql(
                    query,
                    self.market_conn,
                    params=(symbol, current_date, batch_size),
                    parse_dates=['timestamp']
                )
                
                elapsed = time.time() - start_query
                logger.info(f"    ✓ 查询完成: {len(df)} 条记录，耗时 {elapsed:.2f} 秒")
                
                if df.empty:
                    logger.warning(f"    ⚠️ 日期 {current_date} 无数据")
                else:
                    # 统一时间戳格式
                    if 'timestamp' in df.columns:
                        if is_datetime64tz_dtype(df['timestamp']):
                            df['timestamp'] = df['timestamp'].dt.tz_localize(None)
                        else:
                            df['timestamp'] = pd.to_datetime(df['timestamp'])
                        df = df.sort_values('timestamp')
                    
                    all_data.append(df)
                
            except Exception as e:
                logger.error(f"    ✗ 查询日期 {current_date} 失败: {e}")
                import traceback
                traceback.print_exc()
            
            # 移动到下一天
            current_date += timedelta(days=1)
        
        if not all_data:
            logger.warning(f"⚠️ 未找到 {symbol} 的L1数据")
            return pd.DataFrame()
        
        # 合并所有数据
        result = pd.concat(all_data, ignore_index=False)
        result = result.sort_values('timestamp').drop_duplicates(subset=['timestamp'], keep='last')
        
        logger.info(f"✓ L1数据加载完成: 总计 {len(result)} 条记录")
        return result
    
    def load_l2_data_optimized(
        self, 
        symbol: str, 
        start_time: datetime, 
        end_time: datetime,
        batch_size: int = 20000
    ) -> pd.DataFrame:
        """
        优化的L2数据加载 - 分批查询避免卡死
        """
        logger.info(f"开始加载L2数据: {symbol} ({start_time.date()} - {end_time.date()})")
        
        all_data = []
        current_date = start_time.date()
        end_date = end_time.date()
        
        while current_date <= end_date:
            logger.info(f"  查询日期: {current_date}")
            start_query = time.time()
            
            try:
                query = """
                    SELECT 
                        COALESCE(
                            trade_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Shanghai',
                            TO_TIMESTAMP(level1_date::text || ' 09:30:00', 'YYYY-MM-DD HH24:MI:SS')
                        ) as timestamp,
                        trade_price as price,
                        COALESCE(trade_quantity, 0) as volume
                    FROM market_data
                    WHERE level2_symbol = %s
                    AND level3_type = 'L2'
                    AND level1_date = %s::date
                    AND trade_price IS NOT NULL
                    ORDER BY level4_seq
                    LIMIT %s
                """
                
                df = pd.read_sql(
                    query,
                    self.market_conn,
                    params=(symbol, current_date, batch_size),
                    parse_dates=['timestamp']
                )
                
                elapsed = time.time() - start_query
                logger.info(f"    ✓ 查询完成: {len(df)} 条记录，耗时 {elapsed:.2f} 秒")
                
                if df.empty:
                    logger.warning(f"    ⚠️ 日期 {current_date} 无数据")
                else:
                    if 'timestamp' in df.columns:
                        if is_datetime64tz_dtype(df['timestamp']):
                            df['timestamp'] = df['timestamp'].dt.tz_localize(None)
                        else:
                            df['timestamp'] = pd.to_datetime(df['timestamp'])
                        df = df.sort_values('timestamp')
                    
                    all_data.append(df)
                
            except Exception as e:
                logger.error(f"    ✗ 查询日期 {current_date} 失败: {e}")
            
            current_date += timedelta(days=1)
        
        if not all_data:
            logger.warning(f"⚠️ 未找到 {symbol} 的L2数据")
            return pd.DataFrame()
        
        result = pd.concat(all_data, ignore_index=False)
        result = result.sort_values('timestamp').drop_duplicates(subset=['timestamp'], keep='last')
        
        logger.info(f"✓ L2数据加载完成: 总计 {len(result)} 条记录")
        return result

