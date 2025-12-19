#!/usr/bin/env python
# coding: utf-8
"""
Module 4: 回测系统
端口: 8004
"""
import logging
import yaml
from flask import Flask, render_template, jsonify, request
from datetime import datetime, timedelta
import json
from pathlib import Path
import urllib.parse
import urllib.request
import ssl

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
backtest_engine = None
config = None

def load_config():
    """加载配置文件"""
    try:
        # 优先尝试加载全局配置
        global_config_path = Path(__file__).parent.parent.parent / 'configs' / 'module4_config.yaml'
        local_config_path = Path(__file__).parent / 'configs' / 'module4_config.yaml'
        
        config_path = None
        if global_config_path.exists():
            config_path = global_config_path
        elif local_config_path.exists():
            config_path = local_config_path
            
        if config_path:
            with open(config_path, 'r', encoding='utf-8') as f:
                cfg = yaml.safe_load(f)
            logger.info(f"✓ 配置文件加载成功: {config_path}")
            return cfg
        else:
            raise FileNotFoundError(f"未找到配置文件，尝试路径: {global_config_path}, {local_config_path}")
            
    except Exception as e:
        logger.error(f"✗ 加载配置文件失败: {e}")
        raise

def initialize_components():
    """初始化组件"""
    global db_manager, backtest_engine, config
    
    try:
        config = load_config()
        
        # 初始化数据库管理器
        from backend.db_manager import DatabaseManager
        db_manager = DatabaseManager(config['database'])
        
        # 初始化回测引擎
        from backend.backtest_engine import BacktestEngine
        backtest_engine = BacktestEngine(config['backtest'])
        
        logger.info("✓ 组件初始化成功")
        
    except Exception as e:
        logger.error(f"✗ 组件初始化失败: {e}")
        raise

@app.route('/')
def index():
    """首页"""
    return render_template('index.html')

