# coding: utf-8
"""
自动调度器
根据交易日和交易时间自动启停数据采集
"""
import logging
import threading
import time
from datetime import datetime, time as dt_time
from typing import Callable, Optional, Dict
from .trading_calendar import TradingCalendar

logger = logging.getLogger(__name__)

class AutoScheduler:
    """自动调度器"""
    
    def __init__(self, 
                 trading_calendar: TradingCalendar,
                 config: dict,
                 start_callback: Callable,
                 stop_callback: Callable):
        """
        初始化自动调度器
        
        Args:
            trading_calendar: 交易日历管理器
            config: 自动交易配置
            start_callback: 启动采集的回调函数
            stop_callback: 停止采集的回调函数
        """
        self.calendar = trading_calendar
        self.config = config
        self.start_callback = start_callback
        self.stop_callback = stop_callback
        
        # 状态
        self.is_running = False
        self._scheduler_thread = None
        self._is_collecting = False  # 当前是否正在采集
        self._retry_count = 0
        
        # 统计
        self.stats = {
            'auto_starts': 0,
            'auto_stops': 0,
            'last_start_time': None,
            'last_stop_time': None,
            'last_check_time': None,
            'next_action': None,  # 'start' or 'stop'
            'next_action_time': None
        }
        
        logger.info("✓ 自动调度器初始化完成")
    
    def start(self):
        """启动调度器"""
        if self.is_running:
            logger.warning("调度器已在运行")
            return
        
        self.is_running = True
        self._scheduler_thread = threading.Thread(target=self._schedule_loop, daemon=True)
        self._scheduler_thread.start()
        logger.info("✓ 自动调度器已启动")
    
    def stop(self):
        """停止调度器"""
        logger.info("正在停止自动调度器...")
        self.is_running = False
        
        if self._scheduler_thread:
            self._scheduler_thread.join(timeout=5)
        
        logger.info("✓ 自动调度器已停止")
    
    def _schedule_loop(self):
        """调度主循环"""
        logger.info("调度器主循环已启动")
        
        # 启动时立即检查一次
        self._check_and_execute()
        
        check_interval = self.config.get('check_interval', 60)
        
        while self.is_running:
            try:
                time.sleep(check_interval)
                self._check_and_execute()
            except Exception as e:
                logger.error(f"调度器出错: {e}")
    
    def _check_and_execute(self):
        """检查并执行启停操作"""
        now = datetime.now()
        self.stats['last_check_time'] = now
        
        # 获取模式
        mode = self.config.get('mode', 'auto')
        
        # 手动模式：不做任何自动操作
        if mode == 'manual':
            logger.debug("当前为手动模式，跳过自动调度")
            self.stats['next_action'] = None
            return
        
        # 永远运行模式：确保一直在采集
        if mode == 'always':
            if not self._is_collecting:
                logger.info("[Always模式] 启动数据采集")
                self._start_collection()
            self.stats['next_action'] = None
            return
        
        # 自动模式：根据交易时间判断
        should_collect, reason = self.calendar.should_collect_data(
            now, 
            self.config.get('trading_hours', {})
        )
        
        logger.debug(f"调度检查: should_collect={should_collect}, reason={reason}, is_collecting={self._is_collecting}")
        
        if should_collect and not self._is_collecting:
            # 应该采集但未采集 -> 启动
            logger.info(f"[自动模式] 触发启动: {reason}")
            self._start_collection()
            self._calculate_next_action(now)
            
        elif not should_collect and self._is_collecting:
            # 不应采集但正在采集 -> 停止
            logger.info(f"[自动模式] 触发停止: {reason}")
            self._stop_collection()
            self._calculate_next_action(now)
        
        else:
            # 状态一致，无需操作
            self._calculate_next_action(now)
    
    def _start_collection(self):
        """启动数据采集"""
        try:
            logger.info("正在启动数据采集...")
            success = self.start_callback()
            
            if success:
                self._is_collecting = True
                self._retry_count = 0
                self.stats['auto_starts'] += 1
                self.stats['last_start_time'] = datetime.now()
                logger.info("✓ 数据采集已自动启动")
            else:
                logger.error("数据采集启动失败")
                self._handle_start_failure()
                
        except Exception as e:
            logger.error(f"启动数据采集异常: {e}")
            self._handle_start_failure()
    
    def _stop_collection(self):
        """停止数据采集"""
        try:
            logger.info("正在停止数据采集...")
            success = self.stop_callback()
            
            if success:
                self._is_collecting = False
                self.stats['auto_stops'] += 1
                self.stats['last_stop_time'] = datetime.now()
                logger.info("✓ 数据采集已自动停止")
            else:
                logger.error("数据采集停止失败")
                
        except Exception as e:
            logger.error(f"停止数据采集异常: {e}")
    
    def _handle_start_failure(self):
        """处理启动失败"""
        if not self.config.get('retry_on_failure', True):
            logger.warning("启动失败，且未启用重试")
            return
        
        max_retries = self.config.get('max_retries', 3)
        self._retry_count += 1
        
        if self._retry_count <= max_retries:
            logger.info(f"将在60秒后重试（{self._retry_count}/{max_retries}）")
            time.sleep(60)
            self._start_collection()
        else:
            logger.error(f"启动失败次数过多（{max_retries}次），放弃重试")
            self._retry_count = 0
    
    def _calculate_next_action(self, now: datetime):
        """计算下一个操作时间"""
        try:
            trading_hours = self.config.get('trading_hours', {})
            
            if self._is_collecting:
                # 当前正在采集，下一个动作是停止
                stop_time_str = trading_hours.get('post_stop', '15:05')
                stop_hour, stop_min = map(int, stop_time_str.split(':'))
                
                next_stop = now.replace(hour=stop_hour, minute=stop_min, second=0, microsecond=0)
                
                if next_stop <= now:
                    # 今天的停止时间已过，找下一个交易日
                    next_trading_day = self.calendar.get_next_trading_day(now.date())
                    if next_trading_day:
                        next_stop = datetime.combine(next_trading_day, dt_time(stop_hour, stop_min))
                
                self.stats['next_action'] = 'stop'
                self.stats['next_action_time'] = next_stop
                
            else:
                # 当前未采集，下一个动作是启动
                start_time_str = trading_hours.get('pre_start', '09:15')
                start_hour, start_min = map(int, start_time_str.split(':'))
                
                next_start = now.replace(hour=start_hour, minute=start_min, second=0, microsecond=0)
                
                if next_start <= now:
                    # 今天的启动时间已过，找下一个交易日
                    next_trading_day = self.calendar.get_next_trading_day(now.date())
                    if next_trading_day:
                        next_start = datetime.combine(next_trading_day, dt_time(start_hour, start_min))
                
                self.stats['next_action'] = 'start'
                self.stats['next_action_time'] = next_start
                
        except Exception as e:
            logger.error(f"计算下一个操作时间失败: {e}")
            self.stats['next_action'] = None
            self.stats['next_action_time'] = None
    
    def get_status(self) -> Dict:
        """获取调度器状态"""
        return {
            'enabled': self.config.get('enabled', False),
            'mode': self.config.get('mode', 'auto'),
            'is_running': self.is_running,
            'is_collecting': self._is_collecting,
            'stats': {
                **self.stats,
                'last_check_time': self.stats['last_check_time'].strftime('%Y-%m-%d %H:%M:%S') if self.stats['last_check_time'] else None,
                'last_start_time': self.stats['last_start_time'].strftime('%Y-%m-%d %H:%M:%S') if self.stats['last_start_time'] else None,
                'last_stop_time': self.stats['last_stop_time'].strftime('%Y-%m-%d %H:%M:%S') if self.stats['last_stop_time'] else None,
                'next_action_time': self.stats['next_action_time'].strftime('%Y-%m-%d %H:%M:%S') if self.stats['next_action_time'] else None
            }
        }
    
    def set_mode(self, mode: str):
        """设置运行模式"""
        if mode not in ['auto', 'manual', 'always']:
            raise ValueError(f"Invalid mode: {mode}. Must be 'auto', 'manual', or 'always'")
        
        old_mode = self.config.get('mode')
        self.config['mode'] = mode
        logger.info(f"调度模式已更改: {old_mode} -> {mode}")
        
        # 立即触发一次检查
        self._check_and_execute()
    
    def set_collecting_status(self, is_collecting: bool):
        """
        外部通知采集状态变化
        （当用户手动启停时调用）
        """
        self._is_collecting = is_collecting
        logger.info(f"采集状态已更新: {is_collecting}")

