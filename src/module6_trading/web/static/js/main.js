// Module6 模拟交易系统 - 前端逻辑

// 全局状态
let isMonitoring = false;
let isAutoTrading = false;
let refreshInterval = null;
const REFRESH_INTERVAL_MS = 5000; // 5秒刷新一次

// 页面加载完成后初始化
document.addEventListener('DOMContentLoaded', function() {
    console.log('Module6 交易系统初始化...');
    
    // 初始化事件监听器
    initEventListeners();
    
    // 加载初始数据
    loadStatus();
    loadSignals();
    loadPositions();
    loadAutoTradingStatus();
    loadModule8Status();  // 加载 Module8 状态
    
    // 启动自动刷新
    startAutoRefresh();
    startModule8StatusRefresh();  // 启动 Module8 状态刷新
});

// 初始化事件监听器
function initEventListeners() {
    // 监控开关
    document.getElementById('monitorToggle').addEventListener('change', function(e) {
        toggleMonitoring(e.target.checked);
    });
    
    // 自动交易开关
    document.getElementById('autoTradingToggle').addEventListener('change', function(e) {
        toggleAutoTrading(e.target.checked);
    });
    
    // 手动刷新按钮
    document.getElementById('refreshBtn').addEventListener('click', function() {
        loadSignals();
        loadPositions();
    });
    
    // Module8 打分控制按钮
    const startScoringBtn = document.getElementById('startScoringBtn');
    const stopScoringBtn = document.getElementById('stopScoringBtn');
    
    if (startScoringBtn) {
        startScoringBtn.addEventListener('click', handleStartScoring);
    }
    
    if (stopScoringBtn) {
        stopScoringBtn.addEventListener('click', handleStopScoring);
    }
}

// 启动/停止监控
function toggleMonitoring(enable) {
    const url = enable ? '/api/start' : '/api/stop';
    
    fetch(url, { method: 'POST' })
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                isMonitoring = enable;
                updateMonitoringUI(enable);
                showNotification(data.message, 'success');
            } else {
                showNotification(data.message, 'error');
                document.getElementById('monitorToggle').checked = !enable;
            }
        })
        .catch(err => {
            console.error('切换监控状态失败:', err);
            showNotification('操作失败', 'error');
            document.getElementById('monitorToggle').checked = !enable;
        });
}

// 切换自动交易
function toggleAutoTrading(enable) {
    fetch('/api/auto_trading/toggle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: enable })
    })
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                isAutoTrading = data.auto_trading_enabled;
                updateAutoTradingUI(isAutoTrading);
                showNotification(
                    isAutoTrading ? '自动交易已启用' : '自动交易已停用',
                    'success'
                );
            } else {
                showNotification(data.message, 'error');
                document.getElementById('autoTradingToggle').checked = !enable;
            }
        })
        .catch(err => {
            console.error('切换自动交易失败:', err);
            showNotification('操作失败', 'error');
            document.getElementById('autoTradingToggle').checked = !enable;
        });
}

// 加载系统状态
function loadStatus() {
    fetch('/api/status')
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                const status = data.data;
                
                // 更新监控状态
                isMonitoring = status.monitoring;
                document.getElementById('monitorToggle').checked = isMonitoring;
                updateMonitoringUI(isMonitoring);
                
                // 更新资金统计
                document.getElementById('totalCapital').textContent = 
                    `¥${formatNumber(status.capital)}`;
                document.getElementById('positionsCount').textContent = 
                    status.positions_count;
                document.getElementById('todayTrades').textContent = 
                    status.today_trades;
            }
        })
        .catch(err => console.error('加载状态失败:', err));
}

// 加载自动交易状态
function loadAutoTradingStatus() {
    fetch('/api/auto_trading/status')
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                isAutoTrading = data.auto_trading_enabled;
                document.getElementById('autoTradingToggle').checked = isAutoTrading;
                updateAutoTradingUI(isAutoTrading);
            }
        })
        .catch(err => console.error('加载自动交易状态失败:', err));
}

