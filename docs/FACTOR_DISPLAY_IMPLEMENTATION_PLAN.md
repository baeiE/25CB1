# 因子显示优化实施计划

**目标**: 在 http://127.0.0.1:8005/ 实现所有18个因子的显示，支持原始值/归一化值切换

**日期**: 2025-11-22

---

## 一、现状分析

### 1. 现有功能
- ✅ Module5已有因子显示功能
- ✅ 支持从`factor_values`表加载因子数据
- ✅ 因子数据对齐到K线时间戳
- ✅ 前端有因子选择器组件
- ✅ 因子配置文件`factors.yaml`已存在

### 2. 需要改进的地方
- ❌ 因子数据源未使用L2/L10优先策略
- ❌ API未返回归一化值
- ❌ 前端未提供显示模式切换（原始值/归一化值）
- ❌ 因子值显示格式未统一

---

## 二、实施步骤

### 阶段1: 后端API增强（优先级：高）

#### 步骤1.1: 修改Module5的因子数据加载逻辑
**文件**: `src/module5_visualization/backend/db_manager.py`

**任务**:
1. 修改`load_factors()`方法，支持从Module3实时计算因子（如果数据库中没有）
2. 调用Module3的因子计算API，使用L2/L10优先策略
3. 返回原始值和归一化值两种格式

**实现要点**:
```python
def load_factors(self, symbol: str, factor_names: List[str], 
                 start_time: datetime, end_time: datetime,
                 normalize: bool = False, method: str = 'minmax') -> pd.DataFrame:
    """
    加载因子数据
    
    Args:
        normalize: 是否返回归一化值
        method: 归一化方法 ('minmax', 'zscore', 'sigmoid')
    
    Returns:
        DataFrame包含原始值和归一化值
    """
    # 1. 先从数据库查询
    # 2. 如果缺失，调用Module3 API计算
    # 3. 计算归一化值
    # 4. 返回两种格式
```

#### 步骤1.2: 添加因子归一化API端点
**文件**: `src/module5_visualization/app.py`

**新增API**:
```python
@app.route('/api/factors/normalize', methods=['POST'])
def normalize_factors():
    """
    归一化因子值
    
    请求体:
    {
        "values": [0.001, 0.002, ...],
        "method": "minmax"  # minmax, zscore, sigmoid
    }
    
    返回:
    {
        "normalized": [0.2, 0.4, ...],
        "stats": {"min": 0.001, "max": 0.005, "mean": 0.003}
    }
    """
```

#### 步骤1.3: 修改K线API，返回归一化值
**文件**: `src/module5_visualization/app.py`

**修改**: `/api/klines`端点
- 添加`normalize`参数（可选）
- 返回因子数据时，同时返回原始值和归一化值

**返回格式**:
```json
{
    "success": true,
    "data": {
        "klines": [...],
        "factors": {
            "InstantReturn": {
                "raw": [0.001, 0.002, ...],
                "normalized": [0.2, 0.4, ...],
                "timestamps": [...]
            }
        }
    }
}
```

---

### 阶段2: Module3集成（优先级：高）

#### 步骤2.1: 添加因子计算API端点
**文件**: `src/module3_factor/app.py`

**新增API**:
```python
@app.route('/api/factors/calculate', methods=['POST'])
def calculate_factors():
    """
    实时计算因子值
    
    请求体:
    {
        "symbol": "113575.SH",
        "start_time": "2025-11-21T09:30:00",
        "end_time": "2025-11-21T15:00:00",
        "factor_names": ["InstantReturn", "Acceleration", ...]
    }
    
    返回:
    {
        "success": true,
        "factors": {
            "InstantReturn": {
                "values": [...],
                "timestamps": [...]
            }
        }
    }
    """
```

#### 步骤2.2: 确保因子使用L2/L10数据源
**文件**: `src/module3_factor/backend/factor_manager.py`

**任务**:
- 确保`calculate_factors()`方法优先使用L2/L10数据
- 如果L2/L10数据不可用，降级使用L1数据

---

### 阶段3: 前端显示优化（优先级：中）

#### 步骤3.1: 添加显示模式切换控件
**文件**: `src/module5_visualization/web/static/js/components/factor-selector.js`

**新增功能**:
- 添加"显示模式"下拉框：
  - 原始值
  - 归一化值（Min-Max）
  - 归一化值（Z-Score）
  - 归一化值（Sigmoid）

#### 步骤3.2: 修改因子值显示格式
**文件**: `src/module5_visualization/web/static/js/echarts-manager.js`

**修改**: `addFactorsToOption()`方法
- 根据显示模式选择使用原始值或归一化值
- 统一因子值的显示格式（根据因子类型）

#### 步骤3.3: 更新Tooltip显示
**文件**: `src/module5_visualization/web/static/js/echarts-manager.js`

**修改**: Tooltip格式化函数
- 显示原始值和归一化值（如果可用）
- 根据因子类型格式化显示（百分比、小数位数等）

---

### 阶段4: 因子值格式化（优先级：中）

#### 步骤4.1: 创建因子值格式化工具
**文件**: `src/module5_visualization/web/static/js/utils/factor-formatter.js`（新建）

