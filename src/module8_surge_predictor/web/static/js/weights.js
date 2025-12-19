// weights.js - 因子权重调整界面

let currentWeights = null;
let currentFactorWeights = null;
let selectedProfile = null;
let optimizationStatusInterval = null;

// 18个因子的中文名称映射
const FACTOR_NAMES = {
    'InstantReturn': '瞬时涨幅',
    'Acceleration': '加速度',
    'PriceBreakout': '突破强度',
    'BigOrderInflow': '大单流入率',
    'VolumeConcentration': '量能聚集度',
    'VPDivergence': '量价背离度',
    'OrderEatingSpeed': '吃单速度',
    'OrderWallStability': '挂单墙稳定性',
    'BigOrderWithdraw': '大单撤离率',
    'FollowStrength': '跟风盘强度',
    'ChaseRisk': '追涨风险值',
    'PulseIntensity': '脉冲强度',
    'ExhaustionCounter': '衰竭计数器',
    'VWAP': 'VWAP',
    'BigOrderRatio': '大单占比',
    'VolumeImpulse': '量能脉冲',
    'RSI14': 'RSI14',
    'Momentum': '动量'
};

// 因子分组
const FACTOR_GROUPS = {
    'price_momentum': { name: '价格动能', factors: ['InstantReturn', 'Acceleration', 'PriceBreakout'] },
    'volume': { name: '量能特征', factors: ['BigOrderInflow', 'VolumeConcentration', 'VPDivergence'] },
    'order_flow': { name: '订单流', factors: ['OrderEatingSpeed', 'OrderWallStability', 'BigOrderWithdraw'] },
    'surge_factors': { name: '拉升专用', factors: ['PulseIntensity', 'ExhaustionCounter', 'VWAP', 'BigOrderRatio', 'VolumeImpulse', 'RSI14', 'Momentum'] },
    'sentiment': { name: '市场情绪', factors: ['FollowStrength', 'ChaseRisk'] }
};

// 页面加载时初始化
document.addEventListener('DOMContentLoaded', function() {
    loadCurrentWeights();
    loadProfiles();
});

// 加载当前权重配置
async function loadCurrentWeights() {
    try {
        const response = await fetch('/api/weights/current');
        const data = await response.json();
        
        if (data.status === 'success') {
            currentWeights = data;
            
            // 设置模式开关
            document.getElementById('useFactorWeights').checked = data.mode === 'factor_weights';
            
            // 显示对应的权重面板
            toggleWeightMode();
            
            // 加载因子权重详情
            if (data.mode === 'factor_weights') {
                await loadFactorWeights();
            } else {
                renderGroupWeights(data.weights, data.factor_groups);
            }
        }
    } catch (error) {
        console.error('加载权重配置失败:', error);
        alert('加载权重配置失败: ' + error.message);
    }
}

// 加载18个因子权重详情
async function loadFactorWeights() {
    try {
        const response = await fetch('/api/weights/factors');
        const data = await response.json();
        
        if (data.status === 'success') {
            currentFactorWeights = data;
            renderFactorWeights(data.factors, data.factor_groups);
        }
    } catch (error) {
        console.error('加载因子权重失败:', error);
    }
}

// 切换权重模式
function toggleWeightMode() {
    const useFactorWeights = document.getElementById('useFactorWeights').checked;
    const groupPanel = document.getElementById('groupWeightsPanel');
    const factorPanel = document.getElementById('factorWeightsPanel');
    
    if (useFactorWeights) {
        groupPanel.style.display = 'none';
        factorPanel.style.display = 'block';
        if (!currentFactorWeights) {
            loadFactorWeights();
        }
    } else {
        groupPanel.style.display = 'block';
        factorPanel.style.display = 'none';
        if (currentWeights && currentWeights.mode === 'group_weights') {
            renderGroupWeights(currentWeights.weights, currentWeights.factor_groups);
        }
    }
}

