# coding: utf-8
"""
数据流广播器
将L2/L10数据实时推送给订阅者（Module2.5等）
支持队列订阅和HTTP推送两种模式
"""
import logging
from datetime import datetime
from typing import Dict, List, Any
from queue import Queue, Empty
import threading
import requests

logger = logging.getLogger(__name__)


class StreamBroadcaster:
    """
    数据流广播器
    支持多个订阅者订阅实时数据流
    """
    
    def __init__(self, max_queue_size: int = 1000, enable_http_push: bool = True):
        """
        Args:
            max_queue_size: 每个订阅者的消息队列最大大小
            enable_http_push: 启用HTTP推送到Module 2.5
        """
        self.subscribers = {}  # {subscriber_id: {'queue': Queue, 'filter': dict}}
        self.subscriber_id_counter = 0
        self.lock = threading.Lock()
        self.max_queue_size = max_queue_size
        
        # HTTP推送配置
        self.enable_http_push = enable_http_push
        self.module25_url = "http://localhost:8025"
        self.http_push_stats = {
            'total_pushed': 0,
            'failed_pushes': 0,
            'last_push_time': None
        }
        
        # 统计信息
        self.stats = {
            'total_broadcasts': 0,
            'total_subscribers': 0,
            'dropped_messages': 0
        }
        
        logger.info("数据流广播器初始化完成")
        if enable_http_push:
            logger.info(f"HTTP推送已启用: {self.module25_url}")
    
    def subscribe(self, subscriber_filter: Dict = None) -> str:
        """
        订阅数据流
        
        Args:
            subscriber_filter: 过滤条件 {
                'symbols': ['128130.SZ'],  # 订阅的标的列表，None表示全部
                'data_types': ['L2', 'L10'],  # 订阅的数据类型
            }
        
        Returns:
            str: 订阅者ID
        """
        with self.lock:
            self.subscriber_id_counter += 1
            subscriber_id = f"subscriber_{self.subscriber_id_counter}"
            
            self.subscribers[subscriber_id] = {
                'queue': Queue(maxsize=self.max_queue_size),
                'filter': subscriber_filter or {},
                'created_at': datetime.now(),
                'message_count': 0
            }
            
            self.stats['total_subscribers'] = len(self.subscribers)
            logger.info(f"新订阅者: {subscriber_id}, 过滤器: {subscriber_filter}")
            
            return subscriber_id
    
    def unsubscribe(self, subscriber_id: str):
        """取消订阅"""
        with self.lock:
            if subscriber_id in self.subscribers:
                del self.subscribers[subscriber_id]
                self.stats['total_subscribers'] = len(self.subscribers)
                logger.info(f"订阅者 {subscriber_id} 已取消订阅")
    
    def broadcast(self, message: Dict[str, Any]):
        """
        广播消息给所有订阅者
        
        Args:
            message: {
                'symbol': str,
                'data_type': 'L2'/'L10',
                'data': dict,
                'timestamp': datetime
            }
        """
        self.stats['total_broadcasts'] += 1
        
        symbol = message.get('symbol')
        data_type = message.get('data_type')
        
        # 1. 队列广播（原有逻辑）
        with self.lock:
            subscribers_to_send = []
            
            for sub_id, sub_info in self.subscribers.items():
                # 检查过滤条件
                filter_cond = sub_info['filter']
                
                # 过滤标的
                if 'symbols' in filter_cond and filter_cond['symbols']:
                    if symbol not in filter_cond['symbols']:
                        continue
                
                # 过滤数据类型
                if 'data_types' in filter_cond and filter_cond['data_types']:
                    if data_type not in filter_cond['data_types']:
                        continue
                
                subscribers_to_send.append((sub_id, sub_info))
        
        # 发送消息到队列（在锁外进行）
        for sub_id, sub_info in subscribers_to_send:
            try:
                sub_info['queue'].put_nowait(message)
                sub_info['message_count'] += 1
            except Exception as e:
                # 队列满，丢弃消息
                self.stats['dropped_messages'] += 1
                logger.warning(f"订阅者 {sub_id} 队列满，消息被丢弃")
        
        # 2. HTTP推送到Module 2.5（新增）
        if self.enable_http_push and data_type in ['L2', 'L10']:
            self._push_to_module25(message)
    
    def _push_to_module25(self, message: Dict[str, Any]):
        """
        通过HTTP推送数据到Module 2.5
        
        Args:
            message: 消息数据
        """
        try:
            symbol = message.get('symbol')
            data_type = message.get('data_type')
            data = message.get('data', {})
            timestamp = message.get('timestamp')
            
            # 构建推送数据（符合Module 2.5的API格式）
            payload = {
                'symbol': symbol,
                'timestamp': timestamp.isoformat() if isinstance(timestamp, datetime) else timestamp,
                'data': data  # 数据嵌套在data字段中
            }
            
            # 根据数据类型选择不同的端点
            if data_type == 'L2':
                endpoint = f"{self.module25_url}/api/stream/l2_tick"
            elif data_type == 'L10':
                endpoint = f"{self.module25_url}/api/stream/l10_tick"
            else:
                return
            
            # 异步推送（不阻塞主流程）
            def push_async():
                try:
                    resp = requests.post(endpoint, json=payload, timeout=0.5)
                    if resp.status_code == 200:
                        self.http_push_stats['total_pushed'] += 1
                        self.http_push_stats['last_push_time'] = datetime.now()
                    else:
                        self.http_push_stats['failed_pushes'] += 1
                        if self.http_push_stats['failed_pushes'] % 100 == 0:
                            logger.warning(f"HTTP推送失败: {resp.status_code}")
                except requests.exceptions.Timeout:
                    self.http_push_stats['failed_pushes'] += 1
                except requests.exceptions.ConnectionError:
                    self.http_push_stats['failed_pushes'] += 1
                    # 每1000次失败才记录一次日志，避免刷屏
                    if self.http_push_stats['failed_pushes'] % 1000 == 0:
                        logger.warning(f"无法连接到Module 2.5: {self.module25_url}")
                except Exception as e:
                    self.http_push_stats['failed_pushes'] += 1
            
            # 使用线程异步推送
            threading.Thread(target=push_async, daemon=True).start()
            
        except Exception as e:
            logger.error(f"准备推送数据时出错: {e}")
    
    def get_messages(self, subscriber_id: str, timeout: float = 0.1) -> List[Dict]:
        """
        获取订阅者的消息
        
        Args:
            subscriber_id: 订阅者ID
            timeout: 超时时间（秒）
        
        Returns:
            List of messages
        """
        if subscriber_id not in self.subscribers:
            return []
        
        messages = []
        queue = self.subscribers[subscriber_id]['queue']
        
        try:
            # 获取所有可用消息
            while True:
                try:
                    msg = queue.get_nowait()
                    messages.append(msg)
                except Empty:
                    break
        except Exception as e:
            logger.error(f"获取订阅者 {subscriber_id} 消息失败: {e}")
        
        return messages
    
    def get_subscriber_info(self, subscriber_id: str) -> Dict:
        """获取订阅者信息"""
        if subscriber_id not in self.subscribers:
            return {}
        
        sub_info = self.subscribers[subscriber_id]
        return {
            'subscriber_id': subscriber_id,
            'filter': sub_info['filter'],
            'created_at': sub_info['created_at'].isoformat(),
            'message_count': sub_info['message_count'],
            'queue_size': sub_info['queue'].qsize()
        }
    
    def get_all_subscribers(self) -> List[Dict]:
        """获取所有订阅者信息"""
        with self.lock:
            return [self.get_subscriber_info(sub_id) for sub_id in self.subscribers.keys()]
    
    def get_stats(self) -> Dict:
        """获取统计信息"""
        return {
            **self.stats,
            'active_subscribers': len(self.subscribers),
            'http_push_stats': self.http_push_stats
        }
    


# 全局广播器实例（单例模式）
_global_broadcaster = None

def get_broadcaster() -> StreamBroadcaster:
    """获取全局广播器实例"""
    global _global_broadcaster
    if _global_broadcaster is None:
        _global_broadcaster = StreamBroadcaster()
    return _global_broadcaster

