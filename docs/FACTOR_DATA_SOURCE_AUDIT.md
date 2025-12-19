# 18个因子数据源和计算方式检查报告

**检查日期**: 2025-11-21  
**检查范围**: Module8使用的18个核心因子

---

## 一、检查方法

1. **数据源检查**: 检查每个因子声明的`get_required_sources()`方法
2. **计算逻辑检查**: 检查`calculate()`方法的实现
3. **数据调用检查**: 检查factor_manager如何获取和传递数据

---

## 二、因子详细检查结果

### 1. 价格动能因子（3个）

#### 1.1 InstantReturn（瞬时涨幅）
- **文件位置**: `src/module3_factor/backend/factors/price_factors.py:73-125`
- **声明数据源**: 默认L1（继承自PriceFactor基类）
- **实际使用数据**: 
  - ✅ `price` - 价格（L1数据）
  - ✅ `timestamp` - 时间戳（L1数据）
- **计算方式**: 
  ```python
  瞬时涨幅 = (当前价 - N秒前价) / N秒前价
  ```
- **合理性**: ✅ 合理，使用L1价格数据计算短期收益率
- **问题**: ⚠️ 使用`asof`方法查找N秒前的价格，如果数据稀疏可能不够精确

#### 1.2 Acceleration（加速度）
- **文件位置**: `src/module3_factor/backend/factors/price_factors.py:127-166`
- **声明数据源**: 默认L1（继承自PriceFactor基类）
- **实际使用数据**: 
  - ✅ `price` - 价格（L1数据）
  - ✅ `timestamp` - 时间戳（L1数据）
- **计算方式**: 
  ```python
  加速度 = Δ(收益率) = pct_change().diff()
  ```
- **合理性**: ✅ 合理，使用L1价格数据计算价格变化的加速度
- **问题**: 无

#### 1.3 PriceBreakout（突破强度）
- **文件位置**: `src/module3_factor/backend/factors/price_factors.py:37-71`
- **声明数据源**: 默认L1（继承自PriceFactor基类）
- **实际使用数据**: 
  - ✅ `price` - 价格（L1数据）
- **计算方式**: 
  ```python
  突破强度 = 滚动窗口内创新高的次数
  ```
- **合理性**: ✅ 合理，使用L1价格数据计算突破信号
- **问题**: 无

---

### 2. 量能特征因子（3个）

#### 2.1 BigOrderInflow（大单流入率）
- **文件位置**: `src/module3_factor/backend/factors/volume_factors.py:235-295`
- **声明数据源**: ✅ `['L2']` - 明确声明需要L2数据
- **实际使用数据**: 
  - ✅ `volume` - 成交量（L2数据）
  - ✅ `price` - 价格（L2数据）
  - ⚠️ `trade_type` - 交易方向（L2数据，但代码中有fallback逻辑）
- **计算方式**: 
  ```python
  大单流入率 = 大单买入量 / 总成交量
  ```
- **合理性**: ✅ 合理，需要L2逐笔数据判断买卖方向
- **问题**: ⚠️ 如果没有`trade_type`字段，会使用所有大单，可能不够准确

#### 2.2 VolumeConcentration（量能聚集度）
- **文件位置**: `src/module3_factor/backend/factors/volume_factors.py:297-323`
- **声明数据源**: 默认L1（继承自VolumeFactor基类）
- **实际使用数据**: 
  - ✅ `volume` - 成交量（L1/L2数据均可）
- **计算方式**: 
  ```python
  量能聚集度 = 成交量标准差 / 均值（变异系数）
  ```
- **合理性**: ✅ 合理，使用成交量数据计算波动性
- **问题**: 无

#### 2.3 VPDivergence（量价背离度）
- **文件位置**: `src/module3_factor/backend/factors/volume_factors.py:325-373`
- **声明数据源**: 默认L1（继承自VolumeFactor基类）
- **实际使用数据**: 
  - ✅ `price` - 价格（L1数据）
  - ✅ `volume` - 成交量（L1/L2数据）
- **计算方式**: 
  ```python
  量价背离度 = 价格创新高时，成交量的衰减率
  ```
