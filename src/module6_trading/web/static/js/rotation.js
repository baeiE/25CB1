/**
 * 轮动交易功能模块
 * 多标的全仓轮动策略
 */

// 全局状态
let rotationStatus = {
    mode: 'idle',
    isRunning: false,
    position: null,
    cash: 100000,
    rotationCount: 0
};

// 初始化
document.addEventListener('DOMContentLoaded', function() {
    // 加载可用日期
    loadRotationAvailableDates();
    
    // 加载状态机参数日期
    loadStateMachineDates();
    
    // 加载回测报告
    loadRotationReport();
    
    // 绑定事件
    document.getElementById('runRotationBacktestBtn')?.addEventListener('click', runRotationBacktest);
    document.getElementById('runRotationBacktestAllBtn')?.addEventListener('click', runRotationBacktestAll);
    document.getElementById('startRotationRealtimeBtn')?.addEventListener('click', startRotationRealtime);
    document.getElementById('stopRotationRealtimeBtn')?.addEventListener('click', stopRotationRealtime);
    document.getElementById('refreshRotationReportBtn')?.addEventListener('click', loadRotationReport);
    
    // 状态机日期选择事件
    document.getElementById('stateMachineDateSelect')?.addEventListener('change', switchStateMachineDate);
    document.getElementById('refreshStateMachineDates')?.addEventListener('click', loadStateMachineDates);
    
    // 定期刷新状态
    setInterval(updateRotationStatus, 3000);
});

/**
 * 加载可用的状态机参数日期
 */
async function loadStateMachineDates() {
    try {
        const response = await fetch('/api/state-machine/available-dates');
        const result = await response.json();
        
        const select = document.getElementById('stateMachineDateSelect');
        if (!select) return;
        
        select.innerHTML = '<option value="">请选择状态机参数日期</option>';
        
        if (result.success && result.dates && result.dates.length > 0) {
            result.dates.forEach(item => {
                const option = document.createElement('option');
                option.value = item.date;
                const returnPct = (item.total_return || 0).toFixed(2);
                const winRate = ((item.win_rate || 0) * 100).toFixed(1);
                option.textContent = `${item.date} | 收益:${returnPct}% | 胜率:${winRate}%`;
                select.appendChild(option);
            });
            
            // 加载当前使用的日期
            loadCurrentStateMachineDate();
        } else {
            select.innerHTML = '<option value="">暂无优化参数，请先运行全量优化</option>';
        }
    } catch (error) {
        console.error('加载状态机日期失败:', error);
    }
}

/**
 * 加载当前使用的状态机参数日期
 */
async function loadCurrentStateMachineDate() {
    try {
        const response = await fetch('/api/state-machine/current');
        const result = await response.json();
        
        if (result.success && result.current_date) {
            const select = document.getElementById('stateMachineDateSelect');
            if (select) {
                select.value = result.current_date;
            }
            
            // 更新信息显示
            const info = document.getElementById('stateMachineInfo');
            if (info && result.params_summary) {
                const s = result.params_summary;
                info.innerHTML = `<span class="badge bg-success me-2">已加载</span>` +
                    `得分: ${(s.score || 0).toFixed(1)} | ` +
                    `收益: ${(s.total_return || 0).toFixed(2)}% | ` +
                    `胜率: ${((s.win_rate || 0) * 100).toFixed(1)}%`;
            }
        }
    } catch (error) {
        console.error('获取当前状态机日期失败:', error);
    }
}

/**
 * 切换状态机参数日期
 */
async function switchStateMachineDate() {
    const select = document.getElementById('stateMachineDateSelect');
    const date = select.value;
    
    if (!date) {
        document.getElementById('stateMachineInfo').innerHTML = '<span class="text-muted">未选择</span>';
        return;
    }
    
    const info = document.getElementById('stateMachineInfo');
    info.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 切换中...';
    
    try {
        const response = await fetch('/api/state-machine/current', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ date: date })
        });
        
        const result = await response.json();
        
        if (result.success) {
            const s = result.params_summary;
            info.innerHTML = `<span class="badge bg-success me-2">已切换到 ${date}</span>` +
                `得分: ${(s.score || 0).toFixed(1)} | ` +
                `收益: ${(s.total_return || 0).toFixed(2)}% | ` +
                `胜率: ${((s.win_rate || 0) * 100).toFixed(1)}%`;
            
            showToast(`已切换到 ${date} 的状态机参数`, 'success');
        } else {
            info.innerHTML = `<span class="badge bg-danger">切换失败</span> ${result.message}`;
        }
    } catch (error) {
        console.error('切换状态机参数失败:', error);
        info.innerHTML = '<span class="badge bg-danger">切换失败</span>';
    }
}

/**
 * 加载可用日期列表
 */
async function loadRotationAvailableDates() {
    try {
        const response = await fetch('/api/rotation/available-dates');
        const result = await response.json();
        
        const select = document.getElementById('rotationBacktestDate');
        if (!select) return;
        
        select.innerHTML = '<option value="">请选择日期</option>';
        
        if (result.success && result.dates) {
            result.dates.forEach(item => {
                const option = document.createElement('option');
                option.value = item.date;
                option.textContent = `${item.date} (${item.symbol_count}个标的)`;
                select.appendChild(option);
            });
        }
    } catch (error) {
        console.error('加载可用日期失败:', error);
    }
}

