# 模块6：实时交易系统

## 模块信息
- **模块名称**：实时交易系统
- **端口号**：8006
- **依赖模块**：模块2（实时数据）+ 模块3（因子值）
- **运行方式**：独立进程，常驻运行

## 模块目标
实时监控拉升信号，自动或手动执行交易，对接东财券商接口。

## 实施时间
预计：3天

## 前置条件
- [x] 模块2和模块3已运行
- [x] 东财券商账号和API权限
- [ ] 风控规则配置

## 功能清单

### 后台服务功能
- [ ] 拉升预测模型
- [ ] 信号生成器
- [ ] 券商接口对接
- [ ] 订单管理
- [ ] 持仓管理
- [ ] 风险控制
- [ ] 交易执行

### Web界面功能
- [ ] 拉升监控（冒泡图）
- [ ] 交易控制台
- [ ] 持仓查看
- [ ] 订单查询
- [ ] 风控设置
- [ ] 因子权重调整

## 数据输入输出

### 输入
```sql
-- 读取实时数据
SELECT * FROM market_data 
WHERE level3_type = 'L1' 
AND push_time >= NOW() - INTERVAL '1 minute';

-- 读取因子值
SELECT * FROM factor_values 
WHERE timestamp >= NOW() - INTERVAL '5 minutes';
```

### 输出
```sql
-- 写入订单
INSERT INTO trading_orders (...) VALUES (...);

-- 写入持仓
INSERT INTO positions (...) VALUES (...);
```

## 核心实现

### 拉升预测模型
```python
# backend/lift_model.py
class LiftPredictionModel:
    """拉升预测模型"""
    
    def __init__(self, factor_manager):
        self.factor_manager = factor_manager
        
        # 因子权重
        self.weights = {
            'volume_surge': 0.25,      # 成交量激增
            'price_momentum': 0.20,    # 价格动量
            'bid_ask_pressure': 0.20,  # 买卖压力
            'capital_flow': 0.15,      # 资金流向
            'technical_signal': 0.10,  # 技术指标
            'market_sentiment': 0.10   # 市场情绪
        }
        
    def calculate_lift_probability(self, symbol):
        """计算拉升概率"""
        # 获取实时数据
        realtime_data = self._get_realtime_data(symbol)
        
        # 获取历史数据
        history_data = self._get_history_data(symbol, periods=20)
        
        # 计算各维度得分
        scores = {
            'volume_surge': self._calc_volume_surge(realtime_data, history_data),
            'price_momentum': self._calc_price_momentum(realtime_data, history_data),
            'bid_ask_pressure': self._calc_bid_ask_pressure(realtime_data),
            'capital_flow': self._calc_capital_flow(realtime_data),
            'technical_signal': self._calc_technical_signal(symbol),
            'market_sentiment': self._calc_market_sentiment(realtime_data)
        }
        
        # 加权计算总分
        probability = sum(scores[k] * self.weights[k] for k in scores) * 100
        
        return {
            'probability': probability,
            'scores': scores,
            'signal_strength': self._get_signal_strength(probability)
        }
```

### 券商接口
```python
# backend/broker_api.py
class EastMoneyBrokerAPI:
    """东财券商API"""
    
    def __init__(self, config):
        self.account = config['account']
        self.password = config['password']
        self.token = None
        
    def connect(self):
        """登录"""
        response = requests.post(
            'https://api.eastmoney.com/login',
            json={'account': self.account, 'password': self.password}
        )
        self.token = response.json()['token']
        
    def place_order(self, order):
        """下单"""
        response = requests.post(
            'https://api.eastmoney.com/order',
            headers={'Authorization': f'Bearer {self.token}'},
            json=order
        )
        return response.json()['order_id']
        
    def query_position(self):
        """查询持仓"""
        response = requests.get(
            'https://api.eastmoney.com/position',
            headers={'Authorization': f'Bearer {self.token}'}
        )
        return response.json()['positions']
```

