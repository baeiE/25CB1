# coding: utf-8
"""
数据流订阅客户端
从Module2订阅实时数据流
"""
import logging
import requests
import time
import threading
from datetime import datetime
from typing import Callable, Optional, Dict, List
import json

logger = logging.getLogger(__name__)


class DataStreamClient:
    """
    数据流订阅客户端
    通过HTTP长轮询从Module2获取实时数据
    """
    
    def __init__(self, module2_host: str = "localhost", module2_port: int = 8002):
        """
        Args:
            module2_host: Module2主机地址
            module2_port: Module2端口
        """
        self.module2_host = module2_host
        self.module2_port = module2_port
        self.base_url = f"http://{module2_host}:{module2_port}"
        
        self.subscriber_id = None
        self.is_running = False
        self.poll_thread = None
        
        # 回调函数
        self.on_l2_tick = None
        self.on_l10_snapshot = None
        
        # 统计信息
        self.stats = {
            'total_messages': 0,
            'l2_messages': 0,
            'l10_messages': 0,
            'errors': 0,
            'last_message_time': None
        }
        
        logger.info(f"数据流客户端初始化: {self.base_url}")
    
    def subscribe(self, symbols: Optional[List[str]] = None, 
                  data_types: Optional[List[str]] = None) -> bool:
        """
        订阅数据流
        
        Args:
            symbols: 订阅的标的列表，None表示全部
            data_types: 订阅的数据类型，默认['L2', 'L10']
        
        Returns:
            bool: 是否成功订阅
        """
        try:
            url = f"{self.base_url}/api/stream/subscribe"
            
            payload = {}
            if symbols:
                payload['symbols'] = symbols
            if data_types:
                payload['data_types'] = data_types
            else:
                payload['data_types'] = ['L2', 'L10']
            
            response = requests.post(url, json=payload, timeout=5)
            
            if response.status_code == 200:
                result = response.json()
                if result.get('status') == 'success':
                    self.subscriber_id = result.get('subscriber_id')
                    logger.info(f"✓ 订阅成功: {self.subscriber_id}")
                    logger.info(f"  过滤器: {payload}")
                    return True
            
            logger.error(f"订阅失败: {response.text}")
            return False
            
        except Exception as e:
            logger.error(f"订阅失败: {e}")
            return False
    
    def unsubscribe(self) -> bool:
        """取消订阅"""
        if not self.subscriber_id:
            return True
        
        try:
            url = f"{self.base_url}/api/stream/unsubscribe/{self.subscriber_id}"
            response = requests.post(url, timeout=5)
            
            if response.status_code == 200:
                logger.info("✓ 取消订阅成功")
                self.subscriber_id = None
                return True
            
            return False
            
        except Exception as e:
            logger.error(f"取消订阅失败: {e}")
            return False
    
    def start_polling(self, on_l2_tick: Callable = None, 
                      on_l10_snapshot: Callable = None):
        """
        启动轮询线程
        
        Args:
            on_l2_tick: L2数据回调函数 callback(symbol, tick_data)
            on_l10_snapshot: L10数据回调函数 callback(symbol, snapshot_data)
        """
        if not self.subscriber_id:
            logger.error("未订阅，无法启动轮询")
            return False
        
        self.on_l2_tick = on_l2_tick
        self.on_l10_snapshot = on_l10_snapshot
        
        self.is_running = True
        self.poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self.poll_thread.start()
        
        logger.info("✓ 轮询线程启动")
        return True
    
    def stop_polling(self):
        """停止轮询"""
        self.is_running = False
        if self.poll_thread:
            self.poll_thread.join(timeout=5)
        logger.info("轮询线程停止")
    
    def _poll_loop(self):
        """轮询循环"""
        poll_url = f"{self.base_url}/api/stream/poll/{self.subscriber_id}"
        
        consecutive_errors = 0
        max_consecutive_errors = 10
        
        while self.is_running:
            try:
                response = requests.get(poll_url, timeout=2)
                
                if response.status_code == 200:
                    result = response.json()
                    
                    if result.get('status') == 'success':
                        messages = result.get('messages', [])
                        
                        # 处理消息
                        for msg in messages:
                            self._handle_message(msg)
                        
                        # 重置错误计数
                        consecutive_errors = 0
                        
                        # 如果有消息，立即继续轮询；否则短暂休眠
                        if not messages:
                            time.sleep(0.1)
                    else:
                        logger.warning(f"轮询返回错误: {result.get('message')}")
                        time.sleep(1)
                else:
                    consecutive_errors += 1
                    logger.warning(f"轮询失败: HTTP {response.status_code}")
                    time.sleep(1)
                    
            except requests.exceptions.Timeout:
                # 超时是正常的（长轮询），继续
                continue
                
            except Exception as e:
                consecutive_errors += 1
                logger.error(f"轮询错误: {e}")
                self.stats['errors'] += 1
                
                # 连续错误过多，停止轮询
                if consecutive_errors >= max_consecutive_errors:
                    logger.error(f"连续错误{consecutive_errors}次，停止轮询")
                    self.is_running = False
                    break
                
                time.sleep(2)
    
    def _handle_message(self, msg: Dict):
        """处理单条消息"""
        try:
            symbol = msg.get('symbol')
            data_type = msg.get('data_type')
            data = msg.get('data', {})
            
            self.stats['total_messages'] += 1
            self.stats['last_message_time'] = datetime.now()
            
            # 添加时间戳
            if 'time' not in data:
                timestamp_str = msg.get('timestamp')
                if timestamp_str:
                    data['time'] = datetime.fromisoformat(timestamp_str)
                else:
                    data['time'] = datetime.now()
            
            # 根据类型分发
            if data_type == 'L2' and self.on_l2_tick:
                self.stats['l2_messages'] += 1
                self.on_l2_tick(symbol, data)
                
            elif data_type == 'L10' and self.on_l10_snapshot:
                self.stats['l10_messages'] += 1
                self.on_l10_snapshot(symbol, data)
                
        except Exception as e:
            logger.error(f"处理消息失败: {e}")
            self.stats['errors'] += 1
    
    def get_stats(self) -> Dict:
        """获取统计信息"""
        return {
            **self.stats,
            'subscriber_id': self.subscriber_id,
            'is_running': self.is_running
        }
    
    def check_connection(self) -> bool:
        """检查与Module2的连接"""
        try:
            url = f"{self.base_url}/api/status"
            response = requests.get(url, timeout=3)
            return response.status_code == 200
        except:
            return False


if __name__ == '__main__':
    # 测试数据流客户端
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    def on_l2(symbol, data):
        print(f"[L2] {symbol}: price={data.get('price')}, volume={data.get('volume')}")
    
    def on_l10(symbol, data):
        print(f"[L10] {symbol}: price={data.get('price')}")
    
    client = DataStreamClient()
    
    # 检查连接
    if not client.check_connection():
        print("无法连接到Module2，请确保Module2正在运行")
        exit(1)
    
    # 订阅
    if client.subscribe(symbols=None, data_types=['L2', 'L10']):
        print("订阅成功，开始轮询...")
        
        # 启动轮询
        client.start_polling(on_l2_tick=on_l2, on_l10_snapshot=on_l10)
        
        # 运行60秒
        try:
            time.sleep(60)
        except KeyboardInterrupt:
            print("\n停止...")
        
        # 停止并取消订阅
        client.stop_polling()
        client.unsubscribe()
        
        # 显示统计
        stats = client.get_stats()
        print(f"\n统计信息:")
        print(f"  总消息数: {stats['total_messages']}")
        print(f"  L2消息: {stats['l2_messages']}")
        print(f"  L10消息: {stats['l10_messages']}")
        print(f"  错误次数: {stats['errors']}")

