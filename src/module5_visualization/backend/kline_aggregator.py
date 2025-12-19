#!/usr/bin/env python
# coding: utf-8
"""
K线聚合器
将逐笔数据聚合为不同周期的K线
"""
import logging
import pandas as pd
import numpy as np
from typing import Dict, List

logger = logging.getLogger(__name__)

class KLineAggregator:
    """K线聚合器"""
    
    # 支持的时间周期映射
    INTERVAL_MAP = {
        'tick': None,  # 不聚合，返回原始tick数据
        '1m': '1min',
        '5m': '5min',
        '10m': '10min',  # 新增10分钟
        '15m': '15min',
        '30m': '30min',
        '1h': '1H',
        '1d': '1D'
    }
    
    def __init__(self):
        pass
    
    def aggregate(self, tick_data: pd.DataFrame, interval: str = '1m') -> List[Dict]:
        """
        聚合K线
        
        Args:
            tick_data: 逐笔数据，DataFrame with columns: timestamp(index), open, high, low, close, volume
            interval: 时间周期，如 'tick', '1m', '5m', '10m', '15m', '30m', '1h', '1d'
        
        Returns:
            K线数据列表，格式: [{"time": "2025-10-17 10:30:00", "open": 145.2, ...}, ...]
            对于tick周期，返回原始tick数据
        """
        try:
            if tick_data.empty:
                return []
            
            # 获取pandas的resample周期
            resample_rule = self.INTERVAL_MAP.get(interval, '1min')
            
            # 如果是tick周期，直接返回原始数据（不聚合）
            if interval == 'tick' or resample_rule is None:
                logger.info(f"✓ 返回原始tick数据: {len(tick_data)} 条")
                result = []
                for timestamp, row in tick_data.iterrows():
                    # tick周期返回标准K线格式，方便前端统一处理
                    price_val = row.get('close', row.get('price', 0))
                    # 处理NaN值
                    if pd.isna(price_val):
                        price_val = None
                    else:
                        price_val = float(price_val)
                    
                    volume_val = row.get('volume', 0)
                    if pd.isna(volume_val):
                        volume_val = 0
                    else:
                        volume_val = int(volume_val)
                    
                    result.append({
                        'time': timestamp.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3],  # 毫秒精度
                        'open': price_val,
                        'high': price_val,
                        'low': price_val,
                        'close': price_val,
                        'price': price_val,  # 兼容字段
                        'volume': volume_val
                    })
                return result
            
            # 确保timestamp为索引
            if 'timestamp' in tick_data.columns:
                tick_data = tick_data.set_index('timestamp')
            
            # 添加调试日志
            if not tick_data.empty:
                logger.info(f"原始tick数据前5条volume: {tick_data['volume'].head().tolist()}")
            
            # 聚合K线 - 使用金融惯例的时间对齐参数
            klines = tick_data.resample(
                resample_rule,
                label='right',      # K线时间标签使用右边界（收盘时间）
                closed='right'      # 右闭区间
            ).agg({
                'open': 'first',
                'high': 'max',
                'low': 'min',
                'close': 'last',
                'volume': 'sum'
            })
            
            # 保留空K线，使用前值填充（金融软件标准做法）
            # 这样可以保持时间轴连续，避免图表出现断裂
            klines['close'] = klines['close'].ffill()  # 前向填充收盘价
            klines['open'] = klines['open'].ffill()
            klines['high'] = klines['high'].ffill()
            klines['low'] = klines['low'].ffill()
            klines['volume'] = klines['volume'].fillna(0)  # 成交量填0
            
            # 删除仍然为空的行（开头可能没有前值可填充）
            klines = klines.dropna(subset=['close'])
            
            # 添加调试日志
            if not klines.empty:
                logger.info(f"聚合后K线前3条volume: {klines['volume'].head(3).tolist()}")
            
            # 转换为列表格式，清理NaN值
            result = []
            for timestamp, row in klines.iterrows():
                kline_dict = {
                    'time': timestamp.strftime('%Y-%m-%d %H:%M:%S'),
                    'open': None if pd.isna(row['open']) else float(row['open']),
                    'high': None if pd.isna(row['high']) else float(row['high']),
                    'low': None if pd.isna(row['low']) else float(row['low']),
                    'close': None if pd.isna(row['close']) else float(row['close']),
                    'volume': 0 if pd.isna(row['volume']) else int(row['volume'])
                }
                result.append(kline_dict)
            
            logger.info(f"✓ 聚合K线: {interval}, {len(result)} 条")
            
            return result
            
        except Exception as e:
            logger.error(f"✗ K线聚合失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return []
    
    def align_factors_to_klines(self, klines: List[Dict], factors_df: pd.DataFrame) -> List[Dict]:
        """
        将因子值对齐到K线时间戳
        
        Args:
            klines: K线数据列表
            factors_df: 因子DataFrame，timestamp为索引，因子名为列
        
        Returns:
            K线数据列表，每条K线增加factors字段
        """
        try:
            if factors_df.empty:
                # 没有因子数据，返回原K线
                return klines
            
            factors_df = factors_df.sort_index()
            
            # 将K线时间转换为DataFrame
            kline_times = pd.DataFrame({
                'time': [pd.to_datetime(k['time']) for k in klines]
            })
            kline_times = kline_times.set_index('time')
            
            # 使用merge_asof对齐因子值（取最近的因子值）
            aligned = pd.merge_asof(
                kline_times,
                factors_df,
                left_index=True,
                right_index=True,
                direction='backward'
            )
            
            # 计算回退因子：使用5期滚动平均并前向填充
            fallback_source = factors_df.rolling(window=5, min_periods=1).mean().ffill()
            fallback_aligned = pd.merge_asof(
                kline_times,
                fallback_source,
                left_index=True,
                right_index=True,
                direction='backward'
            )
            
            # 将因子值添加到K线数据中（直接添加到顶层，方便前端读取）
            for i, kline in enumerate(klines):
                factors = {}
                factors_meta = {}
                if i < len(aligned):
                    row = aligned.iloc[i]
                    fallback_row = fallback_aligned.iloc[i] if not fallback_aligned.empty else None
                    for col in factors_df.columns:
                        value = row.get(col)
                        imputed = False
                        
                        if pd.isna(value) and fallback_row is not None:
                            fallback_value = fallback_row.get(col)
                            if pd.notna(fallback_value):
                                value = fallback_value
                                imputed = True
                        
                        if pd.isna(value):
                            continue
                        
                        value = float(value)
                        factors[col] = value
                        kline[col] = value
                        kline[f'{col}_imputed'] = imputed
                        factors_meta[col] = {
                            'value': value,
                            'imputed': imputed
                        }
                
                kline['factors'] = factors  # 保留factors对象，用于批量访问
                kline['factors_meta'] = factors_meta
            
            logger.info(f"✓ 因子对齐完成: {len(klines)} 条K线")
            
            return klines
            
        except Exception as e:
            logger.error(f"✗ 因子对齐失败: {e}")
            return klines
    
    def calculate_ma(self, klines: List[Dict], periods: List[int] = [5, 10, 20, 60]) -> Dict[str, List]:
        """
        计算移动平均线
        
        Args:
            klines: K线数据列表
            periods: 均线周期列表，如 [5, 10, 20, 60]
        
        Returns:
            均线数据字典，格式: {'MA5': [...], 'MA10': [...], ...}
        """
        try:
            if not klines:
                return {}
            
            closes = [float(k['close']) for k in klines]
            ma_data = {}
            
            for period in periods:
                ma_values = []
                for i in range(len(closes)):
                    if i < period - 1:
                        ma_values.append(None)
                    else:
                        ma = sum(closes[i - period + 1:i + 1]) / period
                        ma_values.append(round(ma, 3))
                
                ma_data[f'MA{period}'] = ma_values
            
            logger.info(f"✓ 均线计算完成: {list(ma_data.keys())}")
            return ma_data
            
        except Exception as e:
            logger.error(f"✗ 均线计算失败: {e}")
            return {}
    
    def add_ma_to_klines(self, klines: List[Dict], periods: List[int] = [5, 10, 20, 60]) -> List[Dict]:
        """
        将均线数据添加到K线中
        
        Args:
            klines: K线数据列表
            periods: 均线周期列表
        
        Returns:
            添加了均线数据的K线列表
        """
        try:
            ma_data = self.calculate_ma(klines, periods)
            
            # 将均线值添加到每根K线
            for i, kline in enumerate(klines):
                for ma_name, ma_values in ma_data.items():
                    if i < len(ma_values):
                        kline[ma_name] = ma_values[i]
            
            return klines
            
        except Exception as e:
            logger.error(f"✗ 添加均线数据失败: {e}")
            return klines

