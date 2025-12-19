// 因子管理系统 JavaScript
// Module 3: Factor Management System

let factorDefinitions = [];
let selectedSymbols = [];
let statusCheckInterval = null;
let currentEditingFactorId = null;
let currentDataSourceFilter = 'all';  // 当前数据源筛选
let previewChart = null;
let previewTimer = null;

// ============= 页面初始化 =============
$(document).ready(function() {
    console.log('[INFO] 初始化因子管理系统...');
    
    // 加载因子定义
    loadFactorDefinitions();
    
    // 设置默认时间
    setToday();
    $('#viewStartTime').val(getDateTimeString(new Date(Date.now() - 24*3600*1000)));
    $('#viewEndTime').val(getDateTimeString(new Date()));
    
    // 初始化
    renderSelectedSymbols();
    // 因子查看：尝试加载数据库可用标的
    loadViewSymbols(7);
    bindViewDateChange();
    bindAutoPreview();
    bindAutoPreview();
    
    console.log('[INFO] 初始化完成');
});

// ============= 因子定义管理 =============

function loadFactorDefinitions() {
    console.log('[INFO] 加载因子定义...');
    
    $.get('/api/factor_definitions', function(response) {
        if (response.success) {
            const data = response.data;
            factorDefinitions = data.factors;
            
            console.log(`[INFO] 加载了 ${factorDefinitions.length} 个因子定义`);
            
            // 渲染因子树
            renderFactorTree(data);
            
            // 渲染统计信息
            renderFactorStats(data);

            // 填充“因子查看”页下拉
            loadViewFactors();
        } else {
            showError('加载因子定义失败: ' + response.message);
        }
    }).fail(function(xhr) {
        showError('加载因子定义失败: ' + xhr.responseText);
    });
}

function loadViewFactors() {
    const sel = $('#viewFactorSelect');
    sel.empty();
    sel.append('<option value="">选择因子（用于单因子预览）</option>');
    if (!Array.isArray(factorDefinitions) || factorDefinitions.length === 0) return;
    const onlyL2 = $('#viewOnlyL2').is(':checked');
    const active = factorDefinitions.filter(f => (f.is_active === 1 || f.is_active === true) && (!onlyL2 || (String(f.data_source||'').includes('L2'))));
    active.forEach(f => {
        const label = f.display_name || `${f.data_source||'L1'}·${f.factor_name_cn} (${f.factor_code})`;
        sel.append(`<option value="${f.factor_code}">${label}</option>`);
    });
    // 自动选择第一个
    if (active.length > 0) sel.val(active[0].factor_code);
}

function renderFactorTree(data) {
    const container = $('#factorTree');
    container.empty();
    
    if (!data.groups || data.groups.length === 0) {
        container.html('<div class="text-center text-muted py-4">暂无因子分组</div>');
        return;
    }
    
    // 按分组组织因子
    const factorsByCategory = {};
    data.factors.forEach(factor => {
        if (!factorsByCategory[factor.factor_category]) {
            factorsByCategory[factor.factor_category] = [];
        }
        factorsByCategory[factor.factor_category].push(factor);
    });
    
    // 图标映射
    const categoryIcons = {
        'price': 'fa-dollar-sign',
        'volume': 'fa-chart-bar',
        'technical': 'fa-chart-line',
        'orderflow': 'fa-exchange-alt',
        'composite': 'fa-layer-group'
    };
    
    // 渲染每个分组
    data.groups.forEach(group => {
        const factors = factorsByCategory[group.group_code] || [];
        const count = factors.length;
        
        const categoryHtml = `
            <div class="factor-category">
                <div class="category-header" onclick="toggleCategory('${group.group_code}')">
                    <div class="category-title">
                        <i class="fas ${categoryIcons[group.group_code] || 'fa-folder'} category-icon"></i>
                        <span>${group.group_name_cn}</span>
                        <span class="badge bg-primary">${count}</span>
                    </div>
                    <i class="fas fa-chevron-down toggle-icon"></i>
                </div>
                <div class="factor-list" id="category-${group.group_code}">
                    ${factors.map(factor => renderFactorItem(factor)).join('')}
                </div>
            </div>
        `;
        
        container.append(categoryHtml);
    });
}

