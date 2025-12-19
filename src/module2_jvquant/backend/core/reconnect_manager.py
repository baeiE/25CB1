# coding: utf-8
"""
重连管理器 - 智能重连策略（指数退避）
注意: BaseChannel已内置基础重连逻辑，此模块提供更高级的重连策略
"""
import logging
import threading
import time
from typing import Callable, Optional

logger = logging.getLogger(__name__)


class ReconnectManager:
    """智能重连管理器 - 使用指数退避算法"""
    
    def __init__(self, channel_name: str, reconnect_callback: Callable):
        """
        初始化重连管理器
        
        Args:
            channel_name: 通道名称（用于日志）
            reconnect_callback: 重连回调函数
        """
        self.channel_name = channel_name
        self.reconnect_callback = reconnect_callback
        
        # 重连策略配置
        self.reconnect_delays = [5, 10, 20, 30, 60, 120]  # 递增延迟（秒）
        self.max_attempts = 10
        self.current_attempt = 0
        self.is_reconnecting = False
        
        self._reconnect_thread: Optional[threading.Thread] = None
        
        logger.info(f"[{channel_name}] ReconnectManager initialized")
    
    def trigger_reconnect(self):
        """触发重连"""
        if self.is_reconnecting:
            logger.warning(f"[{self.channel_name}] Reconnect already in progress")
            return
        
        self.is_reconnecting = True
        self._reconnect_thread = threading.Thread(
            target=self._reconnect_loop,
            name=f"Reconnect-{self.channel_name}",
            daemon=True
        )
        self._reconnect_thread.start()
    
    def _reconnect_loop(self):
        """重连循环 - 使用指数退避"""
        logger.info(f"[{self.channel_name}] Starting reconnect loop...")
        
        while self.current_attempt < self.max_attempts:
            # 计算延迟时间
            delay_index = min(self.current_attempt, len(self.reconnect_delays) - 1)
            delay = self.reconnect_delays[delay_index]
            
            logger.info(f"[{self.channel_name}] Waiting {delay}s before reconnect attempt {self.current_attempt + 1}/{self.max_attempts}...")
            time.sleep(delay)
            
            # 尝试重连
            logger.info(f"[{self.channel_name}] Attempting reconnect #{self.current_attempt + 1}...")
            try:
                if self.reconnect_callback():
                    logger.info(f"[{self.channel_name}] Reconnect successful!")
                    self.current_attempt = 0
                    self.is_reconnecting = False
                    return True
            except Exception as e:
                logger.error(f"[{self.channel_name}] Reconnect attempt failed: {e}")
            
            self.current_attempt += 1
        
        logger.error(f"[{self.channel_name}] Max reconnect attempts reached, giving up")
        self.is_reconnecting = False
        return False
    
    def reset(self):
        """重置重连计数器"""
        self.current_attempt = 0
        self.is_reconnecting = False
        logger.info(f"[{self.channel_name}] Reconnect counter reset")
    
    def get_status(self):
        """获取重连状态"""
        return {
            'is_reconnecting': self.is_reconnecting,
            'current_attempt': self.current_attempt,
            'max_attempts': self.max_attempts
        }