**功能**:
```javascript
class FactorFormatter {
    /**
     * 格式化因子值显示
     * @param {string} factorName - 因子名称
     * @param {number} rawValue - 原始值
     * @param {number} normalizedValue - 归一化值（可选）
     * @param {string} displayMode - 显示模式
     * @returns {string} 格式化后的字符串
     */
    static format(factorName, rawValue, normalizedValue, displayMode) {
        // 根据因子类型和显示模式格式化
    }
}
```

#### 步骤4.2: 更新因子配置文件
**文件**: `src/module5_visualization/configs/factors.yaml`

**添加字段**:
```yaml
- name: InstantReturn
  display_name: 瞬时收益率
  format: 'percentage'  # percentage, decimal, integer, price
  precision: 2          # 小数位数
  normalize_method: 'sigmoid'  # 推荐的归一化方法
```

---

### 阶段5: 测试验证（优先级：高）

#### 步骤5.1: 单元测试
- 测试因子数据加载（L2/L10优先）
- 测试归一化计算
- 测试API返回格式

#### 步骤5.2: 集成测试
- 测试18个因子都能正确显示
- 测试显示模式切换
- 测试因子值格式化

#### 步骤5.3: 端到端测试
- 在浏览器中测试完整流程
- 验证所有因子在图表中正确显示
- 验证Tooltip显示正确

---

## 三、详细实施清单

### 后端任务

- [ ] **任务1**: 修改`db_manager.load_factors()`支持归一化
  - 文件: `src/module5_visualization/backend/db_manager.py`
  - 预计时间: 2小时

- [ ] **任务2**: 添加归一化API端点
  - 文件: `src/module5_visualization/app.py`
  - 预计时间: 1小时

- [ ] **任务3**: 修改K线API返回归一化值
  - 文件: `src/module5_visualization/app.py`
  - 预计时间: 2小时

- [ ] **任务4**: Module3添加因子计算API
  - 文件: `src/module3_factor/app.py`
  - 预计时间: 2小时

- [ ] **任务5**: 确保因子使用L2/L10数据源
  - 文件: `src/module3_factor/backend/factor_manager.py`
  - 预计时间: 1小时

### 前端任务

- [ ] **任务6**: 添加显示模式切换控件
  - 文件: `src/module5_visualization/web/static/js/components/factor-selector.js`
  - 预计时间: 2小时

- [ ] **任务7**: 创建因子值格式化工具
  - 文件: `src/module5_visualization/web/static/js/utils/factor-formatter.js`（新建）
  - 预计时间: 3小时

- [ ] **任务8**: 修改图表显示逻辑
  - 文件: `src/module5_visualization/web/static/js/echarts-manager.js`
  - 预计时间: 3小时

- [ ] **任务9**: 更新Tooltip显示
  - 文件: `src/module5_visualization/web/static/js/echarts-manager.js`
  - 预计时间: 2小时

- [ ] **任务10**: 更新因子配置文件
  - 文件: `src/module5_visualization/configs/factors.yaml`
  - 预计时间: 1小时

### 测试任务

- [ ] **任务11**: 编写单元测试
  - 预计时间: 3小时

- [ ] **任务12**: 集成测试
  - 预计时间: 2小时

- [ ] **任务13**: 端到端测试
  - 预计时间: 2小时

---

## 四、实施顺序

### 第一优先级（核心功能）
1. 任务5: 确保因子使用L2/L10数据源
2. 任务1: 修改`load_factors()`支持归一化
3. 任务3: 修改K线API返回归一化值
4. 任务8: 修改图表显示逻辑

### 第二优先级（增强功能）
5. 任务6: 添加显示模式切换控件
6. 任务7: 创建因子值格式化工具
7. 任务9: 更新Tooltip显示

### 第三优先级（完善功能）
8. 任务2: 添加归一化API端点
9. 任务4: Module3添加因子计算API
10. 任务10: 更新因子配置文件

### 第四优先级（测试）
11. 任务11-13: 各种测试

---

## 五、预期结果

### 功能目标
1. ✅ 所有18个因子都能在 http://127.0.0.1:8005/ 正确显示
2. ✅ 因子使用L2/L10数据源（如果可用）
3. ✅ 支持原始值/归一化值切换显示
4. ✅ 因子值格式化统一（百分比、小数位数等）
5. ✅ Tooltip显示原始值和归一化值

### 性能目标
- 因子数据加载时间 < 3秒
- 图表渲染时间 < 1秒
- 显示模式切换响应时间 < 0.5秒

---

## 六、风险与应对

### 风险1: Module3 API不可用
**应对**: 降级使用数据库中的因子值

### 风险2: L2/L10数据缺失
**应对**: 自动降级使用L1数据

### 风险3: 归一化计算性能问题
**应对**: 使用缓存，批量计算

### 风险4: 前端显示性能问题
**应对**: 使用虚拟滚动，限制显示数据点数量

---

**文档创建时间**: 2025-11-22  
**预计完成时间**: 2-3天  
**负责人**: AI Assistant