function renderFactorItem(factor) {
    const isActive = factor.is_active === 1 || factor.is_active === true;
    const statusBadge = isActive 
        ? '<span class="badge bg-success">启用</span>' 
        : '<span class="badge bg-secondary">禁用</span>';
    
    // 数据源标识
    const dataSource = factor.data_source || 'L1';
    let dsClass = 'ds-L1';
    if (dataSource.includes('+')) {
        dsClass = 'ds-composite';
    } else if (dataSource === 'L2') {
        dsClass = 'ds-L2';
    } else if (dataSource === 'L10') {
        dsClass = 'ds-L10';
    }
    
    const displayName = factor.display_name || `${dataSource}·${factor.factor_name_cn} (${factor.factor_code})`;
    return `
        <div class="factor-item" data-factor-id="${factor.id}" data-data-source="${dataSource}">
            <label>
                <input type="checkbox" class="factor-check" value="${factor.factor_code}" 
                       ${isActive ? 'checked' : ''}>
                <span class="data-source-badge ${dsClass}">${dataSource}</span>
                <span class="factor-name">${displayName}</span>
                ${statusBadge}
            </label>
            <div class="factor-actions">
                <button class="btn btn-sm btn-outline-info" onclick="viewThisFactor('${factor.factor_code}')" title="查看">
                    <i class="fas fa-eye"></i>
                </button>
                <button class="btn btn-sm btn-outline-primary" onclick="editFactor(${factor.id})" title="编辑">
                    <i class="fas fa-edit"></i>
                </button>
                <button class="btn btn-sm btn-outline-danger" onclick="deleteFactor(${factor.id})" title="删除">
                    <i class="fas fa-trash"></i>
                </button>
            </div>
        </div>
    `;
}

function toggleCategory(categoryCode) {
    const list = $(`#category-${categoryCode}`);
    const header = list.prev('.category-header');
    
    list.toggleClass('show');
    header.toggleClass('collapsed');
}

function renderFactorStats(data) {
    const container = $('#factorStats');
    const counts = data.category_counts || {};
    const total = data.factors.length;
    
    let html = `
        <div class="mb-3">
            <h5><i class="fas fa-chart-pie"></i> 总计</h5>
            <h2 class="text-primary">${total} <small>个因子</small></h2>
        </div>
        <hr>
        <div>
            <h6>分类统计:</h6>
    `;
    
    data.groups.forEach(group => {
        const count = counts[group.group_code] || 0;
        html += `
            <div class="d-flex justify-content-between align-items-center mb-2">
                <span>${group.group_name_cn}:</span>
                <span class="badge bg-primary">${count}</span>
            </div>
        `;
    });
    
    html += '</div>';
    container.html(html);
}

function selectAllFactors() {
    $('.factor-check').prop('checked', true);
}

function deselectAllFactors() {
    $('.factor-check').prop('checked', false);
}

function getSelectedFactors() {
    const selected = [];
    $('.factor-check:checked').each(function() {
        selected.push($(this).val());
    });
    return selected;
}

// ============= 数据源筛选 =============

function filterByDataSource(source) {
    console.log(`[INFO] 筛选数据源: ${source}`);
    currentDataSourceFilter = source;
    
    // 更新按钮状态
    $('.data-source-filter .btn').removeClass('active');
    event.target.classList.add('active');
    
    // 筛选因子
    if (source === 'all') {
        $('.factor-item').show();
    } else if (source === 'composite') {
        // 显示组合数据源（包含+的）
        $('.factor-item').each(function() {
            const ds = $(this).data('data-source');
            if (ds && ds.includes('+')) {
                $(this).show();
            } else {
                $(this).hide();
            }
        });
    } else {
        // 显示指定数据源
        $('.factor-item').each(function() {
            const ds = $(this).data('data-source');
            if (ds && (ds === source || ds.includes(source))) {
                $(this).show();
            } else {
                $(this).hide();
            }
        });
    }
}

// ============= 因子CRUD操作 =============

function showCreateFactorModal() {
    currentEditingFactorId = null;
    $('#factorEditModalTitle').html('<i class="fas fa-plus-circle"></i> 新建因子');
    $('#factorForm')[0].reset();
    $('#factorId').val('');
    $('#factorParameters').val('{}');
    $('#factorDataSource').val('');
    $('#factorIsActive').prop('checked', true);
    
    const modal = new bootstrap.Modal(document.getElementById('factorEditModal'));
    modal.show();
}

