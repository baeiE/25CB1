# coding: utf-8
"""
Module 2: jvQuant实时数据采集器 - Web监控界面
"""
from flask import Flask, render_template, jsonify, request
import logging
import sys
import os
import yaml
import threading
from datetime import datetime

# 添加项目根目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from backend.db_manager import DatabaseManager
from backend.subscription_manager_v2 import SubscriptionManagerV2  # 三通道独立架构（配额充足，启用）
from backend.data_parser import DataParser
from backend.sequence_manager import SequenceManager
from backend.batch_writer_fixed import FixedBatchWriter
from backend.trading_calendar import TradingCalendar
from backend.auto_scheduler import AutoScheduler
from backend.stream_broadcaster import get_broadcaster

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 创建Flask应用（指定模板路径）
app = Flask(__name__, template_folder='web/templates')
app.config['JSON_AS_ASCII'] = False

# 全局组件实例
db_manager = None
subscription_manager = None  # 替换ws_client，使用3独立订阅管理器
data_parser = None
seq_manager = None
batch_writer = None
trading_calendar = None
auto_scheduler = None
collector_thread = None
is_collecting = False
stream_broadcaster = None  # 数据流广播器（用于推送给Module2.5）

# 详细状态信息
detailed_status = {
    # 1. 订阅标的状态
    'subscription': {
        'status': 'pending',  # pending/success/error/auto_configured
        'count': 0,
        'source': '',  # manual/auto
        'message': '',
        'timestamp': None
    },
    # 2. 服务器地址获取状态
    'server': {
        'status': 'pending',  # pending/success/error
        'ip': '',
        'message': '',
        'timestamp': None
    },
    # 3. 订阅发送状态
    'subscribe_send': {
        'status': 'pending',  # pending/success/error
        'sent_count': 0,
        'message': '',
        'timestamp': None
    },
    # 4. 数据接收状态
    'data_receive': {
        'status': 'pending',  # pending/normal/abnormal
        'last_receive_time': None,
        'total_received': 0,
        'message': ''
    },
    # 5. 数据解析状态
    'parsing': {
        'L1': {'parsed': 0, 'errors': 0, 'status': 'pending'},
        'L2': {'parsed': 0, 'errors': 0, 'status': 'pending'},
        'L10': {'parsed': 0, 'errors': 0, 'status': 'pending'}
    },
    # 6. 数据库写入状态
    'database': {
        'L1': {'written': 0, 'errors': 0, 'status': 'pending'},
        'L2': {'written': 0, 'errors': 0, 'status': 'pending'},
        'L10': {'written': 0, 'errors': 0, 'status': 'pending'},
        'order_book': {'written': 0, 'errors': 0, 'status': 'pending'}
    },
    # 7. 缓存状态
    'cache': {
        'status': 'pending',  # pending/normal/warning/error
        'buffer_size': 0,
        'flush_count': 0,
        'message': ''
    }
}

# 简单统计（保留兼容性）
stats = {
    'start_time': None,
    'messages_received': 0,
    'data_saved': 0,
    'parse_errors': 0
}

def load_config():
    """加载配置"""
    config_path = 'configs/jvquant_config.yaml'
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    except Exception as e:
        logger.error(f"加载配置失败: {e}")
        return None

