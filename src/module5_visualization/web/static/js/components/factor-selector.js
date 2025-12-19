/**
 * 因子选择器组件
 * 显示18个因子，支持多选、分组、显示模式切换
 */

class FactorSelector extends BaseComponent {
    constructor(id, options = {}) {
        super(id, options);
        this.factorList = [];
        this.factorGroups = {};
        this.selectedFactors = [];
        this.displayMode = 'overlay';  // overlay / separate / tooltip
        this.valueMode = 'raw';  // raw / normalized / normalized-zscore / normalized-sigmoid
        this.hoverState = null;
    }

    async init() {
        const success = super.init();
        if (!success) return false;
        
        // 加载因子列表
        await this.loadFactorList();
        
        return true;
    }

    render() {
        if (!this.container) return;
        
        this.container.innerHTML = `
            <div class="factor-selector-container">
                <div class="factor-header">
                    <h5>因子选择</h5>
                    <div class="factor-actions">
                        <button class="btn btn-sm btn-outline-primary" id="selectAllFactors">全选</button>
                        <button class="btn btn-sm btn-outline-secondary" id="clearAllFactors">清空</button>
                    </div>
                </div>
                
                <div class="display-mode-selector mb-3">
                    <label class="form-label">显示模式</label>
                    <div class="btn-group btn-group-sm w-100" role="group">
                        <input type="radio" class="btn-check" name="displayMode" id="mode-overlay" value="overlay" checked>
                        <label class="btn btn-outline-primary" for="mode-overlay">叠加</label>
                        
                        <input type="radio" class="btn-check" name="displayMode" id="mode-separate" value="separate">
                        <label class="btn btn-outline-primary" for="mode-separate">独立</label>
                        
                        <input type="radio" class="btn-check" name="displayMode" id="mode-tooltip" value="tooltip">
                        <label class="btn btn-outline-primary" for="mode-tooltip">提示</label>
                    </div>
                </div>
                
                <div class="value-mode-selector mb-3">
                    <label class="form-label">数值模式</label>
                    <select class="form-select form-select-sm" id="valueModeSelect">
                        <option value="raw">原始值</option>
                        <option value="normalized">归一化值 (Min-Max)</option>
                        <option value="normalized-zscore">归一化值 (Z-Score)</option>
                        <option value="normalized-sigmoid">归一化值 (Sigmoid)</option>
                    </select>
                </div>
                
                <div id="factorGroupsContainer" class="factor-groups">
                    <div class="loading-spinner">加载中...</div>
                </div>
                
                <div class="selected-count mt-3">
                    <small class="text-muted">已选择: <span id="selectedCount">0</span> 个因子</small>
                </div>
                
                <div class="hover-info-card mt-3">
                    <div class="hover-info-header">
                        <span>当前因子值</span>
                        <small id="hoverFactorTime">--</small>
                    </div>
                    <div id="hoverFactorValues" class="hover-factor-values hover-placeholder">
                        悬停图表即可查看因子值
                    </div>
                </div>
            </div>
        `;
        
        this.bindEvents();
    }

    bindEvents() {
        super.bindEvents();
        
        // 全选
        $(this.container).on('click', '#selectAllFactors', () => {
            $(this.container).find('.factor-checkbox').prop('checked', true);
            this.onFactorSelectionChange();
        });
        
        // 清空
        $(this.container).on('click', '#clearAllFactors', () => {
            $(this.container).find('.factor-checkbox').prop('checked', false);
            this.onFactorSelectionChange();
        });
        
        // 显示模式切换
        $(this.container).on('change', 'input[name="displayMode"]', (e) => {
            this.displayMode = e.target.value;
            this.onDisplayModeChange();
        });
        
        // 数值模式切换
        $(this.container).on('change', '#valueModeSelect', (e) => {
            this.valueMode = e.target.value;
            this.onValueModeChange();
        });
        
        // 因子选择变化
        $(this.container).on('change', '.factor-checkbox', () => {
            this.onFactorSelectionChange();
        });
        
        // 分组展开/折叠
        $(this.container).on('click', '.group-header', (e) => {
            const $header = $(e.currentTarget);
            const $group = $header.closest('.factor-group');
            $group.toggleClass('collapsed');
        });
        
        // 监听图表悬停数据
        $(document).on('factors:hover-update', (e, payload) => {
            console.log('[FactorSelector] 收到悬停更新事件:', payload);
            this.updateHoverValues(payload);
        });
    }