### 风险控制
```python
# backend/risk_manager.py
class RiskManager:
    """风险管理器"""
    
    def __init__(self, config):
        self.max_position_size = config['max_position_size']
        self.max_daily_loss = config['max_daily_loss']
        self.max_positions = config['max_positions']
        
    def check_order(self, order):
        """检查订单"""
        # 1. 仓位检查
        if self._get_position_count() >= self.max_positions:
            return {'approved': False, 'reason': '持仓数量已达上限'}
            
        # 2. 资金检查
        if order['quantity'] * order['price'] > self.max_position_size:
            return {'approved': False, 'reason': '单笔金额超限'}
            
        # 3. 亏损检查
        if self._get_daily_pnl() < -self.max_daily_loss:
            return {'approved': False, 'reason': '日内亏损超限'}
            
        return {'approved': True}
```

## Web界面

### 监控页面 (monitor.html) - 冒泡图
```html
<div class="bubble-container" id="bubble-chart">
    <!-- 动态生成气泡 -->
</div>

<script>
// 更新气泡图
function updateBubbles(bubbles) {
    const container = document.getElementById('bubble-chart');
    container.innerHTML = '';
    
    bubbles.forEach(bubble => {
        const div = document.createElement('div');
        div.className = 'bubble';
        div.style.width = bubble.size + 'px';
        div.style.height = bubble.size + 'px';
        div.style.backgroundColor = bubble.color;
        div.style.left = bubble.position.x + 'px';
        div.style.top = bubble.position.y + 'px';
        
        div.innerHTML = `
            <div>${bubble.symbol}</div>
            <div>${bubble.probability.toFixed(0)}%</div>
        `;
        
        div.onclick = () => selectBubble(bubble);
        container.appendChild(div);
    });
}

// WebSocket接收实时更新
const ws = new WebSocket('ws://localhost:8006/ws/signals');
ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    updateBubbles(data.bubbles);
};
</script>
```

### 交易控制台 (control.html)
```html
<div class="trading-control">
    <h3>交易控制台</h3>
    
    <div class="selected-symbol">
        <h4 id="symbol-name">选择标的...</h4>
        <p>拉升概率: <span id="probability">--</span></p>
    </div>
    
    <div class="trade-form">
        <label>数量: <input type="number" id="quantity"></label>
        <label>价格: <input type="number" id="price" step="0.01"></label>
        
        <button onclick="buy()" class="btn-buy">买入</button>
        <button onclick="sell()" class="btn-sell">卖出</button>
    </div>
</div>

<div class="positions">
    <h3>当前持仓</h3>
    <table id="positions-table">
        <thead>
            <tr>
                <th>代码</th>
                <th>数量</th>
                <th>成本</th>
                <th>现价</th>
                <th>盈亏</th>
                <th>操作</th>
            </tr>
        </thead>
        <tbody></tbody>
    </table>
</div>
```

## 验收标准

### 功能验收
- [ ] 拉升预测准确
- [ ] 冒泡图实时更新
- [ ] 券商对接成功
- [ ] 订单执行正常
- [ ] 风控生效

### 安全验收
- [ ] 订单需二次确认
- [ ] 风控规则有效
- [ ] 异常自动停止
- [ ] 日志完整记录

## 启动命令
```bash
cd src/module6_trading
python run.py

# 访问
http://localhost:8006
```

## 配置文件
```yaml
# configs/module6_config.yaml
broker:
  eastmoney:
    account: "your_account"
    password: "your_password"
    
risk:
  max_position_size: 100000
  max_daily_loss: 0.05
  max_positions: 10
  min_signal_strength: 0.6

model:
  factor_weights:
    volume_surge: 0.25
    price_momentum: 0.20
    bid_ask_pressure: 0.20
    capital_flow: 0.15
    technical_signal: 0.10
    market_sentiment: 0.10

web:
  host: "0.0.0.0"
  port: 8006
```

## ⚠️ 风险提示

1. **交易风险**：本系统涉及真实资金交易，请谨慎使用
2. **测试充分**：生产环境前请在模拟盘充分测试
3. **风控优先**：确保风控规则正确配置
4. **监控告警**：设置异常告警机制
5. **资金安全**：不要使用全部资金

## 依赖包
```txt
websockets>=11.0
requests>=2.28.0
```

---
*文档版本：1.0*  
*更新日期：2025-10-16*  
*⚠️ 请在充分测试后谨慎使用*

