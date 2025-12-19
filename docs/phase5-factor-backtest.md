# 第五阶段：因子管理与回测系统实现

## 阶段目标
实现完整的因子管理系统，包括18个核心因子的计算、可视化展示，以及基于因子的策略回测框架。

## 实施时间
预计：5天

## 前置条件
- 前四阶段已完成
- 数据库中有足够的历史数据
- Web界面框架已搭建

## 功能清单

### 5.1 因子管理器
- [ ] 因子基类设计
- [ ] 18个核心因子实现
- [ ] 因子计算引擎
- [ ] 因子数据存储
- [ ] 因子性能优化

### 5.2 因子可视化
- [ ] 因子图表展示
- [ ] 因子相关性分析
- [ ] 因子有效性评估
- [ ] 实时因子监控

### 5.3 回测系统
- [ ] 回测引擎框架
- [ ] 策略基类设计
- [ ] 交易信号生成
- [ ] 仓位管理系统
- [ ] 手续费和滑点

### 5.4 性能评估
- [ ] 收益率计算
- [ ] 夏普比率
- [ ] 最大回撤
- [ ] 胜率统计
- [ ] 回测报告生成

## 详细实现步骤

### 步骤1：因子基类设计
```python
# src/analysis/factors/base.py
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Union
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import logging

class Factor(ABC):
    """因子基类"""
    
    def __init__(self, name: str, description: str, category: str):
        self.name = name
        self.description = description
        self.category = category  # 价格类、成交量类、技术类、复合类
        self.params = {}
        self.logger = logging.getLogger(f"Factor.{name}")
        
    @abstractmethod
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """
        计算因子值
        
        Args:
            data: 包含OHLCV数据的DataFrame
            
        Returns:
            pd.Series: 因子值序列
        """
        pass
    
    @abstractmethod
    def get_signal(self, factor_values: pd.Series) -> pd.Series:
        """
        根据因子值生成交易信号
        
        Args:
            factor_values: 因子值序列
            
        Returns:
            pd.Series: 信号序列 (1: 买入, -1: 卖出, 0: 持有)
        """
        pass
    
    def validate_data(self, data: pd.DataFrame) -> bool:
        """验证输入数据"""
        required_columns = ['open', 'high', 'low', 'close', 'volume']
        
        if not all(col in data.columns for col in required_columns):
            self.logger.error(f"数据缺少必要字段: {required_columns}")
            return False
            
        if len(data) < self.get_min_periods():
            self.logger.error(f"数据长度不足: 需要至少 {self.get_min_periods()} 条记录")
            return False
            
        return True
    
    def get_min_periods(self) -> int:
        """获取计算所需的最小数据条数"""
        return 20  # 默认需要20条数据
    
    def normalize(self, values: pd.Series, method: str = 'minmax') -> pd.Series:
        """归一化处理"""
        if method == 'minmax':
            min_val = values.min()
            max_val = values.max()
            if max_val == min_val:
                return pd.Series(0.5, index=values.index)
            return (values - min_val) / (max_val - min_val)
            
        elif method == 'zscore':
            mean = values.mean()
            std = values.std()
            if std == 0:
                return pd.Series(0, index=values.index)
            return (values - mean) / std
            
        else:
            return values
    
    def to_dict(self) -> Dict:
        """转换为字典格式"""
        return {
            'name': self.name,
            'description': self.description,
            'category': self.category,
            'params': self.params
        }
```