    async loadFactorList() {
        try {
            const response = await $.get('/api/factors/list');
            
            if (response.success) {
                this.factorList = response.data.factors || [];
                this.factorGroups = response.data.groups || {};
                
                console.log(`✓ 加载了 ${this.factorList.length} 个因子`);
                
                // 渲染因子列表
                this.renderFactorGroups();
            } else {
                throw new Error(response.message || '加载因子列表失败');
            }
        } catch (error) {
            console.error('加载因子列表失败:', error);
            this.showError('加载因子列表失败');
        }
    }

    renderFactorGroups() {
        const container = $(this.container).find('#factorGroupsContainer');
        if (!container.length) return;
        
        // 按分组组织因子
        const groupedFactors = {};
        this.factorList.forEach(factor => {
            const group = factor.group || 'other';
            if (!groupedFactors[group]) {
                groupedFactors[group] = [];
            }
            groupedFactors[group].push(factor);
        });
        
        // 分组颜色
        const groupColors = {
            'price_momentum': '#ff6b6b',
            'volume': '#4dabf7',
            'order_flow': '#51cf66',
            'surge_factors': '#ffd43b',
            'sentiment': '#845ef7',
            'technical': '#ff922b'
        };
        
        // 渲染HTML
        let html = '';
        
        for (const groupKey in groupedFactors) {
            const groupInfo = this.factorGroups[groupKey] || { name: groupKey, description: '' };
            const factors = groupedFactors[groupKey];
            const groupColor = groupColors[groupKey] || '#999';
            
            html += `
                <div class="factor-group" data-group="${groupKey}">
                    <div class="group-header" style="border-left-color: ${groupColor}">
                        <div class="group-title">
                            <span class="group-icon">▼</span>
                            <strong>${groupInfo.name}</strong>
                            <small class="text-muted">(${factors.length})</small>
                        </div>
                    </div>
                    <div class="group-content">
            `;
            
            factors.forEach(factor => {
                // 使用因子自己的颜色，如果没有则使用分组颜色
                const factorColor = factor.color || groupColor;
                html += `
                    <div class="factor-item">
                        <label class="factor-label">
                            <input type="checkbox" 
                                   class="factor-checkbox" 
                                   value="${factor.name}"
                                   data-display="${factor.display_name}"
                                   data-group="${groupKey}"
                                   data-color="${factorColor}"
                                   data-unit="${factor.unit || ''}"
                                   data-range="${JSON.stringify(factor.range || [])}">
                            <span class="factor-name" style="color: ${factorColor};">${factor.display_name}</span>
                            <small class="factor-unit text-muted">${factor.unit || ''}</small>
                        </label>
                    </div>
                `;
            });
            
            html += `
                    </div>
                </div>
            `;
        }
        
        container.html(html);
        
        // 默认选择3个重要因子
        this.selectDefaultFactors();
    }

    selectDefaultFactors() {
        // 默认选择最重要的3个因子
        const defaultFactors = ['InstantReturn', 'BigOrderInflow', 'VWAP'];
        
        defaultFactors.forEach(factorName => {
            $(this.container).find(`.factor-checkbox[value="${factorName}"]`).prop('checked', true);
        });
        
        // 触发更新
        this.onFactorSelectionChange();
    }

    onFactorSelectionChange() {
        // 获取选中的因子
        this.selectedFactors = [];
        
        $(this.container).find('.factor-checkbox:checked').each((idx, checkbox) => {
            const $checkbox = $(checkbox);
            // 从配置中获取完整的因子信息
            const factorName = $checkbox.val();
            const factorConfig = this.factorList.find(f => f.name === factorName);
            
            this.selectedFactors.push({
                name: factorName,
                display_name: $checkbox.data('display') || factorName,
                group: $checkbox.data('group'),
                color: $checkbox.data('color') || (factorConfig && factorConfig.color) || '#58a6ff',
                unit: $checkbox.data('unit') || (factorConfig && factorConfig.unit) || '',
                range: $checkbox.data('range') || (factorConfig && factorConfig.range) || []
            });
        });
        
        // 更新选中计数
        $(this.container).find('#selectedCount').text(this.selectedFactors.length);
        
        // 触发全局事件，通知K线图更新（包含数值模式）
        $(document).trigger('factors:changed', [this.selectedFactors, this.displayMode, this.valueMode]);
        
        // 如果选择为空，重置悬停信息
        if (this.selectedFactors.length === 0) {
            this.resetHoverValues();
        }
        
        console.log(`因子选择变化: ${this.selectedFactors.length} 个因子, 数值模式: ${this.valueMode}`, this.selectedFactors);
    }

