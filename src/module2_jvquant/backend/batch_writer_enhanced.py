# coding: utf-8
"""
增强版批量写入器 - 支持L2快速通道
实现L2数据低延迟写入，满足高频交易需求
"""
import threading
import time
import logging
from collections import defaultdict
from typing import Dict, List
from datetime import datetime

logger = logging.getLogger(__name__)

class EnhancedBatchWriter:
    """增强版批量写入器 - L2快速通道"""
    
    def __init__(self, db_manager, config):
        """
        初始化增强版批量写入器
        
        Args:
            db_manager: 数据库管理器
            config: 配置字典
        """
        self.db = db_manager
        
        # 初始化数据流广播器
        try:
            from .stream_broadcaster import get_broadcaster
            self.broadcaster = get_broadcaster()
            self.enable_broadcast = True
            logger.info("✓ 数据流广播器已启用")
        except Exception as e:
            logger.warning(f"数据流广播器初始化失败: {e}")
            self.broadcaster = None
            self.enable_broadcast = False
        
        # 通用配置
        self.batch_size = config.get('batch_size', 500)
        self.flush_interval = config.get('flush_interval', 0.5)
        
        # L2快速通道配置
        self.l2_fast_track = config.get('l2_fast_track', True)
        self.l2_batch_size = config.get('l2_batch_size', 100)
        self.l2_flush_interval = config.get('l2_flush_interval', 0.1)
        self.l2_priority = config.get('l2_priority', True)
        
        # 数据缓冲区（分离L2和其他数据）
        self.buffers = {
            'market_data_l1': [],      # L1数据
            'market_data_l2': [],      # L2数据（快速通道）
            'market_data_l10': [],     # L10数据
            'order_book_detail': []    # 档位数据
        }
        
        # 线程控制
        self.is_running = False
        self._flush_thread_normal = None  # 普通数据刷新线程
        self._flush_thread_l2 = None      # L2快速通道线程
        self._lock = threading.Lock()
        self._l2_lock = threading.Lock()  # L2专用锁（减少锁竞争）
        
        # 统计信息
        self.stats = {
            'l1_written': 0,
            'l2_written': 0,
            'l10_written': 0,
            'order_book_written': 0,
            'l2_flush_count': 0,
            'normal_flush_count': 0,
            'error_count': 0,
            'l2_avg_latency': 0.0  # L2平均延迟（毫秒）
        }
        
        self._l2_latency_samples = []  # L2延迟采样
        
        logger.info(f"✓ 增强版批量写入器初始化完成")
        logger.info(f"  通用: batch_size={self.batch_size}, flush_interval={self.flush_interval}s")
        if self.l2_fast_track:
            logger.info(f"  L2快速通道: batch_size={self.l2_batch_size}, flush_interval={self.l2_flush_interval}s")
    
    def start(self):
        """启动定时刷新线程（双线程模式）"""
        if self.is_running:
            logger.warning("批量写入器已经在运行")
            return
        
        self.is_running = True
        
        # 启动普通数据刷新线程
        self._flush_thread_normal = threading.Thread(target=self._flush_loop_normal, name="FlushNormal")
        self._flush_thread_normal.daemon = True
        self._flush_thread_normal.start()
        
        # 如果启用L2快速通道，启动L2专用线程
        if self.l2_fast_track:
            self._flush_thread_l2 = threading.Thread(target=self._flush_loop_l2, name="FlushL2Fast")
            self._flush_thread_l2.daemon = True
            self._flush_thread_l2.start()
            logger.info("✓ L2快速通道已启动 (100ms刷新)")
        
        logger.info("✓ 批量写入器已启动")
    
    def stop(self):
        """停止写入器并刷新所有缓冲数据"""
        logger.info("正在停止批量写入器...")
        self.is_running = False
        
        # 等待线程结束
        if self._flush_thread_normal:
            self._flush_thread_normal.join(timeout=5)
        if self._flush_thread_l2:
            self._flush_thread_l2.join(timeout=5)
        
        # 最后刷新一次
        self.flush_all()
        logger.info("✓ 批量写入器已停止")
    
    def add_data(self, table_name: str, data: dict, data_type: str = None):
        """
        添加数据到缓冲区（自动路由L2到快速通道）
        
        Args:
            table_name: 表名 ('market_data' 或 'order_book_detail')
            data: 数据字典
            data_type: 数据类型 ('L1', 'L2', 'L10')，用于market_data表
        """
        # 广播数据到Module 2.5（在写入前广播，保证实时性）
        if self.enable_broadcast and self.broadcaster and data_type in ['L2', 'L10']:
            try:
                broadcast_message = {
                    'symbol': data.get('symbol'),
                    'data_type': data_type,
                    'data': data,
                    'timestamp': data.get('timestamp', datetime.now())
                }
                self.broadcaster.broadcast(broadcast_message)
            except Exception as e:
                logger.debug(f"Broadcast failed: {e}")
        
        if table_name == 'market_data':
            # 根据数据类型路由到不同缓冲区
            if data_type == 'L2' and self.l2_fast_track:
                # L2数据进入快速通道
                with self._l2_lock:
                    self.buffers['market_data_l2'].append(data)
                    
                    # L2快速通道：达到批次立即刷新
                    if len(self.buffers['market_data_l2']) >= self.l2_batch_size:
                        self._flush_l2_fast()
            else:
                # L1/L10数据进入普通通道
                buffer_key = f'market_data_{data_type.lower()}' if data_type else 'market_data_l1'
                with self._lock:
                    if buffer_key not in self.buffers:
                        buffer_key = 'market_data_l1'
                    self.buffers[buffer_key].append(data)
                    
                    # 达到批量大小，刷新该类型
                    if len(self.buffers[buffer_key]) >= self.batch_size:
                        self._flush_buffer(buffer_key)
        
        elif table_name == 'order_book_detail':
            with self._lock:
                self.buffers['order_book_detail'].append(data)
                
                # 达到批量大小，立即刷新
                if len(self.buffers['order_book_detail']) >= self.batch_size:
                    self._flush_buffer('order_book_detail')
    
    def _flush_loop_normal(self):
        """普通数据刷新循环（L1/L10/档位）"""
        logger.info(f"普通数据刷新线程启动 (间隔: {self.flush_interval}s)")
        
        while self.is_running:
            try:
                time.sleep(self.flush_interval)
                
                with self._lock:
                    # 刷新L1数据
                    if self.buffers['market_data_l1']:
                        self._flush_buffer('market_data_l1')
                    
                    # 刷新L10数据
                    if self.buffers['market_data_l10']:
                        self._flush_buffer('market_data_l10')
                    
                    # 刷新档位数据
                    if self.buffers['order_book_detail']:
                        self._flush_buffer('order_book_detail')
                    
                    self.stats['normal_flush_count'] += 1
                    
            except Exception as e:
                logger.error(f"普通数据刷新出错: {e}")
    
    def _flush_loop_l2(self):
        """L2快速通道刷新循环（100ms极速）"""
        logger.info(f"L2快速通道启动 (间隔: {self.l2_flush_interval}s = {self.l2_flush_interval*1000}ms)")
        
        while self.is_running:
            try:
                time.sleep(self.l2_flush_interval)
                
                with self._l2_lock:
                    if self.buffers['market_data_l2']:
                        self._flush_l2_fast()
                        self.stats['l2_flush_count'] += 1
                        
            except Exception as e:
                logger.error(f"L2快速通道刷新出错: {e}")
    
    def _flush_l2_fast(self):
        """L2快速刷新（已持有l2_lock）"""
        if not self.buffers['market_data_l2']:
            return
        
        start_time = time.time()
        
        try:
            buffer = self.buffers['market_data_l2']
            count = len(buffer)
            
            if count == 0:
                return
            
            # 构造批量插入SQL
            self._batch_insert('market_data', buffer)
            
            # 更新统计
            self.stats['l2_written'] += count
            
            # 记录延迟
            latency_ms = (time.time() - start_time) * 1000
            self._l2_latency_samples.append(latency_ms)
            if len(self._l2_latency_samples) > 100:
                self._l2_latency_samples.pop(0)
            self.stats['l2_avg_latency'] = sum(self._l2_latency_samples) / len(self._l2_latency_samples)
            
            # 清空缓冲区
            self.buffers['market_data_l2'].clear()
            
            if latency_ms > 50:  # 超过50ms警告
                logger.warning(f"L2写入延迟较高: {latency_ms:.1f}ms ({count}条)")
            
        except Exception as e:
            logger.error(f"L2快速刷新失败: {e}")
            self.stats['error_count'] += 1
    
    def _flush_buffer(self, buffer_key: str):
        """刷新指定缓冲区（已持有lock）"""
        if not self.buffers.get(buffer_key):
            return
        
        try:
            buffer = self.buffers[buffer_key]
            count = len(buffer)
            
            if count == 0:
                return
            
            # 确定表名
            table_name = 'market_data' if buffer_key.startswith('market_data') else buffer_key
            
            # 批量插入
            self._batch_insert(table_name, buffer)
            
            # 更新统计
            if buffer_key == 'market_data_l1':
                self.stats['l1_written'] += count
            elif buffer_key == 'market_data_l10':
                self.stats['l10_written'] += count
            elif buffer_key == 'order_book_detail':
                self.stats['order_book_written'] += count
            
            # 清空缓冲区
            self.buffers[buffer_key].clear()
            
        except Exception as e:
            logger.error(f"刷新缓冲区 {buffer_key} 失败: {e}")
            self.stats['error_count'] += 1
    
    def _batch_insert(self, table_name: str, data_list: List[dict]):
        """批量插入数据库"""
        if not data_list:
            return
        
        try:
            # 构造SQL
            if table_name == 'market_data':
                columns = list(data_list[0].keys())
                placeholders = ','.join(['%s'] * len(columns))
                sql = f"""
                    INSERT INTO {table_name} ({','.join(columns)})
                    VALUES ({placeholders})
                    ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq) 
                    DO UPDATE SET 
                        {','.join([f'{col}=EXCLUDED.{col}' for col in columns if col not in ['level1_date', 'level2_symbol', 'level3_type', 'level4_seq']])}
                """
            else:  # order_book_detail
                columns = list(data_list[0].keys())
                placeholders = ','.join(['%s'] * len(columns))
                sql = f"""
                    INSERT INTO {table_name} ({','.join(columns)})
                    VALUES ({placeholders})
                    ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq, level5_position) 
                    DO UPDATE SET 
                        {','.join([f'{col}=EXCLUDED.{col}' for col in columns if col not in ['level1_date', 'level2_symbol', 'level3_type', 'level4_seq', 'level5_position']])}
                """
            
            # 准备数据
            values_list = []
            for data in data_list:
                values = [data.get(col) for col in columns]
                values_list.append(values)
            
            # 执行批量插入
            conn = self.db.get_connection()
            cursor = conn.cursor()
            
            from psycopg2.extras import execute_values
            execute_values(cursor, sql, values_list, template=None, page_size=len(values_list))
            
            conn.commit()
            cursor.close()
            
            # 插入成功后，广播数据给订阅者(Module2.5等)
            if self.enable_broadcast and self.broadcaster and data_list:
                self._broadcast_data(table_name, data_list)
            
            # 插入成功后，通知Module3计算因子
            if table_name == 'market_data' and data_list:
                self._notify_factor_calculation(data_list)
            
        except Exception as e:
            logger.error(f"批量插入 {table_name} 失败: {e}")
            if 'conn' in locals():
                conn.rollback()
            raise
    
    def _broadcast_data(self, table_name: str, data_list: List[dict]):
        """
        广播数据给订阅者(Module2.5等)
        
        Args:
            table_name: 表名
            data_list: 数据列表
        """
        try:
            # 只广播L2和L10数据
            for data in data_list:
                data_type = data.get('level3_type')
                symbol = data.get('level2_symbol')
                
                if not data_type or not symbol:
                    continue
                
                # 只广播L2逐笔和L10快照
                if data_type not in ['L2', 'L10']:
                    continue
                
                # 构造广播消息
                message = {
                    'symbol': symbol,
                    'data_type': data_type,
                    'timestamp': datetime.now().isoformat(),
                    'data': {}
                }
                
                if data_type == 'L2':
                    # L2逐笔数据
                    message['data'] = {
                        'price': data.get('price'),
                        'volume': data.get('volume'),
                        'trade_type': data.get('trade_type'),  # BUY/SELL
                        'time': data.get('timestamp')
                    }
                elif data_type == 'L10':
                    # L10快照数据
                    message['data'] = {
                        'price': data.get('latest_price') or data.get('price'),
                        'change_rate': data.get('change_rate'),
                        'time': data.get('timestamp')
                    }
                
                # 广播消息
                self.broadcaster.broadcast(message)
                
        except Exception as e:
            # 广播失败不影响主流程
            logger.debug(f"数据广播失败（不影响主流程）: {e}")
    
    def _notify_factor_calculation(self, data_list: List[dict]):
        """
        通知Module3计算因子
        
        Args:
            data_list: 刚写入的数据列表
        """
        try:
            # 获取最新的标的和时间
            if not data_list:
                return
            
            latest_record = data_list[-1]
            symbol = latest_record.get('level2_symbol')
            timestamp = latest_record.get('timestamp')
            
            if not symbol or not timestamp:
                return
            
            # 调用Module3的实时计算接口
            import requests
            requests.post(
                'http://localhost:8003/api/calculate/realtime',
                json={
                    'symbol': symbol, 
                    'end_time': timestamp.isoformat() if hasattr(timestamp, 'isoformat') else str(timestamp)
                },
                timeout=1  # 1秒超时，不阻塞
            )
            logger.debug(f"✓ 已通知Module3计算因子: {symbol}")
            
        except requests.Timeout:
            # 超时不影响主流程
            logger.debug(f"通知因子计算超时（不影响主流程）")
        except requests.ConnectionError:
            # Module3未启动，不影响主流程
            logger.debug(f"Module3未启动（不影响主流程）")
        except Exception as e:
            # 任何错误都不影响主流程
            logger.debug(f"通知因子计算失败（不影响主流程）: {e}")
    
    def flush_all(self):
        """手动刷新所有缓冲区"""
        with self._lock:
            for buffer_key in ['market_data_l1', 'market_data_l10', 'order_book_detail']:
                if self.buffers[buffer_key]:
                    self._flush_buffer(buffer_key)
        
        with self._l2_lock:
            if self.buffers['market_data_l2']:
                self._flush_l2_fast()
    
    def get_stats(self):
        """获取统计信息（包含L2延迟）"""
        with self._lock:
            with self._l2_lock:
                return {
                    **self.stats,
                    'buffer_market_data': (len(self.buffers['market_data_l1']) + 
                                          len(self.buffers['market_data_l2']) + 
                                          len(self.buffers['market_data_l10'])),
                    'buffer_order_book': len(self.buffers['order_book_detail']),
                    'buffer_l2': len(self.buffers['market_data_l2']),  # L2专用缓冲大小
                    'flush_count': self.stats['normal_flush_count'] + self.stats['l2_flush_count']
                }

