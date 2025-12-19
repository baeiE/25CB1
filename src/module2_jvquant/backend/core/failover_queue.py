# coding: utf-8
"""
故障队列 - 数据写入失败时的保护机制
当数据库写入失败时，将数据暂存到队列，稍后重试
"""
import logging
import queue
import json
import os
from typing import Any, Dict
from datetime import datetime

logger = logging.getLogger(__name__)


class FailoverQueue:
    """故障队列 - 保护数据不丢失"""
    
    def __init__(self, level: str, max_size: int = 10000, failover_dir: str = 'failover_data'):
        """
        初始化故障队列
        
        Args:
            level: 通道级别 ('L1', 'L2', 'L10')
            max_size: 队列最大容量
            failover_dir: 故障数据保存目录
        """
        self.level = level
        self.max_size = max_size
        self.failover_dir = failover_dir
        self.queue = queue.Queue(maxsize=max_size)
        
        # 确保目录存在
        if not os.path.exists(failover_dir):
            os.makedirs(failover_dir)
        
        self.failover_file = os.path.join(failover_dir, f'failover_{level}.jsonl')
        
        # 统计信息
        self.stats = {
            'added': 0,
            'retried': 0,
            'saved_to_file': 0,
            'current_size': 0
        }
        
        logger.info(f"[{level}] FailoverQueue initialized (max_size={max_size})")
    
    def add(self, data: Dict[str, Any]):
        """
        添加失败数据到队列
        
        Args:
            data: 数据字典
        """
        try:
            self.queue.put(data, block=False)
            self.stats['added'] += 1
            self.stats['current_size'] = self.queue.qsize()
            
        except queue.Full:
            # 队列满了，保存到文件
            logger.warning(f"[{self.level}] Failover queue full, saving to file...")
            self._save_to_file(data)
    
    def _save_to_file(self, data: Dict[str, Any]):
        """保存数据到文件"""
        try:
            with open(self.failover_file, 'a', encoding='utf-8') as f:
                f.write(json.dumps(data, ensure_ascii=False, default=str) + '\n')
            
            self.stats['saved_to_file'] += 1
            logger.info(f"[{self.level}] Data saved to failover file")
            
        except Exception as e:
            logger.error(f"[{self.level}] Failed to save to file: {e}")
    
    def retry_all(self, write_callback: callable) -> int:
        """
        重试所有失败数据
        
        Args:
            write_callback: 写入回调函数，应接受data参数
            
        Returns:
            成功重试的数量
        """
        retry_count = 0
        failed_items = []
        
        # 重试队列中的数据
        while not self.queue.empty():
            try:
                data = self.queue.get(block=False)
                
                # 调用写入回调
                if write_callback(data):
                    retry_count += 1
                    self.stats['retried'] += 1
                else:
                    # 重试失败，放回队列
                    failed_items.append(data)
                    
            except queue.Empty:
                break
            except Exception as e:
                logger.error(f"[{self.level}] Retry error: {e}")
        
        # 将失败的项目放回队列
        for item in failed_items:
            try:
                self.queue.put(item, block=False)
            except queue.Full:
                self._save_to_file(item)
        
        self.stats['current_size'] = self.queue.qsize()
        
        if retry_count > 0:
            logger.info(f"[{self.level}] Retried {retry_count} items, {len(failed_items)} failed")
        
        return retry_count
    
    def load_from_file(self) -> int:
        """从文件加载失败数据到队列"""
        if not os.path.exists(self.failover_file):
            return 0
        
        loaded_count = 0
        
        try:
            with open(self.failover_file, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.strip():
                        try:
                            data = json.loads(line)
                            self.queue.put(data, block=False)
                            loaded_count += 1
                        except (json.JSONDecodeError, queue.Full) as e:
                            logger.error(f"[{self.level}] Error loading line: {e}")
            
            # 加载后删除文件
            if loaded_count > 0:
                os.remove(self.failover_file)
                logger.info(f"[{self.level}] Loaded {loaded_count} items from file")
            
        except Exception as e:
            logger.error(f"[{self.level}] Error loading from file: {e}")
        
        return loaded_count
    
    def size(self) -> int:
        """获取队列大小"""
        return self.queue.qsize()
    
    def is_empty(self) -> bool:
        """判断队列是否为空"""
        return self.queue.empty()
    
    def clear(self):
        """清空队列"""
        while not self.queue.empty():
            try:
                self.queue.get(block=False)
            except queue.Empty:
                break
        
        self.stats['current_size'] = 0
        logger.info(f"[{self.level}] Failover queue cleared")
    
    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            'current_size': self.queue.qsize(),
            'added': self.stats['added'],
            'retried': self.stats['retried'],
            'saved_to_file': self.stats['saved_to_file']
        }

