#!/usr/bin/env python
# coding: utf-8
"""
Module 5: K线图可视化交互模块
端口: 8005
"""
import logging
import yaml
import threading
import asyncio
import socket
import time
from flask import Flask, render_template, jsonify, request
from flask.json.provider import DefaultJSONProvider
from datetime import datetime, timedelta
import json
from pathlib import Path
import pandas as pd
import numpy as np

# 自定义JSON编码器，处理NaN和Infinity
class CustomJSONProvider(DefaultJSONProvider):
    def default(self, obj):
        if isinstance(obj, float):
            if np.isnan(obj):
                return None
            if np.isinf(obj):
                return None
        return super().default(obj)

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 创建Flask应用
app = Flask(__name__, template_folder='web/templates', static_folder='web/static')

# 全局变量
db_manager = None
kline_aggregator = None
config = None
ws_server = None
ws_thread = None

# API 响应缓存
_api_cache = {
    'dates': {'data': None, 'timestamp': 0},
}
CACHE_TTL = 300  # 缓存时间 5分钟

def load_config():
    """加载配置文件"""
    try:
        config_path = Path(__file__).parent / 'configs' / 'module5_config.yaml'
        with open(config_path, 'r', encoding='utf-8') as f:
            cfg = yaml.safe_load(f)
        logger.info("✓ 配置文件加载成功")
        return cfg
    except Exception as e:
        logger.error(f"✗ 加载配置文件失败: {e}")
        raise

def initialize_components():
    """初始化组件"""
    global db_manager, kline_aggregator, config, ws_server, ws_thread
    
    try:
        config = load_config()
        
        # 初始化数据库管理器
        from backend.db_manager import DatabaseManager
        try:
            db_config = config.get('database', {}).copy()
            db_config['cache'] = config.get('cache', {})
            if not db_config:
                raise ValueError("数据库配置不存在，请检查 module5_config.yaml")
            
            logger.info(f"尝试连接数据库: {db_config.get('host', 'localhost')}:{db_config.get('port', 5432)}/{db_config.get('database', 'trading_db')}")
            db_manager = DatabaseManager(db_config)
            logger.info("✓ 数据库管理器初始化成功")
        except Exception as db_error:
            logger.error("=" * 60)
            logger.error("✗ 数据库管理器初始化失败")
            logger.error("=" * 60)
            logger.error(f"错误信息: {db_error}")
            logger.error(f"错误类型: {type(db_error).__name__}")
            import traceback
            logger.error("详细堆栈:")
            logger.error(traceback.format_exc())
            logger.error("=" * 60)
            logger.error("可能原因:")
            logger.error("1. PostgreSQL服务未启动")
            logger.error("2. 数据库配置错误（检查 configs/module5_config.yaml）")
            logger.error("3. 数据库不存在或连接参数错误")
            logger.error("4. 网络问题或防火墙阻止")
            logger.error("=" * 60)
            db_manager = None
            # 不抛出异常，允许应用以降级模式启动
            logger.warning("应用将以降级模式启动，数据库相关功能不可用")
            # 继续执行其他初始化，不提前返回
        
        # 初始化K线聚合器
        try:
            from backend.kline_aggregator import KLineAggregator
            kline_aggregator = KLineAggregator()
            logger.info("✓ K线聚合器初始化成功")
        except Exception as kline_error:
            logger.error(f"✗ K线聚合器初始化失败: {kline_error}")
            import traceback
            logger.error(traceback.format_exc())
            kline_aggregator = None
            logger.warning("K线聚合功能可能受限")
        
        # 初始化WebSocket服务器（如果启用）
        if config.get('websocket', {}).get('enabled', False):
            ws_cfg = config['websocket']
            host = ws_cfg.get('host', '0.0.0.0')
            port = ws_cfg.get('port', 8015)

            # 检查端口是否可用，避免重复启动导致绑定失败
            port_available = True
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    sock.bind((host, port))
                except OSError as e:
                    port_available = False
                    logger.error(f"✗ WebSocket端口 {host}:{port} 已被占用: {e}")
                    logger.warning("已自动禁用实时推送，请确认是否有旧实例未关闭")
                    config['websocket']['enabled'] = False

            if port_available and db_manager is not None:  # 只有在数据库连接成功时才启动WebSocket
                from backend.ws_server import RealtimeDataServer
                ws_server = RealtimeDataServer(db_manager, ws_cfg)

                # 在单独线程中运行WebSocket服务器
                def run_ws():
                    global ws_server
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    try:
                        loop.run_until_complete(ws_server.start())
                    except OSError as e:
                        logger.error(f"✗ WebSocket服务器启动失败: {e}")
                        logger.warning("实时推送功能已禁用，请检查端口占用情况")
                        config['websocket']['enabled'] = False
                        ws_server = None
                    except Exception as e:
                        logger.error(f"✗ WebSocket服务器异常: {e}")
                        logger.warning("实时推送功能已禁用")
                        config['websocket']['enabled'] = False
                        ws_server = None
                    finally:
                        pending = [task for task in asyncio.all_tasks(loop) if not task.done()]
                        for task in pending:
                            task.cancel()
                        try:
                            loop.run_until_complete(loop.shutdown_asyncgens())
                        except Exception:
                            pass
                        loop.close()

                ws_thread = threading.Thread(target=run_ws, daemon=True)
                ws_thread.start()
                logger.info(f"✓ WebSocket服务器已启动: ws://{host}:{port}")
        
        logger.info("✓ 所有组件初始化完成")
        return True
        
    except Exception as e:
        logger.error(f"✗ 组件初始化失败: {e}")
        logger.warning("继续启动Flask应用，功能可能受限")
        import traceback
        traceback.print_exc()
        return False

@app.route('/')
def index():
    """主页（旧版本）"""
    return render_template('index.html')

@app.route('/dashboard')
def dashboard():
    """仪表盘（新版本）"""
    return render_template('dashboard.html')

@app.route('/api/status')
def get_status():
    """获取系统状态"""
    db_status = {
        'connected': db_manager is not None,
        'error': None
    }
    
    if db_manager is None:
        db_status['error'] = '数据库管理器未初始化'
    else:
        # 测试数据库连接是否仍然有效
        try:
            with db_manager.conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
            db_status['connection_valid'] = True
        except Exception as e:
            db_status['connection_valid'] = False
            db_status['error'] = str(e)
    
    kline_status = {
        'initialized': kline_aggregator is not None,
        'error': None if kline_aggregator is not None else 'K线聚合器未初始化'
    }
    
    return jsonify({
        'status': 'running',
        'db_manager': db_status,
        'kline_aggregator': kline_status,
        'config_loaded': config is not None,
        'message': 'Component initialized' if db_manager and kline_aggregator else 'Running in degraded mode - some components not available'
    })

