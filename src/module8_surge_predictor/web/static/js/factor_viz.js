// factor_viz.js - 因子可视化组件

/**
 * 18个核心因子的配置
 */
const FACTOR_CONFIG = {
    // 价格动能
    'InstantReturn': { name: '瞬时涨幅', max: 3, category: '价格动能' },
    'Acceleration': { name: '加速度', max: 3, category: '价格动能' },
    'PriceBreakout': { name: '突破强度', max: 3, category: '价格动能' },
    
    // 量能特征
    'BigOrderInflow': { name: '大单流入率', max: 3, category: '量能特征' },
    'VolumeConcentration': { name: '量能聚集度', max: 3, category: '量能特征' },
    'VPDivergence': { name: '量价背离度', max: 3, category: '量能特征' },
    
    // 订单流
    'OrderEatingSpeed': { name: '吃单速度', max: 3, category: '订单流' },
    'OrderWallStability': { name: '挂单墙稳定性', max: 3, category: '订单流' },
    'BigOrderWithdraw': { name: '大单撤离率', max: 3, category: '订单流' },
    
    // 市场情绪
    'FollowStrength': { name: '跟风盘强度', max: 3, category: '市场情绪' },
    'ChaseRisk': { name: '追涨风险值', max: 3, category: '市场情绪' },
    
    // 特殊指标
    'PulseIntensity': { name: '脉冲强度', max: 3, category: '拉升专用' },
    'ExhaustionCounter': { name: '衰竭计数器', max: 3, category: '拉升专用' },
    'VWAP': { name: 'VWAP', max: 3, category: '拉升专用' },
    'BigOrderRatio': { name: '大单占比', max: 3, category: '拉升专用' },
    'VolumeImpulse': { name: '量能脉冲', max: 3, category: '拉升专用' },
    'RSI14': { name: 'RSI14', max: 100, category: '技术指标' },
    'Momentum': { name: '动量', max: 3, category: '复合因子' }
};

/**
 * 渲染因子雷达图
 * @param {string} containerId - 容器ID
 * @param {object} factors - 因子数据 {factor_name: value}
 * @param {string} title - 图表标题
 */
function renderFactorRadar(containerId, factors, title = '因子分析') {
    const container = document.getElementById(containerId);
    if (!container) {
        console.error(`容器 ${containerId} 不存在`);
        return;
    }
    
    const chart = echarts.init(container);
    
    // 准备雷达图指标
    const indicator = [];
    const values = [];
    
    Object.keys(FACTOR_CONFIG).forEach(factorName => {
        const config = FACTOR_CONFIG[factorName];
        const value = factors[factorName] || 0;
        
        indicator.push({
            name: config.name,
            max: config.max
        });
        
        values.push(value);
    });
    
    const option = {
        title: {
            text: title,
            left: 'center'
        },
        tooltip: {
            trigger: 'item',
            formatter: function(params) {
                const factorNames = Object.keys(FACTOR_CONFIG);
                const lines = params.value.map((val, idx) => {
                    const factorName = factorNames[idx];
                    const config = FACTOR_CONFIG[factorName];
                    return `${config.name}: ${val.toFixed(3)}`;
                });
                return lines.join('<br/>');
            }
        },
        legend: {
            bottom: 10
        },
        radar: {
            indicator: indicator,
            name: {
                textStyle: {
                    fontSize: 10
                }
            },
            splitNumber: 4,
            axisLine: {
                lineStyle: {
                    color: '#ddd'
                }
            },
            splitLine: {
                lineStyle: {
                    color: '#ddd'
                }
            },
            splitArea: {
                areaStyle: {
                    color: ['rgba(255,255,255,0.1)', 'rgba(200,200,200,0.1)']
                }
            }
        },
        series: [{
            name: '因子值',
            type: 'radar',
            data: [{
                value: values,
                name: '当前值',
                areaStyle: {
                    color: 'rgba(0, 123, 255, 0.3)'
                },
                lineStyle: {
                    width: 2,
                    color: '#007bff'
                },
                itemStyle: {
                    color: '#007bff'
                }
            }]
        }]
    };
    
    chart.setOption(option);
    
    // 响应式调整
    window.addEventListener('resize', () => {
        chart.resize();
    });
    
    return chart;
}

/**
 * 渲染因子条形图（Top N重要因子）
 * @param {string} containerId - 容器ID
 * @param {object} topFactors - Top因子数据 {factor_name: weight}
 * @param {number} topN - 显示前N个
 */
function renderTopFactorsBar(containerId, topFactors, topN = 10) {
    const container = document.getElementById(containerId);
    if (!container) {
        console.error(`容器 ${containerId} 不存在`);
        return;
    }
    
    const chart = echarts.init(container);
    
    // 转换为数组并排序
    const factorArray = Object.entries(topFactors).map(([name, weight]) => ({
        name: FACTOR_CONFIG[name]?.name || name,
        weight: weight
    }));
    
    factorArray.sort((a, b) => Math.abs(b.weight) - Math.abs(a.weight));
    const topFactorArray = factorArray.slice(0, topN);
    
    const factorNames = topFactorArray.map(f => f.name);
    const weights = topFactorArray.map(f => f.weight);
    
    const option = {
        title: {
            text: `Top ${topN} 重要因子`,
            left: 'center'
        },
        tooltip: {
            trigger: 'axis',
            axisPointer: {
                type: 'shadow'
            },
            formatter: function(params) {
                return `${params[0].axisValue}<br/>权重: ${params[0].value.toFixed(4)}`;
            }
        },
        grid: {
            left: '15%',
            right: '10%',
            top: '15%',
            bottom: '10%'
        },
        xAxis: {
            type: 'value',
            name: '权重',
            axisLabel: {
                formatter: '{value}'
            }
        },
        yAxis: {
            type: 'category',
            data: factorNames,
            axisLabel: {
                interval: 0,
                fontSize: 10
            }
        },
        series: [{
            name: '权重',
            type: 'bar',
            data: weights,
            itemStyle: {
                color: function(params) {
                    return params.value > 0 ? '#28a745' : '#dc3545';
                }
            },
            label: {
                show: true,
                position: 'right',
                formatter: '{c}',
                fontSize: 10
            }
        }]
    };
    
    chart.setOption(option);
    
    window.addEventListener('resize', () => {
        chart.resize();
    });
    
    return chart;
}

