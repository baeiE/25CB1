# 因子显示功能说明

**更新时间**: 2025-11-22

---

## 🎯 功能概述

在 http://127.0.0.1:8005/ 现在可以完整显示所有18个核心因子，支持原始值和归一化值切换显示。

---

## ✨ 核心功能

### 1. 因子数据源优化

根据`FACTOR_TABLE.md`中的标注，因子会优先使用更及时的数据源：

- **L2优先**: InstantReturn, Acceleration
- **L10优先**: PriceBreakout, RSI14, Momentum  
- **L10+L2优先**: VolumeConcentration, VPDivergence, ChaseRisk, ExhaustionCounter
- **L2/L10优先**: FollowStrength

如果优先数据源不可用，会自动降级使用L1数据。

### 2. 数值模式切换

在因子选择器中新增"数值模式"下拉框，支持4种模式：

1. **原始值**: 显示因子的原始计算值
2. **归一化值 (Min-Max)**: 映射到[0, 1]范围
3. **归一化值 (Z-Score)**: 标准化到均值0，标准差1
4. **归一化值 (Sigmoid)**: 使用sigmoid函数映射到(0, 1)

切换模式后，图表会自动重新加载并应用新的显示模式。

### 3. 因子值格式化

根据因子类型自动格式化显示：

- **收益率类** (InstantReturn, Momentum): 显示为百分比，如 `0.12%`
- **比例类** (BigOrderInflow, BigOrderRatio): 显示为百分比，如 `45.67%`
- **计数类** (PriceBreakout, PulseIntensity, ExhaustionCounter): 显示为整数，如 `5`
- **技术指标** (RSI14): 显示为小数，如 `65.43`
- **价格类** (VWAP): 显示为价格，如 `¥123.456`

### 4. Tooltip增强

鼠标悬停在K线上时，Tooltip会显示：

- K线数据（开高低收、成交量）
- 均线值（MA5、MA10、MA20）
- **因子值**（原始值 + 归一化值）

---

## 📋 使用步骤

### ⚠️ 前置条件

**重要：使用前必须先有数据！**

1. **启动数据库服务**（PostgreSQL）
2. **运行 Module 2 采集数据**
   ```bash
   cd src/module2_data_collector
   python app.py
   ```
   确保 Module 2 已经采集了市场数据（L1/L2/L10）

3. **运行 Module 3 计算因子**（可选，但推荐）
   ```bash
   cd src/module3_factor
   python app.py
   ```
   确保因子值已经计算并存储到数据库

### 步骤1: 启动 Module 5

```bash
cd src/module5_visualization
python app.py
```

### 步骤2: 访问页面
打开浏览器访问：http://127.0.0.1:8005/

### 步骤3: 选择日期和标的
- **先选择日期**：在顶部控制栏的"日期"下拉框中选择日期（如：2025-11-21）
  - 如果日期列表为空，说明数据库中没有数据，请先运行 Module 2 采集数据
- **再选择标的**：选择日期后，系统会自动加载该日期的标的列表，然后选择标的（如：113575.SH）

### 步骤3: 选择因子
- 在左侧因子面板勾选要显示的因子
- 默认已选择3个重要因子：InstantReturn, BigOrderInflow, VWAP

### 步骤4: 选择数值模式（新功能）
- 在因子选择器中选择"数值模式"
- 可选：
  - **原始值**: 查看因子的实际计算值
  - **归一化值 (Min-Max)**: 所有因子映射到[0,1]，便于对比
  - **归一化值 (Z-Score)**: 标准化显示，适合统计分析
  - **归一化值 (Sigmoid)**: 平滑映射，适合概率解释

### 步骤5: 加载数据
- 点击**"加载数据"**按钮
- 系统会根据选择的数值模式加载对应数据

### 步骤6: 查看因子可视化
- 因子曲线会叠加在K线图上（使用右侧Y轴）
- 每个因子使用不同颜色显示
- 可以在图例中点击因子名称来显示/隐藏该因子
- 鼠标悬停查看Tooltip，显示原始值和归一化值

---

## 🔍 18个因子列表

### 价格动能（3个）
1. **InstantReturn** - 瞬时收益率（L2优先）
2. **Acceleration** - 加速度（L2优先）
3. **PriceBreakout** - 价格突破（L10优先）

### 量能特征（3个）
4. **BigOrderInflow** - 大单流入
5. **VolumeConcentration** - 成交量集中度（L10+L2优先）
6. **VPDivergence** - 量价背离（L10/L2优先）

### 订单流（3个）
7. **OrderEatingSpeed** - 吃单速度
8. **OrderWallStability** - 订单墙稳定性
9. **BigOrderRatio** - 大单比例

### 拉升专用（3个）
10. **PulseIntensity** - 脉冲强度
11. **VolumeImpulse** - 量能冲击
12. **ExhaustionCounter** - 衰竭计数（L10+L2优先）

### 市场情绪（2个）
13. **FollowStrength** - 跟随强度（L2/L10优先）
14. **ChaseRisk** - 追涨风险（L10+L2优先）

### 技术指标（4个）
15. **VWAP** - 成交量加权均价
16. **BigOrderWithdraw** - 大单撤单
17. **RSI14** - RSI相对强弱（L10优先）
18. **Momentum** - 动量（L10优先）

---

## 🎨 因子颜色说明

每个因子都有独特的颜色，便于区分：

- **价格动能**: 红色系 (#ff6b6b, #ff8787, #ffa8a8)
- **量能特征**: 蓝色系 (#4dabf7, #74c0fc, #339af0)
- **订单流**: 绿色系 (#51cf66, #69db7c, #40c057)
- **拉升专用**: 黄色系 (#ffd43b, #ffec8c, #ffc947)
- **市场情绪**: 紫色系 (#845ef7, #9775fa)
- **技术指标**: 橙色系 (#ff922b, #ffab47, #ffa94d, #ffb84d)

---

## 💡 使用建议

### 对比多个因子
- 使用**归一化值 (Min-Max)**模式
- 所有因子映射到[0,1]范围，便于在同一图表中对比

### 查看因子实际值
- 使用**原始值**模式
- 适合专业用户，查看因子的实际计算值

### 统计分析
- 使用**归一化值 (Z-Score)**模式
- 标准化显示，适合统计分析

### 概率解释
- 使用**归一化值 (Sigmoid)**模式
- 平滑映射，适合概率类解释

---

## 🔧 技术细节

### API调用示例

```javascript
// 加载K线数据（带归一化）
GET /api/klines?symbol=113575.SH&factors=InstantReturn,Acceleration&normalize=true&normalize_method=minmax
```

### 响应格式

```json
{
    "success": true,
    "data": {
        "klines": [...],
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

## ✅ 测试检查

- [x] 所有18个因子都能正确显示
- [x] 数值模式切换正常工作
- [x] Tooltip显示原始值和归一化值
- [x] 因子值格式化正确（百分比、小数、整数、价格）
- [x] 因子使用L2/L10数据源（如果可用）

---

**文档创建时间**: 2025-11-22  
**状态**: ✅ 功能已完成

