# Module8 综合得分系统 - 快速开始

## 🚀 3步开始使用

### 步骤1: 启动Module8服务

```bash
cd src/module8_surge_predictor
python app.py
```

等待看到：
```
✓ 所有组件初始化完成
启动Web服务: http://0.0.0.0:8008
```

### 步骤2: 访问排名页面

浏览器打开: **http://localhost:8008/signal-ranking**

### 步骤3: 查看实时排名

- 🟢 交易时间内会自动刷新（30秒一次）
- 📊 点击"详情"查看得分明细
- 🔬 点击"回测"验证信号有效性

---

## ❓ 常见问题

### Q: 显示"暂无信号数据"？

**原因**: 没有预测数据或得分未计算

**解决**:
1. 确保模型已训练: `python train.py --days 7 --force`
2. 启动得分引擎（可选）:
   ```bash
   curl -X POST http://localhost:8008/api/signals/start-scoring
   ```
3. 等待交易时间（9:30-15:00）

### Q: 得分如何计算？

**公式**:
```
综合得分 = 
    模型置信度(40%) + 
    价格动能(15%) + 
    量能特征(15%) + 
    订单流(15%) + 
    拉升因子(10%) + 
    市场情绪(5%)
```

### Q: 如何调整权重？

编辑 `configs/module8_config.yaml`:
```yaml
scoring:
  weights:
    model_confidence: 0.40  # 可调整
    price_momentum: 0.15
    # ... 其他权重
```

---

## 🎯 核心功能

| 功能 | 说明 |
|------|------|
| 实时排名 | 按综合得分排序所有标的 |
| 交易时间过滤 | 只显示09:30-15:00的信号 |
| 自动刷新 | 可选10/30/60秒自动更新 |
| 得分明细 | 查看各因子贡献度 |
| 雷达图 | 可视化展示因子分布 |
| 一键回测 | 快速验证信号有效性 |

---

## 📊 API快速参考

```bash
# 获取今日排名
curl "http://localhost:8008/api/signals/today-ranking?min_score=60&limit=20"

# 启动得分引擎
curl -X POST http://localhost:8008/api/signals/start-scoring

# 查询引擎状态
curl http://localhost:8008/api/signals/scoring-status

# 停止得分引擎
curl -X POST http://localhost:8008/api/signals/stop-scoring
```

---

## 🧪 运行测试

```bash
cd src/module8_surge_predictor

# 确保服务已启动
python app.py &

# 运行集成测试
python test_scoring_system.py
```

期待输出：
```
✓ 通过 - 健康检查
✓ 通过 - 今日排名API
✓ 通过 - 得分引擎控制
✓ 通过 - 得分计算逻辑
✓ 通过 - 交易时间过滤
✓ 通过 - 页面访问

🎉 所有测试通过！系统升级成功！
```

---

## 📚 详细文档

完整说明请参考: [MODULE8_SCORING_UPGRADE_GUIDE.md](MODULE8_SCORING_UPGRADE_GUIDE.md)

---

**快速开始完成！** 🎊

现在你可以：
1. 在交易时间内查看实时排名
2. 发现高分买入机会
3. 分析因子贡献
4. 一键回测验证

祝交易顺利！ 💰

