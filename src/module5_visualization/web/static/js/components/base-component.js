/**
 * 组件基类
 * 所有仪表盘组件都继承此基类
 */

class BaseComponent {
    constructor(id, options = {}) {
        this.id = id;
        this.options = options;
        this.container = null;
        this.chart = null;
        this.data = null;
        this.isLoading = false;
        this.updateTimer = null;
    }

    /**
     * 初始化组件
     * 子类必须实现此方法
     */
    init() {
        this.container = document.getElementById(`${this.id}-body`);
        if (!this.container) {
            console.error(`容器 #${this.id}-body 未找到`);
            return false;
        }
        
        // 创建内部 DOM 结构
        this.render();
        
        // 绑定事件
        this.bindEvents();
        
        console.log(`✓ 组件 ${this.id} 初始化完成`);
        return true;
    }

    /**
     * 渲染组件 DOM
     * 子类应重写此方法
     */
    render() {
        if (this.container) {
            this.container.innerHTML = `
                <div class="component-placeholder">
                    <p>组件 ${this.id} 加载中...</p>
                </div>
            `;
        }
    }

    /**
     * 绑定事件
     * 子类可重写此方法
     */
    bindEvents() {
        // 监听全局数据更新事件
        $(document).on('data:updated', (e, data) => {
            if (data.symbol === this.getCurrentSymbol()) {
                this.onDataUpdate(data);
            }
        });

        // 监听标的切换事件
        $(document).on('symbol:changed', (e, symbol) => {
            this.onSymbolChange(symbol);
        });

        // 监听周期切换事件
        $(document).on('interval:changed', (e, interval) => {
            this.onIntervalChange(interval);
        });
    }

    /**
     * 加载数据
     * 子类应重写此方法
     */
    async loadData() {
        console.warn(`组件 ${this.id} 未实现 loadData 方法`);
        return null;
    }

    /**
     * 更新显示
     * 子类应重写此方法
     */
    update(data) {
        this.data = data;
        console.log(`组件 ${this.id} 数据已更新`, data);
    }

    /**
     * 刷新组件
     */
    async refresh() {
        if (this.isLoading) {
            console.log(`组件 ${this.id} 正在加载中，跳过刷新`);
            return;
        }

        try {
            this.isLoading = true;
            this.showLoading();
            
            const data = await this.loadData();
            if (data) {
                this.update(data);
            }
        } catch (error) {
            console.error(`组件 ${this.id} 刷新失败:`, error);
            this.showError(error.message);
        } finally {
            this.isLoading = false;
            this.hideLoading();
        }
    }

    /**
     * 自动刷新
     */
    startAutoRefresh(interval = 3000) {
        this.stopAutoRefresh();
        this.updateTimer = setInterval(() => {
            this.refresh();
        }, interval);
        console.log(`✓ 组件 ${this.id} 自动刷新已启动 (${interval}ms)`);
    }

    /**
     * 停止自动刷新
     */
    stopAutoRefresh() {
        if (this.updateTimer) {
            clearInterval(this.updateTimer);
            this.updateTimer = null;
            console.log(`✓ 组件 ${this.id} 自动刷新已停止`);
        }
    }

    /**
     * 调整大小回调
     */
    onResize() {
        if (this.chart && this.chart.resize) {
            this.chart.resize();
        }
    }

    /**
     * 数据更新回调
     */
    onDataUpdate(data) {
        // 子类可重写
    }

    /**
     * 标的切换回调
     */
    onSymbolChange(symbol) {
        this.refresh();
    }

    /**
     * 周期切换回调
     */
    onIntervalChange(interval) {
        this.refresh();
    }

    /**
     * 显示加载状态
     */
    showLoading() {
        if (this.container) {
            const loadingEl = this.container.querySelector('.component-loading');
            if (loadingEl) {
                loadingEl.style.display = 'flex';
            } else {
                const div = document.createElement('div');
                div.className = 'component-loading';
                div.innerHTML = `
                    <div class="spinner-border text-primary" role="status">
                        <span class="visually-hidden">加载中...</span>
                    </div>
                `;
                div.style.cssText = `
                    position: absolute;
                    top: 0;
                    left: 0;
                    right: 0;
                    bottom: 0;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    background: rgba(0, 0, 0, 0.5);
                    z-index: 1000;
                `;
                this.container.appendChild(div);
            }
        }
    }

