// trading_signals.js - 信号监控与回测综合页面

// 全局状态
let currentSignals = [];
let currentBacktestId = null;
let selectedSymbols = new Set();
let expandedSymbols = new Set();
let scoreMap = {};  // 存储标的得分映射

// Module6集成状态 (新增)
let module6Available = false;

// 策略预设配置
const STRATEGY_PRESETS = {
    conservative: {
        name: '保守策略',
        surgeThreshold: 0.80,
        endThreshold: 0.70,
        stopLoss: -1.0,
        maxPosition: 20,
        description: '拉升阈值0.80 | 结束阈值0.70 | 止损-1% | 最大仓位20%'
    },
    balanced: {
        name: '平衡策略',
        surgeThreshold: 0.70,
        endThreshold: 0.60,
        stopLoss: -1.5,
        maxPosition: 30,
        description: '拉升阈值0.70 | 结束阈值0.60 | 止损-1.5% | 最大仓位30%'
    },
    aggressive: {
        name: '激进策略',
        surgeThreshold: 0.60,
        endThreshold: 0.50,
        stopLoss: -2.0,
        maxPosition: 40,
        description: '拉升阈值0.60 | 结束阈值0.50 | 止损-2% | 最大仓位40%'
    },
    custom: {
        name: '自定义策略',
        description: '手动调整参数以适应您的风险偏好'
    }
};

// 检查Module6连接状态 (新增)
async function checkModule6Status() {
    try {
        const response = await fetch('http://localhost:8006/api/status', {
            method: 'GET',
            mode: 'cors'
        });
        
        if (response.ok) {
            const data = await response.json();
            module6Available = data.success;
            
            if (module6Available) {
                document.getElementById('module6Connected').style.display = 'block';
                document.getElementById('module6Disconnected').style.display = 'none';
                document.getElementById('module6StatusBadge').textContent = '✓ 已连接';
                document.getElementById('module6StatusBadge').style.background = '#28a745';
                
                // 更新统计信息
                const stats = data.data || {};
                document.getElementById('module6Stats').textContent = 
                    `持仓: ${stats.positions_count || 0} | 今日交易: ${stats.today_trades || 0}`;
            } else {
                showModule6Disconnected();
            }
        } else {
            showModule6Disconnected();
        }
    } catch (error) {
        showModule6Disconnected();
    }
}

function showModule6Disconnected() {
    module6Available = false;
    document.getElementById('module6Connected').style.display = 'none';
    document.getElementById('module6Disconnected').style.display = 'block';
    document.getElementById('module6StatusBadge').textContent = '✗ 未连接';
    document.getElementById('module6StatusBadge').style.background = '#dc3545';
}

// 在Module6上执行交易 (新增)
async function executeTradeOnModule6(symbol, signalType, score, confidence, price) {
    if (!module6Available) {
        alert('Module6未连接，无法执行模拟交易！\n请先启动Module6服务 (端口8006)');
        return;
    }
    
    if (!confirm(`确定要在Module6上执行模拟交易吗？\n\n标的: ${symbol}\n类型: ${signalType}\n得分: ${score.toFixed(1)}\n置信度: ${(confidence * 100).toFixed(1)}%`)) {
        return;
    }
    
    try {
        const response = await fetch('http://localhost:8006/api/execute_signal', {
            method: 'POST',
            mode: 'cors',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                symbol: symbol,
                signal_type: signalType,
                score: score,
                confidence: confidence,
                price: price
            })
        });
        
        const data = await response.json();
        
        if (data.success) {
            alert(`✓ 模拟交易已执行\n\n${signalType} ${symbol}\n请在Module6查看详情`);
            // 刷新Module6状态
            checkModule6Status();
        } else {
            alert(`✗ 交易执行失败\n\n${data.message || '未知错误'}`);
        }
    } catch (error) {
        console.error('执行Module6交易失败:', error);
        alert('无法连接到Module6，请检查服务是否运行');
    }
}

/**
 * 快捷查询：今日
 */