// 加载信号列表
function loadSignals() {
    const container = document.getElementById('signalsContainer');
    container.innerHTML = '<div class="loading-spinner"></div>';
    
    fetch('/api/signals')
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                const heldSymbols = data.held_symbols || [];
                displaySignals(data.data, data.source || 'local', heldSymbols);
                updateLastUpdateTime();
            } else {
                container.innerHTML = `
                    <div class="empty-state">
                        <i class="fas fa-exclamation-circle"></i>
                        <p>${data.message || '加载信号失败'}</p>
                    </div>
                `;
            }
        })
        .catch(err => {
            console.error('加载信号失败:', err);
            container.innerHTML = `
                <div class="empty-state">
                    <i class="fas fa-exclamation-circle"></i>
                    <p>无法连接到服务器</p>
                </div>
            `;
        });
}

// 显示信号列表（显示所有标的及其信号状态）
function displaySignals(signals, source, heldSymbols = []) {
    const container = document.getElementById('signalsContainer');
    
    // 更新信号源标签
    const sourceBadge = document.getElementById('signalSourceBadge');
    if (source === 'module8') {
        sourceBadge.textContent = 'Module8';
        sourceBadge.className = 'signal-source-badge module8';
    } else {
        sourceBadge.textContent = '本地';
        sourceBadge.className = 'signal-source-badge local';
    }
    
    if (!signals || signals.length === 0) {
        // 只有真正无标的时才显示空状态
        container.innerHTML = `
            <div class="empty-state">
                <i class="fas fa-exclamation-circle"></i>
                <h5>未获取到订阅标的</h5>
                <p class="text-muted">请检查 Module 1 订阅管理器</p>
                <div class="mt-3">
                    <button class="btn btn-outline-primary" onclick="loadSignals()">
                        <i class="fas fa-sync"></i> 刷新
                    </button>
                </div>
            </div>
        `;
        return;
    }
    
    // 显示所有标的（包括无信号的）
    const cards = signals
        .map(signal => createSignalCard(signal, source, heldSymbols, true))  // showAll=true
        .join('');
    
    container.innerHTML = cards;
    
    // 绑定交易按钮事件
    container.querySelectorAll('.btn-trade').forEach(btn => {
        btn.addEventListener('click', function(e) {
            e.stopPropagation();
            const symbol = this.dataset.symbol;
            const signalType = this.dataset.type;
            const score = parseFloat(this.dataset.score);
            const confidence = parseFloat(this.dataset.confidence);
            const price = parseFloat(this.dataset.price);
            
            executeTrade(symbol, signalType, score, confidence, price);
        });
    });
}

