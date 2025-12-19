# coding: utf-8
"""
L1通道 - 独立的L1数据采集通道
处理分钟行情和5档盘口数据
"""
import logging
import zlib
from typing import List, Dict, Any
from ..core.channel import BaseChannel

logger = logging.getLogger(__name__)


class L1Channel(BaseChannel):
    """L1通道 - 分钟行情 + 5档盘口"""
    
    def __init__(self, symbols: List[str], config: dict, data_parser, batch_writer, db_manager):
        """
        初始化L1通道
        
        Args:
            symbols: 订阅标的列表（纯代码）
            config: 配置字典
            data_parser: 数据解析器
            batch_writer: 批量写入器
            db_manager: 数据库管理器
        """
        super().__init__(
            level='L1',
            symbols=symbols,
            config=config,
            data_parser=data_parser,
            batch_writer=batch_writer,
            db_manager=db_manager
        )
        
        # L1特定配置
        channel_config = config.get('jvquant', {}).get('channels', {}).get('L1', {})
        self.batch_size = channel_config.get('batch_size', 500)
        self.flush_interval = channel_config.get('flush_interval', 0.5)
        
        # L1统计（5档盘口）
        self.orderbook_stats = {
            'total_orderbook_records': 0,  # 总档位记录数
            'bid_records': 0,              # 买盘记录数
            'ask_records': 0               # 卖盘记录数
        }
        
        logger.info(f"[L1] Channel configured (batch_size={self.batch_size}, flush={self.flush_interval}s)")
    
    def _parse_and_save(self, message):
        """
        解析并保存L1消息
        
        Args:
            message: WebSocket接收的原始消息（bytes或str）
        """
        try:
            # 处理消息类型
            if isinstance(message, str):
                # 文本消息（系统消息）
                if len(message) < 200:
                    logger.debug(f"[L1] System message: {message}")
                return
            
            # 解压缩消息（bytes）
            try:
                decompressed = zlib.decompress(message, -zlib.MAX_WBITS)
                data_str = decompressed.decode('utf-8')
            except Exception as e:
                logger.error(f"[L1] Decompression failed: {e}")
                self.stats['errors'] += 1
                return
            
            # 检查是否是L1数据
            if not data_str.startswith('lv1_'):
                # 可能是系统消息，记录但不处理
                if len(data_str) < 200:
                    logger.debug(f"[L1] System message: {data_str}")
                return
            
            # 解析L1数据
            try:
                result = self.data_parser._parse_l1_data(data_str)
                
                if result:
                    self.stats['data_parsed'] += 1
                    
                    # 写入主数据（market_data表）
                    self.batch_writer.add_data('market_data', result['main_data'], data_type='L1')
                    
                    # 写入档位数据（order_book_detail表）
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
                    logger.warning(f"[L1] Failed to parse data: {data_str[:100]}")
                    self.stats['errors'] += 1
                    
            except Exception as e:
                logger.error(f"[L1] Parse error: {e}")
                self.stats['errors'] += 1
                
        except Exception as e:
            logger.error(f"[L1] Message processing error: {e}")
            self.stats['errors'] += 1
    
    def get_status(self) -> Dict[str, Any]:
        """获取通道状态（包含5档盘口统计）"""
        status = super().get_status()
        
        # 添加L1特有的盘口统计
        status['orderbook'] = {
            'total_records': self.orderbook_stats['total_orderbook_records'],
            'bid_records': self.orderbook_stats['bid_records'],
            'ask_records': self.orderbook_stats['ask_records']
        }
        
        return status