function queryToday() {
    const today = new Date();
    document.getElementById('startDate').valueAsDate = today;
    document.getElementById('endDate').valueAsDate = today;
    loadSignals();
}

/**
 * 快捷查询：昨日
 */
function queryYesterday() {
    const yesterday = new Date();
    yesterday.setDate(yesterday.getDate() - 1);
    document.getElementById('startDate').valueAsDate = yesterday;
    document.getElementById('endDate').valueAsDate = yesterday;
    loadSignals();
}

/**
 * 快捷查询：本周
 */
function queryThisWeek() {
    const today = new Date();
    const firstDayOfWeek = new Date(today);
    // 获取本周一
    const day = today.getDay();
    const diff = today.getDate() - day + (day === 0 ? -6 : 1); // 调整为周一
    firstDayOfWeek.setDate(diff);
    
    document.getElementById('startDate').valueAsDate = firstDayOfWeek;
    document.getElementById('endDate').valueAsDate = today;
    loadSignals();
}

/**
 * 查询指定单日
 */
function querySingleDay(date) {
    const targetDate = new Date(date);
    document.getElementById('startDate').valueAsDate = targetDate;
    document.getElementById('endDate').valueAsDate = targetDate;
    loadSignals();
}

/**
 * 策略切换处理
 */
function onStrategyChange() {
    const strategyKey = document.getElementById('strategySelect').value;
    const strategy = STRATEGY_PRESETS[strategyKey];
    
    if (!strategy) return;
    
    // 更新策略描述
    document.getElementById('strategyDesc').textContent = strategy.description;
    
    // 如果不是自定义策略，自动填充参数
    if (strategyKey !== 'custom') {
        document.getElementById('surgeThreshold').value = strategy.surgeThreshold;
        document.getElementById('endThreshold').value = strategy.endThreshold;
        document.getElementById('stopLoss').value = strategy.stopLoss;
        document.getElementById('maxPosition').value = strategy.maxPosition;
        
        // 禁用输入框（非自定义策略）
        document.getElementById('surgeThreshold').disabled = false;
        document.getElementById('endThreshold').disabled = false;
        document.getElementById('stopLoss').disabled = false;
        document.getElementById('maxPosition').disabled = false;
    } else {
        // 自定义策略，启用所有输入框
        document.getElementById('surgeThreshold').disabled = false;
        document.getElementById('endThreshold').disabled = false;
        document.getElementById('stopLoss').disabled = false;
        document.getElementById('maxPosition').disabled = false;
    }
}

/**
 * 获取当前策略参数
 */
function getCurrentStrategyParams() {
    const strategyKey = document.getElementById('strategySelect').value;
    return {
        strategy_name: STRATEGY_PRESETS[strategyKey].name,
        strategy_key: strategyKey,
        surge_threshold: parseFloat(document.getElementById('surgeThreshold').value),
        end_threshold: parseFloat(document.getElementById('endThreshold').value),
        stop_loss: parseFloat(document.getElementById('stopLoss').value) / 100,
        max_position_pct: parseFloat(document.getElementById('maxPosition').value) / 100
    };
}

// 页面加载完成后初始化
document.addEventListener('DOMContentLoaded', function() {
    // 检查Module6状态
    checkModule6Status();
    setInterval(checkModule6Status, 10000);  // 每10秒检查一次
    
    // 设置默认日期为今天（从今天0点到现在）
    const today = new Date();
    
    document.getElementById('endDate').valueAsDate = today;
    document.getElementById('startDate').valueAsDate = today;
    
    // 绑定日期选择器change事件 - 支持单日点击查询
    document.getElementById('startDate').addEventListener('change', function() {
        // 如果用户点击选择了日期，自动将结束日期也设为该日期（单日查询）
        const startDate = this.valueAsDate;
        if (startDate) {
            document.getElementById('endDate').valueAsDate = startDate;
        }
        loadSignals();
    });
    document.getElementById('endDate').addEventListener('change', loadSignals);
    document.getElementById('signalType').addEventListener('change', loadSignals);
    
    // 自动加载初始数据
    loadSignals();
});

