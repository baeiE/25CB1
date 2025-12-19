#!/usr/bin/env python
# coding: utf-8
"""
数据质量检查器
分析每日数据质量，识别有效数据段
"""
import pandas as pd
import numpy as np
from datetime import datetime, date, time, timedelta
from typing import List, Dict, Tuple, Optional
import logging

logger = logging.getLogger(__name__)


class DataQualityChecker:
    """
    数据质量检查器
    
    功能：
    1. 扫描factor_values表，按天统计数据质量
    2. 识别有效数据段（连续且>=3分钟）
    3. 填充daily_trading_sessions和daily_data_segments表
    4. 生成数据质量报告
    """
    
    def __init__(self, db_manager, min_segment_duration: int = 180, gap_tolerance: int = 30):
        """
        Args:
            db_manager: 数据库管理器
            min_segment_duration: 最小有效片段时长（秒），默认180秒=3分钟
            gap_tolerance: 容忍的数据间隔（秒），超过此值视为新片段
        """
        self.db = db_manager
        self.min_segment_duration = min_segment_duration
        self.gap_tolerance = gap_tolerance
        
        # 交易时间配置
        self.trading_start = time(9, 30)
        self.trading_end = time(15, 0)
        self.expected_ticks_per_day = (5.5 * 3600) / 5  # 假设5秒频率，约3960个tick
        
        logger.info(f"数据质量检查器初始化:")
        logger.info(f"  最小片段时长: {min_segment_duration}秒")
        logger.info(f"  间隔容忍度: {gap_tolerance}秒")
    
    def analyze_daily_data(
        self,
        symbol: str,
        trade_date: date,
        factor_names: Optional[List[str]] = None
    ) -> Dict:
        """
        分析某个股票某天的数据质量
        
        Args:
            symbol: 标的代码
            trade_date: 交易日期
            factor_names: 需要检查的因子列表（None表示全部）
        
        Returns:
            dict: {
                'symbol': str,
                'trade_date': date,
                'session_start': datetime,
                'session_end': datetime,
                'total_ticks': int,
                'valid_segments': List[Dict],
                'data_completeness': float,
                'factor_coverage': float
            }
        """
        logger.info(f"分析数据质量: {symbol} {trade_date}")
        
        # 1. 查询当天所有时间戳
        timestamps = self._get_daily_timestamps(symbol, trade_date)
        
        if len(timestamps) == 0:
            logger.warning(f"  {symbol} {trade_date}: 无数据")
            return self._empty_result(symbol, trade_date)
        
        logger.info(f"  总tick数: {len(timestamps)}")
        
        # 2. 找出有效片段
        segments = self.find_valid_segments(timestamps)
        
        valid_segments = [seg for seg in segments if seg['is_valid']]
        
        logger.info(f"  总片段数: {len(segments)}, 有效片段数: {len(valid_segments)}")
        
        # 3. 计算数据完整度
        completeness = self.calculate_completeness(
            actual_ticks=len(timestamps),
            expected_ticks=self.expected_ticks_per_day
        )
        
        # 4. 计算因子覆盖率
        factor_coverage = self._calculate_factor_coverage(
            symbol, trade_date, factor_names
        )
        
        logger.info(f"  数据完整度: {completeness:.1f}%")
        logger.info(f"  因子覆盖率: {factor_coverage:.1f}%")
        
        # 5. 组装结果
        result = {
            'symbol': symbol,
            'trade_date': trade_date,
            'session_start': timestamps[0] if timestamps else None,
            'session_end': timestamps[-1] if timestamps else None,
            'total_ticks': len(timestamps),
            'valid_segments': valid_segments,
            'all_segments': segments,
            'data_completeness': completeness,
            'factor_coverage': factor_coverage
        }
        
        return result
    
    def find_valid_segments(
        self,
        timestamps: List[datetime],
        min_duration: Optional[int] = None
    ) -> List[Dict]:
        """
        找出连续的数据段
        
        Args:
            timestamps: 时间戳列表（已排序）
            min_duration: 最小时长（秒），None则使用默认值
        
        Returns:
            List[Dict]: 片段列表，每个片段包含:
                {
                    'start': datetime,
                    'end': datetime,
                    'duration_seconds': int,
                    'tick_count': int,
                    'is_valid': bool,
                    'gap_before_seconds': int
                }
        """
        if not timestamps:
            return []
        
        if min_duration is None:
            min_duration = self.min_segment_duration
        
        # 确保时间戳排序
        timestamps = sorted(timestamps)
        
        segments = []
        current_segment_start = timestamps[0]
        current_segment_ticks = [timestamps[0]]
        gap_before = 0
        
        for i in range(1, len(timestamps)):
            gap = (timestamps[i] - timestamps[i-1]).total_seconds()
            
            if gap > self.gap_tolerance:
                # 间隔过大，当前片段结束
                segment_end = timestamps[i-1]
                duration = (segment_end - current_segment_start).total_seconds()
                
                segment = {
                    'start': current_segment_start,
                    'end': segment_end,
                    'duration_seconds': int(duration),
                    'tick_count': len(current_segment_ticks),
                    'is_valid': duration >= min_duration,
                    'gap_before_seconds': gap_before
                }
                
                segments.append(segment)
                
                # 开始新片段
                current_segment_start = timestamps[i]
                current_segment_ticks = [timestamps[i]]
                gap_before = int(gap)
            else:
                # 继续当前片段
                current_segment_ticks.append(timestamps[i])
        
        # 处理最后一个片段
        if current_segment_ticks:
            segment_end = timestamps[-1]
            duration = (segment_end - current_segment_start).total_seconds()
            
            segment = {
                'start': current_segment_start,
                'end': segment_end,
                'duration_seconds': int(duration),
                'tick_count': len(current_segment_ticks),
                'is_valid': duration >= min_duration,
                'gap_before_seconds': gap_before
            }
            
            segments.append(segment)
        
        return segments
    
    def calculate_completeness(
        self,
        actual_ticks: int,
        expected_ticks: Optional[float] = None
    ) -> float:
        """
        计算数据完整度百分比
        
        Args:
            actual_ticks: 实际tick数量
            expected_ticks: 期望tick数量（None则使用默认值）
        
        Returns:
            float: 完整度百分比(0-100)
        """
        if expected_ticks is None:
            expected_ticks = self.expected_ticks_per_day
        
        if expected_ticks <= 0:
            return 0.0
        
        completeness = (actual_ticks / expected_ticks) * 100
        
        # 限制在0-100范围内
        return min(100.0, max(0.0, completeness))
    
    def save_to_database(self, analysis_result: Dict) -> bool:
        """
        将分析结果保存到数据库
        
        Args:
            analysis_result: analyze_daily_data()的返回结果
        
        Returns:
            bool: 是否成功
        """
        conn = self.db.get_connection()
        if not conn:
            logger.error("数据库连接失败")
            return False
        
        try:
            cursor = conn.cursor()
            
            # 1. 保存到daily_trading_sessions表
            insert_session_sql = """
                INSERT INTO daily_trading_sessions 
                    (symbol, trade_date, session_start, session_end, 
                     total_ticks, valid_segments, data_completeness, factor_coverage)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (symbol, trade_date) 
                DO UPDATE SET
                    session_start = EXCLUDED.session_start,
                    session_end = EXCLUDED.session_end,
                    total_ticks = EXCLUDED.total_ticks,
                    valid_segments = EXCLUDED.valid_segments,
                    data_completeness = EXCLUDED.data_completeness,
                    factor_coverage = EXCLUDED.factor_coverage,
                    updated_at = NOW()
            """
            
            cursor.execute(insert_session_sql, (
                analysis_result['symbol'],
                analysis_result['trade_date'],
                analysis_result['session_start'],
                analysis_result['session_end'],
                analysis_result['total_ticks'],
                len(analysis_result['valid_segments']),
                analysis_result['data_completeness'],
                analysis_result['factor_coverage']
            ))
            
            # 2. 删除旧的片段记录
            delete_segments_sql = """
                DELETE FROM daily_data_segments
                WHERE symbol = %s AND trade_date = %s
            """
            cursor.execute(delete_segments_sql, (
                analysis_result['symbol'],
                analysis_result['trade_date']
            ))
            
            # 3. 插入新的片段记录
            insert_segment_sql = """
                INSERT INTO daily_data_segments
                    (symbol, trade_date, segment_start, segment_end,
                     duration_seconds, tick_count, is_valid, gap_before_seconds)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """
            
            for segment in analysis_result['all_segments']:
                cursor.execute(insert_segment_sql, (
                    analysis_result['symbol'],
                    analysis_result['trade_date'],
                    segment['start'],
                    segment['end'],
                    segment['duration_seconds'],
                    segment['tick_count'],
                    segment['is_valid'],
                    segment['gap_before_seconds']
                ))
            
            conn.commit()
            
            logger.info(f"✓ 数据质量结果已保存: {analysis_result['symbol']} {analysis_result['trade_date']}")
            
            return True
            
        except Exception as e:
            logger.error(f"保存数据质量结果失败: {e}")
            conn.rollback()
            return False
    
    def analyze_date_range(
        self,
        symbols: List[str],
        start_date: date,
        end_date: date,
        factor_names: Optional[List[str]] = None,
        save_to_db: bool = True
    ) -> List[Dict]:
        """
        批量分析日期范围内的数据质量
        
        Args:
            symbols: 标的列表
            start_date: 开始日期
            end_date: 结束日期
            factor_names: 因子列表
            save_to_db: 是否保存到数据库
        
        Returns:
            List[Dict]: 所有分析结果
        """
        results = []
        
        current_date = start_date
        while current_date <= end_date:
            # 跳过周末
            if current_date.weekday() < 5:  # 0=周一, 4=周五
                for symbol in symbols:
                    try:
                        result = self.analyze_daily_data(symbol, current_date, factor_names)
                        
                        if result['total_ticks'] > 0:
                            results.append(result)
                            
                            if save_to_db:
                                self.save_to_database(result)
                    
                    except Exception as e:
                        logger.error(f"分析失败 {symbol} {current_date}: {e}")
                        continue
            
            current_date += timedelta(days=1)
        
        logger.info(f"✓ 批量分析完成: {len(results)} 个交易日")
        
        return results
    
    def generate_report(self, results: List[Dict]) -> str:
        """
        生成数据质量报告
        
        Args:
            results: 分析结果列表
        
        Returns:
            str: Markdown格式的报告
        """
        if not results:
            return "# 数据质量报告\n\n无数据"
        
        df = pd.DataFrame(results)
        
        report = []
        report.append("# 数据质量报告\n")
        report.append(f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        report.append(f"**分析天数**: {len(df)}天\n")
        report.append(f"**标的数量**: {df['symbol'].nunique()}个\n\n")
        
        # 总体统计
        report.append("## 总体统计\n")
        report.append(f"- 平均数据完整度: {df['data_completeness'].mean():.1f}%\n")
        report.append(f"- 平均因子覆盖率: {df['factor_coverage'].mean():.1f}%\n")
        report.append(f"- 平均有效片段数: {df['valid_segments'].apply(len).mean():.1f}个\n")
        report.append(f"- 总tick数: {df['total_ticks'].sum():,}个\n\n")
        
        # 按质量等级分类
        report.append("## 质量分布\n")
        
        def quality_level(completeness):
            if completeness >= 80:
                return 'Excellent'
            elif completeness >= 50:
                return 'Good'
            elif completeness >= 30:
                return 'Fair'
            elif completeness >= 10:
                return 'Poor'
            else:
                return 'Very Poor'
        
        df['quality'] = df['data_completeness'].apply(quality_level)
        quality_counts = df['quality'].value_counts()
        
        for level in ['Excellent', 'Good', 'Fair', 'Poor', 'Very Poor']:
            count = quality_counts.get(level, 0)
            pct = (count / len(df) * 100) if len(df) > 0 else 0
            report.append(f"- {level}: {count}天 ({pct:.1f}%)\n")
        
        report.append("\n")
        
        # Top 10最完整的天
        report.append("## Top 10 最完整的交易日\n")
        top10 = df.nlargest(10, 'data_completeness')[['symbol', 'trade_date', 'data_completeness', 'total_ticks']]
        report.append(top10.to_markdown(index=False))
        report.append("\n\n")
        
        # Bottom 10最不完整的天
        report.append("## Bottom 10 数据最少的交易日\n")
        bottom10 = df.nsmallest(10, 'data_completeness')[['symbol', 'trade_date', 'data_completeness', 'total_ticks']]
        report.append(bottom10.to_markdown(index=False))
        report.append("\n\n")
        
        return "\n".join(report)
    
    def _get_daily_timestamps(self, symbol: str, trade_date: date) -> List[datetime]:
        """
        获取某天的所有时间戳
        
        Returns:
            List[datetime]: 排序后的时间戳列表
        """
        conn = self.db.get_connection()
        if not conn:
            return []
        
        try:
            # 定义交易时间范围
            start_time = datetime.combine(trade_date, self.trading_start)
            end_time = datetime.combine(trade_date, self.trading_end)
            
            cursor = conn.cursor()
            
            # 查询factor_values表中的所有唯一时间戳
            query = """
                SELECT DISTINCT timestamp
                FROM factor_values
                WHERE symbol = %s
                  AND timestamp >= %s
                  AND timestamp <= %s
                ORDER BY timestamp
            """
            
            cursor.execute(query, (symbol, start_time, end_time))
            
            rows = cursor.fetchall()
            timestamps = [row[0] for row in rows]
            
            return timestamps
            
        except Exception as e:
            logger.error(f"查询时间戳失败: {e}")
            return []
    
    def _calculate_factor_coverage(
        self,
        symbol: str,
        trade_date: date,
        factor_names: Optional[List[str]]
    ) -> float:
        """
        计算因子覆盖率
        
        Returns:
            float: 覆盖率百分比(0-100)
        """
        if not factor_names:
            return 100.0  # 不检查因子时默认100%
        
        conn = self.db.get_connection()
        if not conn:
            return 0.0
        
        try:
            start_time = datetime.combine(trade_date, self.trading_start)
            end_time = datetime.combine(trade_date, self.trading_end)
            
            cursor = conn.cursor()
            
            # 查询有数据的因子数量
            query = """
                SELECT COUNT(DISTINCT factor_name)
                FROM factor_values
                WHERE symbol = %s
                  AND timestamp >= %s
                  AND timestamp <= %s
                  AND factor_name = ANY(%s)
            """
            
            cursor.execute(query, (symbol, start_time, end_time, factor_names))
            
            row = cursor.fetchone()
            actual_factor_count = row[0] if row else 0
            expected_factor_count = len(factor_names)
            
            coverage = (actual_factor_count / expected_factor_count * 100) if expected_factor_count > 0 else 0
            
            return coverage
            
        except Exception as e:
            logger.error(f"计算因子覆盖率失败: {e}")
            return 0.0
    
    def _empty_result(self, symbol: str, trade_date: date) -> Dict:
        """返回空结果"""
        return {
            'symbol': symbol,
            'trade_date': trade_date,
            'session_start': None,
            'session_end': None,
            'total_ticks': 0,
            'valid_segments': [],
            'all_segments': [],
            'data_completeness': 0.0,
            'factor_coverage': 0.0
        }

