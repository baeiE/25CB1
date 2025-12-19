/**
 * 因子值格式化工具
 * 用于统一格式化因子值的显示
 */

class FactorFormatter {
    /**
     * 格式化因子值显示
     * @param {string} factorName - 因子名称
     * @param {number} rawValue - 原始值
     * @param {number} normalizedValue - 归一化值（可选）
     * @param {string} displayMode - 显示模式 ('raw' | 'normalized')
     * @param {object} factorConfig - 因子配置（可选）
     * @returns {string} 格式化后的字符串
     */
    static format(factorName, rawValue, normalizedValue, displayMode = 'raw', factorConfig = null) {
        if (rawValue === null || rawValue === undefined || isNaN(rawValue)) {
            return '-';
        }

        // 根据显示模式选择值
        let valueToDisplay = displayMode === 'normalized' && normalizedValue !== null && normalizedValue !== undefined 
            ? normalizedValue 
            : rawValue;

        // 获取因子配置
        const config = factorConfig || this.getDefaultConfig(factorName);

        // 根据因子类型格式化
        if (config.format === 'percentage') {
            // 百分比格式
            const percentage = valueToDisplay * 100;
            return `${percentage.toFixed(config.precision)}%`;
        } else if (config.format === 'decimal') {
            // 小数格式
            return valueToDisplay.toFixed(config.precision);
        } else if (config.format === 'integer') {
            // 整数格式
            return Math.round(valueToDisplay).toString();
        } else if (config.format === 'price') {
            // 价格格式
            return `¥${valueToDisplay.toFixed(config.precision)}`;
        } else {
            // 默认格式
            return valueToDisplay.toFixed(config.precision);
        }
    }

    /**
     * 获取默认因子配置
     * @param {string} factorName - 因子名称
     * @returns {object} 配置对象
     */
    static getDefaultConfig(factorName) {
        const defaultConfigs = {
            // 价格动能因子
            'InstantReturn': { format: 'percentage', precision: 2 },
            'Acceleration': { format: 'decimal', precision: 4 },
            'PriceBreakout': { format: 'integer', precision: 0 },
            
            // 量能特征因子
            'BigOrderInflow': { format: 'percentage', precision: 2 },
            'VolumeConcentration': { format: 'decimal', precision: 2 },
            'VPDivergence': { format: 'decimal', precision: 2 },
            
            // 订单流因子
            'OrderEatingSpeed': { format: 'decimal', precision: 2 },
            'OrderWallStability': { format: 'decimal', precision: 2 },
            'BigOrderRatio': { format: 'percentage', precision: 2 },
            
            // 拉升专用因子
            'PulseIntensity': { format: 'integer', precision: 0 },
            'VolumeImpulse': { format: 'decimal', precision: 2 },
            'ExhaustionCounter': { format: 'integer', precision: 0 },
            
            // 市场情绪因子
            'FollowStrength': { format: 'decimal', precision: 2 },
            'ChaseRisk': { format: 'decimal', precision: 2 },
            
            // 技术指标
            'VWAP': { format: 'price', precision: 3 },
            'BigOrderWithdraw': { format: 'decimal', precision: 2 },
            'RSI14': { format: 'decimal', precision: 2 },
            'Momentum': { format: 'percentage', precision: 2 }
        };

        return defaultConfigs[factorName] || { format: 'decimal', precision: 4 };
    }

    /**
     * 格式化Tooltip显示（显示原始值和归一化值）
     * @param {string} factorName - 因子名称
     * @param {number} rawValue - 原始值
     * @param {number} normalizedValue - 归一化值（可选）
     * @param {object} factorConfig - 因子配置（可选）
     * @returns {string} HTML字符串
     */
    static formatTooltip(factorName, rawValue, normalizedValue, factorConfig = null) {
        if (rawValue === null || rawValue === undefined || isNaN(rawValue)) {
            return `<div>${factorName}: -</div>`;
        }

        const config = factorConfig || this.getDefaultConfig(factorName);
        const rawFormatted = this.format(factorName, rawValue, null, 'raw', config);
        
        let html = `<div><strong>${factorName}</strong></div>`;
        html += `<div style="margin-left: 10px;">原始值: ${rawFormatted}</div>`;
        
        if (normalizedValue !== null && normalizedValue !== undefined && !isNaN(normalizedValue)) {
            const normalizedFormatted = normalizedValue.toFixed(4);
            html += `<div style="margin-left: 10px;">归一化: ${normalizedFormatted}</div>`;
        }
        
        return html;
    }

    /**
     * 批量格式化因子值
     * @param {object} factorsData - 因子数据对象 {factorName: {raw: [...], normalized: [...]}}
     * @param {string} displayMode - 显示模式
     * @param {object} factorsConfig - 因子配置对象
     * @returns {object} 格式化后的数据
     */
    static formatBatch(factorsData, displayMode = 'raw', factorsConfig = {}) {
        const formatted = {};
        
        for (const [factorName, data] of Object.entries(factorsData)) {
            if (!data || !data.raw) continue;
            
            const config = factorsConfig[factorName] || this.getDefaultConfig(factorName);
            formatted[factorName] = {
                values: data.raw.map((raw, idx) => {
                    const normalized = data.normalized ? data.normalized[idx] : null;
                    return this.format(factorName, raw, normalized, displayMode, config);
                }),
                timestamps: data.timestamps || []
            };
        }
        
        return formatted;
    }
}

// 导出（如果在Node.js环境中）
if (typeof module !== 'undefined' && module.exports) {
    module.exports = FactorFormatter;
}