/**
 * 加载信号列表
 */
async function loadSignals() {
    const startDate = document.getElementById('startDate').value;
    const endDate = document.getElementById('endDate').value;
    const signalType = document.getElementById('signalType').value;
    const searchTerm = document.getElementById('symbolSearch').value.trim();
    
    if (!startDate || !endDate) {
        showError('请选择日期范围');
        return;
    }
    
    showLoading('signalsContainer');
    
    try {
        // 使用用户选择的日期调用grouped API
        const signalTypeParam = signalType ? `&signal_types=${signalType}` : '';
        const response = await fetch(`/api/signals/grouped?start_date=${startDate}&end_date=${endDate}${signalTypeParam}`);
        
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        
        const result = await response.json();
        
        if (result.status === 'success' && result.data && result.data.length > 0) {
            currentSignals = result.data;
            
            console.log(`✓ 加载了 ${currentSignals.length} 个标的（${startDate} 至 ${endDate}）`);
            
            // 过滤搜索结果
            let filteredSignals = currentSignals;
            if (searchTerm) {
                filteredSignals = currentSignals.filter(s => 
                    s.symbol && s.symbol.toLowerCase().includes(searchTerm.toLowerCase())
                );
            }
            
            if (filteredSignals.length === 0) {
                showNoDataMessage(`${startDate} 至 ${endDate} 期间无符合条件的标的`);
            } else {
                renderSignalsList(filteredSignals);
            }
        } else {
            // 没有数据时显示提示
            showNoDataMessage(`${startDate} 至 ${endDate} 期间暂无信号数据`);
        }
    } catch (error) {
        console.error('加载信号失败:', error);
        showError('加载信号失败: ' + error.message);
    }
}

/**
 * 显示无数据提示
 */
function showNoDataMessage() {
    const container = document.getElementById('signalsContainer');
    container.innerHTML = `
        <div class="empty-state">
            <div style="font-size: 3em; margin-bottom: 20px;">📊</div>
            <h4>暂无今日信号数据</h4>
            <p class="text-muted">可能的原因：</p>
            <ul style="text-align: left; display: inline-block; color: #666;">
                <li>当前非交易时间（交易时间：9:30-15:00）</li>
                <li>模型尚未生成今日预测</li>
                <li>得分引擎未启动</li>
                <li>数据库中暂无今日数据</li>
            </ul>
            <div class="mt-3">
                <button class="btn btn-primary" onclick="location.href='/signal-ranking'">
                    查看完整排名页面
                </button>
                <button class="btn btn-secondary ms-2" onclick="loadSignals()">
                    🔄 重新加载
                </button>
            </div>
        </div>
    `;
}

/**
 * 渲染信号列表
 */