/**
 * 执行单日轮动回测
 */
async function runRotationBacktest() {
    const date = document.getElementById('rotationBacktestDate').value;
    const maxSymbols = document.getElementById('rotationMaxSymbols').value;
    
    if (!date) {
        alert('请选择日期');
        return;
    }
    
    const btn = document.getElementById('runRotationBacktestBtn');
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 回测中...';
    
    try {
        const response = await fetch('/api/rotation/backtest', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                date: date,
                max_symbols: parseInt(maxSymbols)
            })
        });
        
        const result = await response.json();
        
        if (result.success) {
            showToast('回测任务已启动', 'success');
            // 开始轮询状态
            pollRotationStatus();
        } else {
            alert('启动回测失败: ' + result.message);
        }
    } catch (error) {
        console.error('回测请求失败:', error);
        alert('回测请求失败');
    } finally {
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-play"></i> 回测';
    }
}

/**
 * 回测所有日期
 */
async function runRotationBacktestAll() {
    if (!confirm('确定要回测所有可用日期吗？这可能需要较长时间。')) {
        return;
    }
    
    const btn = document.getElementById('runRotationBacktestAllBtn');
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 回测中...';
    
    try {
        const response = await fetch('/api/rotation/backtest-all', {
            method: 'POST'
        });
        
        const result = await response.json();
        
        if (result.success) {
            showToast('全日期回测任务已启动', 'success');
            pollRotationStatus();
        } else {
            alert('启动回测失败: ' + result.message);
        }
    } catch (error) {
        console.error('回测请求失败:', error);
        alert('回测请求失败');
    } finally {
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-calendar-alt"></i> 回测所有日期';
    }
}

/**
 * 启动实时轮动模拟
 */
async function startRotationRealtime() {
    const startBtn = document.getElementById('startRotationRealtimeBtn');
    const stopBtn = document.getElementById('stopRotationRealtimeBtn');
    
    startBtn.disabled = true;
    startBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 启动中...';
    
    try {
        const response = await fetch('/api/rotation/realtime/start', {
            method: 'POST'
        });
        
        const result = await response.json();
        
        if (result.success) {
            showToast('实时轮动模拟已启动', 'success');
            stopBtn.disabled = false;
            startBtn.innerHTML = '<i class="fas fa-play"></i> 启动模拟';
            updateRotationStatus();
        } else {
            alert('启动失败: ' + result.message);
            startBtn.disabled = false;
            startBtn.innerHTML = '<i class="fas fa-play"></i> 启动模拟';
        }
    } catch (error) {
        console.error('启动实时轮动失败:', error);
        alert('启动失败');
        startBtn.disabled = false;
        startBtn.innerHTML = '<i class="fas fa-play"></i> 启动模拟';
    }
}

/**
 * 停止实时轮动模拟
 */
async function stopRotationRealtime() {
    const startBtn = document.getElementById('startRotationRealtimeBtn');
    const stopBtn = document.getElementById('stopRotationRealtimeBtn');
    
    try {
        const response = await fetch('/api/rotation/realtime/stop', {
            method: 'POST'
        });
        
        const result = await response.json();
        
        if (result.success) {
            showToast('实时轮动模拟已停止', 'info');
            startBtn.disabled = false;
            stopBtn.disabled = true;
            updateRotationStatus();
        } else {
            alert('停止失败: ' + result.message);
        }
    } catch (error) {
        console.error('停止实时轮动失败:', error);
        alert('停止失败');
    }
}

/**
 * 更新轮动状态显示
 */
async function updateRotationStatus() {
    try {
        const response = await fetch('/api/rotation/status');
        const result = await response.json();
        
        if (result.success) {
            const data = result.data;
            
            // 更新模式
            const modeEl = document.getElementById('rotationMode');
            if (modeEl) {
                let modeText = '空闲';
                let modeClass = 'bg-secondary';
                
                if (data.mode === 'realtime' || data.global_mode === 'realtime') {
                    modeText = '实时交易';
                    modeClass = 'bg-success';
                } else if (data.mode === 'backtest' || data.global_mode === 'backtest') {
                    modeText = '回测中';
                    modeClass = 'bg-primary';
                }
                
                modeEl.innerHTML = `<span class="badge ${modeClass}">${modeText}</span>`;
            }
            
            // 更新持仓
            const posEl = document.getElementById('rotationPosition');
            if (posEl) {
                if (data.position) {
                    posEl.textContent = data.position.symbol || '无';
                    posEl.className = 'h4 text-success';
                } else {
                    posEl.textContent = '无';
                    posEl.className = 'h4';
                }
            }
            
            // 更新资金
            const cashEl = document.getElementById('rotationCash');
            if (cashEl) {
                const cash = data.cash || 100000;
                cashEl.textContent = '¥' + cash.toLocaleString('zh-CN', {minimumFractionDigits: 2});
            }
            
            // 更新轮动次数
            const countEl = document.getElementById('rotationCount');
            if (countEl) {
                countEl.textContent = data.rotation_count || data.trades_count || 0;
            }
            
            // 更新按钮状态
            const startBtn = document.getElementById('startRotationRealtimeBtn');
            const stopBtn = document.getElementById('stopRotationRealtimeBtn');
            
            if (data.global_is_running && data.global_mode === 'realtime') {
                if (startBtn) startBtn.disabled = true;
                if (stopBtn) stopBtn.disabled = false;
            } else {
                if (startBtn) startBtn.disabled = false;
                if (stopBtn) stopBtn.disabled = true;
            }
        }
    } catch (error) {
        console.error('更新轮动状态失败:', error);
    }
}

