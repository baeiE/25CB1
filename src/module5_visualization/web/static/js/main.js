// Module 5 主JavaScript文件
// 专业金融图表可视化 + 实时数据推送

let currentSymbol = '';
let currentDate = '';
let currentInterval = 'l10_timeline';  // 默认使用L10分时K线图
let chartManager = null;
let selectedFactors = [];
// 将selectedFactors暴露到全局，供echarts-manager使用
window.selectedFactors = selectedFactors;
let config = null;
let wsConnection = null;
let wsReconnectTimer = null;
let isHoveringChart = false;
let l10HoverDebounceTimer = null;

// 页面加载时初始化
$(document).ready(function() {
    initializeApp();
});

// 初始化应用
async function initializeApp() {
    console.log('初始化Module 5...');
    
    // 加载配置
    await loadConfig();
    
    // 检查URL参数（回测会话）
    const urlParams = new URLSearchParams(window.location.search);
    const backtestSession = urlParams.get('backtest_session');
    if (backtestSession) {
        console.log('检测到回测会话:', backtestSession);
        await loadBacktestTrades(backtestSession);
    }
    
    // 先加载日期列表
    await loadDates();
    
    // 初始化ECharts图表
    initializeChart();
    
    // 绑定事件
    bindEvents();
    
    // 加载因子列表
    loadFactorsList();
    
    // 初始化数值模式选择器
    initializeValueModeSelector();
    
    // 绑定因子悬停事件监听
    bindFactorHoverEvents();
    
    // 绑定计算因子按钮事件
    bindCalculateFactorsEvent();
    
    // 连接WebSocket（如果启用）
    if (config && config.websocket && config.websocket.enabled) {
        connectWebSocket();
    }
    
    console.log('✓ 初始化完成');
}

/**
 * 初始化数值模式选择器
 */
function initializeValueModeSelector() {
    // 初始化全局变量
    window.currentValueMode = 'raw';
    
    // 绑定数值模式切换事件
    $('#valueModeSelect').on('change', function() {
        const valueMode = $(this).val();
        window.currentValueMode = valueMode;
        
        console.log('数值模式变化:', valueMode);
        
        // 触发数值模式变化事件
        $(document).trigger('valueMode:changed', [valueMode]);
        
        // 如果已选择因子，重新加载数据
        if (selectedFactors.length > 0 && currentSymbol && currentDate) {
            console.log('数值模式变化，重新加载数据...');
            $('#loadBtn').click();
        }
    });
    
    console.log('✓ 数值模式选择器初始化完成');
}

/**
 * 绑定因子悬停事件监听
 */
function bindFactorHoverEvents() {
    // 监听因子悬停更新事件
    $(document).on('factors:hover-update', function(e, payload) {
        updateHoverFactorValues(payload);
    });
    
    console.log('✓ 因子悬停事件监听已绑定');
}

/**
 * 更新右侧面板的因子值显示
 */
function updateHoverFactorValues(payload) {
    console.log('[Main] updateHoverFactorValues 调用:', payload);
    
    const valueBox = $('#hoverFactorValues');
    const timeEl = $('#hoverFactorTime');
    
    console.log('[Main] 查找元素:', {
        valueBoxExists: valueBox.length > 0,
        timeElExists: timeEl.length > 0,
        valueBoxId: valueBox.attr('id'),
        timeElId: timeEl.attr('id')
    });
    
    if (!valueBox.length || !timeEl.length) {
        console.warn('[Main] 找不到因子值显示元素 - valueBox:', valueBox.length, 'timeEl:', timeEl.length);
        console.warn('[Main] 尝试查找所有相关元素:', {
            hoverFactorValues: $('#hoverFactorValues').length,
            hoverFactorTime: $('#hoverFactorTime').length,
            allHoverElements: $('[id*="hover"]').length
        });
        return;
    }
    
    if (!payload || !payload.factors || payload.factors.length === 0) {
        console.log('[Main] 无因子数据，重置显示');
        timeEl.text('--');
        valueBox
            .addClass('hover-placeholder')
            .html(selectedFactors.length === 0 
                ? '勾选因子后可查看实时数值'
                : '悬停图表即可查看因子值');
        return;
    }
    
    console.log('[Main] 更新因子值显示:', {
        time: payload.time,
        factorsCount: payload.factors.length,
        factors: payload.factors.map(f => ({name: f.name, value: f.value}))
    });
    
    timeEl.text(payload.time || '--');
    
    const rows = payload.factors.map(factor => {
        const formattedValue = formatFactorValue(factor.value);
        const imputedBadge = factor.imputed ? '<span style="font-size: 0.65rem; color: #ffb347; border: 1px solid rgba(255, 179, 71, 0.5); border-radius: 3px; padding: 0 4px; margin-left: 4px;">补</span>' : '';
        const unit = factor.unit || '';
        
        console.log(`[Main] 渲染因子 ${factor.name}:`, {
            value: factor.value,
            formatted: formattedValue,
            imputed: factor.imputed
        });
        
        return `
            <div style="display: flex; justify-content: space-between; align-items: center; padding: 4px 0; border-bottom: 1px solid rgba(48, 54, 61, 0.4);">
                <span style="font-weight: 600; color: ${factor.color || '#58a6ff'};">${factor.displayName || factor.name}</span>
                <span style="display: inline-flex; align-items: center; gap: 6px; font-variant-numeric: tabular-nums;">
                    ${formattedValue}${unit}${imputedBadge}
                </span>
            </div>
        `;
    }).join('');
    
    valueBox
        .removeClass('hover-placeholder')
        .html(rows);
    
    console.log('[Main] 因子值显示已更新');
}

/**
 * 格式化因子值
 */
function formatFactorValue(value) {
    if (value === null || value === undefined || Number.isNaN(value)) {
        return '--';
    }
    if (typeof value === 'number') {
        const absVal = Math.abs(value);
        if (absVal >= 1000) return value.toFixed(2);
        if (absVal >= 1) return value.toFixed(3);
        return value.toFixed(4);
    }
    return value;
}

/**
 * 绑定计算因子按钮事件
 */
function bindCalculateFactorsEvent() {
    $('#calculateFactorsBtn').on('click', async function() {
        const symbol = $('#symbolSelect').val();
        const date = $('#dateSelect').val();
        const selectedFactors = window.selectedFactors || [];
        
        if (!symbol || !date) {
            alert('请先选择标的和日期');
            return;
        }
        
        if (selectedFactors.length === 0) {
            alert('请先选择要计算的因子');
            return;
        }
        
        const factorNames = selectedFactors.map(f => f.name);
        
        // 显示加载状态
        const $btn = $(this);
        const $spinner = $('#calculateSpinner');
        const $btnText = $('#calculateBtnText');
        const $status = $('#calculateStatus');
        
        $btn.prop('disabled', true);
        $spinner.removeClass('d-none');
        $btnText.text('计算中...');
        $status.show().html('<span style="color: #58a6ff;">⏳ 正在计算因子，请稍候...</span>');
        
        try {
            const response = await $.ajax({
                url: '/api/factors/calculate',
                method: 'POST',
                contentType: 'application/json',
                data: JSON.stringify({
                    symbol: symbol,
                    date: date,
                    factors: factorNames
                }),
                timeout: 60000 // 60秒超时
            });
            
            if (response.success) {
                $status.html(`<span style="color: #3fb950;">✓ ${response.message || '因子计算已启动'}</span>`);
                
                // 等待3秒后自动刷新数据
                setTimeout(async () => {
                    $status.html('<span style="color: #58a6ff;">🔄 正在刷新数据...</span>');
                    await loadChartData();
                    $status.html(`<span style="color: #3fb950;">✓ 数据已刷新，因子值已更新</span>`);
                    
                    // 3秒后隐藏状态
                    setTimeout(() => {
                        $status.hide();
                        $('#calculateFactorsPanel').hide();
                    }, 3000);
                }, 3000);
            } else {
                $status.html(`<span style="color: #f85149;">❌ ${response.message || '计算失败'}</span>`);
            }
        } catch (error) {
            console.error('计算因子失败:', error);
            let errorMsg = '计算因子失败';
            if (error.responseJSON && error.responseJSON.message) {
                errorMsg = error.responseJSON.message;
            } else if (error.statusText) {
                errorMsg = `${errorMsg}: ${error.statusText}`;
            }
            $status.html(`<span style="color: #f85149;">❌ ${errorMsg}</span>`);
        } finally {
            $btn.prop('disabled', false);
            $spinner.addClass('d-none');
            $btnText.text('📊 计算当天因子值');
        }
    });
}

