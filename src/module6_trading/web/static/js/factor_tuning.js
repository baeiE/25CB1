// 因子配比调优模块（渐进式优化版）

// 全局状态
let factorTuningPollingInterval = null;
let availableFactors = [];
let currentOptimizedResult = null;
let globalBestConfig = null;

// 初始化
document.addEventListener('DOMContentLoaded', function() {
    // 监听标签页切换
    const factorTuningTab = document.getElementById('factor-tuning-tab');
    if (factorTuningTab) {
        factorTuningTab.addEventListener('shown.bs.tab', function() {
            loadFactorList();
            loadAvailableDates();
            loadGlobalBestConfig();
            loadDailyBestList();
        });
    }
    
    // 日期选择变化
    const dateInput = document.getElementById('factorTuningDate');
    if (dateInput) {
        dateInput.addEventListener('change', handleDateChange);
    }
    
    // 标的选择变化
    const symbolSelect = document.getElementById('factorTuningSymbol');
    if (symbolSelect) {
        symbolSelect.addEventListener('change', handleSymbolChange);
    }
    
    // 开始调优按钮
    const startBtn = document.getElementById('startFactorTuningBtn');
    if (startBtn) {
        startBtn.addEventListener('click', startFactorTuning);
    }
    
    // 应用权重按钮
    const applyBtn = document.getElementById('applyOptimizedWeightsBtn');
    if (applyBtn) {
        applyBtn.addEventListener('click', applyOptimizedWeights);
    }
    
    // 保存配置按钮
    const saveBtn = document.getElementById('saveOptimizedConfigBtn');
    if (saveBtn) {
        saveBtn.addEventListener('click', saveOptimizedConfig);
    }
    
    // 重置权重按钮
    const resetBtn = document.getElementById('resetWeightsBtn');
    if (resetBtn) {
        resetBtn.addEventListener('click', resetWeightsToDefault);
    }
    
    // 测试自定义权重按钮
    const testBtn = document.getElementById('testCustomWeightsBtn');
    if (testBtn) {
        testBtn.addEventListener('click', testCustomWeights);
    }
    
    // 重置全局最佳配置按钮
    const resetGlobalBtn = document.getElementById('resetGlobalBestBtn');
    if (resetGlobalBtn) {
        resetGlobalBtn.addEventListener('click', resetGlobalBest);
    }
});

// 加载全局最佳配置
function loadGlobalBestConfig() {
    fetch('/api/factor-tuning/global-best')
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                globalBestConfig = data.data;
                displayGlobalBestConfig(data.data);
            }
        })
        .catch(err => console.error('加载全局配置失败:', err));
}

// 显示全局最佳配置
function displayGlobalBestConfig(config) {
    document.getElementById('globalBestScore').textContent = (config.score || 0).toFixed(2);
    document.getElementById('globalBestIteration').textContent = config.iteration || 0;
    document.getElementById('globalBestAdjustmentRate').textContent = ((config.adjustment_rate || 0.15) * 100).toFixed(1) + '%';
    document.getElementById('globalBestHistoryCount').textContent = config.history_count || 0;
    
    if (config.updated_at) {
        const updateTime = new Date(config.updated_at).toLocaleString('zh-CN');
        document.getElementById('globalBestUpdatedAt').textContent = `最后更新: ${updateTime}`;
    } else {
        document.getElementById('globalBestUpdatedAt').textContent = '尚未优化';
    }
}

// 加载日期最佳配置列表
function loadDailyBestList() {
    fetch('/api/factor-tuning/daily-best-list')
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                displayDailyBestList(data.data);
            }
        })
        .catch(err => console.error('加载日期列表失败:', err));
}

