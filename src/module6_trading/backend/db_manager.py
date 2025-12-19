#!/usr/bin/env python
# coding: utf-8
"""
数据库管理器 - Module 6 交易系统
负责读取实时数据、因子值、订阅列表
"""
import os
os.environ['PGCLIENTENCODING'] = 'UTF8'

# 优先使用psycopg3，回退到psycopg2
try:
    import psycopg
    USING_PSYCOPG3 = True
except ImportError:
    import psycopg2 as psycopg
    import psycopg2.extras
    USING_PSYCOPG3 = False

import pandas as pd
from datetime import datetime, timedelta
import logging

logger = logging.getLogger(__name__)


class DatabaseManager:
    """数据库管理器"""
    
    def __init__(self, db_config):
        """初始化数据库连接"""
        self.config = db_config
        self.conn = None
        self._connect()
        self.ensure_schema()
        
    def _connect(self):
        """建立数据库连接"""
        try:
            host = self.config.get('host', 'localhost')
            port = self.config.get('port', 5432)
            dbname = self.config.get('dbname', self.config.get('database', 'trading_db'))
            user = self.config.get('user', 'postgres')
            password = self.config.get('password', 'postgres')
            
            dsn = f"host={host} port={port} dbname={dbname} user={user} password={password}"
            
            if USING_PSYCOPG3:
                self.conn = psycopg.connect(dsn)
            else:
                self.conn = psycopg.connect(dsn)
            
            logger.info("数据库连接成功")
        except Exception as e:
            logger.error(f"数据库连接失败: {e}")
            raise
            
    def get_subscribed_symbols(self):
        """
        从Module 1获取订阅的标的列表
        
        Returns:
            list: 标的代码列表
        """
        try:
            cursor = self.conn.cursor()
            window_days = 3

            # 优先从 factor_values 获取最近有因子数据的标的列表
            cursor.execute("""
                SELECT DISTINCT symbol
                FROM factor_values
                WHERE timestamp >= NOW() - INTERVAL %s
                ORDER BY symbol
            """, (f"{window_days} days",))
            symbols = [row[0] for row in cursor.fetchall()]

            if not symbols:
                # 回退到 market_data 的 INFO 层
                cursor.execute("""
                    WITH latest AS (
                        SELECT MAX(level1_date) AS trade_date
                        FROM market_data
                        WHERE level3_type = 'INFO'
                    )
                    SELECT DISTINCT md.level2_symbol
                    FROM market_data md
                    JOIN latest lt ON md.level1_date = lt.trade_date
                    WHERE md.level3_type = 'INFO'
                    ORDER BY md.level2_symbol
                """)
                symbols = [row[0] for row in cursor.fetchall()]

            cursor.close()

            logger.info(f"✓ 获取订阅标的: {len(symbols)}个")
            return symbols

        except Exception as e:
            logger.error(f"✗ 获取订阅标的失败: {e}")
            return []
            
    def get_latest_market_data(self, symbol, seconds=60):
        """
        获取标的最近N秒的L1数据
        
        Args:
            symbol: 标的代码
            seconds: 秒数
            
        Returns:
            DataFrame: 行情数据
        """
        try:
            query = """
            SELECT 
                push_time,
                latest_price,
                volume,
                turnover,
                high_price,
                low_price,
                open_price,
                prev_close_price,
                bid_price_1, bid_qty_1,
                ask_price_1, ask_qty_1
            FROM market_data
            WHERE level2_symbol = %s
            AND level3_type = 'L1'
            AND push_time >= NOW() - INTERVAL '%s seconds'
            ORDER BY push_time
            """
            
            df = pd.read_sql_query(
                query,
                self.conn,
                params=(symbol, seconds)
            )
            
            return df
            
        except Exception as e:
            logger.error(f"✗ 获取{symbol}行情数据失败: {e}")
            return pd.DataFrame()
            
    def get_latest_factors(self, symbol, seconds=300):
        """
        获取标的最近N秒的因子值
        
        Args:
            symbol: 标的代码
            seconds: 秒数
            
        Returns:
            DataFrame: 因子数据，索引为timestamp，列为因子名
        """
        try:
            query = """
            SELECT 
                timestamp,
                factor_name,
                factor_value
            FROM factor_values
            WHERE symbol = %s
            AND timestamp >= NOW() - INTERVAL '%s seconds'
            ORDER BY timestamp
            """
            
            df = pd.read_sql_query(
                query,
                self.conn,
                params=(symbol, seconds)
            )
            
            if df.empty:
                return pd.DataFrame()
                
            # 转换为宽格式
            df_pivot = df.pivot(index='timestamp', columns='factor_name', values='factor_value')
            
            return df_pivot
            
        except Exception as e:
            logger.error(f"✗ 获取{symbol}因子数据失败: {e}")
            return pd.DataFrame()
            
    def save_trade_record(self, trade_data):
        """
        保存交易记录
        
        Args:
            trade_data: 交易记录字典
        """
        try:
            query = """
            INSERT INTO trading_orders (
                symbol, order_type, quantity, price,
                executed_time, trade_source, signal_strength,
                factors_json, status, commission, slippage,
                pnl, created_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            RETURNING id
            """
            
            import json
            
            cursor = self.conn.cursor()
            cursor.execute(query, (
                trade_data['symbol'],
                trade_data['order_type'],
                trade_data['quantity'],
                trade_data['price'],
                trade_data['executed_time'],
                trade_data.get('trade_source', 'auto'),
                trade_data.get('signal_strength', 0),
                json.dumps(trade_data.get('factors', {})),
                trade_data.get('status', 'filled'),
                trade_data.get('commission', 0),
                trade_data.get('slippage', 0),
                trade_data.get('pnl', 0),
                datetime.now()
            ))
            
            order_id = cursor.fetchone()[0]
            self.conn.commit()
            cursor.close()
            
            logger.info(f"✓ 交易记录已保存: ID={order_id}")
            return order_id
            
        except Exception as e:
            logger.error(f"✗ 保存交易记录失败: {e}")
            self.conn.rollback()
            return None
            
    def get_current_positions(self):
        """
        获取当前持仓
        
        Returns:
            list: 持仓列表
        """
        try:
            query = """
            SELECT 
                symbol,
                quantity,
                avg_price,
                current_price,
                pnl,
                pnl_pct,
                hold_time,
                entry_time,
                signal_strength
            FROM positions
            WHERE status = 'open'
            ORDER BY entry_time DESC
            """
            
            cursor = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cursor.execute(query)
            positions = cursor.fetchall()
            cursor.close()
            
            return [dict(p) for p in positions]
            
        except Exception as e:
            logger.error(f"✗ 获取持仓失败: {e}")
            return []
            
    def update_position(self, symbol, updates):
        """
        更新持仓信息
        
        Args:
            symbol: 标的代码
            updates: 更新字典
        """
        try:
            set_clause = ', '.join([f"{k} = %s" for k in updates.keys()])
            query = f"""
            UPDATE positions
            SET {set_clause}
            WHERE symbol = %s AND status = 'open'
            """
            
            cursor = self.conn.cursor()
            cursor.execute(query, list(updates.values()) + [symbol])
            self.conn.commit()
            cursor.close()
            
        except Exception as e:
            logger.error(f"✗ 更新持仓失败: {e}")
            self.conn.rollback()
            
    def close_position(self, symbol, close_price, close_reason):
        """
        平仓
        
        Args:
            symbol: 标的代码
            close_price: 平仓价格
            close_reason: 平仓原因
        """
        try:
            query = """
            UPDATE positions
            SET status = 'closed',
                current_price = %s,
                close_time = %s,
                close_reason = %s,
                pnl = (current_price - avg_price) * quantity,
                pnl_pct = (current_price - avg_price) / avg_price
            WHERE symbol = %s AND status = 'open'
            """
            
            cursor = self.conn.cursor()
            cursor.execute(query, (close_price, datetime.now(), close_reason, symbol))
            self.conn.commit()
            cursor.close()
            
            logger.info(f"✓ 平仓成功: {symbol} @ {close_price}")
            
        except Exception as e:
            logger.error(f"✗ 平仓失败: {e}")
            self.conn.rollback()

    def ensure_schema(self):
        """确保交易相关表结构满足当前版本要求"""
        if not self.conn:
            return

        try:
            cursor = self.conn.cursor()

            # 创建交易会话表（若不存在）
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS trading_sessions (
                    id SERIAL PRIMARY KEY,
                    session_id VARCHAR(50) UNIQUE NOT NULL,
                    session_name VARCHAR(100),
                    session_type VARCHAR(20) DEFAULT 'live',
                    status VARCHAR(20) DEFAULT 'active',
                    start_time TIMESTAMP NOT NULL,
                    end_time TIMESTAMP,
                    initial_capital DECIMAL(15,2) NOT NULL,
                    final_capital DECIMAL(15,2),
                    total_pnl DECIMAL(15,2) DEFAULT 0,
                    total_return_pct DECIMAL(10,4) DEFAULT 0,
                    total_trades INTEGER DEFAULT 0,
                    winning_trades INTEGER DEFAULT 0,
                    losing_trades INTEGER DEFAULT 0,
                    max_drawdown DECIMAL(10,4) DEFAULT 0,
                    sharpe_ratio DECIMAL(10,4) DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # trading_orders 所需字段补齐
            alter_orders = [
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS executed_time TIMESTAMP",
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS trade_source VARCHAR(50) DEFAULT 'auto'",
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS signal_strength DECIMAL(10,4) DEFAULT 0",
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS factors_json JSONB",
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS status VARCHAR(20) DEFAULT 'filled'",
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS commission DECIMAL(12,4) DEFAULT 0",
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS slippage DECIMAL(12,4) DEFAULT 0",
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS pnl DECIMAL(15,2) DEFAULT 0",
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS pnl_pct DECIMAL(10,4) DEFAULT 0",
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS hold_duration INTEGER DEFAULT 0",
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS entry_time TIMESTAMP",
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS exit_time TIMESTAMP",
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS composite_score DECIMAL(10,4) DEFAULT 0",
                "ALTER TABLE trading_orders ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
            ]
            for stmt in alter_orders:
                cursor.execute(stmt)

            # positions 所需字段补齐
            alter_positions = [
                "ALTER TABLE positions ADD COLUMN IF NOT EXISTS current_price DECIMAL(10,3)",
                "ALTER TABLE positions ADD COLUMN IF NOT EXISTS pnl DECIMAL(15,2) DEFAULT 0",
                "ALTER TABLE positions ADD COLUMN IF NOT EXISTS pnl_pct DECIMAL(10,4) DEFAULT 0",
                "ALTER TABLE positions ADD COLUMN IF NOT EXISTS hold_time INTEGER DEFAULT 0",
                "ALTER TABLE positions ADD COLUMN IF NOT EXISTS entry_time TIMESTAMP",
                "ALTER TABLE positions ADD COLUMN IF NOT EXISTS signal_strength DECIMAL(10,4) DEFAULT 0",
                "ALTER TABLE positions ADD COLUMN IF NOT EXISTS composite_score DECIMAL(10,4) DEFAULT 0",
                "ALTER TABLE positions ADD COLUMN IF NOT EXISTS status VARCHAR(20) DEFAULT 'open'",
                "ALTER TABLE positions ADD COLUMN IF NOT EXISTS close_time TIMESTAMP",
                "ALTER TABLE positions ADD COLUMN IF NOT EXISTS close_reason VARCHAR(50)",
                "ALTER TABLE positions ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
            ]
            for stmt in alter_positions:
                cursor.execute(stmt)

            self.conn.commit()
            cursor.close()
            logger.debug("✓ 交易相关表结构检查完成")
        except Exception as e:
            logger.error(f"✗ 校验交易表结构失败: {e}")
            if self.conn:
                self.conn.rollback()
            
    def close(self):
        """关闭数据库连接"""
        if self.conn:
            self.conn.close()
            logger.info("✓ 数据库连接已关闭")

