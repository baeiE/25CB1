// Module 8: 通用工具函数

// API基础URL
const API_BASE = '';

// 通用API请求函数
async function apiRequest(endpoint, options = {}) {
    try {
        const response = await fetch(API_BASE + endpoint, {
            headers: {
                'Content-Type': 'application/json',
                ...options.headers
            },
            ...options
        });
        
        const data = await response.json();
        
        if (!response.ok) {
            throw new Error(data.message || '请求失败');
        }
        
        return data;
    } catch (error) {
        console.error('API请求错误:', error);
        throw error;
    }
}

// GET请求
async function apiGet(endpoint) {
    return apiRequest(endpoint, { method: 'GET' });
}

// POST请求
async function apiPost(endpoint, data) {
    return apiRequest(endpoint, {
        method: 'POST',
        body: JSON.stringify(data)
    });
}

// 格式化数字
function formatNumber(num, decimals = 2) {
    if (num === null || num === undefined || isNaN(num)) {
        return '0.00';
    }
    return Number(num).toFixed(decimals);
}

// 格式化百分比
function formatPercent(num, decimals = 2) {
    if (num === null || num === undefined || isNaN(num)) {
        return '0.00%';
    }
    return (Number(num) * 100).toFixed(decimals) + '%';
}

// 格式化金额
function formatCurrency(num, decimals = 2) {
    if (num === null || num === undefined || isNaN(num)) {
        return '¥0.00';
    }
    return '¥' + Number(num).toLocaleString('zh-CN', {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals
    });
}

// 格式化日期时间
function formatDateTime(dateStr) {
    if (!dateStr) return '-';
    const date = new Date(dateStr);
    return date.toLocaleString('zh-CN', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit'
    });
}

// 格式化日期
function formatDate(dateStr) {
    if (!dateStr) return '-';
    const date = new Date(dateStr);
    return date.toLocaleDateString('zh-CN');
}

// 格式化时间
function formatTime(dateStr) {
    if (!dateStr) return '-';
    const date = new Date(dateStr);
    return date.toLocaleTimeString('zh-CN');
}

// 计算时间差（返回秒数）
function getTimeDiff(start, end) {
    const startTime = new Date(start);
    const endTime = end ? new Date(end) : new Date();
    return Math.floor((endTime - startTime) / 1000);
}

// 格式化持续时间
function formatDuration(seconds) {
    if (!seconds || seconds < 0) return '0秒';
    
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const secs = Math.floor(seconds % 60);
    
    const parts = [];
    if (hours > 0) parts.push(`${hours}小时`);
    if (minutes > 0) parts.push(`${minutes}分`);
    if (secs > 0 || parts.length === 0) parts.push(`${secs}秒`);
    
    return parts.join('');
}

// 显示通知
function showNotification(message, type = 'info') {
    // 简单的通知实现，可以后续改为使用toast库
    const alertClass = {
        'success': 'alert-success',
        'error': 'alert-danger',
        'warning': 'alert-warning',
        'info': 'alert-info'
    }[type] || 'alert-info';
    
    const alertHTML = `
        <div class="alert ${alertClass} alert-dismissible fade show" role="alert" style="position: fixed; top: 20px; right: 20px; z-index: 9999; min-width: 300px;">
            ${message}
            <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
        </div>
    `;
    
    document.body.insertAdjacentHTML('beforeend', alertHTML);
    
    // 3秒后自动移除
    setTimeout(() => {
        const alerts = document.querySelectorAll('.alert');
        if (alerts.length > 0) {
            alerts[alerts.length - 1].remove();
        }
    }, 3000);
}

// 显示加载状态
function showLoading(elementId) {
    const element = document.getElementById(elementId);
    if (element) {
        element.innerHTML = '<div class="spinner"></div>';
    }
}

// 隐藏加载状态
function hideLoading(elementId) {
    const element = document.getElementById(elementId);
    if (element) {
        element.innerHTML = '';
    }
}

// 获取URL参数
function getUrlParam(param) {
    const urlParams = new URLSearchParams(window.location.search);
    return urlParams.get(param);
}

// 设置URL参数
function setUrlParam(param, value) {
    const url = new URL(window.location);
    url.searchParams.set(param, value);
    window.history.pushState({}, '', url);
}

// 防抖函数
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

// 节流函数
function throttle(func, limit) {
    let inThrottle;
    return function(...args) {
        if (!inThrottle) {
            func.apply(this, args);
            inThrottle = true;
            setTimeout(() => inThrottle = false, limit);
        }
    };
}

// ECharts通用配置
function getChartTheme() {
    return {
        color: ['#667eea', '#764ba2', '#27ae60', '#e74c3c', '#f39c12', '#3498db'],
        backgroundColor: 'transparent',
        textStyle: {
            fontFamily: 'Segoe UI, Tahoma, Geneva, Verdana, sans-serif'
        },
        grid: {
            left: '3%',
            right: '4%',
            bottom: '3%',
            containLabel: true
        }
    };
}

// 创建ECharts实例
function createChart(containerId) {
    const container = document.getElementById(containerId);
    if (!container) {
        console.error('图表容器不存在:', containerId);
        return null;
    }
    return echarts.init(container);
}

// 更新图表大小
function resizeChart(chart) {
    if (chart) {
        chart.resize();
    }
}

// 窗口调整大小时更新所有图表
const charts = [];
window.addEventListener('resize', debounce(() => {
    charts.forEach(chart => resizeChart(chart));
}, 250));

// 注册图表（用于自动调整大小）
function registerChart(chart) {
    if (chart && !charts.includes(chart)) {
        charts.push(chart);
    }
}

// 颜色工具
function getSignalColor(signalType) {
    const colors = {
        'surge': '#27ae60',
        'end': '#e74c3c',
        'stable': '#3498db'
    };
    return colors[signalType] || '#999';
}

function getChangeColor(value) {
    if (value > 0) return '#27ae60';
    if (value < 0) return '#e74c3c';
    return '#999';
}

// 导出CSV
function exportToCSV(data, filename) {
    if (!data || data.length === 0) {
        showNotification('没有数据可导出', 'warning');
        return;
    }
    
    // 获取列名
    const headers = Object.keys(data[0]);
    
    // 构建CSV内容
    let csv = headers.join(',') + '\n';
    data.forEach(row => {
        const values = headers.map(header => {
            const value = row[header];
            // 如果值包含逗号或引号，需要用引号包裹
            if (typeof value === 'string' && (value.includes(',') || value.includes('"'))) {
                return '"' + value.replace(/"/g, '""') + '"';
            }
            return value;
        });
        csv += values.join(',') + '\n';
    });
    
    // 创建下载链接
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = filename || 'export.csv';
    link.click();
    
    showNotification('CSV导出成功', 'success');
}

// 复制到剪贴板
async function copyToClipboard(text) {
    try {
        await navigator.clipboard.writeText(text);
        showNotification('已复制到剪贴板', 'success');
    } catch (err) {
        console.error('复制失败:', err);
        showNotification('复制失败', 'error');
    }
}

// 全局错误处理
window.addEventListener('error', (event) => {
    console.error('全局错误:', event.error);
});

window.addEventListener('unhandledrejection', (event) => {
    console.error('未处理的Promise拒绝:', event.reason);
});