function renderSignalsList(signals) {
    const container = document.getElementById('signalsContainer');
    
    if (signals.length === 0) {
        container.innerHTML = '<div class="empty-state"><p>没有找到符合条件的信号</p></div>';
        return;
    }
    
    // 按综合得分排序（从高到低），确保有得分的排在前面
    signals.sort((a, b) => {
        const scoreA = parseFloat(a.composite_score) || 0;
        const scoreB = parseFloat(b.composite_score) || 0;
        if (scoreB !== scoreA) {
            return scoreB - scoreA;
        }
        // 如果得分相同，按信号数量排序
        const totalA = a.total || (a.buy_count || 0) + (a.sell_count || 0);
        const totalB = b.total || (b.buy_count || 0) + (b.sell_count || 0);
        return totalB - totalA;
    });
    
    let html = '';
    signals.forEach((signal, index) => {
        const isExpanded = expandedSymbols.has(signal.symbol);
        const isSelected = selectedSymbols.has(signal.symbol);
        
        // 兼容两种API返回格式，优先使用直接字段
        const buyCount = parseInt(signal.buy_count) || parseInt(signal.stats?.buy) || 0;
        const sellCount = parseInt(signal.sell_count) || parseInt(signal.stats?.sell) || 0;
        const avgConf = parseFloat(signal.avg_confidence) || parseFloat(signal.stats?.avg_confidence) || 0;
        const totalCount = parseInt(signal.total) || buyCount + sellCount;
        
        // 得分显示 - 改进空值处理
        const score = parseFloat(signal.composite_score);
        const hasScore = !isNaN(score) && score > 0;
        const scoreClass = hasScore ? (score >= 80 ? 'high' : score >= 60 ? 'medium' : 'low') : 'low';
        const scoreDisplay = hasScore ? score.toFixed(1) : '-';
        
        // 价格显示 - 新增
        const price = parseFloat(signal.current_price);
        const hasPrice = !isNaN(price) && price > 0;
        const priceDisplay = hasPrice ? `¥${price.toFixed(2)}` : '-';
        
        // 置信度显示 - 改进格式化
        const confidenceDisplay = avgConf > 0 ? (avgConf * 100).toFixed(1) : '0.0';
        
        const rank = index + 1;
        const rankEmoji = rank === 1 ? '🥇' : rank === 2 ? '🥈' : rank === 3 ? '🥉' : '';
        
        html += `
            <div class="symbol-group">
                <div class="symbol-header ${isSelected ? 'active' : ''}" onclick="toggleSymbol('${signal.symbol}')">
                    <div style="display: flex; align-items: center; gap: 10px; flex: 1;">
                        ${rankEmoji ? `<span style="font-size: 1.2em;">${rankEmoji}</span>` : ''}
                        <strong>${signal.symbol}</strong>
                        ${hasPrice ? `<span style="color: #28a745; font-weight: bold; font-size: 1.05em;" title="当前价格">${priceDisplay}</span>` : ''}
                        <span class="score-badge ${scoreClass}" title="综合得分 (0-100)">
                            ${scoreDisplay}分
                        </span>
                        <span class="symbol-stats">
                            <span class="stat-badge buy">买 ${buyCount}</span>
                            <span class="stat-badge sell">卖 ${sellCount}</span>
                            <span style="color: #666;" title="平均置信度">置信度 ${confidenceDisplay}%</span>
                        </span>
                    </div>
                    <div style="display: flex; gap: 8px; align-items: center;">
                        ${buyCount > 0 ? `
                        <button class="btn btn-sm btn-success" 
                                onclick="event.stopPropagation(); executeTradeOnModule6('${signal.symbol}', 'BUY', ${hasScore ? score : 0}, ${avgConf}, ${hasPrice ? price : 0})"
                                title="在Module6执行模拟买入 (得分: ${scoreDisplay}, 价格: ${priceDisplay})"
                                ${!module6Available ? 'disabled' : ''}>
                            <i class="fas fa-shopping-cart"></i> 买
                        </button>
                        ` : ''}
                        ${sellCount > 0 ? `
                        <button class="btn btn-sm btn-danger" 
                                onclick="event.stopPropagation(); executeTradeOnModule6('${signal.symbol}', 'SELL', ${hasScore ? score : 0}, ${avgConf}, ${hasPrice ? price : 0})"
                                title="在Module6执行模拟卖出 (得分: ${scoreDisplay}, 价格: ${priceDisplay})"
                                ${!module6Available ? 'disabled' : ''}>
                            <i class="fas fa-times-circle"></i> 卖
                        </button>
                        ` : ''}
                        <input type="checkbox" 
                               onclick="event.stopPropagation(); toggleSelection('${signal.symbol}')" 
                               ${isSelected ? 'checked' : ''}
                               title="选择用于回测"
                               style="margin: 0 5px;">
                        <span style="margin-left: 5px; cursor: pointer;">${isExpanded ? '▼' : '▶'}</span>
                    </div>
                </div>
                <div class="signal-details ${isExpanded ? 'show' : ''}" id="details-${signal.symbol}">
                    <div class="loading-spinner">加载中...</div>
                </div>
            </div>
        `;
    });
    
    container.innerHTML = html;
}

/**
 * 切换标的展开/折叠
 */
