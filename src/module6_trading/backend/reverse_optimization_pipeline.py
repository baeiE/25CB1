#!/usr/bin/env python
# coding: utf-8
"""
逆向因子调优管道 + 多区间状态机引擎

完整流程:
1. 检查数据库中有数据的日期
2. 每个标的+交易日 = 一个调优单元
3. 为每个单元计算因子（如果缺失）
4. 寻找涨幅区间（综合检测起始拉升点）
5. 记录买卖点因子值
6. 迭代优化因子权重
7. 多区间状态机回测验证
"""
import numpy as np
import pandas as pd
import psycopg2
import logging
import json
import csv
from enum import Enum, auto
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path
from dataclasses import dataclass, asdict, field
from copy import deepcopy

logger = logging.getLogger(__name__)


# ============================================================
# 多区间状态机配置
# ============================================================

class State(Enum):
    """状态机状态"""
    WATCH = auto()   # 观望
    ALERT = auto()   # 预警
    PUMP = auto()    # 起爆
    HOLD = auto()    # 持仓
    SLOW = auto()    # 减速
    SELL = auto()    # 卖出


# 6个时间区间配置
INTERVALS = {
    'T1': {'seconds': 20,  'name': '超短', 'weight': 0.20},
    'T2': {'seconds': 40,  'name': '短期', 'weight': 0.20},
    'T3': {'seconds': 120, 'name': '中短', 'weight': 0.18},
    'T4': {'seconds': 300, 'name': '核心', 'weight': 0.17},
    'T5': {'seconds': 480, 'name': '中期', 'weight': 0.15},
    'T6': {'seconds': 900, 'name': '长期', 'weight': 0.10},
}

# 动态权重配置：根据已有数据量调整各区间权重
# 键为可用区间数量，值为各区间权重
DYNAMIC_WEIGHTS = {
    1: {'T1': 1.00},  # 只有T1数据时
    2: {'T1': 0.60, 'T2': 0.40},  # T1+T2
    3: {'T1': 0.35, 'T2': 0.35, 'T3': 0.30},  # T1+T2+T3
    4: {'T1': 0.25, 'T2': 0.25, 'T3': 0.25, 'T4': 0.25},  # T1-T4
    5: {'T1': 0.22, 'T2': 0.22, 'T3': 0.20, 'T4': 0.18, 'T5': 0.18},  # T1-T5
    6: {'T1': 0.20, 'T2': 0.20, 'T3': 0.18, 'T4': 0.17, 'T5': 0.15, 'T6': 0.10},  # 全部
}

# 时段权重调整：不同交易时段的权重偏好
TIME_PERIOD_WEIGHTS = {
    'early_open': {  # 早盘开盘 9:30-9:45（快速反应）
        'T1': 1.5, 'T2': 1.3, 'T3': 1.0, 'T4': 0.8, 'T5': 0.6, 'T6': 0.4
    },
    'morning': {  # 上午盘 9:45-11:30（正常交易）
        'T1': 1.0, 'T2': 1.0, 'T3': 1.0, 'T4': 1.0, 'T5': 1.0, 'T6': 1.0
    },
    'afternoon': {  # 下午盘 13:00-14:30
        'T1': 0.9, 'T2': 1.0, 'T3': 1.1, 'T4': 1.1, 'T5': 1.0, 'T6': 0.9
    },
    'late_close': {  # 尾盘 14:30-15:00（谨慎）
        'T1': 0.7, 'T2': 0.8, 'T3': 0.9, 'T4': 1.0, 'T5': 1.1, 'T6': 1.2
    }
}

# 区间权重配置文件
INTERVAL_WEIGHTS_FILE = Path(__file__).parent.parent.parent.parent / 'factor_configs' / 'interval_weights.json'
RISK_CONFIG_FILE = Path(__file__).parent.parent.parent.parent / 'factor_configs' / 'risk_config.json'


# ============================================================
# 止损与利益最大化配置
# ============================================================

DEFAULT_RISK_CONFIG = {
    # 止损配置
    'stop_loss': {
        'fixed_stop_pct': 1.5,       # 固定止损：跌破买入价1.5%
        'trailing_stop_pct': 1.0,    # 追踪止损：跌破最高价1.0%
        'max_hold_seconds': 600,     # 最大持仓时间：10分钟
        'interval_stop_enabled': True,  # 启用区间止损
    },
    
    # 利益最大化配置
    'profit_maximize': {
        'trailing_profit_enabled': True,   # 启用追踪止盈
        'trailing_profit_start': 0.5,      # 开始追踪止盈的涨幅（0.5%）
        'trailing_profit_ratio': 0.5,      # 止盈线提升比例（涨幅每增1%，止盈线升0.5%）
        'partial_sell_enabled': True,      # 启用分批卖出
        'partial_sell_levels': [           # 分批卖出级别
            {'gain_pct': 1.0, 'sell_ratio': 0.3},   # 涨1%卖30%
            {'gain_pct': 2.0, 'sell_ratio': 0.3},   # 涨2%再卖30%
            {'gain_pct': 3.0, 'sell_ratio': 0.4},   # 涨3%卖剩余40%
        ],
        'momentum_protection': True,       # 动量保护：动量为正时不卖
        'momentum_threshold': 0.001,       # 动量阈值
        'interval_confirm_sell': True,     # 需要多区间确认才卖出
    },
    
    # 区间止损权重（哪个区间的止损信号更重要）
    'interval_stop_weights': {
        'T1': 0.35,  # T1信号最敏感
        'T2': 0.30,
        'T3': 0.20,
        'T4': 0.10,
        'T5': 0.05,
        'T6': 0.00,  # 长期区间不用于止损
    }
}


# 各状态转换的默认阈值（大波动股配置）
DEFAULT_THRESHOLDS = {
    # 观望 → 预警
    'watch_to_alert': {
        'T1': {'gain_pct': 0.5, 'volume_ratio': 2.0},
        'T2': {'gain_pct': 0.8, 'volume_ratio': 1.8},
        'T3': {'gain_pct': 1.0, 'volume_ratio': 1.5},
        'T4': {'gain_pct': 1.2, 'volume_ratio': 1.3},
        'T5': {'gain_pct': 1.5, 'volume_ratio': 1.2},
        'T6': {'gain_pct': 1.0, 'volume_ratio': 1.2},
    },
    # 预警 → 起爆
    'alert_to_pump': {
        'T1': {'gain_pct': 1.0, 'volume_ratio': 3.0, 'acceleration': 0.0005},
        'T2': {'gain_pct': 1.5, 'volume_ratio': 2.5, 'big_order_inflow': 0},
        'T3': {'gain_pct': 2.0, 'volume_ratio': 2.0, 'breakout': True},
        'T4': {'gain_pct': 2.5, 'volume_ratio': 1.8},
        'T5': {'gain_pct': 3.0, 'volume_ratio': 1.5},
        'T6': {'gain_pct': 2.0, 'volume_ratio': 1.3},
    },
    # 持仓 → 减速
    'hold_to_slow': {
        'T1': {'volume_drop': 0.4, 'acceleration': -0.0003},
        'T2': {'volume_drop': 0.5, 'price_drop': 0.3},
        'T3': {'gain_speed_drop': True, 'big_order_outflow': True},
        'T4': {'stagnation_sec': 30},
        'T5': {'price_from_peak': -0.5},
        'T6': {'gain_speed_negative': True},
    },
    # 减速 → 卖出
    'slow_to_sell': {
        'T1': {'price_drop': 0.5, 'volume_crash': True},
        'T2': {'price_drop': 0.8, 'rsi_drop': True},
        'T3': {'price_above_buy': 1.0},
        'T4': {'trend_negative': True, 'below_ma': True},
        'T5': {'price_from_peak': -3.0},
        'T6': {'momentum_negative': True},
    },
}


# 阈值配置文件
THRESHOLDS_FILE = Path(__file__).parent.parent.parent.parent / 'factor_configs' / 'interval_thresholds.json'
STATE_MACHINE_REPORT_FILE = Path(__file__).parent.parent.parent.parent / 'factor_configs' / 'state_machine_report.csv'

# 配置路径
CONFIG_DIR = Path(__file__).parent.parent.parent.parent / 'factor_configs'
IDEAL_POINTS_FILE = CONFIG_DIR / 'ideal_points.json'
OPTIMIZED_WEIGHTS_FILE = CONFIG_DIR / 'reverse_optimized_weights.json'
BACKTEST_REPORT_FILE = CONFIG_DIR / 'reverse_backtest_report.csv'

# 最小因子数要求
MIN_REQUIRED_FACTORS = 15

# 默认因子权重
DEFAULT_WEIGHTS = {
    'InstantReturn': 0.05, 'BigOrderInflow': 0.05, 'VolumeImpulse': 0.04,
    'VolumeRatio': 0.03, 'VolumeConcentration': 0.03, 'ChaseRisk': 0.03,
    'FollowStrength': 0.03, 'Momentum': 0.06, 'Acceleration': 0.05,
    'PriceAccelRate': 0.05, 'PriceBreakout': 0.04, 'RSI14': 0.03,
    'KDJ': 0.03, 'MACD': 0.04, 'MA5': 0.025, 'MA10': 0.025, 'MA20': 0.02,
    'RealizedVol': 0.02, 'BidAskRatio': 0.04, 'OrderFlowDiverge': 0.035,
    'OrderEatingSpeed': 0.035, 'OrderWallStability': 0.03, 'BigOrderWithdraw': 0.03,
    'MoneyFlow': 0.03, 'VPR': 0.03, 'VPR_1m': 0.025, 'VPDivergence': 0.025,
    'NVPR': 0.02, 'JumpFlag': 0.025, 'ExhaustionCounter': 0.025, 'BB20': 0.02
}


@dataclass
class TuningUnit:
    """调优单元"""
    date: str
    symbol: str
    price_count: int
    factor_count: int
    status: str = 'pending'  # pending/computed/tuned/backtested
    
    def __str__(self):
        return f"{self.date}_{self.symbol}"


@dataclass
class GainInterval:
    """涨幅区间"""
    start_idx: int
    peak_idx: int
    end_idx: int
    start_time: datetime
    peak_time: datetime
    start_price: float
    peak_price: float
    gain_pct: float
    duration_sec: int


class DataScanner:
    """数据扫描器 - 步骤1"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
    
    def _get_connection(self):
        return psycopg2.connect(
            host=self.db_config.get('host', 'localhost'),
            port=self.db_config.get('port', 5432),
            dbname=self.db_config.get('dbname', 'trading_db'),
            user=self.db_config.get('user', 'postgres'),
            password=self.db_config.get('password', 'postgres'),
            connect_timeout=10
        )
    
    def scan_available_units(self) -> List[TuningUnit]:
        """扫描有价格数据的日期+标的组合"""
        conn = self._get_connection()
        try:
            cur = conn.cursor()
            
            # 查询有价格数据的单元
            cur.execute('''
                SELECT level1_date, level2_symbol, COUNT(*) as price_cnt
                FROM market_data
                WHERE COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                GROUP BY level1_date, level2_symbol
                HAVING COUNT(*) >= 100
                ORDER BY level1_date DESC, level2_symbol
            ''')
            price_units = {(str(row[0]), row[1]): row[2] for row in cur.fetchall()}
            
            # 查询有因子数据的单元
            cur.execute('''
                SELECT DATE(timestamp) as dt, symbol, COUNT(DISTINCT factor_name) as factor_cnt
                FROM factor_values
                GROUP BY DATE(timestamp), symbol
            ''')
            factor_units = {(str(row[0]), row[1]): row[2] for row in cur.fetchall()}
            
            cur.close()
            
            # 构建调优单元列表
            units = []
            for (date, symbol), price_count in price_units.items():
                factor_count = factor_units.get((date, symbol), 0)
                status = 'computed' if factor_count >= MIN_REQUIRED_FACTORS else 'pending'
                units.append(TuningUnit(
                    date=date,
                    symbol=symbol,
                    price_count=price_count,
                    factor_count=factor_count,
                    status=status
                ))
            
            logger.info(f"扫描到 {len(units)} 个调优单元")
            return units
            
        finally:
            conn.close()


class FactorComputer:
    """因子计算器 - 步骤3"""
    
    def __init__(self, db_config: dict, module3_config: dict):
        self.db_config = db_config
        self.module3_config = module3_config
    
    def ensure_factors_computed(self, unit: TuningUnit) -> bool:
        """确保单元有完整因子数据"""
        if unit.factor_count >= MIN_REQUIRED_FACTORS:
            logger.info(f"{unit}: 已有 {unit.factor_count} 个因子，跳过计算")
            return True
        
        logger.info(f"{unit}: 需要计算因子 (当前 {unit.factor_count} 个)")
        
        try:
            # 动态导入 Module3 的因子管理器
            import sys
            module3_path = Path(__file__).parent.parent.parent / 'module3_factor'
            sys.path.insert(0, str(module3_path))
            
            from backend.db_manager import DatabaseManager as Module3DB
            from backend.factor_manager import FactorManager
            
            # 初始化
            db = Module3DB(self.db_config)
            factor_manager = FactorManager(db, self.module3_config)
            
            # 计算因子
            result = factor_manager.calculate_factors(
                symbol=unit.symbol,
                date=unit.date,
                save_to_db=True
            )
            
            if result and len(result) > 0:
                unit.factor_count = len(set(result['factor_name'].unique())) if hasattr(result, 'unique') else MIN_REQUIRED_FACTORS
                unit.status = 'computed'
                logger.info(f"{unit}: 因子计算完成")
                return True
            else:
                logger.warning(f"{unit}: 因子计算返回空结果")
                return False
                
        except Exception as e:
            logger.error(f"{unit}: 因子计算失败 - {e}")
            return False


class PumpDetector:
    """拉升检测器 - 步骤4"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        
        # 检测参数
        self.min_gain_pct = 0.3      # 最小涨幅 0.3%
        self.max_duration_sec = 600  # 最大持续时间 10分钟
        self.price_drop_threshold = 0.03  # 价格回落阈值 3%
        self.volume_surge_ratio = 1.5     # 成交量放大倍数
        self.slope_threshold = 0.0005     # 斜率阈值
    
    def _get_connection(self):
        return psycopg2.connect(
            host=self.db_config.get('host', 'localhost'),
            port=self.db_config.get('port', 5432),
            dbname=self.db_config.get('dbname', 'trading_db'),
            user=self.db_config.get('user', 'postgres'),
            password=self.db_config.get('password', 'postgres'),
            connect_timeout=10
        )
    
    def find_gain_intervals(self, unit: TuningUnit) -> List[GainInterval]:
        """找到涨幅区间（步骤4.1 + 4.2）"""
        conn = self._get_connection()
        try:
            # 加载价格和成交量数据
            query = '''
                SELECT push_time, 
                       COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                       COALESCE(volume, turnover, 0) as volume
                FROM market_data
                WHERE level2_symbol = %s AND level1_date = %s
                  AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                ORDER BY push_time
            '''
            df = pd.read_sql(query, conn, params=(unit.symbol, unit.date))
            
            if df.empty or len(df) < 100:
                logger.warning(f"{unit}: 价格数据不足")
                return []
            
            df['push_time'] = pd.to_datetime(df['push_time'])
            df = df.set_index('push_time').sort_index()
            
            # 重采样到5秒
            df = df.resample('5s').agg({'price': 'last', 'volume': 'sum'}).ffill().dropna()
            
            prices = df['price'].values
            volumes = df['volume'].values
            times = df.index.values
            n = len(prices)
            
            if n < 20:
                return []
            
            # 步骤4.1: 找到所有峰值点
            peaks = self._find_peaks(prices)
            
            intervals = []
            used_ranges = set()
            
            for peak_idx in peaks:
                # 步骤4.2: 从峰值向前找起始拉升点
                start_idx = self._find_pump_start(prices, volumes, peak_idx)
                
                if start_idx is None or start_idx >= peak_idx:
                    continue
                
                # 检查是否与已选区间重叠
                if any(start_idx <= r[1] and peak_idx >= r[0] for r in used_ranges):
                    continue
                
                # 计算涨幅
                gain_pct = (prices[peak_idx] - prices[start_idx]) / prices[start_idx] * 100
                
                if gain_pct < self.min_gain_pct:
                    continue
                
                # 计算持续时间
                duration = (times[peak_idx] - times[start_idx]) / np.timedelta64(1, 's')
                
                if duration > self.max_duration_sec:
                    continue
                
                intervals.append(GainInterval(
                    start_idx=start_idx,
                    peak_idx=peak_idx,
                    end_idx=peak_idx,
                    start_time=pd.Timestamp(times[start_idx]),
                    peak_time=pd.Timestamp(times[peak_idx]),
                    start_price=float(prices[start_idx]),
                    peak_price=float(prices[peak_idx]),
                    gain_pct=float(gain_pct),
                    duration_sec=int(duration)
                ))
                
                used_ranges.add((start_idx, peak_idx))
            
            # 按涨幅排序
            intervals.sort(key=lambda x: -x.gain_pct)
            
            logger.info(f"{unit}: 找到 {len(intervals)} 个涨幅区间")
            return intervals[:10]  # 最多返回10个
            
        finally:
            conn.close()
    
    def _find_peaks(self, prices: np.ndarray, window: int = 20) -> List[int]:
        """找到局部峰值点"""
        peaks = []
        n = len(prices)
        
        for i in range(window, n - window):
            # 检查是否是局部最高点
            left_max = np.max(prices[i-window:i])
            right_max = np.max(prices[i+1:i+window+1])
            
            if prices[i] >= left_max and prices[i] >= right_max:
                # 确保涨幅足够
                local_min = np.min(prices[max(0, i-window*2):i])
                if (prices[i] - local_min) / local_min * 100 >= self.min_gain_pct:
                    peaks.append(i)
        
        return peaks
    
    def _find_pump_start(self, prices: np.ndarray, volumes: np.ndarray, peak_idx: int) -> Optional[int]:
        """从最高点向前找起始拉升点（综合检测）"""
        if peak_idx < 10:
            return None
        
        peak_price = prices[peak_idx]
        best_start = None
        best_score = -1
        
        # 向前遍历寻找起始点
        for i in range(peak_idx - 5, max(0, peak_idx - 200), -1):
            # 条件1: 价格比最高点低X%
            price_drop = (peak_price - prices[i]) / peak_price
            if price_drop < self.price_drop_threshold:
                continue
            
            # 条件2: 成交量放大
            if i >= 10:
                vol_baseline = np.mean(volumes[max(0, i-10):i]) if i > 0 else volumes[i]
                vol_at_point = np.mean(volumes[i:min(i+5, len(volumes))])
                vol_ratio = vol_at_point / (vol_baseline + 1e-10)
            else:
                vol_ratio = 1.0
            
            # 条件3: 价格斜率变化（从此点开始上涨）
            if i + 10 < len(prices):
                slope = (prices[min(i+10, len(prices)-1)] - prices[i]) / (prices[i] + 1e-10)
            else:
                slope = 0
            
            # 综合评分
            score = 0
            if price_drop >= self.price_drop_threshold:
                score += price_drop * 10
            if vol_ratio >= self.volume_surge_ratio:
                score += vol_ratio
            if slope >= self.slope_threshold:
                score += slope * 100
            
            # 满足至少2个条件
            conditions_met = sum([
                price_drop >= self.price_drop_threshold,
                vol_ratio >= self.volume_surge_ratio,
                slope >= self.slope_threshold
            ])
            
            if conditions_met >= 2 and score > best_score:
                best_score = score
                best_start = i
        
        return best_start


