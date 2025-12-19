// 系统控制台 JavaScript

let isStarting = false;

// 页面加载时检查状态
document.addEventListener('DOMContentLoaded', function() {
    checkSystemStatus();
    // 每10秒检查一次状态
    setInterval(checkSystemStatus, 10000);
});

// 检查系统状态
async function checkSystemStatus() {
    try {
        const response = await fetch('/api/system/status');
        const data = await response.json();
        
        if (data.status === 'success') {
            updateStatusDisplay(data.system);
        }
    } catch (error) {
        console.error('检查状态失败:', error);
    }
}

// 更新状态显示
function updateStatusDisplay(system) {
    // 数据库
    setStatus('dbStatus', system.database.connected, 
              system.database.connected ? '已连接' : '未连接');
    
    // 模型
    setStatus('modelStatus', system.model.exists, 
              system.model.exists ? '已存在' : '需要训练');
    
    // 得分引擎
    setStatus('scoreEngineStatus', system.score_engine.running, 
              system.score_engine.running ? '运行中' : '未启动');
    
    // 信号数据
    const hasSignals = system.signals.count > 0;
    setStatus('signalStatus', hasSignals, 
              hasSignals ? `${system.signals.count} 个信号` : '暂无信号');
    
    // Module6
    setStatus('module6Status', system.module6.connected, 
              system.module6.connected ? '已连接' : '未连接');
}

// 设置状态
function setStatus(elementId, isOk, text) {
    const element = document.getElementById(elementId);
    element.textContent = text;
    
    // 移除所有状态类
    element.classList.remove('status-success', 'status-warning', 'status-danger', 'status-info');
    
    // 添加对应状态类
    if (isOk === true) {
        element.classList.add('status-success');
    } else if (isOk === false) {
        element.classList.add('status-warning');
    } else {
        element.classList.add('status-info');
    }
}

// 一键启动
async function oneClickStart() {
    if (isStarting) {
        return;
    }
    
    isStarting = true;
    const btn = document.getElementById('oneClickBtn');
    const progressContainer = document.getElementById('progressContainer');
    const logSection = document.getElementById('logSection');
    const quickLinks = document.getElementById('quickLinks');
    
    // 禁用按钮
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 启动中...';
    
    // 显示进度条
    progressContainer.style.display = 'block';
    
    // 清空日志
    logSection.innerHTML = '';
    quickLinks.style.display = 'none';
    
    try {
        const response = await fetch('/api/system/one-click-start', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            }
        });
        
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        addLog('→ 系统开始启动...', 'info');
        // 使用状态轮询方式追踪启动进度
        startPolling();
    } catch (error) {
        console.error('启动失败:', error);
        addLog(`✗ 启动失败: ${error.message}`, 'error');
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-redo"></i> 重新启动';
        isStarting = false;
    }
}

// 使用轮询方式（基于 /api/system/status）
function startPolling() {
    addLog('→ 使用轮询方式获取进度...', 'info');
    
    const pollInterval = setInterval(async () => {
        try {
            const response = await fetch('/api/system/status');
            const data = await response.json();
            
            if (data.status === 'success' && data.system) {
                updateStatusDisplay(data.system);
                const percent = estimateProgressPercent(data.system);
                updateProgress(percent, describeProgress(data.system));
                if (isSystemReady(data.system)) {
                    clearInterval(pollInterval);
                    onStartupComplete();
                }
            }
        } catch (error) {
            console.error('轮询失败:', error);
        }
    }, 2000);  // 每2秒轮询一次
}

// 更新进度
function updateProgress(percent, message) {
    const progressBar = document.getElementById('progressBar');
    const progressText = document.getElementById('progressText');
    
    progressBar.style.width = percent + '%';
    progressBar.textContent = Math.floor(percent) + '%';
    
    if (message) {
        progressText.textContent = message;
    }
}

// 估算进度
function estimateProgressPercent(system) {
    let p = 0;
    // 数据库连通 20%
    if (system.database && system.database.connected) p += 20;
    // 模型存在 20%，已加载再加10%
    if (system.model && system.model.exists) p += 20;
    if (system.model && system.model.loaded) p += 10;
    // 引擎运行 30%
    if (system.score_engine && system.score_engine.running) p += 30;
    // 有信号 20%
    if (system.signals && system.signals.count > 0) p += 20;
    return Math.min(p, 100);
}

function describeProgress(system) {
    if (!(system.model && system.model.exists)) return '检查模型/首次训练中...';
    if (!(system.model && system.model.loaded)) return '加载模型中...';
    if (!(system.score_engine && system.score_engine.running)) return '启动得分引擎中...';
    if (!(system.signals && system.signals.count > 0)) return '等待生成实时信号...';
    return '系统已就绪';
}

function isSystemReady(system) {
    return Boolean(
        system.database && system.database.connected &&
        system.model && system.model.exists && system.model.loaded &&
        system.score_engine && system.score_engine.running &&
        system.signals && system.signals.count > 0
    );
}

// 添加日志
function addLog(message, type = 'info') {
    const logSection = document.getElementById('logSection');
    const entry = document.createElement('div');
    entry.className = `log-entry log-${type}`;
    
    const icon = {
        'success': '✓',
        'error': '✗',
        'warn': '⚠',
        'info': '→'
    }[type] || '•';
    
    entry.textContent = `${icon} ${message}`;
    logSection.appendChild(entry);
    
    // 滚动到底部
    logSection.scrollTop = logSection.scrollHeight;
}

// 启动完成
function onStartupComplete() {
    const btn = document.getElementById('oneClickBtn');
    const quickLinks = document.getElementById('quickLinks');
    
    addLog('', 'info');
    addLog('═══════════════════════════════════════', 'success');
    addLog('✓ 系统启动完成！', 'success');
    addLog('═══════════════════════════════════════', 'success');
    addLog('', 'info');
    addLog('现在可以访问 Module6 开始使用', 'info');
    
    btn.disabled = false;
    btn.innerHTML = '<i class="fas fa-check-circle"></i> 启动成功';
    btn.classList.add('btn-success');
    
    // 显示快捷链接
    quickLinks.style.display = 'block';
    
    // 刷新状态
    setTimeout(checkSystemStatus, 1000);
    
    isStarting = false;
}

// 启动失败
function onStartupError(errorMsg) {
    const btn = document.getElementById('oneClickBtn');
    
    addLog('', 'error');
    addLog('═══════════════════════════════════════', 'error');
    addLog(`✗ 启动失败: ${errorMsg}`, 'error');
    addLog('═══════════════════════════════════════', 'error');
    addLog('', 'info');
    addLog('请检查日志中的错误信息', 'warn');
    addLog('或查看文档: START_HERE_开始使用.md', 'info');
    
    btn.disabled = false;
    btn.innerHTML = '<i class="fas fa-redo"></i> 重新启动';
    
    isStarting = false;
}