function editFactor(factorId) {
    console.log(`[INFO] 编辑因子 ID: ${factorId}`);
    
    $.get(`/api/factor_definitions/${factorId}`, function(response) {
        if (response.success) {
            const factor = response.data;
            currentEditingFactorId = factorId;
            
            $('#factorEditModalTitle').html('<i class="fas fa-edit"></i> 编辑因子');
            $('#factorId').val(factor.id);
            $('#factorCode').val(factor.factor_code);
            $('#factorNameCn').val(factor.factor_name_cn);
            $('#factorCategory').val(factor.factor_category);
            $('#factorDataSource').val(factor.data_source || 'L1');  // 新增数据源
            $('#factorDescription').val(factor.description || '');
            $('#factorParameters').val(JSON.stringify(factor.parameters || {}, null, 2));
            $('#factorFormula').val(factor.formula || '');  // 回显代码
            $('#factorDataRequirements').val(factor.data_requirements || '');  // 新增数据需求
            $('#factorIsActive').prop('checked', factor.is_active === 1 || factor.is_active === true);
            
            const modal = new bootstrap.Modal(document.getElementById('factorEditModal'));
            modal.show();
        } else {
            showError('获取因子信息失败: ' + response.message);
        }
    });
}

function saveFactor() {
    // 获取表单数据
    const factorData = {
        factor_code: $('#factorCode').val().trim(),
        factor_name_cn: $('#factorNameCn').val().trim(),
        factor_category: $('#factorCategory').val(),
        data_source: $('#factorDataSource').val(),  // 新增数据源
        description: $('#factorDescription').val().trim(),
        parameters: {},
        formula: $('#factorFormula').val().trim(),
        data_requirements: $('#factorDataRequirements').val().trim(),  // 新增数据需求
        is_active: $('#factorIsActive').is(':checked'),
        storage_type: 'database'
    };
    
    // 验证必填字段
    if (!factorData.factor_code || !factorData.factor_name_cn || 
        !factorData.factor_category || !factorData.data_source) {
        showError('请填写所有必填字段');
        return;
    }
    
    // 解析JSON参数
    try {
        factorData.parameters = JSON.parse($('#factorParameters').val());
    } catch (e) {
        showError('参数配置格式错误，请输入有效的JSON');
        return;
    }
    
    // 发送请求
    const url = currentEditingFactorId 
        ? `/api/factor_definitions/${currentEditingFactorId}`
        : '/api/factor_definitions';
    
    const method = currentEditingFactorId ? 'PUT' : 'POST';
    
    console.log(`[INFO] 保存因子: ${method} ${url}`);
    
    $.ajax({
        url: url,
        method: method,
        contentType: 'application/json',
        data: JSON.stringify(factorData),
        success: function(response) {
            if (response.success) {
                showSuccess(currentEditingFactorId ? '因子更新成功' : '因子创建成功');
                
                // 关闭模态框
                bootstrap.Modal.getInstance(document.getElementById('factorEditModal')).hide();
                
                // 重新加载列表
                loadFactorDefinitions();
            } else {
                showError('保存失败: ' + response.message);
            }
        },
        error: function(xhr) {
            showError('保存失败: ' + xhr.responseText);
        }
    });
}

function deleteFactor(factorId) {
    if (!confirm('确定要删除这个因子吗？删除后将无法恢复。')) {
        return;
    }
    
    console.log(`[INFO] 删除因子 ID: ${factorId}`);
    
    $.ajax({
        url: `/api/factor_definitions/${factorId}?soft=true`,
        method: 'DELETE',
        success: function(response) {
            if (response.success) {
                showSuccess('因子已删除');
                loadFactorDefinitions();
            } else {
                showError('删除失败: ' + response.message);
            }
        },
        error: function(xhr) {
            showError('删除失败: ' + xhr.responseText);
        }
    });
}

// ============= 标的管理 =============

function handleSymbolInput(event) {
    if (event.key === 'Enter') {
        const symbol = $('#symbolInput').val().trim().toUpperCase();
        if (symbol && !selectedSymbols.includes(symbol)) {
            selectedSymbols.push(symbol);
            $('#symbolInput').val('');
            renderSelectedSymbols();
        }
    }
}

function removeSymbol(symbol) {
    selectedSymbols = selectedSymbols.filter(s => s !== symbol);
    renderSelectedSymbols();
}

function renderSelectedSymbols() {
    const container = $('#selectedSymbols');
    container.empty();
    
    if (selectedSymbols.length === 0) {
        container.append('<p class="text-muted">未选择标的</p>');
    } else {
        selectedSymbols.forEach(symbol => {
            container.append(`
                <span class="symbol-chip">
                    ${symbol}
                    <span class="remove-btn" onclick="removeSymbol('${symbol}')">&times;</span>
                </span>
            `);
        });
    }
}

