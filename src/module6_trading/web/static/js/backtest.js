// 历史回测模块

// 初始化
document.addEventListener('DOMContentLoaded', function() {
    // 监听标签页切换
    const backtestTab = document.getElementById('backtest-tab');
    if (backtestTab) {
        backtestTab.addEventListener('shown.bs.tab', function() {
            loadBacktestResults();
            loadDataStats();  // 加载数据统计
        });
    }
    
    // 监听回测表单提交
    const backtestForm = document.getElementById('backtestForm');
    if (backtestForm) {
        backtestForm.addEventListener('submit', handleBacktestSubmit);
    }
    
    // 单日单标的回测 - 日期选择变化
    const singleSymbolDateInput = document.getElementById('singleSymbolBacktestDate');
    if (singleSymbolDateInput) {
        singleSymbolDateInput.addEventListener('change', handleSingleSymbolDateChange);
    }
    
    // 单日单标的回测 - 执行回测按钮
    const singleSymbolBacktestBtn = document.getElementById('singleSymbolBacktestBtn');
    if (singleSymbolBacktestBtn) {
        singleSymbolBacktestBtn.addEventListener('click', handleSingleSymbolBacktest);
    }
    
    // 快速单日回测按钮
    const quickBacktestBtn = document.getElementById('quickBacktestBtn');
    if (quickBacktestBtn) {
        quickBacktestBtn.addEventListener('click', handleQuickBacktest);
    }
    
    // 今日快速回测按钮
    const quickBacktestTodayBtn = document.getElementById('quickBacktestTodayBtn');
    if (quickBacktestTodayBtn) {
        quickBacktestTodayBtn.addEventListener('click', function() {
            const today = new Date().toISOString().split('T')[0];
            document.getElementById('quickBacktestDate').value = today;
            handleQuickBacktest();
        });
    }
    
    // 设置默认日期（最近30天）
    setDefaultDates();
});

// 设置默认日期
function setDefaultDates() {
    const endDate = new Date();
    const startDate = new Date();
    startDate.setDate(startDate.getDate() - 30);
    
    const startInput = document.getElementById('backtestStartDate');
    const endInput = document.getElementById('backtestEndDate');
    
    if (startInput && endInput) {
        startInput.value = startDate.toISOString().split('T')[0];
        endInput.value = endDate.toISOString().split('T')[0];
    }
}

// 处理回测表单提交
function handleBacktestSubmit(e) {
    e.preventDefault();
    
    const startDate = document.getElementById('backtestStartDate').value;
    const endDate = document.getElementById('backtestEndDate').value;
    const minScore = parseFloat(document.getElementById('backtestMinScore').value);
    const maxPositions = parseInt(document.getElementById('backtestMaxPositions').value);
    
    // 调试日志
    console.log('handleBacktestSubmit - 获取到的值:');
    console.log('  startDate:', startDate, 'type:', typeof startDate);
    console.log('  endDate:', endDate, 'type:', typeof endDate);
    console.log('  minScore:', minScore);
    console.log('  maxPositions:', maxPositions);
    
    if (!startDate || !endDate) {
        showNotification('请选择开始和结束日期', 'warning');
        return;
    }
    
    // 允许开始日期等于结束日期（单日回测）
    if (new Date(startDate) > new Date(endDate)) {
        showNotification('开始日期不能晚于结束日期', 'warning');
        return;
    }
    
    // 确保日期格式正确
    const params = {
        start_date: startDate.trim(),
        end_date: endDate.trim(),
        min_score: minScore,
        max_positions: maxPositions
    };
    
    console.log('handleBacktestSubmit - 发送参数:', params);
    
    runBacktest(params);
}

// 回测状态轮询
let backtestPollingInterval = null;

