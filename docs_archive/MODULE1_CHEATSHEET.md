# 模块1 快速参考

## 🚀 快速启动

### 一次性运行
```bash
cd src/module1_subscription
python run.py --mode once
```

### Web服务器（推荐）
```bash
python run.py --mode web
# 访问: http://localhost:8001
```

### 调试模式
```bash
python run.py --mode web --debug
```

## 📋 API速查表

| API | 方法 | 说明 | 返回 |
|-----|------|------|------|
| /api/status | GET | 获取状态 | status, config, symbols |
| /api/config | GET | 获取配置 | 完整配置 |
| /api/config | POST | 更新配置 | 更新后配置 |
| /api/run | POST | 执行采集 | symbols, count |
| /api/symbols | GET | 获取标的 | symbols数组 |

## 🔧 配置文件

### 关键参数 (configs/module1_config.yaml)

```yaml
subscription:
  max_symbols: 2           # 最多筛选2个标的
  hot_threshold: 0.0       # 热度最低0

hot_value:
  volume_weight: 0.4       # 成交量权重
  change_weight: 0.3       # 涨跌幅权重  
  turnover_weight: 0.3     # 成交额权重
```

## 📊 热度值公式

```
热度值 = (成交量归一化 × 0.4) 
       + (涨跌幅归一化 × 0.3)
       + (成交额归一化 × 0.3)

范围: 0-100
```

## 📁 关键文件

| 文件 | 用途 |
|-----|------|
| app.py | Flask Web应用 |
| run.py | 启动脚本 |
| service.py | 核心业务逻辑 |
| tushare_client.py | API客户端 |
| index.html | Web前端 |

## 🗂️ 数据库结构

### market_data 第1层（配置）
```
level1_date = 交易日期
level2_symbol = 'CONFIG'
level3_type = 'CONFIG'
level4_seq = 1
config_max_symbols = N
config_subscription_levels = 'L1,L2,L10'
config_hot_threshold = X
```

### market_data 第2层（标的）
```
level1_date = 交易日期
level2_symbol = '113039.SH'
level3_type = 'INFO'
level4_seq = 序号(1,2,3...)
symbol_name = '标的名称'
hot_value = 热度值(0-100)
```

## 🔍 常用SQL查询

### 查看最新配置
```sql
SELECT * FROM market_data 
WHERE level3_type = 'CONFIG' 
ORDER BY created_at DESC LIMIT 1;
```

### 查看最新订阅标的
```sql
SELECT level2_symbol, hot_value FROM market_data 
WHERE level3_type = 'INFO'
AND level1_date = CURRENT_DATE
ORDER BY hot_value DESC;
```

### 统计标的数
```sql
SELECT COUNT(DISTINCT level2_symbol) FROM market_data
WHERE level3_type = 'INFO'
AND level1_date = CURRENT_DATE;
```

## 📝 日志位置

```
logs/module1.log        # 主日志文件
logs/module1.log.1      # 轮转日志
logs/module1.log.2
...
```

## ⚠️ 常见问题

### Q: Token填写在哪里？
A: `configs/module1_config.yaml` → `tushare.token`

### Q: 如何修改筛选标的数？
A: Web界面 → "配置管理" → "最大标的数量"

### Q: 如何查看已订阅标的？
A: Web界面 → "当前订阅标的" 列表
或者 API: `GET /api/symbols`

### Q: 热度值什么时候更新？
A: 每次执行数据收集时更新

### Q: 支持历史数据吗？
A: 支持 `GET /api/symbols?date=20251015`

## 🔗 相关文档

- 📖 详细文档：`docs/module1-subscription-manager.md`
- 📊 完成报告：`docs/module1-completion.md`
- 🏗️ 总体架构：`docs/architecture-overview.md`

## 💡 使用建议

1. **初次使用**：先在Web界面测试，观察热度值计算
2. **权重调整**：根据实际需求调整三个权重参数
3. **阈值设置**：从热度0开始，逐步提高阈值
4. **自动更新**：可配合cron/systemd定时执行

## 🎯 下一步

完成模块1后，可开始开发：
- **Module 2**：jvQuant实时数据采集
- 在Module 2中读取本模块生成的标的列表

---

*最后更新：2025-10-16*