/**
 * 渲染Attention热力图
 * @param {string} containerId - 容器ID
 * @param {array} attentionWeights - 注意力权重 [seq_len, num_factors]
 * @param {number} seqLength - 序列长度（秒）
 */
function renderAttentionHeatmap(containerId, attentionWeights, seqLength = 30) {
    const container = document.getElementById(containerId);
    if (!container) {
        console.error(`容器 ${containerId} 不存在`);
        return;
    }
    
    const chart = echarts.init(container);
    
    // 准备数据
    const factorNames = Object.keys(FACTOR_CONFIG).map(key => FACTOR_CONFIG[key].name);
    const timeSteps = Array.from({length: seqLength}, (_, i) => `-${seqLength - i}s`);
    
    // 转换为ECharts热力图数据格式 [[x, y, value], ...]
    const data = [];
    if (attentionWeights && Array.isArray(attentionWeights)) {
        attentionWeights.forEach((timeStep, t) => {
            if (Array.isArray(timeStep)) {
                timeStep.forEach((value, f) => {
                    data.push([t, f, value]);
                });
            }
        });
    }
    
    const option = {
        title: {
            text: 'Attention权重热力图',
            left: 'center'
        },
        tooltip: {
            position: 'top',
            formatter: function(params) {
                return `时间: ${timeSteps[params.value[0]]}<br/>
                        因子: ${factorNames[params.value[1]]}<br/>
                        权重: ${params.value[2].toFixed(4)}`;
            }
        },
        grid: {
            left: '15%',
            right: '10%',
            top: '15%',
            bottom: '15%'
        },
        xAxis: {
            type: 'category',
            data: timeSteps,
            name: '时间步',
            nameLocation: 'middle',
            nameGap: 25,
            splitArea: {
                show: true
            },
            axisLabel: {
                interval: 4,
                rotate: 45
            }
        },
        yAxis: {
            type: 'category',
            data: factorNames,
            name: '因子',
            splitArea: {
                show: true
            },
            axisLabel: {
                fontSize: 10
            }
        },
        visualMap: {
            min: 0,
            max: Math.max(...data.map(d => d[2]), 1),
            calculable: true,
            orient: 'horizontal',
            left: 'center',
            bottom: '0%',
            inRange: {
                color: ['#313695', '#4575b4', '#74add1', '#abd9e9', '#e0f3f8', 
                        '#ffffbf', '#fee090', '#fdae61', '#f46d43', '#d73027', '#a50026']
            }
        },
        series: [{
            name: 'Attention',
            type: 'heatmap',
            data: data,
            emphasis: {
                itemStyle: {
                    shadowBlur: 10,
                    shadowColor: 'rgba(0, 0, 0, 0.5)'
                }
            }
        }]
    };
    
    chart.setOption(option);
    
    window.addEventListener('resize', () => {
        chart.resize();
    });
    
    return chart;
}

/**
 * 渲染因子对比图（多个信号对比）
 * @param {string} containerId - 容器ID
 * @param {array} signalsData - 多个信号的因子数据 [{name, factors}, ...]
 */
function renderFactorComparison(containerId, signalsData) {
    const container = document.getElementById(containerId);
    if (!container) {
        console.error(`容器 ${containerId} 不存在`);
        return;
    }
    
    const chart = echarts.init(container);
    
    // 准备雷达图指标
    const indicator = [];
    Object.keys(FACTOR_CONFIG).forEach(factorName => {
        const config = FACTOR_CONFIG[factorName];
        indicator.push({
            name: config.name,
            max: config.max
        });
    });
    
    // 准备多个信号的数据
    const seriesData = signalsData.map((signal, index) => {
        const values = [];
        Object.keys(FACTOR_CONFIG).forEach(factorName => {
            values.push(signal.factors[factorName] || 0);
        });
        
        const colors = ['#007bff', '#28a745', '#dc3545', '#ffc107', '#17a2b8'];
        const color = colors[index % colors.length];
        
        return {
            value: values,
            name: signal.name,
            areaStyle: {
                color: color.replace(')', ', 0.2)').replace('rgb', 'rgba')
            },
            lineStyle: {
                width: 2,
                color: color
            },
            itemStyle: {
                color: color
            }
        };
    });
    
    const option = {
        title: {
            text: '信号对比分析',
            left: 'center'
        },
        tooltip: {
            trigger: 'item'
        },
        legend: {
            bottom: 10,
            data: signalsData.map(s => s.name)
        },
        radar: {
            indicator: indicator,
            name: {
                textStyle: {
                    fontSize: 10
                }
            },
            splitNumber: 4
        },
        series: [{
            type: 'radar',
            data: seriesData
        }]
    };
    
    chart.setOption(option);
    
    window.addEventListener('resize', () => {
        chart.resize();
    });
    
    return chart;
}

// 导出函数（如果使用ES模块）
if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
        renderFactorRadar,
        renderTopFactorsBar,
        renderAttentionHeatmap,
        renderFactorComparison,
        FACTOR_CONFIG
    };
}

