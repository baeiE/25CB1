// Chart Manager - K线图表管理器
class ChartManager {
    constructor(containerId) {
        this.container = document.getElementById(containerId);
        this.chart = null;
        this.candleSeries = null;
        this.volumeSeries = null;
        this.lineSeries = {};
        this.init();
    }

    init() {
        if (!this.container) {
            console.error('Chart container not found');
            return;
        }

        this.chart = LightweightCharts.createChart(this.container, {
            width: this.container.clientWidth,
            height: 500,
            layout: {
                background: { color: '#1a1a1a' },
                textColor: '#e0e0e0',
            },
            grid: {
                vertLines: { color: '#2a2a2a' },
                horzLines: { color: '#2a2a2a' },
            },
            crosshair: {
                mode: LightweightCharts.CrosshairMode.Normal,
            },
            rightPriceScale: {
                borderColor: '#2a2a2a',
            },
            timeScale: {
                borderColor: '#2a2a2a',
                timeVisible: true,
                secondsVisible: false,
            },
        });

        // 创建K线序列
        this.candleSeries = this.chart.addCandlestickSeries({
            upColor: '#ef5350',
            downColor: '#26a69a',
            borderUpColor: '#ef5350',
            borderDownColor: '#26a69a',
            wickUpColor: '#ef5350',
            wickDownColor: '#26a69a',
        });

        // 创建成交量序列
        this.volumeSeries = this.chart.addHistogramSeries({
            color: '#26a69a',
            priceFormat: {
                type: 'volume',
            },
            priceScaleId: 'volume',
            scaleMargins: {
                top: 0.8,
                bottom: 0,
            },
        });

        // 响应式调整
        window.addEventListener('resize', () => {
            if (this.chart) {
                this.chart.applyOptions({
                    width: this.container.clientWidth,
                });
            }
        });
    }

    setData(klineData) {
        if (!this.candleSeries || !klineData || klineData.length === 0) {
            return;
        }

        // 转换数据格式
        const candleData = klineData.map(k => ({
            time: new Date(k.time).getTime() / 1000,
            open: k.open,
            high: k.high,
            low: k.low,
            close: k.close,
        }));

        const volumeData = klineData.map(k => ({
            time: new Date(k.time).getTime() / 1000,
            value: k.volume,
            color: k.close >= k.open ? '#ef535080' : '#26a69a80',
        }));

        this.candleSeries.setData(candleData);
        this.volumeSeries.setData(volumeData);

        // 自动缩放
        this.chart.timeScale().fitContent();
    }

    addIndicator(name, data, color) {
        if (this.lineSeries[name]) {
            this.lineSeries[name].setData(data);
        } else {
            this.lineSeries[name] = this.chart.addLineSeries({
                color: color || '#ffeb3b',
                lineWidth: 1,
                title: name,
            });
            this.lineSeries[name].setData(data);
        }
    }

    clear() {
        if (this.candleSeries) {
            this.candleSeries.setData([]);
        }
        if (this.volumeSeries) {
            this.volumeSeries.setData([]);
        }
        Object.values(this.lineSeries).forEach(series => {
            series.setData([]);
        });
    }

    destroy() {
        if (this.chart) {
            this.chart.remove();
            this.chart = null;
        }
    }
}

// 导出供全局使用
window.ChartManager = ChartManager;

