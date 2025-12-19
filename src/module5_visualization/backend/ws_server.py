#!/usr/bin/env python
# coding: utf-8
"""
WebSocket服务器 - 实时数据推送
"""
import asyncio
import json
import logging
from datetime import datetime
from typing import Set
import websockets
from websockets.server import WebSocketServerProtocol

logger = logging.getLogger(__name__)


class RealtimeDataServer:
    """实时数据WebSocket服务器"""
    
    def __init__(self, db_manager, config):
        """
        初始化WebSocket服务器
        
        Args:
            db_manager: 数据库管理器
            config: WebSocket配置
        """
        self.db_manager = db_manager
        self.config = config
        self.clients: Set[WebSocketServerProtocol] = set()
        self.running = False
        
    async def handler(self, websocket: WebSocketServerProtocol, path: str):
        """
        处理WebSocket连接
        
        Args:
            websocket: WebSocket连接对象
            path: 请求路径
        """
        # 注册客户端
        self.clients.add(websocket)
        client_id = id(websocket)
        logger.info(f"客户端连接: {client_id}, 当前连接数: {len(self.clients)}")
        
        try:
            # 发送欢迎消息
            await websocket.send(json.dumps({
                'type': 'connected',
                'client_id': client_id,
                'timestamp': datetime.now().isoformat()
            }))
            
            # 保持连接
            async for message in websocket:
                try:
                    data = json.loads(message)
                    await self._handle_message(websocket, data)
                except json.JSONDecodeError:
                    logger.error(f"无效的JSON消息: {message}")
                except Exception as e:
                    logger.error(f"处理消息失败: {e}")
                    
        except websockets.exceptions.ConnectionClosed:
            logger.info(f"客户端断开: {client_id}")
        finally:
            # 注销客户端
            self.clients.discard(websocket)
            logger.info(f"客户端移除: {client_id}, 当前连接数: {len(self.clients)}")
            
    async def _handle_message(self, websocket: WebSocketServerProtocol, data: dict):
        """
        处理客户端消息
        
        Args:
            websocket: WebSocket连接对象
            data: 消息数据
        """
        msg_type = data.get('type')
        
        if msg_type == 'ping':
            # 心跳响应
            await websocket.send(json.dumps({
                'type': 'pong',
                'timestamp': datetime.now().isoformat()
            }))
            
        elif msg_type == 'subscribe':
            # 订阅标的
            symbol = data.get('symbol')
            logger.info(f"客户端订阅: {symbol}")
            # 这里可以记录订阅关系，暂时简化处理
            await websocket.send(json.dumps({
                'type': 'subscribed',
                'symbol': symbol,
                'status': 'success'
            }))
            
        elif msg_type == 'unsubscribe':
            # 取消订阅
            symbol = data.get('symbol')
            logger.info(f"客户端取消订阅: {symbol}")
            
    async def broadcast_data(self):
        """
        广播数据给所有客户端
        """
        push_interval = self.config.get('push_interval', 500) / 1000  # 转换为秒
        
        while self.running:
            try:
                # 检查是否有客户端连接
                if not self.clients:
                    await asyncio.sleep(push_interval)
                    continue
                    
                # 获取最新数据（这里简化处理，实际应根据订阅关系获取）
                # 从数据库获取最新的L1数据
                latest_data = await self._get_latest_data()
                
                if latest_data:
                    # 广播给所有客户端
                    message = json.dumps({
                        'type': 'market_data',
                        'data': latest_data,
                        'timestamp': datetime.now().isoformat()
                    })
                    
                    # 异步发送给所有客户端
                    tasks = [client.send(message) for client in self.clients.copy()]
                    await asyncio.gather(*tasks, return_exceptions=True)
                    
            except Exception as e:
                logger.error(f"广播数据失败: {e}")
                
            await asyncio.sleep(push_interval)
            
    async def _get_latest_data(self):
        """
        获取最新数据
        
        Returns:
            dict: 最新数据
        """
        # 这里简化处理，实际应该根据订阅的标的获取数据
        # 可以缓存最近一段时间的数据，避免频繁查询数据库
        try:
            # 示例：获取最新的L1数据
            # 实际实现时应该优化查询
            return {
                'symbol': 'example',
                'price': 100.0,
                'volume': 1000
            }
        except Exception as e:
            logger.error(f"获取最新数据失败: {e}")
            return None
            
    async def start(self):
        """启动WebSocket服务器"""
        self.running = True
        
        host = self.config.get('host', '0.0.0.0')
        port = self.config.get('port', 8015)
        
        logger.info(f"启动WebSocket服务器: ws://{host}:{port}")
        
        # 启动WebSocket服务器
        server = await websockets.serve(
            self.handler,
            host,
            port,
            ping_interval=self.config.get('ping_interval', 30)
        )
        
        # 启动数据广播任务
        broadcast_task = asyncio.create_task(self.broadcast_data())
        
        try:
            await asyncio.Future()  # 永久运行
        except asyncio.CancelledError:
            logger.info("WebSocket服务器停止")
        finally:
            self.running = False
            broadcast_task.cancel()
            server.close()
            await server.wait_closed()
            
    def stop(self):
        """停止WebSocket服务器"""
        self.running = False


