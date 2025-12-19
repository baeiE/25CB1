# coding: utf-8
"""
L2通道 - 独立的L2数据采集通道
处理逐笔成交数据，优化高频写入性能
"""
import logging
import zlib
from typing import List, Dict, Any
from ..core.channel import BaseChannel

logger = logging.getLogger(__name__)


class L2Channel(BaseChannel):
    """L2通道 - 逐笔成交（高频优化）"""
    
    def __init__(self, symbols: List[str], config: dict, data_parser, batch_writer, db_manager):
        """
        初始化L2通道
        
        Args:
            symbols: 订阅标的列表（纯代码）
            config: 配置字典
            data_parser: 数据解析器
            batch_writer: 批量写入器
            db_manager: 数据库管理器
        """
        super().__init__(
            level='L2',
            symbols=symbols,
            config=config,
            data_parser=data_parser,
            batch_writer=batch_writer,
            db_manager=db_manager
        )
        
        # L2特定配置（高频优化）
        channel_config = config.get('jvquant', {}).get('channels', {}).get('L2', {})
        self.batch_size = channel_config.get('batch_size', 100)  # 更小的批次
        self.flush_interval = channel_config.get('flush_interval', 0.1)  # 更快的刷新
        
        # L2性能统计
        self.performance_stats = {
            'avg_latency_ms': 0,
            'max_latency_ms': 0,
            'total_trades': 0
        }
        
        logger.info(f"[L2] Channel configured (batch_size={self.batch_size}, flush={self.flush_interval}s)")
        logger.info(f"[L2] Fast track enabled for high-frequency trading data")
    
    def _parse_and_save(self, message):
        """
        解析并保存L2消息
        
        Args:
            message: WebSocket接收的原始消息（bytes或str）
        """
        try:
            import time
            start_time = time.time()
            
            # 处理消息类型
            if isinstance(message, str):
                # 文本消息（系统消息）
                if len(message) < 200:
                    logger.debug(f"[L2] System message: {message}")
                return
            
            # 解压缩消息（bytes）
            try:
                decompressed = zlib.decompress(message, -zlib.MAX_WBITS)
                data_str = decompressed.decode('utf-8')
            except Exception as e:
                logger.error(f"[L2] Decompression failed: {e}")
                self.stats['errors'] += 1
                return
            
            # 检查是否是L2数据
            if not data_str.startswith('lv2_'):
                # 可能是系统消息
                if len(data_str) < 200:
                    logger.debug(f"[L2] System message: {data_str}")
                return
            
            # 解析L2数据
            try:
                result = self.data_parser._parse_l2_data(data_str)
                
                if result:
                    trades = result.get('trades', [])
                    self.stats['data_parsed'] += len(trades)
                    self.performance_stats['total_trades'] += len(trades)
                    
                    # 写入交易数据（使用L2快速通道）
                    for trade in trades:
                        self.batch_writer.add_data('market_data', trade, data_type='L2')
                    
                    self.stats['data_written'] += len(trades)
                    
                    # 计算延迟
                    latency_ms = (time.time() - start_time) * 1000
                    self._update_latency_stats(latency_ms)
                    
                else:
                    logger.warning(f"[L2] Failed to parse data: {data_str[:100]}")
                    self.stats['errors'] += 1
                    
            except Exception as e:
                logger.error(f"[L2] Parse error: {e}")
                self.stats['errors'] += 1
                
        except Exception as e:
            logger.error(f"[L2] Message processing error: {e}")
            self.stats['errors'] += 1
    
    def _update_latency_stats(self, latency_ms: float):
        """更新延迟统计"""
        # 更新最大延迟
        if latency_ms > self.performance_stats['max_latency_ms']:
            self.performance_stats['max_latency_ms'] = latency_ms
        
        # 更新平均延迟（简单移动平均）
        current_avg = self.performance_stats['avg_latency_ms']
        total_trades = self.performance_stats['total_trades']
        
        if total_trades > 0:
            self.performance_stats['avg_latency_ms'] = (
                (current_avg * (total_trades - 1) + latency_ms) / total_trades
            )
        else:
            self.performance_stats['avg_latency_ms'] = latency_ms
    
    def get_status(self) -> Dict[str, Any]:
        """获取通道状态（包含性能指标）"""
        status = super().get_status()
        
        # 添加L2特有的性能指标
        status['performance'] = {
            'avg_latency_ms': round(self.performance_stats['avg_latency_ms'], 2),
            'max_latency_ms': round(self.performance_stats['max_latency_ms'], 2),
            'total_trades': self.performance_stats['total_trades']
        }
        
        return status

