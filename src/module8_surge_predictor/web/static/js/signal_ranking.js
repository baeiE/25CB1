/**
 * 信号排名页面 JavaScript
 */

let autoRefreshTimer = null;
let currentData = [];

/**
 * 页面加载时初始化
 */
$(document).ready(function() {
    // 加载排名数据
    loadRanking();
    
    // 绑定筛选器变化事件
    $('#minScoreSelect, #signalTypeSelect, #limitSelect').on('change', function() {
        loadRanking();
    });
    
    // 绑定自动刷新开关
    $('#autoRefreshSwitch').on('change', function() {
        if (this.checked) {
            startAutoRefresh();
            $('#autoRefreshLabel').text('已开启');
        } else {
            stopAutoRefresh();
            $('#autoRefreshLabel').text('已关闭');
        }
    });
    
    // 刷新间隔变化
    $('#refreshIntervalSelect').on('change', function() {
        if ($('#autoRefreshSwitch').is(':checked')) {
            startAutoRefresh();
        }
    });
    
    // 启动自动刷新（默认开启）
    startAutoRefresh();
});

/**
 * 加载排名数据
 */
async function loadRanking() {
    try {
        // 显示刷新指示器
        $('#refreshIndicator').addClass('show');
        
        // 获取筛选参数
        const minScore = $('#minScoreSelect').val();
        const signalType = $('#signalTypeSelect').val();
        const limit = $('#limitSelect').val();
        
        // 请求API
        const response = await fetch(`/api/signals/today-ranking?min_score=${minScore}&signal_type=${signalType}&limit=${limit}`);
        const result = await response.json();
        
        if (result.status === 'success') {
            currentData = result.data;
            renderRanking(result);
            updateStatistics(result);
            updateTradingTimeIndicator(result.is_trading_time);
        } else {
            showError(result.message || '加载失败');
        }
    } catch (error) {
        console.error('加载排名失败:', error);
        showError('网络错误，请检查服务是否运行');
    } finally {
        // 隐藏刷新指示器
        setTimeout(() => {
            $('#refreshIndicator').removeClass('show');
        }, 500);
    }
}

/**
 * 渲染排名列表
 */