- **合理性**: ✅ 合理，结合价格和成交量判断背离
- **问题**: 无

---

### 3. 订单流因子（3个）

#### 3.1 OrderEatingSpeed（吃单速度）
- **文件位置**: `src/module3_factor/backend/factors/orderflow_factors.py:13-65`
- **声明数据源**: ✅ `['L10']` - 明确声明需要L10订单簿数据
- **实际使用数据**: 
  - ✅ `ask1_volume` - 卖一档挂单量（L10数据）
  - ✅ `timestamp` - 时间戳（L10数据）
- **计算方式**: 
  ```python
  吃单速度 = 卖一档厚度减少的次数 / 时间（笔/秒）
  ```
- **合理性**: ✅ 合理，需要L10订单簿数据
- **问题**: ⚠️ 如果缺少`ask1_volume`列，会返回空序列，但没有错误提示

#### 3.2 OrderWallStability（挂单墙稳定性）
- **文件位置**: `src/module3_factor/backend/factors/orderflow_factors.py:67-105`
- **声明数据源**: ✅ `['L10']` - 明确声明需要L10订单簿数据
- **实际使用数据**: 
  - ✅ `bid1_volume` - 买一档挂单量（L10数据）
- **计算方式**: 
  ```python
  稳定性 = 1 / (买一档厚度的变异系数 + 0.01)
  ```
- **合理性**: ✅ 合理，需要L10订单簿数据
- **问题**: ⚠️ 如果缺少`bid1_volume`列，会返回空序列

#### 3.3 BigOrderWithdraw（大单撤离率）
- **文件位置**: `src/module3_factor/backend/factors/orderflow_factors.py:107-158`
- **声明数据源**: ✅ `['L10']` - 明确声明需要L10订单簿数据
- **实际使用数据**: 
  - ✅ `ask*_volume` - 卖盘挂单量（L10数据，动态查找列名）
- **计算方式**: 
  ```python
  大单撤离率 = 卖盘大单突增的次数
  ```
- **合理性**: ✅ 合理，需要L10订单簿数据
- **问题**: ⚠️ 使用动态列名查找，如果列名不匹配可能找不到数据

---

### 4. 市场情绪因子（2个）

#### 4.1 FollowStrength（跟风盘强度）
- **文件位置**: `src/module3_factor/backend/factors/composite_factors.py:133-185`
- **声明数据源**: 默认L1（继承自CompositeFactor基类）
- **实际使用数据**: 
  - ✅ `volume` - 成交量（L2数据更准确）
  - ✅ `price` - 价格（L1/L2数据）
  - ⚠️ `trade_type` - 交易方向（L2数据，但代码中有fallback）
- **计算方式**: 
  ```python
  跟风盘强度 = 中小单买入量 / 总成交量
  ```
- **合理性**: ⚠️ **需要改进** - 应该使用L2数据判断买卖方向，但代码中有fallback到价格变化
- **问题**: ⚠️ 如果没有`trade_type`，使用价格变化判断买卖方向不够准确

#### 4.2 ChaseRisk（追涨风险值）
- **文件位置**: `src/module3_factor/backend/factors/composite_factors.py:187-243`
- **声明数据源**: 默认L1（继承自CompositeFactor基类）
- **实际使用数据**: 
  - ✅ `price` - 价格（L1数据）
  - ✅ `volume` - 成交量（L1/L2数据）
  - ⚠️ `high_price`, `low_price` - 高低价（如果有，用于计算ATR）
- **计算方式**: 
  ```python
  追涨风险值 = (现价 - VWAP) / ATR
  ```
- **合理性**: ✅ 合理，使用价格和成交量数据
- **问题**: ⚠️ ATR计算如果没有高低价，使用价格变化可能不够准确

---

### 5. 拉升专用因子（7个）

#### 5.1 PulseIntensity（脉冲强度）
- **文件位置**: `src/module3_factor/backend/factors/surge_factors.py:16-96`
- **声明数据源**: ✅ `['L2']` - 明确声明需要L2数据
- **实际使用数据**: 
  - ✅ `trade_time` - 交易时间（L2数据）
  - ✅ `trade_price` - 交易价格（L2数据）
  - ✅ `trade_quantity` - 交易数量（L2数据）
