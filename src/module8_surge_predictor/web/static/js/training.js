// Module 8: 训练页面逻辑

let lossChart, accChart;
let trainingInterval;
let trainingHistory = {
    epochs: [],
    trainLoss: [],
    valLoss: [],
    trainAcc: [],
    valAcc: []
};

document.addEventListener('DOMContentLoaded', () => {
    initCharts();
    loadSymbols();
    checkData();
    
    // 监听模式切换
    document.querySelectorAll('input[name="symbolMode"]').forEach(radio => {
        radio.addEventListener('change', handleModeChange);
    });
});

function initCharts() {
    lossChart = createChart('lossChart');
    accChart = createChart('accChart');
    registerChart(lossChart);
    registerChart(accChart);
    updateCharts();
}

function updateCharts() {
    // 损失曲线
    const lossOption = {
        tooltip: { trigger: 'axis' },
        legend: { data: ['训练损失', '验证损失'] },
        xAxis: { type: 'category', data: trainingHistory.epochs },
        yAxis: { type: 'value', name: 'Loss' },
        series: [
            {
                name: '训练损失',
                type: 'line',
                data: trainingHistory.trainLoss,
                smooth: true,
                itemStyle: { color: '#667eea' }
            },
            {
                name: '验证损失',
                type: 'line',
                data: trainingHistory.valLoss,
                smooth: true,
                itemStyle: { color: '#e74c3c' }
            }
        ]
    };
    lossChart.setOption(lossOption);
    
    // 准确率曲线
    const accOption = {
        tooltip: { trigger: 'axis' },
        legend: { data: ['训练准确率', '验证准确率'] },
        xAxis: { type: 'category', data: trainingHistory.epochs },
        yAxis: { type: 'value', name: 'Accuracy', max: 1 },
        series: [
            {
                name: '训练准确率',
                type: 'line',
                data: trainingHistory.trainAcc,
                smooth: true,
                itemStyle: { color: '#27ae60' }
            },
            {
                name: '验证准确率',
                type: 'line',
                data: trainingHistory.valAcc,
                smooth: true,
                itemStyle: { color: '#f39c12' }
            }
        ]
    };
    accChart.setOption(accOption);
}

function handleModeChange(e) {
    const manualSelect = document.getElementById('manualSymbolSelect');
    if (e.target.value === 'manual') {
        manualSelect.style.display = 'block';
    } else {
        manualSelect.style.display = 'none';
    }
}

async function loadSymbols() {
    try {
        const data = await apiGet('/api/database/symbols?days=30');
        const select = document.getElementById('symbolsSelect');
        select.innerHTML = '';
        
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

async function checkData() {
    try {
        const days = document.getElementById('daysInput').value;
        const data = await apiGet(`/api/database/symbols?days=${days}`);
        
        document.getElementById('availableSymbols').textContent = data.count || 0;
        
        // 简单估算样本数
        const estimatedSamples = (data.count || 0) * parseInt(days) * 100;
        document.getElementById('estimatedSamples').textContent = estimatedSamples;
        
        showNotification('数据检查完成', 'success');
    } catch (error) {
        console.error('检查数据失败:', error);
        showNotification('检查数据失败', 'error');
    }
}

async function startTraining() {
    const mode = document.querySelector('input[name="symbolMode"]:checked').value;
    const days = parseInt(document.getElementById('daysInput').value);
    const epochs = parseInt(document.getElementById('epochs').value);
    
    let symbols = [];
    if (mode === 'manual') {
        const select = document.getElementById('symbolsSelect');
        symbols = Array.from(select.selectedOptions).map(opt => opt.value);
        
        if (symbols.length === 0) {
            showNotification('请选择至少一个标的', 'warning');
            return;
        }
    }
    
    try {
        const data = await apiPost('/api/train/start', { symbols, days, epochs });
        
        if (data.status === 'success') {
            showNotification('训练已启动', 'success');
            document.getElementById('trainBtn').style.display = 'none';
            document.getElementById('stopTrainBtn').style.display = 'block';
            
            // 切换到监控标签
            const monitorTab = document.querySelector('a[href="#monitorTab"]');
            const tab = new bootstrap.Tab(monitorTab);
            tab.show();
            
            // 开始轮询训练状态
            startPolling();
        }
    } catch (error) {
        console.error('启动训练失败:', error);
        showNotification('启动训练失败: ' + error.message, 'error');
    }
}

async function stopTraining() {
    try {
        const data = await apiPost('/api/train/stop', {});
        if (data.status === 'success') {
            showNotification('训练已停止', 'info');
            stopPolling();
        }
    } catch (error) {
        console.error('停止训练失败:', error);
        showNotification('停止训练失败', 'error');
    }
}

function startPolling() {
    if (trainingInterval) {
        clearInterval(trainingInterval);
    }
    
    pollTrainingStatus();
    trainingInterval = setInterval(pollTrainingStatus, 3000);
}

function stopPolling() {
    if (trainingInterval) {
        clearInterval(trainingInterval);
        trainingInterval = null;
    }
    
    document.getElementById('trainBtn').style.display = 'block';
    document.getElementById('stopTrainBtn').style.display = 'none';
}

async function pollTrainingStatus() {
    try {
        const data = await apiGet('/api/train/status');
        const training = data.training;
        
        // 显示/隐藏日志区域
        const logsCard = document.getElementById('trainingLogsCard');
        const logsElement = document.getElementById('trainingLogs');
        
        if (training.is_training || training.status === 'completed' || training.status === 'failed') {
            logsCard.style.display = 'block';
            
            // 显示日志
            if (training.logs && training.logs.length > 0) {
                logsElement.textContent = training.logs.join('\n');
                // 自动滚动到底部
                logsElement.scrollTop = logsElement.scrollHeight;
            }
            
            // 显示错误
            if (training.error) {
                logsElement.textContent += '\n\n[错误] ' + training.error;
                logsElement.scrollTop = logsElement.scrollHeight;
            }
        } else {
            logsCard.style.display = 'none';
        }
        
        if (!training.is_training) {
            stopPolling();
            document.getElementById('progressText').textContent = 
                training.status === 'failed' ? '训练失败' : '训练已完成';
            document.getElementById('progressBar').style.width = '100%';
            document.getElementById('progressPercent').textContent = '100%';
            
            if (training.status === 'failed') {
                showNotification('训练失败: ' + (training.error || '未知错误'), 'error');
            } else {
                showNotification('训练完成！', 'success');
            }
            return;
        }
        
        // 更新进度
        const progress = training.progress || 0;
        const epoch = training.epoch || 0;
        
        document.getElementById('progressText').textContent = `正在训练 Epoch ${epoch}...`;
        document.getElementById('progressBar').style.width = progress + '%';
        document.getElementById('progressPercent').textContent = progress.toFixed(0) + '%';
        document.getElementById('currentEpoch').textContent = epoch;
        
    } catch (error) {
        console.error('获取训练状态失败:', error);
    }
}

