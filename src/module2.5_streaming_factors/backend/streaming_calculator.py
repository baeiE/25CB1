# coding: utf-8
"""
流式因子计算器
实现6个高频因子的增量计算
"""
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import numpy as np
from collections import deque

from .factor_buffer import FactorWindow, FactorBuffer, WindowManager

logger = logging.getLogger(__name__)


class StreamingFactorCalculator:
    """
    流式因子计算器主类
    维护滑动窗口，实现增量因子计算
    """
    
    def __init__(self, config: Dict, db_manager=None, factor_params: Dict = None):
        """
        Args:
            config: 配置字典
            db_manager: 数据库管理器
            factor_params: 全局因子参数（从factor_parameters.yaml加载）
        """
        self.config = config
        self.db = db_manager
        self.factor_params = factor_params or {}
        
        # 窗口管理器
        window_config = config.get('sliding_window', {})
        self.window_manager = WindowManager(
            default_window_size=window_config.get('default_size', 30),
            max_symbols=1000
        )
        
        # 因子缓冲区（传入db_manager）
        storage_config = config.get('factor_storage', {})
        self.factor_buffer = FactorBuffer(
            batch_size=storage_config.get('batch_size', 100),
            flush_interval=storage_config.get('flush_interval', 5),
            db_manager=db_manager  # 传入数据库管理器
        )
        
        # 实时因子计算器列表（使用全局参数配置）
        realtime_config = config.get('realtime_factors', {})
        self.realtime_calculators = self._init_realtime_calculators(realtime_config)
        
        # 统计信息
        self.stats = {
            'total_ticks': 0,
            'factors_calculated': 0,
            'factors_saved': 0,
            'errors': 0
        }
        
        logger.info(f"流式因子计算器初始化完成: {len(self.realtime_calculators)} 个实时因子")
        if self.factor_params:
            logger.info(f"[OK] 使用全局参数配置: {len(self.factor_params)} 个因子参数")
    
    def _init_realtime_calculators(self, config: Dict) -> List:
        """初始化实时因子计算器，使用全局参数配置"""
        calculators = []
        
        if not config.get('enabled', True):
            return calculators
        
        factor_configs = config.get('factors', [])
        
        for fc in factor_configs:
            name = fc['name']
            enabled = fc.get('enabled', True)
            
            if not enabled:
                logger.info(f"因子 {name} 已禁用，跳过")
                continue
            
            try:
                # 从全局参数配置获取参数
                params = self.factor_params.get(name, {})
                
                # 创建计算器实例（传递参数字典）
                if name == 'InstantReturn':
                    calculators.append(InstantReturnCalculator(params))
                elif name == 'BigOrderInflow':
                    calculators.append(BigOrderInflowCalculator(params))
                elif name == 'PulseIntensity':
                    calculators.append(PulseIntensityCalculator(params))
                elif name == 'VWAP':
                    calculators.append(VWAPCalculator(params))
                elif name == 'BigOrderRatio':
                    calculators.append(BigOrderRatioCalculator(params))
                elif name == 'VolumeImpulse':
                    calculators.append(VolumeImpulseCalculator(params))
                else:
                    logger.warning(f"未知的因子类型: {name}")
                    continue
                    
                logger.info(f"✓ 初始化流式因子: {name}, params={params}")
            except Exception as e:
                logger.error(f"初始化因子 {name} 失败: {e}")
                import traceback
                traceback.print_exc()
        
        return calculators
    
    def on_l2_tick(self, symbol: str, tick_data: Dict[str, Any]):
        """
        处理L2逐笔数据
        
        Args:
            symbol: 标的代码
            tick_data: {
                'price': float,
                'volume': int,
                'time': datetime,
                'trade_type': 'B'/'S',  # 可选
                ...
            }
        """
        try:
            self.stats['total_ticks'] += 1
            
            # 1. 更新滑动窗口
            window = self.window_manager.get_window(symbol)
            window.append(tick_data)
            
            # 2. 计算实时因子
            factors = {}
            for calculator in self.realtime_calculators:
                if calculator.data_source == 'L2':
                    try:
                        value = calculator.calculate_incremental(window)
                        factors[calculator.name] = value
                        self.stats['factors_calculated'] += 1
                    except Exception as e:
                        logger.error(f"计算因子 {calculator.name} 失败: {e}")
                        self.stats['errors'] += 1
            
            # 3. 保存因子到缓冲区
            if factors:
                self._save_factors(symbol, tick_data.get('time', datetime.now()), factors)
            
        except Exception as e:
            logger.error(f"处理L2 tick失败 {symbol}: {e}")
            self.stats['errors'] += 1
    
    def on_l10_snapshot(self, symbol: str, snapshot_data: Dict[str, Any]):
        """
        处理L10快照数据
        
        Args:
            symbol: 标的代码
            snapshot_data: {
                'price': float,
                'time': datetime,
                'change_rate': float,
                ...
            }
        """
        try:
            # 更新窗口
            window = self.window_manager.get_window(symbol)
            window.append(snapshot_data)
            
            # 计算L10相关因子
            factors = {}
            for calculator in self.realtime_calculators:
                if calculator.data_source == 'L10':
                    try:
                        value = calculator.calculate_incremental(window)
                        factors[calculator.name] = value
                        self.stats['factors_calculated'] += 1
                    except Exception as e:
                        logger.error(f"计算因子 {calculator.name} 失败: {e}")
            
            if factors:
                self._save_factors(symbol, snapshot_data.get('time', datetime.now()), factors)
                
        except Exception as e:
            logger.error(f"处理L10快照失败 {symbol}: {e}")
            self.stats['errors'] += 1
    
    def _save_factors(self, symbol: str, timestamp: datetime, factors: Dict[str, float]):
        """保存因子到缓冲区"""
        for factor_name, factor_value in factors.items():
            if factor_value is None or (isinstance(factor_value, float) and (factor_value != factor_value)):  # NaN check
                continue
                
            saved = self.factor_buffer.add({
                'symbol': symbol,
                'timestamp': timestamp,
                'factor_name': factor_name,
                'factor_value': float(factor_value),
                'calculation_method': 'streaming'  # 标记为流式计算
            })
            
            # 如果触发了flush，更新统计
            if saved > 0:
                self.stats['factors_saved'] += saved
    
    def flush_factors(self) -> int:
        """刷新因子到数据库，返回保存的数量"""
        if self.factor_buffer.is_empty():
            return 0
        
        try:
            # 调用flush并获取保存数量
            saved = self.factor_buffer.flush()
            if saved and saved > 0:
                self.stats['factors_saved'] += saved
            return saved or 0
        except Exception as e:
            logger.error(f"刷新因子失败: {e}")
            self.stats['errors'] += 1
            return 0
    
    def _batch_save_to_db(self, records: List[Dict]) -> int:
        """
        批量保存因子到数据库
        
        Args:
            records: 因子记录列表
        
        Returns:
            保存的记录数
        """
        if not records:
            return 0
        
        conn = None
        try:
            conn = self.db.get_connection()
            cursor = conn.cursor()
            
            # 准备批量插入SQL
            sql = """
                INSERT INTO factor_values 
                (symbol, timestamp, factor_name, factor_value, calculation_method)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (symbol, timestamp, factor_name) 
                DO UPDATE SET 
                    factor_value = EXCLUDED.factor_value,
                    calculation_method = EXCLUDED.calculation_method
            """
            
            # 准备数据
            values = [
                (
                    r['symbol'],
                    r['timestamp'],
                    r['factor_name'],
                    r['factor_value'],
                    r.get('calculation_method', 'streaming')
                )
                for r in records
            ]
            
            # 批量执行
            try:
                cursor.executemany(sql, values)
                conn.commit()
            except Exception as col_err:
                # 如果 calculation_method 字段不存在，回滚并用简化 SQL
                conn.rollback()
                logger.warning(f"calculation_method字段可能不存在，使用简化插入: {col_err}")
                
                sql_simple = """
                    INSERT INTO factor_values 
                    (symbol, timestamp, factor_name, factor_value)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (symbol, timestamp, factor_name) 
                    DO UPDATE SET factor_value = EXCLUDED.factor_value
                """
                values_simple = [(r['symbol'], r['timestamp'], r['factor_name'], r['factor_value']) for r in records]
                cursor.executemany(sql_simple, values_simple)
                conn.commit()
            
            count = len(values)
            logger.info(f"✓ 批量保存 {count} 条流式因子到数据库")
            
            cursor.close()
            return count
            
        except Exception as e:
            logger.error(f"批量保存因子失败: {e}")
            # 回滚事务
            if conn:
                try:
                    conn.rollback()
                except Exception:
                    pass
            return 0
        finally:
            # 确保连接始终返回
            if conn:
                try:
                    self.db.return_connection(conn)
                except Exception as e:
                    logger.warning(f"返回连接失败: {e}")
    
    def get_stats(self) -> Dict:
        """获取统计信息"""
        return {
            **self.stats,
            'active_symbols': len(self.window_manager.get_active_symbols()),
            'buffer_size': self.factor_buffer.size()
        }
    
    def periodic_maintenance(self):
        """定期维护（建议每5分钟调用）"""
        # 清理不活跃窗口
        self.window_manager.periodic_cleanup()
        
        # 强制刷新缓冲区
        if not self.factor_buffer.is_empty():
            self.flush_factors()