/**
 * 加载回测交易数据
 */
async function loadBacktestTrades(sessionId) {
    try {
        // 从Module 6获取回测交易数据
        const response = await $.ajax({
            url: `http://localhost:8006/api/backtest/trades/${sessionId}`,
            method: 'GET',
            crossDomain: true,
            xhrFields: {
                withCredentials: false
            }
        });
        
        if (response.success) {
            window.backtestTrades = response.data || {};
            window.backtestSessionId = sessionId;
            
            const symbolCount = Object.keys(window.backtestTrades).length;
            console.log('✓ 回测交易数据加载完成:', symbolCount, '个标的,', response.count || 0, '笔交易');
            
            if (symbolCount > 0) {
                console.log(`已加载回测交易数据（${symbolCount}个标的，${response.count || 0}笔交易）`);
                
                // 如果有交易数据，自动选择第一个标的并设置日期
                const symbols = Object.keys(window.backtestTrades);
                const firstSymbol = symbols[0];
                const trades = window.backtestTrades[firstSymbol];
                if (trades && trades.length > 0) {
                    // 从第一个交易获取日期
                    const firstTradeTime = new Date(trades[0].time);
                    const tradeDate = firstTradeTime.toISOString().split('T')[0];
                    
                    // 等待日期和标的加载完成后再设置
                    setTimeout(() => {
                        $('#symbolSelect').val(firstSymbol).trigger('change');
                        $('#dateSelect').val(tradeDate).trigger('change');
                        
                        // 触发回测交易数据加载事件
                        $(document).trigger('backtest:trades-loaded', [window.backtestTrades]);
                    }, 1000);
                } else {
                    // 即使没有交易数据，也触发事件（让K线图知道要清空标记）
                    $(document).trigger('backtest:trades-loaded', [window.backtestTrades]);
                }
            } else {
                console.log('该回测会话没有交易数据');
                // 触发空数据事件
                $(document).trigger('backtest:trades-loaded', [{}]);
            }
        } else {
            throw new Error(response.message || '加载回测交易数据失败');
        }
    } catch (error) {
        console.error('加载回测交易数据失败:', error);
        console.warn('加载回测交易数据失败: ' + error.message);
    }
}

// 加载配置
async function loadConfig() {
    try {
        const response = await $.get('/api/config');
        if (response.success) {
            config = response.data;
            console.log('✓ 配置加载成功');
        }
    } catch (error) {
        console.error('加载配置失败:', error);
    }
}

// 加载日期列表
async function loadDates() {
    try {
        const response = await $.get('/api/dates');
        console.log('日期列表API响应:', response);
        
        if (response && response.success && response.data && response.data.length > 0) {
            const select = $('#dateSelect');
            select.empty();
            
            response.data.forEach(date => {
                select.append(`<option value="${date}">${date}</option>`);
            });
            
            // 默认选择最新日期
            currentDate = response.data[0];
            select.val(currentDate);
            console.log('✓ 日期列表加载完成，最新日期:', currentDate);
            
            // 加载该日期的标的
            await loadSymbols(currentDate);
        } else {
            console.warn('⚠ 未找到日期数据', response);
            const errorMsg = response && response.message ? response.message : '数据库中没有数据';
            
            // 显示友好的提示信息
            const alertMsg = '⚠️ 数据库中没有日期数据\n\n' +
                           '请按以下步骤操作：\n' +
                           '1. 确保 PostgreSQL 数据库服务已启动\n' +
                           '2. 启动 Module 2 采集数据\n' +
                           '3. 等待至少一个交易日的数据采集完成\n' +
                           '4. 刷新本页面\n\n' +
                           '详细说明请参考：docs/MODULE5_QUICKSTART.md';
            
            alert(alertMsg);
            $('#dateSelect').empty().append('<option value="">无数据 - 请先运行Module 2采集数据</option>');
        }
    } catch (error) {
        console.error('加载日期列表失败:', error);
        const errorMsg = error.message || (error.responseJSON && error.responseJSON.message) || '未知错误';
        
        // 根据错误类型显示不同的提示
        let alertMsg = '❌ 加载日期列表失败\n\n';
        
        if (errorMsg.includes('数据库管理器未初始化') || errorMsg.includes('Database')) {
            alertMsg += '原因：数据库连接失败\n\n' +
                       '解决方法：\n' +
                       '1. 检查 PostgreSQL 服务是否运行\n' +
                       '2. 检查 configs/module5_config.yaml 中的数据库配置\n' +
                       '3. 重启 Module 5 服务\n\n' +
                       '详细说明请参考：docs/MODULE5_QUICKSTART.md';
        } else {
            alertMsg += '错误信息：' + errorMsg + '\n\n' +
                       '请检查：\n' +
                       '1. Module 5 服务是否正常运行\n' +
                       '2. 数据库连接是否正常\n' +
                       '3. 是否有数据（运行 Module 2 采集数据）';
        }
        
        alert(alertMsg);
        $('#dateSelect').empty().append('<option value="">加载失败 - 请检查数据库连接</option>');
    }
}

// 加载标的列表（根据选定的日期）
async function loadSymbols(date) {
    if (!date) {
        console.warn('未选择日期，无法加载标的');
        return;
    }
    
    try {
        const response = await $.get('/api/symbols', { date: date });
        if (response.success && response.data.length > 0) {
            const select = $('#symbolSelect');
            select.empty();
            
            response.data.forEach(symbol => {
                select.append(`<option value="${symbol}">${symbol}</option>`);
            });
            
            // 默认选择第一个标的
            currentSymbol = response.data[0];
            select.val(currentSymbol);
            console.log(`✓ ${date} 的标的列表加载完成，共 ${response.data.length} 个`);
        } else {
            console.warn(`⚠ ${date} 没有标的数据`);
            $('#symbolSelect').empty().append('<option value="">该日期无数据</option>');
            currentSymbol = '';
        }
    } catch (error) {
        console.error('加载标的列表失败:', error);
        $('#symbolSelect').empty().append('<option value="">加载失败</option>');
    }
}