// 显示日期最佳配置列表
function displayDailyBestList(list) {
    const container = document.getElementById('dailyBestList');
    
    if (!list || list.length === 0) {
        container.innerHTML = '<p class="text-muted">暂无记录</p>';
        return;
    }
    
    let html = '<table class="table table-sm mb-0"><tbody>';
    for (const item of list.slice(0, 10)) {
        const returnClass = (item.return_pct || 0) >= 0 ? 'text-success' : 'text-danger';
        html += `
            <tr>
                <td>${item.date}</td>
                <td class="${returnClass}">${((item.return_pct || 0) * 100).toFixed(2)}%</td>
                <td>${((item.win_rate || 0) * 100).toFixed(0)}%</td>
                <td>${item.trades || 0}笔</td>
            </tr>
        `;
    }
    html += '</tbody></table>';
    container.innerHTML = html;
}

// 重置全局最佳配置
function resetGlobalBest() {
    if (!confirm('确定要重置全局最佳配置吗？这将清除所有优化历史。')) {
        return;
    }
    
    fetch('/api/factor-tuning/reset-global', { method: 'POST' })
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                showNotification('全局配置已重置', 'success');
                loadGlobalBestConfig();
            } else {
                showNotification(data.message || '重置失败', 'error');
            }
        })
        .catch(err => {
            showNotification('重置失败: ' + err.message, 'error');
        });
}

// 加载因子列表
function loadFactorList() {
    fetch('/api/factor-tuning/factor-list')
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                availableFactors = data.factors;
                renderFactorWeightsEditor(data.factors, data.groups);
            }
        })
        .catch(err => console.error('加载因子列表失败:', err));
}

// 加载可用日期
function loadAvailableDates() {
    fetch('/api/factor-tuning/available-dates')
        .then(res => res.json())
        .then(data => {
            if (data.success && data.dates.length > 0) {
                // 设置最近一个有数据的日期
                const dateInput = document.getElementById('factorTuningDate');
                if (dateInput && data.dates[0]) {
                    dateInput.value = data.dates[0].date;
                    handleDateChange();
                }
            }
        })
        .catch(err => console.error('加载可用日期失败:', err));
}

// 日期变化处理
function handleDateChange() {
    const dateInput = document.getElementById('factorTuningDate');
    const symbolSelect = document.getElementById('factorTuningSymbol');
    const startBtn = document.getElementById('startFactorTuningBtn');
    const testBtn = document.getElementById('testCustomWeightsBtn');
    
    const date = dateInput ? dateInput.value : '';
    
    if (!date) {
        symbolSelect.disabled = true;
        symbolSelect.innerHTML = '<option value="">请先选择日期</option>';
        startBtn.disabled = true;
        testBtn.disabled = true;
        return;
    }
    
    // 加载该日期的标的列表
    symbolSelect.disabled = true;
    symbolSelect.innerHTML = '<option value="">加载中...</option>';
    startBtn.disabled = true;
    testBtn.disabled = true;
    
    fetch(`/api/factor-tuning/available-symbols?date=${date}`)
        .then(res => res.json())
        .then(data => {
            if (data.success && data.symbols.length > 0) {
                symbolSelect.innerHTML = '<option value="">请选择标的</option>';
                data.symbols.forEach(s => {
                    const option = document.createElement('option');
                    option.value = s.symbol;
                    option.textContent = `${s.symbol} (因子:${s.factor_types}种, 数据:${s.factor_count}条)`;
                    option.dataset.info = JSON.stringify(s);
                    symbolSelect.appendChild(option);
                });
                symbolSelect.disabled = false;
            } else {
                symbolSelect.innerHTML = '<option value="">该日期无数据</option>';
            }
        })
        .catch(err => {
            console.error('加载标的列表失败:', err);
            symbolSelect.innerHTML = '<option value="">加载失败</option>';
        });
}

