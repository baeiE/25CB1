# 🚀 快速开始 - 阶段0基础设施搭建

## 5分钟快速开始

### 系统要求
- ✅ PostgreSQL 15+ 
- ✅ Redis 7+
- ✅ Python 3.9+
- ✅ Git

### 步骤1：克隆项目
```bash
cd d:/25CB1
```

### 步骤2：创建数据库

#### Windows (CMD)
```bash
# 连接PostgreSQL（需要提前装好PostgreSQL）
psql -U postgres -c "CREATE DATABASE trading_db ENCODING 'UTF8';"

# 创建表
psql -U postgres -d trading_db -f sql/create_tables.sql
```

#### Linux/Mac
```bash
# 使用相同的命令
psql -U postgres -c "CREATE DATABASE trading_db ENCODING 'UTF8';"
psql -U postgres -d trading_db -f sql/create_tables.sql
```

### 步骤3：设置Python环境

```bash
# 创建虚拟环境
python -m venv venv

# 激活虚拟环境
# Windows
venv\Scripts\activate
# Linux/Mac
source venv/bin/activate

# 安装依赖
pip install -r requirements.txt
```

### 步骤4：配置数据库连接

```bash
# 复制配置模板
cp configs/database.yaml.example configs/database.yaml

# 编辑配置（根据需要修改）
# 主要修改：
# - postgresql.password 改为实际密码
# - 其他保持默认即可
```

### 步骤5：验证安装

```bash
# 检查表是否创建成功
psql -U postgres -d trading_db -c "\dt"

# 应该看到7个表：
# - market_data
# - order_book_detail
# - factor_values
# - backtest_results
# - trading_orders
# - positions
# - system_config
```

## 完成检查清单

- [ ] PostgreSQL数据库 trading_db 已创建
- [ ] 7个表都已创建
- [ ] Python虚拟环境已激活
- [ ] 依赖包已安装
- [ ] 配置文件已配置
- [ ] 可以连接到数据库

## 常见问题

### Q1: psql 命令找不到
```bash
# Windows: 添加PostgreSQL到PATH
# 默认路径: C:\Program Files\PostgreSQL\15\bin

# 或者使用完整路径
"C:\Program Files\PostgreSQL\15\bin\psql" -U postgres
```

### Q2: 密码错误
```bash
# 检查PostgreSQL默认密码
# 通常在安装时设置

# 重置密码
psql -U postgres
postgres=# ALTER USER postgres PASSWORD 'newpassword';
postgres=# \q
```

### Q3: Redis连接失败
```bash
# 确保Redis已启动
# Windows: Redis应该已在后台运行
# Linux: redis-server
# Mac: brew services start redis

# 测试连接
redis-cli ping
# 应该返回 PONG
```

### Q4: Python导入错误
```bash
# 确保虚拟环境已激活
which python  # 应该显示venv路径

# 重装依赖
pip install --upgrade -r requirements.txt
```

## 下一步

阶段0完成后，请按以下顺序进行：

1. **阅读总架构文档**
   ```bash
   cat docs/architecture-overview.md
   ```

2. **开始开发模块1**
   ```bash
   cat docs/module1-subscription-manager.md
   ```

3. **启动导航页面（可选）**
   ```bash
   cd navigation
   python -m http.server 8000
   # 访问 http://localhost:8000
   ```

## 项目结构

```
25CB1/
├── docs/                          # 文档目录
│   ├── architecture-overview.md  # 总架构（必读）
│   ├── phase0-infrastructure.md  # 本阶段（必读）
│   ├── module1-*.md
│   ├── module2-*.md
│   └── ...
│
├── sql/                           # SQL文件
│   └── create_tables.sql         # 表结构定义
│
├── src/
│   ├── common/                   # 通用组件（后续创建）
│   ├── module1_subscription/
│   ├── module2_jvquant/
│   └── ...
│
├── configs/
│   ├── database.yaml.example    # 配置模板
│   └── database.yaml             # 实际配置（复制后编辑）
│
├── logs/                          # 日志目录（自动创建）
├── requirements.txt              # Python依赖
└── navigation/                    # Web导航页面
    └── index.html
```

## 快速参考命令

```bash
# 激活虚拟环境
source venv/bin/activate  # Linux/Mac
venv\Scripts\activate      # Windows

# 停用虚拟环境
deactivate

# 查看数据库中的表
psql -U postgres -d trading_db -c "\dt"

# 查看表结构
psql -U postgres -d trading_db -c "\d market_data"

# 清空所有数据（保留表结构）
psql -U postgres -d trading_db -c "TRUNCATE TABLE market_data CASCADE;"

# 删除整个数据库（谨慎！）
psql -U postgres -c "DROP DATABASE trading_db;"

# 重新创建数据库
psql -U postgres -c "CREATE DATABASE trading_db ENCODING 'UTF8';"
psql -U postgres -d trading_db -f sql/create_tables.sql
```

## 获取帮助

- 查看详细文档：`docs/phase0-infrastructure.md`
- 查看总架构：`docs/architecture-overview.md`
- 查看模块1文档：`docs/module1-subscription-manager.md`

---

**完成阶段0后，您就可以开始开发各个功能模块了！** 🎉

*最后更新：2025-10-16*

---

## Module 3（因子管理）快速使用

### 启动

```bash
# 在项目根目录
python src/module3_factor/app.py
# 访问 Web 界面
# http://127.0.0.1:8003/
```

### 健康检查

```bash
# 数据库连接、行情源库列完整性、关键表存在性
curl http://127.0.0.1:8003/api/health
```

### 配置要点（src/module3_factor/module3_config.yaml）

- `database`: 连接到生产库（与 Module5 一致，推荐 `trading_db`）
- `symbols.market_source`: 行情源库（可与上面相同）
- `symbols.module2_fallback_enabled`: 为 true 时，在DB取不到标的时兜底调用 Module2
- `integrations.module5_base_url`: 供日期/标的下拉优先读取

### 单因子预览（与 Module5 类似的交互）

1. 打开页面“因子查看”Tab
2. 选择日期 → 下拉选择标的（来自 DB/Module5）
3. 选择因子（下拉已加载激活因子）
4. 设置时间窗（默认 09:30-15:00）
5. 点击“预览单因子”即可绘制折线图

也可直接调用 API：

```bash
curl "http://127.0.0.1:8003/api/factor/series?symbol=113697.SH&factor=last_price&start=2025-10-30T09:30&end=2025-10-30T15:00&preview=true"
```

返回结构：

```json
{
  "success": true,
  "data": {
    "timestamps": ["2025-10-30 09:30:00", "..."],
    "values": [123.4, 123.5, ...],
    "mode": "L10|L2|L1"
  }
}
```

### 故障排查

- 页面没有曲线：按顺序检查
  - 浏览器控制台无 JS 报错
  - `/api/health` 为 ok
  - `/api/symbols?days=7` 能返回非空列表
  - 选用存在数据的标的与交易日（如 `113697.SH`, `2025-10-30`）
- 事务中断：确认 `backend/db_manager.py` 的查询异常均执行了 `conn.rollback()`
- 列口径不一致：确保 `market_data`、`order_book_detail` 列与 Module5 对齐
