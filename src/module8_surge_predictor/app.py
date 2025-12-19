#!/usr/bin/env python
# coding: utf-8
"""
Module 8: 拉升预测引擎 - Flask主应用
端口: 8008
"""
import logging
import yaml
from flask import Flask, render_template, jsonify, request
from flask_cors import CORS
from pathlib import Path
import threading
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 创建Flask应用
app = Flask(__name__, 
            template_folder='web/templates',
            static_folder='web/static',
            static_url_path='/static')
CORS(app)

# 全局变量
config = None
db_manager = None
predictor = None
stream_processor = None
signal_emitter = None
processor_thread = None
score_engine = None
score_engine_thread = None
training_status = {'is_training': False, 'progress': 0, 'epoch': 0}
backtest_results = {}  # {backtest_id: result_dict}
auto_start_enabled = False  # 自动启动功能开关
optimization_manager = None  # 优化任务管理器

def load_config():
    """加载配置文件"""
    try:
        config_path = Path(__file__).parent / 'configs' / 'module8_config.yaml'
        with open(config_path, 'r', encoding='utf-8') as f:
            cfg = yaml.safe_load(f)
        logger.info("✓ 配置文件加载成功")
        return cfg
    except Exception as e:
        logger.error(f"✗ 加载配置文件失败: {e}")
        return None


def initialize_components():
    """初始化组件"""
    global config, db_manager, predictor, signal_emitter, score_engine, score_engine_thread, optimization_manager
    
    try:
        config = load_config()
        if not config:
            return False
        
        # 初始化数据库管理器
        from backend.db_manager import DatabaseManager
        db_manager = DatabaseManager()
        logger.info("✓ 数据库管理器初始化完成")
        
        # 初始化信号推送器
        from backend.realtime.signal_emitter import SignalEmitter
        signal_emitter = SignalEmitter()
        logger.info("✓ 信号推送器初始化完成")
        
        # 尝试加载已训练的模型
        model_path = Path('models') / 'surge_predictor_best.pth'
        if model_path.exists():
            from backend.model.predictor import RealtimePredictor
            from backend.model.lstm_attention import SurgePredictor
            
            predictor = RealtimePredictor.load_from_checkpoint(
                str(model_path),
                SurgePredictor,
                device='cpu'
            )
            logger.info("✓ 模型加载成功")
            
            # 自动启动得分引擎（如果配置启用）
            if config.get('scoring', {}).get('auto_start', False):
                try:
                    from backend.realtime.score_engine import ScoreEngine
                    
                    score_engine = ScoreEngine(
                        predictor=predictor,
                        db_manager=db_manager,
                        config=config.get('scoring', {}),
                        signal_emitter=signal_emitter
                    )
                    
                    score_engine_thread = threading.Thread(
                        target=score_engine.start,
                        daemon=True
                    )
                    score_engine_thread.start()
                    
                    logger.info("✓ 得分引擎已自动启动")
                except Exception as e:
                    logger.error(f"✗ 自动启动得分引擎失败: {e}")
                    import traceback
                    traceback.print_exc()
                    
            # 初始化优化管理器
            try:
                from backend.optimization_manager import OptimizationManager
                from backend.score_calculator import ScoreCalculator
                
                score_calculator = ScoreCalculator(config=config.get('scoring', {}))
                optimization_manager = OptimizationManager(
                    db_manager=db_manager,
                    score_calculator=score_calculator,
                    config=config
                )
                logger.info("✓ 优化管理器初始化完成")
            except Exception as e:
                logger.error(f"✗ 优化管理器初始化失败: {e}")
                import traceback
                traceback.print_exc()
        else:
            logger.warning("⚠️ 未找到训练好的模型，请先运行 train.py")
            predictor = None
        
        return True
        
    except Exception as e:
        logger.error(f"✗ 组件初始化失败: {e}")
        import traceback
        traceback.print_exc()
        return False


# ==================== 路由 ====================

@app.route('/')
def index():
    """实时监控主页"""
    return render_template('index.html')


@app.route('/training')
def training():
    """模型训练页面"""
    return render_template('training.html')


@app.route('/backtest')
def backtest():
    """回测分析页面"""
    return render_template('backtest.html')


@app.route('/signals')
def signals():
    """信号汇总页面"""
    return render_template('signals.html')


@app.route('/trading-signals')
def trading_signals():
    """信号监控与回测综合页面"""
    return render_template('trading_signals.html')


@app.route('/weights')
def weights_page():
    """权重调整页面"""
    return render_template('weights.html')


@app.route('/api/model/info', methods=['GET'])
def get_model_info():
    """获取模型信息"""
    global predictor
    if predictor is None:
        return jsonify({
            'status': 'error',
            'message': '模型未加载'
        }), 404
    
    # 性能统计
    perf_stats = predictor.get_performance_stats()
    
    return jsonify({
        'status': 'success',
        'model': {
            'name': 'SurgePredictor',
            'input_dim': predictor.model.input_dim,
            'hidden_dim': predictor.model.hidden_dim,
            'device': predictor.device
        },
        'performance': perf_stats
    })


