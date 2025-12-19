# 数据库迁移指南

## 问题说明

**错误信息**: `字段 "composite_score" 不存在`

**影响**:
- Module6 (http://127.0.0.1:8006) 无法加载
- Module8信号查询失败
- 综合得分功能不可用

**原因**:
- 旧版本数据库中 `surge_predictions` 表缺少 `composite_score` 和 `score_breakdown` 字段
- 这些字段是在综合得分系统升级时添加的

---

## 快速修复

### 方法1：运行Python迁移脚本（推荐）

```bash
# 在项目根目录执行
python migrate_database.py
```

**优点**:
- 自动检查和添加字段
- 显示详细过程
- 自动填充默认值
- 安全（自动回滚）

### 方法2：手动执行SQL脚本

```bash
# 使用 psql 连接数据库
psql -U postgres -d trading_db -f sql/migrate_add_composite_score.sql
```

或者在PostgreSQL客户端中执行 `sql/migrate_add_composite_score.sql` 文件内容。

---

## 详细步骤

### 步骤1：备份数据库（可选但推荐）

```bash
pg_dump -U postgres trading_db > backup_before_migration.sql
```

### 步骤2：执行迁移

#### 使用Python脚本

```bash
cd D:\25CB1
python migrate_database.py
```

**预期输出**:
```
============================================================
                    数据库迁移脚本                    
============================================================

1. 加载数据库配置...
   数据库: trading_db
   主机: localhost:5432

2. 连接数据库...
   ✓ 连接成功

3. 检查 surge_predictions 表...
   ✓ 表已存在

4. 检查现有字段...
   composite_score: ✗ 不存在
   score_breakdown: ✗ 不存在

5. 添加 composite_score 字段...
   ✓ 字段已添加

6. 添加 score_breakdown 字段...
   ✓ 字段已添加

7. 创建索引...
   ✓ 索引已创建

8. 填充默认值（基于 signal_strength）...
   ✓ 已更新 XXX 条记录

9. 提交更改...
   ✓ 更改已提交

10. 统计信息...
   总记录数: XXX
   有综合得分: XXX
   有得分分解: XXX
   缺失得分: 0

============================================================
                    ✓ 迁移完成！                    
============================================================

现在可以重启 Module8 和 Module6 服务了
```

### 步骤3：验证迁移

```bash
# 检查字段是否存在
psql -U postgres -d trading_db -c "\d surge_predictions"
```

应该看到 `composite_score` 和 `score_breakdown` 字段。

### 步骤4：重启服务

```bash
# 重启 Module8
cd src/module8_surge_predictor
python app.py

# 重启 Module6
cd src/module6_trading
python app.py
```

### 步骤5：测试

访问 http://127.0.0.1:8006，应该能正常加载。

---

## 常见问题

### Q1: 迁移脚本找不到配置文件

**错误**: `配置文件不存在: configs/database.yaml`

**解决**: 确保在项目根目录 (`D:\25CB1`) 下运行脚本

```bash
cd D:\25CB1
python migrate_database.py
```

### Q2: 数据库连接失败

**错误**: `连接失败: ...`

**检查清单**:
1. PostgreSQL服务是否运行
2. 数据库配置是否正确 (`configs/database.yaml`)
3. 用户名密码是否正确
4. 防火墙是否阻止连接

### Q3: 表不存在

**错误**: `表不存在，请先运行 Module8 创建表`

**解决**: 先运行一次 Module8 让它创建表结构

```bash
cd src/module8_surge_predictor
python app.py
```

启动后访问一次，然后停止，再运行迁移脚本。

### Q4: 迁移后仍然报错

**可能原因**:
1. 服务未重启
2. 连接了缓存的数据库连接

**解决**:
1. 完全停止 Module8 和 Module6
2. 等待几秒
3. 重新启动服务

---

## 手动迁移（高级）

如果自动脚本无法使用，可以手动执行SQL：

```sql
-- 1. 添加 composite_score 字段
ALTER TABLE surge_predictions 
ADD COLUMN IF NOT EXISTS composite_score DECIMAL(10,4);

-- 2. 添加 score_breakdown 字段
ALTER TABLE surge_predictions 
ADD COLUMN IF NOT EXISTS score_breakdown JSONB;

-- 3. 创建索引
CREATE INDEX IF NOT EXISTS idx_composite_score 
ON surge_predictions(composite_score DESC, timestamp DESC);

-- 4. 填充默认值
UPDATE surge_predictions 
SET composite_score = signal_strength * 100
WHERE composite_score IS NULL 
  AND signal_strength IS NOT NULL;

-- 5. 验证
SELECT 
    COUNT(*) as total_records,
    COUNT(composite_score) as records_with_score
FROM surge_predictions;
```

---

## 数据说明

### composite_score（综合得分）

- 类型: `DECIMAL(10,4)`
- 范围: 0-100
- 说明: 基于多个因子计算的综合得分
- 默认值: `signal_strength * 100`（迁移时）

### score_breakdown（得分分解）

- 类型: `JSONB`
- 说明: 各维度得分详情
- 结构:
```json
{
  "model_confidence": 40.0,
  "price_momentum": 15.0,
  "volume": 15.0,
  "order_flow": 15.0,
  "surge_factors": 10.0,
  "sentiment": 5.0
}
```

---

## 验证清单

迁移完成后，验证以下内容：

- [ ] 数据库包含 `composite_score` 字段
- [ ] 数据库包含 `score_breakdown` 字段
- [ ] 索引 `idx_composite_score` 已创建
- [ ] 现有记录的 `composite_score` 已填充
- [ ] Module8启动无错误
- [ ] Module6启动无错误
- [ ] http://127.0.0.1:8006 可以访问
- [ ] 信号列表正常显示

---

## 回滚（如需要）

如果迁移出现问题，可以回滚：

```sql
-- 删除字段
ALTER TABLE surge_predictions DROP COLUMN IF EXISTS composite_score;
ALTER TABLE surge_predictions DROP COLUMN IF EXISTS score_breakdown;

-- 删除索引
DROP INDEX IF EXISTS idx_composite_score;
```

或者从备份恢复：

```bash
psql -U postgres -d trading_db < backup_before_migration.sql
```

---

## 技术支持

如果遇到无法解决的问题，请检查：

1. 日志文件
   - Module8: `src/module8_surge_predictor/logs/`
   - Module6: `src/module6_trading/logs/`

2. 数据库日志
   - PostgreSQL日志目录

3. 相关文档
   - `docs/MODULE6_MODULE8_FIX_REPORT.md`
   - `QUICK_FIX_SUMMARY.md`

---

**最后更新**: 2025-11-10

