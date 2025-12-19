# coding: utf-8
"""
统一订阅器 - 单WebSocket连接处理所有级别数据
解决账户并发连接数限制问题
"""
import logging
import threading
import time
import queue
import websocket
import requests
import zlib
from typing import Optional, List, Dict, Any
from datetime import datetime

logger = logging.getLogger(__name__)


class UnifiedSubscriber:
    """统一订阅器 - 使用单个WebSocket连接订阅所有级别数据"""
    
    def __init__(self, levels: List[str], symbols: List[str], config: dict, 
                 data_parser, batch_writer):
        """
        初始化统一订阅器
        
        Args:
            levels: 级别列表 (['L1', 'L2', 'L10'])
            symbols: 订阅标的列表 (纯代码，如 ['113697', '123207'])
            config: 配置字典
            data_parser: 数据解析器实例
            batch_writer: 批量写入器实例
        """
        self.levels = [level.upper() for level in levels]
        self.symbols = symbols
        self.config = config
        self.data_parser = data_parser
        self.batch_writer = batch_writer
        
        # WebSocket相关
        jvconf = config.get('jvquant', config)
        self.app_token = jvconf.get('app_token', '')
        self.server_api = jvconf.get('server_api', 'https://jvquant.com/query/server')
        self.fixed_server = jvconf.get('fixed_server')
        self.ws: Optional[websocket.WebSocketApp] = None
        self.ws_url: Optional[str] = None
        self.is_connected = False
        self.is_running = False
        self.server_address: Optional[str] = None
        self.available_quota: Optional[int] = None
        
        # 消息队列
        self.message_queue = queue.Queue(maxsize=10000)
        
        # 统计信息（按级别分类）
        self.stats = {
            'connected': False,
            'subscribed': False,
            'start_time': None,
            'channels': {}
        }
        
        # 为每个级别初始化统计
        for level in self.levels:
            self.stats['channels'][level] = {
                'messages_received': 0,
                'data_parsed': 0,
                'data_written': 0,
                'errors': 0
            }
        
        # 线程
        self._ws_thread: Optional[threading.Thread] = None
        self._process_thread: Optional[threading.Thread] = None
        
        logger.info(f"[统一订阅器] 初始化完成，级别: {self.levels}, 标的数: {len(self.symbols)}")
    
    def _get_server_address(self) -> Optional[str]:
        """获取WebSocket服务器地址"""
        # 优先使用固定服务器
        if self.fixed_server:
            server = self.fixed_server
            ws_url = f"{server}/?token={self.app_token}"
            self.server_address = server
            logger.info(f"[统一订阅器] 使用固定服务器: {server}")
            return ws_url

        try:
            params = {
                'market': 'ab',
                'type': 'websocket',
                'token': self.app_token
            }
            response = requests.get(self.server_api, params=params, timeout=12)
            
            if response.status_code == 200:
                data = response.json()
                server = data.get('server', '') or data.get('address') or data.get('ws')
                if server:
                    ws_url = f"{server}/?token={self.app_token}"
                    self.server_address = server
                    self.available_quota = data.get('available_quota') or data.get('quota') or data.get('balance')
                    logger.info(f"[统一订阅器] 获取服务器地址: {server}")
                    return ws_url
                else:
                    logger.warning(f"[统一订阅器] 服务器API返回无server字段: {data}")
            else:
                logger.error(f"[统一订阅器] 服务器API状态码: {response.status_code}")
        except Exception as e:
            logger.error(f"[统一订阅器] 获取服务器地址失败: {e}")
        
        # 尝试备用API
        try:
            fallback_url = f"http://111.231.134.92:9016/app/getServerAddress/{self.app_token}"
            resp = requests.get(fallback_url, timeout=8)
            if resp.status_code == 200 and resp.text:
                data = {}
                try:
                    data = resp.json()
                except Exception:
                    pass
                server = (data.get('server') if isinstance(data, dict) else None)
                if not server:
                    import re
                    m = re.search(r"ws:\/\/[^\"'\s]+", resp.text)
                    server = m.group(0) if m else None
                if server:
                    ws_url = f"{server}/?token={self.app_token}"
                    self.server_address = server
                    self.available_quota = (data.get('available_quota') if isinstance(data, dict) else None)
                    logger.info(f"[统一订阅器] 备用API获取服务器地址: {server}")
                    return ws_url
        except Exception as e:
            logger.error(f"[统一订阅器] 备用API获取失败: {e}")
        
        return None
    
    def _build_subscribe_command(self) -> str:
        """构建订阅命令 - 包含所有级别"""
        sub_items = []
        
        for level in self.levels:
            if level == 'L1':
                prefix = 'lv1_'
            elif level == 'L2':
                prefix = 'lv2_'
            elif level == 'L10':
                prefix = 'lv10_'
            else:
                continue
            
            # 为每个标的添加该级别的订阅
            for symbol in self.symbols:
                sub_items.append(f"{prefix}{symbol}")
        
        sub_cmd = f"all={','.join(sub_items)}"
        logger.info(f"[统一订阅器] 订阅命令: {sub_cmd[:100]}...")
        return sub_cmd
    
    def _on_open(self, ws):
        """WebSocket连接建立"""
        self.is_connected = True
        self.stats['connected'] = True
        logger.info(f"[统一订阅器] ✓ WebSocket连接建立")
        
        # 发送订阅命令
        try:
            time.sleep(1)
            sub_cmd = self._build_subscribe_command()
            ws.send(sub_cmd)
            self.stats['subscribed'] = True
            logger.info(f"[统一订阅器] ✓ 订阅命令已发送（{len(self.symbols)}标的 x {len(self.levels)}级别）")
        except Exception as e:
            logger.error(f"[统一订阅器] ✗ 发送订阅命令失败: {e}")
    
    def _on_message(self, ws, message):
        """接收WebSocket消息"""
        try:
            if isinstance(message, str):
                logger.info(f"[统一订阅器] 文本消息: {message}")
                # 尝试解析可用额度
                try:
                    if '可用额度' in message or '额度' in message:
                        import re
                        m = re.search(r"可用额度[:：]?(\d+)", message)
                        if not m:
                            m = re.search(r"(quota|balance)[:：]?(\d+)", message, re.IGNORECASE)
                        if m:
                            self.available_quota = int(m.group(1) if m.lastindex == 1 else m.group(2))
                except Exception:
                    pass
                return
            
            # 二进制消息 - 放入队列等待处理
            try:
                self.message_queue.put(message, block=False)
            except queue.Full:
                logger.warning(f"[统一订阅器] 消息队列已满")
                
        except Exception as e:
            logger.error(f"[统一订阅器] 消息处理错误: {e}")
    
    def _on_error(self, ws, error):
        """WebSocket错误"""
        logger.error(f"[统一订阅器] WebSocket错误: {error}")
        # 累加所有级别的错误计数
        for level in self.levels:
            self.stats['channels'][level]['errors'] += 1
    
    def _on_close(self, ws, close_status_code, close_msg):
        """WebSocket连接关闭"""
        self.is_connected = False
        self.stats['connected'] = False
        logger.info(f"[统一订阅器] WebSocket连接关闭")
    
    def _process_messages(self):
        """处理消息队列 - 根据前缀分发到不同级别的处理器"""
        logger.info(f"[统一订阅器] 数据处理线程启动")
        
        while self.is_running:
            try:
                # 从队列获取消息
                try:
                    message = self.message_queue.get(timeout=1)
                except queue.Empty:
                    continue
                
                # 解压缩
                try:
                    decompressed = zlib.decompress(message, -zlib.MAX_WBITS)
                    data_str = decompressed.decode('utf-8')
                except Exception as e:
                    logger.error(f"[统一订阅器] 解压缩失败: {e}")
                    continue
                
                # 根据前缀判断数据级别并处理
                if data_str.startswith('lv1_'):
                    self._process_l1_data(data_str)
                elif data_str.startswith('lv2_'):
                    self._process_l2_data(data_str)
                elif data_str.startswith('lv10_'):
                    self._process_l10_data(data_str)
                else:
                    logger.warning(f"[统一订阅器] 未知数据格式: {data_str[:50]}")
                    
            except Exception as e:
                logger.error(f"[统一订阅器] 数据处理错误: {e}")
        
        logger.info(f"[统一订阅器] 数据处理线程停止")
    
    def _process_l1_data(self, data_str: str):
        """处理L1数据"""
        try:
            self.stats['channels']['L1']['messages_received'] += 1
            
            result = self.data_parser._parse_l1_data(data_str)
            if result:
                self.stats['channels']['L1']['data_parsed'] += 1
                
                # 写入主数据
                self.batch_writer.add_data('market_data', result['main_data'], 'L1')
                
                # 写入订单簿数据
                for order in result.get('order_book', []):
                    self.batch_writer.add_data('order_book_detail', order)
                
                self.stats['channels']['L1']['data_written'] += 1
        except Exception as e:
            logger.error(f"[统一订阅器-L1] 处理错误: {e}")
            self.stats['channels']['L1']['errors'] += 1
    
    def _process_l2_data(self, data_str: str):
        """处理L2数据"""
        try:
            self.stats['channels']['L2']['messages_received'] += 1
            
            result = self.data_parser._parse_l2_data(data_str)
            if result:
                trades = result.get('trades', [])
                self.stats['channels']['L2']['data_parsed'] += len(trades)
                
                # 写入交易数据
                for trade in trades:
                    self.batch_writer.add_data('market_data', trade, 'L2')
                
                self.stats['channels']['L2']['data_written'] += len(trades)
        except Exception as e:
            logger.error(f"[统一订阅器-L2] 处理错误: {e}")
            self.stats['channels']['L2']['errors'] += 1
    
    def _process_l10_data(self, data_str: str):
        """处理L10数据"""
        try:
            self.stats['channels']['L10']['messages_received'] += 1
            
            result = self.data_parser._parse_l10_data(data_str)
            if result:
                self.stats['channels']['L10']['data_parsed'] += 1
                
                # 写入主数据
                self.batch_writer.add_data('market_data', result['main_data'], 'L10')
                
                # 写入订单簿数据
                for order in result.get('order_book', []):
                    self.batch_writer.add_data('order_book_detail', order)
                
                self.stats['channels']['L10']['data_written'] += 1
        except Exception as e:
            logger.error(f"[统一订阅器-L10] 处理错误: {e}")
            self.stats['channels']['L10']['errors'] += 1
    
    def start(self):
        """启动订阅"""
        if self.is_running:
            logger.warning(f"[统一订阅器] 订阅器已在运行")
            return False
        
        logger.info(f"[统一订阅器] 启动订阅器...")
        
        # 获取服务器地址
        self.ws_url = self._get_server_address()
        if not self.ws_url:
            logger.error(f"[统一订阅器] 无法获取服务器地址")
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
        self._ws_thread = threading.Thread(
            target=lambda: self.ws.run_forever(ping_interval=30, ping_timeout=10),
            daemon=True
        )
        self._ws_thread.start()
        
        # 启动数据处理线程
        self.stats['start_time'] = datetime.now()
        self._process_thread = threading.Thread(
            target=self._process_messages,
            daemon=True
        )
        self._process_thread.start()
        
        logger.info(f"[统一订阅器] ✓ 订阅器启动成功")
        return True
    
    def stop(self):
        """停止订阅"""
        if not self.is_running:
            return
        
        logger.info(f"[统一订阅器] 停止订阅器...")
        
        self.is_running = False
        
        # 关闭WebSocket
        if self.ws:
            self.ws.close()
        
        # 等待线程结束
        if self._ws_thread:
            self._ws_thread.join(timeout=2)
        if self._process_thread:
            self._process_thread.join(timeout=2)
        
        logger.info(f"[统一订阅器] ✓ 订阅器已停止")
    
    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        result = {
            'connected': self.stats['connected'],
            'subscribed': self.stats['subscribed'],
            'start_time': self.stats['start_time'],
            'server': self.server_address,
            'available_quota': self.available_quota,
            'channels': self.stats['channels']
        }
        return result
    
    def get_channel_stats(self, level: str) -> Dict[str, Any]:
        """获取特定级别的统计信息（兼容旧接口）"""
        level = level.upper()
        if level not in self.stats['channels']:
            return {
                'connected': False,
                'subscribed': False,
                'stats': {
                    'messages_received': 0,
                    'data_parsed': 0,
                    'data_written': 0,
                    'errors': 0
                },
                'server': self.server_address,
                'available_quota': self.available_quota
            }
        
        return {
            'connected': self.stats['connected'],
            'subscribed': self.stats['subscribed'],
            'stats': self.stats['channels'][level],
            'server': self.server_address,
            'available_quota': self.available_quota
        }

