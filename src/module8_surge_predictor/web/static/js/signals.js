// Module 8: 信号汇总页面逻辑

let refreshInterval;

document.addEventListener('DOMContentLoaded', () => {
    refreshSignals();
    // 每10秒自动刷新
    refreshInterval = setInterval(refreshSignals, 10000);
});

async function refreshSignals() {
    try {
        const data = await apiGet('/api/signals/active');
        displaySignals(data.active_signals || []);
        updateStats(data.active_signals || []);
    } catch (error) {
        console.error('刷新信号失败:', error);
        document.getElementById('signalsContainer').innerHTML = 
            '<p class="text-center text-danger">加载信号失败</p>';
    }
}

function updateStats(signals) {
    const surgeSignals = signals.filter(s => s.signal_type === 'surge' || s.predicted_class === 1);
    const endSignals = signals.filter(s => s.signal_type === 'end' || s.predicted_class === 2);
    
    document.getElementById('totalSignals').textContent = signals.length;
    document.getElementById('surgeSignals').textContent = surgeSignals.length;
    document.getElementById('endSignals').textContent = endSignals.length;
}

function displaySignals(signals) {
    const container = document.getElementById('signalsContainer');
    
    if (!signals || signals.length === 0) {
        container.innerHTML = '<p class="text-center text-muted">当前没有活跃信号</p>';
        return;
    }
    
    let html = '';
    signals.forEach(signal => {
        const signalType = getSignalType(signal);
        const signalClass = signalType === '拉升' ? 'surge' : signalType === '结束' ? 'end' : 'stable';
        const prob = signal.confidence || signal.probability || 0;
        const probPercent = (prob * 100).toFixed(1);
        
        // 计算持续时长
        const duration = signal.timestamp ? getTimeDiff(signal.timestamp) : 0;
        
        html += `
            <div class="signal-card ${signalClass}">
                <div class="signal-header">
                    <div class="signal-symbol">${getSignalIcon(signalType)} ${signal.symbol || '未知标的'}</div>
                    <div class="signal-type ${signalClass}">${signalType}</div>
                </div>
                
                <div class="signal-prob ${signalClass}">
                    ${probPercent}%
                </div>
                
                <div class="signal-details">
                    <div class="signal-detail-item">
                        <span class="signal-detail-label">当前价格：</span>
                        <span class="signal-detail-value">${signal.price ? formatNumber(signal.price) : '-'}</span>
                    </div>
                    <div class="signal-detail-item">
                        <span class="signal-detail-label">触发时间：</span>
                        <span class="signal-detail-value">${formatTime(signal.timestamp)}</span>
                    </div>
                    <div class="signal-detail-item">
                        <span class="signal-detail-label">持续时长：</span>
                        <span class="signal-detail-value">${formatDuration(duration)}</span>
                    </div>
                    <div class="signal-detail-item">
                        <span class="signal-detail-label">置信度：</span>
                        <span class="signal-detail-value">${probPercent}%</span>
                    </div>
                </div>
                
                ${renderProbBars(signal)}
            </div>
        `;
    });
    
    container.innerHTML = html;
}

function renderProbBars(signal) {
    const probs = signal.probabilities || [0, 0, 0];
    
    return `
        <div style="margin-top: 20px;">
            <div class="prob-bar">
                <span class="prob-label">拉升</span>
                <div class="prob-bar-bg">
                    <div class="prob-bar-fill surge" style="width: ${probs[1] * 100}%"></div>
                </div>
                <span class="prob-value">${(probs[1] * 100).toFixed(0)}%</span>
            </div>
            <div class="prob-bar">
                <span class="prob-label">平稳</span>
                <div class="prob-bar-bg">
                    <div class="prob-bar-fill stable" style="width: ${probs[0] * 100}%"></div>
                </div>
                <span class="prob-value">${(probs[0] * 100).toFixed(0)}%</span>
            </div>
            <div class="prob-bar">
                <span class="prob-label">结束</span>
                <div class="prob-bar-bg">
                    <div class="prob-bar-fill end" style="width: ${probs[2] * 100}%"></div>
                </div>
                <span class="prob-value">${(probs[2] * 100).toFixed(0)}%</span>
            </div>
        </div>
    `;
}

function getSignalType(signal) {
    if (signal.signal_type === 'surge') return '拉升';
    if (signal.signal_type === 'end') return '结束';
    if (signal.predicted_class === 1) return '拉升';
    if (signal.predicted_class === 2) return '结束';
    return '平稳';
}

function getSignalIcon(type) {
    if (type === '拉升') return '🚀';
    if (type === '结束') return '🛑';
    return '📊';
}

