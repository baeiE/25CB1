#!/usr/bin/env python
# coding: utf-8
"""
数据库迁移器
自动检查并添加缺失的字段
"""
import logging
import psycopg2

logger = logging.getLogger(__name__)


class DatabaseMigrator:
    """数据库迁移器"""
    
    def __init__(self, db_manager):
        """
        初始化
        
        Args:
            db_manager: DatabaseManager实例
        """
        self.db_manager = db_manager
    
    def check_and_migrate(self):
        """
        检查并自动迁移数据库
        
        Returns:
            tuple: (success, message)
        """
        try:
            conn = self.db_manager.get_connection()
            if not conn:
                return False, "数据库连接失败"
            
            cursor = conn.cursor()
            
            # 检查composite_score字段
            has_composite_score = self._check_column_exists(cursor, 'composite_score')
            has_score_breakdown = self._check_column_exists(cursor, 'score_breakdown')
            
            if has_composite_score and has_score_breakdown:
                logger.info("数据库字段完整，无需迁移")
                return True, "数据库字段完整"
            
            # 需要迁移
            logger.info("开始数据库迁移...")
            
            if not has_composite_score:
                logger.info("添加 composite_score 字段...")
                cursor.execute("""
                    ALTER TABLE surge_predictions 
                    ADD COLUMN IF NOT EXISTS composite_score DECIMAL(10,4)
                """)
            
            if not has_score_breakdown:
                logger.info("添加 score_breakdown 字段...")
                cursor.execute("""
                    ALTER TABLE surge_predictions 
                    ADD COLUMN IF NOT EXISTS score_breakdown JSONB
                """)
            
            # 创建索引
            logger.info("创建索引...")
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_composite_score 
                ON surge_predictions(composite_score DESC, timestamp DESC)
            """)
            
            # 填充默认值
            logger.info("填充默认值...")
            cursor.execute("""
                UPDATE surge_predictions 
                SET composite_score = signal_strength * 100
                WHERE composite_score IS NULL 
                  AND signal_strength IS NOT NULL
            """)
            
            conn.commit()
            cursor.close()
            
            logger.info("✓ 数据库迁移完成")
            return True, "数据库迁移成功"
            
        except Exception as e:
            logger.error(f"数据库迁移失败: {e}")
            if conn:
                conn.rollback()
            return False, f"迁移失败: {str(e)}"
    
    def _check_column_exists(self, cursor, column_name):
        """检查列是否存在"""
        try:
            cursor.execute("""
                SELECT EXISTS (
                    SELECT FROM information_schema.columns 
                    WHERE table_name = 'surge_predictions' 
                      AND column_name = %s
                )
            """, (column_name,))
            return cursor.fetchone()[0]
        except:
            return False
    
    def get_migration_status(self):
        """获取迁移状态"""
        try:
            conn = self.db_manager.get_connection()
            if not conn:
                return {
                    'needed': True,
                    'has_composite_score': False,
                    'has_score_breakdown': False
                }
            
            cursor = conn.cursor()
            
            has_composite_score = self._check_column_exists(cursor, 'composite_score')
            has_score_breakdown = self._check_column_exists(cursor, 'score_breakdown')
            
            cursor.close()
            
            return {
                'needed': not (has_composite_score and has_score_breakdown),
                'has_composite_score': has_composite_score,
                'has_score_breakdown': has_score_breakdown
            }
        except:
            return {
                'needed': True,
                'has_composite_score': False,
                'has_score_breakdown': False
            }

