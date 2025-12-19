// 收益分析模块

let equityCurveChart = null;
let dailyPnlChart = null;
let scoreDistChart = null;

// 初始化
document.addEventListener('DOMContentLoaded', function() {
    // 监听标签页切换
    const perfTab = document.getElementById('performance-tab');
    if (perfTab) {
        perfTab.addEventListener('shown.bs.tab', function() {
            loadPerformanceData();
        });
    }
});

// 加载收益分析数据
function loadPerformanceData() {
    console.log('加载收益分析数据...');
    
    // 加载统计指标
    loadPerformanceStats();
    
    // 加载资金曲线
    loadEquityCurve();
    
    // 加载每日盈亏
    loadDailyPnl();
    
    // 加载交易分析
    loadTradesAnalysis();
}

// 加载统计指标
function loadPerformanceStats() {
    fetch('/api/performance/stats')
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                const stats = data.data;
                
                // 更新关键指标卡片
                document.getElementById('perfCurrentCapital').textContent = 
                    `¥${formatNumber(stats.current_capital || 0)}`;
                
                const totalPnl = stats.total_pnl || 0;
                const totalReturnPct = (stats.total_return_pct || 0) * 100;
                const pnlElement = document.getElementById('perfTotalPnl');
                pnlElement.textContent = `${totalPnl >= 0 ? '+' : ''}¥${formatNumber(totalPnl)}`;
                pnlElement.className = `metric-value ${totalPnl >= 0 ? 'text-success' : 'text-danger'}`;
                
                document.getElementById('perfReturnPct').textContent = 
                    `${totalReturnPct >= 0 ? '+' : ''}${totalReturnPct.toFixed(2)}%`;
                
                const winRate = (stats.win_rate || 0) * 100;
                document.getElementById('perfWinRate').textContent = `${winRate.toFixed(1)}%`;
                
                const winLoseRatio = `${stats.winning_trades || 0}胜 / ${stats.losing_trades || 0}负`;
                document.getElementById('perfWinLoseRatio').textContent = winLoseRatio;
                
                document.getElementById('perfSharpe').textContent = 
                    (stats.sharpe_ratio || 0).toFixed(2);
                
                const maxDD = ((stats.max_drawdown_pct || 0) * 100).toFixed(2);
                document.getElementById('perfMaxDD').textContent = `最大回撤: ${maxDD}%`;
            }
        })
        .catch(err => {
            console.error('加载统计指标失败:', err);
        });
}

// 加载资金曲线
function loadEquityCurve() {
    fetch('/api/performance/equity_curve')
        .then(res => res.json())
        .then(data => {
            if (data.success && data.data.length > 0) {
                renderEquityCurveChart(data.data);
            } else {
                // 显示空状态
                const chartDom = document.getElementById('equityCurveChart');
                chartDom.innerHTML = '<div class="text-center text-muted p-5">暂无数据</div>';
            }
        })
        .catch(err => {
            console.error('加载资金曲线失败:', err);
        });
}

// 渲染资金曲线图
function renderEquityCurveChart(data) {
    const chartDom = document.getElementById('equityCurveChart');
    
    if (!equityCurveChart) {
        equityCurveChart = echarts.init(chartDom);
    }
    
    const timestamps = data.map(d => d.timestamp.split('T')[0]);
    const equity = data.map(d => d.equity);
    const cumulativePnl = data.map(d => d.cumulative_pnl);
    
    const option = {
        tooltip: {
            trigger: 'axis',
            axisPointer: {
                type: 'cross'
            }
        },
        legend: {
            data: ['总资产', '累计盈亏']
        },
        grid: {
            left: '3%',
            right: '4%',
            bottom: '3%',
            containLabel: true
        },
        xAxis: {
            type: 'category',
            boundaryGap: false,
            data: timestamps
        },
        yAxis: [
            {
                type: 'value',
                name: '总资产',
                axisLabel: {
                    formatter: '{value}'
                }
            },
            {
                type: 'value',
                name: '累计盈亏',
                axisLabel: {
                    formatter: '{value}'
                }
            }
        ],
        series: [
            {
                name: '总资产',
                type: 'line',
                data: equity,
                smooth: true,
                itemStyle: {
                    color: '#5470c6'
                },
                areaStyle: {
                    color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                        { offset: 0, color: 'rgba(84,112,198,0.3)' },
                        { offset: 1, color: 'rgba(84,112,198,0.1)' }
                    ])
                }
            },
            {
                name: '累计盈亏',
                type: 'line',
                yAxisIndex: 1,
                data: cumulativePnl,
                smooth: true,
                itemStyle: {
                    color: '#91cc75'
                }
            }
        ]
    };
    
    equityCurveChart.setOption(option);
}

// 加载每日盈亏
function loadDailyPnl() {
    fetch('/api/performance/daily_pnl?days=30')
        .then(res => res.json())
        .then(data => {
            if (data.success && data.data.length > 0) {
                renderDailyPnlChart(data.data);
            } else {
                const chartDom = document.getElementById('dailyPnlChart');
                chartDom.innerHTML = '<div class="text-center text-muted p-5">暂无数据</div>';
            }
        })
        .catch(err => {
            console.error('加载每日盈亏失败:', err);
        });
}

