# 模块5：数据可视化

## 模块信息
- **模块名称**：数据可视化
- **端口号**：8005
- **依赖模块**：所有模块（只读数据）
- **运行方式**：独立进程，Web服务

## 模块目标
提供统一的数据可视化界面，展示K线图、因子图、实时监控等，纯查询不写入数据。

## 实施时间
预计：2天

## 功能清单

### Web界面功能
- [ ] K线图展示（参考东方财富）
- [ ] 因子图展示
- [ ] 实时行情监控
- [ ] 买卖档位展示
- [ ] 回测结果图表
- [ ] 交易记录查看

## 数据输入

### 只读所有表
```sql
-- 读取行情数据
SELECT * FROM market_data WHERE ...;

-- 读取因子值
SELECT * FROM factor_values WHERE ...;

-- 读取回测结果
SELECT * FROM backtest_results WHERE ...;

-- 读取交易记录
SELECT * FROM trading_orders WHERE ...;
```

## 核心实现

### Flask路由
```python
# web/app.py
from flask import Flask, render_template, jsonify

app = Flask(__name__)

@app.route('/')
def index():
    """首页"""
    return render_template('index.html')

@app.route('/kline')
def kline_page():
    """K线图页面"""
    return render_template('kline.html')

@app.route('/factors')
def factors_page():
    """因子图页面"""
    return render_template('factors.html')

@app.route('/monitor')
def monitor_page():
    """实时监控页面"""
    return render_template('monitor.html')

@app.route('/api/kline_data')
def get_kline_data():
    """获取K线数据"""
    symbol = request.args.get('symbol')
    start = request.args.get('start')
    end = request.args.get('end')
    
    # 查询数据库
    data = query_kline(symbol, start, end)
    
    return jsonify({
        'status': 'success',
        'data': data
    })
```

### K线图（ECharts）
```javascript
// K线图初始化
function initKlineChart(data) {
    const chart = echarts.init(document.getElementById('kline-chart'));
    
    const option = {
        xAxis: {
            type: 'category',
            data: data.times
        },
        yAxis: {
            type: 'value',
            scale: true
        },
        series: [{
            name: 'K线',
            type: 'candlestick',
            data: data.ohlc
        }, {
            name: '成交量',
            type: 'bar',
            yAxisIndex: 1,
            data: data.volumes
        }]
    };
    
    chart.setOption(option);
}
```

## Web界面设计

### 首页 (index.html)
```html
<div class="dashboard">
    <h2>数据可视化中心</h2>
    
    <div class="nav-cards">
        <a href="/kline" class="card">
            <i class="fa fa-chart-line"></i>
            <h3>K线图</h3>
        </a>
        
        <a href="/factors" class="card">
            <i class="fa fa-calculator"></i>
            <h3>因子图</h3>
        </a>
        
        <a href="/monitor" class="card">
            <i class="fa fa-eye"></i>
            <h3>实时监控</h3>
        </a>
        
        <a href="/backtest" class="card">
            <i class="fa fa-history"></i>
            <h3>回测结果</h3>
        </a>
    </div>
</div>
```

### K线图页面 (kline.html)
```html
<div class="kline-page">
    <div class="controls">
        <select id="symbol-select">
            <option>选择标的...</option>
        </select>
        <input type="date" id="start-date">
        <input type="date" id="end-date">
        <button onclick="loadKline()">加载</button>
    </div>
    
    <div class="charts">
        <div id="kline-chart" style="height: 500px;"></div>
        <div id="volume-chart" style="height: 150px;"></div>
    </div>
    
    <div class="order-book">
        <h4>买卖五档</h4>
        <table id="orderbook-table"></table>
    </div>
</div>
```

## 验收标准

### 功能验收
- [ ] K线图正确显示
- [ ] 因子图正确显示
- [ ] 实时监控刷新正常
- [ ] 响应速度快

### 性能验收
- [ ] 页面加载时间 < 2秒
- [ ] 图表渲染流畅
- [ ] 支持大数据量展示

## 启动命令
```bash
cd src/module5_visualization
python run.py

# 访问
http://localhost:8005
```

## 配置文件
```yaml
# configs/module5_config.yaml
web:
  host: "0.0.0.0"
  port: 8005
  
chart:
  max_points: 1000
  update_interval: 1000  # ms

database:
  query_timeout: 5
```

## 依赖包
```txt
flask>=2.3.0
pandas>=1.5.0
```

---
*文档版本：1.0*  
*更新日期：2025-10-16*