function loadAvailableSymbols() {
    console.log('[INFO] 从数据库加载可用标的...');
    
    $.get('/api/symbols?days=7', function(response) {
        if (response.success && response.data.length > 0) {
            selectedSymbols = response.data;
            renderSelectedSymbols();
            showSuccess(`已加载 ${response.data.length} 个标的`);
        } else {
            showError('未找到可用标的');
        }
    }).fail(function() {
        showError('加载标的失败');
    });
}

function loadModule2Symbols() {
    console.log('[INFO] 从MODULE2加载标的...');
    
    $.get('/api/module2/symbols', function(response) {
        if (response.success) {
            const symbols = response.data;
            if (Array.isArray(symbols) && symbols.length > 0) {
                selectedSymbols = symbols;
                renderSelectedSymbols();
                showSuccess(`从MODULE2导入 ${symbols.length} 个标的`);
            } else {
                showError('MODULE2未返回标的列表');
            }
        } else {
            showError('从MODULE2加载失败: ' + response.message);
        }
    }).fail(function(xhr) {
        showError('无法连接到MODULE2 (端口8002)');
    });
}

// ============= 时间设置 =============

function getDateTimeString(date) {
    return date.toISOString().slice(0, 16);
}

function setToday() {
    const now = new Date();
    const start = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 9, 30);
    const end = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 15, 0);
    
    $('#startTime').val(getDateTimeString(start));
    $('#endTime').val(getDateTimeString(end));
}

function setLast7Days() {
    const end = new Date();
    const start = new Date(end.getTime() - 7*24*3600*1000);
    
    $('#startTime').val(getDateTimeString(start));
    $('#endTime').val(getDateTimeString(end));
}

function setLast30Days() {
    const end = new Date();
    const start = new Date(end.getTime() - 30*24*3600*1000);
    
    $('#startTime').val(getDateTimeString(start));
    $('#endTime').val(getDateTimeString(end));
}

// ============= 因子计算 =============

function startCalculation() {
    const selectedFactors = getSelectedFactors();
    if (selectedFactors.length === 0) {
        showError('请至少选择一个因子');
        return;
    }
    
    if (selectedSymbols.length === 0) {
        showError('请至少选择一个标的');
        return;
    }
    
    const startTime = $('#startTime').val();
    const endTime = $('#endTime').val();
    
    if (!startTime || !endTime) {
        showError('请设置时间范围');
        return;
    }
    
    console.log(`[INFO] 开始计算: ${selectedSymbols.length}个标的, ${selectedFactors.length}个因子`);
    
    // 发送计算请求
    $.ajax({
        url: '/api/calculate',
        method: 'POST',
        contentType: 'application/json',
        data: JSON.stringify({
            symbols: selectedSymbols,
            factor_names: selectedFactors,
            start_time: startTime,
            end_time: endTime
        }),
        success: function(response) {
            if (response.success) {
                $('#startBtn').prop('disabled', true);
                $('#stopBtn').prop('disabled', false);
                $('#progressContainer').show();
                
                // 开始轮询状态
                startStatusPolling();
                
                showSuccess('计算任务已启动');
            } else {
                showError('启动失败: ' + response.message);
            }
        },
        error: function(xhr) {
            showError('请求失败: ' + xhr.responseText);
        }
    });
}

function stopCalculation() {
    console.log('[INFO] 停止计算');
    
    $.post('/api/calculation/stop', function(response) {
        if (response.success) {
            stopStatusPolling();
            showSuccess('已发送停止信号');
        }
    });
}

function startStatusPolling() {
    if (statusCheckInterval) {
        clearInterval(statusCheckInterval);
    }
    
    statusCheckInterval = setInterval(updateStatus, 1000);
}

function stopStatusPolling() {
    if (statusCheckInterval) {
        clearInterval(statusCheckInterval);
        statusCheckInterval = null;
    }
    
    $('#startBtn').prop('disabled', false);
    $('#stopBtn').prop('disabled', true);
}

