// Module 4 回测系统 - 前端逻辑

let currentSymbols = [];
let currentStrategies = [];
let currentBacktestId = null;
let equityChart = null;  // ECharts实例
let currentDate = '';
let bsChart = null;      // 综合BS图
let currentTrades = [];

// 页面加载完成
document.addEventListener('DOMContentLoaded', function() {
    log('系统初始化中...', 'info');
    loadDates();  // 先加载日期，再按日期加载标的
    loadStrategies();
});

// 加载日期列表（降序），默认选择最新日期
async function loadDates() {
    try {
        const response = await fetch('/api/dates');
        const result = await response.json();

        const select = document.getElementById('dateSelect');
        if (result.status === 'success' && Array.isArray(result.data) && result.data.length > 0) {
            select.innerHTML = '';
            result.data.forEach(date => {
                const option = document.createElement('option');
                option.value = date;
                option.textContent = date;
                select.appendChild(option);
            });

            // 默认选择最新日期
            currentDate = result.data[0];
            select.value = currentDate;

            // 设置当日时间范围
            setDayRange(currentDate);

            // 加载该日期下的标的
            await loadSymbols(currentDate);

            log(`✓ 加载交易日完成，共 ${result.data.length} 天，当前 ${currentDate}`, 'success');
        } else {
            select.innerHTML = '<option value="">无可用日期</option>';
            log('⚠ 无可用日期', 'warning');
        }
    } catch (error) {
        log(`✗ 加载日期失败: ${error.message}`, 'error');
        const select = document.getElementById('dateSelect');
        if (select) select.innerHTML = '<option value="">加载失败</option>';
    }
}

// 加载标的列表（可传入日期进行过滤）
async function loadSymbols(date) {
    try {
        const url = date ? `/api/symbols?date=${encodeURIComponent(date)}` : '/api/symbols';
        const response = await fetch(url);
        const result = await response.json();

        const select = document.getElementById('symbolSelect');
        if (result.status === 'success' && Array.isArray(result.data)) {
            currentSymbols = result.data;
            select.innerHTML = '';

            if (result.data.length > 0) {
                result.data.forEach(symbol => {
                    const option = document.createElement('option');
                    option.value = symbol;
                    option.textContent = symbol;
                    select.appendChild(option);
                });
                log(`✓ ${date || '全部'} 加载标的 ${result.data.length} 个`, 'success');
            } else {
                select.innerHTML = '<option value="">该日期无数据</option>';
                log(`⚠ ${date || ''} 无标的数据`, 'warning');
            }
        } else {
            select.innerHTML = '<option value="">加载失败</option>';
            log('✗ 加载标的失败', 'error');
        }
    } catch (error) {
        const select = document.getElementById('symbolSelect');
        if (select) select.innerHTML = '<option value="">加载失败</option>';
        log(`✗ 加载标的异常: ${error.message}`, 'error');
    }
}

// 加载策略列表
async function loadStrategies() {
    try {
        const response = await fetch('/api/strategies');
        const result = await response.json();
        
        if (result.status === 'success') {
            currentStrategies = result.data;
            
            const select = document.getElementById('strategySelect');
            select.innerHTML = '<option value="">请选择策略...</option>';
            
            result.data.forEach(strategy => {
                const option = document.createElement('option');
                option.value = strategy.id;
                option.textContent = strategy.name;
                select.appendChild(option);
            });
            
            log(`✓ 加载了 ${result.data.length} 个策略`, 'success');
        } else {
            log('✗ 加载策略失败', 'error');
        }
    } catch (error) {
        log(`✗ 加载策略异常: ${error.message}`, 'error');
    }
}

// 标的变化时：不再重置时间范围，保持按所选交易日的 00:00-23:59，避免覆盖用户手动调整
document.getElementById('symbolSelect').addEventListener('change', async function() {
    const symbol = this.value;
    if (!symbol) return;
    // 保持当前时间范围不变
});