- **计算方式**: 
  ```python
  脉冲强度 = 检测连续大买单的脉冲信号
  ```
- **合理性**: ✅ 合理，需要L2逐笔数据
- **问题**: ⚠️ 列名使用`trade_time`, `trade_price`, `trade_quantity`，需要确认数据表字段名是否匹配

#### 5.2 ExhaustionCounter（衰竭计数器）
- **文件位置**: `src/module3_factor/backend/factors/surge_factors.py:98-176`
- **声明数据源**: 默认L1（继承自CompositeFactor基类）
- **实际使用数据**: 
  - ✅ `timestamp` - 时间戳（L1数据）
  - ✅ `price` - 价格（L1数据）
  - ✅ `volume` - 成交量（L1/L2数据）
- **计算方式**: 
  ```python
  衰竭计数器 = 量价背离连续出现的次数
  ```
- **合理性**: ✅ 合理，使用价格和成交量数据
- **问题**: 无

#### 5.3 VWAP（成交量加权均价）
- **文件位置**: `src/module3_factor/backend/factors/surge_factors.py:178-200+`
- **声明数据源**: 默认L1（继承自VolumeFactor基类）
- **实际使用数据**: 
  - ⚠️ `timestamp` - 时间戳（需要确认）
  - ⚠️ `trade_price` - 交易价格（需要确认列名）
  - ⚠️ `trade_quantity` - 交易数量（需要确认列名）
- **计算方式**: 
  ```python
  VWAP = Σ(价格 × 成交量) / Σ(成交量)
  ```
- **合理性**: ✅ 合理
- **问题**: ⚠️ **需要确认** - 列名可能不匹配，需要检查实际数据表字段名

#### 5.4 BigOrderRatio（大单占比）
- **文件位置**: `src/module3_factor/backend/factors/surge_factors.py:230-292`
- **声明数据源**: ✅ `['L2']` - 明确声明需要L2数据
- **实际使用数据**: 
  - ⚠️ `timestamp` - 时间戳（需要确认列名）
  - ⚠️ `trade_price` - 交易价格（需要确认列名）
  - ⚠️ `trade_quantity` - 交易数量（需要确认列名）
- **计算方式**: 
  ```python
  大单占比 = 大单成交量 / 总成交量
  ```
- **合理性**: ✅ 合理，需要L2逐笔数据判断大单
- **问题**: ⚠️ **列名不匹配风险** - 使用`trade_price`, `trade_quantity`，需要确认数据表字段名

#### 5.5 VolumeImpulse（量能脉冲）
- **文件位置**: `src/module3_factor/backend/factors/surge_factors.py:365-400+`
- **声明数据源**: ✅ `['L2']` - 明确声明需要L2数据
- **实际使用数据**: 
  - ⚠️ `timestamp` - 时间戳（需要确认列名）
  - ⚠️ `volume` - 成交量（需要确认列名）
- **计算方式**: 
  ```python
  量能脉冲 = 当前窗口量能 / 历史均值
  ```
- **合理性**: ✅ 合理，需要L2逐笔数据计算量能脉冲
- **问题**: ⚠️ **列名不匹配风险** - 需要确认数据表字段名

#### 5.6 RSI14（相对强弱指标）
- **文件位置**: `src/module3_factor/backend/factors/technical_factors.py:11-47`
- **声明数据源**: 默认L1（继承自TechnicalFactor基类）
- **实际使用数据**: 
  - ✅ `price` - 价格（L1数据）
- **计算方式**: 
  ```python
  RSI = 100 - (100 / (1 + RS))
  RS = 平均涨幅 / 平均跌幅
  ```
- **合理性**: ✅ 合理，使用L1价格数据计算技术指标
- **问题**: 无

#### 5.7 Momentum（动量）
- **文件位置**: `src/module3_factor/backend/factors/composite_factors.py:11-33`
- **声明数据源**: 默认L1（继承自CompositeFactor基类）
- **实际使用数据**: 
  - ✅ `price` - 价格（L1数据）
- **计算方式**: 
  ```python
  动量 = N期收益率
  ```
