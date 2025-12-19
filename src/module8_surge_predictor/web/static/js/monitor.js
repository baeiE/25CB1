// Module 8: 实时监控页面逻辑

let probChart, attentionChart, timeseriesChart;
let isMonitoring = false;
let monitoringInterval;
let autoStartInterval;
let autoStartEnabled = false;
let userManuallyStopped = false;
let predictionHistory = {
    timestamps: [],
    stable: [],
    surge: [],
    end: []
};

// 页面加载时初始化
document.addEventListener('DOMContentLoaded', async () => {
    initCharts();
    await loadSymbols();
    await loadModelInfo();
    await checkRealtimeStatus();
    await initAutoStart();
    await loadTodaySummary();
    
    // 每5秒更新一次状态
    setInterval(checkRealtimeStatus, 5000);
    
    // 每30秒更新今日汇总
    setInterval(loadTodaySummary, 30000);
    
    // 每1分钟检查交易时间（用于自动启动）
    setInterval(checkTradingTimeAndAutoStart, 60000);
});

// 初始化图表
function initCharts() {
    // 预测概率饼图
    probChart = createChart('probChart');
    registerChart(probChart);
    updateProbChart([0.33, 0.33, 0.34]);  // 初始值
    
    // 注意力权重热力图
    attentionChart = createChart('attentionChart');
    registerChart(attentionChart);
    updateAttentionChart([]);  // 初始空
    
    // 时间序列图
    timeseriesChart = createChart('timeseriesChart');
    registerChart(timeseriesChart);
    updateTimeseriesChart();
}

// 更新概率饼图
function updateProbChart(probs) {
    const option = {
        tooltip: {
            trigger: 'item',
            formatter: '{a} <br/>{b}: {c} ({d}%)'
        },
        legend: {
            orient: 'vertical',
            right: 10,
            data: ['平稳', '拉升', '结束']
        },
        series: [
            {
                name: '预测概率',
                type: 'pie',
                radius: ['40%', '70%'],
                avoidLabelOverlap: false,
                itemStyle: {
                    borderRadius: 10,
                    borderColor: '#fff',
                    borderWidth: 2
                },
                label: {
                    show: true,
                    formatter: '{b}\n{d}%'
                },
                emphasis: {
                    label: {
                        show: true,
                        fontSize: 18,
                        fontWeight: 'bold'
                    }
                },
                data: [
                    { value: (probs[0] * 100).toFixed(1), name: '平稳', itemStyle: { color: '#3498db' } },
                    { value: (probs[1] * 100).toFixed(1), name: '拉升', itemStyle: { color: '#27ae60' } },
                    { value: (probs[2] * 100).toFixed(1), name: '结束', itemStyle: { color: '#e74c3c' } }
                ]
            }
        ]
    };
    
    probChart.setOption(option);
}

// 更新注意力权重热力图
function updateAttentionChart(weights) {
    if (!weights || weights.length === 0) {
        // 显示空状态
        const option = {
            title: {
                text: '暂无注意力权重数据',
                left: 'center',
                top: 'center',
                textStyle: {
                    color: '#999',
                    fontSize: 14
                }
            }
        };
        attentionChart.setOption(option);
        return;
    }
    
    // 假设weights是一维数组，长度为seq_length
    const data = weights.map((w, i) => [i, 0, w]);
    
    const option = {
        tooltip: {
            position: 'top',
            formatter: (params) => {
                return `时间步 ${params.value[0]}<br/>权重: ${params.value[2].toFixed(4)}`;
            }
        },
        grid: {
            height: '50%',
            top: '10%'
        },
        xAxis: {
            type: 'category',
            data: weights.map((_, i) => `T-${weights.length - i}`),
            splitArea: {
                show: true
            }
        },
        yAxis: {
            type: 'category',
            data: ['注意力'],
            splitArea: {
                show: true
            }
        },
        visualMap: {
            min: 0,
            max: Math.max(...weights),
            calculable: true,
            orient: 'horizontal',
            left: 'center',
            bottom: '5%',
            inRange: {
                color: ['#e0f7fa', '#00bcd4', '#0097a7']
            }
        },
        series: [{
            name: '注意力权重',
            type: 'heatmap',
            data: data,
            label: {
                show: true,
                formatter: (params) => params.value[2].toFixed(3)
            },
            emphasis: {
                itemStyle: {
                    shadowBlur: 10,
                    shadowColor: 'rgba(0, 0, 0, 0.5)'
                }
            }
        }]
    };
    
    attentionChart.setOption(option);
}

