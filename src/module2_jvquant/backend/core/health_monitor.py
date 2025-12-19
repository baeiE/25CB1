# coding: utf-8
"""
健康监控器 - 独立的健康检查模块
注意: BaseChannel已内置基础健康检查，此模块提供更高级的监控功能
"""
import logging
import threading
import time
from typing import Dict, Any, Callable

logger = logging.getLogger(__name__)


class HealthMonitor:
    """高级健康监控器 - 可监控多个通道"""
    
    def __init__(self, channels: Dict[str, Any], alert_callback: Callable = None):
        """
        初始化健康监控器
        
        Args:
            channels: 通道字典 {'L1': channel1, 'L2': channel2, ...}
            alert_callback: 预警回调函数
        """
        self.channels = channels
        self.alert_callback = alert_callback
        self.is_running = False
        self._monitor_thread = None
        
        # 监控配置
        self.check_interval = 30  # 每30秒检查一次
        self.error_threshold = 100  # 错误数阈值
        self.reconnect_threshold = 5  # 重连次数阈值
        
        logger.info("HealthMonitor initialized")
    
    def start(self):
        """启动监控"""
        if self.is_running:
            return
        
        self.is_running = True
        self._monitor_thread = threading.Thread(
            target=self._monitor_loop,
            name="HealthMonitor",
            daemon=True
        )
        self._monitor_thread.start()
        logger.info("HealthMonitor started")
    
    def stop(self):
        """停止监控"""
        self.is_running = False
        if self._monitor_thread:
            self._monitor_thread.join(timeout=2)
        logger.info("HealthMonitor stopped")
    
    def _monitor_loop(self):
        """监控循环"""
        while self.is_running:
            try:
                for level, channel in self.channels.items():
                    if not channel:
                        continue
                    
                    status = channel.get_status()
                    
                    # 检查错误数
                    if status['errors'] > self.error_threshold:
                        self._trigger_alert(
                            level,
                            'high_error_rate',
                            f"Error count: {status['errors']}"
                        )
                    
                    # 检查重连次数
                    if status['reconnects'] > self.reconnect_threshold:
                        self._trigger_alert(
                            level,
                            'frequent_reconnect',
                            f"Reconnect count: {status['reconnects']}"
                        )
                    
                    # 检查队列堆积
                    if status['queue_size'] > 8000:
                        self._trigger_alert(
                            level,
                            'queue_backlog',
                            f"Queue size: {status['queue_size']}"
                        )
                
                time.sleep(self.check_interval)
                
            except Exception as e:
                logger.error(f"Health monitor error: {e}")
                time.sleep(self.check_interval)
    
    def _trigger_alert(self, level: str, alert_type: str, message: str):
        """触发预警"""
        logger.warning(f"[ALERT] {level} - {alert_type}: {message}")
        
        if self.alert_callback:
            try:
                self.alert_callback(level, alert_type, message)
            except Exception as e:
                logger.error(f"Alert callback error: {e}")
    
    def get_overall_status(self) -> Dict[str, Any]:
        """获取整体健康状态"""
        overall = {
            'healthy_channels': 0,
            'unhealthy_channels': 0,
            'total_messages': 0,
            'total_errors': 0,
            'channels': {}
        }
        
        for level, channel in self.channels.items():
            if not channel:
                continue
            
            status = channel.get_status()
            overall['channels'][level] = status
            overall['total_messages'] += status['messages_received']
            overall['total_errors'] += status['errors']
            
            # 判断健康状态
            is_healthy = (
                status['connected'] and
                status['errors'] < self.error_threshold and
                status['reconnects'] < self.reconnect_threshold
            )
            
            if is_healthy:
                overall['healthy_channels'] += 1
            else:
                overall['unhealthy_channels'] += 1
        
        return overall