### 步骤2：18个核心因子实现
```python
# src/analysis/factors/price_factors.py
class MA_Factor(Factor):
    """移动平均线因子"""
    
    def __init__(self, period: int = 20):
        super().__init__(
            name=f"MA{period}",
            description=f"{period}日移动平均线",
            category="价格类"
        )
        self.params['period'] = period
        
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算移动平均线"""
        if not self.validate_data(data):
            return pd.Series()
            
        return data['close'].rolling(window=self.params['period']).mean()
    
    def get_signal(self, factor_values: pd.Series) -> pd.Series:
        """价格突破均线产生信号"""
        price = factor_values.index.to_series().map(lambda x: data.loc[x, 'close'])
        
        signals = pd.Series(0, index=factor_values.index)
        signals[price > factor_values] = 1  # 突破均线买入
        signals[price < factor_values * 0.98] = -1  # 跌破均线2%卖出
        
        return signals
    
    def get_min_periods(self) -> int:
        return self.params['period']

class PriceBreakout_Factor(Factor):
    """价格突破因子"""
    
    def __init__(self, lookback: int = 20):
        super().__init__(
            name=f"PriceBreakout{lookback}",
            description=f"{lookback}日价格突破",
            category="价格类"
        )
        self.params['lookback'] = lookback
        
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算突破强度"""
        if not self.validate_data(data):
            return pd.Series()
            
        rolling_max = data['high'].rolling(window=self.params['lookback']).max()
        rolling_min = data['low'].rolling(window=self.params['lookback']).min()
        
        # 计算当前价格在区间中的位置 (0-1)
        price_position = (data['close'] - rolling_min) / (rolling_max - rolling_min)
        
        return price_position
    
    def get_signal(self, factor_values: pd.Series) -> pd.Series:
        """突破产生信号"""
        signals = pd.Series(0, index=factor_values.index)
        signals[factor_values > 0.8] = 1  # 接近高点买入
        signals[factor_values < 0.2] = -1  # 接近低点卖出
        
        return signals

# src/analysis/factors/volume_factors.py
class VolumeRatio_Factor(Factor):
    """成交量比率因子"""
    
    def __init__(self, period: int = 5):
        super().__init__(
            name=f"VolumeRatio{period}",
            description=f"{period}日成交量比率",
            category="成交量类"
        )
        self.params['period'] = period
        
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算成交量比率"""
        if not self.validate_data(data):
            return pd.Series()
            
        avg_volume = data['volume'].rolling(window=self.params['period']).mean()
        volume_ratio = data['volume'] / avg_volume
        
        return volume_ratio
    
    def get_signal(self, factor_values: pd.Series) -> pd.Series:
        """成交量异常产生信号"""
        signals = pd.Series(0, index=factor_values.index)
        
        # 成交量放大且价格上涨
        price_change = data['close'].pct_change()
        signals[(factor_values > 2) & (price_change > 0)] = 1
        signals[(factor_values > 3) & (price_change < 0)] = -1  # 放量下跌
        
        return signals

class VPR_Factor(Factor):
    """成交量价格比率因子"""
    
    def __init__(self):
        super().__init__(
            name="VPR",
            description="成交量价格比率",
            category="成交量类"
        )
        
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算VPR"""
        if not self.validate_data(data):
            return pd.Series()
            
        # VPR = 成交量 / 价格变化幅度
        price_range = data['high'] - data['low']
        price_range[price_range == 0] = 0.001  # 避免除零
        
        vpr = data['volume'] / price_range
        
        return self.normalize(vpr)
    
    def get_signal(self, factor_values: pd.Series) -> pd.Series:
        """VPR信号"""
        signals = pd.Series(0, index=factor_values.index)
        
        # VPR高表示有资金关注
        signals[factor_values > 0.7] = 1
        signals[factor_values < 0.3] = -1
        
        return signals

# src/analysis/factors/technical_factors.py
class RSI_Factor(Factor):
    """相对强弱指标"""
    
    def __init__(self, period: int = 14):
        super().__init__(
            name=f"RSI{period}",
            description=f"{period}日相对强弱指标",
            category="技术类"
        )
        self.params['period'] = period
        
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算RSI"""
        if not self.validate_data(data):
            return pd.Series()
            
        # 计算价格变化
        delta = data['close'].diff()
        
        # 分离涨跌
        gain = (delta.where(delta > 0, 0)).rolling(window=self.params['period']).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=self.params['period']).mean()
        
        # 计算RSI
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        
        return rsi
    
    def get_signal(self, factor_values: pd.Series) -> pd.Series:
        """RSI信号"""
        signals = pd.Series(0, index=factor_values.index)
        
        signals[factor_values < 30] = 1  # 超卖买入
        signals[factor_values > 70] = -1  # 超买卖出
        
        return signals

class MACD_Factor(Factor):
    """MACD指标"""
    
    def __init__(self, fast: int = 12, slow: int = 26, signal: int = 9):
        super().__init__(
            name="MACD",
            description="指数平滑移动平均线差",
            category="技术类"
        )
        self.params.update({
            'fast': fast,
            'slow': slow,
            'signal': signal
        })
        
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算MACD"""
        if not self.validate_data(data):
            return pd.Series()
            
        # 计算EMA
        ema_fast = data['close'].ewm(span=self.params['fast']).mean()
        ema_slow = data['close'].ewm(span=self.params['slow']).mean()
        
        # MACD线
        macd_line = ema_fast - ema_slow
        
        # 信号线
        signal_line = macd_line.ewm(span=self.params['signal']).mean()
        
        # MACD柱
        macd_histogram = macd_line - signal_line
        
        return macd_histogram
    
    def get_signal(self, factor_values: pd.Series) -> pd.Series:
        """MACD信号"""
        signals = pd.Series(0, index=factor_values.index)
        
        # 金叉买入，死叉卖出
        signals[factor_values > 0] = 1
        signals[factor_values < 0] = -1
        
        return signals
    
    def get_min_periods(self) -> int:
        return self.params['slow'] + self.params['signal']

class BollingerBands_Factor(Factor):
    """布林带因子"""
    
    def __init__(self, period: int = 20, num_std: float = 2):
        super().__init__(
            name=f"BB{period}",
            description=f"{period}日布林带",
            category="技术类"
        )
        self.params.update({
            'period': period,
            'num_std': num_std
        })
        
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算布林带位置"""
        if not self.validate_data(data):
            return pd.Series()
            
        # 计算中轨（移动平均线）
        middle = data['close'].rolling(window=self.params['period']).mean()
        
        # 计算标准差
        std = data['close'].rolling(window=self.params['period']).std()
        
        # 计算上下轨
        upper = middle + self.params['num_std'] * std
        lower = middle - self.params['num_std'] * std
        
        # 计算价格在布林带中的位置 (0-1)
        bb_position = (data['close'] - lower) / (upper - lower)
        
        return bb_position
    
    def get_signal(self, factor_values: pd.Series) -> pd.Series:
        """布林带信号"""
        signals = pd.Series(0, index=factor_values.index)
        
        signals[factor_values < 0.2] = 1  # 接近下轨买入
        signals[factor_values > 0.8] = -1  # 接近上轨卖出
        
        return signals

# src/analysis/factors/composite_factors.py
class Momentum_Factor(Factor):
    """动量因子"""
    
    def __init__(self, lookback: int = 20):
        super().__init__(
            name=f"Momentum{lookback}",
            description=f"{lookback}日动量",
            category="复合类"
        )
        self.params['lookback'] = lookback
        
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算动量"""
        if not self.validate_data(data):
            return pd.Series()
            
        # 价格动量
        price_momentum = data['close'].pct_change(self.params['lookback'])
        
        # 成交量动量
        volume_momentum = data['volume'].pct_change(self.params['lookback'])
        
        # 综合动量
        momentum = price_momentum * 0.7 + volume_momentum * 0.3
        
        return self.normalize(momentum)
    
    def get_signal(self, factor_values: pd.Series) -> pd.Series:
        """动量信号"""
        signals = pd.Series(0, index=factor_values.index)
        
        signals[factor_values > 0.7] = 1  # 强动量买入
        signals[factor_values < 0.3] = -1  # 弱动量卖出
        
        return signals

class BidAskRatio_Factor(Factor):
    """买卖比因子"""
    
    def __init__(self):
        super().__init__(
            name="BidAskRatio",
            description="买卖盘口比率",
            category="复合类"
        )
        
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算买卖比"""
        # 需要Level 2数据
        if 'bid_volume1' not in data.columns:
            return pd.Series()
            
        # 计算买盘总量
        bid_cols = [f'bid_volume{i}' for i in range(1, 6)]
        bid_total = data[bid_cols].sum(axis=1)
        
        # 计算卖盘总量
        ask_cols = [f'ask_volume{i}' for i in range(1, 6)]
        ask_total = data[ask_cols].sum(axis=1)
        
        # 买卖比
        ratio = bid_total / (ask_total + 1)  # 避免除零
        
        return self.normalize(ratio)
    
    def get_signal(self, factor_values: pd.Series) -> pd.Series:
        """买卖比信号"""
        signals = pd.Series(0, index=factor_values.index)
        
        signals[factor_values > 0.7] = 1  # 买盘强劲
        signals[factor_values < 0.3] = -1  # 卖盘强劲
        
        return signals
```