// 更新时间序列图
function updateTimeseriesChart() {
    const option = {
        tooltip: {
            trigger: 'axis',
            axisPointer: {
                type: 'cross'
            }
        },
        legend: {
            data: ['平稳概率', '拉升概率', '结束概率'],
            top: 0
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
            data: predictionHistory.timestamps
        },
        yAxis: {
            type: 'value',
            axisLabel: {
                formatter: '{value}%'
            },
            min: 0,
            max: 100
        },
        series: [
            {
                name: '平稳概率',
                type: 'line',
                smooth: true,
                data: predictionHistory.stable,
                itemStyle: { color: '#3498db' },
                areaStyle: { opacity: 0.3 }
            },
            {
                name: '拉升概率',
                type: 'line',
                smooth: true,
                data: predictionHistory.surge,
                itemStyle: { color: '#27ae60' },
                areaStyle: { opacity: 0.3 }
            },
            {
                name: '结束概率',
                type: 'line',
                smooth: true,
                data: predictionHistory.end,
                itemStyle: { color: '#e74c3c' },
                areaStyle: { opacity: 0.3 }
            }
        ]
    };
    
    timeseriesChart.setOption(option);
}

// 加载可用标的
async function loadSymbols() {
    try {
        const data = await apiGet('/api/database/symbols?days=7');
        const select = document.getElementById('symbolSelect');
        select.innerHTML = '<option value="">全部标的</option>';
        
        if (data.symbols && data.symbols.length > 0) {
            data.symbols.forEach(symbol => {
                const option = document.createElement('option');
                option.value = symbol;
                option.textContent = symbol;
                select.appendChild(option);
            });
        }
    } catch (error) {
        console.error('加载标的失败:', error);
        showNotification('加载标的失败', 'error');
    }
}

// 加载模型信息
async function loadModelInfo() {
    try {
        const data = await apiGet('/api/model/info');
        if (data.status === 'success') {
            document.getElementById('modelStatus').textContent = '已加载';
            document.getElementById('modelInfo').textContent = 
                `${data.model.name} (${data.model.hidden_dim}D)`;
            
            if (data.performance) {
                document.getElementById('inferenceSpeed').textContent = 
                    `${data.performance.avg_inference_time || 0}ms`;
            }
        }
    } catch (error) {
        console.error('加载模型信息失败:', error);
        document.getElementById('modelStatus').textContent = '未加载';
        document.getElementById('modelInfo').textContent = '请先训练模型';
    }
}

// 检查实时预测状态
async function checkRealtimeStatus() {
    try {
        const data = await apiGet('/api/realtime/status');
        if (data.realtime && data.realtime.is_running) {
            isMonitoring = true;
            updateUIStatus(true);
        } else {
            isMonitoring = false;
            updateUIStatus(false);
        }
        
        // 更新交易时间状态
        if (data.realtime) {
            updateTradingTimeStatus(data.realtime);
        }
    } catch (error) {
        console.error('检查状态失败:', error);
    }
}

// 启动实时监控（在文件末尾有更新版本，包含自动启动逻辑）

// 更新UI状态
function updateUIStatus(running) {
    const statusDot = document.getElementById('statusDot');
    const statusText = document.getElementById('statusText');
    const startBtn = document.getElementById('startBtn');
    const stopBtn = document.getElementById('stopBtn');
    
    if (running) {
        statusDot.className = 'status-dot online';
        statusText.textContent = '运行中';
        startBtn.style.display = 'none';
        stopBtn.style.display = 'inline-block';
    } else {
        statusDot.className = 'status-dot offline';
        statusText.textContent = '离线';
        startBtn.style.display = 'inline-block';
        stopBtn.style.display = 'none';
    }
}