// 创建信号卡片HTML
function createSignalCard(signal, source, heldSymbols = [], showAll = false) {
    let signalType, confidence, score, symbol, price, timestamp, isHeld, hasSignal, filtered;
    
    // 根据来源解析数据
    if (source === 'module8') {
        signalType = signal.signal_type;
        confidence = signal.confidence || 0;
        score = signal.composite_score || 0;
        symbol = signal.symbol;
        price = signal.current_price;
        timestamp = signal.timestamp;
        isHeld = signal.is_held || false;
        hasSignal = signal.has_signal !== false;  // 默认true
        filtered = signal.filtered || false;
    } else {
        signalType = signal.signal === 'buy' ? 'BUY' : signal.signal === 'sell' ? 'SELL' : 'HOLD';
        confidence = signal.strength || 0;
        score = (confidence * 100);  // 转换为0-100
        symbol = signal.symbol;
        price = signal.price;
        timestamp = signal.timestamp;
        isHeld = signal.is_held || false;
        hasSignal = signal.has_signal !== false;
        filtered = false;
    }
    
    // 确定显示状态
    let displayStatus = signalType;
    let statusClass = signalType ? signalType.toLowerCase() : 'hold';
    let statusText = signalType;
    
    // 如果显示所有标的
    if (showAll) {
        // 无信号或HOLD状态
        if (!hasSignal || signalType === 'HOLD') {
            displayStatus = 'HOLD';
            statusClass = 'hold';
            statusText = '无信号';
        } else if (filtered) {
            // 有信号但被过滤
            displayStatus = signalType;
            statusClass = 'filtered';
            statusText = `${signalType}(已过滤)`;
        } else {
            // 正常信号
            displayStatus = signalType;
            statusClass = signalType.toLowerCase();
            statusText = signalType;
        }
    } else {
        // 旧逻辑：只显示BUY和SELL
        if (signalType === 'HOLD') {
            return '';
        }
        
        // 如果是BUY信号且已持有，跳过不显示
        if (signalType === 'BUY' && isHeld) {
            return '';
        }
        
        // 如果是SELL信号但未持有，跳过不显示
        if (signalType === 'SELL' && !isHeld) {
            return '';
        }
        
        statusClass = signalType.toLowerCase();
        statusText = signalType;
    }
    
    const scoreClass = score >= 80 ? 'score-high' : score >= 60 ? 'score-med' : 'score-low';
    
    return `
        <div class="signal-card ${statusClass}">
            <div class="signal-header">
                <span class="signal-symbol">${symbol}</span>
                <span class="signal-type-badge ${statusClass}">${statusText}</span>
                ${isHeld ? '<span class="badge bg-info ms-2">已持有</span>' : ''}
                ${filtered ? '<span class="badge bg-warning text-dark ms-2">已过滤</span>' : ''}
            </div>
            
            <div class="signal-metrics">
                <div class="metric-item">
                    <span class="metric-label">综合得分</span>
                    <span class="metric-value ${hasSignal ? scoreClass : 'text-muted'}">
                        ${hasSignal ? score.toFixed(1) : '--'}
                    </span>
                </div>
                <div class="metric-item">
                    <span class="metric-label">置信度</span>
                    <span class="metric-value ${hasSignal ? '' : 'text-muted'}">
                        ${hasSignal ? (confidence * 100).toFixed(1) + '%' : '--'}
                    </span>
                </div>
                <div class="metric-item">
                    <span class="metric-label">价格</span>
                    <span class="metric-value">¥${price ? price.toFixed(2) : '-'}</span>
                </div>
            </div>
            
            <div class="signal-actions">
                ${hasSignal && !filtered && signalType === 'BUY' && !isHeld ? 
                    `<button class="btn-trade buy" 
                            data-symbol="${symbol}"
                            data-type="${signalType}"
                            data-score="${score}"
                            data-confidence="${confidence}"
                            data-price="${price || 0}">
                        <i class="fas fa-arrow-up"></i> 执行买入
                    </button>` : 
                  hasSignal && !filtered && signalType === 'SELL' && isHeld ? 
                    `<button class="btn-trade sell" 
                            data-symbol="${symbol}"
                            data-type="${signalType}"
                            data-score="${score}"
                            data-confidence="${confidence}"
                            data-price="${price || 0}">
                        <i class="fas fa-arrow-down"></i> 执行卖出
                    </button>` :
                    `<button class="btn-trade disabled" disabled>
                        暂无操作
                    </button>`
                }
            </div>
            
            <div class="signal-timestamp">
                ${formatTimestamp(timestamp)}
            </div>
        </div>
    `;
}

// 执行交易
function executeTrade(symbol, signalType, score, confidence, price) {
    if (!confirm(`确认${signalType === 'BUY' ? '买入' : '卖出'} ${symbol}？\n价格: ¥${price}\n得分: ${score.toFixed(1)}`)) {
        return;
    }
    
    const btn = event.target.closest('.btn-trade');
    const originalText = btn.innerHTML;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 执行中...';
    btn.disabled = true;
    
    fetch('/api/execute_signal', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            symbol: symbol,
            signal_type: signalType,
            score: score,
            confidence: confidence,
            price: price
        })
    })
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                showNotification(`${signalType} ${symbol} 成功`, 'success');
                loadPositions();  // 重新加载持仓
                loadStatus();     // 更新统计
            } else {
                showNotification(data.message || '交易失败', 'error');
            }
        })
        .catch(err => {
            console.error('执行交易失败:', err);
            showNotification('交易执行失败', 'error');
        })
        .finally(() => {
            btn.innerHTML = originalText;
            btn.disabled = false;
        });
}

// 加载持仓列表
function loadPositions() {
    fetch('/api/positions')
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                displayPositions(data.data);
                
                // 保存持仓标的列表到全局变量（用于信号过滤）
                window.currentHeldSymbols = data.data.map(pos => pos.symbol);
                
                // 重新加载信号以更新过滤
                if (window.currentHeldSymbols.length > 0) {
                    loadSignals();
                }
            }
        })
        .catch(err => console.error('加载持仓失败:', err));
}

