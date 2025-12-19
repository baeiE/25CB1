// Module 8: 回测页面逻辑

let pnlChart;
let currentBacktestId = null;

document.addEventListener('DOMContentLoaded', () => {
    initCharts();
    loadSymbols();
    setDefaultDates();
});

function initCharts() {
    pnlChart = createChart('pnlChart');
    registerChart(pnlChart);
}

function setDefaultDates() {
    const end = new Date();
    const start = new Date();
    start.setDate(start.getDate() - 7);
    
    document.getElementById('endDate').valueAsDate = end;
    document.getElementById('startDate').valueAsDate = start;
}

async function loadSymbols() {
    try {
        const data = await apiGet('/api/database/symbols?days=7');
        const select = document.getElementById('symbolsSelect');
        
        if (data.symbols) {
            data.symbols.forEach(symbol => {
                const option = document.createElement('option');
                option.value = symbol;
                option.textContent = symbol;
                select.appendChild(option);
            });
        }
    } catch (error) {
        console.error('加载标的失败:', error);
    }
}

async function runBacktest() {
    const select = document.getElementById('symbolsSelect');
    const symbols = Array.from(select.selectedOptions).map(opt => opt.value);
    const startDate = document.getElementById('startDate').value;
    const endDate = document.getElementById('endDate').value;
    
    if (symbols.length === 0) {
        showNotification('请选择至少一个标的', 'warning');
        return;
    }
    
    showNotification('正在运行回测...', 'info');
    
    try {
        const data = await apiPost('/api/backtest/run', {
            symbols,
            start_date: startDate,
            end_date: endDate
        });
        
        if (data.status === 'success') {
            currentBacktestId = data.backtest_id;
            displayResults(data.metrics);
            loadPnlCurve(data.backtest_id);
            loadDetailedMetrics(data.backtest_id);
            showNotification('回测完成', 'success');
        }
    } catch (error) {
        console.error('回测失败:', error);
        showNotification('回测失败: ' + error.message, 'error');
    }
}

function displayResults(metrics) {
    document.getElementById('totalReturn').textContent = formatPercent(metrics.total_return);
    document.getElementById('sharpeRatio').textContent = formatNumber(metrics.sharpe_ratio);
    document.getElementById('maxDrawdown').textContent = formatPercent(Math.abs(metrics.max_drawdown));
    document.getElementById('winRate').textContent = formatPercent(metrics.win_rate);
    document.getElementById('sortinoRatio').textContent = formatNumber(metrics.sortino_ratio || 0);
    document.getElementById('profitFactor').textContent = formatNumber(metrics.profit_factor);
    document.getElementById('totalTrades').textContent = metrics.total_trades;
    document.getElementById('avgDuration').textContent = formatDuration(metrics.avg_hold_duration || 0);
}

async function loadPnlCurve(backtestId) {
    try {
        const data = await apiGet(`/api/backtest/pnl/${backtestId}`);
        
        if (data.pnl_curve && data.pnl_curve.length > 0) {
            const timestamps = data.pnl_curve.map(item => formatTime(item.timestamp));
            const equity = data.pnl_curve.map(item => item.equity);
            const cash = data.pnl_curve.map(item => item.cash);
            
            const option = {
                tooltip: { trigger: 'axis' },
                legend: { data: ['权益', '现金'] },
                xAxis: { type: 'category', data: timestamps },
                yAxis: { type: 'value', name: '金额' },
                series: [
                    {
                        name: '权益',
                        type: 'line',
                        data: equity,
                        smooth: true,
                        areaStyle: { opacity: 0.3 },
                        itemStyle: { color: '#667eea' }
                    },
                    {
                        name: '现金',
                        type: 'line',
                        data: cash,
                        smooth: true,
                        itemStyle: { color: '#27ae60' }
                    }
                ]
            };
            
            pnlChart.setOption(option);
        }
    } catch (error) {
        console.error('加载PnL曲线失败:', error);
    }
}

async function loadDetailedMetrics(backtestId) {
    try {
        const data = await apiGet(`/api/backtest/signals/${backtestId}`);
        const perf = data.signal_performance;
        
        if (perf) {
            document.getElementById('surgePrecision').textContent = formatPercent(perf.surge_precision || 0);
            document.getElementById('surgeRecall').textContent = formatPercent(perf.surge_recall || 0);
            document.getElementById('endPrecision').textContent = formatPercent(perf.end_precision || 0);
            document.getElementById('endRecall').textContent = formatPercent(perf.end_recall || 0);
        }
    } catch (error) {
        console.error('加载详细指标失败:', error);
    }
}