// 渲染因子组权重
function renderGroupWeights(weights, factorGroups) {
    const container = document.getElementById('groupWeightsContent');
    container.innerHTML = '';
    
    // 模型置信度
    const modelConfidence = weights.model_confidence || 0.5;
    container.innerHTML += `
        <div class="factor-item">
            <div class="factor-name">模型置信度</div>
            <input type="range" class="form-range flex-grow-1 mx-3" 
                   id="group_model_confidence" 
                   min="0" max="100" 
                   value="${modelConfidence * 100}" 
                   oninput="updateGroupWeight('model_confidence', this.value)">
            <div class="weight-value">${(modelConfidence * 100).toFixed(2)}%</div>
        </div>
    `;
    
    // 各因子组
    for (const [groupKey, groupName] of Object.entries(factorGroups)) {
        const weight = weights[groupKey] || 0;
        container.innerHTML += `
            <div class="factor-item">
                <div class="factor-name">${getGroupDisplayName(groupKey)}</div>
                <input type="range" class="form-range flex-grow-1 mx-3" 
                       id="group_${groupKey}" 
                       min="0" max="100" 
                       value="${weight * 100}" 
                       oninput="updateGroupWeight('${groupKey}', this.value)">
                <div class="weight-value" id="group_${groupKey}_value">${(weight * 100).toFixed(2)}%</div>
            </div>
        `;
    }
    
    updateGroupWeightTotal();
}

// 渲染18个因子权重
function renderFactorWeights(factors, factorGroups) {
    const container = document.getElementById('factorWeightsContent');
    container.innerHTML = '';
    
    // 按组分类显示
    for (const [groupKey, groupInfo] of Object.entries(FACTOR_GROUPS)) {
        const groupDiv = document.createElement('div');
        groupDiv.className = 'factor-card';
        groupDiv.innerHTML = `<div class="factor-group-title">${groupInfo.name}</div>`;
        
        // 该组的因子
        const groupFactors = factors.filter(f => f.group === groupKey);
        for (const factor of groupFactors) {
            const weight = factor.weight || 0;
            const factorDiv = document.createElement('div');
            factorDiv.className = 'factor-item';
            factorDiv.innerHTML = `
                <div class="factor-name">${FACTOR_NAMES[factor.name] || factor.name}</div>
                <input type="range" class="form-range flex-grow-1 mx-3" 
                       id="factor_${factor.name}" 
                       min="0" max="100" 
                       value="${weight * 100}" 
                       oninput="updateFactorWeight('${factor.name}', this.value)">
                <div class="weight-value" id="factor_${factor.name}_value">${(weight * 100).toFixed(2)}%</div>
            `;
            groupDiv.appendChild(factorDiv);
        }
        
        container.appendChild(groupDiv);
    }
    
    updateFactorWeightTotal();
}

// 更新因子组权重
function updateGroupWeight(groupKey, value) {
    const percent = parseFloat(value) / 100;
    document.getElementById(`group_${groupKey}_value`).textContent = `${percent.toFixed(2)}%`;
    updateGroupWeightTotal();
}

// 更新因子权重
function updateFactorWeight(factorName, value) {
    const percent = parseFloat(value) / 100;
    document.getElementById(`factor_${factorName}_value`).textContent = `${percent.toFixed(2)}%`;
    updateFactorWeightTotal();
}

// 更新模型置信度
function updateModelConfidence(value) {
    document.getElementById('modelConfidenceValue').textContent = `${value}%`;
    updateFactorWeightTotal();
}

// 更新组权重总和
function updateGroupWeightTotal() {
    const modelConfidence = parseFloat(document.getElementById('group_model_confidence').value) / 100;
    let total = modelConfidence;
    
    for (const groupKey of Object.keys(FACTOR_GROUPS)) {
        const slider = document.getElementById(`group_${groupKey}`);
        if (slider) {
            total += parseFloat(slider.value) / 100;
        }
    }
    
    document.getElementById('groupWeightTotal').textContent = total.toFixed(4);
}