// 初始化ECharts图表
function initializeChart() {
    console.log('初始化ECharts金融图表...');
    chartManager = new FinancialChartManager('mainChartContainer');
    
    // 初始化多区间突破图组件
    initializeRangeBreakoutChart();
    
    // 确保currentInterval与HTML中激活的按钮一致
    const activeButton = $('#intervalButtons button.active');
    if (activeButton.length > 0) {
        const activeInterval = activeButton.data('interval');
        if (activeInterval) {
            currentInterval = activeInterval;
            console.log(`✓ 同步周期设置: ${currentInterval}`);
        }
    }
    
    console.log('✓ 图表初始化完成');
}

// 绑定事件
function bindEvents() {
    // 日期选择 - 当日期改变时，重新加载该日期的标的
    $('#dateSelect').on('change', async function() {
        currentDate = $(this).val();
        console.log('选择日期:', currentDate);
        
        if (currentDate) {
            await loadSymbols(currentDate);
        }
    });
    
    // 标的选择
    $('#symbolSelect').on('change', function() {
        currentSymbol = $(this).val();
        console.log('选择标的:', currentSymbol);
    });
    
    // 周期切换
    $('#intervalButtons button').on('click', function() {
        $('#intervalButtons button').removeClass('active');
        $(this).addClass('active');
        currentInterval = $(this).data('interval');
        console.log('切换周期:', currentInterval);
        
        // 如果已选择标的和日期，自动重新加载数据
        if (currentSymbol && currentDate) {
            console.log('周期切换，自动重新加载数据...');
            loadChartData();
        }
    });
    
    // 加载数据按钮
    $('#loadBtn').on('click', function() {
        loadChartData();
    });
    
    // 检查因子数据按钮
    $('#checkFactorsBtn').on('click', function() {
        checkFactorData();
    });
    
    // 因子选择变化
    $(document).on('change', '.factor-checkbox', function() {
        // 更新选中因子列表
        selectedFactors = [];
        $('.factor-checkbox:checked').each(function() {
            const $checkbox = $(this);
            selectedFactors.push({
                name: $checkbox.val(),
                display_name: $checkbox.data('display') || $checkbox.val(),
                color: $checkbox.data('color') || '#58a6ff',
                unit: $checkbox.data('unit') || ''
            });
        });
        window.selectedFactors = selectedFactors;
        console.log('[Main] 选中因子:', selectedFactors.length, '个', selectedFactors.map(f => f.name));
        console.log('[Main] window.selectedFactors 已更新:', window.selectedFactors);
        
        // 获取数值模式（从全局变量或默认值）
        const valueMode = window.currentValueMode || 'raw';
        
        // 触发因子变化事件，通知K线图组件（包含数值模式）
        $(document).trigger('factors:changed', [selectedFactors, 'overlay', valueMode]);
        
        // 自动刷新图表（如果已加载过数据）
        if (currentSymbol && currentDate) {
            $('#loadBtn').click();
        }
    });
    
    // 监听数值模式变化事件
    $(document).on('valueMode:changed', function(e, valueMode) {
        window.currentValueMode = valueMode;
        console.log('数值模式变化:', valueMode);
        
        // 如果已加载数据，重新加载以应用新的数值模式
        if (currentSymbol && currentDate) {
            $('#loadBtn').click();
        }
    });
    
    // L1/L10切换事件
    $('.switch-btn').on('click', function() {
        const level = $(this).data('level');
        $('.switch-btn').removeClass('active');
        $(this).addClass('active');
        console.log('切换订单簿级别:', level);
        
        // 加载对应级别的订单簿
        loadOrderbook(level);
    });
    
    // 监听图表悬停事件 - L2/L1/L10联动
    $(document).on('chart:hover', function(e, data) {
        if (!isHoveringChart) {
            isHoveringChart = true;
            // 加载该时间点的L2成交和订单簿
            loadDataAtTime(data.time);
        }
    });
    
    // 监听L10分时图悬停事件（使用防抖优化）
    $(document).on('chart:hover:l10', function(e, data) {
        // 清除之前的定时器
        if (l10HoverDebounceTimer) {
            clearTimeout(l10HoverDebounceTimer);
        }
        
        // 使用防抖，避免频繁请求（200ms）
        l10HoverDebounceTimer = setTimeout(() => {
            isHoveringChart = true;
            loadL10SnapshotAtTime(data.time);
        }, 200);
    });
    
    $(document).on('chart:leave', function() {
        if (isHoveringChart) {
            isHoveringChart = false;
            // 恢复显示最新数据
            setTimeout(() => {
                if (!isHoveringChart) {
                    loadL2Trades();
                    // 根据当前周期决定加载L1还是L10订单簿
                    const level = currentInterval === 'l10_timeline' ? 'L10' : 'L1';
                    loadOrderbook(level);
                }
            }, 500);
        }
    });
}

// 加载指定时间点的数据
async function loadDataAtTime(timeStr) {
    try {
        // 解析时间
        const timestamp = new Date(timeStr);
        const start = new Date(timestamp.getTime() - 30000); // 前30秒
        const end = new Date(timestamp.getTime() + 30000);   // 后30秒
        
        // 加载L2成交
        const l2Response = await $.get('/api/l2/trades', {
            symbol: currentSymbol,
            start: start.toISOString(),
            end: end.toISOString(),
            limit: 10
        });
        
        if (l2Response.success) {
            updateL2Display(l2Response.data);
        }
        
        // 加载订单簿（使用最接近的时间点）
        // 注意：这需要后端支持时间点查询
        // 暂时使用最新数据
        
    } catch (error) {
        console.error('加载时间点数据失败:', error);
    }
}

// 加载L10分时图指定时间点的快照数据
async function loadL10SnapshotAtTime(timeStr) {
    try {
        const response = await $.get('/api/l10/snapshot', {
            symbol: currentSymbol,
            timestamp: timeStr
        });
        
        if (response.success && response.data) {
            const snapshot = response.data;
            
            // 更新L2成交显示
            if (snapshot.trades && snapshot.trades.length > 0) {
                updateL2Display(snapshot.trades);
            }
            
            // 更新L10订单簿显示
            if (snapshot.asks && snapshot.bids) {
                renderOrderbook(snapshot);
            }
            
            console.log(`✓ 加载时间点 ${timeStr} 的L10快照`);
        }
    } catch (error) {
        console.error('加载L10时间点快照失败:', error);
    }
}

// 加载图表数据
async function loadChartData() {
    // 验证必要参数
    if (!currentDate) {
        alert('请先选择日期');
        return;
    }
    
    if (!currentSymbol) {
        alert('请先选择标的');
        return;
    }
    
    $('#loadingSpinner').removeClass('d-none');
    $('#loadBtn').prop('disabled', true);
    
    try {
        // 计算时间范围 - 基于选择的日期
        const timeRange = $('#timeRange').val();
        let start, end;
        
        const selectedDate = new Date(currentDate);
        end = new Date(selectedDate);
        end.setHours(23, 59, 59, 999);
        
        switch(timeRange) {
            case '1d':
                start = new Date(selectedDate);
                start.setHours(0, 0, 0, 0);
                break;
            case '5d':
                start = new Date(selectedDate);
                start.setDate(start.getDate() - 4);
                start.setHours(0, 0, 0, 0);
                break;
            case '15d':
                start = new Date(selectedDate);
                start.setDate(start.getDate() - 14);
                start.setHours(0, 0, 0, 0);
                break;
            default:
                start = new Date(selectedDate);
                start.setHours(0, 0, 0, 0);
        }
        
        console.log(`加载数据: ${currentSymbol} | 日期: ${currentDate} | 周期: ${currentInterval} | 范围: ${timeRange}`);
        console.log(`查询时间: ${start.toISOString()} ~ ${end.toISOString()}`);
        
        // 判断数据加载模式
        if (currentInterval === 'timeline') {
            // 日内分时图
            await loadDayTimelineData(start, end);
        } else if (currentInterval === 'l10_timeline') {
            // L10分时
            await loadL10TimelineData(start, end);
        } else {
            // K线
            await loadKLineData(start, end);
        }
        
        } catch (error) {
        console.error('加载数据失败:', error);
        const errorMsg = error.message || 
                        (error.responseJSON && error.responseJSON.message) || 
                        (error.responseJSON && error.responseJSON.data && error.responseJSON.data.message) ||
                        '未知错误';
        alert(`❌ 加载数据失败\n\n${errorMsg}\n\n请检查:\n1. 网络连接是否正常\n2. Module 5 服务是否运行\n3. 数据库连接是否正常`);
    } finally {
        $('#loadingSpinner').addClass('d-none');
        $('#loadBtn').prop('disabled', false);
    }
}

