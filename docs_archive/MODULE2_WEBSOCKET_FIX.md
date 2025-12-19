# Module2 WebSocket 连接问题修复

## 问题描述
**时间**: 2025-10-24 09:27:41

**错误信息**:
```
2. WebSocket服务器连接错误
服务器IP: - | 时间: 09:27:41 | 可用额度: -
订阅管理器启动失败
```

## 问题原因

配置文件中使用的**固定服务器地址已失效**：
```yaml
fixed_server: ws://120.26.177.217:21966
```

测试结果：
```
✗ [固定服务器] WebSocket 错误: [WinError 10061] 由于目标计算机积极拒绝，无法连接。
```

而**动态 API 获取的服务器地址正常**：
```
✓ [动态服务器] ws://120.26.173.199:21966 连接成功
✓ 可用额度: 22094
```

## 解决方案

### 方法1：注释掉固定服务器配置（推荐）

**文件**: `src/module2_jvquant/configs/jvquant_config.yaml`

**修改**:
```yaml
jvquant:
  # fixed_server: ws://120.26.177.217:21966  # 固定服务器已失效，使用动态API获取
  server_api: https://jvquant.com/query/server
```

**效果**:
- 系统每次启动时通过 API 自动获取当前可用的服务器地址
- 服务器地址变化时无需手动修改配置
- 更加稳定可靠

### 方法2：更新固定服务器地址（不推荐）

```yaml
jvquant:
  fixed_server: ws://120.26.173.199:21966  # 当前可用地址
```

**缺点**:
- 服务器地址可能会变化
- 需要定期更新配置

## 工作原理

### 修复前
```
启动采集
    ↓
读取固定服务器: ws://120.26.177.217:21966
    ↓
尝试连接
    ↓
✗ 连接失败：目标计算机积极拒绝
    ↓
✗ 订阅管理器启动失败
```

### 修复后
```
启动采集
    ↓
调用 API: https://jvquant.com/query/server
    ↓
获取动态服务器: ws://120.26.173.199:21966
    ↓
尝试连接
    ↓
✓ 连接成功
    ↓
✓ 获取可用额度: 22094
    ↓
✓ 订阅管理器启动成功
```

## 测试结果

### 服务器连接测试
```bash
$ python test_jvquant_server.py

✓ 动态API正常
✓ 服务器地址: ws://120.26.173.199:21966
```

### WebSocket 连接测试
```bash
$ python test_websocket.py

✓ [动态服务器] WebSocket 连接建立成功
✓ [动态服务器] 收到文本消息: 0#服务器已连接，Token:xxx，可用额度:22094
✓ [动态服务器] 发送订阅命令: all=lv1_113697
✓ [动态服务器] 收到二进制消息
```

## 验证步骤

1. **修改配置文件**（已完成）

2. **重启 Module2**
   ```bash
   # 如果 Module2 正在运行，先停止
   # 然后重新启动
   python src/module2_jvquant/run.py
   ```
   或
   ```bash
   start_module2.bat
   ```

3. **访问监控页面**
   ```
   http://127.0.0.1:8002/
   ```

4. **点击"启动采集"**

5. **检查状态**
   应该显示：
   - ✓ 服务器地址获取成功
   - ✓ 可用额度: 22094
   - ✓ WebSocket 连接正常
   - ✓ 订阅管理器启动成功

## 配置说明

### 服务器获取优先级

`level_subscriber.py` 中的逻辑：

1. **优先使用固定服务器**（如果配置了）
   ```python
   if self.fixed_server:
       return f"{self.fixed_server}/?token={self.app_token}"
   ```

2. **主 API 获取服务器地址**
   ```python
   requests.get('https://jvquant.com/query/server', params={...})
   ```

3. **备用 API（如果主 API 失败）**
   ```python
   requests.get('http://111.231.134.92:9016/app/getServerAddress/{token}')
   ```

### 推荐配置

```yaml
jvquant:
  app_token: 2e9fe4f4d38d79a81a05f06a6b7f2fc2
  server_api: https://jvquant.com/query/server
  # fixed_server: ws://...  # 不配置，使用动态获取
  server_timeout: 30
```

## 常见问题

### Q1: 为什么固定服务器会失效？

**A**: jvQuant 的服务器地址可能会定期更新或调整，固定配置可能会过时。

### Q2: 动态获取会影响性能吗？

**A**: 不会。API 调用只在启动时执行一次，获取到地址后会缓存使用。

### Q3: 如果动态 API 也失败怎么办？

**A**: 系统会自动尝试备用 API，如果都失败会报错并显示具体原因。

### Q4: 可用额度是什么？

**A**: jvQuant 账户的剩余点数，用于订阅行情数据。当前可用额度为 **22094**。

## 相关文件

- `src/module2_jvquant/configs/jvquant_config.yaml` - 配置文件
- `src/module2_jvquant/backend/level_subscriber.py` - WebSocket 连接逻辑
- `test_jvquant_server.py` - 服务器连接测试脚本
- `test_websocket.py` - WebSocket 连接测试脚本

## 修复时间

2025-10-24 09:50:00

## 状态

✅ **已修复** - 配置文件已更新，注释掉失效的固定服务器地址