// 日期变化：刷新标的，并自动设定当日时间窗
document.getElementById('dateSelect').addEventListener('change', async function() {
    const date = this.value;
    if (!date) return;
    currentDate = date;
    setDayRange(date);
    await loadSymbols(date);
});

// 策略变化时显示参数
document.getElementById('strategySelect').addEventListener('change', function() {
    const strategyId = this.value;
    
    if (!strategyId) {
        document.getElementById('strategyDesc').textContent = '';
        document.getElementById('strategyParams').innerHTML = '';
        return;
    }
    
    const strategy = currentStrategies.find(s => s.id === strategyId);
    
    if (strategy) {
        // 显示描述
        document.getElementById('strategyDesc').textContent = strategy.description;
        
        // 显示参数
        const paramsDiv = document.getElementById('strategyParams');
        paramsDiv.innerHTML = '';
        
        for (const [key, value] of Object.entries(strategy.params)) {
            const div = document.createElement('div');
            div.className = 'mb-2';
            div.innerHTML = `
                <label class="form-label small">${formatParamName(key)}</label>
                <input type="number" class="form-control form-control-sm" 
                       data-param="${key}" value="${value}" step="0.01">
            `;
            paramsDiv.appendChild(div);
        }
    }
});

// 运行回测
async function runBacktest() {
    const symbol = document.getElementById('symbolSelect').value;
    const startDate = document.getElementById('startDate').value;
    const endDate = document.getElementById('endDate').value;
    const strategyId = document.getElementById('strategySelect').value;
    
    // 验证
    if (!symbol) {
        alert('请选择标的');
        return;
    }
    if (!startDate || !endDate) {
        alert('请选择时间范围');
        return;
    }
    if (!strategyId) {
        alert('请选择策略');
        return;
    }
    
    // 收集策略参数
    const strategyParams = {};
    document.querySelectorAll('#strategyParams input').forEach(input => {
        const key = input.dataset.param;
        const value = parseFloat(input.value);
        strategyParams[key] = value;
    });
    
    // 禁用按钮
    const runBtn = document.getElementById('runBtn');
    runBtn.disabled = true;
    runBtn.innerHTML = '<span class="spinner-border spinner-border-sm"></span> 运行中...';
    
    log('开始运行回测...', 'info');
    log(`标的: ${symbol}`, 'info');
    log(`时间: ${startDate} 至 ${endDate}`, 'info');
    log(`策略: ${strategyId}`, 'info');
    
    try {
        const response = await fetch('/api/run_backtest', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                symbol: symbol,
                start_date: startDate,
                end_date: endDate,
                strategy_id: strategyId,
                strategy_params: strategyParams,
                save_result: true
            })
        });
        
        const result = await response.json();
        
        if (result.status === 'success') {
            log('✓ 回测完成！', 'success');
            
            // 显示性能指标
            displayMetrics(result.data.metrics);
            
            // 显示资金曲线
            if (result.data.equity_curve && result.data.equity_curve.length > 0) {
                displayEquityCurve(result.data.equity_curve);
                log(`资金曲线数据点: ${result.data.equity_curve.length}`, 'info');
            }
            
            // 显示交易记录
            if (result.data.trades && result.data.trades.length > 0) {
                displayTrades(result.data.trades);
                log(`交易次数: ${result.data.trades.length}`, 'info');
            }
            
            currentBacktestId = result.data.backtest_id;
            currentTrades = Array.isArray(result.data.trades) ? result.data.trades : [];

            // 自动刷新综合BS图
            renderBSKline();
            
        } else {
            log(`✗ 回测失败: ${result.message}`, 'error');
            alert(`回测失败: ${result.message}`);
        }
        
    } catch (error) {
        log(`✗ 回测异常: ${error.message}`, 'error');
        alert(`回测异常: ${error.message}`);
    } finally {
        // 恢复按钮
        runBtn.disabled = false;
        runBtn.innerHTML = '<i class="fas fa-play"></i> 运行回测';
    }
}