@dataclass
class IntervalMetrics:
    """区间指标"""
    interval_name: str
    gain_pct: float = 0.0           # 区间涨幅
    volume_ratio: float = 1.0       # 成交量比（相对均量）
    acceleration: float = 0.0       # 价格加速度
    price_from_peak: float = 0.0    # 相对峰值的回撤
    momentum: float = 0.0           # 动量
    rsi: float = 50.0               # RSI
    big_order_inflow: float = 0.0   # 大单流入
    stagnation_sec: int = 0         # 横盘时间
    

class IntervalStateMachine:
    """单区间状态机"""
    
    def __init__(self, interval_name: str, interval_config: dict, thresholds: dict):
        self.name = interval_name
        self.seconds = interval_config['seconds']
        self.weight = interval_config['weight']
        self.thresholds = thresholds
        
        self.state = State.WATCH
        self.metrics = IntervalMetrics(interval_name=interval_name)
        
        # 区间数据缓存
        self.prices: List[float] = []
        self.volumes: List[float] = []
        self.timestamps: List[datetime] = []
        
        # 峰值追踪
        self.peak_price = 0.0
        self.peak_time: Optional[datetime] = None
        self.entry_price = 0.0
        
        # 均量基线
        self.baseline_volume = 0.0
    
    def update(self, timestamp: datetime, price: float, volume: float, factors: Dict[str, float] = None):
        """更新区间数据并判断状态转换"""
        # 添加数据
        self.prices.append(price)
        self.volumes.append(volume)
        self.timestamps.append(timestamp)
        
        # 保持窗口大小
        max_points = self.seconds // 5 + 10  # 5秒采样
        if len(self.prices) > max_points:
            self.prices = self.prices[-max_points:]
            self.volumes = self.volumes[-max_points:]
            self.timestamps = self.timestamps[-max_points:]
        
        # 计算指标
        self._calculate_metrics(factors)
        
        # 状态转换
        self._check_state_transition()
        
        return self.state
    
    def _calculate_metrics(self, factors: Dict[str, float] = None):
        """计算区间指标"""
        if len(self.prices) < 2:
            return
        
        window = min(len(self.prices), self.seconds // 5)
        recent_prices = self.prices[-window:]
        recent_volumes = self.volumes[-window:]
        
        # 涨幅
        if recent_prices[0] > 0:
            self.metrics.gain_pct = (recent_prices[-1] - recent_prices[0]) / recent_prices[0] * 100
        
        # 成交量比
        if self.baseline_volume == 0 and len(self.volumes) > 20:
            self.baseline_volume = np.mean(self.volumes[:20])
        
        if self.baseline_volume > 0:
            current_vol = np.mean(recent_volumes[-5:]) if len(recent_volumes) >= 5 else recent_volumes[-1]
            self.metrics.volume_ratio = current_vol / self.baseline_volume
        
        # 加速度（二阶导数）
        if len(recent_prices) >= 3:
            p = recent_prices
            v1 = p[-1] - p[-2]
            v2 = p[-2] - p[-3] if len(p) >= 3 else 0
            self.metrics.acceleration = (v1 - v2) / (p[-2] + 0.001) if p[-2] > 0 else 0
        
        # 动量
        if len(recent_prices) >= 5:
            self.metrics.momentum = (recent_prices[-1] - recent_prices[-5]) / (recent_prices[-5] + 0.001)
        
        # 峰值追踪
        if recent_prices[-1] > self.peak_price:
            self.peak_price = recent_prices[-1]
            self.peak_time = self.timestamps[-1]
        
        if self.peak_price > 0:
            self.metrics.price_from_peak = (recent_prices[-1] - self.peak_price) / self.peak_price * 100
        
        # 横盘检测
        if len(recent_prices) >= 6:
            price_range = max(recent_prices[-6:]) - min(recent_prices[-6:])
            if price_range / recent_prices[-1] < 0.002:  # 0.2%波动
                self.metrics.stagnation_sec += 5
            else:
                self.metrics.stagnation_sec = 0
        
        # 从因子中获取额外指标
        if factors:
            self.metrics.rsi = factors.get('RSI14', 50)
            self.metrics.big_order_inflow = factors.get('BigOrderInflow', 0)
    
    def _check_state_transition(self):
        """检查状态转换"""
        m = self.metrics
        
        if self.state == State.WATCH:
            th = self.thresholds.get('watch_to_alert', {}).get(self.name, {})
            if (m.gain_pct >= th.get('gain_pct', 999) and 
                m.volume_ratio >= th.get('volume_ratio', 999)):
                self.state = State.ALERT
        
        elif self.state == State.ALERT:
            th = self.thresholds.get('alert_to_pump', {}).get(self.name, {})
            conditions = [
                m.gain_pct >= th.get('gain_pct', 999),
                m.volume_ratio >= th.get('volume_ratio', 999),
            ]
            if 'acceleration' in th:
                conditions.append(m.acceleration >= th['acceleration'])
            if 'big_order_inflow' in th:
                conditions.append(m.big_order_inflow > th['big_order_inflow'])
            
            if sum(conditions) >= 2:
                self.state = State.PUMP
                self.entry_price = self.prices[-1] if self.prices else 0
        
        elif self.state == State.HOLD:
            th = self.thresholds.get('hold_to_slow', {}).get(self.name, {})
            conditions = []
            
            if 'volume_drop' in th:
                conditions.append(m.volume_ratio < th['volume_drop'])
            if 'acceleration' in th:
                conditions.append(m.acceleration < th['acceleration'])
            if 'price_drop' in th:
                conditions.append(m.price_from_peak < -th['price_drop'])
            if 'stagnation_sec' in th:
                conditions.append(m.stagnation_sec >= th['stagnation_sec'])
            if 'price_from_peak' in th:
                conditions.append(m.price_from_peak <= th['price_from_peak'])
            
            if sum(conditions) >= 1:
                self.state = State.SLOW
        
        elif self.state == State.SLOW:
            th = self.thresholds.get('slow_to_sell', {}).get(self.name, {})
            conditions = []
            
            if 'price_drop' in th:
                conditions.append(m.price_from_peak < -th['price_drop'])
            if 'price_from_peak' in th:
                conditions.append(m.price_from_peak <= th['price_from_peak'])
            if 'momentum_negative' in th and th['momentum_negative']:
                conditions.append(m.momentum < 0)
            if 'price_above_buy' in th and self.entry_price > 0:
                current_gain = (self.prices[-1] - self.entry_price) / self.entry_price * 100
                conditions.append(current_gain < th['price_above_buy'])
            
            if sum(conditions) >= 1:
                self.state = State.SELL
    
    def set_state(self, state: State):
        """强制设置状态"""
        self.state = state
        if state == State.WATCH:
            self.peak_price = 0.0
            self.peak_time = None
            self.entry_price = 0.0
            self.metrics.stagnation_sec = 0
    
    def reset(self):
        """重置状态机"""
        self.state = State.WATCH
        self.prices.clear()
        self.volumes.clear()
        self.timestamps.clear()
        self.peak_price = 0.0
        self.peak_time = None
        self.entry_price = 0.0
        self.baseline_volume = 0.0


@dataclass
class Position:
    """持仓信息"""
    buy_time: datetime
    buy_price: float
    quantity: float = 1.0           # 剩余仓位比例 (0-1)
    peak_price: float = 0.0         # 持仓期间最高价
    peak_time: Optional[datetime] = None
    trailing_stop_line: float = 0.0  # 追踪止损线
    trailing_profit_line: float = 0.0  # 追踪止盈线
    partial_sells: List[Dict] = field(default_factory=list)  # 分批卖出记录
    entry_states: Dict[str, str] = field(default_factory=dict)


class RiskManager:
    """风险管理器 - 止损与利益最大化"""
    
    def __init__(self, config: dict = None):
        self.config = config or DEFAULT_RISK_CONFIG
        self.stop_loss_config = self.config.get('stop_loss', {})
        self.profit_config = self.config.get('profit_maximize', {})
        self.interval_stop_weights = self.config.get('interval_stop_weights', {})
    
    def check_stop_loss(self, position: Position, current_price: float, 
                       current_time: datetime, interval_states: Dict[str, State]) -> Tuple[bool, str, float]:
        """
        检查止损条件
        返回: (是否止损, 原因, 卖出比例)
        """
        if position is None:
            return False, '', 0
        
        buy_price = position.buy_price
        peak_price = position.peak_price or current_price
        hold_seconds = (current_time - position.buy_time).total_seconds()
        
        # 1. 固定止损
        fixed_stop_pct = self.stop_loss_config.get('fixed_stop_pct', 1.5)
        if current_price < buy_price * (1 - fixed_stop_pct / 100):
            return True, f'固定止损(-{fixed_stop_pct}%)', 1.0
        
        # 2. 追踪止损（只有盈利时才启用）
        if current_price > buy_price:
            trailing_stop_pct = self.stop_loss_config.get('trailing_stop_pct', 1.0)
            trailing_stop_line = peak_price * (1 - trailing_stop_pct / 100)
            
            # 更新追踪止损线
            position.trailing_stop_line = max(position.trailing_stop_line, trailing_stop_line)
            
            if current_price < position.trailing_stop_line:
                return True, f'追踪止损(峰值{peak_price:.2f})', 1.0
        
        # 3. 时间止损
        max_hold_seconds = self.stop_loss_config.get('max_hold_seconds', 600)
        if hold_seconds > max_hold_seconds:
            return True, f'时间止损({hold_seconds:.0f}秒)', 1.0
        
        # 4. 区间止损
        if self.stop_loss_config.get('interval_stop_enabled', True):
            stop_score = self._calculate_interval_stop_score(interval_states)
            if stop_score >= 0.6:  # 止损信号达到60%
                return True, f'区间止损(得分{stop_score:.2f})', 1.0
        
        return False, '', 0
    
    def _calculate_interval_stop_score(self, interval_states: Dict[str, State]) -> float:
        """计算区间止损得分"""
        score = 0
        for interval, state in interval_states.items():
            weight = self.interval_stop_weights.get(interval, 0)
            if state == State.SELL:
                score += weight * 1.0
            elif state == State.SLOW:
                score += weight * 0.5
        return score
    
    def check_profit_take(self, position: Position, current_price: float,
                         current_time: datetime, interval_states: Dict[str, State],
                         momentum: float = 0) -> Tuple[bool, str, float]:
        """
        检查止盈条件
        返回: (是否止盈, 原因, 卖出比例)
        """
        if position is None:
            return False, '', 0
        
        buy_price = position.buy_price
        gain_pct = (current_price - buy_price) / buy_price * 100
        
        # 动量保护
        if self.profit_config.get('momentum_protection', True):
            threshold = self.profit_config.get('momentum_threshold', 0.001)
            if momentum > threshold and gain_pct > 0:
                # 动量为正且盈利，暂不卖出
                return False, '', 0
        
        # 1. 追踪止盈
        if self.profit_config.get('trailing_profit_enabled', True):
            start_gain = self.profit_config.get('trailing_profit_start', 0.5)
            ratio = self.profit_config.get('trailing_profit_ratio', 0.5)
            
            if gain_pct >= start_gain:
                # 动态计算止盈线
                profit_line_gain = start_gain + (gain_pct - start_gain) * ratio
                position.trailing_profit_line = max(
                    position.trailing_profit_line,
                    buy_price * (1 + profit_line_gain / 100)
                )
                
                if current_price < position.trailing_profit_line:
                    return True, f'追踪止盈(涨{gain_pct:.2f}%回落)', 1.0
        
        # 2. 分批卖出
        if self.profit_config.get('partial_sell_enabled', True):
            levels = self.profit_config.get('partial_sell_levels', [])
            
            for level in levels:
                target_gain = level['gain_pct']
                sell_ratio = level['sell_ratio']
                
                # 检查是否已在此级别卖出
                already_sold = any(
                    s.get('level') == target_gain 
                    for s in position.partial_sells
                )
                
                if gain_pct >= target_gain and not already_sold and position.quantity > 0:
                    actual_sell = min(sell_ratio, position.quantity)
                    return True, f'分批止盈(涨{gain_pct:.2f}%)', actual_sell
        
        # 3. 区间确认卖出
        if self.profit_config.get('interval_confirm_sell', True):
            # 需要T1和T2都进入SLOW或SELL状态
            t1_state = interval_states.get('T1', State.WATCH)
            t2_state = interval_states.get('T2', State.WATCH)
            
            if t1_state in [State.SLOW, State.SELL] and t2_state in [State.SLOW, State.SELL]:
                if gain_pct > 0:  # 只在盈利时确认卖出
                    return True, f'区间确认止盈(涨{gain_pct:.2f}%)', 1.0
        
        return False, '', 0
    
    def update_position_peak(self, position: Position, current_price: float, current_time: datetime):
        """更新持仓峰值"""
        if position is None:
            return
        
        if current_price > (position.peak_price or 0):
            position.peak_price = current_price
            position.peak_time = current_time
    
    def load_config(self, filepath: Path = None):
        """加载风险配置"""
        filepath = filepath or RISK_CONFIG_FILE
        if filepath.exists():
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    self.config = json.load(f)
                    self.stop_loss_config = self.config.get('stop_loss', {})
                    self.profit_config = self.config.get('profit_maximize', {})
                    self.interval_stop_weights = self.config.get('interval_stop_weights', {})
                logger.info(f"加载风险配置: {filepath}")
            except Exception as e:
                logger.warning(f"加载风险配置失败: {e}")
    
    def save_config(self, filepath: Path = None):
        """保存风险配置"""
        filepath = filepath or RISK_CONFIG_FILE
        filepath.parent.mkdir(parents=True, exist_ok=True)
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(self.config, f, indent=2, ensure_ascii=False)
        
        logger.info(f"保存风险配置: {filepath}")


class MultiIntervalEngine:
    """多区间综合引擎 - 支持动态权重和风险管理"""
    
    def __init__(self, thresholds: dict = None, optimized_weights: dict = None, risk_config: dict = None):
        self.thresholds = thresholds or DEFAULT_THRESHOLDS
        self.optimized_weights = optimized_weights or {}  # 优化后的区间权重
        
        # 创建6个区间状态机
        self.state_machines: Dict[str, IntervalStateMachine] = {}
        for interval_name, config in INTERVALS.items():
            self.state_machines[interval_name] = IntervalStateMachine(
                interval_name=interval_name,
                interval_config=config,
                thresholds=self.thresholds
            )
        
        # 风险管理器
        self.risk_manager = RiskManager(risk_config)
        
        # 交易状态（使用新的 Position 类）
        self.position: Optional[Position] = None
        self.trades: List[Dict] = []
        
        # 综合信号阈值
        self.buy_score_threshold = 0.50   # 买入得分阈值
        self.sell_score_threshold = 0.40  # 卖出得分阈值
        
        # 当前时间戳（用于计算动态权重）
        self.current_timestamp: Optional[datetime] = None
        self.session_start: Optional[datetime] = None  # 交易日开始时间
        
        # 数据点计数（用于判断可用区间）
        self.data_points = 0
        
        # 当前动量（用于风险管理）
        self.current_momentum: float = 0.0
    
    def update(self, timestamp: datetime, price: float, volume: float, factors: Dict[str, float] = None):
        """更新所有区间状态机"""
        self.current_timestamp = timestamp
        self.data_points += 1
        
        # 设置交易日开始时间
        if self.session_start is None:
            self.session_start = timestamp
        
        # 更新各区间
        for sm in self.state_machines.values():
            sm.update(timestamp, price, volume, factors)
        
        # 更新动量
        t1_sm = self.state_machines.get('T1')
        if t1_sm:
            self.current_momentum = t1_sm.metrics.momentum
        
        # 更新持仓峰值
        if self.position:
            self.risk_manager.update_position_peak(self.position, price, timestamp)
        
        # 检查交易信号（含风险管理）
        signal = self._check_signal_with_risk(timestamp, price)
        
        return signal
    
    def _check_signal_with_risk(self, timestamp: datetime, price: float) -> Optional[str]:
        """检查交易信号（含风险管理）"""
        states = {name: sm.state for name, sm in self.state_machines.items()}
        weights = self._get_dynamic_weights()
        
        if self.position is None:
            # 未持仓，检查买入信号
            buy_score = self._calculate_buy_score(states, weights)
            
            if buy_score >= self.buy_score_threshold:
                return 'BUY'
        else:
            # 持仓中，先检查止损
            should_stop, stop_reason, stop_ratio = self.risk_manager.check_stop_loss(
                self.position, price, timestamp, states
            )
            if should_stop:
                return f'STOP_LOSS:{stop_reason}:{stop_ratio}'
            
            # 检查止盈
            should_profit, profit_reason, profit_ratio = self.risk_manager.check_profit_take(
                self.position, price, timestamp, states, self.current_momentum
            )
            if should_profit:
                return f'TAKE_PROFIT:{profit_reason}:{profit_ratio}'
            
            # 常规卖出信号
            sell_score = self._calculate_sell_score(states, weights)
            if sell_score >= self.sell_score_threshold:
                return 'SELL'
        
        return None
    
    def _get_dynamic_weights(self) -> Dict[str, float]:
        """获取动态区间权重"""
        if self.current_timestamp is None or self.session_start is None:
            return {name: cfg['weight'] for name, cfg in INTERVALS.items()}
        
        # 计算已运行时间（秒）
        elapsed_seconds = (self.current_timestamp - self.session_start).total_seconds()
        
        # 确定可用区间数量
        available_intervals = 0
        for name, config in INTERVALS.items():
            if elapsed_seconds >= config['seconds']:
                available_intervals += 1
            else:
                break  # 区间是按时间顺序的
        
        available_intervals = max(1, min(6, available_intervals + 1))  # 至少T1可用
        
        # 获取基础动态权重
        base_weights = DYNAMIC_WEIGHTS.get(available_intervals, DYNAMIC_WEIGHTS[6]).copy()
        
        # 补充缺失区间的权重为0
        for name in INTERVALS.keys():
            if name not in base_weights:
                base_weights[name] = 0.0
        
        # 应用时段权重调整
        time_multipliers = self._get_time_period_multipliers()
        
        adjusted_weights = {}
        total = 0
        for name, weight in base_weights.items():
            adjusted = weight * time_multipliers.get(name, 1.0)
            adjusted_weights[name] = adjusted
            total += adjusted
        
        # 归一化
        if total > 0:
            adjusted_weights = {k: v / total for k, v in adjusted_weights.items()}
        
        # 如果有优化后的权重，进行混合
        if self.optimized_weights:
            for name in adjusted_weights:
                if name in self.optimized_weights:
                    # 70% 动态权重 + 30% 优化权重
                    adjusted_weights[name] = 0.7 * adjusted_weights[name] + 0.3 * self.optimized_weights.get(name, adjusted_weights[name])
        
        return adjusted_weights
    
    def _get_time_period_multipliers(self) -> Dict[str, float]:
        """获取时段权重乘数"""
        if self.current_timestamp is None:
            return {name: 1.0 for name in INTERVALS.keys()}
        
        hour = self.current_timestamp.hour
        minute = self.current_timestamp.minute
        time_value = hour + minute / 60
        
        if 9.5 <= time_value < 9.75:  # 9:30-9:45 早盘开盘
            return TIME_PERIOD_WEIGHTS['early_open']
        elif 9.75 <= time_value < 11.5:  # 9:45-11:30 上午盘
            return TIME_PERIOD_WEIGHTS['morning']
        elif 13.0 <= time_value < 14.5:  # 13:00-14:30 下午盘
            return TIME_PERIOD_WEIGHTS['afternoon']
        elif 14.5 <= time_value <= 15.0:  # 14:30-15:00 尾盘
            return TIME_PERIOD_WEIGHTS['late_close']
        else:
            return TIME_PERIOD_WEIGHTS['morning']
    
    def _check_signal(self, timestamp: datetime, price: float) -> Optional[str]:
        """检查综合交易信号"""
        states = {name: sm.state for name, sm in self.state_machines.items()}
        weights = self._get_dynamic_weights()
        
        if self.position is None:
            # 未持仓，检查买入信号
            buy_score = self._calculate_buy_score(states, weights)
            
            if buy_score >= self.buy_score_threshold:
                return 'BUY'
        else:
            # 持仓中，检查卖出信号
            sell_score = self._calculate_sell_score(states, weights)
            
            if sell_score >= self.sell_score_threshold:
                return 'SELL'
        
        return None
    
    def _calculate_buy_score(self, states: Dict[str, State], weights: Dict[str, float]) -> float:
        """
        计算买入得分（使用动态权重）
        
        买入信号组合：
        - (T1起爆 AND T2起爆) OR
        - (T1起爆 AND T2预警 AND T3预警) OR
        - (T2起爆 AND T3起爆)
        """
        score = 0.0
        
        # 各区间在不同状态的得分
        state_scores = {
            State.WATCH: 0.0,
            State.ALERT: 0.5,
            State.PUMP: 1.0,
            State.HOLD: 0.8,
            State.SLOW: 0.3,
            State.SELL: 0.0,
        }
        
        # 按动态权重计算加权得分
        for name, sm in self.state_machines.items():
            state = states[name]
            weight = weights.get(name, 0)
            score += state_scores.get(state, 0) * weight
        
        # 检查特定组合条件（权重调整后的加成）
        t1, t2, t3 = states.get('T1'), states.get('T2'), states.get('T3')
        t1_weight = weights.get('T1', 0.2)
        t2_weight = weights.get('T2', 0.2)
        
        # 组合1: T1起爆 AND T2起爆（权重越高加成越大）
        if t1 == State.PUMP and t2 == State.PUMP:
            score += 0.3 * (t1_weight + t2_weight)
        
        # 组合2: T1起爆 AND T2预警 AND T3预警
        if t1 == State.PUMP and t2 in [State.ALERT, State.PUMP] and t3 in [State.ALERT, State.PUMP]:
            score += 0.2 * t1_weight * 2
        
        # 组合3: T2起爆 AND T3起爆
        if t2 == State.PUMP and t3 == State.PUMP:
            score += 0.25 * t2_weight * 2
        
        return min(1.0, score)
    
    def _calculate_sell_score(self, states: Dict[str, State], weights: Dict[str, float]) -> float:
        """
        计算卖出得分（使用动态权重）
        
        卖出信号组合：
        - (T1卖出 AND T2减速) OR
        - (T1减速 AND T2卖出) OR
        - (T2卖出 AND T3卖出)
        """
        score = 0.0
        
        # 减速/卖出状态得分
        slow_sell_scores = {
            State.WATCH: 0.0,
            State.ALERT: 0.0,
            State.PUMP: 0.0,
            State.HOLD: 0.1,
            State.SLOW: 0.6,
            State.SELL: 1.0,
        }
        
        for name, sm in self.state_machines.items():
            state = states[name]
            weight = weights.get(name, 0)
            score += slow_sell_scores.get(state, 0) * weight
        
        # 检查特定组合条件
        t1, t2, t3 = states.get('T1'), states.get('T2'), states.get('T3')
        t1_weight = weights.get('T1', 0.2)
        t2_weight = weights.get('T2', 0.2)
        
        # 组合1: T1卖出 AND T2减速
        if t1 == State.SELL and t2 in [State.SLOW, State.SELL]:
            score += 0.3 * (t1_weight + t2_weight)
        
        # 组合2: T1减速 AND T2卖出
        if t1 in [State.SLOW, State.SELL] and t2 == State.SELL:
            score += 0.3 * (t1_weight + t2_weight)
        
        # 组合3: T2卖出 AND T3卖出
        if t2 == State.SELL and t3 == State.SELL:
            score += 0.25 * t2_weight * 2
        
        return min(1.0, score)
    
    def execute_buy(self, timestamp: datetime, price: float, quantity: float = 1.0):
        """执行买入"""
        self.position = Position(
            buy_time=timestamp,
            buy_price=price,
            quantity=quantity,
            peak_price=price,
            peak_time=timestamp,
            entry_states={name: sm.state.name for name, sm in self.state_machines.items()}
        )
        
        # 设置所有区间为持仓状态
        for sm in self.state_machines.values():
            sm.set_state(State.HOLD)
            sm.entry_price = price
    
    def execute_sell(self, timestamp: datetime, price: float, 
                    sell_ratio: float = 1.0, reason: str = '', 
                    commission_rate: float = 0.0003):
        """
        执行卖出（支持分批卖出）
        sell_ratio: 卖出比例 (0-1)
        reason: 卖出原因
        """
        if self.position is None:
            return None
        
        buy_price = self.position.buy_price
        ret = (price - buy_price) / buy_price
        ret -= commission_rate * 2  # 双向手续费
        
        # 计算实际卖出比例
        actual_sell = min(sell_ratio, self.position.quantity)
        remaining = self.position.quantity - actual_sell
        
        trade = {
            'buy_time': str(self.position.buy_time),
            'sell_time': str(timestamp),
            'buy_price': buy_price,
            'sell_price': price,
            'sell_ratio': actual_sell,
            'return_pct': ret * 100,
            'is_win': ret > 0,
            'reason': reason,
            'peak_price': self.position.peak_price,
            'entry_states': self.position.entry_states,
            'exit_states': {name: sm.state.name for name, sm in self.state_machines.items()}
        }
        
        self.trades.append(trade)
        
        if remaining <= 0.01:  # 全部卖出
            self.position = None
            # 重置所有区间状态机
            for sm in self.state_machines.values():
                sm.set_state(State.WATCH)
        else:
            # 记录分批卖出并更新仓位
            self.position.partial_sells.append({
                'time': str(timestamp),
                'price': price,
                'ratio': actual_sell,
                'level': ret * 100  # 记录涨幅级别
            })
            self.position.quantity = remaining
        
        return trade
    
    def get_state_summary(self) -> Dict[str, str]:
        """获取所有区间状态摘要"""
        return {name: sm.state.name for name, sm in self.state_machines.items()}
    
    def reset(self):
        """重置引擎"""
        for sm in self.state_machines.values():
            sm.reset()
        self.position = None
        self.trades.clear()
    
    def load_thresholds(self, filepath: Path = None):
        """从文件加载阈值"""
        filepath = filepath or THRESHOLDS_FILE
        if filepath.exists():
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.thresholds = data.get('thresholds', DEFAULT_THRESHOLDS)
                    
                    # 更新各状态机的阈值
                    for sm in self.state_machines.values():
                        sm.thresholds = self.thresholds
                    
                    logger.info(f"加载阈值配置: {filepath}")
            except Exception as e:
                logger.warning(f"加载阈值失败: {e}")
    
    def save_thresholds(self, filepath: Path = None):
        """保存阈值到文件"""
        filepath = filepath or THRESHOLDS_FILE
        filepath.parent.mkdir(parents=True, exist_ok=True)
        
        data = {
            'thresholds': self.thresholds,
            'intervals': INTERVALS,
            'buy_score_threshold': self.buy_score_threshold,
            'sell_score_threshold': self.sell_score_threshold,
            'updated_at': datetime.now().isoformat()
        }
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        logger.info(f"保存阈值配置: {filepath}")


class ThresholdOptimizer:
    """阈值自动优化器"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        self.ideal_points: List[Dict] = []
        self.best_thresholds = deepcopy(DEFAULT_THRESHOLDS)
        self.best_score = 0.0
    
    def _get_connection(self):
        return psycopg2.connect(
            host=self.db_config.get('host', 'localhost'),
            port=self.db_config.get('port', 5432),
            dbname=self.db_config.get('dbname', 'trading_db'),
            user=self.db_config.get('user', 'postgres'),
            password=self.db_config.get('password', 'postgres'),
            connect_timeout=10
        )
    
    def load_ideal_points(self, filepath: Path = None):
        """加载理想买卖点"""
        filepath = filepath or IDEAL_POINTS_FILE
        if filepath.exists():
            with open(filepath, 'r', encoding='utf-8') as f:
                self.ideal_points = json.load(f)
            logger.info(f"加载 {len(self.ideal_points)} 个理想点用于优化")
        return len(self.ideal_points)
    
    def extract_interval_metrics_from_ideal_points(self) -> Dict[str, List[Dict]]:
        """从理想买卖点提取各区间的指标分布"""
        conn = self._get_connection()
        
        interval_metrics = {interval: [] for interval in INTERVALS.keys()}
        
        try:
            for point in self.ideal_points:
                symbol = point['symbol']
                buy_time = pd.to_datetime(point['buy_time'])
                sell_time = pd.to_datetime(point['sell_time'])
                date = point['date']
                
                # 加载买点前后的价格数据
                df = pd.read_sql('''
                    SELECT push_time, 
                           COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                           COALESCE(volume, turnover, 0) as volume
                    FROM market_data
                    WHERE level2_symbol = %s AND level1_date = %s
                      AND push_time BETWEEN %s AND %s
                    ORDER BY push_time
                ''', conn, params=(
                    symbol, date,
                    (buy_time - timedelta(minutes=20)).isoformat(),
                    (sell_time + timedelta(minutes=5)).isoformat()
                ))
                
                if df.empty:
                    continue
                
                df['push_time'] = pd.to_datetime(df['push_time'])
                df = df.set_index('push_time').sort_index()
                df = df.resample('5s').agg({'price': 'last', 'volume': 'sum'}).ffill().dropna()
                
                if len(df) < 20:
                    continue
                
                # 找到买点和卖点索引
                buy_idx = df.index.get_indexer([buy_time], method='nearest')[0]
                sell_idx = df.index.get_indexer([sell_time], method='nearest')[0]
                
                prices = df['price'].values
                volumes = df['volume'].values
                
                # 计算基线成交量
                baseline_vol = np.mean(volumes[:max(1, buy_idx-20)]) if buy_idx > 20 else np.mean(volumes[:buy_idx]) if buy_idx > 0 else 1
                
                # 对每个区间计算买点时刻的指标
                for interval_name, config in INTERVALS.items():
                    window = config['seconds'] // 5  # 5秒采样
                    
                    if buy_idx < window:
                        continue
                    
                    # 区间价格和成交量
                    interval_prices = prices[buy_idx-window:buy_idx+1]
                    interval_volumes = volumes[buy_idx-window:buy_idx+1]
                    
                    if len(interval_prices) < 2:
                        continue
                    
                    # 计算指标
                    gain_pct = (interval_prices[-1] - interval_prices[0]) / interval_prices[0] * 100
                    vol_ratio = np.mean(interval_volumes) / (baseline_vol + 0.001)
                    
                    # 加速度
                    if len(interval_prices) >= 3:
                        v1 = interval_prices[-1] - interval_prices[-2]
                        v2 = interval_prices[-2] - interval_prices[-3]
                        acceleration = (v1 - v2) / (interval_prices[-2] + 0.001)
                    else:
                        acceleration = 0
                    
                    interval_metrics[interval_name].append({
                        'gain_pct': gain_pct,
                        'volume_ratio': vol_ratio,
                        'acceleration': acceleration,
                        'point_gain': point['gain_pct']  # 整体涨幅
                    })
        
        finally:
            conn.close()
        
        return interval_metrics
    
    def derive_thresholds_from_distribution(self, interval_metrics: Dict[str, List[Dict]]) -> Dict:
        """从指标分布推导阈值"""
        thresholds = deepcopy(DEFAULT_THRESHOLDS)
        
        for interval_name, metrics_list in interval_metrics.items():
            if not metrics_list:
                continue
            
            # 提取各指标
            gains = [m['gain_pct'] for m in metrics_list]
            vol_ratios = [m['volume_ratio'] for m in metrics_list]
            accelerations = [m['acceleration'] for m in metrics_list]
            
            # 观望→预警: 使用 P25 分位数（较低门槛）
            if gains:
                thresholds['watch_to_alert'][interval_name]['gain_pct'] = max(0.3, np.percentile(gains, 25))
            if vol_ratios:
                thresholds['watch_to_alert'][interval_name]['volume_ratio'] = max(1.2, np.percentile(vol_ratios, 25))
            
            # 预警→起爆: 使用 P50 分位数（中等门槛）
            if gains:
                thresholds['alert_to_pump'][interval_name]['gain_pct'] = max(0.5, np.percentile(gains, 50))
            if vol_ratios:
                thresholds['alert_to_pump'][interval_name]['volume_ratio'] = max(1.5, np.percentile(vol_ratios, 50))
            if accelerations:
                thresholds['alert_to_pump'][interval_name]['acceleration'] = np.percentile(accelerations, 40)
        
        return thresholds
    
    def grid_search_optimize(self, units: List['TuningUnit'], base_thresholds: Dict) -> Tuple[Dict, float]:
        """网格搜索优化阈值"""
        best_thresholds = deepcopy(base_thresholds)
        best_score = 0.0
        
        # 定义搜索范围（相对于基准的乘数）
        multipliers = [0.7, 0.85, 1.0, 1.15, 1.3]
        
        # 简化搜索：只优化关键参数
        key_intervals = ['T1', 'T2', 'T3']
        key_transitions = ['watch_to_alert', 'alert_to_pump']
        
        total_combinations = len(multipliers) ** (len(key_intervals) * 2)
        logger.info(f"网格搜索: 共 {total_combinations} 种组合")
        
        iteration = 0
        for m1 in multipliers:  # T1 gain
            for m2 in multipliers:  # T2 gain
                for m3 in multipliers:  # T1 volume
                    for m4 in multipliers:  # T2 volume
                        iteration += 1
                        
                        # 构建候选阈值
                        candidate = deepcopy(base_thresholds)
                        
                        # 调整 watch_to_alert
                        if 'T1' in candidate['watch_to_alert']:
                            candidate['watch_to_alert']['T1']['gain_pct'] *= m1
                            candidate['watch_to_alert']['T1']['volume_ratio'] *= m3
                        if 'T2' in candidate['watch_to_alert']:
                            candidate['watch_to_alert']['T2']['gain_pct'] *= m2
                            candidate['watch_to_alert']['T2']['volume_ratio'] *= m4
                        
                        # 调整 alert_to_pump（比 watch_to_alert 高 50%）
                        if 'T1' in candidate['alert_to_pump']:
                            candidate['alert_to_pump']['T1']['gain_pct'] = candidate['watch_to_alert']['T1']['gain_pct'] * 1.5
                            candidate['alert_to_pump']['T1']['volume_ratio'] = candidate['watch_to_alert']['T1']['volume_ratio'] * 1.3
                        if 'T2' in candidate['alert_to_pump']:
                            candidate['alert_to_pump']['T2']['gain_pct'] = candidate['watch_to_alert']['T2']['gain_pct'] * 1.5
                            candidate['alert_to_pump']['T2']['volume_ratio'] = candidate['watch_to_alert']['T2']['volume_ratio'] * 1.3
                        
                        # 快速评估
                        score = self._evaluate_thresholds(candidate, units[:5])  # 只用前5个单元快速评估
                        
                        if score > best_score:
                            best_score = score
                            best_thresholds = deepcopy(candidate)
                        
                        if iteration % 100 == 0:
                            logger.info(f"  进度: {iteration}/{total_combinations}, 最佳得分: {best_score:.2f}")
        
        # 用所有单元精确评估最佳阈值
        final_score = self._evaluate_thresholds(best_thresholds, units)
        logger.info(f"网格搜索完成，最终得分: {final_score:.2f}")
        
        return best_thresholds, final_score
    
    def _evaluate_thresholds(self, thresholds: Dict, units: List['TuningUnit']) -> float:
        """评估阈值质量"""
        engine = MultiIntervalEngine(thresholds)
        
        total_return = 0.0
        total_trades = 0
        wins = 0
        
        conn = self._get_connection()
        try:
            for unit in units:
                # 加载数据
                df = pd.read_sql('''
                    SELECT push_time, 
                           COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                           COALESCE(volume, turnover, 0) as volume
                    FROM market_data
                    WHERE level2_symbol = %s AND level1_date = %s
                      AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                    ORDER BY push_time
                ''', conn, params=(unit.symbol, unit.date))
                
                if df.empty:
                    continue
                
                df['push_time'] = pd.to_datetime(df['push_time'])
                df = df.set_index('push_time').sort_index()
                df = df.resample('5s').agg({'price': 'last', 'volume': 'sum'}).ffill().dropna()
                
                if len(df) < 100:
                    continue
                
                # 运行状态机
                engine.reset()
                
                for idx, row in df.iterrows():
                    signal = engine.update(idx, row['price'], row['volume'])
                    
                    if signal == 'BUY' and engine.position is None:
                        engine.execute_buy(idx, row['price'])
                    elif signal == 'SELL' and engine.position is not None:
                        trade = engine.execute_sell(idx, row['price'])
                        if trade:
                            total_return += trade['return_pct']
                            total_trades += 1
                            if trade['is_win']:
                                wins += 1
                
                # 强制平仓
                if engine.position is not None and len(df) > 0:
                    trade = engine.execute_sell(df.index[-1], df['price'].iloc[-1])
                    if trade:
                        total_return += trade['return_pct']
                        total_trades += 1
                        if trade['is_win']:
                            wins += 1
        
        finally:
            conn.close()
        
        # 计算综合得分
        if total_trades == 0:
            return 0.0
        
        win_rate = wins / total_trades
        avg_return = total_return / total_trades
        
        # 得分 = 胜率 * 40 + 平均收益 * 10 + log(交易次数) * 5
        score = win_rate * 40 + avg_return * 10 + np.log1p(total_trades) * 5
        
        return max(0, score)
    
    def optimize(self, units: List['TuningUnit']) -> Dict:
        """完整优化流程"""
        logger.info("开始阈值优化...")
        
        # 1. 加载理想点
        if not self.ideal_points:
            self.load_ideal_points()
        
        if len(self.ideal_points) < 3:
            logger.warning("理想点不足，使用默认阈值")
            return DEFAULT_THRESHOLDS
        
        # 2. 提取区间指标
        logger.info("提取区间指标分布...")
        interval_metrics = self.extract_interval_metrics_from_ideal_points()
        
        # 3. 从分布推导初始阈值
        logger.info("从分布推导初始阈值...")
        derived_thresholds = self.derive_thresholds_from_distribution(interval_metrics)
        
        # 4. 网格搜索优化
        logger.info("网格搜索优化...")
        self.best_thresholds, self.best_score = self.grid_search_optimize(units, derived_thresholds)
        
        # 5. 保存结果
        self._save_optimized_thresholds()
        
        return self.best_thresholds
    
    def _save_optimized_thresholds(self):
        """保存优化后的阈值"""
        THRESHOLDS_FILE.parent.mkdir(parents=True, exist_ok=True)
        
        data = {
            'thresholds': self.best_thresholds,
            'score': self.best_score,
            'ideal_points_count': len(self.ideal_points),
            'updated_at': datetime.now().isoformat()
        }
        
        with open(THRESHOLDS_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        logger.info(f"保存优化阈值到 {THRESHOLDS_FILE}")


class IntervalWeightOptimizer:
    """区间权重优化器 - 从理想点学习最优权重"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        self.ideal_points: List[Dict] = []
        self.best_weights: Dict[str, float] = {}
        self.best_score: float = 0.0
    
    def _get_connection(self):
        return psycopg2.connect(
            host=self.db_config.get('host', 'localhost'),
            port=self.db_config.get('port', 5432),
            dbname=self.db_config.get('dbname', 'trading_db'),
            user=self.db_config.get('user', 'postgres'),
            password=self.db_config.get('password', 'postgres'),
            connect_timeout=10
        )
    
    def load_ideal_points(self, filepath: Path = None):
        """加载理想买卖点"""
        filepath = filepath or IDEAL_POINTS_FILE
        if filepath.exists():
            with open(filepath, 'r', encoding='utf-8') as f:
                self.ideal_points = json.load(f)
            logger.info(f"加载 {len(self.ideal_points)} 个理想点用于权重优化")
        return len(self.ideal_points)
    
    def analyze_interval_effectiveness(self) -> Dict[str, Dict]:
        """分析各区间在理想买点的有效性"""
        conn = self._get_connection()
        
        interval_stats = {name: {
            'pump_count': 0,      # 起爆状态计数
            'alert_count': 0,     # 预警状态计数
            'early_signal': 0,    # 提前信号计数
            'total_points': 0,
            'avg_gain_when_pump': [],  # 起爆时的平均涨幅
        } for name in INTERVALS.keys()}
        
        try:
            for point in self.ideal_points:
                symbol = point['symbol']
                buy_time = pd.to_datetime(point['buy_time'])
                date = point['date']
                gain = point['gain_pct']
                
                # 加载买点前后的价格数据
                df = pd.read_sql('''
                    SELECT push_time, 
                           COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                           COALESCE(volume, turnover, 0) as volume
                    FROM market_data
                    WHERE level2_symbol = %s AND level1_date = %s
                      AND push_time BETWEEN %s AND %s
                    ORDER BY push_time
                ''', conn, params=(
                    symbol, date,
                    (buy_time - timedelta(minutes=20)).isoformat(),
                    (buy_time + timedelta(minutes=2)).isoformat()
                ))
                
                if df.empty or len(df) < 20:
                    continue
                
                df['push_time'] = pd.to_datetime(df['push_time'])
                df = df.set_index('push_time').sort_index()
                df = df.resample('5s').agg({'price': 'last', 'volume': 'sum'}).ffill().dropna()
                
                if len(df) < 10:
                    continue
                
                buy_idx = df.index.get_indexer([buy_time], method='nearest')[0]
                prices = df['price'].values
                volumes = df['volume'].values
                
                # 计算基线成交量
                baseline_vol = np.mean(volumes[:max(1, buy_idx-20)]) if buy_idx > 20 else 1
                
                # 对每个区间，检查买点时刻的状态
                for interval_name, config in INTERVALS.items():
                    window = config['seconds'] // 5
                    
                    if buy_idx < window:
                        continue
                    
                    interval_stats[interval_name]['total_points'] += 1
                    
                    # 计算区间指标
                    interval_prices = prices[buy_idx-window:buy_idx+1]
                    interval_volumes = volumes[buy_idx-window:buy_idx+1]
                    
                    if len(interval_prices) < 2:
                        continue
                    
                    gain_pct = (interval_prices[-1] - interval_prices[0]) / interval_prices[0] * 100
                    vol_ratio = np.mean(interval_volumes) / (baseline_vol + 0.001)
                    
                    # 判断是否达到预警/起爆状态
                    alert_threshold = DEFAULT_THRESHOLDS['watch_to_alert'].get(interval_name, {})
                    pump_threshold = DEFAULT_THRESHOLDS['alert_to_pump'].get(interval_name, {})
                    
                    alert_gain = alert_threshold.get('gain_pct', 0.5)
                    alert_vol = alert_threshold.get('volume_ratio', 1.5)
                    pump_gain = pump_threshold.get('gain_pct', 1.0)
                    pump_vol = pump_threshold.get('volume_ratio', 2.0)
                    
                    if gain_pct >= pump_gain and vol_ratio >= pump_vol:
                        interval_stats[interval_name]['pump_count'] += 1
                        interval_stats[interval_name]['avg_gain_when_pump'].append(gain)
                    elif gain_pct >= alert_gain and vol_ratio >= alert_vol:
                        interval_stats[interval_name]['alert_count'] += 1
                    
                    # 检查是否提前发出信号（在买点前就达到条件）
                    for check_idx in range(max(0, buy_idx-10), buy_idx):
                        if check_idx < window:
                            continue
                        check_prices = prices[check_idx-window:check_idx+1]
                        if len(check_prices) < 2:
                            continue
                        check_gain = (check_prices[-1] - check_prices[0]) / check_prices[0] * 100
                        if check_gain >= alert_gain:
                            interval_stats[interval_name]['early_signal'] += 1
                            break
        
        finally:
            conn.close()
        
        return interval_stats
    
    def calculate_optimal_weights(self, interval_stats: Dict[str, Dict]) -> Dict[str, float]:
        """根据区间有效性计算最优权重"""
        weights = {}
        total_score = 0
        
        for name, stats in interval_stats.items():
            if stats['total_points'] == 0:
                weights[name] = 0.1
                continue
            
            # 计算区间得分
            pump_rate = stats['pump_count'] / stats['total_points']
            alert_rate = stats['alert_count'] / stats['total_points']
            early_rate = stats['early_signal'] / stats['total_points']
            
            # 平均涨幅（起爆时）
            avg_gain = np.mean(stats['avg_gain_when_pump']) if stats['avg_gain_when_pump'] else 0
            
            # 综合得分：起爆准确率 * 40 + 预警率 * 30 + 提前信号 * 20 + 平均涨幅 * 10
            score = (pump_rate * 40 + alert_rate * 30 + early_rate * 20 + min(avg_gain, 5) * 2)
            
            weights[name] = max(0.05, score)
            total_score += weights[name]
        
        # 归一化
        if total_score > 0:
            weights = {k: v / total_score for k, v in weights.items()}
        
        return weights
    
    def grid_search_weights(self, units: List['TuningUnit'], thresholds: Dict) -> Tuple[Dict[str, float], float]:
        """网格搜索优化区间权重"""
        logger.info("开始网格搜索区间权重...")
        
        # 定义搜索空间
        weight_options = [0.10, 0.15, 0.20, 0.25, 0.30]
        
        best_weights = {name: cfg['weight'] for name, cfg in INTERVALS.items()}
        best_score = 0.0
        
        # 简化搜索：只优化前3个区间
        iterations = 0
        for w1 in weight_options:
            for w2 in weight_options:
                for w3 in weight_options:
                    iterations += 1
                    
                    # 构建权重（剩余区间平分）
                    remaining = 1.0 - w1 - w2 - w3
                    if remaining < 0.1:
                        continue
                    
                    candidate = {
                        'T1': w1, 'T2': w2, 'T3': w3,
                        'T4': remaining * 0.4,
                        'T5': remaining * 0.35,
                        'T6': remaining * 0.25
                    }
                    
                    # 快速评估
                    score = self._evaluate_weights(candidate, units[:5], thresholds)
                    
                    if score > best_score:
                        best_score = score
                        best_weights = candidate.copy()
                    
                    if iterations % 50 == 0:
                        logger.info(f"  权重搜索进度: {iterations}, 最佳得分: {best_score:.2f}")
        
        logger.info(f"权重优化完成，最终得分: {best_score:.2f}")
        return best_weights, best_score
    
    def _evaluate_weights(self, weights: Dict[str, float], units: List['TuningUnit'], thresholds: Dict) -> float:
        """评估权重质量"""
        engine = MultiIntervalEngine(thresholds, weights)
        
        total_return = 0.0
        total_trades = 0
        wins = 0
        
        conn = self._get_connection()
        try:
            for unit in units:
                df = pd.read_sql('''
                    SELECT push_time, 
                           COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                           COALESCE(volume, turnover, 0) as volume
                    FROM market_data
                    WHERE level2_symbol = %s AND level1_date = %s
                      AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                    ORDER BY push_time
                ''', conn, params=(unit.symbol, unit.date))
                
                if df.empty:
                    continue
                
                df['push_time'] = pd.to_datetime(df['push_time'])
                df = df.set_index('push_time').sort_index()
                df = df.resample('5s').agg({'price': 'last', 'volume': 'sum'}).ffill().dropna()
                
                if len(df) < 100:
                    continue
                
                engine.reset()
                
                for idx, row in df.iterrows():
                    signal = engine.update(idx, row['price'], row['volume'])
                    
                    if signal == 'BUY' and engine.position is None:
                        engine.execute_buy(idx, row['price'])
                    elif signal == 'SELL' and engine.position is not None:
                        trade = engine.execute_sell(idx, row['price'])
                        if trade:
                            total_return += trade['return_pct']
                            total_trades += 1
                            if trade['is_win']:
                                wins += 1
                
                # 强制平仓
                if engine.position is not None and len(df) > 0:
                    trade = engine.execute_sell(df.index[-1], df['price'].iloc[-1])
                    if trade:
                        total_return += trade['return_pct']
                        total_trades += 1
                        if trade['is_win']:
                            wins += 1
        
        finally:
            conn.close()
        
        if total_trades == 0:
            return 0.0
        
        win_rate = wins / total_trades
        avg_return = total_return / total_trades
        
        return win_rate * 40 + avg_return * 10 + np.log1p(total_trades) * 5
    
    def optimize(self, units: List['TuningUnit'], thresholds: Dict) -> Dict[str, float]:
        """完整权重优化流程"""
        logger.info("开始区间权重优化...")
        
        # 1. 加载理想点
        if not self.ideal_points:
            self.load_ideal_points()
        
        # 2. 分析区间有效性
        logger.info("分析区间有效性...")
        interval_stats = self.analyze_interval_effectiveness()
        
        # 打印分析结果
        logger.info("区间有效性分析结果:")
        for name, stats in interval_stats.items():
            if stats['total_points'] > 0:
                pump_rate = stats['pump_count'] / stats['total_points'] * 100
                alert_rate = stats['alert_count'] / stats['total_points'] * 100
                logger.info(f"  {name}: 起爆率={pump_rate:.1f}%, 预警率={alert_rate:.1f}%, 样本数={stats['total_points']}")
        
        # 3. 计算初始最优权重
        initial_weights = self.calculate_optimal_weights(interval_stats)
        logger.info(f"初始权重: {initial_weights}")
        
        # 4. 网格搜索优化
        self.best_weights, self.best_score = self.grid_search_weights(units, thresholds)
        
        # 5. 保存结果
        self._save_optimized_weights()
        
        return self.best_weights
    
    def _save_optimized_weights(self):
        """保存优化后的权重"""
        INTERVAL_WEIGHTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        
        data = {
            'weights': self.best_weights,
            'score': self.best_score,
            'ideal_points_count': len(self.ideal_points),
            'dynamic_weights': DYNAMIC_WEIGHTS,
            'time_period_weights': TIME_PERIOD_WEIGHTS,
            'updated_at': datetime.now().isoformat()
        }
        
        with open(INTERVAL_WEIGHTS_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        
        logger.info(f"保存优化权重到 {INTERVAL_WEIGHTS_FILE}")


class IdealPointRecorder:
    """理想点记录器 - 步骤5"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        self.ideal_points: List[Dict] = []
        
        # 确保目录存在
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    
    def _get_connection(self):
        return psycopg2.connect(
            host=self.db_config.get('host', 'localhost'),
            port=self.db_config.get('port', 5432),
            dbname=self.db_config.get('dbname', 'trading_db'),
            user=self.db_config.get('user', 'postgres'),
            password=self.db_config.get('password', 'postgres'),
            connect_timeout=10
        )
    
    def get_factor_snapshot(self, symbol: str, timestamp: datetime, window_sec: int = 10) -> Dict[str, float]:
        """获取某时刻的因子快照"""
        conn = self._get_connection()
        try:
            start_time = timestamp - timedelta(seconds=window_sec)
            end_time = timestamp + timedelta(seconds=window_sec)
            
            query = '''
                SELECT factor_name, AVG(factor_value) as avg_value
                FROM factor_values
                WHERE symbol = %s AND timestamp BETWEEN %s AND %s
                GROUP BY factor_name
            '''
            df = pd.read_sql(query, conn, params=(symbol, start_time, end_time))
            
            if df.empty:
                return {}
            
            return dict(zip(df['factor_name'], df['avg_value']))
            
        finally:
            conn.close()
    
    def record_ideal_points(self, unit: TuningUnit, intervals: List[GainInterval]) -> int:
        """记录每个区间的买点/卖点因子快照"""
        recorded = 0
        
        for interval in intervals:
            buy_factors = self.get_factor_snapshot(unit.symbol, interval.start_time)
            sell_factors = self.get_factor_snapshot(unit.symbol, interval.peak_time)
            
            if not buy_factors or not sell_factors:
                continue
            
            record = {
                'unit': str(unit),
                'date': unit.date,
                'symbol': unit.symbol,
                'gain_pct': interval.gain_pct,
                'duration_sec': interval.duration_sec,
                'buy_time': str(interval.start_time),
                'sell_time': str(interval.peak_time),
                'buy_price': interval.start_price,
                'sell_price': interval.peak_price,
                'buy_factors': buy_factors,
                'sell_factors': sell_factors,
                'recorded_at': datetime.now().isoformat()
            }
            
            self.ideal_points.append(record)
            recorded += 1
        
        return recorded
    
    def save(self):
        """保存理想点到文件"""
        with open(IDEAL_POINTS_FILE, 'w', encoding='utf-8') as f:
            json.dump(self.ideal_points, f, indent=2, ensure_ascii=False, default=str)
        logger.info(f"保存 {len(self.ideal_points)} 个理想点到 {IDEAL_POINTS_FILE}")
    
    def load(self):
        """加载已有的理想点"""
        if IDEAL_POINTS_FILE.exists():
            try:
                with open(IDEAL_POINTS_FILE, 'r', encoding='utf-8') as f:
                    self.ideal_points = json.load(f)
                logger.info(f"加载 {len(self.ideal_points)} 个已有理想点")
            except:
                self.ideal_points = []


class IterativeOptimizer:
    """迭代优化器 - 步骤6"""
    
    def __init__(self):
        self.weights = deepcopy(DEFAULT_WEIGHTS)
        self.initial_adjustment_rate = 0.20
        self.min_adjustment_rate = 0.02
        self.decay_rate = 0.85
        self.max_rounds = 10
    
    def optimize(self, ideal_points: List[Dict]) -> Dict[str, float]:
        """迭代优化因子权重"""
        if len(ideal_points) < 3:
            logger.warning("理想点不足，使用默认权重")
            return self.weights
        
        # 收集所有因子名
        all_factors = set()
        for point in ideal_points:
            all_factors.update(point.get('buy_factors', {}).keys())
        
        # 初始化权重
        self.weights = {f: DEFAULT_WEIGHTS.get(f, 0.03) for f in all_factors}
        
        # 计算因子一致性（用于指导优化方向）
        factor_consistency = self._calculate_factor_consistency(ideal_points)
        
        adjustment_rate = self.initial_adjustment_rate
        best_weights = deepcopy(self.weights)
        best_score = self._evaluate_weights(self.weights, ideal_points)
        
        logger.info(f"开始迭代优化，初始得分: {best_score:.2f}")
        
        for round_num in range(self.max_rounds):
            improved = False
            
            # 按单元分组优化
            units = set(p['unit'] for p in ideal_points)
            
            for unit in units:
                unit_points = [p for p in ideal_points if p['unit'] == unit]
                
                # 生成候选权重
                candidates = self._generate_candidates(
                    self.weights, 
                    factor_consistency, 
                    adjustment_rate
                )
                
                for candidate in candidates:
                    score = self._evaluate_weights(candidate, ideal_points)
                    
                    if score > best_score:
                        best_score = score
                        best_weights = deepcopy(candidate)
                        self.weights = deepcopy(candidate)
                        improved = True
            
            # 衰减调整幅度
            if not improved:
                adjustment_rate *= self.decay_rate
            
            logger.info(f"第 {round_num + 1} 轮完成，得分: {best_score:.2f}, 调整幅度: {adjustment_rate*100:.1f}%")
            
            if adjustment_rate < self.min_adjustment_rate:
                break
        
        # 归一化权重
        total = sum(best_weights.values())
        best_weights = {f: v / total for f, v in best_weights.items()}
        
        self._save_weights(best_weights, best_score, len(ideal_points))
        
        return best_weights
    
    def _calculate_factor_consistency(self, ideal_points: List[Dict]) -> Dict[str, float]:
        """计算每个因子在买点的一致性"""
        factor_values = {}
        
        for point in ideal_points:
            for factor, value in point.get('buy_factors', {}).items():
                if factor not in factor_values:
                    factor_values[factor] = []
                if value is not None and not np.isnan(value):
                    factor_values[factor].append(value)
        
        consistency = {}
        for factor, values in factor_values.items():
            if len(values) >= 2:
                mean_val = np.mean(values)
                std_val = np.std(values) if np.std(values) > 0 else 0.001
                consistency[factor] = abs(mean_val) / (std_val + 0.001)
            else:
                consistency[factor] = 0.1
        
        return consistency
    
    def _generate_candidates(
        self, 
        base_weights: Dict[str, float],
        consistency: Dict[str, float],
        adjustment_rate: float
    ) -> List[Dict[str, float]]:
        """生成候选权重"""
        candidates = []
        
        # 策略1: 向一致性高的因子靠近
        target_weights = {}
        total_consistency = sum(consistency.values())
        if total_consistency > 0:
            for f in base_weights:
                target_weights[f] = max(0.01, consistency.get(f, 0.1) / total_consistency)
        else:
            target_weights = base_weights
        
        # 向目标权重靠近
        candidate = {}
        for f in base_weights:
            current = base_weights.get(f, 0.03)
            target = target_weights.get(f, 0.03)
            candidate[f] = current + adjustment_rate * (target - current)
        candidates.append(self._normalize(candidate))
        
        # 策略2: 随机扰动
        for _ in range(5):
            candidate = deepcopy(base_weights)
            for f in candidate:
                noise = np.random.uniform(-adjustment_rate, adjustment_rate)
                candidate[f] = max(0.01, min(0.30, candidate[f] * (1 + noise)))
            candidates.append(self._normalize(candidate))
        
        return candidates
    
    def _normalize(self, weights: Dict[str, float]) -> Dict[str, float]:
        """归一化权重"""
        total = sum(weights.values())
        return {f: v / total for f, v in weights.items()} if total > 0 else weights
    
    def _evaluate_weights(self, weights: Dict[str, float], ideal_points: List[Dict]) -> float:
        """评估权重质量"""
        if not ideal_points:
            return 0
        
        correct_buy = 0
        correct_sell = 0
        
        for point in ideal_points:
            # 计算买点得分
            buy_score = sum(
                weights.get(f, 0) * min(1, max(0, (v + 1) / 2)) 
                for f, v in point.get('buy_factors', {}).items()
                if v is not None and not np.isnan(v)
            )
            
            if buy_score > 0.4:
                correct_buy += 1
            
            # 计算卖点变化
            buy_factors = point.get('buy_factors', {})
            sell_factors = point.get('sell_factors', {})
            
            change_score = 0
            for f, w in weights.items():
                buy_val = buy_factors.get(f, 0)
                sell_val = sell_factors.get(f, 0)
                if buy_val != 0:
                    change = abs(sell_val - buy_val) / abs(buy_val)
                    change_score += w * change
            
            if change_score > 0.1:
                correct_sell += 1
        
        buy_rate = correct_buy / len(ideal_points)
        sell_rate = correct_sell / len(ideal_points)
        
        return buy_rate * 60 + sell_rate * 40
    
    def _save_weights(self, weights: Dict[str, float], score: float, point_count: int):
        """保存优化后的权重"""
        result = {
            'weights': weights,
            'score': score,
            'ideal_points_count': point_count,
            'optimization_rounds': self.max_rounds,
            'final_adjustment_rate': self.min_adjustment_rate,
            'updated_at': datetime.now().isoformat()
        }
        
        with open(OPTIMIZED_WEIGHTS_FILE, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
        
        logger.info(f"保存优化权重到 {OPTIMIZED_WEIGHTS_FILE}")


class RiskParamOptimizer:
    """风险参数优化器 - 通过回测优化止损止盈参数"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        self.best_config = DEFAULT_RISK_CONFIG.copy()
        self.best_score = float('-inf')
        
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def optimize(self, units: List[TuningUnit], thresholds: Dict) -> Dict:
        """
        网格搜索优化风险参数
        目标: 最大化 (总收益 * 胜率) - (最大回撤 * 0.5)
        """
        logger.info("="*60)
        logger.info("开始风险参数优化")
        logger.info("="*60)
        
        # 参数搜索空间
        param_grid = {
            'fixed_stop_pct': [1.0, 1.5, 2.0, 2.5],
            'trailing_stop_pct': [0.5, 1.0, 1.5],
            'max_hold_seconds': [300, 600, 900],
            'trailing_profit_start': [0.3, 0.5, 0.8],
            'trailing_profit_ratio': [0.3, 0.5, 0.7],
        }
        
        # 分批卖出级别配置
        partial_sell_configs = [
            # 保守: 早卖
            [
                {'gain_pct': 0.5, 'sell_ratio': 0.5},
                {'gain_pct': 1.0, 'sell_ratio': 0.5},
            ],
            # 平衡: 分三档
            [
                {'gain_pct': 1.0, 'sell_ratio': 0.3},
                {'gain_pct': 2.0, 'sell_ratio': 0.3},
                {'gain_pct': 3.0, 'sell_ratio': 0.4},
            ],
            # 激进: 晚卖
            [
                {'gain_pct': 2.0, 'sell_ratio': 0.3},
                {'gain_pct': 3.5, 'sell_ratio': 0.3},
                {'gain_pct': 5.0, 'sell_ratio': 0.4},
            ],
        ]
        
        # 生成参数组合
        from itertools import product
        
        keys = list(param_grid.keys())
        values = list(param_grid.values())
        
        total_combinations = 1
        for v in values:
            total_combinations *= len(v)
        total_combinations *= len(partial_sell_configs)
        
        logger.info(f"共 {total_combinations} 种参数组合")
        
        best_results = []
        
        for i, combo in enumerate(product(*values)):
            params = dict(zip(keys, combo))
            
            for j, partial_config in enumerate(partial_sell_configs):
                config = {
                    'stop_loss': {
                        'fixed_stop_pct': params['fixed_stop_pct'],
                        'trailing_stop_pct': params['trailing_stop_pct'],
                        'max_hold_seconds': params['max_hold_seconds'],
                        'interval_stop_enabled': True,
                    },
                    'profit_maximize': {
                        'trailing_profit_enabled': True,
                        'trailing_profit_start': params['trailing_profit_start'],
                        'trailing_profit_ratio': params['trailing_profit_ratio'],
                        'partial_sell_enabled': True,
                        'partial_sell_levels': partial_config,
                        'momentum_protection': True,
                        'momentum_threshold': 0.001,
                        'interval_confirm_sell': True,
                    },
                    'interval_stop_weights': DEFAULT_RISK_CONFIG['interval_stop_weights']
                }
                
                # 评估该配置
                score, metrics = self._evaluate_config(units, thresholds, config)
                
                if score > self.best_score:
                    self.best_score = score
                    self.best_config = config.copy()
                    logger.info(f"[{i*len(partial_sell_configs)+j+1}/{total_combinations}] 新最优: score={score:.4f}, "
                              f"收益={metrics['total_return']:.2f}%, 胜率={metrics['win_rate']*100:.1f}%")
                
                best_results.append({
                    'params': params,
                    'partial_config_idx': j,
                    'score': score,
                    **metrics
                })
        
        # 保存最优配置
        self._save_best_config()
        
        # 返回前10个最优配置
        best_results.sort(key=lambda x: x['score'], reverse=True)
        
        logger.info("="*60)
        logger.info("风险参数优化完成")
        logger.info(f"最优得分: {self.best_score:.4f}")
        logger.info("="*60)
        
        return {
            'best_config': self.best_config,
            'best_score': self.best_score,
            'top_10_results': best_results[:10]
        }
    
    def _evaluate_config(self, units: List[TuningUnit], thresholds: Dict, config: Dict) -> Tuple[float, Dict]:
        """评估单个配置"""
        engine = MultiIntervalEngine(thresholds, {}, config)
        
        all_returns = []
        all_trades = []
        total_stop_loss = 0
        total_take_profit = 0
        
        conn = self._get_connection()
        try:
            for unit in units[:10]:  # 只用前10个单元快速评估
                df = pd.read_sql('''
                    SELECT push_time, 
                           COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                           COALESCE(volume, turnover, 0) as volume
                    FROM market_data
                    WHERE level2_symbol = %s AND level1_date = %s
                      AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                    ORDER BY push_time
                ''', conn, params=(unit.symbol, unit.date))
                
                if df.empty or len(df) < 100:
                    continue
                
                df['push_time'] = pd.to_datetime(df['push_time'])
                df = df.set_index('push_time').sort_index()
                df = df.resample('5s').agg({'price': 'last', 'volume': 'sum'}).ffill().dropna()
                
                engine.reset()
                cash = 100000
                
                for idx, row in df.iterrows():
                    signal = engine.update(idx, row['price'], row['volume'])
                    
                    if signal is None:
                        continue
                    
                    if signal == 'BUY' and engine.position is None:
                        engine.execute_buy(idx, row['price'])
                    elif signal.startswith('STOP_LOSS:') and engine.position is not None:
                        parts = signal.split(':')
                        reason = parts[1] if len(parts) > 1 else '止损'
                        sell_ratio = float(parts[2]) if len(parts) > 2 else 1.0
                        trade = engine.execute_sell(idx, row['price'], sell_ratio, reason, 0.0003)
                        if trade:
                            cash *= (1 + trade['return_pct'] / 100 * trade['sell_ratio'])
                            total_stop_loss += 1
                    elif signal.startswith('TAKE_PROFIT:') and engine.position is not None:
                        parts = signal.split(':')
                        reason = parts[1] if len(parts) > 1 else '止盈'
                        sell_ratio = float(parts[2]) if len(parts) > 2 else 1.0
                        trade = engine.execute_sell(idx, row['price'], sell_ratio, reason, 0.0003)
                        if trade:
                            cash *= (1 + trade['return_pct'] / 100 * trade['sell_ratio'])
                            total_take_profit += 1
                    elif signal == 'SELL' and engine.position is not None:
                        trade = engine.execute_sell(idx, row['price'], 1.0, '常规卖出', 0.0003)
                        if trade:
                            cash *= (1 + trade['return_pct'] / 100)
                
                # 强制平仓
                if engine.position is not None and len(df) > 0:
                    trade = engine.execute_sell(df.index[-1], df['price'].iloc[-1], 1.0, '收盘平仓', 0.0003)
                    if trade:
                        cash *= (1 + trade['return_pct'] / 100)
                
                unit_return = (cash - 100000) / 100000 * 100
                all_returns.append(unit_return)
                all_trades.extend(engine.trades)
        
        finally:
            conn.close()
        
        # 计算综合指标
        if not all_returns:
            return float('-inf'), {}
        
        total_return = sum(all_returns)
        avg_return = np.mean(all_returns)
        win_rate = sum(1 for t in all_trades if t['is_win']) / len(all_trades) if all_trades else 0
        max_drawdown = min(0, min(all_returns)) if all_returns else 0
        
        # 综合得分: 收益 * 胜率 - 回撤惩罚
        score = total_return * (0.5 + win_rate) - abs(max_drawdown) * 0.5
        
        # 奖励止盈次数，惩罚止损次数
        score += total_take_profit * 0.5 - total_stop_loss * 0.3
        
        metrics = {
            'total_return': total_return,
            'avg_return': avg_return,
            'win_rate': win_rate,
            'max_drawdown': max_drawdown,
            'total_trades': len(all_trades),
            'stop_loss_count': total_stop_loss,
            'take_profit_count': total_take_profit
        }
        
        return score, metrics
    
    def _save_best_config(self):
        """保存最优风险配置"""
        filepath = RISK_CONFIG_FILE
        filepath.parent.mkdir(parents=True, exist_ok=True)
        
        result = {
            'config': self.best_config,
            'score': self.best_score,
            'updated_at': datetime.now().isoformat()
        }
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
        
        logger.info(f"保存最优风险配置到 {filepath}")


class Backtester:
    """回测器 - 步骤7"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        self.buy_threshold = 40  # 降低买入阈值
        self.sell_threshold = 35  # 降低卖出阈值
        self.commission_rate = 0.0003
    
    def _get_connection(self):
        return psycopg2.connect(
            host=self.db_config.get('host', 'localhost'),
            port=self.db_config.get('port', 5432),
            dbname=self.db_config.get('dbname', 'trading_db'),
            user=self.db_config.get('user', 'postgres'),
            password=self.db_config.get('password', 'postgres'),
            connect_timeout=10
        )
    
    def backtest_unit(self, unit: TuningUnit, weights: Dict[str, float]) -> Dict:
        """回测单个单元"""
        conn = self._get_connection()
        try:
            # 加载因子数据
            factor_df = pd.read_sql('''
                SELECT timestamp, factor_name, factor_value
                FROM factor_values
                WHERE symbol = %s AND DATE(timestamp) = %s
                ORDER BY timestamp
            ''', conn, params=(unit.symbol, unit.date))
            
            # 加载价格数据
            price_df = pd.read_sql('''
                SELECT push_time as timestamp,
                       COALESCE(NULLIF(latest_price, 0), trade_price) as price
                FROM market_data
                WHERE level2_symbol = %s AND level1_date = %s
                  AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                ORDER BY push_time
            ''', conn, params=(unit.symbol, unit.date))
            
            if factor_df.empty or price_df.empty:
                return {'success': False, 'message': '数据不足'}
            
            # 转换为宽表
            factor_wide = factor_df.pivot_table(
                index='timestamp', 
                columns='factor_name', 
                values='factor_value'
            ).ffill()
            
            price_df['timestamp'] = pd.to_datetime(price_df['timestamp'])
            price_df = price_df.set_index('timestamp').sort_index()
            
            # 合并数据
            merged = factor_wide.join(price_df, how='inner')
            
            if merged.empty or len(merged) < 10:
                return {'success': False, 'message': '合并数据为空'}
            
            # 标准化因子值
            factor_cols = [c for c in merged.columns if c != 'price']
            for col in factor_cols:
                if col in merged.columns:
                    col_min = merged[col].min()
                    col_max = merged[col].max()
                    if col_max > col_min:
                        merged[col] = (merged[col] - col_min) / (col_max - col_min)
                    else:
                        merged[col] = 0.5
            
            # 计算得分
            def calc_score(row):
                score = 0
                for factor, weight in weights.items():
                    if factor in row.index and not pd.isna(row[factor]):
                        score += weight * row[factor] * 100
                return score
            
            merged['score'] = merged.apply(calc_score, axis=1)
            
            # 生成信号并模拟交易
            trades = []
            position = None
            cash = 100000
            
            for idx, row in merged.iterrows():
                if position is None and row['score'] >= self.buy_threshold:
                    # 买入
                    position = {
                        'buy_time': idx,
                        'buy_price': row['price'],
                        'buy_score': row['score']
                    }
                elif position is not None and row['score'] <= self.sell_threshold:
                    # 卖出
                    ret = (row['price'] - position['buy_price']) / position['buy_price']
                    ret -= self.commission_rate * 2
                    
                    trades.append({
                        'buy_time': str(position['buy_time']),
                        'sell_time': str(idx),
                        'buy_price': position['buy_price'],
                        'sell_price': row['price'],
                        'return_pct': ret * 100,
                        'is_win': ret > 0
                    })
                    
                    cash *= (1 + ret)
                    position = None
            
            # 统计结果
            total_trades = len(trades)
            wins = sum(1 for t in trades if t['is_win'])
            total_return = (cash - 100000) / 100000 * 100
            
            return {
                'success': True,
                'total_trades': total_trades,
                'win_rate': wins / total_trades if total_trades > 0 else 0,
                'total_return_pct': total_return,
                'final_cash': cash,
                'trades': trades
            }
            
        finally:
            conn.close()
    
    def backtest_all_units(self, units: List[TuningUnit], weights: Dict[str, float]) -> List[Dict]:
        """回测所有单元"""
        results = []
        
        for unit in units:
            logger.info(f"回测: {unit}")
            
            stats = self.backtest_unit(unit, weights)
            
            results.append({
                'date': unit.date,
                'symbol': unit.symbol,
                'success': stats.get('success', False),
                'total_trades': stats.get('total_trades', 0),
                'win_rate': stats.get('win_rate', 0),
                'return_pct': stats.get('total_return_pct', 0),
                'final_cash': stats.get('final_cash', 100000)
            })
        
        # 保存报告
        self._save_report(results)
        
        return results
    
    def _save_report(self, results: List[Dict]):
        """保存回测报告"""
        with open(BACKTEST_REPORT_FILE, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            writer.writerow(['日期', '标的', '成功', '交易数', '胜率%', '收益率%', '最终资金'])
            
            for r in results:
                writer.writerow([
                    r['date'],
                    r['symbol'],
                    '是' if r['success'] else '否',
                    r['total_trades'],
                    f"{r['win_rate']*100:.1f}",
                    f"{r['return_pct']:.2f}",
                    f"{r['final_cash']:.2f}"
                ])
        
        logger.info(f"保存回测报告到 {BACKTEST_REPORT_FILE}")
    
    def backtest_unit_with_state_machine(self, unit: TuningUnit, thresholds: Dict = None) -> Dict:
        """使用多区间状态机回测单个单元"""
        engine = MultiIntervalEngine(thresholds or DEFAULT_THRESHOLDS)
        
        conn = self._get_connection()
        try:
            # 加载价格和成交量数据
            df = pd.read_sql('''
                SELECT push_time, 
                       COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                       COALESCE(volume, turnover, 0) as volume
                FROM market_data
                WHERE level2_symbol = %s AND level1_date = %s
                  AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                ORDER BY push_time
            ''', conn, params=(unit.symbol, unit.date))
            
            if df.empty:
                return {'success': False, 'message': '价格数据为空'}
            
            df['push_time'] = pd.to_datetime(df['push_time'])
            df = df.set_index('push_time').sort_index()
            
            # 重采样到5秒
            df = df.resample('5s').agg({'price': 'last', 'volume': 'sum'}).ffill().dropna()
            
            if len(df) < 100:
                return {'success': False, 'message': '数据点不足'}
            
            # 加载因子数据（可选）
            factor_df = pd.read_sql('''
                SELECT timestamp, factor_name, factor_value
                FROM factor_values
                WHERE symbol = %s AND DATE(timestamp) = %s
            ''', conn, params=(unit.symbol, unit.date))
            
            factors_dict = {}
            if not factor_df.empty:
                factor_wide = factor_df.pivot_table(
                    index='timestamp', columns='factor_name', values='factor_value'
                ).ffill()
                for ts, row in factor_wide.iterrows():
                    factors_dict[ts] = row.to_dict()
            
            # 运行状态机（含风险管理）
            engine.reset()
            cash = 100000
            stop_loss_count = 0
            take_profit_count = 0
            
            for idx, row in df.iterrows():
                # 获取当前时刻的因子
                factors = None
                if factors_dict:
                    closest_ts = min(factors_dict.keys(), key=lambda x: abs((x - idx).total_seconds()), default=None)
                    if closest_ts and abs((closest_ts - idx).total_seconds()) < 30:
                        factors = factors_dict[closest_ts]
                
                signal = engine.update(idx, row['price'], row['volume'], factors)
                
                if signal is None:
                    continue
                
                if signal == 'BUY' and engine.position is None:
                    engine.execute_buy(idx, row['price'])
                elif signal.startswith('STOP_LOSS:') and engine.position is not None:
                    parts = signal.split(':')
                    reason = parts[1] if len(parts) > 1 else '止损'
                    sell_ratio = float(parts[2]) if len(parts) > 2 else 1.0
                    trade = engine.execute_sell(idx, row['price'], sell_ratio, reason, self.commission_rate)
                    if trade:
                        cash *= (1 + trade['return_pct'] / 100 * trade['sell_ratio'])
                        stop_loss_count += 1
                elif signal.startswith('TAKE_PROFIT:') and engine.position is not None:
                    parts = signal.split(':')
                    reason = parts[1] if len(parts) > 1 else '止盈'
                    sell_ratio = float(parts[2]) if len(parts) > 2 else 1.0
                    trade = engine.execute_sell(idx, row['price'], sell_ratio, reason, self.commission_rate)
                    if trade:
                        cash *= (1 + trade['return_pct'] / 100 * trade['sell_ratio'])
                        take_profit_count += 1
                elif signal == 'SELL' and engine.position is not None:
                    trade = engine.execute_sell(idx, row['price'], 1.0, '常规卖出', self.commission_rate)
                    if trade:
                        cash *= (1 + trade['return_pct'] / 100)
            
            # 强制平仓
            if engine.position is not None and len(df) > 0:
                trade = engine.execute_sell(df.index[-1], df['price'].iloc[-1], 1.0, '收盘平仓', self.commission_rate)
                if trade:
                    cash *= (1 + trade['return_pct'] / 100)
            
            # 统计
            trades = engine.trades
            total_trades = len(trades)
            wins = sum(1 for t in trades if t['is_win'])
            total_return = (cash - 100000) / 100000 * 100
            
            # 按原因分类统计
            reason_stats = {}
            for t in trades:
                reason = t.get('reason', '未知')
                if reason not in reason_stats:
                    reason_stats[reason] = {'count': 0, 'profit': 0}
                reason_stats[reason]['count'] += 1
                reason_stats[reason]['profit'] += t['return_pct']
            
            return {
                'success': True,
                'total_trades': total_trades,
                'win_rate': wins / total_trades if total_trades > 0 else 0,
                'total_return_pct': total_return,
                'final_cash': cash,
                'stop_loss_count': stop_loss_count,
                'take_profit_count': take_profit_count,
                'reason_stats': reason_stats,
                'trades': trades
            }
            
        finally:
            conn.close()
    
    def backtest_all_with_state_machine(self, units: List[TuningUnit], thresholds: Dict = None) -> List[Dict]:
        """使用多区间状态机回测所有单元"""
        results = []
        
        for unit in units:
            logger.info(f"状态机回测: {unit}")
            
            stats = self.backtest_unit_with_state_machine(unit, thresholds)
            
            results.append({
                'date': unit.date,
                'symbol': unit.symbol,
                'success': stats.get('success', False),
                'total_trades': stats.get('total_trades', 0),
                'win_rate': stats.get('win_rate', 0),
                'return_pct': stats.get('total_return_pct', 0),
                'final_cash': stats.get('final_cash', 100000),
                'stop_loss_count': stats.get('stop_loss_count', 0),
                'take_profit_count': stats.get('take_profit_count', 0),
                'reason_stats': stats.get('reason_stats', {})
            })
        
        # 保存报告
        self._save_state_machine_report(results)
        
        return results
    
    def _save_state_machine_report(self, results: List[Dict]):
        """保存状态机回测报告（含止损止盈统计）"""
        with open(STATE_MACHINE_REPORT_FILE, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            writer.writerow(['日期', '标的', '成功', '交易数', '胜率%', '收益率%', '最终资金', '止损次数', '止盈次数', '卖出原因统计'])
            
            for r in results:
                reason_str = '; '.join([f"{k}:{v['count']}次" for k,v in r.get('reason_stats', {}).items()])
                writer.writerow([
                    r['date'],
                    r['symbol'],
                    '是' if r['success'] else '否',
                    r['total_trades'],
                    f"{r['win_rate']*100:.1f}",
                    f"{r['return_pct']:.2f}",
                    f"{r['final_cash']:.2f}",
                    r.get('stop_loss_count', 0),
                    r.get('take_profit_count', 0),
                    reason_str
                ])
        
        logger.info(f"保存状态机回测报告到 {STATE_MACHINE_REPORT_FILE}")
    
    def backtest_unit_with_state_machine_v2(self, unit: TuningUnit, thresholds: Dict, weights: Dict) -> Dict:
        """使用多区间状态机（含优化权重）回测单个单元"""
        engine = MultiIntervalEngine(thresholds, weights)
        
        conn = self._get_connection()
        try:
            # 加载价格和成交量数据
            df = pd.read_sql('''
                SELECT push_time, 
                       COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                       COALESCE(volume, turnover, 0) as volume
                FROM market_data
                WHERE level2_symbol = %s AND level1_date = %s
                  AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                ORDER BY push_time
            ''', conn, params=(unit.symbol, unit.date))
            
            if df.empty:
                return {'success': False, 'message': '价格数据为空'}
            
            df['push_time'] = pd.to_datetime(df['push_time'])
            df = df.set_index('push_time').sort_index()
            df = df.resample('5s').agg({'price': 'last', 'volume': 'sum'}).ffill().dropna()
            
            if len(df) < 100:
                return {'success': False, 'message': '数据点不足'}
            
            # 运行状态机（含风险管理）
            engine.reset()
            cash = 100000
            
            for idx, row in df.iterrows():
                signal = engine.update(idx, row['price'], row['volume'])
                
                if signal is None:
                    continue
                
                if signal == 'BUY' and engine.position is None:
                    engine.execute_buy(idx, row['price'])
                elif signal.startswith('STOP_LOSS:') and engine.position is not None:
                    # 止损信号: STOP_LOSS:原因:比例
                    parts = signal.split(':')
                    reason = parts[1] if len(parts) > 1 else '止损'
                    sell_ratio = float(parts[2]) if len(parts) > 2 else 1.0
                    trade = engine.execute_sell(idx, row['price'], sell_ratio, reason, self.commission_rate)
                    if trade:
                        cash *= (1 + trade['return_pct'] / 100 * trade['sell_ratio'])
                elif signal.startswith('TAKE_PROFIT:') and engine.position is not None:
                    # 止盈信号: TAKE_PROFIT:原因:比例
                    parts = signal.split(':')
                    reason = parts[1] if len(parts) > 1 else '止盈'
                    sell_ratio = float(parts[2]) if len(parts) > 2 else 1.0
                    trade = engine.execute_sell(idx, row['price'], sell_ratio, reason, self.commission_rate)
                    if trade:
                        cash *= (1 + trade['return_pct'] / 100 * trade['sell_ratio'])
                elif signal == 'SELL' and engine.position is not None:
                    trade = engine.execute_sell(idx, row['price'], 1.0, '常规卖出', self.commission_rate)
                    if trade:
                        cash *= (1 + trade['return_pct'] / 100)
            
            # 强制平仓
            if engine.position is not None and len(df) > 0:
                trade = engine.execute_sell(df.index[-1], df['price'].iloc[-1], 1.0, '收盘平仓', self.commission_rate)
                if trade:
                    cash *= (1 + trade['return_pct'] / 100)
            
            # 统计
            trades = engine.trades
            total_trades = len(trades)
            wins = sum(1 for t in trades if t['is_win'])
            total_return = (cash - 100000) / 100000 * 100
            
            return {
                'success': True,
                'total_trades': total_trades,
                'win_rate': wins / total_trades if total_trades > 0 else 0,
                'total_return_pct': total_return,
                'final_cash': cash,
                'trades': trades
            }
            
        finally:
            conn.close()
    
    def backtest_all_with_state_machine_v2(self, units: List[TuningUnit], thresholds: Dict, weights: Dict) -> List[Dict]:
        """使用多区间状态机（含优化权重）回测所有单元"""
        results = []
        
        for unit in units:
            logger.info(f"状态机V2回测: {unit}")
            
            stats = self.backtest_unit_with_state_machine_v2(unit, thresholds, weights)
            
            results.append({
                'date': unit.date,
                'symbol': unit.symbol,
                'success': stats.get('success', False),
                'total_trades': stats.get('total_trades', 0),
                'win_rate': stats.get('win_rate', 0),
                'return_pct': stats.get('total_return_pct', 0),
                'final_cash': stats.get('final_cash', 100000)
            })
        
        # 保存报告
        self._save_state_machine_report(results)
        
        return results
    
    def backtest_unit_with_state_machine_v3(self, unit: TuningUnit, thresholds: Dict, 
                                           weights: Dict, risk_config: Dict) -> Dict:
        """使用多区间状态机（含止损止盈）回测单个单元"""
        engine = MultiIntervalEngine(thresholds, weights, risk_config)
        
        conn = self._get_connection()
        try:
            # 加载价格和成交量数据
            df = pd.read_sql('''
                SELECT push_time, 
                       COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                       COALESCE(volume, turnover, 0) as volume
                FROM market_data
                WHERE level2_symbol = %s AND level1_date = %s
                  AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                ORDER BY push_time
            ''', conn, params=(unit.symbol, unit.date))
            
            if df.empty:
                return {'success': False, 'message': '价格数据为空'}
            
            df['push_time'] = pd.to_datetime(df['push_time'])
            df = df.set_index('push_time').sort_index()
            df = df.resample('5s').agg({'price': 'last', 'volume': 'sum'}).ffill().dropna()
            
            if len(df) < 100:
                return {'success': False, 'message': '数据点不足'}
            
            # 运行状态机（含风险管理）
            engine.reset()
            cash = 100000
            stop_loss_count = 0
            take_profit_count = 0
            
            for idx, row in df.iterrows():
                signal = engine.update(idx, row['price'], row['volume'])
                
                if signal is None:
                    continue
                
                if signal == 'BUY' and engine.position is None:
                    engine.execute_buy(idx, row['price'])
                elif signal.startswith('STOP_LOSS:') and engine.position is not None:
                    parts = signal.split(':')
                    reason = parts[1] if len(parts) > 1 else '止损'
                    sell_ratio = float(parts[2]) if len(parts) > 2 else 1.0
                    trade = engine.execute_sell(idx, row['price'], sell_ratio, reason, self.commission_rate)
                    if trade:
                        cash *= (1 + trade['return_pct'] / 100 * trade['sell_ratio'])
                        stop_loss_count += 1
                elif signal.startswith('TAKE_PROFIT:') and engine.position is not None:
                    parts = signal.split(':')
                    reason = parts[1] if len(parts) > 1 else '止盈'
                    sell_ratio = float(parts[2]) if len(parts) > 2 else 1.0
                    trade = engine.execute_sell(idx, row['price'], sell_ratio, reason, self.commission_rate)
                    if trade:
                        cash *= (1 + trade['return_pct'] / 100 * trade['sell_ratio'])
                        take_profit_count += 1
                elif signal == 'SELL' and engine.position is not None:
                    trade = engine.execute_sell(idx, row['price'], 1.0, '常规卖出', self.commission_rate)
                    if trade:
                        cash *= (1 + trade['return_pct'] / 100)
            
            # 强制平仓
            if engine.position is not None and len(df) > 0:
                trade = engine.execute_sell(df.index[-1], df['price'].iloc[-1], 1.0, '收盘平仓', self.commission_rate)
                if trade:
                    cash *= (1 + trade['return_pct'] / 100)
            
            # 统计
            trades = engine.trades
            total_trades = len(trades)
            wins = sum(1 for t in trades if t['is_win'])
            total_return = (cash - 100000) / 100000 * 100
            
            # 按原因分类统计
            reason_stats = {}
            for t in trades:
                reason = t.get('reason', '未知')
                if reason not in reason_stats:
                    reason_stats[reason] = {'count': 0, 'profit': 0}
                reason_stats[reason]['count'] += 1
                reason_stats[reason]['profit'] += t['return_pct']
            
            return {
                'success': True,
                'total_trades': total_trades,
                'win_rate': wins / total_trades if total_trades > 0 else 0,
                'total_return_pct': total_return,
                'final_cash': cash,
                'stop_loss_count': stop_loss_count,
                'take_profit_count': take_profit_count,
                'reason_stats': reason_stats,
                'trades': trades
            }
            
        finally:
            conn.close()
    
    def backtest_all_with_state_machine_v3(self, units: List[TuningUnit], thresholds: Dict, 
                                          weights: Dict, risk_config: Dict) -> List[Dict]:
        """使用多区间状态机（含止损止盈优化）回测所有单元"""
        results = []
        
        for unit in units:
            logger.info(f"状态机V3回测(含风险管理): {unit}")
            
            stats = self.backtest_unit_with_state_machine_v3(unit, thresholds, weights, risk_config)
            
            results.append({
                'date': unit.date,
                'symbol': unit.symbol,
                'success': stats.get('success', False),
                'total_trades': stats.get('total_trades', 0),
                'win_rate': stats.get('win_rate', 0),
                'return_pct': stats.get('total_return_pct', 0),
                'final_cash': stats.get('final_cash', 100000),
                'stop_loss_count': stats.get('stop_loss_count', 0),
                'take_profit_count': stats.get('take_profit_count', 0),
                'reason_stats': stats.get('reason_stats', {})
            })
        
        # 保存V3版报告
        self._save_state_machine_report_v3(results)
        
        return results
    
    def _save_state_machine_report_v3(self, results: List[Dict]):
        """保存V3状态机回测报告（含风险管理统计）"""
        report_file = Path(__file__).parent.parent.parent.parent / 'factor_configs' / 'state_machine_v3_report.csv'
        
        with open(report_file, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            writer.writerow([
                '日期', '标的', '成功', '交易数', '胜率%', '收益率%', '最终资金',
                '止损次数', '止盈次数', '止损收益', '止盈收益', '常规卖出收益', '卖出原因详情'
            ])
            
            for r in results:
                reason_stats = r.get('reason_stats', {})
                
                # 提取各类型收益
                stop_loss_profit = sum(
                    v.get('profit', 0) 
                    for k, v in reason_stats.items() 
                    if '止损' in k
                )
                take_profit_profit = sum(
                    v.get('profit', 0) 
                    for k, v in reason_stats.items() 
                    if '止盈' in k
                )
                normal_profit = sum(
                    v.get('profit', 0) 
                    for k, v in reason_stats.items() 
                    if '止损' not in k and '止盈' not in k
                )
                
                reason_str = '; '.join([f"{k}:{v['count']}次({v['profit']:.2f}%)" for k,v in reason_stats.items()])
                
                writer.writerow([
                    r['date'],
                    r['symbol'],
                    '是' if r['success'] else '否',
                    r['total_trades'],
                    f"{r['win_rate']*100:.1f}",
                    f"{r['return_pct']:.2f}",
                    f"{r['final_cash']:.2f}",
                    r.get('stop_loss_count', 0),
                    r.get('take_profit_count', 0),
                    f"{stop_loss_profit:.2f}",
                    f"{take_profit_profit:.2f}",
                    f"{normal_profit:.2f}",
                    reason_str
                ])
        
        logger.info(f"保存V3状态机回测报告到 {report_file}")


class ReverseOptimizationPipeline:
    """逆向优化管道 - 完整流程"""
    
    def __init__(self, db_config: dict, module3_config: dict = None):
        self.db_config = db_config
        self.module3_config = module3_config or {}
        
        # 初始化各组件
        self.scanner = DataScanner(db_config)
        self.factor_computer = FactorComputer(db_config, self.module3_config)
        self.pump_detector = PumpDetector(db_config)
        self.point_recorder = IdealPointRecorder(db_config)
        self.optimizer = IterativeOptimizer()
        self.backtester = Backtester(db_config)
        
        # 多区间状态机组件
        self.threshold_optimizer = ThresholdOptimizer(db_config)
        self.interval_weight_optimizer = IntervalWeightOptimizer(db_config)
        self.risk_param_optimizer = RiskParamOptimizer(db_config)
        self.multi_interval_engine = MultiIntervalEngine()
        
        self.units: List[TuningUnit] = []
    
    def run(self, skip_factor_compute: bool = False) -> Dict:
        """运行完整流程"""
        logger.info("=" * 60)
        logger.info("开始逆向因子调优管道")
        logger.info("=" * 60)
        
        # 步骤1: 扫描数据
        logger.info("\n[步骤1] 扫描数据库中的有效单元...")
        self.units = self.scanner.scan_available_units()
        
        if not self.units:
            return {'success': False, 'message': '没有找到有效的调优单元'}
        
        logger.info(f"找到 {len(self.units)} 个调优单元")
        
        # 步骤2-3: 因子计算
        if not skip_factor_compute:
            logger.info("\n[步骤3] 检查并计算因子...")
            for unit in self.units:
                if unit.factor_count < MIN_REQUIRED_FACTORS:
                    self.factor_computer.ensure_factors_computed(unit)
        
        # 步骤4-5: 找涨幅区间并记录因子快照
        logger.info("\n[步骤4-5] 寻找涨幅区间并记录因子快照...")
        total_points = 0
        
        for unit in self.units:
            if unit.factor_count < MIN_REQUIRED_FACTORS:
                continue
            
            intervals = self.pump_detector.find_gain_intervals(unit)
            
            if intervals:
                recorded = self.point_recorder.record_ideal_points(unit, intervals)
                total_points += recorded
                unit.status = 'tuned'
        
        self.point_recorder.save()
        logger.info(f"共记录 {total_points} 个理想买卖点")
        
        if total_points < 3:
            return {'success': False, 'message': '理想点数量不足'}
        
        # 步骤6: 迭代优化
        logger.info("\n[步骤6] 迭代优化因子权重...")
        optimized_weights = self.optimizer.optimize(self.point_recorder.ideal_points)
        
        # 步骤7: 回测验证
        logger.info("\n[步骤7] 回测验证...")
        valid_units = [u for u in self.units if u.factor_count >= MIN_REQUIRED_FACTORS]
        backtest_results = self.backtester.backtest_all_units(valid_units, optimized_weights)
        
        # 汇总结果
        successful = [r for r in backtest_results if r['success'] and r['total_trades'] > 0]
        
        summary = {
            'success': True,
            'total_units': len(self.units),
            'valid_units': len(valid_units),
            'ideal_points': total_points,
            'backtest_count': len(successful),
            'avg_return': np.mean([r['return_pct'] for r in successful]) if successful else 0,
            'avg_win_rate': np.mean([r['win_rate'] for r in successful]) if successful else 0,
            'optimized_weights': optimized_weights
        }
        
        logger.info("\n" + "=" * 60)
        logger.info("逆向因子调优完成")
        logger.info(f"有效单元: {summary['valid_units']}")
        logger.info(f"理想点数: {summary['ideal_points']}")
        logger.info(f"回测单元: {summary['backtest_count']}")
        logger.info(f"平均收益: {summary['avg_return']:.2f}%")
        logger.info(f"平均胜率: {summary['avg_win_rate']*100:.1f}%")
        logger.info("=" * 60)
        
        return summary
    
    def run_with_state_machine(self, skip_factor_compute: bool = True) -> Dict:
        """使用多区间状态机运行完整流程（含动态权重优化）"""
        logger.info("=" * 60)
        logger.info("多区间状态机优化流程（含动态权重）")
        logger.info("=" * 60)
        
        # 步骤1: 扫描数据
        logger.info("\n[步骤1] 扫描数据库中的有效单元...")
        self.units = self.scanner.scan_available_units()
        
        if not self.units:
            return {'success': False, 'message': '没有找到有效的调优单元'}
        
        logger.info(f"找到 {len(self.units)} 个调优单元")
        
        # 步骤2: 找涨幅区间并记录理想点
        logger.info("\n[步骤2] 寻找涨幅区间并记录理想点...")
        total_points = 0
        valid_units = [u for u in self.units if u.factor_count >= MIN_REQUIRED_FACTORS]
        
        for unit in valid_units:
            intervals = self.pump_detector.find_gain_intervals(unit)
            if intervals:
                recorded = self.point_recorder.record_ideal_points(unit, intervals)
                total_points += recorded
        
        self.point_recorder.save()
        logger.info(f"共记录 {total_points} 个理想买卖点")
        
        # 步骤3: 优化阈值
        logger.info("\n[步骤3] 优化状态机阈值...")
        self.threshold_optimizer.load_ideal_points()
        optimized_thresholds = self.threshold_optimizer.optimize(valid_units)
        
        # 步骤4: 优化区间权重
        logger.info("\n[步骤4] 优化区间权重...")
        self.interval_weight_optimizer.load_ideal_points()
        optimized_weights = self.interval_weight_optimizer.optimize(valid_units, optimized_thresholds)
        
        logger.info(f"优化后区间权重:")
        for name, weight in optimized_weights.items():
            logger.info(f"  {name}: {weight*100:.1f}%")
        
        # 步骤5: 优化风险参数（止损止盈）
        logger.info("\n[步骤5] 优化风险参数（止损/止盈）...")
        risk_result = self.risk_param_optimizer.optimize(valid_units, optimized_thresholds)
        optimized_risk_config = risk_result.get('best_config', DEFAULT_RISK_CONFIG)
        
        logger.info(f"最优风险配置:")
        stop_loss_cfg = optimized_risk_config.get('stop_loss', {})
        profit_cfg = optimized_risk_config.get('profit_maximize', {})
        logger.info(f"  固定止损: {stop_loss_cfg.get('fixed_stop_pct', 1.5)}%")
        logger.info(f"  追踪止损: {stop_loss_cfg.get('trailing_stop_pct', 1.0)}%")
        logger.info(f"  最大持仓时间: {stop_loss_cfg.get('max_hold_seconds', 600)}秒")
        logger.info(f"  追踪止盈起点: {profit_cfg.get('trailing_profit_start', 0.5)}%")
        
        # 步骤6: 使用优化后的阈值、权重和风险配置进行状态机回测
        logger.info("\n[步骤6] 使用优化参数进行状态机回测...")
        backtest_results = self.backtester.backtest_all_with_state_machine_v3(
            valid_units, optimized_thresholds, optimized_weights, optimized_risk_config
        )
        
        # 汇总结果
        successful = [r for r in backtest_results if r['success'] and r['total_trades'] > 0]
        
        # 统计止损止盈
        total_stop_loss = sum(r.get('stop_loss_count', 0) for r in successful)
        total_take_profit = sum(r.get('take_profit_count', 0) for r in successful)
        
        summary = {
            'success': True,
            'mode': 'state_machine_v3',
            'total_units': len(self.units),
            'valid_units': len(valid_units),
            'ideal_points': total_points,
            'backtest_count': len(successful),
            'avg_return': np.mean([r['return_pct'] for r in successful]) if successful else 0,
            'avg_win_rate': np.mean([r['win_rate'] for r in successful]) if successful else 0,
            'total_trades': sum(r['total_trades'] for r in successful),
            'total_stop_loss': total_stop_loss,
            'total_take_profit': total_take_profit,
            'intervals': list(INTERVALS.keys()),
            'thresholds_score': self.threshold_optimizer.best_score,
            'weights_score': self.interval_weight_optimizer.best_score,
            'risk_score': risk_result.get('best_score', 0),
            'optimized_weights': optimized_weights,
            'risk_config': optimized_risk_config
        }
        
        logger.info("\n" + "=" * 60)
        logger.info("多区间状态机优化完成（含风险管理V3）")
        logger.info(f"有效单元: {summary['valid_units']}")
        logger.info(f"理想点数: {summary['ideal_points']}")
        logger.info(f"回测单元: {summary['backtest_count']}")
        logger.info(f"总交易数: {summary['total_trades']}")
        logger.info(f"止损次数: {summary['total_stop_loss']}")
        logger.info(f"止盈次数: {summary['total_take_profit']}")
        logger.info(f"平均收益: {summary['avg_return']:.2f}%")
        logger.info(f"平均胜率: {summary['avg_win_rate']*100:.1f}%")
        logger.info(f"阈值得分: {summary['thresholds_score']:.2f}")
        logger.info(f"权重得分: {summary['weights_score']:.2f}")
        logger.info(f"风险得分: {summary['risk_score']:.2f}")
        logger.info("=" * 60)
        
        return summary


# ============================================================
# 多标的轮动交易引擎（全仓模式）
# ============================================================

# 全仓模式风险配置
FULL_POSITION_RISK_CONFIG = {
    'stop_loss': {
        'fixed_stop_pct': 2.0,          # 全仓止损2%
        'trailing_stop_pct': 1.5,       # 追踪止损1.5%
        'max_hold_seconds': 300,        # 最大持仓5分钟（快进快出）
        'interval_stop_enabled': True,
    },
    'profit_maximize': {
        'trailing_profit_enabled': True,
        'trailing_profit_start': 1.0,   # 涨1%开始追踪
        'trailing_profit_ratio': 0.6,   # 止盈线提升比例
        'partial_sell_enabled': False,  # 禁用分批卖出 - 全仓操作
        'partial_sell_levels': [],
        'momentum_protection': True,
        'momentum_threshold': 0.002,
        'interval_confirm_sell': False,  # 快速响应，不需要多区间确认
    },
    'interval_stop_weights': {
        'T1': 0.40, 'T2': 0.35, 'T3': 0.15, 'T4': 0.10, 'T5': 0.0, 'T6': 0.0
    }
}


@dataclass
class SymbolStrength:
    """标的强度评分"""
    symbol: str
    timestamp: datetime
    price: float
    strength_score: float      # 综合强度分数
    momentum: float            # 动量
    acceleration: float        # 加速度
    volume_ratio: float        # 量比
    state: State               # 当前状态
    interval_states: Dict[str, State] = field(default_factory=dict)
    
    def __lt__(self, other):
        return self.strength_score < other.strength_score


class MultiSymbolRotationEngine:
    """
    多标的轮动交易引擎
    
    核心逻辑:
    1. 同时监控多个标的（50个左右）
    2. 实时评估每个标的的强度
    3. 全仓买入最强标的
    4. 卖出后立即评估，买入当前最强
    5. 交易时间结束全部清仓
    """
    
    def __init__(self, db_config: dict, thresholds: dict = None, 
                 weights: dict = None, risk_config: dict = None):
        self.db_config = db_config
        self.thresholds = thresholds or DEFAULT_THRESHOLDS
        self.weights = weights or {}
        self.risk_config = risk_config or FULL_POSITION_RISK_CONFIG
        
        # 每个标的一个状态机引擎
        self.engines: Dict[str, MultiIntervalEngine] = {}
        
        # 当前持仓
        self.current_position: Optional[Dict] = None  # {symbol, buy_time, buy_price, quantity}
        self.cash = 100000.0
        self.initial_cash = 100000.0
        
        # 交易记录
        self.trades: List[Dict] = []
        self.rotation_count = 0  # 轮动次数
        
        # 交易时间配置
        self.morning_start = datetime.strptime('09:30:00', '%H:%M:%S').time()
        self.morning_end = datetime.strptime('11:30:00', '%H:%M:%S').time()
        self.afternoon_start = datetime.strptime('13:00:00', '%H:%M:%S').time()
        self.afternoon_end = datetime.strptime('14:57:00', '%H:%M:%S').time()  # 提前3分钟清仓
        self.force_close_time = datetime.strptime('14:57:00', '%H:%M:%S').time()
        
        # 冷却时间（卖出后等待几秒再买）
        self.cooldown_seconds = 5
        self.last_sell_time: Optional[datetime] = None
    
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def initialize_symbols(self, symbols: List[str]):
        """初始化标的列表"""
        self.engines.clear()
        for symbol in symbols:
            self.engines[symbol] = MultiIntervalEngine(
                self.thresholds, self.weights, self.risk_config
            )
        logger.info(f"初始化 {len(symbols)} 个标的的状态机引擎")
    
    def is_trading_time(self, timestamp: datetime) -> bool:
        """判断是否在交易时间"""
        t = timestamp.time()
        return (self.morning_start <= t <= self.morning_end or 
                self.afternoon_start <= t <= self.afternoon_end)
    
    def should_force_close(self, timestamp: datetime) -> bool:
        """判断是否需要强制平仓"""
        return timestamp.time() >= self.force_close_time
    
    def update_symbol(self, symbol: str, timestamp: datetime, price: float, volume: float) -> SymbolStrength:
        """更新单个标的状态并返回强度评分"""
        if symbol not in self.engines:
            self.engines[symbol] = MultiIntervalEngine(
                self.thresholds, self.weights, self.risk_config
            )
        
        engine = self.engines[symbol]
        engine.update(timestamp, price, volume)
        
        # 计算强度分数
        strength = self._calculate_strength(symbol, engine, price)
        
        return strength
    
    def _calculate_strength(self, symbol: str, engine: MultiIntervalEngine, price: float) -> SymbolStrength:
        """计算标的强度"""
        states = engine.get_state_summary()
        weights = engine._get_dynamic_weights()
        
        # 获取各区间指标
        momentum = 0
        acceleration = 0
        volume_ratio = 0
        gain_pct = 0
        
        for name, sm in engine.state_machines.items():
            w = weights.get(name, 0)
            if sm.metrics:
                momentum += sm.metrics.momentum * w
                acceleration += sm.metrics.acceleration * w
                volume_ratio += sm.metrics.volume_ratio * w
                gain_pct += sm.metrics.gain_pct * w
        
        # 状态分数
        state_score = 0
        for name, state_name in states.items():
            w = weights.get(name, 0)
            state = State[state_name]
            if state == State.PUMP:
                state_score += 1.0 * w
            elif state == State.ALERT:
                state_score += 0.6 * w
            elif state == State.HOLD:
                state_score += 0.4 * w
            elif state == State.WATCH:
                state_score += 0.1 * w
        
        # 综合强度分数 (0-100)
        strength_score = (
            gain_pct * 20 +           # 涨幅贡献
            momentum * 5000 +         # 动量贡献
            acceleration * 10000 +    # 加速度贡献
            (volume_ratio - 1) * 10 + # 量比贡献
            state_score * 30          # 状态贡献
        )
        
        # 当前整体状态（取权重最大的区间状态）
        max_weight_interval = max(weights.keys(), key=lambda k: weights[k])
        current_state = State[states[max_weight_interval]]
        
        return SymbolStrength(
            symbol=symbol,
            timestamp=engine.current_timestamp,
            price=price,
            strength_score=strength_score,
            momentum=momentum,
            acceleration=acceleration,
            volume_ratio=volume_ratio,
            state=current_state,
            interval_states={k: State[v] for k, v in states.items()}
        )
    
    def select_best_symbol(self, strengths: List[SymbolStrength]) -> Optional[SymbolStrength]:
        """选择最强标的"""
        # 过滤掉不在起爆或预警状态的标的
        candidates = [
            s for s in strengths 
            if s.state in [State.PUMP, State.ALERT] and s.strength_score > 0
        ]
        
        if not candidates:
            return None
        
        # 返回强度最高的
        return max(candidates, key=lambda x: x.strength_score)
    
    def check_sell_signal(self, symbol: str, price: float, timestamp: datetime) -> Tuple[bool, str]:
        """检查卖出信号"""
        if symbol not in self.engines:
            return False, ''
        
        engine = self.engines[symbol]
        
        # 强制平仓时间
        if self.should_force_close(timestamp):
            return True, '收盘强制平仓'
        
        # 检查风险管理信号
        if engine.position:
            states = {name: sm.state for name, sm in engine.state_machines.items()}
            
            # 止损检查
            should_stop, reason, _ = engine.risk_manager.check_stop_loss(
                engine.position, price, timestamp, states
            )
            if should_stop:
                return True, reason
            
            # 止盈检查
            should_profit, reason, _ = engine.risk_manager.check_profit_take(
                engine.position, price, timestamp, states, engine.current_momentum
            )
            if should_profit:
                return True, reason
            
            # 状态机卖出信号
            sell_score = engine._calculate_sell_score(states, engine._get_dynamic_weights())
            if sell_score >= engine.sell_score_threshold:
                return True, f'状态机卖出(得分{sell_score:.2f})'
        
        return False, ''
    
    def execute_buy(self, symbol: str, price: float, timestamp: datetime):
        """执行全仓买入"""
        if self.current_position is not None:
            logger.warning(f"已有持仓 {self.current_position['symbol']}，无法买入 {symbol}")
            return
        
        # 全仓买入
        quantity = self.cash / price
        
        self.current_position = {
            'symbol': symbol,
            'buy_time': timestamp,
            'buy_price': price,
            'quantity': quantity,
            'peak_price': price
        }
        
        # 同步到引擎
        if symbol in self.engines:
            self.engines[symbol].execute_buy(timestamp, price)
        
        logger.info(f"[买入] {symbol} @ {price:.2f}, 数量: {quantity:.2f}, 时间: {timestamp}")
    
    def execute_sell(self, price: float, timestamp: datetime, reason: str) -> Dict:
        """执行全仓卖出"""
        if self.current_position is None:
            return None
        
        symbol = self.current_position['symbol']
        buy_price = self.current_position['buy_price']
        quantity = self.current_position['quantity']
        
        # 计算收益
        ret = (price - buy_price) / buy_price
        ret -= 0.0003 * 2  # 双向手续费
        
        # 更新现金
        self.cash = quantity * price * (1 - 0.0003)
        
        trade = {
            'symbol': symbol,
            'buy_time': str(self.current_position['buy_time']),
            'sell_time': str(timestamp),
            'buy_price': buy_price,
            'sell_price': price,
            'quantity': quantity,
            'return_pct': ret * 100,
            'is_win': ret > 0,
            'reason': reason,
            'rotation': self.rotation_count
        }
        
        self.trades.append(trade)
        
        # 同步到引擎
        if symbol in self.engines:
            self.engines[symbol].execute_sell(timestamp, price, 1.0, reason)
        
        self.current_position = None
        self.last_sell_time = timestamp
        self.rotation_count += 1
        
        logger.info(f"[卖出] {symbol} @ {price:.2f}, 收益: {ret*100:.2f}%, 原因: {reason}")
        
        return trade
    
    def can_buy_after_cooldown(self, timestamp: datetime) -> bool:
        """检查冷却时间是否已过"""
        if self.last_sell_time is None:
            return True
        
        elapsed = (timestamp - self.last_sell_time).total_seconds()
        return elapsed >= self.cooldown_seconds
    
    def run_rotation_step(self, timestamp: datetime, market_data: Dict[str, Dict]) -> Optional[Dict]:
        """
        执行一步轮动逻辑
        
        market_data: {symbol: {'price': float, 'volume': float}}
        返回: 交易记录（如果发生交易）
        """
        if not self.is_trading_time(timestamp):
            return None
        
        # 更新所有标的状态
        strengths = []
        for symbol, data in market_data.items():
            strength = self.update_symbol(symbol, timestamp, data['price'], data['volume'])
            strengths.append(strength)
            
            # 更新持仓峰值
            if self.current_position and self.current_position['symbol'] == symbol:
                if data['price'] > self.current_position['peak_price']:
                    self.current_position['peak_price'] = data['price']
        
        trade_result = None
        
        # 如果有持仓，检查卖出
        if self.current_position:
            symbol = self.current_position['symbol']
            price = market_data.get(symbol, {}).get('price', 0)
            
            if price > 0:
                should_sell, reason = self.check_sell_signal(symbol, price, timestamp)
                
                if should_sell:
                    trade_result = self.execute_sell(price, timestamp, reason)
        
        # 如果没有持仓，选择最强标的买入
        if self.current_position is None and self.can_buy_after_cooldown(timestamp):
            best = self.select_best_symbol(strengths)
            
            if best and best.strength_score > 30:  # 最低强度阈值
                price = market_data.get(best.symbol, {}).get('price', 0)
                if price > 0:
                    self.execute_buy(best.symbol, price, timestamp)
        
        return trade_result
    
    def get_summary(self) -> Dict:
        """获取交易统计摘要"""
        if not self.trades:
            return {
                'total_trades': 0,
                'win_rate': 0,
                'total_return_pct': 0,
                'rotation_count': self.rotation_count
            }
        
        wins = sum(1 for t in self.trades if t['is_win'])
        total_return = (self.cash - self.initial_cash) / self.initial_cash * 100
        
        return {
            'total_trades': len(self.trades),
            'win_rate': wins / len(self.trades),
            'total_return_pct': total_return,
            'final_cash': self.cash,
            'rotation_count': self.rotation_count,
            'avg_return_per_trade': np.mean([t['return_pct'] for t in self.trades]),
            'max_win': max(t['return_pct'] for t in self.trades),
            'max_loss': min(t['return_pct'] for t in self.trades)
        }
    
    def reset(self):
        """重置引擎"""
        for engine in self.engines.values():
            engine.reset()
        self.current_position = None
        self.cash = self.initial_cash
        self.trades.clear()
        self.rotation_count = 0
        self.last_sell_time = None


class RotationBacktester:
    """轮动策略回测器"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        self.commission_rate = 0.0003
    
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def get_available_symbols(self, date: str) -> List[str]:
        """获取指定日期有数据的标的"""
        conn = self._get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute('''
                    SELECT DISTINCT level2_symbol 
                    FROM market_data 
                    WHERE level1_date = %s 
                      AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                    GROUP BY level2_symbol
                    HAVING COUNT(*) > 1000
                ''', (date,))
                return [row[0] for row in cur.fetchall()]
        finally:
            conn.close()
    
    def backtest_date(self, date: str, thresholds: Dict = None, 
                     weights: Dict = None, max_symbols: int = 50) -> Dict:
        """回测指定日期的轮动策略"""
        logger.info(f"回测日期: {date}")
        
        # 获取当日标的
        symbols = self.get_available_symbols(date)[:max_symbols]
        
        if len(symbols) < 2:
            return {'success': False, 'message': '标的数量不足'}
        
        logger.info(f"找到 {len(symbols)} 个标的")
        
        # 初始化轮动引擎
        engine = MultiSymbolRotationEngine(
            self.db_config, thresholds, weights, FULL_POSITION_RISK_CONFIG
        )
        engine.initialize_symbols(symbols)
        
        conn = self._get_connection()
        try:
            # 加载所有标的的行情数据
            all_data = {}
            for symbol in symbols:
                df = pd.read_sql('''
                    SELECT push_time, 
                           COALESCE(NULLIF(latest_price, 0), trade_price) as price,
                           COALESCE(volume, turnover, 0) as volume
                    FROM market_data
                    WHERE level2_symbol = %s AND level1_date = %s
                      AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                    ORDER BY push_time
                ''', conn, params=(symbol, date))
                
                if not df.empty:
                    df['push_time'] = pd.to_datetime(df['push_time'])
                    df = df.set_index('push_time').sort_index()
                    df = df.resample('5s').agg({'price': 'last', 'volume': 'sum'}).ffill().dropna()
                    all_data[symbol] = df
            
            if len(all_data) < 2:
                return {'success': False, 'message': '有效数据不足'}
            
            # 获取时间索引
            all_times = set()
            for df in all_data.values():
                all_times.update(df.index.tolist())
            all_times = sorted(all_times)
            
            # 按时间顺序执行轮动
            for ts in all_times:
                market_snapshot = {}
                for symbol, df in all_data.items():
                    if ts in df.index:
                        market_snapshot[symbol] = {
                            'price': df.loc[ts, 'price'],
                            'volume': df.loc[ts, 'volume']
                        }
                
                if market_snapshot:
                    engine.run_rotation_step(ts, market_snapshot)
            
            # 强制平仓
            if engine.current_position:
                symbol = engine.current_position['symbol']
                if symbol in all_data and len(all_data[symbol]) > 0:
                    last_price = all_data[symbol]['price'].iloc[-1]
                    last_time = all_data[symbol].index[-1]
                    engine.execute_sell(last_price, last_time, '回测结束平仓')
            
            summary = engine.get_summary()
            summary['success'] = True
            summary['date'] = date
            summary['symbols_count'] = len(symbols)
            summary['trades'] = engine.trades
            
            return summary
            
        finally:
            conn.close()
    
    def backtest_all_dates(self, thresholds: Dict = None, weights: Dict = None) -> List[Dict]:
        """回测所有可用日期"""
        conn = self._get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute('''
                    SELECT DISTINCT level1_date 
                    FROM market_data 
                    ORDER BY level1_date
                ''')
                dates = [str(row[0]) for row in cur.fetchall()]
        finally:
            conn.close()
        
        results = []
        for date in dates:
            result = self.backtest_date(date, thresholds, weights)
            results.append(result)
            
            if result.get('success'):
                logger.info(f"{date}: 交易{result['total_trades']}次, "
                          f"收益{result['total_return_pct']:.2f}%, "
                          f"胜率{result['win_rate']*100:.1f}%")
        
        # 保存报告
        self._save_rotation_report(results)
        
        return results
    
    def _save_rotation_report(self, results: List[Dict]):
        """保存轮动回测报告"""
        report_file = Path(__file__).parent.parent.parent.parent / 'factor_configs' / 'rotation_backtest_report.csv'
        
        with open(report_file, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.writer(f)
            writer.writerow([
                '日期', '标的数', '交易数', '轮动次数', '胜率%', '收益率%', 
                '最终资金', '单笔最大盈利%', '单笔最大亏损%', '平均收益%'
            ])
            
            for r in results:
                if r.get('success'):
                    writer.writerow([
                        r.get('date', ''),
                        r.get('symbols_count', 0),
                        r.get('total_trades', 0),
                        r.get('rotation_count', 0),
                        f"{r.get('win_rate', 0)*100:.1f}",
                        f"{r.get('total_return_pct', 0):.2f}",
                        f"{r.get('final_cash', 100000):.2f}",
                        f"{r.get('max_win', 0):.2f}",
                        f"{r.get('max_loss', 0):.2f}",
                        f"{r.get('avg_return_per_trade', 0):.2f}"
                    ])
        
        logger.info(f"保存轮动回测报告到 {report_file}")


class RealtimeTradingSimulator:
    """
    实时交易模拟器
    
    - 交易时间自动运行
    - 非交易时间执行回测
    """
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        self.rotation_engine: Optional[MultiSymbolRotationEngine] = None
        self.is_running = False
        self.mode = 'backtest'  # 'backtest' or 'realtime'
        
        # 加载优化后的配置
        self.thresholds = self._load_thresholds()
        self.weights = self._load_weights()
        
        # 交易时间判断
        self.morning_start = datetime.strptime('09:30:00', '%H:%M:%S').time()
        self.morning_end = datetime.strptime('11:30:00', '%H:%M:%S').time()
        self.afternoon_start = datetime.strptime('13:00:00', '%H:%M:%S').time()
        self.afternoon_end = datetime.strptime('15:00:00', '%H:%M:%S').time()
    
    def _load_thresholds(self) -> Dict:
        """加载优化后的阈值"""
        filepath = THRESHOLDS_FILE
        if filepath.exists():
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    return data.get('thresholds', DEFAULT_THRESHOLDS)
            except:
                pass
        return DEFAULT_THRESHOLDS
    
    def _load_weights(self) -> Dict:
        """加载优化后的权重"""
        filepath = INTERVAL_WEIGHTS_FILE
        if filepath.exists():
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    return data.get('weights', {})
            except:
                pass
        return {}
    
    def is_trading_time(self) -> bool:
        """判断当前是否为交易时间"""
        now = datetime.now().time()
        weekday = datetime.now().weekday()
        
        # 周末不交易
        if weekday >= 5:
            return False
        
        return (self.morning_start <= now <= self.morning_end or 
                self.afternoon_start <= now <= self.afternoon_end)
    
    def get_mode(self) -> str:
        """获取当前应运行的模式"""
        return 'realtime' if self.is_trading_time() else 'backtest'
    
    def initialize(self, symbols: List[str]):
        """初始化模拟器"""
        self.rotation_engine = MultiSymbolRotationEngine(
            self.db_config, self.thresholds, self.weights, FULL_POSITION_RISK_CONFIG
        )
        self.rotation_engine.initialize_symbols(symbols)
        logger.info(f"实时交易模拟器初始化完成, 监控 {len(symbols)} 个标的")
    
    def process_realtime_data(self, market_data: Dict[str, Dict]) -> Dict:
        """
        处理实时数据
        market_data: {symbol: {'price': float, 'volume': float, 'timestamp': datetime}}
        """
        if self.rotation_engine is None:
            return {'error': '模拟器未初始化'}
        
        # 获取统一时间戳
        timestamps = [d.get('timestamp') for d in market_data.values() if 'timestamp' in d]
        timestamp = max(timestamps) if timestamps else datetime.now()
        
        # 执行轮动步骤
        trade = self.rotation_engine.run_rotation_step(timestamp, market_data)
        
        # 返回状态
        return {
            'timestamp': str(timestamp),
            'position': self.rotation_engine.current_position,
            'cash': self.rotation_engine.cash,
            'trade': trade,
            'rotation_count': self.rotation_engine.rotation_count,
            'total_trades': len(self.rotation_engine.trades)
        }
    
    def run_backtest(self, date: str = None) -> Dict:
        """运行回测"""
        backtester = RotationBacktester(self.db_config)
        
        if date:
            return backtester.backtest_date(date, self.thresholds, self.weights)
        else:
            results = backtester.backtest_all_dates(self.thresholds, self.weights)
            return {
                'total_dates': len(results),
                'successful_dates': sum(1 for r in results if r.get('success')),
                'avg_return': np.mean([r.get('total_return_pct', 0) for r in results if r.get('success')]),
                'results': results
            }
    
    def get_status(self) -> Dict:
        """获取当前状态"""
        return {
            'mode': self.get_mode(),
            'is_running': self.is_running,
            'is_trading_time': self.is_trading_time(),
            'position': self.rotation_engine.current_position if self.rotation_engine else None,
            'cash': self.rotation_engine.cash if self.rotation_engine else 100000,
            'trades_count': len(self.rotation_engine.trades) if self.rotation_engine else 0
        }


# 命令行入口
if __name__ == '__main__':
    import yaml
    import argparse
    
    parser = argparse.ArgumentParser(description='逆向因子调优管道')
    parser.add_argument('--mode', choices=['factor', 'state_machine'], default='state_machine',
                       help='运行模式: factor(因子权重优化) 或 state_machine(多区间状态机)')
    args = parser.parse_args()
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # 加载配置
    config_path = Path(__file__).parent.parent / 'configs' / 'module6_config.yaml'
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    db_config = config.get('database', {})
    
    # 运行管道
    pipeline = ReverseOptimizationPipeline(db_config)
    
    if args.mode == 'state_machine':
        result = pipeline.run_with_state_machine()
    else:
        result = pipeline.run(skip_factor_compute=True)
    
    print("\n结果:")
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))

