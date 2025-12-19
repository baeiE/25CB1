#!/usr/bin/env python
# coding: utf-8
"""
数据库管理器
负责从Module 2的数据表中读取行情数据，并存储因子计算结果
"""
import logging
import psycopg2
import psycopg2.extras
import pandas as pd
from pandas.api.types import is_datetime64tz_dtype
import json
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

logger = logging.getLogger(__name__)

class DatabaseManager:
    """数据库管理器"""
    
    def __init__(self, config: dict):
        """
        初始化数据库管理器
        
        Args:
            config: 数据库配置字典
        """
        self.config = config
        self.conn: Optional[psycopg2.extensions.connection] = None
        self.market_conn: Optional[psycopg2.extensions.connection] = None
        self._connect()
        self._connect_market()
        self._ensure_tables()
    
    def _connect(self):
        """建立数据库连接"""
        try:
            self.conn = psycopg2.connect(
                host=self.config.get('host', 'localhost'),
                port=self.config.get('port', 5432),
                database=self.config.get('database', 'financial_data'),
                user=self.config.get('user', 'postgres'),
                password=self.config.get('password', 'postgres'),
                client_encoding='UTF8'
            )
            # 设置较长的超时时间（5分钟）避免复杂查询被中断
            cur = self.conn.cursor()
            cur.execute('SET statement_timeout = 300000')  # 5分钟
            cur.execute('SET lock_timeout = 60000')  # 1分钟
            self.conn.commit()
            cur.close()
            logger.info("✓ 数据库连接成功")
        except Exception as e:
            logger.error(f"✗ 数据库连接失败: {e}")
            raise

    def _connect_market(self):
        """建立行情源数据库连接（若未配置则复用主连接）"""
        try:
            src = (self.config.get('symbols') or {}).get('market_source') or {}
            # 若未提供必要信息，则复用主连接
            if not src or not src.get('database'):
                self.market_conn = self.conn
                logger.info("✓ 行情源连接复用主库连接")
                return
            self.market_conn = psycopg2.connect(
                host=src.get('host', self.config.get('host', 'localhost')),
                port=src.get('port', self.config.get('port', 5432)),
                database=src.get('database', self.config.get('database', 'financial_data')),
                user=src.get('user', self.config.get('user', 'postgres')),
                password=src.get('password', self.config.get('password', 'postgres')),
                client_encoding='UTF8'
            )
            logger.info("✓ 行情源数据库连接成功")
        except Exception as e:
            logger.warning(f"⚠ 无法连接行情源数据库，回退使用主连接: {e}")
            self.market_conn = self.conn
    
    def _ensure_tables(self):
        """确保因子值表存在"""
        try:
            with self.conn.cursor() as cur:
                # 创建因子值表
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS factor_values (
                        id SERIAL PRIMARY KEY,
                        symbol VARCHAR(20) NOT NULL,
                        timestamp TIMESTAMP NOT NULL,
                        factor_name VARCHAR(50) NOT NULL,
                        factor_value DOUBLE PRECISION,
                        factor_category VARCHAR(20),
                            calculation_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(symbol, timestamp, factor_name)
                    )
                """)
                # 兼容老库：补全缺失列
                cur.execute(
                    """
                    ALTER TABLE factor_values
                    ADD COLUMN IF NOT EXISTS calculation_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    """
                )
                
                # 创建索引
                cur.execute("""
                    CREATE INDEX IF NOT EXISTS idx_factor_symbol_time 
                    ON factor_values(symbol, timestamp)
                """)
                
                cur.execute("""
                    CREATE INDEX IF NOT EXISTS idx_factor_name 
                    ON factor_values(factor_name)
                """)

                # 确保factor_value列为DOUBLE PRECISION，避免DECIMAL精度溢出
                cur.execute(
                    """
                    DO $$
                    BEGIN
                        IF EXISTS (
                            SELECT 1
                            FROM information_schema.columns
                            WHERE table_schema = 'public'
                              AND table_name = 'factor_values'
                              AND column_name = 'factor_value'
                              AND data_type <> 'double precision'
                        ) THEN
                            ALTER TABLE factor_values
                            ALTER COLUMN factor_value
                            TYPE DOUBLE PRECISION
                            USING factor_value::DOUBLE PRECISION;
                        END IF;
                    END$$;
                    """
                )
                
                self.conn.commit()
                logger.info("✓ 因子值表已就绪")
        except Exception as e:
            logger.error(f"✗ 创建表失败: {e}")
            self.conn.rollback()
            raise
    
    def load_l1_data(self, symbol: str, start_time: datetime, end_time: datetime) -> pd.DataFrame:
        """
        加载L1行情数据
        
        Args:
            symbol: 标的代码（如 113039.SH）
            start_time: 开始时间
            end_time: 结束时间
        
        Returns:
            DataFrame包含: timestamp, price, volume, turnover等
        """
        try:
            # 优化查询：使用索引友好的查询顺序，添加超时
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
                LIMIT 50000
            """
            
            # 如果跨天，使用日期范围查询
            if start_time.date() != end_time.date():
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
                    AND level1_date >= %s::date
                    AND level1_date <= %s::date
                    AND latest_price IS NOT NULL
                    ORDER BY level1_date, level4_seq
                    LIMIT 50000
                """
                params = (symbol, start_time.date(), end_time.date())
            else:
                params = (symbol, start_time.date())

            # 设置查询超时
            cursor = self.market_conn.cursor()
            cursor.execute("SET statement_timeout = '30s'")
            cursor.close()

            df = pd.read_sql(
                query,
                self.market_conn,
                params=params,
                parse_dates=['timestamp']
            )
            
            if df.empty:
                logger.warning(f"⚠️ 未找到 {symbol} 在 {start_time} - {end_time} 的L1数据")
            else:
                # 统一为无时区时间戳，避免合并时区冲突
                if 'timestamp' in df.columns:
                    try:
                        if is_datetime64tz_dtype(df['timestamp']):
                            df['timestamp'] = df['timestamp'].dt.tz_localize(None)
                        else:
                            df['timestamp'] = pd.to_datetime(df['timestamp'])
                        df = df.sort_values('timestamp')
                    except Exception:
                        pass
                logger.info(f"✓ 加载 {symbol} L1数据: {len(df)} 条")
            
            return df
            
        except Exception as e:
            logger.error(f"✗ 加载L1数据失败: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return pd.DataFrame()
    
    def load_l2_data(self, symbol: str, start_time: datetime, end_time: datetime) -> pd.DataFrame:
        """
        加载L2逐笔数据
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
        
        Returns:
            DataFrame包含: timestamp, price, volume, trade_type等
        """
        try:
            # 优化查询：单日查询优先使用日期等值查询
            if start_time.date() == end_time.date():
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
                    LIMIT 100000
                """
                params = (symbol, start_time.date())
            else:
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
                    AND level1_date >= %s::date
                    AND level1_date <= %s::date
                    AND trade_price IS NOT NULL
                    ORDER BY level1_date, level4_seq
                    LIMIT 100000
                """
                params = (symbol, start_time.date(), end_time.date())

            # 设置查询超时
            cursor = self.market_conn.cursor()
            cursor.execute("SET statement_timeout = '30s'")
            cursor.close()

            df = pd.read_sql(
                query,
                self.market_conn,
                params=params,
                parse_dates=['timestamp']
            )
            
            if not df.empty:
                # 统一为无时区时间戳
                if 'timestamp' in df.columns:
                    try:
                        if is_datetime64tz_dtype(df['timestamp']):
                            df['timestamp'] = df['timestamp'].dt.tz_localize(None)
                        else:
                            df['timestamp'] = pd.to_datetime(df['timestamp'])
                        df = df.sort_values('timestamp')
                    except Exception:
                        pass
                logger.info(f"✓ 加载 {symbol} L2数据: {len(df)} 条")
            
            return df
            
        except Exception as e:
            logger.error(f"✗ 加载L2数据失败: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return pd.DataFrame()
    
    def load_order_book(self, symbol: str, start_time: datetime, end_time: datetime) -> pd.DataFrame:
        """
        加载订单簿数据（五档/十档）
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
        
        Returns:
            DataFrame包含: timestamp, side, level5_position, price, volume
        """
        try:
            query = """
                SELECT 
                    obd.level1_date,
                    obd.side,
                    obd.level5_position as level,
                    obd.price,
                    obd.quantity as volume
                FROM order_book_detail obd
                WHERE obd.level2_symbol = %s
                AND obd.level1_date BETWEEN %s::date AND %s::date
                ORDER BY obd.level1_date, obd.side, obd.level5_position
            """

            df = pd.read_sql(
                query,
                self.market_conn,
                params=(symbol, start_time.date(), end_time.date())
            )
            # 合成 timestamp 列为当日 09:30，满足下游时间索引需求
            if not df.empty and 'level1_date' in df.columns:
                df['timestamp'] = pd.to_datetime(df['level1_date'].astype(str) + ' 09:30:00')
                df = df.drop(columns=['level1_date'])
                try:
                    df = df.sort_values('timestamp')
                except Exception:
                    pass
            
            if not df.empty:
                logger.info(f"✓ 加载 {symbol} 订单簿数据: {len(df)} 条")
            
            return df
            
        except Exception as e:
            logger.error(f"✗ 加载订单簿数据失败: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return pd.DataFrame()
    
    def save_factors(self, symbol: str, factors_df: pd.DataFrame) -> int:
        """
        保存因子值到数据库
        
        Args:
            symbol: 标的代码
            factors_df: DataFrame包含 timestamp, factor_name, factor_value, factor_category
        
        Returns:
            保存的记录数
        """
        try:
            if factors_df.empty:
                return 0
            
            # 准备数据
            records = []
            for _, row in factors_df.iterrows():
                # 确保使用原生 Python datetime，避免部分驱动不兼容 pandas.Timestamp
                ts = row['timestamp']
                try:
                    if isinstance(ts, pd.Timestamp):
                        ts = ts.to_pydatetime()
                except Exception:
                    pass
                records.append((
                    symbol,
                    ts,
                    str(row['factor_name']),
                    float(row['factor_value']) if pd.notna(row['factor_value']) else None,
                    row.get('factor_category', '')
                ))
            
            # 批量插入（使用ON CONFLICT更新）
            try:
                with self.conn.cursor() as cur:
                    psycopg2.extras.execute_values(
                        cur,
                        """
                        INSERT INTO factor_values 
                            (symbol, timestamp, factor_name, factor_value, factor_category)
                        VALUES %s
                        ON CONFLICT (symbol, timestamp, factor_name) 
                        DO UPDATE SET 
                            factor_value = EXCLUDED.factor_value,
                            calculation_time = CURRENT_TIMESTAMP
                        """,
                        records,
                        page_size=1000
                    )
                self.conn.commit()
                logger.info(f"✓ 保存 {symbol} 因子值: {len(records)} 条")
                return len(records)
            except Exception as e:
                logger.warning(f"批量插入失败，转单条重试: {e}")
                
                # 关键修复：先回滚事务
                self.conn.rollback()
                
                # 逐条回退方案，尽量保证数据可写入
                saved = 0
                with self.conn.cursor() as cur:
                    for rec in records:
                        try:
                            cur.execute(
                                """
                                INSERT INTO factor_values (symbol, timestamp, factor_name, factor_value, factor_category)
                                VALUES (%s, %s, %s, %s, %s)
                                ON CONFLICT (symbol, timestamp, factor_name)
                                DO UPDATE SET factor_value = EXCLUDED.factor_value,
                                              calculation_time = CURRENT_TIMESTAMP
                                """,
                                rec
                            )
                            saved += 1
                            
                            # 每1000条提交一次，避免事务过大
                            if saved % 1000 == 0:
                                self.conn.commit()
                                logger.debug(f"已提交 {saved} 条")
                                
                        except Exception as ie:
                            logger.error(f"单条写入失败: {ie}")
                            self.conn.rollback()  # 单条失败也要回滚
                
                # 最后提交剩余的
                self.conn.commit()
                logger.info(f"✓ 单条重试写入 {symbol}: {saved}/{len(records)} 条")
                return saved
                
        except Exception as e:
            logger.error(f"✗ 保存因子值失败: {e}")
            self.conn.rollback()
            return 0
    
    def get_factor_values(self, symbol: str, factor_names: List[str], 
                         start_time: datetime, end_time: datetime) -> pd.DataFrame:
        """
        查询因子值
        
        Args:
            symbol: 标的代码
            factor_names: 因子名称列表
            start_time: 开始时间
            end_time: 结束时间
        
        Returns:
            DataFrame包含因子值
        """
        try:
            placeholders = ','.join(['%s'] * len(factor_names))
            query = f"""
                SELECT 
                    timestamp,
                    factor_name,
                    factor_value,
                    factor_category
                FROM factor_values
                WHERE symbol = %s
                AND factor_name IN ({placeholders})
                AND timestamp BETWEEN %s AND %s
                ORDER BY timestamp, factor_name
            """
            
            params = [symbol] + factor_names + [start_time, end_time]
            
            df = pd.read_sql(
                query,
                self.conn,
                params=params,
                parse_dates=['timestamp']
            )
            
            return df
            
        except Exception as e:
            logger.error(f"✗ 查询因子值失败: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return pd.DataFrame()
    
    def get_available_symbols(self, start_date: datetime, end_date: datetime) -> List[str]:
        """
        获取有数据的标的列表
        
        Args:
            start_date: 开始日期
            end_date: 结束日期
        
        Returns:
            标的代码列表
        """
        try:
            # 从配置读取符号表与列映射（若无则使用默认）
            source_table = self.config.get('symbols', {}).get('source_table', 'market_data')
            symbol_col = self.config.get('symbols', {}).get('symbol_col', 'level2_symbol')
            date_col = self.config.get('symbols', {}).get('date_col', 'level1_date')
            type_col = self.config.get('symbols', {}).get('type_col', 'level3_type')
            l1_type = self.config.get('symbols', {}).get('l1_type_value', 'L1')

            # 方案A：从行情表/视图读取
            query_a = f"""
                SELECT DISTINCT {symbol_col}
                FROM {source_table}
                WHERE {date_col} BETWEEN %s AND %s
                AND {type_col} = %s
                ORDER BY {symbol_col}
            """

            # 优先使用行情源连接
            with self.market_conn.cursor() as cur:
                cur.execute(query_a, (start_date.date(), end_date.date(), l1_type))
                symbols = [row[0] for row in cur.fetchall()]
            if symbols:
                return symbols

        except Exception as e:
            logger.warning(f"A通道(行情表)获取标的失败: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass

        # 方案D：MODULE2 HTTP 兜底（受配置开关控制）
        try:
            fallback_enabled = bool(self.config.get('symbols', {}).get('module2_fallback_enabled', False))
            if fallback_enabled:
                import requests
                base_url = (
                    self.config.get('symbols', {}).get('module2_base_url')
                    or self.config.get('integrations', {}).get('module2_base_url')
                    or 'http://127.0.0.1:8002'
                )
                url = base_url.rstrip('/') + '/api/symbols'
                resp = requests.get(url, timeout=3)
                if resp.status_code == 200:
                    payload = resp.json()
                    data = payload.get('data', payload)
                    if isinstance(data, list) and data:
                        return [str(s) for s in data]
        except Exception as e:
            logger.warning(f"D通道(MODULE2 HTTP)获取标的失败: {e}")

        # 方案B：从因子结果表兜底
        try:
            query_b = """
                SELECT DISTINCT symbol
                FROM factor_values
                WHERE timestamp BETWEEN %s AND %s
                ORDER BY symbol
            """
            with self.conn.cursor() as cur:
                cur.execute(query_b, (start_date, end_date))
                symbols = [row[0] for row in cur.fetchall()]
            if symbols:
                return symbols
        except Exception as e:
            logger.warning(f"B通道(因子结果)获取标的失败: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass

        # 方案C：可选 symbols 表（若存在）
        try:
            with self.conn.cursor() as cur:
                cur.execute("SELECT to_regclass('public.symbols')")
                exists = cur.fetchone()[0]
            if exists:
                with self.conn.cursor() as cur:
                    cur.execute("SELECT DISTINCT symbol FROM symbols ORDER BY symbol")
                    return [row[0] for row in cur.fetchall()]
        except Exception as e:
            logger.warning(f"C通道(symbols表)获取标的失败: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass

        return []
    
    def get_symbols_with_data(self, start_time: datetime, end_time: datetime) -> List[str]:
        """
        获取指定时间范围内有数据的所有标的
        
        Args:
            start_time: 开始时间
            end_time: 结束时间
        
        Returns:
            List[str]: 标的代码列表
        """
        try:
            # 从配置读取表名和列名
            source_table = self.config.get('symbols', {}).get('source_table', 'market_data')
            symbol_col = self.config.get('symbols', {}).get('symbol_col', 'level2_symbol')
            
            query = f"""
                SELECT DISTINCT {symbol_col}
                FROM {source_table}
                WHERE level1_date >= %s::date
                  AND level1_date <= %s::date
                ORDER BY {symbol_col}
            """
            
            # 使用行情源连接
            with self.market_conn.cursor() as cur:
                cur.execute(query, (start_time.date(), end_time.date()))
                symbols = [row[0] for row in cur.fetchall()]
            
            logger.info(f"✓ 找到 {len(symbols)} 个有数据的标的 ({start_time.date()} ~ {end_time.date()})")
            return symbols
            
        except Exception as e:
            logger.error(f"获取标的列表失败: {e}")
            try:
                self.market_conn.rollback()
            except Exception:
                pass
            return []
    
    def close(self):
        """关闭数据库连接"""
        if self.conn:
            self.conn.close()
            logger.info("✓ 数据库连接已关闭")
    
    # ==================== 因子定义管理 ====================
    
    def get_factor_definitions(self, category: str = None, is_active: bool = True, 
                               page: int = 1, page_size: int = 100) -> List[Dict]:
        """
        获取因子定义列表
        
        Args:
            category: 因子类别过滤
            is_active: 是否只返回活跃因子
            page: 页码(从1开始)
            page_size: 每页数量
        
        Returns:
            因子定义列表
        """
        try:
            conditions = []
            params = []
            
            if is_active is not None:
                conditions.append("is_active = %s")
                params.append(1 if is_active else 0)
            
            if category:
                conditions.append("factor_category = %s")
                params.append(category)
            
            where_clause = " AND ".join(conditions) if conditions else "1=1"
            offset = (page - 1) * page_size
            
            query = f"""
                SELECT 
                    id, factor_code, factor_name_cn, factor_category,
                    description, formula, parameters, is_active,
                    file_path, storage_type, data_source, data_requirements,
                    created_at, updated_at
                FROM factor_definitions
                WHERE {where_clause}
                ORDER BY factor_category, factor_code
                LIMIT %s OFFSET %s
            """
            
            params.extend([page_size, offset])
            
            with self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(query, params)
                results = cur.fetchall()
                
                # 转换为字典列表
                factors = []
                for row in results:
                    factor = dict(row)
                    # 解析JSON参数
                    if factor.get('parameters'):
                        try:
                            factor['parameters'] = json.loads(factor['parameters'])
                        except:
                            factor['parameters'] = {}
                    factors.append(factor)
                
                return factors
                
        except Exception as e:
            logger.error(f"✗ 获取因子定义失败: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return []
    
    def get_factor_definition_by_id(self, factor_id: int) -> Optional[Dict]:
        """
        根据ID获取因子定义
        
        Args:
            factor_id: 因子ID
        
        Returns:
            因子定义字典
        """
        try:
            query = """
                SELECT 
                    id, factor_code, factor_name_cn, factor_category,
                    description, formula, parameters, is_active,
                    file_path, storage_type, data_source, data_requirements,
                    created_at, updated_at
                FROM factor_definitions
                WHERE id = %s
            """
            
            with self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(query, (factor_id,))
                row = cur.fetchone()
                
                if row:
                    factor = dict(row)
                    if factor.get('parameters'):
                        try:
                            factor['parameters'] = json.loads(factor['parameters'])
                        except:
                            factor['parameters'] = {}
                    return factor
                
                return None
                
        except Exception as e:
            logger.error(f"✗ 获取因子定义失败: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return None
    
    def get_factor_definition_by_code(self, factor_code: str) -> Optional[Dict]:
        """
        根据因子代码获取因子定义
        
        Args:
            factor_code: 因子代码
        
        Returns:
            因子定义字典
        """
        try:
            query = """
                SELECT 
                    id, factor_code, factor_name_cn, factor_category,
                    description, formula, parameters, is_active,
                    file_path, storage_type, data_source, data_requirements,
                    created_at, updated_at
                FROM factor_definitions
                WHERE factor_code = %s
            """
            
            with self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(query, (factor_code,))
                row = cur.fetchone()
                
                if row:
                    factor = dict(row)
                    if factor.get('parameters'):
                        try:
                            factor['parameters'] = json.loads(factor['parameters'])
                        except:
                            factor['parameters'] = {}
                    return factor
                
                return None
                
        except Exception as e:
            logger.error(f"✗ 获取因子定义失败: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return None
    
    def create_factor_definition(self, factor_data: Dict) -> Optional[int]:
        """
        创建因子定义
        
        Args:
            factor_data: 因子数据字典
        
        Returns:
            新创建的因子ID
        """
        try:
            # 准备参数JSON
            parameters_json = json.dumps(factor_data.get('parameters', {}))
            
            query = """
                INSERT INTO factor_definitions 
                (factor_code, factor_name_cn, factor_category, description, 
                 formula, parameters, is_active, file_path, storage_type, data_source, data_requirements)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            """
            
            with self.conn.cursor() as cur:
                cur.execute(query, (
                    factor_data['factor_code'],
                    factor_data['factor_name_cn'],
                    factor_data['factor_category'],
                    factor_data.get('description', ''),
                    factor_data.get('formula', ''),
                    parameters_json,
                    1 if factor_data.get('is_active', True) else 0,
                    factor_data.get('file_path', ''),
                    factor_data.get('storage_type', 'database'),
                    factor_data.get('data_source', None),
                    factor_data.get('data_requirements', None)
                ))
                
                factor_id = cur.fetchone()[0]
                self.conn.commit()
                logger.info(f"✓ 创建因子定义: {factor_data['factor_code']} (ID: {factor_id})")
                return factor_id
                
        except Exception as e:
            logger.error(f"✗ 创建因子定义失败: {e}")
            self.conn.rollback()
            return None
    
    def update_factor_definition(self, factor_id: int, factor_data: Dict) -> bool:
        """
        更新因子定义
        
        Args:
            factor_id: 因子ID
            factor_data: 更新的因子数据
        
        Returns:
            是否成功
        """
        try:
            # 准备更新字段
            fields = []
            params = []
            
            if 'factor_code' in factor_data:
                fields.append("factor_code = %s")
                params.append(factor_data['factor_code'])
            
            if 'factor_name_cn' in factor_data:
                fields.append("factor_name_cn = %s")
                params.append(factor_data['factor_name_cn'])
            
            if 'factor_category' in factor_data:
                fields.append("factor_category = %s")
                params.append(factor_data['factor_category'])
            
            if 'description' in factor_data:
                fields.append("description = %s")
                params.append(factor_data['description'])
            
            if 'formula' in factor_data:
                fields.append("formula = %s")
                params.append(factor_data['formula'])
            
            if 'parameters' in factor_data:
                fields.append("parameters = %s")
                params.append(json.dumps(factor_data['parameters']))
            
            if 'is_active' in factor_data:
                fields.append("is_active = %s")
                params.append(1 if factor_data['is_active'] else 0)
            
            if 'file_path' in factor_data:
                fields.append("file_path = %s")
                params.append(factor_data['file_path'])
            
            if 'storage_type' in factor_data:
                fields.append("storage_type = %s")
                params.append(factor_data['storage_type'])

            if 'data_source' in factor_data:
                fields.append("data_source = %s")
                params.append(factor_data['data_source'])

            if 'data_requirements' in factor_data:
                fields.append("data_requirements = %s")
                params.append(factor_data['data_requirements'])
            
            if not fields:
                return False
            
            fields.append("updated_at = CURRENT_TIMESTAMP")
            params.append(factor_id)
            
            query = f"""
                UPDATE factor_definitions
                SET {', '.join(fields)}
                WHERE id = %s
            """
            
            with self.conn.cursor() as cur:
                cur.execute(query, params)
                self.conn.commit()
                logger.info(f"✓ 更新因子定义: ID {factor_id}")
                return True
                
        except Exception as e:
            logger.error(f"✗ 更新因子定义失败: {e}")
            self.conn.rollback()
            return False
    
    def delete_factor_definition(self, factor_id: int, soft_delete: bool = True) -> bool:
        """
        删除因子定义
        
        Args:
            factor_id: 因子ID
            soft_delete: 是否软删除(设置is_active=0)
        
        Returns:
            是否成功
        """
        try:
            if soft_delete:
                query = "UPDATE factor_definitions SET is_active = 0 WHERE id = %s"
            else:
                query = "DELETE FROM factor_definitions WHERE id = %s"
            
            with self.conn.cursor() as cur:
                cur.execute(query, (factor_id,))
                self.conn.commit()
                logger.info(f"✓ 删除因子定义: ID {factor_id} ({'软删除' if soft_delete else '硬删除'})")
                return True
                
        except Exception as e:
            logger.error(f"✗ 删除因子定义失败: {e}")
            self.conn.rollback()
            return False
    
    def get_factor_groups(self) -> List[Dict]:
        """
        获取因子分组列表
        
        Returns:
            分组列表
        """
        try:
            query = """
                SELECT 
                    id, group_code, group_name_cn, parent_id, 
                    sort_order, icon, created_at
                FROM factor_groups
                ORDER BY sort_order, id
            """
            
            with self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(query)
                return [dict(row) for row in cur.fetchall()]
                
        except Exception as e:
            logger.error(f"✗ 获取因子分组失败: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return []
    
    def count_factors_by_category(self) -> Dict[str, int]:
        """
        统计各类别因子数量
        
        Returns:
            类别统计字典
        """
        try:
            query = """
                SELECT factor_category, COUNT(*) as count
                FROM factor_definitions
                WHERE is_active = 1
                GROUP BY factor_category
            """
            
            with self.conn.cursor() as cur:
                cur.execute(query)
                return {row[0]: row[1] for row in cur.fetchall()}
                
        except Exception as e:
            logger.error(f"✗ 统计因子数量失败: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return {}