# ============ 增量因子计算器 ============

class BaseStreamingCalculator:
    """增量计算器基类"""
    
    def __init__(self, config: Dict = None):
        """
        Args:
            config: 配置字典，如果为None则从全局参数配置加载
        """
        if config is None:
            config = {}
        
        self.name = config.get('name', self.__class__.__name__.replace('Calculator', ''))
        self.data_source = config.get('data_source', 'L2')
        self.window_seconds = config.get('window_seconds', 10)
    
    def calculate_incremental(self, window: FactorWindow) -> float:
        """增量计算因子值"""
        raise NotImplementedError


class InstantReturnCalculator(BaseStreamingCalculator):
    """瞬时涨幅 - 从L10快照计算"""
    
    def __init__(self, params: Dict = None):
        """
        Args:
            params: 从factor_parameters.yaml加载的参数
        """
        if params is None:
            params = {}
        
        config = {
            'name': 'InstantReturn',
            'data_source': 'L10',
            'window_seconds': params.get('lookback_seconds', 10)
        }
        super().__init__(config)
        self.lookback_seconds = config['window_seconds']
    
    def calculate_incremental(self, window: FactorWindow) -> float:
        recent = window.get_recent(self.window_seconds)
        
        if len(recent) < 2:
            return 0.0
        
        first_price = recent[0]['price']
        last_price = recent[-1]['price']
        
        return (last_price - first_price) / first_price if first_price > 0 else 0.0