@app.route('/api/predict/single', methods=['POST'])
def predict_single():
    """单次预测"""
    global predictor, db_manager, config
    if predictor is None:
        return jsonify({
            'status': 'error',
            'message': '模型未加载'
        }), 404
    
    try:
        if not request.is_json:
            return jsonify({
                'status': 'error',
                'message': '请求必须是JSON格式'
            }), 400
        
        data = request.json
        if not data:
            return jsonify({
                'status': 'error',
                'message': '请求体不能为空'
            }), 400
        
        features = data.get('features')  # [seq_len, num_factors]
        
        if not features:
            return jsonify({
                'status': 'error',
                'message': '缺少features参数'
            }), 400
        
        import numpy as np
        features = np.array(features)
        
        # 预测
        result = predictor.predict_with_confidence(features)
        
        return jsonify({
            'status': 'success',
            'prediction': result
        })
        
    except Exception as e:
        logger.error(f"预测失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/realtime/start', methods=['POST'])
def start_realtime():
    """启动实时预测"""
    global stream_processor, processor_thread, predictor
    
    if predictor is None:
        return jsonify({
            'status': 'error',
            'message': '模型未加载'
        }), 404
    
    if stream_processor and stream_processor.is_running:
        return jsonify({
            'status': 'error',
            'message': '实时预测已在运行'
        }), 400
    
    try:
        from backend.realtime.stream_processor import StreamProcessor
        from backend.data.feature_builder import FeatureBuilder
        
        # 创建特征构建器
        feature_builder = FeatureBuilder(
            db_manager=db_manager,
            factor_names=config['factors']['core_factors'],
            seq_length=config['model']['seq_length']
        )
        
        # 加载scaler
        scaler_path = Path('models') / 'scaler.pkl'
        if scaler_path.exists():
            feature_builder.load_scaler(str(scaler_path))
        
        # 创建流处理器
        stream_processor = StreamProcessor(
            predictor=predictor,
            db_manager=db_manager,
            feature_builder=feature_builder,
            config=config['realtime'],
            signal_emitter=signal_emitter
        )
        
        # 在后台线程启动
        data = request.json or {}
        symbols = data.get('symbols')  # 可选，指定监控标的
        
        processor_thread = threading.Thread(
            target=stream_processor.start,
            args=(symbols,),
            daemon=True
        )
        processor_thread.start()
        
        return jsonify({
            'status': 'success',
            'message': '实时预测已启动'
        })
        
    except Exception as e:
        logger.error(f"启动实时预测失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/realtime/stop', methods=['POST'])
def stop_realtime():
    """停止实时预测"""
    global stream_processor
    
    if not stream_processor or not stream_processor.is_running:
        return jsonify({
            'status': 'error',
            'message': '实时预测未运行'
        }), 400
    
    stream_processor.stop()
    
    return jsonify({
        'status': 'success',
        'message': '实时预测已停止'
    })


@app.route('/api/realtime/status', methods=['GET'])
def get_realtime_status():
    """获取实时预测状态"""
    global auto_start_enabled
    
    from backend.trading_time_filter import TradingTimeFilter
    
    now = datetime.now()
    is_trading_time = TradingTimeFilter.is_trading_time(now)
    is_trading_day = TradingTimeFilter.is_trading_day(now)
    next_trading_time = TradingTimeFilter.get_next_trading_time(now)
    
    if not stream_processor:
        return jsonify({
            'status': 'success',
            'realtime': {
                'is_running': False,
                'is_trading_time': is_trading_time,
                'is_trading_day': is_trading_day,
                'next_trading_time': next_trading_time.isoformat() if next_trading_time else None,
                'auto_start_enabled': auto_start_enabled
            }
        })
    
    status = stream_processor.get_status()
    status['is_trading_time'] = is_trading_time
    status['is_trading_day'] = is_trading_day
    status['next_trading_time'] = next_trading_time.isoformat() if next_trading_time else None
    status['auto_start_enabled'] = auto_start_enabled
    
    return jsonify({
        'status': 'success',
        'realtime': status
    })


@app.route('/api/realtime/auto-start-status', methods=['GET'])
def get_auto_start_status():
    """获取自动启动功能状态和交易时间信息"""
    global auto_start_enabled
    
    from backend.trading_time_filter import TradingTimeFilter
    
    now = datetime.now()
    is_trading_time = TradingTimeFilter.is_trading_time(now)
    is_trading_day = TradingTimeFilter.is_trading_day(now)
    next_trading_time = TradingTimeFilter.get_next_trading_time(now)
    
    return jsonify({
        'status': 'success',
        'auto_start': {
            'enabled': auto_start_enabled,
            'is_trading_time': is_trading_time,
            'is_trading_day': is_trading_day,
            'next_trading_time': next_trading_time.isoformat() if next_trading_time else None,
            'current_time': now.isoformat()
        }
    })


@app.route('/api/realtime/set-auto-start', methods=['POST'])
def set_auto_start():
    """设置自动启动功能的开关"""
    global auto_start_enabled
    
    try:
        data = request.json or {}
        enabled = data.get('enabled', False)
        
        auto_start_enabled = bool(enabled)
        
        return jsonify({
            'status': 'success',
            'message': f'自动启动功能已{"启用" if auto_start_enabled else "禁用"}',
            'auto_start_enabled': auto_start_enabled
        })
    except Exception as e:
        logger.error(f"设置自动启动失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/signals/today-summary', methods=['GET'])
def get_today_summary():
    """获取今日预测标的的汇总信息"""
    if not db_manager:
        return jsonify({
            'status': 'error',
            'message': '数据库未连接'
        }), 500
    
    try:
        from datetime import datetime, timedelta
        import pandas as pd
        
        # 获取参数
        limit = request.args.get('limit', 10, type=int)
        
        # 查询今日数据（从今天0点到现在）
        today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        
        conn = db_manager.get_connection()
        if not conn:
            return jsonify({
                'status': 'error',
                'message': '数据库连接失败'
            }), 500
        
        # 查询今日所有标的的信号汇总
        query = """
            SELECT 
                symbol,
                COUNT(*) as signal_count,
                AVG(composite_score) as avg_score,
                MAX(composite_score) as max_score,
                MAX(timestamp) as latest_time,
                MAX(CASE WHEN signal_type = 'BUY' THEN prob_surge ELSE NULL END) as max_buy_prob,
                MAX(CASE WHEN signal_type = 'SELL' THEN prob_end ELSE NULL END) as max_sell_prob
            FROM surge_predictions
            WHERE timestamp >= %s
            GROUP BY symbol
            ORDER BY avg_score DESC NULLS LAST, signal_count DESC
            LIMIT %s
        """
        
        df = pd.read_sql(query, conn, params=(today_start, limit))
        
        # 转换为字典列表
        summary = []
        for idx, row in df.iterrows():
            item = {
                'symbol': row['symbol'],
                'signal_count': int(row['signal_count']),
                'avg_score': float(row['avg_score']) if pd.notna(row['avg_score']) else 0.0,
                'max_score': float(row['max_score']) if pd.notna(row['max_score']) else 0.0,
                'latest_time': row['latest_time'].isoformat() if pd.notna(row['latest_time']) else None,
                'max_buy_prob': float(row['max_buy_prob']) if pd.notna(row['max_buy_prob']) else None,
                'max_sell_prob': float(row['max_sell_prob']) if pd.notna(row['max_sell_prob']) else None
            }
            summary.append(item)
        
        return jsonify({
            'status': 'success',
            'summary': summary,
            'count': len(summary),
            'date': today_start.strftime('%Y-%m-%d')
        })
    
    except Exception as e:
        logger.error(f"获取今日汇总失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/signals/history', methods=['GET'])
def get_signal_history():
    """获取信号历史"""
    if not signal_emitter:
        return jsonify({
            'status': 'error',
            'message': '信号推送器未初始化'
        }), 404
    
    limit = request.args.get('limit', 100, type=int)
    
    history = signal_emitter.get_signal_history(limit=limit)
    
    return jsonify({
        'status': 'success',
        'signals': history,
        'count': len(history)
    })


@app.route('/api/signals/stats', methods=['GET'])
def get_signal_stats():
    """获取信号统计"""
    if not signal_emitter:
        return jsonify({
            'status': 'error',
            'message': '信号推送器未初始化'
        }), 404
    
    stats = signal_emitter.get_stats()
    
    return jsonify({
        'status': 'success',
        'stats': stats
    })


@app.route('/api/signals/grouped', methods=['GET'])
def get_signals_grouped():
    """获取按标的分组的信号"""
    if not db_manager:
        return jsonify({
            'status': 'error',
            'message': '数据库管理器未初始化'
        }), 500
    
    try:
        # 获取参数
        start_date_str = request.args.get('start_date')
        end_date_str = request.args.get('end_date')
        signal_types_str = request.args.get('signal_types')  # 逗号分隔：BUY,SELL
        
        # 解析日期
        from datetime import datetime, timedelta
        start_date = None
        end_date = None
        
        if start_date_str:
            start_date = datetime.fromisoformat(start_date_str)
        else:
            # 默认最近7天
            start_date = datetime.now() - timedelta(days=7)
        
        if end_date_str:
            end_date = datetime.fromisoformat(end_date_str)
        else:
            end_date = datetime.now()
        
        # 解析信号类型
        signal_types = None
        if signal_types_str:
            signal_types = [s.strip() for s in signal_types_str.split(',')]
        
        # 查询数据
        data = db_manager.get_signals_grouped(
            start_date=start_date,
            end_date=end_date,
            signal_types=signal_types
        )
        
        return jsonify({
            'status': 'success',
            'data': data,
            'count': len(data),
            'filters': {
                'start_date': start_date.isoformat(),
                'end_date': end_date.isoformat(),
                'signal_types': signal_types
            }
        })
    
    except Exception as e:
        logger.error(f"获取分组信号失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/signals/detail/<symbol>', methods=['GET'])
def get_signal_detail(symbol):
    """获取单个标的的信号详情"""
    if not db_manager:
        return jsonify({
            'status': 'error',
            'message': '数据库管理器未初始化'
        }), 500
    
    try:
        # 获取参数
        start_date_str = request.args.get('start_date')
        end_date_str = request.args.get('end_date')
        
        # 解析日期
        from datetime import datetime, timedelta
        start_date = None
        end_date = None
        
        if start_date_str:
            start_date = datetime.fromisoformat(start_date_str)
        else:
            start_date = datetime.now() - timedelta(days=7)
        
        if end_date_str:
            end_date = datetime.fromisoformat(end_date_str)
        else:
            end_date = datetime.now()
        
        # 查询数据
        signals = db_manager.get_signal_detail(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date
        )
        
        return jsonify({
            'status': 'success',
            'symbol': symbol,
            'signals': signals,
            'count': len(signals)
        })
    
    except Exception as e:
        logger.error(f"获取信号详情失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/signals/performance', methods=['GET'])
def get_signal_performance():
    """评估信号表现"""
    if not db_manager:
        return jsonify({
            'status': 'error',
            'message': '数据库管理器未初始化'
        }), 500
    
    try:
        from datetime import datetime, timedelta
        
        # 获取参数
        days = request.args.get('days', 7, type=int)
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        conn = db_manager.get_connection()
        if not conn:
            return jsonify({
                'status': 'error',
                'message': '数据库连接失败'
            }), 500
        
        # 查询买入信号表现
        buy_query = """
            SELECT 
                COUNT(*) as total_count,
                AVG(signal_strength) as avg_strength,
                COUNT(*) FILTER (WHERE pnl_if_acted > 0) as profitable_count,
                AVG(pnl_if_acted) FILTER (WHERE pnl_if_acted IS NOT NULL) as avg_pnl,
                AVG(pnl_if_acted) FILTER (WHERE pnl_if_acted > 0) as avg_profit,
                AVG(pnl_if_acted) FILTER (WHERE pnl_if_acted < 0) as avg_loss
            FROM surge_predictions
            WHERE signal_type = 'BUY'
              AND timestamp >= %s
              AND timestamp <= %s
        """
        
        import pandas as pd
        buy_df = pd.read_sql(buy_query, conn, params=(start_date, end_date))
        buy_perf = buy_df.iloc[0].to_dict() if not buy_df.empty else {}
        
        # 查询卖出信号表现
        sell_query = """
            SELECT 
                COUNT(*) as total_count,
                AVG(signal_strength) as avg_strength,
                COUNT(*) FILTER (WHERE pnl_if_acted > 0) as profitable_count,
                AVG(pnl_if_acted) FILTER (WHERE pnl_if_acted IS NOT NULL) as avg_pnl
            FROM surge_predictions
            WHERE signal_type = 'SELL'
              AND timestamp >= %s
              AND timestamp <= %s
        """
        
        sell_df = pd.read_sql(sell_query, conn, params=(start_date, end_date))
        sell_perf = sell_df.iloc[0].to_dict() if not sell_df.empty else {}
        
        # 计算胜率
        buy_win_rate = 0.0
        if buy_perf.get('total_count', 0) > 0:
            buy_win_rate = (buy_perf.get('profitable_count', 0) / buy_perf.get('total_count', 1))
        
        result = {
            'buy_signal_performance': {
                'total_signals': int(buy_perf.get('total_count', 0)),
                'avg_strength': float(buy_perf.get('avg_strength', 0)) if buy_perf.get('avg_strength') else 0.0,
                'win_rate': float(buy_win_rate),
                'avg_pnl': float(buy_perf.get('avg_pnl', 0)) if buy_perf.get('avg_pnl') else 0.0,
                'avg_profit': float(buy_perf.get('avg_profit', 0)) if buy_perf.get('avg_profit') else 0.0,
                'avg_loss': float(buy_perf.get('avg_loss', 0)) if buy_perf.get('avg_loss') else 0.0
            },
            'sell_signal_performance': {
                'total_signals': int(sell_perf.get('total_count', 0)),
                'avg_strength': float(sell_perf.get('avg_strength', 0)) if sell_perf.get('avg_strength') else 0.0,
                'avg_pnl': float(sell_perf.get('avg_pnl', 0)) if sell_perf.get('avg_pnl') else 0.0
            },
            'period': {
                'start_date': start_date.isoformat(),
                'end_date': end_date.isoformat(),
                'days': days
            }
        }
        
        return jsonify({
            'status': 'success',
            'performance': result
        })
    
    except Exception as e:
        logger.error(f"评估信号表现失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/database/symbols', methods=['GET'])
def get_available_symbols():
    """获取可用标的"""
    if not db_manager:
        return jsonify({
            'status': 'error',
            'message': '数据库未连接'
        }), 404
    
    days = request.args.get('days', 7, type=int)
    
    symbols = db_manager.get_available_symbols(days=days)
    
    return jsonify({
        'status': 'success',
        'symbols': symbols,
        'count': len(symbols)
    })


@app.route('/api/train/start', methods=['POST'])
def start_training():
    """启动模型训练"""
    global training_status, predictor
    
    if training_status['is_training']:
        return jsonify({
            'status': 'error',
            'message': '训练正在进行中'
        }), 400
    
    try:
        data = request.json or {}
        symbols = data.get('symbols', [])
        days = data.get('days', 7)
        epochs = data.get('epochs', 50)
        
        # 启动训练线程
        def train_worker():
            global training_status, predictor
            try:
                import subprocess
                import sys
                import re
                
                training_status = {
                    'is_training': True, 
                    'progress': 0, 
                    'epoch': 0,
                    'status': 'running',
                    'error': None,
                    'logs': []
                }
                
                # 调用训练脚本
                cmd = ['python', 'train.py', '--days', str(days)]
                if symbols:
                    cmd.extend(['--symbols', ','.join(symbols)])
                
                # 注意: epochs 参数从配置文件读取，不作为命令行参数传递
                
                logger.info(f"启动训练命令: {' '.join(cmd)}")
                
                # 记录时间范围到状态
                from backend.trading_time_filter import TradingTimeFilter
                training_end_time = TradingTimeFilter.get_valid_training_end_time()
                training_status['training_time_range'] = {
                    'end': training_end_time.isoformat(),
                    'start': (training_end_time - timedelta(days=days)).isoformat()
                }
                logger.info(f"训练时间范围: {training_status['training_time_range']}")
                
                # Windows下需要特殊处理
                if sys.platform == 'win32':
                    process = subprocess.Popen(
                        cmd,
                        cwd=Path(__file__).parent,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,  # 合并stderr到stdout
                        text=True,
                        bufsize=1,
                        universal_newlines=True
                    )
                else:
                    process = subprocess.Popen(
                        cmd,
                        cwd=Path(__file__).parent,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        bufsize=1
                    )
                
                # 实时读取输出
                logs = []
                for line in iter(process.stdout.readline, ''):
                    if not line:
                        break
                    line = line.rstrip()
                    logs.append(line)
                    logger.info(f"[训练] {line}")
                    
                    # 更新状态（保留最后50行）
                    training_status['logs'] = logs[-50:]
                    
                    # 解析epoch进度（如果输出包含）
                    if 'Epoch' in line and '/' in line:
                        try:
                            match = re.search(r'Epoch (\d+)/(\d+)', line)
                            if match:
                                current_epoch = int(match.group(1))
                                total_epochs = int(match.group(2))
                                training_status['epoch'] = current_epoch
                                training_status['progress'] = int(current_epoch / total_epochs * 100)
                        except:
                            pass
                
                process.wait()
                
                # 检查返回码
                if process.returncode != 0:
                    # 训练失败
                    error_msg = '\n'.join(logs[-20:]) if logs else '训练失败'
                    training_status['is_training'] = False
                    training_status['status'] = 'failed'
                    training_status['error'] = error_msg
                    logger.error(f"训练失败，返回码: {process.returncode}")
                    logger.error(f"错误输出: {error_msg[:500]}")
                    return
                
                # 训练成功
                training_status['is_training'] = False
                training_status['progress'] = 100
                training_status['status'] = 'completed'
                
                # 重新加载模型
                model_path = Path(__file__).parent / 'models' / 'surge_predictor_best.pth'
                if model_path.exists():
                    from backend.model.predictor import RealtimePredictor
                    from backend.model.lstm_attention import SurgePredictor
                    predictor = RealtimePredictor.load_from_checkpoint(
                        str(model_path),
                        SurgePredictor,
                        device='cpu'
                    )
                    logger.info("✓ 训练完成，模型已重新加载")
                else:
                    training_status['error'] = "训练完成但未找到模型文件"
                    logger.warning("训练完成但未找到模型文件")
                
            except subprocess.TimeoutExpired:
                logger.error("训练超时（>1小时）")
                training_status['is_training'] = False
                training_status['status'] = 'timeout'
                training_status['error'] = "训练超时"
            except Exception as e:
                logger.error(f"训练异常: {e}")
                import traceback
                error_details = traceback.format_exc()
                training_status['is_training'] = False
                training_status['status'] = 'error'
                training_status['error'] = str(e)
                training_status['error_details'] = error_details
        
        thread = threading.Thread(target=train_worker, daemon=True)
        thread.start()
        
        return jsonify({
            'status': 'success',
            'message': '训练已启动'
        })
        
    except Exception as e:
        logger.error(f"启动训练失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/train/status', methods=['GET'])
def get_train_status():
    """获取训练状态"""
    return jsonify({
        'status': 'success',
        'training': training_status
    })


@app.route('/api/train/stop', methods=['POST'])
def stop_training():
    """停止训练"""
    global training_status
    
    if not training_status['is_training']:
        return jsonify({
            'status': 'error',
            'message': '当前没有正在进行的训练'
        }), 400
    
    # 实际实现需要更复杂的进程管理
    training_status['is_training'] = False
    
    return jsonify({
        'status': 'success',
        'message': '训练停止请求已发送'
    })


@app.route('/api/backtest/run', methods=['POST'])
def run_backtest():
    """运行回测"""
    global backtest_results, predictor, db_manager, config
    
    if not predictor:
        return jsonify({
            'status': 'error',
            'message': '模型未加载'
        }), 404
    
    try:
        if not request.is_json:
            return jsonify({
                'status': 'error',
                'message': '请求必须是JSON格式'
            }), 400
        
        data = request.json or {}
        symbols = data.get('symbols', [])
        start_date = data.get('start_date')
        end_date = data.get('end_date')
        
        # 获取策略参数
        strategy_name = data.get('strategy_name', '平衡策略')
        strategy_key = data.get('strategy_key', 'balanced')
        surge_threshold = data.get('surge_threshold', 0.70)
        end_threshold = data.get('end_threshold', 0.60)
        stop_loss = data.get('stop_loss', -0.015)
        max_position_pct = data.get('max_position_pct', 0.3)
        
        from datetime import datetime
        import uuid
        from backend.backtest.surge_backtester import SurgeBacktester
        from backend.data.feature_builder import FeatureBuilder
        from backend.data.label_generator import LabelGenerator
        
        # 生成回测ID
        backtest_id = str(uuid.uuid4())[:8]
        
        # 回测配置（使用用户选择的策略参数）
        backtest_config = {
            'initial_capital': config.get('backtest', {}).get('initial_capital', 100000),
            'max_position_pct': max_position_pct,
            'stop_loss': stop_loss,
            'commission_rate': config.get('backtest', {}).get('commission_rate', 0.0003),
            'slippage': config.get('backtest', {}).get('slippage', 0.0001)
        }
        
        # 创建回测器
        backtester = SurgeBacktester(backtest_config)
        
        # 设置策略阈值
        backtester.surge_threshold = surge_threshold
        backtester.end_threshold = end_threshold
        
        # 获取标的列表
        if not symbols:
            symbols = db_manager.get_available_symbols(days=7)[:5]
        
        # 构建特征数据
        feature_builder = FeatureBuilder(
            db_manager=db_manager,
            factor_names=config['factors']['core_factors'],
            seq_length=config['model']['seq_length']
        )
        
        features_data = {}
        price_data = {}
        
        for symbol in symbols:
            features, timestamps = feature_builder.build_features(
                symbol=symbol,
                start_time=start_date,
                end_time=end_date
            )
            
            if features is not None and len(features) > 0:
                features_data[symbol] = features
                
                # 获取价格数据
                price_df = db_manager.get_market_data(
                    symbol=symbol,
                    start_time=start_date,
                    end_time=end_date
                )
                price_data[symbol] = price_df
        
        # 运行回测
        if features_data:
            all_timestamps = sorted(set([
                ts for symbol_data in price_data.values()
                for ts in symbol_data['timestamp'].tolist()
            ]))
            
            result = backtester.run(
                predictor=predictor,
                features_data=features_data,
                price_data=price_data,
                timestamps=all_timestamps
            )
            
            # 获取详细结果
            pnl_curve = backtester.get_pnl_curve()
            signal_perf = backtester.get_signal_performance()
            trades_summary = backtester.get_trades_summary()
            
            # 保存结果（包含策略信息）
            backtest_results[backtest_id] = {
                'id': backtest_id,
                'timestamp': datetime.now().isoformat(),
                'symbols': symbols,
                'strategy': {
                    'name': strategy_name,
                    'key': strategy_key,
                    'surge_threshold': surge_threshold,
                    'end_threshold': end_threshold,
                    'stop_loss': stop_loss,
                    'max_position_pct': max_position_pct
                },
                'metrics': result['metrics'],
                'trades': result['trades'],
                'pnl_curve': pnl_curve.to_dict('records') if not pnl_curve.empty else [],
                'signal_performance': signal_perf,
                'trades_summary': trades_summary
            }
            
            return jsonify({
                'status': 'success',
                'backtest_id': backtest_id,
                'strategy': strategy_name,
                'metrics': result['metrics']
            })
        else:
            return jsonify({
                'status': 'error',
                'message': '没有可用的特征数据'
            }), 400
        
    except Exception as e:
        logger.error(f"回测失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/backtest/results/<backtest_id>', methods=['GET'])
def get_backtest_results(backtest_id):
    """获取回测结果"""
    if backtest_id not in backtest_results:
        return jsonify({
            'status': 'error',
            'message': '回测结果不存在'
        }), 404
    
    return jsonify({
        'status': 'success',
        'result': backtest_results[backtest_id]
    })


@app.route('/api/backtest/pnl/<backtest_id>', methods=['GET'])
def get_backtest_pnl(backtest_id):
    """获取回测PnL曲线"""
    if backtest_id not in backtest_results:
        return jsonify({
            'status': 'error',
            'message': '回测结果不存在'
        }), 404
    
    return jsonify({
        'status': 'success',
        'pnl_curve': backtest_results[backtest_id]['pnl_curve']
    })


@app.route('/api/backtest/metrics/<backtest_id>', methods=['GET'])
def get_backtest_metrics(backtest_id):
    """获取回测风险指标"""
    if backtest_id not in backtest_results:
        return jsonify({
            'status': 'error',
            'message': '回测结果不存在'
        }), 404
    
    return jsonify({
        'status': 'success',
        'metrics': backtest_results[backtest_id]['metrics']
    })


@app.route('/api/backtest/signals/<backtest_id>', methods=['GET'])
def get_backtest_signals(backtest_id):
    """获取回测信号分析"""
    if backtest_id not in backtest_results:
        return jsonify({
            'status': 'error',
            'message': '回测结果不存在'
        }), 404
    
    return jsonify({
        'status': 'success',
        'signal_performance': backtest_results[backtest_id]['signal_performance']
    })


@app.route('/api/backtest/trade-signals/<backtest_id>', methods=['GET'])
def get_backtest_trade_signals(backtest_id):
    """获取回测中每笔交易对应的信号详情"""
    if backtest_id not in backtest_results:
        return jsonify({
            'status': 'error',
            'message': '回测结果不存在'
        }), 404
    
    try:
        result = backtest_results[backtest_id]
        trades = result.get('trades', [])
        
        # 为每笔交易关联信号
        trade_signals = []
        for trade in trades:
            symbol = trade.get('symbol')
            timestamp = trade.get('timestamp')
            action = trade.get('action')
            
            # 查询该时间点附近的信号
            signal_info = {
                'trade': trade,
                'signal': None
            }
            
            if symbol and timestamp and db_manager:
                from datetime import datetime, timedelta
                if isinstance(timestamp, str):
                    trade_time = datetime.fromisoformat(timestamp)
                else:
                    trade_time = timestamp
                
                # 查询前后10秒内的信号
                signals = db_manager.get_signal_detail(
                    symbol=symbol,
                    start_date=trade_time - timedelta(seconds=10),
                    end_date=trade_time + timedelta(seconds=10)
                )
                
                # 找到最接近的信号
                if signals:
                    # 根据交易类型筛选信号
                    matching_signals = [
                        s for s in signals 
                        if (action == 'BUY' and s['type'] == 'BUY') or 
                           (action == 'SELL' and s['type'] == 'SELL')
                    ]
                    
                    if matching_signals:
                        signal_info['signal'] = matching_signals[0]
                    elif signals:
                        # 如果没有匹配类型的，返回最近的
                        signal_info['signal'] = signals[0]
            
            trade_signals.append(signal_info)
        
        return jsonify({
            'status': 'success',
            'backtest_id': backtest_id,
            'trades': trade_signals,
            'count': len(trade_signals)
        })
    
    except Exception as e:
        logger.error(f"获取交易信号关联失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/monitor/active-symbols', methods=['GET'])
def get_active_symbols():
    """获取活跃标的列表"""
    if not db_manager:
        return jsonify({
            'status': 'error',
            'message': '数据库未连接'
        }), 404
    
    try:
        symbols = db_manager.get_available_symbols(days=1)
        return jsonify({
            'status': 'success',
            'symbols': symbols,
            'count': len(symbols)
        })
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/monitor/latest-predictions', methods=['GET'])
def get_latest_predictions():
    """获取最新预测结果"""
    if not signal_emitter:
        return jsonify({
            'status': 'error',
            'message': '信号推送器未初始化'
        }), 404
    
    # 获取最近的信号
    signals = signal_emitter.get_signal_history(limit=10)
    
    return jsonify({
        'status': 'success',
        'predictions': signals
    })


@app.route('/api/signals/active', methods=['GET'])
def get_active_signals():
    """获取活跃拉升信号"""
    if not signal_emitter:
        return jsonify({
            'status': 'error',
            'message': '信号推送器未初始化'
        }), 404
    
    # 获取活跃信号（最近5分钟的拉升或结束信号）
    from datetime import datetime, timedelta
    
    all_signals = signal_emitter.get_signal_history(limit=100)
    active_threshold = datetime.now() - timedelta(minutes=5)
    
    active_signals = []
    for sig in all_signals:
        try:
            sig_time = datetime.fromisoformat(sig.get('timestamp', ''))
            if sig_time > active_threshold:
                # 只保留拉升和结束信号
                if sig.get('signal_type') in ['surge', 'end']:
                    active_signals.append(sig)
        except:
            continue
    
    return jsonify({
        'status': 'success',
        'active_signals': active_signals,
        'count': len(active_signals)
    })


@app.route('/api/database/factors-available', methods=['GET'])
def get_factors_available():
    """获取因子数据可用性"""
    if not db_manager:
        return jsonify({
            'status': 'error',
            'message': '数据库未连接'
        }), 404
    
    try:
        symbol = request.args.get('symbol')
        
        if symbol:
            # 检查特定标的的因子数据
            count = db_manager.get_factor_data_count(symbol)
            return jsonify({
                'status': 'success',
                'symbol': symbol,
                'factor_count': count,
                'has_data': count > 0
            })
        else:
            # 返回所有标的的统计
            symbols = db_manager.get_available_symbols(days=7)
            availability = {}
            for sym in symbols:
                count = db_manager.get_factor_data_count(sym)
                availability[sym] = {
                    'count': count,
                    'has_data': count > 0
                }
            
            return jsonify({
                'status': 'success',
                'availability': availability
            })
    
    except Exception as e:
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/live_signals', methods=['GET'])
def api_get_live_signals():
    """直接从factor_values生成实时信号（简化版）"""
    import pandas as pd
    from datetime import datetime
    from backend.trading_time_filter import TradingTimeFilter
    
    logger.info(">>> api_get_live_signals 被调用")
    
    if not db_manager:
        return jsonify({'success': False, 'message': '数据库未连接'}), 500
    
    try:
        limit = request.args.get('limit', 20, type=int)
        is_trading = TradingTimeFilter.is_trading_time(datetime.now())
        
        conn = db_manager.get_connection()
        if not conn:
            return jsonify({'success': False, 'message': '数据库连接失败'}), 500
        
        conn.autocommit = True
        
        # 直接从 factor_values 查询
        query = """
            SELECT symbol, 
                   MAX(timestamp) as timestamp,
                   MAX(CASE WHEN factor_name = 'InstantReturn' THEN factor_value END) as instant_return,
                   MAX(CASE WHEN factor_name = 'BigOrderInflow' THEN factor_value END) as big_order_inflow,
                   MAX(CASE WHEN factor_name = 'VolumeImpulse' THEN factor_value END) as volume_impulse
            FROM factor_values
            WHERE timestamp > NOW() - INTERVAL '10 minutes'
            GROUP BY symbol
            HAVING COUNT(*) > 0
            ORDER BY MAX(timestamp) DESC
            LIMIT %s
        """
        
        df = pd.read_sql(query, conn, params=(limit,))
        logger.info(f"factor_values 查询返回 {len(df)} 行")
        
        signals = []
        for _, row in df.iterrows():
            instant_return = float(row['instant_return']) if pd.notna(row['instant_return']) else 0
            big_order = float(row['big_order_inflow']) if pd.notna(row['big_order_inflow']) else 0
            volume_impulse = float(row['volume_impulse']) if pd.notna(row['volume_impulse']) else 0
            
            # 简单评分
            basic_score = 50 + instant_return * 10 + big_order * 10 + min(volume_impulse / 1000, 20)
            basic_score = max(0, min(100, basic_score))
            signal_type = 'BUY' if basic_score >= 55 else 'HOLD'
            
            # 获取当前价格
            current_price = None
            try:
                cur = conn.cursor()
                cur.execute("""SELECT latest_price FROM market_data 
                              WHERE level2_symbol = %s AND level3_type = 'L1'
                              ORDER BY push_time DESC LIMIT 1""", (row['symbol'],))
                price_row = cur.fetchone()
                if price_row:
                    current_price = float(price_row[0])
                cur.close()
            except:
                pass
            
            signals.append({
                'symbol': row['symbol'],
                'timestamp': row['timestamp'].isoformat() if pd.notna(row['timestamp']) else datetime.now().isoformat(),
                'signal_type': signal_type,
                'composite_score': basic_score,
                'confidence': basic_score / 100,
                'current_price': current_price,
                'score_breakdown': {
                    'instant_return': instant_return,
                    'big_order_inflow': big_order,
                    'volume_impulse': volume_impulse
                },
                'source': 'live_factors'
            })
        
        db_manager.return_connection(conn)
        
        return jsonify({
            'success': True,
            'is_trading_time': is_trading,
            'signals': signals,
            'count': len(signals),
            'update_time': datetime.now().isoformat(),
            'source': 'factor_values'
        })
        
    except Exception as e:
        logger.error(f"live_signals 错误: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/realtime_signals', methods=['GET'])
def api_get_realtime_signals():
    """获取实时信号（供Module6使用）"""
    logger.info(">>> api_get_realtime_signals 被调用")
    if not db_manager:
        return jsonify({
            'success': False,
            'message': '数据库未连接'
        }), 500
    
    try:
        from datetime import datetime, timedelta
        from backend.trading_time_filter import TradingTimeFilter
        import pandas as pd
        
        # 获取参数
        min_score = request.args.get('min_score', 60, type=float)
        signal_type = request.args.get('signal_type', None, type=str)  # None表示所有类型
        limit = request.args.get('limit', 20, type=int)
        minutes = request.args.get('minutes', 10, type=int)  # 最近N分钟
        
        # 检查是否在交易时间
        is_trading = TradingTimeFilter.is_trading_time(datetime.now())
        
        # 查询最近N分钟的数据
        time_threshold = datetime.now() - timedelta(minutes=minutes)
        # 同时准备今天0点的时间阈值（作为fallback）
        today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        
        conn = db_manager.get_connection()
        if not conn:
            return jsonify({
                'success': False,
                'message': '数据库连接失败'
            }), 500
        
        # 设置查询超时（30秒）
        try:
            cursor = conn.cursor()
            cursor.execute("SET statement_timeout = '30s'")
            cursor.close()
        except Exception as e:
            logger.warning(f"设置查询超时失败: {e}")
        
        # 构建查询 - 简化版本，提高性能
        # 先查询最近的数据，如果数据量小则直接使用DISTINCT ON
        query = """
            SELECT DISTINCT ON (symbol)
                symbol,
                timestamp,
                signal_type,
                signal_strength,
                prob_surge,
                prob_end,
                current_price,
                composite_score,
                score_breakdown,
                top_factors,
                predicted_label
            FROM surge_predictions
            WHERE timestamp >= %s
              AND (composite_score IS NULL OR composite_score >= %s)
        """
        
        params = [time_threshold, min_score]
        
        # 如果指定了信号类型
        if signal_type:
            query += " AND signal_type = %s"
            params.append(signal_type)
        
        query += """
            ORDER BY symbol, timestamp DESC
            LIMIT %s
        """
        params.append(limit * 3)  # 多取一些，后续再限制
        
        try:
            logger.info(f"执行查询: minutes={minutes}, limit={limit}, time_threshold={time_threshold}")
            # 直接使用read_sql，pandas会自动处理
            df = pd.read_sql(query, conn, params=tuple(params))
            logger.info(f"查询完成，结果数: {len(df)}")
        except Exception as e:
            logger.error(f"查询失败: {e}")
            import traceback
            traceback.print_exc()
            df = pd.DataFrame()
        
        # 如果最近N分钟没有数据，尝试查询今天的所有数据
        if df.empty and minutes < 1440:  # 如果查询窗口小于24小时
            logger.info(f"最近{minutes}分钟没有信号，尝试查询今天的所有信号")
            # 使用简化的查询
            query_today = """
                SELECT DISTINCT ON (symbol)
                    symbol,
                    timestamp,
                    signal_type,
                    signal_strength,
                    prob_surge,
                    prob_end,
                    current_price,
                    composite_score,
                    score_breakdown,
                    top_factors,
                    predicted_label
                FROM surge_predictions
                WHERE timestamp >= %s
                  AND (composite_score >= %s OR composite_score IS NULL)
            """
            
            params_today = [today_start, min_score]
            
            if signal_type:
                query_today += " AND signal_type = %s"
                params_today.append(signal_type)
            
            query_today += """
                ORDER BY symbol, timestamp DESC
                LIMIT %s
            """
            
            params_today.append(limit * 3)
            
            try:
                df = pd.read_sql(query_today, conn, params=tuple(params_today))
            except Exception as e:
                logger.error(f"查询今天数据失败: {e}")
                df = pd.DataFrame()
            
            if not df.empty:
                logger.info(f"找到今天 {len(df)} 个信号")
            else:
                # 如果今天也没有数据，查询最近24小时的数据（至少显示一些信号）
                logger.info("今天没有信号，查询最近24小时的数据")
                last_24h = datetime.now() - timedelta(hours=24)
                # 使用简化的查询
                query_recent = """
                    SELECT DISTINCT ON (symbol)
                        symbol,
                        timestamp,
                        signal_type,
                        signal_strength,
                        prob_surge,
                        prob_end,
                        current_price,
                        composite_score,
                        score_breakdown,
                        top_factors,
                        predicted_label
                    FROM surge_predictions
                    WHERE timestamp >= %s
                      AND (composite_score >= %s OR composite_score IS NULL)
                """
                
                params_recent = [last_24h, min_score]
                
                if signal_type:
                    query_recent += " AND signal_type = %s"
                    params_recent.append(signal_type)
                
                query_recent += """
                    ORDER BY symbol, timestamp DESC
                    LIMIT %s
                """
                
                params_recent.append(limit * 3)
                
                try:
                    df = pd.read_sql(query_recent, conn, params=tuple(params_recent))
                except Exception as e:
                    logger.error(f"查询最近24小时数据失败: {e}")
                    df = pd.DataFrame()
                
                if not df.empty:
                    logger.info(f"找到最近24小时 {len(df)} 个信号")
        
        if df.empty:
            # 最终回退：从 factor_values 表获取活跃标的，生成基本信号
            logger.info("没有预测信号，从 factor_values 表生成基本信号")
            try:
                # 简化查询：先获取活跃标的
                fallback_query = """
                    SELECT symbol, 
                           MAX(timestamp) as timestamp,
                           MAX(CASE WHEN factor_name = 'InstantReturn' THEN factor_value END) as instant_return,
                           MAX(CASE WHEN factor_name = 'BigOrderInflow' THEN factor_value END) as big_order_inflow,
                           MAX(CASE WHEN factor_name = 'VolumeImpulse' THEN factor_value END) as volume_impulse
                    FROM factor_values
                    WHERE timestamp > NOW() - INTERVAL '10 minutes'
                    GROUP BY symbol
                    HAVING COUNT(*) > 0
                    ORDER BY MAX(timestamp) DESC
                    LIMIT %s
                """
                fallback_df = pd.read_sql(fallback_query, conn, params=(limit,))
                conn.commit()  # 防止事务挂起
                logger.info(f"factor_values 回退查询返回 {len(fallback_df)} 行")
                
                if not fallback_df.empty:
                    fallback_signals = []
                    for _, row in fallback_df.iterrows():
                        # 基于流式因子生成初步信号
                        instant_return = float(row['instant_return']) if pd.notna(row['instant_return']) else 0
                        big_order = float(row['big_order_inflow']) if pd.notna(row['big_order_inflow']) else 0
                        volume_impulse = float(row['volume_impulse']) if pd.notna(row['volume_impulse']) else 0
                        
                        # 简单评分：基于流式因子（50分基础 + 因子贡献）
                        basic_score = 50 + instant_return * 10 + big_order * 10 + volume_impulse * 5
                        basic_score = max(0, min(100, basic_score))
                        
                        # 只要有数据就显示，用分数决定信号类型
                        signal_type = 'BUY' if basic_score >= 55 else 'HOLD'
                        
                        # 尝试获取当前价格
                        current_price = None
                        try:
                            price_query = """
                                SELECT latest_price FROM market_data 
                                WHERE level2_symbol = %s AND level3_type = 'L1'
                                ORDER BY push_time DESC LIMIT 1
                            """
                            cursor = conn.cursor()
                            cursor.execute(price_query, (row['symbol'],))
                            price_row = cursor.fetchone()
                            if price_row:
                                current_price = float(price_row[0])
                            cursor.close()
                        except:
                            pass
                        
                        fallback_signals.append({
                            'symbol': row['symbol'],
                            'timestamp': row['timestamp'].isoformat() if pd.notna(row['timestamp']) else datetime.now().isoformat(),
                            'signal_type': signal_type,
                            'composite_score': basic_score,
                            'confidence': basic_score / 100,
                            'signal_strength': basic_score / 100,
                            'current_price': current_price,
                            'score_breakdown': {
                                'instant_return': instant_return,
                                'big_order_inflow': big_order,
                                'volume_impulse': volume_impulse
                            },
                            'top_factors': {},
                            'predicted_label': 1 if signal_type == 'BUY' else 0,
                            'source': 'factor_values_fallback'
                        })
                    
                    logger.info(f"从 factor_values 生成 {len(fallback_signals)} 个基本信号")
                    return jsonify({
                        'success': True,
                        'is_trading_time': is_trading,
                        'signals': fallback_signals,
                        'count': len(fallback_signals),
                        'update_time': datetime.now().isoformat(),
                        'source': 'factor_values_fallback'
                    })
            except Exception as fallback_err:
                logger.error(f"factor_values 回退也失败: {fallback_err}")
            
            return jsonify({
                'success': True,
                'is_trading_time': is_trading,
                'signals': [],
                'count': 0,
                'update_time': datetime.now().isoformat()
            })
        
        # 按综合得分排序并限制数量
        df = df.sort_values('composite_score', ascending=False).head(limit)
        
        # 转换为字典列表
        signals = []
        for idx, row in df.iterrows():
            # 计算置信度（使用prob_surge或prob_end）
            confidence = 0.0
            if row['signal_type'] == 'BUY' and pd.notna(row['prob_surge']):
                confidence = float(row['prob_surge'])
            elif row['signal_type'] == 'SELL' and pd.notna(row['prob_end']):
                confidence = float(row['prob_end'])
            
            signal = {
                'symbol': row['symbol'],
                'timestamp': row['timestamp'].isoformat() if pd.notna(row['timestamp']) else None,
                'signal_type': row['signal_type'],
                'composite_score': float(row['composite_score']) if pd.notna(row['composite_score']) else 0.0,
                'confidence': confidence,
                'signal_strength': float(row['signal_strength']) if pd.notna(row['signal_strength']) else 0.0,
                'current_price': float(row['current_price']) if pd.notna(row['current_price']) else None,
                'score_breakdown': row['score_breakdown'] if pd.notna(row['score_breakdown']) else {},
                'top_factors': row['top_factors'] if pd.notna(row['top_factors']) else {},
                'predicted_label': int(row['predicted_label']) if pd.notna(row['predicted_label']) else 0
            }
            signals.append(signal)
        
        return jsonify({
            'success': True,
            'is_trading_time': is_trading,
            'signals': signals,
            'count': len(signals),
            'update_time': datetime.now().isoformat(),
            'filters': {
                'min_score': min_score,
                'signal_type': signal_type,
                'minutes': minutes,
                'limit': limit
            }
        })
    
    except Exception as e:
        logger.error(f"获取实时信号失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/signal/<symbol>', methods=['GET'])
def get_single_signal(symbol):
    """获取单个标的的详细信号"""
    if not db_manager:
        return jsonify({
            'success': False,
            'message': '数据库未连接'
        }), 500
    
    try:
        from datetime import datetime, timedelta
        import pandas as pd
        
        # 获取最近的信号
        minutes = request.args.get('minutes', 5, type=int)
        time_threshold = datetime.now() - timedelta(minutes=minutes)
        
        conn = db_manager.get_connection()
        if not conn:
            return jsonify({
                'success': False,
                'message': '数据库连接失败'
            }), 500
        
        query = """
            SELECT 
                symbol,
                timestamp,
                signal_type,
                signal_strength,
                prob_surge,
                prob_end,
                current_price,
                composite_score,
                score_breakdown,
                top_factors,
                predicted_label
            FROM surge_predictions
            WHERE symbol = %s
              AND timestamp >= %s
            ORDER BY timestamp DESC
            LIMIT 1
        """
        
        df = pd.read_sql(query, conn, params=(symbol, time_threshold))
        
        if df.empty:
            return jsonify({
                'success': False,
                'message': f'未找到标的 {symbol} 的最新信号'
            }), 404
        
        row = df.iloc[0]
        
        # 计算置信度
        confidence = 0.0
        if row['signal_type'] == 'BUY' and pd.notna(row['prob_surge']):
            confidence = float(row['prob_surge'])
        elif row['signal_type'] == 'SELL' and pd.notna(row['prob_end']):
            confidence = float(row['prob_end'])
        
        signal = {
            'symbol': row['symbol'],
            'timestamp': row['timestamp'].isoformat() if pd.notna(row['timestamp']) else None,
            'signal_type': row['signal_type'],
            'composite_score': float(row['composite_score']) if pd.notna(row['composite_score']) else 0.0,
            'confidence': confidence,
            'signal_strength': float(row['signal_strength']) if pd.notna(row['signal_strength']) else 0.0,
            'current_price': float(row['current_price']) if pd.notna(row['current_price']) else None,
            'score_breakdown': row['score_breakdown'] if pd.notna(row['score_breakdown']) else {},
            'top_factors': row['top_factors'] if pd.notna(row['top_factors']) else {},
            'predicted_label': int(row['predicted_label']) if pd.notna(row['predicted_label']) else 0
        }
        
        return jsonify({
            'success': True,
            'signal': signal
        })
    
    except Exception as e:
        logger.error(f"获取标的 {symbol} 信号失败: {e}")
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/signals/today-ranking', methods=['GET'])
def get_today_ranking():
    """获取今日信号排名（显示所有订阅标的及其信号状态）"""
    if not db_manager:
        return jsonify({
            'status': 'error',
            'message': '数据库未连接'
        }), 500
    
    try:
        from datetime import datetime, timedelta
        from backend.trading_time_filter import TradingTimeFilter
        
        # 获取参数
        min_score = request.args.get('min_score', 0, type=float)  # 改为0，获取所有
        signal_type = request.args.get('signal_type', '', type=str)  # 空表示所有类型
        limit = request.args.get('limit', 100, type=int)  # 增加限制
        
        # 检查是否在交易时间
        is_trading = TradingTimeFilter.is_trading_time(datetime.now())
        
        # 查询今日数据（从今天0点到现在）
        today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = datetime.now()
        
        conn = db_manager.get_connection()
        if not conn:
            return jsonify({
                'status': 'error',
                'message': '数据库连接失败'
            }), 500
        
        import pandas as pd
        
        # 1. 获取所有订阅标的
        try:
            subscriptions_query = """
                SELECT DISTINCT symbol
                FROM subscriptions
                WHERE status = 'active'
                ORDER BY symbol
            """
            subscriptions_df = pd.read_sql(subscriptions_query, conn)
            all_symbols = subscriptions_df['symbol'].tolist() if not subscriptions_df.empty else []
            
            if not all_symbols:
                # 如果没有订阅数据，从factor_values获取活跃标的
                fallback_query = """
                    SELECT DISTINCT symbol
                    FROM factor_values
                    WHERE timestamp >= NOW() - INTERVAL '2 days'
                    ORDER BY symbol
                """
                fallback_df = pd.read_sql(fallback_query, conn)
                all_symbols = fallback_df['symbol'].tolist() if not fallback_df.empty else []
                
            logger.info(f"获取到 {len(all_symbols)} 个订阅标的")
        except Exception as e:
            logger.error(f"获取订阅标的失败: {e}")
            all_symbols = []
        
        # 2. 查询今日所有信号（不限制signal_type和min_score）
        signals_query = """
            SELECT DISTINCT ON (symbol)
                symbol,
                timestamp,
                signal_type,
                signal_strength,
                prob_surge,
                prob_end,
                current_price,
                composite_score,
                score_breakdown,
                top_factors
            FROM surge_predictions
            WHERE timestamp >= %s
            ORDER BY symbol, timestamp DESC
        """
        
        signals_df = pd.read_sql(signals_query, conn, params=(today_start,))
        
        # 3. 为每个标的构建状态
        all_results = []
        for symbol in all_symbols:
            # 查找该标的的信号
            symbol_signals = signals_df[signals_df['symbol'] == symbol]
            
            if not symbol_signals.empty:
                # 有信号数据
                row = symbol_signals.iloc[0]
                
                # 检查是否符合筛选条件
                meets_filter = True
                if signal_type and row['signal_type'] != signal_type:
                    meets_filter = False
                if min_score > 0 and row['composite_score'] < min_score:
                    meets_filter = False
                
                item = {
                    'symbol': row['symbol'],
                    'timestamp': row['timestamp'].isoformat() if pd.notna(row['timestamp']) else None,
                    'signal_type': row['signal_type'],
                    'composite_score': float(row['composite_score']) if pd.notna(row['composite_score']) else 0.0,
                    'probability': float(row['prob_surge']) if row['signal_type'] == 'BUY' and pd.notna(row['prob_surge']) else float(row['prob_end']) if pd.notna(row['prob_end']) else 0.0,
                    'signal_strength': float(row['signal_strength']) if pd.notna(row['signal_strength']) else 0.0,
                    'current_price': float(row['current_price']) if pd.notna(row['current_price']) else None,
                    'score_breakdown': row['score_breakdown'] if pd.notna(row['score_breakdown']) else {},
                    'top_factors': row['top_factors'] if pd.notna(row['top_factors']) else {},
                    'has_signal': True,
                    'filtered': not meets_filter  # 标记是否被筛选掉
                }
            else:
                # 无信号数据，显示PENDING状态
                item = {
                    'symbol': symbol,
                    'timestamp': None,
                    'signal_type': 'PENDING',
                    'composite_score': 0.0,
                    'probability': 0.0,
                    'signal_strength': 0.0,
                    'current_price': None,
                    'score_breakdown': {},
                    'top_factors': {},
                    'has_signal': False,
                    'status': 'pending'
                }
            
            all_results.append(item)
        
        # 4. 排序：有信号且未过滤的在前，按得分降序
        all_results.sort(key=lambda x: (
            not x.get('has_signal', False),  # 无信号的排后
            x.get('filtered', False),  # 被过滤的排后
            -x.get('composite_score', 0)  # 得分高的在前
        ))
        
        # 5. 限制返回数量
        all_results = all_results[:limit]
        
        return jsonify({
            'status': 'success',
            'is_trading_time': is_trading,
            'data': all_results,
            'count': len(all_results),
            'total_symbols': len(all_symbols),
            'with_signal': sum(1 for r in all_results if r.get('has_signal', False)),
            'filters': {
                'min_score': min_score,
                'signal_type': signal_type,
                'limit': limit
            }
        })
    
    except Exception as e:
        logger.error(f"获取今日排名失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/signal/<symbol>', methods=['GET'])
def get_signal_by_symbol(symbol):
    """
    获取单个标的的最新信号详情（供Module6调用）
    """
    if not db_manager:
        return jsonify({
            'success': False,
            'message': '数据库未连接'
        }), 500
    
    try:
        from datetime import datetime, timedelta
        
        # 查询最近5分钟的该标的信号
        time_threshold = datetime.now() - timedelta(minutes=5)
        
        conn = db_manager.get_connection()
        if not conn:
            return jsonify({
                'success': False,
                'message': '数据库连接失败'
            }), 500
        
        query = """
            SELECT 
                symbol,
                timestamp,
                signal_type,
                signal_strength,
                prob_surge,
                prob_end,
                current_price,
                composite_score,
                score_breakdown,
                top_factors
            FROM surge_predictions
            WHERE symbol = %s
              AND timestamp >= %s
            ORDER BY timestamp DESC
            LIMIT 1
        """
        
        import pandas as pd
        df = pd.read_sql(query, conn, params=(symbol, time_threshold))
        
        if df.empty:
            return jsonify({
                'success': False,
                'message': f'未找到标的 {symbol} 的最新信号'
            }), 404
        
        row = df.iloc[0]
        signal = {
            'symbol': row['symbol'],
            'timestamp': row['timestamp'].isoformat() if pd.notna(row['timestamp']) else None,
            'signal_type': row['signal_type'],
            'composite_score': float(row['composite_score']) if pd.notna(row['composite_score']) else 0.0,
            'confidence': float(row['signal_strength']) if pd.notna(row['signal_strength']) else 0.0,
            'prob_surge': float(row['prob_surge']) if pd.notna(row['prob_surge']) else 0.0,
            'prob_end': float(row['prob_end']) if pd.notna(row['prob_end']) else 0.0,
            'current_price': float(row['current_price']) if pd.notna(row['current_price']) else None,
            'score_breakdown': row['score_breakdown'] if pd.notna(row['score_breakdown']) else {},
            'top_factors': row['top_factors'] if pd.notna(row['top_factors']) else {}
        }
        
        return jsonify({
            'success': True,
            'signal': signal
        })
    
    except Exception as e:
        logger.error(f"获取标的 {symbol} 信号失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500


@app.route('/api/signals/start-scoring', methods=['POST'])
def start_scoring():
    """启动实时得分计算"""
    global score_engine, score_engine_thread, predictor, db_manager, config, signal_emitter
    
    if not predictor:
        return jsonify({
            'status': 'error',
            'message': '模型未加载'
        }), 404
    
    # 检查是否已运行
    if 'score_engine' in globals() and score_engine and score_engine.is_running:
        return jsonify({
            'status': 'error',
            'message': '得分引擎已在运行'
        }), 400
    
    try:
        from backend.realtime.score_engine import ScoreEngine
        
        # 创建得分引擎
        score_engine = ScoreEngine(
            predictor=predictor,
            db_manager=db_manager,
            config=config.get('scoring', {}),
            signal_emitter=signal_emitter
        )
        
        # 在后台线程启动
        import threading
        score_engine_thread = threading.Thread(
            target=score_engine.start,
            daemon=True
        )
        score_engine_thread.start()
        
        return jsonify({
            'status': 'success',
            'message': '得分引擎已启动'
        })
    
    except Exception as e:
        logger.error(f"启动得分引擎失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/signals/stop-scoring', methods=['POST'])
def stop_scoring():
    """停止实时得分计算"""
    if 'score_engine' not in globals() or not score_engine or not score_engine.is_running:
        return jsonify({
            'status': 'error',
            'message': '得分引擎未运行'
        }), 400
    
    score_engine.stop()
    
    return jsonify({
        'status': 'success',
        'message': '得分引擎已停止'
    })


@app.route('/api/signals/scoring-status', methods=['GET'])
def get_scoring_status():
    """获取得分引擎状态"""
    if 'score_engine' not in globals() or not score_engine:
        return jsonify({
            'status': 'success',
            'scoring': {
                'is_running': False,
                'message': '得分引擎未启动'
            }
        })
    
    status = score_engine.get_status()
    
    return jsonify({
        'status': 'success',
        'scoring': status
    })


@app.route('/signal-ranking')
def signal_ranking():
    """信号排名页面"""
    return render_template('signal_ranking.html')


@app.route('/console')
def console():
    """系统控制台页面"""
    return render_template('console.html')


@app.route('/api/system/status', methods=['GET'])
def get_system_status():
    """获取系统状态（供控制台使用）"""
    try:
        # 延迟导入以避免顶层依赖
        from pathlib import Path
        from datetime import datetime, timedelta
        # 检查模型文件
        model_path = Path(__file__).parent / 'models' / 'surge_predictor_best.pth'
        scaler_path = Path(__file__).parent / 'models' / 'scaler.pkl'
        model_exists = model_path.exists() and scaler_path.exists()
        
        # 检查得分引擎
        score_running = 'score_engine' in globals() and score_engine and score_engine.is_running
        
        # 检查信号数量
        signal_count = 0
        if db_manager:
            try:
                time_threshold = datetime.now() - timedelta(minutes=10)
                conn = db_manager.get_connection()
                if conn:
                    cursor = conn.cursor()
                    cursor.execute("""
                        SELECT COUNT(DISTINCT symbol) 
                        FROM surge_predictions 
                        WHERE timestamp >= %s
                    """, (time_threshold,))
                    signal_count = cursor.fetchone()[0]
                    cursor.close()
            except:
                pass
        
        # 检查Module6
        module6_connected = False
        try:
            import requests
            response = requests.get('http://localhost:8006/api/status', timeout=2)
            module6_connected = response.status_code == 200
        except:
            pass
        
        return jsonify({
            'status': 'success',
            'system': {
                'database': {
                    'connected': db_manager is not None and db_manager.get_connection() is not None
                },
                'model': {
                    'exists': model_exists,
                    'loaded': predictor is not None
                },
                'score_engine': {
                    'running': score_running
                },
                'signals': {
                    'count': signal_count
                },
                'module6': {
                    'connected': module6_connected
                }
            }
        })
    except Exception as e:
        logger.error(f"获取系统状态失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/system/one-click-start', methods=['POST'])
def one_click_start():
    """一键启动整个系统"""
    global predictor, score_engine, score_engine_thread
    
    def startup_worker():
        """启动工作线程"""
        try:
            from backend.db_migrator import DatabaseMigrator
            from backend.quick_trainer import QuickTrainer
            from backend.realtime.score_engine import ScoreEngine
            from backend.model.predictor import RealtimePredictor
            from backend.model.lstm_attention import SurgePredictor
            import time
            
            # 1. 数据库迁移
            logger.info("[一键启动] Step 1: 检查并迁移数据库")
            
            migrator = DatabaseMigrator(db_manager)
            success, msg = migrator.check_and_migrate()
            
            if not success:
                logger.error(f"数据库迁移失败: {msg}")
                return
            
            logger.info(f"数据库检查完成: {msg}")
            
            # 2. 检查并训练模型
            logger.info("[一键启动] Step 2: 检查模型文件")
            
            model_path = Path(__file__).parent / 'models' / 'surge_predictor_best.pth'
            
            if not model_path.exists():
                logger.info("模型不存在，开始快速训练...")
                
                trainer = QuickTrainer(db_manager, config)
                
                success, msg, model_file = trainer.train_minimal(
                    days=3,
                    max_symbols=5,
                    epochs=30
                )
                
                if not success:
                    logger.error(f"模型训练失败: {msg}")
                    return
                
                logger.info(f"模型训练完成: {msg}")
            else:
                logger.info("模型文件已存在")
            
            # 3. 加载模型
            logger.info("[一键启动] Step 3: 加载模型")
            
            if predictor is None:
                predictor = RealtimePredictor.load_from_checkpoint(
                    str(model_path),
                    SurgePredictor,
                    device='cpu'
                )
                logger.info("模型加载成功")
            
            # 4. 启动得分引擎
            logger.info("[一键启动] Step 4: 启动得分引擎")
            
            if not ('score_engine' in globals() and score_engine and score_engine.is_running):
                score_engine = ScoreEngine(
                    predictor=predictor,
                    db_manager=db_manager,
                    config=config.get('scoring', {}),
                    signal_emitter=signal_emitter
                )
                
                score_engine_thread = threading.Thread(
                    target=score_engine.start,
                    daemon=True
                )
                score_engine_thread.start()
                logger.info("得分引擎已启动")
            else:
                logger.info("得分引擎已在运行")
            
            # 5. 等待信号生成
            logger.info("[一键启动] Step 5: 等待信号生成")
            time.sleep(10)
            
            logger.info("[一键启动] ✓ 系统启动完成")
            
        except Exception as e:
            logger.error(f"一键启动失败: {e}")
            import traceback
            traceback.print_exc()
    
    # 启动工作线程
    thread = threading.Thread(target=startup_worker, daemon=True)
    thread.start()
    
    return jsonify({
        'status': 'success',
        'message': '系统启动中，请等待30秒后刷新页面查看状态'
    })


@app.route('/api/debug/predictor', methods=['GET'])
def debug_predictor():
    """调试predictor状态"""
    import os
    return jsonify({
        'predictor_is_none': predictor is None,
        'predictor_type': str(type(predictor)),
        'cwd': os.getcwd(),
        'model_file_exists': Path('models/surge_predictor_best.pth').exists(),
        'model_file_absolute': str(Path('models/surge_predictor_best.pth').absolute())
    })

@app.route('/health', methods=['GET'])
def health_check():
    """健康检查"""
    return jsonify({
        'status': 'healthy',
        'components': {
            'database': db_manager is not None,
            'model': predictor is not None,
            'signal_emitter': signal_emitter is not None,
            'realtime': stream_processor.is_running if stream_processor else False,
            'scoring': score_engine.is_running if 'score_engine' in globals() and score_engine else False
        }
    })


# ==================== 权重优化 API ====================

weight_optimizer = None
optimization_status = {
    'is_running': False,
    'current_iteration': 0,
    'max_iterations': 20,
    'best_score': -float('inf'),
    'current_score': -float('inf'),
    'best_weights': None,
    'current_weights': None
}


@app.route('/api/weights/current', methods=['GET'])
def get_current_weights():
    """获取当前权重配置（支持组权重和18个因子权重）"""
    try:
        from backend.score_calculator import ScoreCalculator
        
        # 如果score_engine存在，使用它的calculator
        if score_engine and hasattr(score_engine, 'score_calculator'):
            calculator = score_engine.score_calculator
            weights_info = calculator.get_current_weights()
            return jsonify({
                'status': 'success',
                **weights_info
            })
        
        # 否则从配置文件加载
        scoring_config = config.get('scoring', {}) if config else {}
        use_factor_weights = scoring_config.get('use_factor_weights', False)
        
        if use_factor_weights:
            factor_weights = scoring_config.get('factor_weights', {})
            calculator = ScoreCalculator(config={'factor_weights': factor_weights, 'use_factor_weights': True})
        else:
            group_weights = scoring_config.get('group_weights') or scoring_config.get('weights', {})
            calculator = ScoreCalculator(config={'group_weights': group_weights, 'use_factor_weights': False})
        
        weights_info = calculator.get_current_weights()
        return jsonify({
            'status': 'success',
            **weights_info
        })
    except Exception as e:
        logger.error(f"获取权重配置失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/weights/factors', methods=['GET'])
def get_factor_weights():
    """获取18个因子的权重配置"""
    try:
        from backend.score_calculator import ScoreCalculator
        
        # 如果score_engine存在，使用它的calculator
        if score_engine and hasattr(score_engine, 'score_calculator'):
            calculator = score_engine.score_calculator
        else:
            # 从配置创建
            scoring_config = config.get('scoring', {}) if config else {}
            use_factor_weights = scoring_config.get('use_factor_weights', False)
            if use_factor_weights:
                factor_weights = scoring_config.get('factor_weights', {})
                calculator = ScoreCalculator(config={'factor_weights': factor_weights, 'use_factor_weights': True})
            else:
                calculator = ScoreCalculator()
        
        # 获取因子分组信息
        factor_groups = calculator.factor_groups
        all_factors = calculator.ALL_FACTORS
        
        # 构建因子信息（包含分组）
        factor_info = []
        for factor_name in all_factors:
            group = calculator._get_factor_group(factor_name)
            weight = calculator.factor_weights.get(factor_name, 0) if calculator.use_factor_weights else None
            factor_info.append({
                'name': factor_name,
                'group': group,
                'weight': weight
            })
        
        return jsonify({
            'status': 'success',
            'use_factor_weights': calculator.use_factor_weights,
            'factors': factor_info,
            'factor_groups': factor_groups,
            'current_weights': calculator.get_current_weights()
        })
    except Exception as e:
        logger.error(f"获取因子权重失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/weights/factors/set', methods=['POST'])
def set_factor_weights():
    """设置18个因子的独立权重"""
    try:
        data = request.get_json() or {}
        factor_weights = data.get('factor_weights', {})
        model_confidence = data.get('model_confidence', 0.5)
        
        if not factor_weights:
            return jsonify({
                'status': 'error',
                'message': '请提供因子权重配置'
            }), 400
        
        # 添加model_confidence
        factor_weights['model_confidence'] = model_confidence
        
        # 更新配置文件
        if config:
            if 'scoring' not in config:
                config['scoring'] = {}
            config['scoring']['use_factor_weights'] = True
            config['scoring']['factor_weights'] = factor_weights
            
            # 保存配置
            config_path = Path(__file__).parent / 'configs' / 'module8_config.yaml'
            with open(config_path, 'w', encoding='utf-8') as f:
                yaml.dump(config, f, allow_unicode=True, default_flow_style=False)
        
        # 更新score_engine的calculator
        global score_engine
        if score_engine:
            from backend.score_calculator import ScoreCalculator
            score_calculator = ScoreCalculator(config={'factor_weights': factor_weights, 'use_factor_weights': True})
            score_engine.score_calculator = score_calculator
        
        logger.info(f"因子权重已更新: {factor_weights}")
        
        return jsonify({
            'status': 'success',
            'message': '因子权重已更新',
            'weights': factor_weights
        })
    except Exception as e:
        logger.error(f"设置因子权重失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/weights/set', methods=['POST'])
def set_weights():
    """设置权重配置"""
    try:
        data = request.get_json()
        weights = data.get('weights', {})
        
        if not weights:
            return jsonify({
                'status': 'error',
                'message': '权重配置不能为空'
            }), 400
        
        # 验证权重总和
        total = sum(weights.values())
        if abs(total - 1.0) > 0.01:
            return jsonify({
                'status': 'error',
                'message': f'权重总和必须为1.0，当前为{total:.4f}'
            }), 400
        
        # 更新配置文件
        if config:
            if 'scoring' not in config:
                config['scoring'] = {}
            config['scoring']['weights'] = weights
            
            # 保存到配置文件
            config_path = Path(__file__).parent / 'configs' / 'module8_config.yaml'
            with open(config_path, 'w', encoding='utf-8') as f:
                import yaml
                yaml.dump(config, f, allow_unicode=True, default_flow_style=False)
        
        # 重新初始化score_calculator（如果存在）
        global score_engine
        if score_engine:
            from backend.score_calculator import ScoreCalculator
            score_calculator = ScoreCalculator(config={'weights': weights})
            # 更新score_engine的calculator
            score_engine.score_calculator = score_calculator
        
        logger.info(f"权重配置已更新: {weights}")
        
        return jsonify({
            'status': 'success',
            'message': '权重配置已更新',
            'weights': weights
        })
    except Exception as e:
        logger.error(f"设置权重配置失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/weights/optimize/start', methods=['POST'])
def start_weight_optimization():
    """开始权重优化（按日期+标的）"""
    global optimization_status
    
    try:
        if optimization_status['is_running']:
            return jsonify({
                'status': 'error',
                'message': '优化已在进行中'
            }), 400
        
        data = request.get_json() or {}
        
        # 获取优化参数
        date = data.get('date')  # 指定日期
        min_score = data.get('min_score', 70)
        
        if not date:
            return jsonify({
                'status': 'error',
                'message': '请指定日期 (YYYY-MM-DD)'
            }), 400
        
        # 验证日期格式
        try:
            datetime.strptime(date, '%Y-%m-%d')
        except ValueError:
            return jsonify({
                'status': 'error',
                'message': '日期格式错误，应为 YYYY-MM-DD'
            }), 400
        
        # 获取该日期的标的列表（调用Module6的API）
        import requests
        module6_url = 'http://127.0.0.1:8006'
        
        try:
            response = requests.get(
                f"{module6_url}/api/backtest/symbols-by-date",
                params={'date': date},
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                symbols_data = result.get('symbols', [])
                symbols = [s['symbol'] for s in symbols_data]
            else:
                return jsonify({
                    'status': 'error',
                    'message': f'获取标的列表失败: {response.status_code}'
                }), 500
        except Exception as e:
            logger.error(f"获取标的列表失败: {e}")
            return jsonify({
                'status': 'error',
                'message': f'获取标的列表失败: {str(e)}'
            }), 500
        
        if not symbols:
            return jsonify({
                'status': 'error',
                'message': f'日期 {date} 没有可用的标的'
            }), 400
        
        # 初始化日期权重优化器
        from backend.date_weight_optimizer import DateWeightOptimizer
        
        # 获取初始权重
        scoring_config = config.get('scoring', {}) if config else {}
        initial_weights = scoring_config.get('weights', {})
        
        date_optimizer = DateWeightOptimizer()
        
        # 定义回测回调函数
        def backtest_callback(target_date: str, symbol: str, weights: Dict[str, float]) -> Dict[str, Any]:
            """回测回调函数：调用Module6的单日单标的回测"""
            try:
                # 调用Module6的回测API
                response = requests.post(
                    f"{module6_url}/api/backtest/run-single",
                    json={
                        'date': target_date,
                        'symbol': symbol,
                        'min_score': min_score,
                        'weights': weights  # 传入权重配置
                    },
                    timeout=300
                )
                
                if response.status_code == 200:
                    result = response.json()
                    if result.get('success'):
                        stats = result.get('stats', {})
                        return {
                            'win_rate': stats.get('win_rate', 0),
                            'total_return_pct': stats.get('total_return_pct', 0),
                            'sharpe_ratio': stats.get('sharpe_ratio', 0),
                            'max_drawdown_pct': stats.get('max_drawdown_pct', 0),
                            'total_trades': stats.get('total_trades', 0)
                        }
                
                # 如果失败，返回默认值
                return {
                    'win_rate': 0,
                    'total_return_pct': -0.1,
                    'sharpe_ratio': -1,
                    'max_drawdown_pct': 0.1,
                    'total_trades': 0
                }
            except Exception as e:
                logger.error(f"回测回调失败 {target_date} {symbol}: {e}")
                return {
                    'win_rate': 0,
                    'total_return_pct': -0.1,
                    'sharpe_ratio': -1,
                    'max_drawdown_pct': 0.1,
                    'total_trades': 0
                }
        
        # 定义进度回调函数
        def progress_callback(symbol: str, current_index: int, total: int, result: Dict[str, Any]):
            """进度回调函数"""
            optimization_status['current_symbol'] = symbol
            optimization_status['current_index'] = current_index
            optimization_status['total_symbols'] = total
            optimization_status['current_weights'] = result.get('weights', {})
            optimization_status['current_result'] = result.get('result', {})
        
        # 启动优化（在后台线程中运行）
        optimization_status['is_running'] = True
        optimization_status['date'] = date
        optimization_status['symbols'] = symbols
        optimization_status['total_symbols'] = len(symbols)
        optimization_status['current_index'] = 0
        
        def run_optimization():
            try:
                result = date_optimizer.optimize_for_date(
                    date=date,
                    symbols=symbols,
                    initial_weights=initial_weights if initial_weights else None,
                    backtest_callback=backtest_callback,
                    progress_callback=progress_callback
                )
                optimization_status['is_running'] = False
                optimization_status['final_weights'] = result['final_weights']
                optimization_status['profile_name'] = result['profile_name']
                logger.info(f"日期权重优化完成: {result}")
            except Exception as e:
                logger.error(f"权重优化失败: {e}")
                import traceback
                traceback.print_exc()
                optimization_status['is_running'] = False
        
        import threading
        thread = threading.Thread(target=run_optimization, daemon=True)
        thread.start()
        
        return jsonify({
            'status': 'success',
            'message': f'权重优化已启动，日期: {date}，标的数量: {len(symbols)}',
            'date': date,
            'symbol_count': len(symbols)
        })
    except Exception as e:
        logger.error(f"启动权重优化失败: {e}")
        import traceback
        traceback.print_exc()
        optimization_status['is_running'] = False
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/weights/optimize/status', methods=['GET'])
def get_optimization_status():
    """获取优化状态"""
    return jsonify({
        'status': 'success',
        'optimization': optimization_status
    })


@app.route('/api/weights/profiles', methods=['GET'])
def list_weight_profiles():
    """列出所有权重配比"""
    try:
        from backend.date_weight_optimizer import DateWeightOptimizer
        optimizer = DateWeightOptimizer()
        profiles = optimizer.list_weight_profiles()
        
        return jsonify({
            'status': 'success',
            'profiles': profiles,
            'count': len(profiles)
        })
    except Exception as e:
        logger.error(f"获取权重配比列表失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/weights/profiles/<profile_name>', methods=['GET'])
def get_weight_profile(profile_name):
    """获取指定权重配比"""
    try:
        from backend.date_weight_optimizer import DateWeightOptimizer
        optimizer = DateWeightOptimizer()
        profile = optimizer.load_weight_profile(profile_name)
        
        if profile:
            return jsonify({
                'status': 'success',
                'profile': profile
            })
        else:
            return jsonify({
                'status': 'error',
                'message': '配比不存在'
            }), 404
    except Exception as e:
        logger.error(f"获取权重配比失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/weights/profiles/<profile_name>', methods=['DELETE'])
def delete_weight_profile(profile_name):
    """删除权重配比"""
    try:
        from backend.date_weight_optimizer import DateWeightOptimizer
        optimizer = DateWeightOptimizer()
        success = optimizer.delete_weight_profile(profile_name)
        
        if success:
            return jsonify({
                'status': 'success',
                'message': '配比已删除'
            })
        else:
            return jsonify({
                'status': 'error',
                'message': '配比不存在'
            }), 404
    except Exception as e:
        logger.error(f"删除权重配比失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/weights/profiles/<profile_name>/apply', methods=['POST'])
def apply_weight_profile(profile_name):
    """应用权重配比（设置为当前权重）"""
    try:
        from backend.date_weight_optimizer import DateWeightOptimizer
        optimizer = DateWeightOptimizer()
        profile = optimizer.load_weight_profile(profile_name)
        
        if not profile:
            return jsonify({
                'status': 'error',
                'message': '配比不存在'
            }), 404
        
        weights = profile.get('weights', {})
        
        # 调用设置权重接口
        return set_weights_internal(weights, profile_name)
    except Exception as e:
        logger.error(f"应用权重配比失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


def set_weights_internal(weights: Dict[str, float], source: str = 'manual'):
    """内部函数：设置权重"""
    global config, score_engine
    
    # 更新配置文件
    if config:
        if 'scoring' not in config:
            config['scoring'] = {}
        config['scoring']['weights'] = weights
        
        # 保存到配置文件
        config_path = Path(__file__).parent / 'configs' / 'module8_config.yaml'
        with open(config_path, 'w', encoding='utf-8') as f:
            import yaml
            yaml.dump(config, f, allow_unicode=True, default_flow_style=False)
    
    # 重新初始化score_calculator（如果存在）
    if score_engine:
        from backend.score_calculator import ScoreCalculator
        score_calculator = ScoreCalculator(config={'weights': weights})
        score_engine.score_calculator = score_calculator
    
    logger.info(f"权重配置已更新（来源: {source}）: {weights}")
    
    return jsonify({
        'status': 'success',
        'message': '权重配置已更新',
        'weights': weights,
        'source': source
    })


@app.route('/api/weights/optimize/stop', methods=['POST'])
def stop_weight_optimization():
    """停止权重优化"""
    global optimization_status
    optimization_status['is_running'] = False
    return jsonify({
        'status': 'success',
        'message': '已发送停止信号'
    })


@app.route('/api/weights/optimize/history', methods=['GET'])
def get_optimization_history():
    """获取优化历史"""
    global weight_optimizer
    if weight_optimizer and weight_optimizer.optimization_history:
        return jsonify({
            'status': 'success',
            'history': weight_optimizer.optimization_history
        })
    else:
        return jsonify({
            'status': 'success',
            'history': []
        })


# ==================== 启动 ====================

@app.route('/api/generate-signals', methods=['POST'])
def generate_signals_endpoint():
    """
    生成指定日期和标的的信号（支持自定义权重）
    请求体:
    {
        "date": "YYYY-MM-DD",
        "symbols": ["Symbol1", ...],
        "weights": { ... } (可选)
    }
    """
    global predictor, db_manager, config
    
    if not predictor:
        return jsonify({'status': 'error', 'message': '模型未加载'}), 404
        
    try:
        data = request.get_json()
        date_str = data.get('date')
        symbols = data.get('symbols', [])
        weights = data.get('weights')
        
        if not date_str:
            return jsonify({'status': 'error', 'message': '缺少日期参数'}), 400
            
        from datetime import datetime, time as dt_time
        import numpy as np
        from backend.data.feature_builder import FeatureBuilder
        from backend.score_calculator import ScoreCalculator
        
        target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        
        # 如果未指定标的，获取该日期的所有可用标的
        if not symbols:
            return jsonify({'status': 'error', 'message': '请指定标的列表'}), 400
            
        # 初始化特征构建器
        feature_builder = FeatureBuilder(
            db_manager=db_manager,
            factor_names=config['factors']['core_factors'],
            seq_length=config['model']['seq_length']
        )
        
        # 加载scaler
        from pathlib import Path
        scaler_path = Path('models') / 'scaler.pkl'
        if scaler_path.exists():
            feature_builder.load_scaler(str(scaler_path))
            
        # 初始化得分计算器
        if weights:
            # 使用自定义权重
            if 'model_confidence' in weights:
                # 假设是factor_weights模式
                score_calculator = ScoreCalculator(config={'factor_weights': weights, 'use_factor_weights': True})
            else:
                # 假设是group_weights模式
                score_calculator = ScoreCalculator(config={'group_weights': weights, 'use_factor_weights': False})
        else:
            # 使用默认配置
            score_calculator = ScoreCalculator(config=config.get('scoring', {}))
            
        # 开始生成
        predictions_to_save = []
        
        for symbol in symbols:
            try:
                # 1. 构建特征
                start_time = datetime.combine(target_date, dt_time(9, 30))
                end_time = datetime.combine(target_date, dt_time(15, 0))
                
                features, timestamps = feature_builder.build_features(
                    symbol, start_time, end_time
                )
                
                if features is None or len(features) == 0:
                    continue
                    
                # 2. 模型预测
                probs, attn_weights = predictor.predict(features, return_attention=True)
                
                # 3. 获取价格数据
                price_df = db_manager.get_market_data(symbol, start_time, end_time)
                
                # 4. 获取因子数据（用于得分计算）
                factor_df = db_manager.get_factor_data(
                    symbol=symbol,
                    start_time=start_time - timedelta(minutes=5),
                    end_time=end_time + timedelta(minutes=1),
                    factor_names=None
                )
                
                # 5. 生成信号
                for i, (prob, attn, ts) in enumerate(zip(probs, attn_weights, timestamps)):
                    prob_stable = float(prob[0])
                    prob_surge = float(prob[1])
                    prob_end = float(prob[2])
                    predicted_label = int(np.argmax(prob))
                    
                    # 确定信号类型
                    signal_type = 'HOLD'
                    signal_strength = 0.0
                    
                    # 使用硬编码阈值
                    if predicted_label == 1 and prob_surge >= 0.75:
                        signal_type = 'BUY'
                        signal_strength = prob_surge
                    elif predicted_label == 2 and prob_end >= 0.65:
                        signal_type = 'SELL'
                        signal_strength = prob_end
                        
                    if signal_type == 'HOLD':
                        continue
                        
                    # 获取当前价格
                    current_price = None
                    if not price_df.empty:
                        price_row = price_df[price_df['push_time'] <= ts].tail(1)
                        if not price_row.empty:
                            current_price = float(price_row.iloc[0]['latest_price'])
                            
                    # 计算得分
                    composite_score = 0.0
                    score_breakdown = None
                    top_factors = {}
                    
                    # 准备因子数据
                    factors_dict = {}
                    if not factor_df.empty:
                        relevant_factors = factor_df[
                            (factor_df['timestamp'] <= ts) & 
                            (factor_df['timestamp'] >= ts - timedelta(minutes=5))
                        ]
                        if not relevant_factors.empty:
                            latest_factors = relevant_factors.sort_values('timestamp').groupby('factor_name').last()
                            factors_dict = latest_factors['factor_value'].to_dict()
                            
                    # 计算
                    if factors_dict:
                        score_result = score_calculator.calculate_composite_score(
                            prob_surge=prob_surge if signal_type == 'BUY' else prob_end,
                            factors=factors_dict,
                            signal_type=signal_type
                        )
                        composite_score = score_result['composite_score']
                        score_breakdown = score_result['breakdown']
                    else:
                        composite_score = signal_strength * 100
                    
                    # 提取重要因子
                    if factors_dict:
                        contributions = score_calculator.get_top_factors_contribution(factors_dict)
                        top_factors = {item['factor_name']: item['value'] for item in contributions}
                    
                    # 构建记录
                    pred = {
                        'symbol': symbol,
                        'timestamp': ts,
                        'prob_stable': prob_stable,
                        'prob_surge': prob_surge,
                        'prob_end': prob_end,
                        'predicted_label': predicted_label,
                        'current_price': current_price,
                        'signal_type': signal_type,
                        'signal_strength': signal_strength,
                        'composite_score': composite_score,
                        'score_breakdown': score_breakdown,
                        'top_factors': top_factors,
                        'attention_weights': ','.join([f'{w:.4f}' for w in attn]) if attn is not None else None
                    }
                    predictions_to_save.append(pred)
                    
            except Exception as e:
                logger.error(f"处理标的 {symbol} 失败: {e}")
                continue
                
        # 保存到数据库
        saved_count = 0
        if predictions_to_save:
            if db_manager.save_predictions(predictions_to_save):
                saved_count = len(predictions_to_save)
                
        return jsonify({
            'status': 'success',
            'message': f'生成完成',
            'count': saved_count,
            'date': date_str
        })
        
    except Exception as e:
        logger.error(f"生成信号失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500


# ==================== 优化相关API ====================

@app.route('/api/optimize/start', methods=['POST'])
def start_factor_optimization():
    """
    启动因子权重优化
    
    POST /api/optimize/start
    Body: {
        "start_date": "2025-11-01",
        "end_date": "2025-11-21",
        "symbols": ["127070.SZ", ...] 或 "all",
        "max_iterations": 20,
        "min_score": 70,
        "initial_weights": {...} (可选)
    }
    """
    global optimization_manager
    
    try:
        if optimization_manager is None:
            return jsonify({
                'status': 'error',
                'message': '优化管理器未初始化'
            }), 500
        
        data = request.get_json()
        start_date = data.get('start_date')
        end_date = data.get('end_date')
        symbols = data.get('symbols', 'all')
        max_iterations = data.get('max_iterations', 20)
        min_score = data.get('min_score', 70)
        initial_weights = data.get('initial_weights')
        
        if not start_date or not end_date:
            return jsonify({
                'status': 'error',
                'message': '请提供start_date和end_date'
            }), 400
        
        # 处理symbols参数
        if symbols == 'all' or symbols == ['all']:
            symbols = 'all'
        elif not isinstance(symbols, list):
            return jsonify({
                'status': 'error',
                'message': 'symbols必须是列表或"all"'
            }), 400
        
        # 启动优化
        result = optimization_manager.start_optimization(
            start_date=start_date,
            end_date=end_date,
            symbols=symbols,
            min_score=min_score,
            max_iterations=max_iterations,
            initial_weights=initial_weights
        )
        
        return jsonify(result)
        
    except Exception as e:
        logger.error(f"启动优化失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/optimize/status', methods=['GET'])
def get_optimization_manager_status():
    """
    获取优化状态
    
    GET /api/optimize/status
    """
    global optimization_manager
    
    try:
        if optimization_manager is None:
            return jsonify({
                'status': 'error',
                'message': '优化管理器未初始化'
            }), 500
        
        status = optimization_manager.get_status()
        
        return jsonify({
            'status': 'success',
            'optimization': status
        })
        
    except Exception as e:
        logger.error(f"获取优化状态失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/optimize/stop', methods=['POST'])
def stop_optimization():
    """
    停止优化
    
    POST /api/optimize/stop
    """
    global optimization_manager
    
    try:
        if optimization_manager is None:
            return jsonify({
                'status': 'error',
                'message': '优化管理器未初始化'
            }), 500
        
        result = optimization_manager.stop_optimization()
        
        return jsonify(result)
        
    except Exception as e:
        logger.error(f"停止优化失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/optimize/history', methods=['GET'])
def get_optimization_manager_history():
    """
    获取优化历史记录
    
    GET /api/optimize/history
    """
    global optimization_manager
    
    try:
        if optimization_manager is None:
            return jsonify({
                'status': 'error',
                'message': '优化管理器未初始化'
            }), 500
        
        # 获取当前会话的历史
        history = optimization_manager.get_history()
        
        # 获取历史文件列表
        history_files = optimization_manager.list_history_files()
        
        return jsonify({
            'status': 'success',
            'current_history': history,
            'history_files': history_files
        })
        
    except Exception as e:
        logger.error(f"获取优化历史失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/optimize/history/<filename>', methods=['GET'])
def load_optimization_history(filename):
    """
    加载历史优化记录
    
    GET /api/optimize/history/<filename>
    """
    global optimization_manager
    
    try:
        if optimization_manager is None:
            return jsonify({
                'status': 'error',
                'message': '优化管理器未初始化'
            }), 500
        
        filepath = optimization_manager.history_dir / filename
        
        if not filepath.exists():
            return jsonify({
                'status': 'error',
                'message': '历史文件不存在'
            }), 404
        
        history_data = optimization_manager.load_optimization_history(str(filepath))
        
        return jsonify({
            'status': 'success',
            'data': history_data
        })
        
    except Exception as e:
        logger.error(f"加载历史记录失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/optimize/apply', methods=['POST'])
def apply_optimized_weights():
    """
    应用优化后的权重
    
    POST /api/optimize/apply
    Body: {
        "weights": {...}
    }
    """
    global optimization_manager
    
    try:
        if optimization_manager is None:
            return jsonify({
                'status': 'error',
                'message': '优化管理器未初始化'
            }), 500
        
        data = request.get_json()
        weights = data.get('weights')
        
        if not weights:
            return jsonify({
                'status': 'error',
                'message': '请提供weights参数'
            }), 400
        
        result = optimization_manager.apply_weights(weights)
        
        return jsonify(result)
        
    except Exception as e:
        logger.error(f"应用权重失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


# ==================== 层级趋势信号API ====================

hierarchical_signal_engine = None
hierarchical_signal_thread = None

@app.route('/api/hierarchical/start', methods=['POST'])
def start_hierarchical_engine():
    """启动层级趋势信号引擎"""
    global hierarchical_signal_engine, hierarchical_signal_thread, db_manager, config, signal_emitter
    
    if hierarchical_signal_engine and hierarchical_signal_engine.is_running:
        return jsonify({
            'status': 'error',
            'message': '层级信号引擎已在运行'
        }), 400
    
    try:
        from backend.realtime.hierarchical_signal_engine import HierarchicalSignalEngine
        
        hierarchical_signal_engine = HierarchicalSignalEngine(
            db_manager=db_manager,
            config=config,
            signal_emitter=signal_emitter
        )
        
        # 后台启动
        hierarchical_signal_engine.start(background=True)
        
        return jsonify({
            'status': 'success',
            'message': '层级信号引擎已启动'
        })
        
    except Exception as e:
        logger.error(f"启动层级信号引擎失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/hierarchical/stop', methods=['POST'])
def stop_hierarchical_engine():
    """停止层级趋势信号引擎"""
    global hierarchical_signal_engine
    
    if not hierarchical_signal_engine or not hierarchical_signal_engine.is_running:
        return jsonify({
            'status': 'error',
            'message': '层级信号引擎未在运行'
        }), 400
    
    try:
        hierarchical_signal_engine.stop()
        
        return jsonify({
            'status': 'success',
            'message': '层级信号引擎已停止'
        })
        
    except Exception as e:
        logger.error(f"停止层级信号引擎失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/hierarchical/status', methods=['GET'])
def get_hierarchical_status():
    """获取层级信号引擎状态"""
    global hierarchical_signal_engine
    
    if not hierarchical_signal_engine:
        return jsonify({
            'status': 'success',
            'engine_status': 'not_initialized',
            'stats': {}
        })
    
    return jsonify({
        'status': 'success',
        'engine_status': 'running' if hierarchical_signal_engine.is_running else 'stopped',
        'stats': hierarchical_signal_engine.get_stats()
    })


@app.route('/api/hierarchical/signals', methods=['GET'])
def get_hierarchical_signals():
    """获取最新层级趋势信号"""
    global hierarchical_signal_engine
    
    if not hierarchical_signal_engine:
        return jsonify({
            'status': 'error',
            'message': '层级信号引擎未初始化'
        }), 404
    
    signal_type = request.args.get('type')  # STRONG_BUY, BUY, SELL, HOLD
    
    signals = hierarchical_signal_engine.get_latest_signals(signal_type)
    
    return jsonify({
        'status': 'success',
        'signals': signals,
        'count': len(signals)
    })


@app.route('/api/hierarchical/buy-candidates', methods=['GET'])
def get_buy_candidates():
    """获取买入候选"""
    global hierarchical_signal_engine
    
    if not hierarchical_signal_engine:
        return jsonify({
            'status': 'error',
            'message': '层级信号引擎未初始化'
        }), 404
    
    top_n = request.args.get('top', 10, type=int)
    candidates = hierarchical_signal_engine.get_buy_candidates(top_n)
    
    return jsonify({
        'status': 'success',
        'candidates': candidates,
        'count': len(candidates)
    })


@app.route('/api/hierarchical/signal/<symbol>', methods=['GET'])
def get_symbol_hierarchical_signal(symbol):
    """获取指定标的的层级趋势信号"""
    global hierarchical_signal_engine
    
    if not hierarchical_signal_engine:
        return jsonify({
            'status': 'error',
            'message': '层级信号引擎未初始化'
        }), 404
    
    try:
        # 实时计算
        signal = hierarchical_signal_engine.calculate_signal_now(symbol)
        
        if signal:
            return jsonify({
                'status': 'success',
                'signal': signal
            })
        else:
            return jsonify({
                'status': 'error',
                'message': f'无法计算 {symbol} 的信号，可能数据不足'
            }), 404
            
    except Exception as e:
        logger.error(f"获取 {symbol} 层级信号失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500


@app.route('/api/hierarchical/history', methods=['GET'])
def get_hierarchical_history():
    """获取层级信号历史"""
    global hierarchical_signal_engine
    
    if not hierarchical_signal_engine:
        return jsonify({
            'status': 'error',
            'message': '层级信号引擎未初始化'
        }), 404
    
    limit = request.args.get('limit', 100, type=int)
    
    history = hierarchical_signal_engine.signal_history[-limit:]
    
    return jsonify({
        'status': 'success',
        'history': history,
        'count': len(history)
    })


if __name__ == '__main__':
    logger.info("=" * 60)
    logger.info("Module 8: 拉升预测引擎")
    logger.info("=" * 60)
    
    # 初始化组件
    if initialize_components():
        logger.info("✓ 所有组件初始化完成")
        
        # 启动Flask应用
        web_config = config.get('web', {})
        host = web_config.get('host', '0.0.0.0')
        port = web_config.get('port', 8008)
        debug = web_config.get('debug', False)
        
        logger.info(f"启动Web服务: http://{host}:{port}")
        logger.info("=" * 60)
        
        app.run(host=host, port=port, debug=debug)
    else:
        logger.error("✗ 组件初始化失败，无法启动")

