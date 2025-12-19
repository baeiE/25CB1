#!/usr/bin/env python
# coding: utf-8
"""
因子管理器
负责注册、管理和批量计算所有因子
"""
import logging
import pandas as pd
from datetime import datetime
from typing import List, Dict, Optional, Any
from .db_manager import DatabaseManager
from .factors.base import Factor

# 导入所有因子
from .factors.price_factors import (
    MA_Factor, PriceBreakoutFactor, InstantReturnFactor, AccelerationFactor
)
from .factors.volume_factors import (
    VPRFactor, VolumeRatioFactor, BigOrderInflowFactor,
    VolumeConcentrationFactor, VPDivergenceFactor,
    VWAPFactor, BigOrderRatioFactor
)
from .factors.technical_factors import (
    RSIFactor, MACDFactor, BollingerBandsFactor, KDJFactor,
    RealizedVolFactor, JumpFlagFactor
)
from .factors.orderflow_factors import (
    OrderEatingSpeedFactor, OrderWallStabilityFactor, BigOrderWithdrawFactor
)
from .factors.composite_factors import (
    MomentumFactor, BidAskRatioFactor, MoneyFlowFactor,
    FollowStrengthFactor, ChaseRiskFactor, VWAPSlippageFactor
)
from .factors.surge_factors import (
    PulseIntensityFactor, ExhaustionCounterFactor,
    VolumeImpulseFactor, OrderFlowDivergenceFactor
)
from .factors.trend_factors import (
    TrendFactor_1m, TrendFactor_5m, TrendFactor_15m,
    PullbackFactor_1m, PullbackFactor_5m, PullbackFactor_15m,
    TrendConfirmationFactor,
    # 扩展时间区间因子
    TrendFactor_40s, TrendFactor_90s, TrendFactor_30m, TrendFactor_1h,
    PullbackFactor_40s, PullbackFactor_90s, PullbackFactor_30m, PullbackFactor_1h,
    HierarchicalTrendFactor
)

logger = logging.getLogger(__name__)