    onDisplayModeChange() {
        // 触发全局事件，通知K线图更新显示模式
        $(document).trigger('factors:display-mode-changed', [this.displayMode]);
        
        console.log(`显示模式变化: ${this.displayMode}`);
    }
    
    onValueModeChange() {
        // 触发事件，通知图表更新数值模式
        $(document).trigger('valueMode:changed', [this.valueMode]);
        
        // 如果已选择因子，重新加载数据
        if (this.selectedFactors.length > 0) {
            $(document).trigger('factors:changed', [this.selectedFactors, this.displayMode, this.valueMode]);
        }
        
        console.log(`数值模式变化: ${this.valueMode}`);
    }

    getSelectedFactors() {
        return this.selectedFactors;
    }

    getDisplayMode() {
        return this.displayMode;
    }
    
    getValueMode() {
        return this.valueMode;
    }

    showError(message) {
        const container = $(this.container).find('#factorGroupsContainer');
        container.html(`
            <div class="alert alert-warning">
                <i class="fas fa-exclamation-triangle"></i>
                ${message}
            </div>
        `);
    }

    async loadData() {
        // 因子选择器不需要加载数据
        return null;
    }

    update(data) {
        // 因子选择器不需要更新数据
    }
    
    resetHoverValues() {
        const container = $(this.container);
        const valueBox = container.find('#hoverFactorValues');
        const timeEl = container.find('#hoverFactorTime');
        if (!valueBox.length) return;
        
        timeEl.text('--');
        const tip = this.selectedFactors.length === 0 
            ? '勾选因子后可查看实时数值'
            : '悬停图表即可查看因子值';
        valueBox
            .addClass('hover-placeholder')
            .html(tip);
    }
    
    formatHoverValue(value) {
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
    
    updateHoverValues(payload) {
        const container = $(this.container);
        const valueBox = container.find('#hoverFactorValues');
        const timeEl = container.find('#hoverFactorTime');
        
        console.log('[FactorSelector] updateHoverValues 调用:', {
            payload: payload,
            valueBoxExists: valueBox.length > 0,
            timeElExists: timeEl.length > 0
        });
        
        if (!valueBox.length) {
            console.warn('[FactorSelector] 找不到 #hoverFactorValues 元素');
            return;
        }
        
        if (!payload || !payload.factors || payload.factors.length === 0) {
            console.log('[FactorSelector] 无因子数据，重置显示');
            this.resetHoverValues();
            return;
        }
        
        this.hoverState = payload;
        const timeText = payload.time ? payload.time : '--';
        timeEl.text(timeText);
        
        const rows = payload.factors.map(factor => {
            const formattedValue = this.formatHoverValue(factor.value);
            const imputedBadge = factor.imputed ? '<span class="imputed-badge">补</span>' : '';
            const unit = factor.unit || '';
            console.log(`[FactorSelector] 渲染因子 ${factor.name}:`, {
                value: factor.value,
                formatted: formattedValue,
                imputed: factor.imputed
            });
            return `
                <div class="hover-factor-row">
                    <span class="factor-name-label" style="color: ${factor.color || '#58a6ff'};">
                        ${factor.displayName || factor.name}
                    </span>
                    <span class="factor-value-label">
                        ${formattedValue}${unit}${imputedBadge}
                    </span>
                </div>
            `;
        }).join('');
        
        valueBox
            .removeClass('hover-placeholder')
            .html(rows);
        
        console.log('[FactorSelector] 因子值显示已更新');
    }
}

// 注册组件
if (typeof window.componentRegistry !== 'undefined') {
    window.componentRegistry['factor-selector'] = FactorSelector;
}