// 显示性能指标
function displayMetrics(metrics) {
    document.getElementById('totalReturn').textContent = formatPercent(metrics.total_return);
    document.getElementById('totalReturn').className = 'metric-value ' + 
        (metrics.total_return > 0 ? 'text-success' : 'text-danger');
    
    document.getElementById('sharpeRatio').textContent = metrics.sharpe_ratio.toFixed(2);
    document.getElementById('maxDrawdown').textContent = formatPercent(metrics.max_drawdown);
    document.getElementById('winRate').textContent = formatPercent(metrics.win_rate);
    
    document.getElementById('totalTrades').textContent = metrics.total_trades;
    document.getElementById('winTrades').textContent = metrics.win_trades;
    document.getElementById('loseTrades').textContent = metrics.lose_trades;
    document.getElementById('profitFactor').textContent = metrics.profit_factor.toFixed(2);
}

// 日志输出
function log(message, type = 'info') {
    const logDiv = document.getElementById('logOutput');
    const line = document.createElement('div');
    line.className = `log-line ${type}`;
    
    const timestamp = new Date().toLocaleTimeString();
    line.textContent = `[${timestamp}] ${message}`;
    
    logDiv.appendChild(line);
    logDiv.scrollTop = logDiv.scrollHeight;
}

// 工具函数
function formatPercent(value) {
    return (value * 100).toFixed(2) + '%';
}

function formatDateTimeLocal(date) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    const hours = String(date.getHours()).padStart(2, '0');
    const minutes = String(date.getMinutes()).padStart(2, '0');
    
    return `${year}-${month}-${day}T${hours}:${minutes}`;
}

function setDayRange(dateStr) {
    const start = `${dateStr}T00:00`;
    const end = `${dateStr}T23:59`;
    const startEl = document.getElementById('startDate');
    const endEl = document.getElementById('endDate');
    if (startEl) startEl.value = start;
    if (endEl) endEl.value = end;
}

function formatParamName(key) {
    const names = {
        'start_threshold': '启动阈值',
        'close_threshold': '关闭阈值',
        'fast_period': '快线周期',
        'slow_period': '慢线周期',
        'lookback_period': '回看周期',
        'breakout_pct': '突破百分比'
    };
    
    return names[key] || key;
}

// ============================================
// 资金曲线图表（ECharts）
// ============================================

/**
 * 显示资金曲线
 */
