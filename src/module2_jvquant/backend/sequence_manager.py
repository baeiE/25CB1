# coding: utf-8
"""
序号管理器
管理 level4_seq 的自动递增，确保主键唯一性
"""
import threading
import logging
from typing import Dict, Tuple
from datetime import date

logger = logging.getLogger(__name__)

class SequenceManager:
    """序号管理器（管理level4_seq）"""
    
    def __init__(self, db_manager):
        """
        初始化序号管理器
        
        Args:
            db_manager: 数据库管理器实例
        """
        self.db = db_manager
        # 缓存: key=(date, symbol, type), value=当前最大序号
        self.cache: Dict[Tuple[date, str, str], int] = {}
        # 线程锁，保证并发安全
        self.lock = threading.Lock()
        
        logger.info("✓ 序号管理器初始化完成")
    
    def get_next_sequence(self, level1_date: date, level2_symbol: str, level3_type: str) -> int:
        """
        获取下一个序号（线程安全）
        
        Args:
            level1_date: 交易日期
            level2_symbol: 标的代码
            level3_type: 数据类型（L1/L2/L10）
        
        Returns:
            下一个可用的序号
        """
        key = (level1_date, level2_symbol, level3_type)
        
        with self.lock:
            # 先查缓存
            if key in self.cache:
                self.cache[key] += 1
                return self.cache[key]
            
            # 查数据库获取当前最大序号
            try:
                conn = self.db.get_connection()
                if not conn:
                    # 数据库不可用，使用默认起始序号
                    logger.warning(f"数据库不可用，使用默认序号: {key}")
                    self.cache[key] = 1
                    return 1
                
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT COALESCE(MAX(level4_seq), 0) 
                    FROM market_data 
                    WHERE level1_date = %s AND level2_symbol = %s AND level3_type = %s
                """, (level1_date, level2_symbol, level3_type))
                
                result = cursor.fetchone()
                max_seq = result[0] if result else 0
                next_seq = max_seq + 1
                
                # 更新缓存
                self.cache[key] = next_seq
                
                return next_seq
                
            except Exception as e:
                logger.error(f"查询序号失败: {e}")
                # 发生错误时，使用缓存值+1或默认值1
                if key in self.cache:
                    self.cache[key] += 1
                    return self.cache[key]
                else:
                    self.cache[key] = 1
                    return 1
    
    def reset_cache(self):
        """重置缓存（用于日期切换时）"""
        with self.lock:
            self.cache.clear()
            logger.info("✓ 序号缓存已重置")
    
    def get_cache_stats(self) -> dict:
        """获取缓存统计信息"""
        with self.lock:
            return {
                'cache_size': len(self.cache),
                'keys': [f"{k[0]}_{k[1]}_{k[2]}" for k in self.cache.keys()][:10]  # 只返回前10个
            }