class BigOrderInflowCalculator(BaseStreamingCalculator):
    """大单流入率 - 从L2逐笔计算"""
    
    def __init__(self, params: Dict = None):
        """
        Args:
            params: 从factor_parameters.yaml加载的参数
        """
        if params is None:
            params = {}
        
        config = {
            'name': 'BigOrderInflow',
            'data_source': 'L2',
            'window_seconds': params.get('window', 20),
            'big_order_threshold': params.get('big_order_threshold', 500000)
        }
        super().__init__(config)
        self.threshold = config['big_order_threshold']
        self.window = config['window_seconds']
    
    def calculate_incremental(self, window: FactorWindow) -> float:
        recent = window.get_recent(self.window_seconds)
        
        if len(recent) < 2:
            return 0.0
        
        big_buy_volume = 0
        total_volume = 0
        
        for tick in recent:
            price = tick.get('price', 0)
            volume = tick.get('volume', 0)
            amount = price * volume
            
            total_volume += volume
            
            # 判断大单买入
            if amount >= self.threshold and tick.get('trade_type') == 'B':
                big_buy_volume += volume
        
        return big_buy_volume / total_volume if total_volume > 0 else 0.0


class VWAPCalculator(BaseStreamingCalculator):
    """VWAP - 成交量加权均价"""
    
    def __init__(self, params: Dict = None):
        """
        Args:
            params: 从factor_parameters.yaml加载的参数
        """
        if params is None:
            params = {}
        
        config = {
            'name': 'VWAP',
            'data_source': 'L2',
            'window_seconds': params.get('window', 20)
        }
        super().__init__(config)
        self.cumulative_pv = {}  # {symbol: cumulative price*volume}
        self.cumulative_v = {}   # {symbol: cumulative volume}
        self.reset_date = {}     # {symbol: date}
    
    def calculate_incremental(self, window: FactorWindow) -> float:
        symbol = window.symbol
        
        if not window.data:
            return 0.0
        
        latest = window.data[-1]
        current_time = latest.get('time', datetime.now())
        current_date = current_time.date()
        
        # 每日重置
        if symbol not in self.reset_date or self.reset_date[symbol] != current_date:
            self.cumulative_pv[symbol] = 0
            self.cumulative_v[symbol] = 0
            self.reset_date[symbol] = current_date
        
        # 增量更新
        price = latest.get('price', 0)
        volume = latest.get('volume', 0)
        
        self.cumulative_pv[symbol] += price * volume
        self.cumulative_v[symbol] += volume
        
        if self.cumulative_v[symbol] > 0:
            return self.cumulative_pv[symbol] / self.cumulative_v[symbol]
        return 0.0


