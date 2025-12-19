# coding: utf-8
"""
Module 1: Complete Subscription Management System
订阅管理系统 - 独立模块
端口: 8001
"""

from flask import Flask, render_template, jsonify, request, redirect
from flask_cors import CORS
import logging
import sys
from datetime import datetime, timedelta
import psycopg2
from psycopg2.extras import RealDictCursor
import yaml
from pathlib import Path
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
import atexit

# UTF-8 encoding support for Windows
if sys.platform.startswith('win'):
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Create Flask app
app = Flask(__name__,
            template_folder='web/templates',
            static_folder='web/static')

CORS(app)
app.config['JSON_AS_ASCII'] = False

# Load database configuration
CONFIG_FILE = Path(__file__).parent.parent.parent / 'configs' / 'database.yaml'
MODULE1_CONFIG_FILE = Path(__file__).parent.parent.parent / 'configs' / 'module1_config.yaml'
DB_CONFIG = {}
MODULE1_CONFIG = {}

try:
    with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
        DB_CONFIG = config.get('database', {}).get('postgresql', {})
    logger.info("✓ Database configuration loaded")
except Exception as e:
    logger.warning(f"Failed to load database config: {e}")
    DB_CONFIG = {
        'host': 'localhost',
        'port': 5432,
        'database': 'trading_db',
        'user': 'postgres',
        'password': 'postgres'
    }

try:
    with open(MODULE1_CONFIG_FILE, 'r', encoding='utf-8') as f:
        MODULE1_CONFIG = yaml.safe_load(f)
    logger.info("✓ Module1 configuration loaded")
except Exception as e:
    logger.warning(f"Failed to load module1 config: {e}")
    MODULE1_CONFIG = {
        'schedule': {
            'enabled': True,
            'time': '08:10',
            'default_symbols': []
        }
    }

# Try to initialize Tushare client
try:
    import tushare as ts
    TUSHARE_TOKEN = 'a42c480fb615b4b07eccc0178eaf3f624f803081ee6ac3aa9a3bd082'
    ts.set_token(TUSHARE_TOKEN)
    ts_pro = ts.pro_api()
    TUSHARE_AVAILABLE = True
    logger.info("✓ Tushare API initialized")
except Exception as e:
    logger.warning(f"Tushare not available: {e}")
    TUSHARE_AVAILABLE = False
    ts_pro = None

# Demo symbols (fallback)
DEMO_SYMBOLS = [
    {'code': '113039.SH', 'name': '嘉泽转债', 'hot_value': 85.5, 'levels': ['L1', 'L2']},
    {'code': '113040.SH', 'name': '海澜转债', 'hot_value': 78.3, 'levels': ['L1', 'L10']}
]

# ==================== Database Functions ====================

def get_db_connection():
    """Get database connection"""
    try:
        conn = psycopg2.connect(
            host=DB_CONFIG.get('host'),
            port=DB_CONFIG.get('port'),
            database=DB_CONFIG.get('database'),
            user=DB_CONFIG.get('user'),
            password=DB_CONFIG.get('password')
        )
        return conn
    except Exception as e:
        logger.error(f"Database connection failed: {e}")
        return None

def get_config_from_db(trade_date):
    """Get configuration from database"""
    conn = get_db_connection()
    if not conn:
        return None
    
    try:
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        cursor.execute("""
            SELECT config_max_symbols, config_subscription_levels, config_hot_threshold
            FROM market_data
            WHERE level1_date = %s AND level3_type = 'CONFIG'
            LIMIT 1
        """, (trade_date,))
        
        row = cursor.fetchone()
        if row:
            return {
                'max_symbols': row['config_max_symbols'] or 2,
                'subscription_levels': row['config_subscription_levels'] or 'L1,L2,L10',
                'hot_threshold': float(row['config_hot_threshold']) if row['config_hot_threshold'] else 0.0
            }
        return None
    except Exception as e:
        logger.error(f"Failed to get config: {e}")
        return None
    finally:
        conn.close()

