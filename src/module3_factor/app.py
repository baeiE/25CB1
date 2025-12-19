#!/usr/bin/env python
# coding: utf-8
"""
Module 3: 因子计算引擎主应用
端口: 8003
"""
import logging
import pandas as pd
import yaml
from flask import Flask, render_template, jsonify, request
from datetime import datetime, timedelta
import threading
from pathlib import Path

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
factor_manager = None
is_calculating = False
calculation_thread = None
stop_event = threading.Event()
calculation_status = {
    'is_running': False,
    'progress': 0,
    'current_symbol': '',
    'total_symbols': 0,
    'completed_symbols': 0,
    'message': '',
    'start_time': None,
    'end_time': None
}

def load_config():
    """加载配置文件"""
    try:
        config_path = Path(__file__).parent / 'configs' / 'module3_config.yaml'
        with open(config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
        logger.info("✓ 配置文件加载成功")
        return config
    except Exception as e:
        logger.error(f"✗ 加载配置文件失败: {e}")
        raise

def initialize_components():
    """初始化组件"""
    global db_manager, factor_manager
    
    try:
        config = load_config()
        
        # 加载全局因子参数配置
        from backend.factors.base import load_global_params, set_global_params_file
        project_root = Path(__file__).parent.parent.parent
        params_file = project_root / 'configs' / 'factor_parameters.yaml'
        set_global_params_file(str(params_file))
        factor_params = load_global_params()
        logger.info(f"[OK] Loaded {len(factor_params)} factor parameters from config")
        
        # 初始化数据库管理器（合并 symbols 配置，供 /api/symbols 使用）
        from backend.db_manager import DatabaseManager
        merged_db_cfg = dict(config.get('database', {}))
        merged_db_cfg['symbols'] = config.get('symbols', {})
        merged_db_cfg['integrations'] = config.get('integrations', {})
        db_manager = DatabaseManager(merged_db_cfg)
        
        # 初始化因子管理器（传入参数配置）
        from backend.factor_manager import FactorManager
        factor_manager = FactorManager(db_manager, factor_params)
        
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
    """主页"""
    return render_template('index.html')

@app.route('/monitoring')
def monitoring():
    """监控仪表盘"""
    return render_template('monitoring.html')

@app.route('/api/status')
def get_status():
    """获取系统状态"""
    return jsonify({
        'status': 'running',
        'db_available': db_manager is not None and factor_manager is not None,
        'message': 'Component initialized' if db_manager else 'Running in degraded mode - database not available'
    })

@app.route('/api/health')
def health_check():
    """健康检查：数据库连接与核心表可用性"""
    details = {
        'db_connected': False,
        'tables': {
            'factor_values': False,
            'factor_definitions': False,
            'factor_groups': False
        },
        'symbols_source': {
            'table_exists': None,
            'required_columns_ok': None,
            'missing_columns': [],
        }
    }
    try:
        if db_manager and getattr(db_manager, 'conn', None):
            with db_manager.conn.cursor() as cur:
                cur.execute('SELECT 1')
                details['db_connected'] = True
                try:
                    cur.execute('SELECT current_database()')
                    details['current_database'] = cur.fetchone()[0]
                except Exception:
                    details['current_database'] = None
                # 检查表是否存在（PostgreSQL pg_catalog）
                cur.execute("""
                    SELECT to_regclass('public.factor_values') IS NOT NULL
                """)
                details['tables']['factor_values'] = cur.fetchone()[0]
                cur.execute("""
                    SELECT to_regclass('public.factor_definitions') IS NOT NULL
                """)
                details['tables']['factor_definitions'] = cur.fetchone()[0]
                cur.execute("""
                    SELECT to_regclass('public.factor_groups') IS NOT NULL
                """)
                details['tables']['factor_groups'] = cur.fetchone()[0]

                # symbols 数据源检查
                cfg = load_config()
                sym_cfg = cfg.get('symbols', {})
                source_table = sym_cfg.get('source_table', 'market_data')
                symbol_col = sym_cfg.get('symbol_col', 'level2_symbol')
                date_col = sym_cfg.get('date_col', 'level1_date')
                time_col = sym_cfg.get('time_col', 'push_time')
                type_col = sym_cfg.get('type_col', 'level3_type')

                cur.execute("SELECT to_regclass(%s) IS NOT NULL", (f'public.{source_table}',))
                table_exists = cur.fetchone()[0]
                details['symbols_source']['table_exists'] = bool(table_exists)

                if table_exists:
                    cur.execute(
                        """
                        SELECT column_name
                        FROM information_schema.columns
                        WHERE table_schema='public' AND table_name=%s
                        """,
                        (source_table,)
                    )
                    cols = {r[0] for r in cur.fetchall()}
                    required = {symbol_col, date_col, time_col, type_col}
                    missing = sorted(list(required - cols))
                    details['symbols_source']['missing_columns'] = missing
                    details['symbols_source']['required_columns_ok'] = len(missing) == 0
                # MODULE2 fallback 探测
                cfg_sym = cfg.get('symbols', {})
                fallback_enabled = bool(cfg_sym.get('module2_fallback_enabled', False))
                details['module2_fallback'] = {
                    'enabled': fallback_enabled,
                    'reachable': None
                }
                if fallback_enabled:
                    import requests
                    base_url = cfg_sym.get('module2_base_url') or cfg.get('integrations', {}).get('module2_base_url', 'http://127.0.0.1:8002')
                    try:
                        r = requests.get(base_url.rstrip('/') + '/api/symbols', timeout=3)
                        details['module2_fallback']['reachable'] = (r.status_code == 200)
                    except Exception:
                        details['module2_fallback']['reachable'] = False
        status = 'ok' if details['db_connected'] else 'degraded'
        return jsonify({'status': status, 'details': details})
    except Exception as e:
        logger.error(f"健康检查失败: {e}")
        return jsonify({'status': 'error', 'details': details, 'message': str(e)}), 500

@app.route('/api/factors')
def get_factors():
    """获取所有因子列表（统计信息）"""
    if db_manager is None or factor_manager is None:
        return jsonify({
            'success': False,
            'message': 'Database not available'
        }), 503
    try:
        stats = factor_manager.get_factor_stats()
        return jsonify({
            'success': True,
            'data': stats
        })
    except Exception as e:
        logger.error(f"获取因子列表失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/factors/list')
def get_factor_list():
    """
    获取所有可用因子及其配置（与模块5兼容的格式）
    返回格式与模块5的 /api/factors/list 一致
    """
    if factor_manager is None:
        return jsonify({
            'success': False,
            'message': 'Factor manager not available'
        }), 503
    
    try:
        # 加载因子元数据配置
        metadata_path = Path(__file__).parent / 'configs' / 'factor_metadata.yaml'
        factor_metadata = {}
        groups_metadata = {}
        default_rules = {}
        
        if metadata_path.exists():
            with open(metadata_path, 'r', encoding='utf-8') as f:
                metadata_config = yaml.safe_load(f)
                factor_metadata_list = metadata_config.get('factors', [])
                groups_metadata = metadata_config.get('groups', {})
                default_rules = metadata_config.get('default_rules', {})
                
                # 转换为字典，以name为key
                factor_metadata = {f['name']: f for f in factor_metadata_list}
        
        # 获取所有已注册的因子
        all_factors = factor_manager.get_all_factors()
        
        # 构建因子列表（合并元数据和实际因子信息）
        factors_list = []
        for factor_name, factor_instance in all_factors.items():
            # 获取元数据（如果有）
            metadata = factor_metadata.get(factor_name, {})
            
            # 获取因子实例信息
            factor_info = {
                'name': factor_name,
                'display_name': metadata.get('display_name', factor_name),
                'group': metadata.get('group', factor_instance.category if hasattr(factor_instance, 'category') else 'other'),
                'unit': metadata.get('unit', ''),
                'range': metadata.get('range', []),
                'default_threshold': metadata.get('default_threshold', 0),
                'color': metadata.get('color', '#58a6ff'),
                'description': metadata.get('description', f'{factor_name}因子'),
                'format': metadata.get('format', 'decimal'),
                'precision': metadata.get('precision', 4),
                'normalize_method': metadata.get('normalize_method', 'minmax'),
                'category': metadata.get('category', factor_instance.category if hasattr(factor_instance, 'category') else 'other'),
                'required_sources': factor_instance.get_required_sources() if hasattr(factor_instance, 'get_required_sources') else ['L1']
            }
            
            factors_list.append(factor_info)
        
        # 如果没有配置分组，根据category自动生成
        if not groups_metadata:
            category_to_group = {
                'price': 'price_momentum',
                'volume': 'volume',
                'orderflow': 'order_flow',
                'technical': 'technical',
                'composite': 'surge_factors'
            }
            
            groups_metadata = {}
            for factor_info in factors_list:
                category = factor_info.get('category', 'other')
                group_key = category_to_group.get(category, 'other')
                if group_key not in groups_metadata:
                    groups_metadata[group_key] = {
                        'name': group_key.replace('_', ' ').title(),
                        'color': '#58a6ff',
                        'description': f'{group_key} factors'
                    }
        
        return jsonify({
            'success': True,
            'data': {
                'factors': factors_list,
                'groups': groups_metadata,
                'default_rules': default_rules,
                'source': 'module3'  # 标识来源
            }
        })
    except Exception as e:
        logger.error(f"获取因子列表失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/symbols')
def get_symbols():
    """获取可用的标的列表"""
    if db_manager is None:
        return jsonify({
            'success': False,
            'message': 'Database not available'
        }), 503
    try:
        days = int(request.args.get('days', 7))
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        symbols = db_manager.get_available_symbols(start_date, end_date)
        
        return jsonify({
            'success': True,
            'data': symbols
        })
    except Exception as e:
        logger.error(f"获取标的列表失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/calculate', methods=['POST'])
def calculate_factors():
    """触发因子计算"""
    global is_calculating, calculation_thread, calculation_status
    
    if db_manager is None or factor_manager is None:
        return jsonify({
            'success': False,
            'message': 'Database not available'
        }), 503
    
    try:
        if is_calculating:
            return jsonify({
                'success': False,
                'message': '已有计算任务正在运行'
            }), 400
        
        # 获取参数
        params = request.json
        symbols = params.get('symbols', [])
        factor_names = params.get('factor_names', None)  # None表示全部
        start_time_str = params.get('start_time')
        end_time_str = params.get('end_time')
        
        if not symbols:
            return jsonify({
                'success': False,
                'message': '请选择标的'
            }), 400
        
        # 解析时间
        start_time = datetime.fromisoformat(start_time_str) if start_time_str else datetime.now() - timedelta(days=1)
        end_time = datetime.fromisoformat(end_time_str) if end_time_str else datetime.now()
        
        # 重置状态
        calculation_status = {
            'is_running': True,
            'progress': 0,
            'current_symbol': '',
            'total_symbols': len(symbols),
            'completed_symbols': 0,
            'message': '准备开始计算...',
            'start_time': datetime.now().isoformat(),
            'end_time': None,
            'errors': []
        }
        
        # 启动计算线程
        def calculation_task():
            global is_calculating, calculation_status
            
            try:
                for i, symbol in enumerate(symbols):
                    # 支持停止
                    if stop_event.is_set():
                        calculation_status['message'] = '已停止'
                        break
                    calculation_status['current_symbol'] = symbol
                    calculation_status['message'] = f'正在计算 {symbol}...'
                    calculation_status['progress'] = int((i / len(symbols)) * 100)
                    
                    try:
                        factor_manager.calculate_factors(
                            symbol=symbol,
                            start_time=start_time,
                            end_time=end_time,
                            factor_names=factor_names,
                            save_to_db=True
                        )
                        calculation_status['completed_symbols'] += 1
                    except Exception as e:
                        error_msg = f"{symbol}: {str(e)}"
                        calculation_status['errors'].append(error_msg)
                        logger.error(f"计算 {symbol} 失败: {e}")
                
                calculation_status['is_running'] = False
                if stop_event.is_set():
                    calculation_status['message'] = '已停止'
                else:
                    calculation_status['progress'] = 100
                    calculation_status['message'] = '计算完成'
                calculation_status['end_time'] = datetime.now().isoformat()
                
            except Exception as e:
                calculation_status['is_running'] = False
                calculation_status['message'] = f'计算失败: {str(e)}'
                calculation_status['errors'].append(str(e))
                logger.error(f"计算任务失败: {e}")
            finally:
                is_calculating = False
        
        stop_event.clear()
        is_calculating = True
        calculation_thread = threading.Thread(target=calculation_task)
        calculation_thread.start()
        
        return jsonify({
            'success': True,
            'message': '计算任务已启动'
        })
        
    except Exception as e:
        is_calculating = False
        logger.error(f"启动计算失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/calculate/auto', methods=['POST'])
def auto_calculate_factors():
    """智能批量计算：根据日期自动获取标的并计算因子"""
    global is_calculating, calculation_thread, calculation_status
    
    if db_manager is None or factor_manager is None:
        return jsonify({
            'success': False,
            'message': 'Database not available'
        }), 503
    
    try:
        if is_calculating:
            return jsonify({
                'success': False,
                'message': '已有计算任务正在运行'
            }), 400
        
        # 获取参数（只需要日期）
        params = request.json
        start_date_str = params.get('start_date')  # YYYY-MM-DD
        end_date_str = params.get('end_date')      # YYYY-MM-DD
        factor_names = params.get('factor_names', None)  # None = 全部18个核心因子
        
        # 解析日期
        if start_date_str:
            start_time = datetime.fromisoformat(start_date_str + ' 09:30:00')
        else:
            # 默认最近7天
            start_time = datetime.now() - timedelta(days=7)
            start_time = start_time.replace(hour=9, minute=30, second=0)
        
        if end_date_str:
            end_time = datetime.fromisoformat(end_date_str + ' 15:00:00')
        else:
            # 默认到今天15:00
            end_time = datetime.now().replace(hour=15, minute=0, second=0)
        
        logger.info(f"智能批量计算: {start_time} ~ {end_time}")
        
        # 自动获取该时间范围内有数据的所有标的
        symbols = db_manager.get_symbols_with_data(start_time, end_time)
        
        if not symbols:
            return jsonify({
                'success': False,
                'message': f'该时间范围内没有找到任何标的数据'
            }), 400
        
        logger.info(f"找到 {len(symbols)} 个标的: {symbols[:5]}...")
        
        # 重置状态
        calculation_status = {
            'is_running': True,
            'progress': 0,
            'current_symbol': '',
            'total_symbols': len(symbols),
            'completed_symbols': 0,
            'message': f'准备计算 {len(symbols)} 个标的...',
            'start_time': datetime.now().isoformat(),
            'end_time': None,
            'errors': [],
            'time_range': {
                'start': start_time.isoformat(),
                'end': end_time.isoformat()
            }
        }
        
        # 启动计算线程（复用现有逻辑）
        def calculation_task():
            global is_calculating, calculation_status
            
            try:
                for i, symbol in enumerate(symbols):
                    if stop_event.is_set():
                        calculation_status['message'] = '已停止'
                        break
                    
                    calculation_status['current_symbol'] = symbol
                    calculation_status['message'] = f'正在计算 {symbol} ({i+1}/{len(symbols)})...'
                    calculation_status['progress'] = int((i / len(symbols)) * 100)
                    
                    try:
                        factor_manager.calculate_factors(
                            symbol=symbol,
                            start_time=start_time,
                            end_time=end_time,
                            factor_names=factor_names,
                            save_to_db=True
                        )
                        calculation_status['completed_symbols'] += 1
                        logger.info(f"✓ {symbol} 计算完成 ({i+1}/{len(symbols)})")
                    except Exception as e:
                        error_msg = f"{symbol}: {str(e)}"
                        calculation_status['errors'].append(error_msg)
                        logger.error(f"✗ {symbol} 计算失败: {e}")
                
                calculation_status['is_running'] = False
                if stop_event.is_set():
                    calculation_status['message'] = '已停止'
                else:
                    calculation_status['progress'] = 100
                    calculation_status['message'] = f'计算完成！成功: {calculation_status["completed_symbols"]}/{len(symbols)}'
                calculation_status['end_time'] = datetime.now().isoformat()
                
            except Exception as e:
                calculation_status['is_running'] = False
                calculation_status['message'] = f'计算失败: {str(e)}'
                calculation_status['errors'].append(str(e))
                logger.error(f"计算任务失败: {e}")
            finally:
                is_calculating = False
        
        stop_event.clear()
        is_calculating = True
        calculation_thread = threading.Thread(target=calculation_task)
        calculation_thread.start()
        
        return jsonify({
            'success': True,
            'message': f'智能批量计算已启动，共 {len(symbols)} 个标的',
            'symbols_count': len(symbols),
            'time_range': {
                'start': start_time.isoformat(),
                'end': end_time.isoformat()
            }
        })
        
    except Exception as e:
        logger.error(f"启动智能批量计算失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/calculate/realtime', methods=['POST'])
def realtime_calculate():
    """实时计算：接收Module2的通知，立即计算最新数据的因子"""
    if db_manager is None or factor_manager is None:
        return jsonify({'success': False, 'message': 'Service unavailable'}), 503
    
    try:
        params = request.json
        symbol = params.get('symbol')
        end_time_str = params.get('end_time')  # 最新数据时间
        
        if not symbol:
            return jsonify({'success': False, 'message': 'Symbol required'}), 400
        
        # 计算最近5分钟的因子（覆盖30秒滑动窗口）
        end_time = datetime.fromisoformat(end_time_str) if end_time_str else datetime.now()
        start_time = end_time - timedelta(minutes=5)
        
        logger.info(f"实时计算触发: {symbol}, {end_time}")
        
        # 异步计算（不阻塞Module2）
        def async_calculate():
            try:
                factor_manager.calculate_factors(
                    symbol=symbol,
                    start_time=start_time,
                    end_time=end_time,
                    factor_names=None,  # 全部因子
                    save_to_db=True
                )
                logger.info(f"✓ 实时因子计算完成: {symbol}")
            except Exception as e:
                logger.error(f"✗ 实时因子计算失败: {symbol}, {e}")
        
        threading.Thread(target=async_calculate, daemon=True).start()
        
        return jsonify({'success': True, 'message': 'Realtime calculation triggered'})
        
    except Exception as e:
        logger.error(f"实时计算接口错误: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/calculation/status')
def get_calculation_status():
    """获取计算状态"""
    return jsonify({
        'success': True,
        'data': calculation_status
    })

@app.route('/api/calculation/stop', methods=['POST'])
def stop_calculation():
    """停止计算：设置中断标志，后台线程在轮询中断时退出"""
    global is_calculating
    stop_event.set()
    is_calculating = False
    calculation_status['message'] = '正在停止...'
    return jsonify({'success': True, 'message': '停止信号已发送'})


@app.route('/api/params/reload', methods=['POST'])
def reload_factor_params():
    """
    重载因子参数配置（热更新）
    Module 5保存参数后会调用此API
    """
    global factor_manager
    
    if db_manager is None:
        return jsonify({
            'success': False,
            'message': 'Database manager not initialized'
        }), 503
    
    try:
        from backend.factors.base import load_global_params
        
        # 强制重新加载参数
        factor_params = load_global_params(force_reload=True)
        logger.info(f"[OK] Reloaded {len(factor_params)} factor parameters")
        
        # 重新创建 factor_manager
        from backend.factor_manager import FactorManager
        factor_manager = FactorManager(db_manager, factor_params)
        logger.info("[OK] Factor manager recreated with new parameters")
        
        return jsonify({
            'success': True,
            'message': f'Successfully reloaded {len(factor_params)} factor parameters',
            'factor_count': len(factor_params)
        })
        
    except Exception as e:
        logger.error(f"Failed to reload factor params: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/params/list')
def list_factor_params():
    """获取当前加载的因子参数列表"""
    try:
        from backend.factors.base import load_global_params
        params = load_global_params()
        
        # 只返回因子参数，不返回global_settings
        factor_params = {k: v for k, v in params.items() if k != 'global_settings' and isinstance(v, dict)}
        
        return jsonify({
            'success': True,
            'factor_count': len(factor_params),
            'factors': factor_params
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/monitoring/pipeline')
def get_pipeline_stats():
    """获取数据流各阶段统计"""
    try:
        from backend.monitoring_api import get_pipeline_stats
        stats = get_pipeline_stats()
        return jsonify(stats)
    except Exception as e:
        logger.error(f"Failed to get pipeline stats: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/monitoring/modules')
def get_module_status():
    """获取各模块状态"""
    try:
        from backend.monitoring_api import get_module_status
        status = get_module_status()
        return jsonify(status)
    except Exception as e:
        logger.error(f"Failed to get module status: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/experiments', methods=['GET', 'POST'])
def experiments_api():
    """实验管理API"""
    try:
        from backend.experiment_tracker import get_tracker
        tracker = get_tracker()
        
        if request.method == 'GET':
            status = request.args.get('status')
            exps = tracker.list_experiments(status=status)
            return jsonify({
                'success': True,
                'experiments': exps,
                'count': len(exps)
            })
        
        else:  # POST
            data = request.get_json()
            description = data.get('description', '')
            params = data.get('params', {})
            
            exp_id = tracker.create_experiment(description, params)
            return jsonify({
                'success': True,
                'experiment_id': exp_id
            })
            
    except Exception as e:
        logger.error(f"Experiment API error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/experiments/<exp_id>/results', methods=['POST'])
def update_experiment_results(exp_id):
    """更新实验结果"""
    try:
        from backend.experiment_tracker import get_tracker
        tracker = get_tracker()
        
        results = request.get_json()
        success = tracker.update_experiment_results(exp_id, results)
        
        if success:
            return jsonify({'success': True, 'message': 'Results updated'})
        else:
            return jsonify({'success': False, 'message': 'Experiment not found'}), 404
            
    except Exception as e:
        logger.error(f"Update experiment results error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/experiments/best')
def get_best_experiment():
    """获取最佳实验"""
    try:
        from backend.experiment_tracker import get_tracker
        tracker = get_tracker()
        
        best = tracker.get_best_experiment()
        if best:
            return jsonify({'success': True, 'experiment': best})
        else:
            return jsonify({'success': False, 'message': 'No completed experiments'})
            
    except Exception as e:
        logger.error(f"Get best experiment error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/factor_values')
def get_factor_values():
    """查询因子值"""
    try:
        symbol = request.args.get('symbol')
        # 兼容多种传参：factor_names(可多次)、factor(单个)、factors(逗号分隔)
        factor_names = request.args.getlist('factor_names')
        if not factor_names:
            single = request.args.get('factor')
            if single:
                factor_names = [single]
        if not factor_names:
            duo = request.args.get('factors')
            if duo:
                factor_names = [x.strip() for x in duo.split(',') if x.strip()]
        start_time_str = request.args.get('start_time')
        end_time_str = request.args.get('end_time')
        
        if not symbol:
            return jsonify({
                'success': False,
                'message': '请指定标的'
            }), 400
        
        start_time = datetime.fromisoformat(start_time_str) if start_time_str else datetime.now() - timedelta(days=1)
        end_time = datetime.fromisoformat(end_time_str) if end_time_str else datetime.now()
        
        if not factor_names:
            # 如果未指定因子，获取所有因子
            factor_names = list(factor_manager.factors.keys())
        
        df = db_manager.get_factor_values(symbol, factor_names, start_time, end_time)
        
        # 转换为JSON格式
        if not df.empty:
            # 透视表：timestamp为行，factor_name为列
            pivot_df = df.pivot(index='timestamp', columns='factor_name', values='factor_value')
            result = {
                'timestamps': pivot_df.index.strftime('%Y-%m-%d %H:%M:%S').tolist(),
                'factors': {
                    col: pivot_df[col].tolist()
                    for col in pivot_df.columns
                }
            }
        else:
            result = {
                'timestamps': [],
                'factors': {}
            }
        
        return jsonify({'success': True, 'data': result})
    except Exception as e:
        logger.error(f"查询因子值失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/factor_values/debug_count')
def debug_factor_values_count():
    try:
        symbol = request.args.get('symbol')
        if not symbol:
            return jsonify({'success': False, 'message': '缺少 symbol'}), 400
        with db_manager.conn.cursor() as cur:
            cur.execute(
                """
                SELECT factor_name, COUNT(*)
                FROM factor_values
                WHERE symbol = %s
                GROUP BY factor_name
                ORDER BY COUNT(*) DESC
                """,
                (symbol,)
            )
            rows = cur.fetchall()
            data = [{'factor_name': r[0], 'count': int(r[1])} for r in rows]
        return jsonify({'success': True, 'data': data})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/factor/series')
def get_factor_series():
    """单因子时间序列预览/查询
    params: symbol, factor, start, end, preview(true|false)
    返回: { timestamps: [...], values: [...], mode: 'L10'|'L2'|'L1-degraded' }
    """
    try:
        if db_manager is None or factor_manager is None:
            return jsonify({'success': False, 'message': 'Database not available'}), 503

        symbol = request.args.get('symbol')
        factor_name = request.args.get('factor')
        start = request.args.get('start')
        end = request.args.get('end')
        preview = request.args.get('preview', 'true').lower() == 'true'

        if not symbol or not factor_name:
            return jsonify({'success': False, 'message': '请提供 symbol 与 factor'}), 400

        start_time = datetime.fromisoformat(start) if start else datetime.now() - timedelta(days=1)
        end_time = datetime.fromisoformat(end) if end else datetime.now()

        # 加载数据
        l1 = db_manager.load_l1_data(symbol, start_time, end_time)
        l2 = db_manager.load_l2_data(symbol, start_time, end_time)
        ob = db_manager.load_order_book(symbol, start_time, end_time)

        if l1.empty and l2.empty and ob.empty:
            return jsonify({'success': True, 'data': {'timestamps': [], 'values': [], 'mode': 'L1-degraded'}})

        # 构建数据集
        from backend.factor_manager import FactorManager
        data_df = factor_manager._prepare_data(l1, l2, ob)  # 使用现有合并逻辑
        # 兼容部分因子实现依赖 timestamp 列（除索引外）
        if not data_df.empty and 'timestamp' not in data_df.columns:
            try:
                ts_index = data_df.index
                if isinstance(ts_index, pd.DatetimeIndex):
                    data_df = data_df.copy()
                    data_df['timestamp'] = ts_index.tz_localize(None) if ts_index.tz is not None else ts_index
                else:
                    data_df = data_df.copy()
                    data_df['timestamp'] = pd.to_datetime(ts_index, errors='coerce')
            except Exception:
                # 兜底：不抛错，交由具体因子处理
                pass

        # 智能因子映射：DB factor_code → 内部注册名 → 字段直通
        series = None
        mode = 'L10' if not ob.empty else ('L2' if not l2.empty else 'L1')
        
        # 1) 尝试完整映射表（DB factor_code → internal）
        full_map = {
            # 价格类
            'last_price': 'last_price',  # 直通字段
            'bid_price': 'bid1_price',  # 订单簿字段
            'ask_price': 'ask1_price',
            'mid_price': 'mid_price',
            'weighted_mid_price': 'weighted_mid_price',
            'price_change': 'price_change',
            'price_change_rate': 'price_change_rate',
            # 量能类
            'volume': 'volume',
            'turnover': 'turnover',
            'bid_volume': 'bid1_volume',
            'ask_volume': 'ask1_volume',
            'total_bid_volume': 'total_bid_volume',
            'total_ask_volume': 'total_ask_volume',
            'volume_ratio': 'VolumeRatio',
            'vwap': 'vwap',
            'VPR_15s': 'VPR_15s',
            'VPR_1m': 'VPR_1m',
            'VPR_z': 'VPR_z',
            'NVPR': 'NVPR',
            'VPR_delta3': 'VPR_delta3',
            # 技术类
            'ma': 'MA5',
            'ema': 'ema',
            'std': 'std',
            'volatility': 'volatility',
            'rsi': 'RSI14',
            'macd': 'MACD',
            'bollinger_upper': 'BB20',
            'bollinger_lower': 'BB20',
            'RealizedVol': 'RealizedVol',
            'JumpFlag': 'JumpFlag',
            # 订单流
            'bid_ask_spread': 'bid_ask_spread',
            'bid_ask_spread_rate': 'bid_ask_spread_rate',
            'order_imbalance': 'OrderImbalance',
            'price_impact': 'price_impact',
            # 复合
            'momentum': 'Momentum',
            'mean_reversion': 'mean_reversion',
            'liquidity_score': 'liquidity_score',
            'VWAP_Slippage': 'VWAP_Slippage',
        }
        
        target = full_map.get(factor_name, factor_name)
        
        # 2) 尝试从注册因子计算
        factor_obj = factor_manager.get_factor(target)
        if factor_obj is not None:
            try:
                series = factor_obj.calculate(data_df)
            except Exception as e:
                logger.warning(f"因子 {target} 计算失败: {e}")
        
        # 3) 字段直通（若未找到注册因子）
        if series is None or (hasattr(series, 'empty') and series.empty):
            base = l1.set_index('timestamp') if not l1.empty else pd.DataFrame()
            if not base.empty:
                if target in ['last_price', 'price'] and 'price' in base.columns:
                    series = base['price']
                elif target == 'volume' and 'volume' in base.columns:
                    series = base['volume']
                elif target in ['turnover', 'amount'] and 'amount' in base.columns:
                    series = base['amount']
                elif target == 'price_change' and 'price' in base.columns:
                    series = base['price'].pct_change().fillna(0) * 100
                elif target == 'price_change_rate' and 'price' in base.columns:
                    series = base['price'].pct_change().fillna(0) * 100
                elif target == 'vwap' and 'price' in base.columns and 'volume' in base.columns:
                    cum_pv = (base['price'] * base['volume']).cumsum()
                    cum_v = base['volume'].cumsum().replace(0, 1)
                    series = cum_pv / cum_v
        
        # 4) 订单簿字段（需合并后的data_df）
        if series is None and not data_df.empty:
            if target == 'bid1_price' and 'bid1_price' in data_df.columns:
                series = data_df['bid1_price']
            elif target == 'ask1_price' and 'ask1_price' in data_df.columns:
                series = data_df['ask1_price']
            elif target == 'bid1_volume' and 'bid1_volume' in data_df.columns:
                series = data_df['bid1_volume']
            elif target == 'ask1_volume' and 'ask1_volume' in data_df.columns:
                series = data_df['ask1_volume']
            elif target == 'mid_price':
                if 'bid1_price' in data_df.columns and 'ask1_price' in data_df.columns:
                    series = (data_df['bid1_price'] + data_df['ask1_price']) / 2
        mode = 'L10' if not ob.empty else ('L2' if not l2.empty else 'L1-degraded')

        # 可选落库（预览不落库）
        saved_count = 0
        if not preview and series is not None and not series.empty:
            factors_long = series.reset_index()
            factors_long.columns = ['timestamp', 'factor_value']
            factors_long['factor_name'] = factor_name
            try:
                factors_long['factor_category'] = getattr(factor_obj, 'category', '') if 'factor_obj' in locals() else ''
            except Exception:
                factors_long['factor_category'] = ''
            # 重排以兼容 save_factors
            to_save = factors_long[['timestamp', 'factor_name', 'factor_value', 'factor_category']]
            saved_count = db_manager.save_factors(symbol, to_save)

        if series is None or series.empty:
            return jsonify({'success': True, 'data': {'timestamps': [], 'values': [], 'mode': mode}})

        # 去重索引，避免 reindex 错误
        try:
            if hasattr(series, 'index') and isinstance(series.index, pd.DatetimeIndex):
                series = series[~series.index.duplicated(keep='last')]
        except Exception:
            pass
        idx = series.index
        timestamps = (idx if isinstance(idx, pd.DatetimeIndex) else pd.to_datetime(idx)).strftime('%Y-%m-%d %H:%M:%S').tolist()
        values = series.tolist()

        return jsonify({'success': True, 'data': {'timestamps': timestamps, 'values': values, 'mode': mode, 'saved': saved_count}})

    except Exception as e:
        logger.error(f"单因子序列查询失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

# ==================== 复合因子（标准化+加权+阈值） ====================

@app.route('/api/factor/composite')
def composite_factor_preview():
    """复合因子预览：标准化→加权→阈值
    params:
      - symbol: 标的
      - factors: 逗号分隔的因子代码（与 /api/factor/series 同口径）
      - weights: 逗号分隔权重（可缺省，自动均分）
      - start, end: ISO 时间
      - standardize: zscore|rank（默认 zscore）
      - winsor: 分位裁剪（如 0.01，默认 0）
      - thresh_mode: z|quantile（默认 z）
      - t_buy, t_sell: 阈值（z 模式默认 +1/-1；quantile 模式默认 0.8/0.2）
      - tau: 中性带（默认 0.3）
    返回：score 序列与触发点
    """
    try:
        if db_manager is None or factor_manager is None:
            return jsonify({'success': False, 'message': 'Database not available'}), 503

        symbol = request.args.get('symbol', '').strip()
        factors_arg = request.args.get('factors', '').strip()
        weights_arg = request.args.get('weights', '').strip()
        start = request.args.get('start')
        end = request.args.get('end')
        std_mode = (request.args.get('standardize', 'zscore') or 'zscore').lower()
        winsor = float(request.args.get('winsor', '0') or 0)
        thresh_mode = (request.args.get('thresh_mode', 'z') or 'z').lower()
        t_buy = request.args.get('t_buy')
        t_sell = request.args.get('t_sell')
        tau = float(request.args.get('tau', '0.3') or 0.3)

        if not symbol or not factors_arg:
            return jsonify({'success': False, 'message': '缺少 symbol 或 factors'}), 400

        factor_codes = [x.strip() for x in factors_arg.split(',') if x.strip()]
        if not factor_codes:
            return jsonify({'success': False, 'message': '因子列表为空'}), 400

        weights = None
        if weights_arg:
            try:
                weights = [float(x) for x in weights_arg.split(',') if x.strip()]
            except Exception:
                return jsonify({'success': False, 'message': 'weights 格式错误'}), 400
        if not weights or len(weights) != len(factor_codes):
            weights = [1.0 / len(factor_codes)] * len(factor_codes)

        start_time = datetime.fromisoformat(start) if start else datetime.now() - timedelta(days=1)
        end_time = datetime.fromisoformat(end) if end else datetime.now()

        # 一次性加载/合并数据
        l1 = db_manager.load_l1_data(symbol, start_time, end_time)
        l2 = db_manager.load_l2_data(symbol, start_time, end_time)
        ob = db_manager.load_order_book(symbol, start_time, end_time)
        data_df = factor_manager._prepare_data(l1, l2, ob)
        if data_df.empty:
            return jsonify({'success': True, 'data': {'timestamps': [], 'score': []}})

        # 与 /api/factor/series 共用名称映射
        name_map = {
            'momentum': 'Momentum', 'ma': 'MA5', 'rsi': 'RSI14', 'macd': 'MACD',
            'bollinger_lower': 'BB20', 'bollinger_upper': 'BB20',
            'VPR_15s': 'VPR_15s', 'VPR_1m': 'VPR_1m', 'VPR_z': 'VPR_z',
            'NVPR': 'NVPR', 'VPR_delta3': 'VPR_delta3', 'VolumeRatio': 'VolumeRatio',
            'RealizedVol': 'RealizedVol', 'JumpFlag': 'JumpFlag', 'VWAP_Slippage': 'VWAP_Slippage',
        }

        # 计算每个因子
        import numpy as np
        cols = {}
        for code in factor_codes:
            target = name_map.get(code, code)
            series = None
            factor_obj = factor_manager.get_factor(target)
            if factor_obj is not None:
                try:
                    series = factor_obj.calculate(data_df)
                except Exception as e:
                    logger.warning(f"因子 {target} 计算失败: {e}")
            if series is None or series.empty:
                # 直通字段（兜底）
                base = data_df.set_index('timestamp') if 'timestamp' in data_df.columns else data_df
                if 'price' in base.columns and code in ['last_price', 'price']:
                    series = base['price']
                elif 'volume' in base.columns and code == 'volume':
                    series = base['volume']
                elif 'amount' in base.columns and code in ['turnover', 'amount']:
                    series = base['amount']
            if series is None or series.empty:
                continue
            cols[code] = series.astype(float)

        if not cols:
            return jsonify({'success': True, 'data': {'timestamps': [], 'score': []}})

        # 对齐并标准化（确保唯一时间轴、秒级）
        df = pd.DataFrame(cols).sort_index()
        try:
            if isinstance(df.index, pd.DatetimeIndex):
                # 先按时间聚合到最后一条，消除同秒内重复
                df = df.groupby(df.index).last()
                df = df[~df.index.duplicated(keep='last')]
                df = df.sort_index().resample('1S').last().ffill(limit=3)
        except Exception:
            pass
        if winsor and winsor > 0:
            low = df.quantile(winsor)
            high = df.quantile(1 - winsor)
            df = df.clip(lower=low, upper=high, axis=1)

        if std_mode == 'rank':
            # [-1,1] 线性拉伸
            df_std = df.rank(pct=True) * 2 - 1
        else:
            mu = df.rolling(600, min_periods=30).mean()
            sigma = df.rolling(600, min_periods=30).std().replace(0, pd.NA)
            df_std = (df - mu) / sigma
            df_std = df_std.fillna(0)

        # 加权
        w = pd.Series(weights, index=factor_codes)
        score = (df_std[w.index] * w.values).sum(axis=1)

        # 阈值
        if thresh_mode == 'quantile':
            qhi = float(t_buy) if t_buy is not None else 0.8
            qlo = float(t_sell) if t_sell is not None else 0.2
            tb = score.quantile(qhi)
            ts = score.quantile(qlo)
        else:
            tb = float(t_buy) if t_buy is not None else 1.0
            ts = float(t_sell) if t_sell is not None else -1.0

        # 生成信号：跨阈触发，退出需回到中性带 |S|<tau
        tau_v = float(tau)
        sig = []
        above = score > tb
        below = score < ts
        neutral = score.abs() < tau_v
        state = 'N'
        for ts_i, val in score.items():
            if state == 'N':
                if above.loc[ts_i]:
                    sig.append({'timestamp': ts_i.strftime('%Y-%m-%d %H:%M:%S'), 'side': 'BUY'})
                    state = 'B'
                elif below.loc[ts_i]:
                    sig.append({'timestamp': ts_i.strftime('%Y-%m-%d %H:%M:%S'), 'side': 'SELL'})
                    state = 'S'
            elif state == 'B':
                if neutral.loc[ts_i]:
                    state = 'N'
            elif state == 'S':
                if neutral.loc[ts_i]:
                    state = 'N'

        return jsonify({
            'success': True,
            'data': {
                'timestamps': score.index.strftime('%Y-%m-%d %H:%M:%S').tolist(),
                'score': score.tolist(),
                'params': {
                    'standardize': std_mode,
                    'winsor': winsor,
                    'weights': weights,
                    'thresh_mode': thresh_mode,
                    't_buy': tb,
                    't_sell': ts,
                    'tau': tau_v
                },
                'signals': sig
            }
        })

    except Exception as e:
        logger.error(f"复合因子预览失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

# ==================== 因子管理API ====================

@app.route('/api/factor_definitions', methods=['GET'])
def list_factor_definitions():
    """获取因子定义列表"""
    if db_manager is None:
        return jsonify({
            'success': False,
            'message': 'Database not available'
        }), 503
    
    try:
        category = request.args.get('category')
        data_source = request.args.get('data_source')  # 新增数据源筛选
        is_active = request.args.get('is_active', 'true').lower() == 'true'
        page = int(request.args.get('page', 1))
        page_size = int(request.args.get('page_size', 100))
        
        factors = db_manager.get_factor_definitions(
            category=category,
            is_active=is_active,
            page=page,
            page_size=page_size
        )

        # 规范化字段，避免 None 参与后续比较/统计
        for f in factors:
            if f.get('factor_category') is None:
                f['factor_category'] = 'uncategorized'
            if f.get('data_source') is None:
                f['data_source'] = 'L1'
        
        # 生成 display_name 并前端筛选数据源（如果指定）
        if data_source and data_source != 'all':
            if data_source == 'composite':
                factors = [f for f in factors if f.get('data_source') and '+' in f['data_source']]
            else:
                factors = [f for f in factors if f.get('data_source') == data_source or 
                          (f.get('data_source') and data_source in f['data_source'])]

        # 组装前端展示名：Lx·中文名 (code)
        def _mk_display_name(item: dict) -> str:
            ds = (item.get('data_source') or 'L1').upper()
            # 规范化：组合源统一展示为 组合
            if '+' in ds or ds == 'ALL':
                prefix = '组合'
            else:
                prefix = ds
            name_cn = item.get('factor_name_cn') or item.get('factor_code') or ''
            code = item.get('factor_code') or ''
            return f"{prefix}·{name_cn} ({code})"

        for f in factors:
            f['display_name'] = _mk_display_name(f)
        
        # 获取分组统计
        groups = db_manager.get_factor_groups()
        raw_counts = db_manager.count_factors_by_category()
        # 将 None 类别归并到 uncategorized
        category_counts = {}
        for k, v in raw_counts.items():
            key = k if k is not None else 'uncategorized'
            category_counts[key] = category_counts.get(key, 0) + v
        
        # 统计数据源分布
        data_source_counts = {}
        for f in factors:
            ds = f.get('data_source', 'L1')
            data_source_counts[ds] = data_source_counts.get(ds, 0) + 1

        # 若分组表为空，用因子类别推导默认分组，避免前端显示“暂无因子分组”
        if not groups:
            derived = []
            for cat, cnt in category_counts.items():
                derived.append({
                    'group_code': cat or 'default',
                    'group_name_cn': cat or '默认分组',
                    'count': cnt
                })
            groups = derived
        
        return jsonify({
            'success': True,
            'data': {
                'factors': factors,
                'groups': groups,
                'category_counts': category_counts,
                'data_source_counts': data_source_counts,  # 新增数据源统计
                'pagination': {
                    'page': page,
                    'page_size': page_size,
                    'total': len(factors)
                }
            }
        })
        
    except Exception as e:
        logger.error(f"获取因子定义列表失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/factor_definitions/<int:factor_id>', methods=['GET'])
def get_factor_definition(factor_id):
    """获取单个因子定义"""
    if db_manager is None:
        return jsonify({
            'success': False,
            'message': 'Database not available'
        }), 503
    
    try:
        factor = db_manager.get_factor_definition_by_id(factor_id)
        
        if factor:
            return jsonify({
                'success': True,
                'data': factor
            })
        else:
            return jsonify({
                'success': False,
                'message': '因子不存在'
            }), 404
            
    except Exception as e:
        logger.error(f"获取因子定义失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/factor_definitions', methods=['POST'])
def create_factor_definition():
    """创建因子定义"""
    if db_manager is None or factor_manager is None:
        return jsonify({
            'success': False,
            'message': 'Database not available'
        }), 503
    
    try:
        data = request.json
        
        # 验证必填字段
        required_fields = ['factor_code', 'factor_name_cn', 'factor_category']
        for field in required_fields:
            if field not in data:
                return jsonify({
                    'success': False,
                    'message': f'缺少必填字段: {field}'
                }), 400
        
        # 创建因子定义
        try:
            factor_id = db_manager.create_factor_definition(data)
        except Exception as e:
            msg = str(e)
            if 'duplicate key value' in msg or 'unique constraint' in msg:
                return jsonify({'success': False, 'message': '因子代码已存在'}), 409
            raise
        
        if factor_id:
            # 重新加载因子
            if hasattr(factor_manager, 'reload_factors'):
                factor_manager.reload_factors()
            
            return jsonify({
                'success': True,
                'message': '因子创建成功',
                'data': {'id': factor_id}
            })
        else:
            return jsonify({
                'success': False,
                'message': '因子创建失败'
            }), 500
            
    except Exception as e:
        logger.error(f"创建因子定义失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/factor_definitions/<int:factor_id>', methods=['PUT'])
def update_factor_definition(factor_id):
    """更新因子定义"""
    if db_manager is None or factor_manager is None:
        return jsonify({
            'success': False,
            'message': 'Database not available'
        }), 503
    
    try:
        data = request.json
        
        success = db_manager.update_factor_definition(factor_id, data)
        
        if success:
            # 重新加载因子
            if hasattr(factor_manager, 'reload_factors'):
                factor_manager.reload_factors()
            
            return jsonify({
                'success': True,
                'message': '因子更新成功'
            })
        else:
            return jsonify({
                'success': False,
                'message': '因子更新失败'
            }), 500
            
    except Exception as e:
        logger.error(f"更新因子定义失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/factor_definitions/<int:factor_id>', methods=['DELETE'])
def delete_factor_definition(factor_id):
    """删除因子定义"""
    if db_manager is None or factor_manager is None:
        return jsonify({
            'success': False,
            'message': 'Database not available'
        }), 503
    
    try:
        soft_delete = request.args.get('soft', 'true').lower() == 'true'
        
        success = db_manager.delete_factor_definition(factor_id, soft_delete=soft_delete)
        
        if success:
            # 重新加载因子
            if hasattr(factor_manager, 'reload_factors'):
                factor_manager.reload_factors()
            
            return jsonify({
                'success': True,
                'message': '因子删除成功'
            })
        else:
            return jsonify({
                'success': False,
                'message': '因子删除失败'
            }), 500
            
    except Exception as e:
        logger.error(f"删除因子定义失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/factor_groups', methods=['GET'])
def get_factor_groups():
    """获取因子分组列表"""
    if db_manager is None:
        return jsonify({
            'success': False,
            'message': 'Database not available'
        }), 503
    
    try:
        groups = db_manager.get_factor_groups()
        
        return jsonify({
            'success': True,
            'data': groups
        })
        
    except Exception as e:
        logger.error(f"获取因子分组失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

# ==================== MODULE2/MODULE5集成API ====================

@app.route('/api/module2/symbols', methods=['GET'])
def get_module2_symbols():
    """从MODULE2获取标的列表"""
    try:
        import requests
        
        # MODULE2的URL (从配置读取，默认8002)
        try:
            cfg = load_config()
            base_url = cfg.get('integrations', {}).get('module2_base_url', 'http://127.0.0.1:8002')
        except Exception:
            base_url = 'http://127.0.0.1:8002'
        module2_url = f"{base_url.rstrip('/')}/api/symbols"
        
        response = requests.get(module2_url, timeout=5)
        
        if response.status_code == 200:
            payload = response.json()
            # 规范化为字符串数组
            if isinstance(payload, dict) and 'data' in payload:
                data = payload['data']
            else:
                data = payload
            if not isinstance(data, list):
                data = []
            return jsonify({'success': True, 'data': data})
        else:
            return jsonify({
                'success': False,
                'message': f'MODULE2返回错误: {response.status_code}'
            }), 500
            
    except requests.exceptions.RequestException as e:
        logger.error(f"调用MODULE2失败: {e}")
        return jsonify({
            'success': False,
            'message': f'无法连接MODULE2: {str(e)}'
        }), 503
    except Exception as e:
        logger.error(f"获取MODULE2标的失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/module5/url', methods=['GET'])
def get_module5_url():
    """获取MODULE5可视化URL"""
    try:
        symbol = request.args.get('symbol', '')
        start_time = request.args.get('start_time', '')
        end_time = request.args.get('end_time', '')
        factors = request.args.get('factors', '')
        
        # 构建MODULE5的URL（从配置读取，默认8005）
        try:
            cfg = load_config()
            base_url = cfg.get('integrations', {}).get('module5_base_url', 'http://127.0.0.1:8005')
        except Exception:
            base_url = 'http://127.0.0.1:8005'
        params = []
        
        if symbol:
            params.append(f'symbol={symbol}')
        if start_time:
            params.append(f'start={start_time}')
        if end_time:
            params.append(f'end={end_time}')
        if factors:
            params.append(f'factors={factors}')
        
        url = base_url + ('?' + '&'.join(params) if params else '')
        
        return jsonify({
            'success': True,
            'data': {
                'url': url,
                'base_url': base_url
            }
        })
        
    except Exception as e:
        logger.error(f"生成MODULE5 URL失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

@app.route('/api/module5/dates', methods=['GET'])
def proxy_module5_dates():
    """代理MODULE5获取可用日期"""
    try:
        import requests
        cfg = load_config()
        base_url = cfg.get('integrations', {}).get('module5_base_url', 'http://127.0.0.1:8005')
        resp = requests.get(base_url.rstrip('/') + '/api/dates', timeout=5)
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        logger.error(f"调用MODULE5 /api/dates失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 503

@app.route('/api/module5/symbols', methods=['GET'])
def proxy_module5_symbols():
    """代理MODULE5获取指定日期的标的"""
    try:
        import requests
        date = request.args.get('date')
        if not date:
            return jsonify({'success': False, 'message': '缺少date参数'}), 400
        cfg = load_config()
        base_url = cfg.get('integrations', {}).get('module5_base_url', 'http://127.0.0.1:8005')
        resp = requests.get(base_url.rstrip('/') + '/api/symbols', params={'date': date}, timeout=5)
        return jsonify(resp.json()), resp.status_code
    except Exception as e:
        logger.error(f"调用MODULE5 /api/symbols失败: {e}")
        return jsonify({'success': False, 'message': str(e)}), 503


if __name__ == '__main__':
    # 初始化组件
    init_success = initialize_components()
    
    if not init_success:
        logger.warning("="*60)
        logger.warning("WARNING: 组件初始化失败，以降级模式启动")
        logger.warning("大多数功能不可用，但Web界面仍然可访问")
        logger.warning("="*60)
    
    # 加载配置
    try:
        config = load_config()
        web_config = config.get('web', {})
    except Exception as e:
        logger.error(f"加载配置失败: {e}")
        web_config = {'host': '0.0.0.0', 'port': 8003, 'debug': True}
    
    # 启动Flask应用
    logger.info(f"Starting Flask server on {web_config.get('host', '0.0.0.0')}:{web_config.get('port', 8003)}")
    app.run(
        host=web_config.get('host', '0.0.0.0'),
        port=web_config.get('port', 8003),
        debug=web_config.get('debug', True)
    )


