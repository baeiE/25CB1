# 18个核心因子详细表

**文档日期**: 2025-11-22  
**用途**: 因子测试、开发和维护参考

---

## 因子表结构说明

| 字段 | 说明 |
|------|------|
| **因子名称** | Module8中使用的因子名称 |
| **中文名称** | 因子的中文描述 |
| **数据源** | 需要的数据类型（L1/L2/L10） |
| **必需字段** | 计算因子需要的数据库字段 |
| **计算方法** | 因子的计算公式或逻辑 |
| **作用说明** | 因子的用途和意义 |
| **文件位置** | 因子实现的代码文件 |
| **类名** | 因子类的名称 |

---

## 一、价格动能因子（3个）

### 1. InstantReturn（瞬时涨幅）
标注：这个应该调用L2数据更级时更快

| 项目 | 内容 |
|------|------|
| **因子名称** | InstantReturn |
| **中文名称** | 瞬时涨幅 |
| **数据源** | L1 |
| **必需字段** | `timestamp`, `price` |
| **计算方法** | `瞬时涨幅 = (当前价 - N秒前价) / N秒前价`<br>默认N=10秒 |
| **作用说明** | 衡量短期价格变化率，捕捉价格快速波动信号 |
| **文件位置** | `src/module3_factor/backend/factors/price_factors.py:73-125` |
| **类名** | `InstantReturnFactor` |
| **参数** | `lookback_seconds=10` |
| **返回值** | Series，索引为timestamp，值为收益率（小数） |

---

### 2. Acceleration（加速度）
标注：这个应该调用L2数据更级时更快
| 项目 | 内容 |
|------|------|
| **因子名称** | Acceleration |
| **中文名称** | 加速度 |
| **数据源** | L1 |
| **必需字段** | `timestamp`, `price` |
| **计算方法** | `加速度 = Δ(收益率) = pct_change().diff()`<br>然后进行滚动平均平滑 |
| **作用说明** | 衡量价格变化速度的变化率（二阶导数），捕捉加速或减速信号 |
| **文件位置** | `src/module3_factor/backend/factors/price_factors.py:127-166` |
| **类名** | `AccelerationFactor` |
| **参数** | `window=10`（滚动窗口） |
| **返回值** | Series，索引为timestamp，值为加速度值 |

---

### 3. PriceBreakout（突破强度）
标注：这个应该调用L10数据更级时更快
| 项目 | 内容 |
|------|------|
| **因子名称** | PriceBreakout |
| **中文名称** | 突破强度 |
| **数据源** | L1 |
| **必需字段** | `price` |
| **计算方法** | `突破强度 = 滚动窗口内创新高的次数`<br>当前价等于滚动最高价时计数+1 |
| **作用说明** | 衡量价格突破的强度和持续性，值越大表示突破越强 |
| **文件位置** | `src/module3_factor/backend/factors/price_factors.py:37-71` |
| **类名** | `PriceBreakoutFactor` |
| **参数** | `window=20`（滚动窗口） |
| **返回值** | Series，索引为timestamp，值为突破次数 |

---

## 二、量能特征因子（3个）

### 4. BigOrderInflow（大单流入率）

| 项目 | 内容 |
|------|------|
| **因子名称** | BigOrderInflow |
| **中文名称** | 大单流入率 |
| **数据源** | L2 |
| **必需字段** | `timestamp`, `price`, `volume`, `trade_type`（可选） |
| **计算方法** | `大单流入率 = 大单买入量 / 总成交量`<br>大单阈值：默认50万元 |
| **作用说明** | 衡量大资金流入情况，值越大表示大单买入越多 |
| **文件位置** | `src/module3_factor/backend/factors/volume_factors.py:235-295` |
| **类名** | `BigOrderInflowFactor` |
| **参数** | `big_order_threshold=500000`, `window=20` |
| **返回值** | Series，索引为timestamp，值为比例（0-1） |
| **注意事项** | 需要L2数据判断买卖方向，如果没有trade_type会使用所有大单 |

---

### 5. VolumeConcentration（量能聚集度）
标注：这个应该调用L10加L2数据更级时更快
| 项目 | 内容 |
|------|------|
| **因子名称** | VolumeConcentration |
| **中文名称** | 量能聚集度 |
| **数据源** | L1/L2 |
| **必需字段** | `volume` |
| **计算方法** | `量能聚集度 = 成交量标准差 / 均值`（变异系数） |
| **作用说明** | 衡量成交量的波动性，值越大表示成交量波动越大 |
| **文件位置** | `src/module3_factor/backend/factors/volume_factors.py:297-323` |
| **类名** | `VolumeConcentrationFactor` |
| **参数** | `window=20` |
| **返回值** | Series，索引为timestamp，值为变异系数 |

