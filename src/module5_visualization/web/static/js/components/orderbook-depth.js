/**
 * 订单簿深度图表组件
 * 显示买卖盘深度、价差、支撑阻力位
 */

class OrderbookDepth extends BaseComponent {
    constructor(id, options = {}) {
        super(id, options);
        this.currentLevel = 'L1';
        this.orderbookData = null;
    }

    render() {
        if (!this.container) return;
        
        this.container.innerHTML = `
            <div class="orderbook-depth-container">
                <!-- 控制栏 -->
                <div class="orderbook-controls">
                    <div class="btn-group btn-group-sm" role="group">
                        <button class="btn btn-outline-primary level-btn active" data-level="L1">L1五档</button>
                        <button class="btn btn-outline-primary level-btn" data-level="L10">L10十档</button>
                    </div>
                    <div class="orderbook-info">
                        <span class="spread-label">价差:</span>
                        <span class="spread-value" id="${this.id}-spread">--</span>
                    </div>
                </div>
                
                <!-- 深度图表 -->
                <div id="${this.id}-chart" class="depth-chart"></div>
            </div>
        `;
        
        // 初始化图表
        const chartDom = document.getElementById(`${this.id}-chart`);
        this.chart = echarts.init(chartDom, currentTheme || 'dark');
        
        // 绑定事件
        this.bindLocalEvents();
        
        // 设置初始配置
        this.updateChart(null);
    }

    bindLocalEvents() {
        // 档位切换
        $(`.level-btn`).on('click', (e) => {
            const $btn = $(e.currentTarget);
            $btn.addClass('active').siblings().removeClass('active');
            this.currentLevel = $btn.data('level');
            this.refresh();
        });
    }

    async loadData() {
        const symbol = this.getCurrentSymbol();
        const date = this.getCurrentDate();
        
        if (!symbol || !date) {
            console.warn('标的或日期未选择');
            return null;
        }
        
        try {
            const response = await $.get('/api/orderbook', {
                symbol: symbol,
                date: date,
                level: this.currentLevel
            });
            
            if (response.success) {
                return response.data;
            } else {
                throw new Error(response.message || '加载订单簿数据失败');
            }
        } catch (error) {
            console.error('加载订单簿数据失败:', error);
            throw error;
        }
    }

    update(data) {
        if (!data || !Array.isArray(data) || data.length === 0) {
            console.warn('无效的订单簿数据');
            this.updateChart(null);
            return;
        }
        
        this.orderbookData = data;
        
        // 解析订单簿数据
        const parsed = this.parseOrderbook(data);
        
        // 更新价差显示
        if (parsed.spread !== null) {
            $(`#${this.id}-spread`).text(parsed.spread.toFixed(4));
        }
        
        // 更新图表
        this.updateChart(parsed);
    }

    /**
     * 解析订单簿数据
     */
    parseOrderbook(data) {
        const maxLevel = this.currentLevel === 'L10' ? 10 : 5;
        const buyOrders = [];
        const sellOrders = [];
        let latestPrice = null;
        let spread = null;
        
        // 假设数据按照push_time排序，取最新的一条
        const latestData = data[data.length - 1] || data[0];
        
        if (!latestData) {
            return { buyOrders: [], sellOrders: [], latestPrice: null, spread: null };
        }
        
        latestPrice = latestData.latest_price;
        
        // 解析买卖盘
        for (let i = 1; i <= maxLevel; i++) {
            const buyPriceKey = `bid${i}_price`;
            const buyVolumeKey = `bid${i}_volume`;
            const sellPriceKey = `ask${i}_price`;
            const sellVolumeKey = `ask${i}_volume`;
            
            // 买盘
            if (latestData[buyPriceKey] && latestData[buyVolumeKey]) {
                buyOrders.push({
                    level: i,
                    price: parseFloat(latestData[buyPriceKey]),
                    volume: parseFloat(latestData[buyVolumeKey])
                });
            }
            
            // 卖盘
            if (latestData[sellPriceKey] && latestData[sellVolumeKey]) {
                sellOrders.push({
                    level: i,
                    price: parseFloat(latestData[sellPriceKey]),
                    volume: parseFloat(latestData[sellVolumeKey])
                });
            }
        }
        
        // 计算价差
        if (buyOrders.length > 0 && sellOrders.length > 0) {
            spread = sellOrders[0].price - buyOrders[0].price;
        }
        
        // 计算累计深度
        let buyAccum = 0;
        buyOrders.forEach(order => {
            buyAccum += order.volume;
            order.accumVolume = buyAccum;
        });
        
        let sellAccum = 0;
        sellOrders.forEach(order => {
            sellAccum += order.volume;
            order.accumVolume = sellAccum;
        });
        
        return {
            buyOrders: buyOrders.reverse(), // 反转买盘，从低到高
            sellOrders: sellOrders,
            latestPrice: latestPrice,
            spread: spread
        };
    }