function renderRanking(result) {
    const container = $('#rankingTable');
    
    if (!result.data || result.data.length === 0) {
        // 检查得分引擎状态
        checkScoringEngineStatus().then(engineStatus => {
            let message = '';
            let actions = '';
            
            if (!engineStatus.is_running) {
                // 引擎未运行
                message = `
                    <div style="font-size: 4em;">⚠️</div>
                    <h4>得分引擎未运行</h4>
                    <p class="text-danger">
                        得分计算引擎尚未启动，无法计算标的综合得分
                    </p>
                `;
                actions = `
                    <button class="btn btn-primary btn-lg mt-3" onclick="startScoringEngine()">
                        🚀 启动得分引擎
                    </button>
                `;
            } else if (!result.is_trading_time) {
                // 非交易时间
                message = `
                    <div style="font-size: 4em;">🌙</div>
                    <h4>当前非交易时间</h4>
                    <p class="text-muted">
                        得分引擎仅在交易时间（09:30-11:30, 13:00-15:00）内计算得分
                    </p>
                    <p class="text-muted small">
                        下次交易时间系统将自动计算
                    </p>
                `;
            } else {
                // 交易时间内但无数据
                message = `
                    <div style="font-size: 4em;">📊</div>
                    <h4>暂无符合条件的信号</h4>
                    <p class="text-muted">
                        得分引擎正在运行，但暂无满足条件的信号
                    </p>
                    <p class="text-muted small">
                        可能原因：<br>
                        1. Module2 数据采集中断或无数据<br>
                        2. Module3 因子计算未运行<br>
                        3. 标的暂时无符合阈值的信号<br>
                        <br>
                        <strong>💡 提示：</strong>检查 Module2/Module3 是否正常运行
                    </p>
                `;
                actions = `
                    <button class="btn btn-outline-primary mt-3" onclick="loadRanking()">
                        🔄 刷新数据
                    </button>
                    <a href="/console" class="btn btn-outline-secondary mt-3 ms-2">
                        🔧 系统控制台
                    </a>
                `;
            }
            
            container.html(`
                <div class="no-data-message">
                    ${message}
                    ${actions}
                </div>
            `);
        });
        return;
    }
    
    let html = '';
    result.data.forEach((item, index) => {
        const rank = index + 1;
        const rankClass = rank === 1 ? 'top1' : rank === 2 ? 'top2' : rank === 3 ? 'top3' : '';
        const probClass = item.probability >= 0.8 ? 'high' : item.probability >= 0.6 ? 'medium' : 'low';
        
        // 判断是否为待计算状态
        const isPending = item.status === 'pending' || item.composite_score === 0;
        const statusBadge = isPending ? '<span class="badge bg-warning text-dark ms-2">待计算</span>' : '';
        
        html += `
            <div class="ranking-row ${!hasSignal ? 'row-no-signal' : isFiltered ? 'row-filtered' : ''}" 
                 onclick="${hasSignal && !isPending ? `showDetail('${item.symbol}', ${index})` : 'void(0)'}">
                <div class="row align-items-center">
                    <div class="col-auto">
                        <div class="rank-number ${rankClass}">#${rank}</div>
                    </div>
                    <div class="col-md-2">
                        <div class="symbol-name">${item.symbol}${statusBadge}</div>
                        <div class="text-muted small">
                            ${item.timestamp ? formatTime(item.timestamp) : '--'}
                        </div>
                    </div>
                    <div class="col-md-2">
                        <div class="score-display" style="${!hasSignal || isPending ? 'opacity: 0.3; color: #999;' : ''}">
                            ${hasSignal && !isPending ? item.composite_score.toFixed(1) : '--'}
                        </div>
                        <div class="score-bar">
                            <div class="score-bar-fill" style="width: ${hasSignal ? item.composite_score : 0}%; ${!hasSignal || isPending ? 'background: #ccc;' : ''}"></div>
                        </div>
                    </div>
                    <div class="col-md-2">
                        ${!hasSignal || isPending ? 
                            '<span class="badge bg-secondary">无信号</span>' :
                            `<span class="probability-badge ${probClass}">
                                ${item.signal_type} ${(item.probability * 100).toFixed(1)}%
                            </span>`
                        }
                    </div>
                    <div class="col-md-2">
                        <div class="text-muted small">当前价格</div>
                        <div class="fw-bold">${item.current_price ? '¥' + item.current_price.toFixed(2) : '-'}</div>
                    </div>
                    <div class="col-md-3">
                        ${!isPending ? `
                            <button class="btn btn-sm btn-outline-primary" onclick="showDetail('${item.symbol}', ${index}); event.stopPropagation();">
                                📊 查看详情
                            </button>
                            <button class="btn btn-sm btn-outline-success ms-2" onclick="runBacktest('${item.symbol}'); event.stopPropagation();">
                                🔬 回测
                            </button>
                        ` : `
                            <span class="text-muted small">得分计算中...</span>
                        `}
                    </div>
                </div>
            </div>
        `;
    });
    
    container.html(html);
}

/**
 * 更新统计信息
 */
function updateStatistics(result) {
    if (!result.data || result.data.length === 0) {
        $('#totalSignals').text('0');
        $('#avgScore').text('0');
        $('#maxScore').text('0');
        $('#lastUpdate').text('-');
        return;
    }
    
    const scores = result.data.map(item => item.composite_score);
    const avgScore = scores.reduce((a, b) => a + b, 0) / scores.length;
    const maxScore = Math.max(...scores);
    
    $('#totalSignals').text(result.count);
    $('#avgScore').text(avgScore.toFixed(1));
    $('#maxScore').text(maxScore.toFixed(1));
    $('#lastUpdate').text(new Date().toLocaleTimeString('zh-CN'));
}

/**
 * 更新交易时间指示器
 */
function updateTradingTimeIndicator(isTradingTime) {
    const indicator = $('#tradingTimeIndicator');
    
    if (isTradingTime) {
        indicator.removeClass('inactive').addClass('active');
        indicator.text('🟢 交易中');
    } else {
        indicator.removeClass('active').addClass('inactive');
        indicator.text('⚫ 非交易时间');
    }
}

/**
 * 显示详情
 */