function updateStatus() {
    $.get('/api/calculation/status', function(response) {
        if (response.success) {
            const status = response.data;
            
            // 更新进度条
            const progress = status.progress || 0;
            $('#progressBar').css('width', progress + '%').text(progress + '%');
            
            // 更新状态
            $('#completedCount').text(status.completed_symbols || 0);
            $('#totalCount').text(status.total_symbols || 0);
            $('#currentSymbol').text(status.current_symbol || '-');
            $('#statusMessage').text(status.message || '');
            
            // 更新状态徽章
            const badge = $('#statusBadge');
            badge.removeClass('status-idle status-running status-completed status-error');
            
            if (status.is_running) {
                badge.addClass('status-running').text('运行中');
            } else if (progress === 100) {
                badge.addClass('status-completed').text('已完成');
                stopStatusPolling();
                showSuccess('计算完成！');
            } else {
                badge.addClass('status-idle').text('空闲');
            }
            
            // 显示错误
            if (status.errors && status.errors.length > 0) {
                const errorList = $('#errorList');
                errorList.empty();
                status.errors.forEach(err => {
                    errorList.append(`<li>${err}</li>`);
                });
                $('#errors').show();
            }
        }
    });
}

// ============= 因子值查看 =============

function viewFactorValues() {
    const symbol = ($('#viewSymbolSelect').val() || '').trim();
    const startTime = $('#viewStartTime').val();
    const endTime = $('#viewEndTime').val();
    
    if (!symbol) {
        showError('请选择标的');
        return;
    }
    
    console.log(`[INFO] 查询因子值: ${symbol}`);
    
    const selectedFactors = getSelectedFactors();
    const params = new URLSearchParams({
        symbol: symbol,
        start_time: startTime,
        end_time: endTime
    });
    
    selectedFactors.forEach(f => params.append('factor_names', f));
    
    $.get('/api/factor_values?' + params.toString(), function(response) {
        if (response.success) {
            renderFactorValues(response.data);
        } else {
            showError('查询失败: ' + response.message);
        }
    }).fail(function() {
        showError('查询失败');
    });
}

// ============= 单因子预览图 =============

function previewSingleFactor() {
    const symbol = ($('#viewSymbolSelect').val() || '').trim();
    const startTime = $('#viewStartTime').val();
    const endTime = $('#viewEndTime').val();
    const picked = ($('#viewFactorSelect').val() || '').trim();
    const selected = getSelectedFactors();
    if (!symbol) { showError('请选择标的'); return; }
    const factor = picked || (selected.length === 1 ? selected[0] : '');
    if (!factor) { showError('请选择因子'); return; }
    
    console.log(`[INFO] 预览请求: symbol=${symbol}, factor=${factor}, start=${startTime}, end=${endTime}`);
    
    $.ajax({
        url: '/api/factor/series',
        method: 'GET',
        data: {
            symbol: symbol,
            factor: factor,
            start: startTime,
            end: endTime,
            preview: true
        },
        success: function(resp) {
            console.log('[INFO] 预览响应:', resp);
            if (!resp.success) { 
                showError(resp.message || '预览失败'); 
                return; 
            }
            const data = resp.data || { timestamps: [], values: [] };
            if (!data.timestamps || data.timestamps.length === 0) {
                showError('该因子在选定时间窗无数据，请换标的/时间或检查数据库');
                return;
            }
            renderPreviewChart(data, factor);
        },
        error: function(xhr) { 
            console.error('[ERROR] 预览失败:', xhr);
            const msg = xhr.responseJSON?.message || xhr.statusText || '未知错误';
            showError('预览失败: ' + msg);
        }
    });
}

function renderPreviewChart(data, factorName) {
    console.log(`[INFO] 开始渲染图表: ${factorName}, 数据点: ${(data.values || []).length}`);
    const canvas = document.getElementById('previewChartCanvas');
    if (!canvas) {
        console.error('[ERROR] 画布元素 #previewChartCanvas 不存在');
        showError('画布未找到，请刷新页面');
        return;
    }
    const ctx = canvas.getContext('2d');
    if (previewChart) { 
        try {
            previewChart.destroy(); 
        } catch(e) {
            console.warn('销毁旧图表失败:', e);
        }
    }
    
    try {
        previewChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: data.timestamps || [],
                datasets: [{
                    label: factorName,
                    data: data.values || [],
                    borderColor: '#764ba2',
                    backgroundColor: 'rgba(118,75,162,0.15)',
                    borderWidth: 2,
                    pointRadius: 0,
                    tension: 0.2
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: false,
                scales: {
                    x: { display: true, ticks: { maxTicksLimit: 12 } },
                    y: { display: true }
                },
                plugins: {
                    legend: { display: true },
                    title: { display: true, text: `单因子预览: ${factorName} (${data.mode || 'L1'})` }
                }
            }
        });
        window.previewChart = previewChart;
        console.log('[SUCCESS] 图表渲染完成，实例:', previewChart);
    } catch (e) {
        console.error('[ERROR] Chart.js渲染失败:', e);
        showError('图表渲染失败: ' + e.message);
    }
}

