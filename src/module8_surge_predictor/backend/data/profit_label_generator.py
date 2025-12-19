#!/usr/bin/env python
# coding: utf-8
"""
收益标签生成器 (Profit Label Generator)
生成直接用于收益预测的标签，替代分类标签

标签类型：
1. future_return: 未来N秒的收益率
2. future_volatility: 未来N秒的波动率
3. max_drawdown: 未来N秒的最大回撤
4. action_label: 交易动作标签 (0=持有, 1=买入, 2=卖出)
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, date, time
from typing import List, Tuple, Dict, Optional
import logging

logger = logging.getLogger(__name__)


class ProfitLabelGenerator:
    """
    收益标签生成器
    
    生成用于训练盈利导向模型的标签
    """
    
    def __init__(self, db_manager, config: dict):
        """
        Args:
            db_manager: 数据库管理器
            config: 标签配置
        """
        self.db = db_manager
        
        # 前瞻窗口配置
        self.lookforward_windows = config.get('lookforward_windows', [30, 60, 120])  # 秒
        self.primary_window = config.get('primary_window', 60)  # 主要预测窗口
        
        # 收益阈值（用于生成动作标签）
        self.buy_threshold = config.get('buy_threshold', 0.003)  # 0.3% 买入阈值
        self.sell_threshold = config.get('sell_threshold', -0.002)  # -0.2% 卖出阈值
        
        # 风险阈值
        self.max_drawdown_limit = config.get('max_drawdown_limit', 0.01)  # 1% 最大回撤限制
        self.volatility_limit = config.get('volatility_limit', 0.02)  # 2% 波动率限制
        
        # 量能配置
        self.volume_surge_ratio = config.get('volume_surge_ratio', 1.5)  # 量能突增倍数
        
        logger.info(f"初始化收益标签生成器:")
        logger.info(f"  前瞻窗口: {self.lookforward_windows}")
        logger.info(f"  买入阈值: {self.buy_threshold*100}%")
        logger.info(f"  卖出阈值: {self.sell_threshold*100}%")
    
    def generate_labels(
        self,
        symbol: str,
        timestamps: List[datetime],
        segment_info: Optional[List[Dict]] = None
    ) -> Dict[str, np.ndarray]:
        """
        为每个时间点生成收益标签
        
        Args:
            symbol: 标的代码
            timestamps: 时间戳列表
            segment_info: 片段信息（用于边界处理）
        
        Returns:
            dict: {
                'future_return': [N],
                'future_volatility': [N],
                'max_drawdown': [N],
                'action_label': [N],
                'risk_reward_ratio': [N],
                'valid_mask': [N] (True=有效样本)
            }
        """
        logger.info(f"生成收益标签: {symbol}, {len(timestamps)} 个时间点")
        
        n_samples = len(timestamps)
        
        # 初始化标签数组
        labels = {
            'future_return': np.zeros(n_samples, dtype=np.float32),
            'future_volatility': np.zeros(n_samples, dtype=np.float32),
            'max_drawdown': np.zeros(n_samples, dtype=np.float32),
            'max_profit': np.zeros(n_samples, dtype=np.float32),
            'action_label': np.zeros(n_samples, dtype=np.int64),
            'risk_reward_ratio': np.zeros(n_samples, dtype=np.float32),
            'valid_mask': np.ones(n_samples, dtype=bool)
        }
        
        # 批量获取行情数据以提高效率
        if timestamps:
            min_ts = min(timestamps)
            max_ts = max(timestamps) + timedelta(seconds=max(self.lookforward_windows) + 10)
            
            all_market_data = self._get_market_data_batch(symbol, min_ts, max_ts)
            
            if all_market_data.empty:
                logger.warning(f"标的 {symbol} 无行情数据")
                labels['valid_mask'][:] = False
                return labels
        
        for i, ts in enumerate(timestamps):
            try:
                # 检查是否在有效片段内
                if segment_info:
                    seg = segment_info[i]
                    forward_end = ts + timedelta(seconds=self.primary_window)
                    if forward_end > seg['end']:
                        labels['valid_mask'][i] = False
                        continue
                
                # 计算各项标签
                label_result = self._generate_single_label(
                    all_market_data, ts, self.primary_window
                )
                
                if label_result is None:
                    labels['valid_mask'][i] = False
                    continue
                
                labels['future_return'][i] = label_result['future_return']
                labels['future_volatility'][i] = label_result['volatility']
                labels['max_drawdown'][i] = label_result['max_drawdown']
                labels['max_profit'][i] = label_result['max_profit']
                labels['action_label'][i] = label_result['action_label']
                labels['risk_reward_ratio'][i] = label_result['risk_reward_ratio']
                
            except Exception as e:
                logger.debug(f"样本 {i} 标签生成失败: {e}")
                labels['valid_mask'][i] = False
            
            if (i + 1) % 1000 == 0:
                logger.info(f"  已处理: {i+1}/{n_samples}")
        
        # 统计
        valid_count = labels['valid_mask'].sum()
        buy_count = (labels['action_label'] == 1).sum()
        sell_count = (labels['action_label'] == 2).sum()
        
        logger.info(f"✓ 标签生成完成:")
        logger.info(f"  有效样本: {valid_count}/{n_samples}")
        logger.info(f"  买入信号: {buy_count} ({buy_count/max(valid_count, 1)*100:.1f}%)")
        logger.info(f"  卖出信号: {sell_count} ({sell_count/max(valid_count, 1)*100:.1f}%)")
        logger.info(f"  平均收益: {labels['future_return'][labels['valid_mask']].mean()*100:.3f}%")
        logger.info(f"  平均波动: {labels['future_volatility'][labels['valid_mask']].mean()*100:.3f}%")
        
        return labels
    
    def _generate_single_label(
        self,
        market_data: pd.DataFrame,
        timestamp: datetime,
        window_seconds: int
    ) -> Optional[Dict]:
        """
        为单个时间点生成标签
        
        Returns:
            dict or None
        """
        # 获取未来窗口数据
        end_time = timestamp + timedelta(seconds=window_seconds)
        
        future_data = market_data[
            (market_data.index >= timestamp) &
            (market_data.index <= end_time)
        ]
        
        if len(future_data) < 5:  # 至少需要5个数据点
            return None
        
        # 当前价格
        current_price = future_data['price'].iloc[0]
        if current_price <= 0:
            return None
        
        # 未来价格序列
        prices = future_data['price'].values
        
        # 计算收益率序列
        returns = (prices - current_price) / current_price
        
        # 1. 未来收益率（终点收益）
        future_return = returns[-1]
        
        # 2. 最大收益（最高点）
        max_profit = returns.max()
        
        # 3. 最大回撤
        cummax = np.maximum.accumulate(returns)
        drawdowns = cummax - returns
        max_drawdown = drawdowns.max()
        
        # 4. 波动率（收益率标准差）
        price_returns = np.diff(prices) / prices[:-1]
        volatility = np.std(price_returns) if len(price_returns) > 0 else 0
        
        # 5. 风险收益比
        risk_reward_ratio = max_profit / (max_drawdown + 1e-8)
        
        # 6. 动作标签
        action_label = self._determine_action(
            future_return, max_profit, max_drawdown, volatility, risk_reward_ratio
        )
        
        return {
            'future_return': future_return,
            'max_profit': max_profit,
            'max_drawdown': max_drawdown,
            'volatility': volatility,
            'risk_reward_ratio': risk_reward_ratio,
            'action_label': action_label
        }
    
    def _determine_action(
        self,
        future_return: float,
        max_profit: float,
        max_drawdown: float,
        volatility: float,
        risk_reward_ratio: float
    ) -> int:
        """
        确定交易动作标签
        
        Returns:
            0 = 持有（无信号）
            1 = 买入
            2 = 卖出
        """
        # 买入条件：
        # - 最大收益 > 买入阈值
        # - 最大回撤 < 限制
        # - 风险收益比 > 1.5
        if (max_profit > self.buy_threshold and
            max_drawdown < self.max_drawdown_limit and
            risk_reward_ratio > 1.5):
            return 1
        
        # 卖出条件：
        # - 未来收益 < 卖出阈值
        # - 或 最大回撤 > 限制
        if (future_return < self.sell_threshold or
            max_drawdown > self.max_drawdown_limit * 2):
            return 2
        
        # 其他情况：持有
        return 0
    
    def _get_market_data_batch(
        self,
        symbol: str,
        start_time: datetime,
        end_time: datetime
    ) -> pd.DataFrame:
        """
        批量获取行情数据
        
        Returns:
            DataFrame with 'price', 'volume' columns, indexed by timestamp
        """
        try:
            df = self.db.get_raw_market_data(symbol, start_time, end_time, level='L1')
            
            if df.empty:
                return pd.DataFrame()
            
            # 设置时间戳索引
            if 'timestamp' in df.columns:
                df = df.set_index('timestamp')
            
            # 确保有价格列
            if 'price' not in df.columns:
                if 'last_price' in df.columns:
                    df['price'] = df['last_price']
                elif 'close' in df.columns:
                    df['price'] = df['close']
            
            return df.sort_index()
            
        except Exception as e:
            logger.error(f"获取行情数据失败: {e}")
            return pd.DataFrame()
    
    def generate_multi_horizon_labels(
        self,
        symbol: str,
        timestamps: List[datetime],
        horizons: List[int] = [30, 60, 120, 300]
    ) -> Dict[str, Dict[str, np.ndarray]]:
        """
        生成多时间尺度的标签
        
        Args:
            horizons: 预测时间窗口列表（秒）
        
        Returns:
            dict: {
                'horizon_30': {'future_return': [...], ...},
                'horizon_60': {...},
                ...
            }
        """
        logger.info(f"生成多时间尺度标签: {symbol}, 时间窗口 {horizons}")
        
        all_labels = {}
        
        # 批量获取行情数据
        if timestamps:
            min_ts = min(timestamps)
            max_ts = max(timestamps) + timedelta(seconds=max(horizons) + 10)
            all_market_data = self._get_market_data_batch(symbol, min_ts, max_ts)
        else:
            return all_labels
        
        for horizon in horizons:
            horizon_labels = self._generate_labels_for_horizon(
                all_market_data, timestamps, horizon
            )
            all_labels[f'horizon_{horizon}'] = horizon_labels
            
            logger.info(f"  {horizon}s窗口: 平均收益 {horizon_labels['future_return'].mean()*100:.3f}%")
        
        return all_labels
    
    def _generate_labels_for_horizon(
        self,
        market_data: pd.DataFrame,
        timestamps: List[datetime],
        horizon: int
    ) -> Dict[str, np.ndarray]:
        """为特定时间窗口生成标签"""
        n_samples = len(timestamps)
        
        labels = {
            'future_return': np.zeros(n_samples, dtype=np.float32),
            'future_volatility': np.zeros(n_samples, dtype=np.float32),
            'max_profit': np.zeros(n_samples, dtype=np.float32),
            'max_drawdown': np.zeros(n_samples, dtype=np.float32),
            'valid_mask': np.ones(n_samples, dtype=bool)
        }
        
        for i, ts in enumerate(timestamps):
            result = self._generate_single_label(market_data, ts, horizon)
            
            if result is None:
                labels['valid_mask'][i] = False
                continue
            
            labels['future_return'][i] = result['future_return']
            labels['future_volatility'][i] = result['volatility']
            labels['max_profit'][i] = result['max_profit']
            labels['max_drawdown'][i] = result['max_drawdown']
        
        return labels
    
    def calculate_optimal_entry_exit(
        self,
        symbol: str,
        start_time: datetime,
        end_time: datetime,
        min_profit: float = 0.003
    ) -> List[Dict]:
        """
        计算最优入场和出场点
        用于生成理想交易标签
        
        Returns:
            List[Dict]: [
                {
                    'entry_time': datetime,
                    'exit_time': datetime,
                    'entry_price': float,
                    'exit_price': float,
                    'profit': float,
                    'duration': int (seconds)
                },
                ...
            ]
        """
        logger.info(f"计算最优交易点: {symbol}, {start_time} ~ {end_time}")
        
        # 获取行情数据
        market_data = self._get_market_data_batch(symbol, start_time, end_time)
        
        if market_data.empty or 'price' not in market_data.columns:
            return []
        
        prices = market_data['price'].values
        timestamps = market_data.index.tolist()
        
        if len(prices) < 10:
            return []
        
        # 找到所有局部低点和高点
        trades = []
        
        i = 0
        while i < len(prices) - 1:
            # 寻找买入点（局部低点）
            entry_idx = self._find_local_minimum(prices, i, window=30)
            
            if entry_idx >= len(prices) - 10:
                break
            
            entry_price = prices[entry_idx]
            
            # 寻找卖出点（最大收益点）
            exit_idx, max_price = self._find_exit_point(
                prices, entry_idx, min_profit, max_loss=0.01
            )
            
            if exit_idx > entry_idx:
                profit = (max_price - entry_price) / entry_price
                
                if profit > min_profit:
                    trades.append({
                        'entry_time': timestamps[entry_idx],
                        'exit_time': timestamps[exit_idx],
                        'entry_price': entry_price,
                        'exit_price': max_price,
                        'profit': profit,
                        'duration': (timestamps[exit_idx] - timestamps[entry_idx]).total_seconds()
                    })
            
            # 跳到下一个窗口
            i = max(entry_idx + 1, exit_idx + 1) if exit_idx > entry_idx else entry_idx + 30
        
        logger.info(f"  找到 {len(trades)} 个最优交易机会")
        
        return trades
    
    def _find_local_minimum(
        self,
        prices: np.ndarray,
        start_idx: int,
        window: int = 30
    ) -> int:
        """找到局部最小值点"""
        end_idx = min(start_idx + window * 2, len(prices))
        
        if end_idx <= start_idx + 5:
            return start_idx
        
        local_prices = prices[start_idx:end_idx]
        min_idx = np.argmin(local_prices)
        
        return start_idx + min_idx
    
    def _find_exit_point(
        self,
        prices: np.ndarray,
        entry_idx: int,
        min_profit: float,
        max_loss: float = 0.01,
        max_hold: int = 300
    ) -> Tuple[int, float]:
        """
        找到最优出场点
        
        Returns:
            (exit_idx, exit_price)
        """
        entry_price = prices[entry_idx]
        max_idx = min(entry_idx + max_hold, len(prices))
        
        best_exit_idx = entry_idx
        best_profit = 0
        peak_price = entry_price
        
        for i in range(entry_idx + 1, max_idx):
            current_price = prices[i]
            current_profit = (current_price - entry_price) / entry_price
            
            # 更新峰值
            if current_price > peak_price:
                peak_price = current_price
            
            # 检查止损
            drawdown = (peak_price - current_price) / peak_price
            if drawdown > max_loss:
                break
            
            # 更新最佳出场点
            if current_profit > best_profit:
                best_profit = current_profit
                best_exit_idx = i
        
        return best_exit_idx, prices[best_exit_idx] if best_exit_idx > entry_idx else entry_price
    
    def generate_trading_sequence_labels(
        self,
        symbol: str,
        timestamps: List[datetime],
        market_data: pd.DataFrame
    ) -> Dict[str, np.ndarray]:
        """
        生成交易序列标签（适合强化学习）
        
        每个时间点的标签包含：
        - 应该采取的最优动作
        - 该动作的预期收益
        - 当前持仓状态应该做什么
        
        Returns:
            dict: {
                'optimal_action': [N] (0=持有, 1=买入, 2=卖出)
                'expected_reward': [N]
                'state_value': [N] (状态价值估计)
            }
        """
        n_samples = len(timestamps)
        
        labels = {
            'optimal_action': np.zeros(n_samples, dtype=np.int64),
            'expected_reward': np.zeros(n_samples, dtype=np.float32),
            'state_value': np.zeros(n_samples, dtype=np.float32)
        }
        
        # 计算最优交易序列
        optimal_trades = self.calculate_optimal_entry_exit(
            symbol,
            min(timestamps),
            max(timestamps) + timedelta(seconds=300),
            min_profit=self.buy_threshold
        )
        
        # 为每个时间点标注
        for trade in optimal_trades:
            entry_time = trade['entry_time']
            exit_time = trade['exit_time']
            profit = trade['profit']
            
            # 找到对应的样本索引
            for i, ts in enumerate(timestamps):
                # 入场点附近：买入信号
                if abs((ts - entry_time).total_seconds()) < 5:
                    labels['optimal_action'][i] = 1  # 买入
                    labels['expected_reward'][i] = profit
                
                # 出场点附近：卖出信号
                elif abs((ts - exit_time).total_seconds()) < 5:
                    labels['optimal_action'][i] = 2  # 卖出
                    labels['expected_reward'][i] = profit
                
                # 持仓期间：状态价值 = 剩余收益
                elif entry_time < ts < exit_time:
                    # 计算剩余收益
                    elapsed = (ts - entry_time).total_seconds()
                    total_duration = (exit_time - entry_time).total_seconds()
                    remaining_ratio = 1 - elapsed / total_duration
                    labels['state_value'][i] = profit * remaining_ratio
        
        return labels


def create_profit_dataset(
    features: np.ndarray,
    labels: Dict[str, np.ndarray],
    filter_invalid: bool = True
) -> Tuple[np.ndarray, Dict[str, np.ndarray]]:
    """
    创建用于训练的数据集
    
    Args:
        features: [N, seq_len, num_factors]
        labels: 标签字典
        filter_invalid: 是否过滤无效样本
    
    Returns:
        filtered_features, filtered_labels
    """
    if filter_invalid and 'valid_mask' in labels:
        valid_mask = labels['valid_mask']
        
        filtered_features = features[valid_mask]
        filtered_labels = {
            key: value[valid_mask] if isinstance(value, np.ndarray) else value
            for key, value in labels.items()
        }
        
        logger.info(f"过滤后样本数: {len(filtered_features)} / {len(features)}")
        
        return filtered_features, filtered_labels
    
    return features, labels
