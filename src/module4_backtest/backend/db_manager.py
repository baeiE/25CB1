#!/usr/bin/env python
# coding: utf-8
"""
数据库管理器 - 回测系统
负责读取行情数据和因子值
"""
import psycopg2
import psycopg2.extras
import pandas as pd
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class DatabaseManager:
    """数据库管理器"""
    
    def __init__(self, db_config):
        """初始化数据库连接"""
        self.config = db_config
        self.conn = None
        self._connect()
        
    def _connect(self):
        """建立数据库连接"""
        try:
            self.conn = psycopg2.connect(
                host=self.config['host'],
                port=self.config['port'],
                dbname=self.config['dbname'],
                user=self.config['user'],
                password=self.config['password']
            )
            logger.info("✓ 数据库连接成功")
        except Exception as e:
            logger.error(f"✗ 数据库连接失败: {e}")
            raise
            
    def get_l1_data(self, symbol, start_time, end_time):
        """
        获取L1行情数据
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
            
        Returns:
            DataFrame: 包含时间、价格、成交量等字段
        """
        try:
            # 兼容共用库口径：按交易日过滤，字段以 latest_price/volume/turnover 为准
            query = """
            SELECT 
                COALESCE(push_time, TO_TIMESTAMP(level1_date::text || ' 09:30:00', 'YYYY-MM-DD HH24:MI:SS')) AS push_time,
                latest_price,
                COALESCE(volume, 0) AS volume,
                COALESCE(turnover, 0) AS turnover
            FROM market_data
            WHERE level2_symbol = %s
              AND level3_type = 'L1'
              AND level1_date BETWEEN %s::date AND %s::date
              AND latest_price IS NOT NULL
            ORDER BY level1_date, level4_seq
            """

            # 仅取日期部分
            sdate = str(start_time).split(' ')[0]
            edate = str(end_time).split(' ')[0]

            df = pd.read_sql_query(query, self.conn, params=(symbol, sdate, edate))
            
            logger.info(f"✓ 加载L1数据: {symbol}, {len(df)}条")
            return df
            
        except Exception as e:
            logger.error(f"✗ 加载L1数据失败: {e}")
            return pd.DataFrame()
            
    def get_l2_data(self, symbol, start_time, end_time):
        """
        获取L2逐笔成交数据
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
            
        Returns:
            DataFrame: 包含成交时间、价格、数量、买卖方向
        """
        try:
            query = """
            SELECT 
                push_time,
                trade_price,
                trade_qty,
                trade_amount,
                trade_flag
            FROM market_data
            WHERE level2_symbol = %s
            AND level3_type = 'L2'
            AND push_time BETWEEN %s AND %s
            ORDER BY push_time, level4_seq
            """
            
            df = pd.read_sql_query(
                query,
                self.conn,
                params=(symbol, start_time, end_time)
            )
            
            logger.info(f"✓ 加载L2数据: {symbol}, {len(df)}条")
            return df
            
        except Exception as e:
            logger.error(f"✗ 加载L2数据失败: {e}")
            return pd.DataFrame()
            
    def get_factor_values(self, symbol, start_time, end_time, factor_names=None):
        """
        获取因子值
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
            factor_names: 因子名称列表，None表示所有因子
            
        Returns:
            DataFrame: 索引为timestamp，列为各个因子
        """
        try:
            if factor_names:
                query = """
                SELECT 
                    timestamp,
                    factor_name,
                    factor_value
                FROM factor_values
                WHERE symbol = %s
                AND timestamp BETWEEN %s AND %s
                AND factor_name = ANY(%s)
                ORDER BY timestamp
                """
                params = (symbol, start_time, end_time, factor_names)
            else:
                query = """
                SELECT 
                    timestamp,
                    factor_name,
                    factor_value
                FROM factor_values
                WHERE symbol = %s
                AND timestamp BETWEEN %s AND %s
                ORDER BY timestamp
                """
                params = (symbol, start_time, end_time)
                
            df = pd.read_sql_query(query, self.conn, params=params)
            
            if df.empty:
                logger.warning(f"⚠ 未找到因子数据: {symbol}")
                return pd.DataFrame()
                
            # 转换为宽格式：时间戳为索引，因子名为列
            df_pivot = df.pivot(index='timestamp', columns='factor_name', values='factor_value')
            
            logger.info(f"✓ 加载因子数据: {symbol}, {len(df_pivot)}行 x {len(df_pivot.columns)}因子")
            return df_pivot
            
        except Exception as e:
            logger.error(f"✗ 加载因子数据失败: {e}")
            return pd.DataFrame()
            
    def get_available_symbols(self):
        """获取可用的标的列表"""
        try:
            query = """
            SELECT DISTINCT level2_symbol
            FROM market_data
            WHERE level3_type = 'L1'
            ORDER BY level2_symbol
            """
            
            cursor = self.conn.cursor()
            cursor.execute(query)
            symbols = [row[0] for row in cursor.fetchall()]
            cursor.close()
            
            logger.info(f"✓ 找到{len(symbols)}个标的")
            return symbols
            
        except Exception as e:
            logger.error(f"✗ 获取标的列表失败: {e}")
            return []
            
    def get_date_range(self, symbol):
        """获取某标的的数据时间范围"""
        try:
            query = """
            SELECT 
                MIN(push_time) as start_time,
                MAX(push_time) as end_time
            FROM market_data
            WHERE level2_symbol = %s
            AND level3_type = 'L1'
            """
            
            cursor = self.conn.cursor()
            cursor.execute(query, (symbol,))
            result = cursor.fetchone()
            cursor.close()
            
            if result:
                return {
                    'start': result[0],
                    'end': result[1]
                }
            return None
            
        except Exception as e:
            logger.error(f"✗ 获取时间范围失败: {e}")
            return None

    def get_available_dates(self):
        """获取所有有数据的交易日（降序）"""
        try:
            query = """
            SELECT DISTINCT level1_date
            FROM market_data
            WHERE level3_type = 'L1'
              AND level1_date IS NOT NULL
              AND latest_price IS NOT NULL
            ORDER BY level1_date DESC
            """

            cursor = self.conn.cursor()
            cursor.execute(query)
            rows = cursor.fetchall()
            cursor.close()

            dates = [row[0].strftime('%Y-%m-%d') for row in rows if row[0] is not None]
            logger.info(f"✓ 找到{len(dates)}个交易日")
            return dates
        except Exception as e:
            logger.error(f"✗ 获取日期列表失败: {e}")
            return []

    def get_symbols_by_date(self, date):
        """获取指定交易日的标的列表（排除SYSTEM）"""
        try:
            query = """
            SELECT DISTINCT level2_symbol
            FROM market_data
            WHERE level1_date = %s::date
              AND level3_type = 'L1'
              AND level2_symbol != 'SYSTEM'
            ORDER BY level2_symbol
            """

            cursor = self.conn.cursor()
            cursor.execute(query, (date,))
            symbols = [row[0] for row in cursor.fetchall()]
            cursor.close()

            logger.info(f"✓ {date} 找到{len(symbols)}个标的")
            return symbols
        except Exception as e:
            logger.error(f"✗ 获取指定日期标的失败: {e}")
            return []
            
    def save_backtest_result(self, result_data):
        """
        保存回测结果
        
        Args:
            result_data: 回测结果字典
        """
        try:
            query = """
            INSERT INTO backtest_results (
                backtest_name, symbol, start_date, end_date,
                initial_capital, final_capital, total_return,
                sharpe_ratio, max_drawdown, win_rate,
                total_trades, win_trades, lose_trades,
                avg_win, avg_loss, profit_factor,
                config_json, trades_json, equity_curve_json,
                created_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            RETURNING id
            """
            
            import json
            
            cursor = self.conn.cursor()
            cursor.execute(query, (
                result_data['backtest_name'],
                result_data['symbol'],
                result_data['start_date'],
                result_data['end_date'],
                result_data['initial_capital'],
                result_data['final_capital'],
                result_data['total_return'],
                result_data['sharpe_ratio'],
                result_data['max_drawdown'],
                result_data['win_rate'],
                result_data['total_trades'],
                result_data['win_trades'],
                result_data['lose_trades'],
                result_data['avg_win'],
                result_data['avg_loss'],
                result_data['profit_factor'],
                json.dumps(result_data.get('config', {})),
                json.dumps(result_data.get('trades', [])),
                json.dumps(result_data.get('equity_curve', [])),
                datetime.now()
            ))
            
            backtest_id = cursor.fetchone()[0]
            self.conn.commit()
            cursor.close()
            
            logger.info(f"✓ 回测结果已保存: ID={backtest_id}")
            return backtest_id
            
        except Exception as e:
            logger.error(f"✗ 保存回测结果失败: {e}")
            self.conn.rollback()
            return None
            
    def close(self):
        """关闭数据库连接"""
        if self.conn:
            self.conn.close()
            logger.info("✓ 数据库连接已关闭")