class BigOrderRatioCalculator(BaseStreamingCalculator):
    """大单占比"""
    
    def __init__(self, params: Dict = None):
        """
        Args:
            params: 从factor_parameters.yaml加载的参数
        """
        if params is None:
            params = {}
        
        config = {
            'name': 'BigOrderRatio',
            'data_source': 'L2',
            'window_seconds': params.get('window', 10),
            'big_order_threshold': params.get('big_order_threshold', 1000000)
        }
        super().__init__(config)
        self.threshold = config['big_order_threshold']
    
    def calculate_incremental(self, window: FactorWindow) -> float:
        recent = window.get_recent(self.window_seconds)
        
        if len(recent) < 2:
            return 0.0
        
        big_order_count = sum(
            1 for tick in recent
            if tick.get('price', 0) * tick.get('volume', 0) >= self.threshold
        )
        
        return big_order_count / len(recent) if recent else 0.0


class PulseIntensityCalculator(BaseStreamingCalculator):
    """脉冲强度 - 检测连续大单"""
    
    def __init__(self, params: Dict = None):
        """
        Args:
            params: 从factor_parameters.yaml加载的参数
        """
        if params is None:
            params = {}
        
        config = {
            'name': 'PulseIntensity',
            'data_source': 'L2',
            'window_seconds': 10,
            'threshold_amount': params.get('threshold_amount', 500000),
            'interval_sec': params.get('interval_sec', 1),
            'consecutive': params.get('consecutive', 3)
        }
        super().__init__(config)
        self.threshold = config['threshold_amount']
        self.interval = config['interval_sec']
        self.consecutive = config['consecutive']
    
    def calculate_incremental(self, window: FactorWindow) -> float:
        recent = window.get_recent(self.window_seconds)
        
        if len(recent) < self.consecutive:
            return 0.0
        
        # 筛选大单
        big_orders = [
            tick for tick in recent
            if tick.get('price', 0) * tick.get('volume', 0) >= self.threshold
        ]
        
        if len(big_orders) < self.consecutive:
            return 0.0
        
        # 检查最近N笔大单的间隔
        recent_big = big_orders[-self.consecutive:]
        
        max_interval = 0
        for i in range(1, len(recent_big)):
            interval = (recent_big[i]['time'] - recent_big[i-1]['time']).total_seconds()
            max_interval = max(max_interval, interval)
        
        # 如果间隔都小于阈值，返回1（检测到脉冲）
        return 1.0 if max_interval < self.interval else 0.0


class VolumeImpulseCalculator(BaseStreamingCalculator):
    """量能脉冲 - 检测量能突增"""
    
    def __init__(self, params: Dict = None):
        """
        Args:
            params: 从factor_parameters.yaml加载的参数
        """
        if params is None:
            params = {}
        
        config = {
            'name': 'VolumeImpulse',
            'data_source': 'L2',
            'window_seconds': params.get('window_sec', 10),
            'impulse_threshold': 2.0
        }
        super().__init__(config)
        self.impulse_threshold = config['impulse_threshold']
    
    def calculate_incremental(self, window: FactorWindow) -> float:
        recent = window.get_recent(self.window_seconds)
        
        if len(recent) < 4:
            return 0.0
        
        # 分成两半计算
        mid = len(recent) // 2
        first_half = recent[:mid]
        second_half = recent[mid:]
        
        vol_first = sum(tick.get('volume', 0) for tick in first_half)
        vol_second = sum(tick.get('volume', 0) for tick in second_half)
        
        # 后半段量能是前半段的N倍
        if vol_first > 0:
            ratio = vol_second / vol_first
            return max(0, ratio - 1)  # 返回超出基准的倍数
        
        return 0.0

