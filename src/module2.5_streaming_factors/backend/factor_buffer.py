# coding: utf-8
"""
滑动窗口缓冲区
为每个标的维护时间窗口数据，支持高效的增量计算
"""
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Optional, Any
import numpy as np
import logging

logger = logging.getLogger(__name__)


class FactorWindow:
    """
    滑动窗口数据结构
    用于维护固定时间窗口的tick数据
    """
    
    def __init__(self, window_size: int = 30, symbol: str = ""):
        """
        Args:
            window_size: 窗口大小（秒）
            symbol: 标的代码
        """
        self.symbol = symbol
        self.window_size = window_size
        self.data = deque()  # 存储tick数据
        self.last_cleanup = datetime.now()
        
    def append(self, tick: Dict[str, Any]):
        """
        添加新的tick数据
        
        Args:
            tick: {'time': datetime, 'price': float, 'volume': int, ...}
        """
        # 规范时间字段，确保为朴素datetime
        tick['time'] = self._normalize_time(tick.get('time'))

        self.data.append(tick)
        
        # 自动清理过期数据
        self._cleanup()
    
    def _normalize_time(self, value: Any) -> datetime:
        """将不同格式的时间值统一转换为naive datetime"""
        if value is None:
            return datetime.now()
        
        # pandas.Timestamp 或类似对象
        if hasattr(value, "to_pydatetime"):
            try:
                value = value.to_pydatetime()
            except Exception:
                pass
        
        # 字符串格式
        if isinstance(value, str):
            cleaned = value.strip()
            cleaned = cleaned.replace("T", " ").replace("Z", "")
            for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
                try:
                    value = datetime.strptime(cleaned, fmt)
                    break
                except ValueError:
                    continue
            else:
                try:
                    value = datetime.fromisoformat(cleaned)
                except ValueError:
                    logger.warning("无法解析时间字符串 %s，使用当前时间", value)
                    return datetime.now()
        
        # 数字时间戳（秒）
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value)
        
        if isinstance(value, datetime):
            if value.tzinfo is not None:
                return value.astimezone(timezone.utc).replace(tzinfo=None)
            return value
        
        logger.warning("未知时间类型 %s，使用当前时间", type(value))
        return datetime.now()
    
    def _cleanup(self):
        """清理超出窗口大小的数据"""
        if not self.data:
            return
        
        cutoff_time = datetime.now() - timedelta(seconds=self.window_size)
        
        # 从左侧移除过期数据
        while self.data and self.data[0]['time'] < cutoff_time:
            self.data.popleft()
    
    def get_recent(self, seconds: int = None) -> List[Dict]:
        """
        获取最近N秒的数据
        
        Args:
            seconds: 秒数，None表示全部
        
        Returns:
            List of tick data
        """
        if not self.data:
            return []
        
        if seconds is None:
            return list(self.data)
        
        cutoff_time = self.data[-1]['time'] - timedelta(seconds=seconds)
        return [d for d in self.data if d['time'] >= cutoff_time]
    
    def get_stats(self) -> Dict[str, float]:
        """
        快速统计窗口内的数据
        
        Returns:
            dict: 统计数据
        """
        if not self.data:
            return {
                'count': 0,
                'mean_price': 0.0,
                'std_price': 0.0,
                'total_volume': 0.0,
                'vwap': 0.0
            }
        
        prices = [d['price'] for d in self.data if 'price' in d]
        volumes = [d['volume'] for d in self.data if 'volume' in d]
        
        if not prices or not volumes:
            return {'count': len(self.data)}
        
        total_volume = np.sum(volumes)
        vwap = np.sum([p * v for p, v in zip(prices, volumes)]) / total_volume if total_volume > 0 else 0.0
        
        return {
            'count': len(self.data),
            'mean_price': np.mean(prices),
            'std_price': np.std(prices),
            'min_price': np.min(prices),
            'max_price': np.max(prices),
            'total_volume': total_volume,
            'vwap': vwap,
            'first_price': prices[0],
            'last_price': prices[-1]
        }
    
    def get_size(self) -> int:
        """获取当前窗口数据量"""
        return len(self.data)
    
    def clear(self):
        """清空窗口"""
        self.data.clear()
    
    def is_empty(self) -> bool:
        """判断窗口是否为空"""
        return len(self.data) == 0


