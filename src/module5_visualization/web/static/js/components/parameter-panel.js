/**
 * 参数调整面板组件
 * 显示选中因子的参数，支持滑块调整、信号生成和快速回测
 */

class ParameterPanel extends BaseComponent {
    constructor(id, options = {}) {
        super(id, options);
        this.selectedFactors = [];
        this.parameters = {};  // 当前参数配置
        this.lastBacktestResult = null;
    }

    async init() {
        const success = super.init();
        if (!success) return false;
        
        // 加载保存的配置
        await this.loadSavedConfig();
        
        return true;
    }

    render() {
        if (!this.container) return;
        
        this.container.innerHTML = `
            <div class="parameter-panel-container">
                <div class="panel-header">
                    <h5>参数调整</h5>
                </div>
                
                <div id="parametersContainer" class="parameters-container">
                    <div class="empty-state text-muted text-center py-4">
                        <p>请在左侧选择因子</p>
                    </div>
                </div>
                
                <div class="param-actions">
                    <button class="btn btn-sm btn-primary w-100 mb-2" id="generateSignalsBtn">
                        <i class="fas fa-chart-line"></i> 生成信号
                    </button>
                    <button class="btn btn-sm btn-success w-100 mb-2" id="quickBacktestBtn">
                        <i class="fas fa-play-circle"></i> 快速回测
                    </button>
                    <button class="btn btn-sm btn-secondary w-100" id="saveConfigBtn">
                        <i class="fas fa-save"></i> 保存配置
                    </button>
                </div>
                
                <div id="backtestResults" class="backtest-results" style="display:none">
                    <!-- 回测结果将动态填充 -->
                </div>
            </div>
        `;
        
        this.bindEvents();
    }

    bindEvents() {
        super.bindEvents();
        
        // 监听因子选择变化
        $(document).on('factors:changed', (e, factors) => {
            this.selectedFactors = factors || [];
            this.updateParametersDisplay();
        });
        
        // 参数变化
        $(this.container).on('input', '.param-range', (e) => {
            const $range = $(e.target);
            const factorName = $range.data('factor');
            const value = parseFloat($range.val());
            
            // 同步到数字输入框
            $range.siblings('.param-number').val(value);
            
            // 更新参数
            this.parameters[factorName] = { threshold: value };
        });
        
        $(this.container).on('input', '.param-number', (e) => {
            const $input = $(e.target);
            const factorName = $input.data('factor');
            const value = parseFloat($input.val());
            
            // 同步到滑块
            $input.siblings('.param-range').val(value);
            
            // 更新参数
            this.parameters[factorName] = { threshold: value };
        });
        
        // 生成信号
        $(this.container).on('click', '#generateSignalsBtn', () => {
            this.generateSignals();
        });
        
        // 快速回测
        $(this.container).on('click', '#quickBacktestBtn', () => {
            this.runQuickBacktest();
        });
        
        // 保存配置
        $(this.container).on('click', '#saveConfigBtn', () => {
            this.saveConfig();
        });
    }

    async loadSavedConfig() {
        try {
            const response = await $.get('/api/factors/config');
            if (response.success) {
                this.parameters = response.data || {};
                console.log('✓ 加载保存的配置');
            }
        } catch (error) {
            console.warn('加载配置失败，使用默认值', error);
            this.parameters = {};
        }
    }

    updateParametersDisplay() {
        const container = $(this.container).find('#parametersContainer');
        
        if (!this.selectedFactors || this.selectedFactors.length === 0) {
            container.html(`
                <div class="empty-state text-muted text-center py-4">
                    <p>请在左侧选择因子</p>
                </div>
            `);
            return;
        }
        
        let html = '';
        
        this.selectedFactors.forEach(factor => {
            // 获取因子的配置（从factors.yaml或默认值）
            const savedParam = this.parameters[factor.name] || {};
            const defaultThreshold = savedParam.threshold || 0.5;
            const minValue = -5;
            const maxValue = 5;
            const step = 0.1;
            
            html += `
                <div class="factor-param" data-factor="${factor.name}">
                    <label class="form-label">
                        <strong>${factor.display_name}</strong>
                        <span class="text-muted">${factor.unit || ''}</span>
                    </label>
                    <div class="param-controls">
                        <input type="range" 
                               class="form-range param-range" 
                               data-factor="${factor.name}"
                               min="${minValue}" 
                               max="${maxValue}" 
                               step="${step}" 
                               value="${defaultThreshold}">
                        <input type="number" 
                               class="form-control form-control-sm param-number" 
                               data-factor="${factor.name}"
                               min="${minValue}" 
                               max="${maxValue}" 
                               step="${step}" 
                               value="${defaultThreshold}">
                        <span class="unit">${factor.unit || ''}</span>
                    </div>
                </div>
            `;
        });
        
        container.html(html);
    }

