// L2 Trade Flow Manager - L2逐笔成交流管理
class L2FlowManager {
    constructor(containerId) {
        this.container = document.getElementById(containerId);
        this.trades = [];
        this.maxTrades = 50;
        this.paused = false;
        this.stats = { buy: 0, sell: 0 };
        this.init();
    }

    init() {
        // 暂停/恢复按钮
        document.getElementById('pauseL2Btn')?.addEventListener('click', () => {
            this.paused = !this.paused;
            const btn = document.getElementById('pauseL2Btn');
            btn.textContent = this.paused ? '▶' : '⏸';
        });

        // 清空按钮
        document.getElementById('clearL2Btn')?.addEventListener('click', () => {
            this.clear();
        });
    }

    addTrade(trade) {
        if (this.paused) return;

        this.trades.unshift(trade);
        if (this.trades.length > this.maxTrades) {
            this.trades.pop();
        }

        // 更新统计
        if (trade.side === 'B' || trade.side === 'BUY') {
            this.stats.buy++;
        } else {
            this.stats.sell++;
        }

        this.render();
    }

    addTrades(trades) {
        if (!trades || trades.length === 0) return;
        
        trades.forEach(trade => {
            this.addTrade(trade);
        });
    }

    render() {
        if (!this.container) return;

        if (this.trades.length === 0) {
            this.container.innerHTML = '<div class="empty-message">暂无数据</div>';
            return;
        }

        const html = this.trades.map(trade => {
            const time = new Date(trade.timestamp).toLocaleTimeString('zh-CN', { 
                hour12: false,
                hour: '2-digit',
                minute: '2-digit', 
                second: '2-digit' 
            });
            
            const isBuy = trade.side === 'B' || trade.side === 'BUY';
            const sideClass = isBuy ? 'trade-buy' : 'trade-sell';
            const sideText = isBuy ? '买' : '卖';
            
            const isBigOrder = trade.volume >= 500;
            const bigClass = isBigOrder ? 'big-order' : '';

            return `
                <div class="l2-trade-item ${sideClass} ${bigClass}">
                    <span class="col-price">${trade.price.toFixed(3)}</span>
                    <span class="col-volume">${trade.volume}</span>
                    <span class="col-type">${sideText}</span>
                    <span class="col-time">${time}</span>
                </div>
            `;
        }).join('');

        this.container.innerHTML = html;

        // 更新统计信息
        this.updateStats();
    }

    updateStats() {
        const statsEl = document.getElementById('l2Stats');
        if (!statsEl) return;

        const total = this.stats.buy + this.stats.sell;
        const ratio = total > 0 ? (this.stats.buy / total * 100).toFixed(1) : 0;

        statsEl.innerHTML = `
            <span class="stat-buy">买: ${this.stats.buy}笔</span>
            <span class="stat-sell">卖: ${this.stats.sell}笔</span>
            <span class="stat-ratio">买盘: ${ratio}%</span>
        `;
    }

    clear() {
        this.trades = [];
        this.stats = { buy: 0, sell: 0 };
        this.render();
    }
}

// 导出供全局使用
window.L2FlowManager = L2FlowManager;