// 标的选择变化
function handleSymbolChange() {
    const symbolSelect = document.getElementById('factorTuningSymbol');
    const startBtn = document.getElementById('startFactorTuningBtn');
    const testBtn = document.getElementById('testCustomWeightsBtn');
    const dataInfo = document.getElementById('factorTuningDataInfo');
    
    const symbol = symbolSelect ? symbolSelect.value : '';
    
    if (symbol) {
        startBtn.disabled = false;
        testBtn.disabled = false;
        
        // 显示数据信息
        const selectedOption = symbolSelect.options[symbolSelect.selectedIndex];
        if (selectedOption && selectedOption.dataset.info) {
            const info = JSON.parse(selectedOption.dataset.info);
            dataInfo.innerHTML = `
                <strong>${info.symbol}</strong>: 
                ${info.factor_types} 种因子, ${info.factor_count} 条数据
                ${info.first_time ? `<br>时间范围: ${info.first_time.substring(11, 19)} ~ ${info.last_time.substring(11, 19)}` : ''}
            `;
        }
    } else {
        startBtn.disabled = true;
        testBtn.disabled = true;
        dataInfo.textContent = '选择日期和标的后显示数据信息';
    }
}

// 开始因子调优
function startFactorTuning() {
    const date = document.getElementById('factorTuningDate').value;
    const symbol = document.getElementById('factorTuningSymbol').value;
    const method = document.getElementById('factorTuningMethod').value;
    const iterations = parseInt(document.getElementById('factorTuningIterations').value) || 30;
    const buyThreshold = parseFloat(document.getElementById('factorTuningBuyThreshold').value) || 70;
    const sellThreshold = parseFloat(document.getElementById('factorTuningSellThreshold').value) || 50;
    
    if (!date || !symbol) {
        showNotification('请选择日期和标的', 'warning');
        return;
    }
    
    const startBtn = document.getElementById('startFactorTuningBtn');
    startBtn.disabled = true;
    startBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 优化中...';
    
    // 显示进度条
    document.getElementById('factorTuningProgressContainer').classList.remove('d-none');
    updateProgress(0, '正在启动优化...');
    
    // 隐藏之前的结果
    document.getElementById('factorTuningResultContainer').style.display = 'none';
    
    fetch('/api/factor-tuning/optimize', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            symbol: symbol,
            date: date,
            method: method,
            iterations: iterations,
            buy_threshold: buyThreshold,
            sell_threshold: sellThreshold
        })
    })
        .then(res => res.json())
        .then(data => {
            if (data.success && data.async) {
                // 开始轮询状态
                startPolling();
            } else {
                showNotification(data.message || '启动优化失败', 'error');
                resetStartButton();
            }
        })
        .catch(err => {
            console.error('启动优化失败:', err);
            showNotification('启动优化失败: ' + err.message, 'error');
            resetStartButton();
        });
}

// 开始轮询状态
function startPolling() {
    stopPolling();
    pollStatus();
    factorTuningPollingInterval = setInterval(pollStatus, 2000);
}

// 停止轮询
function stopPolling() {
    if (factorTuningPollingInterval) {
        clearInterval(factorTuningPollingInterval);
        factorTuningPollingInterval = null;
    }
}

// 轮询优化状态
function pollStatus() {
    fetch('/api/factor-tuning/status')
        .then(res => res.json())
        .then(data => {
            if (data.success && data.data) {
                const status = data.data;
                
                updateProgress(status.progress, status.message);
                
                if (!status.is_running) {
                    stopPolling();
                    resetStartButton();
                    
                    if (status.error) {
                        showNotification('优化失败: ' + status.error, 'error');
                    } else if (status.result) {
                        currentOptimizedResult = status.result;
                        displayOptimizationResult(status.result);
                        showNotification('因子配比优化完成！', 'success');
                    }
                }
            }
        })
        .catch(err => {
            console.error('查询状态失败:', err);
        });
}

// 更新进度条
function updateProgress(progress, message) {
    const progressBar = document.getElementById('factorTuningProgressBar');
    const progressMessage = document.getElementById('factorTuningProgressMessage');
    
    if (progressBar) {
        progressBar.style.width = progress + '%';
        progressBar.textContent = progress + '%';
    }
    if (progressMessage) {
        progressMessage.textContent = message || '处理中...';
    }
}

// 重置开始按钮
function resetStartButton() {
    const startBtn = document.getElementById('startFactorTuningBtn');
    if (startBtn) {
        startBtn.disabled = false;
        startBtn.innerHTML = '<i class="fas fa-play"></i> 开始调优';
    }
}