async function toggleSymbol(symbol) {
    if (expandedSymbols.has(symbol)) {
        expandedSymbols.delete(symbol);
        document.getElementById(`details-${symbol}`).classList.remove('show');
    } else {
        expandedSymbols.add(symbol);
        document.getElementById(`details-${symbol}`).classList.add('show');
        
        // 加载详细信号
        await loadSignalDetails(symbol);
    }
}

/**
 * 加载标的的详细信号
 */
async function loadSignalDetails(symbol) {
    const startDate = document.getElementById('startDate').value;
    const endDate = document.getElementById('endDate').value;
    const container = document.getElementById(`details-${symbol}`);
    
    try {
        const response = await fetch(`/api/signals/detail/${symbol}?start_date=${startDate}&end_date=${endDate}`);
        const result = await response.json();
        
        if (result.status === 'success') {
            renderSignalDetails(symbol, result.signals);
        } else {
            container.innerHTML = '<p class="text-danger">加载失败</p>';
        }
    } catch (error) {
        console.error('加载信号详情失败:', error);
        container.innerHTML = '<p class="text-danger">加载失败: ' + error.message + '</p>';
    }
}

/**
 * 渲染信号详情
 */
function renderSignalDetails(symbol, signals) {
    const container = document.getElementById(`details-${symbol}`);
    
    if (signals.length === 0) {
        container.innerHTML = '<p class="text-muted">暂无详细信号</p>';
        return;
    }
    
    let html = '';
    signals.forEach(sig => {
        const typeClass = sig.type === 'BUY' ? 'buy' : 'sell';
        const probClass = sig.type === 'BUY' ? 'prob-buy' : 'prob-sell';
        const icon = sig.type === 'BUY' ? '🟢' : '🔴';
        const scoreClass = sig.score >= 80 ? 'high' : sig.score >= 60 ? 'medium' : 'low';
        
        html += `
            <div class="signal-item ${typeClass}">
                <div class="d-flex justify-content-between align-items-center" onclick="showFactorDetails('${symbol}', '${sig.timestamp}')">
                    <div>
                        <span class="signal-time">${formatDateTime(sig.timestamp)}</span>
                        <span style="margin-left: 10px;">${icon} ${sig.type}</span>
                        <span class="signal-prob ${probClass}" style="margin-left: 10px;">
                            ${(sig.probability * 100).toFixed(1)}%
                        </span>
                        ${sig.score !== undefined ? `
                            <span class="score-badge ${scoreClass}" style="margin-left: 10px;" title="综合得分">
                                ${sig.score.toFixed(1)}
                            </span>
                        ` : ''}
                    </div>
                    <div>
                        ${sig.price ? `¥${sig.price.toFixed(2)}` : '-'}
                    </div>
                </div>
                ${sig.pnl_if_acted !== null ? `
                    <div class="mt-1" style="font-size: 0.85em;">
                        实际盈亏: <span style="color: ${sig.pnl_if_acted >= 0 ? '#28a745' : '#dc3545'}">
                            ${sig.pnl_if_acted >= 0 ? '+' : ''}${sig.pnl_if_acted.toFixed(2)}
                        </span>
                    </div>
                ` : ''}
                ${module6Available ? `
                    <div class="mt-2">
                        <button class="btn btn-sm btn-${typeClass === 'buy' ? 'success' : 'danger'}" 
                            onclick="event.stopPropagation(); executeTradeOnModule6('${symbol}', '${sig.type}', ${sig.score || 0}, ${sig.probability}, ${sig.price || 0})">
                            <i class="fas fa-robot"></i> Module6 模拟${sig.type === 'BUY' ? '买入' : '卖出'}
                        </button>
                    </div>
                ` : ''}
            </div>
        `;
    });
    
    container.innerHTML = html;
}

/**
 * 显示因子详情（雷达图）
 */
