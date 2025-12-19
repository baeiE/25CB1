#!/usr/bin/env python
# coding: utf-8
"""
日级特征聚合器（方案B）
将一天的分时因子聚合为日级特征向量，用于XGBoost模型
"""
import pandas as pd
import numpy as np
from datetime import datetime, date, time, timedelta
from typing import Dict, List, Optional
import logging

logger = logging.getLogger(__name__)


class DailyFeatureAggregator:
    """
    日级特征聚合器
    
    将分时因子数据聚合为日级特征向量
    特征设计：
    - 18个因子 × 6类统计 = 108维基础特征
    - 时段特征：开盘30分钟、上午、下午、尾盘
    - 数据质量特征
    """
    
    def __init__(self, db_manager, factor_names: List[str]):
        """
        Args:
            db_manager: 数据库管理器
            factor_names: 因子名称列表（18个核心因子）
        """
        self.db = db_manager
        self.factor_names = factor_names
        
        # 时段划分（北京时间）
        self.morning_start = time(9, 30)
        self.morning_end = time(10, 0)   # 开盘30分钟
        self.am_end = time(11, 30)        # 上午收盘
        self.pm_start = time(13, 0)       # 下午开盘
        self.pm_end = time(14, 30)        # 尾盘前
        self.close_time = time(15, 0)     # 收盘
        
        logger.info(f"日级特征聚合器初始化: {len(factor_names)} 个因子")
    
    def aggregate_daily_features(
        self,
        symbol: str,
        trade_date: date
    ) -> Dict[str, float]:
        """
        聚合一天的因子为单个特征向量
        
        Args:
            symbol: 标的代码
            trade_date: 交易日期
        
        Returns:
            Dict[str, float]: 特征字典
                - 基础统计特征：每个因子的均值、最大、最小、标准差、75分位、趋势
                - 时段特征：开盘30分钟、上午、下午、尾盘的均值
                - 数据质量特征：完整度、有效片段数
        """
        logger.info(f"聚合日级特征: {symbol} {trade_date}")
        
        # 1. 查询当天所有因子数据
        df = self._get_daily_factor_data(symbol, trade_date)
        
        if df.empty:
            logger.warning(f"  {symbol} {trade_date}: 无因子数据")
            return self._empty_features()
        
        logger.info(f"  原始数据: {len(df)} 条记录")
        
        # 2. 构建特征字典
        features = {}
        
        # 2.1 基础统计特征
        basic_stats = self._calculate_basic_statistics(df)
        features.update(basic_stats)
        
        # 2.2 时段特征
        time_features = self._calculate_time_period_features(df, trade_date)
        features.update(time_features)
        
        # 2.3 趋势特征
        trend_features = self._calculate_trend_features(df)
        features.update(trend_features)
        
        # 2.4 数据质量特征
        quality_features = self._calculate_quality_features(symbol, trade_date, df)
        features.update(quality_features)
        
        logger.info(f"✓ 特征聚合完成: {len(features)} 维")
        
        return features
    
    def aggregate_batch(
        self,
        symbols: List[str],
        start_date: date,
        end_date: date
    ) -> pd.DataFrame:
        """
        批量聚合多个标的多天的特征
        
        Returns:
            DataFrame: 每行一个交易日，列为特征
        """
        all_features = []
        
        current_date = start_date
        while current_date <= end_date:
            # 跳过周末
            if current_date.weekday() < 5:
                for symbol in symbols:
                    try:
                        features = self.aggregate_daily_features(symbol, current_date)
                        
                        # 添加元信息
                        features['symbol'] = symbol
                        features['trade_date'] = current_date
                        
                        all_features.append(features)
                    
                    except Exception as e:
                        logger.error(f"聚合失败 {symbol} {current_date}: {e}")
                        continue
            
            current_date += timedelta(days=1)
        
        df = pd.DataFrame(all_features)
        
        logger.info(f"✓ 批量聚合完成: {len(df)} 个交易日")
        
        return df
    
    def _calculate_basic_statistics(self, df: pd.DataFrame) -> Dict[str, float]:
        """
        计算基础统计特征
        
        对每个因子计算：均值、最大、最小、标准差、75分位
        """
        features = {}
        
        # 转为宽表格式
        pivot = df.pivot_table(
            index='timestamp',
            columns='factor_name',
            values='factor_value',
            aggfunc='first'
        )
        
        for factor in self.factor_names:
            if factor not in pivot.columns:
                # 因子缺失，填充0
                features[f'{factor}_mean'] = 0.0
                features[f'{factor}_max'] = 0.0
                features[f'{factor}_min'] = 0.0
                features[f'{factor}_std'] = 0.0
                features[f'{factor}_p75'] = 0.0
                continue
            
            values = pivot[factor].dropna()
            
            if len(values) == 0:
                features[f'{factor}_mean'] = 0.0
                features[f'{factor}_max'] = 0.0
                features[f'{factor}_min'] = 0.0
                features[f'{factor}_std'] = 0.0
                features[f'{factor}_p75'] = 0.0
            else:
                features[f'{factor}_mean'] = float(values.mean())
                features[f'{factor}_max'] = float(values.max())
                features[f'{factor}_min'] = float(values.min())
                features[f'{factor}_std'] = float(values.std())
                features[f'{factor}_p75'] = float(values.quantile(0.75))
        
        return features
    
    def _calculate_time_period_features(
        self,
        df: pd.DataFrame,
        trade_date: date
    ) -> Dict[str, float]:
        """
        计算时段特征
        
        分别统计：开盘30分钟、上午、下午、尾盘的均值
        """
        features = {}
        
        # 定义时段
        morning_start_dt = datetime.combine(trade_date, self.morning_start)
        morning_end_dt = datetime.combine(trade_date, self.morning_end)
        am_end_dt = datetime.combine(trade_date, self.am_end)
        pm_start_dt = datetime.combine(trade_date, self.pm_start)
        pm_end_dt = datetime.combine(trade_date, self.pm_end)
        close_dt = datetime.combine(trade_date, self.close_time)
        
        # 分段
        morning_df = df[(df['timestamp'] >= morning_start_dt) & (df['timestamp'] < morning_end_dt)]
        am_df = df[(df['timestamp'] >= morning_end_dt) & (df['timestamp'] < am_end_dt)]
        pm_df = df[(df['timestamp'] >= pm_start_dt) & (df['timestamp'] < pm_end_dt)]
        closing_df = df[(df['timestamp'] >= pm_end_dt) & (df['timestamp'] <= close_dt)]
        
        # 对每个因子计算时段均值
        for factor in self.factor_names:
            # 开盘30分钟
            morning_values = morning_df[morning_df['factor_name'] == factor]['factor_value']
            features[f'{factor}_morning_mean'] = float(morning_values.mean()) if len(morning_values) > 0 else 0.0
            
            # 上午
            am_values = am_df[am_df['factor_name'] == factor]['factor_value']
            features[f'{factor}_am_mean'] = float(am_values.mean()) if len(am_values) > 0 else 0.0
            
            # 下午
            pm_values = pm_df[pm_df['factor_name'] == factor]['factor_value']
            features[f'{factor}_pm_mean'] = float(pm_values.mean()) if len(pm_values) > 0 else 0.0
            
            # 尾盘
            closing_values = closing_df[closing_df['factor_name'] == factor]['factor_value']
            features[f'{factor}_closing_mean'] = float(closing_values.mean()) if len(closing_values) > 0 else 0.0
        
        return features
    
    def _calculate_trend_features(self, df: pd.DataFrame) -> Dict[str, float]:
        """
        计算趋势特征
        
        上午vs下午的变化
        """
        features = {}
        
        pivot = df.pivot_table(
            index='timestamp',
            columns='factor_name',
            values='factor_value',
            aggfunc='first'
        )
        
        if len(pivot) < 2:
            # 数据太少，无法计算趋势
            for factor in self.factor_names:
                features[f'{factor}_trend'] = 0.0
            return features
        
        # 分上下两半
        mid_idx = len(pivot) // 2
        first_half = pivot.iloc[:mid_idx]
        second_half = pivot.iloc[mid_idx:]
        
        for factor in self.factor_names:
            if factor not in pivot.columns:
                features[f'{factor}_trend'] = 0.0
                continue
            
            first_mean = first_half[factor].mean()
            second_mean = second_half[factor].mean()
            
            # 趋势 = 下半段 - 上半段
            if pd.notna(first_mean) and pd.notna(second_mean):
                features[f'{factor}_trend'] = float(second_mean - first_mean)
            else:
                features[f'{factor}_trend'] = 0.0
        
        return features
    
    def _calculate_quality_features(
        self,
        symbol: str,
        trade_date: date,
        df: pd.DataFrame
    ) -> Dict[str, float]:
        """
        计算数据质量特征
        """
        features = {}
        
        # 从数据库查询质量信息
        conn = self.db.get_connection()
        if conn:
            try:
                cursor = conn.cursor()
                
                query = """
                    SELECT data_completeness, valid_segments, total_ticks
                    FROM daily_trading_sessions
                    WHERE symbol = %s AND trade_date = %s
                """
                
                cursor.execute(query, (symbol, trade_date))
                row = cursor.fetchone()
                
                if row:
                    features['data_completeness'] = float(row[0])
                    features['valid_segments'] = int(row[1])
                    features['total_ticks'] = int(row[2])
                else:
                    # 未找到记录，使用默认值
                    features['data_completeness'] = 0.0
                    features['valid_segments'] = 0
                    features['total_ticks'] = len(df['timestamp'].unique())
            
            except Exception as e:
                logger.error(f"查询质量数据失败: {e}")
                features['data_completeness'] = 0.0
                features['valid_segments'] = 0
                features['total_ticks'] = 0
        else:
            features['data_completeness'] = 0.0
            features['valid_segments'] = 0
            features['total_ticks'] = 0
        
        # 星期几（0=周一）
        features['weekday'] = trade_date.weekday()
        
        return features
    
    def _get_daily_factor_data(self, symbol: str, trade_date: date) -> pd.DataFrame:
        """
        查询某天的所有因子数据
        
        Returns:
            DataFrame: columns = [timestamp, factor_name, factor_value]
        """
        start_time = datetime.combine(trade_date, self.morning_start)
        end_time = datetime.combine(trade_date, self.close_time)
        
        df = self.db.get_factor_data(
            symbol=symbol,
            start_time=start_time,
            end_time=end_time,
            factor_names=self.factor_names
        )
        
        return df
    
    def _empty_features(self) -> Dict[str, float]:
        """
        返回空特征字典（全0）
        """
        features = {}
        
        # 基础统计特征
        for factor in self.factor_names:
            features[f'{factor}_mean'] = 0.0
            features[f'{factor}_max'] = 0.0
            features[f'{factor}_min'] = 0.0
            features[f'{factor}_std'] = 0.0
            features[f'{factor}_p75'] = 0.0
            
            # 时段特征
            features[f'{factor}_morning_mean'] = 0.0
            features[f'{factor}_am_mean'] = 0.0
            features[f'{factor}_pm_mean'] = 0.0
            features[f'{factor}_closing_mean'] = 0.0
            
            # 趋势特征
            features[f'{factor}_trend'] = 0.0
        
        # 质量特征
        features['data_completeness'] = 0.0
        features['valid_segments'] = 0
        features['total_ticks'] = 0
        features['weekday'] = 0
        
        return features
    
    def get_feature_names(self) -> List[str]:
        """
        获取所有特征名称
        
        Returns:
            List[str]: 特征名称列表
        """
        features = self._empty_features()
        return list(features.keys())

