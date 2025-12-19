#!/usr/bin/env python
# coding: utf-8
"""
因子基类 (重构版)
所有因子都继承此基类

重构目标：
- 移除过度压缩的sigmoid/minmax归一化
- 使用滚动Z-score保留数据区分度
- 输出值域扩大到约 [-3, +3] 范围
"""
from abc import ABC, abstractmethod
import pandas as pd
import numpy as np
from typing import Optional, Dict, Any, Union
import logging
import yaml
from pathlib import Path

logger = logging.getLogger(__name__)

# 全局参数配置缓存
_GLOBAL_PARAMS_CACHE = None
_GLOBAL_PARAMS_FILE = None

def set_global_params_file(file_path: str):
    """设置全局参数配置文件路径"""
    global _GLOBAL_PARAMS_FILE
    _GLOBAL_PARAMS_FILE = Path(file_path)
    logger.info(f"Set global params file: {_GLOBAL_PARAMS_FILE}")
    
def load_global_params(force_reload: bool = False) -> Dict:
    """
    加载全局参数配置
    
    Args:
        force_reload: 强制重新加载
    
    Returns:
        参数配置字典
    """
    global _GLOBAL_PARAMS_CACHE, _GLOBAL_PARAMS_FILE
    
    if _GLOBAL_PARAMS_CACHE is not None and not force_reload:
        return _GLOBAL_PARAMS_CACHE
    
    # 确定配置文件路径
    if _GLOBAL_PARAMS_FILE is None:
        # 默认路径：从当前文件向上找到项目根目录
        # base.py -> factors -> backend -> module3_factor -> src -> 项目根目录
        current_file = Path(__file__).resolve()
        # 向上5级到达项目根目录
        project_root = current_file.parent.parent.parent.parent.parent
        _GLOBAL_PARAMS_FILE = project_root / 'configs' / 'factor_parameters.yaml'
    
    try:
        if not _GLOBAL_PARAMS_FILE.exists():
            logger.warning(f"Global params file not found: {_GLOBAL_PARAMS_FILE}")
            _GLOBAL_PARAMS_CACHE = {}
            return _GLOBAL_PARAMS_CACHE
            
        with open(_GLOBAL_PARAMS_FILE, 'r', encoding='utf-8') as f:
            _GLOBAL_PARAMS_CACHE = yaml.safe_load(f)
        logger.info(f"Loaded global params from: {_GLOBAL_PARAMS_FILE}")
        return _GLOBAL_PARAMS_CACHE
    except Exception as e:
        logger.warning(f"Failed to load global params from {_GLOBAL_PARAMS_FILE}: {e}")
        _GLOBAL_PARAMS_CACHE = {}
        return _GLOBAL_PARAMS_CACHE


