/**
 * 信号规则编辑器组件
 * 编辑买入和卖出条件
 */

class SignalEditor extends BaseComponent {
    constructor(id, options = {}) {
        super(id, options);
        this.buyRules = [];
        this.sellRules = [];
        this.combineLogic = 'AND';
        this.factorList = [];
    }

    async init() {
        const success = super.init();
        if (!success) return false;
        
        // 加载因子列表
        await this.loadFactorList();
        
        // 加载默认规则
        this.loadDefaultRules();
        
        return true;
    }

    render() {
        if (!this.container) return;
        
        this.container.innerHTML = `
            <div class="signal-editor-container">
                <h5>信号规则</h5>
                
                <div class="signal-section">
                    <h6 class="text-success">买入条件</h6>
                    <div id="buyRulesContainer" class="rules-container">
                        <!-- 买入规则 -->
                    </div>
                    <button class="btn btn-sm btn-outline-success add-rule-btn" id="addBuyRule">
                        <i class="fas fa-plus"></i> 添加条件
                    </button>
                </div>
                
                <div class="logic-selector">
                    <label class="form-label">组合逻辑</label>
                    <div class="btn-group btn-group-sm w-100" role="group">
                        <input type="radio" class="btn-check" name="combineLogic" id="logic-and" value="AND" checked>
                        <label class="btn btn-outline-primary" for="logic-and">AND</label>
                        
                        <input type="radio" class="btn-check" name="combineLogic" id="logic-or" value="OR">
                        <label class="btn btn-outline-primary" for="logic-or">OR</label>
                    </div>
                </div>
                
                <div class="signal-section">
                    <h6 class="text-danger">卖出条件</h6>
                    <div id="sellRulesContainer" class="rules-container">
                        <!-- 卖出规则 -->
                    </div>
                    <button class="btn btn-sm btn-outline-danger add-rule-btn" id="addSellRule">
                        <i class="fas fa-plus"></i> 添加条件
                    </button>
                </div>
            </div>
        `;
        
        this.bindEvents();
        this.renderRules();
    }

    bindEvents() {
        super.bindEvents();
        
        // 添加买入规则
        $(this.container).on('click', '#addBuyRule', () => {
            this.buyRules.push({
                factor: 'InstantReturn',
                operator: '>',
                threshold: 0.5
            });
            this.renderRules();
        });
        
        // 添加卖出规则
        $(this.container).on('click', '#addSellRule', () => {
            this.sellRules.push({
                factor: 'InstantReturn',
                operator: '<',
                threshold: -0.3
            });
            this.renderRules();
        });
        
        // 移除规则
        $(this.container).on('click', '.remove-rule-btn', (e) => {
            const $btn = $(e.target);
            const ruleIndex = $btn.data('index');
            const ruleType = $btn.data('type');
            
            if (ruleType === 'buy') {
                this.buyRules.splice(ruleIndex, 1);
            } else {
                this.sellRules.splice(ruleIndex, 1);
            }
            
            this.renderRules();
        });
        
        // 规则变化
        $(this.container).on('change', '.rule-factor, .rule-operator, .rule-threshold', (e) => {
            const $input = $(e.target);
            const ruleIndex = $input.data('index');
            const ruleType = $input.data('type');
            const field = $input.data('field');
            
            const rules = ruleType === 'buy' ? this.buyRules : this.sellRules;
            if (rules[ruleIndex]) {
                rules[ruleIndex][field] = $input.val();
            }
        });
        
        // 组合逻辑变化
        $(this.container).on('change', 'input[name="combineLogic"]', (e) => {
            this.combineLogic = e.target.value;
        });
    }

    async loadFactorList() {
        try {
            const response = await $.get('/api/factors/list');
            if (response.success) {
                this.factorList = response.data.factors || [];
                console.log('✓ 信号编辑器加载了因子列表');
            }
        } catch (error) {
            console.error('加载因子列表失败:', error);
        }
    }

    loadDefaultRules() {
        // 默认买入规则
        this.buyRules = [
            { factor: 'InstantReturn', operator: '>', threshold: 0.5 },
            { factor: 'BigOrderInflow', operator: '>', threshold: 0.7 }
        ];
        
        // 默认卖出规则
        this.sellRules = [
            { factor: 'InstantReturn', operator: '<', threshold: -0.3 },
            { factor: 'ExhaustionCounter', operator: '>', threshold: 3 }
        ];
    }

    renderRules() {
        this.renderBuyRules();
        this.renderSellRules();
    }

    renderBuyRules() {
        const container = $(this.container).find('#buyRulesContainer');
        
        if (this.buyRules.length === 0) {
            container.html('<p class="text-muted small">暂无买入条件</p>');
            return;
        }
        
        let html = '';
        this.buyRules.forEach((rule, idx) => {
            html += this.renderRuleRow(rule, idx, 'buy');
        });
        
        container.html(html);
    }

    renderSellRules() {
        const container = $(this.container).find('#sellRulesContainer');
        
        if (this.sellRules.length === 0) {
            container.html('<p class="text-muted small">暂无卖出条件</p>');
            return;
        }
        
        let html = '';
        this.sellRules.forEach((rule, idx) => {
            html += this.renderRuleRow(rule, idx, 'sell');
        });
        
        container.html(html);
    }

    renderRuleRow(rule, index, type) {
        const factorOptions = this.factorList.map(f => {
            const selected = f.name === rule.factor ? 'selected' : '';
            return `<option value="${f.name}" ${selected}>${f.display_name}</option>`;
        }).join('');
        
        const operators = ['>', '<', '>=', '<=', '=='];
        const operatorOptions = operators.map(op => {
            const selected = op === rule.operator ? 'selected' : '';
            return `<option value="${op}" ${selected}>${op}</option>`;
        }).join('');
        
        return `
            <div class="signal-rule">
                <select class="form-select form-select-sm factor-select rule-factor" 
                        data-index="${index}" 
                        data-type="${type}" 
                        data-field="factor">
                    ${factorOptions}
                </select>
                <select class="form-select form-select-sm operator-select rule-operator" 
                        data-index="${index}" 
                        data-type="${type}" 
                        data-field="operator">
                    ${operatorOptions}
                </select>
                <input type="number" 
                       class="form-control form-control-sm threshold-input rule-threshold" 
                       data-index="${index}" 
                       data-type="${type}" 
                       data-field="threshold"
                       step="0.1" 
                       value="${rule.threshold}">
                <button class="btn btn-sm btn-outline-danger remove-rule-btn" 
                        data-index="${index}" 
                        data-type="${type}">
                    <i class="fas fa-times"></i>
                </button>
            </div>
        `;
    }

    getRules() {
        return {
            buy: this.buyRules,
            sell: this.sellRules,
            combineLogic: this.combineLogic
        };
    }

    async loadData() {
        // 信号编辑器不需要加载数据
        return null;
    }

    update(data) {
        // 信号编辑器不需要更新数据
    }
}

// 注册组件
if (typeof window.componentRegistry !== 'undefined') {
    window.componentRegistry['signal-editor'] = SignalEditor;
}

