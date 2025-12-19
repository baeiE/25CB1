# 模块4：回测系统

## 模块信息
- **模块名称**：回测系统
- **端口号**：8004
- **依赖模块**：模块3（读取因子值）
- **运行方式**：独立进程，按需运行

## 模块目标
基于因子值进行策略回测，评估策略性能，生成回测报告。

## 实施时间
预计：2天

## 功能清单

### 后台服务功能
- [ ] 回测引擎
- [ ] 策略基类
- [ ] 信号生成器
- [ ] 仓位管理
- [ ] 交易模拟
- [ ] 性能指标计算
- [ ] 报告生成

### Web界面功能
- [ ] 策略配置
- [ ] 回测参数设置
- [ ] 运行回测
- [ ] 结果查看
- [ ] 资金曲线图
- [ ] 交易记录表

## 数据输入输出

### 输入
```sql
-- 读取因子值
SELECT timestamp, factor_value
FROM factor_values
WHERE symbol = ? AND factor_name = ?
AND timestamp BETWEEN ? AND ?;

-- 读取行情数据
SELECT push_time, latest_price, volume
FROM market_data
WHERE level2_symbol = ? AND level3_type = 'L1';
```

### 输出
```sql
-- 写入回测结果
INSERT INTO backtest_results (
    backtest_name, symbol, start_date, end_date,
    total_return, sharpe_ratio, max_drawdown, win_rate,
    trades_detail, equity_curve
) VALUES (...);
```

## 核心实现

### 回测引擎
```python
# backend/backtest_engine.py
class BacktestEngine:
    """回测引擎"""
    
    def __init__(self, initial_capital=1000000):
        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.position = 0
        self.trades = []
        
    def run_backtest(self, data, signals, strategy_name):
        """运行回测"""
        for timestamp, row in data.iterrows():
            price = row['close']
            signal = signals.loc[timestamp, 'total_signal']
            
            # 执行交易
            if signal > 0.5 and self.position == 0:
                self._execute_buy(timestamp, price)
            elif signal < -0.5 and self.position > 0:
                self._execute_sell(timestamp, price)
                
        # 计算性能指标
        metrics = self._calculate_metrics()
        
        return {
            'metrics': metrics,
            'trades': self.trades
        }
```

### 性能指标
```python
def _calculate_metrics(self):
    """计算性能指标"""
    # 总收益率
    total_return = (self.cash - self.initial_capital) / self.initial_capital
    
    # 夏普比率
    returns = pd.Series([t['pnl'] for t in self.trades])
    sharpe_ratio = returns.mean() / returns.std() * np.sqrt(252)
    
    # 最大回撤
    equity_curve = self._get_equity_curve()
    max_drawdown = (equity_curve - equity_curve.cummax()).min()
    
    # 胜率
    win_trades = len([t for t in self.trades if t['pnl'] > 0])
    win_rate = win_trades / len(self.trades) if self.trades else 0
    
    return {
        'total_return': total_return,
        'sharpe_ratio': sharpe_ratio,
        'max_drawdown': max_drawdown,
        'win_rate': win_rate
    }
```

## Web界面

### 策略配置 (strategy.html)
```html
<div class="strategy-config">
    <h3>策略配置</h3>
    <label>策略名称: <input id="strategy-name"></label>
    <label>初始资金: <input id="init-capital" value="1000000"></label>
    
    <h4>因子选择</h4>
    <select id="factor-select" multiple>
        <option value="MA5">MA5</option>
        <option value="RSI14">RSI14</option>
        <option value="MACD">MACD</option>
    </select>
    
    <h4>回测周期</h4>
    <label>开始: <input type="date" id="start-date"></label>
    <label>结束: <input type="date" id="end-date"></label>
    
    <button onclick="runBacktest()">运行回测</button>
</div>
```

### 结果展示 (results.html)
```html
<div class="backtest-results">
    <h3>回测结果</h3>
    
    <div class="metrics">
        <div class="metric-item">
            <span>总收益率</span>
            <span id="total-return">--</span>
        </div>
        <div class="metric-item">
            <span>夏普比率</span>
            <span id="sharpe">--</span>
        </div>
        <div class="metric-item">
            <span>最大回撤</span>
            <span id="drawdown">--</span>
        </div>
        <div class="metric-item">
            <span>胜率</span>
            <span id="win-rate">--</span>
        </div>
    </div>
    
    <div id="equity-chart" style="height: 400px;"></div>
    
    <table id="trades-table">
        <thead>
            <tr>
                <th>时间</th>
                <th>类型</th>
                <th>价格</th>
                <th>数量</th>
                <th>盈亏</th>
            </tr>
        </thead>
        <tbody></tbody>
    </table>
</div>
```

## 验收标准

### 功能验收
- [ ] 回测引擎运行正常
- [ ] 性能指标计算正确
- [ ] 资金曲线正确
- [ ] 交易记录完整

### 测试用例
```python
def test_backtest_engine():
    """测试回测引擎"""
    engine = BacktestEngine(100000)
    
    # 模拟数据
    data = pd.DataFrame({
        'close': [100, 101, 102, 101, 100],
        'volume': [1000] * 5
    })
    
    signals = pd.DataFrame({
        'total_signal': [1, 1, -1, 0, 0]
    })
    
    results = engine.run_backtest(data, signals, 'test')
    
    assert 'metrics' in results
    assert 'trades' in results
```

## 启动命令
```bash
cd src/module4_backtest
python run.py

# 访问
http://localhost:8004
```

## 配置文件
```yaml
# configs/module4_config.yaml
backtest:
  initial_capital: 1000000
  commission_rate: 0.0003
  slippage: 0.0001
  
web:
  host: "0.0.0.0"
  port: 8004
```

---
*文档版本：1.0*  
*更新日期：2025-10-16*