// 显示持仓列表
function displayPositions(positions) {
    const container = document.getElementById('positionsContainer');
    
    if (!positions || positions.length === 0) {
        container.innerHTML = '<p class="text-muted text-center">暂无持仓</p>';
        return;
    }
    
    let totalPnl = 0;
    
    container.innerHTML = positions.map(pos => {
        const pnl = pos.unrealized_pnl || 0;
        const pnlClass = pnl >= 0 ? 'profit' : 'loss';
        totalPnl += pnl;
        
        return `
            <div class="position-item">
                <div class="position-symbol">${pos.symbol}</div>
                <div class="position-details">
                    <div class="position-detail-item">
                        <span class="position-detail-label">持仓:</span>
                        <span>${pos.quantity}</span>
                    </div>
                    <div class="position-detail-item">
                        <span class="position-detail-label">成本:</span>
                        <span>¥${pos.avg_price.toFixed(2)}</span>
                    </div>
                    <div class="position-detail-item">
                        <span class="position-detail-label">现价:</span>
                        <span>¥${(pos.current_price || pos.avg_price).toFixed(2)}</span>
                    </div>
                    <div class="position-detail-item">
                        <span class="position-detail-label">盈亏:</span>
                        <span class="position-pnl ${pnlClass}">
                            ${pnl >= 0 ? '+' : ''}¥${pnl.toFixed(2)}
                        </span>
                    </div>
                </div>
            </div>
        `;
    }).join('');
    
    // 更新总盈亏
    const pnlElement = document.getElementById('totalPnl');
    const pnlClass = totalPnl >= 0 ? 'profit' : 'loss';
    pnlElement.className = `stat-value ${pnlClass}`;
    pnlElement.textContent = `${totalPnl >= 0 ? '+' : ''}¥${totalPnl.toFixed(2)}`;
}

// 更新监控UI
function updateMonitoringUI(active) {
    const indicator = document.getElementById('monitoringIndicator');
    const status = document.getElementById('monitoringStatus');
    
    if (active) {
        indicator.className = 'status-indicator active';
        status.textContent = '运行中';
    } else {
        indicator.className = 'status-indicator inactive';
        status.textContent = '未启动';
    }
}

// 更新自动交易UI
function updateAutoTradingUI(active) {
    const indicator = document.getElementById('autoTradingIndicator');
    const status = document.getElementById('autoTradingStatus');
    
    if (active) {
        indicator.className = 'status-indicator active';
        status.textContent = '已启用';
    } else {
        indicator.className = 'status-indicator inactive';
        status.textContent = '已停用';
    }
}

// 启动自动刷新
function startAutoRefresh() {
    if (refreshInterval) {
        clearInterval(refreshInterval);
    }
    
    refreshInterval = setInterval(() => {
        loadSignals();
        loadPositions();
        loadStatus();
    }, REFRESH_INTERVAL_MS);
}

// 更新最后更新时间
function updateLastUpdateTime() {
    const now = new Date();
    const timeStr = now.toLocaleTimeString('zh-CN');
    document.getElementById('lastUpdateTime').textContent = `最后更新: ${timeStr}`;
}