async function showFactorDetails(symbol, timestamp) {
    try {
        // 查找对应的信号数据
        const startDate = document.getElementById('startDate').value;
        const endDate = document.getElementById('endDate').value;
        
        const response = await fetch(`/api/signals/detail/${symbol}?start_date=${startDate}&end_date=${endDate}`);
        const result = await response.json();
        
        if (result.status === 'success') {
            // 找到对应时间戳的信号
            const signal = result.signals.find(s => s.timestamp === timestamp);
            
            if (signal && signal.top_factors) {
                // 显示模态框
                const modal = new bootstrap.Modal(document.getElementById('factorModal'));
                modal.show();
                
                // 渲染因子雷达图
                setTimeout(() => {
                    renderFactorRadar(
                        'factorRadarChart',
                        signal.top_factors,
                        `${symbol} - ${formatDateTime(timestamp)} 因子分析`
                    );
                }, 100);
            } else {
                alert('该信号暂无因子详情');
            }
        }
    } catch (error) {
        console.error('加载因子详情失败:', error);
        alert('加载因子详情失败: ' + error.message);
    }
}

/**
 * 切换标的选择状态
 */
function toggleSelection(symbol) {
    if (selectedSymbols.has(symbol)) {
        selectedSymbols.delete(symbol);
    } else {
        selectedSymbols.add(symbol);
    }
    
    // 更新UI
    const header = document.querySelector(`[onclick="toggleSymbol('${symbol}')"]`);
    if (header) {
        header.classList.toggle('active', selectedSymbols.has(symbol));
    }
}

/**
 * 运行回测
 */
async function runBacktest() {
    if (selectedSymbols.size === 0) {
        alert('请至少选择一个标的进行回测');
        return;
    }
    
    const startDate = document.getElementById('startDate').value;
    const endDate = document.getElementById('endDate').value;
    
    // 获取策略参数
    const strategyParams = getCurrentStrategyParams();
    
    const btn = document.getElementById('backtestBtn');
    btn.disabled = true;
    btn.innerHTML = '⏳ 运行中...';
    
    try {
        const response = await fetch('/api/backtest/run', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                symbols: Array.from(selectedSymbols),
                start_date: startDate,
                end_date: endDate,
                strategy_name: strategyParams.strategy_name,
                strategy_key: strategyParams.strategy_key,
                surge_threshold: strategyParams.surge_threshold,
                end_threshold: strategyParams.end_threshold,
                stop_loss: strategyParams.stop_loss,
                max_position_pct: strategyParams.max_position_pct
            })
        });
        
        const result = await response.json();
        
        if (result.status === 'success') {
            currentBacktestId = result.backtest_id;
            await loadBacktestResults(result.backtest_id);
        } else {
            alert('回测失败: ' + (result.message || '未知错误'));
        }
    } catch (error) {
        console.error('回测失败:', error);
        alert('回测失败: ' + error.message);
    } finally {
        btn.disabled = false;
        btn.innerHTML = '▶️ 运行回测';
    }
}

/**
 * 加载回测结果
 */
async function loadBacktestResults(backtestId) {
    try {
        // 加载回测结果
        const response = await fetch(`/api/backtest/results/${backtestId}`);
        const result = await response.json();
        
        if (result.status === 'success') {
            const data = result.result;
            
            // 显示指标
            document.getElementById('totalReturn').textContent = 
                (data.metrics.total_return * 100).toFixed(2) + '%';
            document.getElementById('sharpeRatio').textContent = 
                data.metrics.sharpe_ratio ? data.metrics.sharpe_ratio.toFixed(2) : '-';
            
            // 显示权益曲线
            renderPnLCurve(data.pnl_curve);
            
            // 显示交易明细
            renderTradeList(data.trades, backtestId);
            
            // 显示结果面板
            document.getElementById('backtestResults').style.display = 'block';
            document.getElementById('backtestEmpty').style.display = 'none';
        }
    } catch (error) {
        console.error('加载回测结果失败:', error);
        alert('加载回测结果失败: ' + error.message);
    }
}

/**
 * 渲染权益曲线
 */