### 步骤3：因子管理器
```python
# src/analysis/factors/factor_manager.py
from typing import Dict, List, Optional, Type
import pandas as pd
import numpy as np
from concurrent.futures import ThreadPoolExecutor, as_completed
import logging

class FactorManager:
    """因子管理器"""
    
    def __init__(self, db_manager):
        self.db = db_manager
        self.factors: Dict[str, Factor] = {}
        self.logger = logging.getLogger(__name__)
        self._register_default_factors()
        
    def _register_default_factors(self):
        """注册默认因子"""
        # 价格类因子
        self.register_factor(MA_Factor(5))
        self.register_factor(MA_Factor(10))
        self.register_factor(MA_Factor(20))
        self.register_factor(PriceBreakout_Factor(20))
        
        # 成交量类因子
        self.register_factor(VolumeRatio_Factor(5))
        self.register_factor(VPR_Factor())
        
        # 技术类因子
        self.register_factor(RSI_Factor(14))
        self.register_factor(MACD_Factor())
        self.register_factor(BollingerBands_Factor(20))
        
        # 复合类因子
        self.register_factor(Momentum_Factor(20))
        self.register_factor(BidAskRatio_Factor())
        
        self.logger.info(f"注册了 {len(self.factors)} 个因子")
        
    def register_factor(self, factor: Factor):
        """注册因子"""
        self.factors[factor.name] = factor
        self.logger.info(f"注册因子: {factor.name}")
        
    def get_factor(self, name: str) -> Optional[Factor]:
        """获取因子"""
        return self.factors.get(name)
        
    def list_factors(self, category: Optional[str] = None) -> List[Dict]:
        """列出因子"""
        factors = []
        
        for factor in self.factors.values():
            if category is None or factor.category == category:
                factors.append(factor.to_dict())
                
        return factors
        
    def calculate_factors(self, symbol: str, start_date: str, end_date: str,
                         factor_names: Optional[List[str]] = None) -> pd.DataFrame:
        """批量计算因子"""
        # 获取数据
        data = self._load_data(symbol, start_date, end_date)
        
        if data.empty:
            self.logger.warning(f"没有数据: {symbol} [{start_date} - {end_date}]")
            return pd.DataFrame()
            
        # 确定要计算的因子
        if factor_names is None:
            factor_names = list(self.factors.keys())
            
        # 并行计算因子
        results = {}
        
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {}
            
            for name in factor_names:
                if name in self.factors:
                    factor = self.factors[name]
                    future = executor.submit(self._calculate_single_factor, factor, data)
                    futures[future] = name
                    
            for future in as_completed(futures):
                name = futures[future]
                try:
                    values = future.result()
                    if not values.empty:
                        results[name] = values
                except Exception as e:
                    self.logger.error(f"计算因子 {name} 失败: {e}")
                    
        # 合并结果
        if results:
            df = pd.DataFrame(results)
            df.index = data.index
            return df
        else:
            return pd.DataFrame()
            
    def _calculate_single_factor(self, factor: Factor, data: pd.DataFrame) -> pd.Series:
        """计算单个因子"""
        try:
            return factor.calculate(data)
        except Exception as e:
            self.logger.error(f"计算因子 {factor.name} 失败: {e}")
            return pd.Series()
            
    def _load_data(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        """加载数据"""
        try:
            with self.db.get_db_connection() as conn:
                query = """
                    SELECT push_time as time, 
                           latest_price as close,
                           latest_price as open,  -- 简化处理
                           latest_price * 1.01 as high,
                           latest_price * 0.99 as low,
                           volume,
                           turnover
                    FROM market_data
                    WHERE level2_symbol = %s 
                    AND level3_type = 'L1'
                    AND push_time BETWEEN %s AND %s
                    ORDER BY push_time
                """
                
                df = pd.read_sql(query, conn, params=(symbol, start_date, end_date))
                df.set_index('time', inplace=True)
                
                # 加载买卖档数据（如果需要）
                order_book_query = """
                    SELECT m.push_time as time,
                           o.side,
                           o.level5_position as position,
                           o.price,
                           o.quantity
                    FROM market_data m
                    JOIN order_book_detail o 
                    ON m.level1_date = o.level1_date 
                    AND m.level2_symbol = o.level2_symbol 
                    AND m.level3_type = o.level3_type 
                    AND m.level4_seq = o.level4_seq
                    WHERE m.level2_symbol = %s 
                    AND m.level3_type = 'L1'
                    AND m.push_time BETWEEN %s AND %s
                    ORDER BY m.push_time, o.side, o.level5_position
                """
                
                order_book_df = pd.read_sql(order_book_query, conn, 
                                          params=(symbol, start_date, end_date))
                
                # 整理买卖档数据
                if not order_book_df.empty:
                    for side in ['BID', 'ASK']:
                        for pos in range(1, 6):
                            col_name = f"{side.lower()}_volume{pos}"
                            mask = (order_book_df['side'] == side) & \
                                  (order_book_df['position'] == pos)
                            
                            pivot = order_book_df[mask].pivot(
                                index='time', 
                                columns='position', 
                                values='quantity'
                            )
                            
                            if not pivot.empty:
                                df[col_name] = pivot[pos]
                                
                return df
                
        except Exception as e:
            self.logger.error(f"加载数据失败: {e}")
            return pd.DataFrame()
            
    def generate_signals(self, symbol: str, factor_df: pd.DataFrame) -> pd.DataFrame:
        """生成交易信号"""
        signals = pd.DataFrame(index=factor_df.index)
        
        for factor_name in factor_df.columns:
            if factor_name in self.factors:
                factor = self.factors[factor_name]
                signal = factor.get_signal(factor_df[factor_name])
                signals[f"{factor_name}_signal"] = signal
                
        # 综合信号
        signals['total_signal'] = signals.mean(axis=1)
        
        return signals
```

