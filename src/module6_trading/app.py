#!/usr/bin/env python
# coding: utf-8
"""
Module 6: 实时交易系统
端口: 8006
注意：仅模拟交易，不对接实盘券商
"""
import logging
import yaml
import threading
import time
import json
from flask import Flask, render_template, jsonify, request
from flask_cors import CORS
from datetime import datetime
from pathlib import Path
import psycopg2
import pandas as pd

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 创建Flask应用
app = Flask(__name__, template_folder='web/templates', static_folder='web/static')

# 启用CORS支持，允许Module8和Module5页面跨域访问
CORS(app, resources={
    r"/api/*": {
        "origins": ["http://localhost:8008", "http://127.0.0.1:8008", "http://localhost:8005", "http://127.0.0.1:8005"],
        "methods": ["GET", "POST", "OPTIONS"],
        "allow_headers": ["Content-Type"]
    }
})

# 全局变量
db_manager = None
signal_generator = None
signal_client = None  # Module8信号客户端（新增）
signal_filter = None  # 信号过滤器（新增）
trading_engine = None
performance_analyzer = None  # 收益分析器（新增）
historical_backtester = None  # 历史回测引擎（新增）
config = None
monitor_thread = None
scoring_monitor_thread = None  # Module8打分监控线程（新增）
is_monitoring = False
is_scoring_monitoring = False  # 打分监控状态（新增）
auto_trading_enabled = False  # 自动交易开关（新增）
scoring_status = {  # 打分系统状态（新增）
    'active': False,
    'last_check_time': None,
    'last_error': None
}
# 回测状态管理（新增）
backtest_status = {
    'is_running': False,
    'session_id': None,
    'progress': 0,
    'message': '',
    'result': None,
    'error': None,
    'start_time': None
}
backtest_lock = threading.Lock()  # 回测状态锁

# 层级信号引擎（新增）
hierarchical_signal_engine = None
hierarchical_engine_status = {
    'active': False,
    'last_calculation_time': None,
    'signals_count': 0,
    'error': None
}

def load_config():
    """加载配置文件"""
    try:
        config_path = Path(__file__).parent / 'configs' / 'module6_config.yaml'
        with open(config_path, 'r', encoding='utf-8') as f:
            cfg = yaml.safe_load(f)
        logger.info("✓ 配置文件加载成功")
        return cfg
    except Exception as e:
        logger.error(f"✗ 加载配置文件失败: {e}")
        raise

def initialize_components():
    """初始化组件"""
    global db_manager, signal_generator, signal_client, trading_engine, performance_analyzer, historical_backtester, signal_filter, config, hierarchical_signal_engine
    
    try:
        config = load_config()
        
        # 初始化数据库管理器
        from backend.db_manager import DatabaseManager
        db_manager = DatabaseManager(config['database'])
        logger.info("✓ 数据库管理器初始化完成")
        
        # 初始化Module8信号客户端（新增）
        if config.get('module8_integration', {}).get('enabled', False):
            from backend.signal_client import Module8SignalClient
            module8_url = config['module8_integration']['module8_url']
            api_timeout = config['module8_integration'].get('api_timeout', 5)
            signal_client = Module8SignalClient(module8_url, api_timeout)
            logger.info(f"初始化 Module8 信号客户端: {module8_url}")
            
            # 测试连接
            logger.info("正在检查 Module8 连接状态...")
            if signal_client.check_connection():
                logger.info("✓ Module8 连接成功")
                
                # 检查打分系统状态
                scoring_check = signal_client.get_scoring_status()
                if scoring_check.get('success'):
                    is_scoring_running = scoring_check.get('scoring_active', False)
                    if is_scoring_running:
                        logger.info("✓ Module8 打分系统正在运行")
                    else:
                        logger.warning("⚠ Module8 打分系统未运行（将在稍后尝试启动）")
                else:
                    logger.warning(f"⚠ 无法获取 Module8 打分系统状态: {scoring_check.get('message')}")
            else:
                logger.warning("⚠ Module8 连接失败，将使用本地信号生成器")
                logger.warning(f"  错误信息: {signal_client.last_error}")
                if not config['module8_integration'].get('fallback_to_local', True):
                    raise ConnectionError("无法连接到Module8，且未启用降级方案")
        else:
            logger.info("Module8 集成未启用，将使用本地信号生成器")
        
        # 初始化本地信号生成器（作为降级方案）
        from backend.signal_generator import SignalGenerator
        signal_generator = SignalGenerator(config)
        logger.info("✓ 本地信号生成器初始化完成")
        
        # 初始化信号过滤器（新增）
        from backend.signal_filter import SignalFilter
        signal_filter = SignalFilter(config)
        logger.info("✓ 智能信号过滤器初始化完成")
        
        # 初始化交易引擎（模拟）- 传入数据库管理器
        from backend.trading_engine_sim import SimulationTradingEngine
        trading_engine = SimulationTradingEngine(
            config['trading']['simulation'],
            db_config=None,
            db_manager=db_manager
        )
        logger.info("✓ 模拟交易引擎初始化完成")
        
        # 初始化收益分析器（新增）
        from backend.performance_analyzer import PerformanceAnalyzer
        performance_analyzer = PerformanceAnalyzer(db_manager)
        logger.info("✓ 收益分析器初始化完成")
        
        # 初始化历史回测引擎（新增）
        from backend.historical_backtest import HistoricalBacktester
        historical_backtester = HistoricalBacktester(db_manager, config)
        logger.info("✓ 历史回测引擎初始化完成")
        
        # 初始化层级联动趋势信号引擎（新增）
        try:
            import sys
            module8_path = Path(__file__).parent.parent / 'module8_surge_predictor'
            sys.path.insert(0, str(module8_path))
            
            from backend.realtime.hierarchical_signal_engine import HierarchicalSignalEngine
            
            # 加载层级策略配置
            hierarchical_config_path = Path(__file__).parent.parent.parent / 'configs' / 'trend_strategy_config.yaml'
            hierarchical_config = {}
            if hierarchical_config_path.exists():
                with open(hierarchical_config_path, 'r', encoding='utf-8') as f:
                    hierarchical_config = yaml.safe_load(f)
                logger.info("✓ 层级策略配置加载成功")
            else:
                logger.warning(f"⚠ 层级策略配置文件不存在: {hierarchical_config_path}")
            
            hierarchical_signal_engine = HierarchicalSignalEngine(
                db_manager=db_manager,
                config=hierarchical_config,
                signal_emitter=None
            )
            logger.info("✓ 层级联动趋势信号引擎初始化完成")
        except Exception as e:
            logger.warning(f"⚠ 层级信号引擎初始化失败（非致命）: {e}")
            import traceback
            traceback.print_exc()
        
        logger.info("✓ 所有组件初始化完成")
        
        # 自动启动 Module8 打分系统（如果配置启用）
        if signal_client and config.get('module8_integration', {}).get('auto_start_scoring', True):
            logger.info("=" * 60)
            logger.info("正在检查 Module8 打分系统状态...")
            
            # 先检查当前状态
            status_check = signal_client.get_scoring_status()
            if status_check.get('scoring_active', False):
                logger.info("✓ Module8 打分系统已在运行中")
                scoring_status['active'] = True
            else:
                logger.info("尝试自动启动 Module8 实时打分...")
                result = signal_client.start_scoring()
                if result.get('success'):
                    logger.info("✓ Module8 实时打分已自动启动")
                    scoring_status['active'] = True
                    scoring_status['last_check_time'] = datetime.now()
                else:
                    logger.warning(f"⚠ 自动启动打分失败: {result.get('message')}")
                    logger.warning("  请手动启动 Module8 打分系统或检查 Module8 日志")
                    scoring_status['last_error'] = result.get('message')
            logger.info("=" * 60)
        
    except Exception as e:
        logger.error(f"✗ 组件初始化失败: {e}")
        raise

@app.route('/')
def index():
    """主页 - 交易监控台"""
    return render_template('index.html')

