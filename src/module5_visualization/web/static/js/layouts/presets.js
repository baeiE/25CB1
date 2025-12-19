/**
 * 布局预设配置
 * 定义三种预设布局：实盘交易、深度分析、多标的监控
 */

const LayoutPresets = {
    /**
     * 实盘交易布局
     * 适合实时交易决策
     */
    trading: [
        {
            id: 'timeline-main',
            component: 'TimelineChart',
            x: 0, y: 0, w: 8, h: 8,
            title: '分时走势',
            icon: '📈'
        },
        {
            id: 'l2-analysis',
            component: 'L2Analysis',
            x: 8, y: 0, w: 4, h: 4,
            title: 'L2逐笔成交',
            icon: '💹'
        },
        {
            id: 'orderbook-depth',
            component: 'OrderbookDepth',
            x: 8, y: 4, w: 4, h: 4,
            title: '订单簿深度',
            icon: '📊'
        },
        {
            id: 'money-flow',
            component: 'MoneyFlow',
            x: 0, y: 8, w: 6, h: 4,
            title: '资金流向',
            icon: '💰'
        },
        {
            id: 'buysell-pressure',
            component: 'BuySellPressure',
            x: 6, y: 8, w: 6, h: 4,
            title: '买卖力度',
            icon: '⚖️'
        }
    ],

    /**
     * 深度分析布局
     * 适合详细的技术分析和研究
     */
    analysis: [
        {
            id: 'kline-main',
            component: 'KLineChart',
            x: 0, y: 0, w: 6, h: 6,
            title: 'K线图',
            icon: '📈'
        },
        {
            id: 'technical-indicators',
            component: 'TechnicalIndicators',
            x: 6, y: 0, w: 6, h: 6,
            title: '技术指标',
            icon: '📉'
        },
        {
            id: 'l2-analysis',
            component: 'L2Analysis',
            x: 0, y: 6, w: 4, h: 6,
            title: 'L2成交分析',
            icon: '💹'
        },
        {
            id: 'orderbook-depth',
            component: 'OrderbookDepth',
            x: 4, y: 6, w: 4, h: 6,
            title: '订单簿深度',
            icon: '📊'
        },
        {
            id: 'money-flow',
            component: 'MoneyFlow',
            x: 8, y: 6, w: 4, h: 6,
            title: '资金流向',
            icon: '💰'
        }
    ],

    /**
     * 多标的监控布局
     * 适合同时监控多个标的
     */
    multi: [
        {
            id: 'ranking-panel',
            component: 'RankingPanel',
            x: 0, y: 0, w: 12, h: 3,
            title: '涨跌排行榜',
            icon: '🏆'
        },
        {
            id: 'multi-symbol',
            component: 'MultiSymbol',
            x: 0, y: 3, w: 12, h: 8,
            title: '多标的监控',
            icon: '👁️'
        },
        {
            id: 'alert-system',
            component: 'AlertSystem',
            x: 0, y: 11, w: 12, h: 3,
            title: '预警中心',
            icon: '🔔'
        }
    ],
    
    /**
     * 因子分析布局（新增）
     * 适合因子可视化和参数优化
     */
    factor: [
        {
            id: 'factor-selector',
            component: 'FactorSelector',
            x: 0, y: 0, w: 2, h: 12,
            title: '因子选择',
            icon: '🎯'
        },
        {
            id: 'kline-factor',
            component: 'KLineChart',
            x: 2, y: 0, w: 8, h: 12,
            title: 'K线图 + 因子',
            icon: '📈'
        },
        {
            id: 'parameter-panel',
            component: 'ParameterPanel',
            x: 10, y: 0, w: 2, h: 6,
            title: '参数调整',
            icon: '⚙️'
        },
        {
            id: 'signal-editor',
            component: 'SignalEditor',
            x: 10, y: 6, w: 2, h: 6,
            title: '信号规则',
            icon: '📝'
        }
    ]
};

/**
 * 获取布局预设
 */
function getLayoutPreset(name) {
    return LayoutPresets[name] || LayoutPresets.trading;
}

/**
 * 获取所有布局名称
 */
function getLayoutNames() {
    return Object.keys(LayoutPresets);
}

/**
 * 验证布局配置
 */
function validateLayout(layout) {
    if (!Array.isArray(layout)) {
        console.error('布局必须是数组');
        return false;
    }

    for (const item of layout) {
        if (!item.id || !item.component) {
            console.error('布局项必须包含 id 和 component');
            return false;
        }
        
        if (typeof item.x !== 'number' || typeof item.y !== 'number' ||
            typeof item.w !== 'number' || typeof item.h !== 'number') {
            console.error(`布局项 ${item.id} 的位置或尺寸无效`);
            return false;
        }
    }

    return true;
}

/**
 * 保存自定义布局到 LocalStorage
 */
function saveCustomLayout(name, layout) {
    if (!validateLayout(layout)) {
        return false;
    }

    try {
        const customLayouts = JSON.parse(localStorage.getItem('customLayouts') || '{}');
        customLayouts[name] = layout;
        localStorage.setItem('customLayouts', JSON.stringify(customLayouts));
        console.log(`✓ 自定义布局 "${name}" 已保存`);
        return true;
    } catch (e) {
        console.error('保存布局失败:', e);
        return false;
    }
}

/**
 * 加载自定义布局
 */
function loadCustomLayout(name) {
    try {
        const customLayouts = JSON.parse(localStorage.getItem('customLayouts') || '{}');
        return customLayouts[name] || null;
    } catch (e) {
        console.error('加载自定义布局失败:', e);
        return null;
    }
}

/**
 * 获取所有自定义布局名称
 */
function getCustomLayoutNames() {
    try {
        const customLayouts = JSON.parse(localStorage.getItem('customLayouts') || '{}');
        return Object.keys(customLayouts);
    } catch (e) {
        console.error('获取自定义布局列表失败:', e);
        return [];
    }
}

/**
 * 删除自定义布局
 */
function deleteCustomLayout(name) {
    try {
        const customLayouts = JSON.parse(localStorage.getItem('customLayouts') || '{}');
        delete customLayouts[name];
        localStorage.setItem('customLayouts', JSON.stringify(customLayouts));
        console.log(`✓ 自定义布局 "${name}" 已删除`);
        return true;
    } catch (e) {
        console.error('删除布局失败:', e);
        return false;
    }
}

/**
 * 导出布局配置为 JSON
 */
function exportLayout(layout) {
    const json = JSON.stringify(layout, null, 2);
    const blob = new Blob([json], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `layout-${Date.now()}.json`;
    a.click();
    URL.revokeObjectURL(url);
    console.log('✓ 布局已导出');
}

/**
 * 导入布局配置
 */
function importLayout(callback) {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.json';
    
    input.onchange = (e) => {
        const file = e.target.files[0];
        const reader = new FileReader();
        
        reader.onload = (event) => {
            try {
                const layout = JSON.parse(event.target.result);
                if (validateLayout(layout)) {
                    console.log('✓ 布局导入成功');
                    callback(layout);
                } else {
                    console.error('✗ 布局格式无效');
                }
            } catch (error) {
                console.error('✗ 布局解析失败:', error);
            }
        };
        
        reader.readAsText(file);
    };
    
    input.click();
}

