#!/usr/bin/env python
# coding: utf-8
"""
Module2 解析问题诊断脚本
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

import logging
import requests
import json

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def check_module2_status():
    """检查Module2运行状态"""
    logger.info("=" * 60)
    logger.info("Module2 解析问题诊断")
    logger.info("=" * 60)
    
    try:
        # 1. 检查服务是否运行
        logger.info("\n1. 检查服务状态...")
        response = requests.get("http://localhost:8002/api/status", timeout=5)
        
        if response.status_code != 200:
            logger.error(f"✗ 服务响应异常: HTTP {response.status_code}")
            return False
        
        status = response.json()
        logger.info(f"✓ 服务正常运行")
        
        # 2. 检查详细状态
        logger.info("\n2. 检查各通道状态...")
        
        if 'channels' in status:
            for channel_name, channel_info in status['channels'].items():
                logger.info(f"\n{channel_name}:")
                logger.info(f"  状态: {channel_info.get('status')}")
                logger.info(f"  连接: {channel_info.get('connected')}")
                logger.info(f"  接收: {channel_info.get('messages_received', 0)}")
                logger.info(f"  解析: {channel_info.get('messages_parsed', 0)}")
                logger.info(f"  写入: {channel_info.get('messages_written', 0)}")
                
                # 关键诊断
                received = channel_info.get('messages_received', 0)
                parsed = channel_info.get('messages_parsed', 0)
                written = channel_info.get('messages_written', 0)
                
                if received > 0 and parsed == 0:
                    logger.error(f"  ❌ 问题: 接收了{received}条数据但解析0条")
                    logger.error(f"  >> 可能原因: 证券代码查找失败、数据格式错误")
                
                if parsed > 0 and written == 0:
                    logger.error(f"  ❌ 问题: 解析了{parsed}条数据但写入0条")
                    logger.error(f"  >> 可能原因: 数据库写入失败、批量写入器未启动")
        
        # 3. 检查解析状态
        if 'parsing' in status:
            logger.info("\n3. 解析状态详情:")
            for data_type, parse_info in status['parsing'].items():
                logger.info(f"  {data_type}: 解析{parse_info.get('parsed', 0)}条, 错误{parse_info.get('errors', 0)}条")
        
        # 4. 检查数据库写入状态
        if 'database' in status:
            logger.info("\n4. 数据库写入状态:")
            for data_type, db_info in status['database'].items():
                logger.info(f"  {data_type}: 写入{db_info.get('written', 0)}条, 错误{db_info.get('errors', 0)}条")
        
        # 5. 检查订阅状态
        if 'subscription' in status:
            sub_info = status['subscription']
            logger.info(f"\n5. 订阅状态:")
            logger.info(f"  标的数量: {sub_info.get('count', 0)}")
            logger.info(f"  来源: {sub_info.get('source', 'unknown')}")
            logger.info(f"  消息: {sub_info.get('message', '')}")
        
        logger.info("\n" + "=" * 60)
        logger.info("诊断建议:")
        logger.info("=" * 60)
        
        # 根据状态给出建议
        if 'channels' in status:
            has_receiving = False
            has_parsing_issue = False
            has_writing_issue = False
            
            for channel_info in status['channels'].values():
                received = channel_info.get('messages_received', 0)
                parsed = channel_info.get('messages_parsed', 0)
                written = channel_info.get('messages_written', 0)
                
                if received > 0:
                    has_receiving = True
                    
                if received > 0 and parsed == 0:
                    has_parsing_issue = True
                    
                if parsed > 0 and written == 0:
                    has_writing_issue = True
            
            if not has_receiving:
                logger.warning("📌 1. 未接收到数据")
                logger.warning("   建议: 检查订阅是否成功、WebSocket连接是否正常")
            
            if has_parsing_issue:
                logger.warning("📌 2. 解析失败")
                logger.warning("   建议: 重启Module2服务以应用最新的解析器修复")
                logger.warning("   命令: 停止服务 -> python src/module2_jvquant/app.py")
            
            if has_writing_issue:
                logger.warning("📌 3. 写入失败")
                logger.warning("   建议: 检查数据库连接、检查批量写入器状态")
        
        return True
        
    except requests.exceptions.ConnectionError:
        logger.error("✗ 无法连接到Module2服务")
        logger.error("  请确认Module2正在运行: python src/module2_jvquant/app.py")
        return False
    
    except Exception as e:
        logger.error(f"✗ 诊断失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    success = check_module2_status()
    
    if success:
        logger.info("\n✅ 诊断完成")
        logger.info("\n下一步操作:")
        logger.info("1. 重启Module2服务以应用修复")
        logger.info("2. 访问 http://localhost:8002 检查状态")
        logger.info("3. 观察解析和写入计数是否增长")
    else:
        logger.error("\n❌ 诊断失败，请检查Module2服务")


if __name__ == '__main__':
    main()