class Factor(ABC):
    """因子基类"""
    
    # 默认放大系数（让因子值有更大的区分度）
    DEFAULT_AMPLIFICATION = 100.0
    
    def __init__(self, name: str, category: str, params: Optional[Dict[str, Any]] = None):
        """
        初始化因子
        
        Args:
            name: 因子名称
            category: 因子类别（price/volume/technical/orderflow/composite/surge）
            params: 因子参数字典（如果为None，则从全局配置文件加载）
        """
        self.name = name
        self.category = category
        self.logger = logging.getLogger(f"{__name__}.{name}")
        
        # 加载参数：优先使用传入的params，否则从全局配置加载
        if params is None:
            params = self._load_params_from_config()
        
        self.params = params or {}
        
        # 子类可以重写此方法来应用参数到实例属性
        self._apply_params()
        
        # 声明因子需要的数据源
        self.required_sources = self.get_required_sources()
    
    def _load_params_from_config(self) -> Dict:
        """
        从全局配置文件加载本因子的参数
        
        Returns:
            参数字典，如果配置文件中没有则返回空字典
        """
        try:
            global_params = load_global_params()
            if self.name in global_params:
                factor_params = global_params[self.name]
                self.logger.debug(f"Loaded params for {self.name}: {factor_params}")
                return factor_params
            else:
                self.logger.debug(f"No params found in config for {self.name}, using defaults")
                return {}
        except Exception as e:
            self.logger.warning(f"Failed to load params for {self.name}: {e}")
            return {}
    
    def _apply_params(self):
        """
        将params字典中的参数应用到实例属性
        子类应该重写此方法来应用自己的参数
        
        默认实现：不做任何操作
        """
        pass
    
    def get_required_sources(self) -> list:
        """
        返回因子需要的数据源
        
        Returns:
            List[str]: 如 ['L1'], ['L2', 'L10'], ['L1', 'L2']等
        """
        # 默认只需要L1
        return ['L1']
    
    @abstractmethod
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算因子值
        
        Args:
            data: 输入数据DataFrame，至少包含timestamp列
        
        Returns:
            pd.Series，索引为timestamp，值为因子值
        """
        pass
    
    def get_min_periods(self) -> int:
        """
        获取最小所需数据条数
        
        Returns:
            最小数据条数
        """
        return 20  # 默认值
    
    def validate_data(self, data: pd.DataFrame, required_columns: list) -> bool:
        """
        验证数据是否包含必需列
        
        Args:
            data: 输入数据
            required_columns: 必需列列表
        
        Returns:
            True if valid, False otherwise
        """
        missing = [col for col in required_columns if col not in data.columns]
        if missing:
            self.logger.error(f"数据缺少必需列: {missing}")
            return False
        return True
    
    def rolling_zscore(self, series: pd.Series, window: int = 60, 
                       min_periods: int = 10, clip_std: float = 3.0) -> pd.Series:
        """
        滚动Z-score标准化（推荐方法）
        
        相比全局zscore，滚动zscore：
        1. 能适应局部统计特性
        2. 不会被历史异常值影响
        3. 保留时序信息
        
        Args:
            series: 输入序列
            window: 滚动窗口大小
            min_periods: 最小有效数据点数
            clip_std: 截断标准差倍数（防止极端值）
        
        Returns:
            Z-score标准化后的序列，值域约[-3, +3]
        """
        if series.empty:
            return series
        
        # 计算滚动均值和标准差
        rolling_mean = series.rolling(window=window, min_periods=min_periods).mean()
        rolling_std = series.rolling(window=window, min_periods=min_periods).std()
        
        # 避免除以0，用全局标准差填充
        global_std = series.std()
        if global_std == 0 or pd.isna(global_std):
            global_std = 1.0
        rolling_std = rolling_std.replace(0, global_std).fillna(global_std)
        
        # 计算Z-score
        zscore = (series - rolling_mean) / rolling_std
        
        # 软截断（tanh方式），保持连续性但限制极端值
        if clip_std > 0:
            zscore = zscore.clip(lower=-clip_std, upper=clip_std)
        
        return zscore
    
    def amplify(self, series: pd.Series, factor: float = None) -> pd.Series:
        """
        放大因子值，增加区分度
        
        Args:
            series: 输入序列
            factor: 放大系数，默认使用类变量DEFAULT_AMPLIFICATION
        
        Returns:
            放大后的序列
        """
        if factor is None:
            factor = self.DEFAULT_AMPLIFICATION
        return series * factor
    
    def normalize(self, series: pd.Series, method: str = 'rolling_zscore', 
                  window: int = 60, clip_std: float = 3.0) -> pd.Series:
        """
        归一化因子值（重构版，默认使用滚动Z-score）
        
        Args:
            series: 输入序列
            method: 归一化方法
                - 'rolling_zscore': 滚动Z-score（推荐，输出约[-3, +3]）
                - 'zscore': 全局Z-score标准化
                - 'raw': 不归一化，保留原始值
                - 'minmax': 映射到[0, 1]（不推荐，会压缩区分度）
                - 'sigmoid': sigmoid映射（不推荐，会压缩到0.5附近）
            window: 滚动窗口大小（仅rolling_zscore使用）
            clip_std: 截断标准差倍数
        
        Returns:
            归一化后的序列
        """
        if series.empty:
            return series
        
        valid_series = series.dropna()
        if len(valid_series) == 0:
            return series
        
        if method == 'rolling_zscore':
            return self.rolling_zscore(series, window=window, clip_std=clip_std)
        
        elif method == 'zscore':
            mean = valid_series.mean()
            std = valid_series.std()
            if std == 0 or pd.isna(std):
                return pd.Series(0, index=series.index)
            normalized = (series - mean) / std
            if clip_std > 0:
                normalized = normalized.clip(lower=-clip_std, upper=clip_std)
            return normalized
        
        elif method == 'raw' or method == 'none':
            return series
        
        elif method == 'minmax':
            # 不推荐：会压缩区分度
            min_val = valid_series.min()
            max_val = valid_series.max()
            if max_val == min_val:
                return pd.Series(0.5, index=series.index)
            normalized = (series - min_val) / (max_val - min_val)
            return normalized
        
        elif method == 'sigmoid':
            # 不推荐：会压缩到0.5附近
            mean = valid_series.mean()
            std = valid_series.std()
            if std == 0 or pd.isna(std):
                return pd.Series(0.5, index=series.index)
            zscore = (series - mean) / std
            normalized = 1.0 / (1.0 + np.exp(-zscore))
            return normalized
        
        else:
            self.logger.warning(f"未知归一化方法: {method}，使用rolling_zscore")
            return self.rolling_zscore(series, window=window, clip_std=clip_std)
    
    def handle_outliers(self, series: pd.Series, method: str = 'soft_clip',
                        quantile: float = 0.99, max_std: float = 4.0) -> pd.Series:
        """
        处理异常值（改进版，避免过度压缩）
        
        Args:
            series: 输入序列
            method: 处理方法
                - 'soft_clip': 软截断，基于标准差
                - 'quantile': 分位数截断
                - 'winsorize': 温莎化（用边界值替换）
            quantile: 截断分位数（仅quantile方法）
            max_std: 最大标准差倍数（仅soft_clip方法）
        
        Returns:
            处理后的序列
        """
        if series.empty:
            return series
        
        valid_series = series.dropna()
        if len(valid_series) == 0:
            return series
        
        if method == 'soft_clip':
            # 基于标准差的软截断
            mean = valid_series.mean()
            std = valid_series.std()
            if std == 0 or pd.isna(std):
                return series
            upper = mean + max_std * std
            lower = mean - max_std * std
            return series.clip(lower=lower, upper=upper)
        
        elif method == 'quantile':
            upper_limit = valid_series.quantile(quantile)
            lower_limit = valid_series.quantile(1 - quantile)
            return series.clip(lower=lower_limit, upper=upper_limit)
        
        elif method == 'winsorize':
            upper_limit = valid_series.quantile(quantile)
            lower_limit = valid_series.quantile(1 - quantile)
            result = series.copy()
            result[result > upper_limit] = upper_limit
            result[result < lower_limit] = lower_limit
            return result
        
        else:
            return series
    
    def safe_divide(self, numerator: Union[pd.Series, float], 
                    denominator: Union[pd.Series, float],
                    fill_value: float = 0.0) -> pd.Series:
        """
        安全除法，处理除以0的情况
        
        Args:
            numerator: 分子
            denominator: 分母
            fill_value: 除以0时的填充值
        
        Returns:
            除法结果
        """
        if isinstance(denominator, pd.Series):
            result = numerator / denominator.replace(0, np.nan)
            return result.fillna(fill_value)
        else:
            if denominator == 0:
                if isinstance(numerator, pd.Series):
                    return pd.Series(fill_value, index=numerator.index)
                return fill_value
            return numerator / denominator
    
    def log_transform(self, series: pd.Series, base: float = np.e,
                      add_const: float = 1.0) -> pd.Series:
        """
        对数变换，处理偏态分布
        
        Args:
            series: 输入序列
            base: 对数底数
            add_const: 加常数（处理0值）
        
        Returns:
            对数变换后的序列
        """
        if series.empty:
            return series
        
        # 确保值为正
        shifted = series + add_const
        shifted = shifted.clip(lower=1e-10)
        
        if base == np.e:
            return np.log(shifted)
        else:
            return np.log(shifted) / np.log(base)
    
    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name='{self.name}', category='{self.category}')"


class PriceFactor(Factor):
    """价格类因子基类"""
    
    # 价格因子的放大系数（收益率通常很小，需要放大）
    DEFAULT_AMPLIFICATION = 100.0  # 1% -> 1.0
    
    def __init__(self, name: str, params: Optional[Dict[str, Any]] = None):
        super().__init__(name, 'price', params)


class VolumeFactor(Factor):
    """量能类因子基类"""
    
    def __init__(self, name: str, params: Optional[Dict[str, Any]] = None):
        super().__init__(name, 'volume', params)


class TechnicalFactor(Factor):
    """技术类因子基类"""
    
    def __init__(self, name: str, params: Optional[Dict[str, Any]] = None):
        super().__init__(name, 'technical', params)


class OrderFlowFactor(Factor):
    """订单流因子基类"""
    
    def __init__(self, name: str, params: Optional[Dict[str, Any]] = None):
        super().__init__(name, 'orderflow', params)


class CompositeFactor(Factor):
    """复合因子基类"""
    
    def __init__(self, name: str, params: Optional[Dict[str, Any]] = None):
        super().__init__(name, 'composite', params)