def save_config_to_db(trade_date, config):
    """Save configuration to database"""
    conn = get_db_connection()
    if not conn:
        return False
    
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO market_data (
                level1_date, level2_symbol, level3_type, level4_seq,
                config_max_symbols, config_subscription_levels, config_hot_threshold
            ) VALUES (%s, 'SYSTEM', 'CONFIG', 0, %s, %s, %s)
            ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq)
            DO UPDATE SET
                config_max_symbols = EXCLUDED.config_max_symbols,
                config_subscription_levels = EXCLUDED.config_subscription_levels,
                config_hot_threshold = EXCLUDED.config_hot_threshold,
                updated_at = CURRENT_TIMESTAMP
        """, (
            trade_date,
            config['max_symbols'],
            config['subscription_levels'],
            config['hot_threshold']
        ))
        conn.commit()
        logger.info(f"✓ Saved config to database")
        return True
    except Exception as e:
        logger.error(f"Failed to save config: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()

def get_symbols_from_db(trade_date):
    """Get symbols from database - 只返回INFO类型的标的（去重）"""
    conn = get_db_connection()
    if not conn:
        return []
    
    try:
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        # 使用DISTINCT去重，并按热度值降序排列
        cursor.execute("""
            SELECT DISTINCT ON (level2_symbol) 
                level2_symbol, symbol_name, hot_value
            FROM market_data
            WHERE level1_date = %s AND level3_type = 'INFO'
            ORDER BY level2_symbol, hot_value DESC
        """, (trade_date,))
        
        symbols = []
        seen_codes = set()  # 额外的去重保护
        
        for row in cursor.fetchall():
            symbol_code = row['level2_symbol']
            
            # 跳过已经添加的标的
            if symbol_code in seen_codes:
                continue
            
            seen_codes.add(symbol_code)
            symbols.append({
                'code': symbol_code,
                'name': row['symbol_name'] or f"转债{symbol_code}",
                'hot_value': float(row['hot_value']) if row['hot_value'] else 0.0,
                'levels': get_symbol_levels_from_db(trade_date, symbol_code)
            })
        
        # 按热度值降序排序
        symbols = sorted(symbols, key=lambda x: x['hot_value'], reverse=True)
        logger.info(f"✓ Got {len(symbols)} unique symbols from database")
        return symbols
        
    except Exception as e:
        logger.error(f"Failed to get symbols: {e}")
        return []
    finally:
        conn.close()

def get_symbol_levels_from_db(trade_date, symbol_code):
    """Get subscription levels for a symbol"""
    conn = get_db_connection()
    if not conn:
        return ['L1']
    
    try:
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        cursor.execute("""
            SELECT DISTINCT level3_type
            FROM market_data
            WHERE level1_date = %s AND level2_symbol = %s AND level3_type IN ('L1', 'L2', 'L10')
            LIMIT 3
        """, (trade_date, symbol_code))
        
        levels = [row['level3_type'] for row in cursor.fetchall()]
        return levels if levels else ['L1']
    except Exception as e:
        logger.warning(f"Failed to get levels: {e}")
        return ['L1']
    finally:
        conn.close()

def add_symbol_to_db(trade_date, code, name, hot_value, levels):
    """Add or update symbol in database"""
    conn = get_db_connection()
    if not conn:
        return False
    
    try:
        cursor = conn.cursor()
        
        # Save INFO record (主键只有4层：level1_date, level2_symbol, level3_type, level4_seq)
        cursor.execute("""
            INSERT INTO market_data (
                level1_date, level2_symbol, level3_type, level4_seq,
                symbol_name, hot_value
            ) VALUES (%s, %s, 'INFO', 0, %s, %s)
            ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq)
            DO UPDATE SET
                symbol_name = EXCLUDED.symbol_name,
                hot_value = EXCLUDED.hot_value,
                updated_at = CURRENT_TIMESTAMP
        """, (trade_date, code, name, hot_value))
        
        # Save subscription levels (主键只有4层)
        for level in levels:
            cursor.execute("""
                INSERT INTO market_data (
                    level1_date, level2_symbol, level3_type, level4_seq
                ) VALUES (%s, %s, %s, 0)
                ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq)
                DO NOTHING
            """, (trade_date, code, level))
        
        conn.commit()
        logger.info(f"✓ Added/Updated symbol {code} to database")
        return True
        
    except Exception as e:
        logger.error(f"Failed to add symbol {code}: {e}")
        logger.error(f"  trade_date={trade_date}, code={code}, name={name}, hot_value={hot_value}, levels={levels}")
        conn.rollback()
        return False
    finally:
        conn.close()

def delete_symbol_from_db(trade_date, code):
    """Delete symbol from database - 删除该标的的所有记录（INFO + 订阅级别）"""
    conn = get_db_connection()
    if not conn:
        return False
    
    try:
        cursor = conn.cursor()
        # 先删除order_book_detail中的相关数据（如果有的话）
        cursor.execute("""
            DELETE FROM order_book_detail
            WHERE level1_date = %s AND level2_symbol = %s
        """, (trade_date, code))
        
        # 删除market_data中该标的的所有记录
        cursor.execute("""
            DELETE FROM market_data
            WHERE level1_date = %s AND level2_symbol = %s
        """, (trade_date, code))
        
        deleted_count = cursor.rowcount
        conn.commit()
        logger.info(f"✓ Deleted {deleted_count} records for symbol {code} on {trade_date}")
        return True
        
    except Exception as e:
        logger.error(f"Failed to delete symbol {code}: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()

def update_symbol_levels_in_db(trade_date, code, levels):
    """Update subscription levels for a symbol"""
    conn = get_db_connection()
    if not conn:
        return False
    
    try:
        cursor = conn.cursor()
        
        # Delete old levels
        cursor.execute("""
            DELETE FROM market_data
            WHERE level1_date = %s AND level2_symbol = %s AND level3_type IN ('L1', 'L2', 'L10')
        """, (trade_date, code))
        
        # Insert new levels (需要指定level4_seq=0)
        for level in levels:
            cursor.execute("""
                INSERT INTO market_data (
                    level1_date, level2_symbol, level3_type, level4_seq
                ) VALUES (%s, %s, %s, 0)
                ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq)
                DO NOTHING
            """, (trade_date, code, level))
        
        conn.commit()
        logger.info(f"✓ Updated levels for {code}: {levels}")
        return True
        
    except Exception as e:
        logger.error(f"Failed to update levels for {code}: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()

def is_trading_day(date_obj):
    """Check if the given date is a trading day
    使用Tushare交易日历接口
    """
    if not TUSHARE_AVAILABLE or not ts_pro:
        # Fallback: weekdays are trading days
        return date_obj.weekday() < 5
    
    try:
        date_str = date_obj.strftime('%Y%m%d')
        df = ts_pro.trade_cal(
            exchange='SSE',
            start_date=date_str,
            end_date=date_str,
            is_open='1'  # 只查询交易日
        )
        
        # 如果返回了数据，说明是交易日
        if df is not None and not df.empty:
            return True
        else:
            return False
        
    except Exception as e:
        logger.warning(f"Failed to check trading day: {e}")
        # Fallback: weekdays are trading days
        return date_obj.weekday() < 5

def get_previous_trading_day(date_obj):
    """Get the previous trading day before the given date
    使用Tushare交易日历接口，查询最近60天范围（考虑长假）
    """
    if not TUSHARE_AVAILABLE or not ts_pro:
        # Fallback: just go back 1 day (skip weekends)
        prev = date_obj - timedelta(days=1)
        while prev.weekday() >= 5:  # Skip Saturday(5) and Sunday(6)
            prev = prev - timedelta(days=1)
        return prev
    
    try:
        # Query last 60 days to find previous trading day (extended for holidays)
        end_date = date_obj.strftime('%Y%m%d')
        start_date = (date_obj - timedelta(days=60)).strftime('%Y%m%d')
        
        df = ts_pro.trade_cal(
            exchange='SSE',
            start_date=start_date,
            end_date=end_date,
            is_open='1'  # 只查询交易日，提高效率
        )
        
        if df is not None and not df.empty:
            # 获取所有交易日
            trading_days = df['cal_date'].tolist()
            trading_days = sorted(trading_days)  # 确保排序
            
            # 找到当前日期之前的最近交易日
            current_str = date_obj.strftime('%Y%m%d')
            prev_days = [d for d in trading_days if d < current_str]
            
            if prev_days:
                prev_day_str = prev_days[-1]  # Get the last one (most recent)
                prev_day = datetime.strptime(prev_day_str, '%Y%m%d')
                logger.info(f"✓ Previous trading day: {prev_day.strftime('%Y-%m-%d')} (current: {date_obj.strftime('%Y-%m-%d')})")
                return prev_day
        
        # Fallback
        logger.warning(f"No trading day found before {date_obj.strftime('%Y-%m-%d')}, using fallback")
        prev = date_obj - timedelta(days=1)
        while prev.weekday() >= 5:
            prev = prev - timedelta(days=1)
        return prev
        
    except Exception as e:
        logger.warning(f"Failed to get previous trading day: {e}")
        import traceback
        logger.warning(traceback.format_exc())
        prev = date_obj - timedelta(days=1)
        while prev.weekday() >= 5:
            prev = prev - timedelta(days=1)
        return prev

def get_symbols_from_tushare(trade_date):
    """Get hot ranking from Tushare API - 使用 ths_hot 接口获取可转债热榜"""
    if not TUSHARE_AVAILABLE or not ts_pro:
        logger.warning("Tushare API not available")
        return [], None
    
    try:
        # 获取上一个交易日（因为当天数据盘后才更新）
        query_date = trade_date.date() if isinstance(trade_date, datetime) else trade_date
        prev_date = get_previous_trading_day(datetime.combine(query_date, datetime.min.time()))
        
        if prev_date:
            query_date = prev_date.date()
        
        date_str = query_date.strftime('%Y%m%d')
        
        logger.info(f"Fetching Tushare hot ranking for date: {date_str}")
        
        try:
            # 调用 Tushare ths_hot 接口，market='可转债'
            df = ts_pro.ths_hot(trade_date=date_str, market='可转债')
            
            if df is None or df.empty:
                logger.warning(f"No Tushare ths_hot data for {date_str}")
                return [], query_date
            
        except Exception as e:
            logger.warning(f"Tushare API error: {e}")
            return [], query_date
        
        logger.info(f"Got {len(df)} hot ranking records from Tushare")
        
        # 转换为前端需要的格式
        symbols = []
        for _, row in df.iterrows():
            try:
                # ths_hot 接口返回字段：ts_code, ts_name, hot
                symbols.append({
                    'code': row['ts_code'],
                    'name': row['ts_name'],
                    'hot_value': float(row['hot']) if 'hot' in row and row['hot'] else 0.0
                })
            except Exception as e:
                logger.warning(f"Error processing row: {e}")
                continue
        
        # 按热度排序
        symbols = sorted(symbols, key=lambda x: x['hot_value'], reverse=True)
        
        logger.info(f"✓ Got {len(symbols)} symbols from Tushare for {date_str}")
        return symbols, query_date
        
    except Exception as e:
        logger.error(f"Failed to get Tushare data: {e}")
        import traceback
        logger.error(traceback.format_exc())
        return [], None

# ==================== Scheduled Task Functions ====================

def add_default_symbols_job():
    """定时任务：每天自动添加默认标的（从热榜获取）"""
    try:
        logger.info("="*60)
        logger.info("开始执行定时任务：添加默认标的")
        logger.info("="*60)
        
        # 获取今天的日期
        trade_date = datetime.now()
        logger.info(f"交易日期: {trade_date.strftime('%Y-%m-%d')}")
        
        # 1. 从数据库获取配置（确定要添加多少个标的）
        config = get_config_from_db(trade_date.date())
        if not config:
            # 如果数据库中没有配置，使用配置文件中的默认值
            subscription_config = MODULE1_CONFIG.get('subscription', {})
            max_symbols = subscription_config.get('max_symbols', 2)
            logger.info(f"数据库中无配置，使用配置文件默认值: max_symbols={max_symbols}")
        else:
            max_symbols = config.get('max_symbols', 2)
            logger.info(f"从数据库读取配置: max_symbols={max_symbols}")
        
        # 2. 从Tushare热榜API获取标的
        logger.info("正在从Tushare获取热榜数据...")
        symbols, actual_date = get_symbols_from_tushare(trade_date)
        
        if not symbols:
            logger.warning("无法从Tushare获取热榜数据，定时任务跳过")
            return
        
        logger.info(f"✓ 从Tushare获取到 {len(symbols)} 个标的")
        
        # 3. 数据去重（相同代码只保留热度最高的）
        unique_symbols = {}
        for symbol in symbols:
            code = symbol['code']
            if code not in unique_symbols or unique_symbols[code]['hot_value'] < symbol['hot_value']:
                unique_symbols[code] = symbol
        
        # 4. 转换为列表并按热度排序
        deduplicated_symbols = list(unique_symbols.values())
        deduplicated_symbols.sort(key=lambda x: x.get('hot_value', 0), reverse=True)
        
        logger.info(f"去重后剩余 {len(deduplicated_symbols)} 个标的")
        
        # 5. 取前N个标的
        top_symbols = deduplicated_symbols[:max_symbols]
        logger.info(f"选择热度前 {len(top_symbols)} 个标的")
        
        # 6. 添加到数据库
        success_count = 0
        for symbol in top_symbols:
            code = symbol['code']
            name = symbol['name']
            hot_value = symbol.get('hot_value', 0)
            levels = ['L1', 'L2', 'L10']  # 默认添加所有级别
            
            logger.info(f"正在添加标的: {code} ({name}), 热度: {hot_value}")
            
            if add_symbol_to_db(trade_date.date(), code, name, hot_value, levels):
                success_count += 1
                logger.info(f"✓ 成功添加标的: {code}")
            else:
                logger.warning(f"✗ 添加标的失败: {code}")
        
        logger.info("="*60)
        logger.info(f"定时任务完成: 成功添加 {success_count}/{len(top_symbols)} 个标的")
        logger.info("="*60)
        
    except Exception as e:
        logger.exception(f"定时任务执行失败: {e}")

def setup_scheduler():
    """设置定时任务调度器"""
    try:
        schedule_config = MODULE1_CONFIG.get('schedule', {})
        enabled = schedule_config.get('enabled', False)
        time_str = schedule_config.get('time', '08:10')
        
        if not enabled:
            logger.info("定时任务功能未启用")
            return None
        
        # 解析时间字符串
        hour, minute = map(int, time_str.split(':'))
        
        # 创建调度器
        scheduler = BackgroundScheduler()
        
        # 添加定时任务
        scheduler.add_job(
            func=add_default_symbols_job,
            trigger=CronTrigger(hour=hour, minute=minute),
            id='add_default_symbols',
            name='每天自动添加默认标的',
            replace_existing=True
        )
        
        # 启动调度器
        scheduler.start()
        
        logger.info("="*60)
        logger.info(f"✓ 定时任务调度器已启动")
        logger.info(f"  执行时间: 每天 {time_str}")
        logger.info(f"  任务: 自动添加默认标的")
        logger.info("="*60)
        
        # 注册关闭时的清理函数
        atexit.register(lambda: scheduler.shutdown())
        
        return scheduler
        
    except Exception as e:
        logger.exception(f"设置定时任务失败: {e}")
        return None

# ==================== Flask Routes ====================

@app.route('/')
def index():
    """Main subscription management page"""
    try:
        current_date = request.args.get('date')
        
        # 如果没有日期参数，重定向到今天的日期
        if not current_date:
            today_str = datetime.now().strftime('%Y-%m-%d')
            return redirect(f'/?date={today_str}')
        
        # 解析日期参数
        try:
            current_date = datetime.strptime(current_date, '%Y-%m-%d')
        except ValueError:
            # 如果日期格式错误，重定向到今天
            today_str = datetime.now().strftime('%Y-%m-%d')
            return redirect(f'/?date={today_str}')
        
        trade_date = current_date.date()
        
        # Get date list for last 30 days
        dates = []
        current = datetime.now()
        for i in range(30):
            date_str = (current - timedelta(days=i)).strftime('%Y-%m-%d')
            dates.append(date_str)
        
        logger.info(f"Loading subscription page for {trade_date}")
        
        # Get config and symbols from database
        config = get_config_from_db(trade_date)
        if not config:
            # Use values from configuration file as defaults
            subscription_config = MODULE1_CONFIG.get('subscription', {})
            default_max_symbols = subscription_config.get('max_symbols', 2)
            default_levels = subscription_config.get('subscription_levels', ['L1', 'L2', 'L10'])
            default_hot_threshold = subscription_config.get('hot_threshold', 0.0)
            
            # Convert levels list to comma-separated string if needed
            if isinstance(default_levels, list):
                default_levels = ','.join(default_levels)
            
            config = {
                'max_symbols': default_max_symbols,
                'subscription_levels': default_levels,
                'hot_threshold': default_hot_threshold
            }
        
        # 只从数据库获取标的列表（不自动加载热榜数据）
        # 标的列表管理 = 数据库内容
        # 用户需要通过"HOT热榜"按钮主动加载热榜数据
        symbols = get_symbols_from_db(trade_date)
        
        logger.info(f"Displaying {len(symbols)} symbols from database for {trade_date}")
        
        return render_template('index.html',
                             config=config,
                             symbols=symbols,
                             dates=dates,
                             current_date=trade_date.strftime('%Y-%m-%d'))
    except Exception as e:
        logger.exception("Failed to load index page")
        return f"<h1>Error</h1><p>{str(e)}</p>", 500

@app.route('/config')
def config_page():
    """Configuration page"""
    try:
        trade_date = datetime.now().date()
        config = get_config_from_db(trade_date)
        if not config:
            # Use values from configuration file as defaults
            subscription_config = MODULE1_CONFIG.get('subscription', {})
            default_max_symbols = subscription_config.get('max_symbols', 2)
            default_levels = subscription_config.get('subscription_levels', ['L1', 'L2', 'L10'])
            default_hot_threshold = subscription_config.get('hot_threshold', 0.0)
            
            # Convert levels list to comma-separated string if needed
            if isinstance(default_levels, list):
                default_levels = ','.join(default_levels)
            
            config = {
                'max_symbols': default_max_symbols,
                'subscription_levels': default_levels,
                'hot_threshold': default_hot_threshold
            }
        return render_template('config.html', config=config)
    except Exception as e:
        logger.exception("Failed to load config page")
        return render_template('config.html', error=str(e))

@app.route('/api/config', methods=['GET'])
def get_config():
    """Get configuration"""
    try:
        trade_date = datetime.now().date()
        config = get_config_from_db(trade_date)
        if not config:
            # Use values from configuration file as defaults
            subscription_config = MODULE1_CONFIG.get('subscription', {})
            default_max_symbols = subscription_config.get('max_symbols', 2)
            default_levels = subscription_config.get('subscription_levels', ['L1', 'L2', 'L10'])
            default_hot_threshold = subscription_config.get('hot_threshold', 0.0)
            
            # Convert levels list to comma-separated string if needed
            if isinstance(default_levels, list):
                default_levels = ','.join(default_levels)
            
            config = {
                'max_symbols': default_max_symbols,
                'subscription_levels': default_levels,
                'hot_threshold': default_hot_threshold
            }
        
        return jsonify({
            'status': 'success',
            'config': config
        })
    except Exception as e:
        logger.exception("Failed to get config")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/config', methods=['POST'])
def update_config():
    """Update configuration"""
    try:
        data = request.get_json()
        trade_date = datetime.now().date()
        
        config = {
            'max_symbols': data.get('max_symbols', 2),
            'subscription_levels': data.get('subscription_levels', 'L1,L2,L10'),
            'hot_threshold': data.get('hot_threshold', 0.0)
        }
        
        if save_config_to_db(trade_date, config):
            logger.info(f"Config updated: {config}")
            return jsonify({
                'status': 'success',
                'message': 'Config updated',
                'config': config
            })
        else:
            return jsonify({
                'status': 'error',
                'message': 'Failed to save config to database'
            }), 500
    except Exception as e:
        logger.exception(f"Failed to update config: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/hot_ranking')
def get_hot_ranking():
    """Get hot ranking data from Tushare"""
    try:
        date_str = request.args.get('date')
        if date_str:
            try:
                current_date = datetime.strptime(date_str, '%Y-%m-%d')
            except ValueError:
                current_date = datetime.now()
        else:
            current_date = datetime.now()
        
        logger.info(f"Getting hot ranking for {current_date.strftime('%Y-%m-%d')}")
        
        # Get real Tushare data
        symbols, actual_date = get_symbols_from_tushare(current_date)
        
        if symbols:
            logger.info(f"✓ Got {len(symbols)} symbols from Tushare")
            # 使用实际查询的日期
            return_date = actual_date.strftime('%Y%m%d') if actual_date else current_date.strftime('%Y%m%d')
            return jsonify({
                'status': 'success',
                'data': symbols,
                'date': return_date,
                'source': 'tushare'
            })
        else:
            # Fallback to database
            logger.warning("Tushare data not available, trying database")
            db_symbols = get_symbols_from_db(current_date.date())
            if db_symbols:
                return jsonify({
                    'status': 'success',
                    'data': db_symbols,
                    'date': current_date.strftime('%Y%m%d'),
                    'source': 'database'
                })
            else:
                # Last resort: demo data
                logger.info("Using demo data")
                return jsonify({
                    'status': 'success',
                    'data': DEMO_SYMBOLS,
                    'date': current_date.strftime('%Y%m%d'),
                    'source': 'demo'
                })
        
    except Exception as e:
        logger.exception(f"Failed to get hot ranking: {e}")
        return jsonify({
            'status': 'error',
            'message': f'Failed to get hot ranking: {str(e)}'
        }), 500

@app.route('/api/add_symbol', methods=['POST'])
def add_symbol():
    """Add a new symbol"""
    try:
        data = request.get_json()
        code = data.get('code', '').strip().upper()
        name = data.get('name', '').strip()
        hot_value = float(data.get('hot_value', 0))
        levels = data.get('levels', ['L1'])
        
        if not code:
            return jsonify({
                'status': 'error',
                'message': 'Symbol code is required'
            }), 400
        
        trade_date = datetime.now().date()
        
        if add_symbol_to_db(trade_date, code, name or f"转债{code}", hot_value, levels):
            logger.info(f"Added symbol {code}")
            return jsonify({
                'status': 'success',
                'message': f'Symbol {code} added successfully'
            })
        else:
            return jsonify({
                'status': 'error',
                'message': 'Failed to save symbol to database'
            }), 500
    except Exception as e:
        logger.exception(f"Failed to add symbol: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/delete_symbol/<code>', methods=['DELETE'])
def delete_symbol(code):
    """Delete a symbol"""
    try:
        code = code.strip().upper()
        trade_date = datetime.now().date()
        
        if delete_symbol_from_db(trade_date, code):
            logger.info(f"Deleted symbol {code}")
            return jsonify({
                'status': 'success',
                'message': f'Symbol {code} deleted successfully'
            })
        else:
            return jsonify({
                'status': 'error',
                'message': 'Failed to delete symbol from database'
            }), 500
    except Exception as e:
        logger.exception(f"Failed to delete symbol: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/batch_delete', methods=['POST'])
def batch_delete():
    """Batch delete symbols"""
    try:
        data = request.get_json()
        codes = data.get('codes', [])
        date_str = data.get('date')
        
        if date_str:
            try:
                trade_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            except ValueError:
                trade_date = datetime.now().date()
        else:
            trade_date = datetime.now().date()
        
        if not codes:
            return jsonify({
                'status': 'error',
                'message': 'No symbols provided'
            }), 400
        
        success_count = 0
        failed_codes = []
        
        for code in codes:
            code = code.strip().upper()
            if delete_symbol_from_db(trade_date, code):
                success_count += 1
                logger.info(f"Deleted symbol {code}")
            else:
                failed_codes.append(code)
                logger.warning(f"Failed to delete symbol {code}")
        
        message = f'Successfully deleted {success_count}/{len(codes)} symbols'
        if failed_codes:
            message += f'. Failed: {", ".join(failed_codes)}'
        
        return jsonify({
            'status': 'success',
            'message': message,
            'success_count': success_count,
            'failed_count': len(failed_codes),
            'failed_codes': failed_codes
        })
        
    except Exception as e:
        logger.exception(f"Failed to batch delete symbols: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/update_symbol_levels/<code>', methods=['POST'])
def update_symbol_levels(code):
    """Update subscription levels for a symbol"""
    try:
        data = request.get_json()
        code = code.strip().upper()
        levels = data.get('levels', ['L1'])
        
        if not levels:
            levels = ['L1']
        
        trade_date = datetime.now().date()
        
        if update_symbol_levels_in_db(trade_date, code, levels):
            logger.info(f"Updated levels for {code}: {levels}")
            return jsonify({
                'status': 'success',
                'message': f'Levels updated for {code}'
            })
        else:
            return jsonify({
                'status': 'error',
                'message': 'Failed to update levels in database'
            }), 500
    except Exception as e:
        logger.exception(f"Failed to update levels: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/batch_update_levels', methods=['POST'])
def batch_update_levels():
    """Batch update subscription levels for multiple symbols"""
    try:
        data = request.get_json()
        codes = data.get('codes', [])
        levels = data.get('levels', ['L1'])
        date_str = data.get('date')
        
        if date_str:
            try:
                trade_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            except ValueError:
                trade_date = datetime.now().date()
        else:
            trade_date = datetime.now().date()
        
        if not codes:
            return jsonify({
                'status': 'error',
                'message': 'No symbols provided'
            }), 400
        
        if not levels:
            return jsonify({
                'status': 'error',
                'message': 'No levels provided'
            }), 400
        
        success_count = 0
        failed_codes = []
        
        for code in codes:
            code = code.strip().upper()
            if update_symbol_levels_in_db(trade_date, code, levels):
                success_count += 1
                logger.info(f"Updated levels for {code}: {levels}")
            else:
                failed_codes.append(code)
                logger.warning(f"Failed to update levels for {code}")
        
        message = f'Successfully updated {success_count}/{len(codes)} symbols'
        if failed_codes:
            message += f'. Failed: {", ".join(failed_codes)}'
        
        return jsonify({
            'status': 'success',
            'message': message,
            'success_count': success_count,
            'failed_count': len(failed_codes),
            'failed_codes': failed_codes
        })
        
    except Exception as e:
        logger.exception(f"Failed to batch update levels: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/update_symbol/<code>', methods=['POST'])
def update_symbol(code):
    """Update symbol info"""
    try:
        data = request.get_json()
        code = code.strip().upper()
        name = data.get('name', '').strip()
        hot_value = float(data.get('hot_value', 0))
        
        trade_date = datetime.now().date()
        levels = get_symbol_levels_from_db(trade_date, code)
        
        if add_symbol_to_db(trade_date, code, name or f"转债{code}", hot_value, levels):
            logger.info(f"Updated symbol {code}")
            return jsonify({
                'status': 'success',
                'message': f'Symbol {code} updated successfully'
            })
        else:
            return jsonify({
                'status': 'error',
                'message': 'Failed to update symbol in database'
            }), 500
    except Exception as e:
        logger.exception(f"Failed to update symbol: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/get_config')
def get_config_api():
    """Get current configuration"""
    try:
        date_str = request.args.get('date')
        if date_str:
            try:
                current_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            except ValueError:
                current_date = datetime.now().date()
        else:
            current_date = datetime.now().date()
        
        config = get_config_from_db(current_date)
        if not config:
            # Use values from configuration file as defaults
            subscription_config = MODULE1_CONFIG.get('subscription', {})
            default_max_symbols = subscription_config.get('max_symbols', 2)
            default_levels = subscription_config.get('subscription_levels', ['L1', 'L2', 'L10'])
            default_hot_threshold = subscription_config.get('hot_threshold', 0.0)
            
            # Convert levels list to comma-separated string if needed
            if isinstance(default_levels, list):
                default_levels = ','.join(default_levels)
            
            config = {
                'max_symbols': default_max_symbols,
                'subscription_levels': default_levels,
                'hot_threshold': default_hot_threshold
            }
        
        return jsonify(config)
    except Exception as e:
        logger.exception(f"Failed to get config: {e}")
        # Fallback to config file values
        subscription_config = MODULE1_CONFIG.get('subscription', {})
        default_max_symbols = subscription_config.get('max_symbols', 2)
        default_levels = subscription_config.get('subscription_levels', ['L1', 'L2', 'L10'])
        default_hot_threshold = subscription_config.get('hot_threshold', 0.0)
        
        if isinstance(default_levels, list):
            default_levels = ','.join(default_levels)
        
        return jsonify({
            'max_symbols': default_max_symbols,
            'subscription_levels': default_levels,
            'hot_threshold': default_hot_threshold
        })

@app.route('/api/get_prev_trading_day')
def get_prev_trading_day_api():
    """Get previous trading day for a given date"""
    try:
        date_str = request.args.get('date')
        if date_str:
            try:
                current_date = datetime.strptime(date_str, '%Y-%m-%d')
            except ValueError:
                current_date = datetime.now()
        else:
            current_date = datetime.now()
        
        # 获取上一个交易日
        prev_day = get_previous_trading_day(current_date)
        
        return jsonify({
            'status': 'success',
            'current_date': current_date.strftime('%Y-%m-%d'),
            'prev_trading_day': prev_day.strftime('%Y-%m-%d')
        })
    except Exception as e:
        logger.exception(f"Failed to get previous trading day: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/save_symbols', methods=['POST'])
def save_symbols():
    """Save symbols from hot ranking"""
    try:
        data = request.get_json()
        symbols = data.get('symbols', [])
        trade_date = datetime.now().date()
        
        success_count = 0
        for symbol in symbols:
            code = symbol.get('code', '').strip().upper()
            name = symbol.get('name', '').strip()
            hot_value = float(symbol.get('hot_value', 0))
            levels = symbol.get('levels', ['L1'])
            
            logger.info(f"Attempting to save: code={code}, name={name}, hot_value={hot_value}, levels={levels}")
            
            if code:
                result = add_symbol_to_db(trade_date, code, name or f"转债{code}", hot_value, levels)
                logger.info(f"  Save result for {code}: {result}")
                if result:
                    success_count += 1
                else:
                    logger.warning(f"  Failed to save {code}")
            else:
                logger.warning(f"  Skipping symbol with empty code: {symbol}")
        
        logger.info(f"Saved {success_count}/{len(symbols)} symbols to database")
        return jsonify({
            'status': 'success',
            'message': f'Saved {success_count} symbols',
            'count': success_count
        })
    except Exception as e:
        logger.exception(f"Failed to save symbols: {e}")
        return jsonify({
            'status': 'error',
            'message': f'Failed to save symbols: {str(e)}'
        }), 500

@app.route('/api/get_symbols')
def get_symbols():
    """Get all subscribed symbols"""
    try:
        trade_date = datetime.now().date()
        symbols = get_symbols_from_db(trade_date)
        
        return jsonify({
            'status': 'success',
            'symbols': symbols
        })
    except Exception as e:
        logger.exception(f"Failed to get symbols: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/prev_trading_day')
def prev_trading_day():
    """Get previous trading day"""
    try:
        date_str = request.args.get('date')
        if date_str:
            try:
                current_date = datetime.strptime(date_str, '%Y-%m-%d')
            except ValueError:
                current_date = datetime.now()
        else:
            current_date = datetime.now()
        
        # Simple implementation: use Tushare to get prev trading day
        try:
            if ts_pro:
                df = ts_pro.trade_cal(
                    exchange='SSE',
                    start_date=(current_date - timedelta(days=30)).strftime('%Y%m%d'),
                    end_date=current_date.strftime('%Y%m%d')
                )
                if df is not None and not df.empty:
                    trading_days = df[df['is_open'] == 1]['cal_date'].tolist()
                    if trading_days:
                        current_str = current_date.strftime('%Y%m%d')
                        prev_days = [d for d in trading_days if d < current_str]
                        if prev_days:
                            prev_day_str = prev_days[-1]
                            prev_day = datetime.strptime(prev_day_str, '%Y%m%d')
                            return jsonify({
                                'status': 'success',
                                'date': prev_day.strftime('%Y-%m-%d'),
                                'source': 'tushare'
                            })
        except Exception as e:
            logger.warning(f"Failed to get prev trading day from Tushare: {e}")
        
        # Fallback: simple -1 day
        prev_day = current_date - timedelta(days=1)
        return jsonify({
            'status': 'success',
            'date': prev_day.strftime('%Y-%m-%d'),
            'source': 'fallback'
        })
        
    except Exception as e:
        logger.exception(f"Failed to get prev trading day: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/trigger_default_symbols', methods=['POST'])
def trigger_default_symbols():
    """手动触发添加默认标的任务"""
    try:
        logger.info("手动触发添加默认标的任务")
        add_default_symbols_job()
        
        return jsonify({
            'status': 'success',
            'message': '默认标的添加任务已执行'
        })
    except Exception as e:
        logger.exception(f"手动触发任务失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

@app.route('/api/scheduler_status')
def scheduler_status():
    """获取调度器状态"""
    try:
        schedule_config = MODULE1_CONFIG.get('schedule', {})
        enabled = schedule_config.get('enabled', False)
        time_str = schedule_config.get('time', '08:10')
        default_symbols = schedule_config.get('default_symbols', [])
        
        return jsonify({
            'status': 'success',
            'scheduler': {
                'enabled': enabled,
                'time': time_str,
                'default_symbols_count': len(default_symbols),
                'default_symbols': default_symbols
            }
        })
    except Exception as e:
        logger.exception(f"获取调度器状态失败: {e}")
        return jsonify({
            'status': 'error',
            'message': str(e)
        }), 500

# ==================== Main ====================

if __name__ == '__main__':
    print("\n" + "="*60)
    print("Module 1: Complete Subscription Management System")
    print("="*60)
    print("\n[INFO] Starting Flask application...")
    print("[INFO] Access URL: http://127.0.0.1:8001")
    print("[INFO] Config URL: http://127.0.0.1:8001/config")
    
    # 初始化定时任务调度器
    scheduler = setup_scheduler()
    if scheduler:
        print("[INFO] Scheduler initialized successfully")
        print(f"[INFO] Daily task: Add default symbols at {MODULE1_CONFIG.get('schedule', {}).get('time', '08:10')}")
    else:
        print("[INFO] Scheduler not enabled or initialization failed")
    
    print("[INFO] Press Ctrl+C to stop\n")
    
    app.run(host='0.0.0.0', port=8001, debug=True, use_reloader=False)
