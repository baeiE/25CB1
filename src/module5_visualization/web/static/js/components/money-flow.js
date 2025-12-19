/**
 * 资金流向可视化组件
 * 显示分时资金流、大单追踪、主力资金曲线
 */

class MoneyFlow extends BaseComponent {
    constructor(id, options = {}) {
        super(id, options);
        this.bigOrderThreshold = appConfig?.money_flow?.big_order_threshold || 500;
        this.superOrderThreshold = appConfig?.money_flow?.super_order_threshold || 5000;
        this.flowData = [];
    }

    render() {
        if (!this.container) return;
        
        this.container.innerHTML = `
            <div class="money-flow-container">
                <!-- 统计卡片 -->
                <div class="money-flow-stats">
                    <div class="stat-card">
                        <div class="stat-label">主力净流入</div>
                        <div class="stat-value" id="${this.id}-main-flow">--</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">大单流入</div>
                        <div class="stat-value positive" id="${this.id}-big-inflow">--</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">大单流出</div>
                        <div class="stat-value negative" id="${this.id}-big-outflow">--</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-label">主力强度</div>
                        <div class="stat-value" id="${this.id}-strength">--</div>
                    </div>
                </div>
                
                <!-- 资金流向图表 -->
                <div id="${this.id}-chart" class="money-flow-chart"></div>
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
            // 获取L2逐笔成交数据
            const response = await $.get('/api/l2/trades', {
                symbol: symbol,
                date: date,
                limit: 10000
            });
            
            if (response.success && response.data) {
                return this.analyzeMoneyFlow(response.data);
            } else {
                throw new Error(response.message || '加载资金流向数据失败');
            }
        } catch (error) {
            console.error('加载资金流向数据失败:', error);
            throw error;
        }
    }

    /**
     * 分析资金流向
     */
    analyzeMoneyFlow(trades) {
        if (!Array.isArray(trades) || trades.length === 0) {
            return { flowData: [], summary: {} };
        }
        
        // 按分钟聚合
        const flowByMinute = new Map();
        let totalBuyAmount = 0;
        let totalSellAmount = 0;
        let bigBuyCount = 0;
        let bigSellCount = 0;
        let superOrders = [];
        
        trades.forEach(trade => {
            const time = new Date(trade.time || trade.trade_time);
            const minute = time.toISOString().slice(0, 16); // 精确到分钟
            const amount = trade.price * trade.volume;
            const isBuy = trade.bs_flag === 'B' || trade.bs_flag === 1;
            const isBig = trade.volume >= this.bigOrderThreshold;
            const isSuper = trade.volume >= this.superOrderThreshold;
            
            // 聚合分钟数据
            if (!flowByMinute.has(minute)) {
                flowByMinute.set(minute, {
                    time: minute,
                    buyAmount: 0,
                    sellAmount: 0,
                    netFlow: 0,
                    bigBuyAmount: 0,
                    bigSellAmount: 0,
                    tradeCount: 0
                });
            }
            
            const minuteData = flowByMinute.get(minute);
            minuteData.tradeCount++;
            
            if (isBuy) {
                minuteData.buyAmount += amount;
                totalBuyAmount += amount;
                if (isBig) {
                    minuteData.bigBuyAmount += amount;
                    bigBuyCount++;
                }
            } else {
                minuteData.sellAmount += amount;
                totalSellAmount += amount;
                if (isBig) {
                    minuteData.bigSellAmount += amount;
                    bigSellCount++;
                }
            }
            
            minuteData.netFlow = minuteData.buyAmount - minuteData.sellAmount;
            
            // 记录超大单
            if (isSuper) {
                superOrders.push({
                    time: minute,
                    price: trade.price,
                    volume: trade.volume,
                    amount: amount,
                    direction: isBuy ? 'buy' : 'sell'
                });
            }
        });
        
        // 转换为数组并排序
        const flowData = Array.from(flowByMinute.values()).sort((a, b) => 
            a.time.localeCompare(b.time)
        );
        
        // 计算累计净流入
        let cumulativeFlow = 0;
        flowData.forEach(item => {
            cumulativeFlow += item.netFlow;
            item.cumulativeFlow = cumulativeFlow;
        });
        
        // 计算主力强度（-100 到 100）
        const netFlow = totalBuyAmount - totalSellAmount;
        const totalAmount = totalBuyAmount + totalSellAmount;
        const strength = totalAmount > 0 ? (netFlow / totalAmount * 100).toFixed(1) : 0;
        
        return {
            flowData: flowData,
            summary: {
                totalBuyAmount: totalBuyAmount,
                totalSellAmount: totalSellAmount,
                netFlow: netFlow,
                bigBuyCount: bigBuyCount,
                bigSellCount: bigSellCount,
                strength: strength,
                superOrders: superOrders
            }
        };
    }

    update(data) {
        if (!data || !data.flowData) {
            console.warn('无效的资金流向数据');
            return;
        }
        
        this.flowData = data.flowData;
        this.updateStats(data.summary);
        this.updateChart(data.flowData, data.summary);
    }

    updateStats(summary) {
        // 格式化金额
        const formatAmount = (amount) => {
            if (Math.abs(amount) >= 100000000) {
                return (amount / 100000000).toFixed(2) + '亿';
            } else if (Math.abs(amount) >= 10000) {
                return (amount / 10000).toFixed(2) + '万';
            } else {
                return amount.toFixed(2);
            }
        };
        
        // 更新统计值
        $(`#${this.id}-main-flow`)
            .text(formatAmount(summary.netFlow))
            .removeClass('positive negative')
            .addClass(summary.netFlow >= 0 ? 'positive' : 'negative');
        
        $(`#${this.id}-big-inflow`).text(summary.bigBuyCount + '笔');
        $(`#${this.id}-big-outflow`).text(summary.bigSellCount + '笔');
        
        $(`#${this.id}-strength`)
            .text(summary.strength + '%')
            .removeClass('positive negative')
            .addClass(parseFloat(summary.strength) >= 0 ? 'positive' : 'negative');
    }

