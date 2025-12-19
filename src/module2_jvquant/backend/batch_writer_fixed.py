# coding: utf-8
"""
修复版批量写入器
解决了原版的所有问题：
1. SQL构造错误
2. 字段不匹配
3. 事务管理问题
4. 数据丢失问题
"""
import threading
import time
import logging
from typing import Dict, List

logger = logging.getLogger(__name__)

class FixedBatchWriter:
    """修复版批量写入器"""
    
    def __init__(self, db_manager, config, broadcast_callback=None):
        """
        初始化批量写入器
        
        Args:
            db_manager: 数据库管理器
            config: 配置字典
            broadcast_callback: 数据广播回调函数 (symbol, data_type, data)
        """
        self.db = db_manager
        self.broadcast_callback = broadcast_callback
        
        # 配置
        self.batch_size = config.get('batch_size', 500)
        self.flush_interval = config.get('flush_interval', 0.5)
        
        # L2快速通道配置
        self.l2_fast_track = config.get('l2_fast_track', True)
        self.l2_batch_size = config.get('l2_batch_size', 100)
        self.l2_flush_interval = config.get('l2_flush_interval', 0.1)
        
        # 数据缓冲区
        self.buffers = {
            'market_data_l1': [],
            'market_data_l2': [],
            'market_data_l10': [],
            'order_book_detail': []
        }
        
        # 线程控制
        self.is_running = False
        self._flush_thread_normal = None
        self._flush_thread_l2 = None
        self._lock = threading.Lock()
        self._l2_lock = threading.Lock()
        
        # 统计信息
        self.stats = {
            'l1_written': 0,
            'l2_written': 0,
            'l10_written': 0,
            'order_book_written': 0,
            'l2_flush_count': 0,
            'normal_flush_count': 0,
            'error_count': 0,
            'l2_avg_latency': 0.0
        }
        
        self._l2_latency_samples = []
        
        logger.info(f"✓ 修复版批量写入器初始化完成")
        logger.info(f"  通用: batch_size={self.batch_size}, flush_interval={self.flush_interval}s")
        if self.l2_fast_track:
            logger.info(f"  L2快速通道: batch_size={self.l2_batch_size}, flush_interval={self.l2_flush_interval}s")
    
    def start(self):
        """启动定时刷新线程"""
        if self.is_running:
            logger.warning("批量写入器已经在运行")
            return
        
        self.is_running = True
        
        # 启动普通数据刷新线程
        self._flush_thread_normal = threading.Thread(target=self._flush_loop_normal, name="FlushNormal")
        self._flush_thread_normal.daemon = True
        self._flush_thread_normal.start()
        
        # 启动L2快速通道
        if self.l2_fast_track:
            self._flush_thread_l2 = threading.Thread(target=self._flush_loop_l2, name="FlushL2Fast")
            self._flush_thread_l2.daemon = True
            self._flush_thread_l2.start()
            logger.info("✓ L2快速通道已启动")
        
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
        添加数据到缓冲区
        
        Args:
            table_name: 表名 ('market_data' 或 'order_book_detail')
            data: 数据字典
            data_type: 数据类型 ('L1', 'L2', 'L10')
        """
        if table_name == 'market_data':
            # 根据数据类型路由
            if data_type == 'L2' and self.l2_fast_track:
                with self._l2_lock:
                    self.buffers['market_data_l2'].append(data)
                    if len(self.buffers['market_data_l2']) >= self.l2_batch_size:
                        self._flush_l2_fast()
            else:
                buffer_key = f'market_data_{data_type.lower()}' if data_type else 'market_data_l1'
                with self._lock:
                    if buffer_key in self.buffers:
                        self.buffers[buffer_key].append(data)
                        if len(self.buffers[buffer_key]) >= self.batch_size:
                            self._flush_buffer(buffer_key)
        
        elif table_name == 'order_book_detail':
            with self._lock:
                self.buffers['order_book_detail'].append(data)
                if len(self.buffers['order_book_detail']) >= self.batch_size:
                    self._flush_buffer('order_book_detail')
    
    def _flush_loop_normal(self):
        """普通数据刷新循环"""
        while self.is_running:
            try:
                time.sleep(self.flush_interval)
                
                with self._lock:
                    if self.buffers['market_data_l1']:
                        self._flush_buffer('market_data_l1')
                    if self.buffers['market_data_l10']:
                        self._flush_buffer('market_data_l10')
                    if self.buffers['order_book_detail']:
                        self._flush_buffer('order_book_detail')
                    
                    self.stats['normal_flush_count'] += 1
                    
            except Exception as e:
                logger.error(f"普通数据刷新出错: {e}")
    
    def _flush_loop_l2(self):
        """L2快速通道刷新循环"""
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
            buffer = list(self.buffers['market_data_l2'])
            count = len(buffer)
            
            if count == 0:
                return
            
            # 写入L2数据
            success_count = self._write_l2_data(buffer)
            
            # 更新统计
            self.stats['l2_written'] += success_count
            
            # 记录延迟
            latency_ms = (time.time() - start_time) * 1000
            self._l2_latency_samples.append(latency_ms)
            if len(self._l2_latency_samples) > 100:
                self._l2_latency_samples.pop(0)
            self.stats['l2_avg_latency'] = sum(self._l2_latency_samples) / len(self._l2_latency_samples)
            
            # 清空缓冲区
            self.buffers['market_data_l2'].clear()
            
            if latency_ms > 50:
                logger.warning(f"L2写入延迟较高: {latency_ms:.1f}ms ({count}条)")
            
        except Exception as e:
            logger.error(f"L2快速刷新失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            self.stats['error_count'] += 1
    
    def _flush_buffer(self, buffer_key: str):
        """刷新指定缓冲区（已持有lock）"""
        if not self.buffers.get(buffer_key):
            return
        
        try:
            buffer = list(self.buffers[buffer_key])
            count = len(buffer)
            
            if count == 0:
                return
            
            # 根据类型写入
            success_count = 0
            if buffer_key == 'market_data_l1':
                success_count = self._write_l1_data(buffer)
                self.stats['l1_written'] += success_count
            elif buffer_key == 'market_data_l10':
                success_count = self._write_l10_data(buffer)
                self.stats['l10_written'] += success_count
            elif buffer_key == 'order_book_detail':
                success_count = self._write_order_book_detail(buffer)
                self.stats['order_book_written'] += success_count
            
            # 清空缓冲区
            self.buffers[buffer_key].clear()
            
        except Exception as e:
            logger.error(f"刷新缓冲区 {buffer_key} 失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            self.stats['error_count'] += 1
    
    def _write_l1_data(self, data_list: List[dict]) -> int:
        """写入L1数据（优化版：使用executemany批量插入）"""
        if not data_list:
            return 0
        
        # 调试日志
        logger.info(f"[DEBUG] 尝试写入L1数据: {len(data_list)}条")
        if data_list:
            sample = data_list[0]
            logger.info(f"[DEBUG] 样本数据: symbol={sample.get('level2_symbol')} seq={sample.get('level4_seq')} price={sample.get('latest_price')}")
        
        try:
            conn = self.db.get_connection()
            if not conn:
                raise Exception("数据库连接失败")
            
            cursor = conn.cursor()
            
            # 构建SQL和数据
            sql = """
                INSERT INTO market_data (
                    level1_date, level2_symbol, level3_type, level4_seq,
                    push_time, symbol_name, latest_price, change_rate, 
                    turnover, volume
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq) 
                DO UPDATE SET 
                    push_time = EXCLUDED.push_time,
                    symbol_name = EXCLUDED.symbol_name,
                    latest_price = EXCLUDED.latest_price,
                    change_rate = EXCLUDED.change_rate,
                    turnover = EXCLUDED.turnover,
                    volume = EXCLUDED.volume
            """
            
            values = [
                (d['level1_date'], d['level2_symbol'], d['level3_type'], 
                 d['level4_seq'], d['push_time'], d['symbol_name'],
                 d['latest_price'], d['change_rate'], d['turnover'], 
                 d['volume'])
                for d in data_list
            ]
            
            # 批量执行
            cursor.executemany(sql, values)
            conn.commit()
            
            logger.debug(f"✓ 批量写入L1数据: {len(data_list)}条")
            return len(data_list)
            
        except Exception as e:
            logger.error(f"批量写入L1数据失败: {e}")
            if conn:
                conn.rollback()
            # 尝试逐条插入（降级策略）
            return self._write_l1_data_fallback(data_list)
    
    def _write_l1_data_fallback(self, data_list: List[dict]) -> int:
        """L1数据逐条插入（降级策略）"""
        logger.warning(f"批量插入失败，降级为逐条插入 ({len(data_list)}条)")
        success_count = 0
        
        try:
            conn = self.db.get_connection()
            cursor = conn.cursor()
            
            for data in data_list:
                try:
                    cursor.execute("""
                        INSERT INTO market_data (
                            level1_date, level2_symbol, level3_type, level4_seq,
                            push_time, symbol_name, latest_price, change_rate, 
                            turnover, volume
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq) 
                        DO UPDATE SET 
                            push_time = EXCLUDED.push_time,
                            symbol_name = EXCLUDED.symbol_name,
                            latest_price = EXCLUDED.latest_price,
                            change_rate = EXCLUDED.change_rate,
                            turnover = EXCLUDED.turnover,
                            volume = EXCLUDED.volume
                    """, (
                        data['level1_date'], data['level2_symbol'], data['level3_type'], 
                        data['level4_seq'], data['push_time'], data['symbol_name'],
                        data['latest_price'], data['change_rate'], data['turnover'], 
                        data['volume']
                    ))
                    success_count += 1
                except Exception as e:
                    logger.error(f"写入L1单条数据失败: {e}, symbol={data.get('level2_symbol')}")
                    self.stats['error_count'] += 1
            
            conn.commit()
            logger.info(f"✓ 逐条写入L1数据: {success_count}/{len(data_list)}条")
            return success_count
            
        except Exception as e:
            logger.error(f"逐条写入L1数据失败: {e}")
            if conn:
                conn.rollback()
            return success_count
    
    def _write_l2_data(self, data_list: List[dict]) -> int:
        """写入L2数据（优化版：使用executemany批量插入）"""
        if not data_list:
            return 0
        
        try:
            conn = self.db.get_connection()
            if not conn:
                raise Exception("数据库连接失败")
            
            cursor = conn.cursor()
            
            sql = """
                INSERT INTO market_data (
                    level1_date, level2_symbol, level3_type, level4_seq,
                    trade_time, trade_id, trade_price, trade_quantity
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq) 
                DO UPDATE SET 
                    trade_time = EXCLUDED.trade_time,
                    trade_id = EXCLUDED.trade_id,
                    trade_price = EXCLUDED.trade_price,
                    trade_quantity = EXCLUDED.trade_quantity
            """
            
            values = [
                (d['level1_date'], d['level2_symbol'], d['level3_type'],
                 d['level4_seq'], d['trade_time'], d['trade_id'],
                 d['trade_price'], d['trade_quantity'])
                for d in data_list
            ]
            
            cursor.executemany(sql, values)
            conn.commit()
            
            logger.debug(f"✓ 批量写入L2数据: {len(data_list)}条")
            
            # 触发数据广播（推送给Module2.5）
            if self.broadcast_callback:
                for data in data_list:
                    try:
                        self.broadcast_callback(
                            symbol=data.get('level2_symbol'),
                            data_type='L2',
                            data={
                                'price': data.get('trade_price'),
                                'volume': data.get('trade_quantity'),
                                'time': data.get('trade_time'),
                                'trade_id': data.get('trade_id')
                            }
                        )
                    except Exception as e:
                        logger.debug(f"广播L2数据失败: {e}")
            
            return len(data_list)
            
        except Exception as e:
            logger.error(f"批量写入L2数据失败: {e}")
            if conn:
                conn.rollback()
            return self._write_l2_data_fallback(data_list)
    
    def _write_l2_data_fallback(self, data_list: List[dict]) -> int:
        """L2数据逐条插入（降级策略）"""
        logger.warning(f"批量插入失败，降级为逐条插入 ({len(data_list)}条)")
        success_count = 0
        
        try:
            conn = self.db.get_connection()
            cursor = conn.cursor()
            
            for data in data_list:
                try:
                    cursor.execute("""
                        INSERT INTO market_data (
                            level1_date, level2_symbol, level3_type, level4_seq,
                            trade_time, trade_id, trade_price, trade_quantity
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq) 
                        DO UPDATE SET 
                            trade_time = EXCLUDED.trade_time,
                            trade_id = EXCLUDED.trade_id,
                            trade_price = EXCLUDED.trade_price,
                            trade_quantity = EXCLUDED.trade_quantity
                    """, (
                        data['level1_date'], data['level2_symbol'], data['level3_type'],
                        data['level4_seq'], data['trade_time'], data['trade_id'],
                        data['trade_price'], data['trade_quantity']
                    ))
                    success_count += 1
                except Exception as e:
                    logger.error(f"写入L2单条数据失败: {e}, symbol={data.get('level2_symbol')}")
                    self.stats['error_count'] += 1
            
            conn.commit()
            logger.info(f"✓ 逐条写入L2数据: {success_count}/{len(data_list)}条")
            return success_count
            
        except Exception as e:
            logger.error(f"逐条写入L2数据失败: {e}")
            if conn:
                conn.rollback()
            return success_count
    
    def _write_l10_data(self, data_list: List[dict]) -> int:
        """写入L10数据（优化版：使用executemany批量插入）"""
        if not data_list:
            return 0
        
        try:
            conn = self.db.get_connection()
            if not conn:
                raise Exception("数据库连接失败")
            
            cursor = conn.cursor()
            
            sql = """
                INSERT INTO market_data (
                    level1_date, level2_symbol, level3_type, level4_seq,
                    push_time, symbol_name, latest_price, prev_close,
                    turnover, volume
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq) 
                DO UPDATE SET 
                    push_time = EXCLUDED.push_time,
                    symbol_name = EXCLUDED.symbol_name,
                    latest_price = EXCLUDED.latest_price,
                    prev_close = EXCLUDED.prev_close,
                    turnover = EXCLUDED.turnover,
                    volume = EXCLUDED.volume
            """
            
            values = [
                (d['level1_date'], d['level2_symbol'], d['level3_type'],
                 d['level4_seq'], d['push_time'], d['symbol_name'],
                 d['latest_price'], d['prev_close'], d['turnover'],
                 d['volume'])
                for d in data_list
            ]
            
            cursor.executemany(sql, values)
            conn.commit()
            
            logger.debug(f"✓ 批量写入L10数据: {len(data_list)}条")
            
            # 触发数据广播（推送给Module2.5）
            if self.broadcast_callback:
                for data in data_list:
                    try:
                        self.broadcast_callback(
                            symbol=data.get('level2_symbol'),
                            data_type='L10',
                            data={
                                'price': data.get('latest_price'),
                                'time': data.get('push_time'),
                                'change_rate': data.get('change_rate'),
                                'turnover': data.get('turnover'),
                                'volume': data.get('volume')
                            }
                        )
                    except Exception as e:
                        logger.debug(f"广播L10数据失败: {e}")
            
            return len(data_list)
            
        except Exception as e:
            logger.error(f"批量写入L10数据失败: {e}")
            if conn:
                conn.rollback()
            return self._write_l10_data_fallback(data_list)
    
    def _write_l10_data_fallback(self, data_list: List[dict]) -> int:
        """L10数据逐条插入（降级策略）"""
        logger.warning(f"批量插入失败，降级为逐条插入 ({len(data_list)}条)")
        success_count = 0
        
        try:
            conn = self.db.get_connection()
            cursor = conn.cursor()
            
            for data in data_list:
                try:
                    cursor.execute("""
                        INSERT INTO market_data (
                            level1_date, level2_symbol, level3_type, level4_seq,
                            push_time, symbol_name, latest_price, prev_close,
                            turnover, volume
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq) 
                        DO UPDATE SET 
                            push_time = EXCLUDED.push_time,
                            symbol_name = EXCLUDED.symbol_name,
                            latest_price = EXCLUDED.latest_price,
                            prev_close = EXCLUDED.prev_close,
                            turnover = EXCLUDED.turnover,
                            volume = EXCLUDED.volume
                    """, (
                        data['level1_date'], data['level2_symbol'], data['level3_type'],
                        data['level4_seq'], data['push_time'], data['symbol_name'],
                        data['latest_price'], data['prev_close'], data['turnover'],
                        data['volume']
                    ))
                    success_count += 1
                except Exception as e:
                    logger.error(f"写入L10单条数据失败: {e}, symbol={data.get('level2_symbol')}")
                    self.stats['error_count'] += 1
            
            conn.commit()
            logger.info(f"✓ 逐条写入L10数据: {success_count}/{len(data_list)}条")
            return success_count
            
        except Exception as e:
            logger.error(f"逐条写入L10数据失败: {e}")
            if conn:
                conn.rollback()
            return success_count
    
    def _write_order_book_detail(self, data_list: List[dict]) -> int:
        """写入档位数据（优化版：使用executemany批量插入）"""
        if not data_list:
            return 0
        
        try:
            conn = self.db.get_connection()
            if not conn:
                raise Exception("数据库连接失败")
            
            cursor = conn.cursor()
            
            sql = """
                INSERT INTO order_book_detail (
                    level1_date, level2_symbol, level3_type, level4_seq, level5_position,
                    side, quantity, price
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq, level5_position, side)
                DO UPDATE SET 
                    quantity = EXCLUDED.quantity,
                    price = EXCLUDED.price
            """
            
            values = [
                (d['level1_date'], d['level2_symbol'], d['level3_type'],
                 d['level4_seq'], d['level5_position'], d['side'],
                 d['quantity'], d['price'])
                for d in data_list
            ]
            
            cursor.executemany(sql, values)
            conn.commit()
            
            logger.debug(f"✓ 批量写入档位数据: {len(data_list)}条")
            return len(data_list)
            
        except Exception as e:
            logger.error(f"批量写入档位数据失败: {e}")
            if conn:
                conn.rollback()
            return self._write_order_book_detail_fallback(data_list)
    
    def _write_order_book_detail_fallback(self, data_list: List[dict]) -> int:
        """档位数据逐条插入（降级策略）"""
        logger.warning(f"批量插入失败，降级为逐条插入 ({len(data_list)}条)")
        success_count = 0
        
        try:
            conn = self.db.get_connection()
            cursor = conn.cursor()
            
            for data in data_list:
                try:
                    cursor.execute("""
                        INSERT INTO order_book_detail (
                            level1_date, level2_symbol, level3_type, level4_seq, level5_position,
                            side, quantity, price
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq, level5_position, side)
                        DO UPDATE SET 
                            quantity = EXCLUDED.quantity,
                            price = EXCLUDED.price
                    """, (
                        data['level1_date'], data['level2_symbol'], data['level3_type'],
                        data['level4_seq'], data['level5_position'], data['side'],
                        data['quantity'], data['price']
                    ))
                    success_count += 1
                except Exception as e:
                    logger.error(f"写入档位单条数据失败: {e}, symbol={data.get('level2_symbol')}")
                    self.stats['error_count'] += 1
            
            conn.commit()
            logger.info(f"✓ 逐条写入档位数据: {success_count}/{len(data_list)}条")
            return success_count
            
        except Exception as e:
            logger.error(f"逐条写入档位数据失败: {e}")
            if conn:
                conn.rollback()
            return success_count
    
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
        """获取统计信息"""
        with self._lock:
            with self._l2_lock:
                return {
                    **self.stats,
                    'buffer_market_data': (len(self.buffers['market_data_l1']) + 
                                          len(self.buffers['market_data_l2']) + 
                                          len(self.buffers['market_data_l10'])),
                    'buffer_order_book': len(self.buffers['order_book_detail']),
                    'buffer_l2': len(self.buffers['market_data_l2']),
                    'flush_count': self.stats['normal_flush_count'] + self.stats['l2_flush_count']
                }