@app.route('/api/status')
def get_status():
    """获取系统状态"""
    try:
        # 检查 Module 8 连接状态
        module8_status = {'connected': False, 'scoring_active': False, 'message': ''}
        if signal_client:
            health_check = signal_client.check_scoring_health()
            module8_status = {
                'connected': health_check.get('module8_connected', False),
                'scoring_active': health_check.get('scoring_active', False),
                'message': health_check.get('message', ''),
                'healthy': health_check.get('healthy', False)
            }
        
        return jsonify({
            'success': True,
            'data': {
                'monitoring': is_monitoring,
                'mode': config['trading']['mode'],
                'capital': trading_engine.get_capital() if trading_engine else 0,
                'positions_count': len(trading_engine.get_positions()) if trading_engine else 0,
                'today_trades': len(trading_engine.get_today_trades()) if trading_engine else 0,
                'auto_trading_enabled': auto_trading_enabled,
                'module8': module8_status
            }
        })
    except Exception as e:
        logger.error(f"获取状态失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/start', methods=['POST'])
def start_monitoring():
    """启动信号监控"""
    global is_monitoring, monitor_thread
    
    if is_monitoring:
        return jsonify({'success': False, 'message': '监控已在运行中'})
    
    try:
        is_monitoring = True
        monitor_thread = threading.Thread(target=monitor_loop, daemon=True)
        monitor_thread.start()
        
        logger.info("✓ 信号监控已启动")
        return jsonify({'success': True, 'message': '监控已启动'})
        
    except Exception as e:
        is_monitoring = False
        logger.error(f"✗ 启动监控失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/stop', methods=['POST'])
def stop_monitoring():
    """停止信号监控"""
    global is_monitoring
    
    is_monitoring = False
    logger.info("✓ 信号监控已停止")
    
    return jsonify({'success': True, 'message': '监控已停止'})

@app.route('/api/positions')
def get_positions():
    """获取当前持仓"""
    try:
        positions = trading_engine.get_positions() if trading_engine else []
        return jsonify({'success': True, 'data': positions})
    except Exception as e:
        logger.error(f"获取持仓失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/trades')
def get_trades():
    """获取交易记录"""
    try:
        date = request.args.get('date', datetime.now().strftime('%Y-%m-%d'))
        trades = trading_engine.get_trades_by_date(date) if trading_engine else []
        return jsonify({'success': True, 'data': trades})
    except Exception as e:
        logger.error(f"获取交易记录失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/signals')
def get_signals():
    """获取实时信号（显示所有订阅标的及其信号状态）"""
    try:
        signal_source = config.get('signal_monitor', {}).get('source', 'local')
        held_symbols = set(trading_engine.positions.keys()) if trading_engine else set()
        
        # 1. 获取所有订阅标的
        all_subscribed_symbols = db_manager.get_subscribed_symbols() if db_manager else []
        
        # 诊断信息
        diagnostic_info = {
            'module8_enabled': signal_source == 'module8',
            'signal_client_available': signal_client is not None,
            'total_subscribed': len(all_subscribed_symbols),
            'error': None
        }
        
        # 2. 从Module8获取信号数据（获取所有，不过滤分数）
        signal_data_map = {}  # {symbol: signal_info}
        use_local_signals = signal_source != 'module8' or not signal_client
        
        if signal_source == 'module8' and signal_client:
            try:
                # 先检查 Module8 连接
                if not signal_client.is_connected:
                    logger.warning("Module8 未连接，正在重新检查...")
                    signal_client.check_connection()
                
                # 获取所有信号（min_score=0，获取全部）
                # 使用1440分钟（24小时）确保能获取今天的信号
                result = signal_client.get_realtime_signals(min_score=0, limit=100, minutes=1440)
                
                if result.get('success'):
                    raw_signals = result['signals']
                    
                    # 应用信号过滤器（如果启用）
                    original_count = len(raw_signals)
                    if signal_filter and len(raw_signals) > 0:
                        filtered_signals = signal_filter.filter_signals(raw_signals)
                        logger.info(f"信号过滤: {original_count} -> {len(filtered_signals)}")
                    else:
                        filtered_signals = raw_signals
                    
                    # 构建信号字典
                    for sig in filtered_signals:
                        sig['source'] = 'module8'
                        sig['has_signal'] = True
                        sig['filtered'] = False
                        signal_data_map[sig['symbol']] = sig
                    
                    # 未过滤的信号也保存（但标记为已过滤）
                    for sig in raw_signals:
                        if sig['symbol'] not in signal_data_map:
                            sig['source'] = 'module8'
                            sig['has_signal'] = True
                            sig['filtered'] = True  # 被过滤掉的信号
                            sig['filter_reason'] = '得分或置信度不足'
                            signal_data_map[sig['symbol']] = sig
                    
                    diagnostic_info['module8_connected'] = True
                    diagnostic_info['original_count'] = original_count
                    diagnostic_info['filtered_count'] = len(filtered_signals)
                    
                else:
                    error_msg = result.get('message', '未知错误')
                    logger.warning(f"Module8信号获取失败: {error_msg}")
                    diagnostic_info['error'] = error_msg
                    diagnostic_info['module8_connected'] = False
                    
                    if not config['module8_integration'].get('fallback_to_local', True):
                        # 即使失败也返回订阅列表
                        use_local_signals = False
                    else:
                        use_local_signals = True
            except Exception as e:
                error_msg = str(e)
                logger.error(f"调用Module8失败: {e}")
                diagnostic_info['error'] = error_msg
                diagnostic_info['module8_connected'] = False
                use_local_signals = True
        
        # 3. 为每个订阅标的构建完整信号状态
        all_signals = []
        for symbol in all_subscribed_symbols:
            signal_info = signal_data_map.get(symbol)
            
            if signal_info:
                # 有信号数据（可能被过滤）
                signal_info['is_held'] = symbol in held_symbols
                all_signals.append(signal_info)
            else:
                # 无信号数据，构建HOLD状态
                all_signals.append({
                    'symbol': symbol,
                    'signal_type': 'HOLD',
                    'composite_score': 0,
                    'confidence': 0,
                    'signal_strength': 0,
                    'current_price': None,
                    'timestamp': None,
                    'is_held': symbol in held_symbols,
                    'has_signal': False,
                    'source': 'module8',
                    'status': 'no_signal'
                })
        
        # 4. 排序：有信号的在前，按得分降序
        all_signals.sort(key=lambda x: (
            not x.get('has_signal', False),  # 无信号的排后面
            not x.get('filtered', False),  # 被过滤的排后面
            -x.get('composite_score', 0)  # 得分高的在前
        ))
        
        # 返回所有标的及其信号状态
        logger.info(f"返回 {len(all_signals)} 个标的信号状态，其中 {len(signal_data_map)} 个有信号")
        
        return jsonify({
            'success': True,
            'data': all_signals,
            'source': signal_source,
            'held_symbols': list(held_symbols),
            'timestamp': datetime.now().isoformat(),
            'diagnostic': diagnostic_info,
            'total_symbols': len(all_signals),
            'with_signal': len(signal_data_map),
            'without_signal': len(all_signals) - len(signal_data_map)
        })
        
    except Exception as e:
        logger.error(f"获取信号失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/module8_signals')
def get_module8_signals():
    """直接获取Module8信号（代理接口）"""
    if not signal_client:
        return jsonify({
            'success': False,
            'message': 'Module8信号客户端未初始化'
        }), 404
    
    try:
        min_score = request.args.get('min_score', 70, type=float)
        signal_type = request.args.get('signal_type', None, type=str)
        limit = request.args.get('limit', 20, type=int)
        
        result = signal_client.get_realtime_signals(
            min_score=min_score,
            signal_type=signal_type,
            limit=limit
        )
        
        return jsonify(result)
    
    except Exception as e:
        logger.error(f"获取Module8信号失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/execute_signal', methods=['POST'])
def execute_signal():
    """手动执行指定信号的交易"""
    try:
        data = request.get_json()
        symbol = data.get('symbol')
        signal_type = data.get('signal_type')  # 'BUY' or 'SELL'
        score = data.get('score', 0)
        confidence = data.get('confidence', 0)
        price = data.get('price')
        
        if not symbol or not signal_type:
            return jsonify({
                'success': False,
                'message': '缺少必要参数：symbol 或 signal_type'
            }), 400
        
        # 获取最新价格（如果未提供）
        if not price:
            market_data = db_manager.get_latest_market_data(symbol, seconds=10)
            if market_data.empty:
                return jsonify({
                    'success': False,
                    'message': f'无法获取 {symbol} 的最新价格'
                }), 404
            price = float(market_data.iloc[-1]['latest_price'])
        
        # 执行交易
        if signal_type == 'BUY':
            result = trading_engine.execute_buy(
                symbol=symbol,
                price=price,
                signal_info={
                    'signal': 'buy',
                    'strength': confidence,
                    'composite_score': score,
                    'source': 'module8_manual'
                }
            )
        elif signal_type == 'SELL':
            result = trading_engine.execute_sell(
                symbol=symbol,
                price=price,
                signal_info={
                    'signal': 'sell',
                    'strength': confidence,
                    'composite_score': score,
                    'source': 'module8_manual'
                }
            )
        else:
            return jsonify({
                'success': False,
                'message': f'不支持的信号类型: {signal_type}'
            }), 400
        
        return jsonify({
            'success': True,
            'result': result,
            'message': f'{signal_type} 交易已执行'
        })
    
    except Exception as e:
        logger.error(f"执行交易失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/auto_trading/toggle', methods=['POST'])
def toggle_auto_trading():
    """切换自动交易开关"""
    global auto_trading_enabled
    
    try:
        data = request.get_json() or {}
        enabled = data.get('enabled')
        
        if enabled is None:
            # 切换状态
            auto_trading_enabled = not auto_trading_enabled
        else:
            auto_trading_enabled = bool(enabled)
        
        logger.info(f"自动交易已{'启用' if auto_trading_enabled else '停用'}")
        
        return jsonify({
            'success': True,
            'auto_trading_enabled': auto_trading_enabled
        })
    
    except Exception as e:
        logger.error(f"切换自动交易失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/auto_trading/status')
def get_auto_trading_status():
    """获取自动交易状态"""
    return jsonify({
        'success': True,
        'auto_trading_enabled': auto_trading_enabled,
        'config': config.get('auto_trading', {})
    })


@app.route('/api/module8/health')
def check_module8_health():
    """检查 Module 8 健康状态"""
    try:
        if not signal_client:
            return jsonify({
                'success': False,
                'message': 'Module8 信号客户端未初始化',
                'health': {
                    'connected': False,
                    'scoring_active': False,
                    'healthy': False
                }
            })
        
        # 执行健康检查
        health_check = signal_client.check_scoring_health()
        
        return jsonify({
            'success': True,
            'health': health_check,
            'timestamp': datetime.now().isoformat()
        })
    except Exception as e:
        logger.error(f"Module8 健康检查失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e),
            'health': {
                'connected': False,
                'scoring_active': False,
                'healthy': False
            }
        }), 500


@app.route('/api/module8/start_scoring', methods=['POST'])
def start_module8_scoring():
    """手动启动 Module8 打分系统"""
    global scoring_status
    
    try:
        if not signal_client:
            return jsonify({
                'success': False,
                'message': 'Module8 信号客户端未初始化'
            }), 404
        
        logger.info("手动启动 Module8 打分系统...")
        result = signal_client.start_scoring()
        
        if result.get('success'):
            scoring_status['active'] = True
            scoring_status['last_check_time'] = datetime.now()
            scoring_status['last_error'] = None
            logger.info("✓ Module8 打分系统启动成功")
        else:
            scoring_status['last_error'] = result.get('message')
            logger.warning(f"⚠ Module8 打分系统启动失败: {result.get('message')}")
        
        return jsonify(result)
    except Exception as e:
        logger.error(f"启动 Module8 打分系统异常: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/win_rate_stats')
def get_win_rate_stats():
    """获取胜率统计（新增）"""
    try:
        if not trading_engine:
            return jsonify({
                'success': False,
                'message': '交易引擎未初始化'
            }), 404
        
        # 获取基础统计
        stats = trading_engine.get_stats()
        
        # 获取按得分区间的胜率统计
        score_stats = trading_engine.get_win_rate_stats_by_score()
        
        return jsonify({
            'success': True,
            'data': {
                'overall': {
                    'win_rate': stats.get('win_rate', 0),
                    'completed_trips': stats.get('completed_round_trips', 0),
                    'winning_trades': stats.get('winning_trades', 0),
                    'losing_trades': stats.get('losing_trades', 0),
                    'avg_win': stats.get('avg_win', 0),
                    'avg_loss': stats.get('avg_loss', 0),
                    'profit_factor': stats.get('profit_factor', 0)
                },
                'by_score_range': score_stats
            }
        })
    except Exception as e:
        logger.error(f"获取胜率统计失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


# ========== 收益分析 API（新增） ==========

@app.route('/api/performance/stats')
def get_performance_stats():
    """获取收益统计指标"""
    try:
        session_id = request.args.get('session_id', None)
        
        # 获取基础统计
        basic_stats = performance_analyzer.get_basic_stats(session_id)
        
        # 获取进阶指标
        advanced_metrics = performance_analyzer.get_advanced_metrics(session_id)
        
        # 合并结果
        stats = {**basic_stats, **advanced_metrics}
        
        # 添加当前资金信息
        stats['current_capital'] = trading_engine.get_capital() if trading_engine else 0
        stats['cash'] = trading_engine.cash if trading_engine else 0
        stats['positions_count'] = len(trading_engine.positions) if trading_engine else 0
        
        return jsonify({
            'success': True,
            'data': stats
        })
        
    except Exception as e:
        logger.error(f"获取收益统计失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/performance/equity_curve')
def get_equity_curve_api():
    """获取资金曲线数据"""
    try:
        session_id = request.args.get('session_id', None)
        
        equity_curve = performance_analyzer.get_equity_curve(session_id)
        
        return jsonify({
            'success': True,
            'data': equity_curve
        })
        
    except Exception as e:
        logger.error(f"获取资金曲线失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/performance/daily_pnl')
def get_daily_pnl_api():
    """获取每日盈亏数据"""
    try:
        days = request.args.get('days', 30, type=int)
        session_id = request.args.get('session_id', None)
        
        daily_pnl = performance_analyzer.get_daily_pnl(days, session_id)
        
        return jsonify({
            'success': True,
            'data': daily_pnl
        })
        
    except Exception as e:
        logger.error(f"获取每日盈亏失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/performance/trades_analysis')
def get_trades_analysis_api():
    """获取交易分析数据"""
    try:
        session_id = request.args.get('session_id', None)
        limit = request.args.get('limit', 100, type=int)
        
        analysis = performance_analyzer.get_trades_analysis(session_id, limit)
        
        return jsonify({
            'success': True,
            'data': analysis
        })
        
    except Exception as e:
        logger.error(f"获取交易分析失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


# ========== Module8 打分控制 API（新增） ==========

@app.route('/api/module8/start_scoring', methods=['POST'])
def start_scoring_api():
    """手动启动 Module8 实时打分"""
    try:
        if not signal_client:
            return jsonify({
                'success': False,
                'message': 'Module8 信号客户端未初始化'
            }), 404
        
        logger.info("[API] 收到手动启动打分请求")
        result = signal_client.start_scoring()
        
        if result.get('success'):
            scoring_status['active'] = True
            scoring_status['last_error'] = None
            logger.info("[API] ✓ 打分已启动")
        
        return jsonify(result)
        
    except Exception as e:
        logger.error(f"[API] 启动打分失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/module8/stop_scoring', methods=['POST'])
def stop_scoring_api():
    """手动停止 Module8 实时打分"""
    try:
        if not signal_client:
            return jsonify({
                'success': False,
                'message': 'Module8 信号客户端未初始化'
            }), 404
        
        logger.info("[API] 收到停止打分请求")
        result = signal_client.stop_scoring()
        
        if result.get('success'):
            scoring_status['active'] = False
            logger.info("[API] ✓ 打分已停止")
        
        return jsonify(result)
        
    except Exception as e:
        logger.error(f"[API] 停止打分失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/module8/scoring_status')
def get_scoring_status_api():
    """获取 Module8 打分系统状态"""
    try:
        if not signal_client:
            return jsonify({
                'success': False,
                'message': 'Module8 信号客户端未初始化',
                'module8_connected': False,
                'scoring_active': False
            })
        
        # 获取 Module8 打分状态
        result = signal_client.get_scoring_status()
        
        # 合并本地状态
        return jsonify({
            'success': result.get('success', False),
            'module8_connected': signal_client.is_connected,
            'scoring_active': result.get('scoring_active', False),
            'message': result.get('message', ''),
            'last_check_time': scoring_status.get('last_check_time'),
            'last_error': scoring_status.get('last_error'),
            'details': result.get('details', {})
        })
        
    except Exception as e:
        logger.error(f"[API] 获取打分状态失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e),
            'module8_connected': False,
            'scoring_active': False
        }), 500


# ========== 层级联动趋势信号引擎 API（新增） ==========

@app.route('/api/hierarchical/start', methods=['POST'])
def start_hierarchical_engine():
    """启动层级信号引擎"""
    global hierarchical_signal_engine, hierarchical_engine_status
    
    try:
        if hierarchical_signal_engine is None:
            return jsonify({
                'success': False,
                'message': '层级信号引擎未初始化'
            }), 404
        
        if hierarchical_signal_engine.is_running:
            return jsonify({
                'success': False,
                'message': '层级信号引擎已在运行中'
            })
        
        logger.info("[API] 启动层级信号引擎...")
        hierarchical_signal_engine.start(background=True)
        
        hierarchical_engine_status['active'] = True
        hierarchical_engine_status['error'] = None
        
        return jsonify({
            'success': True,
            'message': '层级信号引擎已启动'
        })
    
    except Exception as e:
        logger.error(f"[API] 启动层级信号引擎失败: {e}")
        hierarchical_engine_status['error'] = str(e)
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/hierarchical/stop', methods=['POST'])
def stop_hierarchical_engine():
    """停止层级信号引擎"""
    global hierarchical_signal_engine, hierarchical_engine_status
    
    try:
        if hierarchical_signal_engine is None:
            return jsonify({
                'success': False,
                'message': '层级信号引擎未初始化'
            }), 404
        
        if not hierarchical_signal_engine.is_running:
            return jsonify({
                'success': False,
                'message': '层级信号引擎未在运行'
            })
        
        logger.info("[API] 停止层级信号引擎...")
        hierarchical_signal_engine.stop()
        
        hierarchical_engine_status['active'] = False
        
        return jsonify({
            'success': True,
            'message': '层级信号引擎已停止'
        })
    
    except Exception as e:
        logger.error(f"[API] 停止层级信号引擎失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/hierarchical/status')
def get_hierarchical_status():
    """获取层级信号引擎状态"""
    global hierarchical_signal_engine, hierarchical_engine_status
    
    try:
        if hierarchical_signal_engine is None:
            return jsonify({
                'success': False,
                'message': '层级信号引擎未初始化',
                'engine_active': False,
                'initialized': False
            })
        
        # 获取引擎统计信息
        stats = hierarchical_signal_engine.stats
        
        return jsonify({
            'success': True,
            'initialized': True,
            'engine_active': hierarchical_signal_engine.is_running,
            'stats': {
                'total_calculations': stats.get('total_calculations', 0),
                'buy_signals': stats.get('buy_signals', 0),
                'sell_signals': stats.get('sell_signals', 0),
                'hold_signals': stats.get('hold_signals', 0),
                'last_calculation_time': str(stats.get('last_calculation_time')) if stats.get('last_calculation_time') else None,
                'symbols_processed': stats.get('symbols_processed', 0)
            },
            'error': hierarchical_engine_status.get('error')
        })
    
    except Exception as e:
        logger.error(f"[API] 获取层级引擎状态失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e),
            'engine_active': False
        }), 500


@app.route('/api/hierarchical/signals')
def get_hierarchical_signals():
    """获取层级信号引擎的最新信号"""
    global hierarchical_signal_engine
    
    try:
        if hierarchical_signal_engine is None:
            return jsonify({
                'success': False,
                'message': '层级信号引擎未初始化',
                'signals': []
            })
        
        # 获取信号类型过滤参数
        signal_type = request.args.get('type', None)  # BUY, SELL, HOLD, STRONG_BUY
        top_n = request.args.get('top', 20, type=int)
        
        # 获取最新信号
        latest_signals = hierarchical_signal_engine.latest_signals
        
        # 转换为列表
        signals_list = []
        for symbol, signal in latest_signals.items():
            signal_dict = signal.to_dict() if hasattr(signal, 'to_dict') else {
                'symbol': symbol,
                'signal_type': str(signal.signal_type.value) if hasattr(signal.signal_type, 'value') else str(signal.signal_type),
                'score': signal.score,
                'confidence': signal.confidence,
                'price': signal.price,
                'timestamp': str(signal.timestamp) if signal.timestamp else None,
                'reason': signal.reason
            }
            signals_list.append(signal_dict)
        
        # 按信号类型过滤
        if signal_type:
            signals_list = [s for s in signals_list if s.get('signal_type') == signal_type]
        
        # 按得分排序并限制数量
        signals_list.sort(key=lambda x: x.get('score', 0), reverse=True)
        signals_list = signals_list[:top_n]
        
        return jsonify({
            'success': True,
            'signals': signals_list,
            'count': len(signals_list),
            'engine_active': hierarchical_signal_engine.is_running,
            'timestamp': datetime.now().isoformat()
        })
    
    except Exception as e:
        logger.error(f"[API] 获取层级信号失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e),
            'signals': []
        }), 500


@app.route('/api/hierarchical/buy-candidates')
def get_hierarchical_buy_candidates():
    """获取层级策略的买入候选标的"""
    global hierarchical_signal_engine
    
    try:
        if hierarchical_signal_engine is None:
            return jsonify({
                'success': False,
                'message': '层级信号引擎未初始化',
                'candidates': []
            })
        
        top_n = request.args.get('top', 10, type=int)
        min_score = request.args.get('min_score', 0.6, type=float)
        
        # 获取最新信号
        latest_signals = hierarchical_signal_engine.latest_signals
        
        # 筛选买入信号
        candidates = []
        for symbol, signal in latest_signals.items():
            signal_type = signal.signal_type.value if hasattr(signal.signal_type, 'value') else str(signal.signal_type)
            
            if signal_type in ['BUY', 'STRONG_BUY'] and signal.score >= min_score:
                candidates.append({
                    'symbol': symbol,
                    'signal_type': signal_type,
                    'score': signal.score,
                    'confidence': signal.confidence,
                    'price': signal.price,
                    'timestamp': str(signal.timestamp) if signal.timestamp else None,
                    'reason': signal.reason,
                    'layer_states': signal.layer_states if hasattr(signal, 'layer_states') else {}
                })
        
        # 按得分排序
        candidates.sort(key=lambda x: x['score'], reverse=True)
        candidates = candidates[:top_n]
        
        return jsonify({
            'success': True,
            'candidates': candidates,
            'count': len(candidates),
            'engine_active': hierarchical_signal_engine.is_running,
            'timestamp': datetime.now().isoformat()
        })
    
    except Exception as e:
        logger.error(f"[API] 获取买入候选失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e),
            'candidates': []
        }), 500


@app.route('/api/hierarchical/signal/<symbol>')
def get_hierarchical_signal_by_symbol(symbol):
    """获取指定标的的层级信号"""
    global hierarchical_signal_engine
    
    try:
        if hierarchical_signal_engine is None:
            return jsonify({
                'success': False,
                'message': '层级信号引擎未初始化'
            }), 404
        
        signal = hierarchical_signal_engine.latest_signals.get(symbol)
        
        if signal is None:
            return jsonify({
                'success': False,
                'message': f'未找到标的 {symbol} 的信号'
            }), 404
        
        signal_dict = signal.to_dict() if hasattr(signal, 'to_dict') else {
            'symbol': symbol,
            'signal_type': str(signal.signal_type.value) if hasattr(signal.signal_type, 'value') else str(signal.signal_type),
            'score': signal.score,
            'confidence': signal.confidence,
            'price': signal.price,
            'timestamp': str(signal.timestamp) if signal.timestamp else None,
            'reason': signal.reason,
            'layer_states': signal.layer_states if hasattr(signal, 'layer_states') else {}
        }
        
        return jsonify({
            'success': True,
            'signal': signal_dict
        })
    
    except Exception as e:
        logger.error(f"[API] 获取标的信号失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/hierarchical/history')
def get_hierarchical_signal_history():
    """获取层级信号历史记录"""
    global hierarchical_signal_engine
    
    try:
        if hierarchical_signal_engine is None:
            return jsonify({
                'success': False,
                'message': '层级信号引擎未初始化',
                'history': []
            })
        
        limit = request.args.get('limit', 100, type=int)
        signal_type = request.args.get('type', None)
        symbol = request.args.get('symbol', None)
        
        history = hierarchical_signal_engine.signal_history[-limit:]
        
        # 过滤
        if signal_type:
            history = [h for h in history if h.get('signal_type') == signal_type]
        if symbol:
            history = [h for h in history if h.get('symbol') == symbol]
        
        return jsonify({
            'success': True,
            'history': history,
            'count': len(history)
        })
    
    except Exception as e:
        logger.error(f"[API] 获取信号历史失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e),
            'history': []
        }), 500


@app.route('/api/backtest/run-hierarchical', methods=['POST'])
def run_hierarchical_backtest():
    """使用层级联动策略执行回测"""
    global backtest_status, backtest_lock
    
    try:
        # 检查是否已有回测在运行
        with backtest_lock:
            if backtest_status['is_running']:
                return jsonify({
                    'success': False,
                    'message': '已有回测任务正在运行，请等待完成后再试'
                }), 400
        
        data = request.get_json()
        
        start_date = str(data.get('start_date', '')).strip()
        end_date = str(data.get('end_date', '')).strip()
        symbols = data.get('symbols', [])  # 标的列表（可选）
        initial_capital = float(data.get('initial_capital', 100000))
        
        if not start_date or not end_date:
            return jsonify({
                'success': False,
                'message': '缺少必要参数：start_date 或 end_date'
            }), 400
        
        logger.info(f"启动层级策略回测: {start_date} ~ {end_date}, 标的: {symbols if symbols else '全部'}")
        
        # 在后台线程中执行层级策略回测
        thread = threading.Thread(
            target=_run_hierarchical_backtest_async,
            args=(start_date, end_date, symbols, initial_capital),
            daemon=True
        )
        thread.start()
        
        return jsonify({
            'success': True,
            'message': '层级策略回测任务已启动，请通过状态接口查询进度',
            'async': True
        })
        
    except Exception as e:
        logger.error(f"启动层级策略回测失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


def _run_hierarchical_backtest_async(start_date, end_date, symbols, initial_capital):
    """异步执行层级策略回测"""
    global backtest_status, backtest_lock
    
    try:
        with backtest_lock:
            backtest_status['is_running'] = True
            backtest_status['progress'] = 0
            backtest_status['message'] = '正在初始化层级策略回测...'
            backtest_status['error'] = None
            backtest_status['result'] = None
            backtest_status['start_time'] = datetime.now()
        
        logger.info(f"开始异步层级策略回测: {start_date} ~ {end_date}")
        
        # 导入层级回测器
        import sys
        module8_path = Path(__file__).parent.parent / 'module8_surge_predictor'
        sys.path.insert(0, str(module8_path))
        
        from backend.backtest.hierarchical_backtester import HierarchicalBacktester
        
        # 加载层级策略配置
        hierarchical_config_path = Path(__file__).parent.parent.parent / 'configs' / 'trend_strategy_config.yaml'
        hierarchical_config = {'initial_capital': initial_capital}
        if hierarchical_config_path.exists():
            with open(hierarchical_config_path, 'r', encoding='utf-8') as f:
                hierarchical_config.update(yaml.safe_load(f))
        
        # 创建回测器
        backtester = HierarchicalBacktester(hierarchical_config)
        
        def progress_callback(progress, message):
            with backtest_lock:
                backtest_status['progress'] = progress
                backtest_status['message'] = message
        
        progress_callback(10, '正在获取价格数据...')
        
        # 获取价格数据
        price_data = _fetch_price_data_for_backtest(start_date, end_date, symbols)
        
        if not price_data:
            raise ValueError("未能获取到价格数据")
        
        progress_callback(30, f'已获取 {len(price_data)} 个标的的价格数据，开始回测...')
        
        # 运行回测
        result = backtester.run(price_data)
        
        progress_callback(90, '正在生成回测报告...')
        
        # 保存结果
        with backtest_lock:
            backtest_status['progress'] = 100
            backtest_status['message'] = '层级策略回测完成'
            backtest_status['result'] = {
                'success': True,
                'stats': result.get('metrics', {}),
                'trades_count': len(result.get('trades', [])),
                'strategy': 'hierarchical'
            }
            backtest_status['is_running'] = False
        
        logger.info(f"层级策略回测完成")
        
    except Exception as e:
        logger.error(f"层级策略回测失败: {e}")
        import traceback
        traceback.print_exc()
        with backtest_lock:
            backtest_status['is_running'] = False
            backtest_status['error'] = str(e)
            backtest_status['message'] = f'回测失败: {str(e)}'
            backtest_status['progress'] = 0


def _fetch_price_data_for_backtest(start_date, end_date, symbols=None):
    """获取回测所需的价格数据"""
    import pandas as pd
    
    try:
        conn = db_manager.conn
        
        # 如果未指定标的，获取所有订阅的标的
        if not symbols:
            symbols = db_manager.get_subscribed_symbols()
        
        if not symbols:
            logger.warning("没有可用的标的")
            return {}
        
        price_data = {}
        
        for symbol in symbols:
            try:
                query = """
                    SELECT push_time as timestamp, latest_price as close, 
                           latest_price as open, latest_price as high, latest_price as low,
                           turnover_volume as volume
                    FROM market_data
                    WHERE level2_symbol = %s
                      AND level3_type = 'L1'
                      AND level1_date >= %s
                      AND level1_date <= %s
                      AND latest_price > 0
                    ORDER BY push_time ASC
                """
                
                df = pd.read_sql(query, conn, params=(symbol, start_date, end_date))
                
                if not df.empty and len(df) > 100:  # 至少需要100条数据
                    df['timestamp'] = pd.to_datetime(df['timestamp'])
                    df.set_index('timestamp', inplace=True)
                    price_data[symbol] = df
                    
            except Exception as e:
                logger.warning(f"获取 {symbol} 价格数据失败: {e}")
                continue
        
        logger.info(f"成功获取 {len(price_data)} 个标的的价格数据")
        return price_data
        
    except Exception as e:
        logger.error(f"获取价格数据失败: {e}")
        return {}


# ========== 历史回测 API（新增） ==========

@app.route('/api/backtest/data-stats', methods=['GET'])
def get_backtest_data_stats():
    """获取历史信号数据统计信息"""
    try:
        conn = db_manager.conn
        cursor = conn.cursor()
        
        # 查询总体统计
        cursor.execute("""
            SELECT 
                COUNT(*) as total,
                COUNT(DISTINCT symbol) as symbols,
                MIN(timestamp) as min_time,
                MAX(timestamp) as max_time,
                AVG(composite_score) as avg_score,
                COUNT(CASE WHEN signal_type = 'BUY' THEN 1 END) as buy_signals,
                COUNT(CASE WHEN signal_type = 'SELL' THEN 1 END) as sell_signals
            FROM surge_predictions
        """)
        
        row = cursor.fetchone()
        
        if row and row[0] > 0:
            total, symbols_count, min_time, max_time, avg_score, buy_signals, sell_signals = row
            
            stats = {
                'total_signals': total,
                'symbols_count': symbols_count,
                'date_range': {
                    'min': str(min_time.date()) if min_time else None,
                    'max': str(max_time.date()) if max_time else None
                },
                'avg_score': round(float(avg_score), 2) if avg_score else None,
                'buy_signals': buy_signals,
                'sell_signals': sell_signals,
                'available_for_backtest': total > 0
            }
            
            return jsonify({
                'success': True,
                'stats': stats
            })
        else:
            return jsonify({
                'success': True,
                'stats': {
                    'total_signals': 0,
                    'symbols_count': 0,
                    'date_range': {'min': None, 'max': None},
                    'avg_score': None,
                    'buy_signals': 0,
                    'sell_signals': 0,
                    'available_for_backtest': False,
                    'message': '数据库中没有历史信号数据。请运行批量处理脚本生成历史信号。'
                }
            })
    
    except Exception as e:
        logger.error(f"获取数据统计失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/backtest/symbols-by-date', methods=['GET'])
def get_symbols_by_date():
    """根据日期获取该日期内的标的列表"""
    try:
        date = request.args.get('date')
        if not date:
            return jsonify({
                'success': False,
                'message': '缺少date参数'
            }), 400
        
        # 验证日期格式
        try:
            from datetime import datetime
            datetime.strptime(date, '%Y-%m-%d')
        except ValueError:
            return jsonify({
                'success': False,
                'message': '日期格式错误，应为 YYYY-MM-DD'
            }), 400
        
        conn = db_manager.conn
        cursor = conn.cursor()
        
        # 查询该日期内的标的列表
        start_datetime = f"{date} 00:00:00"
        end_datetime = f"{date} 23:59:59"
        
        cursor.execute("""
            SELECT 
                symbol,
                COUNT(*) as signal_count,
                COUNT(CASE WHEN signal_type = 'BUY' THEN 1 END) as buy_count,
                COUNT(CASE WHEN signal_type = 'SELL' THEN 1 END) as sell_count,
                MAX(composite_score) as max_score,
                AVG(composite_score) as avg_score
            FROM surge_predictions
            WHERE timestamp >= %s
              AND timestamp < %s
            GROUP BY symbol
            ORDER BY signal_count DESC, max_score DESC
        """, (start_datetime, end_datetime))
        
        rows = cursor.fetchall()
        cursor.close()
        
        symbols = []
        for row in rows:
            symbol, signal_count, buy_count, sell_count, max_score, avg_score = row
            symbols.append({
                'symbol': symbol,
                'signal_count': signal_count,
                'buy_count': buy_count,
                'sell_count': sell_count,
                'max_score': float(max_score) if max_score else 0,
                'avg_score': round(float(avg_score), 2) if avg_score else 0,
                'has_signals': signal_count > 0
            })
        
        return jsonify({
            'success': True,
            'date': date,
            'symbols': symbols,
            'count': len(symbols)
        })
    
    except Exception as e:
        logger.error(f"获取标的列表失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/backtest/run-single', methods=['POST'])
def run_single_symbol_backtest():
    """单日单标的回测（支持权重参数，用于权重优化）"""
    try:
        data = request.get_json()
        date = data.get('date')
        symbol = data.get('symbol')
        min_score = float(data.get('min_score', 70))
        weights = data.get('weights')  # 权重配置（可选）
        
        if not date or not symbol:
            return jsonify({
                'success': False,
                'message': '缺少必要参数：date 或 symbol'
            }), 400
        
        # 验证日期格式
        try:
            from datetime import datetime
            datetime.strptime(date, '%Y-%m-%d')
        except ValueError:
            return jsonify({
                'success': False,
                'message': '日期格式错误，应为 YYYY-MM-DD'
            }), 400
            
        # 如果提供了权重，请求Module8重新生成信号
        if weights:
            try:
                import requests
                module8_url = config.get('module8_integration', {}).get('module8_url', 'http://localhost:8008')
                logger.info(f"请求Module8使用新权重重新生成信号: {date} {symbol}")
                
                resp = requests.post(
                    f"{module8_url}/api/generate-signals",
                    json={
                        'date': date,
                        'symbols': [symbol],
                        'weights': weights
                    },
                    timeout=300  # 5分钟超时
                )
                
                if resp.status_code == 200:
                    result = resp.json()
                    logger.info(f"Module8生成信号成功: 生成 {result.get('count', 0)} 条")
                else:
                    logger.warning(f"Module8生成信号失败: {resp.status_code} - {resp.text}")
                    # 即使生成失败，也尝试继续回测（可能使用旧信号）
            except Exception as e:
                logger.error(f"调用Module8生成信号异常: {e}")
        
        # 执行单日单标的的回测
        if historical_backtester is None:
            return jsonify({
                'success': False,
                'message': '回测引擎未初始化'
            }), 500
        
        # 直接同步执行回测（不异步）
        result = historical_backtester.run_backtest(
            start_date=date,
            end_date=date,
            min_score=min_score,
            signal_type=None,
            max_positions=5,
            symbol=symbol,
            progress_callback=None
        )
        
        # 提取统计信息
        stats = result.get('stats', {})
        
        return jsonify({
            'success': True,
            'date': date,
            'symbol': symbol,
            'stats': {
                'total_trades': stats.get('total_trades', 0),
                'win_rate': stats.get('win_rate', 0),
                'total_return_pct': stats.get('total_return_pct', 0),
                'sharpe_ratio': stats.get('sharpe_ratio', 0),
                'max_drawdown_pct': stats.get('max_drawdown_pct', 0),
                'total_pnl': stats.get('total_pnl', 0),
                'avg_pnl': stats.get('avg_pnl', 0)
            }
        })
        
    except Exception as e:
        logger.error(f"单日单标的回测失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/backtest/generate-signals', methods=['POST'])
def generate_signals_for_symbol():
    """调用Module8生成单日单标的的信号"""
    try:
        data = request.get_json()
        date = data.get('date')
        symbol = data.get('symbol')
        
        if not date or not symbol:
            return jsonify({
                'success': False,
                'message': '缺少date或symbol参数'
            }), 400
        
        # 验证日期格式
        try:
            from datetime import datetime
            datetime.strptime(date, '%Y-%m-%d')
        except ValueError:
            return jsonify({
                'success': False,
                'message': '日期格式错误，应为 YYYY-MM-DD'
            }), 400
        
        # 调用Module8生成信号
        import requests
        module8_url = config.get('module8_integration', {}).get('module8_url', 'http://localhost:8008')
        
        try:
            # 调用Module8的生成历史信号接口（如果存在）
            # 或者直接调用generate_historical_signals.py的逻辑
            response = requests.post(
                f"{module8_url}/api/generate-signals",
                json={
                    'date': date,
                    'symbols': [symbol]
                },
                timeout=300  # 5分钟超时
            )
            
            if response.status_code == 200:
                result = response.json()
                return jsonify({
                    'success': True,
                    'message': f'已为 {symbol} 生成 {date} 的信号',
                    'generated_count': result.get('count', 0)
                })
            else:
                # 如果Module8没有这个API，使用本地方法生成
                logger.warning(f"Module8 API不可用，使用本地方法生成信号")
                return _generate_signals_locally(date, symbol)
        
        except requests.exceptions.RequestException as e:
            logger.warning(f"调用Module8失败: {e}，使用本地方法生成信号")
            return _generate_signals_locally(date, symbol)
    
    except Exception as e:
        logger.error(f"生成信号失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


def _generate_signals_locally(date, symbol):
    """本地生成信号（调用Module8的生成逻辑）"""
    try:
        import sys
        from pathlib import Path
        
        # 导入Module8的生成函数
        module8_path = Path(__file__).parent.parent / 'module8_surge_predictor'
        if not module8_path.exists():
            return jsonify({
                'success': False,
                'message': 'Module8路径不存在'
            }), 500
        
        sys.path.insert(0, str(module8_path))
        
        from generate_historical_signals import generate_signals_for_date, save_predictions_batch
        from backend.db_manager import DatabaseManager as Module8DBManager
        from backend.model.predictor import RealtimePredictor
        from backend.model.lstm_attention import SurgePredictor
        from backend.data.feature_builder import FeatureBuilder
        from backend.score_calculator import ScoreCalculator
        from datetime import datetime as dt, time as dt_time
        
        # 初始化Module8组件
        module8_db = Module8DBManager()
        # module8_config = config.get('module8_integration', {})  # 暂时不需要
        
        # 加载模型
        model_path = module8_path / 'models' / 'surge_predictor_best.pth'
        if not model_path.exists():
            return jsonify({
                'success': False,
                'message': 'Module8模型文件不存在'
            }), 500
        
        predictor = RealtimePredictor.load_from_checkpoint(
            str(model_path),
            SurgePredictor,
            device='cpu'
        )
        
        # 配置因子列表
        factor_names = [
            'InstantReturn', 'Acceleration', 'PriceBreakout',
            'BigOrderInflow', 'VolumeConcentration', 'VPDivergence',
            'OrderEatingSpeed', 'OrderWallStability', 'BigOrderWithdraw',
            'FollowStrength', 'ChaseRisk', 'PulseIntensity',
            'ExhaustionCounter', 'VWAP', 'BigOrderRatio',
            'VolumeImpulse', 'RSI14', 'Momentum'
        ]
        
        feature_builder = FeatureBuilder(
            db_manager=module8_db,
            factor_names=factor_names,
            seq_length=30
        )
        
        score_calculator = ScoreCalculator()
        
        # 生成信号
        target_date = dt.strptime(date, '%Y-%m-%d').date()
        symbols = [(symbol, 30)]  # (symbol, min_factor_count)
        
        predictions = generate_signals_for_date(
            target_date,
            symbols,
            predictor,
            feature_builder,
            score_calculator,
            module8_db
        )
        
        # 保存信号
        if predictions:
            saved_count = save_predictions_batch(predictions, module8_db)
            return jsonify({
                'success': True,
                'message': f'已为 {symbol} 生成 {date} 的信号',
                'generated_count': saved_count
            })
        else:
            return jsonify({
                'success': False,
                'message': f'未能为 {symbol} 生成 {date} 的信号（可能缺少因子数据）'
            })
    
    except Exception as e:
        logger.error(f"本地生成信号失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': f'生成信号失败: {str(e)}'
        }), 500


def _update_backtest_progress(progress, message):
    """更新回测进度的回调函数"""
    global backtest_status, backtest_lock
    try:
        with backtest_lock:
            backtest_status['progress'] = progress
            backtest_status['message'] = message
        logger.debug(f"回测进度更新: {progress}% - {message}")
    except Exception as e:
        logger.error(f"更新回测进度失败: {e}")
        import traceback
        traceback.print_exc()


def _run_backtest_async(start_date, end_date, min_score, signal_type, max_positions, symbol=None):
    """异步执行回测的后台函数"""
    global backtest_status, backtest_lock
    
    try:
        with backtest_lock:
            backtest_status['is_running'] = True
            backtest_status['progress'] = 0
            backtest_status['message'] = '正在初始化回测...'
            backtest_status['error'] = None
            backtest_status['result'] = None
            backtest_status['start_time'] = datetime.now()
        
        logger.info(f"开始异步回测: {start_date} ~ {end_date}" + (f", 标的: {symbol}" if symbol else ""))
        
        # 确保进度回调函数可用
        if historical_backtester is None:
            raise ValueError("historical_backtester 未初始化")
        
        logger.info(f"准备调用 run_backtest，progress_callback={_update_backtest_progress}")
        
        # 运行回测（带进度回调）
        result = historical_backtester.run_backtest(
            start_date=start_date,
            end_date=end_date,
            min_score=min_score,
            signal_type=signal_type,
            max_positions=max_positions,
            symbol=symbol,  # 传入symbol参数
            progress_callback=_update_backtest_progress
        )
        
        logger.info(f"run_backtest 返回结果: success={result.get('success')}")
        
        # 检查回测结果
        if not result.get('success', False):
            # 回测失败，更新状态
            error_msg = result.get('message', '回测失败，未知错误')
            logger.error(f"回测失败: {error_msg}")
            with backtest_lock:
                backtest_status['is_running'] = False
                backtest_status['error'] = error_msg
                backtest_status['message'] = f'回测失败: {error_msg[:100]}'  # 限制长度
                backtest_status['result'] = result
                backtest_status['progress'] = 0
                if result.get('session_id'):
                    backtest_status['session_id'] = result.get('session_id')
            return
        
        # 回测成功，更新状态
        with backtest_lock:
            backtest_status['progress'] = 100
            backtest_status['message'] = '回测完成'
            backtest_status['result'] = result
            backtest_status['is_running'] = False
            backtest_status['error'] = None
            if result.get('session_id'):
                backtest_status['session_id'] = result.get('session_id')
        
        logger.info(f"异步回测完成: session_id={result.get('session_id')}")
        
    except Exception as e:
        logger.error(f"异步回测失败: {e}")
        import traceback
        traceback.print_exc()
        with backtest_lock:
            backtest_status['is_running'] = False
            backtest_status['error'] = str(e)
            backtest_status['message'] = f'回测失败: {str(e)}'
            backtest_status['progress'] = 0


@app.route('/api/backtest/run', methods=['POST'])
def run_backtest():
    """执行历史回测（异步）"""
    global backtest_status, backtest_lock
    
    try:
        # 检查是否已有回测在运行
        with backtest_lock:
            if backtest_status['is_running']:
                return jsonify({
                    'success': False,
                    'message': '已有回测任务正在运行，请等待完成后再试'
                }), 400
        
        data = request.get_json()
        
        # 确保参数正确提取，避免被修改
        start_date = str(data.get('start_date', '')).strip()
        end_date = str(data.get('end_date', '')).strip()
        min_score = float(data.get('min_score', 70))
        signal_type = data.get('signal_type', None)
        max_positions = int(data.get('max_positions', 5))
        symbol = data.get('symbol', None)  # 新增：单标的回测
        
        # 调试日志：记录接收到的原始参数
        logger.info(f"收到回测请求 - 原始数据: {data}")
        logger.info(f"解析后的参数 - start_date: '{start_date}', end_date: '{end_date}', min_score: {min_score}, max_positions: {max_positions}, symbol: {symbol}")
        
        if not start_date or not end_date:
            return jsonify({
                'success': False,
                'message': '缺少必要参数：start_date 或 end_date'
            }), 400
        
        # 验证日期格式
        try:
            from datetime import datetime
            datetime.strptime(start_date, '%Y-%m-%d')
            datetime.strptime(end_date, '%Y-%m-%d')
        except ValueError as e:
            logger.error(f"日期格式错误: {e}")
            return jsonify({
                'success': False,
                'message': f'日期格式错误，应为 YYYY-MM-DD 格式: {e}'
            }), 400
        
        logger.info(f"启动异步回测: {start_date} ~ {end_date}" + (f", 标的: {symbol}" if symbol else ""))
        
        # 在后台线程中执行回测
        thread = threading.Thread(
            target=_run_backtest_async,
            args=(start_date, end_date, min_score, signal_type, max_positions, symbol),  # 传入symbol参数
            daemon=True
        )
        thread.start()
        
        # 立即返回，告知前端回测已启动
        return jsonify({
            'success': True,
            'message': '回测任务已启动，请通过状态接口查询进度',
            'async': True
        })
        
    except Exception as e:
        logger.error(f"启动回测失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/backtest/status', methods=['GET'])
def get_backtest_status():
    """获取回测状态"""
    global backtest_status, backtest_lock
    
    with backtest_lock:
        status = backtest_status.copy()
    
    return jsonify({
        'success': True,
        'data': status
    })


@app.route('/api/backtest/results')
def get_backtest_results():
    """获取回测结果列表"""
    try:
        conn = db_manager.conn
        
        query = """
            SELECT 
                session_id,
                session_name,
                start_time,
                end_time,
                initial_capital,
                final_capital,
                total_pnl,
                total_return_pct,
                total_trades,
                winning_trades,
                losing_trades,
                max_drawdown,
                sharpe_ratio,
                status,
                created_at
            FROM trading_sessions
            WHERE session_type = 'backtest'
            ORDER BY created_at DESC
            LIMIT 20
        """
        
        import pandas as pd
        df = pd.read_sql(query, conn)
        
        if df.empty:
            return jsonify({
                'success': True,
                'data': []
            })
        
        results = []
        for idx, row in df.iterrows():
            results.append({
                'session_id': row['session_id'],
                'session_name': row['session_name'],
                'start_time': row['start_time'].isoformat() if row['start_time'] else None,
                'end_time': row['end_time'].isoformat() if row['end_time'] else None,
                'initial_capital': float(row['initial_capital']) if row['initial_capital'] else 0,
                'final_capital': float(row['final_capital']) if row['final_capital'] else 0,
                'total_pnl': float(row['total_pnl']) if row['total_pnl'] else 0,
                'total_return_pct': float(row['total_return_pct']) if row['total_return_pct'] else 0,
                'total_trades': int(row['total_trades']) if row['total_trades'] else 0,
                'winning_trades': int(row['winning_trades']) if row['winning_trades'] else 0,
                'losing_trades': int(row['losing_trades']) if row['losing_trades'] else 0,
                'max_drawdown': float(row['max_drawdown']) if row['max_drawdown'] else 0,
                'sharpe_ratio': float(row['sharpe_ratio']) if row['sharpe_ratio'] else 0,
                'status': row['status'],
                'created_at': row['created_at'].isoformat() if row['created_at'] else None
            })
        
        return jsonify({
            'success': True,
            'data': results
        })
        
    except Exception as e:
        logger.error(f"获取回测结果失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/backtest/trades/<session_id>')
def get_backtest_trades(session_id):
    """获取回测交易的买卖点数据（用于K线图显示）"""
    try:
        conn = db_manager.conn
        cursor = conn.cursor()
        
        # 查询该回测会话的所有交易
        cursor.execute("""
            SELECT 
                symbol,
                order_side,
                price,
                created_at,
                pnl,
                pnl_pct,
                composite_score
            FROM trading_orders
            WHERE session_id = %s
              AND order_side IN ('buy', 'sell')
            ORDER BY created_at, symbol
        """, (session_id,))
        
        rows = cursor.fetchall()
        cursor.close()
        
        # 按标的分组整理数据
        trades_by_symbol = {}
        for row in rows:
            symbol, order_side, price, created_at, pnl, pnl_pct, composite_score = row
            if symbol not in trades_by_symbol:
                trades_by_symbol[symbol] = []
            
            trades_by_symbol[symbol].append({
                'action': order_side,
                'price': float(price) if price else 0,
                'time': created_at.isoformat() if created_at else None,
                'pnl': float(pnl) if pnl else 0,
                'pnl_pct': float(pnl_pct) if pnl_pct else 0,
                'score': float(composite_score) if composite_score else 0
            })
        
        # 即使没有交易数据也返回成功（空数据）
        return jsonify({
            'success': True,
            'data': trades_by_symbol,
            'session_id': session_id,
            'count': len(rows)
        })
        
    except Exception as e:
        logger.error(f"获取回测交易数据失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


def monitor_loop():
    """监控循环（支持Module8信号和自动交易）"""
    logger.info("信号监控循环启动")
    
    configured_source = config.get('signal_monitor', {}).get('source', 'local')
    update_interval = config.get('signal_monitor', {}).get('update_interval', 5)
    
    while is_monitoring:
        try:
            # 获取信号
            signals = []
            use_local_signals = configured_source != 'module8' or not signal_client

            if configured_source == 'module8' and signal_client:
                # 从Module8获取信号
                try:
                    min_score = config['signal_monitor'].get('min_composite_score', 70)
                    result = signal_client.get_realtime_signals(min_score=min_score, limit=20)
                    
                    if result.get('success'):
                        signals = result['signals']
                        for sig in signals:
                            sig.setdefault('source', 'module8')
                        logger.debug(f"从Module8获取到 {len(signals)} 个信号")
                        if not signals:
                            use_local_signals = True
                    else:
                        logger.warning(f"Module8信号获取失败，使用本地生成器")
                        use_local_signals = True
                except Exception as e:
                    logger.error(f"Module8调用异常: {e}")
                    use_local_signals = True
            
            if use_local_signals or not signals:
                # 使用本地信号生成器
                symbols = db_manager.get_subscribed_symbols()
                for symbol in symbols[:20]:
                    factor_data = db_manager.get_latest_factors(symbol, seconds=60)
                    if not factor_data.empty:
                        signal_info = signal_generator.generate_signal(factor_data)
                        signal_info['symbol'] = symbol
                        signal_info['source'] = 'local'
                        signals.append(signal_info)
            
            # 如果启用了自动交易，执行交易逻辑
            if auto_trading_enabled and config.get('auto_trading', {}).get('enabled', False):
                auto_buy_config = config['auto_trading'].get('auto_buy', {})
                auto_sell_config = config['auto_trading'].get('auto_sell', {})
                
                logger.debug(f"自动交易已启用，处理 {len(signals)} 个信号")
                
                for signal in signals:
                    symbol = signal.get('symbol')
                    if not symbol:
                        continue
                    
                    try:
                        # 获取最新价格
                        market_data = db_manager.get_latest_market_data(symbol, seconds=10)
                        if market_data.empty:
                            logger.debug(f"{symbol}: 无最新行情数据")
                            continue
                        latest_price = float(market_data.iloc[-1]['latest_price'])
                        
                        # 自动买入逻辑
                        if auto_buy_config.get('enabled', True):
                            if signal.get('source') == 'module8':
                                # Module8信号判断
                                score = signal.get('composite_score', 0)
                                confidence = signal.get('confidence', 0)
                                
                                if (signal.get('signal_type') == 'BUY' and
                                    score >= auto_buy_config.get('min_score', 80) and
                                    confidence >= auto_buy_config.get('min_confidence', 0.70)):
                                    
                                    logger.info(f"[自动交易] 买入信号触发: {symbol}, 得分={score:.2f}, 置信度={confidence:.2%}, 价格=¥{latest_price:.2f}")
                                    result = trading_engine.execute_buy(symbol, latest_price, signal)
                                    
                                    if result.get('success'):
                                        logger.info(f"[自动交易] ✓ 买入成功: {symbol}, 数量={result['trade']['quantity']}")
                                    else:
                                        logger.warning(f"[自动交易] ✗ 买入失败: {symbol}, 原因={result.get('message')}")
                                else:
                                    logger.debug(f"{symbol}: BUY信号未达标 (得分={score:.2f}, 置信度={confidence:.2%})")
                            else:
                                # 本地信号判断
                                strength = signal.get('strength', 0)
                                threshold = config['signal_monitor'].get('surge_threshold', 0.7)
                                
                                if signal.get('signal') == 'buy' and strength > threshold:
                                    logger.info(f"[自动交易] 买入信号触发 (本地): {symbol}, 强度={strength:.2f}, 价格=¥{latest_price:.2f}")
                                    result = trading_engine.execute_buy(symbol, latest_price, signal)
                                    
                                    if result.get('success'):
                                        logger.info(f"[自动交易] ✓ 买入成功: {symbol}")
                                    else:
                                        logger.warning(f"[自动交易] ✗ 买入失败: {symbol}")
                        
                        # 自动卖出逻辑
                        if auto_sell_config.get('enabled', True) and auto_sell_config.get('signal_triggered', True):
                            if signal.get('source') == 'module8':
                                # Module8信号判断
                                confidence = signal.get('confidence', 0)
                                sell_threshold = config['signal_monitor'].get('sell_threshold', 0.60)
                                
                                if (signal.get('signal_type') == 'SELL' and
                                    confidence >= sell_threshold):
                                    
                                    logger.info(f"[自动交易] 卖出信号触发: {symbol}, 置信度={confidence:.2%}, 价格=¥{latest_price:.2f}")
                                    result = trading_engine.execute_sell(symbol, latest_price, signal)
                                    
                                    if result.get('success'):
                                        pnl = result.get('pnl', 0)
                                        logger.info(f"[自动交易] ✓ 卖出成功: {symbol}, 盈亏=¥{pnl:.2f}")
                                    else:
                                        logger.warning(f"[自动交易] ✗ 卖出失败: {symbol}, 原因={result.get('message')}")
                            else:
                                # 本地信号判断
                                if signal.get('signal') == 'sell':
                                    logger.info(f"[自动交易] 卖出信号触发 (本地): {symbol}, 价格=¥{latest_price:.2f}")
                                    result = trading_engine.execute_sell(symbol, latest_price, signal)
                                    
                                    if result.get('success'):
                                        logger.info(f"[自动交易] ✓ 卖出成功: {symbol}")
                                    else:
                                        logger.warning(f"[自动交易] ✗ 卖出失败: {symbol}")
                    
                    except Exception as e:
                        logger.error(f"[自动交易] 处理 {symbol} 时出错: {e}")
                        import traceback
                        traceback.print_exc()
            
            # 更新持仓
            trading_engine.update_positions()
            
            # 检查风控
            trading_engine.check_risk_controls()
            
        except Exception as e:
            logger.error(f"监控循环异常: {e}")
            import traceback
            traceback.print_exc()
        
        # 休眠
        time.sleep(update_interval)
    
    logger.info("信号监控循环停止")


def scoring_monitor_loop():
    """Module8打分系统监控循环（后台线程）"""
    global scoring_status, is_scoring_monitoring
    
    if not signal_client or not config:
        logger.warning("打分监控未启动：signal_client 或 config 未初始化")
        return
    
    check_interval = config.get('module8_integration', {}).get('scoring_health_check_interval', 30)
    auto_restart = config.get('module8_integration', {}).get('auto_restart_on_failure', True)
    
    logger.info(f"打分系统监控循环启动，检查间隔: {check_interval}秒")
    
    while is_scoring_monitoring:
        try:
            # 执行健康检查
            health = signal_client.check_scoring_health()
            
            scoring_status['last_check_time'] = datetime.now().isoformat()
            scoring_status['active'] = health.get('scoring_active', False)
            
            if not health.get('healthy'):
                logger.warning(f"[打分监控] 健康检查失败: {health.get('message')}")
                scoring_status['last_error'] = health.get('message')
                
                # 如果 Module8 连接正常但打分未运行，尝试自动重启
                if auto_restart and health.get('module8_connected') and not health.get('scoring_active'):
                    logger.info("[打分监控] 尝试自动重启打分系统...")
                    result = signal_client.start_scoring()
                    
                    if result.get('success'):
                        logger.info("[打分监控] ✓ 打分系统已自动重启")
                        scoring_status['active'] = True
                        scoring_status['last_error'] = None
                    else:
                        logger.error(f"[打分监控] ✗ 自动重启失败: {result.get('message')}")
                        scoring_status['last_error'] = result.get('message')
            else:
                # 健康状态良好
                logger.debug(f"[打分监控] 打分系统运行正常")
                scoring_status['last_error'] = None
            
        except Exception as e:
            logger.error(f"[打分监控] 监控循环异常: {e}")
            scoring_status['last_error'] = str(e)
            import traceback
            traceback.print_exc()
        
        # 休眠
        time.sleep(check_interval)
    
    logger.info("打分系统监控循环停止")


def start_scoring_monitor():
    """启动打分监控线程"""
    global scoring_monitor_thread, is_scoring_monitoring
    
    if is_scoring_monitoring:
        logger.warning("打分监控已在运行")
        return
    
    is_scoring_monitoring = True
    scoring_monitor_thread = threading.Thread(target=scoring_monitor_loop, daemon=True)
    scoring_monitor_thread.start()
    logger.info("✓ 打分监控线程已启动")


def stop_scoring_monitor():
    """停止打分监控线程"""
    global is_scoring_monitoring
    
    is_scoring_monitoring = False
    logger.info("打分监控线程已停止")


# ==================== 因子配比调优回测 API ====================

# 因子调优引擎（全局变量）
factor_tuning_backtester = None

def get_factor_tuning_backtester():
    """获取或初始化因子调优回测引擎"""
    global factor_tuning_backtester
    if factor_tuning_backtester is None:
        from backend.factor_tuning_backtester import FactorTuningBacktester
        factor_tuning_backtester = FactorTuningBacktester(db_manager, config)
    return factor_tuning_backtester


@app.route('/api/factor-tuning/available-dates')
def api_factor_tuning_dates():
    """获取有因子数据的可用日期"""
    try:
        symbol = request.args.get('symbol', None)
        backtester = get_factor_tuning_backtester()
        dates = backtester.get_available_dates(symbol)
        return jsonify({
            'success': True,
            'dates': dates,
            'count': len(dates)
        })
    except Exception as e:
        logger.error(f"获取可用日期失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/factor-tuning/available-symbols')
def api_factor_tuning_symbols():
    """获取指定日期有因子数据的标的列表"""
    try:
        date = request.args.get('date')
        if not date:
            return jsonify({'success': False, 'message': '缺少日期参数'}), 400
        
        backtester = get_factor_tuning_backtester()
        symbols = backtester.get_available_symbols(date)
        return jsonify({
            'success': True,
            'symbols': symbols,
            'count': len(symbols)
        })
    except Exception as e:
        logger.error(f"获取标的列表失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/factor-tuning/factor-list')
def api_factor_tuning_factor_list():
    """获取可调优的因子列表"""
    try:
        from backend.factor_tuning_backtester import TUNABLE_FACTORS, DEFAULT_FACTOR_WEIGHTS, FACTOR_GROUPS
        
        factors = []
        for f in TUNABLE_FACTORS:
            group = 'other'
            for g_name, g_factors in FACTOR_GROUPS.items():
                if f in g_factors:
                    group = g_name
                    break
            
            factors.append({
                'name': f,
                'default_weight': DEFAULT_FACTOR_WEIGHTS.get(f, 0.05),
                'group': group
            })
        
        return jsonify({
            'success': True,
            'factors': factors,
            'groups': FACTOR_GROUPS,
            'count': len(factors)
        })
    except Exception as e:
        logger.error(f"获取因子列表失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


# 因子调优状态
factor_tuning_status = {
    'is_running': False,
    'progress': 0,
    'message': '',
    'result': None,
    'error': None
}
factor_tuning_lock = threading.Lock()


@app.route('/api/factor-tuning/optimize', methods=['POST'])
def api_factor_tuning_optimize():
    """执行因子配比优化"""
    global factor_tuning_status
    
    try:
        with factor_tuning_lock:
            if factor_tuning_status['is_running']:
                return jsonify({
                    'success': False,
                    'message': '已有优化任务在运行'
                }), 400
        
        data = request.get_json()
        symbol = data.get('symbol')
        date = data.get('date')
        method = data.get('method', 'grid')  # 'grid' 或 'random'
        iterations = int(data.get('iterations', 30))
        buy_threshold = float(data.get('buy_threshold', 70))
        sell_threshold = float(data.get('sell_threshold', 50))
        
        if not symbol or not date:
            return jsonify({'success': False, 'message': '缺少必要参数'}), 400
        
        logger.info(f"启动因子配比优化: {symbol} @ {date}, 方法={method}, 迭代={iterations}")
        
        # 在后台线程执行
        thread = threading.Thread(
            target=_run_factor_tuning_async,
            args=(symbol, date, method, iterations, buy_threshold, sell_threshold),
            daemon=True
        )
        thread.start()
        
        return jsonify({
            'success': True,
            'message': '优化任务已启动',
            'async': True
        })
        
    except Exception as e:
        logger.error(f"启动因子优化失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


def _run_factor_tuning_async(symbol, date, method, iterations, buy_threshold, sell_threshold):
    """异步执行因子优化"""
    global factor_tuning_status
    
    def progress_callback(progress, message, result):
        with factor_tuning_lock:
            factor_tuning_status['progress'] = progress
            factor_tuning_status['message'] = message
            if result:
                factor_tuning_status['result'] = result
    
    try:
        with factor_tuning_lock:
            factor_tuning_status = {
                'is_running': True,
                'progress': 0,
                'message': '正在初始化...',
                'result': None,
                'error': None
            }
        
        backtester = get_factor_tuning_backtester()
        backtester.buy_threshold = buy_threshold
        backtester.sell_threshold = sell_threshold
        
        result = backtester.optimize_weights(
            symbol=symbol,
            date=date,
            method=method,
            iterations=iterations,
            progress_callback=progress_callback
        )
        
        with factor_tuning_lock:
            factor_tuning_status['is_running'] = False
            factor_tuning_status['progress'] = 100
            factor_tuning_status['message'] = '优化完成'
            factor_tuning_status['result'] = result
            
            if not result.get('success'):
                factor_tuning_status['error'] = result.get('message', '优化失败')
        
    except Exception as e:
        logger.error(f"因子优化异常: {e}")
        import traceback
        traceback.print_exc()
        
        with factor_tuning_lock:
            factor_tuning_status['is_running'] = False
            factor_tuning_status['error'] = str(e)


@app.route('/api/factor-tuning/status')
def api_factor_tuning_status():
    """获取因子优化状态"""
    global factor_tuning_status
    
    with factor_tuning_lock:
        status = factor_tuning_status.copy()
    
    # 简化结果数据（避免过大）
    if status.get('result'):
        result = status['result']
        status['result'] = {
            'success': result.get('success'),
            'symbol': result.get('symbol'),
            'date': result.get('date'),
            'best_score': result.get('best_score'),
            'baseline_score': result.get('baseline_score'),
            'improvement': result.get('improvement'),
            'best_weights': result.get('best_weights'),
            'best_stats': result.get('best_stats'),
            'available_factors': result.get('available_factors'),
            'iterations': result.get('iterations')
        }
    
    return jsonify({
        'success': True,
        'data': status
    })


@app.route('/api/factor-tuning/apply', methods=['POST'])
def api_factor_tuning_apply():
    """应用优化后的权重生成信号"""
    try:
        data = request.get_json()
        symbol = data.get('symbol')
        date = data.get('date')
        weights = data.get('weights')
        
        if not symbol or not date or not weights:
            return jsonify({'success': False, 'message': '缺少必要参数'}), 400
        
        backtester = get_factor_tuning_backtester()
        result = backtester.apply_optimized_weights(symbol, date, weights)
        
        return jsonify(result)
        
    except Exception as e:
        logger.error(f"应用优化权重失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/factor-tuning/save-config', methods=['POST'])
def api_factor_tuning_save_config():
    """保存优化后的配置"""
    try:
        data = request.get_json()
        symbol = data.get('symbol')
        date = data.get('date')
        weights = data.get('weights')
        stats = data.get('stats', {})
        
        if not symbol or not date or not weights:
            return jsonify({'success': False, 'message': '缺少必要参数'}), 400
        
        backtester = get_factor_tuning_backtester()
        filepath = backtester.save_optimized_config(symbol, date, weights, stats)
        
        return jsonify({
            'success': True,
            'message': '配置已保存',
            'filepath': filepath
        })
        
    except Exception as e:
        logger.error(f"保存配置失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/factor-tuning/global-best')
def api_factor_tuning_global_best():
    """获取全局最佳配置"""
    try:
        backtester = get_factor_tuning_backtester()
        global_best = backtester.get_global_best()
        return jsonify({
            'success': True,
            'data': global_best
        })
    except Exception as e:
        logger.error(f"获取全局最佳配置失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/factor-tuning/daily-best-list')
def api_factor_tuning_daily_best_list():
    """获取日期最佳配置列表"""
    try:
        backtester = get_factor_tuning_backtester()
        daily_list = backtester.get_daily_best_list()
        return jsonify({
            'success': True,
            'data': daily_list,
            'count': len(daily_list)
        })
    except Exception as e:
        logger.error(f"获取日期最佳列表失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/factor-tuning/reset-global', methods=['POST'])
def api_factor_tuning_reset_global():
    """重置全局最佳配置"""
    try:
        backtester = get_factor_tuning_backtester()
        result = backtester.reset_global_best()
        return jsonify({
            'success': True,
            'message': '全局配置已重置',
            'data': result
        })
    except Exception as e:
        logger.error(f"重置全局配置失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/factor-tuning/check-factors')
def api_factor_tuning_check_factors():
    """检查指定日期和标的的因子数据"""
    try:
        symbol = request.args.get('symbol')
        date = request.args.get('date')
        
        if not symbol or not date:
            return jsonify({'success': False, 'message': '缺少参数'}), 400
        
        backtester = get_factor_tuning_backtester()
        result = backtester.check_and_calculate_factors(symbol, date, None)
        
        return jsonify(result)
        
    except Exception as e:
        logger.error(f"检查因子数据失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


# ==================== 多标的轮动交易 API ====================

# 全局变量
rotation_simulator = None
rotation_status = {
    'mode': 'idle',  # 'idle', 'backtest', 'realtime'
    'is_running': False,
    'position': None,
    'cash': 100000,
    'trades_count': 0,
    'last_update': None
}
rotation_lock = threading.Lock()


def get_rotation_simulator():
    """获取或初始化轮动模拟器"""
    global rotation_simulator
    if rotation_simulator is None:
        from backend.reverse_optimization_pipeline import RealtimeTradingSimulator
        rotation_simulator = RealtimeTradingSimulator(config['database'])
    return rotation_simulator


@app.route('/api/rotation/status')
def api_rotation_status():
    """获取轮动交易状态"""
    try:
        simulator = get_rotation_simulator()
        status = simulator.get_status()
        
        with rotation_lock:
            status.update({
                'global_mode': rotation_status['mode'],
                'global_is_running': rotation_status['is_running']
            })
        
        return jsonify({
            'success': True,
            'data': status
        })
    except Exception as e:
        logger.error(f"获取轮动状态失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/rotation/backtest', methods=['POST'])
def api_rotation_backtest():
    """执行轮动策略回测"""
    global rotation_status
    
    try:
        with rotation_lock:
            if rotation_status['is_running']:
                return jsonify({
                    'success': False,
                    'message': '已有任务在运行'
                }), 400
        
        data = request.get_json()
        date = data.get('date')
        max_symbols = int(data.get('max_symbols', 50))
        
        if not date:
            return jsonify({'success': False, 'message': '缺少日期参数'}), 400
        
        logger.info(f"启动轮动策略回测: {date}, 最大标的数: {max_symbols}")
        
        # 启动后台任务
        thread = threading.Thread(
            target=_run_rotation_backtest_async,
            args=(date, max_symbols),
            daemon=True
        )
        thread.start()
        
        return jsonify({
            'success': True,
            'message': '轮动回测已启动',
            'async': True
        })
        
    except Exception as e:
        logger.error(f"启动轮动回测失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


def _run_rotation_backtest_async(date, max_symbols):
    """异步执行轮动回测"""
    global rotation_status
    
    try:
        with rotation_lock:
            rotation_status['is_running'] = True
            rotation_status['mode'] = 'backtest'
        
        from backend.reverse_optimization_pipeline import RotationBacktester
        backtester = RotationBacktester(config['database'])
        
        result = backtester.backtest_date(date, max_symbols=max_symbols)
        
        with rotation_lock:
            rotation_status['is_running'] = False
            rotation_status['mode'] = 'idle'
            rotation_status['result'] = result
            
    except Exception as e:
        logger.error(f"轮动回测异常: {e}")
        import traceback
        traceback.print_exc()
        
        with rotation_lock:
            rotation_status['is_running'] = False
            rotation_status['mode'] = 'idle'
            rotation_status['error'] = str(e)


@app.route('/api/rotation/backtest-all', methods=['POST'])
def api_rotation_backtest_all():
    """回测所有可用日期的轮动策略"""
    global rotation_status
    
    try:
        with rotation_lock:
            if rotation_status['is_running']:
                return jsonify({
                    'success': False,
                    'message': '已有任务在运行'
                }), 400
        
        logger.info("启动全日期轮动策略回测")
        
        thread = threading.Thread(
            target=_run_rotation_backtest_all_async,
            daemon=True
        )
        thread.start()
        
        return jsonify({
            'success': True,
            'message': '全日期轮动回测已启动',
            'async': True
        })
        
    except Exception as e:
        logger.error(f"启动全日期回测失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


def _run_rotation_backtest_all_async():
    """异步执行全日期轮动回测"""
    global rotation_status
    
    try:
        with rotation_lock:
            rotation_status['is_running'] = True
            rotation_status['mode'] = 'backtest'
        
        from backend.reverse_optimization_pipeline import RotationBacktester
        backtester = RotationBacktester(config['database'])
        
        results = backtester.backtest_all_dates()
        
        with rotation_lock:
            rotation_status['is_running'] = False
            rotation_status['mode'] = 'idle'
            rotation_status['results'] = results
            
    except Exception as e:
        logger.error(f"全日期轮动回测异常: {e}")
        with rotation_lock:
            rotation_status['is_running'] = False
            rotation_status['mode'] = 'idle'
            rotation_status['error'] = str(e)


@app.route('/api/rotation/realtime/start', methods=['POST'])
def api_rotation_realtime_start():
    """启动实时轮动交易模拟"""
    global rotation_status
    
    try:
        with rotation_lock:
            if rotation_status['is_running']:
                return jsonify({
                    'success': False,
                    'message': '已有任务在运行'
                }), 400
        
        data = request.get_json() or {}
        symbols = data.get('symbols', [])
        
        # 如果没有指定标的，获取订阅列表
        if not symbols:
            symbols = db_manager.get_subscribed_symbols()
        
        if not symbols:
            return jsonify({
                'success': False,
                'message': '没有可用的标的'
            }), 400
        
        simulator = get_rotation_simulator()
        simulator.initialize(symbols[:50])  # 最多50个标的
        
        with rotation_lock:
            rotation_status['is_running'] = True
            rotation_status['mode'] = 'realtime'
        
        logger.info(f"实时轮动交易模拟已启动，监控 {len(symbols[:50])} 个标的")
        
        return jsonify({
            'success': True,
            'message': f'实时轮动交易模拟已启动，监控 {len(symbols[:50])} 个标的'
        })
        
    except Exception as e:
        logger.error(f"启动实时轮动失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/rotation/realtime/stop', methods=['POST'])
def api_rotation_realtime_stop():
    """停止实时轮动交易模拟"""
    global rotation_status
    
    try:
        with rotation_lock:
            rotation_status['is_running'] = False
            rotation_status['mode'] = 'idle'
        
        logger.info("实时轮动交易模拟已停止")
        
        return jsonify({
            'success': True,
            'message': '实时轮动交易模拟已停止'
        })
        
    except Exception as e:
        logger.error(f"停止实时轮动失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/rotation/realtime/update', methods=['POST'])
def api_rotation_realtime_update():
    """处理实时数据更新（由外部数据源调用）"""
    global rotation_status
    
    try:
        with rotation_lock:
            if not rotation_status['is_running'] or rotation_status['mode'] != 'realtime':
                return jsonify({
                    'success': False,
                    'message': '实时轮动未运行'
                }), 400
        
        data = request.get_json()
        market_data = data.get('market_data', {})
        
        if not market_data:
            return jsonify({'success': False, 'message': '无市场数据'}), 400
        
        simulator = get_rotation_simulator()
        result = simulator.process_realtime_data(market_data)
        
        with rotation_lock:
            rotation_status['position'] = result.get('position')
            rotation_status['cash'] = result.get('cash', 100000)
            rotation_status['trades_count'] = result.get('total_trades', 0)
            rotation_status['last_update'] = datetime.now().isoformat()
        
        return jsonify({
            'success': True,
            'data': result
        })
        
    except Exception as e:
        logger.error(f"处理实时数据失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/rotation/trades')
def api_rotation_trades():
    """获取轮动交易记录"""
    try:
        simulator = get_rotation_simulator()
        
        if simulator.rotation_engine:
            trades = simulator.rotation_engine.trades
            summary = simulator.rotation_engine.get_summary()
        else:
            trades = []
            summary = {}
        
        return jsonify({
            'success': True,
            'trades': trades,
            'summary': summary
        })
        
    except Exception as e:
        logger.error(f"获取轮动交易记录失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/rotation/report')
def api_rotation_report():
    """获取轮动回测报告"""
    try:
        report_file = Path(__file__).parent.parent.parent / 'factor_configs' / 'rotation_backtest_report.csv'
        
        if not report_file.exists():
            return jsonify({
                'success': False,
                'message': '报告文件不存在'
            }), 404
        
        import csv
        
        with open(report_file, 'r', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        
        return jsonify({
            'success': True,
            'data': rows,
            'count': len(rows)
        })
        
    except Exception as e:
        logger.error(f"获取轮动报告失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/rotation/available-dates')
def api_rotation_available_dates():
    """获取可用于轮动回测的日期列表"""
    try:
        from backend.reverse_optimization_pipeline import RotationBacktester
        backtester = RotationBacktester(config['database'])
        
        conn = backtester._get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute('''
                    SELECT DISTINCT level1_date, COUNT(DISTINCT level2_symbol) as symbol_count
                    FROM market_data 
                    WHERE COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                    GROUP BY level1_date
                    HAVING COUNT(DISTINCT level2_symbol) >= 2
                    ORDER BY level1_date DESC
                ''')
                rows = cur.fetchall()
        finally:
            conn.close()
        
        dates = [{'date': str(row[0]), 'symbol_count': row[1]} for row in rows]
        
        return jsonify({
            'success': True,
            'dates': dates,
            'count': len(dates)
        })
        
    except Exception as e:
        logger.error(f"获取可用日期失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


# ==================== 自动调度器 API ====================

# 全局调度器
auto_scheduler = None


def get_auto_scheduler():
    """获取自动调度器实例"""
    global auto_scheduler
    if auto_scheduler is None:
        from backend.auto_scheduler import get_scheduler
        auto_scheduler = get_scheduler(config['database'])
    return auto_scheduler


@app.route('/api/scheduler/status')
def api_scheduler_status():
    """获取调度器状态"""
    try:
        scheduler = get_auto_scheduler()
        status = scheduler.get_status()
        return jsonify({
            'success': True,
            'data': status
        })
    except Exception as e:
        logger.error(f"获取调度器状态失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/scheduler/start', methods=['POST'])
def api_scheduler_start():
    """启动自动调度器"""
    try:
        scheduler = get_auto_scheduler()
        scheduler.start()
        return jsonify({
            'success': True,
            'message': '自动调度器已启动（9:20启动交易，15:05自动优化）'
        })
    except Exception as e:
        logger.error(f"启动调度器失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/scheduler/stop', methods=['POST'])
def api_scheduler_stop():
    """停止自动调度器"""
    try:
        scheduler = get_auto_scheduler()
        scheduler.stop()
        return jsonify({
            'success': True,
            'message': '自动调度器已停止'
        })
    except Exception as e:
        logger.error(f"停止调度器失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/scheduler/optimize', methods=['POST'])
def api_scheduler_manual_optimize():
    """手动运行一次状态机优化"""
    try:
        scheduler = get_auto_scheduler()
        result = scheduler.run_manual_optimization()
        return jsonify({
            'success': True,
            'data': result
        })
    except Exception as e:
        logger.error(f"手动优化失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/scheduler/time-analysis', methods=['POST'])
def api_scheduler_time_analysis():
    """运行时间段分析"""
    try:
        scheduler = get_auto_scheduler()
        data = request.get_json() or {}
        days = int(data.get('days', 30))
        
        results = scheduler.time_analyzer.analyze_historical_trades(days)
        
        return jsonify({
            'success': True,
            'data': results
        })
    except Exception as e:
        logger.error(f"时间段分析失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/scheduler/fused-data/<symbol>')
def api_scheduler_fused_data(symbol):
    """获取融合后的市场数据"""
    try:
        scheduler = get_auto_scheduler()
        data = scheduler.data_optimizer.get_fused_market_data(symbol)
        return jsonify({
            'success': True,
            'data': data
        })
    except Exception as e:
        logger.error(f"获取融合数据失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/scheduler/orderbook-signals/<symbol>')
def api_scheduler_orderbook_signals(symbol):
    """获取挂单信号"""
    try:
        scheduler = get_auto_scheduler()
        signals = scheduler.data_optimizer.order_analyzer.get_order_book_signals(symbol)
        score = scheduler.data_optimizer.order_analyzer.calculate_order_score(signals)
        
        return jsonify({
            'success': True,
            'data': {
                'signals': signals,
                'score': score
            }
        })
    except Exception as e:
        logger.error(f"获取挂单信号失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


# ==================== 全量回测优化 API ====================

REPORT_DIR = Path('D:/25CB1/reports/backtest_optimization')

@app.route('/api/full-optimization/run', methods=['POST'])
def api_full_optimization_run():
    """运行全量回测优化"""
    global backtest_status, backtest_lock
    
    try:
        with backtest_lock:
            if backtest_status['is_running']:
                return jsonify({
                    'success': False,
                    'message': '已有任务在运行'
                }), 400
        
        data = request.get_json() or {}
        max_days = data.get('max_days', None)
        
        logger.info(f"启动全量回测优化, max_days={max_days}")
        
        # 后台运行
        thread = threading.Thread(
            target=_run_full_optimization_async,
            args=(max_days,),
            daemon=True
        )
        thread.start()
        
        return jsonify({
            'success': True,
            'message': '全量回测优化已启动',
            'report_dir': str(REPORT_DIR)
        })
        
    except Exception as e:
        logger.error(f"启动全量优化失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


def _run_full_optimization_async(max_days):
    """异步执行全量优化"""
    global backtest_status, backtest_lock
    
    try:
        with backtest_lock:
            backtest_status['is_running'] = True
            backtest_status['message'] = '全量回测优化进行中...'
        
        from backend.full_backtest_optimizer import FullBacktestOptimizer
        
        optimizer = FullBacktestOptimizer(config['database'])
        result = optimizer.run_full_optimization(max_days=max_days)
        
        with backtest_lock:
            backtest_status['is_running'] = False
            backtest_status['message'] = '全量优化完成'
            backtest_status['result'] = result
            
    except Exception as e:
        logger.error(f"全量优化失败: {e}")
        import traceback
        traceback.print_exc()
        
        with backtest_lock:
            backtest_status['is_running'] = False
            backtest_status['error'] = str(e)


@app.route('/api/full-optimization/reports')
def api_full_optimization_reports():
    """获取优化报告列表"""
    try:
        if not REPORT_DIR.exists():
            return jsonify({
                'success': True,
                'reports': [],
                'report_dir': str(REPORT_DIR)
            })
        
        reports = []
        for f in sorted(REPORT_DIR.glob('*'), key=lambda x: x.stat().st_mtime, reverse=True):
            reports.append({
                'name': f.name,
                'path': str(f),
                'size': f.stat().st_size,
                'modified': datetime.fromtimestamp(f.stat().st_mtime).isoformat(),
                'type': f.suffix
            })
        
        return jsonify({
            'success': True,
            'reports': reports,
            'report_dir': str(REPORT_DIR)
        })
        
    except Exception as e:
        logger.error(f"获取报告列表失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/full-optimization/report/<filename>')
def api_full_optimization_report(filename):
    """获取指定报告内容"""
    try:
        filepath = REPORT_DIR / filename
        
        if not filepath.exists():
            return jsonify({'success': False, 'message': '文件不存在'}), 404
        
        # HTML文件直接返回
        if filepath.suffix == '.html':
            with open(filepath, 'r', encoding='utf-8') as f:
                return f.read(), 200, {'Content-Type': 'text/html; charset=utf-8'}
        
        # JSON文件
        if filepath.suffix == '.json':
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return jsonify({'success': True, 'data': data})
        
        # CSV文件
        if filepath.suffix == '.csv':
            import csv
            with open(filepath, 'r', encoding='utf-8-sig') as f:
                reader = csv.DictReader(f)
                rows = list(reader)
            return jsonify({'success': True, 'data': rows})
        
        # 其他文件
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read()
        return jsonify({'success': True, 'content': content})
        
    except Exception as e:
        logger.error(f"获取报告失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/full-optimization/latest-html')
def api_full_optimization_latest_html():
    """获取最新的HTML报告"""
    try:
        html_file = REPORT_DIR / 'optimization_report.html'
        
        if not html_file.exists():
            return '<h1>暂无报告</h1><p>请先运行全量回测优化</p>', 200, {'Content-Type': 'text/html; charset=utf-8'}
        
        with open(html_file, 'r', encoding='utf-8') as f:
            return f.read(), 200, {'Content-Type': 'text/html; charset=utf-8'}
            
    except Exception as e:
        return f'<h1>错误</h1><p>{str(e)}</p>', 500, {'Content-Type': 'text/html; charset=utf-8'}


# ==================== 多区间组合交易系统 API ====================

@app.route('/api/composite/backtest', methods=['POST'])
def api_composite_backtest():
    """多区间组合回测"""
    try:
        data = request.get_json() or {}
        mode = data.get('mode', 'quick')
        
        # 导入回测器
        from backend.composite_backtester import CompositeBacktester
        
        backtester = CompositeBacktester()
        dates = backtester.get_available_dates()
        
        if not dates:
            return jsonify({
                'success': False,
                'message': '无可用数据'
            })
        
        # 根据模式执行回测
        if mode == 'quick':
            # 快速模式：最近一天
            target_date = dates[-1]
            symbols = backtester.get_symbols_for_date(target_date)
            
            if not symbols:
                return jsonify({
                    'success': False,
                    'message': f'{target_date} 无标的数据'
                })
            
            result = backtester.backtest_single_day(
                target_date=target_date,
                symbols=symbols[:10],  # 限制标的数量
                initial_capital=100000.0
            )
        else:
            # 完整/优化模式
            result = backtester.backtest_date_range(
                start_date=dates[0] if mode == 'full' else dates[-5],
                end_date=dates[-1]
            )
        
        return jsonify({
            'success': True,
            'result': {
                'total_return': result.total_return,
                'win_rate': result.win_rate,
                'trade_count': result.trade_count,
                'max_drawdown': result.max_drawdown,
                'sharpe_ratio': result.sharpe_ratio,
                'profit_factor': result.profit_factor,
                'avg_hold_time': result.avg_hold_time
            },
            'mode': mode
        })
        
    except Exception as e:
        logger.error(f"多区间回测失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        })


@app.route('/api/composite/status')
def api_composite_status():
    """获取多区间组合系统状态"""
    try:
        # 返回区间配置信息
        intervals = [
            {'name': 'T1', 'duration': '10秒', 'sources': ['L2'], 'weight': 0.08},
            {'name': 'T2', 'duration': '30秒', 'sources': ['L2'], 'weight': 0.10},
            {'name': 'T3', 'duration': '1分钟', 'sources': ['L2', 'L10'], 'weight': 0.12},
            {'name': 'T4', 'duration': '3分钟', 'sources': ['L10'], 'weight': 0.12},
            {'name': 'T5', 'duration': '5分钟', 'sources': ['L10', 'L1'], 'weight': 0.12},
            {'name': 'T6', 'duration': '15分钟', 'sources': ['L1', 'L10'], 'weight': 0.12},
            {'name': 'T7', 'duration': '30分钟', 'sources': ['L1'], 'weight': 0.10},
            {'name': 'T8', 'duration': '1小时', 'sources': ['L1'], 'weight': 0.10},
            {'name': 'T9', 'duration': '1.5小时', 'sources': ['L1'], 'weight': 0.08},
            {'name': 'T10', 'duration': '2小时', 'sources': ['L1'], 'weight': 0.06},
        ]
        
        return jsonify({
            'success': True,
            'intervals': intervals,
            'factor_count': {
                'existing': 18,
                'new': 10,
                'total': 28
            }
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'message': str(e)
        })


@app.route('/api/composite/optimization-records')
def api_composite_optimization_records():
    """获取优化记录列表"""
    try:
        from backend.optimization_recorder import get_recorder
        
        recorder = get_recorder()
        records = recorder.get_all_records()
        current = recorder.current_params
        
        return jsonify({
            'success': True,
            'records': records,
            'current_params': current,
            'available_dates': recorder.get_available_dates()
        })
    except Exception as e:
        logger.error(f"获取优化记录失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        })


@app.route('/api/composite/optimization-record/<date>')
def api_composite_optimization_record_by_date(date):
    """获取指定日期的优化记录"""
    try:
        from backend.optimization_recorder import get_recorder
        
        recorder = get_recorder()
        params = recorder.get_params_for_date(date)
        iterations = recorder.get_iteration_logs(date)
        
        return jsonify({
            'success': True,
            'date': date,
            'params': params,
            'iterations': iterations
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': str(e)
        })


@app.route('/api/composite/run-full-backtest', methods=['POST'])
def api_composite_run_full_backtest():
    """运行全量回测"""
    try:
        from backend.composite_backtester import CompositeBacktester
        from backend.optimization_recorder import BacktestReporter
        
        backtester = CompositeBacktester()
        reporter = BacktestReporter()
        
        # 获取所有可用日期
        dates = backtester.get_available_dates()
        
        if not dates:
            return jsonify({
                'success': False,
                'message': '无可用数据'
            })
        
        logger.info(f"开始全量回测: {len(dates)} 天")
        
        # 遍历每一天
        for target_date in dates:
            symbols = backtester.get_symbols_for_date(target_date)
            
            if not symbols:
                continue
            
            result = backtester.backtest_single_day(
                target_date=target_date,
                symbols=symbols[:10],  # 限制标的数
                initial_capital=100000.0
            )
            
            reporter.add_daily_result(target_date, {
                'total_return': result.total_return,
                'win_rate': result.win_rate,
                'trade_count': result.trade_count,
                'max_drawdown': result.max_drawdown,
                'trades': [t.to_dict() for t in result.trades[:5]]
            })
        
        # 保存报告
        report_path = reporter.save_report()
        report = reporter.generate_report()
        
        return jsonify({
            'success': True,
            'report_path': report_path,
            'summary': report.get('summary', {}),
            'daily_count': len(report.get('daily_results', []))
        })
        
    except Exception as e:
        logger.error(f"全量回测失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        })


@app.route('/api/composite/backtest-reports')
def api_composite_backtest_reports():
    """获取回测报告列表"""
    try:
        from pathlib import Path
        
        report_dir = Path('D:/25CB1/reports/backtest/composite')
        reports = []
        
        if report_dir.exists():
            for f in sorted(report_dir.glob('*.json'), reverse=True):
                reports.append({
                    'filename': f.name,
                    'size': f.stat().st_size,
                    'modified': datetime.fromtimestamp(f.stat().st_mtime).isoformat()
                })
        
        return jsonify({
            'success': True,
            'reports': reports
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': str(e)
        })


@app.route('/api/composite/backtest-report/<filename>')
def api_composite_backtest_report(filename):
    """获取指定回测报告"""
    try:
        from pathlib import Path
        
        filepath = Path('D:/25CB1/reports/backtest/composite') / filename
        
        if not filepath.exists():
            return jsonify({'success': False, 'message': '文件不存在'})
        
        if filepath.suffix == '.html':
            with open(filepath, 'r', encoding='utf-8') as f:
                return f.read(), 200, {'Content-Type': 'text/html; charset=utf-8'}
        else:
            with open(filepath, 'r', encoding='utf-8') as f:
                return jsonify({
                    'success': True,
                    'report': json.load(f)
                })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': str(e)
        })


@app.route('/api/state-params/list')
def api_state_params_list():
    """获取所有状态机参数记录列表"""
    try:
        from pathlib import Path
        
        daily_dir = Path('D:/25CB1/reports/optimization/daily_params')
        full_file = Path('D:/25CB1/reports/optimization/full_params.json')
        
        records = []
        
        # 全量参数
        if full_file.exists():
            with open(full_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                records.append({
                    'type': 'full',
                    'date': data.get('optimized_at', '')[:10],
                    'score': data.get('best_score', 0),
                    'metrics': data.get('metrics', {}),
                    'filename': 'full_params.json'
                })
        
        # 日期参数
        if daily_dir.exists():
            for f in sorted(daily_dir.glob('*_params.json'), reverse=True):
                with open(f, 'r', encoding='utf-8') as file:
                    data = json.load(file)
                    records.append({
                        'type': 'daily',
                        'date': data.get('date', ''),
                        'score': data.get('best_score', 0),
                        'metrics': data.get('metrics', {}),
                        'filename': f.name
                    })
        
        return jsonify({
            'success': True,
            'records': records
        })
    except Exception as e:
        logger.error(f"获取参数列表失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        })


@app.route('/api/state-params/detail/<filename>')
def api_state_params_detail(filename):
    """获取指定参数文件详情"""
    try:
        from pathlib import Path
        
        if filename == 'full_params.json':
            filepath = Path('D:/25CB1/reports/optimization') / filename
        else:
            filepath = Path('D:/25CB1/reports/optimization/daily_params') / filename
        
        if not filepath.exists():
            return jsonify({'success': False, 'message': '文件不存在'})
        
        with open(filepath, 'r', encoding='utf-8') as f:
            return jsonify({
                'success': True,
                'data': json.load(f)
            })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': str(e)
        })


@app.route('/api/state-params/run-optimization', methods=['POST'])
def api_run_state_params_optimization():
    """运行状态机参数优化"""
    try:
        import subprocess
        
        # 运行优化脚本
        script_path = 'D:/25CB1/src/module6_trading/backend/param_grid_optimizer.py'
        
        result = subprocess.run(
            ['python', script_path],
            capture_output=True,
            text=True,
            timeout=300,
            cwd='D:/25CB1/src/module6_trading/backend'
        )
        
        return jsonify({
            'success': result.returncode == 0,
            'output': result.stdout[-2000:] if result.stdout else '',
            'error': result.stderr[-500:] if result.stderr else ''
        })
    except Exception as e:
        logger.error(f"运行优化失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        })


@app.route('/api/state-params/run-comparison', methods=['POST'])
def api_run_comparison():
    """运行参数对比回测"""
    try:
        import subprocess
        
        script_path = 'D:/25CB1/src/module6_trading/backend/compare_backtest.py'
        
        result = subprocess.run(
            ['python', script_path],
            capture_output=True,
            text=True,
            timeout=120,
            cwd='D:/25CB1/src/module6_trading/backend'
        )
        
        # 读取对比报告
        report_path = 'D:/25CB1/reports/optimization/comparison_report.json'
        report = {}
        if os.path.exists(report_path):
            with open(report_path, 'r', encoding='utf-8') as f:
                report = json.load(f)
        
        return jsonify({
            'success': result.returncode == 0,
            'output': result.stdout,
            'report': report
        })
    except Exception as e:
        return jsonify({
            'success': False,
            'message': str(e)
        })


# ==================== 状态机参数日期管理 API ====================

DAILY_PARAMS_DIR = REPORT_DIR / 'daily_params'

@app.route('/api/state-machine/available-dates')
def api_state_machine_dates():
    """获取所有可用的状态机参数日期"""
    try:
        from backend.full_backtest_optimizer import get_available_param_dates, load_daily_params
        
        dates = get_available_param_dates()
        
        # 加载每日概要信息
        date_info = []
        for date in dates:
            params = load_daily_params(date)
            if params:
                date_info.append({
                    'date': date,
                    'score': params.get('metrics', {}).get('score', 0),
                    'total_return': params.get('metrics', {}).get('total_return', 0),
                    'win_rate': params.get('metrics', {}).get('win_rate', 0),
                    'saved_at': params.get('saved_at', '')
                })
        
        return jsonify({
            'success': True,
            'dates': date_info,
            'total': len(date_info)
        })
        
    except Exception as e:
        logger.error(f"获取状态机日期失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/state-machine/params/<date>')
def api_state_machine_params(date):
    """获取指定日期的状态机参数"""
    try:
        from backend.full_backtest_optimizer import load_daily_params
        
        params = load_daily_params(date)
        
        if not params:
            return jsonify({
                'success': False,
                'message': f'未找到 {date} 的状态机参数'
            }), 404
        
        return jsonify({
            'success': True,
            'data': params
        })
        
    except Exception as e:
        logger.error(f"获取状态机参数失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/state-machine/params/latest')
def api_state_machine_params_latest():
    """获取最新的状态机参数"""
    try:
        from backend.full_backtest_optimizer import load_latest_params
        
        params = load_latest_params()
        
        if not params:
            return jsonify({
                'success': False,
                'message': '暂无状态机参数，请先运行全量优化'
            }), 404
        
        return jsonify({
            'success': True,
            'data': params
        })
        
    except Exception as e:
        logger.error(f"获取最新状态机参数失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


# 当前使用的状态机参数日期（全局变量）
current_state_machine_date = None

@app.route('/api/state-machine/current', methods=['GET'])
def api_state_machine_current_get():
    """获取当前使用的状态机参数日期"""
    global current_state_machine_date
    
    try:
        from backend.full_backtest_optimizer import load_daily_params, get_available_param_dates
        
        # 如果没设置，使用最新的
        if not current_state_machine_date:
            dates = get_available_param_dates()
            if dates:
                current_state_machine_date = dates[-1]
        
        params = None
        if current_state_machine_date:
            params = load_daily_params(current_state_machine_date)
        
        return jsonify({
            'success': True,
            'current_date': current_state_machine_date,
            'params_summary': {
                'score': params.get('metrics', {}).get('score', 0) if params else 0,
                'total_return': params.get('metrics', {}).get('total_return', 0) if params else 0,
                'win_rate': params.get('metrics', {}).get('win_rate', 0) if params else 0,
            } if params else None
        })
        
    except Exception as e:
        logger.error(f"获取当前状态机参数失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/state-machine/current', methods=['POST'])
def api_state_machine_current_set():
    """设置当前使用的状态机参数日期"""
    global current_state_machine_date
    
    try:
        data = request.get_json() or {}
        date = data.get('date')
        
        if not date:
            return jsonify({
                'success': False,
                'message': '请提供日期参数'
            }), 400
        
        from backend.full_backtest_optimizer import load_daily_params
        
        params = load_daily_params(date)
        if not params:
            return jsonify({
                'success': False,
                'message': f'未找到 {date} 的状态机参数'
            }), 404
        
        current_state_machine_date = date
        
        logger.info(f"切换状态机参数到: {date}")
        
        return jsonify({
            'success': True,
            'message': f'已切换到 {date} 的状态机参数',
            'current_date': date,
            'params_summary': {
                'score': params.get('metrics', {}).get('score', 0),
                'total_return': params.get('metrics', {}).get('total_return', 0),
                'win_rate': params.get('metrics', {}).get('win_rate', 0),
            }
        })
        
    except Exception as e:
        logger.error(f"设置状态机参数失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


# ==================== 实时状态机 API ====================

# 状态机运行状态
state_machine_running = False
state_machine_symbols = []  # 当日标的列表
state_machine_states = {}   # 每个标的的当前状态

@app.route('/api/realtime/today-symbols')
def api_realtime_today_symbols():
    """获取当日实时标的列表"""
    global state_machine_symbols
    
    try:
        conn = psycopg2.connect(**config['database'])
        today = datetime.now().strftime('%Y-%m-%d')
        
        # 获取当日有数据的标的
        df = pd.read_sql('''
            SELECT DISTINCT level2_symbol as symbol
            FROM market_data
            WHERE level1_date = %s
              AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
            ORDER BY symbol
        ''', conn, params=(today,))
        
        conn.close()
        
        if df.empty:
            # 如果今天没数据，取最近一天的数据
            conn = psycopg2.connect(**config['database'])
            df = pd.read_sql('''
                SELECT DISTINCT level2_symbol as symbol, level1_date
                FROM market_data
                WHERE COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                ORDER BY level1_date DESC, symbol
                LIMIT 100
            ''', conn)
            conn.close()
            
            if not df.empty:
                latest_date = df['level1_date'].iloc[0]
                df = df[df['level1_date'] == latest_date]
        
        symbols = []
        for _, row in df.iterrows():
            symbol = row['symbol']
            state_info = state_machine_states.get(symbol, {})
            symbols.append({
                'symbol': symbol,
                'state': state_info.get('state', 'WATCH'),
                'score': state_info.get('score', 0),
                'price': state_info.get('price', 0),
                'change_pct': state_info.get('change_pct', 0)
            })
        
        state_machine_symbols = [s['symbol'] for s in symbols]
        
        return jsonify({
            'success': True,
            'symbols': symbols,
            'count': len(symbols)
        })
        
    except Exception as e:
        logger.error(f"获取当日标的失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/realtime/symbol-states')
def api_realtime_symbol_states():
    """获取所有标的当前状态"""
    global state_machine_states
    
    try:
        states = []
        for symbol, info in state_machine_states.items():
            states.append({
                'symbol': symbol,
                'state': info.get('state', 'WATCH'),
                'score': info.get('score', 0),
                'price': info.get('price', 0),
                'change_pct': info.get('change_pct', 0),
                'updated_at': info.get('updated_at', '')
            })
        
        return jsonify({
            'success': True,
            'states': states
        })
        
    except Exception as e:
        logger.error(f"获取标的状态失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/realtime/state-machine/start', methods=['POST'])
def api_realtime_state_machine_start():
    """启动状态机监控"""
    global state_machine_running
    
    try:
        state_machine_running = True
        
        # 初始化标的状态
        _init_symbol_states()
        
        # 启动后台更新线程
        thread = threading.Thread(target=_state_machine_update_loop, daemon=True)
        thread.start()
        
        logger.info("状态机监控已启动")
        
        return jsonify({
            'success': True,
            'message': '状态机监控已启动'
        })
        
    except Exception as e:
        logger.error(f"启动状态机失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/realtime/state-machine/stop', methods=['POST'])
def api_realtime_state_machine_stop():
    """停止状态机监控"""
    global state_machine_running
    
    try:
        state_machine_running = False
        logger.info("状态机监控已停止")
        
        return jsonify({
            'success': True,
            'message': '状态机监控已停止'
        })
        
    except Exception as e:
        logger.error(f"停止状态机失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


def _init_symbol_states():
    """初始化标的状态"""
    global state_machine_states, state_machine_symbols
    
    try:
        conn = psycopg2.connect(**config['database'])
        
        # 获取最新数据
        today = datetime.now().strftime('%Y-%m-%d')
        
        df = pd.read_sql('''
            SELECT 
                level2_symbol as symbol,
                MAX(COALESCE(NULLIF(latest_price, 0), trade_price)) as price,
                MAX(change_rate) as change_pct
            FROM market_data
            WHERE level1_date = %s
              AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
            GROUP BY level2_symbol
        ''', conn, params=(today,))
        
        conn.close()
        
        for _, row in df.iterrows():
            symbol = row['symbol']
            state_machine_states[symbol] = {
                'state': 'WATCH',
                'score': 50,
                'price': float(row['price']) if row['price'] else 0,
                'change_pct': float(row['change_pct']) if row['change_pct'] else 0,
                'updated_at': datetime.now().isoformat()
            }
            
    except Exception as e:
        logger.error(f"初始化标的状态失败: {e}")


def _state_machine_update_loop():
    """状态机更新循环"""
    global state_machine_running, state_machine_states, current_state_machine_date
    
    while state_machine_running:
        try:
            # 获取当前状态机参数
            thresholds = None
            if current_state_machine_date:
                from backend.full_backtest_optimizer import load_daily_params
                params = load_daily_params(current_state_machine_date)
                if params:
                    thresholds = params.get('thresholds')
            
            # 更新每个标的的状态
            conn = psycopg2.connect(**config['database'])
            today = datetime.now().strftime('%Y-%m-%d')
            
            for symbol in list(state_machine_states.keys()):
                try:
                    # 获取最新价格数据
                    df = pd.read_sql('''
                        SELECT 
                            COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                            change_rate,
                            volume
                        FROM market_data
                        WHERE level2_symbol = %s AND level1_date = %s
                          AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                        ORDER BY COALESCE(push_time, trade_time) DESC
                        LIMIT 10
                    ''', conn, params=(symbol, today))
                    
                    if not df.empty:
                        current_price = float(df['price'].iloc[0])
                        change_pct = float(df['change_rate'].iloc[0]) if df['change_rate'].iloc[0] else 0
                        
                        # 简单状态判断（可以用更复杂的状态机逻辑）
                        prev_state = state_machine_states[symbol].get('state', 'WATCH')
                        new_state = _determine_state(df, prev_state, thresholds)
                        
                        # 计算得分
                        score = _calculate_score(df, new_state)
                        
                        state_machine_states[symbol] = {
                            'state': new_state,
                            'score': score,
                            'price': current_price,
                            'change_pct': change_pct,
                            'updated_at': datetime.now().isoformat()
                        }
                        
                except Exception as e:
                    logger.warning(f"更新 {symbol} 状态失败: {e}")
            
            conn.close()
            
        except Exception as e:
            logger.error(f"状态机更新循环错误: {e}")
        
        # 每2秒更新一次
        import time
        time.sleep(2)


def _determine_state(df, prev_state, thresholds=None):
    """判断当前状态"""
    if df.empty:
        return 'WATCH'
    
    # 计算涨幅
    change_pct = float(df['change_rate'].iloc[0]) if df['change_rate'].iloc[0] else 0
    
    # 计算短期动量
    if len(df) > 1:
        price_change = (df['price'].iloc[0] - df['price'].iloc[-1]) / df['price'].iloc[-1] * 100
    else:
        price_change = 0
    
    # 状态转换逻辑
    if change_pct > 5 and price_change > 1:
        return 'PUMP'
    elif change_pct > 3 and price_change > 0.5:
        return 'ALERT'
    elif prev_state == 'PUMP' and price_change < 0.2:
        return 'HOLD'
    elif prev_state == 'HOLD' and price_change < -0.3:
        return 'SLOW'
    elif prev_state == 'SLOW' and price_change < -0.5:
        return 'SELL'
    elif change_pct < -2:
        return 'SELL'
    else:
        return prev_state if prev_state in ['HOLD', 'SLOW'] else 'WATCH'


def _calculate_score(df, state):
    """计算得分"""
    base_score = {
        'WATCH': 30, 'ALERT': 50, 'PUMP': 90, 
        'HOLD': 70, 'SLOW': 50, 'SELL': 20
    }.get(state, 50)
    
    if df.empty:
        return base_score
    
    # 根据涨幅调整
    change_pct = float(df['change_rate'].iloc[0]) if df['change_rate'].iloc[0] else 0
    score = base_score + change_pct * 2
    
    return max(0, min(100, score))


if __name__ == '__main__':
    try:
        initialize_components()
        
        # 启动打分监控线程（如果启用了Module8集成）
        if signal_client and config.get('module8_integration', {}).get('enabled', False):
            start_scoring_monitor()
        
        host = config['web']['host']
        port = config['web']['port']
        debug = config['web']['debug']
        
        logger.info(f"启动Module 6交易系统: http://{host}:{port}")
        logger.info("⚠ 模拟交易模式，不会执行实盘交易")
        
        app.run(host=host, port=port, debug=debug)
        
    except Exception as e:
        logger.error(f"启动失败: {e}")
        raise