---

### 6. VPDivergence（量价背离度）
标注：这个应该调用L10/L2数据更级时更快
| 项目 | 内容 |
|------|------|
| **因子名称** | VPDivergence |
| **中文名称** | 量价背离度 |
| **数据源** | L1/L2 |
| **必需字段** | `price`, `volume` |
| **计算方法** | `量价背离度 = 价格创新高时，成交量的衰减率`<br>`背离度 = 1 - (当前成交量 / 平均成交量)` |
| **作用说明** | 捕捉价格创新高但成交量衰减的情况，值越大表示背离越严重 |
| **文件位置** | `src/module3_factor/backend/factors/volume_factors.py:325-373` |
| **类名** | `VPDivergenceFactor` |
| **参数** | `window=20` |
| **返回值** | Series，索引为timestamp，值为背离度（0-1） |

---

## 三、订单流因子（3个）

### 7. OrderEatingSpeed（吃单速度）

| 项目 | 内容 |
|------|------|
| **因子名称** | OrderEatingSpeed |
| **中文名称** | 吃单速度 |
| **数据源** | L10 |
| **必需字段** | `timestamp`, `ask1_volume`（卖一档挂单量） |
| **计算方法** | `吃单速度 = 卖一档厚度减少的次数 / 时间（笔/秒）` |
| **作用说明** | 衡量主动买入的强度，值越大表示吃单越快，买入意愿越强 |
| **文件位置** | `src/module3_factor/backend/factors/orderflow_factors.py:13-65` |
| **类名** | `OrderEatingSpeedFactor` |
| **参数** | `window=10` |
| **返回值** | Series，索引为timestamp，值为速度（笔/秒） |
| **注意事项** | **必须使用L10订单簿数据**，缺少ask1_volume会返回空序列 |

---

### 8. OrderWallStability（挂单墙稳定性）

| 项目 | 内容 |
|------|------|
| **因子名称** | OrderWallStability |
| **中文名称** | 挂单墙稳定性 |
| **数据源** | L10 |
| **必需字段** | `bid1_volume`（买一档挂单量） |
| **计算方法** | `稳定性 = 1 / (买一档厚度的变异系数 + 0.01)`<br>值越大表示挂单墙越稳定 |
| **作用说明** | 衡量买盘支撑的稳定性，值越大表示买盘越稳定 |
| **文件位置** | `src/module3_factor/backend/factors/orderflow_factors.py:67-105` |
| **类名** | `OrderWallStabilityFactor` |
| **参数** | `window=20` |
| **返回值** | Series，索引为timestamp，值为稳定性分数 |
| **注意事项** | **必须使用L10订单簿数据**，缺少bid1_volume会返回空序列 |

---

### 9. BigOrderWithdraw（大单撤离率）

| 项目 | 内容 |
|------|------|
| **因子名称** | BigOrderWithdraw |
| **中文名称** | 大单撤离率 |
| **数据源** | L10 |
| **必需字段** | `ask*_volume`（卖盘挂单量，动态查找） |
| **计算方法** | `大单撤离率 = 卖盘大单突增的次数`<br>监控卖盘挂单量的突增 |
| **作用说明** | 捕捉大单撤离或压盘的信号，值越大表示大单撤离越多 |
| **文件位置** | `src/module3_factor/backend/factors/orderflow_factors.py:107-158` |
| **类名** | `BigOrderWithdrawFactor` |
| **参数** | `big_order_threshold=1000000`, `window=10` |
| **返回值** | Series，索引为timestamp，值为突增次数 |
| **注意事项** | **必须使用L10订单簿数据**，使用动态列名查找ask*_volume |

---

## 四、市场情绪因子（2个）

### 10. FollowStrength（跟风盘强度）
标注：这个应该调用L2数据或L10
| 项目 | 内容 |
|------|------|
| **因子名称** | FollowStrength |
| **中文名称** | 跟风盘强度 |
| **数据源** | L2（推荐）/ L1 |
| **必需字段** | `timestamp`, `price`, `volume`, `trade_type`（可选） |
| **计算方法** | `跟风盘强度 = 中小单买入量 / 总成交量`<br>中小单阈值：默认5万元 |
| **作用说明** | 衡量散户跟风买入的强度，值越大表示跟风盘越多 |
| **文件位置** | `src/module3_factor/backend/factors/composite_factors.py:133-185` |
| **类名** | `FollowStrengthFactor` |
| **参数** | `small_order_threshold=50000`, `window=20` |
| **返回值** | Series，索引为timestamp，值为比例（0-1） |
| **注意事项** | 建议使用L2数据判断买卖方向，如果没有trade_type会使用价格变化判断 |

