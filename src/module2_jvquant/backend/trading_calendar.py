# coding: utf-8
"""
交易日历管理器
用于判断交易日和交易时间
"""
import tushare as ts
import pandas as pd
import logging
from datetime import datetime, date, time as dt_time, timedelta
from typing import Optional
import threading

logger = logging.getLogger(__name__)

class TradingCalendar:
    """交易日历管理器"""
    
    def __init__(self, tushare_token: str):
        """
        初始化交易日历
        
        Args:
            tushare_token: Tushare API Token
        """
        self.tushare_token = tushare_token
        self.pro = None
        self._calendar_cache = {}  # 缓存交易日历 {year: {date_str: is_trading}}
        self._lock = threading.Lock()
        
        self._initialize_api()
    
    def _initialize_api(self):
        """初始化Tushare API"""
        if not self.tushare_token:
            logger.warning("Tushare token not configured, using simple date logic (Mon-Fri)")
            self.pro = None
            return
        
        try:
            ts.set_token(self.tushare_token)
            self.pro = ts.pro_api()
            logger.info("✓ Tushare API initialized for trading calendar")
        except Exception as e:
            logger.error(f"Failed to initialize Tushare API: {e}")
            logger.warning("Falling back to simple date logic (Mon-Fri)")
            self.pro = None
    
    def is_trading_day(self, check_date: Optional[date] = None) -> bool:
        """
        判断是否是交易日
        
        Args:
            check_date: 要检查的日期，None表示今天
            
        Returns:
            bool: True=交易日, False=非交易日
        """
        if check_date is None:
            check_date = date.today()
        
        # 如果没有 Tushare API，使用简单判断
        if self.pro is None:
            return check_date.weekday() < 5
        
        date_str = check_date.strftime('%Y%m%d')
        year = check_date.year
        
        # 先查缓存
        with self._lock:
            if year in self._calendar_cache:
                if date_str in self._calendar_cache[year]:
                    return self._calendar_cache[year][date_str]
        
        # 缓存未命中，查询API
        try:
            # 查询当年交易日历
            df = self.pro.trade_cal(
                exchange='SSE',  # 上交所
                start_date=f'{year}0101',
                end_date=f'{year}1231',
                is_open='1'  # 只查询开市日期
            )
            
            # 更新缓存
            with self._lock:
                if year not in self._calendar_cache:
                    self._calendar_cache[year] = {}
                
                # 将所有交易日标记为True
                for _, row in df.iterrows():
                    self._calendar_cache[year][row['cal_date']] = True
                
                # 返回查询结果
                return date_str in self._calendar_cache[year]
                
        except Exception as e:
            logger.error(f"Failed to query trading calendar: {e}")
            # 失败时，简单判断：周一到周五
            return check_date.weekday() < 5
    
    def is_trading_time(self, 
                       check_time: Optional[datetime] = None,
                       pre_start: str = "09:15",
                       post_stop: str = "15:05") -> bool:
        """
        判断是否在交易时间内
        
        Args:
            check_time: 要检查的时间，None表示现在
            pre_start: 提前启动时间（HH:MM）
            post_stop: 延迟停止时间（HH:MM）
            
        Returns:
            bool: True=交易时间内, False=非交易时间
        """
        if check_time is None:
            check_time = datetime.now()
        
        # 先判断是否是交易日
        if not self.is_trading_day(check_time.date()):
            return False
        
        # 解析时间
        try:
            start_hour, start_min = map(int, pre_start.split(':'))
            stop_hour, stop_min = map(int, post_stop.split(':'))
            
            start_time = dt_time(start_hour, start_min)
            stop_time = dt_time(stop_hour, stop_min)
            
            current_time = check_time.time()
            
            return start_time <= current_time <= stop_time
            
        except Exception as e:
            logger.error(f"Failed to parse trading time: {e}")
            return False
    
    def should_collect_data(self, 
                           check_time: Optional[datetime] = None,
                           config: Optional[dict] = None) -> tuple:
        """
        综合判断是否应该采集数据
        
        Args:
            check_time: 要检查的时间，None表示现在
            config: 交易时间配置
            
        Returns:
            tuple: (should_collect: bool, reason: str)
        """
        if check_time is None:
            check_time = datetime.now()
        
        # 默认配置
        if config is None:
            config = {
                'pre_start': '09:15',
                'post_stop': '15:05',
                'pause_at_lunch': False,
                'lunch_break_start': '11:30',
                'lunch_break_end': '13:00'
            }
        
        # 1. 判断是否是交易日
        if not self.is_trading_day(check_time.date()):
            weekday = check_time.strftime('%A')
            return False, f"非交易日 ({weekday})"
        
        # 2. 判断是否在交易时间段
        if not self.is_trading_time(check_time, 
                                    config['pre_start'], 
                                    config['post_stop']):
            current = check_time.strftime('%H:%M')
            return False, f"非交易时间 ({current})"
        
        # 3. 判断是否在午休时间（如果配置了暂停）
        if config.get('pause_at_lunch', False):
            try:
                lunch_start_h, lunch_start_m = map(int, config['lunch_break_start'].split(':'))
                lunch_end_h, lunch_end_m = map(int, config['lunch_break_end'].split(':'))
                
                lunch_start = dt_time(lunch_start_h, lunch_start_m)
                lunch_end = dt_time(lunch_end_h, lunch_end_m)
                current_time = check_time.time()
                
                if lunch_start <= current_time < lunch_end:
                    return False, "午休时间"
            except Exception as e:
                logger.error(f"Failed to parse lunch break time: {e}")
        
        return True, "交易时间"
    
    def get_next_trading_day(self, from_date: Optional[date] = None) -> Optional[date]:
        """
        获取下一个交易日
        
        Args:
            from_date: 起始日期，None表示今天
            
        Returns:
            date: 下一个交易日，如果查询失败返回None
        """
        if from_date is None:
            from_date = date.today()
        
        # 如果没有 Tushare API，使用简单估算
        if self.pro is None:
            next_day = from_date + timedelta(days=1)
            while next_day.weekday() >= 5:  # 跳过周末
                next_day += timedelta(days=1)
            return next_day
        
        try:
            # 查询接下来60天的交易日历
            end_date = from_date + timedelta(days=60)
            df = self.pro.trade_cal(
                exchange='SSE',
                start_date=from_date.strftime('%Y%m%d'),
                end_date=end_date.strftime('%Y%m%d'),
                is_open='1'
            )
            
            # 找第一个大于from_date的交易日
            for _, row in df.iterrows():
                trade_date = datetime.strptime(row['cal_date'], '%Y%m%d').date()
                if trade_date > from_date:
                    return trade_date
            
            return None
            
        except Exception as e:
            logger.error(f"Failed to get next trading day: {e}")
            # 简单估算：下一个工作日
            next_day = from_date + timedelta(days=1)
            while next_day.weekday() >= 5:  # 跳过周末
                next_day += timedelta(days=1)
            return next_day
    
    def clear_cache(self):
        """清空缓存"""
        with self._lock:
            self._calendar_cache.clear()
        logger.info("Trading calendar cache cleared")

