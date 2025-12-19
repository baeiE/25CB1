# coding: utf-8
"""
订阅管理器V2 - 管理三个独立通道
每个通道独立WebSocket连接，互不干扰，故障隔离
"""
import logging
from typing import List, Dict, Any, Optional
from .channels.l1_channel import L1Channel
from .channels.l2_channel import L2Channel
from .channels.l10_channel import L10Channel
from .core.health_monitor import HealthMonitor

logger = logging.getLogger(__name__)


class SubscriptionManagerV2:
    """订阅管理器V2 - 三通道独立架构"""
    
    def __init__(self, config: dict, data_parser, batch_writer, db_manager):
        """
        初始化订阅管理器
        
        Args:
            config: 配置字典
            data_parser: 数据解析器
            batch_writer: 批量写入器
            db_manager: 数据库管理器
        """
        self.config = config
        self.data_parser = data_parser
        self.batch_writer = batch_writer
        self.db = db_manager
        
        # 三个独立通道
        self.channels = {
            'L1': None,
            'L2': None,
            'L10': None
        }
        
        # 健康监控器
        self.health_monitor: Optional[HealthMonitor] = None
        
        logger.info("SubscriptionManagerV2 initialized (Three independent channels)")
    
    def start(self, symbols: List[Dict[str, Any]]) -> bool:
        """
        启动所有订阅通道
        
        Args:
            symbols: 订阅列表，格式: [{"symbol": "113697.SH", "levels": ["L1", "L2", "L10"]}, ...]
        
        Returns:
            True: 至少一个通道启动成功
            False: 所有通道启动失败
        """
        logger.info(f"Starting subscription manager with {len(symbols)} symbols...")
        
        # 按级别分组标的
        symbols_by_level = {
            'L1': set(),
            'L2': set(),
            'L10': set()
        }
        
        for item in symbols:
            symbol = item.get('symbol', '').split('.')[0]  # 提取纯代码
            levels = item.get('levels', [])
            
            for level in levels:
                level_upper = level.upper()
                if level_upper in symbols_by_level:
                    symbols_by_level[level_upper].add(symbol)
        
        # 启动每个通道
        success_count = 0
        
        # 启动L1通道
        if symbols_by_level['L1']:
            try:
                logger.info(f"Starting L1 channel with {len(symbols_by_level['L1'])} symbols...")
                self.channels['L1'] = L1Channel(
                    symbols=list(symbols_by_level['L1']),
                    config=self.config,
                    data_parser=self.data_parser,
                    batch_writer=self.batch_writer,
                    db_manager=self.db
                )
                if self.channels['L1'].start():
                    success_count += 1
                    logger.info("[L1] ✓ Channel started successfully")
                else:
                    logger.error("[L1] ✗ Channel failed to start")
            except Exception as e:
                logger.error(f"[L1] ✗ Exception during start: {e}")
                import traceback
                logger.error(traceback.format_exc())
        
        # 启动L2通道
        if symbols_by_level['L2']:
            try:
                logger.info(f"Starting L2 channel with {len(symbols_by_level['L2'])} symbols...")
                self.channels['L2'] = L2Channel(
                    symbols=list(symbols_by_level['L2']),
                    config=self.config,
                    data_parser=self.data_parser,
                    batch_writer=self.batch_writer,
                    db_manager=self.db
                )
                if self.channels['L2'].start():
                    success_count += 1
                    logger.info("[L2] ✓ Channel started successfully")
                else:
                    logger.error("[L2] ✗ Channel failed to start")
            except Exception as e:
                logger.error(f"[L2] ✗ Exception during start: {e}")
                import traceback
                logger.error(traceback.format_exc())
        
        # 启动L10通道
        if symbols_by_level['L10']:
            try:
                logger.info(f"Starting L10 channel with {len(symbols_by_level['L10'])} symbols...")
                self.channels['L10'] = L10Channel(
                    symbols=list(symbols_by_level['L10']),
                    config=self.config,
                    data_parser=self.data_parser,
                    batch_writer=self.batch_writer,
                    db_manager=self.db
                )
                if self.channels['L10'].start():
                    success_count += 1
                    logger.info("[L10] ✓ Channel started successfully")
                else:
                    logger.error("[L10] ✗ Channel failed to start")
            except Exception as e:
                logger.error(f"[L10] ✗ Exception during start: {e}")
                import traceback
                logger.error(traceback.format_exc())
        
        # 启动健康监控
        if success_count > 0:
            self.health_monitor = HealthMonitor(self.channels)
            self.health_monitor.start()
            logger.info(f"Health monitor started for {success_count} channels")
        
        logger.info(f"Subscription manager started: {success_count}/3 channels active")
        return success_count > 0
    
    def stop(self):
        """停止所有通道"""
        logger.info("Stopping subscription manager...")
        
        # 停止健康监控
        if self.health_monitor:
            self.health_monitor.stop()
        
        # 停止所有通道
        for level, channel in self.channels.items():
            if channel:
                logger.info(f"Stopping {level} channel...")
                channel.stop()
        
        logger.info("Subscription manager stopped")
    
    def get_status(self) -> Dict[str, Any]:
        """获取所有通道状态"""
        from datetime import datetime
        
        status = {
            'channels': {},
            'overall': {
                'active_channels': 0,
                'total_messages': 0,
                'total_parsed': 0,
                'total_written': 0,
                'total_errors': 0,
                'total_reconnects': 0
            }
        }
        
        # 收集各通道的最后消息时间
        last_message_times = []
        
        for level, channel in self.channels.items():
            if channel:
                channel_status = channel.get_status()
                status['channels'][level] = channel_status
                
                # 聚合统计
                if channel_status['connected']:
                    status['overall']['active_channels'] += 1
                
                status['overall']['total_messages'] += channel_status['messages_received']
                status['overall']['total_parsed'] += channel_status['data_parsed']
                status['overall']['total_written'] += channel_status['data_written']
                status['overall']['total_errors'] += channel_status['errors']
                status['overall']['total_reconnects'] += channel_status['reconnects']
                
                # 收集最后消息时间
                if channel_status.get('last_message_time'):
                    last_message_times.append(channel_status['last_message_time'])
            else:
                status['channels'][level] = {'connected': False, 'error': 'Not initialized'}
        
        # 添加健康监控状态
        if self.health_monitor:
            status['health'] = self.health_monitor.get_overall_status()
        
        # 聚合档位数据统计（order_book）
        total_orderbook_written = 0
        orderbook_errors = 0
        for level, ch in status['channels'].items():
            if ch and 'orderbook' in ch:
                # L10通道有专门的orderbook统计
                total_orderbook_written += ch['orderbook'].get('total_records', 0)
            # L1也会写档位数据，但没有单独统计，可以从batch_writer获取
        
        # 构建详细状态（兼容前端期望格式）
        status['detailed'] = {
            'data_receive': {
                'status': 'normal' if status['overall']['total_messages'] > 0 else 'pending',
                'total_received': status['overall']['total_messages'],
                'last_receive_time': datetime.fromtimestamp(max(last_message_times)) if last_message_times else None,
                'message': f"已接收 {status['overall']['total_messages']} 条消息"
            },
            'parsing': {
                level: {
                    'parsed': ch['data_parsed'] if ch and 'data_parsed' in ch else 0,
                    'errors': ch['errors'] if ch and 'errors' in ch else 0,
                    'status': 'normal' if (ch and ch.get('data_parsed', 0) > 0) else 'pending'
                }
                for level, ch in status['channels'].items()
            },
            'database': {
                **{
                    level: {
                        'written': ch['data_written'] if ch and 'data_written' in ch else 0,
                        'errors': ch['errors'] if ch and 'errors' in ch else 0,
                        'status': 'normal' if (ch and ch.get('data_written', 0) > 0) else 'pending'
                    }
                    for level, ch in status['channels'].items()
                },
                # 添加档位数据统计
                'order_book': {
                    'written': total_orderbook_written,
                    'errors': orderbook_errors,
                    'status': 'normal' if total_orderbook_written > 0 else 'pending'
                }
            }
        }
        
        return status
    
    def restart_channel(self, level: str) -> bool:
        """
        重启指定通道
        
        Args:
            level: 通道级别 ('L1', 'L2', 'L10')
        
        Returns:
            True: 重启成功
            False: 重启失败
        """
        level = level.upper()
        
        if level not in self.channels:
            logger.error(f"Invalid channel level: {level}")
            return False
        
        channel = self.channels[level]
        if not channel:
            logger.error(f"{level} channel not initialized")
            return False
        
        logger.info(f"Restarting {level} channel...")
        
        # 停止通道
        channel.stop()
        
        # 等待1秒
        import time
        time.sleep(1)
        
        # 重新启动
        if channel.start():
            logger.info(f"{level} channel restarted successfully")
            return True
        else:
            logger.error(f"{level} channel failed to restart")
            return False

