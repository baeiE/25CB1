# 因子时间戳对齐修复报告

**修复日期**: 2025-11-21  
**问题**: 因子数据源对接和时间戳对齐

---

## 一、修复的问题

### 1. 列名不匹配问题（已修复）

#### 问题描述
- `PulseIntensity`, `VWAP`, `BigOrderRatio`使用`trade_price`, `trade_quantity`列名
- 但`db.load_l2_data()`返回的是`price`, `volume`
- `_prepare_data()`会将L2数据重命名为`l2_price`, `l2_volume`

#### 修复方案
修改了3个因子的`calculate()`方法，使其兼容多种列名：
- 优先使用`l2_price`/`l2_volume`（如果存在）
- 否则使用`price`/`volume`
- 自动检测`timestamp`列或使用索引作为时间戳

#### 修复的文件
- `src/module3_factor/backend/factors/surge_factors.py`
  - `PulseIntensityFactor.calculate()`
  - `VWAPFactor.calculate()`
  - `BigOrderRatioFactor.calculate()`

---

### 2. 时间戳对齐问题（已修复）

#### 问题描述
- 不同因子返回的Series索引格式不一致
- 有些使用`data.index`，有些使用`data['timestamp']`
- 因子值无法通过时间戳正确合并

#### 修复方案

1. **统一时间戳格式**
   - 所有因子返回的Series索引必须是`pd.DatetimeIndex`
   - 在`factor_manager.calculate_factors()`中添加索引对齐逻辑

2. **时间戳对齐机制**
   ```python
   # 确保factor_values的索引是DatetimeIndex
   if not isinstance(factor_values.index, pd.DatetimeIndex):
       if isinstance(data.index, pd.DatetimeIndex):
           factor_values.index = data.index[:len(factor_values)]
   
   # 对齐到data的时间索引（秒级对齐）
   if isinstance(data.index, pd.DatetimeIndex):
       factor_values = factor_values.reindex(data.index, method='ffill', limit=3)
   ```

3. **统一时间基准**
   - 使用`data.index`（经过`_prepare_data()`处理后的秒级对齐时间戳）作为所有因子的时间基准
   - 所有因子值都对齐到这个时间轴上

#### 修复的文件
- `src/module3_factor/backend/factor_manager.py`
  - `calculate_factors()`方法中的因子计算和合并逻辑

---

## 二、时间戳对齐机制说明

### 数据准备阶段（`_prepare_data()`）

1. **L1数据对齐**
   - 按秒重采样：`resample('1S')`
   - 使用`ffill(limit=3)`前向填充

2. **L2数据对齐**
   - 按秒重采样：`resample('1S')`
   - `price`取最后值，`volume`求和

3. **L10数据对齐**
   - 按秒重采样：`resample('1S')`
   - 使用`ffill()`前向填充

4. **数据合并**
   - 统一时间轴：取L1、L2、L10时间索引的并集
   - 所有数据对齐到这个统一的时间轴上

### 因子计算阶段

1. **因子计算**
   - 因子使用对齐后的`data`进行计算
   - `data.index`是秒级对齐的`DatetimeIndex`

2. **因子值对齐**
   - 确保因子返回的Series索引是`DatetimeIndex`
   - 如果因子返回的索引与`data.index`不一致，重新索引对齐
   - 使用`reindex()`和`ffill(limit=3)`前向填充

3. **因子合并**
   - 所有因子值对齐到`data.index`（统一时间基准）
   - 创建DataFrame时，使用`data.index`作为索引

---

## 三、验证要点

### 1. 时间戳格式一致性
- ✅ 所有因子返回的Series索引必须是`pd.DatetimeIndex`
- ✅ 时间戳精度统一为秒级（`resample('1S')`）

### 2. 时间戳对齐
- ✅ 所有因子值对齐到相同的时间索引
- ✅ 使用`reindex()`确保时间戳完全匹配

### 3. 数据完整性
- ✅ 使用`ffill(limit=3)`前向填充，避免过多NaN
- ✅ 记录对齐前后的时间范围，便于调试

---

## 四、使用示例

### 因子计算后的数据结构

```python
# 所有因子值对齐到相同的时间索引
factors_df = factor_manager.calculate_factors(
    symbol='113575.SH',
    start_time=datetime(2025, 11, 21, 9, 30),
    end_time=datetime(2025, 11, 21, 15, 0),
    factor_names=['InstantReturn', 'Acceleration', 'PriceBreakout', ...]
)

# factors_df的索引是DatetimeIndex，秒级对齐
# 例如：
# 2025-11-21 09:30:00
# 2025-11-21 09:30:01
# 2025-11-21 09:30:02
# ...

# 所有因子值都在这个时间轴上
factors_df['InstantReturn']  # 索引对齐
factors_df['Acceleration']   # 索引对齐
factors_df['PriceBreakout']  # 索引对齐
```

### 在回测中使用

```python
# 因子值可以直接通过时间戳查询
timestamp = datetime(2025, 11, 21, 10, 30, 15)
factors_at_time = factors_df.loc[timestamp]

# 或者使用时间范围
factors_in_range = factors_df.loc['2025-11-21 10:30:00':'2025-11-21 10:31:00']
```

---

## 五、注意事项

1. **时间戳精度**
   - 所有数据对齐到秒级（`resample('1S')`）
   - 如果原始数据是毫秒级，会按秒聚合

2. **前向填充限制**
   - 使用`ffill(limit=3)`，最多向前填充3秒
   - 超过3秒的间隔会保留NaN

3. **数据源优先级**
   - L1数据：`price`, `volume`, `amount`
   - L2数据：`l2_price`, `l2_volume`（在`_prepare_data()`中重命名）
   - L10数据：`ask1_volume`, `bid1_volume`等

---

## 六、测试建议

1. **时间戳对齐测试**
   ```python
   # 检查所有因子的时间索引是否一致
   assert all(factors_df.index == factors_df.index[0])
   ```

2. **数据完整性测试**
   ```python
   # 检查是否有过多的NaN
   nan_ratio = factors_df.isna().sum() / len(factors_df)
   assert nan_ratio.max() < 0.5  # NaN比例不应超过50%
   ```

3. **时间范围测试**
   ```python
   # 检查时间范围是否正确
   assert factors_df.index.min() >= start_time
   assert factors_df.index.max() <= end_time
   ```

---

**修复完成时间**: 2025-11-21  
**修复人**: AI Assistant  
**状态**: ✅ 已完成