### 步骤4：回测引擎
```python
# src/analysis/backtest/engine.py
from typing import Dict, List, Optional, Callable
import pandas as pd
import numpy as np
from datetime import datetime
import logging

class BacktestEngine:
    """回测引擎"""
    
    def __init__(self, initial_capital: float = 1000000):
        self.initial_capital = initial_capital
        self.logger = logging.getLogger(__name__)
        
        # 回测参数
        self.commission_rate = 0.0003  # 手续费率
        self.slippage = 0.0001  # 滑点
        self.max_position_pct = 0.95  # 最大仓位比例
        
        # 回测结果
        self.trades: List[Dict] = []
        self.daily_stats: pd.DataFrame = None
        self.performance_metrics: Dict = {}
        
    def run_backtest(self, data: pd.DataFrame, signals: pd.DataFrame, 
                     strategy_name: str = "Unknown") -> Dict:
        """运行回测"""
        self.logger.info(f"开始回测策略: {strategy_name}")
        
        # 初始化
        self._reset()
        
        # 准备数据
        backtest_data = self._prepare_data(data, signals)
        
        if backtest_data.empty:
            self.logger.error("回测数据为空")
            return {}
            
        # 执行回测
        self._run_simulation(backtest_data)
        
        # 计算性能指标
        self._calculate_metrics()
        
        self.logger.info(f"回测完成: {strategy_name}")
        
        return self.get_results()
        
    def _reset(self):
        """重置回测状态"""
        self.cash = self.initial_capital
        self.position = 0
        self.position_price = 0
        self.trades = []
        self.daily_stats = None
        self.performance_metrics = {}
        
    def _prepare_data(self, data: pd.DataFrame, signals: pd.DataFrame) -> pd.DataFrame:
        """准备回测数据"""
        # 合并价格和信号
        backtest_data = data[['close', 'volume']].copy()
        backtest_data['signal'] = signals['total_signal']
        
        # 前向填充信号
        backtest_data['signal'] = backtest_data['signal'].fillna(0)
        
        # 移除NaN
        backtest_data = backtest_data.dropna()
        
        return backtest_data
        
    def _run_simulation(self, data: pd.DataFrame):
        """运行模拟交易"""
        daily_values = []
        
        for timestamp, row in data.iterrows():
            price = row['close']
            signal = row['signal']
            
            # 执行交易
            if signal > 0.5 and self.position == 0:
                # 买入
                self._execute_buy(timestamp, price, row['volume'])
                
            elif signal < -0.5 and self.position > 0:
                # 卖出
                self._execute_sell(timestamp, price, row['volume'])
                
            # 记录每日统计
            portfolio_value = self.cash + self.position * price
            
            daily_values.append({
                'timestamp': timestamp,
                'cash': self.cash,
                'position': self.position,
                'position_value': self.position * price,
                'portfolio_value': portfolio_value,
                'price': price,
                'signal': signal
            })
            
        self.daily_stats = pd.DataFrame(daily_values).set_index('timestamp')
        
    def _execute_buy(self, timestamp: datetime, price: float, volume: float):
        """执行买入"""
        # 计算可买数量
        available_cash = self.cash * self.max_position_pct
        
        # 考虑手续费和滑点
        buy_price = price * (1 + self.slippage)
        commission = available_cash * self.commission_rate
        
        # 计算买入数量（简化为金额）
        position_size = (available_cash - commission) / buy_price
        
        if position_size > 0:
            self.position += position_size
            self.cash -= position_size * buy_price + commission
            self.position_price = buy_price
            
            # 记录交易
            self.trades.append({
                'timestamp': timestamp,
                'type': 'BUY',
                'price': buy_price,
                'quantity': position_size,
                'commission': commission,
                'cash_after': self.cash
            })
            
            self.logger.debug(f"买入: 时间={timestamp}, 价格={buy_price:.2f}, 数量={position_size:.0f}")
            
    def _execute_sell(self, timestamp: datetime, price: float, volume: float):
        """执行卖出"""
        if self.position <= 0:
            return
            
        # 考虑滑点
        sell_price = price * (1 - self.slippage)
        
        # 计算收益
        sell_value = self.position * sell_price
        commission = sell_value * self.commission_rate
        
        # 更新资金
        self.cash += sell_value - commission
        
        # 计算收益率
        profit_pct = (sell_price - self.position_price) / self.position_price * 100
        
        # 记录交易
        self.trades.append({
            'timestamp': timestamp,
            'type': 'SELL',
            'price': sell_price,
            'quantity': self.position,
            'commission': commission,
            'cash_after': self.cash,
            'profit_pct': profit_pct
        })
        
        self.logger.debug(f"卖出: 时间={timestamp}, 价格={sell_price:.2f}, 收益率={profit_pct:.2f}%")
        
        # 清空仓位
        self.position = 0
        self.position_price = 0
        
    def _calculate_metrics(self):
        """计算性能指标"""
        if self.daily_stats is None or self.daily_stats.empty:
            return
            
        # 计算收益率
        self.daily_stats['returns'] = self.daily_stats['portfolio_value'].pct_change()
        self.daily_stats['cum_returns'] = (1 + self.daily_stats['returns']).cumprod() - 1
        
        # 基础指标
        total_return = (self.daily_stats['portfolio_value'].iloc[-1] / self.initial_capital - 1) * 100
        
        # 年化收益率（假设252个交易日）
        days = len(self.daily_stats)
        annual_return = (1 + total_return / 100) ** (252 / days) - 1
        
        # 夏普比率
        risk_free_rate = 0.02  # 2%无风险利率
        excess_returns = self.daily_stats['returns'] - risk_free_rate / 252
        sharpe_ratio = np.sqrt(252) * excess_returns.mean() / excess_returns.std()
        
        # 最大回撤
        cum_returns = (1 + self.daily_stats['returns']).cumprod()
        running_max = cum_returns.expanding().max()
        drawdown = (cum_returns - running_max) / running_max
        max_drawdown = drawdown.min() * 100
        
        # 胜率
        winning_trades = [t for t in self.trades if t.get('profit_pct', 0) > 0]
        losing_trades = [t for t in self.trades if t.get('profit_pct', 0) < 0]
        
        win_rate = len(winning_trades) / len(self.trades) * 100 if self.trades else 0
        
        # 平均盈亏
        avg_win = np.mean([t['profit_pct'] for t in winning_trades]) if winning_trades else 0
        avg_loss = np.mean([t['profit_pct'] for t in losing_trades]) if losing_trades else 0
        
        # 保存指标
        self.performance_metrics = {
            'total_return': round(total_return, 2),
            'annual_return': round(annual_return * 100, 2),
            'sharpe_ratio': round(sharpe_ratio, 2),
            'max_drawdown': round(max_drawdown, 2),
            'win_rate': round(win_rate, 2),
            'total_trades': len(self.trades),
            'winning_trades': len(winning_trades),
            'losing_trades': len(losing_trades),
            'avg_win': round(avg_win, 2),
            'avg_loss': round(avg_loss, 2),
            'profit_factor': round(abs(avg_win / avg_loss), 2) if avg_loss != 0 else 0
        }
        
    def get_results(self) -> Dict:
        """获取回测结果"""
        return {
            'metrics': self.performance_metrics,
            'trades': self.trades,
            'daily_stats': self.daily_stats.to_dict() if self.daily_stats is not None else {},
            'final_capital': self.cash + self.position * self.daily_stats['price'].iloc[-1] if self.position > 0 else self.cash
        }
```

