/**
 * 技术指标组件
 * 显示MACD、RSI、BOLL等技术指标
 */

class TechnicalIndicators extends BaseComponent {
    constructor(id, options = {}) {
        super(id, options);
        this.currentIndicator = 'MACD';
    }

    render() {
        if (!this.container) return;
        
        this.container.innerHTML = `
            <div>
                <div class="indicator-tabs">
                    <button class="indicator-tab active" data-indicator="MACD">MACD</button>
                    <button class="indicator-tab" data-indicator="RSI">RSI</button>
                    <button class="indicator-tab" data-indicator="BOLL">BOLL</button>
                    <button class="indicator-tab" data-indicator="KDJ">KDJ</button>
                </div>
                <div id="${this.id}-chart" class="indicator-chart"></div>
            </div>
        `;
        
        const chartDom = document.getElementById(`${this.id}-chart`);
        this.chart = echarts.init(chartDom, currentTheme || 'dark');
        
        $('.indicator-tab').on('click', (e) => {
            const $btn = $(e.currentTarget);
            $btn.addClass('active').siblings().removeClass('active');
            this.currentIndicator = $btn.data('indicator');
            this.updateChart(this.data);
        });
    }

    async loadData() {
        const symbol = this.getCurrentSymbol();
        const date = this.getCurrentDate();
        const interval = this.getCurrentInterval();
        
        if (!symbol || !date) return null;
        
        try {
            const endTime = new Date(date + ' 15:00:00');
            const startTime = new Date(date + ' 09:30:00');
            
            const response = await $.get('/api/klines', {
                symbol: symbol,
                interval: interval,
                start: startTime.toISOString(),
                end: endTime.toISOString()
            });
            
            if (response.success) {
                return response.data.klines;
            }
            return null;
        } catch (error) {
            console.error('加载K线数据失败:', error);
            throw error;
        }
    }

    update(data) {
        if (!data || data.length === 0) {
            console.warn('无K线数据');
            return;
        }
        
        this.data = data;
        this.updateChart(data);
    }

    updateChart(klines) {
        if (!this.chart || !klines) return;
        
        let option = {};
        
        switch (this.currentIndicator) {
            case 'MACD':
                option = this.getMACDOption(klines);
                break;
            case 'RSI':
                option = this.getRSIOption(klines);
                break;
            case 'BOLL':
                option = this.getBOLLOption(klines);
                break;
            case 'KDJ':
                option = this.getKDJOption(klines);
                break;
        }
        
        this.chart.setOption(option);
    }

    getMACDOption(klines) {
        const macd = Indicators.MACD(klines);
        const dates = klines.map(k => k.time);
        
        return {
            backgroundColor: 'transparent',
            tooltip: { trigger: 'axis' },
            legend: { data: ['DIF', 'DEA', 'MACD'], textStyle: { color: '#c9d1d9' } },
            grid: { left: '10%', right: '5%', bottom: '15%' },
            xAxis: { type: 'category', data: dates, axisLabel: { color: '#8b949e' } },
            yAxis: { type: 'value', splitLine: { lineStyle: { color: '#30363d' } } },
            series: [
                { name: 'DIF', type: 'line', data: macd.dif, lineStyle: { color: '#58a6ff' }, showSymbol: false },
                { name: 'DEA', type: 'line', data: macd.dea, lineStyle: { color: '#d29922' }, showSymbol: false },
                { name: 'MACD', type: 'bar', data: macd.macd, itemStyle: { color: (p) => p.value >= 0 ? '#f85149' : '#3fb950' } }
            ]
        };
    }

    getRSIOption(klines) {
        const rsi = Indicators.RSI(klines, 14);
        const dates = klines.map(k => k.time);
        
        return {
            backgroundColor: 'transparent',
            tooltip: { trigger: 'axis' },
            legend: { data: ['RSI'], textStyle: { color: '#c9d1d9' } },
            grid: { left: '10%', right: '5%', bottom: '15%' },
            xAxis: { type: 'category', data: dates, axisLabel: { color: '#8b949e' } },
            yAxis: { type: 'value', min: 0, max: 100, splitLine: { lineStyle: { color: '#30363d' } } },
            series: [
                { name: 'RSI', type: 'line', data: rsi, lineStyle: { color: '#bc8cff' }, showSymbol: false,
                  markLine: {
                      data: [{ yAxis: 70, label: { formatter: '超买' } }, { yAxis: 30, label: { formatter: '超卖' } }],
                      lineStyle: { color: '#f85149', type: 'dashed' }
                  }
                }
            ]
        };
    }

    getBOLLOption(klines) {
        const boll = Indicators.BOLL(klines, 20, 2);
        const dates = klines.map(k => k.time);
        const closes = klines.map(k => k.close);
        
        return {
            backgroundColor: 'transparent',
            tooltip: { trigger: 'axis' },
            legend: { data: ['价格', '上轨', '中轨', '下轨'], textStyle: { color: '#c9d1d9' } },
            grid: { left: '10%', right: '5%', bottom: '15%' },
            xAxis: { type: 'category', data: dates, axisLabel: { color: '#8b949e' } },
            yAxis: { type: 'value', splitLine: { lineStyle: { color: '#30363d' } } },
            series: [
                { name: '价格', type: 'line', data: closes, lineStyle: { color: '#ffeb3b' }, showSymbol: false },
                { name: '上轨', type: 'line', data: boll.upper, lineStyle: { color: '#f85149' }, showSymbol: false },
                { name: '中轨', type: 'line', data: boll.middle, lineStyle: { color: '#58a6ff' }, showSymbol: false },
                { name: '下轨', type: 'line', data: boll.lower, lineStyle: { color: '#3fb950' }, showSymbol: false }
            ]
        };
    }

    getKDJOption(klines) {
        const kdj = Indicators.KDJ(klines, 9);
        const dates = klines.map(k => k.time);
        
        return {
            backgroundColor: 'transparent',
            tooltip: { trigger: 'axis' },
            legend: { data: ['K', 'D', 'J'], textStyle: { color: '#c9d1d9' } },
            grid: { left: '10%', right: '5%', bottom: '15%' },
            xAxis: { type: 'category', data: dates, axisLabel: { color: '#8b949e' } },
            yAxis: { type: 'value', min: 0, max: 100, splitLine: { lineStyle: { color: '#30363d' } } },
            series: [
                { name: 'K', type: 'line', data: kdj.k, lineStyle: { color: '#58a6ff' }, showSymbol: false },
                { name: 'D', type: 'line', data: kdj.d, lineStyle: { color: '#d29922' }, showSymbol: false },
                { name: 'J', type: 'line', data: kdj.j, lineStyle: { color: '#bc8cff' }, showSymbol: false }
            ]
        };
    }

    onResize() {
        if (this.chart) {
            this.chart.resize();
        }
    }
}

// 注册组件
ComponentRegistry.register('TechnicalIndicators', TechnicalIndicators);