def _auto_start_collection():
    """自动启动采集的回调函数（使用3独立订阅管理器）"""
    global is_collecting, subscription_manager, detailed_status
    
    try:
        if is_collecting:
            logger.warning("数据采集已在运行")
            return True
        
        # 初始化组件（如果未初始化）
        if not data_parser:
            if not initialize_components():
                return False
        
        # 获取订阅列表（自动添加标的）
        logger.info("步骤1: 获取订阅标的...")
        config = load_config()
        subs, auto_added = db_manager.get_subscriptions(auto_add_if_empty=True, config=config)
        
        if not subs:
            logger.warning("无订阅标的，跳过启动")
            detailed_status['subscription']['status'] = 'error'
            detailed_status['subscription']['message'] = '无法获取订阅标的'
            detailed_status['subscription']['timestamp'] = datetime.now()
            return False
        
        detailed_status['subscription']['status'] = 'success'
        detailed_status['subscription']['count'] = len(subs)
        detailed_status['subscription']['source'] = 'auto_added' if auto_added else 'database'
        detailed_status['subscription']['message'] = f'{"自动添加" if auto_added else "获取"}{len(subs)}个标的'
        detailed_status['subscription']['timestamp'] = datetime.now()
        logger.info(f"✓ 准备订阅 {len(subs)} 个标的" + (" (自动添加)" if auto_added else ""))
        
        # 创建并启动订阅管理器（3独立通道，重试3次）
        max_retries = 3
        retry_delay = 5
        
        for retry in range(max_retries):
            logger.info(f"步骤2: 启动3独立订阅通道... (尝试 {retry+1}/{max_retries})")
            
            try:
                subscription_manager = SubscriptionManagerV2(config['jvquant'], data_parser, batch_writer, db_manager)
                if subscription_manager.start(subs):
                    # 启动成功
                    channel_status = subscription_manager.get_status()
                    if channel_status:
                        # 正确的访问路径：channels -> L1 -> server
                        channels = channel_status.get('channels', {})
                        first_channel = channels.get('L1', {})
                        detailed_status['server']['status'] = 'success'
                        detailed_status['server']['ip'] = first_channel.get('server', '未知')
                        detailed_status['server']['message'] = '3个通道已连接'
                        detailed_status['server']['timestamp'] = datetime.now()
                        logger.info("✓ 3独立订阅通道启动成功")
                    break
                else:
                    # 启动失败
                    logger.warning(f"✗ 订阅管理器启动失败 (尝试 {retry+1}/{max_retries})")
            except Exception as e:
                logger.error(f"启动订阅管理器异常: {e}")
                import traceback
                logger.error(traceback.format_exc())
                
            if retry < max_retries - 1:
                logger.info(f"等待 {retry_delay} 秒后重试...")
                import time
                time.sleep(retry_delay)
            else:
                # 所有重试都失败
                detailed_status['server']['status'] = 'error'
                detailed_status['server']['message'] = f'连接失败（已重试{max_retries}次）'
                detailed_status['server']['timestamp'] = datetime.now()
                logger.error("订阅管理器启动失败，所有重试已用完")
                return False
        
        # 订阅成功，更新状态
        total_sent = sum(len(s.get('levels', [])) for s in subs)
        detailed_status['subscribe_send']['status'] = 'success'
        detailed_status['subscribe_send']['sent_count'] = total_sent
        detailed_status['subscribe_send']['message'] = f'已发送{total_sent}个订阅(3通道)'
        detailed_status['subscribe_send']['timestamp'] = datetime.now()
        logger.info("✓ 订阅命令已发送(3通道)")
        
        # 标记为正在采集
        is_collecting = True
        stats['start_time'] = datetime.now()
        
        # 初始化接收状态
        detailed_status['data_receive']['status'] = 'success'
        detailed_status['data_receive']['message'] = '3通道独立接收中...'
        
        # 通知调度器
        if auto_scheduler:
            auto_scheduler.set_collecting_status(True)
        
        logger.info("✓ 数据采集自动启动成功（3独立通道）")
        return True
        
    except Exception as e:
        logger.error(f"自动启动失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False

def _auto_stop_collection():
    """自动停止采集的回调函数（3独立订阅管理器）"""
    global is_collecting, subscription_manager
    
    try:
        if not is_collecting:
            logger.warning("数据采集未在运行")
            return True
        
        # 停止采集
        is_collecting = False
        
        # 停止订阅管理器
        if subscription_manager:
            subscription_manager.stop()
            subscription_manager = None
        
        # 停止批量写入器
        if batch_writer:
            batch_writer.stop()
        
        # 通知调度器
        if auto_scheduler:
            auto_scheduler.set_collecting_status(False)
        
        logger.info("✓ 数据采集自动停止成功")
        return True
        
    except Exception as e:
        logger.error(f"自动停止失败: {e}")
        return False

def initialize_components():
    """初始化所有组件"""
    global db_manager, subscription_manager, data_parser, seq_manager, batch_writer, trading_calendar, auto_scheduler, stream_broadcaster
    
    try:
        # 1. 加载配置
        config = load_config()
        if not config:
            raise Exception("配置加载失败")
        
        # 2. 数据库管理器
        db_manager = DatabaseManager()
        logger.info("✓ 数据库管理器初始化完成")
        
        # 3. 序号管理器
        seq_manager = SequenceManager(db_manager)
        
        # 4. 批量写入器（修复版，支持L2快速通道）
        data_config = config['jvquant']['data_config']
        
        # 创建广播回调函数
        def broadcast_data(symbol, data_type, data):
            """数据写入后的广播回调"""
            if stream_broadcaster:
                stream_broadcaster.broadcast({
                    'symbol': symbol,
                    'data_type': data_type,
                    'data': data,
                    'timestamp': datetime.now()
                })
        
        batch_writer = FixedBatchWriter(db_manager, data_config, broadcast_callback=broadcast_data)
        batch_writer.start()
        
        # 5. 数据解析器
        data_parser = DataParser(db_manager, seq_manager)
        
        # 6. 订阅管理器（3独立通道，启动时才创建实例）
        # subscription_manager将在start_collection中创建
        logger.info("✓ 组件初始化准备完成（订阅管理器将在启动时创建）")
        
        # 7. 交易日历管理器
        tushare_token = config['jvquant'].get('tushare_token', '')
        trading_calendar = TradingCalendar(tushare_token)
        
        # 8. 自动调度器
        auto_config = config['jvquant'].get('auto_trading', {})
        if auto_config.get('enabled', False):
            auto_scheduler = AutoScheduler(
                trading_calendar=trading_calendar,
                config=auto_config,
                start_callback=_auto_start_collection,
                stop_callback=_auto_stop_collection
            )
            auto_scheduler.start()
            logger.info("✓ 自动调度器已启动")
        else:
            logger.info("⊗ 自动调度器未启用")
        
        # 9. 数据流广播器（用于Module2.5）
        stream_broadcaster = get_broadcaster()
        logger.info("✓ 数据流广播器初始化完成")
        
        return True
        
    except Exception as e:
        logger.error(f"组件初始化失败: {e}")
        import traceback
        traceback.print_exc()
        return False

# 自动调度回调函数（修复缩进）
def _auto_start_collection():
    """自动启动数据采集（不依赖Flask上下文）"""
    try:
        if not is_collecting:
            # 调用内部启动函数（不使用jsonify）
            success = _do_start_collection_internal()
            if success:
                logger.info("✓ 自动调度：数据采集已启动")
                return True
            else:
                logger.error("✗ 自动调度：数据采集启动失败")
                return False
        else:
            logger.info("数据采集已在运行，跳过自动启动")
            return True
        
    except Exception as e:
        logger.error(f"自动启动失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False

@app.route('/')
def index():
    """主页 - 监控界面"""
    from flask import make_response
    response = make_response(render_template('monitor.html'))
    # 禁用缓存，确保总是获取最新页面
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response

def message_handler(client, msg_obj):
    """消息处理回调"""
    global stats, detailed_status
    
    try:
        stats['messages_received'] += 1
        
        # 更新接收状态
        detailed_status['data_receive']['total_received'] += 1
        detailed_status['data_receive']['last_receive_time'] = datetime.now()
        detailed_status['data_receive']['status'] = 'normal'
        detailed_status['data_receive']['message'] = f"最后接收: {datetime.now().strftime('%H:%M:%S')}"
        
        # 解析消息
        parsed_data = data_parser.parse_message(msg_obj)
        
        if not parsed_data:
            return
        
        data_type = parsed_data.get('type')
        
        # 更新解析状态
        if data_type in ['L1', 'L2', 'L10']:
            detailed_status['parsing'][data_type]['parsed'] += 1
            detailed_status['parsing'][data_type]['status'] = 'normal'
        
        # 根据数据类型写入数据库
        try:
            if data_type == 'L1' or data_type == 'L10':
                # 写入主数据（带数据类型标识）
                batch_writer.add_data('market_data', parsed_data['main_data'], data_type=data_type)
                detailed_status['database'][data_type]['written'] += 1
                detailed_status['database'][data_type]['status'] = 'normal'
                
                # 写入档位数据
                for order in parsed_data['order_book']:
                    batch_writer.add_data('order_book_detail', order)
                    detailed_status['database']['order_book']['written'] += 1
                detailed_status['database']['order_book']['status'] = 'normal'
                
                stats['data_saved'] += 1
                
            elif data_type == 'L2':
                # 写入成交数据（L2快速通道）
                for trade in parsed_data['trades']:
                    batch_writer.add_data('market_data', trade, data_type='L2')
                    detailed_status['database']['L2']['written'] += 1
                detailed_status['database']['L2']['status'] = 'normal'
                stats['data_saved'] += len(parsed_data['trades'])
                
        except Exception as e:
            logger.error(f"写入数据库失败: {e}")
            if data_type in ['L1', 'L2', 'L10']:
                detailed_status['database'][data_type]['errors'] += 1
                detailed_status['database'][data_type]['status'] = 'error'
            
    except Exception as e:
        logger.error(f"处理消息失败: {e}")
        stats['parse_errors'] += 1
        # 更新解析错误状态
        data_type = parsed_data.get('type') if 'parsed_data' in locals() else 'unknown'
        if data_type in ['L1', 'L2', 'L10']:
            detailed_status['parsing'][data_type]['errors'] += 1
            detailed_status['parsing'][data_type]['status'] = 'error'

def collect_data():
    """数据采集主循环"""
    global is_collecting, detailed_status
    
    logger.info("数据采集线程已启动")
    
    no_data_count = 0
    
    while is_collecting:
        try:
            # 从WebSocket队列获取消息
            msg = ws_client.get_message(timeout=0.1)
            if msg:
                message_handler(ws_client, msg)
                no_data_count = 0
            else:
                no_data_count += 1
                
                # 如果30秒没有收到数据，更新状态为异常
                if no_data_count > 300:  # 30秒 = 300 * 0.1秒
                    if detailed_status['data_receive']['last_receive_time']:
                        elapsed = (datetime.now() - detailed_status['data_receive']['last_receive_time']).total_seconds()
                        if elapsed > 30:
                            detailed_status['data_receive']['status'] = 'abnormal'
                            detailed_status['data_receive']['message'] = f"已{int(elapsed)}秒未收到数据"
                    
                    no_data_count = 0  # 重置计数器
                    
            # 更新缓存状态
            if batch_writer:
                batch_stats = batch_writer.get_stats()
                detailed_status['cache']['buffer_size'] = batch_stats.get('buffer_market_data', 0) + batch_stats.get('buffer_order_book', 0)
                detailed_status['cache']['flush_count'] = batch_stats.get('flush_count', 0)
                
                # 判断缓存状态
                # 正常: <5000 (约3秒数据)
                # 警告: 5000-10000 (3-6秒数据，轻微积压)
                # 错误: >10000 (>6秒数据，严重积压)
                buffer_size = detailed_status['cache']['buffer_size']
                if buffer_size > 10000:
                    detailed_status['cache']['status'] = 'error'
                    detailed_status['cache']['message'] = f'缓存严重积压 (约{buffer_size//1800:.1f}秒数据)'
                elif buffer_size > 5000:
                    detailed_status['cache']['status'] = 'warning'
                    detailed_status['cache']['message'] = f'缓存轻微积压 (约{buffer_size//1800:.1f}秒数据)'
                else:
                    detailed_status['cache']['status'] = 'normal'
                    detailed_status['cache']['message'] = '正常'
                    
        except Exception as e:
            logger.error(f"数据采集出错: {e}")

@app.route('/api/status')
def get_status():
    """获取系统状态（详细版，支持3独立通道）"""
    # 获取3独立通道状态
    channels_status = {}
    sm_status = {}
    ws_connected = False
    if subscription_manager:
        try:
            sm_status = subscription_manager.get_status()
            channels_status = sm_status.get('channels', {})
        except Exception:
            channels_status = {}
            sm_status = {}
        
        # 检查是否运行（任一通道有数据即认为在运行）
        if hasattr(subscription_manager, 'unified_subscriber') and subscription_manager.unified_subscriber:
            ws_connected = subscription_manager.unified_subscriber.is_running
        else:
            # 三通道模式：任一通道运行即为running
            ws_connected = any(ch and ch.is_running for ch in subscription_manager.channels.values() if ch)
    
    parser_stats = data_parser.get_stats() if data_parser else {}
    batch_stats = batch_writer.get_stats() if batch_writer else {}
    
    # 获取自动调度器状态
    scheduler_status = auto_scheduler.get_status() if auto_scheduler else None
    
    # 判断当前是否在交易时间
    is_trading_time = False
    trading_reason = "未知"
    
    # 尝试多种方式判断交易时间
    try:
        if trading_calendar:
            # 方式1: 使用调度器配置
            if auto_scheduler:
                config = auto_scheduler.config
                is_trading_time, trading_reason = trading_calendar.should_collect_data(
                    datetime.now(),
                    config.get('trading_hours', {})
                )
            else:
                # 方式2: 使用默认配置
                is_trading_time, trading_reason = trading_calendar.should_collect_data(
                    datetime.now(),
                    None
                )
        else:
            # 方式3: 简单判断（周一到周五的交易时段）
            now = datetime.now()
            if now.weekday() < 5:  # 周一到周五
                current_time = now.time()
                from datetime import time as dt_time
                if dt_time(9, 15) <= current_time <= dt_time(15, 5):
                    is_trading_time = True
                    trading_reason = "交易时间"
                else:
                    is_trading_time = False
                    trading_reason = f"非交易时间 ({now.strftime('%H:%M')})"
            else:
                is_trading_time = False
                trading_reason = f"非交易日 ({now.strftime('%A')})"
    except Exception as e:
        logger.error(f"判断交易时间失败: {e}")
        # 默认判断
        now = datetime.now()
        if now.weekday() < 5:
            trading_reason = "工作日"
        else:
            trading_reason = "周末"
    
    # 格式化时间戳
    def format_timestamp(ts):
        if ts:
            if isinstance(ts, str):
                return ts
            return ts.strftime('%H:%M:%S')
        return None
    
    # 使用三通道管理器提供的detailed状态（如果有），否则使用全局detailed_status
    if sm_status and 'detailed' in sm_status:
        # 三通道模式：使用SubscriptionManagerV2提供的detailed数据
        status_copy = sm_status['detailed']
        
        # 补充其他步骤状态
        status_copy['subscription'] = {
            **detailed_status['subscription'],
            'timestamp': format_timestamp(detailed_status['subscription']['timestamp'])
        }
        status_copy['server'] = {
            **detailed_status['server'],
            'timestamp': format_timestamp(detailed_status['server']['timestamp'])
        }
        status_copy['subscribe_send'] = {
            **detailed_status['subscribe_send'],
            'timestamp': format_timestamp(detailed_status['subscribe_send']['timestamp'])
        }
        
        # 三通道模式：从batch_writer获取实时缓存状态
        if batch_writer:
            batch_stats = batch_writer.get_stats()
            buffer_size = batch_stats.get('buffer_market_data', 0) + batch_stats.get('buffer_order_book', 0)
            flush_count = batch_stats.get('flush_count', 0)
            
            # 判断缓存状态
            if buffer_size > 10000:
                cache_status = 'error'
                cache_message = f'缓存严重积压 (约{buffer_size//1800:.1f}秒数据)'
            elif buffer_size > 5000:
                cache_status = 'warning'
                cache_message = f'缓存轻微积压 (约{buffer_size//1800:.1f}秒数据)'
            else:
                cache_status = 'normal'
                cache_message = '正常'
            
            status_copy['cache'] = {
                'status': cache_status,
                'buffer_size': buffer_size,
                'flush_count': flush_count,
                'message': cache_message
            }
        else:
            status_copy['cache'] = detailed_status['cache']
        
        # 格式化时间
        if status_copy['data_receive'].get('last_receive_time'):
            status_copy['data_receive']['last_receive_time'] = format_timestamp(
                status_copy['data_receive']['last_receive_time']
            )
    else:
        # 单连接模式：使用原来的detailed_status
        status_copy = {
            'subscription': {
                **detailed_status['subscription'],
                'timestamp': format_timestamp(detailed_status['subscription']['timestamp'])
            },
            'server': {
                **detailed_status['server'],
                'timestamp': format_timestamp(detailed_status['server']['timestamp'])
            },
            'subscribe_send': {
                **detailed_status['subscribe_send'],
                'timestamp': format_timestamp(detailed_status['subscribe_send']['timestamp'])
            },
            'data_receive': {
                **detailed_status['data_receive'],
                'last_receive_time': format_timestamp(detailed_status['data_receive']['last_receive_time'])
            },
            'parsing': detailed_status['parsing'],
            'database': detailed_status['database'],
            'cache': detailed_status['cache']
        }
    
    # 如果正在采集但不在交易时间，调整状态显示和消息
    if is_collecting and not is_trading_time:
        # 调整数据接收状态
        if status_copy['data_receive']['status'] == 'abnormal' or status_copy['data_receive']['status'] == 'pending':
            status_copy['data_receive']['status'] = 'info'
            status_copy['data_receive']['message'] = f'非交易时间无数据推送 ({trading_reason})'
        
        # 调整解析状态（如果长时间没数据）
        for level in ['L1', 'L2', 'L10']:
            if status_copy['parsing'][level]['status'] == 'pending' and status_copy['parsing'][level]['parsed'] == 0:
                status_copy['parsing'][level]['status'] = 'info'
        
        # 调整缓存状态
        if status_copy['cache']['buffer_size'] == 0 and status_copy['cache']['status'] == 'pending':
            status_copy['cache']['status'] = 'info'
            status_copy['cache']['message'] = '非交易时间，暂无数据缓存'
    
    # 调试信息：记录manager类型和通道状态
    manager_type = type(subscription_manager).__name__ if subscription_manager else 'None'
    manager_debug = {
        'type': manager_type,
        'has_channels': hasattr(subscription_manager, 'channels') if subscription_manager else False,
        'has_unified_subscriber': hasattr(subscription_manager, 'unified_subscriber') if subscription_manager else False,
        'channels_count': len(subscription_manager.channels) if hasattr(subscription_manager, 'channels') else 0,
        'active_channels': [],
        'quota_info': {}
    }
    
    # 收集每个通道的quota信息
    if subscription_manager and hasattr(subscription_manager, 'channels'):
        for level, ch in subscription_manager.channels.items():
            if ch:
                manager_debug['active_channels'].append(level)
                if hasattr(ch, 'available_quota'):
                    manager_debug['quota_info'][level] = ch.available_quota
    
    logger.info(f"[API /api/status] Manager debug info: {manager_debug}")
    logger.info(f"[API /api/status] Channels status: {channels_status}")
    logger.info(f"[API /api/status] Available quota: {_get_quota_from_channels(channels_status)}")
    
    return jsonify({
        'status': 'running' if is_collecting else 'stopped',
        'ws_connected': ws_connected,
        'channels': channels_status,  # 新增：3独立通道状态
        'subscriptions': detailed_status['subscription']['count'],
        'messages_received': stats['messages_received'],
        'data_saved': stats['data_saved'],
        'parse_errors': stats['parse_errors'],
        'parser_stats': parser_stats,
        'batch_stats': batch_stats,
        'uptime': str(datetime.now() - stats['start_time']) if stats['start_time'] else '0:00:00',
        'detailed': status_copy,
        'scheduler': scheduler_status,  # 添加调度器状态
        'is_trading_time': is_trading_time,  # 是否在交易时间
        'trading_reason': trading_reason,  # 交易时间判断原因
        'available_quota': _get_quota_from_channels(channels_status),  # 可用额度
        '_debug': manager_debug  # 调试信息
    })

def _get_quota_from_channels(channels_status):
    """从通道状态中获取配额信息"""
    if not channels_status:
        return None
    
    # 尝试从任一通道获取quota
    for level in ['L1', 'L2', 'L10']:
        channel = channels_status.get(level, {})
        quota = channel.get('available_quota')
        if quota is not None:
            return quota
    
    return None

@app.route('/api/subscriptions')
def get_subscriptions():
    """获取订阅列表"""
    try:
        if not db_manager:
            return jsonify({
                'status': 'error',
                'message': '数据库管理器未初始化'
            }), 500
        
        # 不自动添加，只读取
        subs, _ = db_manager.get_subscriptions(auto_add_if_empty=False)
        return jsonify({
            'status': 'success',
            'data': subs,
            'count': len(subs)
        })
    except Exception as e:
        logger.error(f"Failed to get subscriptions: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

def _do_start_collection_internal():
    """
    内部启动函数（不依赖Flask上下文）
    
    Returns:
        bool: 是否成功启动
    """
    global is_collecting, subscription_manager, detailed_status
    
    try:
        if is_collecting:
            logger.warning("数据采集已在运行")
            return False
        
        # 初始化组件
        if not data_parser:
            if not initialize_components():
                logger.error("组件初始化失败")
                return False
        
        # 步骤1: 获取订阅列表
        logger.info("步骤1: 获取订阅标的...")
        config = load_config()
        subs, auto_added = db_manager.get_subscriptions(auto_add_if_empty=True, config=config)
        
        if not subs:
            detailed_status['subscription']['status'] = 'error'
            detailed_status['subscription']['count'] = 0
            detailed_status['subscription']['message'] = '无法获取或添加标的'
            detailed_status['subscription']['timestamp'] = datetime.now()
            logger.error("无订阅标的")
            return False
        
        # 记录订阅状态
        detailed_status['subscription']['status'] = 'success'
        detailed_status['subscription']['count'] = len(subs)
        detailed_status['subscription']['source'] = 'auto_added' if auto_added else 'manual'
        detailed_status['subscription']['message'] = f'{"自动添加" if auto_added else "成功读取"}{len(subs)}个标的'
        detailed_status['subscription']['timestamp'] = datetime.now()
        
        logger.info(f"✓ 准备订阅 {len(subs)} 个标的" + (" (自动添加)" if auto_added else ""))
        
        # 步骤2: 创建并启动订阅管理器
        logger.info("步骤2: 创建3独立订阅通道...")
        subscription_manager = SubscriptionManagerV2(config['jvquant'], data_parser, batch_writer, db_manager)
        success = subscription_manager.start(subs)
        
        if not success:
            detailed_status['server']['status'] = 'error'
            detailed_status['server']['message'] = '订阅管理器启动失败'
            detailed_status['server']['timestamp'] = datetime.now()
            logger.error("订阅管理器启动失败")
            return False
        
        # 记录服务器状态
        channel_status = subscription_manager.get_status()
        if channel_status:
            channels = channel_status.get('channels', {})
            first_channel = channels.get('L1', {})
            detailed_status['server']['status'] = 'success'
            detailed_status['server']['ip'] = first_channel.get('server', '未知')
            detailed_status['server']['message'] = f'3个通道已连接'
            detailed_status['server']['timestamp'] = datetime.now()
            
            # 记录订阅发送状态
            total_sent = sum(len(s.get('levels', [])) for s in subs)
            detailed_status['subscribe_send']['status'] = 'success'
            detailed_status['subscribe_send']['sent_count'] = total_sent
            detailed_status['subscribe_send']['message'] = f'已发送{total_sent}个订阅(3通道)'
            detailed_status['subscribe_send']['timestamp'] = datetime.now()
        
        logger.info("✓ 3独立订阅通道启动成功")
        
        # 标记为正在采集
        is_collecting = True
        stats['start_time'] = datetime.now()
        
        # 初始化接收状态
        detailed_status['data_receive']['status'] = 'success'
        detailed_status['data_receive']['message'] = '3通道独立接收中...'
        detailed_status['data_receive']['timestamp'] = datetime.now()
        
        # 初始化缓存状态
        detailed_status['cache']['status'] = 'normal'
        detailed_status['cache']['message'] = '缓存正常运行'
        
        logger.info("✓ 数据采集已启动（3独立通道模式）")
        return True
        
    except Exception as e:
        is_collecting = False
        logger.error(f"启动数据采集失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return False


@app.route('/api/start', methods=['POST'])
def start_collection():
    """启动数据采集（API路由）"""
    try:
        if is_collecting:
            return jsonify({
                'status': 'error',
                'message': '数据采集已在运行'
            })
        
        # 调用内部启动函数
        success = _do_start_collection_internal()
        
        if success:
            return jsonify({
                'status': 'success',
                'message': '数据采集已启动（3独立通道）',
                'subscriptions': detailed_status['subscription']['count'],
                'channels': 3
            })
        else:
            return jsonify({
                'status': 'error',
                'message': '启动失败，请查看日志'
            }), 500
        
    except Exception as e:
        logger.error(f"API启动失败: {e}")
        return jsonify({
            'status': 'error',
            'message': f'启动失败: {str(e)}'
        }), 500

@app.route('/api/stop', methods=['POST'])
def stop_collection():
    """停止数据采集"""
    global is_collecting, collector_thread, subscription_manager
    
    try:
        if not is_collecting:
            return jsonify({
                'status': 'error',
                'message': '数据采集未运行'
            })
        
        logger.info("正在停止数据采集...")
        
        # 停止采集标志
        is_collecting = False
        
        # 停止订阅管理器（3独立通道）
        if subscription_manager:
            subscription_manager.stop()
            subscription_manager = None
            logger.info("✓ 订阅管理器已停止")
        
        # 停止批量写入器（会自动flush剩余数据）
        if batch_writer:
            batch_writer.stop()
            logger.info("✓ 批量写入器已停止")
        
        logger.info("✓ 数据采集已停止")
        
        return jsonify({
            'status': 'success',
            'message': '数据采集已停止'
        })
        
    except Exception as e:
        logger.error(f"停止数据采集失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


# ==================== 数据流订阅API（Module2.5使用） ====================

@app.route('/api/stream/subscribe', methods=['POST'])
def subscribe_stream():
    """
    订阅数据流
    
    Request Body:
    {
        "symbols": ["128130.SZ"],  # 可选，订阅的标的列表
        "data_types": ["L2", "L10"]  # 可选，订阅的数据类型
    }
    
    Response:
    {
        "status": "success",
        "subscriber_id": "subscriber_1"
    }
    """
    if not stream_broadcaster:
        return jsonify({
            'status': 'error',
            'message': '数据流广播器未初始化'
        }), 500
    
    try:
        data = request.json or {}
        filter_cond = {}
        
        if 'symbols' in data:
            filter_cond['symbols'] = data['symbols']
        if 'data_types' in data:
            filter_cond['data_types'] = data['data_types']
        
        subscriber_id = stream_broadcaster.subscribe(filter_cond)
        
        return jsonify({
            'status': 'success',
            'subscriber_id': subscriber_id,
            'filter': filter_cond
        })
        
    except Exception as e:
        logger.error(f"订阅数据流失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/stream/unsubscribe/<subscriber_id>', methods=['POST'])
def unsubscribe_stream(subscriber_id):
    """取消订阅数据流"""
    if not stream_broadcaster:
        return jsonify({
            'status': 'error',
            'message': '数据流广播器未初始化'
        }), 500
    
    try:
        stream_broadcaster.unsubscribe(subscriber_id)
        
        return jsonify({
            'status': 'success',
            'message': '取消订阅成功'
        })
        
    except Exception as e:
        logger.error(f"取消订阅失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/stream/poll/<subscriber_id>', methods=['GET'])
def poll_stream(subscriber_id):
    """
    轮询获取数据流消息
    
    Response:
    {
        "status": "success",
        "messages": [
            {
                "symbol": "128130.SZ",
                "data_type": "L2",
                "data": {...},
                "timestamp": "2025-11-04T..."
            }
        ],
        "count": 10
    }
    """
    if not stream_broadcaster:
        return jsonify({
            'status': 'error',
            'message': '数据流广播器未初始化'
        }), 500
    
    try:
        messages = stream_broadcaster.get_messages(subscriber_id)
        
        # 格式化消息
        formatted_messages = []
        for msg in messages:
            formatted_messages.append({
                'symbol': msg.get('symbol'),
                'data_type': msg.get('data_type'),
                'data': msg.get('data'),
                'timestamp': msg.get('timestamp').isoformat() if msg.get('timestamp') else None
            })
        
        return jsonify({
            'status': 'success',
            'messages': formatted_messages,
            'count': len(formatted_messages)
        })
        
    except Exception as e:
        logger.error(f"轮询数据流失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/stream/subscribers', methods=['GET'])
def get_subscribers():
    """获取所有订阅者信息"""
    if not stream_broadcaster:
        return jsonify({
            'status': 'error',
            'message': '数据流广播器未初始化'
        }), 500
    
    try:
        subscribers = stream_broadcaster.get_all_subscribers()
        stats = stream_broadcaster.get_stats()
        
        return jsonify({
            'status': 'success',
            'subscribers': subscribers,
            'stats': stats
        })
        
    except Exception as e:
        logger.error(f"获取订阅者信息失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


if __name__ == '__main__':
    print("=" * 60)
    print("Module 2: jvQuant Real-time Data Collector")
    print("=" * 60)
    print("[INFO] Starting Flask application...")
    print("[INFO] Access URL: http://127.0.0.1:8002")
    print("[INFO] Press Ctrl+C to stop")
    print("=" * 60)
    
    # 初始化组件
    if not initialize_components():
        print("\n[ERROR] Component initialization failed!")
        print("[ERROR] Please check the configuration and try again.")
        sys.exit(1)
    
    print("\n[INFO] All components initialized successfully")
    print("=" * 60 + "\n")
    
    app.run(host='0.0.0.0', port=8002, debug=True, use_reloader=False)