// 加载日内分时图数据
async function loadDayTimelineData(start, end) {
    try {
        // 优先尝试使用L10分时API
        let response = await $.get('/api/l10/timeline', {
            symbol: currentSymbol,
            start: start.toISOString(),
            end: end.toISOString()
        });
        
        let timelineData = [];
        
        if (response.success && response.data && response.data.timeline && response.data.timeline.length > 0) {
            console.log(`✓ 使用L10分时数据: ${response.data.timeline.length} 条`);
            timelineData = response.data.timeline;
        } else {
            // 降级：使用1分钟K线聚合为分时数据
            console.log('L10分时数据不可用，降级使用1分钟K线');
            const klineResponse = await $.get('/api/klines', {
                symbol: currentSymbol,
                interval: '1m',
                start: start.toISOString(),
                end: end.toISOString()
            });
            
            if (klineResponse.success && klineResponse.data.klines.length > 0) {
                console.log(`✓ 使用1分钟K线数据: ${klineResponse.data.klines.length} 条`);
                timelineData = klineResponse.data.klines;
            }
        }
        
        if (timelineData.length > 0) {
            // 更新图表 - 使用日内分时图模式
            chartManager.setData(timelineData, {}, false, false, true);
            
            // 加载订单簿和L2成交
            loadOrderbook('L1');
            loadL2Trades();
            
            $('#statusText').text('在线');
            $('.status-dot').removeClass('offline').addClass('online');
        } else {
            alert(`未找到分时数据\n\n标的: ${currentSymbol}\n日期: ${currentDate}\n\n可能原因:\n1. 该日期该标的没有数据\n2. Module 2 还未采集数据\n3. 数据库连接问题`);
            console.warn('未找到分时数据');
        }
    } catch (error) {
        console.error('加载分时数据失败:', error);
        throw error;
    }
}

// 加载L10分时数据（折线图）
async function loadL10TimelineData(start, end) {
    try {
        // 获取选中的因子名称列表
        const factorNames = selectedFactors.map(f => f.name);
        const factorsParam = factorNames.join(',');
        
        console.log(`加载L10分时数据: 标的=${currentSymbol}, 因子=${factorsParam}`);
        
        const response = await $.get('/api/l10/timeline', {
            symbol: currentSymbol,
            start: start.toISOString(),
            end: end.toISOString(),
            factors: factorsParam || undefined
        });
        
        if (response.success && response.data.timeline.length > 0) {
            console.log(`✓ 成功加载 ${response.data.timeline.length} 条L10分时数据`);
            
            // 提取因子数据（从分时数据中提取，因子值已经对齐到分时数据）
            const timelineData = response.data.timeline;
            const factors = {};
            
            console.log(`准备提取L10因子数据: 选中因子数=${selectedFactors.length}, 数据点数=${timelineData.length}`);
            
            if (selectedFactors.length > 0 && timelineData[0]) {
                selectedFactors.forEach(factor => {
                    const factorName = factor.name;
                    // 因子值已经直接添加到分时数据对象中
                    if (timelineData[0][factorName] !== undefined) {
                        factors[factorName] = {
                            name: factorName,
                            display_name: factor.display_name || factorName,
                            color: factor.color || '#58a6ff',
                            unit: factor.unit || '',
                            values: timelineData.map(k => k[factorName] !== undefined && k[factorName] !== null ? k[factorName] : null)
                        };
                        const validCount = factors[factorName].values.filter(v => v !== null && v !== undefined).length;
                        console.log(`✓ 提取因子 ${factorName}: ${validCount}/${factors[factorName].values.length} 个有效值`);
                    } else {
                        console.warn(`⚠ 因子 ${factorName} 在分时数据中不存在`);
                    }
                });
            } else {
                if (selectedFactors.length === 0) {
                    console.warn('⚠ 未选中任何因子，不会显示因子曲线和因子值');
                    console.log('提示：请在左侧面板勾选因子，然后重新加载数据');
                }
            }
            
            console.log(`L10因子数据提取完成: ${Object.keys(factors).length} 个因子`);
            
            // 更新图表 - 使用L10分时折线图模式
            chartManager.setData(timelineData, factors, false, true);
            
            // 加载L10订单簿和成交
            loadOrderbook('L10');
            loadL2Trades();
            
            $('#statusText').text('在线');
            $('.status-dot').removeClass('offline').addClass('online');
            
        } else {
            const errorMessage = response.data?.message || response.message || '未找到L10分时数据';
            alert(`⚠️ ${errorMessage}\n\n标的: ${currentSymbol}\n日期: ${currentDate}\n\n可能原因:\n1. 该日期该标的没有L10数据\n2. Module 2 还未采集L10数据\n3. 数据库连接问题`);
            console.warn('未找到L10分时数据:', response);
        }
    } catch (error) {
        console.error('加载L10分时数据失败:', error);
        const errorMsg = error.message || 
                        (error.responseJSON && error.responseJSON.message) || 
                        (error.responseJSON && error.responseJSON.data && error.responseJSON.data.message) ||
                        '未知错误';
        alert(`❌ 加载L10分时数据失败\n\n${errorMsg}\n\n请检查:\n1. 网络连接是否正常\n2. Module 5 服务是否运行\n3. 数据库连接是否正常`);
        throw error;
    }
}