---

### 11. ChaseRisk（追涨风险值）
标注：这个应该调用L10加L2数据更级时更快
| 项目 | 内容 |
|------|------|
| **因子名称** | ChaseRisk |
| **中文名称** | 追涨风险值 |
| **数据源** | L1/L2 |
| **必需字段** | `timestamp`, `price`, `volume`, `high_price`, `low_price`（可选） |
| **计算方法** | `追涨风险值 = (现价 - VWAP) / ATR`<br>VWAP：成交量加权平均价<br>ATR：平均真实波幅 |
| **作用说明** | 衡量当前价格偏离成交密集区的程度，值越大表示追涨风险越高 |
| **文件位置** | `src/module3_factor/backend/factors/composite_factors.py:187-243` |
| **类名** | `ChaseRiskFactor` |
| **参数** | `atr_period=14`, `vwap_window=20` |
| **返回值** | Series，索引为timestamp，值为风险值（可正可负） |

---

## 五、拉升专用因子（7个）

### 12. PulseIntensity（脉冲强度）

| 项目 | 内容 |
|------|------|
| **因子名称** | PulseIntensity |
| **中文名称** | 脉冲强度 |
| **数据源** | L2 |
| **必需字段** | `timestamp`, `price`, `volume`（或`l2_price`, `l2_volume`） |
| **计算方法** | 检测连续大买单的脉冲信号<br>连续N笔大单（默认3笔），间隔<1秒 |
| **作用说明** | 捕捉连续大单买入的脉冲信号，值=1表示检测到脉冲，0表示未检测到 |
| **文件位置** | `src/module3_factor/backend/factors/surge_factors.py:16-96` |
| **类名** | `PulseIntensityFactor` |
| **参数** | `threshold_amount=500000`, `interval_sec=1`, `consecutive=3` |
| **返回值** | Series，索引为timestamp，值为0或1 |
| **注意事项** | **已修复列名问题**，兼容`price`/`volume`和`l2_price`/`l2_volume` |

---

### 13. ExhaustionCounter（衰竭计数器）
标注：这个应该调用L10加L2数据更级时更快
| 项目 | 内容 |
|------|------|
| **因子名称** | ExhaustionCounter |
| **中文名称** | 衰竭计数器 |
| **数据源** | L1/L2 |
| **必需字段** | `timestamp`, `price`, `volume` |
| **计算方法** | 统计量价背离连续出现的次数<br>价格创新高 + 成交量衰减 → 计数+1 |
| **作用说明** | 衡量拉升衰竭的程度，值越大表示衰竭越严重 |
| **文件位置** | `src/module3_factor/backend/factors/surge_factors.py:98-176` |
| **类名** | `ExhaustionCounterFactor` |
| **参数** | `window_seconds=30`（重采样窗口） |
| **返回值** | Series，索引为timestamp，值为连续计数 |

---

### 14. VWAP（成交量加权均价）

| 项目 | 内容 |
|------|------|
| **因子名称** | VWAP |
| **中文名称** | 成交量加权平均价 |
| **数据源** | L2 |
| **必需字段** | `timestamp`, `price`, `volume`（或`l2_price`, `l2_volume`） |
| **计算方法** | `VWAP = Σ(价格 × 成交量) / Σ(成交量)`<br>滚动窗口计算（默认60秒） |
| **作用说明** | 衡量成交密集区的价格水平，用于判断当前价格是否偏离 |
| **文件位置** | `src/module3_factor/backend/factors/surge_factors.py:178-228` |
| **类名** | `VWAPFactor` |
| **参数** | `window_seconds=60` |
| **返回值** | Series，索引为timestamp，值为VWAP价格 |
| **注意事项** | **已修复列名问题**，兼容`price`/`volume`和`l2_price`/`l2_volume` |

---

### 15. BigOrderRatio（大单占比）

| 项目 | 内容 |
|------|------|
| **因子名称** | BigOrderRatio |
| **中文名称** | 大单占比 |
| **数据源** | L2 |
| **必需字段** | `timestamp`, `price`, `volume`（或`l2_price`, `l2_volume`） |
| **计算方法** | `大单占比 = 大单成交量 / 总成交量`<br>大单阈值：默认50万元 |
| **作用说明** | 衡量大单在总成交量中的占比，值越大表示大单交易越多 |
| **文件位置** | `src/module3_factor/backend/factors/surge_factors.py:230-292` |
| **类名** | `BigOrderRatioFactor` |
| **参数** | `window_seconds=30`, `threshold_amount=500000` |
| **返回值** | Series，索引为timestamp，值为比例（0-1） |
| **注意事项** | **已修复列名问题**，兼容`price`/`volume`和`l2_price`/`l2_volume` |

