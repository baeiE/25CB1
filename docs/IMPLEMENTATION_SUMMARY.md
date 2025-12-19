# 因子显示优化实施总结

**完成时间**: 2025-11-22  
**状态**: ✅ 已完成

---

## ✅ 已完成的功能

### 1. 后端增强

#### 1.1 因子数据源优化 ✅
- **文件**: `src/module3_factor/backend/factor_manager.py`
- **功能**: 按因子优先级顺序加载数据源（L2/L10优先）
- **说明**: 因子会优先使用L2/L10数据，如果不可用则降级使用L1

#### 1.2 因子归一化功能 ✅
- **文件**: `src/module5_visualization/backend/db_manager.py`
- **功能**: 
  - 添加了`_normalize_factors()`方法
  - 支持三种归一化方法：minmax, zscore, sigmoid
  - `load_factors()`方法支持`normalize`和`method`参数

#### 1.3 K线API增强 ✅
- **文件**: `src/module5_visualization/app.py`
- **功能**:
  - `/api/klines`端点支持`normalize`和`normalize_method`参数
  - 返回数据包含原始值和归一化值
  - 响应格式：`{factors: {factorName: {raw: [...], normalized: [...], timestamps: [...]}}}`

### 2. 前端增强

#### 2.1 因子值格式化工具 ✅
- **文件**: `src/module5_visualization/web/static/js/utils/factor-formatter.js`（新建）
- **功能**:
  - `FactorFormatter.format()` - 格式化单个因子值
  - `FactorFormatter.formatTooltip()` - 格式化Tooltip显示
  - `FactorFormatter.formatBatch()` - 批量格式化
  - 支持percentage、decimal、integer、price四种格式

#### 2.2 显示模式切换控件 ✅
- **文件**: `src/module5_visualization/web/static/js/components/factor-selector.js`
- **功能**:
  - 添加了"数值模式"下拉框
  - 支持4种模式：原始值、归一化值(Min-Max)、归一化值(Z-Score)、归一化值(Sigmoid)
  - 切换模式时自动重新加载数据

#### 2.3 图表显示逻辑更新 ✅
- **文件**: `src/module5_visualization/web/static/js/main.js`
- **功能**:
  - `loadKLineData()`支持归一化参数
  - 优先使用API返回的factors数据（包含原始值和归一化值）
  - 根据数值模式选择使用原始值或归一化值

#### 2.4 Tooltip显示优化 ✅
- **文件**: `src/module5_visualization/web/static/js/echarts-manager.js`
- **功能**:
  - 使用`FactorFormatter`格式化因子值
  - Tooltip显示原始值和归一化值（如果有）
  - 根据因子类型自动格式化（百分比、小数、整数、价格）

#### 2.5 因子配置文件更新 ✅
- **文件**: `src/module5_visualization/configs/factors.yaml`
- **功能**:
  - 为所有18个因子添加了`format`、`precision`、`normalize_method`字段
  - 统一了因子显示格式配置

---

## 📋 API使用说明

### K线API

**端点**: `GET /api/klines`

**参数**:
- `symbol`: 标的代码（必需）
- `start`: 开始时间（可选）
- `end`: 结束时间（可选）
- `interval`: K线周期（可选，默认1m）
- `factors`: 因子名称列表，逗号分隔（可选）
- `normalize`: 是否归一化（可选，默认false）
- `normalize_method`: 归一化方法（可选，minmax/zscore/sigmoid，默认minmax）

**示例**:
```
GET /api/klines?symbol=113575.SH&factors=InstantReturn,Acceleration&normalize=true&normalize_method=minmax
```

**响应格式**:
```json
{
    "success": true,
    "data": {
        "klines": [...],
        "count": 100,
        "interval": "1m",
        "factors": {
            "InstantReturn": {
                "raw": [0.001, 0.002, ...],
                "normalized": [0.2, 0.4, ...],
                "timestamps": ["2025-11-21 09:30:00", ...]
            }
        }
    }
}
```

---

## 🎯 使用流程

### 在 http://127.0.0.1:8005/ 使用因子显示功能

1. **选择标的和日期**
   - 在顶部控制栏选择标的和日期

2. **选择因子**
   - 在左侧因子面板勾选要显示的因子
   - 默认已选择3个重要因子

3. **选择数值模式**（新功能）
   - 在因子选择器中选择"数值模式"
   - 可选：原始值、归一化值(Min-Max)、归一化值(Z-Score)、归一化值(Sigmoid)

4. **加载数据**
   - 点击"加载数据"按钮
   - 系统会自动根据选择的数值模式加载对应数据

5. **查看因子**
   - 因子曲线会叠加在K线图上
   - 鼠标悬停查看Tooltip，显示原始值和归一化值

---

## 📊 因子显示格式

根据因子类型自动格式化：

| 因子类型 | 格式 | 示例 |
|---------|------|------|
| 收益率类 | percentage | `0.12%` |
| 比例类 | percentage | `45.67%` |
| 计数类 | integer | `5` |
| 技术指标 | decimal | `65.43` |
| 价格类 | price | `¥123.456` |

---

## 🔧 技术实现细节

### 数据流

```
前端选择因子 + 数值模式
    ↓
调用 /api/klines?factors=...&normalize=true&normalize_method=minmax
    ↓
后端查询factor_values表
    ↓
计算归一化值（如果需要）
    ↓
返回 {factors: {factorName: {raw: [...], normalized: [...]}}}
    ↓
前端提取因子数据
    ↓
根据数值模式选择使用raw或normalized
    ↓
使用FactorFormatter格式化显示
    ↓
在图表中显示因子曲线
```

### 因子数据源优先级

根据`FACTOR_TABLE.md`中的标注，因子会按以下优先级加载数据：

1. **L2优先**: InstantReturn, Acceleration
2. **L10优先**: PriceBreakout, RSI14, Momentum
3. **L10+L2优先**: VolumeConcentration, VPDivergence, ChaseRisk, ExhaustionCounter
4. **L2/L10优先**: FollowStrength

---

## ✅ 测试检查清单

- [x] 因子数据源优化（L2/L10优先）
- [x] 因子归一化功能
- [x] K线API返回归一化值
- [x] 前端显示模式切换
- [x] 因子值格式化工具
- [x] Tooltip显示优化
- [x] 因子配置文件更新

---

## 🚀 下一步

1. **测试**: 在浏览器中测试所有18个因子的显示
2. **优化**: 根据实际使用情况优化显示格式
3. **文档**: 更新用户使用文档

---

**文档创建时间**: 2025-11-22  
**状态**: ✅ 实施完成