@app.route('/api/dates')
def get_dates():
    """获取所有可用交易日列表（降序）"""
    try:
        dates = db_manager.get_available_dates()
        return jsonify({
            'status': 'success',
            'data': dates
        })
    except Exception as e:
        logger.error(f"获取日期列表失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/symbols')
def get_symbols():
    """获取可用标的列表"""
    try:
        # 支持按日期过滤（与模块5保持一致：先选日期，再按日期获取标的）
        date = request.args.get('date')
        if date:
            symbols = db_manager.get_symbols_by_date(date)
        else:
            symbols = db_manager.get_available_symbols()
        return jsonify({
            'status': 'success',
            'data': symbols
        })
    except Exception as e:
        logger.error(f"获取标的列表失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/klines_proxy')
def klines_proxy():
    """代理模块5的 /api/klines 接口，避免跨域问题"""
    try:
        symbol = request.args.get('symbol')
        interval = request.args.get('interval', '1m')
        start = request.args.get('start')
        end = request.args.get('end')
        factors = request.args.get('factors', '')

        if not symbol:
            return jsonify({'status': 'error', 'message': '缺少参数: symbol'}), 400

        # 目标地址（可按需改为配置项）
        base_url = 'http://127.0.0.1:8005'
        query = {
            'symbol': symbol,
            'interval': interval
        }
        if start:
            query['start'] = start
        if end:
            query['end'] = end
        if factors:
            query['factors'] = factors

        url = f"{base_url}/api/klines?{urllib.parse.urlencode(query)}"

        # 允许不校验证书（http不涉及）
        ctx = ssl.create_default_context()
        try:
            with urllib.request.urlopen(url, context=ctx, timeout=10) as resp:
                data = resp.read()
                # 直接透传模块5的JSON
                return app.response_class(response=data, status=200, mimetype='application/json')
        except Exception as e:
            logger.error(f"代理调用模块5失败: {e}")
            return jsonify({'status': 'error', 'message': f'调用模块5失败: {e}'}), 502

    except Exception as e:
        logger.error(f"klines_proxy 异常: {e}")
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/date_range')
def get_date_range():
    """获取标的数据时间范围"""
    symbol = request.args.get('symbol')
    
    if not symbol:
        return jsonify({
            'status': 'error',
            'message': '缺少symbol参数'
        }), 400
        
    try:
        date_range = db_manager.get_date_range(symbol)
        
        if date_range:
            return jsonify({
                'status': 'success',
                'data': {
                    'start': date_range['start'].isoformat(),
                    'end': date_range['end'].isoformat()
                }
            })
        else:
            return jsonify({
                'status': 'error',
                'message': '未找到数据'
            }), 404
            
    except Exception as e:
        logger.error(f"获取时间范围失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/strategies')
def get_strategies():
    """获取可用策略列表"""
    strategies = [
        {
            'id': 'factor_composite',
            'name': '因子综合策略',
            'description': '基于多个因子加权生成交易信号',
            'params': {
                'start_threshold': 0.7,
                'close_threshold': 0.6
            }
        },
        {
            'id': 'simple_ma',
            'name': '简单均线策略',
            'description': '快线上穿慢线买入，下穿卖出',
            'params': {
                'fast_period': 5,
                'slow_period': 20
            }
        },
        {
            'id': 'momentum',
            'name': '动量策略',
            'description': '价格突破近期高点买入',
            'params': {
                'lookback_period': 20,
                'breakout_pct': 0.02
            }
        }
    ]
    
    return jsonify({
        'status': 'success',
        'data': strategies
    })

@app.route('/api/run_backtest', methods=['POST'])
def run_backtest():
    """运行回测"""
    try:
        params = request.get_json()
        
        # 验证参数
        required = ['symbol', 'start_date', 'end_date', 'strategy_id']
        for field in required:
            if field not in params:
                return jsonify({
                    'status': 'error',
                    'message': f'缺少必需参数: {field}'
                }), 400
        
        symbol = params['symbol']
        start_date = params['start_date']
        end_date = params['end_date']
        strategy_id = params['strategy_id']
        strategy_params = params.get('strategy_params', {})
        
        logger.info(f"开始回测: {symbol}, {start_date} - {end_date}, 策略={strategy_id}")
        
        # 加载数据
        price_data = db_manager.get_l1_data(symbol, start_date, end_date)
        
        if price_data.empty:
            return jsonify({
                'status': 'error',
                'message': '未找到价格数据'
            }), 404
        
        # 设置时间索引
        price_data.set_index('push_time', inplace=True)
        
        # 创建策略实例
        from backend.strategies import FactorCompositeStrategy, SimpleMAStrategy, MomentumStrategy
        
        if strategy_id == 'factor_composite':
            # 加载因子数据
            factor_data = db_manager.get_factor_values(symbol, start_date, end_date)
            
            if factor_data.empty:
                return jsonify({
                    'status': 'error',
                    'message': '未找到因子数据，请先运行Module 3计算因子'
                }), 404
            
            # 使用配置中的因子权重
            factor_weights = config['strategy']['surge_monitor']['factor_weights']
            strategy_params['factor_weights'] = factor_weights
            strategy = FactorCompositeStrategy(strategy_params)
            
            # 生成信号
            signals = strategy.generate_signals(price_data, factor_data)
            
        elif strategy_id == 'simple_ma':
            strategy = SimpleMAStrategy(strategy_params)
            signals = strategy.generate_signals(price_data)
            
        elif strategy_id == 'momentum':
            strategy = MomentumStrategy(strategy_params)
            signals = strategy.generate_signals(price_data)
            
        else:
            return jsonify({
                'status': 'error',
                'message': f'未知策略: {strategy_id}'
            }), 400
        
        # 运行回测
        result = backtest_engine.run_backtest(price_data, signals, strategy.name)
        
        # 保存结果到数据库（可选）
        if params.get('save_result', True):
            result_data = {
                'backtest_name': f"{strategy.name}_{symbol}_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
                'symbol': symbol,
                'start_date': start_date,
                'end_date': end_date,
                'initial_capital': config['backtest']['initial_capital'],
                'final_capital': result['metrics']['total_return'] * config['backtest']['initial_capital'] + config['backtest']['initial_capital'],
                'total_return': result['metrics']['total_return'],
                'sharpe_ratio': result['metrics']['sharpe_ratio'],
                'max_drawdown': result['metrics']['max_drawdown'],
                'win_rate': result['metrics']['win_rate'],
                'total_trades': result['metrics']['total_trades'],
                'win_trades': result['metrics']['win_trades'],
                'lose_trades': result['metrics']['lose_trades'],
                'avg_win': result['metrics']['avg_win'],
                'avg_loss': result['metrics']['avg_loss'],
                'profit_factor': result['metrics']['profit_factor'],
                'config': params,
                'trades': result['trades'],
                'equity_curve': result['equity_curve']
            }
            
            backtest_id = db_manager.save_backtest_result(result_data)
            result['backtest_id'] = backtest_id
        
        # 格式化返回数据
        return jsonify({
            'status': 'success',
            'data': {
                'metrics': result['metrics'],
                'trades': result['trades'],  # 完整交易记录
                'equity_curve': result['equity_curve'],  # 完整资金曲线
                'backtest_id': result.get('backtest_id')
            }
        })
        
    except Exception as e:
        logger.error(f"回测失败: {e}", exc_info=True)
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/backtest_result/<int:backtest_id>')
def get_backtest_result(backtest_id):
    """获取回测结果详情"""
    # 这里简化实现，实际应从数据库读取
    return jsonify({
        'status': 'error',
        'message': '功能开发中'
    }), 501

if __name__ == '__main__':
    try:
        initialize_components()
        
        host = config['web']['host']
        port = config['web']['port']
        debug = config['web']['debug']
        
        logger.info(f"启动Module 4回测系统: http://{host}:{port}")
        app.run(host=host, port=port, debug=debug)
        
    except Exception as e:
        logger.error(f"启动失败: {e}")
        raise

