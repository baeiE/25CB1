/**
 * 买卖力度仪表盘组件
 * 显示实时买卖力度对比
 */

class BuySellPressure extends BaseComponent {
    constructor(id, options = {}) {
        super(id, options);
    }

    render() {
        if (!this.container) return;
        
        this.container.innerHTML = `
            <div class="pressure-gauge-container">
                <!-- 仪表盘 -->
                <div id="${this.id}-gauge" class="gauge-chart"></div>
                
                <!-- 统计数据 -->
                <div class="pressure-stats">
                    <div class="pressure-item">
                        <div class="pressure-label">买盘总量</div>
                        <div class="pressure-value pressure-buy" id="${this.id}-buy-volume">--</div>
                    </div>
                    <div class="pressure-item">
                        <div class="pressure-label">卖盘总量</div>
                        <div class="pressure-value pressure-sell" id="${this.id}-sell-volume">--</div>
                    </div>
                    <div class="pressure-item">
                        <div class="pressure-label">买盘笔数</div>
                        <div class="pressure-value pressure-buy" id="${this.id}-buy-count">--</div>
                    </div>
                    <div class="pressure-item">
                        <div class="pressure-label">卖盘笔数</div>
                        <div class="pressure-value pressure-sell" id="${this.id}-sell-count">--</div>
                    </div>
                </div>
            </div>
        `;
        
        // 初始化仪表盘图表
        const gaugeDom = document.getElementById(`${this.id}-gauge`);
        this.chart = echarts.init(gaugeDom, currentTheme || 'dark');
        
        this.updateChart(null);
    }

    async loadData() {
        const symbol = this.getCurrentSymbol();
        const date = this.getCurrentDate();
        
        if (!symbol || !date) return null;
        
        try {
            // 获取订单簿数据计算买卖盘力度
            const orderbookResponse = await $.get('/api/orderbook', {
                symbol: symbol,
                date: date,
                level: 'L10'
            });
            
            // 获取L2成交数据计算成交力度
            const tradesResponse = await $.get('/api/l2/trades', {
                symbol: symbol,
                date: date,
                limit: 1000
            });
            
            if (orderbookResponse.success && tradesResponse.success) {
                return this.analyzePressure(orderbookResponse.data, tradesResponse.data);
            }
            
            return null;
        } catch (error) {
            console.error('加载买卖力度数据失败:', error);
            throw error;
        }
    }

    analyzePressure(orderbookData, tradesData) {
        // 分析订单簿买卖盘
        let totalBuyVolume = 0;
        let totalSellVolume = 0;
        
        if (orderbookData && orderbookData.length > 0) {
            const latest = orderbookData[orderbookData.length - 1];
            for (let i = 1; i <= 10; i++) {
                if (latest[`bid${i}_volume`]) totalBuyVolume += parseFloat(latest[`bid${i}_volume`]);
                if (latest[`ask${i}_volume`]) totalSellVolume += parseFloat(latest[`ask${i}_volume`]);
            }
        }
        
        // 分析成交买卖笔数
        let buyCount = 0;
        let sellCount = 0;
        let buyAmount = 0;
        let sellAmount = 0;
        
        if (Array.isArray(tradesData)) {
            tradesData.forEach(trade => {
                const isBuy = trade.bs_flag === 'B' || trade.bs_flag === 1;
                const amount = trade.price * trade.volume;
                
                if (isBuy) {
                    buyCount++;
                    buyAmount += amount;
                } else {
                    sellCount++;
                    sellAmount += amount;
                }
            });
        }
        
        // 计算综合力度（0-100，50为中性）
        const orderbookRatio = totalBuyVolume + totalSellVolume > 0
            ? totalBuyVolume / (totalBuyVolume + totalSellVolume)
            : 0.5;
        const tradesRatio = buyAmount + sellAmount > 0
            ? buyAmount / (buyAmount + sellAmount)
            : 0.5;
        
        // 加权平均（订单簿40%，成交60%）
        const pressure = (orderbookRatio * 40 + tradesRatio * 60);
        
        return {
            pressure: pressure,
            buyVolume: totalBuyVolume,
            sellVolume: totalSellVolume,
            buyCount: buyCount,
            sellCount: sellCount
        };
    }

    update(data) {
        if (!data) {
            console.warn('无效的买卖力度数据');
            return;
        }
        
        // 更新统计值
        $(`#${this.id}-buy-volume`).text(data.buyVolume.toFixed(0));
        $(`#${this.id}-sell-volume`).text(data.sellVolume.toFixed(0));
        $(`#${this.id}-buy-count`).text(data.buyCount);
        $(`#${this.id}-sell-count`).text(data.sellCount);
        
        // 更新仪表盘
        this.updateChart(data);
    }

    updateChart(data) {
        if (!this.chart) return;
        
        const pressure = data ? data.pressure : 50;
        
        const option = {
            backgroundColor: 'transparent',
            series: [
                {
                    type: 'gauge',
                    startAngle: 180,
                    endAngle: 0,
                    min: 0,
                    max: 100,
                    splitNumber: 10,
                    radius: '80%',
                    center: ['50%', '70%'],
                    axisLine: {
                        lineStyle: {
                            width: 20,
                            color: [
                                [0.3, '#3fb950'],
                                [0.5, '#8b949e'],
                                [0.7, '#d29922'],
                                [1, '#f85149']
                            ]
                        }
                    },
                    pointer: {
                        itemStyle: {
                            color: '#58a6ff'
                        },
                        width: 6,
                        length: '60%'
                    },
                    axisTick: {
                        distance: -20,
                        length: 8,
                        lineStyle: {
                            color: '#fff',
                            width: 1
                        }
                    },
                    splitLine: {
                        distance: -20,
                        length: 20,
                        lineStyle: {
                            color: '#fff',
                            width: 2
                        }
                    },
                    axisLabel: {
                        color: '#8b949e',
                        distance: 15,
                        fontSize: 12
                    },
                    detail: {
                        valueAnimation: true,
                        formatter: '{value}%',
                        color: '#c9d1d9',
                        fontSize: 24,
                        fontWeight: 'bold',
                        offsetCenter: [0, '20%']
                    },
                    title: {
                        offsetCenter: [0, '-20%'],
                        fontSize: 16,
                        color: '#8b949e'
                    },
                    data: [
                        {
                            value: pressure.toFixed(1),
                            name: pressure > 60 ? '买盘强势' : 
                                  pressure < 40 ? '卖盘强势' : '势均力敌'
                        }
                    ]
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
ComponentRegistry.register('BuySellPressure', BuySellPressure);

