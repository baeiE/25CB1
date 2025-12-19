/**
 * 仪表盘主应用
 * 整合所有组件和功能
 */

// 全局变量
let gridManager = null;
let appConfig = null;
let currentSymbol = '';
let currentDate = '';
let currentInterval = '1m';
let currentTheme = 'dark';
let wsConnection = null;

// 页面加载完成后初始化
$(document).ready(async function() {
    console.log('🚀 专业交易分析系统启动...');
    
    await initializeApp();
});

/**
 * 初始化应用
 */
async function initializeApp() {
    try {
        // 1. 加载配置
        await loadConfig();
        
        // 2. 检查URL参数（回测会话）
        const urlParams = new URLSearchParams(window.location.search);
        const backtestSession = urlParams.get('backtest_session');
        if (backtestSession) {
            console.log('检测到回测会话:', backtestSession);
            await loadBacktestTrades(backtestSession);
        }
        
        // 3. 加载日期和标的数据
        await loadDates();
        
        // 4. 初始化 GridStack
        initializeGrid();
        
        // 5. 加载默认布局
        loadDefaultLayout();
        
        // 6. 绑定事件
        bindGlobalEvents();
        
        // 7. 连接 WebSocket（如果启用）
        if (appConfig.websocket && appConfig.websocket.enabled) {
            connectWebSocket();
        }
        
        // 8. 加载主题
        loadTheme();
        
        console.log('✅ 系统初始化完成');
        showNotification('系统已就绪', 'success');
        
    } catch (error) {
        console.error('❌ 初始化失败:', error);
        showNotification('系统初始化失败: ' + error.message, 'danger');
    }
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
                showNotification(`已加载回测交易数据（${symbolCount}个标的，${response.count || 0}笔交易）`, 'info');
                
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
                showNotification('该回测会话没有交易数据', 'warning');
                // 触发空数据事件
                $(document).trigger('backtest:trades-loaded', [{}]);
            }
        } else {
            throw new Error(response.message || '加载回测交易数据失败');
        }
    } catch (error) {
        console.error('加载回测交易数据失败:', error);
        showNotification('加载回测交易数据失败: ' + error.message, 'warning');
    }
}

/**
 * 加载配置
 */
async function loadConfig() {
    try {
        const response = await $.get('/api/config');
        if (response.success) {
            appConfig = response.data;
            window.appConfig = appConfig; // 全局可访问
            console.log('✓ 配置加载成功');
        } else {
            throw new Error(response.message || '加载配置失败');
        }
    } catch (error) {
        console.error('加载配置失败:', error);
        // 使用默认配置
        appConfig = getDefaultConfig();
    }
}

/**
 * 获取默认配置
 */
function getDefaultConfig() {
    return {
        supported_intervals: ['1m', '5m', '10m', '30m', '1h', '1d'],
        default_interval: '1m',
        dashboard: {
            default_layout: 'trading',
            grid_columns: 12,
            grid_row_height: 50
        },
        money_flow: {
            big_order_threshold: 500,
            super_order_threshold: 5000
        },
        alerts: {
            enabled: true,
            sound_enabled: true
        }
    };
}

/**
 * 加载日期列表
 */
async function loadDates() {
    try {
        const response = await $.get('/api/dates');
        if (response.success && response.data.length > 0) {
            const select = $('#dateSelect');
            select.empty();
            
            response.data.forEach(date => {
                select.append(`<option value="${date}">${date}</option>`);
            });
            
            // 默认选择最新日期
            currentDate = response.data[0];
            select.val(currentDate);
            console.log('✓ 日期列表加载完成');
            
            // 加载标的列表
            await loadSymbols(currentDate);
        } else {
            console.warn('⚠ 未找到日期数据');
        }
    } catch (error) {
        console.error('加载日期列表失败:', error);
    }
}

/**
 * 加载标的列表
 */
async function loadSymbols(date) {
    if (!date) return;
    
    try {
        const response = await $.get('/api/symbols', { date });
        if (response.success && response.data.length > 0) {
            const select = $('#symbolSelect');
            select.empty();
            
            response.data.forEach(symbol => {
                select.append(`<option value="${symbol}">${symbol}</option>`);
            });
            
            // 默认选择第一个
            currentSymbol = response.data[0];
            select.val(currentSymbol);
            console.log('✓ 标的列表加载完成');
            
            // 触发数据加载
            $(document).trigger('symbol:changed', [currentSymbol]);
        }
    } catch (error) {
        console.error('加载标的列表失败:', error);
    }
}

/**
 * 初始化 GridStack
 */
