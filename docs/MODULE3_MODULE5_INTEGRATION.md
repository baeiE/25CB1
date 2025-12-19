# 模块3与模块5集成说明

**更新时间**: 2025-11-22  
**状态**: ✅ 已完成

---

## 🎯 功能概述

模块5（可视化）现在可以直接调用模块3（因子计算引擎）的因子管理功能，实现因子列表的动态获取和统一管理。

---

## ✨ 核心功能

### 1. 模块3因子管理API

模块3新增 `/api/factors/list` API端点，返回与模块5兼容的因子列表格式：

**端点**: `GET /api/factors/list`

**响应格式**:
```json
{
    "success": true,
    "data": {
        "factors": [
            {
                "name": "InstantReturn",
                "display_name": "瞬时收益率",
                "group": "price_momentum",
                "unit": "%",
                "range": [-5, 5],
                "default_threshold": 0.5,
                "color": "#ff6b6b",
                "description": "价格瞬时变化率",
                "format": "percentage",
                "precision": 2,
                "normalize_method": "sigmoid",
                "category": "price",
                "required_sources": ["L2", "L1"]
            },
            ...
        ],
        "groups": {
            "price_momentum": {
                "name": "价格动能",
                "color": "#ff6b6b",
                "description": "价格变化相关因子"
            },
            ...
        },
        "default_rules": {...},
        "source": "module3"
    }
}
```

### 2. 模块5集成模块3

模块5的 `/api/factors/list` 现在支持：

1. **优先从模块3获取**（如果启用）
   - 检查配置 `integrations.module3.enabled` 和 `use_module3_factors`
   - 调用模块3的 `/api/factors/list` API
   - 返回模块3的因子列表

2. **降级到本地配置**（如果模块3不可用）
   - 如果模块3不可用或请求失败，使用本地 `configs/factors.yaml`
   - 确保系统始终可用

---

## 🔧 配置说明

### 模块5配置 (`module5_config.yaml`)

```yaml
integrations:
  # 模块3（因子计算引擎）配置
  module3:
    enabled: true  # 是否启用模块3集成
    url: "http://127.0.0.1:8003"  # 模块3的URL
    timeout: 5  # API请求超时时间（秒）
    use_module3_factors: true  # 是否优先使用模块3的因子列表
```

### 模块3因子元数据 (`module3_factor/configs/factor_metadata.yaml`)

模块3使用 `factor_metadata.yaml` 存储因子的显示元数据：

- `display_name`: 显示名称
- `group`: 分组（price_momentum, volume, order_flow等）
- `color`: 颜色
- `format`: 格式化类型（percentage, decimal, integer, price）
- `precision`: 精度
- `normalize_method`: 归一化方法
- `category`: 因子类别（price, volume, technical等）

---

## 📋 使用流程

### ⚠️ 前置条件

**重要：使用前必须先有数据！**

1. **启动数据库服务**（PostgreSQL）
2. **运行 Module 2 采集数据**（至少一个交易日）
3. **确保数据库中有数据**（日期列表不为空）

详细步骤请参考：[Module 5 快速开始指南](MODULE5_QUICKSTART.md)

### 1. 启动模块3

```bash
cd src/module3_factor
python app.py
```

模块3会在 `http://127.0.0.1:8003` 启动。

**验证**：访问 http://127.0.0.1:8003/api/status 确认服务正常

### 2. 配置模块5

编辑 `src/module5_visualization/configs/module5_config.yaml`：

```yaml
integrations:
  module3:
    enabled: true
    url: "http://127.0.0.1:8003"
    use_module3_factors: true
```

### 3. 启动模块5

```bash
cd src/module5_visualization
python app.py
```

模块5会在 `http://127.0.0.1:8005` 启动。

**检查启动日志**：
- ✅ "✓ 数据库连接成功" - 数据库连接正常
- ✅ "✓ 所有组件初始化完成" - 初始化成功
- ❌ "数据库管理器未初始化" - 检查数据库配置

### 4. 访问模块5

打开浏览器访问 `http://127.0.0.1:8005/`

**使用步骤**：
1. **先选择日期**：在顶部控制栏的"日期"下拉框中选择日期
   - 如果日期列表为空，说明数据库中没有数据，请先运行 Module 2 采集数据
2. **再选择标的**：选择日期后，系统会自动加载该日期的标的列表
3. **选择因子**：因子选择器会自动从模块3获取因子列表（如果启用）
4. **加载数据**：点击"加载数据"按钮查看图表

---

## 🔍 API调用示例

### 从模块5调用模块3

```python
import requests

# 模块5的因子列表API会自动调用模块3
response = requests.get('http://127.0.0.1:8005/api/factors/list')
data = response.json()

if data['success']:
    factors = data['data']['factors']
    source = data['data'].get('source', 'local')  # 'module3' 或 'local'
    print(f"因子来源: {source}")
    print(f"因子数量: {len(factors)}")
```

### 直接调用模块3

```python
import requests

# 直接调用模块3的因子列表API
response = requests.get('http://127.0.0.1:8003/api/factors/list')
data = response.json()

if data['success']:
    factors = data['data']['factors']
    print(f"模块3注册的因子数量: {len(factors)}")
```

---

## 🎨 因子元数据映射

模块3的因子实例信息会与元数据配置合并：

| 字段 | 来源 | 说明 |
|------|------|------|
| `name` | 因子实例 | 因子代码名 |
| `display_name` | 元数据配置 | 显示名称 |
| `group` | 元数据配置 | 分组（用于UI显示） |
| `category` | 因子实例 | 因子类别（price/volume等） |
| `required_sources` | 因子实例 | 需要的数据源（L1/L2/L10） |
| `color`, `format`, `precision` | 元数据配置 | 显示相关配置 |

---

## ✅ 优势

1. **统一管理**: 因子定义集中在模块3，避免重复配置
2. **动态更新**: 模块3新增因子后，模块5自动获取
3. **降级保护**: 模块3不可用时，模块5仍可使用本地配置
4. **向后兼容**: 不影响现有功能，可逐步迁移

---

## 🚀 下一步

1. **测试**: 验证模块3和模块5的集成是否正常工作
2. **扩展**: 考虑添加因子计算API的集成
3. **优化**: 添加缓存机制，减少API调用

---

**文档创建时间**: 2025-11-22  
**状态**: ✅ 实施完成