function bindAutoPreview() {
    // 简化：仅在"预览单因子"按钮点击时触发，避免过度调用
    console.log('[INFO] 预览功能已就绪，请手动点击"预览单因子"按钮');
}

// ============= 因子查看：下拉加载标的 =============
function loadViewSymbols(days) {
    const d = days || 7;
    // 1) 先加载日期（优先DB，失败走MODULE5）
    loadViewDates().then(latest => {
        if (!latest) { return; }
        // 2) 若DB标的为空，使用MODULE5的当日标的
        $.get(`/api/symbols?days=${d}`, function(resp) {
            const list = (resp && resp.success && Array.isArray(resp.data)) ? resp.data : [];
            if (list.length > 0) {
                fillSymbolSelect(list);
                return;
            }
            // Fallback: MODULE5 symbols by selected/latest date
            const date = $('#viewDateSelect').val() || latest;
            $.get('/api/module5/symbols', { date }, function(r2) {
                const s = (r2 && r2.success && Array.isArray(r2.data)) ? r2.data : [];
                fillSymbolSelect(s);
            });
        });
    });
}

function loadViewDates() {
    const sel = $('#viewDateSelect');
    sel.empty();
    sel.append('<option value="">选择交易日期（从数据库加载）</option>');
    return new Promise(resolve => {
        // 优先从MODULE5获取日期列表（其实现稳定）
        $.get('/api/module5/dates', function(resp) {
            const dates = (resp && resp.success && Array.isArray(resp.data)) ? resp.data : [];
            dates.forEach(d => sel.append(`<option value="${d}">${d}</option>`));
            const latest = dates.length > 0 ? dates[0] : '';
            if (latest) {
                sel.val(latest);
                // 同步设置查询时间为交易时段
                setViewTimeRange(latest);
            }
            resolve(latest);
        }).fail(function() { resolve(''); });
    });
}

function bindViewDateChange() {
    $('#viewDateSelect').on('change', function() {
        const date = $(this).val();
        if (!date) return;
        setViewTimeRange(date);
        $.get('/api/module5/symbols', { date }, function(r2) {
            const s = (r2 && r2.success && Array.isArray(r2.data)) ? r2.data : [];
            fillSymbolSelect(s);
        });
    });
}

function fillSymbolSelect(list) {
    const sel = $('#viewSymbolSelect');
    sel.empty();
    sel.append('<option value="">从数据库加载的标的（下拉选择）</option>');
    (list || []).forEach(sym => sel.append(`<option value="${sym}">${sym}</option>`));
    // 自动选择第一个可用标的，减少空预览
    const first = (list || [])[0];
    if (first) sel.val(first);
}

function setViewTimeRange(dateStr) {
    // dateStr: YYYY-MM-DD
    const start = `${dateStr}T09:30`;
    const end = `${dateStr}T15:00`;
    $('#viewStartTime').val(start);
    $('#viewEndTime').val(end);
}
function renderFactorValues(data) {
    const container = $('#factorResults');
    container.empty();
    
    if (!data.timestamps || data.timestamps.length === 0) {
        container.append('<p class="text-warning text-center py-4"><i class="fas fa-info-circle"></i> 未找到数据</p>');
        return;
    }
    
    // 创建表格
    const table = $('<table class="table table-sm table-striped table-hover"></table>');
    
    // 表头
    const thead = $('<thead></thead>');
    const headerRow = $('<tr></tr>');
    headerRow.append('<th><i class="fas fa-clock"></i> 时间</th>');
    
    for (let factor in data.factors) {
        headerRow.append(`<th>${factor}</th>`);
    }
    thead.append(headerRow);
    table.append(thead);
    
    // 表体
    const tbody = $('<tbody></tbody>');
    for (let i = 0; i < Math.min(data.timestamps.length, 100); i++) {
        const row = $('<tr></tr>');
        row.append(`<td><small>${data.timestamps[i]}</small></td>`);
        
        for (let factor in data.factors) {
            const value = data.factors[factor][i];
            row.append(`<td>${value !== null && value !== undefined ? value.toFixed(4) : '-'}</td>`);
        }
        
        tbody.append(row);
    }
    table.append(tbody);
    
    container.append(table);
    
    const totalRecords = data.timestamps.length;
    const displayedRecords = Math.min(totalRecords, 100);
    container.append(`
        <p class="text-muted mt-2 text-center">
            <i class="fas fa-info-circle"></i> 
            显示 ${displayedRecords} / ${totalRecords} 条记录
            ${totalRecords > 100 ? '(仅显示前100条)' : ''}
        </p>
    `);
}