function initializeGrid() {
    gridManager = new GridManager('dashboardGrid', {
        column: appConfig.dashboard?.grid_columns || 12,
        cellHeight: appConfig.dashboard?.grid_row_height || 50,
        margin: 10,
        float: false,
        disableOneColumnMode: true,
        animate: true
    });
    
    // 绑定组件操作
    bindComponentActions(gridManager);
    
    console.log('✓ GridStack 初始化完成');
}

/**
 * 加载默认布局
 */
function loadDefaultLayout() {
    const defaultLayout = appConfig.dashboard?.default_layout || 'trading';
    gridManager.loadLayout(defaultLayout);
    
    // 更新按钮状态
    $(`.layout-btn[data-layout="${defaultLayout}"]`).addClass('active')
        .siblings().removeClass('active');
}

/**
 * 绑定全局事件
 */
function bindGlobalEvents() {
    // 标的选择
    $('#symbolSelect').on('change', function() {
        currentSymbol = $(this).val();
        console.log('切换标的:', currentSymbol);
        $(document).trigger('symbol:changed', [currentSymbol]);
    });
    
    // 日期选择
    $('#dateSelect').on('change', function() {
        currentDate = $(this).val();
        console.log('切换日期:', currentDate);
        loadSymbols(currentDate);
    });
    
    // 周期选择
    $('#intervalButtons .btn').on('click', function() {
        $(this).addClass('active').siblings().removeClass('active');
        currentInterval = $(this).data('interval');
        console.log('切换周期:', currentInterval);
        $(document).trigger('interval:changed', [currentInterval]);
    });
    
    // 布局切换
    $('.layout-btn').on('click', function() {
        $(this).addClass('active').siblings().removeClass('active');
        const layout = $(this).data('layout');
        gridManager.loadLayout(layout);
    });
    
    // 主题切换
    $('#themeToggle').on('click', function() {
        toggleTheme();
    });
    
    // 全屏
    $('#fullscreenBtn').on('click', function() {
        toggleFullscreen();
    });
    
    // 键盘快捷键
    bindKeyboardShortcuts();
}

/**
 * 绑定键盘快捷键
 */
function bindKeyboardShortcuts() {
    $(document).on('keydown', function(e) {
        // Ctrl/Cmd + R: 刷新所有组件
        if ((e.ctrlKey || e.metaKey) && e.key === 'r') {
            e.preventDefault();
            gridManager.refreshAll();
            showNotification('已刷新所有组件', 'info');
        }
        
        // Ctrl/Cmd + S: 保存当前布局
        if ((e.ctrlKey || e.metaKey) && e.key === 's') {
            e.preventDefault();
            saveCurrentLayout();
        }
        
        // Ctrl/Cmd + E: 导出数据
        if ((e.ctrlKey || e.metaKey) && e.key === 'e') {
            e.preventDefault();
            exportAllData();
        }
        
        // F11: 全屏
        if (e.key === 'F11') {
            e.preventDefault();
            toggleFullscreen();
        }
        
        // Esc: 退出全屏
        if (e.key === 'Escape' && document.fullscreenElement) {
            document.exitFullscreen();
        }
    });
}

/**
 * 连接 WebSocket
 */
function connectWebSocket() {
    const wsUrl = `ws://${window.location.hostname}:${appConfig.websocket.port}`;
    
    try {
        wsConnection = new WebSocket(wsUrl);
        
        wsConnection.onopen = () => {
            console.log('✓ WebSocket 已连接');
            updateConnectionStatus(true);
        };
        
        wsConnection.onmessage = (event) => {
            try {
                const data = JSON.parse(event.data);
                handleWebSocketMessage(data);
            } catch (error) {
                console.error('解析 WebSocket 消息失败:', error);
            }
        };
        
        wsConnection.onerror = (error) => {
            console.error('WebSocket 错误:', error);
            updateConnectionStatus(false);
        };
        
        wsConnection.onclose = () => {
            console.log('WebSocket 已断开');
            updateConnectionStatus(false);
            
            // 5秒后重连
            setTimeout(() => {
                console.log('尝试重新连接 WebSocket...');
                connectWebSocket();
            }, 5000);
        };
    } catch (error) {
        console.error('WebSocket 连接失败:', error);
        updateConnectionStatus(false);
    }
}

/**
 * 处理 WebSocket 消息
 */
function handleWebSocketMessage(data) {
    switch (data.type) {
        case 'kline':
            $(document).trigger('ws:kline', [data.payload]);
            break;
        case 'orderbook':
            $(document).trigger('ws:orderbook', [data.payload]);
            break;
        case 'trade':
            $(document).trigger('ws:trade', [data.payload]);
            break;
        case 'alert':
            handleAlert(data.payload);
            break;
        default:
            console.warn('未知的消息类型:', data.type);
    }
}