// 开始轮询
function startPolling() {
    if (monitoringInterval) {
        clearInterval(monitoringInterval);
    }
    
    // 立即执行一次
    fetchLatestPredictions();
    
    // 每5秒轮询一次
    monitoringInterval = setInterval(fetchLatestPredictions, 5000);
}

// 停止轮询
function stopPolling() {
    if (monitoringInterval) {
        clearInterval(monitoringInterval);
        monitoringInterval = null;
    }
}

// 获取最新预测
async function fetchLatestPredictions() {
    try {
        const data = await apiGet('/api/monitor/latest-predictions');
        if (data.predictions && data.predictions.length > 0) {
            const latest = data.predictions[0];
            
            // 更新概率图
            if (latest.probabilities) {
                updateProbChart(latest.probabilities);
                
                // 添加到时间序列
                const now = new Date().toLocaleTimeString();
                predictionHistory.timestamps.push(now);
                predictionHistory.stable.push((latest.probabilities[0] * 100).toFixed(1));
                predictionHistory.surge.push((latest.probabilities[1] * 100).toFixed(1));
                predictionHistory.end.push((latest.probabilities[2] * 100).toFixed(1));
                
                // 保留最近50个数据点
                if (predictionHistory.timestamps.length > 50) {
                    predictionHistory.timestamps.shift();
                    predictionHistory.stable.shift();
                    predictionHistory.surge.shift();
                    predictionHistory.end.shift();
                }
                
                updateTimeseriesChart();
            }
            
            // 更新注意力权重
            if (latest.attention_weights) {
                updateAttentionChart(latest.attention_weights);
            }
            
            // 更新预测次数
            document.getElementById('predictionCount').textContent = data.predictions.length;
        }
        
        // 更新信号列表
        refreshSignals();
        
    } catch (error) {
        console.error('获取预测失败:', error);
    }
}

// 刷新信号列表
async function refreshSignals() {
    try {
        const data = await apiGet('/api/signals/history?limit=20');
        const tbody = document.getElementById('signalsTable');
        
        if (!data.signals || data.signals.length === 0) {
            tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">暂无信号数据</td></tr>';
            return;
        }
        
        let html = '';
        data.signals.forEach(signal => {
            const signalType = getSignalType(signal);
            const signalClass = signalType === '拉升' ? 'success' : signalType === '结束' ? 'danger' : 'info';
            
            html += `
                <tr>
                    <td>${formatDateTime(signal.timestamp)}</td>
                    <td><strong>${signal.symbol || '-'}</strong></td>
                    <td><span class="badge badge-${signalClass}">${signalType}</span></td>
                    <td>${formatPercent(signal.confidence || signal.probability)}</td>
                    <td>${signal.price ? formatNumber(signal.price) : '-'}</td>
                    <td>
                        <button class="btn btn-sm btn-outline-primary" onclick="showSignalDetail('${signal.id || ''}')">
                            查看
                        </button>
                    </td>
                </tr>
            `;
        });
        
        tbody.innerHTML = html;
        
        // 更新信号数量
        document.getElementById('signalCount').textContent = data.count || data.signals.length;
        
    } catch (error) {
        console.error('刷新信号失败:', error);
    }
}

// 获取信号类型
function getSignalType(signal) {
    if (signal.signal_type === 'surge') return '拉升';
    if (signal.signal_type === 'end') return '结束';
    if (signal.predicted_class === 1) return '拉升';
    if (signal.predicted_class === 2) return '结束';
    return '平稳';
}

// 显示信号详情
function showSignalDetail(signalId) {
    // 简单实现：跳转到信号汇总页面
    window.location.href = '/signals';
}

// ==================== 自动启动功能 ====================