function showDetail(symbol, index) {
    const item = currentData[index];
    
    $('#modalTitle').text(`${symbol} - 信号详情`);
    
    let breakdownHtml = '';
    if (item.score_breakdown) {
        for (const [key, value] of Object.entries(item.score_breakdown)) {
            const label = getBreakdownLabel(key);
            const percentage = (value / item.composite_score * 100).toFixed(1);
            breakdownHtml += `
                <div class="row mb-2">
                    <div class="col-6">${label}</div>
                    <div class="col-3 text-end">${value.toFixed(2)}</div>
                    <div class="col-3 text-end text-muted">${percentage}%</div>
                </div>
            `;
        }
    }
    
    const modalBody = `
        <div class="row mb-4">
            <div class="col-md-6">
                <h5>综合得分</h5>
                <div class="score-display" style="font-size: 3em;">${item.composite_score.toFixed(1)}</div>
            </div>
            <div class="col-md-6">
                <h5>信号信息</h5>
                <p><strong>类型：</strong>${item.signal_type}</p>
                <p><strong>概率：</strong>${(item.probability * 100).toFixed(1)}%</p>
                <p><strong>时间：</strong>${formatDateTime(item.timestamp)}</p>
                <p><strong>价格：</strong>${item.current_price ? '¥' + item.current_price.toFixed(2) : '-'}</p>
            </div>
        </div>
        
        <h5>得分明细</h5>
        <div class="mb-4">
            ${breakdownHtml || '<p class="text-muted">暂无明细数据</p>'}
        </div>
        
        <div id="radarChart" style="width: 100%; height: 400px;"></div>
        
        <div class="mt-4">
            <button class="btn btn-primary" onclick="runBacktest('${symbol}')">运行回测</button>
            <button class="btn btn-secondary" onclick="closeDetailModal()">关闭</button>
        </div>
    `;
    
    $('#modalBody').html(modalBody);
    $('#detailModal').addClass('show');
    
    // 绘制雷达图
    if (item.score_breakdown) {
        drawRadarChart(item.score_breakdown);
    }
}

/**
 * 关闭详情模态框
 */
function closeDetailModal() {
    $('#detailModal').removeClass('show');
}

/**
 * 绘制雷达图
 */
function drawRadarChart(breakdown) {
    const chart = echarts.init(document.getElementById('radarChart'));
    
    const labels = Object.keys(breakdown).map(key => getBreakdownLabel(key));
    const values = Object.values(breakdown);
    
    const option = {
        title: {
            text: '得分组成雷达图'
        },
        radar: {
            indicator: labels.map(label => ({ name: label, max: 50 }))
        },
        series: [{
            type: 'radar',
            data: [{
                value: values,
                name: '得分分布'
            }],
            areaStyle: {
                opacity: 0.3
            }
        }]
    };
    
    chart.setOption(option);
}

/**
 * 获取得分明细标签
 */
function getBreakdownLabel(key) {
    const labels = {
        'model_confidence': '模型置信度',
        'price_momentum': '价格动能',
        'volume': '量能特征',
        'order_flow': '订单流',
        'surge_factors': '拉升因子',
        'sentiment': '市场情绪'
    };
    return labels[key] || key;
}

/**
 * 运行回测
 */
function runBacktest(symbol) {
    // 跳转到回测页面
    window.location.href = `/backtest?symbols=${symbol}`;
}

/**
 * 启动自动刷新
 */
function startAutoRefresh() {
    stopAutoRefresh();
    
    const interval = parseInt($('#refreshIntervalSelect').val()) * 1000;
    
    autoRefreshTimer = setInterval(() => {
        loadRanking();
    }, interval);
}

/**
 * 停止自动刷新
 */
function stopAutoRefresh() {
    if (autoRefreshTimer) {
        clearInterval(autoRefreshTimer);
        autoRefreshTimer = null;
    }
}

/**
 * 显示错误
 */
function showError(message) {
    $('#rankingTable').html(`
        <div class="no-data-message">
            <div style="font-size: 4em;">⚠️</div>
            <h4>加载失败</h4>
            <p class="text-danger">${message}</p>
            <button class="btn btn-primary mt-3" onclick="loadRanking()">重试</button>
        </div>
    `);
}

/**
 * 格式化时间
 */
function formatTime(timestamp) {
    if (!timestamp) return '-';
    const date = new Date(timestamp);
    return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
}

/**
 * 格式化日期时间
 */
function formatDateTime(timestamp) {
    if (!timestamp) return '-';
    const date = new Date(timestamp);
    return date.toLocaleString('zh-CN');
}

/**
 * 检查得分引擎状态
 */
async function checkScoringEngineStatus() {
    try {
        const response = await fetch('/api/signals/scoring-status');
        const result = await response.json();
        
        if (result.status === 'success') {
            return result.scoring || { is_running: false };
        }
        return { is_running: false };
    } catch (error) {
        console.error('检查得分引擎状态失败:', error);
        return { is_running: false };
    }
}

/**
 * 启动得分引擎
 */
async function startScoringEngine() {
    try {
        const response = await fetch('/api/signals/start-scoring', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            }
        });
        
        const result = await response.json();
        
        if (result.status === 'success') {
            alert('✓ 得分引擎已启动！\n\n请等待30秒后刷新页面查看数据。');
            
            // 30秒后自动刷新
            setTimeout(() => {
                loadRanking();
            }, 30000);
        } else {
            alert('✗ 启动失败: ' + result.message);
        }
    } catch (error) {
        console.error('启动得分引擎失败:', error);
        alert('✗ 启动失败: 网络错误');
    }
}