    async generateSignals() {
        try {
            const symbol = this.getCurrentSymbol();
            const date = this.getCurrentDate();
            
            if (!symbol || !date) {
                alert('请先选择标的和日期');
                return;
            }
            
            if (!this.selectedFactors || this.selectedFactors.length === 0) {
                alert('请先选择因子');
                return;
            }
            
            // 构建信号规则
            const rules = this.selectedFactors.map(factor => {
                const param = this.parameters[factor.name] || { threshold: 0.5 };
                return {
                    factor: factor.name,
                    operator: '>',
                    threshold: param.threshold,
                    action: 'buy'
                };
            });
            
            // 调用API生成信号
            const response = await $.ajax({
                url: '/api/signals/generate',
                method: 'POST',
                contentType: 'application/json',
                data: JSON.stringify({
                    symbol: symbol,
                    date: date,
                    rules: rules,
                    combine_logic: 'AND'
                })
            });
            
            if (response.success) {
                const signals = response.data.signals || [];
                const summary = response.data.summary || {};
                
                console.log(`✓ 生成 ${signals.length} 个信号`, summary);
                
                // 通知K线图显示信号标记
                $(document).trigger('signals:generated', [signals]);
                
                // 显示提示
                alert(`信号生成成功！\n总数: ${summary.total_signals}\n买入: ${summary.buy_signals}\n卖出: ${summary.sell_signals}`);
            } else {
                alert('信号生成失败: ' + response.message);
            }
            
        } catch (error) {
            console.error('生成信号失败:', error);
            alert('生成信号失败: ' + error.message);
        }
    }

    async runQuickBacktest() {
        try {
            // 先生成信号
            const symbol = this.getCurrentSymbol();
            const date = this.getCurrentDate();
            
            if (!symbol || !date) {
                alert('请先选择标的和日期');
                return;
            }
            
            // 构建信号规则
            const rules = this.selectedFactors.map(factor => {
                const param = this.parameters[factor.name] || { threshold: 0.5 };
                return {
                    factor: factor.name,
                    operator: '>',
                    threshold: param.threshold,
                    action: 'buy'
                };
            });
            
            // 生成信号
            const signalResponse = await $.ajax({
                url: '/api/signals/generate',
                method: 'POST',
                contentType: 'application/json',
                data: JSON.stringify({
                    symbol: symbol,
                    date: date,
                    rules: rules,
                    combine_logic: 'AND'
                })
            });
            
            if (!signalResponse.success || !signalResponse.data.signals) {
                alert('无法生成信号，请检查参数');
                return;
            }
            
            const signals = signalResponse.data.signals;
            
            // 运行回测
            const backtestResponse = await $.ajax({
                url: '/api/signals/backtest_quick',
                method: 'POST',
                contentType: 'application/json',
                data: JSON.stringify({
                    signals: signals,
                    initial_capital: 100000,
                    position_size: 0.5
                })
            });
            
            if (backtestResponse.success) {
                this.lastBacktestResult = backtestResponse.data;
                this.displayBacktestResults(backtestResponse.data);
            } else {
                alert('回测失败: ' + backtestResponse.message);
            }
            
        } catch (error) {
            console.error('快速回测失败:', error);
            alert('快速回测失败: ' + error.message);
        }
    }

    displayBacktestResults(results) {
        const container = $(this.container).find('#backtestResults');
        
        const totalReturnClass = results.total_return >= 0 ? 'positive' : 'negative';
        const winRateClass = results.win_rate >= 0.6 ? 'positive' : (results.win_rate >= 0.5 ? '' : 'negative');
        
        const html = `
            <h6><i class="fas fa-chart-bar"></i> 回测结果</h6>
            <div class="result-item">
                <span class="label">总收益:</span>
                <span class="value ${totalReturnClass}">${(results.total_return_pct || 0).toFixed(2)}%</span>
            </div>
            <div class="result-item">
                <span class="label">胜率:</span>
                <span class="value ${winRateClass}">${((results.win_rate || 0) * 100).toFixed(1)}%</span>
            </div>
            <div class="result-item">
                <span class="label">最大回撤:</span>
                <span class="value negative">${((results.max_drawdown || 0) * 100).toFixed(2)}%</span>
            </div>
            <div class="result-item">
                <span class="label">交易次数:</span>
                <span class="value">${results.total_trades || 0}</span>
            </div>
            <div class="result-item">
                <span class="label">盈利次数:</span>
                <span class="value positive">${results.winning_trades || 0}</span>
            </div>
            <div class="result-item">
                <span class="label">亏损次数:</span>
                <span class="value negative">${results.losing_trades || 0}</span>
            </div>
            <div class="result-item">
                <span class="label">初始资金:</span>
                <span class="value">¥${(results.initial_capital || 0).toLocaleString()}</span>
            </div>
            <div class="result-item">
                <span class="label">最终资金:</span>
                <span class="value ${totalReturnClass}">¥${(results.final_capital || 0).toLocaleString()}</span>
            </div>
        `;
        
        container.html(html);
        container.show();
        
        console.log('✓ 回测结果已显示', results);
    }

    async saveConfig() {
        try {
            const response = await $.ajax({
                url: '/api/factors/config',
                method: 'POST',
                contentType: 'application/json',
                data: JSON.stringify(this.parameters)
            });
            
            if (response.success) {
                alert('配置保存成功！');
                console.log('✓ 配置已保存');
            } else {
                alert('保存失败: ' + response.message);
            }
        } catch (error) {
            console.error('保存配置失败:', error);
            alert('保存配置失败: ' + error.message);
        }
    }

    async loadData() {
        // 参数面板不需要加载数据
        return null;
    }

    update(data) {
        // 参数面板不需要更新数据
    }
}

// 注册组件
if (typeof window.componentRegistry !== 'undefined') {
    window.componentRegistry['parameter-panel'] = ParameterPanel;
}

