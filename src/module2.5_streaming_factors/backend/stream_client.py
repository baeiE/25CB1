# coding: utf-8
"""
数据流订阅客户端
订阅Module2的数据流，接收L2/L10数据
"""
import logging
import time
import threading
import requests
from datetime import datetime
from typing import Callable, Optional

logger = logging.getLogger(__name__)


class StreamClient:
    """
    数据流订阅客户端
    使用HTTP长轮询方式从Module2接收数据
    """
    
    def __init__(
        self,
        module2_host: str,
        module2_port: int,
        on_l2_tick: Callable = None,
        on_l10_snapshot: Callable = None,
        filter_symbols: list = None,
        filter_data_types: list = None
    ):
        """
        Args:
            module2_host: Module2主机地址
            module2_port: Module2端口
            on_l2_tick: L2数据回调函数 (symbol, tick_data)
            on_l10_snapshot: L10数据回调函数 (symbol, snapshot_data)
            filter_symbols: 订阅的标的列表
            filter_data_types: 订阅的数据类型 ['L2', 'L10']
        """
        self.module2_url = f"http://{module2_host}:{module2_port}"
        self.on_l2_tick = on_l2_tick
        self.on_l10_snapshot = on_l10_snapshot
        
        self.filter_symbols = filter_symbols
        self.filter_data_types = filter_data_types or ['L2', 'L10']
        
        self.subscriber_id = None
        self.is_running = False
        self.poll_thread = None
        
        # 统计
        self.stats = {
            'total_messages': 0,
            'l2_messages': 0,
            'l10_messages': 0,
            'errors': 0,
            'last_message_time': None
        }
        
        logger.info(f"数据流客户端初始化: {self.module2_url}")
    
    def start(self) -> bool:
        """启动订阅"""
        if self.is_running:
            logger.warning("订阅已在运行中")
            return True
        
        try:
            # 1. 订阅数据流
            subscribe_url = f"{self.module2_url}/api/stream/subscribe"
            payload = {
                'symbols': self.filter_symbols,
                'data_types': self.filter_data_types
            }
            
            response = requests.post(subscribe_url, json=payload, timeout=5)
            result = response.json()
            
            if result.get('status') != 'success':
                raise Exception(f"订阅失败: {result.get('message')}")
            
            self.subscriber_id = result.get('subscriber_id')
            logger.info(f"✓ 订阅成功: {self.subscriber_id}")
            logger.info(f"  过滤器: {result.get('filter')}")
            
            # 2. 启动轮询线程
            self.is_running = True
            self.poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
            self.poll_thread.start()
            logger.info("✓ 轮询线程启动")
            
            return True
            
        except Exception as e:
            logger.error(f"启动订阅失败: {e}")
            self.is_running = False
            return False
    
    def stop(self):
        """停止订阅"""
        if not self.is_running:
            return
        
        logger.info("正在停止订阅...")
        self.is_running = False
        
        # 等待轮询线程结束
        if self.poll_thread:
            self.poll_thread.join(timeout=5)
        
        # 取消订阅
        if self.subscriber_id:
            try:
                unsubscribe_url = f"{self.module2_url}/api/stream/unsubscribe/{self.subscriber_id}"
                requests.post(unsubscribe_url, timeout=3)
                logger.info("✓ 取消订阅成功")
            except Exception as e:
                logger.error(f"取消订阅失败: {e}")
        
        logger.info("✓ 订阅已停止")
    
    def _poll_loop(self):
        """轮询循环"""
        logger.info("开始轮询数据流...")
        
        while self.is_running:
            try:
                # 轮询获取消息
                poll_url = f"{self.module2_url}/api/stream/poll/{self.subscriber_id}"
                response = requests.get(poll_url, timeout=3)
                result = response.json()
                
                if result.get('status') == 'success':
                    messages = result.get('messages', [])
                    
                    for msg in messages:
                        self._process_message(msg)
                
                # 短暂休眠
                time.sleep(0.1)  # 100ms轮询间隔
                
            except requests.exceptions.Timeout:
                # 超时很正常，继续轮询
                pass
            except Exception as e:
                logger.error(f"轮询失败: {e}")
                self.stats['errors'] += 1
                time.sleep(1)  # 出错后等待1秒
        
        logger.info("轮询线程已退出")
    
    def _process_message(self, message: dict):
        """处理收到的消息"""
        try:
            symbol = message.get('symbol')
            data_type = message.get('data_type')
            data = message.get('data', {})
            timestamp_str = message.get('timestamp')
            
            # 解析时间戳
            if timestamp_str:
                try:
                    data['time'] = datetime.fromisoformat(timestamp_str)
                except:
                    data['time'] = datetime.now()
            else:
                data['time'] = datetime.now()
            
            self.stats['total_messages'] += 1
            self.stats['last_message_time'] = datetime.now()
            
            # 根据数据类型调用回调
            if data_type == 'L2' and self.on_l2_tick:
                self.on_l2_tick(symbol, data)
                self.stats['l2_messages'] += 1
            
            elif data_type == 'L10' and self.on_l10_snapshot:
                self.on_l10_snapshot(symbol, data)
                self.stats['l10_messages'] += 1
            
        except Exception as e:
            logger.error(f"处理消息失败: {e}")
            self.stats['errors'] += 1
    
    def get_stats(self) -> dict:
        """获取统计信息"""
        return {
            **self.stats,
            'is_running': self.is_running,
            'subscriber_id': self.subscriber_id
        }

