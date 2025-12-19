#!/usr/bin/env python
# coding: utf-8
"""
自动标签生成器
基于规则生成拉升启动/持续/结束标签
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, date
from typing import List, Tuple, Dict, Optional
import logging

logger = logging.getLogger(__name__)


class LabelGenerator:
    """
    自动标签生成器
    
    标签定义：
    0 = 平稳
    1 = 拉升（启动）
    2 = 结束
    """
    
    def __init__(self, db_manager, config: dict):
        """
        Args:
            db_manager: 数据库管理器
            config: 标签配置
        """
        self.db = db_manager
        self.surge_threshold = config.get('surge_threshold', 0.005)  # 0.5%
        self.volume_surge_ratio = config.get('volume_surge_ratio', 2.0)  # 2倍
        self.end_retreat_threshold = config.get('end_retreat_threshold', 0.003)  # 0.3%
        self.lookforward_window = config.get('lookforward_window', 60)  # 60秒
        self.big_order_threshold = config.get('big_order_threshold', 0.3)
        self.exhaustion_threshold = config.get('exhaustion_threshold', 3)
        
        logger.info(f"初始化标签生成器:")
        logger.info(f"  拉升阈值: {self.surge_threshold*100}%")
        logger.info(f"  量能突增: {self.volume_surge_ratio}倍")
        logger.info(f"  结束回落: {self.end_retreat_threshold*100}%")
        logger.info(f"  前瞻窗口: {self.lookforward_window}秒")
    
    def generate_labels(
        self,
        symbol: str,
        timestamps: List[datetime]
    ) -> np.ndarray:
        """
        为每个时间点生成标签
        
        Args:
            symbol: 标的代码
            timestamps: 时间戳列表
        
        Returns:
            labels: [num_samples] 标签数组
        """
        logger.info(f"生成标签: {symbol}, {len(timestamps)} 个时间点")
        
        labels = []
        
        for i, ts in enumerate(timestamps):
            label = self._generate_single_label(symbol, ts)
            labels.append(label)
            
            if (i + 1) % 1000 == 0:
                logger.info(f"  已处理: {i+1}/{len(timestamps)}")
        
        labels = np.array(labels)
        
        # 统计标签分布
        unique, counts = np.unique(labels, return_counts=True)
        distribution = dict(zip(unique, counts))
        
        logger.info(f"✓ 标签生成完成:")
        logger.info(f"  平稳(0): {distribution.get(0, 0)} ({distribution.get(0, 0)/len(labels)*100:.1f}%)")
        logger.info(f"  拉升(1): {distribution.get(1, 0)} ({distribution.get(1, 0)/len(labels)*100:.1f}%)")
        logger.info(f"  结束(2): {distribution.get(2, 0)} ({distribution.get(2, 0)/len(labels)*100:.1f}%)")
        
        return labels
    
    def _generate_single_label(self, symbol: str, timestamp: datetime) -> int:
        """
        为单个时间点生成标签
        
        Returns:
            0 = 平稳, 1 = 拉升, 2 = 结束
        """
        # 获取未来窗口数据
        future_data = self._get_future_window(symbol, timestamp)
        
        if future_data.empty:
            return 0  # 无数据，默认平稳
        
        # 获取历史平均量能
        avg_volume = self._get_avg_volume(symbol, timestamp)
        
        # 计算未来窗口内的价格和量能变化
        current_price = future_data.iloc[0]['price']
        max_price = future_data['price'].max()
        end_price = future_data.iloc[-1]['price']
        current_volume = future_data['volume'].sum()
        
        # 判断逻辑
        
        # 1. 检查拉升启动信号
        if self._check_surge_condition(
            current_price, max_price, current_volume, avg_volume
        ):
            return 1  # 拉升
        
        # 2. 检查结束信号
        if self._check_end_condition(
            max_price, end_price, symbol, timestamp
        ):
            return 2  # 结束
        
        # 3. 默认平稳
        return 0
    
    def _check_surge_condition(
        self,
        current_price: float,
        max_price: float,
        current_volume: float,
        avg_volume: float
    ) -> bool:
        """
        检查拉升启动条件
        
        条件：
        1. 涨幅 > surge_threshold
        2. 量能 > avg_volume * volume_surge_ratio
        """
        if current_price == 0 or avg_volume == 0:
            return False
        
        # 涨幅
        price_change = (max_price - current_price) / current_price
        
        # 量能比
        volume_ratio = current_volume / avg_volume
        
        # 判断
        surge_detected = (
            price_change > self.surge_threshold and
            volume_ratio > self.volume_surge_ratio
        )
        
        return surge_detected
    
    def _check_end_condition(
        self,
        max_price: float,
        end_price: float,
        symbol: str,
        timestamp: datetime
    ) -> bool:
        """
        检查拉升结束条件
        
        条件：
        1. 从高点回落 > end_retreat_threshold
        或
        2. ExhaustionCounter >= exhaustion_threshold （如果有该因子数据）
        """
        if max_price == 0:
            return False
        
        # 条件1：价格回落
        retreat = (max_price - end_price) / max_price
        
        if retreat > self.end_retreat_threshold:
            return True
        
        # 条件2：衰竭计数（可选，需要因子数据）
        try:
            exhaustion = self._get_factor_value(
                symbol, timestamp, 'ExhaustionCounter'
            )
            if exhaustion is not None and exhaustion >= self.exhaustion_threshold:
                return True
        except Exception as e:
            # 如果无法获取因子值，跳过这个条件
            pass
        
        return False
    
    def _get_future_window(
        self,
        symbol: str,
        timestamp: datetime
    ) -> pd.DataFrame:
        """
        获取未来窗口的行情数据
        
        Args:
            symbol: 标的代码
            timestamp: 当前时间点
        
        Returns:
            DataFrame: 未来窗口数据（包含price, volume）
        """
        end_time = timestamp + timedelta(seconds=self.lookforward_window)
        
        # 读取L1数据
        df = self.db.get_raw_market_data(symbol, timestamp, end_time, level='L1')
        
        return df
    
    def _get_avg_volume(
        self,
        symbol: str,
        timestamp: datetime,
        lookback_sec: int = 300
    ) -> float:
        """
        获取历史平均量能（过去5分钟）
        
        Returns:
            float: 平均量能
        """
        start_time = timestamp - timedelta(seconds=lookback_sec)
        
        # 读取L1数据
        df = self.db.get_raw_market_data(symbol, start_time, timestamp, level='L1')
        
        if df.empty:
            return 1.0  # 默认值，避免除零
        
        avg_vol = df['volume'].mean()
        
        return avg_vol if avg_vol > 0 else 1.0
    
    def _get_factor_value(
        self,
        symbol: str,
        timestamp: datetime,
        factor_name: str
    ) -> float:
        """
        获取指定因子在某时间点的值
        
        Returns:
            float or None
        """
        conn = self.db.get_connection()
        if not conn:
            return None
        
        try:
            cursor = conn.cursor()
            
            query = """
                SELECT factor_value
                FROM factor_values
                WHERE symbol = %s
                  AND factor_name = %s
                  AND timestamp <= %s
                ORDER BY timestamp DESC
                LIMIT 1
            """
            
            cursor.execute(query, (symbol, factor_name, timestamp))
            row = cursor.fetchone()
            
            if row:
                return float(row[0])
            else:
                return None
                
        except Exception as e:
            logger.debug(f"获取因子值失败: {e}")
            return None
    
    def get_label_distribution(self, labels: np.ndarray) -> Dict[str, int]:
        """
        统计标签分布
        
        Returns:
            dict: {label_name: count}
        """
        unique, counts = np.unique(labels, return_counts=True)
        distribution = dict(zip(unique, counts))
        
        label_names = {0: 'stable', 1: 'surge', 2: 'end', -1: 'invalid'}
        
        result = {}
        for label_id, count in distribution.items():
            label_name = label_names.get(label_id, f'unknown_{label_id}')
            result[label_name] = int(count)
        
        return result
    
    def generate_labels_by_day_segments(
        self,
        symbol: str,
        trade_date: date,
        timestamps: List[datetime],
        segment_info: List[Dict]
    ) -> Tuple[np.ndarray, Dict]:
        """
        为某天的有效片段生成标签
        
        关键特性：
        - 前瞻窗口限制在同一数据段内
        - 片段末尾样本如前瞻窗口不足，标记为-1（不参与训练）
        - 每天的标签独立生成
        
        Args:
            symbol: 标的代码
            trade_date: 交易日期
            timestamps: 所有样本的时间戳
            segment_info: 每个样本所属的片段信息
        
        Returns:
            labels: [num_samples] 标签数组（-1表示无效）
            statistics: 标签统计信息
        """
        logger.info(f"生成日级标签: {symbol} {trade_date}, {len(timestamps)} 个时间点")
        
        if len(timestamps) != len(segment_info):
            raise ValueError("timestamps和segment_info长度不匹配")
        
        labels = []
        
        for i, (ts, seg) in enumerate(zip(timestamps, segment_info)):
            # 检查前瞻窗口是否在片段内
            forward_end = ts + timedelta(seconds=self.lookforward_window)
            segment_end = seg['end']
            
            if forward_end > segment_end:
                # 前瞻窗口超出片段边界，标记为无效
                labels.append(-1)
                logger.debug(f"  样本{i}: 前瞻窗口超出片段，标记为无效")
                continue
            
            # 在片段内生成标签
            label = self._generate_single_label_within_segment(
                symbol, ts, seg
            )
            labels.append(label)
        
        labels = np.array(labels)
        
        # 统计标签分布（不包括-1）
        valid_labels = labels[labels != -1]
        
        unique, counts = np.unique(valid_labels, return_counts=True)
        distribution = dict(zip(unique, counts))
        
        logger.info(f"✓ 标签生成完成:")
        logger.info(f"  有效样本: {len(valid_labels)} / {len(labels)}")
        logger.info(f"  平稳(0): {distribution.get(0, 0)}")
        logger.info(f"  拉升(1): {distribution.get(1, 0)}")
        logger.info(f"  结束(2): {distribution.get(2, 0)}")
        
        statistics = {
            'total_samples': len(labels),
            'valid_samples': len(valid_labels),
            'invalid_samples': int((labels == -1).sum()),
            'distribution': distribution
        }
        
        return labels, statistics
    
    def _generate_single_label_within_segment(
        self,
        symbol: str,
        timestamp: datetime,
        segment: Dict
    ) -> int:
        """
        在片段内为单个时间点生成标签
        
        确保前瞻窗口不超过片段边界
        
        Args:
            segment: {'start': datetime, 'end': datetime, 'duration': int}
        
        Returns:
            0 = 平稳, 1 = 拉升, 2 = 结束
        """
        # 获取未来窗口数据（限制在片段内）
        future_end = min(
            timestamp + timedelta(seconds=self.lookforward_window),
            segment['end']
        )
        
        future_data = self._get_future_window_limited(
            symbol, timestamp, future_end
        )
        
        if future_data.empty:
            return 0  # 无数据，默认平稳
        
        # 获取历史平均量能
        avg_volume = self._get_avg_volume(symbol, timestamp)
        
        # 计算未来窗口内的价格和量能变化
        current_price = future_data.iloc[0]['price']
        max_price = future_data['price'].max()
        end_price = future_data.iloc[-1]['price']
        current_volume = future_data['volume'].sum()
        
        # 判断逻辑
        
        # 1. 检查拉升启动信号
        if self._check_surge_condition(
            current_price, max_price, current_volume, avg_volume
        ):
            return 1  # 拉升
        
        # 2. 检查结束信号
        if self._check_end_condition(
            max_price, end_price, symbol, timestamp
        ):
            return 2  # 结束
        
        # 3. 默认平稳
        return 0
    
    def _get_future_window_limited(
        self,
        symbol: str,
        start_time: datetime,
        end_time: datetime
    ) -> pd.DataFrame:
        """
        获取限定范围内的未来窗口数据
        
        与_get_future_window的区别：可以指定自定义的end_time
        """
        # 读取L1数据
        df = self.db.get_raw_market_data(symbol, start_time, end_time, level='L1')
        
        return df
    
    def generate_daily_label_simple(
        self,
        symbol: str,
        trade_date: date
    ) -> int:
        """
        简单的日级标签生成（用于方案B）
        
        根据当天整体表现生成标签：
        - 1: 当天出现明显拉升（最高涨幅>1%且量能放大）
        - 0: 平稳
        
        Returns:
            int: 标签 (0或1)
        """
        logger.info(f"生成简单日级标签: {symbol} {trade_date}")
        
        # 获取当天开盘价和最高价
        open_price, high_price = self._get_daily_prices(symbol, trade_date)
        
        if open_price is None or high_price is None:
            return 0
        
        # 计算涨幅
        intraday_return = (high_price - open_price) / open_price
        
        # 判断
        if intraday_return > 0.01:  # 1%
            # TODO: 可以加入量能判断
            return 1
        else:
            return 0
    
    def _get_daily_prices(
        self,
        symbol: str,
        trade_date: date
    ) -> Tuple[Optional[float], Optional[float]]:
        """
        获取当天的开盘价和最高价
        
        Returns:
            (open_price, high_price)
        """
        from datetime import time
        
        start_time = datetime.combine(trade_date, time(9, 30))
        end_time = datetime.combine(trade_date, time(15, 0))
        
        df = self.db.get_raw_market_data(symbol, start_time, end_time, level='L1')
        
        if df.empty:
            return None, None
        
        open_price = df.iloc[0]['price']
        high_price = df['price'].max()
        
        return open_price, high_price

