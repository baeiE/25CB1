/**
 * 多标的监控面板
 * 网格布局显示多个标的的迷你图表
 */

class MultiSymbol extends BaseComponent {
    constructor(id, options = {}) {
        super(id, options);
        this.symbols = [];
        this.charts = new Map();
    }

    render() {
        if (!this.container) return;
        
        this.container.innerHTML = `
            <div class="multi-symbol-grid" id="${this.id}-grid"></div>
        `;
    }

    async loadData() {
        const date = this.getCurrentDate();
        if (!date) return null;
        
        try {
            // 获取该日期的所有标的
            const response = await $.get('/api/symbols', { date });
            if (response.success) {
                this.symbols = response.data.slice(0, 9); // 最多9个
                return this.symbols;
            }
            return null;
        } catch (error) {
            console.error('加载多标的数据失败:', error);
            throw error;
        }
    }

    update(symbols) {
        if (!symbols || symbols.length === 0) {
            console.warn('无可用标的');
            return;
        }
        
        const gridEl = $(`#${this.id}-grid`);
        gridEl.empty();
        
        symbols.forEach(symbol => {
            const chartId = `${this.id}-${symbol.replace(/\./g, '-')}`;
            const html = `
                <div class="mini-chart-container" data-symbol="${symbol}">
                    <div class="mini-chart-header">
                        <span class="mini-symbol">${symbol}</span>
                        <span class="mini-change">--</span>
                    </div>
                    <div id="${chartId}" class="mini-chart"></div>
                </div>
            `;
            gridEl.append(html);
            
            // 初始化迷你图表
            setTimeout(() => this.initMiniChart(symbol, chartId), 100);
        });
        
        // 绑定点击事件
        $('.mini-chart-container').on('click', function() {
            const symbol = $(this).data('symbol');
            $('#symbolSelect').val(symbol).trigger('change');
        });
    }

    async initMiniChart(symbol, chartId) {
        const chartDom = document.getElementById(chartId);
        if (!chartDom) return;
        
        const chart = echarts.init(chartDom, 'dark');
        this.charts.set(symbol, chart);
        
        // 加载数据并显示
        try {
            const date = this.getCurrentDate();
            const endTime = new Date(date + ' 15:00:00');
            const startTime = new Date(date + ' 09:30:00');
            
            const response = await $.get('/api/klines', {
                symbol: symbol,
                interval: '5m',
                start: startTime.toISOString(),
                end: endTime.toISOString()
            });
            
            if (response.success && response.data.klines) {
                this.renderMiniChart(symbol, chart, response.data.klines);
            }
        } catch (error) {
            console.error(`加载${symbol}数据失败:`, error);
        }
    }

    renderMiniChart(symbol, chart, klines) {
        const values = klines.map(k => [k.open, k.close, k.low, k.high]);
        
        // 计算涨跌幅
        if (klines.length > 1) {
            const first = klines[0].close;
            const last = klines[klines.length - 1].close;
            const change = ((last - first) / first * 100).toFixed(2);
            $(`.mini-chart-container[data-symbol="${symbol}"] .mini-change`)
                .text(change + '%')
                .toggleClass('up', change >= 0)
                .toggleClass('down', change < 0);
        }
        
        const option = {
            grid: { left: 5, right: 5, top: 5, bottom: 5 },
            xAxis: { type: 'category', show: false },
            yAxis: { type: 'value', show: false },
            series: [{
                type: 'candlestick',
                data: values,
                itemStyle: {
                    color: '#f85149',
                    color0: '#3fb950',
                    borderColor: '#f85149',
                    borderColor0: '#3fb950'
                }
            }]
        };
        
        chart.setOption(option);
    }

    onResize() {
        this.charts.forEach(chart => chart.resize());
    }

    destroy() {
        this.charts.forEach(chart => chart.dispose());
        super.destroy();
    }
}

// 注册组件
ComponentRegistry.register('MultiSymbol', MultiSymbol);

