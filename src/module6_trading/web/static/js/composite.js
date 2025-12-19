/**
 * 多区间组合交易系统 - 前端JS
 */

(function() {
    'use strict';
    
    // 区间配置
    const INTERVALS = ['T1', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'T8', 'T9', 'T10'];
    
    // 初始化
    function init() {
        console.log('多区间组合系统初始化');
        
        // 绑定回测按钮
        const btnBacktest = document.getElementById('btnRunCompositeBacktest');
        if (btnBacktest) {
            btnBacktest.addEventListener('click', runCompositeBacktest);
        }
        
        // 绑定全量回测按钮
        const btnFullBacktest = document.getElementById('btnRunFullBacktest');
        if (btnFullBacktest) {
            btnFullBacktest.addEventListener('click', runFullBacktest);
        }
        
        // 绑定刷新优化记录按钮
        const btnRefreshRecords = document.getElementById('btnRefreshOptRecords');
        if (btnRefreshRecords) {
            btnRefreshRecords.addEventListener('click', loadOptimizationRecords);
        }
        
        // 初始化区间状态
        updateIntervalStatus();
        
        // 加载优化记录
        loadOptimizationRecords();
        
        // 加载回测报告列表
        loadBacktestReports();
    }
    
    // 更新区间状态
    function updateIntervalStatus() {
        // 这里后续可以接入实时API
        INTERVALS.forEach((interval, index) => {
            const buyEl = document.getElementById(`${interval.toLowerCase()}_buy`);
            const sellEl = document.getElementById(`${interval.toLowerCase()}_sell`);
            const statusEl = document.getElementById(`${interval.toLowerCase()}_status`);
            
            if (buyEl) buyEl.textContent = '-';
            if (sellEl) sellEl.textContent = '-';
            if (statusEl) {
                statusEl.innerHTML = '<span class="badge bg-secondary">待机</span>';
            }
        });
    }
    
    // 运行组合回测
    async function runCompositeBacktest() {
        const btn = document.getElementById('btnRunCompositeBacktest');
        const modeSelect = document.getElementById('compositeBacktestMode');
        const resultDiv = document.getElementById('compositeBacktestResult');
        
        if (!btn || !modeSelect || !resultDiv) return;
        
        const mode = modeSelect.value;
        
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 回测中...';
        resultDiv.innerHTML = '<div class="text-center"><i class="fas fa-spinner fa-spin fa-2x"></i><p class="mt-2">正在执行回测，请稍候...</p></div>';
        
        try {
            const response = await fetch('/api/composite/backtest', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ mode: mode })
            });
            
            const data = await response.json();
            
            if (data.success) {
                const result = data.result;
                resultDiv.innerHTML = `
                    <div class="row text-center">
                        <div class="col-4">
                            <h3 class="${result.total_return >= 0 ? 'text-success' : 'text-danger'}">${(result.total_return * 100).toFixed(2)}%</h3>
                            <small class="text-muted">总收益率</small>
                        </div>
                        <div class="col-4">
                            <h3>${(result.win_rate * 100).toFixed(1)}%</h3>
                            <small class="text-muted">胜率</small>
                        </div>
                        <div class="col-4">
                            <h3>${result.trade_count}</h3>
                            <small class="text-muted">交易次数</small>
                        </div>
                    </div>
                    <hr>
                    <div class="row text-center small">
                        <div class="col-3">
                            <strong>${result.sharpe_ratio?.toFixed(2) || '-'}</strong><br>
                            <span class="text-muted">夏普比率</span>
                        </div>
                        <div class="col-3">
                            <strong class="text-danger">${(result.max_drawdown * 100).toFixed(2)}%</strong><br>
                            <span class="text-muted">最大回撤</span>
                        </div>
                        <div class="col-3">
                            <strong>${result.profit_factor?.toFixed(2) || '-'}</strong><br>
                            <span class="text-muted">盈亏比</span>
                        </div>
                        <div class="col-3">
                            <strong>${(result.avg_hold_time / 60).toFixed(1)}分</strong><br>
                            <span class="text-muted">平均持仓</span>
                        </div>
                    </div>
                `;
                
                // 更新区间状态
                if (data.interval_signals) {
                    updateIntervalSignals(data.interval_signals);
                }
                
                // 更新L10分析
                if (data.l10_analysis) {
                    updateL10Analysis(data.l10_analysis);
                }
            } else {
                resultDiv.innerHTML = `<div class="alert alert-danger mb-0">${data.message || '回测失败'}</div>`;
            }
        } catch (error) {
            console.error('回测请求失败:', error);
            resultDiv.innerHTML = `<div class="alert alert-danger mb-0">请求失败: ${error.message}</div>`;
        } finally {
            btn.disabled = false;
            btn.innerHTML = '<i class="fas fa-rocket"></i> 开始回测';
        }
    }
    
    // 更新区间信号显示
    function updateIntervalSignals(signals) {
        for (const [interval, signal] of Object.entries(signals)) {
            const buyEl = document.getElementById(`${interval.toLowerCase()}_buy`);
            const sellEl = document.getElementById(`${interval.toLowerCase()}_sell`);
            const statusEl = document.getElementById(`${interval.toLowerCase()}_status`);
            
            if (buyEl) {
                const buyScore = (signal.buy_score * 100).toFixed(0);
                buyEl.innerHTML = `<span class="badge ${signal.buy_score > 0.5 ? 'bg-success' : 'bg-secondary'}">${buyScore}</span>`;
            }
            
            if (sellEl) {
                const sellScore = (signal.sell_score * 100).toFixed(0);
                sellEl.innerHTML = `<span class="badge ${signal.sell_score > 0.5 ? 'bg-danger' : 'bg-secondary'}">${sellScore}</span>`;
            }
            
            if (statusEl) {
                let statusClass = 'bg-secondary';
                let statusText = '观望';
                
                if (signal.signal === 'BUY') {
                    statusClass = 'bg-success';
                    statusText = '买入';
                } else if (signal.signal === 'SELL') {
                    statusClass = 'bg-danger';
                    statusText = '卖出';
                }
                
                statusEl.innerHTML = `<span class="badge ${statusClass}">${statusText}</span>`;
            }
        }
    }
    
    // 更新L10分析显示
    function updateL10Analysis(analysis) {
        const pressureEl = document.getElementById('l10PressureRatio');
        const bigBidEl = document.getElementById('l10BigBidCount');
        const bigAskEl = document.getElementById('l10BigAskCount');
        const withdrawEl = document.getElementById('l10WithdrawNet');
        
        if (pressureEl) {
            const ratio = analysis.pressure_ratio || 1.0;
            pressureEl.innerHTML = `<span class="${ratio > 1.2 ? 'text-success' : ratio < 0.8 ? 'text-danger' : ''}">${ratio.toFixed(2)}</span>`;
        }
        
        if (bigBidEl) {
            bigBidEl.textContent = analysis.big_bid_count || 0;
        }
        
        if (bigAskEl) {
            bigAskEl.textContent = analysis.big_ask_count || 0;
        }
        
        if (withdrawEl) {
            const net = analysis.withdraw_net || 0;
            withdrawEl.innerHTML = `<span class="${net > 0 ? 'text-success' : net < 0 ? 'text-danger' : ''}">${net}</span>`;
        }
    }
    
    // 加载优化记录
    async function loadOptimizationRecords() {
        const listEl = document.getElementById('optRecordsList');
        if (!listEl) return;
        
        try {
            const response = await fetch('/api/composite/optimization-records');
            const data = await response.json();
            
            if (data.success && data.records.length > 0) {
                listEl.innerHTML = data.records.slice(0, 20).map(r => {
                    const ret = (r.metrics?.total_return || 0) * 100;
                    const win = (r.metrics?.win_rate || 0) * 100;
                    const retClass = ret >= 0 ? 'text-success' : 'text-danger';
                    return `<tr>
                        <td>${r.date}</td>
                        <td><span class="badge bg-${r.type === 'full' ? 'primary' : 'secondary'}">${r.type}</span></td>
                        <td class="${retClass}">${ret.toFixed(2)}%</td>
                        <td>${win.toFixed(1)}%</td>
                    </tr>`;
                }).join('');
                
                // 更新当前参数
                if (data.current_params) {
                    updateCurrentParams(data.current_params);
                }
            } else {
                listEl.innerHTML = '<tr><td colspan="4" class="text-muted text-center">暂无记录</td></tr>';
            }
        } catch (error) {
            console.error('加载优化记录失败:', error);
            listEl.innerHTML = '<tr><td colspan="4" class="text-danger text-center">加载失败</td></tr>';
        }
    }
    
    // 更新当前参数显示
    function updateCurrentParams(params) {
        const gp = params.global_params || params;
        
        const buyScoreEl = document.getElementById('paramBuyScore');
        const buyIntervalsEl = document.getElementById('paramBuyIntervals');
        const stopLossEl = document.getElementById('paramStopLoss');
        const trailingStopEl = document.getElementById('paramTrailingStop');
        
        if (buyScoreEl) buyScoreEl.textContent = gp.min_buy_score || 60;
        if (buyIntervalsEl) buyIntervalsEl.textContent = gp.min_buy_intervals || 3;
        if (stopLossEl) stopLossEl.textContent = ((gp.stop_loss_pct || 0.02) * 100).toFixed(1) + '%';
        if (trailingStopEl) trailingStopEl.textContent = ((gp.trailing_stop_pct || 0.015) * 100).toFixed(1) + '%';
    }
    
    // 加载回测报告列表
    async function loadBacktestReports() {
        const listEl = document.getElementById('backtestReportList');
        if (!listEl) return;
        
        try {
            const response = await fetch('/api/composite/backtest-reports');
            const data = await response.json();
            
            if (data.success && data.reports.length > 0) {
                listEl.innerHTML = data.reports.slice(0, 10).map(r => {
                    const htmlName = r.filename.replace('.json', '.html');
                    return `<li class="list-group-item d-flex justify-content-between align-items-center small">
                        <a href="/api/composite/backtest-report/${htmlName}" target="_blank">${r.filename}</a>
                        <span class="badge bg-secondary">${(r.size / 1024).toFixed(1)} KB</span>
                    </li>`;
                }).join('');
            } else {
                listEl.innerHTML = '<li class="list-group-item text-muted small">暂无报告</li>';
            }
        } catch (error) {
            console.error('加载回测报告失败:', error);
        }
    }
    
    // 运行全量回测
    async function runFullBacktest() {
        const btn = document.getElementById('btnRunFullBacktest');
        const statusEl = document.getElementById('fullBacktestStatus');
        
        if (!btn || !statusEl) return;
        
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 回测中...';
        statusEl.innerHTML = '<div class="alert alert-info"><i class="fas fa-spinner fa-spin"></i> 正在进行全量回测，可能需要几分钟...</div>';
        
        try {
            const response = await fetch('/api/composite/run-full-backtest', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' }
            });
            
            const data = await response.json();
            
            if (data.success) {
                const summary = data.summary || {};
                statusEl.innerHTML = `
                    <div class="alert alert-success">
                        <strong>回测完成!</strong><br>
                        累计收益: ${(summary.total_return * 100).toFixed(2)}%<br>
                        总交易: ${summary.total_trades} 笔<br>
                        胜率: ${(summary.overall_win_rate * 100).toFixed(1)}%<br>
                        回测天数: ${summary.total_days} 天
                    </div>
                `;
                
                // 刷新报告列表
                loadBacktestReports();
            } else {
                statusEl.innerHTML = `<div class="alert alert-danger">回测失败: ${data.message}</div>`;
            }
        } catch (error) {
            statusEl.innerHTML = `<div class="alert alert-danger">请求失败: ${error.message}</div>`;
        } finally {
            btn.disabled = false;
            btn.innerHTML = '<i class="fas fa-play"></i> 运行全量回测';
        }
    }
    
    // DOM加载完成后初始化
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();