- **合理性**: ✅ 合理，使用L1价格数据
- **问题**: 无

---

## 三、数据源汇总

### 按数据源分类：

| 数据源 | 因子数量 | 因子列表 |
|--------|---------|---------|
| **L1** | 10个 | InstantReturn, Acceleration, PriceBreakout, VolumeConcentration, VPDivergence, ExhaustionCounter, RSI14, Momentum, ChaseRisk, VWAP |
| **L2** | 2个 | BigOrderInflow, PulseIntensity |
| **L10** | 3个 | OrderEatingSpeed, OrderWallStability, BigOrderWithdraw |
| **L1/L2混合** | 1个 | FollowStrength（建议L2） |

---

## 四、发现的问题

### 🔴 严重问题

1. **列名不匹配风险**
   - `PulseIntensity`使用`trade_time`, `trade_price`, `trade_quantity`
   - `VWAP`可能使用类似的列名
   - 需要确认`market_data`表的实际字段名

2. **数据源声明不准确**
   - `FollowStrength`应该声明需要L2数据，但继承自CompositeFactor基类，默认L1
   - `BigOrderRatio`和`VolumeImpulse`的数据源需要确认

### ⚠️ 中等问题

1. **Fallback逻辑可能不够准确**
   - `BigOrderInflow`: 如果没有`trade_type`，使用所有大单
   - `FollowStrength`: 如果没有`trade_type`，使用价格变化判断买卖方向

2. **错误处理不够完善**
   - 多个因子在缺少必需列时返回空序列，但没有明确的错误提示
   - 应该记录警告日志或抛出异常

3. **动态列名查找**
   - `BigOrderWithdraw`使用动态列名查找，可能找不到数据

### 💡 建议改进

1. **统一列名规范**
   - 建议统一使用标准列名：`timestamp`, `price`, `volume`, `trade_type`
   - 或者提供列名映射机制

2. **增强数据验证**
   - 在factor_manager层面验证数据源是否满足因子需求
   - 如果数据源不匹配，应该给出明确错误提示

3. **完善文档**
   - 为每个因子明确标注所需数据源和列名
   - 在factor_manager中记录数据源映射关系

---

## 五、factor_manager的数据获取逻辑检查

**文件位置**: `src/module3_factor/backend/factor_manager.py:149-440`

### ✅ 已确认的机制

1. **数据源分析** (第189-194行)
   ```python
   required_sources = set()
   for factor in factors_to_calc.values():
       required_sources.update(factor.get_required_sources())
   ```
   - ✅ factor_manager会分析所有因子需要的数据源
   - ✅ 按需加载L1、L2、L10数据

2. **数据加载** (第196-224行)
   - ✅ 如果因子需要L1，调用`db.load_l1_data()`
   - ✅ 如果因子需要L2，调用`db.load_l2_data()`
   - ✅ 如果因子需要L10，调用`db.load_order_book()`
   - ✅ 如果数据为空，会记录警告日志

3. **数据合并** (第271-440行)
   - ✅ `_prepare_data()`方法合并L1、L2、L10数据
   - ✅ 标准化列名，统一时间戳格式

### ⚠️ 潜在问题

1. **列名映射不明确**
   - factor_manager的`_prepare_data()`方法需要确认：
     - L1数据的列名：`price`, `volume`, `amount`？
     - L2数据的列名：`trade_price`, `trade_quantity`还是`price`, `volume`？
     - L10数据的列名：`ask1_volume`, `bid1_volume`？

2. **数据源验证不够严格**
   - 如果因子需要L2但L2数据为空，因子会返回空序列
   - 没有明确的错误提示，可能导致因子值全为NaN

3. **列名不匹配风险**
   - `PulseIntensity`使用`trade_time`, `trade_price`, `trade_quantity`
   - `VWAP`使用`trade_price`, `trade_quantity`
   - `BigOrderRatio`使用`trade_price`, `trade_quantity`
   - 需要确认`db.load_l2_data()`返回的DataFrame列名

---

## 六、数据表字段名验证结果

**已检查**: `src/module3_factor/backend/db_manager.py`