class FactorBuffer:
    """
    因子计算结果缓冲区
    批量写入数据库，减少IO开销
    """
    
    def __init__(self, batch_size: int = 100, flush_interval: int = 5, db_manager=None):
        """
        Args:
            batch_size: 批量大小
            flush_interval: 强制刷新间隔（秒）
            db_manager: 数据库管理器
        """
        self.batch_size = batch_size
        self.flush_interval = flush_interval
        self.buffer = []
        self.last_flush = datetime.now()
        self.db = db_manager
        
    def add(self, factor_record: Dict[str, Any]) -> int:
        """
        添加因子记录到缓冲区
        
        Args:
            factor_record: {
                'symbol': str,
                'timestamp': datetime,
                'factor_name': str,
                'factor_value': float,
                'calculation_method': 'streaming'
            }
        
        Returns:
            int: 如果触发了flush，返回保存的数量；否则返回0
        """
        self.buffer.append(factor_record)
        
        # 检查是否需要刷新
        if len(self.buffer) >= self.batch_size:
            return self.flush()
        elif (datetime.now() - self.last_flush).total_seconds() >= self.flush_interval:
            return self.flush()
        return 0
    
    def flush(self) -> int:
        """刷新缓冲区到数据库，返回保存的数量"""
        if not self.buffer:
            return 0
        
        if self.db is None:
            logger.warning(f"数据库未连接，丢弃{len(self.buffer)}条因子记录")
            self.buffer.clear()
            self.last_flush = datetime.now()
            return 0
        
        conn = None
        try:
            count = len(self.buffer)
            
            # 批量插入到factor_values表
            conn = self.db.get_connection()
            cursor = conn.cursor()
            
            # 先尝试包含 calculation_method 的插入
            insert_sql = """
                INSERT INTO factor_values 
                (symbol, timestamp, factor_name, factor_value, calculation_method)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (symbol, timestamp, factor_name) 
                DO UPDATE SET 
                    factor_value = EXCLUDED.factor_value,
                    calculation_method = EXCLUDED.calculation_method
            """
            
            values = [
                (
                    record['symbol'],
                    record['timestamp'],
                    record['factor_name'],
                    record['factor_value'],
                    record.get('calculation_method', 'streaming')
                )
                for record in self.buffer
            ]
            
            try:
                cursor.executemany(insert_sql, values)
                conn.commit()
            except Exception as col_err:
                # 如果 calculation_method 字段不存在，回滚并用简单SQL
                conn.rollback()
                logger.warning(f"calculation_method字段可能不存在，使用简化插入: {col_err}")
                
                insert_sql_simple = """
                    INSERT INTO factor_values 
                    (symbol, timestamp, factor_name, factor_value)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (symbol, timestamp, factor_name) 
                    DO UPDATE SET factor_value = EXCLUDED.factor_value
                """
                values_simple = [
                    (record['symbol'], record['timestamp'], record['factor_name'], record['factor_value'])
                    for record in self.buffer
                ]
                cursor.executemany(insert_sql_simple, values_simple)
                conn.commit()
            
            logger.info(f"[OK] 写入{count}条流式因子到数据库")
            
            # 清空缓冲区
            self.buffer.clear()
            self.last_flush = datetime.now()
            
            return count
            
        except Exception as e:
            logger.error(f"Flush factor buffer failed: {e}")
            # 回滚事务，防止连接保持在 aborted 状态
            if conn:
                try:
                    conn.rollback()
                except Exception:
                    pass
            # Clear buffer on failure to avoid memory overflow
            self.buffer.clear()
            self.last_flush = datetime.now()
            return 0
        finally:
            # 确保连接始终返回到池，无论成功还是失败
            if conn:
                try:
                    self.db.return_connection(conn)
                except Exception as e:
                    logger.warning(f"返回连接失败: {e}")
    
    def should_flush(self) -> bool:
        """
        判断是否应该刷新
        
        Returns:
            bool: True if should flush
        """
        # 达到批量大小
        if len(self.buffer) >= self.batch_size:
            return True
        
        # 超过时间间隔
        if (datetime.now() - self.last_flush).total_seconds() >= self.flush_interval:
            return True
        
        return False
    
    def get_and_clear(self) -> List[Dict]:
        """
        获取缓冲区数据并清空
        
        Returns:
            List of factor records
        """
        data = self.buffer.copy()
        self.buffer.clear()
        self.last_flush = datetime.now()
        return data
    
    def size(self) -> int:
        """获取缓冲区大小"""
        return len(self.buffer)
    
    def is_empty(self) -> bool:
        """判断缓冲区是否为空"""
        return len(self.buffer) == 0


class WindowManager:
    """
    窗口管理器
    为多个标的管理滑动窗口
    """
    
    def __init__(self, default_window_size: int = 30, max_symbols: int = 1000):
        """
        Args:
            default_window_size: 默认窗口大小(秒)
            max_symbols: 最大支持标的数
        """
        self.default_window_size = default_window_size
        self.max_symbols = max_symbols
        self.windows: Dict[str, FactorWindow] = {}
        self.last_cleanup = datetime.now()
        
    def get_window(self, symbol: str) -> FactorWindow:
        """
        获取或创建标的的滑动窗口
        
        Args:
            symbol: 标的代码
        
        Returns:
            FactorWindow instance
        """
        if symbol not in self.windows:
            # 检查是否超过最大数量
            if len(self.windows) >= self.max_symbols:
                self._cleanup_inactive_windows()
            
            self.windows[symbol] = FactorWindow(
                window_size=self.default_window_size,
                symbol=symbol
            )
            logger.debug(f"创建新窗口: {symbol}")
        
        return self.windows[symbol]
    
    def _cleanup_inactive_windows(self):
        """清理不活跃的窗口"""
        to_remove = []
        
        for symbol, window in self.windows.items():
            # 如果窗口为空或最后更新时间超过5分钟，则移除
            if window.is_empty():
                to_remove.append(symbol)
            elif window.data and (datetime.now() - window.data[-1]['time']).total_seconds() > 300:
                to_remove.append(symbol)
        
        for symbol in to_remove:
            del self.windows[symbol]
            logger.info(f"Cleanup inactive window: {symbol}")
        
        logger.info(f"Cleaned {len(to_remove)} inactive windows")
    
    def get_active_symbols(self) -> List[str]:
        """Get all active symbols"""
        return list(self.windows.keys())
    
    def get_window_count(self) -> int:
        """Get window count"""
        return len(self.windows)
    
    def periodic_cleanup(self):
        """Periodic cleanup (recommended every 5 minutes)"""
        now = datetime.now()
        if (now - self.last_cleanup).total_seconds() >= 300:
            self._cleanup_inactive_windows()
            self.last_cleanup = now