class FactorManager:
    """因子管理器"""
    
    def __init__(self, db_manager: DatabaseManager, config: dict):
        """
        初始化因子管理器
        
        Args:
            db_manager: 数据库管理器
            config: 配置字典
        """
        self.db = db_manager
        self.config = config
        self.factors: Dict[str, Factor] = {}
        self._register_all_factors()
        
        logger.info(f"✓ 因子管理器初始化完成，已注册 {len(self.factors)} 个因子")
    
    def _register_all_factors(self):
        """注册所有因子"""
        # 所有因子使用 params 字典统一配置
        vpr_config = self.config.get('vpr_config', {})
        
        # 价格类因子
        self.factors['MA5'] = MA_Factor(period=5)
        self.factors['MA10'] = MA_Factor(period=10)
        self.factors['MA20'] = MA_Factor(period=20)
        self.factors['PriceBreakout'] = PriceBreakoutFactor({'window': 20})
        self.factors['InstantReturn'] = InstantReturnFactor({'lookback_seconds': 10})
        self.factors['Acceleration'] = AccelerationFactor({'window': 10})
        
        # 量能类因子
        self.factors['VPR'] = VPRFactor(
            window_seconds=vpr_config.get('time_window', 30),
            min_price_change=vpr_config.get('min_price_change', 0.001),
            quantile_clip=vpr_config.get('quantile_clip', 0.99)
        )
        self.factors['VPR_15s'] = VPRFactor(window_seconds=15)
        self.factors['VPR_1m'] = VPRFactor(window_seconds=60)
        self.factors['VolumeRatio'] = VolumeRatioFactor(window=20)
        self.factors['BigOrderInflow'] = BigOrderInflowFactor({
            'big_order_threshold': vpr_config.get('big_order_threshold', 500000),
            'window': 20
        })
        self.factors['VolumeConcentration'] = VolumeConcentrationFactor({'window': 20})
        self.factors['VPDivergence'] = VPDivergenceFactor({'window': 20})
        
        # 技术类因子
        self.factors['RSI14'] = RSIFactor(period=14)
        self.factors['MACD'] = MACDFactor(fast_period=12, slow_period=26, signal_period=9)
        self.factors['BB20'] = BollingerBandsFactor(period=20, num_std=2.0)
        self.factors['KDJ'] = KDJFactor(n=9, m1=3, m2=3)
        self.factors['RealizedVol'] = RealizedVolFactor(period=30)
        self.factors['JumpFlag'] = JumpFlagFactor(period=30, k=3.0)
        
        # 订单流因子（需要L10数据）
        self.factors['OrderEatingSpeed'] = OrderEatingSpeedFactor({'window': 10})
        self.factors['OrderWallStability'] = OrderWallStabilityFactor({'window': 20})
        self.factors['BigOrderWithdraw'] = BigOrderWithdrawFactor({
            'big_order_threshold': 1000000,
            'window': 10
        })
        
        # 复合因子
        self.factors['Momentum'] = MomentumFactor(period=20)
        self.factors['BidAskRatio'] = BidAskRatioFactor(window=20)
        self.factors['MoneyFlow'] = MoneyFlowFactor(window=20)
        self.factors['FollowStrength'] = FollowStrengthFactor(
            small_order_threshold=50000,
            window=20
        )
        self.factors['ChaseRisk'] = ChaseRiskFactor(atr_period=14, vwap_window=20)
        self.factors['VWAP_Slippage'] = VWAPSlippageFactor(vwap_window=20)
        
        # 拉升专用因子
        self.factors['PulseIntensity'] = PulseIntensityFactor({
            'threshold_amount': 500000, 'interval_sec': 1, 'consecutive': 3
        })
        self.factors['ExhaustionCounter'] = ExhaustionCounterFactor({'window_seconds': 30})
        self.factors['VWAP'] = VWAPFactor(window_seconds=60)
        self.factors['BigOrderRatio'] = BigOrderRatioFactor(
            window_seconds=30, threshold_amount=500000
        )
        self.factors['VolumeImpulse'] = VolumeImpulseFactor(window_sec=10, baseline_sec=300)
        self.factors['OrderFlowDiverge'] = OrderFlowDivergenceFactor(window=20)
        
        # 趋势追踪因子（多周期）
        self.factors['Trend_1m'] = TrendFactor_1m()
        self.factors['Trend_5m'] = TrendFactor_5m()
        self.factors['Trend_15m'] = TrendFactor_15m()
        self.factors['Pullback_1m'] = PullbackFactor_1m()
        self.factors['Pullback_5m'] = PullbackFactor_5m()
        self.factors['Pullback_15m'] = PullbackFactor_15m()
        self.factors['TrendConfirmation'] = TrendConfirmationFactor()
        
        # 扩展时间区间因子
        self.factors['Trend_40s'] = TrendFactor_40s()
        self.factors['Trend_90s'] = TrendFactor_90s()
        self.factors['Trend_30m'] = TrendFactor_30m()
        self.factors['Trend_1h'] = TrendFactor_1h()
        self.factors['Pullback_40s'] = PullbackFactor_40s()
        self.factors['Pullback_90s'] = PullbackFactor_90s()
        self.factors['Pullback_30m'] = PullbackFactor_30m()
        self.factors['Pullback_1h'] = PullbackFactor_1h()
        self.factors['HierarchicalTrend'] = HierarchicalTrendFactor()
    
    def get_factor(self, name: str) -> Optional[Factor]:
        """获取指定因子"""
        return self.factors.get(name)
    
    def get_all_factors(self) -> Dict[str, Factor]:
        """获取所有因子"""
        return self.factors
    
    def get_factors_by_category(self, category: str) -> Dict[str, Factor]:
        """按类别获取因子"""
        return {
            name: factor
            for name, factor in self.factors.items()
            if factor.category == category
        }
    
    def calculate_factors(
        self,
        symbol: str,
        start_time: datetime,
        end_time: datetime,
        factor_names: Optional[List[str]] = None,
        save_to_db: bool = True
    ) -> pd.DataFrame:
        """
        批量计算因子
        
        Args:
            symbol: 标的代码
            start_time: 开始时间
            end_time: 结束时间
            factor_names: 要计算的因子名称列表（None表示全部）
            save_to_db: 是否保存到数据库
        
        Returns:
            DataFrame包含所有计算的因子值
        """
        logger.info(f"开始计算 {symbol} 的因子...")
        logger.info(f"时间范围: {start_time} - {end_time}")
        
        # 确定要计算的因子
        if factor_names is None:
            factors_to_calc = self.factors
        else:
            factors_to_calc = {
                name: self.factors[name]
                for name in factor_names
                if name in self.factors
            }
        
        if not factors_to_calc:
            logger.warning("没有可计算的因子")
            return pd.DataFrame()
        
        logger.info(f"将计算 {len(factors_to_calc)} 个因子")
        
        # 新增：分析需要哪些数据源（考虑优先级）
        # 收集所有因子需要的数据源列表（保持顺序，优先使用前面的）
        all_source_lists = []
        for factor in factors_to_calc.values():
            sources = factor.get_required_sources()
            if isinstance(sources, list) and sources:
                all_source_lists.append(sources)
        
        # 确定需要加载的数据源（去重但保持优先级顺序）
        required_sources_ordered = []
        seen = set()
        for source_list in all_source_lists:
            for source in source_list:
                if source not in seen:
                    required_sources_ordered.append(source)
                    seen.add(source)
        
        logger.info(f"需要的数据源（按优先级）: {required_sources_ordered}")
        
        # 按优先级加载数据（优先使用L2/L10）
        l1_data = pd.DataFrame()
        l2_data = pd.DataFrame()
        order_book_data = pd.DataFrame()
        
        # 加载数据（按优先级顺序）
        for source in required_sources_ordered:
            if source == 'L1' and l1_data.empty:
                l1_data = self.db.load_l1_data(symbol, start_time, end_time)
                if l1_data.empty:
                    logger.warning(f"未找到 {symbol} 的L1数据")
                else:
                    logger.info(f"✓ 加载L1数据: {len(l1_data)}条")
            
            elif source == 'L2' and l2_data.empty:
                l2_data = self.db.load_l2_data(symbol, start_time, end_time)
                if l2_data.empty:
                    logger.warning(f"未找到 {symbol} 的L2数据")
                else:
                    logger.info(f"✓ 加载L2数据: {len(l2_data)}条")
            
            elif source == 'L10' and order_book_data.empty:
                order_book_data = self.db.load_order_book(symbol, start_time, end_time)
                if order_book_data.empty:
                    logger.warning(f"未找到 {symbol} 的L10数据")
                else:
                    logger.info(f"✓ 加载L10数据: {len(order_book_data)}条")
        
        # 检查是否有必要的数据源
        if not l1_data.empty or not l2_data.empty or not order_book_data.empty:
            logger.info(f"数据加载完成: L1={len(l1_data)}, L2={len(l2_data)}, L10={len(order_book_data)}")
        else:
            logger.error(f"{symbol} 缺少所有必要的数据源，无法计算因子")
            return pd.DataFrame()
        
        # 准备数据：合并L1, L2, 订单簿数据
        data = self._prepare_data(l1_data, l2_data, order_book_data)
        
        # 计算因子
        results = {}
        for name, factor in factors_to_calc.items():
            try:
                logger.debug(f"计算因子: {name}")
                factor_values = factor.calculate(data)
                
                if factor_values is not None and not factor_values.empty:
                    # 确保factor_values的索引是DatetimeIndex，并且与data对齐
                    if not isinstance(factor_values.index, pd.DatetimeIndex):
                        # 如果索引不是时间戳，尝试从data获取时间戳
                        if isinstance(data.index, pd.DatetimeIndex):
                            factor_values.index = data.index[:len(factor_values)]
                        else:
                            logger.warning(f"⚠️ {name}: 因子值索引不是DatetimeIndex，且无法从data获取")
                    
                    # 对齐到data的时间索引（秒级对齐）
                    if isinstance(data.index, pd.DatetimeIndex):
                        # 重新索引到data的时间轴，使用前向填充
                        factor_values = factor_values.reindex(data.index).ffill(limit=3)
                    
                    results[name] = factor_values
                    logger.info(f"✓ {name}: {len(factor_values)} 个值，时间范围: {factor_values.index.min()} - {factor_values.index.max()}")
                else:
                    logger.warning(f"⚠️ {name}: 无有效值")
            except Exception as e:
                logger.error(f"✗ 计算 {name} 失败: {e}")
                import traceback
                logger.error(traceback.format_exc())
        
        if not results:
            logger.warning("没有成功计算的因子")
            return pd.DataFrame()
        
        # 将结果转换为DataFrame，确保所有因子对齐到相同的时间索引
        # 使用data的时间索引作为基准
        if isinstance(data.index, pd.DatetimeIndex):
            factors_df = pd.DataFrame(index=data.index)
        else:
            # 如果没有时间索引，使用所有因子索引的并集
            all_indices = set()
            for factor_values in results.values():
                if isinstance(factor_values.index, pd.DatetimeIndex):
                    all_indices.update(factor_values.index)
            if all_indices:
                factors_df = pd.DataFrame(index=pd.DatetimeIndex(sorted(all_indices)))
            else:
                factors_df = pd.DataFrame()
        
        # 将每个因子的值添加到DataFrame
        for name, factor_values in results.items():
            if isinstance(factor_values.index, pd.DatetimeIndex):
                factors_df[name] = factor_values
            else:
                logger.warning(f"⚠️ {name}: 跳过，索引不是DatetimeIndex")
        
        # 确保所有列都有数据（至少是NaN）
        logger.info(f"✓ 因子DataFrame形状: {factors_df.shape}, 时间范围: {factors_df.index.min()} - {factors_df.index.max()}")
        
        # 转换为长格式（便于存储）
        factors_long = factors_df.stack().reset_index()
        factors_long.columns = ['timestamp', 'factor_name', 'factor_value']
        
        # 添加因子类别
        factors_long['factor_category'] = factors_long['factor_name'].map(
            lambda x: self.factors[x].category if x in self.factors else ''
        )
        
        # 保存到数据库
        if save_to_db:
            saved_count = self.db.save_factors(symbol, factors_long)
            logger.info(f"✓ 已保存 {saved_count} 条因子记录")
        
        logger.info(f"✓ 因子计算完成: {symbol}")
        
        return factors_df
    
    def _prepare_data(
        self,
        l1_data: pd.DataFrame,
        l2_data: pd.DataFrame,
        order_book_data: pd.DataFrame
    ) -> pd.DataFrame:
        """
        准备并合并数据
        
        Args:
            l1_data: L1行情数据
            l2_data: L2逐笔数据
            order_book_data: 订单簿数据
        
        Returns:
            合并后的DataFrame
        """
        # 标准化：确保各层具备统一列并对齐到秒
        def _prep_l1(df: pd.DataFrame) -> pd.DataFrame:
            if df is None or df.empty:
                return pd.DataFrame(columns=['price', 'volume', 'amount'])
            x = df.copy()
            if 'timestamp' not in x.columns:
                return pd.DataFrame(columns=['price', 'volume', 'amount'])
            x = x.sort_values('timestamp').set_index('timestamp')
            # 去重并对齐到秒：price/amount 取最后，volume 取最后（L1常为累计量）
            try:
                x = x.groupby(x.index).last()
                agg = {}
                if 'price' in x.columns:
                    agg['price'] = 'last'
                if 'volume' in x.columns:
                    agg['volume'] = 'last'
                if 'amount' in x.columns:
                    agg['amount'] = 'last'
                if agg:
                    x = x.resample('1S').agg(agg).ffill(limit=3)
            except Exception:
                pass
            # 仅保留标准列，使用price_l1作为列名避免与L2冲突
            keep = {}
            for c in ['price', 'volume', 'amount']:
                if c in x.columns:
                    keep[f'{c}_l1'] = x[c]
            return pd.DataFrame(keep)

        def _prep_l2(df: pd.DataFrame) -> pd.DataFrame:
            if df is None or df.empty:
                return pd.DataFrame(columns=['price', 'volume'])
            x = df.copy()
            if 'timestamp' not in x.columns:
                return pd.DataFrame(columns=['price', 'volume'])
            x = x.sort_values('timestamp').set_index('timestamp')
            agg = {}
            if 'price' in x.columns:
                agg['price'] = 'last'
            if 'volume' in x.columns:
                agg['volume'] = 'sum'
            if 'trade_type' in x.columns:
                agg['trade_type'] = 'last'  # 保留trade_type用于BigOrderInflow等因子
            if not agg:
                return pd.DataFrame(columns=['price', 'volume'])
            r = x.resample('1S').agg(agg)
            # 统一使用price和volume列名，而不是l2_price和l2_volume
            cols = {}
            if 'price' in r.columns:
                cols['price'] = r['price']
            if 'volume' in r.columns:
                cols['volume'] = r['volume']
            if 'trade_type' in r.columns:
                cols['trade_type'] = r['trade_type']
            return pd.DataFrame(cols)

        def _prep_ob(df: pd.DataFrame) -> pd.DataFrame:
            if df is None or df.empty:
                return pd.DataFrame()
            x = df.copy()
            # 规范 side
            if 'side' in x.columns:
                try:
                    x['side'] = x['side'].astype(str).str.lower()
                except Exception:
                    pass
            # 规范 level 字段名
            if 'level5_position' in x.columns and 'level' not in x.columns:
                x['level'] = x['level5_position']
            # 统一列名 price/volume
            # 已由 db_manager 统一为 price/volume
            pivoted = self._pivot_order_book(x)
            if pivoted.empty:
                return pivoted
            # 仅取最优一档并逐秒对齐+前向填充
            best_cols = [c for c in pivoted.columns if c.startswith('bid1_') or c.startswith('ask1_')]
            y = pivoted[best_cols].copy()
            y = y.sort_index().resample('1S').last().ffill()
            return y

        l1 = _prep_l1(l1_data)
        l2 = _prep_l2(l2_data)
        ob = _prep_ob(order_book_data)

        # 统一时间轴（取并集）
        idx = None
        for d in [l1, l2, ob]:
            if d is not None and not d.empty:
                idx = d.index if idx is None else idx.union(d.index)
        if idx is None:
            return pd.DataFrame()

        def _reidx(df: pd.DataFrame) -> pd.DataFrame:
            return df.reindex(idx) if df is not None and not df.empty else pd.DataFrame(index=idx)

        # 合并数据：L2优先（更及时），L1作为备选
        merged = _reidx(l1).join(_reidx(l2), how='outer').join(_reidx(ob), how='left')
        
        # 统一列名：优先使用L2数据，如果没有则使用L1数据
        # L2数据列名已经是price和volume，L1数据列名是price_l1和volume_l1
        if 'price' not in merged.columns or merged['price'].isna().all():
            if 'price_l1' in merged.columns:
                merged['price'] = merged['price_l1']
        
        if 'volume' not in merged.columns or merged['volume'].isna().all():
            if 'volume_l1' in merged.columns:
                merged['volume'] = merged['volume_l1']
        
        # 确保price和volume列存在（优先L2，备选L1）
        if 'price_l1' in merged.columns:
            merged['price'] = merged['price'].combine_first(merged['price_l1'])
        if 'volume_l1' in merged.columns:
            merged['volume'] = merged['volume'].combine_first(merged['volume_l1'])
        
        # 清理临时列（只清理L1的临时列，保留L2的标准列名）
        for col in ['price_l1', 'volume_l1', 'amount_l1']:
            if col in merged.columns:
                merged = merged.drop(columns=[col])
        
        # 前向填充（短窗）
        data = merged.ffill(limit=3)
        # 附加 timestamp 列（供少数因子使用）
        data = data.copy()
        data['timestamp'] = data.index
        return data
    
    def _pivot_order_book(self, order_book_data: pd.DataFrame) -> pd.DataFrame:
        """
        将订单簿数据透视为买卖各档的列
        
        Returns:
            DataFrame with columns like bid1_price, bid1_volume, ask1_price, ask1_volume, etc.
        """
        try:
            if 'timestamp' not in order_book_data.columns:
                return pd.DataFrame()
            
            # 按时间戳和档位创建透视表
            pivot_data = []
            
            for ts, group in order_book_data.groupby('timestamp'):
                row = {'timestamp': ts}
                
                for _, item in group.iterrows():
                    side = item['side'].lower()
                    level = int(item['level'])
                    
                    row[f'{side}{level}_price'] = item['price']
                    row[f'{side}{level}_volume'] = item['volume']
                
                pivot_data.append(row)
            
            result = pd.DataFrame(pivot_data)
            
            if not result.empty:
                result = result.set_index('timestamp')
            
            return result
            
        except Exception as e:
            logger.error(f"透视订单簿数据失败: {e}")
            return pd.DataFrame()
    
    def get_factor_stats(self) -> Dict[str, Any]:
        """获取因子统计信息"""
        stats = {
            'total_factors': len(self.factors),
            'by_category': {}
        }
        
        for category in ['price', 'volume', 'technical', 'orderflow', 'composite']:
            factors = self.get_factors_by_category(category)
            stats['by_category'][category] = {
                'count': len(factors),
                'names': list(factors.keys())
            }
        
        return stats


