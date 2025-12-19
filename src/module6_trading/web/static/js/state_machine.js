/**
 * 状态机交易功能模块
 * 实时标的状态监控
 */

// 状态颜色映射
const STATE_COLORS = {
    'WATCH': 'secondary',
    'ALERT': 'warning',
    'PUMP': 'danger',
    'HOLD': 'success',
    'SLOW': 'info',
    'SELL': 'dark',
    '观望': 'secondary',
    '预警': 'warning',
    '起爆': 'danger',
    '持仓': 'success',
    '减速': 'info',
    '卖出': 'dark'
};

// 状态名称映射
const STATE_NAMES = {
    'WATCH': '观望',
    'ALERT': '预警',
    'PUMP': '起爆',
    'HOLD': '持仓',
    'SLOW': '减速',
    'SELL': '卖出'
};

// 全局状态
let stateMachineRunning = false;
let smRefreshInterval = null;  // 改名避免冲突

// 初始化
document.addEventListener('DOMContentLoaded', function() {
    // 加载状态机日期选项
    loadStateMachineOptions();
    
    // 加载当日标的
    loadTodaySymbols();
    
    // 绑定事件
    document.getElementById('stateMachineTypeSelect')?.addEventListener('change', onStateMachineTypeChange);
    document.getElementById('realtimeStateMachineDateSelect')?.addEventListener('change', onDateSelected);
    document.getElementById('applyStateMachineBtn')?.addEventListener('click', applyStateMachineParams);
    document.getElementById('refreshSymbolsBtn')?.addEventListener('click', loadTodaySymbols);
    document.getElementById('startStateMachineBtn')?.addEventListener('click', startStateMachineMonitor);
    document.getElementById('stopStateMachineBtn')?.addEventListener('click', stopStateMachineMonitor);
    document.getElementById('stateMachineToggle')?.addEventListener('change', toggleStateMachine);
    
    // 定期刷新（每3秒）
    setInterval(updateSymbolStates, 3000);
});

/**
 * 加载状态机选项
 */
async function loadStateMachineOptions() {
    try {
        const response = await fetch('/api/state-machine/available-dates');
        const result = await response.json();
        
        const select = document.getElementById('realtimeStateMachineDateSelect');
        if (!select) return;
        
        select.innerHTML = '<option value="">请选择日期</option>';
        
        if (result.success && result.dates && result.dates.length > 0) {
            result.dates.forEach(item => {
                const option = document.createElement('option');
                option.value = item.date;
                const returnPct = (item.total_return || 0).toFixed(2);
                const winRate = ((item.win_rate || 0) * 100).toFixed(1);
                option.textContent = `${item.date} | 收益:${returnPct}% | 胜率:${winRate}%`;
                select.appendChild(option);
            });
        }
        
        // 加载当前使用的参数
        loadCurrentParams();
    } catch (error) {
        console.error('加载状态机选项失败:', error);
    }
}

/**
 * 加载当前参数信息
 */
async function loadCurrentParams() {
    try {
        const response = await fetch('/api/state-machine/current');
        const result = await response.json();
        
        if (result.success) {
            document.getElementById('currentParamDateLabel').textContent = result.current_date || '默认';
            if (result.params_summary) {
                document.getElementById('currentParamScoreLabel').textContent = 
                    (result.params_summary.score || 0).toFixed(1);
                document.getElementById('currentParamWinRateLabel').textContent = 
                    ((result.params_summary.win_rate || 0) * 100).toFixed(1) + '%';
            }
        }
    } catch (error) {
        console.error('加载当前参数失败:', error);
    }
}

/**
 * 状态机类型改变
 */
function onStateMachineTypeChange() {
    const type = document.getElementById('stateMachineTypeSelect').value;
    const dateContainer = document.getElementById('dailyParamDateContainer');
    
    if (type === 'daily') {
        dateContainer.style.display = 'block';
    } else {
        dateContainer.style.display = 'none';
    }
}

/**
 * 日期选择改变
 */
function onDateSelected() {
    const date = document.getElementById('realtimeStateMachineDateSelect').value;
    if (date) {
        // 预览参数信息
        fetch(`/api/state-machine/params/${date}`)
            .then(r => r.json())
            .then(data => {
                if (data.success && data.data) {
                    const metrics = data.data.metrics || {};
                    document.getElementById('currentParamDateLabel').textContent = date + ' (预览)';
                    document.getElementById('currentParamScoreLabel').textContent = 
                        (metrics.score || 0).toFixed(1);
                    document.getElementById('currentParamWinRateLabel').textContent = 
                        ((metrics.win_rate || 0) * 100).toFixed(1) + '%';
                }
            });
    }
}

/**
 * 应用状态机参数
 */