// 更新因子权重总和
function updateFactorWeightTotal() {
    const modelConfidence = parseFloat(document.getElementById('modelConfidenceSlider').value) / 100;
    let total = 0;
    
    for (const factorName of Object.keys(FACTOR_NAMES)) {
        const slider = document.getElementById(`factor_${factorName}`);
        if (slider) {
            total += parseFloat(slider.value) / 100;
        }
    }
    
    document.getElementById('factorWeightTotal').textContent = total.toFixed(4);
}

// 保存组权重
async function saveGroupWeights() {
    const weights = {
        model_confidence: parseFloat(document.getElementById('group_model_confidence').value) / 100
    };
    
    for (const groupKey of Object.keys(FACTOR_GROUPS)) {
        const slider = document.getElementById(`group_${groupKey}`);
        if (slider) {
            weights[groupKey] = parseFloat(slider.value) / 100;
        }
    }
    
    try {
        const response = await fetch('/api/weights/set', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                group_weights: weights,
                use_factor_weights: false
            })
        });
        
        const data = await response.json();
        if (data.status === 'success') {
            alert('组权重保存成功！');
            loadCurrentWeights();
        } else {
            alert('保存失败: ' + data.message);
        }
    } catch (error) {
        alert('保存失败: ' + error.message);
    }
}

// 保存因子权重
async function saveFactorWeights() {
    const modelConfidence = parseFloat(document.getElementById('modelConfidenceSlider').value) / 100;
    const factorWeights = {
        model_confidence: modelConfidence
    };
    
    for (const factorName of Object.keys(FACTOR_NAMES)) {
        const slider = document.getElementById(`factor_${factorName}`);
        if (slider) {
            factorWeights[factorName] = parseFloat(slider.value) / 100;
        }
    }
    
    try {
        const response = await fetch('/api/weights/factors/set', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                factor_weights: factorWeights,
                model_confidence: modelConfidence
            })
        });
        
        const data = await response.json();
        if (data.status === 'success') {
            alert('因子权重保存成功！');
            loadCurrentWeights();
        } else {
            alert('保存失败: ' + data.message);
        }
    } catch (error) {
        alert('保存失败: ' + error.message);
    }
}

// 开始权重优化
async function startOptimization() {
    const date = document.getElementById('optimizationDate').value;
    const minScore = parseInt(document.getElementById('optimizationMinScore').value);
    
    if (!date) {
        alert('请选择训练日期');
        return;
    }
    
    try {
        const response = await fetch('/api/weights/optimize/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                date: date,
                min_score: minScore
            })
        });
        
        const data = await response.json();
        if (data.status === 'success') {
            document.getElementById('startOptimizationBtn').style.display = 'none';
            document.getElementById('stopOptimizationBtn').style.display = 'inline-block';
            document.getElementById('optimizationStatus').style.display = 'block';
            
            // 开始轮询状态
            startOptimizationStatusPolling();
        } else {
            alert('启动优化失败: ' + data.message);
        }
    } catch (error) {
        alert('启动优化失败: ' + error.message);
    }
}

// 停止权重优化
async function stopOptimization() {
    try {
        const response = await fetch('/api/weights/optimize/stop', {
            method: 'POST'
        });
        
        const data = await response.json();
        if (data.status === 'success') {
            document.getElementById('startOptimizationBtn').style.display = 'inline-block';
            document.getElementById('stopOptimizationBtn').style.display = 'none';
            
            if (optimizationStatusInterval) {
                clearInterval(optimizationStatusInterval);
                optimizationStatusInterval = null;
            }
        }
    } catch (error) {
        alert('停止优化失败: ' + error.message);
    }
}