function openVisualization() {
    const symbol = ($('#viewSymbolSelect').val() || '').trim();
    const startTime = $('#viewStartTime').val();
    const endTime = $('#viewEndTime').val();
    const factors = getSelectedFactors().join(',');
    
    if (!symbol) {
        showError('请选择标的');
        return;
    }
    
    console.log(`[INFO] 打开可视化: ${symbol}`);
    
    // 构建MODULE5 URL
    $.get('/api/module5/url', {
        symbol: symbol,
        start_time: startTime,
        end_time: endTime,
        factors: factors
    }, function(response) {
        if (response.success) {
            const url = response.data.url;
            
            // 在模态框中显示
            $('#module5Frame').attr('src', url);
            const modal = new bootstrap.Modal(document.getElementById('visualizationModal'));
            modal.show();
            
            // 或者在新窗口打开
            // window.open(url, '_blank');
        }
    });
}

// ============= 辅助函数 =============

function insertCodeTemplate() {
    const template = `# 因子计算模板
import pandas as pd
import numpy as np

class MyFactor:
    def __init__(self, params=None):
        self.params = params or {}
        self.period = self.params.get('period', 5)
    
    def calculate(self, data):
        """
        计算因子值
        
        Args:
            data: DataFrame, 包含 timestamp, price, volume 等字段
        
        Returns:
            Series: 因子值序列
        """
        # 示例: 计算简单移动平均
        return data['price'].rolling(window=self.period).mean()
`;
    
    $('#factorFormula').val(template);
    showSuccess('已插入代码模板');
}

function showSuccess(message) {
    console.log(`[SUCCESS] ${message}`);
    // 可以集成 toastr 或其他通知库
    const short = String(message).substring(0, 200);
    alert(short + (message.length > 200 ? '...' : ''));
}

function showError(message) {
    console.error(`[ERROR] ${message}`);
    const short = String(message).substring(0, 200);
    alert('错误: ' + short + (message.length > 200 ? '...(详见控制台)' : ''));
}

// 导出到全局作用域
window.loadFactorDefinitions = loadFactorDefinitions;
window.showCreateFactorModal = showCreateFactorModal;
window.editFactor = editFactor;
window.deleteFactor = deleteFactor;
window.saveFactor = saveFactor;
window.toggleCategory = toggleCategory;
window.selectAllFactors = selectAllFactors;
window.deselectAllFactors = deselectAllFactors;
window.filterByDataSource = filterByDataSource;  // 新增
window.insertCodeTemplate = insertCodeTemplate;  // 新增
window.handleSymbolInput = handleSymbolInput;
window.removeSymbol = removeSymbol;
window.loadAvailableSymbols = loadAvailableSymbols;
window.loadModule2Symbols = loadModule2Symbols;
window.setToday = setToday;
window.setLast7Days = setLast7Days;
window.setLast30Days = setLast30Days;
window.startCalculation = startCalculation;
window.stopCalculation = stopCalculation;
window.viewFactorValues = viewFactorValues;
window.previewSingleFactor = previewSingleFactor;
window.openVisualization = openVisualization;

// 直达预览：从因子列表点击“查看”
function viewThisFactor(code) {
    try {
        // 切换到“因子查看”Tab
        const tabEl = document.querySelector('#view-tab');
        if (tabEl) {
            const tab = new bootstrap.Tab(tabEl);
            tab.show();
        }
        // 选择该因子
        $('#viewFactorSelect').val(code);
        // 若未选日期/标的，尝试选择第一项
        if (!$('#viewDateSelect').val()) {
            const first = $('#viewDateSelect option:eq(1)').val();
            if (first) {
                $('#viewDateSelect').val(first).trigger('change');
            }
        }
        if (!$('#viewSymbolSelect').val()) {
            const firstSym = $('#viewSymbolSelect option:eq(1)').val();
            if (firstSym) $('#viewSymbolSelect').val(firstSym);
        }
        // 触发预览
        setTimeout(previewSingleFactor, 150);
    } catch (e) {
        console.error('viewThisFactor error:', e);
        previewSingleFactor();
    }
}