    updateChart(flowData, summary) {
        if (!this.chart) return;
        
        // 准备数据
        const times = flowData.map(d => d.time.slice(11, 16)); // HH:MM
        const netFlows = flowData.map(d => d.netFlow / 10000); // 转为万元
        const cumulativeFlows = flowData.map(d => d.cumulativeFlow / 10000);
        const bigBuys = flowData.map(d => d.bigBuyAmount / 10000);
        const bigSells = flowData.map(d => -d.bigSellAmount / 10000);
        
        // 标注超大单
        const markPoints = [];
        if (summary.superOrders) {
            summary.superOrders.forEach(order => {
                const index = flowData.findIndex(d => d.time === order.time);
                if (index >= 0) {
                    markPoints.push({
                        coord: [index, netFlows[index]],
                        value: (order.amount / 10000).toFixed(0) + '万',
                        symbol: order.direction === 'buy' ? 'arrow' : 'arrowDown',
                        symbolSize: 15,
                        itemStyle: {
                            color: order.direction === 'buy' ? '#f85149' : '#3fb950'
                        }
                    });
                }
            });
        }
        
        const option = {
            backgroundColor: 'transparent',
            tooltip: {
                trigger: 'axis',
                axisPointer: { type: 'cross' },
                backgroundColor: 'rgba(26, 26, 26, 0.95)',
                borderColor: '#30363d',
                textStyle: { color: '#c9d1d9' },
                formatter: (params) => {
                    let html = `<div style="padding: 8px;">`;
                    html += `<div style="margin-bottom: 8px; font-weight: bold;">${params[0].name}</div>`;
                    params.forEach(p => {
                        html += `<div>${p.marker} ${p.seriesName}: ${p.value}万</div>`;
                    });
                    html += `</div>`;
                    return html;
                }
            },
            legend: {
                data: ['净流入', '累计流入', '大单买入', '大单卖出'],
                textStyle: { color: '#c9d1d9' },
                top: 0
            },
            grid: {
                left: '10%',
                right: '5%',
                top: '15%',
                bottom: '15%'
            },
            xAxis: {
                type: 'category',
                data: times,
                axisLine: { lineStyle: { color: '#30363d' } },
                axisLabel: {
                    color: '#8b949e',
                    interval: Math.floor(times.length / 10)
                }
            },
            yAxis: [
                {
                    type: 'value',
                    name: '资金流(万)',
                    nameTextStyle: { color: '#8b949e' },
                    axisLine: { lineStyle: { color: '#30363d' } },
                    axisLabel: { color: '#8b949e' },
                    splitLine: { lineStyle: { color: '#30363d' } }
                },
                {
                    type: 'value',
                    name: '累计(万)',
                    nameTextStyle: { color: '#8b949e' },
                    axisLine: { lineStyle: { color: '#30363d' } },
                    axisLabel: { color: '#8b949e' },
                    splitLine: { show: false }
                }
            ],
            series: [
                {
                    name: '净流入',
                    type: 'bar',
                    data: netFlows,
                    itemStyle: {
                        color: (params) => params.value >= 0 ? '#f85149' : '#3fb950'
                    },
                    markPoint: {
                        data: markPoints
                    }
                },
                {
                    name: '累计流入',
                    type: 'line',
                    data: cumulativeFlows,
                    yAxisIndex: 1,
                    smooth: true,
                    lineStyle: { width: 2, color: '#d29922' },
                    areaStyle: {
                        color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
                            { offset: 0, color: 'rgba(210, 153, 34, 0.3)' },
                            { offset: 1, color: 'rgba(210, 153, 34, 0.05)' }
                        ])
                    },
                    showSymbol: false
                },
                {
                    name: '大单买入',
                    type: 'bar',
                    stack: 'big',
                    data: bigBuys,
                    itemStyle: { color: 'rgba(248, 81, 73, 0.6)' },
                    barWidth: 4
                },
                {
                    name: '大单卖出',
                    type: 'bar',
                    stack: 'big',
                    data: bigSells,
                    itemStyle: { color: 'rgba(63, 185, 80, 0.6)' },
                    barWidth: 4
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
ComponentRegistry.register('MoneyFlow', MoneyFlow);

