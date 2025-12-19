# Phase 4完成总结

## 执行时间
2025-11-13 14:55

## 完成状态
✅ Module8多因子源支持完成

## 实现内容

### 1. 增强数据库查询逻辑
**文件**: `src/module8_surge_predictor/backend/db_manager.py`

修改`get_factor_data()`方法:
- 添加`prefer_realtime`参数(默认True)
- 使用SQL窗口函数(ROW_NUMBER)优先选择realtime因子
- 同一时间戳有多个来源时,按优先级排序: realtime > batch > 其他
- 统计并记录因子来源分布
- 添加fallback机制,如果calculation_method字段不存在则回退到简单查询

#### SQL查询优化

```sql
WITH ranked_factors AS (
    SELECT 
        timestamp, factor_name, factor_value, calculation_method,
        ROW_NUMBER() OVER (
            PARTITION BY timestamp, factor_name 
            ORDER BY 
                CASE WHEN calculation_method = 'realtime' THEN 1
                     WHEN calculation_method = 'batch' THEN 2
                     ELSE 3 END
        ) as rn
    FROM factor_values
    WHERE symbol = %s AND timestamp BETWEEN %s AND %s
)
SELECT timestamp, factor_name, factor_value, calculation_method
FROM ranked_factors
WHERE rn = 1
ORDER BY timestamp, factor_name
```

#### 日志输出示例

```
✓ 读取到 1250 条因子数据,来源: {'realtime': 850, 'batch': 400}
```

### 2. 配置文件更新
**文件**: `src/module8_surge_predictor/configs/module8_config.yaml`

新增配置:
```yaml
scoring:
  # 因子数据源配置(新增)
  factor_sources:
    prefer_realtime: true    # 优先使用实时因子(Module2.5)
    fallback_to_batch: true  # 无实时因子时使用批量因子(Module3)
    max_factor_age: 60       # 最大因子年龄(秒),超过此时间认为因子过期
```

## 工作原理

### 因子选择逻辑

```
同一时间点有多个因子来源
    ↓
ROW_NUMBER窗口函数排序
    ├─ realtime (优先级1)
    ├─ batch (优先级2)
    └─ 其他 (优先级3)
    ↓
每个(timestamp, factor_name)组合只保留优先级最高的
    ↓
Module8获取最优因子进行预测
```

### 降级策略

1. **优先查询**: 使用带calculation_method的复杂查询
2. **如果失败**: 回退到简单查询(不区分来源)
3. **错误处理**: 所有异常都有fallback,不影响系统运行

### 兼容性

- ✅ 向后兼容: 如果calculation_method字段不存在,自动回退
- ✅ 混合数据: 支持batch和realtime因子共存
- ✅ 性能优化: 使用窗口函数,查询效率高

## 效果预期

### 场景1: 只有batch因子
- Module3正常计算因子
- Module8获取batch因子进行预测
- 系统正常运行

### 场景2: 只有realtime因子  
- Module2.5实时计算因子
- Module8获取realtime因子进行预测
- 延迟<1秒

### 场景3: 两者并存(推荐)
- Module3批量计算(5分钟间隔)
- Module2.5实时计算(<1秒)
- Module8优先使用realtime
- batch作为backup
- 系统最稳定

## 监控工具

新增脚本: `check_factor_sources.py`

功能:
- 检查calculation_method字段是否存在
- 统计各来源因子数量和分布
- 显示各标的最新因子时间
- 检测数据中断(>2分钟无更新)
- 自动添加缺失字段和索引

使用方法:
```bash
python check_factor_sources.py
```

## 下一步

Phase 5: 端到端测试和性能对比验证

