# 模块3：因子计算引擎

## 模块信息
- **模块名称**：因子计算引擎
- **端口号**：8003
- **依赖模块**：模块2（读取行情数据）
- **运行方式**：独立进程，定时或按需计算

## 模块目标
从数据库读取行情数据，计算18个核心因子，存储计算结果供回测和交易系统使用。

## 实施时间
预计：2天

## 前置条件
- [x] 模块2已运行（提供行情数据）
- [ ] 因子计算库已准备

## 功能清单

### 后台服务功能
- [ ] 18个核心因子实现
  - 价格类：MA5, MA10, MA20, 价格突破
  - 成交量类：量比, VPR
  - 技术类：RSI, MACD, 布林带, KDJ
  - 复合类：动量, 买卖比, 资金流向等
- [ ] 因子计算引擎
- [ ] 批量计算优化
- [ ] 结果存储

### Web界面功能
- [ ] 因子列表管理
- [ ] 因子配置
- [ ] 手动触发计算
- [ ] 计算进度查看
- [ ] 结果查看和导出

## 数据输入输出

### 输入
```sql
-- 读取行情数据
SELECT push_time, latest_price, volume, turnover
FROM market_data
WHERE level2_symbol = ?
AND level3_type = 'L1'
AND push_time BETWEEN ? AND ?
ORDER BY push_time;
```

### 输出
```sql
-- 写入因子值
INSERT INTO factor_values (
    symbol, timestamp, factor_name, factor_value, factor_category
) VALUES (?, ?, ?, ?, ?);
```

## 核心实现

### 因子基类
```python
# backend/factors/base.py
from abc import ABC, abstractmethod
import pandas as pd

class Factor(ABC):
    """因子基类"""
    
    def __init__(self, name, category, params=None):
        self.name = name
        self.category = category
        self.params = params or {}
        
    @abstractmethod
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        """计算因子值"""
        pass
        
    def get_min_periods(self) -> int:
        """最小所需数据条数"""
        return 20
```

### 示例因子
```python
# backend/factors/ma_factor.py
class MA_Factor(Factor):
    """移动平均线因子"""
    
    def __init__(self, period=20):
        super().__init__(f"MA{period}", "价格类", {'period': period})
        
    def calculate(self, data: pd.DataFrame) -> pd.Series:
        return data['close'].rolling(window=self.params['period']).mean()
        
    def get_min_periods(self) -> int:
        return self.params['period']
```

### 因子管理器
```python
# backend/factor_manager.py
class FactorManager:
    """因子管理器"""
    
    def __init__(self, db_manager):
        self.db = db_manager
        self.factors = {}
        self._register_all_factors()
        
    def calculate_factors(self, symbol, start_date, end_date, factor_names=None):
        """批量计算因子"""
        # 1. 加载数据
        data = self._load_data(symbol, start_date, end_date)
        
        # 2. 计算因子
        results = {}
        for name, factor in self.factors.items():
            if factor_names is None or name in factor_names:
                results[name] = factor.calculate(data)
                
        # 3. 保存结果
        self._save_results(symbol, results)
        
        return results
```

## Web界面

### 因子配置页面 (factors.html)
```html
<div class="factor-list">
    <h3>因子列表</h3>
    <div class="factor-category">
        <h4>价格类</h4>
        <label><input type="checkbox" value="MA5"> MA5</label>
        <label><input type="checkbox" value="MA10"> MA10</label>
        <label><input type="checkbox" value="MA20"> MA20</label>
    </div>
    <!-- 其他类别 -->
</div>

<div class="calculate-section">
    <h3>计算设置</h3>
    <label>标的: <input type="text" id="symbol"></label>
    <label>开始日期: <input type="date" id="start"></label>
    <label>结束日期: <input type="date" id="end"></label>
    <button onclick="calculate()">开始计算</button>
</div>
```

## 18个核心因子清单

| 类别 | 因子名称 | 说明 |
|-----|---------|-----|
| 价格类 | MA5/MA10/MA20 | 移动平均线 |
| 价格类 | PriceBreakout | 价格突破 |
| 成交量类 | VolumeRatio | 成交量比率 |
| 成交量类 | VPR | 量价比 |
| 技术类 | RSI14 | 相对强弱指标 |
| 技术类 | MACD | 指数平滑移动平均 |
| 技术类 | BB20 | 布林带 |
| 技术类 | KDJ | 随机指标 |
| 复合类 | Momentum | 动量因子 |
| 复合类 | BidAskRatio | 买卖比 |
| 复合类 | MoneyFlow | 资金流向 |

## 验收标准

### 功能验收
- [ ] 18个因子全部实现
- [ ] 因子计算结果正确
- [ ] 批量计算性能良好
- [ ] 结果正确保存到数据库

### 数据验收
```sql
-- 检查因子计算结果
SELECT factor_name, COUNT(*) 
FROM factor_values 
WHERE symbol = '113039.SH' 
AND timestamp >= CURRENT_DATE 
GROUP BY factor_name;
```

### 性能验收
- [ ] 单个因子计算 < 100ms
- [ ] 18个因子计算 < 2秒

## 启动命令
```bash
cd src/module3_factor
python run.py

# 访问
http://localhost:8003
```

## 配置文件
```yaml
# configs/module3_config.yaml
factors:
  price:
    - MA5
    - MA10
    - MA20
  volume:
    - VolumeRatio
    - VPR
  technical:
    - RSI14
    - MACD
    - BB20

calculation:
  batch_size: 1000
  parallel: true
  workers: 4

web:
  host: "0.0.0.0"
  port: 8003
```

## 下一步
完成模块3后，可以开发模块4（回测系统）和模块6（交易系统），它们都会使用本模块计算的因子。

---
*文档版本：1.0*  
*更新日期：2025-10-16*

