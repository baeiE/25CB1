#!/usr/bin/env python
# coding: utf-8
"""
特征构建器（重构版）
从数据库读取因子值并构建模型输入特征

重构说明：
- 因子本身已输出滚动Z-score，值域约[-3, +3]
- 移除默认的StandardScaler重复标准化
- 仅保留异常值处理和截断
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, date, time
from typing import Tuple, List, Optional, Dict
from sklearn.preprocessing import StandardScaler
import logging
import pickle

logger = logging.getLogger(__name__)


class FeatureBuilder:
    """
    特征构建器（重构版）
    将18个因子的时序数据转换为模型输入格式
    
    因子已经输出滚动Z-score，值域约[-3, +3]，
    默认不再进行额外的标准化处理
    """
    
    def __init__(self, db_manager, factor_names: List[str], seq_length: int = 30,
                 use_scaler: bool = False):
        """
        Args:
            db_manager: 数据库管理器
            factor_names: 因子名称列表（18个核心因子）
            seq_length: 序列长度（秒）
            use_scaler: 是否使用StandardScaler额外标准化（默认False）
        """
        self.db = db_manager
        self.factor_names = factor_names
        self.seq_length = seq_length
        self.use_scaler = use_scaler
        
        # 保留scaler以向后兼容
        self.scaler = StandardScaler()
        self.is_fitted = False
        
        # 截断范围（Z-score的合理范围）
        self.clip_range = (-5, 5)  # 允许5个标准差的范围
        
        logger.info(f"初始化特征构建器: {len(factor_names)} 个因子, 序列长度 {seq_length}秒, "
                   f"使用额外标准化: {use_scaler}")
    
    def build_features(
        self,
        symbol: str,
        start_time: datetime,
        end_time: datetime
    ) -> Tuple[np.ndarray, List[datetime]]:
        """
        构建模型输入特征（重构版）
        
        流程：
        1. 从factor_values表读取18个因子的时序数据
        2. 透视为宽表（timestamp × factors）
        3. 缺失值填充（ffill + 0）
        4. 异常值处理（截断到合理范围）
        5. 可选：额外的Z-score标准化
        6. 滑动窗口切分（[seq_length, num_factors]）
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
        
        Returns:
            features: [num_samples, seq_length, num_factors]
            timestamps: [num_samples] 每个样本对应的时间戳
        """
        logger.info(f"构建特征: {symbol}, {start_time} ~ {end_time}")
        
        # 1. 读取因子数据
        df = self.db.get_factor_data(symbol, start_time, end_time, self.factor_names)
        
        if df.empty:
            logger.warning(f"标的 {symbol} 无因子数据")
            return np.array([]), []
        
        # 2. 透视为宽表
        pivot = df.pivot(index='timestamp', columns='factor_name', values='factor_value')
        pivot = pivot.sort_index()
        
        logger.info(f"原始数据形状: {pivot.shape}")
        
        # 检查因子完整性
        missing_factors = set(self.factor_names) - set(pivot.columns)
        if missing_factors:
            logger.warning(f"缺失因子: {missing_factors}, 将用0填充")
            for factor in missing_factors:
                pivot[factor] = 0
        
        # 确保因子顺序一致
        pivot = pivot[self.factor_names]
        
        # 3. 缺失值填充
        pivot = pivot.ffill().fillna(0)
        
        # 4. 异常值处理（截断到合理范围）
        pivot = pivot.replace([np.inf, -np.inf], np.nan)
        pivot = pivot.fillna(0)
        pivot = pivot.clip(lower=self.clip_range[0], upper=self.clip_range[1])
        
        # 5. 可选：额外标准化（默认关闭）
        if self.use_scaler:
            if not self.is_fitted:
                scaled_data = self.scaler.fit_transform(pivot)
                self.is_fitted = True
                logger.info("✓ Scaler已拟合（额外标准化）")
            else:
                scaled_data = self.scaler.transform(pivot)
        else:
            # 不使用额外标准化，因子本身已是Z-score
            scaled_data = pivot.values
            self.is_fitted = True  # 标记为"已准备好"
        
        # 6. 滑动窗口切分
        features = []
        timestamps = []
        
        for i in range(self.seq_length, len(pivot)):
            window = scaled_data[i-self.seq_length:i]  # [seq_length, num_factors]
            features.append(window)
            timestamps.append(pivot.index[i])
        
        features = np.array(features, dtype=np.float32)  # [num_samples, seq_length, num_factors]
        
        logger.info(f"✓ 构建完成: {features.shape[0]} 个样本")
        
        return features, timestamps
    
    def build_features_batch(
        self,
        symbols: List[str],
        start_time: datetime,
        end_time: datetime
    ) -> Tuple[np.ndarray, List[datetime], List[str]]:
        """
        批量构建多个标的的特征
        
        Returns:
            features: [total_samples, seq_length, num_factors]
            timestamps: [total_samples]
            symbol_labels: [total_samples] 每个样本对应的标的
        """
        all_features = []
        all_timestamps = []
        all_symbols = []
        
        for symbol in symbols:
            try:
                features, timestamps = self.build_features(symbol, start_time, end_time)
                
                if len(features) > 0:
                    all_features.append(features)
                    all_timestamps.extend(timestamps)
                    all_symbols.extend([symbol] * len(timestamps))
                    
                    logger.info(f"✓ {symbol}: {len(features)} 样本")
                else:
                    logger.warning(f"✗ {symbol}: 无数据")
                    
            except Exception as e:
                logger.error(f"✗ {symbol} 特征构建失败: {e}")
                continue
        
        if not all_features:
            logger.error("没有成功构建任何特征")
            return np.array([]), [], []
        
        # 合并所有特征
        features = np.concatenate(all_features, axis=0)
        
        logger.info(f"✓ 批量构建完成: 总共 {features.shape[0]} 个样本")
        
        return features, all_timestamps, all_symbols
    
    def save_scaler(self, filepath: str):
        """保存标准化器（向后兼容）"""
        if not self.is_fitted:
            logger.warning("Scaler未拟合，无法保存")
            return
        
        # 保存配置和scaler
        data = {
            'scaler': self.scaler if self.use_scaler else None,
            'use_scaler': self.use_scaler,
            'factor_names': self.factor_names,
            'clip_range': self.clip_range
        }
        
        with open(filepath, 'wb') as f:
            pickle.dump(data, f)
        
        logger.info(f"✓ 配置已保存到: {filepath}")
    
    def load_scaler(self, filepath: str):
        """加载标准化器（向后兼容）"""
        try:
            with open(filepath, 'rb') as f:
                data = pickle.load(f)
            
            # 兼容旧格式
            if isinstance(data, StandardScaler):
                self.scaler = data
                self.use_scaler = True
            elif isinstance(data, dict):
                if data.get('scaler') is not None:
                    self.scaler = data['scaler']
                self.use_scaler = data.get('use_scaler', False)
                self.clip_range = data.get('clip_range', (-5, 5))
            
            self.is_fitted = True
            logger.info(f"✓ 配置已加载from: {filepath}, 使用额外标准化: {self.use_scaler}")
            
        except Exception as e:
            logger.error(f"加载配置失败: {e}")
    
    def transform_single(self, factor_dict: dict) -> np.ndarray:
        """
        转换单个时间点的因子值（用于实时预测）
        
        Args:
            factor_dict: {factor_name: value} 字典
        
        Returns:
            scaled_features: [num_factors]
        """
        if not self.is_fitted:
            raise ValueError("FeatureBuilder未准备好，请先调用build_features或load_scaler")
        
        # 构建DataFrame（保证顺序）
        values = [factor_dict.get(name, 0) for name in self.factor_names]
        
        # 异常值处理
        values = np.array(values, dtype=np.float32)
        values = np.nan_to_num(values, nan=0, posinf=self.clip_range[1], neginf=self.clip_range[0])
        values = np.clip(values, self.clip_range[0], self.clip_range[1])
        
        # 可选：额外标准化
        if self.use_scaler:
            df = pd.DataFrame([values], columns=self.factor_names)
            scaled = self.scaler.transform(df)
            return scaled[0]
        else:
            return values
    
    def build_features_by_day_segments(
        self,
        symbol: str,
        trade_date: date,
        min_segment_duration: int = 180
    ) -> Tuple[np.ndarray, List[datetime], List[Dict]]:
        """
        按天构建特征，使用有效数据段
        
        Args:
            symbol: 标的代码
            trade_date: 交易日期
            min_segment_duration: 最小片段时长（秒），默认180=3分钟
        
        Returns:
            features: [num_samples, seq_length, num_factors]
            timestamps: 每个样本的时间戳
            segment_info: 每个样本所属片段信息
        """
        logger.info(f"构建日级特征: {symbol} {trade_date}")
        
        # 1. 查询当天有效片段
        segments = self._get_valid_segments(symbol, trade_date, min_segment_duration)
        
        if not segments:
            logger.warning(f"  {symbol} {trade_date}: 无有效片段")
            return np.array([]), [], []
        
        logger.info(f"  找到 {len(segments)} 个有效片段")
        
        # 2. 对每个片段构建特征
        all_features = []
        all_timestamps = []
        all_segment_info = []
        
        for i, seg in enumerate(segments):
            try:
                seg_features, seg_timestamps = self._build_segment_features(
                    symbol, seg['start'], seg['end']
                )
                
                if len(seg_features) > 0:
                    all_features.append(seg_features)
                    all_timestamps.extend(seg_timestamps)
                    
                    # 每个样本都记录所属片段信息
                    seg_info = {
                        'segment_id': i,
                        'start': seg['start'],
                        'end': seg['end'],
                        'duration': seg['duration_seconds']
                    }
                    all_segment_info.extend([seg_info] * len(seg_features))
                    
                    logger.info(f"    片段{i+1}: {len(seg_features)} 样本")
            
            except Exception as e:
                logger.error(f"    片段{i+1} 构建失败: {e}")
                continue
        
        # 3. 合并所有特征
        if not all_features:
            logger.warning(f"  {symbol} {trade_date}: 所有片段构建失败")
            return np.array([]), [], []
        
        features = np.concatenate(all_features, axis=0)
        
        logger.info(f"✓ 日级特征构建完成: {features.shape[0]} 个样本")
        
        return features, all_timestamps, all_segment_info
    
    def _get_valid_segments(
        self,
        symbol: str,
        trade_date: date,
        min_duration: int
    ) -> List[Dict]:
        """
        从数据库查询当天的有效片段
        
        Returns:
            List[Dict]: 片段列表
        """
        conn = self.db.get_connection()
        if not conn:
            return []
        
        try:
            cursor = conn.cursor()
            
            query = """
                SELECT segment_start, segment_end, duration_seconds
                FROM daily_data_segments
                WHERE symbol = %s
                  AND trade_date = %s
                  AND is_valid = TRUE
                  AND duration_seconds >= %s
                ORDER BY segment_start
            """
            
            cursor.execute(query, (symbol, trade_date, min_duration))
            
            rows = cursor.fetchall()
            
            segments = []
            for row in rows:
                segments.append({
                    'start': row[0],
                    'end': row[1],
                    'duration_seconds': row[2]
                })
            
            return segments
        
        except Exception as e:
            logger.error(f"查询有效片段失败: {e}")
            return []
    
    def _build_segment_features(
        self,
        symbol: str,
        start_time: datetime,
        end_time: datetime
    ) -> Tuple[np.ndarray, List[datetime]]:
        """
        为单个片段构建特征
        
        Returns:
            features: [num_samples, seq_length, num_factors]
            timestamps: 样本时间戳列表
        """
        # 使用原有的build_features方法
        features, timestamps = self.build_features(symbol, start_time, end_time)
        
        return features, timestamps