function displayEquityCurve(equityCurveData) {
    // 初始化ECharts（如果还未初始化）
    if (!equityChart) {
        const chartDom = document.getElementById('equityChart');
        equityChart = echarts.init(chartDom);
    }
    
    // 准备数据
    const times = [];
    const equityValues = [];
    const cashValues = [];
    const positionValues = [];
    
    equityCurveData.forEach(point => {
        // 格式化时间
        const timestamp = point.timestamp;
        const date = new Date(timestamp);
        times.push(date.toLocaleTimeString());
        
        equityValues.push(point.equity.toFixed(2));
        cashValues.push(point.cash.toFixed(2));
        positionValues.push(point.position_value.toFixed(2));
    });
    
    // 配置图表
    const option = {
        backgroundColor: 'transparent',
        title: {
            text: '资金曲线',
            left: 'center',
            textStyle: {
                color: '#333'
            }
        },
        tooltip: {
            trigger: 'axis',
            axisPointer: {
                type: 'cross'
            },
            formatter: function(params) {
                let result = `时间: ${params[0].axisValue}<br/>`;
                params.forEach(param => {
                    result += `${param.marker} ${param.seriesName}: ¥${param.value}<br/>`;
                });
                return result;
            }
        },
        legend: {
            data: ['总权益', '现金', '持仓价值'],
            top: 30
        },
        grid: {
            left: '3%',
            right: '4%',
            bottom: '3%',
            containLabel: true
        },
        xAxis: {
            type: 'category',
            boundaryGap: false,
            data: times,
            axisLabel: {
                interval: Math.floor(times.length / 10),  // 只显示部分标签
                rotate: 45
            }
        },
        yAxis: {
            type: 'value',
            axisLabel: {
                formatter: '¥{value}'
            }
        },
        series: [
            {
                name: '总权益',
                type: 'line',
                data: equityValues,
                smooth: true,
                lineStyle: {
                    width: 2,
                    color: '#2196f3'
                },
                areaStyle: {
                    color: {
                        type: 'linear',
                        x: 0,
                        y: 0,
                        x2: 0,
                        y2: 1,
                        colorStops: [{
                            offset: 0, color: 'rgba(33, 150, 243, 0.3)'
                        }, {
                            offset: 1, color: 'rgba(33, 150, 243, 0.05)'
                        }]
                    }
                }
            },
            {
                name: '现金',
                type: 'line',
                data: cashValues,
                smooth: true,
                lineStyle: {
                    width: 1.5,
                    color: '#4caf50'
                }
            },
            {
                name: '持仓价值',
                type: 'line',
                data: positionValues,
                smooth: true,
                lineStyle: {
                    width: 1.5,
                    color: '#ff9800'
                }
            }
        ]
    };
    
    equityChart.setOption(option);
    
    // 自适应窗口大小
    window.addEventListener('resize', function() {
        if (equityChart) {
            equityChart.resize();
        }
    });
}

// ============================================
// 综合K线 + 买卖点（使用模块5 K线API，经由本模块代理）
// ============================================

document.getElementById('refreshBsBtn')?.addEventListener('click', function() {
    renderBSKline();
});

async function renderBSKline() {
    const symbol = document.getElementById('symbolSelect').value;
    const startDate = document.getElementById('startDate').value;
    const endDate = document.getElementById('endDate').value;

    // 更新“在模块5打开”链接
    const openLink = document.getElementById('openM5Link');
    if (openLink) {
        const url = new URL('http://127.0.0.1:8005/');
        if (currentDate) url.searchParams.set('date', currentDate);
        if (symbol) url.searchParams.set('symbol', symbol);
        openLink.href = url.toString();
    }

    if (!symbol || !startDate || !endDate) {
        log('⚠ 缺少symbol或时间范围，无法刷新综合BS图', 'warning');
        return;
    }

    try {
        const params = new URLSearchParams({
            symbol: symbol,
            interval: '1m',
            start: startDate,
            end: endDate
        });
        const res = await fetch(`/api/klines_proxy?${params.toString()}`);
        const data = await res.json();

        const success = data.success === true || data.status === 'success';
        const payload = data.data || {};
        const klines = payload.klines || [];

        if (!success || klines.length === 0) {
            log('⚠ 未获取到K线数据，无法绘制综合BS图', 'warning');
            return;
        }

        // 组装K线数据
        const times = [];
        const ohlc = [];
        const timeMs = [];
        klines.forEach(k => {
            const t = k.time || k.timestamp || k.date || '';
            times.push(t);
            timeMs.push(Date.parse(t));
            ohlc.push([k.open, k.close, k.low, k.high]);
        });

        // 将交易记录映射到最近的K线索引
        const buyPoints = [];
        const sellPoints = [];
        if (Array.isArray(currentTrades)) {
            currentTrades.forEach(tr => {
                const ts = tr.timestamp ? Date.parse(tr.timestamp) : NaN;
                const price = typeof tr.price === 'number' ? tr.price : NaN;
                if (Number.isNaN(ts) || Number.isNaN(price)) return;
                let bestIdx = 0;
                let bestDiff = Infinity;
                for (let i = 0; i < timeMs.length; i++) {
                    const d = Math.abs(timeMs[i] - ts);
                    if (d < bestDiff) { bestDiff = d; bestIdx = i; }
                }
                if (tr.type === 'buy') buyPoints.push([bestIdx, price]);
                else if (tr.type === 'sell') sellPoints.push([bestIdx, price]);
            });
        }

        // 初始化图表
        if (!bsChart) {
            const dom = document.getElementById('bsKlineChart');
            if (!dom) return;
            bsChart = echarts.init(dom);
            window.addEventListener('resize', function() { bsChart && bsChart.resize(); });
        }

        const option = {
            backgroundColor: 'transparent',
            animation: false,
            tooltip: { trigger: 'axis' },
            legend: { data: ['K线','买点','卖点'], top: 10 },
            grid: { left: '3%', right: '4%', bottom: '6%', containLabel: true },
            xAxis: { type: 'category', data: times, boundaryGap: true },
            yAxis: { type: 'value', scale: true },
            series: [
                {
                    name: 'K线',
                    type: 'candlestick',
                    data: ohlc,
                    itemStyle: {
                        color: '#ef5350',
                        color0: '#26a69a',
                        borderColor: '#ef5350',
                        borderColor0: '#26a69a'
                    }
                },
                {
                    name: '买点',
                    type: 'scatter',
                    data: buyPoints,
                    symbol: 'triangle',
                    symbolSize: 10,
                    itemStyle: { color: '#2e7d32' }
                },
                {
                    name: '卖点',
                    type: 'scatter',
                    data: sellPoints,
                    symbol: 'triangle',
                    symbolRotate: 180,
                    symbolSize: 10,
                    itemStyle: { color: '#c62828' }
                }
            ]
        };

        bsChart.setOption(option, true);
        log(`✓ 综合BS图已更新：K线 ${klines.length} 根，买点 ${buyPoints.length}，卖点 ${sellPoints.length}`, 'success');
    } catch (err) {
        log(`✗ 综合BS图更新失败: ${err.message}`, 'error');
    }
}