// 初始化自动启动功能
async function initAutoStart() {
    // 从localStorage读取自动启动状态
    const saved = localStorage.getItem('autoStartEnabled');
    if (saved !== null) {
        autoStartEnabled = saved === 'true';
    }
    
    // 更新开关状态
    const switchElement = document.getElementById('autoStartSwitch');
    if (switchElement) {
        switchElement.checked = autoStartEnabled;
    }
    
    // 同步到服务器
    if (autoStartEnabled) {
        try {
            await apiPost('/api/realtime/set-auto-start', { enabled: true });
        } catch (error) {
            console.error('同步自动启动状态失败:', error);
        }
    }
    
    // 立即检查一次
    await checkTradingTimeAndAutoStart();
}

// 切换自动启动开关
async function toggleAutoStart() {
    const switchElement = document.getElementById('autoStartSwitch');
    autoStartEnabled = switchElement.checked;
    
    // 保存到localStorage
    localStorage.setItem('autoStartEnabled', autoStartEnabled.toString());
    
    try {
        const data = await apiPost('/api/realtime/set-auto-start', { enabled: autoStartEnabled });
        if (data.status === 'success') {
            showNotification(data.message, 'success');
            
            // 如果启用自动启动，立即检查一次
            if (autoStartEnabled) {
                await checkTradingTimeAndAutoStart();
            }
        }
    } catch (error) {
        console.error('设置自动启动失败:', error);
        showNotification('设置自动启动失败', 'error');
        // 恢复开关状态
        switchElement.checked = !autoStartEnabled;
        autoStartEnabled = !autoStartEnabled;
    }
}

// 检查交易时间并自动启动/停止
async function checkTradingTimeAndAutoStart() {
    if (!autoStartEnabled) {
        return;
    }
    
    try {
        const data = await apiGet('/api/realtime/auto-start-status');
        if (data.status === 'success' && data.auto_start) {
            const { is_trading_time, is_trading_day } = data.auto_start;
            
            // 检查实时预测状态
            const statusData = await apiGet('/api/realtime/status');
            const isRunning = statusData.realtime && statusData.realtime.is_running;
            
            // 如果是交易日且在交易时间内，且未运行，则自动启动
            if (is_trading_day && is_trading_time && !isRunning && !userManuallyStopped) {
                console.log('自动启动实时预测（交易时间内）');
                await startAutoMonitoring();
            }
            // 如果不在交易时间内，且正在运行，则自动停止
            else if (!is_trading_time && isRunning) {
                console.log('自动停止实时预测（非交易时间）');
                await stopAutoMonitoring();
                userManuallyStopped = false; // 重置手动停止标志
            }
        }
    } catch (error) {
        console.error('检查交易时间失败:', error);
    }
}

// 自动启动实时监控
async function startAutoMonitoring() {
    try {
        const data = await apiPost('/api/realtime/start', { symbols: [] });
        if (data.status === 'success') {
            isMonitoring = true;
            updateUIStatus(true);
            showNotification('自动启动实时预测', 'success');
            startPolling();
        }
    } catch (error) {
        console.error('自动启动失败:', error);
    }
}

// 自动停止实时监控
async function stopAutoMonitoring() {
    try {
        const data = await apiPost('/api/realtime/stop', {});
        if (data.status === 'success') {
            isMonitoring = false;
            updateUIStatus(false);
            showNotification('自动停止实时预测', 'info');
            stopPolling();
        }
    } catch (error) {
        console.error('自动停止失败:', error);
    }
}

// 更新交易时间状态显示
function updateTradingTimeStatus(realtimeData) {
    const tradingTimeStatus = document.getElementById('tradingTimeStatus');
    const nextTradingTime = document.getElementById('nextTradingTime');
    
    if (tradingTimeStatus && realtimeData) {
        const isTrading = realtimeData.is_trading_time && realtimeData.is_trading_day;
        tradingTimeStatus.textContent = isTrading ? '是' : '否';
        tradingTimeStatus.className = isTrading ? 'trading' : 'non-trading';
        
        if (nextTradingTime && realtimeData.next_trading_time) {
            const nextTime = new Date(realtimeData.next_trading_time);
            const now = new Date();
            const diffMs = nextTime - now;
            
            if (diffMs > 0) {
                const hours = Math.floor(diffMs / (1000 * 60 * 60));
                const minutes = Math.floor((diffMs % (1000 * 60 * 60)) / (1000 * 60));
                
                if (hours > 0) {
                    nextTradingTime.textContent = `${hours}小时${minutes}分钟后`;
                } else {
                    nextTradingTime.textContent = `${minutes}分钟后`;
                }
            } else {
                nextTradingTime.textContent = '即将开始';
            }
        }
    }
}

