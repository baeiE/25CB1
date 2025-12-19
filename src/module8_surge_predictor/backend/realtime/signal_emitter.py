#!/usr/bin/env python
# coding: utf-8
"""
信号推送器
通过多种方式推送预测信号
"""
import logging
from typing import Dict, List, Callable
from datetime import datetime
import json

logger = logging.getLogger(__name__)


class SignalEmitter:
    """
    信号推送器
    支持WebSocket、HTTP回调和日志记录
    """
    
    def __init__(self):
        """初始化推送器"""
        self.websocket_clients = []  # WebSocket客户端列表
        self.http_callbacks = []  # HTTP回调URL列表
        self.signal_history = []  # 信号历史（内存）
        self.max_history = 1000  # 最大历史记录
        
        logger.info("SignalEmitter初始化完成")
    
    def emit(self, signal: Dict):
        """
        推送信号
        
        Args:
            signal: 信号字典
        """
        # 添加到历史
        self._add_to_history(signal)
        
        # WebSocket推送
        self._emit_websocket(signal)
        
        # HTTP回调
        self._emit_http(signal)
        
        # 日志记录
        self._log_signal(signal)
    
    def _add_to_history(self, signal: Dict):
        """添加到历史记录"""
        self.signal_history.append({
            **signal,
            'emitted_at': datetime.now().isoformat()
        })
        
        # 限制历史大小
        if len(self.signal_history) > self.max_history:
            self.signal_history.pop(0)
    
    def _emit_websocket(self, signal: Dict):
        """WebSocket推送"""
        if not self.websocket_clients:
            return
        
        message = json.dumps(signal, ensure_ascii=False)
        
        # 移除断开的客户端
        active_clients = []
        
        for client in self.websocket_clients:
            try:
                client.send(message)
                active_clients.append(client)
            except Exception as e:
                logger.debug(f"WebSocket客户端断开: {e}")
        
        self.websocket_clients = active_clients
    
    def _emit_http(self, signal: Dict):
        """HTTP回调推送"""
        if not self.http_callbacks:
            return
        
        import requests
        
        for url in self.http_callbacks:
            try:
                response = requests.post(
                    url,
                    json=signal,
                    timeout=2
                )
                
                if response.status_code != 200:
                    logger.warning(f"HTTP回调失败: {url}, status={response.status_code}")
                    
            except Exception as e:
                logger.debug(f"HTTP回调异常: {url}, {e}")
    
    def _log_signal(self, signal: Dict):
        """日志记录"""
        signal_type = signal.get('type', 'UNKNOWN')
        symbol = signal.get('symbol', 'N/A')
        probs = signal.get('probabilities', [0, 0, 0])
        
        log_msg = f"[{signal_type}] {symbol} - 概率: [{probs[0]:.2%}, {probs[1]:.2%}, {probs[2]:.2%}]"
        
        logger.info(log_msg)
    
    def add_websocket_client(self, client):
        """
        添加WebSocket客户端
        
        Args:
            client: WebSocket连接对象
        """
        self.websocket_clients.append(client)
        logger.info(f"新增WebSocket客户端，当前{len(self.websocket_clients)}个")
    
    def remove_websocket_client(self, client):
        """移除WebSocket客户端"""
        if client in self.websocket_clients:
            self.websocket_clients.remove(client)
            logger.info(f"移除WebSocket客户端，当前{len(self.websocket_clients)}个")
    
    def add_http_callback(self, url: str):
        """
        添加HTTP回调URL
        
        Args:
            url: 回调URL
        """
        if url not in self.http_callbacks:
            self.http_callbacks.append(url)
            logger.info(f"新增HTTP回调: {url}")
    
    def remove_http_callback(self, url: str):
        """移除HTTP回调URL"""
        if url in self.http_callbacks:
            self.http_callbacks.remove(url)
            logger.info(f"移除HTTP回调: {url}")
    
    def get_signal_history(self, limit: int = 100) -> List[Dict]:
        """
        获取信号历史
        
        Args:
            limit: 返回数量限制
        
        Returns:
            List[Dict]: 信号历史
        """
        return self.signal_history[-limit:]
    
    def clear_history(self):
        """清空历史记录"""
        self.signal_history = []
        logger.info("信号历史已清空")
    
    def get_stats(self) -> Dict:
        """
        获取统计信息
        
        Returns:
            dict: 统计信息
        """
        stats = {
            'websocket_clients': len(self.websocket_clients),
            'http_callbacks': len(self.http_callbacks),
            'history_count': len(self.signal_history)
        }
        
        # 统计信号类型分布
        if self.signal_history:
            type_counts = {}
            for signal in self.signal_history:
                signal_type = signal.get('type', 'UNKNOWN')
                type_counts[signal_type] = type_counts.get(signal_type, 0) + 1
            
            stats['signal_type_distribution'] = type_counts
        
        return stats