// 轮询优化状态
function startOptimizationStatusPolling() {
    optimizationStatusInterval = setInterval(async () => {
        try {
            const response = await fetch('/api/weights/optimize/status');
            const data = await response.json();
            
            if (data.status === 'success') {
                const opt = data.optimization;
                document.getElementById('optimizationStatusText').textContent = opt.is_running ? '运行中' : '已完成';
                document.getElementById('optimizationProgress').textContent = 
                    `${opt.current_index || 0} / ${opt.total_symbols || 0}`;
                document.getElementById('optimizationCurrentSymbol').textContent = opt.current_symbol || '-';
                
                if (!opt.is_running) {
                    stopOptimizationStatusPolling();
                    loadProfiles(); // 刷新配比列表
                }
            }
        } catch (error) {
            console.error('获取优化状态失败:', error);
        }
    }, 2000);
}

function stopOptimizationStatusPolling() {
    if (optimizationStatusInterval) {
        clearInterval(optimizationStatusInterval);
        optimizationStatusInterval = null;
    }
}

// 加载配比列表
async function loadProfiles() {
    try {
        const response = await fetch('/api/weights/profiles');
        const data = await response.json();
        
        if (data.status === 'success') {
            const container = document.getElementById('profileList');
            container.innerHTML = '';
            
            if (data.profiles.length === 0) {
                container.innerHTML = '<div class="text-muted">暂无配比</div>';
                return;
            }
            
            for (const profile of data.profiles) {
                const div = document.createElement('div');
                div.className = 'profile-item';
                div.onclick = () => selectProfile(profile);
                div.innerHTML = `
                    <strong>${profile.date || profile.profile_name}</strong><br>
                    <small>创建时间: ${profile.created_at || '-'}</small><br>
                    <small>标的数量: ${profile.symbol_count || 0}</small>
                `;
                container.appendChild(div);
            }
        }
    } catch (error) {
        console.error('加载配比列表失败:', error);
    }
}

// 选择配比
function selectProfile(profile) {
    selectedProfile = profile;
    
    // 更新UI
    document.querySelectorAll('.profile-item').forEach(item => {
        item.classList.remove('active');
    });
    event.currentTarget.classList.add('active');
    
    // 显示配比信息
    const infoDiv = document.getElementById('selectedProfileInfo');
    infoDiv.innerHTML = `
        <div class="card">
            <div class="card-body">
                <h6>选中配比: ${profile.profile_name}</h6>
                <pre>${JSON.stringify(profile.weights, null, 2)}</pre>
            </div>
        </div>
    `;
}

// 应用选中配比
async function applySelectedProfile() {
    if (!selectedProfile) {
        alert('请先选择一个配比');
        return;
    }
    
    try {
        const response = await fetch(`/api/weights/profiles/${selectedProfile.profile_name}/apply`, {
            method: 'POST'
        });
        
        const data = await response.json();
        if (data.status === 'success') {
            alert('配比应用成功！');
            loadCurrentWeights();
        } else {
            alert('应用配比失败: ' + data.message);
        }
    } catch (error) {
        alert('应用配比失败: ' + error.message);
    }
}

// 删除选中配比
async function deleteSelectedProfile() {
    if (!selectedProfile) {
        alert('请先选择一个配比');
        return;
    }
    
    if (!confirm(`确定要删除配比 "${selectedProfile.profile_name}" 吗？`)) {
        return;
    }
    
    try {
        const response = await fetch(`/api/weights/profiles/${selectedProfile.profile_name}`, {
            method: 'DELETE'
        });
        
        const data = await response.json();
        if (data.status === 'success') {
            alert('配比删除成功！');
            selectedProfile = null;
            loadProfiles();
        } else {
            alert('删除配比失败: ' + data.message);
        }
    } catch (error) {
        alert('删除配比失败: ' + error.message);
    }
}

// 获取组显示名称
function getGroupDisplayName(groupKey) {
    const names = {
        'model_confidence': '模型置信度',
        'price_momentum': '价格动能',
        'volume': '量能特征',
        'order_flow': '订单流',
        'surge_factors': '拉升专用',
        'sentiment': '市场情绪'
    };
    return names[groupKey] || groupKey;
}

