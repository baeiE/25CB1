#!/usr/bin/env python
# coding: utf-8
"""
每日因子同步脚本
作为Module2.5的兜底方案，确保因子数据持续可用

可以设置为Windows任务计划程序，每天收盘后自动运行
"""
import sys
import os
import logging
from datetime import datetime, date, timedelta
from pathlib import Path
import psycopg2
import yaml
import numpy as np
import pandas as pd

# 添加项目根目录
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / 'src' / 'module3_factor'))

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(project_root / 'logs' / 'daily_factor_sync.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


def load_db_config():
    """加载数据库配置"""
    config_path = project_root / 'configs' / 'database.yaml'
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
        return config['database']['postgresql']


def get_dates_needing_factors():
    """获取需要计算因子的日期（有市场数据但无因子数据）"""
    config = load_db_config()
    conn = psycopg2.connect(**config)
    cursor = conn.cursor()
    
    # 查找有市场数据但因子数据不足的日期
    cursor.execute("""
        WITH market_dates AS (
            SELECT level1_date, COUNT(*) as market_count
            FROM market_data 
            WHERE level3_type = 'L1'
              AND level1_date >= CURRENT_DATE - INTERVAL '30 days'
              AND latest_price > 0
            GROUP BY level1_date
            HAVING COUNT(*) >= 100
        ),
        factor_dates AS (
            SELECT timestamp::date as factor_date, COUNT(*) as factor_count
            FROM factor_values
            WHERE timestamp >= CURRENT_DATE - INTERVAL '30 days'
            GROUP BY timestamp::date
        )
        SELECT 
            m.level1_date,
            m.market_count,
            COALESCE(f.factor_count, 0) as factor_count
        FROM market_dates m
        LEFT JOIN factor_dates f ON m.level1_date = f.factor_date
        WHERE COALESCE(f.factor_count, 0) < m.market_count * 0.1  -- 因子数据不足市场数据的10%
        ORDER BY m.level1_date DESC
    """)
    
    dates = cursor.fetchall()
    cursor.close()
    conn.close()
    
    return dates


def get_symbols_for_date(trade_date):
    """获取指定日期有数据的标的"""
    config = load_db_config()
    conn = psycopg2.connect(**config)
    cursor = conn.cursor()
    
    cursor.execute("""
        SELECT DISTINCT level2_symbol, COUNT(*) as cnt
        FROM market_data
        WHERE level1_date = %s
          AND level3_type = 'L1'
          AND latest_price > 0
        GROUP BY level2_symbol
        HAVING COUNT(*) >= 100
        ORDER BY COUNT(*) DESC
    """, (trade_date,))
    
    symbols = cursor.fetchall()
    cursor.close()
    conn.close()
    
    return symbols


def calculate_factors_for_symbol(symbol, trade_date, conn):
    """为单个标的计算因子（简化版本，使用L1数据）"""
    cursor = conn.cursor()
    
    # 获取当日L1数据
    cursor.execute("""
        SELECT push_time, latest_price, volume, change_rate
        FROM market_data
        WHERE level2_symbol = %s
          AND level1_date = %s
          AND level3_type = 'L1'
          AND latest_price > 0
        ORDER BY push_time
    """, (symbol, trade_date))
    
    rows = cursor.fetchall()
    cursor.close()
    
    if len(rows) < 60:  # 至少需要60条数据
        return []
    
    # 转换为DataFrame，并将Decimal转换为float
    df = pd.DataFrame(rows, columns=['timestamp', 'price', 'volume', 'change_rate'])
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    # 转换Decimal类型为float
    df['price'] = df['price'].astype(float)
    df['volume'] = df['volume'].astype(float)
    df['change_rate'] = df['change_rate'].astype(float)
    df = df.set_index('timestamp').sort_index()
    
    # 计算因子
    window = 20
    zscore_window = 60
    
    def zscore(series, win=zscore_window):
        mean = series.rolling(window=win, min_periods=1).mean()
        std = series.rolling(window=win, min_periods=1).std().replace(0, 1)
        return ((series - mean) / std).clip(-3, 3)
    
    # 基础指标
    df['return'] = df['price'].pct_change()
    df['momentum'] = df['price'].diff(window)
    df['acceleration'] = df['momentum'].diff()
    
    # RSI
    delta = df['price'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss.replace(0, 0.001)
    df['rsi'] = 100 - (100 / (1 + rs))
    
    # VWAP
    df['vwap'] = (df['price'] * df['volume']).cumsum() / df['volume'].cumsum()
    df['vwap_deviation'] = (df['price'] - df['vwap']) / df['vwap']
    
    # 量能指标
    df['volume_ma'] = df['volume'].rolling(window=window).mean()
    df['volume_ratio'] = df['volume'] / df['volume_ma'].replace(0, 1)
    df['volatility'] = df['return'].rolling(window=window).std()
    
    # Z-score标准化的因子
    df['InstantReturn'] = zscore(df['return'].fillna(0))
    df['Acceleration'] = zscore(df['acceleration'].fillna(0))
    df['RSI14'] = (df['rsi'].fillna(50) - 50) / 50
    df['VWAP'] = zscore(df['vwap_deviation'].fillna(0))
    df['VolumeImpulse'] = zscore(df['volume_ratio'].fillna(1) - 1)
    df['Momentum'] = zscore(df['price'].pct_change(periods=window).fillna(0))
    df['PriceBreakout'] = zscore(df['return'].rolling(5).sum().fillna(0))
    df['BigOrderInflow'] = zscore(df['volume'] * df['return'].fillna(0))
    df['VolumeConcentration'] = zscore(df['volume'].rolling(10).std().fillna(0))
    df['VPDivergence'] = zscore(df['return'].fillna(0) * df['volume_ratio'].fillna(1))
    df['PulseIntensity'] = zscore(df['return'].fillna(0) * df['volume_ratio'].fillna(1))
    df['ExhaustionCounter'] = zscore(-df['return'].rolling(5).sum().fillna(0) * df['volatility'].fillna(0))
    
    # 无法从L1计算的因子置0
    for factor in ['OrderEatingSpeed', 'OrderWallStability', 'BigOrderWithdraw', 
                   'FollowStrength', 'ChaseRisk', 'BigOrderRatio']:
        df[factor] = 0.0
    
    df = df.fillna(0)
    
    # 因子列表
    factor_names = [
        'InstantReturn', 'Acceleration', 'PriceBreakout', 'BigOrderInflow',
        'VolumeConcentration', 'VPDivergence', 'OrderEatingSpeed', 'OrderWallStability',
        'BigOrderWithdraw', 'FollowStrength', 'ChaseRisk', 'PulseIntensity',
        'ExhaustionCounter', 'VWAP', 'BigOrderRatio', 'VolumeImpulse', 'RSI14', 'Momentum'
    ]
    
    # 生成记录（跳过前60行）
    records = []
    for ts, row in df.iloc[60:].iterrows():
        for factor_name in factor_names:
            if factor_name in df.columns:
                value = float(row[factor_name])
                if not np.isnan(value) and not np.isinf(value):
                    records.append({
                        'symbol': symbol,
                        'timestamp': ts,
                        'factor_name': factor_name,
                        'factor_value': value
                    })
    
    return records


def save_factors(records, conn):
    """保存因子到数据库"""
    if not records:
        return 0
    
    cursor = conn.cursor()
    saved = 0
    
    for rec in records:
        try:
            cursor.execute("""
                INSERT INTO factor_values (symbol, timestamp, factor_name, factor_value, calculation_method)
                VALUES (%s, %s, %s, %s, 'batch')
                ON CONFLICT (symbol, timestamp, factor_name) 
                DO UPDATE SET factor_value = EXCLUDED.factor_value
            """, (rec['symbol'], rec['timestamp'], rec['factor_name'], rec['factor_value']))
            saved += 1
        except Exception as e:
            continue
    
    conn.commit()
    cursor.close()
    return saved


def sync_factors():
    """主同步函数"""
    logger.info("=" * 60)
    logger.info("每日因子同步开始")
    logger.info("=" * 60)
    
    # 检查需要计算因子的日期
    dates = get_dates_needing_factors()
    
    if not dates:
        logger.info("✓ 所有日期的因子数据都已完整")
        return
    
    logger.info(f"发现 {len(dates)} 个日期需要补充因子数据:")
    for d, market_cnt, factor_cnt in dates[:5]:
        logger.info(f"  {d}: 市场数据={market_cnt}, 因子数据={factor_cnt}")
    
    # 连接数据库
    config = load_db_config()
    conn = psycopg2.connect(**config)
    
    total_saved = 0
    
    for trade_date, market_cnt, factor_cnt in dates:
        logger.info(f"\n处理日期: {trade_date}")
        
        # 获取标的列表
        symbols = get_symbols_for_date(trade_date)
        if not symbols:
            logger.info(f"  无可用标的，跳过")
            continue
        
        logger.info(f"  找到 {len(symbols)} 个标的")
        
        day_saved = 0
        for symbol, cnt in symbols:
            try:
                records = calculate_factors_for_symbol(symbol, trade_date, conn)
                if records:
                    saved = save_factors(records, conn)
                    day_saved += saved
            except Exception as e:
                logger.error(f"  {symbol} 失败: {e}")
                continue
        
        total_saved += day_saved
        logger.info(f"  日期 {trade_date} 完成: 保存 {day_saved} 条因子")
    
    conn.close()
    
    logger.info("\n" + "=" * 60)
    logger.info(f"同步完成，共保存 {total_saved} 条因子数据")
    logger.info("=" * 60)


def check_module25_status():
    """检查Module2.5状态"""
    import requests
    
    try:
        resp = requests.get('http://127.0.0.1:8025/api/stats', timeout=5)
        if resp.ok:
            data = resp.json()
            calc_stats = data.get('calculator', {})
            logger.info("Module2.5状态:")
            logger.info(f"  处理Tick数: {calc_stats.get('total_ticks', 0)}")
            logger.info(f"  计算因子数: {calc_stats.get('factors_calculated', 0)}")
            logger.info(f"  保存因子数: {calc_stats.get('factors_saved', 0)}")
            logger.info(f"  错误次数: {calc_stats.get('errors', 0)}")
            
            if calc_stats.get('factors_saved', 0) == 0:
                logger.warning("⚠️ Module2.5 factors_saved=0，因子未保存到数据库")
                return False
            return True
        else:
            logger.warning("⚠️ Module2.5 响应异常")
            return False
    except Exception as e:
        logger.warning(f"⚠️ Module2.5 无法连接: {e}")
        return False


if __name__ == '__main__':
    import argparse
    
    parser = argparse.ArgumentParser(description='每日因子同步')
    parser.add_argument('--check', action='store_true', help='只检查状态，不执行同步')
    parser.add_argument('--force', action='store_true', help='强制同步所有日期')
    
    args = parser.parse_args()
    
    # 确保logs目录存在
    (project_root / 'logs').mkdir(exist_ok=True)
    
    if args.check:
        # 只检查状态
        logger.info("检查系统状态...")
        module25_ok = check_module25_status()
        
        dates = get_dates_needing_factors()
        if dates:
            logger.info(f"\n需要补充因子的日期: {len(dates)} 天")
            for d, market_cnt, factor_cnt in dates[:5]:
                logger.info(f"  {d}: 市场={market_cnt}, 因子={factor_cnt}")
        else:
            logger.info("\n✓ 因子数据完整")
    else:
        # 执行同步
        try:
            sync_factors()
        except KeyboardInterrupt:
            logger.info("\n用户中断")
        except Exception as e:
            logger.error(f"同步失败: {e}")
            import traceback
            traceback.print_exc()

