# coding: utf-8
"""
jvQuant WebSocket客户端
用于连接jvQuant实时行情服务，接收L1/L2/L10数据
"""
import logging
import queue
import threading
import time
import requests
import websocket
from typing import Optional, Dict, Any, List, Callable
from datetime import datetime

logger = logging.getLogger(__name__)

class JvQuantWebSocketClient:
    """jvQuant WebSocket客户端"""
    
    def __init__(self, config: dict):
        """
        初始化WebSocket客户端
        
        Args:
            config: jvQuant配置字典
        """
        self.config = config
        
        # WebSocket连接参数
        self.username = config.get('username', '')
        self.app_token = config.get('app_token', '')
        self.server_api = config.get('server_api', 'http://jvquant.com/query/server')
        
        # 服务器地址（动态获取）
        self.server = None
        self.ws_url = None
        
        # WebSocket对象
        self.ws: Optional[websocket.WebSocketApp] = None
        self.is_connected = False
        self.is_running = True
        
        # 可用额度
        self.available_quota = None  # 从服务器获取的可用额度
        
        # 消息队列
        ws_config = config.get('ws_config', {})
        max_queue_size = config.get('data_config', {}).get('max_queue_size', 10000)
        self.message_queue = queue.Queue(maxsize=max_queue_size)
        
        # WebSocket配置
        self.ping_interval = ws_config.get('ping_interval', 30)
        self.ping_timeout = ws_config.get('ping_timeout', 10)
        self.reconnect_delay = ws_config.get('reconnect_delay', 5)
        
        # 回调处理器
        self.on_connected_handler: Optional[Callable] = None
        self.on_disconnected_handler: Optional[Callable] = None
        self.on_message_handler: Optional[Callable] = None
        
        # 心跳跟踪
        self.last_pong = time.time()
        self._heartbeat_thread: Optional[threading.Thread] = None
        self._ws_thread: Optional[threading.Thread] = None
        
        logger.info("✓ WebSocket客户端初始化完成")
    
    def _get_server_address(self) -> Optional[str]:
        """
        从jvQuant API获取WebSocket服务器地址
        
        参考: http://jvquant.com/query/server?market=ab&type=websocket&token=<Token>
        
        Returns:
            服务器地址，格式: ip:port
        """
        try:
            params = {
                'market': 'ab',  # 沪深市场
                'type': 'websocket',
                'token': self.app_token
            }
            
            logger.info(f"正在获取jvQuant服务器地址...")
            logger.info(f"API: {self.server_api}")
            logger.info(f"Token: {self.app_token[:8]}...")
            
            response = requests.get(self.server_api, params=params, timeout=30)
            
            if response.status_code == 200:
                data = response.json()
                logger.info(f"API响应: {data}")
                
                code = data.get('code', '')
                message = data.get('message', '')
                server = data.get('server', '') or data.get('ip', '')
                
                # 从API响应中提取可用额度
                quota = data.get('quota') or data.get('available_quota') or data.get('balance')
                if quota is not None:
                    try:
                        self.available_quota = int(quota)
                        logger.info(f"✓ 从API获取到可用额度: {self.available_quota}")
                    except Exception as e:
                        logger.warning(f"解析API额度失败: {e}")
                
                if code == '0' and server:
                    logger.info(f"✓ 成功获取服务器地址: {server}")
                    return server
                else:
                    logger.error(f"✗ API返回错误: code={code}, message={message}")
                    return None
            else:
                logger.error(f"✗ HTTP请求失败: {response.status_code}")
                logger.error(f"响应内容: {response.text}")
                return None
                
        except Exception as e:
            logger.error(f"✗ 获取服务器地址失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return None
    
    def connect(self) -> bool:
        """
        连接到WebSocket服务器
        
        Returns:
            True: 连接成功
            False: 连接失败
        """
        if self.is_connected:
            logger.warning("WebSocket已经连接")
            return True
        
        # 获取服务器地址
        if not self.server:
            self.server = self._get_server_address()
            if not self.server:
                logger.error("✗ 无法获取jvQuant服务器地址")
                return False
        
        # 构建WebSocket URL
        if self.server.startswith('ws://') or self.server.startswith('wss://'):
            self.ws_url = f"{self.server}/?token={self.app_token}"
        else:
            self.ws_url = f"ws://{self.server}/?token={self.app_token}"
        
        try:
            logger.info(f"正在连接到jvQuant WebSocket服务器...")
            logger.info(f"URL: {self.ws_url[:50]}...")
            
            # 创建WebSocket连接
            self.ws = websocket.WebSocketApp(
                self.ws_url,
                on_open=lambda ws: self._on_open(ws),
                on_message=lambda ws, msg: self._on_message(ws, msg),
                on_error=lambda ws, err: self._on_error(ws, err),
                on_close=lambda ws, code, msg: self._on_close(ws, code, msg),
                on_pong=lambda ws, msg: self._on_pong(ws, msg)
            )
            
            # 启动WebSocket线程
            self._ws_thread = threading.Thread(
                target=self.ws.run_forever,
                kwargs={
                    'ping_interval': self.ping_interval,
                    'ping_timeout': self.ping_timeout
                }
            )
            self._ws_thread.daemon = True
            self._ws_thread.start()
            
            # 启动心跳检测线程
            self._start_heartbeat()
            
            # 等待连接建立（最多10秒）
            wait_time = 0
            while not self.is_connected and wait_time < 10:
                time.sleep(0.5)
                wait_time += 0.5
            
            if self.is_connected:
                logger.info("✓ WebSocket连接成功")
                return True
            else:
                logger.error("✗ WebSocket连接超时")
                return False
                
        except Exception as e:
            logger.error(f"✗ 连接WebSocket服务器失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False
    
    def disconnect(self):
        """关闭WebSocket连接"""
        logger.info("正在关闭WebSocket连接...")
        self.is_running = False
        
        # 停止心跳线程
        if self._heartbeat_thread:
            self._heartbeat_thread.join(timeout=2)
        
        # 关闭WebSocket连接
        if self.ws:
            self.ws.close()
        
        # 等待WebSocket线程结束
        if self._ws_thread:
            self._ws_thread.join(timeout=2)
        
        self.is_connected = False
        logger.info("✓ WebSocket连接已关闭")
    
    def subscribe(self, symbols: List[Dict[str, Any]]) -> bool:
        """
        订阅行情数据
        
        Args:
            symbols: 标的列表，格式: [{"symbol": "128130", "levels": ["L1", "L2", "L10"]}]
                     注意: symbol 应该是纯代码（不带市场后缀）
        
        Returns:
            True: 订阅成功
            False: 订阅失败
        """
        if not self.is_connected:
            logger.error("✗ WebSocket未连接，无法订阅")
            return False
        
        try:
            # 构建订阅字符串
            # 格式: all=lv1_128130,lv2_128130,lv10_128130,lv1_113039,...
            sub_items = []
            for item in symbols:
                symbol = item.get('symbol', '')
                levels = item.get('levels', [])
                
                # 提取纯代码（去掉.SZ/.SH后缀）
                if '.' in symbol:
                    symbol = symbol.split('.')[0]
                
                if not symbol or not levels:
                    continue
                
                for level in levels:
                    level_lower = level.lower()
                    if level_lower == 'l1':
                        sub_items.append(f"lv1_{symbol}")
                    elif level_lower == 'l2':
                        sub_items.append(f"lv2_{symbol}")
                    elif level_lower == 'l10':
                        sub_items.append(f"lv10_{symbol}")
            
            if not sub_items:
                logger.warning("没有有效的订阅项")
                return False
            
            # 发送订阅命令
            sub_cmd = f"all={','.join(sub_items)}"
            logger.info(f"发送订阅命令: {sub_cmd[:100]}...")
            logger.info(f"订阅项数量: {len(sub_items)}")
            
            self.ws.send(sub_cmd)
            logger.info("✓ 订阅命令已发送")
            return True
            
        except Exception as e:
            logger.error(f"✗ 发送订阅命令失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False
    
    def get_message(self, timeout: float = 0.1) -> Optional[Dict[str, Any]]:
        """
        从消息队列获取一条消息（非阻塞）
        
        Args:
            timeout: 超时时间（秒）
        
        Returns:
            消息对象，格式: {'type': message_type, 'message': data, 'time': timestamp}
            None: 队列为空
        """
        try:
            return self.message_queue.get(timeout=timeout)
        except queue.Empty:
            return None
    
    def _on_open(self, ws):
        """WebSocket连接建立回调"""
        self.is_connected = True
        logger.info("✓ WebSocket连接已建立")
        
        if self.on_connected_handler:
            try:
                self.on_connected_handler(self)
            except Exception as e:
                logger.error(f"执行连接回调时出错: {e}")
    
    def _on_message(self, ws, message):
        """接收到WebSocket消息回调"""
        try:
            # 检查消息类型
            if isinstance(message, bytes):
                # 二进制消息（行情数据）
                message_type = websocket.ABNF.OPCODE_BINARY
            else:
                # 文本消息（系统消息、订阅确认等）
                message_type = websocket.ABNF.OPCODE_TEXT
                
                # 记录系统消息
                if isinstance(message, str) and len(message) < 200:
                    logger.info(f"收到系统消息: {message}")
                    
                    # 解析可用额度
                    if '可用额度' in message:
                        try:
                            # 格式: "0#服务器已连接，Token:xxx，可用额度:22094"
                            parts = message.split('可用额度:')
                            if len(parts) == 2:
                                quota_str = parts[1].strip()
                                self.available_quota = int(quota_str)
                                logger.info(f"✓ 解析到可用额度: {self.available_quota}")
                        except Exception as e:
                            logger.warning(f"解析可用额度失败: {e}")
                    
                    return
            
            # 构建消息对象
            msg_obj = {
                'type': message_type,
                'message': message,  # 保持原始格式（bytes或str）
                'time': datetime.now().timestamp()
            }
            
            # 放入消息队列
            try:
                self.message_queue.put(msg_obj, block=False)
            except queue.Full:
                logger.warning("消息队列已满，丢弃消息")
            
            # 调用消息处理回调
            if self.on_message_handler:
                try:
                    self.on_message_handler(self, msg_obj)
                except Exception as e:
                    logger.error(f"执行消息回调时出错: {e}")
                    
        except Exception as e:
            logger.error(f"处理WebSocket消息时出错: {e}")
    
    def _on_error(self, ws, error):
        """WebSocket错误回调"""
        logger.error(f"WebSocket错误: {error}")
    
    def _on_close(self, ws, close_status_code, close_msg):
        """WebSocket连接关闭回调"""
        was_connected = self.is_connected
        self.is_connected = False
        
        close_info = f"状态码: {close_status_code}" if close_status_code else "未知状态码"
        if close_msg:
            close_info += f", 消息: {close_msg}"
        
        logger.info(f"WebSocket连接已关闭 ({close_info})")
        
        # 触发断开连接回调
        if was_connected and self.on_disconnected_handler:
            try:
                self.on_disconnected_handler(self)
            except Exception as e:
                logger.error(f"执行断开连接回调时出错: {e}")
        
        # 如果服务仍在运行，尝试重连
        if self.is_running:
            logger.info(f"将在 {self.reconnect_delay} 秒后尝试重新连接...")
            threading.Thread(target=self._reconnect).start()
    
    def _on_pong(self, ws, data):
        """收到pong响应回调"""
        self.last_pong = time.time()
    
    def _reconnect(self):
        """重新连接WebSocket服务器"""
        time.sleep(self.reconnect_delay)
        
        if not self.is_running:
            return
        
        try:
            # 关闭旧连接
            if self.ws:
                try:
                    self.ws.close()
                except:
                    pass
            
            # 重新连接
            logger.info("尝试重新连接...")
            self.connect()
            
        except Exception as e:
            logger.error(f"重新连接失败: {e}")
    
    def _start_heartbeat(self):
        """启动心跳检测线程（增强版：支持自动重连）"""
        if self._heartbeat_thread:
            return
        
        def heartbeat_check():
            """
            心跳检测循环
            - 检查pong响应时间
            - 检查消息接收时间
            - 自动重连
            """
            last_message_time = time.time()
            reconnect_attempts = 0
            max_reconnect_attempts = 3
            
            while self.is_running:
                try:
                    if self.is_connected:
                        current_time = time.time()
                        
                        # 检查1: pong响应超时（60秒）
                        pong_elapsed = current_time - self.last_pong
                        if pong_elapsed > 60:
                            logger.warning(f"⚠ 心跳超时: 已{int(pong_elapsed)}秒未收到pong响应")
                            self._trigger_reconnect("心跳超时")
                            reconnect_attempts += 1
                            continue
                        
                        # 检查2: 消息接收超时（在交易时间内30秒没有消息就异常）
                        # 获取队列大小作为消息接收的指标
                        queue_size = self.message_queue.qsize()
                        message_elapsed = current_time - last_message_time
                        
                        # 如果有新消息，更新时间
                        if queue_size > 0:
                            last_message_time = current_time
                            reconnect_attempts = 0  # 重置重连计数
                        # 如果180秒（3分钟）没有任何消息，触发重连
                        elif message_elapsed > 180:
                            logger.warning(f"⚠ 数据推送异常: 已{int(message_elapsed)}秒未收到消息")
                            self._trigger_reconnect("消息接收超时")
                            last_message_time = current_time  # 重置计时
                            reconnect_attempts += 1
                            continue
                        
                        # 检查重连次数
                        if reconnect_attempts >= max_reconnect_attempts:
                            logger.error(f"❌ 已达到最大重连次数({max_reconnect_attempts})，停止重连")
                            self.is_connected = False
                            reconnect_attempts = 0
                    
                    time.sleep(10)  # 每10秒检查一次
                    
                except Exception as e:
                    logger.error(f"心跳检测出错: {e}")
                    import traceback
                    logger.error(traceback.format_exc())
                    time.sleep(10)
        
        self._heartbeat_thread = threading.Thread(target=heartbeat_check, name="HeartbeatCheck")
        self._heartbeat_thread.daemon = True
        self._heartbeat_thread.start()
        logger.info("✓ 心跳检测线程已启动")
    
    def _trigger_reconnect(self, reason: str):
        """
        触发重新连接
        
        注意：此方法在心跳线程中调用，不要再次启动心跳线程
        """
        logger.warning(f"🔄 触发重连: {reason}")
        
        try:
            # 关闭旧连接
            if self.ws:
                try:
                    self.ws.close()
                except:
                    pass
            
            self.is_connected = False
            
            # 等待一段时间后重连
            logger.info("等待5秒后尝试重新连接...")
            time.sleep(5)
            
            # 获取新的服务器地址
            self.server = self._get_server_address()
            if not self.server:
                logger.error("✗ 无法获取服务器地址，重连失败")
                return
            
            # 构建WebSocket URL
            if self.server.startswith('ws://') or self.server.startswith('wss://'):
                self.ws_url = f"{self.server}/?token={self.app_token}"
            else:
                self.ws_url = f"ws://{self.server}/?token={self.app_token}"
            
            # 创建新的WebSocket连接
            logger.info(f"重新建立WebSocket连接: {self.ws_url[:50]}...")
            self.ws = websocket.WebSocketApp(
                self.ws_url,
                on_open=lambda ws: self._on_open(ws),
                on_message=lambda ws, msg: self._on_message(ws, msg),
                on_error=lambda ws, err: self._on_error(ws, err),
                on_close=lambda ws, code, msg: self._on_close(ws, code, msg),
                on_pong=lambda ws, msg: self._on_pong(ws, msg)
            )
            
            # 在新线程中启动WebSocket
            if self._ws_thread and self._ws_thread.is_alive():
                # 旧线程还在运行，等待它结束
                time.sleep(1)
            
            self._ws_thread = threading.Thread(
                target=self.ws.run_forever,
                kwargs={
                    'ping_interval': self.ping_interval,
                    'ping_timeout': self.ping_timeout
                },
                name="WSThread-Reconnect"
            )
            self._ws_thread.daemon = True
            self._ws_thread.start()
            
            # 等待连接建立
            wait_time = 0
            while not self.is_connected and wait_time < 10:
                time.sleep(0.5)
                wait_time += 0.5
            
            if self.is_connected:
                logger.info("✓ 重新连接成功")
                # 重置心跳时间
                self.last_pong = time.time()
            else:
                logger.error("✗ 重新连接失败（超时）")
                
        except Exception as e:
            logger.error(f"✗ 重新连接过程出错: {e}")
            import traceback
            logger.error(traceback.format_exc())