    /**
     * 隐藏加载状态
     */
    hideLoading() {
        if (this.container) {
            const loadingEl = this.container.querySelector('.component-loading');
            if (loadingEl) {
                loadingEl.style.display = 'none';
            }
        }
    }

    /**
     * 显示错误
     */
    showError(message) {
        if (this.container) {
            const errorEl = document.createElement('div');
            errorEl.className = 'component-error alert alert-danger';
            errorEl.innerHTML = `
                <strong>错误:</strong> ${message}
                <button type="button" class="btn-close" onclick="this.parentElement.remove()"></button>
            `;
            errorEl.style.cssText = 'margin: 1rem;';
            this.container.insertBefore(errorEl, this.container.firstChild);
        }
    }

    /**
     * 清除错误
     */
    clearError() {
        if (this.container) {
            const errorEls = this.container.querySelectorAll('.component-error');
            errorEls.forEach(el => el.remove());
        }
    }

    /**
     * 获取当前选中的标的
     */
    getCurrentSymbol() {
        return $('#symbolSelect').val();
    }

    /**
     * 获取当前选中的日期
     */
    getCurrentDate() {
        return $('#dateSelect').val();
    }

    /**
     * 获取当前选中的周期
     */
    getCurrentInterval() {
        return $('#intervalButtons .btn.active').data('interval') || '1m';
    }

    /**
     * 获取配置
     */
    getConfig(key, defaultValue = null) {
        if (window.appConfig && window.appConfig[key]) {
            return window.appConfig[key];
        }
        return defaultValue;
    }

    /**
     * 触发事件
     */
    emit(eventName, data) {
        $(document).trigger(`component:${eventName}`, [this.id, data]);
    }

    /**
     * 监听事件
     */
    on(eventName, callback) {
        $(document).on(`component:${eventName}`, (e, componentId, data) => {
            if (componentId === this.id) {
                callback(data);
            }
        });
    }

    /**
     * 销毁组件
     */
    destroy() {
        this.stopAutoRefresh();
        
        if (this.chart) {
            if (this.chart.dispose) {
                this.chart.dispose();
            } else if (this.chart.destroy) {
                this.chart.destroy();
            }
            this.chart = null;
        }
        
        if (this.container) {
            this.container.innerHTML = '';
        }
        
        // 移除所有事件监听
        $(document).off(`component:*`);
        
        console.log(`✓ 组件 ${this.id} 已销毁`);
    }

    /**
     * 导出数据
     */
    exportData(format = 'json') {
        if (!this.data) {
            console.warn('没有可导出的数据');
            return;
        }

        let content, filename, type;

        switch (format) {
            case 'json':
                content = JSON.stringify(this.data, null, 2);
                filename = `${this.id}-${Date.now()}.json`;
                type = 'application/json';
                break;
            case 'csv':
                content = this.convertToCSV(this.data);
                filename = `${this.id}-${Date.now()}.csv`;
                type = 'text/csv';
                break;
            default:
                console.error('不支持的导出格式:', format);
                return;
        }

        const blob = new Blob([content], { type });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        a.click();
        URL.revokeObjectURL(url);

        console.log(`✓ 数据已导出: ${filename}`);
    }

    /**
     * 转换为 CSV
     */
    convertToCSV(data) {
        if (!Array.isArray(data) || data.length === 0) {
            return '';
        }

        const headers = Object.keys(data[0]);
        const rows = data.map(row => 
            headers.map(header => {
                const value = row[header];
                return typeof value === 'string' && value.includes(',') 
                    ? `"${value}"` 
                    : value;
            }).join(',')
        );

        return [headers.join(','), ...rows].join('\n');
    }
}

/**
 * 组件注册表
 */
window.ComponentRegistry = {
    components: new Map(),
    
    register(name, componentClass) {
        this.components.set(name, componentClass);
        window[name] = componentClass;
        console.log(`✓ 组件 ${name} 已注册`);
    },
    
    get(name) {
        return this.components.get(name);
    },
    
    has(name) {
        return this.components.has(name);
    }
};