// 执行回测
function runBacktest(params) {
    const submitBtn = document.querySelector('#backtestForm button[type="submit"]');
    const originalText = submitBtn.innerHTML;
    
    // 调试日志：记录发送的参数
    console.log('发送回测请求，参数:', params);
    console.log('start_date:', params.start_date, 'end_date:', params.end_date);
    
    // 禁用按钮并显示加载状态
    submitBtn.disabled = true;
    submitBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 回测中...';
    
    showNotification('开始执行回测，请稍候...', 'info');
    
    // 显示进度条
    showBacktestProgress();
    
    fetch('/api/backtest/run', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify(params)
    })
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                if (data.async) {
                    // 异步回测，开始轮询状态
                    console.log('回测任务已启动，开始轮询状态...');
                    startBacktestPolling();
                } else {
                    // 同步回测（兼容旧版本）
                    handleBacktestComplete(data);
                }
            } else {
                // 显示详细的错误信息
                showDetailedError(data.message, data.stats);
                stopBacktestPolling();
                submitBtn.disabled = false;
                submitBtn.innerHTML = originalText;
            }
        })
        .catch(err => {
            console.error('执行回测失败:', err);
            showNotification('回测执行失败，请检查网络连接', 'error');
            stopBacktestPolling();
            submitBtn.disabled = false;
            submitBtn.innerHTML = originalText;
        });
}

// 开始轮询回测状态
function startBacktestPolling() {
    // 清除之前的轮询
    stopBacktestPolling();
    
    // 立即查询一次
    pollBacktestStatus();
    
    // 每2秒轮询一次
    backtestPollingInterval = setInterval(pollBacktestStatus, 2000);
}

// 停止轮询
function stopBacktestPolling() {
    if (backtestPollingInterval) {
        clearInterval(backtestPollingInterval);
        backtestPollingInterval = null;
    }
}

// 轮询回测状态
function pollBacktestStatus() {
    fetch('/api/backtest/status')
        .then(res => {
            if (!res.ok) {
                throw new Error(`HTTP error! status: ${res.status}`);
            }
            return res.json();
        })
        .then(data => {
            if (data.success && data.data) {
                const status = data.data;
                
                // 调试日志
                console.log('回测状态:', {
                    is_running: status.is_running,
                    progress: status.progress,
                    message: status.message,
                    error: status.error
                });
                
                // 更新进度条
                updateBacktestProgress(status);
                
                // 如果回测完成或出错，停止轮询
                if (!status.is_running) {
                    console.log('回测已完成或停止，停止轮询');
                    stopBacktestPolling();
                    
                    // 恢复所有按钮
                    const submitBtn = document.querySelector('#backtestForm button[type="submit"]');
                    const quickBtn = document.getElementById('quickBacktestBtn');
                    
                    if (submitBtn) {
                        submitBtn.disabled = false;
                        submitBtn.innerHTML = '开始回测';
                    }
                    
                    if (quickBtn) {
                        quickBtn.disabled = false;
                        quickBtn.innerHTML = '<i class="fas fa-rocket"></i> 快速回测该日';
                    }
                    
                    if (status.error) {
                        // 回测出错
                        console.error('回测出错:', status.error);
                        showDetailedError(status.error, null);
                    } else if (status.result) {
                        // 回测成功
                        console.log('回测成功:', status.result);
                        handleBacktestComplete(status.result);
                    } else {
                        // 没有结果也没有错误，可能是被中断了
                        console.warn('回测停止，但没有结果');
                        showNotification('回测已停止', 'warning');
                    }
                }
            } else {
                console.error('回测状态查询失败:', data);
            }
        })
        .catch(err => {
            console.error('查询回测状态失败:', err);
            // 如果连续失败，可以考虑停止轮询
        });
}

// 显示回测进度条
function showBacktestProgress() {
    // 查找回测表单容器（日期范围回测）
    let formContainer = document.querySelector('#backtestForm');
    if (formContainer) {
        formContainer = formContainer.parentElement.parentElement;
    } else {
        // 如果没有找到表单，查找快速回测容器
        const quickBacktestCard = document.querySelector('.card.border-primary');
        if (quickBacktestCard) {
            formContainer = quickBacktestCard.parentElement;
        } else {
            // 最后尝试查找回测标签页内容
            formContainer = document.querySelector('#backtest');
        }
    }
    
    if (!formContainer) {
        console.error('无法找到回测容器');
        return;
    }
    
    let progressContainer = formContainer.querySelector('.backtest-progress-container');
    
    if (!progressContainer) {
        const progressHtml = `
            <div class="backtest-progress-container mt-3">
                <div class="card">
                    <div class="card-body">
                        <h6 class="card-title">回测进度</h6>
                        <div class="progress mb-2" style="height: 25px;">
                            <div class="progress-bar progress-bar-striped progress-bar-animated bg-info" 
                                 role="progressbar" 
                                 style="width: 0%" 
                                 id="backtestProgressBar">0%</div>
                        </div>
                        <p class="mb-0 text-muted small" id="backtestProgressMessage">正在初始化...</p>
                    </div>
                </div>
            </div>
        `;
        formContainer.insertAdjacentHTML('afterend', progressHtml);
    } else {
        progressContainer.style.display = 'block';
        // 不重置进度条，保持当前状态
        // 如果进度条元素存在，保持其当前值
    }
}