// 加载K线数据
async function loadKLineData(start, end) {
    try {
        // 获取选中的因子名称列表
        const factorNames = selectedFactors.map(f => f.name);
        const factorsParam = factorNames.join(',');
        
        // 获取数值模式（从因子选择器或全局变量）
        const valueMode = window.currentValueMode || 'raw';
        const normalize = valueMode !== 'raw';
        const normalizeMethod = valueMode === 'normalized' ? 'minmax' : 
                               valueMode === 'normalized-zscore' ? 'zscore' :
                               valueMode === 'normalized-sigmoid' ? 'sigmoid' : 'minmax';
        
        console.log(`加载K线数据: 标的=${currentSymbol}, 周期=${currentInterval}, 因子=${factorsParam}, 归一化=${normalize} (${normalizeMethod})`);
        
        // 请求K线数据
        const requestParams = {
            symbol: currentSymbol,
            interval: currentInterval,
            start: start.toISOString(),
            end: end.toISOString()
        };
        
        if (factorsParam) {
            requestParams.factors = factorsParam;
            if (normalize) {
                requestParams.normalize = 'true';
                requestParams.normalize_method = normalizeMethod;
            }
        }
        
        let response;
        try {
            response = await $.get('/api/klines', requestParams);
            console.log('API响应成功:', {
                success: response.success,
                klinesCount: response.data?.klines?.length || 0,
                factorsCount: response.data?.factors ? Object.keys(response.data.factors).length : 0,
                warnings: response.data?.warnings || null
            });
        } catch (ajaxError) {
            console.error('AJAX请求失败:', ajaxError);
            console.error('请求参数:', requestParams);
            console.error('错误状态:', ajaxError.status);
            console.error('错误响应:', ajaxError.responseJSON || ajaxError.responseText);
            
            // 如果后端返回了错误信息，使用它
            if (ajaxError.responseJSON) {
                const errorData = ajaxError.responseJSON;
                const errorMsg = errorData.message || errorData.data?.message || '加载数据失败';
                alert(`❌ ${errorMsg}\n\n标的: ${currentSymbol}\n日期: ${currentDate}\n周期: ${currentInterval}`);
                return;
            }
            
            throw ajaxError;
        }
        
        // 检查是否有因子数据警告
        let hasMissingFactors = false;
        if (response.success && response.data && response.data.warnings) {
            const warnings = response.data.warnings;
            console.warn('⚠ 因子数据警告:', warnings.message);
            hasMissingFactors = true;
            if (warnings.available_dates && warnings.available_dates.length > 0) {
                console.info('💡 建议:', warnings.suggestion);
                // 显示用户友好的提示（不阻塞，只是提示）
                const msg = `⚠ 因子数据缺失\n\n${warnings.message}\n\n${warnings.suggestion}\n\n提示：可以选择有数据的日期查看因子值，或点击"计算当天因子值"按钮。`;
                console.warn(msg);
                // 可选：在页面上显示一个非阻塞的提示
                if (window.showNotification) {
                    window.showNotification(msg, 'warning', 5000);
                }
            }
        }
        
        // 检查因子数据是否存在
        const factorsData = response.data?.factors || {};
        const selectedFactorNames = selectedFactors.map(f => f.name);
        const missingFactors = selectedFactorNames.filter(name => !factorsData[name] || 
            (factorsData[name].raw && factorsData[name].raw.every(v => v === null || v === undefined)));
        
        if (missingFactors.length > 0 || hasMissingFactors) {
            // 显示计算因子按钮
            $('#calculateFactorsPanel').show();
        } else {
            // 隐藏计算因子按钮
            $('#calculateFactorsPanel').hide();
        }
        
        // 检查是否成功且有数据
        if (response.success === false) {
            // 后端返回了详细错误信息
            const errorMessage = response.data?.message || response.message || '加载数据失败';
            const reason = response.data?.reason || '';
            
            let alertMsg = `❌ ${errorMessage}\n\n`;
            alertMsg += `标的: ${currentSymbol}\n`;
            alertMsg += `日期: ${currentDate}\n`;
            alertMsg += `周期: ${currentInterval}\n`;
            
            if (reason === 'no_l2_data') {
                alertMsg += `\n说明: Tick周期需要L2逐笔数据，但数据库中没有L2数据。`;
            }
            
            alert(alertMsg);
            console.warn('加载数据失败:', response);
            return;
        }
        
        if (response.success && response.data && response.data.klines && response.data.klines.length > 0) {
            console.log(`✓ 成功加载 ${response.data.klines.length} 条K线数据`);
            
            // 更新图表
            const klines = response.data.klines;
            const factors = {};
            
            console.log(`准备提取因子数据: 选中因子数=${selectedFactors.length}, API返回factors=${!!response.data.factors}`);
            
            // 检查因子数据是否存在
            const factorsData = response.data?.factors || {};
            const selectedFactorNames = selectedFactors.map(f => f.name);
            const missingFactors = selectedFactorNames.filter(name => !factorsData[name] || 
                (factorsData[name].raw && factorsData[name].raw.every(v => v === null || v === undefined || (typeof v === 'number' && isNaN(v)))));
            
            // 显示/隐藏计算因子按钮
            if (missingFactors.length > 0 || hasMissingFactors) {
                $('#calculateFactorsPanel').show();
            } else {
                $('#calculateFactorsPanel').hide();
            }
            
            // 提取因子数据（优先使用API返回的factors数据，包含原始值和归一化值）
            if (selectedFactors.length > 0) {
                // 优先使用API返回的factors数据
                if (response.data.factors) {
                    console.log('使用API返回的factors数据');
                    selectedFactors.forEach(factor => {
                        const factorName = factor.name;
                        if (response.data.factors[factorName]) {
                            const factorData = response.data.factors[factorName];
                            factors[factorName] = {
                                name: factorName,
                                display_name: factor.display_name || factorName,
                                color: factor.color || '#58a6ff',
                                unit: factor.unit || '',
                                values: normalize && factorData.normalized ? factorData.normalized : factorData.raw,
                                rawValues: factorData.raw,
                                normalizedValues: factorData.normalized,
                                timestamps: factorData.timestamps
                            };
                            const validCount = factors[factorName].values.filter(v => v !== null && v !== undefined).length;
                            console.log(`✓ 提取因子 ${factorName}: ${validCount}/${factors[factorName].values.length} 个有效值 (${normalize ? '归一化' : '原始'})`);
                        } else {
                            console.warn(`⚠ API未返回因子 ${factorName} 的数据`);
                        }
                    });
                } else if (klines[0]) {
                    // 降级：从K线数据中提取（兼容旧格式）
                    console.log('从K线数据中提取因子（降级模式）');
                    selectedFactors.forEach(factor => {
                        const factorName = factor.name;
                        if (klines[0][factorName] !== undefined) {
                            factors[factorName] = {
                                name: factorName,
                                display_name: factor.display_name || factorName,
                                color: factor.color || '#58a6ff',
                                unit: factor.unit || '',
                                values: klines.map(k => k[factorName] !== undefined && k[factorName] !== null ? k[factorName] : null)
                            };
                            const validCount = factors[factorName].values.filter(v => v !== null && v !== undefined).length;
                            console.log(`✓ 提取因子 ${factorName}: ${validCount}/${factors[factorName].values.length} 个有效值`);
                        } else {
                            console.warn(`⚠ 因子 ${factorName} 在K线数据中不存在`);
                        }
                    });
                } else {
                    console.warn('⚠ 无法提取因子数据：既没有API返回的factors，也没有K线数据');
                }
            } else {
                console.warn('⚠ 未选中任何因子，不会显示因子曲线和因子值');
                console.log('提示：请在左侧面板勾选因子，然后重新加载数据');
            }
            
            console.log(`因子数据提取完成: ${Object.keys(factors).length} 个因子`);
            
            // 判断渲染方式：tick周期用分时图，其他用K线图
            const isTickMode = currentInterval === 'tick';
            chartManager.setData(klines, factors, isTickMode, false);
            
            // 加载L2和订单簿
            loadL2Trades();
            loadOrderbook('L1');
            
            $('#statusText').text('在线');
            $('.status-dot').removeClass('offline').addClass('online');
            
        } else {
            // 检查是否有详细错误信息
            const errorMessage = response.message || response.data?.message || '未找到数据';
            const reason = response.data?.reason || '';
            
            let alertMsg = `❌ ${errorMessage}\n\n`;
            alertMsg += `标的: ${currentSymbol}\n`;
            alertMsg += `日期: ${currentDate}\n`;
            alertMsg += `周期: ${currentInterval}\n`;
            
            if (reason === 'no_l2_data') {
                alertMsg += `\n原因: 该周期需要L2逐笔数据，但数据库中没有L2数据。`;
            } else {
                alertMsg += `\n可能原因:\n`;
                alertMsg += `1. 该日期该标的没有数据\n`;
                alertMsg += `2. Module 2 还未采集数据\n`;
                alertMsg += `3. 数据库连接问题`;
            }
            
            alert(alertMsg);
            console.warn('未找到数据:', response);
        }
    } catch (error) {
        console.error('加载K线数据失败:', error);
        console.error('错误详情:', error);
        console.error('错误响应:', error.responseJSON);
        const errorMsg = error.message || 
                        (error.responseJSON && error.responseJSON.message) || 
                        (error.responseJSON && error.responseJSON.data && error.responseJSON.data.message) ||
                        (error.responseText && error.responseText.substring(0, 200)) ||
                        '未知错误';
        alert(`❌ 加载数据失败\n\n${errorMsg}\n\n请检查:\n1. 网络连接是否正常\n2. Module 5 服务是否运行\n3. 数据库连接是否正常\n4. 查看浏览器控制台获取详细错误信息`);
        throw error;
    }
}

