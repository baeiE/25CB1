#!/usr/bin/env python
# coding: utf-8
"""
数据流监控API
提供端到端延迟监控和性能指标
"""
from flask import Flask, jsonify
from datetime import datetime, timedelta
import psycopg2
from psycopg2.extras import RealDictCursor
import requests
import logging

logger = logging.getLogger(__name__)

# 数据库配置
DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'trading_db',
    'user': 'postgres',
    'password': 'postgres'
}

def get_pipeline_stats():
    """
    获取数据流各阶段统计
    返回端到端延迟信息
    """
    stats = {
        'data_collection': {},
        'factor_calculation': {},
        'signal_generation': {},
        'end_to_end': {}
    }
    
    try:
        conn = psycopg2.connect(**DB_CONFIG)
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        
        # 1. 数据采集延迟（Module 2）
        query = """
            SELECT 
                MAX(timestamp) as latest_timestamp
            FROM market_data
            WHERE timestamp > NOW() - INTERVAL '5 minutes';
        """
        cursor.execute(query)
        result = cursor.fetchone()
        if result and result['latest_timestamp']:
            delay = (datetime.now() - result['latest_timestamp']).total_seconds()
            stats['data_collection'] = {
                'latest_timestamp': result['latest_timestamp'].isoformat(),
                'delay_seconds': delay,
                'status': 'ok' if delay < 5 else 'delayed'
            }
        else:
            stats['data_collection'] = {
                'status': 'no_data',
                'delay_seconds': None
            }
        
        # 2. 因子计算延迟
        # 流式计算
        query = """
            SELECT 
                COUNT(*) as count,
                MAX(timestamp) as latest_timestamp,
                AVG(EXTRACT(EPOCH FROM (NOW() - timestamp))) as avg_delay
            FROM factor_values
            WHERE calculation_method = 'streaming'
              AND timestamp > NOW() - INTERVAL '1 minute';
        """
        cursor.execute(query)
        result = cursor.fetchone()
        streaming_stats = {
            'count': result['count'] or 0,
            'avg_delay': float(result['avg_delay'] or 0),
            'latest_timestamp': result['latest_timestamp'].isoformat() if result['latest_timestamp'] else None
        }
        
        # 批量计算
        query = """
            SELECT 
                COUNT(*) as count,
                MAX(timestamp) as latest_timestamp,
                AVG(EXTRACT(EPOCH FROM (NOW() - timestamp))) as avg_delay
            FROM factor_values
            WHERE calculation_method = 'batch'
              AND timestamp > NOW() - INTERVAL '5 minutes';
        """
        cursor.execute(query)
        result = cursor.fetchone()
        batch_stats = {
            'count': result['count'] or 0,
            'avg_delay': float(result['avg_delay'] or 0),
            'latest_timestamp': result['latest_timestamp'].isoformat() if result['latest_timestamp'] else None
        }
        
        stats['factor_calculation'] = {
            'streaming': streaming_stats,
            'batch': batch_stats
        }
        
        # 3. 信号生成延迟（Module 8）
        query = """
            SELECT 
                COUNT(*) as count,
                MAX(timestamp) as latest_timestamp,
                AVG(EXTRACT(EPOCH FROM (NOW() - timestamp))) as avg_delay
            FROM surge_predictions
            WHERE timestamp > NOW() - INTERVAL '1 minute';
        """
        cursor.execute(query)
        result = cursor.fetchone()
        stats['signal_generation'] = {
            'count': result['count'] or 0,
            'avg_delay': float(result['avg_delay'] or 0),
            'latest_timestamp': result['latest_timestamp'].isoformat() if result['latest_timestamp'] else None
        }
        
        # 4. 端到端延迟
        # 计算从数据采集到信号生成的总延迟
        if stats['data_collection'].get('latest_timestamp') and stats['signal_generation'].get('latest_timestamp'):
            data_time = datetime.fromisoformat(stats['data_collection']['latest_timestamp'])
            signal_time = datetime.fromisoformat(stats['signal_generation']['latest_timestamp'])
            total_delay = (signal_time - data_time).total_seconds()
            
            stats['end_to_end'] = {
                'total_delay': total_delay,
                'status': 'ok' if total_delay < 3 else 'delayed',
                'data_timestamp': stats['data_collection']['latest_timestamp'],
                'signal_timestamp': stats['signal_generation']['latest_timestamp']
            }
        else:
            stats['end_to_end'] = {
                'status': 'insufficient_data',
                'total_delay': None
            }
        
        cursor.close()
        conn.close()
        
    except Exception as e:
        logger.error(f"Failed to get pipeline stats: {e}")
        stats['error'] = str(e)
    
    return stats

def get_module_status():
    """获取各模块状态"""
    modules = {
        'module2': {'url': 'http://localhost:8002', 'status': 'unknown'},
        'module25': {'url': 'http://localhost:8025', 'status': 'unknown'},
        'module3': {'url': 'http://localhost:8003', 'status': 'unknown'},
        'module8': {'url': 'http://localhost:8008', 'status': 'unknown'},
        'module6': {'url': 'http://localhost:8006', 'status': 'unknown'}
    }
    
    for name, info in modules.items():
        try:
            resp = requests.get(f"{info['url']}/api/status", timeout=1)
            if resp.status_code == 200:
                info['status'] = 'running'
            else:
                info['status'] = 'error'
        except:
            info['status'] = 'offline'
    
    return modules

# 如果作为独立服务运行
if __name__ == "__main__":
    app = Flask(__name__)
    
    @app.route('/api/monitoring/pipeline')
    def pipeline_stats():
        return jsonify(get_pipeline_stats())
    
    @app.route('/api/monitoring/modules')
    def module_status():
        return jsonify(get_module_status())
    
    @app.route('/api/monitoring/all')
    def all_stats():
        return jsonify({
            'pipeline': get_pipeline_stats(),
            'modules': get_module_status(),
            'timestamp': datetime.now().isoformat()
        })
    
    print("Monitoring API server starting on port 8090...")
    app.run(host='0.0.0.0', port=8090, debug=False)

