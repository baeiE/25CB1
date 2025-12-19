#!/usr/bin/env python
# coding: utf-8
"""
新增高频微观结构因子

包含10个新增因子：
1. OFI - 订单流失衡
2. VPIN - 成交量同步概率
3. TradeImbalance - 成交不平衡
4. SpreadChange - 价差变化
5. DepthImbalance - 深度不平衡
6. MicroPrice - 微观价格
7. OrderBookSlope - 订单簿斜率
8. TickDirection - 价格跳动方向
9. TradeSizeCluster - 成交聚类
10. PriceImpact - 价格冲击

作者: AI助手
日期: 2025-12-10
"""

import pandas as pd
import numpy as np
from typing import Optional, Dict, List, Tuple
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)


@dataclass
class FactorResult:
    """因子计算结果"""
    name: str
    value: float
    timestamp: pd.Timestamp
    raw_data: Optional[Dict] = None


class BaseFactor:
    """因子基类"""
    
    def __init__(self, name: str, params: Optional[Dict] = None):
        self.name = name
        self.params = params or {}
        self.window = self.params.get('window', 20)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算因子值，子类实现"""
        raise NotImplementedError
    
    def rolling_zscore(self, series: pd.Series, window: int = 60, clip_std: float = 3.0) -> pd.Series:
        """滚动Z-score标准化"""
        mean = series.rolling(window=window, min_periods=1).mean()
        std = series.rolling(window=window, min_periods=1).std()
        std = std.replace(0, 1)  # 避免除零
        zscore = (series - mean) / std
        return zscore.clip(-clip_std, clip_std)


class OFIFactor(BaseFactor):
    """
    订单流失衡因子 (Order Flow Imbalance)
    
    计算公式: OFI = Σ(ΔBid_vol - ΔAsk_vol)
    
    当买盘挂单增加多于卖盘时，OFI为正，预示价格上涨
    
    数据源: L10 (十档挂单)
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("OFI", params)
        self.window = self.params.get('window', 10)
        self.zscore_window = self.params.get('zscore_window', 60)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算OFI
        
        data需要包含:
        - bid_volumes: 买盘各档位量 (list或多列)
        - ask_volumes: 卖盘各档位量 (list或多列)
        """
        if len(data) < 2:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        # 尝试获取买卖盘总量
        bid_total = self._get_side_total(data, 'bid')
        ask_total = self._get_side_total(data, 'ask')
        
        if bid_total is None or ask_total is None:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        # 计算变化量
        delta_bid = bid_total.diff()
        delta_ask = ask_total.diff()
        
        # OFI = 累积(买盘变化 - 卖盘变化)
        ofi_raw = (delta_bid - delta_ask).rolling(window=self.window, min_periods=1).sum()
        
        # Z-score标准化
        result = self.rolling_zscore(ofi_raw, window=self.zscore_window)
        result.name = self.name
        return result
    
    def _get_side_total(self, data: pd.DataFrame, side: str) -> Optional[pd.Series]:
        """获取买/卖盘总量"""
        # 尝试不同的列名格式
        patterns = [
            f'{side}_total',
            f'{side}1_quantity',
            f'{side}_volume',
        ]
        
        for pattern in patterns:
            if pattern in data.columns:
                return data[pattern]
        
        # 尝试累加多档
        total = None
        for i in range(1, 11):
            col = f'{side}{i}_quantity'
            if col in data.columns:
                if total is None:
                    total = data[col].fillna(0)
                else:
                    total = total + data[col].fillna(0)
        
        return total


class VPINFactor(BaseFactor):
    """
    成交量同步概率因子 (Volume-synchronized Probability of Informed Trading)
    
    计算公式: VPIN = |Buy_vol - Sell_vol| / Total_vol
    
    衡量知情交易者的活跃程度，值越高表示市场信息不对称越严重
    
    数据源: L2 (逐笔成交)
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("VPIN", params)
        self.window = self.params.get('window', 50)
        self.zscore_window = self.params.get('zscore_window', 100)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算VPIN
        
        data需要包含:
        - trade_quantity: 成交量
        - trade_type: 交易方向 (B/S) 或用价格变化推断
        """
        if len(data) < 5:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        volume_col = self._find_column(data, ['trade_quantity', 'volume', 'l2_volume'])
        if volume_col is None:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        volume = data[volume_col].fillna(0)
        
        # 判断买卖方向
        buy_volume, sell_volume = self._classify_trades(data, volume)
        
        # 滚动计算VPIN
        buy_sum = buy_volume.rolling(window=self.window, min_periods=1).sum()
        sell_sum = sell_volume.rolling(window=self.window, min_periods=1).sum()
        total_sum = volume.rolling(window=self.window, min_periods=1).sum()
        
        # 避免除零
        total_sum = total_sum.replace(0, 1)
        
        vpin_raw = (buy_sum - sell_sum).abs() / total_sum
        
        # Z-score标准化
        result = self.rolling_zscore(vpin_raw, window=self.zscore_window)
        result.name = self.name
        return result
    
    def _classify_trades(self, data: pd.DataFrame, volume: pd.Series) -> Tuple[pd.Series, pd.Series]:
        """分类买卖成交"""
        # 尝试使用trade_type
        if 'trade_type' in data.columns:
            is_buy = data['trade_type'].isin(['B', 'BUY', 1, '1'])
            return volume * is_buy, volume * (~is_buy)
        
        # 使用价格变化推断
        price_col = self._find_column(data, ['trade_price', 'price', 'l2_price', 'latest_price'])
        if price_col:
            price_change = data[price_col].diff()
            is_buy = price_change >= 0
            return volume * is_buy, volume * (~is_buy)
        
        # 无法分类，假设均分
        return volume * 0.5, volume * 0.5
    
    def _find_column(self, data: pd.DataFrame, candidates: List[str]) -> Optional[str]:
        """查找存在的列名"""
        for col in candidates:
            if col in data.columns:
                return col
        return None


class TradeImbalanceFactor(BaseFactor):
    """
    成交不平衡因子
    
    计算公式: TradeImbalance = (Buy_count - Sell_count) / Total_count
    
    衡量买卖成交笔数的不平衡程度
    
    数据源: L2
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("TradeImbalance", params)
        self.window = self.params.get('window', 30)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算成交不平衡"""
        if len(data) < 5:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        # 判断买卖方向
        if 'trade_type' in data.columns:
            is_buy = data['trade_type'].isin(['B', 'BUY', 1, '1']).astype(int)
        else:
            # 使用价格变化推断
            price_col = self._find_column(data, ['trade_price', 'price', 'l2_price'])
            if price_col:
                is_buy = (data[price_col].diff() >= 0).astype(int)
            else:
                return pd.Series(0.0, index=data.index, name=self.name)
        
        # 计算买卖笔数
        buy_count = is_buy.rolling(window=self.window, min_periods=1).sum()
        total_count = pd.Series(1, index=data.index).rolling(window=self.window, min_periods=1).sum()
        sell_count = total_count - buy_count
        
        # 计算不平衡
        imbalance = (buy_count - sell_count) / total_count.replace(0, 1)
        
        result = self.rolling_zscore(imbalance, window=60)
        result.name = self.name
        return result
    
    def _find_column(self, data: pd.DataFrame, candidates: List[str]) -> Optional[str]:
        for col in candidates:
            if col in data.columns:
                return col
        return None


class SpreadChangeFactor(BaseFactor):
    """
    价差变化因子
    
    计算公式: SpreadChange = Δ(Ask1 - Bid1)
    
    价差扩大可能预示流动性紧张或波动性增加
    
    数据源: L10
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("SpreadChange", params)
        self.window = self.params.get('window', 10)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算价差变化"""
        if len(data) < 2:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        # 获取买一卖一价格
        bid1 = self._find_column_value(data, ['bid1_price', 'bid_price', 'bid1'])
        ask1 = self._find_column_value(data, ['ask1_price', 'ask_price', 'ask1'])
        
        if bid1 is None or ask1 is None:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        # 计算价差
        spread = ask1 - bid1
        
        # 计算变化率
        spread_change = spread.pct_change()
        
        # 滚动平均
        result = spread_change.rolling(window=self.window, min_periods=1).mean()
        result = self.rolling_zscore(result, window=60)
        result.name = self.name
        return result
    
    def _find_column_value(self, data: pd.DataFrame, candidates: List[str]) -> Optional[pd.Series]:
        for col in candidates:
            if col in data.columns:
                return data[col]
        return None


class DepthImbalanceFactor(BaseFactor):
    """
    深度不平衡因子
    
    计算公式: DepthImbalance = (Bid_depth - Ask_depth) / Total_depth
    
    衡量买卖盘挂单深度的不平衡程度
    
    数据源: L10
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("DepthImbalance", params)
        self.levels = self.params.get('levels', 5)  # 使用前N档
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算深度不平衡"""
        if len(data) < 1:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        # 累加买卖盘深度
        bid_depth = pd.Series(0.0, index=data.index)
        ask_depth = pd.Series(0.0, index=data.index)
        
        for i in range(1, self.levels + 1):
            bid_col = f'bid{i}_quantity'
            ask_col = f'ask{i}_quantity'
            
            if bid_col in data.columns:
                bid_depth = bid_depth + data[bid_col].fillna(0)
            if ask_col in data.columns:
                ask_depth = ask_depth + data[ask_col].fillna(0)
        
        total_depth = bid_depth + ask_depth
        total_depth = total_depth.replace(0, 1)  # 避免除零
        
        imbalance = (bid_depth - ask_depth) / total_depth
        
        result = self.rolling_zscore(imbalance, window=60)
        result.name = self.name
        return result


class MicroPriceFactor(BaseFactor):
    """
    微观价格因子
    
    计算公式: MicroPrice = (Bid1 × Ask1_vol + Ask1 × Bid1_vol) / (Bid1_vol + Ask1_vol)
    
    比中间价更准确的公允价格估计
    
    数据源: L10
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("MicroPrice", params)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算微观价格"""
        if len(data) < 1:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        # 获取买一卖一价格和量
        bid1_price = data.get('bid1_price', data.get('bid_price', pd.Series(0, index=data.index)))
        ask1_price = data.get('ask1_price', data.get('ask_price', pd.Series(0, index=data.index)))
        bid1_vol = data.get('bid1_quantity', data.get('bid_volume', pd.Series(1, index=data.index)))
        ask1_vol = data.get('ask1_quantity', data.get('ask_volume', pd.Series(1, index=data.index)))
        
        # 计算加权中间价
        total_vol = bid1_vol + ask1_vol
        total_vol = total_vol.replace(0, 1)
        
        micro_price = (bid1_price * ask1_vol + ask1_price * bid1_vol) / total_vol
        
        # 计算与中间价的偏离
        mid_price = (bid1_price + ask1_price) / 2
        mid_price = mid_price.replace(0, 1)
        
        deviation = (micro_price - mid_price) / mid_price * 10000  # 基点
        
        result = self.rolling_zscore(deviation, window=60)
        result.name = self.name
        return result


class OrderBookSlopeFactor(BaseFactor):
    """
    订单簿斜率因子
    
    计算挂单量随价格距离的衰减速度
    斜率越陡峭，说明挂单集中在价格附近，流动性好
    
    数据源: L10
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("OrderBookSlope", params)
        self.levels = self.params.get('levels', 5)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算订单簿斜率"""
        if len(data) < 1:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        results = []
        
        for idx in range(len(data)):
            row = data.iloc[idx]
            
            # 获取各档位量
            bid_vols = []
            ask_vols = []
            
            for i in range(1, self.levels + 1):
                bid_col = f'bid{i}_quantity'
                ask_col = f'ask{i}_quantity'
                
                if bid_col in data.columns:
                    bid_vols.append(row.get(bid_col, 0) or 0)
                if ask_col in data.columns:
                    ask_vols.append(row.get(ask_col, 0) or 0)
            
            # 计算斜率（简单线性回归）
            if len(bid_vols) >= 2 and sum(bid_vols) > 0:
                x = np.arange(len(bid_vols))
                bid_slope = np.polyfit(x, bid_vols, 1)[0] if sum(bid_vols) > 0 else 0
            else:
                bid_slope = 0
            
            if len(ask_vols) >= 2 and sum(ask_vols) > 0:
                x = np.arange(len(ask_vols))
                ask_slope = np.polyfit(x, ask_vols, 1)[0] if sum(ask_vols) > 0 else 0
            else:
                ask_slope = 0
            
            # 买卖盘斜率差异
            slope_diff = bid_slope - ask_slope
            results.append(slope_diff)
        
        result = pd.Series(results, index=data.index)
        result = self.rolling_zscore(result, window=60)
        result.name = self.name
        return result


class TickDirectionFactor(BaseFactor):
    """
    价格跳动方向因子
    
    计算连续同向价格跳动的次数
    连续上涨跳动越多，动量越强
    
    数据源: L2
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("TickDirection", params)
        self.window = self.params.get('window', 20)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算价格跳动方向"""
        if len(data) < 2:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        # 获取价格
        price_col = None
        for col in ['trade_price', 'price', 'l2_price', 'latest_price']:
            if col in data.columns:
                price_col = col
                break
        
        if price_col is None:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        price = data[price_col]
        
        # 计算价格变化方向
        direction = np.sign(price.diff())
        
        # 计算连续同向跳动
        up_streak = pd.Series(0.0, index=data.index)
        down_streak = pd.Series(0.0, index=data.index)
        
        current_up = 0
        current_down = 0
        
        for i in range(len(direction)):
            if direction.iloc[i] > 0:
                current_up += 1
                current_down = 0
            elif direction.iloc[i] < 0:
                current_down += 1
                current_up = 0
            
            up_streak.iloc[i] = current_up
            down_streak.iloc[i] = current_down
        
        # 净跳动方向
        net_direction = up_streak - down_streak
        
        result = self.rolling_zscore(net_direction, window=60)
        result.name = self.name
        return result


class TradeSizeClusterFactor(BaseFactor):
    """
    成交聚类因子
    
    计算大单连续出现的频率
    大单聚集可能预示机构行为
    
    数据源: L2
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("TradeSizeCluster", params)
        self.big_order_threshold = self.params.get('big_order_threshold', 100000)  # 大单阈值(元)
        self.window = self.params.get('window', 20)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算成交聚类"""
        if len(data) < 5:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        # 获取成交金额
        amount = self._get_amount(data)
        if amount is None:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        # 标记大单
        is_big = (amount > self.big_order_threshold).astype(int)
        
        # 计算连续大单
        cluster_count = pd.Series(0, index=data.index)
        current_cluster = 0
        
        for i in range(len(is_big)):
            if is_big.iloc[i]:
                current_cluster += 1
            else:
                current_cluster = 0
            cluster_count.iloc[i] = current_cluster
        
        # 滚动窗口内的大单聚类程度
        cluster_sum = cluster_count.rolling(window=self.window, min_periods=1).sum()
        
        result = self.rolling_zscore(cluster_sum, window=60)
        result.name = self.name
        return result
    
    def _get_amount(self, data: pd.DataFrame) -> Optional[pd.Series]:
        """获取成交金额"""
        if 'amount' in data.columns:
            return data['amount']
        
        # 尝试计算
        price_col = None
        vol_col = None
        
        for col in ['trade_price', 'price', 'l2_price']:
            if col in data.columns:
                price_col = col
                break
        
        for col in ['trade_quantity', 'volume', 'l2_volume']:
            if col in data.columns:
                vol_col = col
                break
        
        if price_col and vol_col:
            return data[price_col] * data[vol_col]
        
        return None


class PriceImpactFactor(BaseFactor):
    """
    价格冲击因子
    
    计算单位成交量导致的价格变化
    价格冲击大说明流动性差
    
    数据源: L2
    """
    
    def __init__(self, params: Optional[Dict] = None):
        super().__init__("PriceImpact", params)
        self.window = self.params.get('window', 20)
    
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算价格冲击"""
        if len(data) < 5:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        # 获取价格和成交量
        price_col = None
        vol_col = None
        
        for col in ['trade_price', 'price', 'l2_price', 'latest_price']:
            if col in data.columns:
                price_col = col
                break
        
        for col in ['trade_quantity', 'volume', 'l2_volume']:
            if col in data.columns:
                vol_col = col
                break
        
        if price_col is None or vol_col is None:
            return pd.Series(0.0, index=data.index, name=self.name)
        
        price = data[price_col]
        volume = data[vol_col].replace(0, 1)
        
        # 计算价格变化率
        price_change = price.pct_change().abs()
        
        # 价格冲击 = 价格变化率 / 成交量
        impact = price_change / volume * 1000000  # 归一化
        
        # 滚动平均
        impact_ma = impact.rolling(window=self.window, min_periods=1).mean()
        
        result = self.rolling_zscore(impact_ma, window=60)
        result.name = self.name
        return result


