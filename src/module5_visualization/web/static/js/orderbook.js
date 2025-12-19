// Order Book Manager - 订单簿管理器
class OrderBookManager {
    constructor(containerId) {
        this.container = document.getElementById(containerId);
        this.level = 'L1';
        this.orderbook = null;
        this.init();
    }

    init() {
        // L1/L10 切换按钮
        const switchBtns = document.querySelectorAll('.orderbook-switch .switch-btn');
        switchBtns.forEach(btn => {
            btn.addEventListener('click', () => {
                switchBtns.forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                this.level = btn.dataset.level;
                this.render();
            });
        });
    }

    setData(orderbook) {
        if (!orderbook) return;
        this.orderbook = orderbook;
        this.render();
    }

    render() {
        if (!this.container || !this.orderbook) {
            this.container.innerHTML = '<div class="empty-message">暂无数据</div>';
            return;
        }

        const { bids, asks, price } = this.orderbook;
        
        if (!bids || !asks || bids.length === 0 || asks.length === 0) {
            this.container.innerHTML = '<div class="empty-message">暂无数据</div>';
            return;
        }

        // 🔥 关键修复：根据L1/L10限制显示档位数
        const maxLevels = this.level === 'L1' ? 5 : 10;
        
        // 只显示指定档位数（按level字段排序后截取）
        const sortedBids = [...bids].sort((a, b) => b.price - a.price);  // 买盘降序
        const sortedAsks = [...asks].sort((a, b) => a.price - b.price);  // 卖盘升序
        const displayBids = sortedBids.slice(0, maxLevels);
        const displayAsks = sortedAsks.slice(0, maxLevels);
        
        console.log(`📊 订单簿渲染: ${this.level} 模式, 显示${maxLevels}档 (买${displayBids.length}档/卖${displayAsks.length}档)`);

        // 计算最大量用于进度条（基于显示的档位）
        const allVolumes = [...displayBids.map(b => b.volume), ...displayAsks.map(a => a.volume)];
        const maxVolume = Math.max(...allVolumes);

        // 渲染卖盘（倒序显示，卖5在上，卖1在下）
        const asksHtml = [...displayAsks].reverse().map((ask, idx) => {
            const percent = (ask.volume / maxVolume * 100).toFixed(1);
            const levelNum = displayAsks.length - idx;  // 从上到下：5,4,3,2,1
            return `
                <div class="orderbook-row ask-row">
                    <span class="ob-level">卖${levelNum}</span>
                    <span class="ob-price">${ask.price.toFixed(3)}</span>
                    <span class="ob-volume">${ask.volume}</span>
                    <div class="ob-bar ask-bar" style="width: ${percent}%"></div>
                </div>
            `;
        }).join('');

        // 渲染中间价格
        const midHtml = `
            <div class="orderbook-mid">
                <span class="mid-price">${price ? price.toFixed(3) : '--'}</span>
                <span class="mid-label">最新价</span>
            </div>
        `;

        // 渲染买盘（买1在上，买5在下）
        const bidsHtml = displayBids.map((bid, idx) => {
            const percent = (bid.volume / maxVolume * 100).toFixed(1);
            const levelNum = idx + 1;  // 从上到下：1,2,3,4,5
            return `
                <div class="orderbook-row bid-row">
                    <span class="ob-level">买${levelNum}</span>
                    <span class="ob-price">${bid.price.toFixed(3)}</span>
                    <span class="ob-volume">${bid.volume}</span>
                    <div class="ob-bar bid-bar" style="width: ${percent}%"></div>
                </div>
            `;
        }).join('');

        // 计算买卖压力（基于显示的档位）
        const totalBidVolume = displayBids.reduce((sum, b) => sum + b.volume, 0);
        const totalAskVolume = displayAsks.reduce((sum, a) => sum + a.volume, 0);
        const total = totalBidVolume + totalAskVolume;
        const bidPressure = total > 0 ? (totalBidVolume / total * 100).toFixed(1) : 50;

        const statsHtml = `
            <div class="orderbook-stats">
                <div class="ob-stat">
                    <span class="ob-stat-label">买盘总量:</span>
                    <span class="ob-stat-value bid-color">${totalBidVolume}</span>
                </div>
                <div class="ob-stat">
                    <span class="ob-stat-label">卖盘总量:</span>
                    <span class="ob-stat-value ask-color">${totalAskVolume}</span>
                </div>
                <div class="ob-stat">
                    <span class="ob-stat-label">买卖比:</span>
                    <span class="ob-stat-value">${bidPressure}%</span>
                </div>
            </div>
        `;

        this.container.innerHTML = `
            <div class="orderbook-header">
                <span>档位</span>
                <span>价格</span>
                <span>挂单量</span>
            </div>
            ${asksHtml}
            ${midHtml}
            ${bidsHtml}
            ${statsHtml}
        `;
    }

    clear() {
        this.orderbook = null;
        if (this.container) {
            this.container.innerHTML = '<div class="empty-message">暂无数据</div>';
        }
    }
}

// 导出供全局使用
window.OrderBookManager = OrderBookManager;

