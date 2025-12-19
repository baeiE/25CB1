"""
模块1：标的订阅管理服务
参考Phase2 Tushare数据收集逻辑
"""

import pandas as pd
import logging
from datetime import datetime, date
from typing import List, Dict, Any, Tuple
from src.common.database import DatabaseManager
from .tushare_client import TushareClient


class SubscriptionService:
    """标的订阅管理服务"""
    
    def __init__(self, db_manager: DatabaseManager, config: Dict[str, Any]):
        self.db = db_manager
        self.config = config
        self.logger = logging.getLogger(__name__)
        self.tushare = TushareClient(config.get('tushare', {}).get('token', ''))
        
    def collect_and_save(self, trade_date: str = None) -> bool:
        """
        完整的数据收集和保存流程
        
        Args:
            trade_date: 交易日期 YYYYMMDD，默认当前交易日
            
        Returns:
            是否成功
        """
        try:
            self.logger.info("开始标的订阅管理流程...")
            
            # 1. 获取可转债日行情数据
            df = self.tushare.get_convertible_bonds(trade_date)
            if df.empty:
                self.logger.warning("未获取到可转债数据")
                return False
            
            # 2. 确保热度值存在（如果Tushare没返回，使用默认值）
            if 'hot' not in df.columns and 'hot_value' not in df.columns:
                df['hot_value'] = 50.0  # 默认热度值
            elif 'hot' in df.columns:
                df['hot_value'] = df['hot']  # 使用Tushare的hot字段
            
            # 3. 按配置筛选标的
            selected_df = self._select_symbols(df)
            
            # 4. 保存到数据库
            success = self._save_to_database(selected_df, trade_date or datetime.now().strftime('%Y%m%d'))
            
            if success:
                self.logger.info("✅ 标的订阅管理流程完成")
            else:
                self.logger.error("❌ 标的订阅管理流程失败")
            
            return success
            
        except Exception as e:
            self.logger.error(f"❌ 标的订阅管理流程异常: {e}", exc_info=True)
            return False
    
    def _select_symbols(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        按配置筛选标的
        
        Args:
            df: 包含hot_value的DataFrame
            
        Returns:
            筛选后的DataFrame
        """
        try:
            config = self.config.get('subscription', {})
            max_symbols = config.get('max_symbols', 2)
            hot_threshold = config.get('hot_threshold', 0.0)
            
            self.logger.info(f"筛选条件: 最大标的数={max_symbols}, 热度阈值={hot_threshold}")
            
            # 按热度降序排序
            df = df.sort_values('hot_value', ascending=False)
            
            # 应用热度阈值
            df = df[df['hot_value'] >= hot_threshold]
            
            # 取前N个
            df = df.head(max_symbols)
            
            self.logger.info(f"筛选结果: {len(df)}个标的")
            for idx, row in df.iterrows():
                self.logger.info(f"  - {row['ts_code']}: 热度={row['hot_value']:.2f}")
            
            return df
            
        except Exception as e:
            self.logger.error(f"标的筛选失败: {e}")
            return df.head(config.get('subscription', {}).get('max_symbols', 2))
    
    def _save_to_database(self, df: pd.DataFrame, trade_date: str) -> bool:
        """
        保存标的数据到数据库
        
        Args:
            df: 标的数据
            trade_date: 交易日期 YYYYMMDD
            
        Returns:
            是否成功
        """
        try:
            trade_date_obj = datetime.strptime(trade_date, '%Y%m%d').date()
            
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                
                # 1. 保存配置到第1层 (CONFIG/CONFIG)
                self._save_config(cursor, trade_date_obj)
                
                # 2. 保存标的到第2层 (标的代码/INFO)
                self._save_symbols(cursor, df, trade_date_obj)
                
                self.logger.info("✅ 数据保存成功")
                return True
                
        except Exception as e:
            self.logger.error(f"数据保存失败: {e}", exc_info=True)
            return False
    
    def _save_config(self, cursor, trade_date: date):
        """保存配置到第1层"""
        config = self.config.get('subscription', {})
        subscription_levels = ','.join(config.get('subscription_levels', ['L1', 'L2', 'L10']))
        
        sql = """
            INSERT INTO market_data (
                level1_date, level2_symbol, level3_type, level4_seq,
                config_max_symbols, config_subscription_levels, config_hot_threshold,
                created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq)
            DO UPDATE SET
                config_max_symbols = EXCLUDED.config_max_symbols,
                config_subscription_levels = EXCLUDED.config_subscription_levels,
                config_hot_threshold = EXCLUDED.config_hot_threshold,
                updated_at = EXCLUDED.updated_at
        """
        
        cursor.execute(sql, (
            trade_date, 'CONFIG', 'CONFIG', 1,
            config.get('max_symbols', 2),
            subscription_levels,
            config.get('hot_threshold', 0.0),
            datetime.now(), datetime.now()
        ))
        
        self.logger.info("配置已保存到第1层")
    
    def _save_symbols(self, cursor, df: pd.DataFrame, trade_date: date):
        """保存标的到第2层"""
        sql = """
            INSERT INTO market_data (
                level1_date, level2_symbol, level3_type, level4_seq,
                symbol_name, hot_value,
                created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq)
            DO UPDATE SET
                hot_value = EXCLUDED.hot_value,
                updated_at = EXCLUDED.updated_at
        """
        
        for idx, (_, row) in enumerate(df.iterrows(), 1):
            cursor.execute(sql, (
                trade_date,
                row['ts_code'],
                'INFO',
                idx,
                row.get('name') or row.get('ts_name', ''),
                float(row['hot_value']),
                datetime.now(),
                datetime.now()
            ))
        
        self.logger.info(f"已保存{len(df)}个标的到第2层")
    
    def get_subscribed_symbols(self, trade_date: str = None) -> List[str]:
        """
        获取已订阅的标的列表
        
        Args:
            trade_date: 交易日期 YYYYMMDD，默认最新日期
            
        Returns:
            标的代码列表
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                
                if trade_date:
                    date_obj = datetime.strptime(trade_date, '%Y%m%d').date()
                    sql = """
                        SELECT DISTINCT level2_symbol 
                        FROM market_data 
                        WHERE level1_date = %s AND level3_type = 'INFO'
                        ORDER BY hot_value DESC
                    """
                    cursor.execute(sql, (date_obj,))
                else:
                    sql = """
                        SELECT DISTINCT level2_symbol 
                        FROM market_data 
                        WHERE level3_type = 'INFO'
                        AND level1_date = (SELECT MAX(level1_date) FROM market_data WHERE level3_type = 'INFO')
                        ORDER BY hot_value DESC
                    """
                    cursor.execute(sql)
                
                rows = cursor.fetchall()
                return [row[0] for row in rows]
                
        except Exception as e:
            self.logger.error(f"获取已订阅标的失败: {e}")
            return []