// ============================================
// 交易明细表格
// ============================================

/**
 * 显示交易明细
 */
function displayTrades(trades) {
    const tbody = document.querySelector('#tradesTable tbody');
    tbody.innerHTML = '';  // 清空现有数据
    
    if (trades.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="6" class="text-center text-muted">暂无交易记录</td>
            </tr>
        `;
        return;
    }
    
    // 遍历交易记录
    trades.forEach(trade => {
        const row = document.createElement('tr');
        
        // 格式化时间
        const timestamp = new Date(trade.timestamp);
        const timeStr = timestamp.toLocaleString();
        
        // 交易类型
        const typeClass = trade.type === 'buy' ? 'text-success' : 'text-danger';
        const typeIcon = trade.type === 'buy' ? '↑' : '↓';
        const typeText = trade.type === 'buy' ? '买入' : '卖出';
        
        // 盈亏（仅卖出有）
        let pnlHtml = '--';
        if (trade.type === 'sell' && trade.pnl !== undefined) {
            const pnlClass = trade.pnl > 0 ? 'text-success' : 'text-danger';
            const pnlSign = trade.pnl > 0 ? '+' : '';
            pnlHtml = `
                <span class="${pnlClass}">
                    ${pnlSign}${trade.pnl.toFixed(2)} 
                    (${(trade.pnl_pct * 100).toFixed(2)}%)
                </span>
            `;
        }
        
        // 原因标签
        const reasonMap = {
            'signal': '信号',
            'stop_loss': '止损',
            'force_close': '强制平仓'
        };
        const reasonText = reasonMap[trade.reason] || trade.reason;
        
        row.innerHTML = `
            <td>${timeStr}</td>
            <td><span class="${typeClass}">${typeIcon} ${typeText}</span></td>
            <td>¥${trade.price.toFixed(2)}</td>
            <td>${trade.qty}</td>
            <td>${pnlHtml}</td>
            <td><span class="badge bg-secondary">${reasonText}</span></td>
        `;
        
        tbody.appendChild(row);
    });
}


