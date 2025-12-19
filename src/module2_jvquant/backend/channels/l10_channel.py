# coding: utf-8
"""
L10通道 - 独立的L10数据采集通道
处理10档行情和盘口数据
"""
import logging
import zlib
from typing import List, Dict, Any
from ..core.channel import BaseChannel

logger = logging.getLogger(__name__)


class L10Channel(BaseChannel):
    """L10通道 - 10档行情"""
    
    def __init__(self, symbols: List[str], config: dict, data_parser, batch_writer, db_manager):
        """
        初始化L10通道
        
        Args:
            symbols: 订阅标的列表（纯代码）
            config: 配置字典
            data_parser: 数据解析器
            batch_writer: 批量写入器
            db_manager: 数据库管理器
        """
        super().__init__(
            level='L10',
            symbols=symbols,
            config=config,
            data_parser=data_parser,
            batch_writer=batch_writer,
            db_manager=db_manager
        )
        
        # L10特定配置
        channel_config = config.get('jvquant', {}).get('channels', {}).get('L10', {})
        self.batch_size = channel_config.get('batch_size', 500)
        self.flush_interval = channel_config.get('flush_interval', 0.5)
        
        # L10统计
        self.orderbook_stats = {
            'total_orderbook_records': 0,  # 总档位记录数
            'bid_records': 0,              # 买盘记录数
            'ask_records': 0               # 卖盘记录数
        }
        
        logger.info(f"[L10] Channel configured (batch_size={self.batch_size}, flush={self.flush_interval}s)")
    
    def _parse_and_save(self, message):
        """
        解析并保存L10消息
        
        Args:
            message: WebSocket接收的原始消息（bytes或str）
        """
        try:
            # 处理消息类型
            if isinstance(message, str):
                # 文本消息（系统消息）
                if len(message) < 200:
                    logger.debug(f"[L10] System message: {message}")
                return
            
            # 解压缩消息（bytes）
            try:
                decompressed = zlib.decompress(message, -zlib.MAX_WBITS)
                data_str = decompressed.decode('utf-8')
            except Exception as e:
                logger.error(f"[L10] Decompression failed: {e}")
                self.stats['errors'] += 1
                return
            
            # 检查是否是L10数据
            if not data_str.startswith('lv10_'):
                # 可能是系统消息
                if len(data_str) < 200:
                    logger.debug(f"[L10] System message: {data_str}")
                return
            
            # 解析L10数据
            try:
                result = self.data_parser._parse_l10_data(data_str)
                
                if result:
                    self.stats['data_parsed'] += 1
                    
                    # 写入主数据（market_data表）
                    self.batch_writer.add_data('market_data', result['main_data'], data_type='L10')
                    
                    # 写入10档盘口数据（order_book_detail表）
                    order_books = result.get('order_book', [])
                    for order in order_books:
                        self.batch_writer.add_data('order_book_detail', order)
                        
                        # 统计买卖盘
                        if order.get('side') == 'BID':
                            self.orderbook_stats['bid_records'] += 1
                        elif order.get('side') == 'ASK':
                            self.orderbook_stats['ask_records'] += 1
                    
                    self.orderbook_stats['total_orderbook_records'] += len(order_books)
                    self.stats['data_written'] += 1
                    
                else:
                    logger.warning(f"[L10] Failed to parse data: {data_str[:100]}")
                    self.stats['errors'] += 1
                    
            except Exception as e:
                logger.error(f"[L10] Parse error: {e}")
                self.stats['errors'] += 1
                
        except Exception as e:
            logger.error(f"[L10] Message processing error: {e}")
            self.stats['errors'] += 1
    
    def get_status(self) -> Dict[str, Any]:
        """获取通道状态（包含盘口统计）"""
        status = super().get_status()
        
        # 添加L10特有的盘口统计
        status['orderbook'] = {
            'total_records': self.orderbook_stats['total_orderbook_records'],
            'bid_records': self.orderbook_stats['bid_records'],
            'ask_records': self.orderbook_stats['ask_records']
        }
        
        return status

