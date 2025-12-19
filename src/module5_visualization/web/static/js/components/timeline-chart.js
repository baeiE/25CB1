/**
 * 分时走势图组件
 * 显示日内价格分时线、均价线、成交量和昨收线
 */

class TimelineChart extends BaseComponent {
    constructor(id, options = {}) {
        super(id, options);
        this.timelineData = [];
        this.yesterdayClose = null;
    }

    render() {
        if (!this.container) return;
        
        this.container.innerHTML = `
            <div class="timeline-chart-container" style="display: flex; flex-direction: column; height: 100%;">
                <!-- 统计信息 -->
                <div style="padding: 0.5rem 1rem; border-bottom: 1px solid var(--border-color); display: flex; gap: 2rem;">
                    <div>
                        <span style="color: var(--text-secondary); font-size: 0.875rem;">当前价:</span>
                        <span id="${this.id}-current-price" style="font-size: 1.125rem; font-weight: 700; margin-left: 0.5rem;">--</span>
                    </div>
                    <div>
                        <span style="color: var(--text-secondary); font-size: 0.875rem;">涨跌:</span>
                        <span id="${this.id}-change" style="font-size: 1rem; font-weight: 600; margin-left: 0.5rem;">--</span>
                    </div>
                    <div>
                        <span style="color: var(--text-secondary); font-size: 0.875rem;">涨幅:</span>
                        <span id="${this.id}-change-pct" style="font-size: 1rem; font-weight: 600; margin-left: 0.5rem;">--</span>
                    </div>
                    <div>
                        <span style="color: var(--text-secondary); font-size: 0.875rem;">成交量:</span>
                        <span id="${this.id}-volume" style="font-size: 0.875rem; margin-left: 0.5rem;">--</span>
                    </div>
                </div>
                
                <!-- 图表 -->
                <div id="${this.id}-chart" style="flex: 1; min-height: 0;"></div>
            </div>
        `;
        
        // 初始化图表
        const chartDom = document.getElementById(`${this.id}-chart`);
        this.chart = echarts.init(chartDom, currentTheme || 'dark');
        
        // 设置初始配置
        this.updateChart([]);
    }

    async loadData() {
        const symbol = this.getCurrentSymbol();
        const date = this.getCurrentDate();
        
        if (!symbol || !date) {
            console.warn('标的或日期未选择');
            return null;
        }
        
        try {
            // 使用L10分时数据API
            const endTime = new Date(date + ' 15:00:00');
            const startTime = new Date(date + ' 09:30:00');
            
            const response = await $.get('/api/l10/timeline', {
                symbol: symbol,
                start: startTime.toISOString(),
                end: endTime.toISOString()
            });
            
            if (response.success && response.data && response.data.timeline) {
                return response.data.timeline;
            } else {
                // 降级：使用1分钟K线数据
                console.log('L10分时数据不可用，降级使用1分钟K线');
                const klineResponse = await $.get('/api/klines', {
                    symbol: symbol,
                    interval: '1m',
                    start: startTime.toISOString(),
                    end: endTime.toISOString()
                });
                
                if (klineResponse.success && klineResponse.data.klines) {
                    // 转换K线为分时数据
                    return klineResponse.data.klines.map(k => ({
                        time: k.time,
                        price: k.close,
                        volume: k.volume
                    }));
                }
            }
            
            return null;
        } catch (error) {
            console.error('加载分时数据失败:', error);
            throw error;
        }
    }

    update(data) {
        if (!data || !Array.isArray(data) || data.length === 0) {
            console.warn('无效的分时数据');
            this.updateChart([]);
            return;
        }
        
        this.timelineData = data;
        
        // 计算昨收价（使用第一个点的价格作为基准）
        if (data.length > 0) {
            this.yesterdayClose = data[0].price;
        }
        
        // 更新统计信息
        this.updateStats(data);
        
        // 更新图表
        this.updateChart(data);
    }

    updateStats(data) {
        if (data.length === 0) return;
        
        const latestData = data[data.length - 1];
        const currentPrice = latestData.price;
        const yesterdayClose = this.yesterdayClose || currentPrice;
        
        const change = currentPrice - yesterdayClose;
        const changePct = (change / yesterdayClose * 100);
        
        // 总成交量
        const totalVolume = data.reduce((sum, d) => sum + (d.volume || 0), 0);
        
        // 更新显示
        const priceEl = $(`#${this.id}-current-price`);
        const changeEl = $(`#${this.id}-change`);
        const changePctEl = $(`#${this.id}-change-pct`);
        
        priceEl.text(currentPrice.toFixed(2))
            .css('color', change >= 0 ? '#f85149' : '#3fb950');
        
        changeEl.text((change >= 0 ? '+' : '') + change.toFixed(2))
            .css('color', change >= 0 ? '#f85149' : '#3fb950');
        
        changePctEl.text((changePct >= 0 ? '+' : '') + changePct.toFixed(2) + '%')
            .css('color', changePct >= 0 ? '#f85149' : '#3fb950');
        
        $(`#${this.id}-volume`).text(this.formatVolume(totalVolume));
    }

    formatVolume(volume) {
        if (volume >= 100000000) {
            return (volume / 100000000).toFixed(2) + '亿';
        } else if (volume >= 10000) {
            return (volume / 10000).toFixed(2) + '万';
        } else {
            return volume.toFixed(0);
        }
    }

