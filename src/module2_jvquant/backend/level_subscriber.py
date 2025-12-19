# coding: utf-8
"""
单级别订阅器基类
每个级别(L1/L2/L10)使用独立的WebSocket连接和处理流程
"""
import logging
import threading
import time
import queue
import websocket
import requests
import zlib
from typing import Optional, List, Dict, Any, Callable
from datetime import datetime

logger = logging.getLogger(__name__)


class LevelSubscriber:
    """单级别订阅器 - 独立WebSocket连接和数据处理"""
    
    def __init__(self, level: str, symbols: List[str], config: dict, 
                 data_parser, batch_writer):
        """
        初始化单级别订阅器
        
        Args:
            level: 级别名称 ('L1', 'L2', 'L10')
            symbols: 订阅标的列表 (纯代码，如 ['113697', '123207'])
            config: 配置字典
            data_parser: 数据解析器实例
            batch_writer: 批量写入器实例
        """
        self.level = level.upper()
        self.symbols = symbols
        self.config = config
        self.data_parser = data_parser
        self.batch_writer = batch_writer
        
        # WebSocket相关（兼容两种传参：顶层包含jvquant或直接传jvquant子配置）
        jvconf = config.get('jvquant', None)
        if isinstance(config, dict) and jvconf is None:
            jvconf = config  # 已经是jvquant子配置
        elif jvconf is None:
            jvconf = {}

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
        
        # 统计
        self.stats = {
            'connected': False,
            'subscribed': False,
            'messages_received': 0,
            'data_parsed': 0,
            'data_written': 0,
            'errors': 0,
            'start_time': None
        }
        
        # 线程
        self._ws_thread: Optional[threading.Thread] = None
        self._process_thread: Optional[threading.Thread] = None
        
        logger.info(f"[{self.level}] 订阅器初始化完成")
    
    def _get_server_address(self) -> Optional[str]:
        """获取WebSocket服务器地址"""
        # 优先使用固定服务器（用于应急绕过API波动）
        if self.fixed_server:
            server = self.fixed_server
            ws_url = f"{server}/?token={self.app_token}"
            self.server_address = server
            logger.info(f"[{self.level}] 使用固定服务器地址: {server}")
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
                    # 解析可用额度（不同字段名兼容）
                    self.available_quota = data.get('available_quota') or data.get('quota') or data.get('balance')
                    logger.info(f"[{self.level}] 获取服务器地址: {server}")
                    return ws_url
                else:
                    logger.warning(f"[{self.level}] 服务器API返回无server字段: {data}")
            else:
                logger.error(f"[{self.level}] 服务器API状态码: {response.status_code}")
        except Exception as e:
            logger.error(f"[{self.level}] 获取服务器地址失败: {e}")
        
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
                    # 简单文本中提取
                    import re
                    m = re.search(r"ws:\/\/[^\"'\s]+", resp.text)
                    server = m.group(0) if m else None
                if server:
                    ws_url = f"{server}/?token={self.app_token}"
                    self.server_address = server
                    self.available_quota = (data.get('available_quota') if isinstance(data, dict) else None)
                    logger.info(f"[{self.level}] 备用API获取服务器地址: {server}")
                    return ws_url
            else:
                logger.error(f"[{self.level}] 备用API状态码: {resp.status_code}")
                    
        except Exception as e:
            logger.error(f"[{self.level}] 备用API获取服务器地址失败: {e}")
        
        return None
    
    def _build_subscribe_command(self) -> str:
        """构建订阅命令"""
        # 根据级别构建前缀
        if self.level == 'L1':
            prefix = 'lv1_'
        elif self.level == 'L2':
            prefix = 'lv2_'
        elif self.level == 'L10':
            prefix = 'lv10_'
        else:
            return ''
        
        # 构建订阅项列表
        sub_items = [f"{prefix}{symbol}" for symbol in self.symbols]
        
        # 构建命令
        sub_cmd = f"all={','.join(sub_items)}"
        
        logger.info(f"[{self.level}] 订阅命令: {sub_cmd}")
        return sub_cmd
    
    def _on_open(self, ws):
        """WebSocket连接建立"""
        self.is_connected = True
        self.stats['connected'] = True
        logger.info(f"[{self.level}] ✓ WebSocket连接建立")
        
        # 发送订阅命令
        try:
            time.sleep(1)  # 等待1秒
            sub_cmd = self._build_subscribe_command()
            ws.send(sub_cmd)
            self.stats['subscribed'] = True
            logger.info(f"[{self.level}] ✓ 订阅命令已发送")
        except Exception as e:
            logger.error(f"[{self.level}] ✗ 发送订阅命令失败: {e}")
    
    def _on_message(self, ws, message):
        """接收WebSocket消息"""
        try:
            if isinstance(message, str):
                # 文本消息
                logger.info(f"[{self.level}] 文本消息: {message}")
                # 尝试从文本中解析可用额度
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
            
            # 二进制消息
            self.stats['messages_received'] += 1
            
            # 放入队列
            try:
                self.message_queue.put(message, block=False)
            except queue.Full:
                logger.warning(f"[{self.level}] 消息队列已满")
                
        except Exception as e:
            logger.error(f"[{self.level}] 消息处理错误: {e}")
    
    def _on_error(self, ws, error):
        """WebSocket错误"""
        logger.error(f"[{self.level}] WebSocket错误: {error}")
        self.stats['errors'] += 1
    
    def _on_close(self, ws, close_status_code, close_msg):
        """WebSocket连接关闭"""
        self.is_connected = False
        self.stats['connected'] = False
        logger.info(f"[{self.level}] WebSocket连接关闭")
    
    def _process_messages(self):
        """处理消息队列"""
        logger.info(f"[{self.level}] 数据处理线程启动")
        
        while self.is_running:
            try:
                # 从队列获取消息
                try:
                    message = self.message_queue.get(timeout=1)
                except queue.Empty:
                    continue
                
                # 解压缩
                decompressed = zlib.decompress(message, -zlib.MAX_WBITS)
                data_str = decompressed.decode('utf-8')
                
                # 验证是否是当前级别的数据
                if self.level == 'L1':
                    prefix = 'lv1_'
                elif self.level == 'L2':
                    prefix = 'lv2_'
                elif self.level == 'L10':
                    prefix = 'lv10_'
                else:
                    continue
                
                if not data_str.startswith(prefix):
                    # 忽略其他级别数据，不记录警告（这是正常的）
                    continue
                
                # 解析数据
                if self.level == 'L1':
                    result = self.data_parser._parse_l1_data(data_str)
                    if result:
                        self.stats['data_parsed'] += 1
                        # 写入数据 - 修复：传入正确的参数
                        self.batch_writer.add_data('market_data', result['main_data'], 'L1')
                        # 写入订单簿数据
                        for order in result.get('order_book', []):
                            self.batch_writer.add_data('order_book_detail', order)
                        self.stats['data_written'] += 1
                        
                elif self.level == 'L2':
                    result = self.data_parser._parse_l2_data(data_str)
                    if result:
                        # L2可能返回多条数据
                        trades = result.get('trades', [])
                        self.stats['data_parsed'] += len(trades)
                        # 写入数据 - 修复：传入正确的参数
                        for trade in trades:
                            self.batch_writer.add_data('market_data', trade, 'L2')
                        self.stats['data_written'] += len(trades)
                        
                elif self.level == 'L10':
                    result = self.data_parser._parse_l10_data(data_str)
                    if result:
                        self.stats['data_parsed'] += 1
                        # 写入数据 - 修复：传入正确的参数
                        self.batch_writer.add_data('market_data', result['main_data'], 'L10')
                        # 写入订单簿数据
                        for order in result.get('order_book', []):
                            self.batch_writer.add_data('order_book_detail', order)
                        self.stats['data_written'] += 1
                else:
                    continue
                
                if not result:
                    self.stats['errors'] += 1
                    
            except Exception as e:
                logger.error(f"[{self.level}] 数据处理错误: {e}")
                self.stats['errors'] += 1
        
        logger.info(f"[{self.level}] 数据处理线程停止")
    
    def start(self) -> bool:
        """启动订阅"""
        if self.is_running:
            logger.warning(f"[{self.level}] 订阅器已在运行")
            return False
        
        logger.info(f"[{self.level}] 启动订阅器...")
        
        # 获取服务器地址
        self.ws_url = self._get_server_address()
        if not self.ws_url:
            logger.error(f"[{self.level}] 无法获取服务器地址")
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
        
        logger.info(f"[{self.level}] ✓ 订阅器启动成功")
        return True
    
    def stop(self):
        """停止订阅"""
        if not self.is_running:
            return
        
        logger.info(f"[{self.level}] 停止订阅器...")
        
        self.is_running = False
        
        # 关闭WebSocket
        if self.ws:
            self.ws.close()
        
        # 等待线程结束
        if self._ws_thread:
            self._ws_thread.join(timeout=2)
        if self._process_thread:
            self._process_thread.join(timeout=2)
        
        logger.info(f"[{self.level}] ✓ 订阅器已停止")
    
    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        result = dict(self.stats)
        # 附加服务器地址与额度
        result['server'] = self.server_address
        result['available_quota'] = self.available_quota
        return result