@app.route('/api/dates')
def get_dates():
    """获取所有可用日期列表（带缓存，提高响应速度）"""
    try:
        # 检查缓存
        now = time.time()
        if (_api_cache['dates']['data'] is not None and 
            (now - _api_cache['dates']['timestamp']) < CACHE_TTL):
            logger.debug(f"使用缓存的日期列表 (年龄: {now - _api_cache['dates']['timestamp']:.1f}s)")
            return jsonify({
                'success': True,
                'data': _api_cache['dates']['data'],
                'cached': True
            })
        
        if db_manager is None:
            logger.error("数据库管理器未初始化")
            error_msg = (
                "数据库管理器未初始化\n\n"
                "可能原因：\n"
                "1. PostgreSQL 服务未启动\n"
                "2. 数据库配置错误（检查 configs/module5_config.yaml）\n"
                "3. 数据库连接失败\n\n"
                "解决方法：\n"
                "1. 启动 PostgreSQL 服务\n"
                "2. 检查数据库配置是否正确\n"
                "3. 重启 Module 5 服务\n"
                "4. 查看 Module 5 启动日志中的错误信息"
            )
            return jsonify({
                'success': False,
                'message': error_msg,
                'data': []
            }), 500
        
        dates = db_manager.get_available_dates()
        
        if not dates:
            logger.warning("未找到任何日期数据")
            return jsonify({
                'success': False,
                'message': '数据库中没有日期数据，请先运行 Module 2 采集数据',
                'data': []
            }), 200  # 返回200但success=False，让前端可以处理
        
        # 更新缓存
        _api_cache['dates']['data'] = dates
        _api_cache['dates']['timestamp'] = now
        
        logger.info(f"✓ 成功获取 {len(dates)} 个日期 (已缓存)")
        return jsonify({
            'success': True,
            'data': dates,
            'cached': False
        })
    except Exception as e:
        logger.error(f"获取日期列表失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': str(e),
            'data': []
        }), 500

