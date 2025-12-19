# 模块2：jvQuant实时数据采集器

## 模块信息
- **模块名称**：jvQuant实时数据采集
- **端口号**：8002
- **依赖模块**：模块1（读取订阅列表）
- **运行方式**：独立进程，常驻运行

## 模块目标
通过jvQuant WebSocket接口接收实时行情数据（L1/L2/L10），解析并存储到数据库，供其他模块使用。

## 实施时间
预计：2天

## 前置条件
- [x] 模块1已运行（提供订阅标的列表）
- [x] jvQuant账号和Token
- [ ] WebSocket客户端环境

## 功能清单

### 后台服务功能
- [ ] WebSocket连接管理
- [ ] 从数据库读取订阅列表
- [ ] 生成订阅字符串
- [ ] L1数据解析（5档行情）
- [ ] L2数据解析（逐笔成交）
- [ ] L10数据解析（10档行情）
- [ ] 数据写入（market_data + order_book_detail）
- [ ] 心跳保持和断线重连

### Web界面功能
- [ ] 连接状态监控
- [ ] 订阅管理
- [ ] 实时数据展示
- [ ] 连接控制（启动/停止/重启）
- [ ] 数据统计

## 数据输入输出

### 输入
```sql
-- 从数据库读取
SELECT level2_symbol, symbol_name
FROM market_data
WHERE level1_date = CURRENT_DATE
AND level3_type = 'INFO'
ORDER BY hot_value DESC;

-- 读取订阅级别配置
SELECT config_subscription_levels
FROM market_data
WHERE level3_type = 'CONFIG'
AND level1_date = CURRENT_DATE;
```

### 输出
```sql
-- 写入数据库
1. market_data (level3_type='L1', 'L2', 'L10')
2. order_book_detail (第5层档位数据)
```

## 核心实现

### WebSocket客户端
```python
# backend/ws_client.py
import websocket
import zlib
import threading
import queue

class JvQuantWebSocketClient:
    """jvQuant WebSocket客户端"""
    
    def __init__(self, config):
        self.config = config
        self.ws = None
        self.is_connected = False
        self.message_queue = queue.Queue(maxsize=10000)
        
    def connect(self):
        """建立连接"""
        # 1. 获取服务器地址
        server_url = self.get_server_url()
        
        # 2. 建立WebSocket连接
        self.ws = websocket.WebSocketApp(
            server_url,
            on_open=self._on_open,
            on_message=self._on_message,
            on_error=self._on_error,
            on_close=self._on_close
        )
        
        # 3. 在独立线程运行
        threading.Thread(target=self.ws.run_forever, daemon=True).start()
        
    def _on_message(self, ws, message, message_type, flag):
        """消息回调"""
        # 解压缩
        decompressed = zlib.decompress(message, -zlib.MAX_WBITS)
        data_str = decompressed.decode('utf-8')
        
        # 放入队列
        self.message_queue.put({
            'data': data_str,
            'timestamp': time.time()
        })
        
    def subscribe(self, symbols, levels):
        """发送订阅"""
        # 生成订阅字符串: all=lv1_113039,lv2_113039,...
        subscriptions = []
        for symbol in symbols:
            code = symbol.split('.')[0]
            for level in levels:
                subscriptions.append(f"lv{level.replace('L','')}_{code}")
                
        sub_str = "all=" + ",".join(subscriptions)
        self.ws.send(sub_str)
```

### 数据解析器
```python
# backend/data_parser.py
class DataParser:
    """数据解析器"""
    
    def parse_l1(self, data_str):
        """解析L1数据（5档行情）"""
        # 格式: lv1_113039=14:30:00,嘉泽转债,120.5,2.5,1000000,8000,...
        parts = data_str.split('=')
        code = parts[0].replace('lv1_', '')
        values = parts[1].split(',')
        
        return {
            'symbol': self._find_full_symbol(code),
            'push_time': values[0],
            'name': values[1],
            'price': float(values[2]),
            'change_rate': float(values[3]),
            'turnover': float(values[4]),
            'volume': int(values[5]),
            'bids': values[6:16],    # 买5档
            'asks': values[16:26]    # 卖5档
        }
        
    def parse_l2(self, data_str):
        """解析L2数据（逐笔成交）"""
        # 格式: lv2_113039=14:30:00,001,120.5,100|14:30:01,002,120.6,200
        parts = data_str.split('=')
        code = parts[0].replace('lv2_', '')
        trades_str = parts[1]
        
        trades = []
        for trade in trades_str.split('|'):
            t_vals = trade.split(',')
            trades.append({
                'time': t_vals[0],
                'id': t_vals[1],
                'price': float(t_vals[2]),
                'quantity': int(t_vals[3])
            })
            
        return {
            'symbol': self._find_full_symbol(code),
            'trades': trades
        }
```

## Web界面

### 监控页面 (monitor.html)
```html
<div class="connection-status">
    <h3>连接状态</h3>
    <div id="conn-status" class="status-indicator"></div>
    <button onclick="reconnect()">重新连接</button>
</div>

<div class="subscription-list">
    <h3>当前订阅</h3>
    <table id="sub-table">
        <tr>
            <th>标的</th>
            <th>级别</th>
            <th>最新价</th>
            <th>更新时间</th>
        </tr>
    </table>
</div>

<div class="data-stats">
    <h3>数据统计</h3>
    <p>接收消息数: <span id="msg-count">0</span></p>
    <p>每秒消息数: <span id="msg-rate">0</span></p>
</div>
```

## 测试方案

### 单元测试
```python
def test_l1_parsing():
    """测试L1数据解析"""
    parser = DataParser()
    test_data = "lv1_113039=14:30:00,嘉泽转债,120.5,2.5,1000000,8000,..."
    
    result = parser.parse_l1(test_data)
    
    assert result['symbol'] == '113039.SH'
    assert result['price'] == 120.5
```

### 集成测试
```python
def test_websocket_connection():
    """测试WebSocket连接"""
    client = JvQuantWebSocketClient(config)
    client.connect()
    
    # 等待连接建立
    time.sleep(2)
    assert client.is_connected
```

## 验收标准

### 功能验收
- [ ] WebSocket成功连接
- [ ] 订阅请求发送成功
- [ ] L1/L2/L10数据正确解析
- [ ] 数据正确写入数据库
- [ ] 断线自动重连
- [ ] Web界面实时更新

### 数据验收
```sql
-- 检查是否有今日数据
SELECT COUNT(*) FROM market_data 
WHERE level1_date = CURRENT_DATE 
AND level3_type IN ('L1', 'L2', 'L10');

-- 检查档位数据
SELECT COUNT(*) FROM order_book_detail 
WHERE level1_date = CURRENT_DATE;
```

### 性能验收
- [ ] 消息处理延迟 < 10ms
- [ ] 每秒处理消息 > 100条
- [ ] 内存使用 < 1GB

## 启动命令

```bash
cd src/module2_jvquant
python run.py

# 访问
http://localhost:8002
```

## 配置文件
```yaml
# configs/module2_config.yaml
jvquant:
  username: "your_username"
  app_token: "your_token"
  server_api: "https://jvquant.com/query/server"
  
websocket:
  ping_interval: 30
  reconnect_delay: 5
  max_queue_size: 10000

database:
  batch_size: 100
  flush_interval: 1.0

web:
  host: "0.0.0.0"
  port: 8002
```

## 依赖包
```txt
websocket-client>=1.5.0
```

## 下一步
完成模块2后，可以开发模块3（因子计算引擎），模块3将读取本模块写入的行情数据。

---
*文档版本：1.0*  
*更新日期：2025-10-16*