### 步骤5：Web界面集成
```python
# src/web/factor/views.py
from flask import Blueprint, render_template, request, jsonify
from datetime import datetime, timedelta

factor_bp = Blueprint('factor', __name__)

@factor_bp.route('/')
def index():
    """因子管理首页"""
    return render_template('factor/index.html')

@factor_bp.route('/api/factors')
def list_factors():
    """列出所有因子"""
    category = request.args.get('category')
    
    factors = factor_manager.list_factors(category)
    
    return jsonify({
        'status': 'success',
        'data': factors
    })

@factor_bp.route('/api/calculate', methods=['POST'])
def calculate_factors():
    """计算因子"""
    data = request.get_json()
    
    symbol = data.get('symbol')
    start_date = data.get('start_date')
    end_date = data.get('end_date')
    factor_names = data.get('factors')
    
    if not all([symbol, start_date, end_date]):
        return jsonify({
            'status': 'error',
            'message': '缺少必要参数'
        }), 400
        
    # 计算因子
    factor_df = factor_manager.calculate_factors(
        symbol, start_date, end_date, factor_names
    )
    
    if factor_df.empty:
        return jsonify({
            'status': 'error',
            'message': '因子计算失败'
        }), 500
        
    # 生成信号
    signals = factor_manager.generate_signals(symbol, factor_df)
    
    # 转换为JSON格式
    result = {
        'factors': factor_df.to_dict(orient='index'),
        'signals': signals.to_dict(orient='index')
    }
    
    return jsonify({
        'status': 'success',
        'data': result
    })

@factor_bp.route('/backtest')
def backtest_page():
    """回测页面"""
    return render_template('factor/backtest.html')

@factor_bp.route('/api/backtest', methods=['POST'])
def run_backtest():
    """运行回测"""
    data = request.get_json()
    
    symbol = data.get('symbol')
    start_date = data.get('start_date')
    end_date = data.get('end_date')
    initial_capital = data.get('initial_capital', 1000000)
    factor_names = data.get('factors')
    
    # 加载数据
    price_data = load_price_data(symbol, start_date, end_date)
    
    # 计算因子
    factor_df = factor_manager.calculate_factors(
        symbol, start_date, end_date, factor_names
    )
    
    # 生成信号
    signals = factor_manager.generate_signals(symbol, factor_df)
    
    # 运行回测
    engine = BacktestEngine(initial_capital)
    results = engine.run_backtest(price_data, signals, f"{symbol}_backtest")
    
    return jsonify({
        'status': 'success',
        'data': results
    })
```