class NewFactorCalculator:
    """
    新因子计算器
    
    统一管理和计算所有新增因子
    """
    
    FACTOR_CLASSES = {
        'OFI': OFIFactor,
        'VPIN': VPINFactor,
        'TradeImbalance': TradeImbalanceFactor,
        'SpreadChange': SpreadChangeFactor,
        'DepthImbalance': DepthImbalanceFactor,
        'MicroPrice': MicroPriceFactor,
        'OrderBookSlope': OrderBookSlopeFactor,
        'TickDirection': TickDirectionFactor,
        'TradeSizeCluster': TradeSizeClusterFactor,
        'PriceImpact': PriceImpactFactor,
    }
    
    def __init__(self, params: Optional[Dict] = None):
        self.params = params or {}
        self.factors = {}
        self._init_factors()
    
    def _init_factors(self):
        """初始化所有因子"""
        for name, cls in self.FACTOR_CLASSES.items():
            factor_params = self.params.get(name, {})
            self.factors[name] = cls(factor_params)
    
    def calculate_all(self, data: pd.DataFrame) -> Dict[str, pd.Series]:
        """
        计算所有因子
        
        Args:
            data: 包含L1/L2/L10数据的DataFrame
            
        Returns:
            {因子名: 因子值Series}
        """
        results = {}
        
        for name, factor in self.factors.items():
            try:
                result = factor.calculate(data)
                results[name] = result
            except Exception as e:
                logger.warning(f"计算因子 {name} 失败: {e}")
                results[name] = pd.Series(0.0, index=data.index, name=name)
        
        return results
    
    def calculate_single(self, factor_name: str, data: pd.DataFrame) -> pd.Series:
        """
        计算单个因子
        
        Args:
            factor_name: 因子名称
            data: 数据
            
        Returns:
            因子值Series
        """
        if factor_name not in self.factors:
            raise ValueError(f"未知因子: {factor_name}")
        
        return self.factors[factor_name].calculate(data)
    
    def get_factor_info(self) -> List[Dict]:
        """获取所有因子信息"""
        info = []
        for name, factor in self.factors.items():
            info.append({
                'name': name,
                'class': factor.__class__.__name__,
                'params': factor.params
            })
        return info


