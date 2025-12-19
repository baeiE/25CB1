# Module 1 使用指南

## 快速启动

### 方式一：使用启动脚本（推荐）
```bash
start_module1.bat
```

### 方式二：手动启动
```bash
cd src/module1_subscription
python app.py
```

## 访问地址

- **主界面**: http://127.0.0.1:8001
- **配置页面**: http://127.0.0.1:8001/config
- **API文档**: 见下方 API 端点列表

## 功能说明

### 1. 标的管理

#### 添加标的
1. 点击"添加标的"按钮
2. 输入证券代码（如：113039.SH）
3. 输入证券名称（如：嘉泽转债）
4. 设置热度值（可选，默认0）
5. 选择订阅级别（L1/L2/L10）
6. 点击"保存"

#### 编辑标的
1. 在标的列表中找到目标标的
2. 点击"编辑"按钮
3. 修改名称或热度值
4. 点击"更新"

#### 删除标的
1. 在标的列表中找到目标标的
2. 点击"删除"按钮
3. 确认删除

### 2. 订阅级别管理

#### 订阅级别说明
- **L1（分钟行情）**: 基础数据，包含分钟级价格、成交量等
- **L2（成交明细）**: 逐笔交易数据
- **L10（十档行情）**: 买卖盘口十档数据

#### 单个标的设置级别
1. 点击标的对应的"级别"按钮
2. 勾选需要的订阅级别
3. 点击"保存"

#### 批量设置级别
1. 勾选多个标的（表格左侧复选框）
2. 点击"批量设置级别"按钮
3. 选择要设置的级别
4. 点击"批量设置"

### 3. 热榜功能

#### 查看热榜
1. 点击"HOT热榜"按钮
2. 点击"加载热榜数据"
3. 查看当日可转债热度排名

#### 从热榜添加标的
1. 打开热榜窗口
2. 勾选需要添加的标的
3. 点击"保存选中标的"

#### 快速添加默认标的
1. 点击"添加默认标的"按钮
2. 自动从热榜获取前N个标的（N由配置决定）
3. 一键批量添加

### 4. 日期管理

#### 切换日期
1. 使用日期选择器选择目标日期
2. 点击"今天"快速回到当日
3. 点击"上个交易日"查看上一交易日数据

#### 日期功能说明
- 支持查看历史日期的订阅数据
- 交易日自动判断（基于Tushare交易日历）
- 每个日期独立管理标的列表

### 5. 批量操作

#### 批量删除
1. 勾选多个标的
2. 点击"批量删除"按钮
3. 确认删除

#### 批量更新级别
1. 勾选多个标的
2. 点击"批量设置级别"
3. 选择级别并保存

## API 端点列表

### 配置管理
```
GET  /api/get_config              - 获取配置
POST /api/config                  - 更新配置
```

### 标的管理
```
GET    /api/get_symbols           - 获取标的列表
POST   /api/add_symbol            - 添加标的
POST   /api/update_symbol/{code}  - 更新标的
DELETE /api/delete_symbol/{code}  - 删除标的
POST   /api/batch_delete          - 批量删除
POST   /api/save_symbols          - 批量保存
```

### 订阅级别管理
```
POST /api/update_symbol_levels/{code}  - 更新单个标的级别
POST /api/batch_update_levels          - 批量更新级别
```

### 热榜数据
```
GET /api/hot_ranking                   - 获取热榜数据
```

### 辅助功能
```
GET  /api/get_prev_trading_day        - 获取上个交易日
GET  /api/scheduler_status            - 调度器状态
POST /api/trigger_default_symbols     - 手动触发默认标的任务
```

## API 使用示例

### Python 示例

```python
import requests

BASE_URL = "http://127.0.0.1:8001"

# 获取配置
config = requests.get(f"{BASE_URL}/api/get_config").json()
print(config)

# 添加标的
data = {
    'code': '113039.SH',
    'name': '嘉泽转债',
    'hot_value': 85.5,
    'levels': ['L1', 'L2']
}
response = requests.post(f"{BASE_URL}/api/add_symbol", json=data)
print(response.json())

# 获取标的列表
symbols = requests.get(f"{BASE_URL}/api/get_symbols").json()
print(symbols)

# 更新订阅级别
data = {'levels': ['L1', 'L2', 'L10']}
response = requests.post(
    f"{BASE_URL}/api/update_symbol_levels/113039.SH",
    json=data
)
print(response.json())

# 删除标的
response = requests.delete(f"{BASE_URL}/api/delete_symbol/113039.SH")
print(response.json())
```

### cURL 示例