// 更新回测进度
function updateBacktestProgress(status) {
    // 先确保进度条容器存在
    let progressBar = document.getElementById('backtestProgressBar');
    let progressMessage = document.getElementById('backtestProgressMessage');
    
    if (!progressBar || !progressMessage) {
        console.log('进度条元素不存在，创建进度条容器...');
        showBacktestProgress();
        // 重新获取元素
        progressBar = document.getElementById('backtestProgressBar');
        progressMessage = document.getElementById('backtestProgressMessage');
        
        // 如果还是不存在，说明创建失败
        if (!progressBar || !progressMessage) {
            console.error('无法创建进度条元素');
            return;
        }
    }
    
    // 更新进度条
    const progress = Math.min(Math.max(status.progress || 0, 0), 100); // 限制在0-100之间
    progressBar.style.width = progress + '%';
    progressBar.textContent = progress + '%';
    
    // 根据进度设置颜色
    if (progress < 30) {
        progressBar.className = 'progress-bar progress-bar-striped progress-bar-animated bg-info';
    } else if (progress < 70) {
        progressBar.className = 'progress-bar progress-bar-striped progress-bar-animated bg-primary';
    } else if (progress < 100) {
        progressBar.className = 'progress-bar progress-bar-striped progress-bar-animated bg-success';
    } else {
        progressBar.className = 'progress-bar bg-success';
    }
    
    // 更新消息
    progressMessage.textContent = status.message || '处理中...';
    
    // 调试日志
    console.log(`回测进度更新: ${progress}% - ${status.message || '处理中...'}`);
    
    // 更新按钮文本（包括快速回测按钮）
    const submitBtn = document.querySelector('#backtestForm button[type="submit"]');
    const quickBtn = document.getElementById('quickBacktestBtn');
    
    if (submitBtn && status.is_running) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = `<i class="fas fa-spinner fa-spin"></i> 回测中 (${status.progress || 0}%)`;
    }
    
    if (quickBtn && status.is_running) {
        quickBtn.disabled = true;
        quickBtn.innerHTML = `<i class="fas fa-spinner fa-spin"></i> 回测中 (${status.progress || 0}%)`;
    }
}

// 处理回测完成
function handleBacktestComplete(data) {
    // 隐藏进度条
    const progressContainer = document.querySelector('.backtest-progress-container');
    if (progressContainer) {
        progressContainer.style.display = 'none';
    }
    
    if (data.success) {
        showNotification(`回测完成！生成 ${data.trades_count || 0} 笔交易`, 'success');
        
        // 显示回测结果摘要
        if (data.stats) {
            showBacktestSummary(data.stats);
        }
        
        // 刷新回测历史列表
        loadBacktestResults();
    } else {
        // 显示详细的错误信息
        showDetailedError(data.message, data.stats);
    }
}

// 显示回测结果摘要
function showBacktestSummary(stats) {
    const summary = `
        <div class="alert alert-success alert-dismissible fade show mt-3" role="alert">
            <h5 class="alert-heading"><i class="fas fa-check-circle"></i> 回测完成</h5>
            <hr>
            <div class="row">
                <div class="col-md-3">
                    <strong>总交易:</strong> ${stats.total_trades} 笔
                </div>
                <div class="col-md-3">
                    <strong>胜率:</strong> ${(stats.win_rate * 100).toFixed(1)}%
                </div>
                <div class="col-md-3">
                    <strong>总收益:</strong> ${stats.total_pnl >= 0 ? '+' : ''}¥${stats.total_pnl.toFixed(2)}
                </div>
                <div class="col-md-3">
                    <strong>收益率:</strong> ${(stats.total_return_pct * 100).toFixed(2)}%
                </div>
            </div>
            <div class="row mt-2">
                <div class="col-md-3">
                    <strong>夏普比率:</strong> ${stats.sharpe_ratio.toFixed(2)}
                </div>
                <div class="col-md-3">
                    <strong>最大回撤:</strong> ${(stats.max_drawdown_pct * 100).toFixed(2)}%
                </div>
                <div class="col-md-3">
                    <strong>平均盈亏:</strong> ¥${stats.avg_pnl.toFixed(2)}
                </div>
            </div>
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
        </div>
    `;
    
    const formContainer = document.querySelector('#backtestForm').parentElement.parentElement;
    const existingAlert = formContainer.querySelector('.alert-success');
    if (existingAlert) {
        existingAlert.remove();
    }
    
    formContainer.insertAdjacentHTML('afterend', summary);
}

