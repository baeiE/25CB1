/**
 * ECharts金融图表管理器
 * 支持分时图和K线图的渲染、均线计算、因子叠加
 */

class FinancialChartManager {
    constructor(containerId) {
        this.container = document.getElementById(containerId);
        this.chart = echarts.init(this.container, 'dark');
        this.rawData = [];
        this.factorData = {};
        this.isTickMode = false;
        this.maLines = [5, 10, 20, 60];  // 均线周期
        
        // 响应式调整
        window.addEventListener('resize', () => {
            this.chart.resize();
        });
        
        // 添加图表悬停事件监听（通用版本，支持所有图表类型）
        this.chart.on('mouseover', (params) => {
            if (params.componentType === 'series') {
                const dataIndex = params.dataIndex;
                if (this.rawData && this.rawData[dataIndex]) {
                    const data = this.rawData[dataIndex];
                    
                    // 触发因子悬停事件（对于K线图和Tick图）
                    if (!this.isL10Timeline && !this.isDayTimeline) {
                        const timeValue = params.axisValue || data.time;
                        this.emitFactorHoverEvent(dataIndex, data, timeValue);
                    }
                    
                    // 根据图表类型触发不同事件
                    if (this.isL10Timeline) {
                        $(document).trigger('chart:hover:l10', {
                            time: data.time,
                            data: data
                        });
                    } else {
                        $(document).trigger('chart:hover', {
                            time: data.time,
                            data: data
                        });
                    }
                }
            }
        });
        
        this.chart.on('globalout', () => {
            // 鼠标离开图表时，清空因子值显示
            $(document).trigger('factors:hover-update', [null]);
            $(document).trigger('chart:leave');
        });
        
        console.log('✓ ECharts金融图表管理器初始化完成');
    }
    
    /**
     * 设置数据并渲染
     */
    setData(klineData, factors = {}, isTickMode = false, isL10Timeline = false, isDayTimeline = false) {
        this.rawData = klineData;
        this.factorData = factors;
        this.isTickMode = isTickMode;
        this.isL10Timeline = isL10Timeline;
        this.isDayTimeline = isDayTimeline;
        this.render();
    }
    
    /**
     * 渲染图表（根据数据类型）
     */
    render() {
        if (this.isDayTimeline) {
            this.renderDayTimeline();
        } else if (this.isL10Timeline) {
            // L10分时折线图
            this.renderL10Timeline();
        } else if (this.isTickMode) {
            this.renderTimeline();
        } else {
            this.renderKLine();
        }
    }
    
