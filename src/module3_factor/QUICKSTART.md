# MODULE3 因子管理系统 - 快速入门

## 🚀 5分钟快速开始

### 步骤1: 初始化数据库

双击运行或在命令行执行：

```bash
start_module3_v2.bat
```

或手动执行：

```bash
cd d:\25CB1
python src\module3_factor\scripts\init_postgres_tables.py
```

**预期输出**:
```
[INFO] 连接PostgreSQL: localhost:5432/financial_data
[OK] 创建 factor_definitions 表
[OK] 创建 factor_groups 表
[OK] 创建 factor_group_mapping 表
[OK] 创建索引
[OK] 插入 5 个默认分组
[OK] 插入 30 个示例因子
[SUCCESS] 因子管理表初始化完成!
[INFO] 当前共有 30 个因子定义
[INFO] 当前共有 5 个因子分组
```

### 步骤2: 启动服务

```bash
cd d:\25CB1
python src\module3_factor\app.py
```

**预期输出**:
```
✓ 配置文件加载成功
✓ 数据库连接成功
✓ 因子值表已就绪
✓ 所有组件初始化完成
Starting Flask server on 0.0.0.0:8003
```

### 步骤3: 访问界面

打开浏览器，访问: **http://127.0.0.1:8003**

你会看到一个漂亮的紫色渐变界面！

## 📱 界面导览

### Tab 1: 因子管理

**左侧 - 因子列表**
- 点击分类标题展开/折叠
- 勾选复选框选择因子
- 点击编辑按钮修改因子
- 点击删除按钮删除因子

**右侧 - 统计信息**
- 显示总因子数
- 各类别因子统计

**顶部按钮**
- 🔄 刷新: 重新加载因子列表
- ➕ 新建因子: 打开创建对话框
- ☑️ 全选 / ☐ 取消全选

### Tab 2: 因子计算

**左侧 - 标的选择**
- 输入标的代码(回车添加)
- 📥 加载可用标的: 从数据库加载
- 🔗 从MODULE2导入: 从标的管理模块导入

**右侧 - 时间设置**
- 开始时间 / 结束时间
- 快捷按钮: 今天 / 最近7天 / 最近30天

**计算控制**
- ▶️ 开始计算: 启动因子计算任务
- ⏹️ 停止计算: 中止计算
- 进度条显示实时进度

### Tab 3: 因子查看

**查询区域**
- 标的代码
- 开始/结束时间
- 🔍 查询: 显示因子值表格
- 📊 可视化: 在弹窗中打开MODULE5图表

**结果显示**
- 表格形式展示因子值
- 支持滚动查看大量数据

## 💡 常用操作

### 创建新因子

1. 点击 **因子管理** → **新建因子**
2. 填写表单:
   - **因子代码**: 英文标识符(如 `my_factor`)
   - **因子名称**: 中文名称(如 `我的因子`)
   - **所属类别**: 选择一个分类
   - **因子描述**: 简要说明
   - **参数配置**: JSON格式 `{"period": 5}`
   - **计算公式**: Python代码或公式
3. 点击 **保存**

### 编辑因子

1. 找到要编辑的因子
2. 点击 ✏️ 编辑按钮
3. 修改字段
4. 点击 **保存**

### 删除因子

1. 找到要删除的因子
2. 点击 🗑️ 删除按钮
3. 确认删除
4. 因子被软删除(is_active=0)

### 计算因子

1. 在 **因子管理** 中选择要计算的因子
2. 切换到 **因子计算**
3. 添加标的代码
4. 设置时间范围
5. 点击 **开始计算**
6. 等待计算完成

### 查看结果

1. 切换到 **因子查看**
2. 输入标的代码
3. 选择时间范围
4. 在 **因子管理** 中选择要查看的因子
5. 点击 **查询**
6. 或点击 **可视化** 打开图表

### MODULE2集成

在 **因子计算** → **标的选择** 中:
1. 点击 **从MODULE2导入**
2. 系统会调用 MODULE2 API
3. 自动填充标的列表

**前提**: MODULE2必须运行在 http://127.0.0.1:8002

### MODULE5集成

在 **因子查看** 中:
1. 输入查询条件
2. 点击 **可视化** 按钮
3. 在弹出窗口中查看图表

**前提**: MODULE5必须运行在 http://127.0.0.1:8005

## 🧪 测试API

运行测试脚本验证所有接口:

```bash
cd d:\25CB1
python src\module3_factor\test_api.py
```

**测试内容**:
- ✅ 系统状态
- ✅ 获取因子列表
- ✅ 获取因子分组
- ✅ 创建因子
- ✅ 更新因子
- ✅ 删除因子
- ✅ MODULE2集成
- ✅ MODULE5集成

## 📊 查看数据库

使用PostgreSQL客户端查看:

```sql
-- 查看所有因子
SELECT 
    factor_code, 
    factor_name_cn, 
    factor_category, 
    is_active 
FROM factor_definitions 
ORDER BY factor_category, factor_code;

-- 查看分组
SELECT * FROM factor_groups ORDER BY sort_order;

-- 统计各类别因子数量
SELECT 
    factor_category, 
    COUNT(*) as count 
FROM factor_definitions 
WHERE is_active = 1 
GROUP BY factor_category;
```

## ❓ 常见问题

### Q1: 页面打不开？
**A**: 检查服务是否启动，端口8003是否被占用

```bash
netstat -ano | findstr :8003
```

### Q2: 数据库连接失败？
**A**: 检查PostgreSQL是否运行，配置文件是否正确

```bash
psql -U postgres -d financial_data -c "SELECT 1;"
```

### Q3: 因子列表为空？
**A**: 运行初始化脚本

```bash
python src\module3_factor\scripts\init_postgres_tables.py
```

### Q4: MODULE2/MODULE5调用失败？
**A**: 确保对应模块正在运行

```bash
# 启动MODULE2
python src\module2_jvquant\app.py

# 启动MODULE5
python src\module5_visualization\app.py
```

### Q5: 新建的因子无法计算？
**A**: 当前版本的动态因子加载器尚未实现，新建因子仅用于管理和展示

## 🔧 配置文件

编辑 `src/module3_factor/configs/module3_config.yaml`:

```yaml
database:
  host: localhost
  port: 5432
  database: financial_data
  user: postgres
  password: your_password

web:
  host: 0.0.0.0
  port: 8003
  debug: true
```

## 📝 日志

查看应用日志:
- 控制台输出实时日志
- 错误和警告会标记颜色

## 🎯 下一步

1. **探索现有因子**: 在因子管理中查看30个预置因子
2. **创建自定义因子**: 尝试创建自己的因子
3. **运行计算**: 对实际数据进行因子计算
4. **可视化分析**: 使用MODULE5查看因子表现
5. **集成回测**: 将因子用于MODULE4回测系统

## 📚 更多文档

- `README_v2.md`: 完整功能说明
- `src/module3_factor/backend/factors/`: 因子实现代码
- `src/module3_factor/web/static/js/factor-manager.js`: 前端逻辑

---

享受使用因子管理系统！🎉