// 加载回测结果列表
function loadBacktestResults() {
    fetch('/api/backtest/results')
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                renderBacktestResultsTable(data.data);
            }
        })
        .catch(err => {
            console.error('加载回测结果失败:', err);
        });
}

// 渲染回测结果表格
function renderBacktestResultsTable(results) {
    const container = document.getElementById('backtestResultsTable');
    
    if (!results || results.length === 0) {
        container.innerHTML = '<p class="text-muted text-center p-5">暂无回测记录</p>';
        return;
    }
    
    let html = `
        <div class="table-responsive">
            <table class="table table-striped table-hover">
                <thead>
                    <tr>
                        <th>会话名称</th>
                        <th>时间范围</th>
                        <th>交易笔数</th>
                        <th>胜率</th>
                        <th>总收益</th>
                        <th>收益率</th>
                        <th>夏普比率</th>
                        <th>最大回撤</th>
                        <th>状态</th>
                        <th>操作</th>
                    </tr>
                </thead>
                <tbody>
    `;
    
    results.forEach(result => {
        const startTime = new Date(result.start_time).toLocaleDateString('zh-CN');
        const endTime = new Date(result.end_time).toLocaleDateString('zh-CN');
        const winRate = result.total_trades > 0 ? 
            (result.winning_trades / (result.winning_trades + result.losing_trades) * 100).toFixed(1) : '0';
        const pnlClass = result.total_pnl >= 0 ? 'text-success' : 'text-danger';
        const returnPct = (result.total_return_pct * 100).toFixed(2);
        const statusBadge = result.status === 'completed' ? 
            '<span class="badge bg-success">完成</span>' : 
            '<span class="badge bg-warning">进行中</span>';
        
        html += `
            <tr>
                <td>${result.session_name || result.session_id}</td>
                <td>${startTime} ~ ${endTime}</td>
                <td>${result.total_trades}</td>
                <td>${winRate}%</td>
                <td class="${pnlClass}">${result.total_pnl >= 0 ? '+' : ''}¥${result.total_pnl.toFixed(2)}</td>
                <td class="${pnlClass}">${returnPct}%</td>
                <td>${result.sharpe_ratio.toFixed(2)}</td>
                <td>${(result.max_drawdown * 100).toFixed(2)}%</td>
                <td>${statusBadge}</td>
                <td>
                    <button class="btn btn-sm btn-outline-primary me-1" onclick="viewBacktestDetail('${result.session_id}')" title="查看详情">
                        <i class="fas fa-eye"></i> 详情
                    </button>
                    <button class="btn btn-sm btn-outline-success" onclick="viewBacktestKline('${result.session_id}')" title="在K线图查看买卖点">
                        <i class="fas fa-chart-line"></i> K线图
                    </button>
                </td>
            </tr>
        `;
    });
    
    html += '</tbody></table></div>';
    container.innerHTML = html;
}

