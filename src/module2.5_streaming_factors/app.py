# coding: utf-8
"""
Module 2.5: 流式因子计算服务
订阅Module2的数据流，实时计算高频因子
"""
import logging
import yaml
import sys
import os
from pathlib import Path
from flask import Flask, jsonify, request
from datetime import datetime
import threading
import time

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from backend.streaming_calculator import StreamingFactorCalculator
from backend.factor_buffer import WindowManager
from backend.data_stream_client import DataStreamClient

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 创建Flask应用
app = Flask(__name__)

# 全局变量
config = None
calculator = None
db_manager = None
stream_client = None
stats_thread = None
is_running = False


def load_config():
    """加载配置文件"""
    try:
        config_path = Path(__file__).parent / 'configs' / 'streaming_config.yaml'
        with open(config_path, 'r', encoding='utf-8') as f:
            cfg = yaml.safe_load(f)
        logger.info("✓ 配置文件加载成功")
        return cfg
    except Exception as e:
        logger.error(f"✗ 加载配置文件失败: {e}")
        return None


def initialize_components():
    """初始化组件"""
    global config, calculator, db_manager, stream_client
    
    try:
        config = load_config()
        if not config:
            return False
        
        # 加载全局因子参数配置
        try:
            # 添加module3_factor到路径
            module3_path = Path(__file__).parent.parent / 'module3_factor'
            if module3_path.exists():
                sys.path.insert(0, str(module3_path))
                try:
                    from backend.factors.base import load_global_params, set_global_params_file
                    project_root = Path(__file__).parent.parent.parent
                    params_file = project_root / 'configs' / 'factor_parameters.yaml'
                    if params_file.exists():
                        set_global_params_file(str(params_file))
                        factor_params = load_global_params()
                        logger.info(f"[OK] Loaded {len(factor_params)} factor parameters for streaming")
                    else:
                        logger.warning(f"[WARN] Factor params file not found: {params_file}")
                        factor_params = {}
                except ImportError as e:
                    logger.warning(f"[WARN] Could not import factor base: {e}")
                    factor_params = {}
            else:
                logger.warning(f"[WARN] Module3 path not found: {module3_path}")
                factor_params = {}
        except Exception as e:
            logger.warning(f"[WARN] Could not load factor parameters: {e}")
            factor_params = {}
        
        # 初始化数据库管理器（使用trading_db）
        try:
            db_config = config.get('database', {})
            
            # 使用PostgreSQL连接池
            import psycopg2
            from psycopg2 import pool
            
            # 创建简化的数据库管理器
            class SimpleDatabaseManager:
                def __init__(self, db_config):
                    self.config = db_config
                    try:
                        self.conn_pool = psycopg2.pool.SimpleConnectionPool(
                            1, 10,
                            host=db_config['host'],
                            port=db_config['port'],
                            database=db_config['database'],
                            user=db_config['user'],
                            password=db_config['password']
                        )
                        logger.info(f"[OK] Database pool created: {db_config['database']}")
                    except Exception as e:
                        logger.error(f"Failed to create connection pool: {e}")
                        self.conn_pool = None
                
                def get_connection(self):
                    if self.conn_pool:
                        return self.conn_pool.getconn()
                    return None
                
                def return_connection(self, conn):
                    if self.conn_pool and conn:
                        self.conn_pool.putconn(conn)
            
            db_manager = SimpleDatabaseManager(db_config)
            if db_manager.conn_pool:
                logger.info("✓ 数据库管理器初始化完成")
            else:
                logger.warning("⚠️ 数据库连接池创建失败")
                db_manager = None
        except Exception as e:
            logger.warning(f"⚠️ 数据库管理器初始化失败: {e}")
            logger.warning("⚠️ 将在无数据库模式下运行")
            import traceback
            traceback.print_exc()
            db_manager = None
        
        # 初始化流式计算器（传入因子参数）
        calculator = StreamingFactorCalculator(config, db_manager, factor_params)
        logger.info("✓ 流式因子计算器初始化完成")
        
        # 初始化数据流客户端
        stream_config = config.get('data_stream', {})
        module2_host = stream_config.get('module2_host', 'localhost')
        module2_port = stream_config.get('module2_port', 8002)
        
        stream_client = DataStreamClient(module2_host, module2_port)
        logger.info(f"✓ 数据流客户端初始化: {module2_host}:{module2_port}")
        
        # 检查Module2连接
        if stream_client.check_connection():
            logger.info("✓ Module2连接正常")
        else:
            logger.warning("⚠️ 无法连接到Module2，数据流功能将不可用")
        
        return True
        
    except Exception as e:
        logger.error(f"✗ 组件初始化失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def start_data_stream():
    """启动数据流订阅"""
    global stream_client, calculator
    
    if not stream_client or not calculator:
        logger.error("组件未初始化")
        return False
    
    try:
        # 订阅数据流
        if not stream_client.subscribe(symbols=None, data_types=['L2', 'L10']):
            logger.error("订阅Module2数据流失败")
            return False
        
        # 启动轮询，连接到计算器
        if not stream_client.start_polling(
            on_l2_tick=calculator.on_l2_tick,
            on_l10_snapshot=calculator.on_l10_snapshot
        ):
            logger.error("启动数据流轮询失败")
            return False
        
        logger.info("✓ 数据流订阅成功，开始实时计算因子")
        return True
        
    except Exception as e:
        logger.error(f"启动数据流失败: {e}")
        return False


def stop_data_stream():
    """停止数据流订阅"""
    global stream_client
    
    if stream_client:
        stream_client.stop_polling()
        stream_client.unsubscribe()
        logger.info("数据流订阅已停止")


def stats_reporter():
    """定期输出统计信息"""
    global is_running
    
    while is_running:
        try:
            time.sleep(60)  # 每分钟输出一次
            
            if calculator:
                stats = calculator.get_stats()
                logger.info("=" * 60)
                logger.info(f"流式因子计算器统计:")
                logger.info(f"  处理Tick数: {stats['total_ticks']}")
                logger.info(f"  计算因子次数: {stats['factors_calculated']}")
                logger.info(f"  保存因子数: {stats['factors_saved']}")
                logger.info(f"  活跃标的数: {stats['active_symbols']}")
                logger.info(f"  缓冲区大小: {stats['buffer_size']}")
                logger.info(f"  错误次数: {stats['errors']}")
                logger.info("=" * 60)
                
                # 定期维护
                calculator.periodic_maintenance()
                
        except Exception as e:
            logger.error(f"统计线程错误: {e}")


# ==================== 路由 ====================

@app.route('/')
def index():
    """健康检查"""
    return jsonify({
        'service': 'Module 2.5 - Streaming Factor Calculator',
        'status': 'running' if is_running else 'stopped',
        'version': '1.0.0',
        'calculator_ready': calculator is not None,
        'db_connected': db_manager is not None
    })


@app.route('/api/stream/l2_tick', methods=['POST'])
@app.route('/api/stream/l2', methods=['POST'])
def receive_l2_stream():
    """接收Module 2推送的L2数据流"""
    if calculator is None:
        return jsonify({'success': False, 'message': 'Calculator not initialized'}), 503
    
    try:
        data = request.get_json()
        symbol = data.get('symbol')
        timestamp_str = data.get('timestamp')
        
        # 兼容不同的数据格式
        if 'data' in data:
            tick_data = data.get('data', {})
        else:
            tick_data = data
        
        # 转换时间戳
        if isinstance(timestamp_str, str):
            try:
                from dateutil.parser import parse
                timestamp = parse(timestamp_str)
            except:
                try:
                    timestamp = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                except:
                    timestamp = datetime.now()
        else:
            timestamp = datetime.now()
        
        # 构造tick数据
        tick = {
            'time': timestamp,
            'price': tick_data.get('price', tick_data.get('l2_price', 0)),
            'volume': tick_data.get('volume', tick_data.get('l2_volume', 0)),
            'amount': tick_data.get('amount', 0),
            'trade_type': tick_data.get('trade_type', 'B')
        }
        
        # 触发流式计算
        calculator.on_l2_tick(symbol, tick)
        
        return jsonify({'success': True, 'symbol': symbol})
        
    except Exception as e:
        logger.error(f"接收L2数据失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/stream/l10_tick', methods=['POST'])
@app.route('/api/stream/l10', methods=['POST'])
def receive_l10_stream():
    """接收Module 2推送的L10数据流"""
    if calculator is None:
        return jsonify({'success': False, 'message': 'Calculator not initialized'}), 503
    
    try:
        data = request.get_json()
        symbol = data.get('symbol')
        timestamp_str = data.get('timestamp')
        
        # 兼容不同的数据格式
        if 'data' in data:
            snapshot_data = data.get('data', {})
        else:
            snapshot_data = data
        
        # 转换时间戳
        if isinstance(timestamp_str, str):
            try:
                from dateutil.parser import parse
                timestamp = parse(timestamp_str)
            except:
                try:
                    timestamp = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                except:
                    timestamp = datetime.now()
        else:
            timestamp = datetime.now()
        
        # 构造快照数据
        snapshot = {
            'time': timestamp,
            'bid1_price': snapshot_data.get('bid1_price', 0),
            'bid1_volume': snapshot_data.get('bid1_volume', 0),
            'ask1_price': snapshot_data.get('ask1_price', 0),
            'ask1_volume': snapshot_data.get('ask1_volume', 0),
            'price': snapshot_data.get('price', snapshot_data.get('last_price', 0)),
            'change_rate': snapshot_data.get('change_rate', 0)
        }
        
        # 触发流式计算
        calculator.on_l10_snapshot(symbol, snapshot)
        
        return jsonify({'success': True, 'symbol': symbol})
        
    except Exception as e:
        logger.error(f"接收L10数据失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/stats', methods=['GET'])
def get_stats():
    """获取统计信息"""
    if not calculator:
        return jsonify({
            'status': 'error',
            'message': '计算器未初始化'
        }), 500
    
    calc_stats = calculator.get_stats()
    stream_stats = stream_client.get_stats() if stream_client else {}
    
    return jsonify({
        'status': 'success',
        'calculator': calc_stats,
        'stream': stream_stats,
        'timestamp': datetime.now().isoformat()
    })


@app.route('/api/stream/start', methods=['POST'])
def start_stream():
    """启动数据流订阅"""
    try:
        if start_data_stream():
            return jsonify({
                'status': 'success',
                'message': '数据流启动成功'
            })
        else:
            return jsonify({
                'status': 'error',
                'message': '数据流启动失败'
            }), 500
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/stream/stop', methods=['POST'])
def stop_stream():
    """停止数据流订阅"""
    try:
        stop_data_stream()
        return jsonify({
            'status': 'success',
            'message': '数据流已停止'
        })
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/active-symbols', methods=['GET'])
def get_active_symbols():
    """获取活跃标的列表"""
    if not calculator:
        return jsonify({
            'status': 'error',
            'message': '计算器未初始化'
        }), 500
    
    symbols = calculator.window_manager.get_active_symbols()
    return jsonify({
        'status': 'success',
        'symbols': symbols,
        'count': len(symbols)
    })


@app.route('/api/flush', methods=['POST'])
def manual_flush():
    """手动刷新因子到数据库"""
    if not calculator:
        return jsonify({
            'status': 'error',
            'message': '计算器未初始化'
        }), 500
    
    try:
        calculator.flush_factors()
        return jsonify({
            'status': 'success',
            'message': '刷新成功'
        })
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/test/l2-tick', methods=['POST'])
def test_l2_tick():
    """测试L2 tick处理（用于开发测试）"""
    from flask import request
    
    if not calculator:
        return jsonify({
            'status': 'error',
            'message': '计算器未初始化'
        }), 500
    
    try:
        data = request.json
        symbol = data.get('symbol', '128130.SZ')
        tick = {
            'price': data.get('price', 100.0),
            'volume': data.get('volume', 100),
            'time': datetime.now(),
            'trade_type': data.get('trade_type', 'B')
        }
        
        calculator.on_l2_tick(symbol, tick)
        
        return jsonify({
            'status': 'success',
            'message': 'Tick处理成功'
        })
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/test/l10-snapshot', methods=['POST'])
def test_l10_snapshot():
    """测试L10快照处理（用于开发测试）"""
    from flask import request
    
    if not calculator:
        return jsonify({
            'status': 'error',
            'message': '计算器未初始化'
        }), 500
    
    try:
        data = request.json
        symbol = data.get('symbol', '128130.SZ')
        snapshot = {
            'price': data.get('price', 100.0),
            'time': datetime.now(),
            'change_rate': data.get('change_rate', 0.01)
        }
        
        calculator.on_l10_snapshot(symbol, snapshot)
        
        return jsonify({
            'status': 'success',
            'message': '快照处理成功'
        })
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500




if __name__ == '__main__':
    logger.info("=" * 60)
    logger.info("Module 2.5: 流式因子计算服务启动中...")
    logger.info("=" * 60)
    
    # 初始化组件
    if not initialize_components():
        logger.error("初始化失败，退出")
        sys.exit(1)
    
    # 启动统计线程
    is_running = True
    stats_thread = threading.Thread(target=stats_reporter, daemon=True)
    stats_thread.start()
    logger.info("✓ 统计线程启动")
    
    # 启动数据流订阅
    logger.info("尝试订阅Module2数据流...")
    if start_data_stream():
        logger.info("✓ 数据流订阅成功")
    else:
        logger.warning("⚠️ 数据流订阅失败，可使用测试API手动测试")
    
    # 启动Flask服务
    web_config = config.get('web', {})
    host = web_config.get('host', '0.0.0.0')
    port = web_config.get('port', 8025)
    debug = web_config.get('debug', False)
    
    logger.info(f"✓ Web服务启动: http://{host}:{port}")
    logger.info("=" * 60)
    
    try:
        app.run(host=host, port=port, debug=debug, use_reloader=False)
    finally:
        is_running = False
        stop_data_stream()
        logger.info("服务停止")