// 显示优化结果
function displayOptimizationResult(result) {
    if (!result.success) {
        showNotification(result.message || '优化失败', 'error');
        return;
    }
    
    const container = document.getElementById('factorTuningResultContainer');
    container.style.display = 'block';
    
    // 显示统计对比
    const statsTable = document.getElementById('factorTuningStatsTable');
    const baseStats = result.baseline_stats || {};
    const bestStats = result.best_stats || {};
    
    // 渐进式优化信息
    let progressiveInfo = '';
    if (result.iteration_num) {
        const globalUpdatedBadge = result.global_updated 
            ? '<span class="badge bg-success">全局最佳已更新</span>'
            : '<span class="badge bg-secondary">未超越全局最佳</span>';
        
        progressiveInfo = `
            <tr class="table-warning">
                <td colspan="4">
                    <strong>渐进式优化信息：</strong>
                    第 ${result.iteration_num} 次迭代，
                    调整幅度 ${((result.adjustment_rate || 0) * 100).toFixed(1)}% → ${((result.new_adjustment_rate || 0) * 100).toFixed(1)}%
                    ${globalUpdatedBadge}
                </td>
            </tr>
        `;
    }
    
    statsTable.innerHTML = `
        ${progressiveInfo}
        <tr>
            <td>交易次数</td>
            <td>${baseStats.total_trades || 0}</td>
            <td>${bestStats.total_trades || 0}</td>
            <td>${getChangeHtml(bestStats.total_trades, baseStats.total_trades, false)}</td>
        </tr>
        <tr>
            <td>胜率</td>
            <td>${((baseStats.win_rate || 0) * 100).toFixed(1)}%</td>
            <td>${((bestStats.win_rate || 0) * 100).toFixed(1)}%</td>
            <td>${getChangeHtml(bestStats.win_rate, baseStats.win_rate, true)}</td>
        </tr>
        <tr>
            <td>收益率</td>
            <td>${((baseStats.total_return_pct || 0) * 100).toFixed(2)}%</td>
            <td>${((bestStats.total_return_pct || 0) * 100).toFixed(2)}%</td>
            <td>${getChangeHtml(bestStats.total_return_pct, baseStats.total_return_pct, true)}</td>
        </tr>
        <tr>
            <td>夏普比率</td>
            <td>${(baseStats.sharpe_ratio || 0).toFixed(2)}</td>
            <td>${(bestStats.sharpe_ratio || 0).toFixed(2)}</td>
            <td>${getChangeHtml(bestStats.sharpe_ratio, baseStats.sharpe_ratio, true)}</td>
        </tr>
        <tr>
            <td>最大回撤</td>
            <td>${((baseStats.max_drawdown_pct || 0) * 100).toFixed(2)}%</td>
            <td>${((bestStats.max_drawdown_pct || 0) * 100).toFixed(2)}%</td>
            <td>${getChangeHtml(bestStats.max_drawdown_pct, baseStats.max_drawdown_pct, false, true)}</td>
        </tr>
        <tr class="table-info">
            <td><strong>综合得分</strong></td>
            <td><strong>${(result.baseline_score || 0).toFixed(2)}</strong></td>
            <td><strong>${(result.best_score || 0).toFixed(2)}</strong></td>
            <td><strong class="${result.improvement > 0 ? 'text-success' : 'text-muted'}">${result.improvement > 0 ? '+' : ''}${(result.improvement || 0).toFixed(1)}%</strong></td>
        </tr>
        <tr>
            <td><strong>全局最佳得分</strong></td>
            <td colspan="3"><strong class="text-success">${(result.global_best_score || 0).toFixed(2)}</strong></td>
        </tr>
    `;
    
    // 绘制权重图表
    renderWeightsChart(result.best_weights, result.available_factors);
    
    // 更新手动调整滑块
    updateWeightSliders(result.best_weights);
    
    // 刷新全局配置和日期列表
    loadGlobalBestConfig();
    loadDailyBestList();
}

