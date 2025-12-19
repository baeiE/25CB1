/**
 * K线图组件
 * 显示K线、均线、成交量等
 */

class KLineChart extends BaseComponent {
    constructor(id, options = {}) {
        super(id, options);
        this.rawData = [];
        this.indicators = options.indicators || ['MA5', 'MA10', 'MA20'];
        this.selectedFactors = [];  // 选中的因子列表
        this.factorData = {};  // 因子数据缓存
        this.displayMode = 'overlay';  // 显示模式：overlay/separate/tooltip
        this.valueMode = 'raw';
        this.lastHoverIndex = -1;
        this.handleMouseover = null;
        this.handleGlobalOut = null;
        this.signalMarkers = [];  // 信号标记
    }
    
    init() {
        const success = super.init();
        if (!success) return false;
        
        // 监听因子相关事件
        this.bindFactorEvents();
        
        return true;
    }
    
    bindFactorEvents() {
        // 监听因子选择变化
        $(document).on('factors:changed', (e, factors, displayMode, valueMode) => {
            this.onFactorsChanged(factors, displayMode, valueMode);
        });
        
        // 监听显示模式变化
        $(document).on('factors:display-mode-changed', (e, displayMode) => {
            this.displayMode = displayMode;
            this.refreshChart();
        });
        
        // 监听数值模式切换
        $(document).on('valueMode:changed', (e, valueMode) => {
            this.valueMode = valueMode || 'raw';
            if (this.selectedFactors.length > 0) {
                this.refreshData();
            }
        });
        
        // 监听信号生成
        $(document).on('signals:generated', (e, signals) => {
            this.addSignalMarkers(signals);
        });
        
        // 监听回测交易数据加载事件
        $(document).on('backtest:trades-loaded', (e, tradesData) => {
            this.loadBacktestTrades(tradesData);
        });
        
        // 绑定标的变化事件，重新加载回测交易数据
        $(document).on('symbol:changed', () => {
            if (window.backtestTrades) {
                this.loadBacktestTrades(window.backtestTrades);
            }
        });
    }