### ✅ L1数据加载 (`load_l1_data`)
- **SQL查询**: 第151-167行
- **返回列名**: ✅ `timestamp`, `price`, `volume`, `amount`
- **状态**: ✅ 列名正确，与因子代码匹配

### 🔴 L2数据加载 (`load_l2_data`) - **发现问题**
- **SQL查询**: 第214-230行
- **返回列名**: ✅ `timestamp`, `price`, `volume`（第220-221行）
- **问题**: 🔴 **列名不匹配**
  - `db.load_l2_data()`返回：`price`, `volume`
  - `PulseIntensity`使用：`trade_price`, `trade_quantity`
  - `VWAP`使用：`trade_price`, `trade_quantity`
  - `BigOrderRatio`使用：`trade_price`, `trade_quantity`
- **影响**: 这些因子会找不到列，返回空序列

### ⚠️ L10数据加载 (`load_order_book`)
- **SQL查询**: 第275-286行
- **返回列名**: ⚠️ `level1_date`, `side`, `level`, `price`, `volume`（需要转换）
- **问题**: ⚠️ 返回的是长格式数据，需要转换为宽格式（`ask1_volume`, `bid1_volume`）
- **状态**: 需要检查`_prepare_data()`中的转换逻辑

---

## 七、总结和建议

### ✅ 已完成检查

1. ✅ 18个因子的数据源声明检查
2. ✅ 18个因子的计算逻辑检查
3. ✅ factor_manager的数据获取机制检查

### 🔴 发现的主要问题

1. **列名不匹配**（🔴 严重问题 - 已确认）
   - `db.load_l2_data()`返回：`timestamp`, `price`, `volume`
   - `PulseIntensity`使用：`trade_price`, `trade_quantity` ❌
   - `VWAP`使用：`trade_price`, `trade_quantity` ❌
   - `BigOrderRatio`使用：`trade_price`, `trade_quantity` ❌
   - **影响**: 这3个因子会找不到列，返回空序列，导致因子值全为NaN

2. **L10数据格式问题**（⚠️ 中等问题）
   - `load_order_book()`返回长格式数据
   - 需要转换为宽格式（`ask1_volume`, `bid1_volume`）
   - 需要检查`_prepare_data()`中的转换逻辑

3. **数据源声明不准确**（⚠️ 中等问题）
   - `FollowStrength`应该明确声明需要L2数据

4. **错误处理不够完善**（⚠️ 中等问题）
   - 缺少数据时返回空序列，没有明确错误提示

### 💡 建议的修复方案

1. **修复列名不匹配问题**（🔴 高优先级）
   - **方案A（推荐）**: 修改因子代码，使用标准列名
     - `PulseIntensity`: `trade_price` → `price`, `trade_quantity` → `volume`
     - `VWAP`: `trade_price` → `price`, `trade_quantity` → `volume`
     - `BigOrderRatio`: `trade_price` → `price`, `trade_quantity` → `volume`
   - **方案B**: 在`_prepare_data()`中添加列名映射（不推荐，增加复杂度）

2. **修复L10数据格式问题**（⚠️ 中优先级）
   - 检查`_prepare_data()`中的订单簿数据转换逻辑
   - 确保转换为宽格式（`ask1_volume`, `bid1_volume`等）

3. **增强数据验证**（⚠️ 中优先级）
   - 在factor_manager中验证数据源是否满足因子需求
   - 如果数据源不匹配，记录错误并跳过该因子
   - 添加列名验证，如果缺少必需列，记录警告

4. **完善文档**（💡 低优先级）
   - 为每个因子明确标注所需数据源和列名
   - 在代码中添加注释说明列名映射关系

---

## 八、下一步行动

1. ✅ 检查`db_manager.py`中数据加载方法返回的列名
2. ✅ 验证列名是否与因子代码匹配
3. 🔴 **立即修复**: 修改`PulseIntensity`, `VWAP`, `BigOrderRatio`的列名
4. ⏳ 检查`_prepare_data()`中的L10数据转换逻辑
5. ⏳ 添加数据源验证机制
6. ⏳ 完善错误处理和日志记录

---

**报告生成时间**: 2025-11-21  
**检查人**: AI Assistant  
**状态**: 待验证数据表字段名

