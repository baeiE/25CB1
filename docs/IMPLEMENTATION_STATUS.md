# 因子显示优化实施状态

**更新时间**: 2025-11-22

---

## ✅ 已完成的任务

### 1. 因子数据源优化 ✅
- **文件**: `src/module3_factor/backend/factor_manager.py`
- **状态**: 已完成
- **说明**: 修改了数据源加载逻辑，按因子优先级顺序加载（L2/L10优先）

### 2. 因子归一化功能 ✅
- **文件**: `src/module5_visualization/backend/db_manager.py`
- **状态**: 已完成
- **说明**: 
  - 添加了`_normalize_factors()`方法
  - 支持三种归一化方法：minmax, zscore, sigmoid
  - `load_factors()`方法支持`normalize`和`method`参数

### 3. K线API增强 ✅
- **文件**: `src/module5_visualization/app.py`
- **状态**: 已完成
- **说明**:
  - `/api/klines`端点支持`normalize`和`normalize_method`参数
  - 返回数据包含原始值和归一化值
  - 响应格式：`{factors: {factorName: {raw: [...], normalized: [...], timestamps: [...]}}}`

---

## ⏳ 待完成的任务

### 4. Module3因子计算API ⏳
- **文件**: `src/module3_factor/app.py`
- **状态**: 待实施
- **说明**: 添加`/api/factors/calculate`端点，支持实时计算因子

### 5. 前端显示模式切换 ⏳
- **文件**: `src/module5_visualization/web/static/js/components/factor-selector.js`
- **状态**: 待实施
- **说明**: 添加显示模式下拉框（原始值/归一化值）

### 6. 因子值格式化工具 ⏳
- **文件**: `src/module5_visualization/web/static/js/utils/factor-formatter.js`（新建）
- **状态**: 待实施
- **说明**: 创建因子值格式化类

### 7. 图表显示逻辑更新 ⏳
- **文件**: `src/module5_visualization/web/static/js/echarts-manager.js`
- **状态**: 待实施
- **说明**: 根据显示模式选择使用原始值或归一化值

### 8. Tooltip更新 ⏳
- **文件**: `src/module5_visualization/web/static/js/echarts-manager.js`
- **状态**: 待实施
- **说明**: Tooltip显示原始值和归一化值

### 9. 因子配置文件更新 ⏳
- **文件**: `src/module5_visualization/configs/factors.yaml`
- **状态**: 待实施
- **说明**: 添加format、precision、normalize_method字段

---

## 📋 API使用说明

### K线API（已更新）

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

## 🎯 下一步行动

1. **前端开发**: 实现显示模式切换和因子值格式化
2. **测试**: 测试所有18个因子的显示
3. **文档**: 更新用户使用文档

---

**文档创建时间**: 2025-11-22