# 便捷函数
def calculate_new_factors(data: pd.DataFrame, params: Optional[Dict] = None) -> Dict[str, pd.Series]:
    """
    计算所有新增因子
    
    Args:
        data: 市场数据DataFrame
        params: 因子参数
        
    Returns:
        {因子名: 因子值Series}
    """
    calculator = NewFactorCalculator(params)
    return calculator.calculate_all(data)


if __name__ == '__main__':
    # 测试代码
    print("新增因子模块测试")
    
    # 创建模拟数据
    np.random.seed(42)
    n = 100
    
    test_data = pd.DataFrame({
        'timestamp': pd.date_range('2025-01-01 09:30:00', periods=n, freq='1s'),
        'trade_price': 100 + np.cumsum(np.random.randn(n) * 0.1),
        'trade_quantity': np.random.randint(100, 10000, n),
        'bid1_price': 100 + np.cumsum(np.random.randn(n) * 0.1) - 0.01,
        'ask1_price': 100 + np.cumsum(np.random.randn(n) * 0.1) + 0.01,
        'bid1_quantity': np.random.randint(1000, 50000, n),
        'ask1_quantity': np.random.randint(1000, 50000, n),
        'bid2_quantity': np.random.randint(500, 30000, n),
        'ask2_quantity': np.random.randint(500, 30000, n),
        'bid3_quantity': np.random.randint(300, 20000, n),
        'ask3_quantity': np.random.randint(300, 20000, n),
    })
    
    # 计算因子
    calculator = NewFactorCalculator()
    results = calculator.calculate_all(test_data)
    
    print("\n计算结果：")
    for name, series in results.items():
        print(f"  {name}: mean={series.mean():.4f}, std={series.std():.4f}")
    
    print("\n测试完成！")