window.viewThisFactor = viewThisFactor;

// ============= 智能批量计算 =============

let autoStatusPollingInterval = null;

async function startAutoCalculation() {
    const startDate = document.getElementById('autoStartDate').value;
    const endDate = document.getElementById('autoEndDate').value;
    const btn = document.getElementById('autoCalculateBtn');
    
    // 确认提示
    const dateRange = startDate && endDate 
        ? `${startDate} ~ ${endDate}` 
        : '最近7天';
    
    if (!confirm(`确定要计算 ${dateRange} 的所有标的因子吗？\n\n这可能需要几分钟时间。`)) {
        return;
    }
    
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> 计算中...';
    
    // 显示进度容器
    document.getElementById('autoProgressContainer').style.display = 'block';
    document.getElementById('autoCalculationStatus').style.display = 'none';
    
    try {
        const response = await fetch('/api/calculate/auto', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                start_date: startDate || null,
                end_date: endDate || null,
                factor_names: null  // 全部因子
            })
        });
        
        const data = await response.json();
        
        if (data.success) {
            showSuccess(
                `智能批量计算已启动！\n共 ${data.symbols_count} 个标的\n时间范围: ${data.time_range.start.substring(0,16)} ~ ${data.time_range.end.substring(0,16)}`
            );
            
            // 更新状态显示
            document.getElementById('autoTotalCount').textContent = data.symbols_count;
            document.getElementById('autoCompletedCount').textContent = '0';
            
            // 开始轮询状态
            startAutoStatusPolling();
        } else {
            showError('启动失败: ' + data.message);
            btn.disabled = false;
            btn.innerHTML = '<i class="fas fa-magic"></i> 一键智能计算';
            document.getElementById('autoProgressContainer').style.display = 'none';
            document.getElementById('autoCalculationStatus').style.display = 'block';
        }
    } catch (error) {
        showError('网络错误: ' + error.message);
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-magic"></i> 一键智能计算';
        document.getElementById('autoProgressContainer').style.display = 'none';
        document.getElementById('autoCalculationStatus').style.display = 'block';
    }
}

function startAutoStatusPolling() {
    if (autoStatusPollingInterval) {
        clearInterval(autoStatusPollingInterval);
    }
    
    pollAutoCalculationStatus();
    autoStatusPollingInterval = setInterval(pollAutoCalculationStatus, 2000);
}

async function pollAutoCalculationStatus() {
    try {
        const response = await fetch('/api/calculation/status');
        const data = await response.json();
        
        if (data.success && data.data) {
            const status = data.data;
            
            // 更新进度条
            const progressBar = document.getElementById('autoProgressBar');
            progressBar.style.width = status.progress + '%';
            progressBar.textContent = status.progress + '%';
            
            // 更新计数
            document.getElementById('autoCompletedCount').textContent = status.completed_symbols || 0;
            document.getElementById('autoTotalCount').textContent = status.total_symbols || 0;
            document.getElementById('autoCurrentSymbol').textContent = status.current_symbol || '-';
            document.getElementById('autoStatusMessage').textContent = status.message || '';
            
            // 更新状态徽章
            const badge = document.getElementById('autoStatusBadge');
            if (status.is_running) {
                badge.className = 'badge bg-primary';
                badge.textContent = '计算中';
            } else {
                badge.className = 'badge bg-success';
                badge.textContent = '已完成';
                
                // 停止轮询
                clearInterval(autoStatusPollingInterval);
                autoStatusPollingInterval = null;
                
                // 恢复按钮
                const btn = document.getElementById('autoCalculateBtn');
                if (btn) {
                    btn.disabled = false;
                    btn.innerHTML = '<i class="fas fa-magic"></i> 一键智能计算';
                }
                
                // 显示完成消息
                showSuccess(status.message);
            }
            
            // 显示错误（如果有）
            if (status.errors && status.errors.length > 0) {
                const errorContainer = document.getElementById('autoErrors');
                const errorList = document.getElementById('autoErrorList');
                errorContainer.style.display = 'block';
                errorList.innerHTML = '';
                status.errors.forEach(err => {
                    errorList.innerHTML += `<li>${err}</li>`;
                });
            } else {
                document.getElementById('autoErrors').style.display = 'none';
            }
        }
    } catch (error) {
        console.error('轮询状态失败:', error);
    }
}

// 导出到全局
window.startAutoCalculation = startAutoCalculation;

