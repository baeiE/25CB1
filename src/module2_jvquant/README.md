# Module 2: jvQuant实时数据采集器

## 功能说明
通过jvQuant WebSocket接口接收实时行情数据（L1/L2/L10），解析并存储到数据库。

## 启动方式

### 1. 安装依赖
```bash
cd src/module2_jvquant
pip install -r requirements.txt
```

### 2. 配置文件
确保以下配置文件存在：
- `configs/jvquant_config.yaml` - jvQuant配置
- `../../configs/database.yaml` - 数据库配置

### 3. 启动服务
```bash
python app.py
```

### 4. 访问Web界面
```
http://127.0.0.1:8002
```

## 使用流程

1. **查看订阅列表**
   - 打开 http://127.0.0.1:8002
   - 查看"订阅列表"区域，确认从Module1读取到的标的

2. **启动数据采集**
   - 点击"启动采集"按钮
   - 系统会自动：
     - 连接jvQuant WebSocket服务器
     - 订阅所有标的的L1/L2/L10数据
     - 开始接收和解析数据
     - 批量写入数据库

3. **监控运行状态**
   - 连接状态：显示WebSocket连接状态
   - 接收消息数：实时更新
   - 保存数据量：实时更新
   - 解析成功率：计算准确率

4. **停止数据采集**
   - 点击"停止采集"按钮
   - 系统会优雅关闭，刷新所有缓冲数据

## 核心组件

### 1. WebSocket客户端 (`backend/ws_client.py`)
- 连接jvQuant服务器
- 发送订阅命令
- 接收实时数据
- 心跳保持和断线重连

### 2. 数据解析器 (`backend/data_parser.py`)
- 解压缩二进制消息（zlib）
- 解析L1数据（5档行情）
- 解析L2数据（逐笔成交）
- 解析L10数据（10档行情）

### 3. 序号管理器 (`backend/sequence_manager.py`)
- 管理level4_seq的自动递增
- 内存缓存 + 数据库回退
- 线程安全

### 4. 批量写入器 (`backend/batch_writer.py`)
- 批量插入（默认100条）
- 定时刷新（默认1秒）
- 双表写入（market_data + order_book_detail）
- 错误处理和重试

### 5. 数据库管理器 (`backend/db_manager.py`)
- PostgreSQL连接管理
- 读取订阅列表
- 提供数据库连接

## 数据存储

### market_data表
存储L1/L2/L10主数据：
- L1: 推送时间、价格、涨幅、成交量等
- L2: 成交时间、成交价格、成交数量等
- L10: 推送时间、价格、10档数据等

### order_book_detail表
存储档位详细数据：
- L1: 5档买卖盘
- L10: 10档买卖盘

## 性能优化

1. **批量写入**：减少数据库IO，提高写入速度
2. **内存缓存**：序号管理器使用内存缓存
3. **异步处理**：WebSocket接收和数据处理分离
4. **线程安全**：使用锁保护共享资源

## API接口

### GET /api/status
获取系统状态
```json
{
    "status": "running",
    "ws_connected": true,
    "messages_received": 1000,
    "data_saved": 950,
    "uptime": "0:05:30"
}
```

### GET /api/subscriptions
获取订阅列表
```json
{
    "status": "success",
    "data": [
        {
            "symbol": "128130.SZ",
            "name": "景兴转债",
            "levels": ["L1", "L2", "L10"]
        }
    ],
    "count": 1
}
```

### POST /api/start
启动数据采集

### POST /api/stop
停止数据采集

## 故障排查

### 1. WebSocket连接失败
- 检查jvQuant Token是否正确
- 检查网络连接
- 查看日志：服务器返回的错误信息

### 2. 没有订阅标的
- 确认Module1已运行
- 确认Module1中已添加标的
- 检查数据库连接

### 3. 数据未写入
- 检查数据库连接
- 查看批量写入器状态
- 检查PostgreSQL日志

## 依赖模块

- **Module1（订阅管理器）**：提供订阅标的列表

## 为其他模块提供的数据

Module2写入的数据供以下模块使用：
- **Module3（因子引擎）**：读取L1/L2/L10数据计算因子
- **Module4（回测系统）**：读取历史行情数据
- **Module5（可视化）**：读取实时数据展示
- **Module6（交易系统）**：读取实时数据进行交易决策

## 注意事项

1. **必须先启动Module1**，否则没有订阅列表
2. **交易时间内启动**，非交易时间jvQuant可能不推送数据
3. **数据库磁盘空间**，L2数据量较大，注意磁盘空间
4. **序号唯一性**，使用内存缓存+数据库回退确保主键唯一

---
*最后更新：2025-10-17*