// 单日单标的回测 - 日期选择变化
function handleSingleSymbolDateChange() {
    const dateInput = document.getElementById('singleSymbolBacktestDate');
    const symbolSelect = document.getElementById('singleSymbolBacktestSymbol');
    const backtestBtn = document.getElementById('singleSymbolBacktestBtn');
    const infoDiv = document.getElementById('singleSymbolBacktestInfo');
    const infoText = document.getElementById('singleSymbolBacktestInfoText');
    
    const date = dateInput ? dateInput.value.trim() : '';
    
    if (!date) {
        symbolSelect.disabled = true;
        symbolSelect.innerHTML = '<option value="">请先选择日期</option>';
        backtestBtn.disabled = true;
        infoDiv.classList.add('d-none');
        return;
    }
    
    // 显示加载状态
    symbolSelect.disabled = true;
    symbolSelect.innerHTML = '<option value="">加载中...</option>';
    backtestBtn.disabled = true;
    infoDiv.classList.remove('d-none');
    infoDiv.className = 'alert alert-info';
    infoText.textContent = '正在加载标的列表...';
    
    // 获取该日期的标的列表
    fetch(`/api/backtest/symbols-by-date?date=${date}`)
        .then(res => res.json())
        .then(data => {
            if (data.success && data.symbols && data.symbols.length > 0) {
                // 填充标的列表
                symbolSelect.innerHTML = '<option value="">请选择标的</option>';
                data.symbols.forEach(symbol => {
                    const option = document.createElement('option');
                    option.value = symbol.symbol;
                    const label = `${symbol.symbol} (信号:${symbol.signal_count}, 买入:${symbol.buy_count}, 卖出:${symbol.sell_count}, 最高分:${symbol.max_score.toFixed(1)})`;
                    option.textContent = label;
                    option.dataset.hasSignals = symbol.has_signals;
                    symbolSelect.appendChild(option);
                });
                
                symbolSelect.disabled = false;
                infoDiv.className = 'alert alert-success';
                infoText.textContent = `找到 ${data.count} 个标的，共 ${data.symbols.reduce((sum, s) => sum + s.signal_count, 0)} 条信号`;
            } else {
                symbolSelect.innerHTML = '<option value="">该日期无标的数据</option>';
                symbolSelect.disabled = true;
                backtestBtn.disabled = true;
                infoDiv.className = 'alert alert-warning';
                infoText.textContent = '该日期没有标的数据，可以点击"生成信号"按钮调用Module8生成';
            }
        })
        .catch(err => {
            console.error('加载标的列表失败:', err);
            symbolSelect.innerHTML = '<option value="">加载失败</option>';
            symbolSelect.disabled = true;
            backtestBtn.disabled = true;
            infoDiv.className = 'alert alert-danger';
            infoText.textContent = '加载标的列表失败: ' + err.message;
        });
}

// 监听标的选择变化
document.addEventListener('DOMContentLoaded', function() {
    const symbolSelect = document.getElementById('singleSymbolBacktestSymbol');
    const backtestBtn = document.getElementById('singleSymbolBacktestBtn');
    
    if (symbolSelect) {
        symbolSelect.addEventListener('change', function() {
            const symbol = this.value;
            backtestBtn.disabled = !symbol;
        });
    }
});

// 单日单标的回测 - 执行回测
function handleSingleSymbolBacktest() {
    const dateInput = document.getElementById('singleSymbolBacktestDate');
    const symbolSelect = document.getElementById('singleSymbolBacktestSymbol');
    const minScoreInput = document.getElementById('singleSymbolBacktestMinScore');
    const maxPositionsInput = document.getElementById('singleSymbolBacktestMaxPositions');
    const backtestBtn = document.getElementById('singleSymbolBacktestBtn');
    const infoDiv = document.getElementById('singleSymbolBacktestInfo');
    const infoText = document.getElementById('singleSymbolBacktestInfoText');
    
    const date = dateInput ? dateInput.value.trim() : '';
    const symbol = symbolSelect ? symbolSelect.value.trim() : '';
    const minScore = parseFloat(minScoreInput ? minScoreInput.value : 70);
    const maxPositions = parseInt(maxPositionsInput ? maxPositionsInput.value : 5);
    
    if (!date || !symbol) {
        showNotification('请选择日期和标的', 'warning');
        return;
    }
    
    // 检查是否有信号
    const selectedOption = symbolSelect.options[symbolSelect.selectedIndex];
    const hasSignals = selectedOption && selectedOption.dataset.hasSignals === 'true';
    
    if (!hasSignals) {
        // 如果没有信号，询问是否生成
        if (confirm(`标的 ${symbol} 在 ${date} 没有信号数据。是否调用Module8生成信号？`)) {
            generateSignalsForSymbol(date, symbol).then(success => {
                if (success) {
                    // 重新加载标的列表
                    handleSingleSymbolDateChange();
                    // 自动选择该标的
                    setTimeout(() => {
                        symbolSelect.value = symbol;
                        symbolSelect.dispatchEvent(new Event('change'));
                        // 执行回测
                        executeSingleSymbolBacktest(date, symbol, minScore, maxPositions);
                    }, 1000);
                }
            });
        }
        return;
    }
    
    // 执行回测
    executeSingleSymbolBacktest(date, symbol, minScore, maxPositions);
}