```bash
# 获取配置
curl http://127.0.0.1:8001/api/get_config

# 添加标的
curl -X POST http://127.0.0.1:8001/api/add_symbol \
  -H "Content-Type: application/json" \
  -d '{"code":"113039.SH","name":"嘉泽转债","hot_value":85.5,"levels":["L1","L2"]}'

# 获取标的列表
curl http://127.0.0.1:8001/api/get_symbols

# 获取热榜
curl "http://127.0.0.1:8001/api/hot_ranking?date=2025-10-22"

# 批量删除
curl -X POST http://127.0.0.1:8001/api/batch_delete \
  -H "Content-Type: application/json" \
  -d '{"codes":["113039.SH","113040.SH"],"date":"2025-10-22"}'
```

## 配置文件说明

### configs/module1_config.yaml

```yaml
# Tushare配置
tushare:
  token: "YOUR_TUSHARE_TOKEN"  # 改为实际Token
  api_retry: 3
  api_delay: 0.5

# 订阅配置
subscription:
  max_symbols: 2                    # 最大标的数量
  hot_threshold: 0.0               # 热度阈值
  subscription_levels:             # 订阅级别
    - L1
    - L2
    - L10

# 定时任务
schedule:
  enabled: true
  time: "08:10"                     # 每天8:10执行
  default_symbols:                  # 默认标的列表
    - code: "113039.SH"
      name: "嘉泽转债"
      hot_value: 85.5
      levels: ["L1", "L2"]
    - code: "113040.SH"
      name: "海澜转债"
      hot_value: 78.3
      levels: ["L1", "L10"]

# 热度值计算权重
hot_value:
  volume_weight: 0.4               # 成交量权重
  change_weight: 0.3               # 涨跌幅权重
  turnover_weight: 0.3             # 成交额权重

# Web服务配置
web:
  host: "0.0.0.0"
  port: 8001
  debug: false

# 日志配置
logging:
  level: INFO
  format: '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
  file: 'logs/module1.log'
  max_bytes: 10485760
  backup_count: 5
```

## 定时任务

### 自动添加默认标的
- **执行时间**: 每天 08:10（可配置）
- **功能**: 自动添加配置文件中的默认标的列表
- **启用方式**: 配置文件中 `schedule.enabled: true`

### 手动触发
```bash
curl -X POST http://127.0.0.1:8001/api/trigger_default_symbols
```

## 数据库结构

### market_data 表

```sql
-- 配置记录（第1层）
level1_date = '2025-10-22'
level2_symbol = 'CONFIG'
level3_type = 'CONFIG'
level4_seq = 0
config_max_symbols = 2
config_subscription_levels = 'L1,L2,L10'
config_hot_threshold = 0.0

-- 标的信息（第2层）
level1_date = '2025-10-22'
level2_symbol = '113039.SH'
level3_type = 'INFO'
level4_seq = 0
symbol_name = '嘉泽转债'
hot_value = 85.5

-- 订阅级别（第2层）
level1_date = '2025-10-22'
level2_symbol = '113039.SH'
level3_type = 'L1'  -- 或 'L2', 'L10'
level4_seq = 0
```

## 常见问题

### Q1: 端口 8001 被占用怎么办？
```bash
# 查找占用进程
netstat -ano | findstr :8001

# 结束进程（替换 PID）
taskkill /F /PID <PID>
```

### Q2: 如何更换端口？
修改 `configs/module1_config.yaml` 中的 `web.port` 配置，然后重启服务。

### Q3: Tushare 数据获取失败？
1. 检查 Token 是否正确配置
2. 检查网络连接
3. 系统会自动降级使用数据库或演示数据

### Q4: 数据库连接失败？
检查 `configs/database.yaml` 配置：
```yaml
database:
  postgresql:
    host: localhost
    port: 5432
    database: trading_db
    user: postgres
    password: postgres
```

### Q5: 如何清空所有标的？
使用批量删除功能，或直接清理数据库：
```sql
DELETE FROM market_data 
WHERE level1_date = '2025-10-22' 
  AND level3_type IN ('INFO', 'L1', 'L2', 'L10');
```

## 功能检查

### 快速检查脚本
```bash
check_module1.bat
```

### 手动检查步骤
1. 访问 http://127.0.0.1:8001
2. 测试添加标的
3. 测试更新级别
4. 测试删除标的
5. 测试热榜功能
6. 检查数据库记录

## 维护建议

1. **定期备份数据库**: 标的订阅数据存储在 `market_data` 表中
2. **监控日志**: 查看 `logs/module1.log` 了解系统运行状态
3. **更新 Tushare Token**: Token 过期时及时更新配置
4. **清理历史数据**: 定期清理不需要的历史订阅记录

## 技术支持

如遇问题，请查看：
1. `MODULE1_修复报告.md` - 功能测试报告
2. 应用日志 - `logs/module1.log`
3. 数据库日志 - PostgreSQL 日志

---

**文档版本**: 1.0  
**更新日期**: 2025-10-22  
**适用版本**: Module 1 Complete



