# Module 5 因子值显示问题诊断指南

## 问题现象
悬停在K线图上时，右侧因子选择器面板中的"当前因子值"区域没有显示因子数值。

## 诊断步骤

### 1. 检查浏览器控制台日志

打开浏览器开发者工具（F12），查看 Console 标签页，应该能看到以下调试日志：

#### 1.1 因子选择日志
```
[KLineChart] 因子选择变化: 3 个因子, 显示模式: overlay, 数值模式: raw
[KLineChart] 选中的因子: [...]
```

如果看不到这些日志，说明：
- 因子选择器可能没有正确初始化
- `factors:changed` 事件可能没有正确触发

#### 1.2 数据加载日志
```
[KLineChart] 更新数据: 240 条K线
[KLineChart] 样本K线数据: {
  time: "...",
  hasFactorsMeta: true/false,
  factorsMeta: {...},
  selectedFactors: [...],
  factorValues: [...]
}
```

如果 `hasFactorsMeta` 为 `false` 或 `factorValues` 中所有值都是 `undefined`，说明：
- 后端没有返回因子数据
- 因子数据没有正确对齐到K线

#### 1.3 悬停事件日志
```
[KLineChart] 触发悬停事件: {time: "...", factors: [...]}
[FactorSelector] 收到悬停更新事件: {...}
[FactorSelector] updateHoverValues 调用: {...}
```

如果看不到这些日志，说明：
- 鼠标悬停事件没有正确触发
- 事件监听器没有正确绑定

### 2. 检查网络请求

在浏览器开发者工具的 Network 标签页中，查找 `/api/klines` 请求：

#### 2.1 检查请求参数
- 确认请求中包含 `factors` 参数，例如：`factors=InstantReturn,BigOrderInflow,VWAP`
- 确认请求中包含正确的 `symbol`、`start`、`end` 参数

#### 2.2 检查响应数据
打开响应内容，检查：
- `data.klines` 数组中每条K线是否包含因子字段（如 `InstantReturn`、`BigOrderInflow` 等）
- 是否包含 `factors_meta` 字段
- 因子值是否为数字（不是 `null` 或 `undefined`）

示例正确的响应：
```json
{
  "success": true,
  "data": {
    "klines": [
      {
        "time": "2025-11-18 09:30:00",
        "open": 234.5,
        "close": 235.2,
        "high": 235.8,
        "low": 234.3,
        "volume": 1000,
        "InstantReturn": 0.0012,
        "InstantReturn_imputed": false,
        "factors_meta": {
          "InstantReturn": {
            "value": 0.0012,
            "imputed": false
          }
        }
      }
    ]
  }
}
```

### 3. 检查数据库

如果网络请求返回的因子数据为空，检查数据库：

```sql
-- 检查是否有因子数据
SELECT 
    symbol,
    factor_name,
    COUNT(*) as count,
    MIN(timestamp) as first_time,
    MAX(timestamp) as last_time
FROM factor_values
WHERE symbol = '你的标的代码'
AND factor_name IN ('InstantReturn', 'BigOrderInflow', 'VWAP')
AND timestamp BETWEEN '2025-11-18 09:30:00' AND '2025-11-18 15:00:00'
GROUP BY symbol, factor_name;
```

如果没有数据，需要：
1. 运行 Module 3 计算因子
2. 确认因子名称拼写正确（区分大小写）

### 4. 检查前端组件初始化

在浏览器控制台执行：

```javascript
// 检查因子选择器是否初始化
const factorSelector = window.componentRegistry?.['factor-selector'];
console.log('因子选择器:', factorSelector);

// 检查K线图组件是否初始化
const klineChart = window.componentRegistry?.['kline-chart'];
console.log('K线图组件:', klineChart);

// 检查选中的因子
console.log('选中的因子:', klineChart?.selectedFactors);
```

### 5. 常见问题及解决方案

#### 问题1：控制台显示 "找不到 #hoverFactorValues 元素"
**原因**：因子选择器组件没有正确渲染
**解决**：
1. 检查页面中是否有因子选择器组件
2. 确认 `factor-selector.js` 已正确加载
3. 刷新页面重新初始化

#### 问题2：悬停时没有触发任何日志
**原因**：鼠标事件没有正确绑定
**解决**：
1. 确认鼠标悬停在K线上（不是均线或其他元素）
2. 检查图表是否正确初始化
3. 尝试刷新页面

#### 问题3：因子数据存在但显示为 "--"
**原因**：因子值格式问题或数据对齐问题
**解决**：
1. 检查 `getFactorMeta` 方法是否正确读取因子值
2. 检查 `formatHoverValue` 方法是否正确格式化
3. 查看控制台中的详细日志

#### 问题4：后端返回了因子数据，但前端没有显示
**原因**：数据对齐或事件触发问题
**解决**：
1. 检查 `align_factors_to_klines` 是否正确执行
2. 检查 `factors_meta` 字段是否正确生成
3. 检查前端 `getFactorMeta` 方法是否正确读取

## 快速测试

在浏览器控制台执行以下代码进行快速测试：

```javascript
// 手动触发悬停事件
const klineChart = window.componentRegistry?.['kline-chart'];
if (klineChart && klineChart.rawData && klineChart.rawData.length > 0) {
    console.log('测试悬停事件，使用第一条K线数据');
    klineChart.emitHoverEvent(0, {force: true});
}
```

如果看到日志输出，说明事件系统正常工作，问题可能在数据本身。

## 下一步

根据诊断结果：
1. 如果后端没有返回因子数据 → 检查数据库和 Module 3
2. 如果后端返回了数据但前端没有显示 → 检查数据对齐和事件绑定
3. 如果事件正常但显示为空 → 检查格式化函数

将诊断结果和日志信息提供给开发人员，可以更快定位问题。