function renderPnLCurve(pnlData) {
    const chart = echarts.init(document.getElementById('pnlChart'));
    
    const timestamps = pnlData.map(d => formatDateTime(d.timestamp));
    const equity = pnlData.map(d => d.equity);
    
    const option = {
        tooltip: {
            trigger: 'axis',
            formatter: function(params) {
                return `${params[0].axisValue}<br/>权益: ¥${params[0].value.toFixed(2)}`;
            }
        },
        xAxis: {
            type: 'category',
            data: timestamps,
            axisLabel: {
                rotate: 45,
                interval: Math.floor(timestamps.length / 10)
            }
        },
        yAxis: {
            type: 'value',
            name: '权益 (元)',
            axisLabel: {
                formatter: '{value}'
            }
        },
        series: [{
            name: '权益',
            type: 'line',
            data: equity,
            smooth: true,
            lineStyle: {
                width: 2,
                color: '#007bff'
            },
            areaStyle: {
                color: {
                    type: 'linear',
                    x: 0,
                    y: 0,
                    x2: 0,
                    y2: 1,
                    colorStops: [{
                        offset: 0, color: 'rgba(0, 123, 255, 0.3)'
                    }, {
                        offset: 1, color: 'rgba(0, 123, 255, 0.05)'
                    }]
                }
            }
        }]
    };
    
    chart.setOption(option);
}

/**
 * 渲染交易明细
 */
function renderTradeList(trades, backtestId) {
    const container = document.getElementById('tradeList');
    
    if (trades.length === 0) {
        container.innerHTML = '<p class="text-muted">暂无交易记录</p>';
        return;
    }
    
    let html = '';
    trades.forEach((trade, index) => {
        const actionClass = trade.action === 'BUY' ? 'text-success' : 'text-danger';
        const icon = trade.action === 'BUY' ? '📈' : '📉';
        
        html += `
            <div class="trade-item" onclick="highlightSignal('${trade.symbol}', '${trade.timestamp}')">
                <div class="d-flex justify-content-between">
                    <span class="${actionClass}">
                        ${icon} ${trade.action} ${trade.symbol}
                    </span>
                    <span>¥${trade.price.toFixed(2)}</span>
                </div>
                <div class="d-flex justify-content-between mt-1" style="font-size: 0.85em; color: #666;">
                    <span>${formatDateTime(trade.timestamp)}</span>
                    ${trade.pnl !== undefined ? `
                        <span style="color: ${trade.pnl >= 0 ? '#28a745' : '#dc3545'}">
                            ${trade.pnl >= 0 ? '+' : ''}${trade.pnl.toFixed(2)} 
                            (${(trade.pnl_pct * 100).toFixed(2)}%)
                        </span>
                    ` : ''}
                </div>
            </div>
        `;
    });
    
    container.innerHTML = html;
}

/**
 * 高亮对应的信号
 */
function highlightSignal(symbol, timestamp) {
    // TODO: 实现信号高亮功能
    console.log('Highlight signal:', symbol, timestamp);
}

/**
 * 工具函数：格式化日期时间
 */
function formatDateTime(datetimeStr) {
    if (!datetimeStr) return '-';
    const date = new Date(datetimeStr);
    return `${date.getMonth()+1}/${date.getDate()} ${date.getHours().toString().padStart(2,'0')}:${date.getMinutes().toString().padStart(2,'0')}`;
}

/**
 * 显示加载状态
 */
function showLoading(containerId) {
    const container = document.getElementById(containerId);
    container.innerHTML = '<div class="loading-spinner"><div class="spinner-border text-primary" role="status"></div><p class="mt-2">加载中...</p></div>';
}

/**
 * 显示错误信息
 */
function showError(message) {
    const container = document.getElementById('signalsContainer');
    container.innerHTML = `<div class="alert alert-danger">${message}</div>`;
}

/**
 * 搜索框实时过滤
 */
document.getElementById('symbolSearch')?.addEventListener('input', function() {
    const searchTerm = this.value.trim().toLowerCase();
    
    if (!searchTerm) {
        renderSignalsList(currentSignals);
        return;
    }
    
    const filtered = currentSignals.filter(s => 
        s.symbol.toLowerCase().includes(searchTerm)
    );
    renderSignalsList(filtered);
});
