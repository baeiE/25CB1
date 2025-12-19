"""
日志系统
统一的日志配置和管理
"""

import logging
import logging.handlers
import os
from typing import Dict, Any


def setup_logger(module_name: str, config: Dict[str, Any]) -> logging.Logger:
    """
    设置日志记录器
    
    Args:
        module_name: 模块名称
        config: 日志配置字典
        
    Returns:
        配置好的Logger对象
    """
    # 创建日志目录
    log_dir = os.path.dirname(config.get('file', 'logs/system.log'))
    if log_dir and not os.path.exists(log_dir):
        os.makedirs(log_dir)
    
    # 创建logger
    logger = logging.getLogger(module_name)
    logger.setLevel(getattr(logging, config.get('level', 'INFO')))
    
    # 移除已存在的处理器
    logger.handlers.clear()
    
    # 创建格式化器
    formatter = logging.Formatter(
        config.get('format', '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    )
    
    # 文件处理器（带轮转）
    file_handler = logging.handlers.RotatingFileHandler(
        config.get('file', 'logs/system.log'),
        maxBytes=config.get('max_bytes', 10485760),  # 10MB
        backupCount=config.get('backup_count', 5)
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    
    # 控制台处理器
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    
    return logger