```html
<!-- src/web/templates/factor/index.html -->
{% extends "base.html" %}
{% block title %}因子管理 - 可转债量化交易系统{% endblock %}

{% block content %}
<div class="row">
    <div class="col-12">
        <h2><i class="fa fa-calculator"></i> 因子管理</h2>
        <hr>
    </div>
</div>

<!-- 因子选择 -->
<div class="row">
    <div class="col-md-3">
        <div class="card">
            <div class="card-header">
                <h5>因子列表</h5>
            </div>
            <div class="card-body" style="max-height: 600px; overflow-y: auto;">
                <div class="form-check">
                    <input class="form-check-input" type="checkbox" id="select-all">
                    <label class="form-check-label" for="select-all">
                        <strong>全选</strong>
                    </label>
                </div>
                <hr>
                
                <h6>价格类因子</h6>
                <div id="price-factors" class="mb-3">
                    <!-- 动态生成 -->
                </div>
                
                <h6>成交量类因子</h6>
                <div id="volume-factors" class="mb-3">
                    <!-- 动态生成 -->
                </div>
                
                <h6>技术类因子</h6>
                <div id="technical-factors" class="mb-3">
                    <!-- 动态生成 -->
                </div>
                
                <h6>复合类因子</h6>
                <div id="composite-factors" class="mb-3">
                    <!-- 动态生成 -->
                </div>
            </div>
        </div>
    </div>
    
    <!-- 参数设置 -->
    <div class="col-md-9">
        <div class="card mb-3">
            <div class="card-header">
                <h5>参数设置</h5>
            </div>
            <div class="card-body">
                <form id="factor-form">
                    <div class="row">
                        <div class="col-md-4">
                            <label for="symbol-select" class="form-label">选择标的</label>
                            <select id="symbol-select" class="form-select" required>
                                <option value="">请选择...</option>
                            </select>
                        </div>
                        <div class="col-md-4">
                            <label for="start-date" class="form-label">开始日期</label>
                            <input type="date" id="start-date" class="form-control" required>
                        </div>
                        <div class="col-md-4">
                            <label for="end-date" class="form-label">结束日期</label>
                            <input type="date" id="end-date" class="form-control" required>
                        </div>
                    </div>
                    
                    <div class="mt-3">
                        <button type="submit" class="btn btn-primary">
                            <i class="fa fa-calculator"></i> 计算因子
                        </button>
                        <button type="button" class="btn btn-success" onclick="runBacktest()">
                            <i class="fa fa-play"></i> 运行回测
                        </button>
                        <button type="button" class="btn btn-secondary" onclick="exportResults()">
                            <i class="fa fa-download"></i> 导出结果
                        </button>
                    </div>
                </form>
            </div>
        </div>
        
        <!-- 因子图表 -->
        <div class="card">
            <div class="card-header">
                <h5>因子可视化</h5>
            </div>
            <div class="card-body">
                <div id="factor-charts">
                    <!-- 动态生成图表 -->
                </div>
            </div>
        </div>
    </div>
</div>

<!-- 回测结果模态框 -->
<div class="modal fade" id="backtestModal" tabindex="-1">
    <div class="modal-dialog modal-xl">
        <div class="modal-content">
            <div class="modal-header">
                <h5 class="modal-title">回测结果</h5>
                <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
            </div>
            <div class="modal-body" id="backtest-results">
                <!-- 动态生成 -->
            </div>
        </div>
    </div>
</div>

<script>
// 加载因子列表
function loadFactors() {
    $.get('/factor/api/factors', function(response) {
        if (response.status === 'success') {
            const factors = response.data;
            
            // 按类别分组
            const categories = {
                '价格类': '#price-factors',
                '成交量类': '#volume-factors',
                '技术类': '#technical-factors',
                '复合类': '#composite-factors'
            };
            
            // 清空现有内容
            Object.values(categories).forEach(selector => $(selector).empty());
            
            // 添加因子复选框
            factors.forEach(factor => {
                const container = categories[factor.category];
                if (container) {
                    $(container).append(`
                        <div class="form-check">
                            <input class="form-check-input factor-check" type="checkbox" 
                                   id="${factor.name}" value="${factor.name}">
                            <label class="form-check-label" for="${factor.name}">
                                ${factor.name} - ${factor.description}
                            </label>
                        </div>
                    `);
                }
            });
        }
    });
}

// 计算因子
$('#factor-form').submit(function(e) {
    e.preventDefault();
    
    const selectedFactors = [];
    $('.factor-check:checked').each(function() {
        selectedFactors.push($(this).val());
    });
    
    if (selectedFactors.length === 0) {
        alert('请至少选择一个因子');
        return;
    }
    
    const data = {
        symbol: $('#symbol-select').val(),
        start_date: $('#start-date').val(),
        end_date: $('#end-date').val(),
        factors: selectedFactors
    };
    
    // 显示加载中
    $('#factor-charts').html('<div class="text-center"><div class="spinner-border" role="status"></div></div>');
    
    $.ajax({
        url: '/factor/api/calculate',
        method: 'POST',
        contentType: 'application/json',
        data: JSON.stringify(data),
        success: function(response) {
            if (response.status === 'success') {
                displayFactorCharts(response.data);
            }
        },
        error: function() {
            alert('因子计算失败');
            $('#factor-charts').empty();
        }
    });
});

// 显示因子图表
function displayFactorCharts(data) {
    $('#factor-charts').empty();
    
    // 为每个因子创建图表
    const factorData = data.factors;
    const signalData = data.signals;
    
    Object.keys(factorData).forEach(factorName => {
        if (factorName === 'index') return;
        
        const chartId = `chart-${factorName}`;
        $('#factor-charts').append(`
            <div class="mb-3">
                <h6>${factorName}</h6>
                <div id="${chartId}" style="height: 200px;"></div>
            </div>
        `);
        
        // 创建图表
        const chart = echarts.init(document.getElementById(chartId));
        const times = Object.keys(factorData);
        const values = times.map(t => factorData[t][factorName]);
        
        const option = {
            xAxis: {
                type: 'category',
                data: times
            },
            yAxis: {
                type: 'value'
            },
            series: [{
                name: factorName,
                type: 'line',
                data: values,
                smooth: true
            }],
            tooltip: {
                trigger: 'axis'
            },
            grid: {
                left: '3%',
                right: '3%',
                bottom: '3%',
                containLabel: true
            }
        };
        
        chart.setOption(option);
    });
}

// 运行回测
function runBacktest() {
    const selectedFactors = [];
    $('.factor-check:checked').each(function() {
        selectedFactors.push($(this).val());
    });
    
    if (selectedFactors.length === 0) {
        alert('请至少选择一个因子');
        return;
    }
    
    const data = {
        symbol: $('#symbol-select').val(),
        start_date: $('#start-date').val(),
        end_date: $('#end-date').val(),
        factors: selectedFactors,
        initial_capital: 1000000
    };
    
    $.ajax({
        url: '/factor/api/backtest',
        method: 'POST',
        contentType: 'application/json',
        data: JSON.stringify(data),
        success: function(response) {
            if (response.status === 'success') {
                displayBacktestResults(response.data);
            }
        },
        error: function() {
            alert('回测失败');
        }
    });
}

// 显示回测结果
function displayBacktestResults(results) {
    const metrics = results.metrics;
    
    let html = `
        <div class="row">
            <div class="col-md-6">
                <h6>收益指标</h6>
                <table class="table table-sm">
                    <tr><td>总收益率：</td><td>${metrics.total_return}%</td></tr>
                    <tr><td>年化收益率：</td><td>${metrics.annual_return}%</td></tr>
                    <tr><td>夏普比率：</td><td>${metrics.sharpe_ratio}</td></tr>
                    <tr><td>最大回撤：</td><td>${metrics.max_drawdown}%</td></tr>
                </table>
            </div>
            <div class="col-md-6">
                <h6>交易统计</h6>
                <table class="table table-sm">
                    <tr><td>总交易次数：</td><td>${metrics.total_trades}</td></tr>
                    <tr><td>胜率：</td><td>${metrics.win_rate}%</td></tr>
                    <tr><td>平均盈利：</td><td>${metrics.avg_win}%</td></tr>
                    <tr><td>平均亏损：</td><td>${metrics.avg_loss}%</td></tr>
                    <tr><td>盈亏比：</td><td>${metrics.profit_factor}</td></tr>
                </table>
            </div>
        </div>
        
        <div class="mt-3">
            <h6>资金曲线</h6>
            <div id="equity-curve" style="height: 300px;"></div>
        </div>
    `;
    
    $('#backtest-results').html(html);
    $('#backtestModal').modal('show');
    
    // 绘制资金曲线
    setTimeout(() => {
        drawEquityCurve(results.daily_stats);
    }, 100);
}

// 页面加载
$(document).ready(function() {
    loadFactors();
    loadSymbols();
    
    // 设置默认日期
    const endDate = new Date().toISOString().split('T')[0];
    const startDate = new Date(Date.now() - 30 * 24 * 60 * 60 * 1000).toISOString().split('T')[0];
    
    $('#start-date').val(startDate);
    $('#end-date').val(endDate);
    
    // 全选/取消全选
    $('#select-all').change(function() {
        $('.factor-check').prop('checked', $(this).is(':checked'));
    });
});
</script>
{% endblock %}
```