---

### 16. VolumeImpulse（量能脉冲）

| 项目 | 内容 |
|------|------|
| **因子名称** | VolumeImpulse |
| **中文名称** | 量能脉冲 |
| **数据源** | L2 |
| **必需字段** | `timestamp`, `volume` |
| **计算方法** | `量能脉冲 = 当前窗口量能 / 历史均值`<br>当前窗口：10秒，基准窗口：300秒 |
| **作用说明** | 衡量成交量的突增程度，值>2.0表示量能突增 |
| **文件位置** | `src/module3_factor/backend/factors/surge_factors.py:365-400+` |
| **类名** | `VolumeImpulseFactor` |
| **参数** | `window_sec=10`, `baseline_sec=300` |
| **返回值** | Series，索引为timestamp，值为脉冲倍数 |

---

### 17. RSI14（相对强弱指标）
标注：这个应该调用L10数据更级时更快
| 项目 | 内容 |
|------|------|
| **因子名称** | RSI14 |
| **中文名称** | 相对强弱指标 |
| **数据源** | L1 |
| **必需字段** | `price` |
| **计算方法** | `RSI = 100 - (100 / (1 + RS))`<br>`RS = 平均涨幅 / 平均跌幅`<br>使用EMA计算平均涨跌幅 |
| **作用说明** | 衡量价格动量的强弱，RSI>70表示超买，RSI<30表示超卖 |
| **文件位置** | `src/module3_factor/backend/factors/technical_factors.py:11-47` |
| **类名** | `RSIFactor` |
| **参数** | `period=14` |
| **返回值** | Series，索引为timestamp，值为RSI（0-100） |

---

### 18. Momentum（动量）
标注：这个应该调用L10数据更级时更快
| 项目 | 内容 |
|------|------|
| **因子名称** | Momentum |
| **中文名称** | 动量 |
| **数据源** | L1 |
| **必需字段** | `price` |
| **计算方法** | `动量 = N期收益率`<br>默认N=20 |
| **作用说明** | 衡量价格的中期趋势，值越大表示上涨动量越强 |
| **文件位置** | `src/module3_factor/backend/factors/composite_factors.py:11-33` |
| **类名** | `MomentumFactor` |
| **参数** | `period=20` |
| **返回值** | Series，索引为timestamp，值为收益率（小数） |

---

## 六、数据源汇总

### 按数据源分类统计

| 数据源 | 因子数量 | 因子列表 |
|--------|---------|---------|
| **L1** | 10个 | InstantReturn, Acceleration, PriceBreakout, VolumeConcentration, VPDivergence, ExhaustionCounter, RSI14, Momentum, ChaseRisk, VWAP |
| **L2** | 5个 | BigOrderInflow, PulseIntensity, BigOrderRatio, VolumeImpulse, FollowStrength（推荐） |
| **L10** | 3个 | OrderEatingSpeed, OrderWallStability, BigOrderWithdraw |

### 数据源要求说明

- **L1数据**: 行情快照数据，包含价格、成交量等基础信息
- **L2数据**: 逐笔成交数据，包含每笔交易的详细信息，可用于判断买卖方向
- **L10数据**: 订单簿数据，包含买卖档位的挂单信息

---

## 七、因子测试顺序建议

### 第一阶段：L1因子（10个）
1. InstantReturn
2. Acceleration
3. PriceBreakout
4. VolumeConcentration
5. VPDivergence
6. ExhaustionCounter
7. RSI14
8. Momentum
9. ChaseRisk
10. VWAP

### 第二阶段：L2因子（5个）
11. BigOrderInflow
12. PulseIntensity
13. BigOrderRatio
14. VolumeImpulse
15. FollowStrength

### 第三阶段：L10因子（3个）
16. OrderEatingSpeed
17. OrderWallStability
18. BigOrderWithdraw

---

## 八、测试检查清单

对每个因子，需要检查：

- [ ] 因子类是否存在
- [ ] 所需数据源是否可用
- [ ] 必需字段是否存在
- [ ] 因子值是否生成（不为空）
- [ ] 时间戳是否正确（DatetimeIndex）
- [ ] 有效值比例是否>10%
- [ ] 计算耗时是否<30秒
- [ ] 因子值范围是否合理

---

**文档更新时间**: 2025-11-22  
**维护人**: AI Assistant

