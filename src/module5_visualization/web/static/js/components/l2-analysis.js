/**
 * L2逐笔成交分析组件
 * 升级版，包含分类统计、可视化、过滤功能
 */

class L2Analysis extends BaseComponent {
    constructor(id, options = {}) {
        super(id, options);
        this.filterMode = 'all'; // all, big, buy, sell
        this.bigOrderThreshold = appConfig?.money_flow?.big_order_threshold || 500;
    }

    render() {
        if (!this.container) return;
        
        this.container.innerHTML = `
            <div class="l2-analysis-container">
                <!-- 汇总统计 -->
                <div class="l2-summary">
                    <div class="stat-card">
                        <div class="stat-label">大单</div>
                        <div class="stat-value" id="${this.id}-big-count">0</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">中单</div>
                        <div class="stat-value" id="${this.id}-mid-count">0</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">小单</div>
                        <div class="stat-value" id="${this.id}-small-count">0</div>
                    </div>
                </div>
                
                <!-- 过滤器 -->
                <div class="l2-filters">
                    <button class="filter-btn active" data-filter="all">全部</button>
                    <button class="filter-btn" data-filter="big">仅大单</button>
                    <button class="filter-btn" data-filter="buy">买入</button>
                    <button class="filter-btn" data-filter="sell">卖出</button>
                </div>
                
                <!-- 成交列表 -->
                <div class="l2-trade-list" id="${this.id}-list"></div>
            </div>
        `;
        
        // 绑定过滤事件
        $(`.filter-btn`).on('click', (e) => {
            const $btn = $(e.currentTarget);
            $btn.addClass('active').siblings().removeClass('active');
            this.filterMode = $btn.data('filter');
            this.renderList();
        });
    }

    async loadData() {
        const symbol = this.getCurrentSymbol();
        const date = this.getCurrentDate();
        
        if (!symbol || !date) return null;
        
        try {
            const response = await $.get('/api/l2/trades', {
                symbol: symbol,
                date: date,
                limit: 500
            });
            
            if (response.success) {
                return response.data;
            }
            
            return null;
        } catch (error) {
            console.error('加载L2数据失败:', error);
            throw error;
        }
    }

    update(data) {
        if (!data || !Array.isArray(data)) {
            console.warn('无效的L2数据');
            return;
        }
        
        this.data = data;
        
        // 分类统计
        let bigCount = 0, midCount = 0, smallCount = 0;
        
        data.forEach(trade => {
            if (trade.volume >= this.bigOrderThreshold) {
                bigCount++;
            } else if (trade.volume >= 100) {
                midCount++;
            } else {
                smallCount++;
            }
        });
        
        $(`#${this.id}-big-count`).text(bigCount);
        $(`#${this.id}-mid-count`).text(midCount);
        $(`#${this.id}-small-count`).text(smallCount);
        
        this.renderList();
    }

    renderList() {
        if (!this.data) return;
        
        const listEl = $(`#${this.id}-list`);
        listEl.empty();
        
        // 过滤数据
        let filtered = this.data;
        if (this.filterMode === 'big') {
            filtered = this.data.filter(t => t.volume >= this.bigOrderThreshold);
        } else if (this.filterMode === 'buy') {
            filtered = this.data.filter(t => t.bs_flag === 'B' || t.bs_flag === 1);
        } else if (this.filterMode === 'sell') {
            filtered = this.data.filter(t => t.bs_flag === 'S' || t.bs_flag === 2);
        }
        
        // 显示前100条
        filtered.slice(0, 100).forEach(trade => {
            const isBuy = trade.bs_flag === 'B' || trade.bs_flag === 1;
            const isBig = trade.volume >= this.bigOrderThreshold;
            const time = new Date(trade.time || trade.trade_time).toLocaleTimeString();
            
            const html = `
                <div class="trade-item ${isBuy ? 'trade-buy' : 'trade-sell'} ${isBig ? 'trade-big' : ''}">
                    <span>${time}</span>
                    <span>${trade.price}</span>
                    <span>${trade.volume}</span>
                    <span>${isBuy ? '▲' : '▼'}</span>
                </div>
            `;
            listEl.append(html);
        });
    }
}

// 注册组件
ComponentRegistry.register('L2Analysis', L2Analysis);