@app.route('/api/dates/refresh', methods=['POST'])
def refresh_dates():
    """刷新日期列表（清除缓存并刷新物化视图）"""
    try:
        # 清除缓存
        _api_cache['dates']['data'] = None
        _api_cache['dates']['timestamp'] = 0
        
        # 刷新物化视图
        if db_manager is None:
            return jsonify({
                'success': False,
                'message': '数据库管理器未初始化'
            }), 500
        
        success = db_manager.refresh_materialized_views()
        
        if success:
            # 重新获取日期列表
            dates = db_manager.get_available_dates()
            # 更新缓存
            _api_cache['dates']['data'] = dates
            _api_cache['dates']['timestamp'] = time.time()
            
            logger.info(f"✓ 日期列表已刷新，共 {len(dates)} 个日期")
            return jsonify({
                'success': True,
                'message': f'日期列表已刷新，共 {len(dates)} 个日期',
                'data': dates
            })
        else:
            return jsonify({
                'success': False,
                'message': '刷新物化视图失败，但缓存已清除'
            }), 500
            
    except Exception as e:
        logger.error(f"刷新日期列表失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/strategy/daily_params/dates')
def api_daily_params_dates():
    """列出已有按日参数的日期"""
    if db_manager is None:
        return jsonify({'success': False, 'message': '数据库管理器未初始化', 'data': []}), 500
    try:
        dates = db_manager.list_daily_strategy_param_dates()
        return jsonify({'success': True, 'data': dates})
    except Exception as e:
        logger.error(f"读取daily_strategy_params日期失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'message': str(e), 'data': []}), 500


@app.route('/api/strategy/daily_params/<trade_date>')
def api_daily_params_by_date(trade_date: str):
    """按日期查询按日参数（含metrics）"""
    if db_manager is None:
        return jsonify({'success': False, 'message': '数据库管理器未初始化'}), 500
    try:
        row = db_manager.get_daily_strategy_params(trade_date)
        if not row:
            return jsonify({'success': False, 'message': 'not found'}), 404
        return jsonify({'success': True, 'data': row})
    except Exception as e:
        logger.error(f"读取daily_strategy_params({trade_date})失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/symbols')
@app.route('/api/symbols/list')
def get_symbols():
    """获取指定日期的标的列表"""
    try:
        if db_manager is None:
            return jsonify({
                'success': False,
                'message': '数据库管理器未初始化'
            }), 500
        
        date = request.args.get('date')
        if not date:
            return jsonify({
                'success': False,
                'message': '请提供日期参数'
            }), 400
        
        symbols = db_manager.get_symbols_by_date(date)
        return jsonify({
            'success': True,
            'data': symbols
        })
    except Exception as e:
        logger.error(f"获取标的列表失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/klines')
def get_klines():
    """
    获取K线数据
    
    参数:
        symbol: 标的代码
        interval: 周期（1m/5m/15m/30m/1h/1d）
        start: 开始时间（ISO格式）
        end: 结束时间（ISO格式）
        factors: 因子名称列表（逗号分隔，可选）
    """
    try:
        symbol = request.args.get('symbol')
        interval = request.args.get('interval', '1m')
        start_str = request.args.get('start')
        end_str = request.args.get('end')
        factors_str = request.args.get('factors', '')
        
        if not symbol:
            return jsonify({
                'success': False,
                'message': '请指定标的代码'
            }), 400
        
        # 解析时间
        if start_str:
            start_time = datetime.fromisoformat(start_str.replace('Z', '+00:00'))
        else:
            start_time = datetime.now() - timedelta(hours=1)
        
        if end_str:
            end_time = datetime.fromisoformat(end_str.replace('Z', '+00:00'))
        else:
            end_time = datetime.now()
        
        # 根据周期选择数据源
        # 添加超时保护，避免数据加载卡死
        import threading
        import queue
        
        tick_data = None
        data_queue = queue.Queue()
        error_queue = queue.Queue()
        
        def load_data_with_timeout():
            nonlocal tick_data
            try:
                if interval == 'tick':
                    # Tick周期：加载L2逐笔数据（减少limit避免查询过慢）
                    tick_data = db_manager.load_l2_ticks(symbol, start_time, end_time, limit=50000)
                else:
                    # K线周期：优先使用L2逐笔数据生成真实OHLC
                    tick_data = db_manager.load_l2_for_kline(symbol, start_time, end_time)
                    # 如果L2数据为空，降级使用L1数据
                    if tick_data.empty:
                        logger.warning(f"L2数据为空，降级使用L1数据")
                        tick_data = db_manager.load_tick_data(symbol, start_time, end_time)
                data_queue.put(tick_data)
            except Exception as e:
                error_queue.put(e)
                logger.error(f"加载数据失败: {e}", exc_info=True)
        
        load_thread = threading.Thread(target=load_data_with_timeout, daemon=True)
        load_thread.start()
        load_thread.join(timeout=20)  # 增加到20秒（数据库有15秒超时保护）
        
        if load_thread.is_alive():
            logger.error("加载数据超时（20秒），返回空数据")
            return jsonify({
                'success': False,
                'data': {
                    'klines': [],
                    'message': '数据加载超时，请稍后重试或选择其他时间范围',
                    'interval': interval,
                    'reason': 'timeout'
                }
            }), 200
        elif not error_queue.empty():
            error = error_queue.get()
            logger.error(f"加载数据失败: {error}")
            tick_data = pd.DataFrame()
        elif not data_queue.empty():
            tick_data = data_queue.get()
        else:
            tick_data = pd.DataFrame()
        
        if tick_data.empty:
            # 如果是tick周期，返回详细的原因说明（不执行额外查询避免卡死）
            if interval == 'tick':
                message = f"该标的在指定日期没有Tick数据，请选择其他周期或日期"
                return jsonify({
                    'success': False,
                    'data': {
                        'klines': [],
                        'message': message,
                        'interval': interval,
                        'reason': 'no_data'
                    }
                }), 200
            else:
                return jsonify({
                    'success': True,
                    'data': {
                        'klines': [],
                        'message': '未找到数据',
                        'interval': interval
                    }
                })
        
        # 聚合K线（tick周期返回原始数据）
        klines = kline_aggregator.aggregate(tick_data, interval)
        
        # 清理K线数据中的NaN值，确保JSON序列化正常
        import math
        for kline in klines:
            for key, value in list(kline.items()):
                if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
                    kline[key] = None
                elif isinstance(value, np.floating) and (np.isnan(value) or np.isinf(value)):
                    kline[key] = None
        
        # 只有非tick周期才添加均线数据
        if interval != 'tick':
            klines = kline_aggregator.add_ma_to_klines(klines, periods=[5, 10, 20, 60])
        
        # 如果需要因子数据
        factors_data = None
        if factors_str:
            factor_names = [f.strip() for f in factors_str.split(',') if f.strip()]
            if factor_names:
                logger.info(f"请求因子数据: {factor_names}, 时间范围: {start_time} ~ {end_time}")
                
                # 获取归一化参数
                normalize = request.args.get('normalize', 'false').lower() == 'true'
                normalize_method = request.args.get('normalize_method', 'minmax')
                
                # 加载因子数据（原始值和归一化值）
                # 添加超时保护，避免因子加载卡死
                import threading
                import queue
                
                factors_df_raw = None
                factors_df_normalized = None
                result_queue = queue.Queue()
                error_queue = queue.Queue()
                
                def load_factors_with_timeout():
                    try:
                        logger.info("加载因子原始值...")
                        raw_df = db_manager.load_factors(symbol, factor_names, start_time, end_time, normalize=False)
                        logger.info(f"原始值加载结果: {len(raw_df)} 行, 列: {list(raw_df.columns) if not raw_df.empty else '空'}")
                        result_queue.put(('raw', raw_df))
                        
                        if normalize:
                            logger.info("加载因子归一化值...")
                            norm_df = db_manager.load_factors(symbol, factor_names, start_time, end_time, normalize=True, method=normalize_method)
                            logger.info(f"归一化值加载结果: {len(norm_df)} 行, 列: {list(norm_df.columns) if not norm_df.empty else '空'}")
                            result_queue.put(('normalized', norm_df))
                    except Exception as e:
                        error_queue.put(e)
                        logger.error(f"加载因子数据失败: {e}", exc_info=True)
                
                load_thread = threading.Thread(target=load_factors_with_timeout, daemon=True)
                load_thread.start()
                load_thread.join(timeout=15)  # 增加到15秒（数据库有10秒超时保护）
                
                if load_thread.is_alive():
                    logger.error("加载因子数据超时（15秒），返回空因子数据")
                    factors_df_raw = pd.DataFrame()
                    factors_df_normalized = None
                elif not error_queue.empty():
                    error = error_queue.get()
                    logger.error(f"加载因子数据失败: {error}")
                    factors_df_raw = pd.DataFrame()
                    factors_df_normalized = None
                else:
                    # 从队列中获取结果
                    while not result_queue.empty():
                        result_type, result_df = result_queue.get()
                        if result_type == 'raw':
                            factors_df_raw = result_df
                        elif result_type == 'normalized':
                            factors_df_normalized = result_df
                    
                    if factors_df_raw is None:
                        factors_df_raw = pd.DataFrame()
                
                # 对齐因子到K线（使用归一化值或原始值）
                factors_df_to_use = factors_df_normalized if normalize and factors_df_normalized is not None and not factors_df_normalized.empty else factors_df_raw
                
                if not factors_df_to_use.empty:
                    logger.info(f"对齐因子到K线: K线数={len(klines)}, 因子时间点数={len(factors_df_to_use)}")
                    klines = kline_aggregator.align_factors_to_klines(klines, factors_df_to_use)
                    logger.info(f"对齐后K线数: {len(klines)}")
                    
                    # 检查对齐后的因子数据
                    if klines and len(klines) > 0:
                        sample_kline = klines[0]
                        aligned_factors = [f for f in factor_names if f in sample_kline]
                        logger.info(f"对齐后的因子: {aligned_factors}")
                else:
                    logger.warning(f"因子数据为空，无法对齐到K线")
                    
                    # 检查是否有其他日期的因子数据，提供建议
                    try:
                        with db_manager.conn.cursor() as cur:
                            # 检查该标的是否有其他日期的因子数据
                            cur.execute("""
                                SELECT DISTINCT DATE(timestamp) as date, COUNT(*) as count
                                FROM factor_values 
                                WHERE symbol = %s
                                AND factor_name = ANY(%s)
                                GROUP BY DATE(timestamp)
                                ORDER BY date DESC
                                LIMIT 5
                            """, (symbol, factor_names))
                            available_dates = cur.fetchall()
                            
                            if available_dates:
                                logger.info(f"该标的在其他日期有因子数据: {[str(d[0]) for d in available_dates]}")
                            else:
                                # 检查该标的是否有任何因子数据
                                cur.execute("""
                                    SELECT DISTINCT DATE(timestamp) as date, COUNT(*) as count
                                    FROM factor_values 
                                    WHERE symbol = %s
                                    GROUP BY DATE(timestamp)
                                    ORDER BY date DESC
                                    LIMIT 5
                                """, (symbol,))
                                any_dates = cur.fetchall()
                                if any_dates:
                                    logger.info(f"该标的有其他因子的数据: {[str(d[0]) for d in any_dates]}")
                                else:
                                    logger.warning(f"该标的 {symbol} 没有任何因子数据")
                    except Exception as e:
                        logger.warning(f"检查其他日期数据失败: {e}")
                
                # 如果同时有原始值和归一化值，添加到返回数据中
                if normalize and factors_df_normalized is not None and not factors_df_raw.empty:
                    # 将原始值和归一化值都添加到返回数据
                    factors_data = {}
                    for factor_name in factor_names:
                        if factor_name in factors_df_raw.columns:
                            # 替换NaN为None，确保JSON序列化正常
                            raw_series = factors_df_raw[factor_name].replace([np.nan, pd.NA], None)
                            raw_values = [None if (isinstance(v, float) and (np.isnan(v) or np.isinf(v))) else v for v in raw_series.tolist()]
                            normalized_values = None
                            if factor_name in factors_df_normalized.columns:
                                norm_series = factors_df_normalized[factor_name].replace([np.nan, pd.NA], None)
                                normalized_values = [None if (isinstance(v, float) and (np.isnan(v) or np.isinf(v))) else v for v in norm_series.tolist()]
                            factors_data[factor_name] = {
                                'raw': raw_values,
                                'normalized': normalized_values,
                                'timestamps': factors_df_raw.index.strftime('%Y-%m-%d %H:%M:%S').tolist()
                            }
                            logger.info(f"因子 {factor_name}: {len(raw_values)} 个原始值, {len(normalized_values) if normalized_values else 0} 个归一化值")
                elif not factors_df_raw.empty:
                    # 只有原始值
                    factors_data = {}
                    for factor_name in factor_names:
                        if factor_name in factors_df_raw.columns:
                            # 替换NaN为None，确保JSON序列化正常
                            raw_series = factors_df_raw[factor_name].replace([np.nan, pd.NA], None)
                            raw_values = [None if (isinstance(v, float) and (np.isnan(v) or np.isinf(v))) else v for v in raw_series.tolist()]
                            factors_data[factor_name] = {
                                'raw': raw_values,
                                'normalized': None,
                                'timestamps': factors_df_raw.index.strftime('%Y-%m-%d %H:%M:%S').tolist()
                            }
                            logger.info(f"因子 {factor_name}: {len(raw_values)} 个原始值")
                else:
                    logger.warning(f"所有请求的因子都没有数据: {factor_names}")
        
        response_data = {
            'success': True,
            'data': {
                'klines': klines,
                'count': len(klines),
                'interval': interval
            }
        }
        
        # 如果有因子数据，添加到响应中
        if factors_data is not None:
            response_data['data']['factors'] = factors_data
        
        # 如果请求了因子但数据为空，添加警告信息
        if factors_str and (factors_data is None or len(factors_data) == 0):
            factor_names = [f.strip() for f in factors_str.split(',') if f.strip()]
            missing_factors = []
            available_dates = []
            
            try:
                with db_manager.conn.cursor() as cur:
                    # 检查每个因子是否存在
                    for factor_name in factor_names:
                        cur.execute("""
                            SELECT COUNT(*) FROM factor_values 
                            WHERE symbol = %s AND factor_name = %s
                            AND timestamp BETWEEN %s AND %s
                        """, (symbol, factor_name, start_time, end_time))
                        count = cur.fetchone()[0]
                        if count == 0:
                            missing_factors.append(factor_name)
                    
                    # 获取有数据的日期
                    if missing_factors:
                        cur.execute("""
                            SELECT DISTINCT DATE(timestamp) as date, COUNT(*) as count
                            FROM factor_values 
                            WHERE symbol = %s
                            AND factor_name = ANY(%s)
                            GROUP BY DATE(timestamp)
                            ORDER BY date DESC
                            LIMIT 5
                        """, (symbol, missing_factors))
                        available_dates = [str(row[0]) for row in cur.fetchall()]
            except Exception as e:
                logger.warning(f"检查因子数据可用性失败: {e}")
            
            if missing_factors:
                response_data['warnings'] = {
                    'missing_factors': missing_factors,
                    'message': f"以下因子在该日期没有数据: {', '.join(missing_factors)}",
                    'available_dates': available_dates,
                    'suggestion': f"建议选择有数据的日期: {', '.join(available_dates) if available_dates else '暂无数据，请先运行因子计算'}"
                }
        
        return jsonify(response_data)
        
    except Exception as e:
        logger.error(f"获取K线数据失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/l2/trades')
def get_l2_trades():
    """
    获取L2逐笔成交数据
    
    参数:
        symbol: 标的代码
        start: 开始时间
        end: 结束时间
        limit: 最多返回条数（默认100）
    """
    try:
        symbol = request.args.get('symbol')
        start_str = request.args.get('start')
        end_str = request.args.get('end')
        limit = int(request.args.get('limit', 100))
        date_str = request.args.get('date')
        
        if not symbol:
            return jsonify({
                'success': False,
                'message': '请指定标的代码'
            }), 400
        
        # 分两种模式：按交易日查询 或 按时间窗查询
        if date_str:
            trades = db_manager.load_l2_trades_by_date(symbol, date_str, limit)
        else:
            # 解析时间
            if start_str:
                start_time = datetime.fromisoformat(start_str.replace('Z', '+00:00'))
            else:
                start_time = datetime.now() - timedelta(minutes=5)
            
            if end_str:
                end_time = datetime.fromisoformat(end_str.replace('Z', '+00:00'))
            else:
                end_time = datetime.now()
            
            # 加载L2成交
            trades = db_manager.load_l2_trades(symbol, start_time, end_time, limit)
        
        return jsonify({
            'success': True,
            'data': trades
        })
        
    except Exception as e:
        logger.error(f"获取L2成交失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/orderbook')
def get_orderbook():
    """
    获取订单簿数据
    
    参数:
        symbol: 标的代码
        date: 日期（如 "2025-10-28"）
        level: L1 或 L10（默认L1）
    """
    try:
        symbol = request.args.get('symbol')
        date = request.args.get('date')
        level = request.args.get('level', 'L1')
        
        if not symbol or not date:
            return jsonify({
                'success': False,
                'message': '请指定标的代码和日期'
            }), 400
        
        # 加载订单簿
        orderbook = db_manager.load_orderbook(symbol, date, level)
        
        return jsonify({
            'success': True,
            'data': orderbook
        })
        
    except Exception as e:
        logger.error(f"获取订单簿失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/l10/timeline')
def get_l10_timeline():
    """
    获取L10分时数据
    
    参数:
        symbol: 标的代码
        start: 开始时间（ISO格式）
        end: 结束时间（ISO格式）
        factors: 因子名称列表（逗号分隔，可选）
    """
    try:
        symbol = request.args.get('symbol')
        start_str = request.args.get('start')
        end_str = request.args.get('end')
        factors_str = request.args.get('factors', '')
        
        if not symbol:
            return jsonify({
                'success': False,
                'message': '请指定标的代码'
            }), 400
        
        # 解析时间
        if start_str:
            start_time = datetime.fromisoformat(start_str.replace('Z', '+00:00'))
        else:
            start_time = datetime.now() - timedelta(hours=1)
        
        if end_str:
            end_time = datetime.fromisoformat(end_str.replace('Z', '+00:00'))
        else:
            end_time = datetime.now()
        
        # 加载L10分时数据
        # 增加limit以确保覆盖全天或多天数据，依靠db_manager进行降采样
        timeline_df = db_manager.load_l10_timeline_data(symbol, start_time, end_time, limit=100000)
        
        if timeline_df.empty:
            return jsonify({
                'success': True,
                'data': {
                    'timeline': [],
                    'message': '未找到L10分时数据'
                }
            })
        
        # 如果需要因子数据
        if factors_str and db_manager:
            factor_names = [f.strip() for f in factors_str.split(',') if f.strip()]
            if factor_names:
                logger.info(f"L10分时图请求因子数据: {factor_names}, 时间范围: {start_time} ~ {end_time}")
                try:
                    factors_df = db_manager.load_factors(symbol, factor_names, start_time, end_time)
                    logger.info(f"L10因子数据加载结果: {len(factors_df)} 行, 列: {list(factors_df.columns) if not factors_df.empty else '空'}")
                    
                    if not factors_df.empty:
                        # 对齐因子值到分时数据
                        logger.info(f"对齐因子到L10分时数据: 分时点数={len(timeline_df)}, 因子时间点数={len(factors_df)}")
                        timeline_df = pd.merge_asof(
                            timeline_df.reset_index(),
                            factors_df.reset_index(),
                            left_on='timestamp',
                            right_on='timestamp',
                            direction='backward'
                        ).set_index('timestamp')
                        logger.info(f"✓ L10分时数据因子对齐完成: {len(timeline_df)} 行")
                    else:
                        logger.warning(f"L10分时图: 因子数据为空，无法对齐")
                except Exception as e:
                    logger.error(f"加载因子数据失败: {e}")
                    import traceback
                    logger.error(traceback.format_exc())
        
        # 转换为列表格式
        timeline_data = []
        factor_aligned_count = 0
        for idx, row in timeline_df.iterrows():
            item = {
                'time': idx.strftime('%Y-%m-%d %H:%M:%S') if isinstance(idx, pd.Timestamp) else str(idx),
                'price': float(row['price']),
                'volume': float(row['volume'])
            }
            # 添加因子值（如果有）
            if factors_str and factor_names:
                for factor_name in factor_names:
                    if factor_name in row.index and pd.notna(row[factor_name]):
                        item[factor_name] = float(row[factor_name])
                        factor_aligned_count += 1
            timeline_data.append(item)
        
        if factors_str and factor_names:
            logger.info(f"✓ L10分时数据转换完成: {len(timeline_data)} 个数据点, {factor_aligned_count} 个因子值已添加")
        
        return jsonify({
            'success': True,
            'data': {
                'timeline': timeline_data,
                'count': len(timeline_data)
            }
        })
        
    except Exception as e:
        logger.error(f"获取L10分时数据失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/l10/snapshot')
def get_l10_snapshot():
    """
    获取指定时间点的L10快照（订单簿+成交）
    
    参数:
        symbol: 标的代码
        timestamp: 时间点（ISO格式）
    """
    try:
        symbol = request.args.get('symbol')
        timestamp_str = request.args.get('timestamp')
        
        if not symbol or not timestamp_str:
            return jsonify({
                'success': False,
                'message': '请指定标的代码和时间点'
            }), 400
        
        timestamp = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
        
        # 加载L10订单簿和成交数据
        snapshot = db_manager.load_l10_orderbook_at_time(symbol, timestamp)
        
        return jsonify({
            'success': True,
            'data': snapshot
        })
        
    except Exception as e:
        logger.error(f"获取L10快照失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/snapshot')
def get_snapshot():
    """
    获取指定时间点的完整快照（K线+因子+订单簿）
    
    参数:
        symbol: 标的代码
        timestamp: 时间点
        factors: 因子名称列表（逗号分隔）
    """
    try:
        symbol = request.args.get('symbol')
        timestamp_str = request.args.get('timestamp')
        factors_str = request.args.get('factors', '')
        
        if not symbol or not timestamp_str:
            return jsonify({
                'success': False,
                'message': '请指定标的代码和时间点'
            }), 400
        
        timestamp = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
        
        # 获取该时间点附近的数据
        start_time = timestamp - timedelta(minutes=1)
        end_time = timestamp + timedelta(minutes=1)
        
        # 加载逐笔数据并聚合K线
        tick_data = db_manager.load_tick_data(symbol, start_time, end_time)
        
        kline = None
        if not tick_data.empty:
            klines = kline_aggregator.aggregate(tick_data, '1m')
            # 找到最接近的K线
            for k in klines:
                kline_time = datetime.fromisoformat(k['time'])
                if abs((kline_time - timestamp).total_seconds()) < 60:
                    kline = k
                    break
        
        # 加载因子值
        factors = {}
        if factors_str:
            factor_names = [f.strip() for f in factors_str.split(',') if f.strip()]
            if factor_names:
                factors_df = db_manager.load_factors(symbol, factor_names, start_time, end_time)
                if not factors_df.empty:
                    # 找到最接近的因子值
                    idx = factors_df.index.asof(timestamp)
                    if idx and idx in factors_df.index:
                        for col in factors_df.columns:
                            value = factors_df.loc[idx, col]
                            if pd.notna(value):
                                factors[col] = float(value)
        
        # 加载订单簿
        orderbook = db_manager.load_orderbook(symbol, timestamp, 'L1')
        
        return jsonify({
            'success': True,
            'data': {
                'kline': kline,
                'factors': factors,
                'orderbook': orderbook
            }
        })
        
    except Exception as e:
        logger.error(f"获取快照失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/debug/tick-data')
def debug_tick_data():
    """诊断Tick数据状态"""
    try:
        symbol = request.args.get('symbol')
        date = request.args.get('date')
        
        if not symbol or not date:
            return jsonify({
                'success': False,
                'message': '缺少参数: symbol和date必须提供'
            }), 400
        
        # 统计L2数据
        query = """
            SELECT 
                COUNT(*) as total_count,
                COUNT(DISTINCT trade_time) as unique_times,
                MIN(trade_time) as first_time,
                MAX(trade_time) as last_time,
                COUNT(CASE WHEN trade_price IS NULL THEN 1 END) as null_prices,
                COUNT(CASE WHEN trade_quantity IS NULL THEN 1 END) as null_volumes
            FROM market_data
            WHERE level2_symbol = %s
            AND level1_date = %s::date
            AND level3_type = 'L2'
        """
        
        with db_manager.conn.cursor() as cur:
            cur.execute(query, (symbol, date))
            row = cur.fetchone()
        
        # 同时查询L10数据统计
        l10_query = """
            SELECT 
                COUNT(*) as total_count,
                MIN(push_time) as first_time,
                MAX(push_time) as last_time
            FROM market_data
            WHERE level2_symbol = %s
            AND level1_date = %s::date
            AND level3_type = 'L10'
        """
        
        with db_manager.conn.cursor() as cur:
            cur.execute(l10_query, (symbol, date))
            l10_row = cur.fetchone()
        
        return jsonify({
            'success': True,
            'data': {
                'L2': {
                    'total_count': row[0],
                    'unique_times': row[1],
                    'first_time': str(row[2]) if row[2] else None,
                    'last_time': str(row[3]) if row[3] else None,
                    'null_prices': row[4],
                    'null_volumes': row[5]
                },
                'L10': {
                    'total_count': l10_row[0],
                    'first_time': str(l10_row[1]) if l10_row[1] else None,
                    'last_time': str(l10_row[2]) if l10_row[2] else None
                }
            }
        })
    except Exception as e:
        logger.error(f"诊断Tick数据失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/factors/list')
def get_factor_list():
    """
    获取所有可用因子及其配置
    优先从模块3获取，如果失败则使用本地配置文件
    """
    try:
        # 检查是否启用模块3集成
        module3_config = config.get('integrations', {}).get('module3', {})
        use_module3 = module3_config.get('enabled', False) and module3_config.get('use_module3_factors', False)
        
        if use_module3:
            try:
                import requests
                module3_url = module3_config.get('url', 'http://127.0.0.1:8003')
                # 使用更短的超时时间（2秒），避免页面卡死
                timeout = 2
                
                # 从模块3获取因子列表（快速失败）
                response = requests.get(
                    f'{module3_url}/api/factors/list',
                    timeout=timeout
                )
                
                if response.status_code == 200:
                    module3_data = response.json()
                    if module3_data.get('success'):
                        logger.info("✓ 从模块3获取因子列表成功")
                        return jsonify(module3_data)
                    else:
                        logger.warning(f"模块3返回错误: {module3_data.get('message')}")
                else:
                    logger.warning(f"模块3请求失败: HTTP {response.status_code}")
            except requests.exceptions.Timeout:
                logger.warning(f"模块3连接超时（{timeout}秒），使用本地配置")
            except requests.exceptions.ConnectionError:
                logger.warning(f"无法连接到模块3（可能未运行），使用本地配置")
            except requests.exceptions.RequestException as e:
                logger.warning(f"模块3请求异常: {e}，使用本地配置")
            except Exception as e:
                logger.warning(f"从模块3获取因子列表失败: {e}，使用本地配置")
        
        # 降级：使用本地配置文件
        factor_config_path = Path(__file__).parent / 'configs' / 'factors.yaml'
        if not factor_config_path.exists():
            logger.error(f"因子配置文件不存在: {factor_config_path}")
            # 返回默认的18个核心因子
            default_factors = [
                {'name': 'InstantReturn', 'display_name': '瞬时涨幅', 'category': 'price', 'group': 'price_momentum'},
                {'name': 'Acceleration', 'display_name': '加速度', 'category': 'price', 'group': 'price_momentum'},
                {'name': 'PriceBreakout', 'display_name': '突破强度', 'category': 'price', 'group': 'price_momentum'},
                {'name': 'BigOrderInflow', 'display_name': '大单流入率', 'category': 'volume', 'group': 'volume'},
                {'name': 'VolumeConcentration', 'display_name': '量能聚集度', 'category': 'volume', 'group': 'volume'},
                {'name': 'VPDivergence', 'display_name': '量价背离度', 'category': 'volume', 'group': 'volume'},
                {'name': 'OrderEatingSpeed', 'display_name': '吃单速度', 'category': 'orderflow', 'group': 'order_flow'},
                {'name': 'OrderWallStability', 'display_name': '挂单墙稳定性', 'category': 'orderflow', 'group': 'order_flow'},
                {'name': 'BigOrderWithdraw', 'display_name': '大单撤离率', 'category': 'orderflow', 'group': 'order_flow'},
                {'name': 'FollowStrength', 'display_name': '跟风盘强度', 'category': 'composite', 'group': 'sentiment'},
                {'name': 'ChaseRisk', 'display_name': '追涨风险值', 'category': 'composite', 'group': 'sentiment'},
                {'name': 'PulseIntensity', 'display_name': '脉冲强度', 'category': 'surge', 'group': 'surge'},
                {'name': 'ExhaustionCounter', 'display_name': '衰竭计数器', 'category': 'surge', 'group': 'surge'},
                {'name': 'VWAP', 'display_name': '成交量加权均价', 'category': 'surge', 'group': 'surge'},
                {'name': 'BigOrderRatio', 'display_name': '大单占比', 'category': 'surge', 'group': 'surge'},
                {'name': 'VolumeImpulse', 'display_name': '量能脉冲', 'category': 'surge', 'group': 'surge'},
                {'name': 'RSI14', 'display_name': '相对强弱指标', 'category': 'technical', 'group': 'technical'},
                {'name': 'Momentum', 'display_name': '动量', 'category': 'composite', 'group': 'surge'}
            ]
            return jsonify({
                'success': True,
                'data': {
                    'factors': default_factors,
                    'groups': {
                        'price_momentum': {'name': '价格动能', 'icon': '📈'},
                        'volume': {'name': '量能特征', 'icon': '📊'},
                        'order_flow': {'name': '订单流', 'icon': '🔄'},
                        'sentiment': {'name': '市场情绪', 'icon': '💭'},
                        'surge': {'name': '拉升专用', 'icon': '🚀'},
                        'technical': {'name': '技术指标', 'icon': '📉'}
                    },
                    'default_rules': {},
                    'source': 'default'
                }
            })
        
        with open(factor_config_path, 'r', encoding='utf-8') as f:
            factor_config = yaml.safe_load(f)
        
        return jsonify({
            'success': True,
            'data': {
                'factors': factor_config.get('factors', []),
                'groups': factor_config.get('groups', {}),
                'default_rules': factor_config.get('default_rules', {}),
                'source': 'local'  # 标识来源
            }
        })
    except Exception as e:
        logger.error(f"获取因子列表失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        # 即使出错也返回默认因子列表，避免前端完全无法使用
        return jsonify({
            'success': True,
            'data': {
                'factors': [
                    {'name': 'InstantReturn', 'display_name': '瞬时涨幅', 'category': 'price'},
                    {'name': 'BigOrderInflow', 'display_name': '大单流入率', 'category': 'volume'},
                    {'name': 'VWAP', 'display_name': '成交量加权均价', 'category': 'surge'}
                ],
                'groups': {},
                'default_rules': {},
                'source': 'fallback',
                'error': str(e)
            }
        })


@app.route('/api/factors/config', methods=['GET', 'POST'])
def factor_config_api():
    """获取/更新因子参数配置"""
    try:
        config_file = Path(__file__).parent.parent.parent / 'configs' / 'factor_parameters.yaml'
        
        if request.method == 'GET':
            # 返回当前配置
            if config_file.exists():
                import yaml
                with open(config_file, 'r', encoding='utf-8') as f:
                    params = yaml.safe_load(f)
            else:
                # 返回默认配置
                params = {
                    'InstantReturn': {'lookback_seconds': 10, 'enabled': True},
                    'BigOrderInflow': {'big_order_threshold': 500000, 'window': 20, 'enabled': True},
                    'ExhaustionCounter': {'window_seconds': 30, 'enabled': True}
                }
            
            return jsonify({
                'success': True,
                'data': params
            })
        
        else:  # POST
            # 更新配置
            params = request.get_json()
            
            # 保存到YAML文件
            import yaml
            with open(config_file, 'w', encoding='utf-8') as f:
                yaml.dump(params, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
            
            logger.info(f"[OK] Saved factor parameters to {config_file}")
            
            # 通知Module 3重载参数
            module3_notified = False
            module3_message = ""
            try:
                import requests
                resp = requests.post('http://localhost:8003/api/params/reload', timeout=2)
                if resp.status_code == 200:
                    result = resp.json()
                    if result.get('success'):
                        module3_notified = True
                        module3_message = f"Module 3 reloaded {result.get('factor_count', 0)} factors"
                        logger.info(f"[OK] {module3_message}")
                    else:
                        module3_message = f"Module 3 reload failed: {result.get('message')}"
                        logger.warning(module3_message)
                else:
                    module3_message = f"Module 3 returned status {resp.status_code}"
                    logger.warning(module3_message)
            except requests.exceptions.ConnectionError:
                module3_message = "Module 3 not running"
                logger.warning("[WARN] Module 3 not running, parameters saved but not applied")
            except Exception as e:
                module3_message = f"Module 3 notification error: {str(e)}"
                logger.error(f"[ERROR] {module3_message}")
            
            return jsonify({
                'success': True,
                'message': 'Parameters saved successfully',
                'module3_notified': module3_notified,
                'module3_message': module3_message
            })
            
    except Exception as e:
        logger.error(f"Factor config operation failed: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/signals/generate', methods=['POST'])
def generate_signals():
    """
    根据因子参数生成交易信号
    
    请求体：
    {
        'symbol': '600000.SH',
        'date': '2025-01-15',
        'rules': [
            {
                'factor': 'InstantReturn',
                'operator': '>',
                'threshold': 0.5,
                'action': 'buy'
            }
        ],
        'combine_logic': 'AND'
    }
    """
    try:
        data = request.get_json()
        symbol = data.get('symbol')
        date_str = data.get('date')
        rules = data.get('rules', [])
        combine_logic = data.get('combine_logic', 'AND')
        
        if not symbol or not date_str:
            return jsonify({
                'success': False,
                'message': '缺少必要参数：symbol 或 date'
            }), 400
        
        # 解析日期范围
        target_date = datetime.strptime(date_str, '%Y-%m-%d')
        start_time = target_date.replace(hour=9, minute=30, second=0)
        end_time = target_date.replace(hour=15, minute=0, second=0)
        
        # 加载因子数据
        factor_names = [rule['factor'] for rule in rules if 'factor' in rule]
        if not factor_names:
            return jsonify({
                'success': False,
                'message': '未指定因子'
            }), 400
        
        factors_df = db_manager.load_factors(symbol, factor_names, start_time, end_time)
        
        if factors_df.empty:
            return jsonify({
                'success': True,
                'data': {
                    'signals': [],
                    'summary': {
                        'total_signals': 0,
                        'buy_signals': 0,
                        'sell_signals': 0
                    },
                    'message': '未找到因子数据'
                }
            })
        
        # 生成信号
        signals = []
        buy_count = 0
        sell_count = 0
        
        for idx, row in factors_df.iterrows():
            # 检查所有规则
            buy_conditions = []
            sell_conditions = []
            
            for rule in rules:
                factor = rule.get('factor')
                operator = rule.get('operator')
                threshold = rule.get('threshold')
                action = rule.get('action')
                
                if factor not in row or pd.isna(row[factor]):
                    continue
                
                value = float(row[factor])
                
                # 评估条件
                result = False
                if operator == '>':
                    result = value > threshold
                elif operator == '<':
                    result = value < threshold
                elif operator == '>=':
                    result = value >= threshold
                elif operator == '<=':
                    result = value <= threshold
                elif operator == '==':
                    result = abs(value - threshold) < 0.001
                
                if action == 'buy':
                    buy_conditions.append(result)
                elif action == 'sell':
                    sell_conditions.append(result)
            
            # 组合逻辑
            if combine_logic == 'AND':
                buy_signal = all(buy_conditions) if buy_conditions else False
                sell_signal = all(sell_conditions) if sell_conditions else False
            else:  # OR
                buy_signal = any(buy_conditions) if buy_conditions else False
                sell_signal = any(sell_conditions) if sell_conditions else False
            
            # 加载价格信息（如果需要）
            price = None
            
            # 生成信号
            if buy_signal:
                signals.append({
                    'time': idx.isoformat(),
                    'action': 'buy',
                    'price': price,
                    'factors': {k: float(row[k]) for k in factor_names if k in row and not pd.isna(row[k])}
                })
                buy_count += 1
            
            if sell_signal:
                signals.append({
                    'time': idx.isoformat(),
                    'action': 'sell',
                    'price': price,
                    'factors': {k: float(row[k]) for k in factor_names if k in row and not pd.isna(row[k])}
                })
                sell_count += 1
        
        return jsonify({
            'success': True,
            'data': {
                'signals': signals,
                'summary': {
                    'total_signals': len(signals),
                    'buy_signals': buy_count,
                    'sell_signals': sell_count
                }
            }
        })
        
    except Exception as e:
        logger.error(f"生成信号失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/signals/backtest_quick', methods=['POST'])
def quick_backtest():
    """
    快速回测信号效果
    
    基于生成的信号模拟交易，返回：
    - 总收益
    - 胜率
    - 最大回撤
    - 交易次数
    """
    try:
        data = request.get_json()
        signals = data.get('signals', [])
        initial_capital = data.get('initial_capital', 100000)
        position_size = data.get('position_size', 0.5)  # 每次使用50%资金
        
        if not signals:
            return jsonify({
                'success': False,
                'message': '没有信号数据'
            }), 400
        
        # 简单的回测逻辑
        capital = initial_capital
        position = 0  # 持仓数量
        trades = []
        equity_curve = [initial_capital]
        
        # 按时间排序
        sorted_signals = sorted(signals, key=lambda x: x['time'])
        
        for signal in sorted_signals:
            action = signal.get('action')
            price = signal.get('price', 10.0)  # 默认价格
            
            if action == 'buy' and position == 0:
                # 买入
                amount = capital * position_size
                quantity = amount / price
                position = quantity
                capital -= amount
                trades.append({
                    'time': signal['time'],
                    'action': 'buy',
                    'price': price,
                    'quantity': quantity
                })
            
            elif action == 'sell' and position > 0:
                # 卖出
                amount = position * price
                pnl = amount - (initial_capital * position_size)
                capital += amount
                position = 0
                trades.append({
                    'time': signal['time'],
                    'action': 'sell',
                    'price': price,
                    'quantity': position,
                    'pnl': pnl
                })
            
            # 更新资金曲线
            total_value = capital + (position * price if position > 0 else 0)
            equity_curve.append(total_value)
        
        # 计算指标
        final_capital = capital + (position * sorted_signals[-1].get('price', 10.0) if position > 0 else 0)
        total_return = (final_capital - initial_capital) / initial_capital
        
        # 胜率
        completed_trades = [t for t in trades if 'pnl' in t]
        winning_trades = [t for t in completed_trades if t['pnl'] > 0]
        win_rate = len(winning_trades) / len(completed_trades) if completed_trades else 0
        
        # 最大回撤
        peak = initial_capital
        max_drawdown = 0
        for value in equity_curve:
            if value > peak:
                peak = value
            drawdown = (peak - value) / peak
            if drawdown > max_drawdown:
                max_drawdown = drawdown
        
        return jsonify({
            'success': True,
            'data': {
                'initial_capital': initial_capital,
                'final_capital': final_capital,
                'total_return': total_return,
                'total_return_pct': total_return * 100,
                'win_rate': win_rate,
                'max_drawdown': max_drawdown,
                'total_trades': len(trades),
                'completed_trades': len(completed_trades),
                'winning_trades': len(winning_trades),
                'losing_trades': len(completed_trades) - len(winning_trades),
                'equity_curve': equity_curve
            }
        })
        
    except Exception as e:
        logger.error(f"快速回测失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/factors/calculate', methods=['POST'])
def calculate_factors_via_module3():
    """通过Module 3或Module 2.5计算因子"""
    try:
        data = request.json
        symbol = data.get('symbol')
        date = data.get('date')
        factor_names = data.get('factors', None)  # None表示全部
        
        if not symbol or not date:
            return jsonify({
                'success': False,
                'message': '请提供标的和日期参数'
            }), 400
        
        import requests
        
        # 优先检查Module 2.5（流式因子计算）
        module25_config = config.get('integrations', {}).get('module25', {})
        module25_available = False
        if module25_config.get('enabled', False):
            try:
                module25_url = module25_config.get('url', 'http://127.0.0.1:8025')
                status_response = requests.get(module25_url, timeout=2)
                if status_response.status_code == 200:
                    status_data = status_response.json()
                    module25_available = status_data.get('status') == 'running' and status_data.get('calculator_ready', False)
            except:
                pass
        
        # 检查Module 3配置（批量因子计算）
        module3_config = config.get('integrations', {}).get('module3', {})
        module3_available = False
        if module3_config.get('enabled', False):
            try:
                module3_url = module3_config.get('url', 'http://127.0.0.1:8003')
                status_response = requests.get(f'{module3_url}/api/status', timeout=2)
                module3_available = status_response.status_code == 200
            except:
                pass
        
        if not module25_available and not module3_available:
            return jsonify({
                'success': False,
                'message': 'Module 2.5 和 Module 3 都未运行，请至少启动其中一个'
            }), 400
        
        # 对于历史数据，使用Module 3批量计算
        # Module 2.5主要用于实时流式计算，不适用于历史数据批量计算
        if not module3_config.get('enabled', False):
            return jsonify({
                'success': False,
                'message': 'Module 3集成未启用，历史数据计算需要Module 3'
            }), 400
        
        module3_url = module3_config.get('url', 'http://127.0.0.1:8003')
        timeout = module3_config.get('timeout', 30)
        
        # 解析日期
        try:
            date_obj = datetime.strptime(date, '%Y-%m-%d').date()
            start_time = datetime.combine(date_obj, datetime.min.time())
            end_time = datetime.combine(date_obj, datetime.max.time())
        except ValueError:
            return jsonify({
                'success': False,
                'message': '日期格式错误，请使用 YYYY-MM-DD 格式'
            }), 400
        
        # 调用Module 3计算因子
        import requests
        payload = {
            'symbols': [symbol],
            'factor_names': factor_names,
            'start_time': start_time.isoformat(),
            'end_time': end_time.isoformat()
        }
        
        # 显示模块状态信息
        module_info = []
        if module25_available:
            module_info.append('Module 2.5 (流式)')
        if module3_available:
            module_info.append('Module 3 (批量)')
        
        logger.info(f"调用Module 3计算因子: {symbol}, {date} (可用模块: {', '.join(module_info)})")
        
        response = requests.post(
            f'{module3_url}/api/calculate',
            json=payload,
            timeout=timeout
        )
        
        if response.status_code == 200:
            result = response.json()
            if result.get('success'):
                message = '因子计算已启动（使用Module 3批量计算）'
                if module25_available:
                    message += '\n提示：Module 2.5流式因子计算器也在运行，将自动处理实时数据'
                
                return jsonify({
                    'success': True,
                    'message': message,
                    'data': {
                        'symbol': symbol,
                        'date': date,
                        'status': 'started',
                        'module_used': 'module3',
                        'module25_available': module25_available
                    }
                })
            else:
                return jsonify({
                    'success': False,
                    'message': result.get('message', '计算启动失败')
                }), 400
        else:
            return jsonify({
                'success': False,
                'message': f'Module 3请求失败: HTTP {response.status_code}'
            }), 500
            
    except requests.exceptions.RequestException as e:
        logger.error(f"连接Module 3失败: {e}")
        return jsonify({
            'success': False,
            'message': f'无法连接到Module 3: {str(e)}。请确保Module 3正在运行（端口8003）'
        }), 500
    except Exception as e:
        logger.error(f"计算因子失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/factors/check', methods=['GET'])
def check_factor_data():
    """检查因子数据可用性"""
    if not db_manager:
        return jsonify({
            'success': False,
            'message': '数据库未连接'
        }), 500
    
    try:
        symbol = request.args.get('symbol')
        date = request.args.get('date')
        factors = request.args.get('factors', '').split(',') if request.args.get('factors') else []
        factors = [f.strip() for f in factors if f.strip()]
        
        if not symbol or not date:
            return jsonify({
                'success': False,
                'message': '请提供标的和日期参数'
            }), 400
        
        # 检查因子数据
        result = {
            'symbol': symbol,
            'date': date,
            'factors': {}
        }
        
        # 解析日期
        try:
            date_obj = datetime.strptime(date, '%Y-%m-%d').date()
            start_time = datetime.combine(date_obj, datetime.min.time())
            end_time = datetime.combine(date_obj, datetime.max.time())
        except ValueError:
            return jsonify({
                'success': False,
                'message': '日期格式错误，请使用 YYYY-MM-DD 格式'
            }), 400
        
        # 如果指定了因子列表，检查这些因子；否则检查所有因子
        if factors:
            factor_list = factors
        else:
            # 获取所有可用因子（从factor_values表中查询）
            try:
                with db_manager.conn.cursor() as cur:
                    cur.execute("""
                        SELECT DISTINCT factor_name 
                        FROM factor_values 
                        WHERE symbol = %s 
                        AND timestamp BETWEEN %s AND %s
                        ORDER BY factor_name
                    """, (symbol, start_time, end_time))
                    factor_list = [row[0] for row in cur.fetchall()]
            except Exception as e:
                logger.warning(f"获取因子列表失败: {e}")
                factor_list = []
        
        # 检查每个因子的数据可用性
        for factor_name in factor_list:
            try:
                factor_data = db_manager.load_factors(
                    symbol, 
                    [factor_name],
                    start_time, 
                    end_time
                )
                
                if factor_data is not None and not factor_data.empty:
                    # 检查是否有有效数据
                    factor_col = factor_name
                    if factor_col in factor_data.columns:
                        valid_count = factor_data[factor_col].notna().sum()
                        total_count = len(factor_data)
                        
                        # timestamp是索引，不是列
                        min_time = None
                        max_time = None
                        if isinstance(factor_data.index, pd.DatetimeIndex) and len(factor_data.index) > 0:
                            min_time = factor_data.index.min().isoformat()
                            max_time = factor_data.index.max().isoformat()
                        elif 'timestamp' in factor_data.columns:
                            min_time = factor_data['timestamp'].min().isoformat() if pd.notna(factor_data['timestamp'].min()) else None
                            max_time = factor_data['timestamp'].max().isoformat() if pd.notna(factor_data['timestamp'].max()) else None
                        
                        result['factors'][factor_name] = {
                            'available': True,
                            'data_count': int(total_count),
                            'valid_count': int(valid_count),
                            'coverage': round(valid_count / total_count * 100, 2) if total_count > 0 else 0,
                            'min_time': min_time,
                            'max_time': max_time
                        }
                    else:
                        result['factors'][factor_name] = {
                            'available': False,
                            'reason': '因子列不存在'
                        }
                else:
                    result['factors'][factor_name] = {
                        'available': False,
                        'reason': '没有数据'
                    }
            except Exception as e:
                logger.warning(f"检查因子 {factor_name} 失败: {e}")
                result['factors'][factor_name] = {
                    'available': False,
                    'reason': f'检查失败: {str(e)}'
                }
        
        # 统计信息
        total_factors = len(result['factors'])
        available_factors = sum(1 for f in result['factors'].values() if f.get('available', False))
        
        result['summary'] = {
            'total_factors': total_factors,
            'available_factors': available_factors,
            'unavailable_factors': total_factors - available_factors,
            'availability_rate': round(available_factors / total_factors * 100, 2) if total_factors > 0 else 0
        }
        
        # 检查Module 2.5是否可用（流式因子计算）
        module25_config = config.get('integrations', {}).get('module25', {})
        result['module25_available'] = False
        if module25_config.get('enabled', False):
            try:
                import requests
                module25_url = module25_config.get('url', 'http://127.0.0.1:8025')
                status_response = requests.get(module25_url, timeout=2)
                if status_response.status_code == 200:
                    status_data = status_response.json()
                    result['module25_available'] = status_data.get('status') == 'running'
                    result['module25_url'] = module25_url
                    result['module25_calculator_ready'] = status_data.get('calculator_ready', False)
                    result['module25_db_connected'] = status_data.get('db_connected', False)
            except:
                pass
        
        # 检查Module 3是否可用（批量因子计算）
        module3_config = config.get('integrations', {}).get('module3', {})
        result['module3_available'] = False
        if module3_config.get('enabled', False):
            try:
                import requests
                module3_url = module3_config.get('url', 'http://127.0.0.1:8003')
                status_response = requests.get(f'{module3_url}/api/status', timeout=2)
                if status_response.status_code == 200:
                    result['module3_available'] = True
                    result['module3_url'] = module3_url
            except:
                pass
        
        return jsonify({
            'success': True,
            'data': result
        })
        
    except Exception as e:
        logger.error(f"检查因子数据失败: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/config')
def get_config():
    """获取前端配置"""
    try:
        return jsonify({
            'success': True,
            'data': {
                'supported_intervals': config['kline']['supported_intervals'],
                'default_interval': config['kline']['default_interval'],
                'l2_display_count': config['l2_config']['display_count'],
                'big_order_threshold': config['l2_config']['big_order_threshold'],
                'chart_theme': config['chart']['theme'],
                'chart_colors': config['chart']['colors'],
                'main_chart_factors': config['factors']['main_chart_factors'],
                'sub_chart_factors': list(config['factors']['sub_chart_factors'].keys()),
                'tooltip_only_factors': config['factors']['tooltip_only_factors'],
                'websocket': config.get('websocket', {})  # 添加WebSocket配置
            }
        })
    except Exception as e:
        logger.error(f"获取配置失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

if __name__ == '__main__':
    logger.info("=" * 60)
    logger.info("启动 Module 5: K线图可视化交互模块")
    logger.info("=" * 60)
    
    # 初始化组件
    init_success = initialize_components()
    
    if not init_success:
        logger.error("=" * 60)
        logger.error("组件初始化失败！")
        logger.error("=" * 60)
        logger.error("请检查:")
        logger.error("1. 数据库配置是否正确")
        logger.error("2. 数据库服务是否运行")
        logger.error("3. 配置文件是否存在")
        logger.error("=" * 60)
        logger.warning("应用将以降级模式启动，数据库相关功能不可用")
    else:
        logger.info("=" * 60)
        logger.info("✓ 所有组件初始化成功")
        logger.info("=" * 60)
    
    # 启动Flask应用
    try:
        web_config = config.get('web', {})
    except:
        web_config = {'host': '0.0.0.0', 'port': 8005, 'debug': False}
    
    logger.info(f"Starting Flask server on {web_config.get('host', '0.0.0.0')}:{web_config.get('port', 8005)}")
    app.run(
        host=web_config.get('host', '0.0.0.0'),
        port=web_config.get('port', 8005),
        debug=False
    )