// 渲染每日盈亏图
function renderDailyPnlChart(data) {
    const chartDom = document.getElementById('dailyPnlChart');
    
    if (!dailyPnlChart) {
        dailyPnlChart = echarts.init(chartDom);
    }
    
    const dates = data.map(d => d.date);
    const pnls = data.map(d => d.daily_pnl);
    
    const option = {
        tooltip: {
            trigger: 'axis',
            axisPointer: {
                type: 'shadow'
            }
        },
        grid: {
            left: '3%',
            right: '4%',
            bottom: '3%',
            containLabel: true
        },
        xAxis: {
            type: 'category',
            data: dates,
            axisLabel: {
                rotate: 45
            }
        },
        yAxis: {
            type: 'value',
            name: '盈亏'
        },
        series: [
            {
                name: '每日盈亏',
                type: 'bar',
                data: pnls,
                itemStyle: {
                    color: function(params) {
                        return params.value >= 0 ? '#91cc75' : '#ee6666';
                    }
                }
            }
        ]
    };
    
    dailyPnlChart.setOption(option);
}

// 加载交易分析
function loadTradesAnalysis() {
    fetch('/api/performance/trades_analysis?limit=50')
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                const analysis = data.data;
                
                // 渲染得分分布图
                if (analysis.score_distribution && analysis.score_distribution.length > 0) {
                    renderScoreDistributionChart(analysis.score_distribution);
                }
                
                // 渲染交易明细表
                if (analysis.recent_trades && analysis.recent_trades.length > 0) {
                    renderRecentTradesTable(analysis.recent_trades);
                }
            }
        })
        .catch(err => {
            console.error('加载交易分析失败:', err);
        });
}

// 渲染得分分布图
function renderScoreDistributionChart(data) {
    const chartDom = document.getElementById('scoreDistributionChart');
    
    if (!scoreDistChart) {
        scoreDistChart = echarts.init(chartDom);
    }
    
    const ranges = data.map(d => d.range);
    const counts = data.map(d => d.count);
    const avgPnls = data.map(d => d.avg_pnl);
    
    const option = {
        tooltip: {
            trigger: 'axis',
            axisPointer: {
                type: 'shadow'
            }
        },
        legend: {
            data: ['交易次数', '平均盈亏']
        },
        grid: {
            left: '3%',
            right: '4%',
            bottom: '3%',
            containLabel: true
        },
        xAxis: {
            type: 'category',
            data: ranges
        },
        yAxis: [
            {
                type: 'value',
                name: '交易次数'
            },
            {
                type: 'value',
                name: '平均盈亏'
            }
        ],
        series: [
            {
                name: '交易次数',
                type: 'bar',
                data: counts,
                itemStyle: {
                    color: '#5470c6'
                }
            },
            {
                name: '平均盈亏',
                type: 'line',
                yAxisIndex: 1,
                data: avgPnls,
                itemStyle: {
                    color: '#91cc75'
                }
            }
        ]
    };
    
    scoreDistChart.setOption(option);
}

// 渲染交易明细表
function renderRecentTradesTable(trades) {
    const container = document.getElementById('recentTradesTable');
    
    let html = `
        <table class="table table-striped table-hover">
            <thead>
                <tr>
                    <th>时间</th>
                    <th>标的</th>
                    <th>方向</th>
                    <th>价格</th>
                    <th>数量</th>
                    <th>盈亏</th>
                    <th>收益率</th>
                    <th>持仓时长</th>
                </tr>
            </thead>
            <tbody>
    `;
    
    trades.forEach(trade => {
        const pnlClass = trade.pnl >= 0 ? 'text-success' : 'text-danger';
        const sideClass = trade.side === 'buy' ? 'text-info' : 'text-warning';
        const holdDuration = formatDuration(trade.hold_duration);
        
        html += `
            <tr>
                <td>${new Date(trade.created_at).toLocaleString('zh-CN')}</td>
                <td>${trade.symbol}</td>
                <td class="${sideClass}">${trade.side === 'buy' ? '买入' : '卖出'}</td>
                <td>¥${trade.price.toFixed(2)}</td>
                <td>${trade.quantity}</td>
                <td class="${pnlClass}">${trade.pnl >= 0 ? '+' : ''}¥${trade.pnl.toFixed(2)}</td>
                <td class="${pnlClass}">${(trade.pnl_pct * 100).toFixed(2)}%</td>
                <td>${holdDuration}</td>
            </tr>
        `;
    });
    
    html += '</tbody></table>';
    container.innerHTML = html;
}

// 格式化持仓时长
function formatDuration(seconds) {
    if (!seconds || seconds === 0) return '-';
    
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const secs = seconds % 60;
    
    if (hours > 0) {
        return `${hours}h ${minutes}m`;
    } else if (minutes > 0) {
        return `${minutes}m ${secs}s`;
    } else {
        return `${secs}s`;
    }
}

// 格式化数字
function formatNumber(num) {
    if (!num) return '0.00';
    return num.toLocaleString('zh-CN', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
}

// 窗口大小改变时重绘图表
window.addEventListener('resize', function() {
    if (equityCurveChart) equityCurveChart.resize();
    if (dailyPnlChart) dailyPnlChart.resize();
    if (scoreDistChart) scoreDistChart.resize();
});