    /**
     * 渲染K线图
     */
    renderKLine() {
        if (!this.rawData || this.rawData.length === 0) {
            console.warn('没有数据可渲染');
            return;
        }
        
        console.group('📊 渲染K线图');
        console.log('数据点数:', this.rawData.length);
        
        // 准备数据
        const dates = this.rawData.map(k => this.formatTime(k.time));
        const ohlc = this.rawData.map(k => [
            parseFloat(k.open),
            parseFloat(k.close),
            parseFloat(k.low),
            parseFloat(k.high)
        ]);
        const volumes = this.rawData.map((k, idx) => ({
            value: parseFloat(k.volume) || 0,
            itemStyle: {
                color: k.close >= k.open ? '#ef535080' : '#26a69a80'
            }
        }));
        
        // 计算均线
        const closes = this.rawData.map(k => parseFloat(k.close));
        const ma5 = this.calculateMA(closes, 5);
        const ma10 = this.calculateMA(closes, 10);
        const ma20 = this.calculateMA(closes, 20);
        const ma60 = this.calculateMA(closes, 60);
        
        // ECharts配置
        const option = {
            backgroundColor: '#1a1a1a',
            animation: false,
            tooltip: {
                trigger: 'axis',
                axisPointer: {
                    type: 'cross',
                    link: [{ xAxisIndex: 'all' }]
                },
                backgroundColor: 'rgba(42, 42, 42, 0.95)',
                borderColor: '#3a3a3a',
                textStyle: {
                    color: '#e0e0e0',
                    fontSize: 12
                },
                formatter: (params) => {
                    return this.formatKLineTooltip(params);
                }
            },
            axisPointer: {
                link: [{ xAxisIndex: 'all' }]
            },
            grid: [
                {
                    left: 60,
                    right: 60,
                    top: 50,
                    height: '60%'
                },
                {
                    left: 60,
                    right: 60,
                    top: '73%',
                    height: '15%'
                }
            ],
            xAxis: [
                {
                    type: 'category',
                    data: dates,
                    gridIndex: 0,
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 11
                    },
                    splitLine: { show: false }
                },
                {
                    type: 'category',
                    data: dates,
                    gridIndex: 1,
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 11
                    },
                    splitLine: { show: false }
                }
            ],
            yAxis: [
                {
                    scale: true,
                    gridIndex: 0,
                    splitLine: {
                        lineStyle: { color: '#2a2a2a' }
                    },
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 11,
                        formatter: (value) => value.toFixed(2)
                    }
                },
                {
                    scale: true,
                    gridIndex: 1,
                    splitLine: { show: false },
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 10
                    }
                }
            ],
            dataZoom: [
                {
                    type: 'inside',
                    xAxisIndex: [0, 1],
                    start: 0,
                    end: 100
                },
                {
                    show: true,
                    xAxisIndex: [0, 1],
                    type: 'slider',
                    bottom: 10,
                    start: 0,
                    end: 100,
                    height: 20,
                    backgroundColor: '#2a2a2a',
                    fillerColor: 'rgba(0, 188, 212, 0.2)',
                    borderColor: '#3a3a3a',
                    handleStyle: {
                        color: '#00bcd4'
                    },
                    textStyle: {
                        color: '#b0b0b0'
                    }
                }
            ],
            series: [
                // K线
                {
                    name: 'K线',
                    type: 'candlestick',
                    data: ohlc,
                    xAxisIndex: 0,
                    yAxisIndex: 0,
                    itemStyle: {
                        color: '#ef5350',
                        color0: '#26a69a',
                        borderColor: '#ef5350',
                        borderColor0: '#26a69a'
                    }
                },
                // MA5 - 白色
                {
                    name: 'MA5',
                    type: 'line',
                    data: ma5,
                    xAxisIndex: 0,
                    yAxisIndex: 0,
                    smooth: true,
                    showSymbol: false,
                    lineStyle: {
                        color: '#ffffff',
                        width: 1
                    }
                },
                // MA10 - 黄色
                {
                    name: 'MA10',
                    type: 'line',
                    data: ma10,
                    xAxisIndex: 0,
                    yAxisIndex: 0,
                    smooth: true,
                    showSymbol: false,
                    lineStyle: {
                        color: '#f9d900',
                        width: 1
                    }
                },
                // MA20 - 紫色
                {
                    name: 'MA20',
                    type: 'line',
                    data: ma20,
                    xAxisIndex: 0,
                    yAxisIndex: 0,
                    smooth: true,
                    showSymbol: false,
                    lineStyle: {
                        color: '#da70d6',
                        width: 1
                    }
                },
                // MA60 - 蓝色
                {
                    name: 'MA60',
                    type: 'line',
                    data: ma60,
                    xAxisIndex: 0,
                    yAxisIndex: 0,
                    smooth: true,
                    showSymbol: false,
                    lineStyle: {
                        color: '#39afe6',
                        width: 1
                    }
                },
                // 成交量
                {
                    name: '成交量',
                    type: 'bar',
                    data: volumes,
                    xAxisIndex: 1,
                    yAxisIndex: 1
                }
            ],
            legend: {
                data: ['K线', 'MA5', 'MA10', 'MA20', 'MA60', '成交量'],
                top: 5,
                left: 60,
                textStyle: {
                    color: '#b0b0b0',
                    fontSize: 12
                },
                itemGap: 15
            }
        };
        
        // 添加昨收盘价中线（仅日K显示）
        // 检查当前interval，这需要从外部传入或保存
        // 暂时通过判断数据量来决定是否显示
        if (this.rawData.length <= 300 && this.rawData.length > 0) {
            // 可能是日K数据，添加昨收价线
            const yesterdayClose = parseFloat(this.rawData[0].open);
            option.series.push({
                name: '昨收',
                type: 'line',
                data: new Array(this.rawData.length).fill(yesterdayClose),
                xAxisIndex: 0,
                yAxisIndex: 0,
                lineStyle: {
                    color: '#888888',
                    width: 1,
                    type: 'dashed'
                },
                showSymbol: false,
                z: 1
            });
            option.legend.data.push('昨收');
        }
        
        // 添加自定义因子
        if (Object.keys(this.factorData).length > 0) {
            this.addFactorsToOption(option);
        }
        
        this.chart.setOption(option, true);
        console.log('✓ K线图渲染完成');
        console.groupEnd();
    }
    
    /**
     * 渲染L10分时图（L10数据）
     */
    renderL10Timeline() {
        if (!this.rawData || this.rawData.length === 0) {
            console.warn('没有数据可渲染');
            return;
        }
        
        console.group('📈 渲染L10分时图');
        console.log('数据点数:', this.rawData.length);
        
        // 准备数据 - L10数据格式：{time, price, volume}
        const times = this.rawData.map(k => this.formatTime(k.time, true));
        const prices = this.rawData.map(k => parseFloat(k.price));
        const volumes = this.rawData.map(k => parseFloat(k.volume) || 0);
        
        // 计算均价线
        const avgPrices = this.calculateAvgPriceFromPrices(prices, volumes);
        
        // 计算基准价（智能跳过无效价格）
        const basePrice = this.calculateBasePrice(prices);
        
        // ECharts配置
        const option = {
            backgroundColor: '#1a1a1a',
            animation: false,
            tooltip: {
                trigger: 'axis',
                axisPointer: {
                    type: 'cross',
                    link: [{ xAxisIndex: 'all' }]
                },
                backgroundColor: 'rgba(42, 42, 42, 0.95)',
                borderColor: '#3a3a3a',
                textStyle: {
                    color: '#e0e0e0',
                    fontSize: 12
                },
                formatter: (params) => {
                    return this.formatL10TimelineTooltip(params, basePrice);
                }
            },
            axisPointer: {
                link: [{ xAxisIndex: 'all' }]
            },
            grid: [
                {
                    left: 60,
                    right: 100,
                    top: 50,
                    height: '60%'
                },
                {
                    left: 60,
                    right: 100,
                    top: '73%',
                    height: '15%'
                }
            ],
            xAxis: [
                {
                    type: 'category',
                    data: times,
                    gridIndex: 0,
                    boundaryGap: false,
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 11
                    },
                    splitLine: { show: false }
                },
                {
                    type: 'category',
                    data: times,
                    gridIndex: 1,
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 11
                    },
                    splitLine: { show: false }
                }
            ],
            yAxis: [
                {
                    scale: true,
                    gridIndex: 0,
                    position: 'left',
                    splitLine: {
                        lineStyle: { color: '#2a2a2a' }
                    },
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 11,
                        formatter: (value) => value.toFixed(2)
                    }
                },
                {
                    scale: true,
                    gridIndex: 0,
                    position: 'right',
                    splitLine: { show: false },
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: (value) => {
                            const percent = ((value - basePrice) / basePrice * 100);
                            return percent >= 0 ? '#ef5350' : '#26a69a';
                        },
                        fontSize: 11,
                        formatter: (value) => {
                            const percent = ((value - basePrice) / basePrice * 100).toFixed(2);
                            return `${percent}%`;
                        }
                    }
                },
                {
                    scale: true,
                    gridIndex: 1,
                    splitLine: { show: false },
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 10
                    }
                }
            ],
            dataZoom: [
                {
                    type: 'inside',
                    xAxisIndex: [0, 1],
                    start: 0,
                    end: 100
                },
                {
                    show: true,
                    xAxisIndex: [0, 1],
                    type: 'slider',
                    bottom: 10,
                    start: 0,
                    end: 100,
                    height: 20,
                    backgroundColor: '#2a2a2a',
                    fillerColor: 'rgba(255, 152, 0, 0.2)',
                    borderColor: '#3a3a3a',
                    handleStyle: {
                        color: '#ff9800'
                    },
                    textStyle: {
                        color: '#b0b0b0'
                    }
                }
            ],
            series: [
                // 价格线（橙色）
                {
                    name: '价格',
                    type: 'line',
                    data: prices,
                    xAxisIndex: 0,
                    yAxisIndex: 0,
                    smooth: false,
                    showSymbol: false,
                    lineStyle: {
                        color: '#ff9800',
                        width: 1.5
                    },
                    areaStyle: {
                        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                            { offset: 0, color: '#ff980080' },
                            { offset: 1, color: '#ff980010' }
                        ])
                    }
                },
                // 均价线
                {
                    name: '均价',
                    type: 'line',
                    data: avgPrices,
                    xAxisIndex: 0,
                    yAxisIndex: 0,
                    smooth: true,
                    showSymbol: false,
                    lineStyle: {
                        color: '#f9d900',
                        width: 1.5
                    }
                },
                // 基准价线（昨收）
                {
                    name: '昨收',
                    type: 'line',
                    data: new Array(prices.length).fill(basePrice),
                    xAxisIndex: 0,
                    yAxisIndex: 0,
                    lineStyle: {
                        color: '#888888',
                        width: 1,
                        type: 'dashed'
                    },
                    showSymbol: false,
                    z: 1
                },
                // 成交量
                {
                    name: '成交量',
                    type: 'bar',
                    data: volumes,
                    xAxisIndex: 1,
                    yAxisIndex: 2,
                    itemStyle: {
                        color: '#ff980080'
                    }
                }
            ],
            legend: {
                data: ['价格', '均价', '昨收', '成交量'],
                top: 5,
                left: 60,
                textStyle: {
                    color: '#b0b0b0',
                    fontSize: 12
                },
                itemGap: 15
            }
        };
        
        // 添加自定义因子
        if (Object.keys(this.factorData).length > 0) {
            this.addFactorsToOption(option);
        }
        
        this.chart.setOption(option, true);
        console.log('✓ L10分时图渲染完成');
        console.groupEnd();
    }
    
    /**
     * 渲染分时图（Tick数据）
     */
    renderTimeline() {
        if (!this.rawData || this.rawData.length === 0) {
            console.warn('没有数据可渲染');
            return;
        }
        
        console.group('📈 渲染分时图');
        console.log('数据点数:', this.rawData.length);
        
        // 准备数据 - Tick数据格式：{time, price, volume}
        const times = this.rawData.map(k => this.formatTime(k.time, true));
        const prices = this.rawData.map(k => parseFloat(k.price || k.close));
        const volumes = this.rawData.map(k => parseFloat(k.volume) || 0);
        
        // 计算均价线
        const avgPrices = this.calculateAvgPriceFromPrices(prices, volumes);
        
        // 计算基准价（智能跳过无效价格）
        const basePrice = this.calculateBasePrice(prices);
        
        // ECharts配置
        const option = {
            backgroundColor: '#1a1a1a',
            animation: false,
            tooltip: {
                trigger: 'axis',
                axisPointer: {
                    type: 'cross',
                    link: [{ xAxisIndex: 'all' }]
                },
                backgroundColor: 'rgba(42, 42, 42, 0.95)',
                borderColor: '#3a3a3a',
                textStyle: {
                    color: '#e0e0e0',
                    fontSize: 12
                },
                formatter: (params) => {
                    return this.formatTimelineTooltip(params, basePrice);
                }
            },
            axisPointer: {
                link: [{ xAxisIndex: 'all' }]
            },
            grid: [
                {
                    left: 60,
                    right: 100,
                    top: 50,
                    height: '60%'
                },
                {
                    left: 60,
                    right: 100,
                    top: '73%',
                    height: '15%'
                }
            ],
            xAxis: [
                {
                    type: 'category',
                    data: times,
                    gridIndex: 0,
                    boundaryGap: false,
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 11
                    },
                    splitLine: { show: false }
                },
                {
                    type: 'category',
                    data: times,
                    gridIndex: 1,
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 11
                    },
                    splitLine: { show: false }
                }
            ],
            yAxis: [
                {
                    scale: true,
                    gridIndex: 0,
                    position: 'left',
                    splitLine: {
                        lineStyle: { color: '#2a2a2a' }
                    },
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 11,
                        formatter: (value) => value.toFixed(2)
                    }
                },
                {
                    scale: true,
                    gridIndex: 0,
                    position: 'right',
                    splitLine: { show: false },
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: (value) => {
                            const percent = ((value - basePrice) / basePrice * 100);
                            return percent >= 0 ? '#ef5350' : '#26a69a';
                        },
                        fontSize: 11,
                        formatter: (value) => {
                            const percent = ((value - basePrice) / basePrice * 100).toFixed(2);
                            return `${percent}%`;
                        }
                    }
                },
                {
                    scale: true,
                    gridIndex: 1,
                    splitLine: { show: false },
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 10
                    }
                }
            ],
            dataZoom: [
                {
                    type: 'inside',
                    xAxisIndex: [0, 1],
                    start: 0,
                    end: 100
                },
                {
                    show: true,
                    xAxisIndex: [0, 1],
                    type: 'slider',
                    bottom: 10,
                    start: 0,
                    end: 100,
                    height: 20,
                    backgroundColor: '#2a2a2a',
                    fillerColor: 'rgba(33, 150, 243, 0.2)',
                    borderColor: '#3a3a3a',
                    handleStyle: {
                        color: '#2196F3'
                    },
                    textStyle: {
                        color: '#b0b0b0'
                    }
                }
            ],
            series: [
                // 价格线
                {
                    name: '价格',
                    type: 'line',
                    data: prices,
                    xAxisIndex: 0,
                    yAxisIndex: 0,
                    smooth: false,
                    showSymbol: false,
                    lineStyle: {
                        color: '#2196F3',
                        width: 1.5
                    },
                    areaStyle: {
                        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                            { offset: 0, color: '#2196F380' },
                            { offset: 1, color: '#2196F310' }
                        ])
                    }
                },
                // 均价线
                {
                    name: '均价',
                    type: 'line',
                    data: avgPrices,
                    xAxisIndex: 0,
                    yAxisIndex: 0,
                    smooth: true,
                    showSymbol: false,
                    lineStyle: {
                        color: '#f9d900',
                        width: 1.5
                    }
                },
                // 成交量
                {
                    name: '成交量',
                    type: 'bar',
                    data: volumes,
                    xAxisIndex: 1,
                    yAxisIndex: 2,
                    itemStyle: {
                        color: '#7cb5ec80'
                    }
                }
            ],
            legend: {
                data: ['价格', '均价', '成交量'],
                top: 5,
                left: 60,
                textStyle: {
                    color: '#b0b0b0',
                    fontSize: 12
                },
                itemGap: 15
            }
        };
        
        // 添加自定义因子
        if (Object.keys(this.factorData).length > 0) {
            this.addFactorsToOption(option);
        }
        
        this.chart.setOption(option, true);
        console.log('✓ 分时图渲染完成');
        console.groupEnd();
    }
    
    /**
     * 智能计算基准价（用于分时图涨跌幅计算）
     * 跳过无效价格（0或异常值），找到第一个有效价格
     */
    calculateBasePrice(prices) {
        if (!prices || prices.length === 0) {
            return 100; // 默认值
        }
        
        // 跳过0和异常小值，找到第一个有效价格
        for (let price of prices) {
            if (price > 1 && price < 1000000) {  // 合理价格范围
                return price;
            }
        }
        
        // 如果前面都是异常值，尝试从所有数据中找有效价格
        const validPrices = prices.filter(p => p > 1 && p < 1000000);
        if (validPrices.length > 0) {
            // 返回中位数作为基准价
            validPrices.sort((a, b) => a - b);
            return validPrices[Math.floor(validPrices.length / 2)];
        }
        
        // 最后的降级方案：使用第一个价格或默认值
        return prices[0] || 100;
    }
    
    /**
     * 计算简单移动平均线
     */
    calculateMA(data, period) {
        const result = [];
        for (let i = 0; i < data.length; i++) {
            if (i < period - 1) {
                result.push('-');
            } else {
                let sum = 0;
                for (let j = 0; j < period; j++) {
                    sum += data[i - j];
                }
                result.push((sum / period).toFixed(3));
            }
        }
        return result;
    }
    
    /**
     * 计算均价线（分时图使用）
     */
    calculateAvgPrice(klineData) {
        const result = [];
        let totalAmount = 0;
        let totalVolume = 0;
        
        for (let i = 0; i < klineData.length; i++) {
            const k = klineData[i];
            const amount = parseFloat(k.close) * parseFloat(k.volume || 0);
            const volume = parseFloat(k.volume || 0);
            
            totalAmount += amount;
            totalVolume += volume;
            
            if (totalVolume > 0) {
                result.push((totalAmount / totalVolume).toFixed(3));
            } else {
                result.push(parseFloat(k.close).toFixed(3));
            }
        }
        
        return result;
    }
    
    /**
     * 从价格和成交量数组计算均价线
     */
    calculateAvgPriceFromPrices(prices, volumes) {
        const result = [];
        let totalAmount = 0;
        let totalVolume = 0;
        
        for (let i = 0; i < prices.length; i++) {
            const price = parseFloat(prices[i]);
            const volume = parseFloat(volumes[i] || 0);
            const amount = price * volume;
            
            totalAmount += amount;
            totalVolume += volume;
            
            if (totalVolume > 0) {
                result.push((totalAmount / totalVolume).toFixed(3));
            } else {
                result.push(price.toFixed(3));
            }
        }
        
        return result;
    }
    
    /**
     * 将因子数据添加到图表配置
     */
    addFactorsToOption(option) {
        if (!this.factorData || Object.keys(this.factorData).length === 0) {
            console.log('没有因子数据，跳过添加因子曲线');
            return;
        }
        
        // 确保有右侧Y轴用于因子显示
        if (!option.yAxis || option.yAxis.length < 2) {
            option.yAxis = option.yAxis || [];
            option.yAxis.push({
                type: 'value',
                name: '因子值',
                position: 'right',
                scale: true,
                splitLine: { show: false },
                axisLine: { lineStyle: { color: '#3a3a3a' } },
                axisLabel: { color: '#b0b0b0' },
                gridIndex: 0
            });
        }
        
        let factorCount = 0;
        Object.entries(this.factorData).forEach(([factorName, factorInfo]) => {
            // 支持两种格式：
            // 1. 旧格式: { factorName: [values] }
            // 2. 新格式: { factorName: { name, display_name, color, unit, values } }
            let factorValues, displayName, factorColor;
            
            if (Array.isArray(factorInfo)) {
                // 旧格式
                factorValues = factorInfo;
                displayName = factorName;
                factorColor = '#ff6b6b';
            } else if (factorInfo && factorInfo.values) {
                // 新格式
                factorValues = factorInfo.values;
                displayName = factorInfo.display_name || factorInfo.name || factorName;
                factorColor = factorInfo.color || '#ff6b6b';
            } else {
                console.warn(`因子 ${factorName} 数据格式不正确，跳过`);
                return;
            }
            
            // 检查是否有有效数据
            const hasData = factorValues.some(v => v !== null && v !== undefined);
            if (!hasData) {
                console.warn(`因子 ${displayName} 无有效数据，跳过`);
                return;
            }
            
            console.log(`添加因子曲线: ${displayName}, 数据点数: ${factorValues.length}, 有效值: ${factorValues.filter(v => v !== null && v !== undefined).length}`);
            
            option.series.push({
                name: displayName,
                type: 'line',
                data: factorValues,
                xAxisIndex: 0,
                yAxisIndex: 1,  // 使用右侧Y轴
                smooth: true,
                showSymbol: false,
                lineStyle: {
                    color: factorColor,
                    width: 2
                },
                emphasis: {
                    focus: 'series'
                }
            });
            
            if (!option.legend) {
                option.legend = { data: [] };
            }
            if (!option.legend.data.includes(displayName)) {
                option.legend.data.push(displayName);
            }
            
            factorCount++;
        });
        
        console.log(`✓ 添加了 ${factorCount} 个因子到图表`);
    }
    
    /**
     * 格式化时间
     */
    formatTime(timeStr, onlyTime = false) {
        if (typeof timeStr === 'string') {
            if (onlyTime && timeStr.includes(' ')) {
                return timeStr.substring(11, 16);  // HH:mm
            }
            return timeStr;
        } else if (typeof timeStr === 'number') {
            const date = new Date(timeStr > 10000000000 ? timeStr : timeStr * 1000);
            if (onlyTime) {
                const hours = String(date.getHours()).padStart(2, '0');
                const minutes = String(date.getMinutes()).padStart(2, '0');
                return `${hours}:${minutes}`;
            }
            return date.toLocaleString('zh-CN');
        }
        return timeStr;
    }
    
    /**
     * 格式化K线图Tooltip
     */
    formatKLineTooltip(params) {
        if (!params || params.length === 0) return '';
        
        const dataIndex = params[0].dataIndex;
        const timeValue = params[0].axisValue;
        const kline = this.rawData[dataIndex];
        if (!kline) return '';
        
        // 触发悬停事件，更新右侧因子值显示
        this.emitFactorHoverEvent(dataIndex, kline, timeValue);
        
        // 使用FactorFormatter格式化因子值（如果可用）
        if (typeof FactorFormatter !== 'undefined' && this.factorData && Object.keys(this.factorData).length > 0) {
            return this.formatKLineTooltipWithFormatter(params, dataIndex, timeValue, kline);
        }
        
        // 降级：使用原有格式化逻辑
        let html = `<div style="font-size: 13px; color: #00bcd4; margin-bottom: 8px; border-bottom: 1px solid #3a3a3a; padding-bottom: 4px;">
            ${timeValue}
        </div>`;
        
        params.forEach(item => {
            if (item.seriesName === 'K线' && item.data) {
                const [open, close, low, high] = item.data;
                const color = close >= open ? '#ef5350' : '#26a69a';
                html += `<div style="margin-bottom: 6px;">
                    <div style="display: flex; justify-content: space-between; padding: 2px 0;">
                        <span style="color: #808080;">开:</span>
                        <span style="color: ${color}; font-weight: bold;">${open.toFixed(2)}</span>
                    </div>
                    <div style="display: flex; justify-content: space-between; padding: 2px 0;">
                        <span style="color: #808080;">收:</span>
                        <span style="color: ${color}; font-weight: bold;">${close.toFixed(2)}</span>
                    </div>
                    <div style="display: flex; justify-content: space-between; padding: 2px 0;">
                        <span style="color: #808080;">高:</span>
                        <span style="color: #e0e0e0;">${high.toFixed(2)}</span>
                    </div>
                    <div style="display: flex; justify-content: space-between; padding: 2px 0;">
                        <span style="color: #808080;">低:</span>
                        <span style="color: #e0e0e0;">${low.toFixed(2)}</span>
                    </div>
                </div>`;
            } else if (item.seriesName !== 'K线' && item.seriesName !== '成交量') {
                const value = item.data !== '-' ? parseFloat(item.data).toFixed(2) : '-';
                html += `<div style="display: flex; justify-content: space-between; padding: 2px 0;">
                    <span style="color: ${item.color};">${item.seriesName}:</span>
                    <span style="color: #e0e0e0; font-weight: bold;">${value}</span>
                </div>`;
            }
        });
        
        // 显示因子值（从K线数据或factorData中获取）
        if (this.factorData && Object.keys(this.factorData).length > 0) {
            const factorKeys = Object.keys(this.factorData);
            const validFactors = [];
            
            factorKeys.forEach(factorName => {
                const factorInfo = this.factorData[factorName];
                const factorKey = factorInfo && factorInfo.name ? factorInfo.name : factorName;
                
                // 从K线数据中获取因子值（因子值已对齐到K线）
                if (this.rawData[dataIndex] && this.rawData[dataIndex][factorKey] !== undefined) {
                    const factorValue = this.rawData[dataIndex][factorKey];
                    if (factorValue !== null && factorValue !== undefined) {
                        const displayName = (factorInfo && factorInfo.display_name) || factorName;
                        const factorColor = (factorInfo && factorInfo.color) || '#4fc3f7';
                        const unit = (factorInfo && factorInfo.unit) || '';
                        const displayValue = typeof factorValue === 'number' ? factorValue.toFixed(4) : factorValue;
                        
                        validFactors.push({
                            name: displayName,
                            value: displayValue,
                            color: factorColor,
                            unit: unit
                        });
                    }
                }
            });
            
            if (validFactors.length > 0) {
                html += `<div style="border-top: 1px solid #3a3a3a; margin-top: 8px; padding-top: 8px;">
                    <div style="font-size: 12px; color: #4fc3f7; font-weight: bold; margin-bottom: 4px;">因子值</div>`;
                
                validFactors.forEach(factor => {
                    html += `<div style="display: flex; justify-content: space-between; padding: 2px 0;">
                        <span style="color: #e0e0e0; font-size: 11px;">${factor.name}:</span>
                        <span style="color: ${factor.color}; font-weight: bold; font-size: 11px;">${factor.value}${factor.unit}</span>
                    </div>`;
                });
                
                html += `</div>`;
            }
        }
        
        return html;
    }
    
    /**
     * 触发因子悬停事件，更新右侧面板显示
     */
    emitFactorHoverEvent(dataIndex, kline, timeValue) {
        console.log('[EChartsManager] emitFactorHoverEvent 调用:', {
            dataIndex: dataIndex,
            hasKline: !!kline,
            selectedFactorsCount: window.selectedFactors?.length || 0,
            selectedFactors: window.selectedFactors?.map(f => f.name) || []
        });
        
        if (!window.selectedFactors || window.selectedFactors.length === 0) {
            console.log('[EChartsManager] 没有选中的因子，清空显示');
            $(document).trigger('factors:hover-update', [null]);
            return;
        }
        
        if (!kline) {
            console.log('[EChartsManager] K线数据为空，清空显示');
            $(document).trigger('factors:hover-update', [null]);
            return;
        }
        
        const payload = {
            time: timeValue || kline.time,
            factors: window.selectedFactors.map(factor => {
                // 从K线数据中获取因子值
                const factorName = factor.name;
                let value = null;
                let imputed = false;
                
                // 优先从 factors_meta 获取
                if (kline.factors_meta && kline.factors_meta[factorName]) {
                    const meta = kline.factors_meta[factorName];
                    value = meta.value;
                    imputed = !!meta.imputed;
                    console.log(`[EChartsManager] 因子 ${factorName} 从 factors_meta 获取:`, value);
                } else if (kline[factorName] !== undefined && kline[factorName] !== null) {
                    value = kline[factorName];
                    imputed = !!kline[`${factorName}_imputed`];
                    console.log(`[EChartsManager] 因子 ${factorName} 从 kline 直接获取:`, value);
                } else {
                    console.log(`[EChartsManager] 因子 ${factorName} 在K线数据中不存在`);
                }
                
                return {
                    name: factorName,
                    displayName: factor.display_name || factor.name,
                    color: factor.color || '#58a6ff',
                    unit: factor.unit || '',
                    value: value,
                    imputed: imputed
                };
            })
        };
        
        console.log('[EChartsManager] 触发因子悬停事件:', payload);
        $(document).trigger('factors:hover-update', [payload]);
    }
    
    /**
     * 使用FactorFormatter格式化K线Tooltip（新版本）
     */
    formatKLineTooltipWithFormatter(params, dataIndex, timeValue, kline) {
        let html = `<div style="font-size: 13px; color: #00bcd4; margin-bottom: 8px; border-bottom: 1px solid #3a3a3a; padding-bottom: 4px;">
            ${timeValue}
        </div>`;
        
        // K线数据
        params.forEach(item => {
            if (item.seriesName === 'K线' && item.data) {
                const [open, close, low, high] = item.data;
                const color = close >= open ? '#ef5350' : '#26a69a';
                html += `<div style="margin-bottom: 6px;">
                    <div style="display: flex; justify-content: space-between; padding: 2px 0;">
                        <span style="color: #808080;">开:</span>
                        <span style="color: ${color}; font-weight: bold;">${open.toFixed(2)}</span>
                    </div>
                    <div style="display: flex; justify-content: space-between; padding: 2px 0;">
                        <span style="color: #808080;">收:</span>
                        <span style="color: ${color}; font-weight: bold;">${close.toFixed(2)}</span>
                    </div>
                    <div style="display: flex; justify-content: space-between; padding: 2px 0;">
                        <span style="color: #808080;">高:</span>
                        <span style="color: #e0e0e0;">${high.toFixed(2)}</span>
                    </div>
                    <div style="display: flex; justify-content: space-between; padding: 2px 0;">
                        <span style="color: #808080;">低:</span>
                        <span style="color: #e0e0e0;">${low.toFixed(2)}</span>
                    </div>
                </div>`;
            } else if (item.seriesName !== 'K线' && item.seriesName !== '成交量') {
                const value = item.data !== '-' ? parseFloat(item.data).toFixed(2) : '-';
                html += `<div style="display: flex; justify-content: space-between; padding: 2px 0;">
                    <span style="color: ${item.color};">${item.seriesName}:</span>
                    <span style="color: #e0e0e0; font-weight: bold;">${value}</span>
                </div>`;
            }
        });
        
        // 显示因子值（使用FactorFormatter格式化）
        if (this.factorData && Object.keys(this.factorData).length > 0) {
            const factorKeys = Object.keys(this.factorData);
            const validFactors = [];
            
            factorKeys.forEach(factorName => {
                const factorInfo = this.factorData[factorName];
                
                // 从factorData中获取因子值
                if (factorInfo && factorInfo.values && factorInfo.values[dataIndex] !== null && factorInfo.values[dataIndex] !== undefined) {
                    const displayName = (factorInfo && factorInfo.display_name) || factorName;
                    const factorColor = (factorInfo && factorInfo.color) || '#4fc3f7';
                    
                    // 获取原始值和归一化值
                    const rawValue = factorInfo.rawValues ? factorInfo.rawValues[dataIndex] : factorInfo.values[dataIndex];
                    const normalizedValue = factorInfo.normalizedValues ? factorInfo.normalizedValues[dataIndex] : null;
                    
                    validFactors.push({
                        name: displayName,
                        rawValue: rawValue,
                        normalizedValue: normalizedValue,
                        color: factorColor
                    });
                }
            });
            
            if (validFactors.length > 0) {
                html += `<div style="border-top: 1px solid #3a3a3a; margin-top: 8px; padding-top: 8px;">
                    <div style="font-size: 12px; color: #4fc3f7; font-weight: bold; margin-bottom: 4px;">因子值</div>`;
                
                validFactors.forEach(factor => {
                    // 使用FactorFormatter格式化
                    const formattedRaw = FactorFormatter.format(
                        factor.name,
                        factor.rawValue,
                        factor.normalizedValue,
                        'raw'
                    );
                    
                    html += `<div style="display: flex; justify-content: space-between; padding: 2px 0;">
                        <span style="color: #e0e0e0; font-size: 11px;">${factor.name}:</span>
                        <span style="color: ${factor.color}; font-weight: bold; font-size: 11px;">${formattedRaw}</span>
                    </div>`;
                    
                    // 如果有归一化值，也显示
                    if (factor.normalizedValue !== null && factor.normalizedValue !== undefined) {
                        html += `<div style="display: flex; justify-content: space-between; padding: 1px 0; margin-left: 10px;">
                            <span style="color: #888; font-size: 10px;">归一化:</span>
                            <span style="color: #888; font-size: 10px;">${factor.normalizedValue.toFixed(4)}</span>
                        </div>`;
                    }
                });
                
                html += `</div>`;
            }
        }
        
        return html;
    }
    
    /**
     * 格式化L10分时图Tooltip
     */
    formatL10TimelineTooltip(params, basePrice) {
        if (!params || params.length === 0) return '';
        
        const dataIndex = params[0].dataIndex;
        const timeStr = params[0].axisValue;
        
        let html = `<div style="font-size: 13px; color: #ff9800; margin-bottom: 8px; border-bottom: 1px solid #3a3a3a; padding-bottom: 4px;">
            ${timeStr}
        </div>`;
        
        params.forEach(item => {
            if (item.seriesName !== '成交量' && item.seriesName !== '昨收' && item.data !== undefined) {
                const value = parseFloat(item.data);
                const percent = ((value - basePrice) / basePrice * 100).toFixed(2);
                const color = percent >= 0 ? '#ef5350' : '#26a69a';
                
                html += `<div style="display: flex; justify-content: space-between; padding: 2px 0;">
                    <span style="color: ${item.color};">${item.seriesName}:</span>
                    <span style="color: ${color}; font-weight: bold;">${value.toFixed(2)} (${percent}%)</span>
                </div>`;
            }
        });
        
        // 显示因子值（从factorData或rawData中获取）
        if (this.factorData && Object.keys(this.factorData).length > 0) {
            const factorKeys = Object.keys(this.factorData);
            const validFactors = [];
            
            factorKeys.forEach(factorName => {
                const factorInfo = this.factorData[factorName];
                
                // 从factorData中获取因子值
                if (factorInfo && factorInfo.values && factorInfo.values[dataIndex] !== null && factorInfo.values[dataIndex] !== undefined) {
                    const displayName = (factorInfo && factorInfo.display_name) || factorName;
                    const factorColor = (factorInfo && factorInfo.color) || '#4fc3f7';
                    const factorValue = factorInfo.values[dataIndex];
                    
                    validFactors.push({
                        name: displayName,
                        value: factorValue,
                        color: factorColor,
                        unit: factorInfo.unit || ''
                    });
                }
            });
            
            // 如果factorData中没有，尝试从rawData中获取（因子值可能直接添加到数据对象中）
            if (validFactors.length === 0 && this.rawData && this.rawData[dataIndex]) {
                const dataPoint = this.rawData[dataIndex];
                factorKeys.forEach(factorName => {
                    const factorKey = factorName;
                    if (dataPoint[factorKey] !== undefined && dataPoint[factorKey] !== null) {
                        const factorInfo = this.factorData[factorName];
                        const displayName = (factorInfo && factorInfo.display_name) || factorName;
                        const factorColor = (factorInfo && factorInfo.color) || '#4fc3f7';
                        
                        validFactors.push({
                            name: displayName,
                            value: dataPoint[factorKey],
                            color: factorColor,
                            unit: (factorInfo && factorInfo.unit) || ''
                        });
                    }
                });
            }
            
            if (validFactors.length > 0) {
                html += `<div style="border-top: 1px solid #3a3a3a; margin-top: 8px; padding-top: 8px;">
                    <div style="font-size: 12px; color: #4fc3f7; font-weight: bold; margin-bottom: 4px;">因子值</div>`;
                
                validFactors.forEach(factor => {
                    const displayValue = typeof factor.value === 'number' ? factor.value.toFixed(4) : factor.value;
                    html += `<div style="display: flex; justify-content: space-between; padding: 2px 0;">
                        <span style="color: #e0e0e0; font-size: 11px;">${factor.name}:</span>
                        <span style="color: ${factor.color}; font-weight: bold; font-size: 11px;">${displayValue}${factor.unit}</span>
                    </div>`;
                });
                
                html += `</div>`;
            }
        }
        
        // 注意：L10事件触发已经在 mouseover 监听器中处理，这里不再重复触发
        
        return html;
    }
    
    /**
     * 格式化分时图Tooltip
     */
    formatTimelineTooltip(params, basePrice) {
        if (!params || params.length === 0) return '';
        
        const dataIndex = params[0].dataIndex;
        const timeValue = params[0].axisValue;
        const kline = this.rawData[dataIndex];
        
        // 触发因子悬停事件
        if (kline) {
            this.emitFactorHoverEvent(dataIndex, kline, timeValue);
        }
        
        let html = `<div style="font-size: 13px; color: #2196F3; margin-bottom: 8px; border-bottom: 1px solid #3a3a3a; padding-bottom: 4px;">
            ${timeValue}
        </div>`;
        
        params.forEach(item => {
            if (item.seriesName !== '成交量' && item.data !== undefined) {
                const value = parseFloat(item.data);
                const percent = ((value - basePrice) / basePrice * 100).toFixed(2);
                const color = percent >= 0 ? '#ef5350' : '#26a69a';
                
                html += `<div style="display: flex; justify-content: space-between; padding: 2px 0;">
                    <span style="color: ${item.color};">${item.seriesName}:</span>
                    <span style="color: ${color}; font-weight: bold;">${value.toFixed(2)} (${percent}%)</span>
                </div>`;
            }
        });
        
        // 显示因子值
        if (this.factorData && Object.keys(this.factorData).length > 0) {
            const factorKeys = Object.keys(this.factorData);
            const validFactors = [];
            
            factorKeys.forEach(factorName => {
                const factorInfo = this.factorData[factorName];
                
                // 从factorData中获取因子值
                if (factorInfo && factorInfo.values && factorInfo.values[dataIndex] !== null && factorInfo.values[dataIndex] !== undefined) {
                    const displayName = (factorInfo && factorInfo.display_name) || factorName;
                    const factorColor = (factorInfo && factorInfo.color) || '#4fc3f7';
                    const factorValue = factorInfo.values[dataIndex];
                    
                    validFactors.push({
                        name: displayName,
                        value: factorValue,
                        color: factorColor,
                        unit: factorInfo.unit || ''
                    });
                } else if (this.rawData && this.rawData[dataIndex] && this.rawData[dataIndex][factorName] !== undefined) {
                    // 从rawData中获取
                    const displayName = (factorInfo && factorInfo.display_name) || factorName;
                    const factorColor = (factorInfo && factorInfo.color) || '#4fc3f7';
                    
                    validFactors.push({
                        name: displayName,
                        value: this.rawData[dataIndex][factorName],
                        color: factorColor,
                        unit: (factorInfo && factorInfo.unit) || ''
                    });
                }
            });
            
            if (validFactors.length > 0) {
                html += `<div style="border-top: 1px solid #3a3a3a; margin-top: 8px; padding-top: 8px;">
                    <div style="font-size: 12px; color: #4fc3f7; font-weight: bold; margin-bottom: 4px;">因子值</div>`;
                
                validFactors.forEach(factor => {
                    const displayValue = typeof factor.value === 'number' ? factor.value.toFixed(4) : factor.value;
                    html += `<div style="display: flex; justify-content: space-between; padding: 2px 0;">
                        <span style="color: #e0e0e0; font-size: 11px;">${factor.name}:</span>
                        <span style="color: ${factor.color}; font-weight: bold; font-size: 11px;">${displayValue}${factor.unit}</span>
                    </div>`;
                });
                
                html += `</div>`;
            }
        }
        
        return html;
    }
    
    /**
     * 渲染日内分时图（标准分时图）
     */
    renderDayTimeline() {
        if (!this.rawData || this.rawData.length === 0) {
            console.warn('没有数据可渲染');
            return;
        }
        
        console.group('📈 渲染日内分时图');
        console.log('数据点数:', this.rawData.length);
        
        // 准备数据
        const times = this.rawData.map(d => {
            const time = new Date(d.time);
            return time.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
        });
        
        const prices = this.rawData.map(d => parseFloat(d.close || d.price));
        const volumes = this.rawData.map(d => parseFloat(d.volume) || 0);
        
        // 计算均价线
        const avgPrices = [];
        let cumulativeAmount = 0;
        let cumulativeVolume = 0;
        
        this.rawData.forEach((d, i) => {
            const price = parseFloat(d.close || d.price);
            const volume = parseFloat(d.volume) || 0;
            const amount = price * volume;
            cumulativeAmount += amount;
            cumulativeVolume += volume;
            
            if (cumulativeVolume > 0) {
                avgPrices.push((cumulativeAmount / cumulativeVolume).toFixed(2));
            } else {
                avgPrices.push(price);
            }
        });
        
        // 昨收价（智能跳过无效价格）
        const yesterdayClose = this.calculateBasePrice(prices);
        
        // 计算价格Y轴范围（以昨收价为中心，上下对称）
        const maxPrice = Math.max(...prices);
        const minPrice = Math.min(...prices);
        const maxDiff = Math.max(Math.abs(maxPrice - yesterdayClose), Math.abs(minPrice - yesterdayClose));
        const yMax = yesterdayClose + maxDiff * 1.02;
        const yMin = yesterdayClose - maxDiff * 1.02;
        
        const option = {
            backgroundColor: '#1a1a1a',
            animation: false,
            tooltip: {
                trigger: 'axis',
                axisPointer: {
                    type: 'cross',
                    crossStyle: { color: '#8b949e' }
                },
                backgroundColor: 'rgba(42, 42, 42, 0.95)',
                borderColor: '#3a3a3a',
                textStyle: { color: '#e0e0e0' },
                formatter: (params) => {
                    if (!params || params.length === 0) return '';
                    
                    const dataIndex = params[0].dataIndex;
                    const price = prices[dataIndex];
                    const avgPrice = parseFloat(avgPrices[dataIndex]);
                    const change = price - yesterdayClose;
                    const changePct = (change / yesterdayClose * 100).toFixed(2);
                    
                    let html = `<div style="padding: 8px;">`;
                    html += `<div style="margin-bottom: 8px; font-weight: bold;">${params[0].name}</div>`;
                    html += `<div>价格: <span style="color: ${change >= 0 ? '#ef5350' : '#26a69a'};">${price.toFixed(2)}</span></div>`;
                    html += `<div>均价: <span style="color: #ffeb3b;">${avgPrice}</span></div>`;
                    html += `<div>涨跌: <span style="color: ${change >= 0 ? '#ef5350' : '#26a69a'};">${(change >= 0 ? '+' : '') + change.toFixed(2)} (${(changePct >= 0 ? '+' : '') + changePct}%)</span></div>`;
                    html += `<div>成交量: ${volumes[dataIndex]}</div>`;
                    html += `</div>`;
                    return html;
                }
            },
            grid: [
                {
                    left: 60,
                    right: 60,
                    top: 40,
                    height: '60%'
                },
                {
                    left: 60,
                    right: 60,
                    top: '73%',
                    height: '17%'
                }
            ],
            xAxis: [
                {
                    type: 'category',
                    data: times,
                    boundaryGap: false,
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 10,
                        interval: Math.floor(times.length / 8)
                    },
                    splitLine: { show: false },
                    gridIndex: 0
                },
                {
                    type: 'category',
                    data: times,
                    boundaryGap: false,
                    axisLine: { lineStyle: { color: '#3a3a3a' } },
                    axisLabel: { show: false },
                    splitLine: { show: false },
                    gridIndex: 1
                }
            ],
            yAxis: [
                {
                    type: 'value',
                    scale: true,
                    min: yMin,
                    max: yMax,
                    splitLine: { lineStyle: { color: '#2a2a2a', type: 'dashed' } },
                    axisLine: { show: false },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 11,
                        formatter: (value) => {
                            const change = value - yesterdayClose;
                            const pct = (change / yesterdayClose * 100).toFixed(2);
                            return `${value.toFixed(2)}\n${pct}%`;
                        }
                    },
                    gridIndex: 0
                },
                {
                    type: 'value',
                    splitLine: { show: false },
                    axisLine: { show: false },
                    axisLabel: {
                        color: '#b0b0b0',
                        fontSize: 10
                    },
                    gridIndex: 1
                }
            ],
            series: [
                {
                    name: '价格',
                    type: 'line',
                    data: prices,
                    smooth: false,
                    showSymbol: false,
                    lineStyle: {
                        width: 1.5,
                        color: {
                            type: 'linear',
                            x: 0, y: 0, x2: 0, y2: 1,
                            colorStops: [
                                { offset: 0, color: '#ef5350' },
                                { offset: 0.5, color: '#b0b0b0' },
                                { offset: 1, color: '#26a69a' }
                            ]
                        }
                    },
                    areaStyle: {
                        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                            { offset: 0, color: 'rgba(239, 83, 80, 0.2)' },
                            { offset: 0.5, color: 'rgba(176, 176, 176, 0.05)' },
                            { offset: 1, color: 'rgba(38, 166, 154, 0.2)' }
                        ])
                    },
                    xAxisIndex: 0,
                    yAxisIndex: 0,
                    markLine: {
                        silent: true,
                        symbol: 'none',
                        label: {
                            formatter: '昨收: {c}',
                            color: '#b0b0b0',
                            fontSize: 10
                        },
                        lineStyle: {
                            color: '#b0b0b0',
                            type: 'dashed',
                            width: 1
                        },
                        data: [{ yAxis: yesterdayClose }]
                    }
                },
                {
                    name: '均价',
                    type: 'line',
                    data: avgPrices,
                    smooth: true,
                    showSymbol: false,
                    lineStyle: {
                        width: 1,
                        color: '#ffeb3b'
                    },
                    xAxisIndex: 0,
                    yAxisIndex: 0
                },
                {
                    name: '成交量',
                    type: 'bar',
                    data: volumes,
                    itemStyle: {
                        color: (params) => {
                            const dataIndex = params.dataIndex;
                            if (dataIndex === 0) return '#ef5350';
                            const currentPrice = prices[dataIndex];
                            const prevPrice = prices[dataIndex - 1];
                            return currentPrice >= prevPrice ? '#ef5350' : '#26a69a';
                        }
                    },
                    xAxisIndex: 1,
                    yAxisIndex: 1
                }
            ],
            legend: {
                data: ['价格', '均价', '成交量'],
                top: 5,
                left: 60,
                textStyle: {
                    color: '#b0b0b0',
                    fontSize: 12
                }
            }
        };
        
        this.chart.setOption(option, true);
        console.log('✓ 日内分时图渲染完成');
        console.groupEnd();
    }
    
    /**
     * 销毁图表
     */
    dispose() {
        if (this.chart) {
            this.chart.dispose();
        }
    }
}

console.log('✓ echarts-manager.js loaded');