// 执行单标的回测
function executeSingleSymbolBacktest(date, symbol, minScore, maxPositions) {
    const backtestBtn = document.getElementById('singleSymbolBacktestBtn');
    const originalText = backtestBtn.innerHTML;
    
    backtestBtn.disabled = true;
    backtestBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 回测中...';
    
    showNotification(`开始执行 ${symbol} 在 ${date} 的回测`, 'info');
    showBacktestProgress();
    
    const params = {
        start_date: date,
        end_date: date,
        min_score: minScore,
        max_positions: maxPositions,
        symbol: symbol  // 传入标的参数
    };
    
    console.log('执行单标的回测，参数:', params);
    
    fetch('/api/backtest/run', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify(params)
    })
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                if (data.async) {
                    console.log('单标的回测任务已启动，开始轮询状态...');
                    startBacktestPolling();
                } else {
                    handleBacktestComplete(data);
                }
            } else {
                showDetailedError(data.message, data.stats);
                stopBacktestPolling();
                backtestBtn.disabled = false;
                backtestBtn.innerHTML = originalText;
            }
        })
        .catch(err => {
            console.error('执行单标的回测失败:', err);
            showNotification('回测执行失败，请检查网络连接', 'error');
            stopBacktestPolling();
            backtestBtn.disabled = false;
            backtestBtn.innerHTML = originalText;
        });
}

// 调用Module8生成信号
function generateSignalsForSymbol(date, symbol) {
    return new Promise((resolve) => {
        const infoDiv = document.getElementById('singleSymbolBacktestInfo');
        const infoText = document.getElementById('singleSymbolBacktestInfoText');
        
        infoDiv.classList.remove('d-none');
        infoDiv.className = 'alert alert-info';
        infoText.textContent = `正在为 ${symbol} 生成 ${date} 的信号...`;
        
        fetch('/api/backtest/generate-signals', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                date: date,
                symbol: symbol
            })
        })
            .then(res => res.json())
            .then(data => {
                if (data.success) {
                    infoDiv.className = 'alert alert-success';
                    infoText.textContent = data.message + ` (生成 ${data.generated_count || 0} 条信号)`;
                    showNotification(data.message, 'success');
                    resolve(true);
                } else {
                    infoDiv.className = 'alert alert-danger';
                    infoText.textContent = '生成信号失败: ' + data.message;
                    showNotification('生成信号失败: ' + data.message, 'error');
                    resolve(false);
                }
            })
            .catch(err => {
                console.error('生成信号失败:', err);
                infoDiv.className = 'alert alert-danger';
                infoText.textContent = '生成信号失败: ' + err.message;
                showNotification('生成信号失败: ' + err.message, 'error');
                resolve(false);
            });
    });
}

// 快速单日回测
function handleQuickBacktest() {
    const dateInput = document.getElementById('quickBacktestDate');
    const date = dateInput ? dateInput.value.trim() : '';
    const minScore = parseFloat(document.getElementById('quickBacktestMinScore').value) || 70;
    const maxPositions = parseInt(document.getElementById('quickBacktestMaxPositions').value) || 5;
    
    // 调试日志
    console.log('handleQuickBacktest - 获取到的值:');
    console.log('  date:', date, 'type:', typeof date);
    console.log('  minScore:', minScore);
    console.log('  maxPositions:', maxPositions);
    
    if (!date) {
        showNotification('请选择日期', 'warning');
        return;
    }
    
    // 验证日期格式
    const dateRegex = /^\d{4}-\d{2}-\d{2}$/;
    if (!dateRegex.test(date)) {
        showNotification('日期格式错误，应为 YYYY-MM-DD', 'warning');
        return;
    }
    
    const params = {
        start_date: date,
        end_date: date,
        min_score: minScore,
        max_positions: maxPositions
    };
    
    console.log('handleQuickBacktest - 发送参数:', params);
    
    runBacktest(params);
}

// 查看回测详情
function viewBacktestDetail(sessionId) {
    // 切换到收益分析标签页，并加载该会话的数据
    const perfTab = document.getElementById('performance-tab');
    const tab = new bootstrap.Tab(perfTab);
    tab.show();
    
    // 加载该会话的收益分析数据
    setTimeout(() => {
        loadSessionPerformance(sessionId);
    }, 300);
}

// 查看回测K线图（跳转到Module 5）
function viewBacktestKline(sessionId) {
    // 跳转到Module 5，并传递session_id参数
    const module5Url = `http://localhost:8005/?backtest_session=${sessionId}`;
    window.open(module5Url, '_blank');
}

