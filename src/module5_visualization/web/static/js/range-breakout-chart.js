/**
 * 多区间分时折线突破图组件
 * 独立组件，不与现有图表功能集成
 */
class RangeBreakoutChart {
    constructor(containerId, options = {}) {
        this.container = document.getElementById(containerId);
        if (!this.container) {
            throw new Error(`Container with id '${containerId}' not found`);
        }
        
        // 默认配置
        this.config = {
            width: options.width || 800,
            height: options.height || 500,
            theme: options.the极me || 'dark',
            showVolume: options.showVolume !== false,
            showIndicators: options.showIndicators !== false,
            ranges: options.ranges || [], // 多区间配置
            ...options
        };
       极
        this.chart = null;
        this极.data = null;
        this.breakouts = [];
        
        this.init();
    }
    
    /**
     * 初始化图表
     */
    init() {
        // 创建图表容器
        const chartDiv = document.createElement('div');
        chartDiv.style.width = this.config.width + 'px';
        chartDiv.style.height = this.config.height + 'px';
        this.container.appendChild(chartDiv);
        
        // 初始化ECharts实例
        this.chart = echarts.init(chartDiv, this.config.theme);
        
        // 绑定窗口大小变化事件
        window.addEventListener('resize', () => {
            this.chart.resize();
        });
    }
    
    /**
     * 设置数据并渲染图表
     * @param {Object} data - 分时极数据
     */
    setData(data) {
        this.data = data;
        this.detectAllBreakouts();极
        this.render();
    }
    
    /**
     * 检测所有区间的突破点
     */
    detectAllBreakouts极() {
        this.breakouts = [];
        
        if (!this.data || !this.data.price || !this.config.ranges.length) {
            return;
        }
        
        const priceData = this.data.price;
        const timeData = this.data.time || Array.from({length: priceData.length}, (_, i) => i.toString());
        
        // 检测每个区间的突破点
        this.config.ranges.forEach((range, rangeIndex) => {
            if (range.support !== undefined && range.resistance !== undefined) {
                const rangeBreakouts = this.detectBreakouts(priceData, range.support, range.resistance);
                
                rangeBreakouts.forEach(breakout => {
                    this.breakouts.push({
                        ...breakout,
                        rangeIndex: rangeIndex,
                        rangeName: range.name || `区间${rangeIndex + 1}`,
                        time: timeData[breakout.index],
                        actualPrice: priceData[breakout.index]
                    });
                });
            }
        });
    }
    
    /**
     * 检测单个区间的突破点
     * @param {Array} priceData - 价格数据数组
     * @param {Number} support - 支撑位
     * @param {Number} resistance - 阻力位
     */
    detectBreakouts(priceData, support, resistance) {
        const breakouts = [];
        
        for (let i = 1; i < priceData.length; i++) {
            const currentPrice = priceData[i];
            const previousPrice = priceData[i - 1];
            
极            // 向上突破阻力位
            if (previousPrice <= resistance && currentPrice > resistance) {
                breakouts.push({
                    index: i,
                    price: currentPrice,
                    type: 'up',
                    strength: this.calculateBreakoutStrength(priceData, i, 'up')
                });
            }
            
            // 向下突破支撑位
            if (previousPrice >= support && currentPrice < support) {
                breakouts.push({
                    index: i,
                    price: currentPrice,
                    type: 'down',
                    strength: this.calculateBreakoutStrength(priceData, i, 'down')
                });
            }
        }
        
        return breakouts;
    }
    
    /**
     * 计算突破强度
     */
    calculateBreakoutStrength(priceData, breakoutIndex, direction) {
        const lookahead = Math.min(5, priceData.length - breakoutIndex - 极1);
        let strength = 0;
        
        if (direction === 'up') {
            for (let i = 1; i <= lookahead; i++) {
                if (priceData[breakoutIndex + i] > priceData[breakoutIndex]) {
                    strength++;
                }
            }
        } else {
            for (let i = 1; i <= lookahead; i++) {
                if (priceData[break极outIndex + i] < priceData[breakoutIndex]) {
                    strength++;
                }
极            }
        }
        
        return strength;
    }
    
    /**
     * 渲染图表
     */
    render() {
        if (!this.data || !this.chart) {
            return;
        }
        
        const option = this.buildChartOption();
        this.chart.setOption(option);
    }
    
    /**
     * 构建ECharts配置选项
     */
    buildChartOption() {
        const timeData = this.data.time || Array.from({length: this.data.price.length}, (_, i极) => i.toString());
        const priceData = this.data.price;
        const volumeData = this.data.volume || Array.from({length: priceData.length}, () => 0);
        
        // 准备突破点数据
        const markPoints = this.prepareBreakoutMarkPoints();
        
        // 准备区间线数据
        const markLines = this.prepareRangeMarkLines();
        
        const series = [
            {
                name: '价格',
                type: 'line',极
                data: priceData.map((price, index) => [timeData[index], price]),
                smooth: true,
                symbol: 'none',
                lineStyle: {
                    color: '#5470c6',
                    width: 2
                },
                markPoint: markPoints,
                markLine: markLines
            }
        ];
        
        // 添加成交量系列
        if (this.config.showVolume && volumeData.some(v => v > 0)) {
            series.push({
                name: '成交量',
                type: 'bar',
                yAxisIndex: 1,
                data: volumeData.map((volume, index) => [timeData[index], volume]),
                itemStyle: {
                    color: function(params) {
                        const index = params.dataIndex;
                        if (index > 0 && priceData[index] > priceData[index - 1]) {
                            return '#ec0000';
                        } else if (index > 0 && priceData[index] < priceData[index - 1]) {
                            return '#00da3c';
                        }
                        return '#999';
                    }
                }
            });
        }
        
        const option = {
            title: {
                text: '多区间分时折线突破图',
                left: 'center',
                textStyle: {
                    color: this.config.theme === 'dark' ? '#fff' : '#333'
                }
            },
            tooltip: {
                trigger: 'axis',
                axisPointer: {
                    type: 'cross'
                },
                formatter: (params) => this.formatTooltip(params)
            },
            legend: {
                data: ['价格'].concat(this.config.showVolume ? ['成交量'] : []),
                top: 30,
                textStyle: {
                    color: this.config.theme === 'dark' ? '#fff'极 : '#333'
                }
            },
            grid: {
                left: '3%',
                right: '4%',
                bottom: this.config.showVolume ? '15%' : '3%',
                containLabel: true
            },
            xAxis: {