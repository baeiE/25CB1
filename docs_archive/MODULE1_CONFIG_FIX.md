# Module 1 配置默认值问题修复报告

## 问题描述

在访问 http://127.0.0.1:8001/ 时，点击"添加默认标的"按钮，系统显示要添加10个标的，但配置文件 `configs/module1_config.yaml` 中设置的是2个。

**问题表现：**
- 第一次打开页面时，显示的最大标的数量是10
- 在配置页面保存一次配置后，显示正常（2个）
- WEB服务重启后，又恢复到10个

## 根本原因

在 `src/module1_subscription/app.py` 中，有多个位置使用硬编码的默认值，而不是从配置文件 `module1_config.yaml` 读取：

1. **`index()` 路由** (第637-643行) - 主页面加载配置
2. **`config_page()` 路由** (第664-670行) - 配置页面加载
3. **`get_config()` API** (第678-688行) - GET配置API
4. **`get_config_api()` API** (第1025-1053行) - 获取配置API（被前端使用）

这些位置在数据库中没有保存的配置时，都使用了硬编码的默认值：
```python
config = {
    'max_symbols': 2,  # 或者在某些地方是 10
    'subscription_levels': 'L1,L2,L10',
    'hot_threshold': 0.0
}
```

特别是 `get_config_api()` 函数在第1041行使用了硬编码值 `10`，导致前端"添加默认标的"功能读取到错误的数量。

## 修复方案

修改所有涉及默认配置的位置，改为从 `MODULE1_CONFIG` 读取配置文件中的值：

```python
# Use values from configuration file as defaults
subscription_config = MODULE1_CONFIG.get('subscription', {})
default_max_symbols = subscription_config.get('max_symbols', 2)
default_levels = subscription_config.get('subscription_levels', ['L1', 'L2', 'L10'])
default_hot_threshold = subscription_config.get('hot_threshold', 0.0)

# Convert levels list to comma-separated string if needed
if isinstance(default_levels, list):
    default_levels = ','.join(default_levels)

config = {
    'max_symbols': default_max_symbols,
    'subscription_levels': default_levels,
    'hot_threshold': default_hot_threshold
}
```

## 修复的代码位置

1. **`index()` 函数** (约639-653行) - 主页面路由
2. **`config_page()` 函数** (约677-692行) - 配置页面路由
3. **`get_config()` 函数** (约694-709行) - GET /api/config
4. **`get_config_api()` 函数** (约1038-1072行) - GET /api/get_config

## 修复效果

修复后：
- ✅ 第一次访问页面时，系统会从配置文件读取 `max_symbols: 2`
- ✅ "添加默认标的"功能会正确显示"添加默认热榜前2个标的"
- ✅ WEB服务重启后，配置仍然正确（从配置文件读取）
- ✅ 如果在界面上保存过配置，会优先使用数据库中的配置
- ✅ 所有默认值都从配置文件统一管理，便于维护

## 配置文件位置

`configs/module1_config.yaml`:
```yaml
subscription:
  max_symbols: 2                    # 最大标的数量
  hot_threshold: 0.0               # 热度阈值
  subscription_levels:             # 订阅级别
    - L1
    - L2
    - L10
```

## 测试验证

重启Module 1服务后，请验证：
1. 访问 http://127.0.0.1:8001/
2. 点击"添加默认标的"按钮
3. 确认提示信息显示："确定要添加默认热榜前2个标的吗？"
4. 状态概览区域显示"最大标的数"应为2

## 修复日期

2025-10-21

