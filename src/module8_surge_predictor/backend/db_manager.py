#!/usr/bin/env python
# coding: utf-8
"""
数据库管理器
复用Module3的功能，并添加Module8专用方法
"""
import os
import sys
import psycopg2
import psycopg2.extras
from psycopg2.extras import RealDictCursor
import yaml
import logging
import pandas as pd
import json
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Any

logger = logging.getLogger(__name__)


class DatabaseManager:
    """数据库管理器"""
    
    def __init__(self, config_path='../../../configs/database.yaml'):
        """初始化数据库管理器"""
        self.config = self._load_config(config_path)
        self.conn = None
        logger.info("Database manager initialized")
    
    def _load_config(self, config_path):
        """加载数据库配置"""
        possible_paths = [
            config_path,
            'configs/database.yaml',
            '../../configs/database.yaml',
            '../../../configs/database.yaml'
        ]
        
        for path in possible_paths:
            try:
                if os.path.exists(path):
                    with open(path, 'r', encoding='utf-8') as f:
                        config = yaml.safe_load(f)
                        logger.info(f"✓ Loaded database config from: {path}")
                        if 'database' in config:
                            if 'postgresql' in config['database']:
                                return config['database']['postgresql']
                            else:
                                return config['database']
                        return config
            except Exception as e:
                continue
        
        # 默认配置
        logger.warning("Using default database config")
        return {
            'host': 'localhost',
            'port': 5432,
            'database': 'trading_db',
            'user': 'postgres',
            'password': 'postgres'
        }
    
    def get_connection(self):
        """获取数据库连接"""
        try:
            if self.conn is None or self.conn.closed:
                self.conn = psycopg2.connect(
                    host=self.config['host'],
                    port=self.config['port'],
                    database=self.config['database'],
                    user=self.config['user'],
                    password=self.config['password']
                )
                # 设置自动提交以避免事务挂起
                self.conn.autocommit = False
            
            # 检查连接是否有未完成的事务
            if self.conn.status != psycopg2.extensions.STATUS_READY:
                try:
                    self.conn.rollback()
                    logger.debug("Rolled back pending transaction")
                except:
                    pass
            
            return self.conn
        except Exception as e:
            logger.error(f"Failed to connect to database: {e}")
            return None
    
    def close(self):
        """关闭数据库连接"""
        if self.conn and not self.conn.closed:
            self.conn.close()
            logger.info("Database connection closed")
    
    def get_factor_data(
        self,
        symbol: str,
        start_time: datetime,
        end_time: datetime,
        factor_names: Optional[List[str]] = None,
        prefer_realtime: bool = True
    ) -> pd.DataFrame:
        """
        读取因子数据(支持多因子源)
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
            factor_names: 因子名称列表（None表示全部）
            prefer_realtime: 优先使用实时因子(calculation_method='realtime')
        
        Returns:
            DataFrame: 因子数据（timestamp × factor_name × factor_value）
        """
        conn = self.get_connection()
        if not conn:
            return pd.DataFrame()
        
        try:
            # 使用简单查询（避免 calculation_method 字段不存在导致的问题）
            if factor_names:
                query = """
                    SELECT timestamp, factor_name, factor_value
                    FROM factor_values
                    WHERE symbol = %s 
                      AND timestamp BETWEEN %s AND %s
                      AND factor_name = ANY(%s)
                    ORDER BY timestamp, factor_name
                """
                params = (symbol, start_time, end_time, factor_names)
            else:
                query = """
                    SELECT timestamp, factor_name, factor_value
                    FROM factor_values
                    WHERE symbol = %s 
                      AND timestamp BETWEEN %s AND %s
                    ORDER BY timestamp, factor_name
                """
                params = (symbol, start_time, end_time)
            
            df = pd.read_sql(query, conn, params=params)
            # 提交事务，防止连接保持在 idle in transaction 状态
            conn.commit()
            logger.info(f"✓ 读取到 {len(df)} 条因子数据")
            return df
            
        except Exception as e:
            logger.error(f"读取因子数据失败: {e}")
            try:
                conn.rollback()
            except:
                pass
            return pd.DataFrame()
    
    def batch_save_streaming_factors(self, records: List[Dict[str, Any]]) -> int:
        """
        批量保存流式因子数据（供Module2.5使用）
        
        Args:
            records: 因子记录列表，每个记录包含：
                - symbol: 标的代码
                - timestamp: 时间戳
                - factors: 因子字典 {factor_name: factor_value}
        
        Returns:
            int: 成功保存的记录数
        """
        if not records:
            return 0
        
        conn = self.get_connection()
        if not conn:
            logger.error("数据库连接失败，无法保存流式因子")
            return 0
        
        try:
            cursor = conn.cursor()
            
            # 确保factor_values表存在calculation_method字段
            try:
                cursor.execute("""
                    ALTER TABLE factor_values 
                    ADD COLUMN IF NOT EXISTS calculation_method VARCHAR(20) DEFAULT 'batch'
                """)
                conn.commit()
            except Exception as e:
                # 字段可能已存在，忽略错误
                conn.rollback()
                pass
            
            saved_count = 0
            
            # 批量插入因子数据
            for record in records:
                symbol = record.get('symbol')
                timestamp = record.get('timestamp')
                factors = record.get('factors', {})
                
                if not symbol or not timestamp or not factors:
                    continue
                
                # 为每个因子插入一条记录
                for factor_name, factor_value in factors.items():
                    try:
                        cursor.execute("""
                            INSERT INTO factor_values 
                            (symbol, timestamp, factor_name, factor_value, calculation_method)
                            VALUES (%s, %s, %s, %s, 'realtime')
                            ON CONFLICT (symbol, timestamp, factor_name) 
                            DO UPDATE SET
                                factor_value = EXCLUDED.factor_value,
                                calculation_method = EXCLUDED.calculation_method
                        """, (symbol, timestamp, factor_name, float(factor_value)))
                        saved_count += 1
                    except Exception as e:
                        logger.debug(f"保存因子失败 {symbol}/{factor_name}: {e}")
                        continue
            
            conn.commit()
            if saved_count > 0:
                logger.debug(f"✓ 保存了 {saved_count} 条流式因子数据")
            return saved_count
            
        except Exception as e:
            logger.error(f"批量保存流式因子失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            conn.rollback()
            return 0
    
    def get_raw_market_data(
        self,
        symbol: str,
        start_time: datetime,
        end_time: datetime,
        level: str = 'L1'
    ) -> pd.DataFrame:
        """
        读取原始行情数据
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
            level: 数据级别（L1/L2/L10）
        
        Returns:
            DataFrame: 行情数据
        """
        conn = self.get_connection()
        if not conn:
            return pd.DataFrame()
        
        try:
            if level == 'L1':
                query = """
                    SELECT 
                        push_time as timestamp,
                        latest_price as price,
                        volume,
                        change_rate
                    FROM market_data
                    WHERE level2_symbol = %s
                      AND level3_type = 'L1'
                      AND push_time BETWEEN %s AND %s
                    ORDER BY push_time
                """
            elif level == 'L2':
                query = """
                    SELECT 
                        trade_time as timestamp,
                        trade_price as price,
                        trade_quantity as volume
                    FROM market_data
                    WHERE level2_symbol = %s
                      AND level3_type = 'L2'
                      AND trade_time BETWEEN %s AND %s
                    ORDER BY trade_time
                """
            else:  # L10
                query = """
                    SELECT 
                        push_time as timestamp,
                        latest_price as price,
                        volume
                    FROM market_data
                    WHERE level2_symbol = %s
                      AND level3_type = 'L10'
                      AND push_time BETWEEN %s AND %s
                    ORDER BY push_time
                """
            
            df = pd.read_sql(query, conn, params=(symbol, start_time, end_time))
            conn.commit()  # 防止事务挂起
            logger.info(f"✓ 读取到 {len(df)} 条 {level} 行情数据")
            
            return df
            
        except Exception as e:
            logger.error(f"读取行情数据失败: {e}")
            try:
                conn.rollback()
            except:
                pass
            return pd.DataFrame()
    
    def get_market_data(
        self,
        symbol: str,
        start_time: datetime,
        end_time: datetime
    ) -> pd.DataFrame:
        """
        获取市场数据（用于score_engine等组件）
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
        
        Returns:
            DataFrame: 包含 latest_price 列的市场数据
        """
        conn = self.get_connection()
        if not conn:
            return pd.DataFrame()
        
        try:
            # 查询L1数据，返回latest_price列
            query = """
                SELECT 
                    push_time as timestamp,
                    latest_price,
                    volume,
                    change_rate
                FROM market_data
                WHERE level2_symbol = %s
                  AND level3_type = 'L1'
                  AND push_time BETWEEN %s AND %s
                  AND latest_price IS NOT NULL
                  AND latest_price > 0
                ORDER BY push_time
            """
            
            df = pd.read_sql(query, conn, params=(symbol, start_time, end_time))
            conn.commit()  # 防止事务挂起
            
            if not df.empty:
                logger.debug(f"✓ 读取到 {len(df)} 条市场数据 (symbol={symbol})")
            else:
                logger.debug(f"⚠ 未找到市场数据 (symbol={symbol}, {start_time} ~ {end_time})")
            
            return df
            
        except Exception as e:
            logger.error(f"读取市场数据失败: {e}")
            try:
                conn.rollback()
            except:
                pass
            return pd.DataFrame()
    
    def save_predictions(self, predictions: List[Dict[str, Any]]) -> bool:
        """
        保存预测结果
        
        Args:
            predictions: 预测结果列表
        
        Returns:
            bool: 是否成功
        """
        conn = self.get_connection()
        if not conn:
            return False
        
        try:
            cursor = conn.cursor()
            
            # 创建增强版预测结果表（如果不存在）
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS surge_predictions (
                    id SERIAL PRIMARY KEY,
                    symbol VARCHAR(20) NOT NULL,
                    timestamp TIMESTAMP NOT NULL,
                    prob_stable DECIMAL(5,4),
                    prob_surge DECIMAL(5,4),
                    prob_end DECIMAL(5,4),
                    predicted_label INT,
                    current_price DECIMAL(10,3),
                    attention_weights TEXT,
                    signal_type VARCHAR(10),
                    signal_strength DECIMAL(5,4),
                    top_factors JSONB,
                    trigger_price DECIMAL(10,3),
                    pnl_if_acted DECIMAL(10,2),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(symbol, timestamp)
                )
            """)
            
            # 添加新列（如果是旧表）
            cursor.execute("""
                DO $$ 
                BEGIN
                    BEGIN
                        ALTER TABLE surge_predictions ADD COLUMN IF NOT EXISTS signal_type VARCHAR(10);
                    EXCEPTION WHEN duplicate_column THEN NULL;
                    END;
                    BEGIN
                        ALTER TABLE surge_predictions ADD COLUMN IF NOT EXISTS signal_strength DECIMAL(5,4);
                    EXCEPTION WHEN duplicate_column THEN NULL;
                    END;
                    BEGIN
                        ALTER TABLE surge_predictions ADD COLUMN IF NOT EXISTS top_factors JSONB;
                    EXCEPTION WHEN duplicate_column THEN NULL;
                    END;
                    BEGIN
                        ALTER TABLE surge_predictions ADD COLUMN IF NOT EXISTS trigger_price DECIMAL(10,3);
                    EXCEPTION WHEN duplicate_column THEN NULL;
                    END;
                    BEGIN
                        ALTER TABLE surge_predictions ADD COLUMN IF NOT EXISTS pnl_if_acted DECIMAL(10,2);
                    EXCEPTION WHEN duplicate_column THEN NULL;
                    END;
                    BEGIN
                        ALTER TABLE surge_predictions ADD COLUMN IF NOT EXISTS composite_score DECIMAL(10,4);
                    EXCEPTION WHEN duplicate_column THEN NULL;
                    END;
                    BEGIN
                        ALTER TABLE surge_predictions ADD COLUMN IF NOT EXISTS score_breakdown JSONB;
                    EXCEPTION WHEN duplicate_column THEN NULL;
                    END;
                END $$;
            """)
            
            # 创建索引（性能优化）
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_signal_type_time 
                ON surge_predictions(signal_type, timestamp DESC);
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_symbol_time 
                ON surge_predictions(symbol, timestamp DESC);
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_predicted_label 
                ON surge_predictions(predicted_label);
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_composite_score 
                ON surge_predictions(composite_score DESC, timestamp DESC);
            """)
            
            # 插入预测结果
            for pred in predictions:
                # 确定信号类型
                signal_type = 'HOLD'
                signal_strength = 0.0
                if pred['predicted_label'] == 1:  # 拉升
                    signal_type = 'BUY'
                    signal_strength = pred['probabilities'][1]
                elif pred['predicted_label'] == 2:  # 结束
                    signal_type = 'SELL'
                    signal_strength = pred['probabilities'][2]
                
                cursor.execute("""
                    INSERT INTO surge_predictions 
                    (symbol, timestamp, prob_stable, prob_surge, prob_end, 
                     predicted_label, current_price, attention_weights,
                     signal_type, signal_strength, top_factors, trigger_price,
                     composite_score, score_breakdown)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (symbol, timestamp) 
                    DO UPDATE SET
                        prob_stable = EXCLUDED.prob_stable,
                        prob_surge = EXCLUDED.prob_surge,
                        prob_end = EXCLUDED.prob_end,
                        predicted_label = EXCLUDED.predicted_label,
                        current_price = EXCLUDED.current_price,
                        attention_weights = EXCLUDED.attention_weights,
                        signal_type = EXCLUDED.signal_type,
                        signal_strength = EXCLUDED.signal_strength,
                        top_factors = EXCLUDED.top_factors,
                        trigger_price = EXCLUDED.trigger_price,
                        composite_score = EXCLUDED.composite_score,
                        score_breakdown = EXCLUDED.score_breakdown
                """, (
                    pred['symbol'],
                    pred['timestamp'],
                    pred['probabilities'][0],
                    pred['probabilities'][1],
                    pred['probabilities'][2],
                    pred['predicted_label'],
                    pred.get('current_price'),
                    pred.get('attention_weights'),
                    signal_type,
                    signal_strength,
                    pred.get('top_factors'),  # JSON格式的因子数据
                    pred.get('current_price'),  # 触发价格与当前价格相同
                    pred.get('composite_score'),  # 综合得分
                    pred.get('score_breakdown')  # 得分明细
                ))
            
            conn.commit()
            logger.info(f"✓ 保存了 {len(predictions)} 条预测结果")
            return True
            
        except Exception as e:
            logger.error(f"保存预测结果失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            conn.rollback()
            return False
    
    def save_training_metrics(self, metrics: Dict[str, Any]) -> bool:
        """
        保存训练指标
        
        Args:
            metrics: 训练指标字典
        
        Returns:
            bool: 是否成功
        """
        conn = self.get_connection()
        if not conn:
            return False
        
        try:
            cursor = conn.cursor()
            
            # 创建训练记录表（如果不存在）
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS training_history (
                    id SERIAL PRIMARY KEY,
                    model_name VARCHAR(100),
                    train_start_time TIMESTAMP,
                    train_end_time TIMESTAMP,
                    epochs INT,
                    final_train_loss DECIMAL(10,6),
                    final_val_loss DECIMAL(10,6),
                    final_train_acc DECIMAL(5,4),
                    final_val_acc DECIMAL(5,4),
                    test_acc DECIMAL(5,4),
                    test_f1 DECIMAL(5,4),
                    model_path TEXT,
                    config TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # 插入训练记录
            cursor.execute("""
                INSERT INTO training_history
                (model_name, train_start_time, train_end_time, epochs,
                 final_train_loss, final_val_loss, final_train_acc, final_val_acc,
                 test_acc, test_f1, model_path, config)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                metrics.get('model_name', 'SurgePredictor'),
                metrics.get('train_start_time'),
                metrics.get('train_end_time'),
                metrics.get('epochs'),
                metrics.get('final_train_loss'),
                metrics.get('final_val_loss'),
                metrics.get('final_train_acc'),
                metrics.get('final_val_acc'),
                metrics.get('test_acc'),
                metrics.get('test_f1'),
                metrics.get('model_path'),
                str(metrics.get('config', {}))
            ))
            
            conn.commit()
            logger.info("✓ 保存训练指标成功")
            return True
            
        except Exception as e:
            logger.error(f"保存训练指标失败: {e}")
            conn.rollback()
            return False
    
    def create_signal_summary_view(self) -> bool:
        """
        创建信号汇总物化视图
        
        Returns:
            bool: 是否成功
        """
        conn = self.get_connection()
        if not conn:
            return False
        
        try:
            cursor = conn.cursor()
            
            # 删除旧视图（如果存在）
            cursor.execute("DROP MATERIALIZED VIEW IF EXISTS daily_signal_summary CASCADE")
            
            # 创建物化视图
            cursor.execute("""
                CREATE MATERIALIZED VIEW daily_signal_summary AS
                SELECT 
                    symbol,
                    DATE(timestamp) as trade_date,
                    COUNT(*) FILTER (WHERE signal_type='BUY') as buy_signals,
                    COUNT(*) FILTER (WHERE signal_type='SELL') as sell_signals,
                    COUNT(*) as total_signals,
                    AVG(prob_surge) FILTER (WHERE signal_type='BUY') as avg_buy_confidence,
                    AVG(prob_end) FILTER (WHERE signal_type='SELL') as avg_sell_confidence,
                    jsonb_agg(
                        jsonb_build_object(
                            'time', timestamp,
                            'type', signal_type,
                            'price', trigger_price,
                            'prob', GREATEST(prob_surge, prob_end)
                        ) ORDER BY timestamp
                    ) FILTER (WHERE signal_type IN ('BUY', 'SELL')) as signal_timeline
                FROM surge_predictions
                WHERE predicted_label IN (1,2)
                GROUP BY symbol, DATE(timestamp)
            """)
            
            # 创建索引
            cursor.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS idx_daily_signal_summary_unique 
                ON daily_signal_summary(symbol, trade_date)
            """)
            
            conn.commit()
            logger.info("✓ 创建信号汇总视图成功")
            return True
            
        except Exception as e:
            logger.error(f"创建信号汇总视图失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            conn.rollback()
            return False
    
    def refresh_signal_summary_view(self) -> bool:
        """
        刷新信号汇总视图
        
        Returns:
            bool: 是否成功
        """
        conn = self.get_connection()
        if not conn:
            return False
        
        try:
            cursor = conn.cursor()
            cursor.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY daily_signal_summary")
            conn.commit()
            logger.info("✓ 刷新信号汇总视图成功")
            return True
        except Exception as e:
            logger.error(f"刷新信号汇总视图失败: {e}")
            # 如果并发刷新失败，尝试普通刷新
            try:
                cursor.execute("REFRESH MATERIALIZED VIEW daily_signal_summary")
                conn.commit()
                logger.info("✓ 刷新信号汇总视图成功(非并发)")
                return True
            except Exception as e2:
                logger.error(f"刷新信号汇总视图失败: {e2}")
                conn.rollback()
                return False
    
    def get_signals_grouped(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        signal_types: Optional[List[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        获取按标的分组的信号统计
        
        Args:
            start_date: 开始日期
            end_date: 结束日期
            signal_types: 信号类型列表（['BUY', 'SELL']）
        
        Returns:
            List[Dict]: 分组后的信号数据，包含综合得分、当前价格等字段
        """
        conn = self.get_connection()
        if not conn:
            return []
        
        try:
            # 构建查询条件
            conditions = []
            params = []
            
            if start_date:
                conditions.append("timestamp >= %s")
                params.append(start_date)
            
            if end_date:
                conditions.append("timestamp <= %s")
                params.append(end_date)
            
            if signal_types:
                conditions.append("signal_type = ANY(%s)")
                params.append(signal_types)
            else:
                conditions.append("signal_type IN ('BUY', 'SELL')")
            
            where_clause = " AND ".join(conditions) if conditions else "1=1"
            
            # 优化查询：使用CTE先获取最新信号信息，然后聚合统计
            query = f"""
                WITH filtered_signals AS (
                    SELECT *
                    FROM surge_predictions
                    WHERE {where_clause}
                ),
                latest_signals AS (
                    SELECT DISTINCT ON (symbol)
                        symbol,
                        composite_score,
                        current_price,
                        timestamp
                    FROM filtered_signals
                    ORDER BY symbol, timestamp DESC
                ),
                grouped_stats AS (
                    SELECT 
                        symbol,
                        COUNT(*) as total,
                        COUNT(*) FILTER (WHERE signal_type='BUY') as buy_count,
                        COUNT(*) FILTER (WHERE signal_type='SELL') as sell_count,
                        AVG(signal_strength) as avg_confidence,
                        MAX(timestamp) as last_signal_time
                    FROM filtered_signals
                    GROUP BY symbol
                )
                SELECT 
                    gs.symbol,
                    gs.total,
                    gs.buy_count,
                    gs.sell_count,
                    gs.avg_confidence,
                    gs.last_signal_time,
                    COALESCE(ls.composite_score, 0.0) as composite_score,
                    ls.current_price
                FROM grouped_stats gs
                LEFT JOIN latest_signals ls ON gs.symbol = ls.symbol
                ORDER BY COALESCE(ls.composite_score, 0.0) DESC, gs.total DESC
            """
            
            df = pd.read_sql(query, conn, params=params)
            conn.commit()  # 防止事务挂起
            
            result = []
            for _, row in df.iterrows():
                # 计算平均置信度
                avg_conf = float(row['avg_confidence']) if pd.notna(row['avg_confidence']) else 0.0
                buy_count = int(row['buy_count']) if pd.notna(row['buy_count']) else 0
                sell_count = int(row['sell_count']) if pd.notna(row['sell_count']) else 0
                composite_score = float(row['composite_score']) if pd.notna(row['composite_score']) else 0.0
                current_price = float(row['current_price']) if pd.notna(row['current_price']) else None
                
                result.append({
                    'symbol': row['symbol'],
                    'composite_score': composite_score,  # 新增：综合得分
                    'current_price': current_price,      # 新增：当前价格
                    'buy_count': buy_count,               # 新增：直接返回买入数量
                    'sell_count': sell_count,             # 新增：直接返回卖出数量
                    'avg_confidence': avg_conf,           # 新增：直接返回平均置信度
                    'total': int(row['total']),
                    'last_signal_time': row['last_signal_time'].isoformat() if pd.notna(row['last_signal_time']) else None,
                    'stats': {  # 保留兼容性
                        'total': int(row['total']),
                        'buy': buy_count,
                        'sell': sell_count,
                        'avg_confidence': avg_conf
                    }
                })
            
            logger.info(f"✓ 查询到 {len(result)} 个标的的信号分组（包含综合得分和价格）")
            return result
            
        except Exception as e:
            logger.error(f"查询分组信号失败: {e}")
            try:
                conn.rollback()
            except:
                pass
            return []
    
    def get_signal_detail(
        self,
        symbol: str,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> List[Dict[str, Any]]:
        """
        获取单个标的的详细信号列表
        
        Args:
            symbol: 标的代码
            start_date: 开始日期
            end_date: 结束日期
        
        Returns:
            List[Dict]: 信号详情列表
        """
        conn = self.get_connection()
        if not conn:
            return []
        
        try:
            # 构建查询条件
            conditions = ["symbol = %s", "signal_type IN ('BUY', 'SELL')"]
            params = [symbol]
            
            if start_date:
                conditions.append("timestamp >= %s")
                params.append(start_date)
            
            if end_date:
                conditions.append("timestamp <= %s")
                params.append(end_date)
            
            where_clause = " AND ".join(conditions)
            
            query = f"""
                SELECT 
                    timestamp,
                    signal_type,
                    prob_surge,
                    prob_end,
                    signal_strength,
                    trigger_price,
                    top_factors,
                    attention_weights,
                    pnl_if_acted
                FROM surge_predictions
                WHERE {where_clause}
                ORDER BY timestamp DESC
                LIMIT 1000
            """
            
            df = pd.read_sql(query, conn, params=params)
            conn.commit()  # 防止事务挂起
            
            result = []
            for _, row in df.iterrows():
                signal = {
                    'timestamp': row['timestamp'].isoformat(),
                    'type': row['signal_type'],
                    'probability': float(row['prob_surge']) if row['signal_type'] == 'BUY' else float(row['prob_end']),
                    'strength': float(row['signal_strength']) if row['signal_strength'] else 0.0,
                    'price': float(row['trigger_price']) if row['trigger_price'] else None,
                    'attention_weights': row['attention_weights'],
                    'pnl': float(row['pnl_if_acted']) if row['pnl_if_acted'] else None
                }
                
                # 解析top_factors（如果是JSON格式）
                if row['top_factors']:
                    try:
                        import json
                        signal['top_factors'] = json.loads(row['top_factors']) if isinstance(row['top_factors'], str) else row['top_factors']
                    except:
                        signal['top_factors'] = {}
                else:
                    signal['top_factors'] = {}
                
                result.append(signal)
            
            logger.info(f"✓ 查询到 {len(result)} 条信号详情: {symbol}")
            return result
            
        except Exception as e:
            logger.error(f"查询信号详情失败: {e}")
            try:
                conn.rollback()
            except:
                pass
            return []
    
    def get_available_symbols(self, days: int = 7) -> List[str]:
        """
        获取有数据的标的列表
        
        Args:
            days: 最近N天
        
        Returns:
            List[str]: 标的代码列表
        """
        conn = self.get_connection()
        if not conn:
            return []
        
        try:
            cursor = conn.cursor()
            
            interval_expr = f"{max(1, days)} days"

            cursor.execute("""
                SELECT DISTINCT symbol
                FROM factor_values
                WHERE timestamp >= NOW() - INTERVAL %s
                ORDER BY symbol
            """, (interval_expr,))
            symbols = [row[0] for row in cursor.fetchall() if row[0]]

            if not symbols:
                cursor.execute("""
                    SELECT DISTINCT level2_symbol
                    FROM market_data
                    WHERE level3_type IN ('INFO', 'L1')
                      AND level2_symbol <> 'CONFIG'
                      AND level1_date >= CURRENT_DATE - INTERVAL %s
                    ORDER BY level2_symbol
                """, (interval_expr,))
                symbols = [row[0] for row in cursor.fetchall() if row[0]]
            
            logger.info(f"✓ 找到 {len(symbols)} 个有数据的标的")
            return symbols
            
        except Exception as e:
            logger.error(f"获取标的列表失败: {e}")
            return []
    
    def create_signal_summary_view(self) -> bool:
        """
        创建信号汇总物化视图
        用于快速查询每日信号统计
        
        Returns:
            bool: 是否成功
        """
        conn = self.get_connection()
        if not conn:
            return False
        
        try:
            cursor = conn.cursor()
            
            # 创建物化视图
            cursor.execute("""
                DROP MATERIALIZED VIEW IF EXISTS daily_signal_summary CASCADE;
                
                CREATE MATERIALIZED VIEW daily_signal_summary AS
                SELECT 
                    symbol,
                    DATE(timestamp) as trade_date,
                    COUNT(*) as total_signals,
                    COUNT(*) FILTER (WHERE signal_type='BUY') as buy_signals,
                    COUNT(*) FILTER (WHERE signal_type='SELL') as sell_signals,
                    AVG(prob_surge) FILTER (WHERE signal_type='BUY') as avg_buy_confidence,
                    AVG(prob_end) FILTER (WHERE signal_type='SELL') as avg_sell_confidence,
                    jsonb_agg(
                        jsonb_build_object(
                            'time', timestamp,
                            'type', signal_type,
                            'price', trigger_price,
                            'prob', GREATEST(prob_surge, prob_end),
                            'label', predicted_label
                        ) ORDER BY timestamp
                    ) as signal_timeline
                FROM surge_predictions
                WHERE predicted_label IN (1,2)  -- 排除平稳状态
                GROUP BY symbol, DATE(timestamp);
                
                CREATE INDEX IF NOT EXISTS idx_daily_summary_symbol_date
                ON daily_signal_summary(symbol, trade_date DESC);
            """)
            
            conn.commit()
            logger.info("✓ 创建信号汇总物化视图成功")
            return True
            
        except Exception as e:
            logger.error(f"创建物化视图失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            conn.rollback()
            return False
    
    def refresh_signal_summary_view(self) -> bool:
        """
        刷新信号汇总物化视图
        
        Returns:
            bool: 是否成功
        """
        conn = self.get_connection()
        if not conn:
            return False
        
        try:
            cursor = conn.cursor()
            cursor.execute("REFRESH MATERIALIZED VIEW CONCURRENTLY daily_signal_summary;")
            conn.commit()
            logger.info("✓ 刷新物化视图成功")
            return True
            
        except Exception as e:
            logger.warning(f"刷新物化视图失败（可能未创建唯一索引）: {e}")
            # 尝试非并发刷新
            try:
                cursor.execute("REFRESH MATERIALIZED VIEW daily_signal_summary;")
                conn.commit()
                logger.info("✓ 刷新物化视图成功（非并发模式）")
                return True
            except Exception as e2:
                logger.error(f"刷新物化视图失败: {e2}")
                conn.rollback()
                return False
    
    def get_signals_grouped(
        self,
        start_date: datetime,
        end_date: datetime,
        signal_types: Optional[List[str]] = None,
        only_trading_hours: bool = True
    ) -> List[Dict[str, Any]]:
        """
        按标的分组获取信号统计
        
        Args:
            start_date: 开始日期
            end_date: 结束日期
            signal_types: 信号类型过滤 ['BUY', 'SELL']
            only_trading_hours: 是否只查询交易时间内的信号（默认True）
        
        Returns:
            list: 分组信号数据
        """
        conn = self.get_connection()
        if not conn:
            return []
        
        try:
            cursor = conn.cursor(cursor_factory=RealDictCursor)
            
            # 构建WHERE条件
            where_clauses = ["timestamp BETWEEN %s AND %s"]
            params = [start_date, end_date]
            
            # 添加交易时间过滤（9:30-11:30, 13:00-15:00）
            if only_trading_hours:
                where_clauses.append("""
                    (
                        (EXTRACT(HOUR FROM timestamp) * 60 + EXTRACT(MINUTE FROM timestamp) 
                            BETWEEN 9*60+30 AND 11*60+30)
                        OR
                        (EXTRACT(HOUR FROM timestamp) * 60 + EXTRACT(MINUTE FROM timestamp) 
                            BETWEEN 13*60 AND 15*60)
                    )
                """)
            
            if signal_types:
                where_clauses.append("signal_type = ANY(%s)")
                params.append(signal_types)
            
            where_sql = " AND ".join(where_clauses)
            
            # 只查询有真实数据的标的（与market_data表关联）
            query = f"""
                SELECT 
                    s.symbol,
                    COUNT(*) as total,
                    COUNT(*) FILTER (WHERE s.signal_type='BUY') as buy_count,
                    COUNT(*) FILTER (WHERE s.signal_type='SELL') as sell_count,
                    AVG(s.signal_strength) as avg_confidence,
                    MAX(s.timestamp) as latest_signal_time,
                    MIN(s.timestamp) as first_signal_time,
                    COUNT(DISTINCT DATE(s.timestamp)) as trading_days
                FROM surge_predictions s
                WHERE {where_sql}
                  AND EXISTS (
                      SELECT 1 FROM market_data m 
                      WHERE m.level2_symbol = s.symbol 
                        AND DATE(m.level1_date) >= DATE(%s)
                  )
                GROUP BY s.symbol
                HAVING COUNT(*) >= 3
                ORDER BY total DESC;
            """
            
            params.append(start_date)
            
            cursor.execute(query, params)
            results = cursor.fetchall()
            
            logger.info(f"从surge_predictions查询到 {len(results)} 个标的")
            
            # 如果没有数据，从factor_values获取标的列表
            if len(results) == 0:
                logger.info("surge_predictions无数据，从factor_values获取标的列表")
                
                fallback_query = """
                    SELECT DISTINCT 
                        symbol,
                        0 as total,
                        0 as buy_count,
                        0 as sell_count,
                        0.0 as avg_confidence,
                        MAX(timestamp) as latest_signal_time,
                        MIN(timestamp) as first_signal_time,
                        0 as trading_days
                    FROM factor_values
                    WHERE timestamp BETWEEN %s AND %s
                    GROUP BY symbol
                    ORDER BY symbol
                    LIMIT 100
                """
                
                cursor.execute(fallback_query, [start_date, end_date])
                results = cursor.fetchall()
                logger.info(f"从factor_values获取到 {len(results)} 个标的")
            
            return [dict(row) for row in results]
            
        except Exception as e:
            logger.error(f"查询分组信号失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return []
    
    def get_signal_detail(
        self,
        symbol: str,
        start_date: datetime,
        end_date: datetime,
        only_trading_hours: bool = True
    ) -> List[Dict[str, Any]]:
        """
        获取单个标的的详细信号列表
        
        Args:
            symbol: 标的代码
            start_date: 开始日期
            end_date: 结束日期
            only_trading_hours: 是否只查询交易时间内的信号（默认True）
        
        Returns:
            list: 信号详情列表
        """
        conn = self.get_connection()
        if not conn:
            return []
        
        try:
            cursor = conn.cursor(cursor_factory=RealDictCursor)
            
            # 构建WHERE条件
            where_clauses = [
                "symbol = %s",
                "timestamp BETWEEN %s AND %s",
                "predicted_label IN (1, 2)"  # 仅买卖信号
            ]
            
            params = [symbol, start_date, end_date]
            
            # 添加交易时间过滤
            if only_trading_hours:
                where_clauses.append("""
                    (
                        (EXTRACT(HOUR FROM timestamp) * 60 + EXTRACT(MINUTE FROM timestamp) 
                            BETWEEN 9*60+30 AND 11*60+30)
                        OR
                        (EXTRACT(HOUR FROM timestamp) * 60 + EXTRACT(MINUTE FROM timestamp) 
                            BETWEEN 13*60 AND 15*60)
                    )
                """)
            
            where_sql = " AND ".join(where_clauses)
            
            query = f"""
                SELECT 
                    id,
                    symbol,
                    timestamp,
                    signal_type,
                    signal_strength,
                    prob_stable,
                    prob_surge,
                    prob_end,
                    predicted_label,
                    trigger_price,
                    top_factors,
                    attention_weights,
                    pnl_if_acted,
                    DATE(timestamp) as trade_date,
                    EXTRACT(HOUR FROM timestamp) as hour,
                    EXTRACT(MINUTE FROM timestamp) as minute
                FROM surge_predictions
                WHERE {where_sql}
                ORDER BY timestamp DESC;
            """
            
            cursor.execute(query, params)
            results = cursor.fetchall()
            
            logger.info(f"查询到 {len(results)} 个交易时间内的信号")
            
            return [dict(row) for row in results]
            
        except Exception as e:
            logger.error(f"查询信号详情失败: {e}")
            return []
    
    def update_signal_pnl(
        self,
        symbol: str,
        timestamp: datetime,
        pnl: float
    ) -> bool:
        """
        回填信号的实际盈亏
        
        Args:
            symbol: 标的代码
            timestamp: 信号时间
            pnl: 盈亏金额
        
        Returns:
            bool: 是否成功
        """
        conn = self.get_connection()
        if not conn:
            return False
        
        try:
            cursor = conn.cursor()
            
            cursor.execute("""
                UPDATE surge_predictions
                SET pnl_if_acted = %s
                WHERE symbol = %s AND timestamp = %s;
            """, (pnl, symbol, timestamp))
            
            conn.commit()
            return True
            
        except Exception as e:
            logger.error(f"更新信号盈亏失败: {e}")
            conn.rollback()
            return False


if __name__ == '__main__':
    # 测试数据库连接
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    db = DatabaseManager()
    conn = db.get_connection()
    
    if conn:
        print("[OK] Database connection successful!")
        
        # 测试获取标的列表
        symbols = db.get_available_symbols(days=7)
        print(f"\n[OK] Found {len(symbols)} symbols with data")
        if symbols:
            print(f"Sample: {symbols[:5]}")
        
        db.close()
    else:
        print("[FAIL] Database connection failed!")