// 获取变化HTML
function getChangeHtml(newVal, oldVal, higherIsBetter = true, isNegative = false) {
    if (newVal === undefined || oldVal === undefined || oldVal === 0) {
        return '<span class="text-muted">-</span>';
    }
    
    let diff, pct;
    if (isNegative) {
        // 对于回撤这类指标，越小越好
        diff = oldVal - newVal;
        pct = (diff / Math.abs(oldVal)) * 100;
    } else {
        diff = newVal - oldVal;
        pct = (diff / Math.abs(oldVal)) * 100;
    }
    
    let isGood = higherIsBetter ? diff > 0 : diff < 0;
    if (isNegative) isGood = diff > 0;
    
    const colorClass = isGood ? 'text-success' : (diff === 0 ? 'text-muted' : 'text-danger');
    const arrow = diff > 0 ? '↑' : (diff < 0 ? '↓' : '→');
    
    return `<span class="${colorClass}">${arrow}${Math.abs(pct).toFixed(1)}%</span>`;
}

// 绘制权重图表
function renderWeightsChart(weights, availableFactors) {
    const chartDom = document.getElementById('factorTuningWeightsChart');
    if (!chartDom) return;
    
    const chart = echarts.init(chartDom);
    
    // 按权重排序
    const sortedFactors = Object.entries(weights)
        .sort((a, b) => b[1] - a[1])
        .slice(0, 15);  // 只显示前15个
    
    const option = {
        tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'shadow' },
            formatter: function(params) {
                const data = params[0];
                return `${data.name}: ${(data.value * 100).toFixed(1)}%`;
            }
        },
        grid: {
            left: '3%',
            right: '4%',
            bottom: '3%',
            top: '10px',
            containLabel: true
        },
        xAxis: {
            type: 'value',
            max: 0.4,
            axisLabel: {
                formatter: function(value) {
                    return (value * 100).toFixed(0) + '%';
                }
            }
        },
        yAxis: {
            type: 'category',
            data: sortedFactors.map(f => f[0]),
            inverse: true,
            axisLabel: {
                fontSize: 11
            }
        },
        series: [{
            type: 'bar',
            data: sortedFactors.map(f => ({
                value: f[1],
                itemStyle: {
                    color: getFactorColor(f[0])
                }
            })),
            label: {
                show: true,
                position: 'right',
                formatter: function(params) {
                    return (params.value * 100).toFixed(1) + '%';
                },
                fontSize: 10
            }
        }]
    };
    
    chart.setOption(option);
}

// 获取因子颜色
function getFactorColor(factorName) {
    if (factorName.startsWith('Trend_')) return '#52c41a';
    if (factorName.startsWith('Pullback_')) return '#fa541c';
    if (factorName === 'HierarchicalTrend' || factorName === 'TrendConfirmation') return '#722ed1';
    return '#1890ff';
}

// 渲染因子权重编辑器
function renderFactorWeightsEditor(factors, groups) {
    const container = document.getElementById('factorWeightsEditor');
    if (!container) return;
    
    // 按分组组织因子
    const groupedFactors = {};
    for (const [groupName, groupFactors] of Object.entries(groups)) {
        groupedFactors[groupName] = factors.filter(f => groupFactors.includes(f.name));
    }
    
    const groupNames = {
        'realtime': '实时因子',
        'micro_trend': '微观趋势(短周期)',
        'meso_trend': '中观趋势(核心)',
        'macro_trend': '宏观趋势(长周期)',
        'pullback': '回落因子',
        'hierarchical': '层级联动'
    };
    
    let html = '';
    for (const [groupKey, groupFactors] of Object.entries(groupedFactors)) {
        if (groupFactors.length === 0) continue;
        
        html += `
            <div class="col-md-4 mb-3">
                <div class="card h-100">
                    <div class="card-header py-2">
                        <strong>${groupNames[groupKey] || groupKey}</strong>
                    </div>
                    <div class="card-body py-2">
        `;
        
        for (const factor of groupFactors) {
            html += `
                <div class="mb-2">
                    <div class="d-flex justify-content-between">
                        <label class="form-label small mb-0">${factor.name}</label>
                        <span class="badge bg-secondary" id="weight-value-${factor.name}">${(factor.default_weight * 100).toFixed(1)}%</span>
                    </div>
                    <input type="range" class="form-range" id="weight-${factor.name}" 
                           min="0" max="40" step="1" value="${factor.default_weight * 100}"
                           data-factor="${factor.name}"
                           onchange="updateWeightDisplay('${factor.name}', this.value)">
                </div>
            `;
        }
        
        html += `
                    </div>
                </div>
            </div>
        `;
    }
    
    container.innerHTML = html;
}