// 加载因子列表
async function loadFactorsList() {
    try {
        console.log('开始加载因子列表...');
        const response = await $.get('/api/factors/list');
        console.log('因子列表API响应:', response);
        if (response.success && response.data) {
            renderFactorsList(response.data);
        } else {
            console.error('加载因子列表失败:', response.message || '未知错误');
            $('#factorCategories').html('<div class="alert alert-warning">加载因子列表失败: ' + (response.message || '未知错误') + '</div>');
        }
    } catch (error) {
        console.error('加载因子列表失败:', error);
        // 显示错误提示
        $('#factorCategories').html('<div class="alert alert-warning">加载因子列表失败: ' + error.message + '</div>');
    }
}

// 渲染因子列表
function renderFactorsList(factorsData) {
    const container = $('#factorCategories');
    container.empty();
    
    const factors = factorsData.factors || [];
    const groups = factorsData.groups || {};
    
    // 按分组组织因子
    const groupedFactors = {};
    factors.forEach(factor => {
        const groupKey = factor.group || 'other';
        if (!groupedFactors[groupKey]) {
            groupedFactors[groupKey] = [];
        }
        groupedFactors[groupKey].push(factor);
    });
    
    // 分组颜色映射
    const groupColors = {
        'price_momentum': '#ff6b6b',
        'volume': '#4dabf7',
        'order_flow': '#51cf66',
        'surge_factors': '#ffd43b',
        'sentiment': '#845ef7',
        'technical': '#ff922b'
    };
    
    // 渲染每个分组
    Object.entries(groupedFactors).forEach(([groupKey, groupFactors]) => {
        const groupInfo = groups[groupKey] || { name: groupKey, description: '' };
        const groupColor = groupColors[groupKey] || '#999';
        
        const categoryHtml = `
            <div class="factor-category" data-group="${groupKey}">
                <div class="category-header" style="border-left: 3px solid ${groupColor};">
                    <strong>${groupInfo.name || groupKey}</strong>
                    <small class="text-muted">(${groupFactors.length})</small>
                </div>
                <div class="factor-list">
                    ${groupFactors.map(factor => {
                        const factorColor = factor.color || groupColor;
                        return `
                            <div class="factor-item">
                                <label class="factor-label" style="cursor: pointer;">
                                    <input type="checkbox" 
                                           class="factor-checkbox" 
                                           value="${factor.name}" 
                                           id="factor_${factor.name}"
                                           data-display="${factor.display_name || factor.name}"
                                           data-color="${factorColor}"
                                           data-unit="${factor.unit || ''}">
                                    <span class="factor-name" style="color: ${factorColor};">${factor.display_name || factor.name}</span>
                                    ${factor.unit ? `<small class="text-muted">(${factor.unit})</small>` : ''}
                                </label>
                            </div>
                        `;
                    }).join('')}
                </div>
            </div>
        `;
        container.append(categoryHtml);
    });
    
        // 默认选择3个重要因子（使用setTimeout确保DOM已渲染）
        setTimeout(() => {
        const defaultFactors = ['InstantReturn', 'BigOrderInflow', 'VWAP'];
        defaultFactors.forEach(factorName => {
            const checkbox = $(`#factor_${factorName}`);
            if (checkbox.length > 0) {
                checkbox.prop('checked', true);
            }
        });
        
        // 更新选中因子列表
        selectedFactors = [];
        $('.factor-checkbox:checked').each(function() {
            const $checkbox = $(this);
            selectedFactors.push({
                name: $checkbox.val(),
                display_name: $checkbox.data('display') || $checkbox.val(),
                color: $checkbox.data('color') || '#58a6ff',
                unit: $checkbox.data('unit') || ''
            });
        });
        
        // 同步到全局变量
        window.selectedFactors = selectedFactors;
        
        // 触发因子变化事件
        $(document).trigger('factors:changed', [selectedFactors, 'overlay']);
        
        console.log(`✓ 因子列表加载完成: ${factors.length} 个因子，默认选择 ${selectedFactors.length} 个`, selectedFactors.map(f => f.name));
    }, 100);
    
    console.log(`✓ 因子列表渲染完成: ${factors.length} 个因子`);
}

// 全选因子
function selectAllFactors() {
    const allChecked = $('.factor-checkbox').length === $('.factor-checkbox:checked').length;
    $('.factor-checkbox').prop('checked', !allChecked);
    selectedFactors = [];
    $('.factor-checkbox:checked').each(function() {
        const $checkbox = $(this);
        selectedFactors.push({
            name: $checkbox.val(),
            display_name: $checkbox.data('display') || $checkbox.val(),
            color: $checkbox.data('color') || '#58a6ff',
            unit: $checkbox.data('unit') || ''
        });
    });
    window.selectedFactors = selectedFactors;
    $(document).trigger('factors:changed', [selectedFactors, 'overlay']);
}

// 切换左侧面板
function toggleLeftPanel() {
    $('#leftPanel').toggleClass('collapsed');
}

// 加载L2成交
async function loadL2Trades() {
    try {
        let params = { symbol: currentSymbol, limit: 6 };
        if (currentDate) {
            // 优先按交易日查询，避免历史日与当前时间窗不一致
            params.date = currentDate;
        } else {
            // 退回到时间窗查询（最近5分钟）
            const now = new Date();
            const start = new Date(now.getTime() - 5 * 60 * 1000);
            params.start = start.toISOString();
            params.end = now.toISOString();
        }

        const response = await $.get('/api/l2/trades', params);
        
        if (response.success) {
            updateL2Display(response.data);
        }
    } catch (error) {
        console.error('加载L2失败:', error);
    }
}