/**
 * 轮询状态
 */
let pollInterval = null;

function pollRotationStatus() {
    if (pollInterval) {
        clearInterval(pollInterval);
    }
    
    pollInterval = setInterval(async () => {
        await updateRotationStatus();
        
        // 检查是否完成
        const response = await fetch('/api/rotation/status');
        const result = await response.json();
        
        if (result.success && !result.data.global_is_running) {
            clearInterval(pollInterval);
            pollInterval = null;
            
            // 刷新报告
            loadRotationReport();
            loadRotationTrades();
            
            showToast('回测完成', 'success');
        }
    }, 2000);
}

/**
 * 加载回测报告
 */
async function loadRotationReport() {
    try {
        const response = await fetch('/api/rotation/report');
        const result = await response.json();
        
        const tbody = document.getElementById('rotationReportBody');
        if (!tbody) return;
        
        if (result.success && result.data && result.data.length > 0) {
            tbody.innerHTML = result.data.map(row => `
                <tr>
                    <td>${row['日期'] || ''}</td>
                    <td>${row['标的数'] || ''}</td>
                    <td>${row['交易数'] || ''}</td>
                    <td>${row['轮动次数'] || ''}</td>
                    <td>${row['胜率%'] || '0'}%</td>
                    <td class="${parseFloat(row['收益率%']) >= 0 ? 'text-success' : 'text-danger'}">
                        ${row['收益率%'] || '0'}%
                    </td>
                    <td>¥${parseFloat(row['最终资金'] || 100000).toLocaleString('zh-CN', {minimumFractionDigits: 2})}</td>
                    <td class="text-success">${row['单笔最大盈利%'] || '0'}%</td>
                    <td class="text-danger">${row['单笔最大亏损%'] || '0'}%</td>
                </tr>
            `).join('');
        } else {
            tbody.innerHTML = '<tr><td colspan="9" class="text-center text-muted">暂无数据</td></tr>';
        }
    } catch (error) {
        console.error('加载回测报告失败:', error);
    }
}

/**
 * 加载交易记录
 */
async function loadRotationTrades() {
    try {
        const response = await fetch('/api/rotation/trades');
        const result = await response.json();
        
        const tbody = document.getElementById('rotationTradesBody');
        if (!tbody) return;
        
        if (result.success && result.trades && result.trades.length > 0) {
            tbody.innerHTML = result.trades.map(trade => `
                <tr>
                    <td>${trade.rotation || ''}</td>
                    <td><strong>${trade.symbol}</strong></td>
                    <td>${formatTime(trade.buy_time)}</td>
                    <td>¥${parseFloat(trade.buy_price).toFixed(2)}</td>
                    <td>${formatTime(trade.sell_time)}</td>
                    <td>¥${parseFloat(trade.sell_price).toFixed(2)}</td>
                    <td class="${trade.is_win ? 'text-success' : 'text-danger'}">
                        ${parseFloat(trade.return_pct).toFixed(2)}%
                    </td>
                    <td><span class="badge bg-secondary">${trade.reason || '-'}</span></td>
                </tr>
            `).join('');
        } else {
            tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted">暂无交易</td></tr>';
        }
    } catch (error) {
        console.error('加载交易记录失败:', error);
    }
}

/**
 * 格式化时间
 */
function formatTime(timeStr) {
    if (!timeStr) return '-';
    try {
        const date = new Date(timeStr);
        return date.toLocaleTimeString('zh-CN', {hour: '2-digit', minute: '2-digit', second: '2-digit'});
    } catch {
        return timeStr;
    }
}

/**
 * 显示Toast提示
 */
function showToast(message, type = 'info') {
    // 简单实现，可以替换为更好的Toast库
    console.log(`[${type}] ${message}`);
    
    // 创建临时提示
    const toast = document.createElement('div');
    toast.className = `alert alert-${type === 'success' ? 'success' : type === 'error' ? 'danger' : 'info'} position-fixed`;
    toast.style.cssText = 'top: 70px; right: 20px; z-index: 9999; min-width: 200px;';
    toast.innerHTML = `<i class="fas fa-${type === 'success' ? 'check-circle' : 'info-circle'}"></i> ${message}`;
    document.body.appendChild(toast);
    
    setTimeout(() => {
        toast.remove();
    }, 3000);
}

