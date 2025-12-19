#!/usr/bin/env python
# coding: utf-8
"""
检查Module2的WebSocket连接错误
"""
import logging
import sys
import os
import yaml
import time

# 添加项目路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

# 配置日志（捕获所有级别）
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)

def test_single_connection():
    """测试单个WebSocket连接"""
    from src.module2_jvquant.backend.level_subscriber import LevelSubscriber
    from src.module2_jvquant.backend.data_parser import DataParser
    from src.module2_jvquant.backend.batch_writer_fixed import FixedBatchWriter
    
    # 加载配置
    config_path = 'src/module2_jvquant/configs/jvquant_config.yaml'
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    logger.info("配置加载成功")
    logger.info(f"App Token: {config.get('jvquant', {}).get('app_token', '')[:10]}...")
    logger.info(f"Server API: {config.get('jvquant', {}).get('server_api', '')}")
    logger.info(f"Fixed Server: {config.get('jvquant', {}).get('fixed_server', 'None')}")
    
    # 创建依赖对象
    data_parser = DataParser()
    batch_writer = FixedBatchWriter(config)
    
    # 测试L1通道
    logger.info("\n" + "="*60)
    logger.info("测试L1通道连接...")
    logger.info("="*60)
    
    subscriber = LevelSubscriber(
        level='L1',
        symbols=['113697', '123207'],
        config=config,
        data_parser=data_parser,
        batch_writer=batch_writer
    )
    
    # 启动订阅
    result = subscriber.start()
    logger.info(f"启动结果: {result}")
    
    # 等待15秒
    logger.info("等待15秒，观察连接状态...")
    for i in range(15):
        time.sleep(1)
        stats = subscriber.get_stats()
        if i % 3 == 0:
            logger.info(f"状态[{i+1}s]: connected={stats['connected']}, "
                       f"received={stats['messages_received']}, "
                       f"errors={stats['errors']}")
    
    # 停止订阅
    logger.info("\n停止订阅...")
    subscriber.stop()
    
    # 最终统计
    final_stats = subscriber.get_stats()
    logger.info("\n" + "="*60)
    logger.info("最终统计:")
    logger.info(f"  连接状态: {final_stats['connected']}")
    logger.info(f"  订阅状态: {final_stats['subscribed']}")
    logger.info(f"  接收消息: {final_stats['messages_received']}")
    logger.info(f"  解析数据: {final_stats['data_parsed']}")
    logger.info(f"  写入数据: {final_stats['data_written']}")
    logger.info(f"  错误次数: {final_stats['errors']}")
    logger.info(f"  服务器地址: {final_stats['server']}")
    logger.info(f"  可用额度: {final_stats['available_quota']}")
    logger.info("="*60)

if __name__ == '__main__':
    try:
        test_single_connection()
    except Exception as e:
        logger.error(f"测试失败: {e}", exc_info=True)