async function applyStateMachineParams() {
    const type = document.getElementById('stateMachineTypeSelect').value;
    let date = null;
    
    if (type === 'daily') {
        date = document.getElementById('realtimeStateMachineDateSelect').value;
        if (!date) {
            alert('请选择日期');
            return;
        }
    } else if (type === 'latest') {
        // 获取最新日期
        const response = await fetch('/api/state-machine/available-dates');
        const result = await response.json();
        if (result.success && result.dates && result.dates.length > 0) {
            date = result.dates[result.dates.length - 1].date;
        }
    }
    
    if (date) {
        try {
            const response = await fetch('/api/state-machine/current', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ date: date })
            });
            
            const result = await response.json();
            
            if (result.success) {
                document.getElementById('currentParamDateLabel').textContent = date;
                if (result.params_summary) {
                    document.getElementById('currentParamScoreLabel').textContent = 
                        (result.params_summary.score || 0).toFixed(1);
                    document.getElementById('currentParamWinRateLabel').textContent = 
                        ((result.params_summary.win_rate || 0) * 100).toFixed(1) + '%';
                }
                showToast(`已应用 ${date} 的状态机参数`, 'success');
            } else {
                alert('应用失败: ' + result.message);
            }
        } catch (error) {
            console.error('应用参数失败:', error);
            alert('应用参数失败');
        }
    } else if (type === 'default') {
        document.getElementById('currentParamDateLabel').textContent = '默认';
        document.getElementById('currentParamScoreLabel').textContent = '-';
        document.getElementById('currentParamWinRateLabel').textContent = '-';
        showToast('已切换到默认参数', 'info');
    }
}

/**
 * 加载当日标的
 */
async function loadTodaySymbols() {
    try {
        const response = await fetch('/api/realtime/today-symbols');
        const result = await response.json();
        
        const tbody = document.getElementById('symbolStateBody');
        const countBadge = document.getElementById('symbolCountBadge');
        
        if (result.success && result.symbols && result.symbols.length > 0) {
            countBadge.textContent = `${result.symbols.length} 个标的`;
            
            tbody.innerHTML = result.symbols.map(s => {
                const stateColor = STATE_COLORS[s.state] || 'secondary';
                const stateName = STATE_NAMES[s.state] || s.state || '未知';
                const changeClass = (s.change_pct || 0) >= 0 ? 'text-danger' : 'text-success';
                
                return `
                    <tr data-symbol="${s.symbol}">
                        <td class="fw-bold">${s.symbol}</td>
                        <td><span class="badge bg-${stateColor}">${stateName}</span></td>
                        <td>${(s.score || 0).toFixed(1)}</td>
                        <td>${(s.price || 0).toFixed(2)}</td>
                        <td class="${changeClass}">${((s.change_pct || 0)).toFixed(2)}%</td>
                        <td>
                            <button class="btn btn-xs btn-outline-primary" onclick="showSymbolDetail('${s.symbol}')">
                                <i class="fas fa-chart-line"></i>
                            </button>
                        </td>
                    </tr>
                `;
            }).join('');
            
            // 更新状态统计
            updateStateStats(result.symbols);
        } else {
            tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted">暂无当日标的</td></tr>';
            countBadge.textContent = '0 个标的';
        }
    } catch (error) {
        console.error('加载当日标的失败:', error);
        document.getElementById('symbolStateBody').innerHTML = 
            '<tr><td colspan="6" class="text-center text-danger">加载失败</td></tr>';
    }
}

/**
 * 更新标的状态
 */
async function updateSymbolStates() {
    if (!stateMachineRunning) return;
    
    try {
        const response = await fetch('/api/realtime/symbol-states');
        const result = await response.json();
        
        if (result.success && result.states) {
            const tbody = document.getElementById('symbolStateBody');
            
            result.states.forEach(s => {
                const row = tbody.querySelector(`tr[data-symbol="${s.symbol}"]`);
                if (row) {
                    const stateColor = STATE_COLORS[s.state] || 'secondary';
                    const stateName = STATE_NAMES[s.state] || s.state || '未知';
                    const changeClass = (s.change_pct || 0) >= 0 ? 'text-danger' : 'text-success';
                    
                    row.children[1].innerHTML = `<span class="badge bg-${stateColor}">${stateName}</span>`;
                    row.children[2].textContent = (s.score || 0).toFixed(1);
                    row.children[3].textContent = (s.price || 0).toFixed(2);
                    row.children[4].className = changeClass;
                    row.children[4].textContent = ((s.change_pct || 0)).toFixed(2) + '%';
                }
            });
            
            // 更新状态统计
            updateStateStats(result.states);
            
            // 更新信号计数
            const pumpCount = result.states.filter(s => s.state === 'PUMP' || s.state === '起爆').length;
            const sellCount = result.states.filter(s => s.state === 'SELL' || s.state === '卖出').length;
            document.getElementById('smBuySignalCount').textContent = `起爆:${pumpCount}`;
            document.getElementById('smSellSignalCount').textContent = `卖出:${sellCount}`;
        }
    } catch (error) {
        console.error('更新标的状态失败:', error);
    }
}