// 更新L2显示
function updateL2Display(trades) {
    const container = $('#l2TradesList');
    container.empty();
    
    if (!trades || trades.length === 0) {
        container.html('<div class="empty-message">暂无数据</div>');
        return;
    }
    
    trades.forEach(trade => {
        const isBuy = trade.type === 'B' || trade.side === 'B';
        const arrow = isBuy ? '▲' : '▼';
        const sideClass = isBuy ? 'buy-side' : 'sell-side';
        const arrowClass = isBuy ? 'buy' : 'sell';
        
        // 处理时间格式：可能是'time'或'timestamp'
        let timeStr = '';
        if (trade.time) {
            timeStr = typeof trade.time === 'string' && trade.time.length > 8 
                ? trade.time.substring(11, 19) 
                : trade.time;
        } else if (trade.timestamp) {
            timeStr = typeof trade.timestamp === 'string' && trade.timestamp.length > 8
                ? trade.timestamp.substring(11, 19)
                : trade.timestamp;
        }
        
        const html = `
            <div class="l2-trade-item ${sideClass}">
                <span class="col-price">${trade.price.toFixed(2)}</span>
                <span class="col-volume">${trade.volume}</span>
                <span class="col-type"><span class="trade-arrow ${arrowClass}">${arrow}</span></span>
                <span class="col-time">${timeStr}</span>
            </div>
        `;
        container.append(html);
    });
}

// 加载订单簿
async function loadOrderbook(level) {
    if (!currentSymbol || !currentDate) {
        console.warn('缺少标的或日期，无法加载订单簿');
        return;
    }
    
    try {
        const response = await $.get('/api/orderbook', {
            symbol: currentSymbol,
            date: currentDate,  // 传递日期字符串
            level: level
        });
        
        if (response.success && response.data) {
            renderOrderbook(response.data);
        }
    } catch (error) {
        console.error('加载订单簿失败:', error);
    }
}

// 渲染订单簿
function renderOrderbook(data) {
    const container = $('#orderbookDisplay');
    container.empty();
    
    if (!data.asks || !data.bids) {
        container.html('<div class="empty-message">暂无数据</div>');
        return;
    }
    
    // 卖盘（倒序显示）
    data.asks.reverse().forEach((ask, idx) => {
        const html = `
            <div class="orderbook-row ask-row">
                <span class="ob-level">卖${data.asks.length - idx}</span>
                <span class="ob-price">${ask.price.toFixed(2)}</span>
                <span class="ob-volume">${ask.volume}</span>
            </div>
        `;
        container.append(html);
    });
    
    // 最新价
    if (data.last_price) {
        container.append(`
            <div class="orderbook-mid">
                <div class="mid-price">${data.last_price.toFixed(2)}</div>
                <div class="mid-label">最新价</div>
            </div>
        `);
    }
    
    // 买盘
    data.bids.forEach((bid, idx) => {
        const html = `
            <div class="orderbook-row bid-row">
                <span class="ob-level">买${idx + 1}</span>
                <span class="ob-price">${bid.price.toFixed(2)}</span>
                <span class="ob-volume">${bid.volume}</span>
            </div>
        `;
        container.append(html);
    });
}

// WebSocket连接
function connectWebSocket() {
    if (!config || !config.websocket || !config.websocket.enabled) {
        return;
    }
    
    const wsUrl = `ws://${config.websocket.host}:${config.websocket.port}/`;
    console.log('连接WebSocket:', wsUrl);
    
    try {
        wsConnection = new WebSocket(wsUrl);
        
        wsConnection.onopen = () => {
            console.log('✓ WebSocket连接成功');
            $('#statusText').text('在线');
            $('.status-dot').removeClass('offline').addClass('online');
            
            // 订阅当前标的
            if (currentSymbol) {
                wsConnection.send(JSON.stringify({
                    action: 'subscribe',
                    symbol: currentSymbol
                }));
            }
        };
        
        wsConnection.onmessage = (event) => {
            try {
                const data = JSON.parse(event.data);
                handleWebSocketMessage(data);
            } catch (error) {
                console.error('解析WebSocket消息失败:', error);
            }
        };
        
        wsConnection.onerror = (error) => {
            console.error('✗ WebSocket错误:', error);
        };
        
        wsConnection.onclose = () => {
            console.log('WebSocket连接关闭');
            $('#statusText').text('离线');
            $('.status-dot').removeClass('online').addClass('offline');
            
            // 5秒后重连
            wsReconnectTimer = setTimeout(() => {
                console.log('尝试重连WebSocket...');
                connectWebSocket();
            }, 5000);
        };
        
    } catch (error) {
        console.error('WebSocket连接失败:', error);
    }
}

// 处理WebSocket消息
function handleWebSocketMessage(data) {
    // 根据消息类型处理
    if (data.type === 'tick') {
        // 处理tick数据
    } else if (data.type === 'l2_trade') {
        // 处理L2成交
    } else if (data.type === 'orderbook') {
        // 处理订单簿更新
    }
}