// 加载指定会话的收益数据
function loadSessionPerformance(sessionId) {
    // 这里可以扩展为加载指定会话的详细数据
    showNotification(`正在加载会话 ${sessionId} 的详细数据...`, 'info');
    
    // TODO: 实现加载指定会话数据的逻辑
    // 需要修改 performance.js 中的 API 调用，传入 session_id 参数
}

// 加载数据统计信息
function loadDataStats() {
    fetch('/api/backtest/data-stats')
        .then(res => res.json())
        .then(data => {
            if (data.success && data.stats) {
                displayDataStats(data.stats);
            }
        })
        .catch(err => {
            console.error('加载数据统计失败:', err);
        });
}

// 显示数据统计信息
function displayDataStats(stats) {
    const container = document.querySelector('#backtestForm').parentElement.parentElement;
    const existingStats = container.querySelector('.data-stats-card');
    if (existingStats) {
        existingStats.remove();
    }
    
    if (!stats.available_for_backtest) {
        const noDataHtml = `
            <div class="alert alert-warning data-stats-card mt-3">
                <h5 class="alert-heading"><i class="fas fa-exclamation-triangle"></i> 暂无历史信号数据</h5>
                <hr>
                <p class="mb-2">数据库中没有历史信号记录，无法执行回测。</p>
                <p class="mb-2"><strong>建议操作：</strong></p>
                <ol class="mb-0">
                    <li>运行批量处理脚本生成历史信号：
                        <br><code>cd src/module8_surge_predictor</code>
                        <br><code>python generate_historical_signals.py --days 30</code>
                    </li>
                    <li>或启动 Module8 实时打分系统积累新数据</li>
                </ol>
            </div>
        `;
        container.insertAdjacentHTML('beforeend', noDataHtml);
    } else {
        const statsHtml = `
            <div class="alert alert-info data-stats-card mt-3">
                <h6 class="alert-heading"><i class="fas fa-database"></i> 可用数据统计</h6>
                <div class="row small mt-2">
                    <div class="col-md-3">
                        <strong>总信号数:</strong> ${stats.total_signals.toLocaleString()} 条
                    </div>
                    <div class="col-md-3">
                        <strong>标的数量:</strong> ${stats.symbols_count} 个
                    </div>
                    <div class="col-md-3">
                        <strong>时间范围:</strong> ${stats.date_range.min || 'N/A'} ~ ${stats.date_range.max || 'N/A'}
                    </div>
                    <div class="col-md-3">
                        <strong>平均得分:</strong> ${stats.avg_score ? stats.avg_score.toFixed(1) : 'N/A'}
                    </div>
                </div>
                <div class="row small mt-2">
                    <div class="col-md-3">
                        <strong>买入信号:</strong> ${stats.buy_signals.toLocaleString()} 条
                    </div>
                    <div class="col-md-3">
                        <strong>卖出信号:</strong> ${stats.sell_signals.toLocaleString()} 条
                    </div>
                </div>
            </div>
        `;
        container.insertAdjacentHTML('beforeend', statsHtml);
    }
}

// 显示详细错误信息
function showDetailedError(message, stats) {
    const formContainer = document.querySelector('#backtestForm').parentElement.parentElement;
    const existingError = formContainer.querySelector('.alert-danger');
    if (existingError) {
        existingError.remove();
    }
    
    // 将换行符转换为HTML格式
    const formattedMessage = message.replace(/\n/g, '<br>');
    
    const errorHtml = `
        <div class="alert alert-danger alert-dismissible fade show mt-3" role="alert">
            <h5 class="alert-heading"><i class="fas fa-times-circle"></i> 回测失败</h5>
            <hr>
            <div style="white-space: pre-wrap;">${formattedMessage}</div>
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
        </div>
    `;
    
    formContainer.insertAdjacentHTML('afterend', errorHtml);
    
    // 也显示一个简短的通知
    showNotification('回测失败，请查看详细信息', 'error');
}

// 显示通知
function showNotification(message, type = 'info') {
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
        max-width: 400px;
    `;
    notification.textContent = message;
    
    document.body.appendChild(notification);
    
    setTimeout(() => {
        notification.style.animation = 'slideOut 0.3s ease-out';
        setTimeout(() => {
            if (notification.parentNode) {
                document.body.removeChild(notification);
            }
        }, 300);
    }, 3000);
}

