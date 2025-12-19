# coding: utf-8
"""
通道基类 - 所有级别通道的基础
提供WebSocket连接、消息处理、健康监控等通用功能
"""
import logging
import threading
import time
import queue
import websocket
import requests
from typing import Optional, List, Dict, Any
from datetime import datetime

logger = logging.getLogger(__name__)


class BaseChannel:
    """通道基类 - 所有L1/L2/L10通道的基础"""
    
    def __init__(self, level: str, symbols: List[str], config: dict,
                 data_parser, batch_writer, db_manager):
        """
        初始化通道
        
        Args:
            level: 通道级别 ('L1', 'L2', 'L10')
            symbols: 订阅标的列表（纯代码，如 ['113697', '128130']）
            config: 配置字典
            data_parser: 数据解析器实例
            batch_writer: 批量写入器实例
            db_manager: 数据库管理器实例
        """
        self.level = level.upper()
        self.symbols = symbols
        self.config = config
        self.data_parser = data_parser
        self.batch_writer = batch_writer
        self.db = db_manager
        
        # WebSocket相关
        jvconf = config.get('jvquant', config)
        self.app_token = jvconf.get('app_token', '')
        self.server_api = jvconf.get('server_api', 'https://jvquant.com/query/server')
        self.fixed_server = jvconf.get('fixed_server')
        
        self.ws: Optional[websocket.WebSocketApp] = None
        self.ws_url: Optional[str] = None
        self.server_address: Optional[str] = None
        self.available_quota: Optional[int] = None  # 可用额度
        self.is_connected = False
        self.is_running = False
        
        # 消息队列
        self.message_queue = queue.Queue(maxsize=10000)
        
        # 线程
        self._ws_thread: Optional[threading.Thread] = None
        self._process_thread: Optional[threading.Thread] = None
        self._health_thread: Optional[threading.Thread] = None
        
        # 统计信息
        self.stats = {
            'connected': False,
            'subscribed': False,
            'start_time': None,
            'last_message_time': None,
            'messages_received': 0,
            'data_parsed': 0,
            'data_written': 0,
            'errors': 0,
            'reconnects': 0,
            'queue_size': 0
        }
        
        # 健康监控配置
        self.message_timeout = 180  # 3分钟没消息判定异常
        self.reconnect_delay = 5
        self.max_reconnect_attempts = 10
        
        logger.info(f"[{self.level}] Channel initialized, symbols={len(symbols)}")
    
    def start(self) -> bool:
        """启动通道"""
        if self.is_running:
            logger.warning(f"[{self.level}] Channel is already running")
            return False
        
        logger.info(f"[{self.level}] Starting channel...")
        
        # 先获取quota（独立于WebSocket连接）
        self._fetch_quota()
        
        # 获取服务器地址
        self.ws_url = self._get_server_address()
        if not self.ws_url:
            logger.error(f"[{self.level}] Failed to get server address")
            return False
        
        # 创建WebSocket连接
        self.ws = websocket.WebSocketApp(
            self.ws_url,
            on_open=lambda ws: self._on_open(ws),
            on_message=lambda ws, msg: self._on_message(ws, msg),
            on_error=lambda ws, err: self._on_error(ws, err),
            on_close=lambda ws, code, msg: self._on_close(ws, code, msg)
        )
        
        # 启动WebSocket线程
        self.is_running = True
        
        # 从配置获取心跳设置
        ws_conf = self.config.get('jvquant', {}).get('ws_config', {})
        ping_interval = ws_conf.get('ping_interval', 10)
        ping_timeout = ws_conf.get('ping_timeout', 5)
        
        logger.info(f"[{self.level}] Starting WS with ping_interval={ping_interval}s, ping_timeout={ping_timeout}s")
        
        self._ws_thread = threading.Thread(
            target=lambda: self.ws.run_forever(ping_interval=ping_interval, ping_timeout=ping_timeout),
            name=f"WS-{self.level}",
            daemon=True
        )
        self._ws_thread.start()
        
        # 启动数据处理线程
        self.stats['start_time'] = datetime.now()
        self._process_thread = threading.Thread(
            target=self._process_messages,
            name=f"Process-{self.level}",
            daemon=True
        )
        self._process_thread.start()
        
        # 启动健康监控线程
        self._health_thread = threading.Thread(
            target=self._health_check_loop,
            name=f"Health-{self.level}",
            daemon=True
        )
        self._health_thread.start()
        
        logger.info(f"[{self.level}] Channel started successfully")
        return True
    
    def stop(self):
        """停止通道"""
        logger.info(f"[{self.level}] Stopping channel...")
        self.is_running = False
        
        # 关闭WebSocket
        if self.ws:
            try:
                self.ws.close()
            except:
                pass
        
        # 等待线程结束
        if self._ws_thread and self._ws_thread.is_alive():
            self._ws_thread.join(timeout=2)
        if self._process_thread and self._process_thread.is_alive():
            self._process_thread.join(timeout=2)
        if self._health_thread and self._health_thread.is_alive():
            self._health_thread.join(timeout=2)
        
        self.is_connected = False
        self.stats['connected'] = False
        logger.info(f"[{self.level}] Channel stopped")
    
    def _fetch_quota(self):
        """独立获取quota信息"""
        try:
            params = {
                'token': self.app_token,
                'type': self.level
            }
            
            logger.info(f"[{self.level}] Fetching quota from jvQuant API...")
            response = requests.get(self.server_api, params=params, timeout=30)
            
            if response.status_code == 200:
                data = response.json()
                logger.debug(f"[{self.level}] API response: {data}")
                
                # 多种方式尝试解析可用额度
                quota = None
                
                # 方式1: 直接字段
                for key in ['quota', 'available_quota', 'balance', 'Quota', 'AvailableQuota']:
                    if key in data and data[key] is not None:
                        quota = data[key]
                        break
                
                # 方式2: 嵌套在某个对象里
                if quota is None and 'data' in data and isinstance(data['data'], dict):
                    for key in ['quota', 'available_quota', 'balance']:
                        if key in data['data']:
                            quota = data['data'][key]
                            break
                
                if quota is not None:
                    try:
                        self.available_quota = int(quota)
                        logger.info(f"[{self.level}] ✓ Available quota: {self.available_quota}")
                    except Exception as e:
                        logger.warning(f"[{self.level}] Failed to parse quota value: {quota}, error: {e}")
                else:
                    logger.warning(f"[{self.level}] No quota field found in API response. Response keys: {list(data.keys())}")
            else:
                logger.warning(f"[{self.level}] Failed to fetch quota, status code: {response.status_code}")
        
        except Exception as e:
            logger.error(f"[{self.level}] Error fetching quota: {e}")
            import traceback
            logger.debug(traceback.format_exc())
    
    def _get_server_address(self) -> Optional[str]:
        """获取WebSocket服务器地址"""
        # 如果配置了固定服务器，直接使用
        if self.fixed_server:
            logger.info(f"[{self.level}] Using fixed server: {self.fixed_server}")
            if self.fixed_server.startswith('ws://') or self.fixed_server.startswith('wss://'):
                return f"{self.fixed_server}/?token={self.app_token}"
            else:
                return f"ws://{self.fixed_server}/?token={self.app_token}"
        
        # 从jvQuant API获取服务器地址
        try:
            params = {
                'market': 'ab',
                'type': 'websocket',
                'token': self.app_token
            }
            
            logger.info(f"[{self.level}] Requesting server address from jvQuant API...")
            response = requests.get(self.server_api, params=params, timeout=30)
            
            if response.status_code == 200:
                data = response.json()
                server = data.get('server') or data.get('ip')
                
                if server:
                    self.server_address = server
                    logger.info(f"[{self.level}] Got server: {server}")
                    
                    # 处理server地址，移除可能的前缀
                    if server.startswith('ws://'):
                        server = server[5:]  # 移除 'ws://'
                    elif server.startswith('wss://'):
                        server = server[6:]  # 移除 'wss://'
                    
                    # 统一添加ws://前缀
                    return f"ws://{server}/?token={self.app_token}"
            
            logger.error(f"[{self.level}] Failed to get server address")
            return None
            
        except Exception as e:
            logger.error(f"[{self.level}] Error getting server address: {e}")
            return None
    
    def _on_open(self, ws):
        """WebSocket连接建立"""
        self.is_connected = True
        self.stats['connected'] = True
        logger.info(f"[{self.level}] WebSocket connected")
        
        # 发送订阅命令
        self._subscribe()
    
    def _subscribe(self):
        """发送订阅命令"""
        try:
            # 构建订阅字符串: all=lv1_113697,lv1_128130,...
            level_num = self.level.replace('L', '')
            sub_items = [f"lv{level_num}_{symbol}" for symbol in self.symbols]
            sub_cmd = f"all={','.join(sub_items)}"
            
            logger.info(f"[{self.level}] Subscribing: {sub_cmd[:100]}...")
            self.ws.send(sub_cmd)
            
            self.stats['subscribed'] = True
            logger.info(f"[{self.level}] Subscription sent ({len(sub_items)} items)")
            
        except Exception as e:
            logger.error(f"[{self.level}] Failed to subscribe: {e}")
    
    def _on_message(self, ws, message):
        """接收WebSocket消息"""
        try:
            # 更新统计
            self.stats['messages_received'] += 1
            self.stats['last_message_time'] = time.time()
            
            # 放入消息队列
            try:
                self.message_queue.put(message, block=False)
                self.stats['queue_size'] = self.message_queue.qsize()
            except queue.Full:
                logger.warning(f"[{self.level}] Message queue full, dropping message")
                
        except Exception as e:
            logger.error(f"[{self.level}] Error handling message: {e}")
    
    def _on_error(self, ws, error):
        """WebSocket错误"""
        logger.error(f"[{self.level}] WebSocket error: {error}")
        self.stats['errors'] += 1
    
    def _on_close(self, ws, close_status_code, close_msg):
        """WebSocket连接关闭"""
        was_connected = self.is_connected
        self.is_connected = False
        self.stats['connected'] = False
        
        logger.warning(f"[{self.level}] WebSocket closed (code={close_status_code}, msg={close_msg})")
        
        # 如果仍在运行，触发重连
        if self.is_running and was_connected:
            logger.info(f"[{self.level}] Will attempt to reconnect in {self.reconnect_delay}s...")
            threading.Timer(self.reconnect_delay, self._reconnect).start()
    
    def _reconnect(self):
        """重连逻辑"""
        if not self.is_running:
            return
        
        logger.info(f"[{self.level}] Attempting to reconnect...")
        self.stats['reconnects'] += 1
        
        try:
            # 关闭旧连接
            if self.ws:
                try:
                    self.ws.close()
                except:
                    pass
            
            # 重新获取服务器地址
            self.ws_url = self._get_server_address()
            if not self.ws_url:
                logger.error(f"[{self.level}] Failed to get server address for reconnect")
                # 5秒后再试
                threading.Timer(5, self._reconnect).start()
                return
            
            # 创建新连接
            self.ws = websocket.WebSocketApp(
                self.ws_url,
                on_open=lambda ws: self._on_open(ws),
                on_message=lambda ws, msg: self._on_message(ws, msg),
                on_error=lambda ws, err: self._on_error(ws, err),
                on_close=lambda ws, code, msg: self._on_close(ws, code, msg)
            )
            
            # 启动新的WebSocket线程
            ws_conf = self.config.get('jvquant', {}).get('ws_config', {})
            ping_interval = ws_conf.get('ping_interval', 10)
            ping_timeout = ws_conf.get('ping_timeout', 5)
            
            self._ws_thread = threading.Thread(
                target=lambda: self.ws.run_forever(ping_interval=ping_interval, ping_timeout=ping_timeout),
                name=f"WS-{self.level}-Reconnect",
                daemon=True
            )
            self._ws_thread.start()
            
            logger.info(f"[{self.level}] Reconnect initiated")
            
        except Exception as e:
            logger.error(f"[{self.level}] Reconnect failed: {e}")
            # 继续尝试重连
            threading.Timer(self.reconnect_delay, self._reconnect).start()
    
    def _process_messages(self):
        """处理消息队列 - 由子类实现具体解析逻辑"""
        logger.info(f"[{self.level}] Data processing thread started")
        
        while self.is_running:
            try:
                # 从队列获取消息
                try:
                    message = self.message_queue.get(timeout=1)
                except queue.Empty:
                    continue
                
                # 调用子类的解析方法
                self._parse_and_save(message)
                
            except Exception as e:
                logger.error(f"[{self.level}] Message processing error: {e}")
                self.stats['errors'] += 1
        
        logger.info(f"[{self.level}] Data processing thread stopped")
    
    def _parse_and_save(self, message):
        """解析并保存消息 - 需要子类实现"""
        raise NotImplementedError("Subclass must implement _parse_and_save method")
    
    def _health_check_loop(self):
        """健康检查循环"""
        logger.info(f"[{self.level}] Health monitor started")
        
        while self.is_running:
            try:
                # 检查1: 连接状态
                if not self.is_connected:
                    logger.warning(f"[{self.level}] Health check: Not connected")
                
                # 检查2: 消息接收超时
                last_msg_time = self.stats.get('last_message_time')
                if last_msg_time:
                    elapsed = time.time() - last_msg_time
                    if elapsed > self.message_timeout:
                        logger.warning(f"[{self.level}] Health check: No message for {int(elapsed)}s")
                        # 触发重连
                        if self.is_connected:
                            logger.warning(f"[{self.level}] Triggering reconnect due to message timeout")
                            try:
                                self.ws.close()  # 关闭会触发_on_close，从而触发重连
                            except:
                                pass
                
                # 检查3: 队列堆积
                queue_size = self.message_queue.qsize()
                if queue_size > 5000:
                    logger.warning(f"[{self.level}] Health check: Queue backlog {queue_size}")
                
                time.sleep(10)  # 每10秒检查一次
                
            except Exception as e:
                logger.error(f"[{self.level}] Health check error: {e}")
                time.sleep(10)
        
        logger.info(f"[{self.level}] Health monitor stopped")
    
    def get_status(self) -> Dict[str, Any]:
        """获取通道状态"""
        # 直接返回扁平化的数据结构，前端期望统计数据在顶层
        return {
            'level': self.level,
            'connected': self.is_connected,
            'subscribed': self.stats['subscribed'],
            'symbols_count': len(self.symbols),
            'messages_received': self.stats['messages_received'],
            'data_parsed': self.stats['data_parsed'],
            'data_written': self.stats['data_written'],
            'errors': self.stats['errors'],
            'reconnects': self.stats['reconnects'],
            'queue_size': self.message_queue.qsize(),
            'last_message_time': self.stats.get('last_message_time'),
            'uptime': (datetime.now() - self.stats['start_time']).total_seconds() if self.stats['start_time'] else 0,
            'available_quota': self.available_quota,  # 可用额度
            'server': self.server_address  # 服务器地址
        }