// ==================== 今日预测标的信息 ====================

// 加载今日预测标的汇总信息
async function loadTodaySummary() {
    try {
        const data = await apiGet('/api/signals/today-summary?limit=10');
        if (data.status === 'success') {
            updateTodaySummary(data.summary);
            
            // 更新更新时间
            const updateTimeElement = document.getElementById('todaySummaryUpdateTime');
            if (updateTimeElement) {
                const now = new Date();
                updateTimeElement.textContent = `更新时间: ${now.toLocaleTimeString('zh-CN')}`;
            }
        }
    } catch (error) {
        console.error('加载今日汇总失败:', error);
    }
}

// 更新今日预测标的信息显示
function updateTodaySummary(summary) {
    const container = document.getElementById('todaySummaryContainer');
    if (!container) {
        return;
    }
    
    if (!summary || summary.length === 0) {
        container.innerHTML = '<div class="text-center text-muted">今日暂无预测标的</div>';
        return;
    }
    
    let html = '';
    summary.forEach(item => {
        const scoreClass = item.avg_score >= 70 ? 'score-high' : 
                          item.avg_score >= 50 ? 'score-medium' : 'score-low';
        
        html += `
            <div class="today-summary-item" onclick="viewSymbolDetail('${item.symbol}')">
                <div class="symbol-code">${item.symbol}</div>
                <div class="symbol-name">${item.symbol}</div>
                <div class="summary-stats">
                    <div class="stat-item">
                        <span class="stat-label">信号数:</span>
                        <span class="stat-value">${item.signal_count}</span>
                    </div>
                    <div class="stat-item">
                        <span class="stat-label">平均得分:</span>
                        <span class="stat-value ${scoreClass}">${item.avg_score.toFixed(1)}</span>
                    </div>
                    <div class="stat-item">
                        <span class="stat-label">最高得分:</span>
                        <span class="stat-value">${item.max_score.toFixed(1)}</span>
                    </div>
                    ${item.latest_time ? `
                    <div class="stat-item">
                        <span class="stat-label">最新:</span>
                        <span class="stat-value">${formatTime(item.latest_time)}</span>
                    </div>
                    ` : ''}
                </div>
            </div>
        `;
    });
    
    container.innerHTML = html;
}

// 查看标的详情
function viewSymbolDetail(symbol) {
    // 跳转到信号汇总页面，并传递标的参数
    window.location.href = `/signals?symbol=${symbol}`;
}

// 修改停止函数，记录手动停止
async function stopMonitoring() {
    try {
        const data = await apiPost('/api/realtime/stop', {});
        if (data.status === 'success') {
            isMonitoring = false;
            updateUIStatus(false);
            showNotification('实时预测已停止', 'info');
            stopPolling();
            
            // 记录用户手动停止
            userManuallyStopped = true;
            
            // 如果启用了自动启动，在当前交易时段不再自动启动
            // 但会在下一个交易时段自动启动
        }
    } catch (error) {
        console.error('停止失败:', error);
        showNotification('停止失败: ' + error.message, 'error');
    }
}

// 修改启动函数，清除手动停止标志
async function startMonitoring() {
    const symbol = document.getElementById('symbolSelect').value;
    const symbols = symbol ? [symbol] : [];
    
    try {
        const data = await apiPost('/api/realtime/start', { symbols });
        if (data.status === 'success') {
            isMonitoring = true;
            updateUIStatus(true);
            showNotification('实时预测已启动', 'success');
            
            // 清除手动停止标志
            userManuallyStopped = false;
            
            // 开始轮询最新预测
            startPolling();
        }
    } catch (error) {
        console.error('启动失败:', error);
        showNotification('启动失败: ' + error.message, 'error');
    }
}

