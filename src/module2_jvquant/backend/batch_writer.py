# coding: utf-8
"""
批量写入器
实现高性能的批量数据库写入，减少数据库IO
"""
import threading
import time
import logging
from collections import defaultdict
from typing import Dict, List

logger = logging.getLogger(__name__)

class BatchWriter:
    """批量写入器"""
    
    def __init__(self, db_manager, batch_size=100, flush_interval=1.0):
        """
        初始化批量写入器
        
        Args:
            db_manager: 数据库管理器
            batch_size: 批量大小（条）
            flush_interval: 刷新间隔（秒）
        """
        self.db = db_manager
        self.batch_size = batch_size
        self.flush_interval = flush_interval
        
        # 数据缓冲区（按表分类）
        self.buffers = {
            'market_data': [],
            'order_book_detail': []
        }
        
        # 线程控制
        self.is_running = False
        self._flush_thread = None
        self._lock = threading.Lock()
        
        # 统计信息
        self.stats = {
            'market_data_written': 0,
            'order_book_written': 0,
            'flush_count': 0,
            'error_count': 0
        }
        
        logger.info(f"✓ 批量写入器初始化完成 (batch_size={batch_size}, flush_interval={flush_interval}s)")
    
    def start(self):
        """启动定时刷新线程"""
        if self.is_running:
            logger.warning("批量写入器已经在运行")
            return
        
        self.is_running = True
        self._flush_thread = threading.Thread(target=self._flush_loop)
        self._flush_thread.daemon = True
        self._flush_thread.start()
        logger.info("✓ 批量写入器已启动")
    
    def stop(self):
        """停止写入器并刷新所有缓冲数据"""
        logger.info("正在停止批量写入器...")
        self.is_running = False
        
        # 等待刷新线程结束
        if self._flush_thread:
            self._flush_thread.join(timeout=5)
        
        # 最后刷新一次
        self.flush_all()
        logger.info("✓ 批量写入器已停止")
    
    def add_data(self, table_name: str, data: dict):
        """
        添加数据到缓冲区
        
        Args:
            table_name: 表名 ('market_data' 或 'order_book_detail')
            data: 数据字典
        """
        with self._lock:
            if table_name not in self.buffers:
                logger.warning(f"未知的表名: {table_name}")
                return
            
            self.buffers[table_name].append(data)
            
            # 如果达到批量大小，立即刷新该表
            if len(self.buffers[table_name]) >= self.batch_size:
                self._flush_table(table_name)
    
    def flush_all(self):
        """刷新所有缓冲区"""
        with self._lock:
            for table_name in self.buffers.keys():
                self._flush_table(table_name)
    
    def _flush_table(self, table_name: str):
        """
        刷新指定表的缓冲区
        
        Args:
            table_name: 表名
        """
        if not self.buffers[table_name]:
            return
        
        data_to_write = self.buffers[table_name]
        self.buffers[table_name] = []
        
        try:
            if table_name == 'market_data':
                self._write_market_data(data_to_write)
            elif table_name == 'order_book_detail':
                self._write_order_book_detail(data_to_write)
            
            self.stats['flush_count'] += 1
            
        except Exception as e:
            logger.error(f"刷新{table_name}失败: {e}")
            self.stats['error_count'] += 1
            # 失败的数据放回缓冲区（避免数据丢失）
            self.buffers[table_name] = data_to_write + self.buffers[table_name]
    
    def _write_market_data(self, data_list: List[dict]):
        """
        批量写入market_data表
        
        Args:
            data_list: 数据列表
        """
        if not data_list:
            return
        
        try:
            conn = self.db.get_connection()
            if not conn:
                raise Exception("数据库连接失败")
            
            cursor = conn.cursor()
            
            # 构建批量插入SQL
            # market_data表字段根据level3_type不同而不同
            # 这里使用INSERT ... ON CONFLICT DO NOTHING 避免重复
            
            for data in data_list:
                level3_type = data.get('level3_type')
                
                if level3_type == 'L1':
                    cursor.execute("""
                        INSERT INTO market_data (
                            level1_date, level2_symbol, level3_type, level4_seq,
                            push_time, symbol_name, latest_price, change_rate, 
                            turnover, volume
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq) 
                        DO NOTHING
                    """, (
                        data['level1_date'], data['level2_symbol'], data['level3_type'], 
                        data['level4_seq'], data['push_time'], data['symbol_name'],
                        data['latest_price'], data['change_rate'], data['turnover'], 
                        data['volume']
                    ))
                    
                elif level3_type == 'L2':
                    cursor.execute("""
                        INSERT INTO market_data (
                            level1_date, level2_symbol, level3_type, level4_seq,
                            trade_time, trade_id, trade_price, trade_quantity
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq) 
                        DO NOTHING
                    """, (
                        data['level1_date'], data['level2_symbol'], data['level3_type'],
                        data['level4_seq'], data['trade_time'], data['trade_id'],
                        data['trade_price'], data['trade_quantity']
                    ))
                    
                elif level3_type == 'L10':
                    cursor.execute("""
                        INSERT INTO market_data (
                            level1_date, level2_symbol, level3_type, level4_seq,
                            push_time, symbol_name, latest_price, prev_close,
                            turnover, volume
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq) 
                        DO NOTHING
                    """, (
                        data['level1_date'], data['level2_symbol'], data['level3_type'],
                        data['level4_seq'], data['push_time'], data['symbol_name'],
                        data['latest_price'], data['prev_close'], data['turnover'],
                        data['volume']
                    ))
            
            conn.commit()
            self.stats['market_data_written'] += len(data_list)
            logger.debug(f"✓ 写入market_data: {len(data_list)}条")
            
        except Exception as e:
            logger.error(f"写入market_data失败: {e}")
            if conn:
                conn.rollback()
            raise
    
    def _write_order_book_detail(self, data_list: List[dict]):
        """
        批量写入order_book_detail表
        
        Args:
            data_list: 数据列表
        """
        if not data_list:
            return
        
        try:
            conn = self.db.get_connection()
            if not conn:
                raise Exception("数据库连接失败")
            
            cursor = conn.cursor()
            
            # 批量插入
            for data in data_list:
                cursor.execute("""
                    INSERT INTO order_book_detail (
                        level1_date, level2_symbol, level3_type, level4_seq, level5_position,
                        side, quantity, price
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq, level5_position, side)
                    DO NOTHING
                """, (
                    data['level1_date'], data['level2_symbol'], data['level3_type'],
                    data['level4_seq'], data['level5_position'], data['side'],
                    data['quantity'], data['price']
                ))
            
            conn.commit()
            self.stats['order_book_written'] += len(data_list)
            logger.debug(f"✓ 写入order_book_detail: {len(data_list)}条")
            
        except Exception as e:
            logger.error(f"写入order_book_detail失败: {e}")
            if conn:
                conn.rollback()
            raise
    
    def _flush_loop(self):
        """定时刷新循环"""
        while self.is_running:
            try:
                time.sleep(self.flush_interval)
                self.flush_all()
            except Exception as e:
                logger.error(f"刷新循环出错: {e}")
    
    def get_stats(self) -> dict:
        """获取统计信息"""
        with self._lock:
            return {
                **self.stats,
                'buffer_market_data': len(self.buffers['market_data']),
                'buffer_order_book': len(self.buffers['order_book_detail'])
            }

