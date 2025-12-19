# 数据库字段缺失快速修复

## 问题

访问 http://127.0.0.1:8006 出现错误：
```
字段 "composite_score" 不存在
```

## 快速解决

**在项目根目录执行**：

```bash
python migrate_database.py
```

等待提示 "✓ 迁移完成！"，然后重启服务即可。

---

## 详细步骤

### 1. 运行迁移脚本

```bash
cd D:\25CB1
python migrate_database.py
```

### 2. 重启Module8

```bash
# 关闭现有的Module8进程
# 然后重新启动
cd src\module8_surge_predictor
python app.py
```

### 3. 重启Module6

```bash
# 关闭现有的Module6进程
# 然后重新启动
cd src\module6_trading  
python app.py
```

### 4. 测试

访问 http://127.0.0.1:8006，应该能正常显示界面了。

---

## 如果Python脚本无法运行

手动连接PostgreSQL执行：

```sql
-- 添加字段
ALTER TABLE surge_predictions 
ADD COLUMN IF NOT EXISTS composite_score DECIMAL(10,4);

ALTER TABLE surge_predictions 
ADD COLUMN IF NOT EXISTS score_breakdown JSONB;

-- 创建索引
CREATE INDEX IF NOT EXISTS idx_composite_score 
ON surge_predictions(composite_score DESC, timestamp DESC);

-- 填充默认值
UPDATE surge_predictions 
SET composite_score = signal_strength * 100
WHERE composite_score IS NULL 
  AND signal_strength IS NOT NULL;
```

---

## 验证

迁移成功后，执行：

```sql
SELECT 
    COUNT(*) as total,
    COUNT(composite_score) as with_score
FROM surge_predictions;
```

应该看到 `with_score` 等于 `total`。

---

## 更多信息

详细文档：`docs/DATABASE_MIGRATION_GUIDE.md`

---

**修复完成后，系统即可正常使用！** 🎉

