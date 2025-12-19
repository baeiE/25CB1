/**
 * 预警系统组件
 * 显示预警历史和配置
 */

class AlertSystem extends BaseComponent {
    constructor(id, options = {}) {
        super(id, options);
        this.alerts = [];
    }

    render() {
        if (!this.container) return;
        
        this.container.innerHTML = `
            <div>
                <div style="padding: 1rem;">
                    <h6>预警历史</h6>
                    <div id="${this.id}-list" style="max-height: 300px; overflow-y: auto;"></div>
                </div>
            </div>
        `;
        
        // 监听预警事件
        $(document).on('alert:triggered', (e, alert) => {
            this.addAlert(alert);
        });
    }

    addAlert(alert) {
        this.alerts.unshift(alert);
        if (this.alerts.length > 50) {
            this.alerts = this.alerts.slice(0, 50);
        }
        this.updateList();
    }

    updateList() {
        const listEl = $(`#${this.id}-list`);
        listEl.empty();
        
        this.alerts.forEach(alert => {
            const html = `
                <div class="alert alert-${alert.level || 'info'} alert-dismissible fade show" role="alert">
                    <strong>${alert.title || '预警'}</strong> ${alert.message}
                    <small class="text-muted d-block">${new Date(alert.time).toLocaleString()}</small>
                </div>
            `;
            listEl.append(html);
        });
    }

    async loadData() {
        // 可以从后端加载历史预警
        return [];
    }

    update(data) {
        // 预留接口
    }
}

// 注册组件
ComponentRegistry.register('AlertSystem', AlertSystem);