// 格式化数字
function formatNumber(num) {
    if (!num) return '0';
    return num.toLocaleString('zh-CN', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
}

// 格式化时间戳
function formatTimestamp(timestamp) {
    if (!timestamp) return '-';
    const date = new Date(timestamp);
    const now = new Date();
    const diff = (now - date) / 1000; // 秒
    
    if (diff < 60) {
        return `${Math.floor(diff)}秒前`;
    } else if (diff < 3600) {
        return `${Math.floor(diff / 60)}分钟前`;
    } else {
        return date.toLocaleTimeString('zh-CN');
    }
}

// 显示通知
function showNotification(message, type = 'info') {
    // 简单的提示实现，可以用更好的UI库替换
    const bgColor = {
        'success': '#28a745',
        'error': '#dc3545',
        'info': '#17a2b8',
        'warning': '#ffc107'
    }[type] || '#17a2b8';
    
    const notification = document.createElement('div');
    notification.style.cssText = `
        position: fixed;
        top: 70px;
        right: 20px;
        background: ${bgColor};
        color: white;
        padding: 15px 20px;
        border-radius: 6px;
        box-shadow: 0 4px 12px rgba(0,0,0,0.2);
        z-index: 9999;
        animation: slideIn 0.3s ease-out;
    `;
    notification.textContent = message;
    
    document.body.appendChild(notification);
    
    setTimeout(() => {
        notification.style.animation = 'slideOut 0.3s ease-out';
        setTimeout(() => {
            document.body.removeChild(notification);
        }, 300);
    }, 3000);
}

// ========== Module8 打分状态监控（新增） ==========

let module8StatusInterval = null;
const MODULE8_STATUS_REFRESH_MS = 10000; // 10秒刷新一次

// 加载 Module8 状态
function loadModule8Status() {
    fetch('/api/module8/scoring_status')
        .then(res => res.json())
        .then(data => {
            updateModule8StatusUI(data);
        })
        .catch(err => {
            console.error('加载 Module8 状态失败:', err);
            updateModule8StatusUI({
                success: false,
                module8_connected: false,
                scoring_active: false,
                message: '获取状态失败'
            });
        });
}

// 更新 Module8 状态 UI
function updateModule8StatusUI(data) {
    const connectionIndicator = document.getElementById('module8ConnectionIndicator');
    const connectionBadge = document.getElementById('module8ConnectionBadge');
    const connectionStatus = document.getElementById('module8ConnectionStatus');
    const scoringIndicator = document.getElementById('scoringStatusIndicator');
    const scoringBadge = document.getElementById('scoringStatusBadge');
    const scoringLastCheck = document.getElementById('scoringLastCheck');
    
    // 更新 Module8 连接状态
    if (data.module8_connected) {
        connectionIndicator.className = 'status-indicator active';
        connectionBadge.className = 'badge bg-success';
        connectionBadge.textContent = '已连接';
        connectionStatus.textContent = 'Module8 服务正常';
    } else {
        connectionIndicator.className = 'status-indicator inactive';
        connectionBadge.className = 'badge bg-danger';
        connectionBadge.textContent = '未连接';
        connectionStatus.textContent = data.message || 'Module8 连接失败';
    }
    
    // 更新打分系统状态
    if (data.scoring_active) {
        scoringIndicator.className = 'status-indicator active';
        scoringBadge.className = 'badge bg-success';
        scoringBadge.textContent = '运行中';
    } else {
        scoringIndicator.className = 'status-indicator inactive';
        scoringBadge.className = 'badge bg-secondary';
        scoringBadge.textContent = '已停止';
    }
    
    // 更新最后检查时间
    if (data.last_check_time) {
        const checkTime = new Date(data.last_check_time);
        scoringLastCheck.textContent = `最后检查: ${checkTime.toLocaleTimeString('zh-CN')}`;
    }
    
    // 显示错误信息
    if (data.last_error) {
        scoringLastCheck.textContent += ` - ${data.last_error}`;
        scoringLastCheck.style.color = '#dc3545';
    } else {
        scoringLastCheck.style.color = '#6c757d';
    }
}

// 启动打分
function handleStartScoring() {
    const btn = document.getElementById('startScoringBtn');
    const originalText = btn.innerHTML;
    
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 启动中...';
    
    fetch('/api/module8/start_scoring', {
        method: 'POST'
    })
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                showNotification('Module8 实时打分已启动', 'success');
                loadModule8Status();  // 刷新状态
            } else {
                showNotification('启动失败: ' + (data.message || '未知错误'), 'error');
            }
        })
        .catch(err => {
            console.error('启动打分失败:', err);
            showNotification('启动失败，请检查 Module8 是否运行', 'error');
        })
        .finally(() => {
            btn.disabled = false;
            btn.innerHTML = originalText;
        });
}

// 停止打分
function handleStopScoring() {
    if (!confirm('确认停止 Module8 实时打分？\n这将导致无法获取新的交易信号。')) {
        return;
    }
    
    const btn = document.getElementById('stopScoringBtn');
    const originalText = btn.innerHTML;
    
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 停止中...';
    
    fetch('/api/module8/stop_scoring', {
        method: 'POST'
    })
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                showNotification('Module8 实时打分已停止', 'warning');
                loadModule8Status();  // 刷新状态
            } else {
                showNotification('停止失败: ' + (data.message || '未知错误'), 'error');
            }
        })
        .catch(err => {
            console.error('停止打分失败:', err);
            showNotification('停止失败，请检查网络连接', 'error');
        })
        .finally(() => {
            btn.disabled = false;
            btn.innerHTML = originalText;
        });
}

// 启动 Module8 状态自动刷新
function startModule8StatusRefresh() {
    if (module8StatusInterval) {
        clearInterval(module8StatusInterval);
    }
    
    module8StatusInterval = setInterval(() => {
        loadModule8Status();
    }, MODULE8_STATUS_REFRESH_MS);
    
    console.log('Module8 状态自动刷新已启动');
}