    updateChart(data) {
        if (!this.chart) return;
        
        if (!data || data.length === 0) {
            this.chart.setOption({
                backgroundColor: 'transparent',
                title: {
                    text: '暂无数据',
                    left: 'center',
                    top: 'center',
                    textStyle: { color: '#8b949e', fontSize: 16 }
                }
            });
            return;
        }
        
        // 准备数据
        const times = data.map(d => {
            const time = new Date(d.time);
            return time.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' });
        });
        
        const prices = data.map(d => d.price);
        const volumes = data.map(d => d.volume || 0);
        
        // 计算均价线（累计金额/累计成交量）
        const avgPrices = [];
        let cumulativeAmount = 0;
        let cumulativeVolume = 0;
        
        data.forEach((d, i) => {
            const amount = d.price * (d.volume || 0);
            cumulativeAmount += amount;
            cumulativeVolume += (d.volume || 0);
            
            if (cumulativeVolume > 0) {
                avgPrices.push((cumulativeAmount / cumulativeVolume).toFixed(2));
            } else {
                avgPrices.push(d.price);
            }
        });
        
        const yesterdayClose = this.yesterdayClose || (data[0] ? data[0].price : 0);
        
        // 计算价格Y轴范围（以昨收价为中心，上下对称）
        const maxPrice = Math.max(...prices);
        const minPrice = Math.min(...prices);
        const maxDiff = Math.max(Math.abs(maxPrice - yesterdayClose), Math.abs(minPrice - yesterdayClose));
        const yMax = yesterdayClose + maxDiff * 1.02;
        const yMin = yesterdayClose - maxDiff * 1.02;
        
        const option = {
            backgroundColor: 'transparent',
            animation: false, // 分时图数据多，关闭动画提升性能
            tooltip: {
                trigger: 'axis',
                axisPointer: {
                    type: 'cross',
                    crossStyle: {
                        color: '#8b949e'
                    }
                },
                backgroundColor: 'rgba(26, 26, 26, 0.95)',
                borderColor: '#30363d',
                textStyle: { color: '#c9d1d9' },
                formatter: (params) => {
                    if (!params || params.length === 0) return '';
                    
                    const dataIndex = params[0].dataIndex;
                    const dataPoint = data[dataIndex];
                    const price = dataPoint.price;
                    const avgPrice = parseFloat(avgPrices[dataIndex]);
                    const change = price - yesterdayClose;
                    const changePct = (change / yesterdayClose * 100).toFixed(2);
                    
                    let html = `<div style="padding: 8px;">`;
                    html += `<div style="margin-bottom: 8px; font-weight: bold;">${params[0].name}</div>`;
                    html += `<div>价格: <span style="color: ${change >= 0 ? '#f85149' : '#3fb950'};">${price.toFixed(2)}</span></div>`;
                    html += `<div>均价: <span style="color: #ffeb3b;">${avgPrice}</span></div>`;
                    html += `<div>涨跌: <span style="color: ${change >= 0 ? '#f85149' : '#3fb950'};">${(change >= 0 ? '+' : '') + change.toFixed(2)} (${(changePct >= 0 ? '+' : '') + changePct}%)</span></div>`;
                    html += `<div>成交量: ${dataPoint.volume || 0}</div>`;
                    html += `</div>`;
                    return html;
                }
            },
            grid: [
                {
                    left: '8%',
                    right: '5%',
                    top: '5%',
                    height: '60%'
                },
                {
                    left: '8%',
                    right: '5%',
                    top: '70%',
                    height: '20%'
                }
            ],
            xAxis: [
                {
                    type: 'category',
                    data: times,
                    boundaryGap: false,
                    axisLine: { lineStyle: { color: '#30363d' } },
                    axisLabel: {
                        color: '#8b949e',
                        fontSize: 10,
                        interval: Math.floor(times.length / 8) // 显示8个时间点
                    },
                    splitLine: { show: false },
                    gridIndex: 0
                },
                {
                    type: 'category',
                    data: times,
                    boundaryGap: false,
                    axisLine: { lineStyle: { color: '#30363d' } },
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
                    splitLine: {
                        lineStyle: { color: '#30363d', type: 'dashed' }
                    },
                    axisLine: { show: false },
                    axisLabel: {
                        color: '#8b949e',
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
                        color: '#8b949e',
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
                                { offset: 0, color: '#f85149' },
                                { offset: 0.5, color: '#8b949e' },
                                { offset: 1, color: '#3fb950' }
                            ]
                        }
                    },
                    areaStyle: {
                        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                            { offset: 0, color: 'rgba(248, 81, 73, 0.2)' },
                            { offset: 0.5, color: 'rgba(139, 148, 158, 0.05)' },
                            { offset: 1, color: 'rgba(63, 185, 80, 0.2)' }
                        ])
                    },
                    xAxisIndex: 0,
                    yAxisIndex: 0,
                    markLine: {
                        silent: true,
                        symbol: 'none',
                        label: {
                            formatter: '昨收: {c}',
                            color: '#8b949e',
                            fontSize: 10
                        },
                        lineStyle: {
                            color: '#8b949e',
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
                            if (dataIndex === 0) return '#f85149';
                            const currentPrice = prices[dataIndex];
                            const prevPrice = prices[dataIndex - 1];
                            return currentPrice >= prevPrice ? '#f85149' : '#3fb950';
                        }
                    },
                    xAxisIndex: 1,
                    yAxisIndex: 1
                }
            ]
        };
        
        this.chart.setOption(option);
    }

    onResize() {
        if (this.chart) {
            this.chart.resize();
        }
    }
}

// 注册组件
ComponentRegistry.register('TimelineChart', TimelineChart);