    updateChart(parsed) {
        if (!this.chart) return;
        
        if (!parsed || !parsed.buyOrders || !parsed.sellOrders) {
            // 显示空状态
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
        const buyPrices = parsed.buyOrders.map(o => o.price.toFixed(2));
        const buyVolumes = parsed.buyOrders.map(o => o.volume);
        const buyAccumVolumes = parsed.buyOrders.map(o => o.accumVolume);
        
        const sellPrices = parsed.sellOrders.map(o => o.price.toFixed(2));
        const sellVolumes = parsed.sellOrders.map(o => o.volume);
        const sellAccumVolumes = parsed.sellOrders.map(o => o.accumVolume);
        
        // 合并价格轴（买盘从低到高，卖盘从低到高）
        const allPrices = [...buyPrices, ...sellPrices];
        const allBuyVolumes = [...buyVolumes, ...new Array(sellPrices.length).fill(0)];
        const allSellVolumes = [...new Array(buyPrices.length).fill(0), ...sellVolumes];
        const allBuyAccum = [...buyAccumVolumes, ...new Array(sellPrices.length).fill(0)];
        const allSellAccum = [...new Array(buyPrices.length).fill(0), ...sellAccumVolumes];
        
        const option = {
            backgroundColor: 'transparent',
            tooltip: {
                trigger: 'axis',
                axisPointer: { type: 'shadow' },
                backgroundColor: 'rgba(26, 26, 26, 0.95)',
                borderColor: '#30363d',
                textStyle: { color: '#c9d1d9' },
                formatter: (params) => {
                    const price = params[0].name;
                    let html = `<div style="padding: 8px;">`;
                    html += `<div style="margin-bottom: 8px; font-weight: bold;">价格: ${price}</div>`;
                    params.forEach(p => {
                        if (p.value > 0) {
                            html += `<div>${p.marker} ${p.seriesName}: ${p.value}</div>`;
                        }
                    });
                    html += `</div>`;
                    return html;
                }
            },
            legend: {
                data: ['买盘量', '卖盘量', '买盘深度', '卖盘深度'],
                textStyle: { color: '#c9d1d9' },
                top: 0
            },
            grid: {
                left: '10%',
                right: '10%',
                top: '15%',
                bottom: '15%'
            },
            xAxis: {
                type: 'category',
                data: allPrices,
                axisLine: { lineStyle: { color: '#30363d' } },
                axisLabel: {
                    color: '#8b949e',
                    rotate: 45,
                    interval: 0,
                    fontSize: 10
                }
            },
            yAxis: [
                {
                    type: 'value',
                    name: '挂单量',
                    nameTextStyle: { color: '#8b949e' },
                    axisLine: { lineStyle: { color: '#30363d' } },
                    axisLabel: { color: '#8b949e' },
                    splitLine: { lineStyle: { color: '#30363d' } }
                },
                {
                    type: 'value',
                    name: '累计深度',
                    nameTextStyle: { color: '#8b949e' },
                    axisLine: { lineStyle: { color: '#30363d' } },
                    axisLabel: { color: '#8b949e' },
                    splitLine: { show: false }
                }
            ],
            series: [
                {
                    name: '买盘量',
                    type: 'bar',
                    data: allBuyVolumes,
                    itemStyle: { color: '#3fb950' },
                    barWidth: '40%',
                    z: 2
                },
                {
                    name: '卖盘量',
                    type: 'bar',
                    data: allSellVolumes,
                    itemStyle: { color: '#f85149' },
                    barWidth: '40%',
                    z: 2
                },
                {
                    name: '买盘深度',
                    type: 'line',
                    yAxisIndex: 1,
                    data: allBuyAccum,
                    smooth: true,
                    lineStyle: { width: 2, color: '#3fb950' },
                    areaStyle: {
                        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                            { offset: 0, color: 'rgba(63, 185, 80, 0.4)' },
                            { offset: 1, color: 'rgba(63, 185, 80, 0.05)' }
                        ])
                    },
                    showSymbol: false,
                    z: 1
                },
                {
                    name: '卖盘深度',
                    type: 'line',
                    yAxisIndex: 1,
                    data: allSellAccum,
                    smooth: true,
                    lineStyle: { width: 2, color: '#f85149' },
                    areaStyle: {
                        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                            { offset: 0, color: 'rgba(248, 81, 73, 0.4)' },
                            { offset: 1, color: 'rgba(248, 81, 73, 0.05)' }
                        ])
                    },
                    showSymbol: false,
                    z: 1
                }
            ]
        };
        
        // 添加最新价标记线
        if (parsed.latestPrice) {
            option.series.push({
                name: '最新价',
                type: 'line',
                markLine: {
                    silent: true,
                    symbol: 'none',
                    label: {
                        formatter: `最新: ${parsed.latestPrice.toFixed(2)}`,
                        color: '#ffeb3b'
                    },
                    lineStyle: {
                        color: '#ffeb3b',
                        type: 'dashed',
                        width: 2
                    },
                    data: [{ xAxis: buyPrices.length - 1 }]
                }
            });
        }
        
        this.chart.setOption(option);
    }

    onResize() {
        if (this.chart) {
            this.chart.resize();
        }
    }
}

// 注册组件
ComponentRegistry.register('OrderbookDepth', OrderbookDepth);