/**
 * 更新连接状态
 */
function updateConnectionStatus(connected) {
    const statusDot = $('#statusDot');
    const statusText = $('#statusText');
    
    if (connected) {
        statusDot.removeClass('offline').addClass('online');
        statusText.text('在线');
    } else {
        statusDot.removeClass('online').addClass('offline');
        statusText.text('离线');
    }
}

/**
 * 切换主题
 */
function toggleTheme() {
    currentTheme = currentTheme === 'dark' ? 'light' : 'dark';
    
    if (currentTheme === 'light') {
        $('body').addClass('light-theme');
        $('#themeIcon').text('☀️');
    } else {
        $('body').removeClass('light-theme');
        $('#themeIcon').text('🌙');
    }
    
    localStorage.setItem('theme', currentTheme);
    
    // 通知所有组件主题已更改
    $(document).trigger('theme:changed', [currentTheme]);
    
    // 刷新所有图表
    gridManager.refreshAll();
}

/**
 * 加载主题
 */
function loadTheme() {
    const savedTheme = localStorage.getItem('theme');
    if (savedTheme && savedTheme !== currentTheme) {
        toggleTheme();
    }
}

/**
 * 切换全屏
 */
function toggleFullscreen() {
    if (!document.fullscreenElement) {
        document.documentElement.requestFullscreen();
    } else {
        document.exitFullscreen();
    }
}

/**
 * 保存当前布局
 */
function saveCurrentLayout() {
    const name = prompt('请输入布局名称:');
    if (name) {
        if (gridManager.saveCurrentLayout(name)) {
            showNotification(`布局 "${name}" 已保存`, 'success');
        } else {
            showNotification('保存布局失败', 'danger');
        }
    }
}

/**
 * 导出所有数据
 */
function exportAllData() {
    const components = gridManager.getAllComponents();
    const files = [];
    
    components.forEach(component => {
        if (component.data) {
            files.push({
                name: `${component.id}.json`,
                content: JSON.stringify(component.data, null, 2)
            });
        }
    });
    
    if (files.length > 0) {
        ExportUtils.exportZip(files, `export-${currentSymbol}-${Date.now()}.zip`);
    } else {
        showNotification('没有可导出的数据', 'warning');
    }
}

/**
 * 处理预警
 */
function handleAlert(alertData) {
    // 播放音效
    if (appConfig.alerts.sound_enabled) {
        const soundType = alertData.level === 'danger' ? 'error' : 
                         alertData.level === 'warning' ? 'warning' : 'beep';
        audioManager.play(soundType);
    }
    
    // 显示通知
    showNotification(alertData.message, alertData.level || 'info', {
        duration: 5000,
        title: alertData.title || '预警'
    });
    
    // 浏览器通知
    if (appConfig.alerts.notification_enabled && 'Notification' in window) {
        if (Notification.permission === 'granted') {
            new Notification(alertData.title || '预警', {
                body: alertData.message,
                icon: '/static/img/icon.png'
            });
        }
    }
}

/**
 * 显示通知
 */
function showNotification(message, type = 'info', options = {}) {
    const container = $('#alertContainer');
    const duration = options.duration || 3000;
    const title = options.title || '';
    
    const alertHTML = `
        <div class="alert-item ${type} fade-in">
            <div class="alert-header">
                <span class="alert-title">${title || type.toUpperCase()}</span>
                <button class="alert-close">&times;</button>
            </div>
            <div class="alert-message">${message}</div>
            <div class="alert-time">${new Date().toLocaleTimeString('zh-CN')}</div>
        </div>
    `;
    
    const alertEl = $(alertHTML);
    container.append(alertEl);
    
    // 绑定关闭按钮
    alertEl.find('.alert-close').on('click', function() {
        alertEl.fadeOut(300, function() {
            $(this).remove();
        });
    });
    
    // 自动消失
    if (duration > 0) {
        setTimeout(() => {
            alertEl.fadeOut(300, function() {
                $(this).remove();
            });
        }, duration);
    }
}

/**
 * 显示加载覆盖层
 */
function showLoading(text = '加载中...') {
    const overlay = $('#loadingOverlay');
    overlay.find('.loading-text').text(text);
    overlay.fadeIn(200);
}

/**
 * 隐藏加载覆盖层
 */
function hideLoading() {
    $('#loadingOverlay').fadeOut(200);
}

/**
 * 请求浏览器通知权限
 */
function requestNotificationPermission() {
    if ('Notification' in window && Notification.permission === 'default') {
        Notification.requestPermission().then(permission => {
            console.log('通知权限:', permission);
        });
    }
}

// 页面加载时请求通知权限
setTimeout(requestNotificationPermission, 2000);