// 更新权重显示
function updateWeightDisplay(factorName, value) {
    const badge = document.getElementById(`weight-value-${factorName}`);
    if (badge) {
        badge.textContent = value + '%';
    }
}

// 更新权重滑块
function updateWeightSliders(weights) {
    for (const [factor, weight] of Object.entries(weights)) {
        const slider = document.getElementById(`weight-${factor}`);
        const badge = document.getElementById(`weight-value-${factor}`);
        if (slider) {
            slider.value = weight * 100;
        }
        if (badge) {
            badge.textContent = (weight * 100).toFixed(1) + '%';
        }
    }
}

// 重置权重为默认值
function resetWeightsToDefault() {
    for (const factor of availableFactors) {
        const slider = document.getElementById(`weight-${factor.name}`);
        const badge = document.getElementById(`weight-value-${factor.name}`);
        if (slider) {
            slider.value = factor.default_weight * 100;
        }
        if (badge) {
            badge.textContent = (factor.default_weight * 100).toFixed(1) + '%';
        }
    }
    showNotification('已重置为默认权重', 'info');
}

// 获取当前权重
function getCurrentWeights() {
    const weights = {};
    for (const factor of availableFactors) {
        const slider = document.getElementById(`weight-${factor.name}`);
        if (slider) {
            weights[factor.name] = parseFloat(slider.value) / 100;
        }
    }
    
    // 归一化
    const total = Object.values(weights).reduce((a, b) => a + b, 0);
    if (total > 0) {
        for (const key in weights) {
            weights[key] = weights[key] / total;
        }
    }
    
    return weights;
}

// 测试自定义权重
function testCustomWeights() {
    const date = document.getElementById('factorTuningDate').value;
    const symbol = document.getElementById('factorTuningSymbol').value;
    
    if (!date || !symbol) {
        showNotification('请先选择日期和标的', 'warning');
        return;
    }
    
    const weights = getCurrentWeights();
    
    const testBtn = document.getElementById('testCustomWeightsBtn');
    testBtn.disabled = true;
    testBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 测试中...';
    
    fetch('/api/factor-tuning/apply', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            symbol: symbol,
            date: date,
            weights: weights
        })
    })
        .then(res => res.json())
        .then(data => {
            testBtn.disabled = false;
            testBtn.innerHTML = '<i class="fas fa-flask"></i> 测试权重';
            
            if (data.success) {
                currentOptimizedResult = {
                    success: true,
                    symbol: symbol,
                    date: date,
                    best_weights: weights,
                    best_stats: data.stats,
                    baseline_stats: {},
                    baseline_score: 0,
                    best_score: 0,
                    improvement: 0,
                    available_factors: Object.keys(weights)
                };
                
                displayTestResult(data);
                showNotification(`测试完成: ${data.stats.total_trades}笔交易, 收益${(data.stats.total_return_pct * 100).toFixed(2)}%`, 'success');
            } else {
                showNotification(data.message || '测试失败', 'error');
            }
        })
        .catch(err => {
            testBtn.disabled = false;
            testBtn.innerHTML = '<i class="fas fa-flask"></i> 测试权重';
            showNotification('测试失败: ' + err.message, 'error');
        });
}