    render() {
        if (!this.container) return;
        
        this.container.innerHTML = `
            <div class="kline-chart-container">
                <div id="${this.id}-chart" class="kline-chart"></div>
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
        const interval = this.getCurrentInterval();
        const valueMode = this.valueMode || window.currentValueMode || 'raw';
        const normalizeConfig = this.getNormalizeConfig(valueMode);
        
        if (!symbol || !date) {
            console.warn('标的或日期未选择');
            return null;
        }
        
        try {
            // 构建时间范围
            const endTime = new Date(date + ' 15:00:00');
            const startTime = new Date(date + ' 09:30:00');
            
            const params = {
                symbol: symbol,
                interval: interval,
                start: startTime.toISOString(),
                end: endTime.toISOString(),
                value_mode: valueMode
            };
            
            // 如果选择了因子，添加到请求（新增）
            if (this.selectedFactors && this.selectedFactors.length > 0) {
                const factorNames = this.selectedFactors.map(f => f.name);
                params.factors = factorNames.join(',');
                if (normalizeConfig.normalize) {
                    params.normalize = 'true';
                    params.normalize_method = normalizeConfig.method;
                }
                console.log(`加载因子数据: ${params.factors}, valueMode=${valueMode}`);
            }
            
            const response = await $.get('/api/klines', params);
            
            if (response.success) {
                return response.data;
            } else {
                throw new Error(response.message || '加载K线数据失败');
            }
        } catch (error) {
            console.error('加载K线数据失败:', error);
            throw error;
        }
    }

    update(data) {
        if (!data || !data.klines) {
            console.warn('[KLineChart] 无效的K线数据');
            return;
        }
        
        this.rawData = data.klines;
        console.log(`[KLineChart] 更新数据: ${this.rawData.length} 条K线`);
        
        // 检查第一条K线是否包含因子数据
        if (this.rawData.length > 0 && this.selectedFactors && this.selectedFactors.length > 0) {
            const sampleKline = this.rawData[0];
            console.log('[KLineChart] 样本K线数据:', {
                time: sampleKline.time,
                hasFactorsMeta: !!sampleKline.factors_meta,
                factorsMeta: sampleKline.factors_meta,
                selectedFactors: this.selectedFactors.map(f => f.name),
                factorValues: this.selectedFactors.map(f => ({
                    name: f.name,
                    value: sampleKline[f.name],
                    imputed: sampleKline[`${f.name}_imputed`]
                }))
            });
        }
        
        this.updateChart(this.rawData);
    }

    updateChart(klines) {
        if (!this.chart) return;
        
        // 准备数据
        const dates = klines.map(k => k.time);
        const values = klines.map(k => [k.open, k.close, k.low, k.high]);
        const volumes = klines.map(k => k.volume);
        
        // 计算均线
        const ma5 = this.calculateMA(klines, 5);
        const ma10 = this.calculateMA(klines, 10);
        const ma20 = this.calculateMA(klines, 20);
        
        // 配置图表
        const option = {
            backgroundColor: 'transparent',
            animation: true,
            legend: {
                data: ['K线', 'MA5', 'MA10', 'MA20', '成交量'],
                textStyle: {
                    color: '#c9d1d9'
                },
                top: 10
            },
            tooltip: {
                trigger: 'axis',
                axisPointer: {
                    type: 'cross'
                },
                backgroundColor: 'rgba(26, 26, 26, 0.95)',
                borderColor: '#30363d',
                textStyle: {
                    color: '#c9d1d9'
                },
                formatter: (params) => {
                    return this.formatTooltip(params);
                }
            },
            axisPointer: {
                link: [{ xAxisIndex: 'all' }]
            },
            grid: [
                {
                    left: '10%',
                    right: '5%',
                    top: '15%',
                    height: '50%'
                },
                {
                    left: '10%',
                    right: '5%',
                    top: '70%',
                    height: '15%'
                }
            ],
            xAxis: [
                {
                    type: 'category',
                    data: dates,
                    boundaryGap: true,
                    axisLine: { lineStyle: { color: '#30363d' } },
                    axisLabel: {
                        color: '#8b949e',
                        formatter: (value) => {
                            const time = new Date(value);
                            return time.toLocaleTimeString('zh-CN', { 
                                hour: '2-digit', 
                                minute: '2-digit' 
                            });
                        }
                    },
                    splitLine: { show: false },
                    gridIndex: 0
                },
                {
                    type: 'category',
                    data: dates,
                    boundaryGap: true,
                    axisLine: { lineStyle: { color: '#30363d' } },
                    axisLabel: { show: false },
                    splitLine: { show: false },
                    gridIndex: 1
                }
            ],
            yAxis: [
                {
                    scale: true,
                    splitLine: {
                        lineStyle: { color: '#30363d' }
                    },
                    axisLine: { lineStyle: { color: '#30363d' } },
                    axisLabel: { color: '#8b949e' },
                    gridIndex: 0
                },
                {
                    scale: true,
                    splitLine: { show: false },
                    axisLine: { lineStyle: { color: '#30363d' } },
                    axisLabel: { color: '#8b949e' },
                    gridIndex: 1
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
                    bottom: '5%',
                    start: 0,
                    end: 100,
                    borderColor: '#30363d',
                    fillerColor: 'rgba(88, 166, 255, 0.2)',
                    handleStyle: {
                        color: '#58a6ff'
                    },
                    textStyle: {
                        color: '#8b949e'
                    }
                }
            ],
            series: [
                {
                    name: 'K线',
                    type: 'candlestick',
                    data: values,
                    itemStyle: {
                        color: '#f85149',
                        color0: '#3fb950',
                        borderColor: '#f85149',
                        borderColor0: '#3fb950'
                    },
                    xAxisIndex: 0,
                    yAxisIndex: 0
                },
                {
                    name: 'MA5',
                    type: 'line',
                    data: ma5,
                    smooth: true,
                    lineStyle: { width: 1, color: '#ffeb3b' },
                    showSymbol: false,
                    xAxisIndex: 0,
                    yAxisIndex: 0
                },
                {
                    name: 'MA10',
                    type: 'line',
                    data: ma10,
                    smooth: true,
                    lineStyle: { width: 1, color: '#00bcd4' },
                    showSymbol: false,
                    xAxisIndex: 0,
                    yAxisIndex: 0
                },
                {
                    name: 'MA20',
                    type: 'line',
                    data: ma20,
                    smooth: true,
                    lineStyle: { width: 1, color: '#ff4081' },
                    showSymbol: false,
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
                            return klines[dataIndex].close >= klines[dataIndex].open
                                ? '#f85149'
                                : '#3fb950';
                        }
                    },
                    xAxisIndex: 1,
                    yAxisIndex: 1
                }
            ]
        };
        
        this.chart.setOption(option);
        
        // 绑定事件
        this.bindChartEvents();
        this.emitHoverEvent(null, { force: true });
        
        // 渲染因子（如果有选中的因子）（新增）
        if (this.selectedFactors && this.selectedFactors.length > 0) {
            this.renderFactors();
        }
        
        // 如果有回测交易数据，加载并显示
        if (window.backtestTrades) {
            setTimeout(() => {
                this.loadBacktestTrades(window.backtestTrades);
            }, 500);
        }
        
        // 触发K线数据加载完成事件
        $(document).trigger('kline:data-loaded');
    }

    calculateMA(data, period) {
        const result = [];
        for (let i = 0; i < data.length; i++) {
            if (i < period - 1) {
                result.push('-');
            } else {
                let sum = 0;
                for (let j = 0; j < period; j++) {
                    sum += data[i - j].close;
                }
                result.push((sum / period).toFixed(2));
            }
        }
        return result;
    }

    formatTooltip(params) {
        if (!params || params.length === 0) return '';
        
        const dataIndex = params[0].dataIndex;
        if (!this.rawData[dataIndex]) return '';
        
        const kline = this.rawData[dataIndex];
        this.emitHoverEvent(dataIndex);
        
        console.log('[Tooltip] 格式化tooltip:', {
            dataIndex: dataIndex,
            time: kline.time,
            selectedFactorsCount: this.selectedFactors?.length || 0,
            selectedFactors: this.selectedFactors?.map(f => f.name) || [],
            klineKeys: Object.keys(kline).filter(k => k.startsWith('factor') || k.includes('Factor') || k === 'factors_meta')
        });
        
        let html = `<div style="padding: 8px;">`;
        html += `<div style="margin-bottom: 8px; font-weight: bold;">${kline.time}</div>`;
        html += `<div style="display: grid; grid-template-columns: auto auto; gap: 8px;">`;
        html += `<span>开盘:</span><span style="color: #58a6ff;">${kline.open}</span>`;
        html += `<span>最高:</span><span style="color: #f85149;">${kline.high}</span>`;
        html += `<span>最低:</span><span style="color: #3fb950;">${kline.low}</span>`;
        html += `<span>收盘:</span><span style="color: #ffeb3b;">${kline.close}</span>`;
        html += `<span>成交量:</span><span>${kline.volume}</span>`;
        
        // 显示均线值
        params.forEach(param => {
            if (param.seriesName.startsWith('MA')) {
                html += `<span>${param.seriesName}:</span><span style="color: ${param.color};">${param.value}</span>`;
            }
        });
        
        // 显示因子值（如果有选中的因子，即使值为空也显示）
        if (this.selectedFactors && this.selectedFactors.length > 0) {
            html += `</div>`; // 关闭前面的grid
            html += `<div style="margin-top: 8px; padding-top: 8px; border-top: 1px solid #30363d;">`;
            html += `<div style="font-weight: bold; margin-bottom: 4px; color: #58a6ff;">因子值:</div>`;
            html += `<div style="display: grid; grid-template-columns: auto auto; gap: 8px;">`;
            
            this.selectedFactors.forEach(factor => {
                const meta = this.getFactorMeta(kline, factor.name);
                const unit = factor.unit || '';
                const displayValue = this.formatFactorValue(meta.value);
                const imputedBadge = meta.imputed ? '<span style="font-size: 0.75rem; color: #ffb347; margin-left: 4px;">[补]</span>' : '';
                const factorColor = factor.color || '#58a6ff';
                
                console.log(`[Tooltip] 因子 ${factor.name}:`, {
                    value: meta.value,
                    displayValue: displayValue,
                    imputed: meta.imputed,
                    klineHasFactor: kline[factor.name] !== undefined,
                    klineFactorValue: kline[factor.name],
                    factorsMeta: kline.factors_meta?.[factor.name],
                    allKlineKeys: Object.keys(kline)
                });
                
                html += `<span style="color: #8b949e;">${factor.display_name || factor.name}:</span>`;
                html += `<span style="color: ${factorColor};">${displayValue}${unit}${imputedBadge}</span>`;
            });
            
            html += `</div></div>`;
        } else {
            html += `</div>`; // 如果没有因子，也要关闭grid
        }
        
        html += `</div></div>`;
        return html;
    }

    bindChartEvents() {
        if (!this.chart) return;
        
        if (this.handleMouseover) {
            this.chart.off('mouseover', this.handleMouseover);
        }
        
        this.handleMouseover = (params) => {
            if (params.componentType === 'series' && params.seriesName === 'K线') {
                const dataIndex = params.dataIndex;
                if (this.rawData[dataIndex]) {
                    $(document).trigger('chart:hover', [this.rawData[dataIndex]]);
                    this.emitHoverEvent(dataIndex);
                }
            }
        };
        
        this.chart.on('mouseover', this.handleMouseover);
        
        const zr = this.chart.getZr ? this.chart.getZr() : null;
        if (zr) {
            if (this.handleGlobalOut) {
                zr.off('globalout', this.handleGlobalOut);
            }
            this.handleGlobalOut = () => {
                this.emitHoverEvent(null);
            };
            zr.on('globalout', this.handleGlobalOut);
        }
    }

    onResize() {
        if (this.chart) {
            this.chart.resize();
        }
    }
    
    // ========== 因子相关方法（新增） ==========
    
    /**
     * 因子选择变化时的回调
     */
    onFactorsChanged(factors, displayMode, valueMode) {
        console.log('[KLineChart] 因子选择变化:', factors?.length, '个因子', '显示模式:', displayMode, '数值模式:', valueMode);
        console.log('[KLineChart] 选中的因子:', factors);
        
        this.selectedFactors = factors || [];
        this.displayMode = displayMode || 'overlay';
        this.valueMode = valueMode || 'raw';
        
        // 重新加载数据
        this.refreshData();
    }
    
    /**
     * 刷新图表（重新加载数据并渲染）
     */
    async refreshData() {
        try {
            const data = await this.loadData();
            if (data) {
                this.update(data);
            }
        } catch (error) {
            console.error('刷新数据失败:', error);
        }
    }
    
    /**
     * 刷新图表（不重新加载数据，只更新渲染）
     */
    refreshChart() {
        if (this.rawData && this.rawData.length > 0) {
            this.updateChart(this.rawData);
        }
    }
    
    getNormalizeConfig(valueMode) {
        switch (valueMode) {
            case 'normalized':
                return { normalize: true, method: 'minmax' };
            case 'normalized-zscore':
                return { normalize: true, method: 'zscore' };
            case 'normalized-sigmoid':
                return { normalize: true, method: 'sigmoid' };
            default:
                return { normalize: false, method: 'minmax' };
        }
    }
    
    /**
     * 添加因子曲线到主图（叠加模式）
     */
    addFactorToMainChart(factorName, factorConfig) {
        if (!this.chart || !this.rawData) return;
        
        // 准备因子数据（从K线数据中提取）
        const dates = this.rawData.map(k => k.time);
        const values = this.rawData.map(k => {
            return k[factorName] !== undefined ? k[factorName] : null;
        });
        
        // 检查是否有有效数据
        const hasData = values.some(v => v !== null && v !== undefined);
        if (!hasData) {
            console.warn(`因子 ${factorName} 无数据`);
            return;
        }
        
        // 获取当前配置
        const option = this.chart.getOption();
        
        // 确保有第二个Y轴（右侧）
        if (!option.yAxis || option.yAxis.length < 2) {
            option.yAxis = option.yAxis || [];
            option.yAxis.push({
                type: 'value',
                name: '因子值',
                position: 'right',
                scale: true,
                splitLine: { show: false },
                axisLine: { lineStyle: { color: '#30363d' } },
                axisLabel: { color: '#8b949e' },
                gridIndex: 0
            });
        }
        
        // 添加因子series
        option.series.push({
            name: factorConfig.display_name || factorName,
            type: 'line',
            data: values,
            smooth: true,
            lineStyle: {
                width: 2,
                color: factorConfig.color || '#ff6b6b'
            },
            yAxisIndex: 1,  // 使用右侧Y轴
            xAxisIndex: 0,
            showSymbol: false,
            emphasis: {
                focus: 'series'
            }
        });
        
        // 更新图例
        if (!option.legend[0].data.includes(factorConfig.display_name || factorName)) {
            option.legend[0].data.push(factorConfig.display_name || factorName);
        }
        
        // 更新图表
        this.chart.setOption(option, {notMerge: false});
        
        console.log(`✓ 因子 ${factorName} 已添加到主图`);
    }

    emitHoverEvent(dataIndex, options = {}) {
        if (!this.selectedFactors || this.selectedFactors.length === 0) {
            if (options.force) {
                $(document).trigger('factors:hover-update', [null]);
            }
            this.lastHoverIndex = -1;
            return;
        }
        
        if (dataIndex === null || dataIndex === undefined || dataIndex < 0 || !this.rawData[dataIndex]) {
            if (this.lastHoverIndex !== -1 || options.force) {
                $(document).trigger('factors:hover-update', [null]);
            }
            this.lastHoverIndex = -1;
            return;
        }
        
        if (!options.force && this.lastHoverIndex === dataIndex) {
            return;
        }
        
        this.lastHoverIndex = dataIndex;
        const kline = this.rawData[dataIndex];
        if (!kline) return;
        
        const payload = {
            time: kline.time,
            factors: this.selectedFactors.map(factor => {
                const meta = this.getFactorMeta(kline, factor.name);
                console.log(`[KLineChart] 因子 ${factor.name}:`, {
                    klineHasFactor: kline[factor.name] !== undefined,
                    factorsMeta: kline.factors_meta?.[factor.name],
                    meta: meta
                });
                return {
                    name: factor.name,
                    displayName: factor.display_name || factor.name,
                    color: factor.color || '#58a6ff',
                    unit: factor.unit || '',
                    value: meta.value,
                    imputed: meta.imputed
                };
            })
        };
        
        console.log('[KLineChart] 触发悬停事件:', payload);
        $(document).trigger('factors:hover-update', [payload]);
    }
    
    getFactorMeta(kline, factorName) {
        if (!kline) {
            return { value: null, imputed: false };
        }
        
        // 优先从 factors_meta 获取
        const metaObj = kline.factors_meta && kline.factors_meta[factorName];
        let value = null;
        let imputed = false;
        
        if (metaObj && metaObj.value !== undefined && metaObj.value !== null) {
            value = metaObj.value;
            imputed = !!metaObj.imputed;
        } else if (kline[factorName] !== undefined && kline[factorName] !== null) {
            // 如果没有 factors_meta，直接从K线数据获取
            value = kline[factorName];
            imputed = !!kline[`${factorName}_imputed`];
        }
        
        // 确保 value 是数字或 null
        if (value !== null && (isNaN(value) || value === '')) {
            value = null;
        }
        
        return { value, imputed };
    }
    
    formatFactorValue(value) {
        if (value === null || value === undefined || Number.isNaN(value)) {
            return '--';
        }
        if (typeof value === 'number') {
            const absVal = Math.abs(value);
            if (absVal >= 1000) return value.toFixed(2);
            if (absVal >= 1) return value.toFixed(3);
            return value.toFixed(4);
        }
        return value;
    }
    
    /**
     * 添加信号标记
     */
    addSignalMarkers(signals) {
        if (!this.chart || !signals || signals.length === 0) return;
        
        const option = this.chart.getOption();
        const dates = this.rawData.map(k => k.time);
        
        // 准备买入信号标记
        const buyMarkers = [];
        const sellMarkers = [];
        
        signals.forEach(signal => {
            const signalTime = signal.time;
            // 尝试多种时间匹配方式
            let idx = -1;
            
            // 方式1: 精确匹配时间字符串
            idx = dates.findIndex(t => t === signalTime);
            
            // 方式2: 时间戳匹配（允许1分钟误差）
            if (idx < 0) {
                const signalTimestamp = new Date(signalTime).getTime();
                idx = dates.findIndex(t => {
                    const tTimestamp = new Date(t).getTime();
                    return Math.abs(tTimestamp - signalTimestamp) < 60000; // 1分钟内
                });
            }
            
            // 方式3: 找到最接近的时间点
            if (idx < 0 && dates.length > 0) {
                const signalTimestamp = new Date(signalTime).getTime();
                let minDiff = Infinity;
                dates.forEach((t, i) => {
                    const diff = Math.abs(new Date(t).getTime() - signalTimestamp);
                    if (diff < minDiff) {
                        minDiff = diff;
                        idx = i;
                    }
                });
                // 如果时间差超过5分钟，不显示
                if (minDiff > 300000) {
                    idx = -1;
                }
            }
            
            if (idx >= 0 && idx < this.rawData.length) {
                const kline = this.rawData[idx];
                
                if (signal.action === 'buy' || signal.action === 'BUY') {
                    buyMarkers.push({
                        coord: [dates[idx], kline.low * 0.998],
                        value: '买',
                        symbol: 'arrow',
                        symbolSize: 20,
                        symbolRotate: 0,
                        itemStyle: { color: '#3fb950' },
                        label: {
                            show: true,
                            position: 'bottom',
                            color: '#3fb950',
                            fontSize: 12,
                            fontWeight: 'bold',
                            formatter: function(params) {
                                const pnl = signal.pnl || 0;
                                const score = signal.score || 0;
                                return `买\n${pnl > 0 ? '+' : ''}${pnl.toFixed(0)}\n${score.toFixed(0)}分`;
                            }
                        }
                    });
                } else if (signal.action === 'sell' || signal.action === 'SELL') {
                    sellMarkers.push({
                        coord: [dates[idx], kline.high * 1.002],
                        value: '卖',
                        symbol: 'arrow',
                        symbolSize: 20,
                        symbolRotate: 180,
                        itemStyle: { color: '#f85149' },
                        label: {
                            show: true,
                            position: 'top',
                            color: '#f85149',
                            fontSize: 12,
                            fontWeight: 'bold',
                            formatter: function(params) {
                                const pnl = signal.pnl || 0;
                                const pnlPct = signal.pnl_pct || 0;
                                return `卖\n${pnl > 0 ? '+' : ''}${pnl.toFixed(0)}\n${(pnlPct * 100).toFixed(2)}%`;
                            }
                        }
                    });
                }
            }
        });
        
        // 添加到K线series
        if (option.series && option.series[0]) {
            option.series[0].markPoint = {
                data: [...buyMarkers, ...sellMarkers],
                symbol: 'arrow',
                symbolSize: 15
            };
            
            this.chart.setOption(option);
            
            console.log(`✓ 已添加 ${buyMarkers.length} 个买入信号, ${sellMarkers.length} 个卖出信号`);
        }
        
        this.signalMarkers = signals;
    }
    
    /**
     * 加载回测交易数据并显示
     */
    loadBacktestTrades(tradesData) {
        if (!tradesData || !this.chart) return;
        
        const symbol = this.getCurrentSymbol();
        if (!symbol || !tradesData[symbol]) return;
        
        const trades = tradesData[symbol];
        if (trades.length === 0) return;
        
        console.log(`加载回测交易数据: ${symbol}, ${trades.length}笔交易`);
        
        // 转换为信号格式
        const signals = trades.map(trade => ({
            action: trade.action,
            time: trade.time,
            price: trade.price,
            pnl: trade.pnl,
            pnl_pct: trade.pnl_pct,
            score: trade.score
        }));
        
        // 等待K线数据加载完成后再添加标记
        if (this.rawData && this.rawData.length > 0) {
            this.addSignalMarkers(signals);
        } else {
            // 如果K线数据还没加载，等待数据更新事件
            const self = this;
            $(document).one('kline:data-loaded', () => {
                setTimeout(() => {
                    self.addSignalMarkers(signals);
                }, 500);
            });
        }
    }
    
    /**
     * 清除信号标记
     */
    clearSignalMarkers() {
        if (!this.chart) return;
        
        const option = this.chart.getOption();
        if (option.series && option.series[0]) {
            option.series[0].markPoint = { data: [] };
            this.chart.setOption(option);
        }
        
        this.signalMarkers = [];
        console.log('已清除信号标记');
    }
    
    /**
     * 渲染所有选中的因子
     */
    renderFactors() {
        if (!this.selectedFactors || this.selectedFactors.length === 0) return;
        
        console.log(`开始渲染 ${this.selectedFactors.length} 个因子`);
        
        this.selectedFactors.forEach(factor => {
            if (this.displayMode === 'overlay') {
                // 叠加模式：添加到主图
                this.addFactorToMainChart(factor.name, factor);
            } else if (this.displayMode === 'separate') {
                // 独立模式：每个因子一个副图
                // 暂时使用叠加模式，副图功能较复杂
                this.addFactorToMainChart(factor.name, factor);
            }
            // tooltip模式不需要渲染曲线，只在tooltip中显示
        });
    }
    
    /**
     * 清除所有因子
     */
    clearAllFactors() {
        if (!this.chart) return;
        
        // 重新绘制基础图表（不含因子）
        this.selectedFactors = [];
        this.updateChart(this.rawData);
        
        console.log('已清除所有因子');
    }
}

// 注册组件
ComponentRegistry.register('KLineChart', KLineChart);