// 检查因子数据可用性
async function checkFactorData() {
    if (!currentSymbol || !currentDate) {
        alert('请先选择标的和日期');
        return;
    }
    
    // 获取选中的因子列表
    const factorNames = selectedFactors.map(f => f.name);
    const factorsParam = factorNames.length > 0 ? factorNames.join(',') : '';
    
    // 显示模态框
    const modalElement = document.getElementById('factorCheckModal');
    if (!modalElement) {
        alert('模态框元素不存在，请刷新页面重试');
        return;
    }
    const modal = new bootstrap.Modal(modalElement);
    modal.show();
    
    const resultDiv = $('#factorCheckResult');
    resultDiv.html(`
        <div class="text-center">
            <div class="spinner-border text-primary" role="status">
                <span class="visually-hidden">检查中...</span>
            </div>
            <p class="mt-2">正在检查因子数据...</p>
        </div>
    `);
    
    try {
        const params = {
            symbol: currentSymbol,
            date: currentDate
        };
        
        if (factorsParam) {
            params.factors = factorsParam;
        }
        
        const response = await $.get('/api/factors/check', params);
        
        if (response.success) {
            const data = response.data;
            const summary = data.summary;
            
            let html = `
                <div class="mb-3">
                    <h6>检查结果</h6>
                    <div class="alert alert-info">
                        <strong>标的:</strong> ${data.symbol}<br>
                        <strong>日期:</strong> ${data.date}<br>
                        <strong>检查因子数:</strong> ${summary.total_factors}<br>
                        <strong>可用因子数:</strong> <span class="text-success">${summary.available_factors}</span><br>
                        <strong>不可用因子数:</strong> <span class="text-danger">${summary.unavailable_factors}</span><br>
                        <strong>可用率:</strong> ${summary.availability_rate}%
                    </div>
                </div>
            `;
            
            if (Object.keys(data.factors).length > 0) {
                html += '<div class="table-responsive"><table class="table table-dark table-sm">';
                html += '<thead><tr><th>因子名称</th><th>状态</th><th>数据点数</th><th>有效点数</th><th>覆盖率</th><th>时间范围</th></tr></thead>';
                html += '<tbody>';
                
                Object.entries(data.factors).forEach(([factorName, factorInfo]) => {
                    if (factorInfo.available) {
                        html += `<tr class="table-success">
                            <td><strong>${factorName}</strong></td>
                            <td><span class="badge bg-success">✓ 可用</span></td>
                            <td>${factorInfo.data_count}</td>
                            <td>${factorInfo.valid_count}</td>
                            <td>${factorInfo.coverage}%</td>
                            <td><small>${factorInfo.min_time ? factorInfo.min_time.substring(11, 19) : '-'} ~ ${factorInfo.max_time ? factorInfo.max_time.substring(11, 19) : '-'}</small></td>
                        </tr>`;
                    } else {
                        html += `<tr class="table-danger">
                            <td><strong>${factorName}</strong></td>
                            <td><span class="badge bg-danger">✗ 不可用</span></td>
                            <td colspan="4"><small class="text-muted">${factorInfo.reason || '未知原因'}</small></td>
                        </tr>`;
                    }
                });
                
                html += '</tbody></table></div>';
            } else {
                html += '<div class="alert alert-warning">没有找到因子数据</div>';
            }
            
            // 显示模块状态
            if (data.module25_available || data.module3_available) {
                html += '<div class="alert alert-info mt-3">';
                html += '<h6>📡 模块状态</h6>';
                if (data.module25_available) {
                    html += `<p><strong>Module 2.5 (流式因子):</strong> <span class="text-success">✓ 运行中</span>`;
                    if (data.module25_calculator_ready) {
                        html += ' - 计算器就绪';
                    }
                    if (data.module25_db_connected) {
                        html += ' - 数据库已连接';
                    }
                    html += '</p>';
                } else {
                    html += '<p><strong>Module 2.5 (流式因子):</strong> <span class="text-danger">✗ 未运行</span></p>';
                }
                if (data.module3_available) {
                    html += `<p><strong>Module 3 (批量因子):</strong> <span class="text-success">✓ 运行中</span></p>`;
                } else {
                    html += '<p><strong>Module 3 (批量因子):</strong> <span class="text-danger">✗ 未运行</span></p>';
                }
                html += '</div>';
            }
            
            // 添加提示信息和自动计算按钮
            if (summary.available_factors === 0) {
                html += `
                    <div class="alert alert-warning mt-3">
                        <h6>⚠️ 没有可用的因子数据</h6>
                        <p>可能的原因：</p>
                        <ul>
                            <li>该日期该标的没有因子数据</li>
                            <li>Module 2.5 或 Module 3 还未计算因子</li>
                            <li>数据库连接问题</li>
                        </ul>
                        <p><strong>解决方法：</strong></p>
                        <ol>
                            <li>确保 Module 2 已采集数据</li>
                            <li>启动 Module 2.5（流式因子）或 Module 3（批量因子）</li>
                            <li>点击下方按钮自动计算因子</li>
                        </ol>
                    </div>
                `;
                
                // 添加自动计算按钮
                if (data.module25_available || data.module3_available) {
                    html += `
                        <div class="mt-3">
                            <button class="btn btn-primary" id="autoCalculateBtn" onclick="autoCalculateFactors()">
                                🚀 自动计算因子
                            </button>
                            <small class="text-muted d-block mt-2">
                                ${data.module25_available ? '将使用 Module 2.5 流式计算' : '将使用 Module 3 批量计算'}
                            </small>
                        </div>
                    `;
                }
            } else if (summary.unavailable_factors > 0) {
                html += `
                    <div class="alert alert-info mt-3">
                        <h6>💡 提示</h6>
                        <p>部分因子不可用。如果需要在图表中显示这些因子，请：</p>
                        <ul>
                            <li>确保 Module 3 已计算这些因子</li>
                            <li>检查因子名称是否正确</li>
                            <li>确认该日期有对应的因子数据</li>
                        </ul>
                    </div>
                `;
            }
            
            resultDiv.html(html);
        } else {
            resultDiv.html(`
                <div class="alert alert-danger">
                    <h6>检查失败</h6>
                    <p>${response.message || '未知错误'}</p>
                </div>
            `);
        }
    } catch (error) {
        console.error('检查因子数据失败:', error);
        const errorMsg = error.message || 
                        (error.responseJSON && error.responseJSON.message) || 
                        '未知错误';
        resultDiv.html(`
            <div class="alert alert-danger">
                <h6>检查失败</h6>
                <p>${errorMsg}</p>
                <p class="mt-2"><small>请检查：</small></p>
                <ul class="small">
                    <li>网络连接是否正常</li>
                    <li>Module 5 服务是否运行</li>
                    <li>数据库连接是否正常</li>
                </ul>
            </div>
        `);
    }
}

// 自动计算因子
async function autoCalculateFactors() {
    if (!currentSymbol || !currentDate) {
        alert('请先选择标的和日期');
        return;
    }
    
    const btn = $('#autoCalculateBtn');
    const originalText = btn.html();
    btn.prop('disabled', true).html('<span class="spinner-border spinner-border-sm"></span> 计算中...');
    
    try {
        // 获取选中的因子列表
        const factorNames = selectedFactors.map(f => f.name);
        const factorsParam = factorNames.length > 0 ? factorNames.join(',') : null;
        
        const payload = {
            symbol: currentSymbol,
            date: currentDate,
            factors: factorsParam
        };
        
        const response = await $.ajax({
            url: '/api/factors/calculate',
            method: 'POST',
            contentType: 'application/json',
            data: JSON.stringify(payload),
            timeout: 60000  // 60秒超时
        });
        
        if (response.success) {
            alert('✓ 因子计算已启动！\n\n计算完成后，请重新点击"检查因子"按钮查看结果。');
            
            // 5秒后自动重新检查
            setTimeout(() => {
                $('#checkFactorsBtn').click();
            }, 5000);
        } else {
            alert('✗ 计算启动失败：' + (response.message || '未知错误'));
        }
    } catch (error) {
        console.error('自动计算因子失败:', error);
        const errorMsg = error.message || 
                        (error.responseJSON && error.responseJSON.message) || 
                        '未知错误';
        alert('✗ 自动计算因子失败：' + errorMsg + '\n\n请检查：\n1. Module 2.5 或 Module 3 是否运行\n2. 网络连接是否正常');
    } finally {
        btn.prop('disabled', false).html(originalText);
    }
}

// 初始化多区间突破图组件
function initializeRangeBreakoutChart() {
    console.log('初始化多区间突破图组件...');
    
    // 创建图表容器
    const container = document.createElement('div');
    container.id = 'rangeBreakoutChartContainer';
    container.style.cssText = 'width: 100%; height: 500px; margin: 20px 0;';
    
    // 插入到页面中（可以根据需要调整位置）
    const mainContainer = document.getElementById('mainChartContainer');
    if (mainContainer && mainContainer.parentNode) {
        mainContainer.parentNode.insertBefore(container, mainContainer.nextSibling);
    }
    
    // 创建多区间突破图实例
    try {
        window.rangeBreakoutChart = new RangeBreakoutChart('rangeBreakoutChartContainer', {
            width: 1200,
            height: 500,
            theme: 'dark',
            showVolume: true,
            ranges: [
                { name: '支撑阻力1', support: 10.5, resistance: 12.8 },
                { name: '支撑阻力2', support: 9.2, resistance: 14.1 },
                { name: '支撑阻力3', support: 8.5, resistance: 15.3 }
            ]
        });
        
        console.log('✓ 多区间突破图组件初始化完成');
    } catch (error) {
        console.error('初始化多区间突破图失败:', error);
    }
}

// 测试多区间突破图
function testRangeBreakoutChart() {
    if (!window.rangeBreakoutChart) {
        console.error('多区间突破图组件未初始化');
        return;
    }
    
    // 生成测试数据
    const testData = {
        time: Array.from({length: 100}, (_, i) => `09:${i.toString().padStart(2, '0')}`),
        price: Array.from({length: 100}, (_, i) => 10 + Math.sin(i * 0.1) * 3 + Math.random()),
        volume: Array.from({length: 100}, () => Math.floor(Math.random() * 1000) + 100)
    };
    
    // 设置数据
    window.rangeBreakoutChart.setData(testData);
    console.log('✓ 多区间突破图测试数据已加载');
}

console.log('✓ main.js loaded (with ECharts support)');