// 显示测试结果
function displayTestResult(data) {
    const container = document.getElementById('factorTuningResultContainer');
    container.style.display = 'block';
    
    const stats = data.stats || {};
    const statsTable = document.getElementById('factorTuningStatsTable');
    
    statsTable.innerHTML = `
        <tr>
            <td>交易次数</td>
            <td colspan="3">${stats.total_trades || 0}</td>
        </tr>
        <tr>
            <td>胜率</td>
            <td colspan="3">${((stats.win_rate || 0) * 100).toFixed(1)}%</td>
        </tr>
        <tr>
            <td>收益率</td>
            <td colspan="3" class="${stats.total_return_pct >= 0 ? 'text-success' : 'text-danger'}">
                ${((stats.total_return_pct || 0) * 100).toFixed(2)}%
            </td>
        </tr>
        <tr>
            <td>夏普比率</td>
            <td colspan="3">${(stats.sharpe_ratio || 0).toFixed(2)}</td>
        </tr>
        <tr>
            <td>最大回撤</td>
            <td colspan="3">${((stats.max_drawdown_pct || 0) * 100).toFixed(2)}%</td>
        </tr>
    `;
    
    // 显示交易信号
    const signalsTable = document.getElementById('factorTuningSignalsTable');
    if (data.signals && data.signals.length > 0) {
        let html = `
            <table class="table table-sm table-striped">
                <thead>
                    <tr>
                        <th>时间</th>
                        <th>信号</th>
                        <th>得分</th>
                        <th>价格</th>
                    </tr>
                </thead>
                <tbody>
        `;
        
        for (const signal of data.signals) {
            const signalClass = signal.signal === 'BUY' ? 'text-success' : 'text-danger';
            html += `
                <tr>
                    <td>${signal.timestamp.substring(11, 19)}</td>
                    <td><span class="${signalClass}"><strong>${signal.signal}</strong></span></td>
                    <td>${signal.score.toFixed(1)}</td>
                    <td>¥${signal.price.toFixed(2)}</td>
                </tr>
            `;
        }
        
        html += '</tbody></table>';
        signalsTable.innerHTML = html;
    } else {
        signalsTable.innerHTML = '<p class="text-muted">无交易信号</p>';
    }
    
    // 绘制权重图表
    renderWeightsChart(data.weights, Object.keys(data.weights));
}

// 应用优化后的权重
function applyOptimizedWeights() {
    if (!currentOptimizedResult || !currentOptimizedResult.best_weights) {
        showNotification('没有可应用的优化结果', 'warning');
        return;
    }
    
    updateWeightSliders(currentOptimizedResult.best_weights);
    showNotification('已将优化权重应用到手动调整面板', 'success');
}

// 保存优化配置
function saveOptimizedConfig() {
    if (!currentOptimizedResult) {
        showNotification('没有可保存的优化结果', 'warning');
        return;
    }
    
    const saveBtn = document.getElementById('saveOptimizedConfigBtn');
    saveBtn.disabled = true;
    saveBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 保存中...';
    
    fetch('/api/factor-tuning/save-config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            symbol: currentOptimizedResult.symbol,
            date: currentOptimizedResult.date,
            weights: currentOptimizedResult.best_weights,
            stats: currentOptimizedResult.best_stats
        })
    })
        .then(res => res.json())
        .then(data => {
            saveBtn.disabled = false;
            saveBtn.innerHTML = '<i class="fas fa-save"></i> 保存配置';
            
            if (data.success) {
                showNotification('配置已保存: ' + data.filepath, 'success');
            } else {
                showNotification(data.message || '保存失败', 'error');
            }
        })
        .catch(err => {
            saveBtn.disabled = false;
            saveBtn.innerHTML = '<i class="fas fa-save"></i> 保存配置';
            showNotification('保存失败: ' + err.message, 'error');
        });
}

// 显示通知（复用已有函数）
function showNotification(message, type = 'info') {
    // 如果已有同名函数则使用它
    if (typeof window.showNotification === 'function' && window.showNotification !== showNotification) {
        window.showNotification(message, type);
        return;
    }
    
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
        max-width: 400px;
    `;
    notification.textContent = message;
    
    document.body.appendChild(notification);
    
    setTimeout(() => {
        if (notification.parentNode) {
            document.body.removeChild(notification);
        }
    }, 3000);
}