## 测试方案

### 单元测试
```python
# tests/test_phase5.py
import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

class TestPhase5:
    """第五阶段测试"""
    
    def test_factor_calculation(self):
        """测试因子计算"""
        # 创建测试数据
        dates = pd.date_range('2024-01-01', periods=100, freq='1min')
        data = pd.DataFrame({
            'open': np.random.randn(100).cumsum() + 100,
            'high': np.random.randn(100).cumsum() + 101,
            'low': np.random.randn(100).cumsum() + 99,
            'close': np.random.randn(100).cumsum() + 100,
            'volume': np.random.randint(1000, 10000, 100)
        }, index=dates)
        
        # 测试MA因子
        from src.analysis.factors.price_factors import MA_Factor
        ma_factor = MA_Factor(20)
        ma_values = ma_factor.calculate(data)
        
        assert len(ma_values) == len(data)
        assert ma_values.iloc[19:].notna().all()  # 前19个应该是NaN
        
        # 测试RSI因子
        from src.analysis.factors.technical_factors import RSI_Factor
        rsi_factor = RSI_Factor(14)
        rsi_values = rsi_factor.calculate(data)
        
        assert (rsi_values >= 0).all() and (rsi_values <= 100).all()
        
    def test_signal_generation(self):
        """测试信号生成"""
        # 创建测试因子值
        dates = pd.date_range('2024-01-01', periods=100, freq='1min')
        factor_values = pd.Series(np.random.rand(100), index=dates)
        
        from src.analysis.factors.price_factors import PriceBreakout_Factor
        factor = PriceBreakout_Factor()
        signals = factor.get_signal(factor_values)
        
        # 验证信号
        assert all(s in [-1, 0, 1] for s in signals.unique())
        assert (signals[factor_values > 0.8] == 1).all()
        assert (signals[factor_values < 0.2] == -1).all()
        
    def test_backtest_engine(self):
        """测试回测引擎"""
        from src.analysis.backtest.engine import BacktestEngine
        
        # 创建测试数据
        dates = pd.date_range('2024-01-01', periods=100, freq='1D')
        data = pd.DataFrame({
            'close': np.random.randn(100).cumsum() + 100,
            'volume': np.random.randint(1000, 10000, 100)
        }, index=dates)
        
        # 创建测试信号
        signals = pd.DataFrame({
            'total_signal': np.random.choice([-1, 0, 1], 100)
        }, index=dates)
        
        # 运行回测
        engine = BacktestEngine(initial_capital=100000)
        results = engine.run_backtest(data, signals, "test_strategy")
        
        # 验证结果
        assert 'metrics' in results
        assert 'trades' in results
        assert 'daily_stats' in results
        
        metrics = results['metrics']
        assert 'total_return' in metrics
        assert 'sharpe_ratio' in metrics
        assert 'max_drawdown' in metrics
        assert 'win_rate' in metrics
```

