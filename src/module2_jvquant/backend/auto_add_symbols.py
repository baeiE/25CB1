# coding: utf-8
"""
自动添加订阅标的功能（独立实现，不依赖 Module1）
当数据库中今日标的为空时，自动从 Tushare 获取热榜数据并添加
"""
import logging
import sys
import os
from datetime import datetime, date, timedelta
import psycopg2
import pandas as pd

logger = logging.getLogger(__name__)


class AutoAddSymbols:
    """自动添加订阅标的（独立实现）"""
    
    def __init__(self, config):
        """
        初始化
        
        Args:
            config: 配置字典，包含tushare token、数据库配置等
        """
        self.config = config
        self.tushare_token = config.get('jvquant', {}).get('tushare_token', '')
        self.db_config = config.get('database', {})
        
        # 初始化 Tushare
        self.ts_pro = None
        try:
            import tushare as ts
            if self.tushare_token:
                ts.set_token(self.tushare_token)
                self.ts_pro = ts.pro_api()
                logger.info("✓ Tushare API 初始化成功")
            else:
                logger.warning("未配置 Tushare token")
        except Exception as e:
            logger.error(f"Tushare API 初始化失败: {e}")
        
    def _get_db_connection(self):
        """获取数据库连接"""
        try:
            conn = psycopg2.connect(
                host=self.db_config.get('host', 'localhost'),
                port=self.db_config.get('port', 5432),
                database=self.db_config.get('database', 'financial_data'),
                user=self.db_config.get('user', 'postgres'),
                password=self.db_config.get('password', 'postgres')
            )
            return conn
        except Exception as e:
            logger.error(f"数据库连接失败: {e}")
            return None
    
    def is_trading_day(self, check_date: date) -> bool:
        """检查是否为交易日"""
        if not self.ts_pro:
            # 简单判断：周一到周五
            return check_date.weekday() < 5
        
        try:
            date_str = check_date.strftime('%Y%m%d')
            df = self.ts_pro.trade_cal(
                exchange='SSE',
                start_date=date_str,
                end_date=date_str,
                is_open='1'
            )
            return df is not None and not df.empty
        except Exception as e:
            logger.warning(f"检查交易日失败: {e}")
            return check_date.weekday() < 5
    
    def get_previous_trading_day(self, check_date: date) -> date:
        """获取上一个交易日"""
        if not self.ts_pro:
            # 简单回退1天（跳过周末）
            prev = check_date - timedelta(days=1)
            while prev.weekday() >= 5:
                prev = prev - timedelta(days=1)
            return prev
        
        try:
            end_date = check_date.strftime('%Y%m%d')
            start_date = (check_date - timedelta(days=60)).strftime('%Y%m%d')
            
            df = self.ts_pro.trade_cal(
                exchange='SSE',
                start_date=start_date,
                end_date=end_date,
                is_open='1'
            )
            
            if df is not None and not df.empty:
                trading_days = sorted(df['cal_date'].tolist())
                current_str = check_date.strftime('%Y%m%d')
                prev_days = [d for d in trading_days if d < current_str]
                
                if prev_days:
                    return datetime.strptime(prev_days[-1], '%Y%m%d').date()
            
            # Fallback
            prev = check_date - timedelta(days=1)
            while prev.weekday() >= 5:
                prev = prev - timedelta(days=1)
            return prev
            
        except Exception as e:
            logger.warning(f"获取上一交易日失败: {e}")
            prev = check_date - timedelta(days=1)
            while prev.weekday() >= 5:
                prev = prev - timedelta(days=1)
            return prev
    
    def check_and_add_symbols(self, trade_date=None) -> dict:
        """
        检查并添加标的
        
        Args:
            trade_date: 交易日期，默认今天
            
        Returns:
            {
                'success': bool,
                'action': 'skip' | 'auto_added' | 'error',
                'count': int,
                'message': str
            }
        """
        if trade_date is None:
            trade_date = date.today()
        
        try:
            # 1. 检查今日是否有订阅标的
            conn = self._get_db_connection()
            if not conn:
                return {
                    'success': False,
                    'action': 'error',
                    'count': 0,
                    'message': '数据库连接失败'
                }
            
            try:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT COUNT(*) FROM market_data
                    WHERE level1_date = %s AND level3_type = 'INFO'
                """, (trade_date,))
                
                count = cursor.fetchone()[0]
                
                if count > 0:
                    logger.info(f"今日已有 {count} 个订阅标的，无需自动添加")
                    return {
                        'success': True,
                        'action': 'skip',
                        'count': count,
                        'message': f'今日已有{count}个订阅标的'
                    }
            finally:
                conn.close()
            
            # 2. 今日无标的，自动添加
            logger.info("今日无订阅标的，开始自动添加...")
            
            result = self._auto_add_symbols(trade_date)
            
            if result['success']:
                logger.info(f"✓ 自动添加标的成功: {result['count']}个")
                return {
                    'success': True,
                    'action': 'auto_added',
                    'count': result['count'],
                    'message': f'自动添加了{result["count"]}个标的'
                }
            else:
                logger.error(f"✗ 自动添加标的失败: {result['message']}")
                return {
                    'success': False,
                    'action': 'error',
                    'count': 0,
                    'message': result['message']
                }
                
        except Exception as e:
            logger.error(f"检查并添加标的失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return {
                'success': False,
                'action': 'error',
                'count': 0,
                'message': str(e)
            }
    
    def _auto_add_symbols(self, trade_date: date) -> dict:
        """
        自动添加标的（独立实现，不依赖 Module1）
        
        Args:
            trade_date: 交易日期
            
        Returns:
            {'success': bool, 'count': int, 'message': str}
        """
        try:
            # 1. 检查是否为交易日
            if not self.is_trading_day(trade_date):
                # 非交易日，获取上一个交易日
                prev_day = self.get_previous_trading_day(trade_date)
                logger.info(f"{trade_date} 非交易日，使用上一交易日: {prev_day}")
                trade_date = prev_day
            
            # 2. 从 Tushare 获取可转债热榜数据
            symbols = self._fetch_hot_ranking(trade_date)
            
            if not symbols:
                return {
                    'success': False,
                    'count': 0,
                    'message': '无法获取热榜数据'
                }
            
            # 3. 根据配置筛选标的
            max_symbols = self.config.get('jvquant', {}).get('subscription', {}).get('max_symbols', 2)
            hot_threshold = self.config.get('jvquant', {}).get('subscription', {}).get('hot_threshold', 0.0)
            default_levels = self.config.get('jvquant', {}).get('subscription', {}).get('subscription_levels', ['L1', 'L2', 'L10'])
            
            # 过滤热度
            symbols = [s for s in symbols if s['hot_value'] >= hot_threshold]
            
            # 限制数量
            symbols = symbols[:max_symbols]
            
            if not symbols:
                return {
                    'success': False,
                    'count': 0,
                    'message': f'没有符合条件的标的（热度阈值: {hot_threshold}）'
                }
            
            # 4. 保存到数据库
            saved_count = self._save_symbols_to_db(trade_date, symbols, default_levels)
            
            if saved_count > 0:
                return {
                    'success': True,
                    'count': saved_count,
                    'message': f'成功添加{saved_count}个标的'
                }
            else:
                return {
                    'success': False,
                    'count': 0,
                    'message': '保存标的到数据库失败'
                }
                
        except Exception as e:
            logger.error(f"自动添加标的异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return {
                'success': False,
                'count': 0,
                'message': f'执行异常: {str(e)}'
            }
    
    def _fetch_hot_ranking(self, trade_date: date) -> list:
        """
        从 Tushare 获取可转债热榜数据
        
        Args:
            trade_date: 交易日期
            
        Returns:
            [{'code': '113697.SH', 'name': 'XXX转债', 'hot_value': 85.5}, ...]
        """
        if not self.ts_pro:
            logger.error("Tushare API 未初始化")
            return []
        
        try:
            date_str = trade_date.strftime('%Y%m%d')
            logger.info(f"从 Tushare 获取热榜数据: {date_str}")
            
            # 调用 Tushare ths_hot 接口
            df = self.ts_pro.ths_hot(trade_date=date_str, market='可转债')
            
            if df is None or df.empty:
                logger.warning(f"Tushare 未返回热榜数据: {date_str}")
                return []
            
            logger.info(f"获取到 {len(df)} 条热榜记录")
            
            # 转换为标准格式
            symbols = []
            for _, row in df.iterrows():
                try:
                    symbols.append({
                        'code': row['ts_code'],
                        'name': row['ts_name'],
                        'hot_value': float(row['hot']) if 'hot' in row and row['hot'] else 0.0
                    })
                except Exception as e:
                    logger.warning(f"处理记录失败: {e}")
                    continue
            
            # 按热度排序
            symbols = sorted(symbols, key=lambda x: x['hot_value'], reverse=True)
            
            logger.info(f"✓ 成功获取 {len(symbols)} 个可转债热榜数据")
            return symbols
            
        except Exception as e:
            logger.error(f"获取热榜数据失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return []
    
    def _save_symbols_to_db(self, trade_date: date, symbols: list, default_levels: list) -> int:
        """
        保存标的到数据库
        
        Args:
            trade_date: 交易日期
            symbols: 标的列表
            default_levels: 默认订阅级别
            
        Returns:
            成功保存的数量
        """
        conn = self._get_db_connection()
        if not conn:
            logger.error("数据库连接失败")
            return 0
        
        saved_count = 0
        
        try:
            cursor = conn.cursor()
            
            for symbol in symbols:
                try:
                    code = symbol['code']
                    name = symbol['name']
                    hot_value = symbol['hot_value']
                    
                    # 1. 保存 INFO 记录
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
                    
                    # 2. 保存订阅级别记录
                    for level in default_levels:
                        cursor.execute("""
                            INSERT INTO market_data (
                                level1_date, level2_symbol, level3_type, level4_seq
                            ) VALUES (%s, %s, %s, 0)
                            ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq)
                            DO NOTHING
                        """, (trade_date, code, level))
                    
                    saved_count += 1
                    logger.info(f"✓ 保存标的: {code} ({name}), 热度: {hot_value}")
                    
                except Exception as e:
                    logger.error(f"保存标的 {symbol.get('code')} 失败: {e}")
                    continue
            
            conn.commit()
            logger.info(f"✓ 成功保存 {saved_count} 个标的到数据库")
            
        except Exception as e:
            logger.error(f"保存标的到数据库失败: {e}")
            conn.rollback()
            saved_count = 0
            
        finally:
            conn.close()
        
        return saved_count


def test_auto_add():
    """测试自动添加功能"""
    import yaml
    import io
    
    # 设置UTF-8输出
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # 加载配置（修正路径）
    config_path = os.path.join(os.path.dirname(__file__), '../configs/jvquant_config.yaml')
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    # 测试
    auto_add = AutoAddSymbols(config)
    result = auto_add.check_and_add_symbols()
    
    print("\n" + "="*60)
    print("测试结果:")
    print(f"  成功: {result['success']}")
    print(f"  动作: {result['action']}")
    print(f"  数量: {result['count']}")
    print(f"  消息: {result['message']}")
    print("="*60)


if __name__ == '__main__':
    test_auto_add()

