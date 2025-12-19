# Module2 数据解析问题修复

## 修复时间
2025-10-24

## 问题描述

**现象**: 
- L1/L2/L10 三个通道都显示"连接中"
- WebSocket 正常连接，订阅成功
- 接收到大量二进制消息
- **但解析数=0，写入数=0** ← 关键问题

## 问题诊断过程

### 1. 独立通道测试

测试脚本：`test_three_channels.py`

**结果**:
```
L1:  ✓ 连接成功  ✓ 订阅成功  接收消息: 13条  ✗ 解析失败: 13次
L2:  ✓ 连接成功  ✓ 订阅成功  接收消息: 60条  ✗ 解析失败: 60次  
L10: ✓ 连接成功  ✓ 订阅成功  接收消息: 14条  ✗ 解析失败: 14次
```

**错误信息**:
```
Error -3 while decompressing data: incorrect header check
Error -3 while decompressing data: unknown compression method
```

### 2. 解压方法测试

测试脚本：`test_decompress_method.py`

**结果**:
```
✓ rawdeflate (-MAX_WBITS): 成功
  数据示例: lv1_113697=10:29:04,应流转债,166.069,7.02,1351192174...
```

**结论**: 解压方法 `zlib.decompress(message, -zlib.MAX_WBITS)` 是**正确的**！

### 3. 代码审查

检查 `src/module2_jvquant/backend/level_subscriber.py`

**发现问题** (第 238 行):
```python
# 错误的代码
prefix = f"lv{self.level.lower()}_" if self.level != 'L10' else 'lv10_'
```

**问题分析**:
- `self.level = 'L1'`
- `self.level.lower() = 'l1'`  ← 小写
- `f"lv{self.level.lower()}_" = 'lvl1_'`  ← **错误！多了一个 'l'**
- 正确应该是: `'lv1_'`

**实际数据前缀**:
- L1数据: `lv1_113697=...`
- L2数据: `lv2_113697=...`
- L10数据: `lv10_113697=...`

## 根本原因

**数据流程**:
```
1. WebSocket接收数据 ✓
2. 放入消息队列 ✓
3. 解压缩 ✓ (rawdeflate方法正确)
4. 解码UTF-8 ✓
5. 检查数据前缀 ✗ (前缀错误: 'lvl1_' vs 'lv1_')
   └─> 所有数据被跳过(continue)
6. 解析数据 ✗ (永远执行不到)
7. 写入数据库 ✗ (永远执行不到)
```

**Bug 位置**: `level_subscriber.py` 第 238 行

## 修复方案

### 修改文件
`src/module2_jvquant/backend/level_subscriber.py`

### 修改前
```python
# 验证是否是当前级别的数据
prefix = f"lv{self.level.lower()}_" if self.level != 'L10' else 'lv10_'

if not data_str.startswith(prefix):
    # 忽略其他级别数据
    continue
```

### 修改后
```python
# 验证是否是当前级别的数据
if self.level == 'L1':
    prefix = 'lv1_'
elif self.level == 'L2':
    prefix = 'lv2_'
elif self.level == 'L10':
    prefix = 'lv10_'
else:
    continue

if not data_str.startswith(prefix):
    # 忽略其他级别数据，不记录警告（这是正常的）
    continue
```

## 修复效果

### 修复前
```
L1:  接收=100  解析=0   写入=0   ✗
L2:  接收=200  解析=0   写入=0   ✗
L10: 接收=10   解析=0   写入=0   ✗
```

### 修复后（预期）
```
L1:  接收=100  解析=100  写入=100  ✓
L2:  接收=200  解析=200  写入=200  ✓
L10: 接收=10   解析=10   写入=10   ✓
```

## 验证步骤

1. **重启 Module2 服务**
   ```bash
   # 停止旧服务
   taskkill /F /IM python.exe /FI "WINDOWTITLE eq *module2*"
   
   # 启动新服务
   cd d:\25CB1
   start_module2.bat
   ```

2. **访问监控页面**
   ```
   http://127.0.0.1:8002/
   ```

3. **点击"启动采集"**

4. **等待 10-20 秒**

5. **检查通道状态** (应该看到):
   ```
   [L1]
     连接: true
     订阅: true
     接收消息数: >0
     解析数据量: >0  ← 不再是0！
     写入数据量: >0  ← 不再是0！
   
   [L2]
     接收: >0
     解析: >0  ← 关键指标
     写入: >0  ← 关键指标
   
   [L10]
     接收: 可能为0或很少（正常）
     解析: 如果接收>0，解析应该>0
     写入: 如果接收>0，写入应该>0
   ```

## 数据库验证

```sql
-- 检查今日数据量
SELECT 
    level3_type, 
    COUNT(*) as count
FROM market_data
WHERE level1_date = CURRENT_DATE
GROUP BY level3_type
ORDER BY level3_type;

-- 预期结果
--  level3_type | count
-- -------------+-------
--  INFO        |     2
--  L1          |   100+
--  L2          |   200+
--  L10         |    10+
```

## 修复的其他问题

在此次调试中还发现并修复了：

1. ✅ **WebSocket 固定服务器失效** → 改用动态API
2. ✅ **Module2 自动添加标的依赖Module1** → 创建独立实现
3. ✅ **数据库名称不一致** → 统一为 `trading_db`

## 技术细节

### 为什么原代码会有这个bug？

**原代码意图**:
```python
# 想要: 'L1' -> 'lv1_'
prefix = f"lv{self.level.lower()}_"
```

**实际效果**:
```python
# 'L1'.lower() = 'l1'
# f"lv{self.level.lower()}_" = f"lv{'l1'}_" = 'lvl1_'
#                                      ↑
#                                    多了个'l'
```

**正确做法**:
```python
# 方法1: 去掉'L'前缀
prefix = f"lv{self.level[1:].lower()}_"  # 'L1'[1:] = '1'

# 方法2: 直接映射（最清晰）
if self.level == 'L1':
    prefix = 'lv1_'
elif self.level == 'L2':
    prefix = 'lv2_'
elif self.level == 'L10':
    prefix = 'lv10_'
```

我们选择**方法2**，因为：
- 最清晰易懂
- 无字符串操作风险
- 容易维护

### jvQuant 数据格式

**数据结构**:
```
1. 压缩: rawdeflate (zlib with -MAX_WBITS)
2. 编码: UTF-8
3. 格式: {prefix}_{symbol}={data}

示例:
lv1_113697=10:29:04,应流转债,166.069,7.02,1351192174,8121000...
lv2_113697=10:29:04,166.069,100,S,1...
lv10_113697=10:29:04,应流转债,10档数据...
```

## 相关文件

- ✅ `src/module2_jvquant/backend/level_subscriber.py` - 修复前缀判断bug
- ✅ `src/module2_jvquant/configs/jvquant_config.yaml` - 修复服务器配置
- ✅ `src/module2_jvquant/backend/auto_add_symbols.py` - 独立实现

## 状态

✅ **已修复** - 数据前缀判断bug已修复

**下一步**: 重启 Module2 服务并验证数据解析和写入是否正常。

---

**修复完成时间**: 2025-10-24 11:00:00

