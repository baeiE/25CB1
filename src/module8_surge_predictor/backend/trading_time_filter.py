# coding: utf-8
"""
交易时间过滤器
只保留交易时间内的数据，去除无效信号
"""
from datetime import time, datetime
from typing import List, Dict, Any
import logging

logger = logging.getLogger(__name__)


class TradingTimeFilter:
    """
    交易时间过滤器
    
    可转债交易时间：
    - 上午：09:30 - 11:30
    - 下午：13:00 - 15:00
    """
    
    # 交易时段定义
    MORNING_START = time(9, 30, 0)
    MORNING_END = time(11, 30, 0)
    AFTERNOON_START = time(13, 0, 0)
    AFTERNOON_END = time(15, 0, 0)
    
    @classmethod
    def is_trading_time(cls, dt: datetime) -> bool:
        """
        判断是否在交易时间内
        
        Args:
            dt: datetime对象
        
        Returns:
            bool: True if in trading time
        """
        if not dt:
            return False
        
        t = dt.time()
        
        # 上午时段
        if cls.MORNING_START <= t <= cls.MORNING_END:
            return True
        
        # 下午时段
        if cls.AFTERNOON_START <= t <= cls.AFTERNOON_END:
            return True
        
        return False
    
    @classmethod
    def get_valid_training_end_time(cls) -> datetime:
        """
        获取有效的训练数据结束时间
        
        规则：
        - 如果当前在交易时间内（09:30-15:00），返回当前时间
        - 如果在交易时间外，返回最近一个交易日的15:00
        - 跳过周末
        
        Returns:
            datetime: 有效的结束时间
        """
        from datetime import timedelta
        
        now = datetime.now()
        
        # 如果当前在交易时间内，直接返回
        if cls.is_trading_time(now):
            logger.info(f"当前在交易时间内，使用当前时间: {now}")
            return now
        
        # 否则找到最近的交易日15:00
        current_date = now.date()
        
        # 如果今天是交易日且已过15:00，返回今天15:00
        if current_date.weekday() < 5:  # 周一到周五
            today_end = datetime.combine(current_date, datetime.min.time()) + timedelta(hours=15)
            if now > today_end:
                logger.info(f"今天已过交易时间，使用今天15:00: {today_end}")
                return today_end
        
        # 否则向前找最近的交易日
        for days_back in range(1, 10):  # 最多回溯10天
            check_date = current_date - timedelta(days=days_back)
            if check_date.weekday() < 5:  # 工作日
                result = datetime.combine(check_date, datetime.min.time()) + timedelta(hours=15)
                logger.info(f"使用最近交易日15:00: {result}")
                return result
        
        # 兜底：返回当前时间
        logger.warning(f"未找到最近交易日，使用当前时间: {now}")
        return now
    
    @classmethod
    def filter_signals(cls, signals: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        过滤信号列表，只保留交易时间内的
        
        Args:
            signals: 信号列表
        
        Returns:
            filtered signals
        """
        if not signals:
            return []
        
        filtered = []
        removed_count = 0
        
        for signal in signals:
            timestamp = signal.get('timestamp')
            
            # 解析时间戳
            if isinstance(timestamp, str):
                try:
                    dt = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
                except:
                    logger.warning(f"无法解析时间戳: {timestamp}")
                    removed_count += 1
                    continue
            elif isinstance(timestamp, datetime):
                dt = timestamp
            else:
                removed_count += 1
                continue
            
            # 判断是否在交易时间
            if cls.is_trading_time(dt):
                filtered.append(signal)
            else:
                removed_count += 1
        
        if removed_count > 0:
            logger.info(f"过滤掉 {removed_count} 个非交易时间的信号")
        
        return filtered
    
    @classmethod
    def get_sql_time_filter(cls) -> str:
        """
        获取SQL WHERE子句，用于过滤交易时间
        
        Returns:
            SQL WHERE clause
        """
        return """
            (
                (EXTRACT(HOUR FROM timestamp) * 60 + EXTRACT(MINUTE FROM timestamp) 
                    BETWEEN 9*60+30 AND 11*60+30)  -- 上午9:30-11:30
                OR
                (EXTRACT(HOUR FROM timestamp) * 60 + EXTRACT(MINUTE FROM timestamp) 
                    BETWEEN 13*60 AND 15*60)  -- 下午13:00-15:00
            )
        """
    
    @classmethod
    def is_trading_day(cls, dt: datetime) -> bool:
        """
        判断是否为交易日（周一到周五）
        
        Args:
            dt: datetime对象
        
        Returns:
            bool: True if is trading day (Monday to Friday)
        """
        if not dt:
            return False
        # 0=Monday, 4=Friday
        return dt.weekday() < 5
    
    @classmethod
    def get_next_trading_time(cls, dt: datetime = None) -> datetime:
        """
        获取下一个交易时间点
        
        Args:
            dt: 起始时间，默认为当前时间
        
        Returns:
            datetime: 下一个交易时间点
        """
        from datetime import timedelta
        
        if dt is None:
            dt = datetime.now()
        
        current_time = dt.time()
        current_date = dt.date()
        
        # 如果当前是交易日且在交易时间内，返回当前时间
        if cls.is_trading_day(dt) and cls.is_trading_time(dt):
            return dt
        
        # 如果当前是交易日但不在交易时间内
        if cls.is_trading_day(dt):
            # 如果还没到上午开盘时间，返回今天上午开盘时间
            if current_time < cls.MORNING_START:
                return datetime.combine(current_date, cls.MORNING_START)
            # 如果过了上午收盘但还没到下午开盘，返回今天下午开盘时间
            elif cls.MORNING_END < current_time < cls.AFTERNOON_START:
                return datetime.combine(current_date, cls.AFTERNOON_START)
            # 如果过了下午收盘，返回下一个交易日上午开盘时间
            elif current_time > cls.AFTERNOON_END:
                next_date = current_date + timedelta(days=1)
                # 找到下一个交易日
                while next_date.weekday() >= 5:  # 跳过周末
                    next_date += timedelta(days=1)
                return datetime.combine(next_date, cls.MORNING_START)
        
        # 如果当前不是交易日，找到下一个交易日上午开盘时间
        next_date = current_date + timedelta(days=1)
        while next_date.weekday() >= 5:  # 跳过周末
            next_date += timedelta(days=1)
        return datetime.combine(next_date, cls.MORNING_START)
    
    @classmethod
    def group_by_trading_day(cls, signals: List[Dict[str, Any]]) -> Dict[str, List[Dict]]:
        """
        按交易日分组信号
        
        Args:
            signals: 信号列表
        
        Returns:
            dict: {date_str: [signals]}
        """
        grouped = {}
        
        for signal in signals:
            timestamp = signal.get('timestamp')
            
            # 解析日期
            if isinstance(timestamp, str):
                try:
                    dt = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
                except:
                    continue
            elif isinstance(timestamp, datetime):
                dt = timestamp
            else:
                continue
            
            # 按日期分组
            date_str = dt.strftime('%Y-%m-%d')
            
            if date_str not in grouped:
                grouped[date_str] = []
            
            grouped[date_str].append(signal)
        
        return grouped


if __name__ == '__main__':
    # 测试
    from datetime import datetime
    
    # 测试用例
    test_times = [
        datetime(2025, 11, 4, 9, 29, 0),   # 开盘前，应该False
        datetime(2025, 11, 4, 9, 30, 0),   # 开盘，应该True
        datetime(2025, 11, 4, 11, 30, 0),  # 上午收盘，应该True
        datetime(2025, 11, 4, 11, 31, 0),  # 午休，应该False
        datetime(2025, 11, 4, 13, 0, 0),   # 下午开盘，应该True
        datetime(2025, 11, 4, 15, 0, 0),   # 收盘，应该True
        datetime(2025, 11, 4, 15, 1, 0),   # 收盘后，应该False
    ]
    
    print("Trading time filter test:")
    for dt in test_times:
        result = TradingTimeFilter.is_trading_time(dt)
        print(f"{dt.strftime('%H:%M')} -> {result}")
    
    print(f"\nSQL filter:")
    print(TradingTimeFilter.get_sql_time_filter())

