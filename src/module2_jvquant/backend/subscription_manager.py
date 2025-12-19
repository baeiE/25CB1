# coding: utf-8
"""
订阅管理器 - 使用单个WebSocket连接管理所有级别数据
修复：解决账户并发连接数限制问题
"""
import logging
from typing import List, Dict, Any, Optional
from .unified_subscriber import UnifiedSubscriber

logger = logging.getLogger(__name__)


class SubscriptionManager:
    """使用统一订阅器管理所有级别数据"""
    
    def __init__(self, config: dict, data_parser, batch_writer):
        """
        初始化订阅管理器
        
        Args:
            config: 配置字典
            data_parser: 数据解析器
            batch_writer: 批量写入器
        """
        self.config = config
        self.data_parser = data_parser
        self.batch_writer = batch_writer
        
        # 统一订阅器（单连接）
        self.unified_subscriber: Optional[UnifiedSubscriber] = None
        
        # 兼容性接口 - 保留通道统计结构
        self.subscribers = {
            'L1': None,
            'L2': None,
            'L10': None
        }
        
        logger.info("订阅管理器初始化完成（单连接模式）")
    
    def start(self, symbols: List[Dict[str, Any]]) -> bool:
        """
        启动统一订阅器
        
        Args:
            symbols: 订阅列表，格式: [{"symbol": "113697.SH", "levels": ["L1", "L2", "L10"]}, ...]
        
        Returns:
            True: 订阅器启动成功
            False: 订阅器启动失败
        """
        logger.info(f"启动订阅管理器（单连接模式），标的数: {len(symbols)}")
        
        # 收集所有标的（去重）
        all_symbols = set()
        all_levels = set()
        
        for item in symbols:
            symbol = item.get('symbol', '').split('.')[0]  # 提取纯代码
            levels = item.get('levels', [])
            
            all_symbols.add(symbol)
            for level in levels:
                all_levels.add(level.upper())
        
        symbols_list = list(all_symbols)
        levels_list = list(all_levels)
        
        logger.info(f"订阅标的: {symbols_list}")
        logger.info(f"订阅级别: {levels_list}")
        
        # 创建并启动统一订阅器
        self.unified_subscriber = UnifiedSubscriber(
            levels=levels_list,
            symbols=symbols_list,
            config=self.config,
            data_parser=self.data_parser,
            batch_writer=self.batch_writer
        )
        
        # 启动订阅
        if self.unified_subscriber.start():
            logger.info(f"✓ 统一订阅器启动成功（1个连接，{len(levels_list)}个级别，{len(symbols_list)}个标的）")
            return True
        else:
            logger.error("✗ 统一订阅器启动失败")
            return False
    
    def stop(self):
        """停止订阅"""
        logger.info("停止订阅管理器...")
        
        if self.unified_subscriber:
            self.unified_subscriber.stop()
            self.unified_subscriber = None
        
        logger.info("✓ 订阅管理器已停止")
    
    def get_status(self) -> Dict[str, Any]:
        """获取所有通道状态（兼容旧接口）"""
        status = {
            'channels': {},
            'total_received': 0,
            'total_parsed': 0,
            'total_written': 0,
            'total_errors': 0
        }
        
        if self.unified_subscriber:
            # 从统一订阅器获取各级别统计
            unified_stats = self.unified_subscriber.get_stats()
            
            for level in ['L1', 'L2', 'L10']:
                channel_stats = self.unified_subscriber.get_channel_stats(level)
                status['channels'][level] = channel_stats
                
                # 累计统计
                stats_dict = channel_stats.get('stats', {})
                status['total_received'] += stats_dict.get('messages_received', 0)
                status['total_parsed'] += stats_dict.get('data_parsed', 0)
                status['total_written'] += stats_dict.get('data_written', 0)
                status['total_errors'] += stats_dict.get('errors', 0)
        else:
            # 无订阅器时返回空状态
            for level in ['L1', 'L2', 'L10']:
                status['channels'][level] = {
                    'connected': False,
                    'subscribed': False,
                    'stats': {
                        'messages_received': 0,
                        'data_parsed': 0,
                        'data_written': 0,
                        'errors': 0
                    },
                    'server': None,
                    'available_quota': None
                }
        
        return status
    
    def is_running(self) -> bool:
        """检查订阅器是否在运行"""
        return self.unified_subscriber is not None and self.unified_subscriber.is_running