### 集成测试
```python
# tests/integration/test_factor_integration.py
def test_factor_workflow():
    """测试因子计算完整流程"""
    # 1. 初始化因子管理器
    factor_manager = FactorManager(db_manager)
    
    # 2. 获取因子列表
    factors = factor_manager.list_factors()
    assert len(factors) >= 11  # 至少11个默认因子
    
    # 3. 计算因子
    symbol = '113039.SH'
    start_date = '2024-01-01'
    end_date = '2024-01-31'
    
    factor_df = factor_manager.calculate_factors(symbol, start_date, end_date)
    
    # 4. 生成信号
    signals = factor_manager.generate_signals(symbol, factor_df)
    
    # 5. 运行回测
    price_data = load_price_data(symbol, start_date, end_date)
    
    engine = BacktestEngine()
    results = engine.run_backtest(price_data, signals)
    
    # 验证结果
    assert results['metrics']['total_trades'] > 0
```

## 验收标准

### 功能验收
- [ ] 18个核心因子全部实现
- [ ] 因子计算结果正确
- [ ] 信号生成逻辑合理
- [ ] 回测引擎运行正常
- [ ] Web界面功能完整

### 性能验收
- [ ] 单个因子计算 < 100ms
- [ ] 批量因子计算 < 1秒
- [ ] 回测运行时间 < 5秒
- [ ] 支持并行计算

### 质量验收
- [ ] 因子值范围合理
- [ ] 回测指标准确
- [ ] 交易信号有效
- [ ] 无明显bug

## 常见问题

### Q1: 因子计算结果为空
```python
# 检查数据是否足够
print(f"数据长度: {len(data)}")
print(f"最小需要: {factor.get_min_periods()}")

# 检查数据质量
print(data.describe())
print(data.isna().sum())
```

### Q2: 回测收益异常
```python
# 检查信号
print(f"买入信号数: {(signals > 0).sum()}")
print(f"卖出信号数: {(signals < 0).sum()}")

# 检查价格数据
print(f"价格范围: {data['close'].min()} - {data['close'].max()}")
```

### Q3: 因子相关性过高
```python
# 计算因子相关性
correlation = factor_df.corr()
print(correlation)

# 移除高相关因子
high_corr_pairs = np.where(np.abs(correlation) > 0.9)
```

## 下一步计划
- 增加更多因子类型
- 实现机器学习因子
- 优化回测性能
- 添加实盘交易接口

---
*文档版本：1.0*
*更新日期：2024-01-01*