/**
 * 更新状态统计
 */
function updateStateStats(symbols) {
    const counts = {
        'WATCH': 0, 'ALERT': 0, 'PUMP': 0, 'HOLD': 0, 'SLOW': 0, 'SELL': 0,
        '观望': 0, '预警': 0, '起爆': 0, '持仓': 0, '减速': 0, '卖出': 0
    };
    
    symbols.forEach(s => {
        if (s.state in counts) {
            counts[s.state]++;
        }
    });
    
    document.getElementById('stateWatchCount').textContent = counts['WATCH'] + counts['观望'];
    document.getElementById('stateAlertCount').textContent = counts['ALERT'] + counts['预警'];
    document.getElementById('statePumpCount').textContent = counts['PUMP'] + counts['起爆'];
    document.getElementById('stateHoldCount').textContent = counts['HOLD'] + counts['持仓'];
    document.getElementById('stateSlowCount').textContent = counts['SLOW'] + counts['减速'];
    document.getElementById('stateSellCount').textContent = counts['SELL'] + counts['卖出'];
}

/**
 * 启动状态机监控
 */
async function startStateMachineMonitor() {
    try {
        const response = await fetch('/api/realtime/state-machine/start', { method: 'POST' });
        const result = await response.json();
        
        if (result.success) {
            stateMachineRunning = true;
            document.getElementById('stateMachineEngineBadge').className = 'badge bg-success';
            document.getElementById('stateMachineEngineBadge').textContent = '运行中';
            document.getElementById('stateMachineEngineStatus').textContent = '正在监控...';
            document.getElementById('stateMachineIndicator')?.classList.add('active');
            document.getElementById('stateMachineStatus').textContent = '运行中';
            document.getElementById('stateMachineToggle').checked = true;
            
            showToast('状态机监控已启动', 'success');
            
            // 立即刷新一次
            loadTodaySymbols();
        } else {
            alert('启动失败: ' + result.message);
        }
    } catch (error) {
        console.error('启动状态机失败:', error);
        alert('启动失败');
    }
}

/**
 * 停止状态机监控
 */
async function stopStateMachineMonitor() {
    try {
        const response = await fetch('/api/realtime/state-machine/stop', { method: 'POST' });
        const result = await response.json();
        
        if (result.success) {
            stateMachineRunning = false;
            document.getElementById('stateMachineEngineBadge').className = 'badge bg-secondary';
            document.getElementById('stateMachineEngineBadge').textContent = '已停止';
            document.getElementById('stateMachineEngineStatus').textContent = '已停止';
            document.getElementById('stateMachineIndicator')?.classList.remove('active');
            document.getElementById('stateMachineStatus').textContent = '已停止';
            document.getElementById('stateMachineToggle').checked = false;
            
            showToast('状态机监控已停止', 'info');
        }
    } catch (error) {
        console.error('停止状态机失败:', error);
    }
}

/**
 * 切换状态机
 */
function toggleStateMachine(e) {
    if (e.target.checked) {
        startStateMachineMonitor();
    } else {
        stopStateMachineMonitor();
    }
}

/**
 * 显示标的详情
 */
function showSymbolDetail(symbol) {
    // TODO: 显示标的的状态机详情
    alert(`查看 ${symbol} 详情 - 功能开发中`);
}

/**
 * 显示提示
 */
function showToast(message, type = 'info') {
    // 使用简单的alert，可以替换成更好的toast组件
    console.log(`[${type}] ${message}`);
    
    // 如果页面有toast组件
    if (typeof bootstrap !== 'undefined') {
        const toastContainer = document.getElementById('toastContainer');
        if (toastContainer) {
            const toastHtml = `
                <div class="toast" role="alert">
                    <div class="toast-header bg-${type === 'success' ? 'success' : (type === 'error' ? 'danger' : 'info')} text-white">
                        <strong class="me-auto">系统消息</strong>
                        <button type="button" class="btn-close" data-bs-dismiss="toast"></button>
                    </div>
                    <div class="toast-body">${message}</div>
                </div>
            `;
            toastContainer.insertAdjacentHTML('beforeend', toastHtml);
            const toastEl = toastContainer.lastElementChild;
            const toast = new bootstrap.Toast(toastEl);
            toast.show();
        }
    }
}

