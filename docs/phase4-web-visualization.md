# 第四阶段：Web可视化界面实现

## 阶段目标
实现Web可视化界面，包括配置管理、K线图展示、实时数据监控等功能，参考东方财富的maincharts设计风格。

## 实施时间
预计：5天

## 前置条件
- 前三阶段已完成（数据库、Tushare、jvQuant）
- 数据库中已有实时数据
- Flask环境已配置

## 功能清单

### 4.1 Web框架搭建
- [ ] Flask应用初始化
- [ ] 蓝图架构设计
- [ ] 静态资源管理
- [ ] 模板引擎配置
- [ ] CORS跨域设置

### 4.2 配置管理界面
- [ ] 配置查看页面
- [ ] 配置修改功能
- [ ] 标的选择界面
- [ ] 订阅级别设置
- [ ] 实时同步数据库

### 4.3 K线图可视化
- [ ] 参考东方财富maincharts
- [ ] ECharts集成
- [ ] 分时图展示
- [ ] 成交量柱状图
- [ ] 买卖档位展示

### 4.4 实时数据监控
- [ ] WebSocket推送服务
- [ ] 实时行情展示
- [ ] 数据刷新机制
- [ ] 性能优化

### 4.5 自定义因子展示
- [ ] 因子选择器
- [ ] 多因子图表
- [ ] 因子计算展示
- [ ] 交互式操作

## 详细实现步骤

### 步骤1：Flask应用架构
```python
# src/web/app.py
from flask import Flask, render_template, jsonify
from flask_cors import CORS
import os
import logging
from datetime import datetime

def create_app(config_name='development'):
    """创建Flask应用"""
    app = Flask(__name__, 
                static_folder='static',
                template_folder='templates')
    
    # 配置
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key')
    app.config['JSON_AS_ASCII'] = False  # 支持中文
    
    # CORS设置
    CORS(app, resources={
        r"/api/*": {
            "origins": ["http://localhost:*", "http://127.0.0.1:*"],
            "methods": ["GET", "POST", "PUT", "DELETE"],
            "allow_headers": ["Content-Type", "Authorization"]
        }
    })
    
    # 注册蓝图
    from .blueprints import register_blueprints
    register_blueprints(app)
    
    # 错误处理
    @app.errorhandler(404)
    def not_found(error):
        if request.path.startswith('/api/'):
            return jsonify({'error': 'API endpoint not found'}), 404
        return render_template('404.html'), 404
    
    @app.errorhandler(500)
    def internal_error(error):
        app.logger.error(f"Internal error: {error}")
        if request.path.startswith('/api/'):
            return jsonify({'error': 'Internal server error'}), 500
        return render_template('500.html'), 500
    
    # 日志配置
    if not app.debug:
        file_handler = logging.FileHandler('logs/web_app.log')
        file_handler.setFormatter(logging.Formatter(
            '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'
        ))
        file_handler.setLevel(logging.INFO)
        app.logger.addHandler(file_handler)
        app.logger.setLevel(logging.INFO)
        app.logger.info('Flask application startup')
    
    return app

# src/web/blueprints.py
def register_blueprints(app):
    """注册所有蓝图"""
    from .views import main_bp
    from .api import api_bp
    from .config import config_bp
    from .visualization import vis_bp
    from .realtime import realtime_bp
    
    app.register_blueprint(main_bp)
    app.register_blueprint(api_bp, url_prefix='/api/v1')
    app.register_blueprint(config_bp, url_prefix='/config')
    app.register_blueprint(vis_bp, url_prefix='/visualization')
    app.register_blueprint(realtime_bp, url_prefix='/realtime')
```

### 步骤2：基础页面模板
```html
<!-- src/web/templates/base.html -->
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{% block title %}可转债量化交易系统{% endblock %}</title>
    
    <!-- Bootstrap CSS -->
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap@5.1.3/dist/css/bootstrap.min.css">
    
    <!-- Font Awesome -->
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/font-awesome@4.7.0/css/font-awesome.min.css">
    
    <!-- 自定义CSS -->
    <link rel="stylesheet" href="{{ url_for('static', filename='css/style.css') }}">
    
    {% block extra_css %}{% endblock %}
</head>
<body>
    <!-- 导航栏 -->
    <nav class="navbar navbar-expand-lg navbar-dark bg-dark">
        <div class="container-fluid">
            <a class="navbar-brand" href="/">
                <i class="fa fa-line-chart"></i> 可转债量化系统
            </a>
            <button class="navbar-toggler" type="button" data-bs-toggle="collapse" data-bs-target="#navbarNav">
                <span class="navbar-toggler-icon"></span>
            </button>
            <div class="collapse navbar-collapse" id="navbarNav">
                <ul class="navbar-nav ms-auto">
                    <li class="nav-item">
                        <a class="nav-link {% if request.endpoint == 'main.index' %}active{% endif %}" href="/">
                            <i class="fa fa-home"></i> 首页
                        </a>
                    </li>
                    <li class="nav-item">
                        <a class="nav-link {% if 'config' in request.endpoint %}active{% endif %}" href="/config">
                            <i class="fa fa-cog"></i> 配置管理
                        </a>
                    </li>
                    <li class="nav-item">
                        <a class="nav-link {% if 'visualization' in request.endpoint %}active{% endif %}" href="/visualization">
                            <i class="fa fa-bar-chart"></i> 数据可视化
                        </a>
                    </li>
                    <li class="nav-item">
                        <a class="nav-link {% if 'realtime' in request.endpoint %}active{% endif %}" href="/realtime">
                            <i class="fa fa-bolt"></i> 实时监控
                        </a>
                    </li>
                </ul>
            </div>
        </div>
    </nav>
    
    <!-- 主内容区 -->
    <main class="container-fluid mt-3">
        {% with messages = get_flashed_messages(with_categories=true) %}
            {% if messages %}
                {% for category, message in messages %}
                    <div class="alert alert-{{ category }} alert-dismissible fade show" role="alert">
                        {{ message }}
                        <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
                    </div>
                {% endfor %}
            {% endif %}
        {% endwith %}
        
        {% block content %}{% endblock %}
    </main>
    
    <!-- jQuery -->
    <script src="https://cdn.jsdelivr.net/npm/jquery@3.6.0/dist/jquery.min.js"></script>
    
    <!-- Bootstrap JS -->
    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.1.3/dist/js/bootstrap.bundle.min.js"></script>
    
    <!-- 自定义JS -->
    <script src="{{ url_for('static', filename='js/main.js') }}"></script>
    
    {% block extra_js %}{% endblock %}
</body>
</html>
```

### 步骤3：配置管理界面
```python
# src/web/config/views.py
from flask import Blueprint, render_template, request, jsonify, flash, redirect, url_for
from datetime import datetime
import json

config_bp = Blueprint('config', __name__)

@config_bp.route('/')
def index():
    """配置管理首页"""
    return render_template('config/index.html')

@config_bp.route('/api/current')
def get_current_config():
    """获取当前配置"""
    try:
        # 获取最新的配置
        with db_manager.get_db_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT level1_date, config_max_symbols, 
                       config_subscription_levels, config_hot_threshold
                FROM market_data
                WHERE level2_symbol = 'CONFIG' AND level3_type = 'CONFIG'
                ORDER BY level1_date DESC
                LIMIT 1
            """)
            
            row = cursor.fetchone()
            
            if row:
                return jsonify({
                    'status': 'success',
                    'data': {
                        'date': row[0].strftime('%Y-%m-%d'),
                        'max_symbols': row[1],
                        'subscription_levels': json.loads(row[2]),
                        'hot_threshold': float(row[3])
                    }
                })
            else:
                return jsonify({
                    'status': 'success',
                    'data': {
                        'date': datetime.now().strftime('%Y-%m-%d'),
                        'max_symbols': 2,
                        'subscription_levels': ['L1', 'L2', 'L10'],
                        'hot_threshold': 0.0
                    }
                })
                
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@config_bp.route('/api/update', methods=['POST'])
def update_config():
    """更新配置"""
    try:
        data = request.get_json()
        
        # 验证数据
        if not all(k in data for k in ['max_symbols', 'subscription_levels', 'hot_threshold']):
            return jsonify({'status': 'error', 'message': '缺少必要参数'}), 400
            
        # 保存到数据库
        with db_manager.get_db_connection() as conn:
            cursor = conn.cursor()
            
            trade_date = datetime.now().date()
            
            cursor.execute("""
                INSERT INTO market_data (
                    level1_date, level2_symbol, level3_type, level4_seq,
                    config_max_symbols, config_subscription_levels, config_hot_threshold,
                    created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (level1_date, level2_symbol, level3_type, level4_seq)
                DO UPDATE SET
                    config_max_symbols = EXCLUDED.config_max_symbols,
                    config_subscription_levels = EXCLUDED.config_subscription_levels,
                    config_hot_threshold = EXCLUDED.config_hot_threshold,
                    updated_at = EXCLUDED.updated_at
            """, (
                trade_date, 'CONFIG', 'CONFIG', 1,
                data['max_symbols'],
                json.dumps(data['subscription_levels']),
                data['hot_threshold'],
                datetime.now(), datetime.now()
            ))
            
            conn.commit()
            
        return jsonify({'status': 'success', 'message': '配置更新成功'})
        
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@config_bp.route('/symbols')
def symbols_page():
    """标的管理页面"""
    return render_template('config/symbols.html')

@config_bp.route('/api/symbols')
def get_symbols():
    """获取标的列表"""
    try:
        date_str = request.args.get('date', datetime.now().strftime('%Y-%m-%d'))
        trade_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        
        with db_manager.get_db_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute("""
                SELECT level2_symbol, symbol_name, hot_value, 
                       latest_price, change_rate, volume, turnover
                FROM market_data
                WHERE level1_date = %s AND level3_type = 'INFO'
                ORDER BY hot_value DESC
            """, (trade_date,))
            
            symbols = []
            for row in cursor.fetchall():
                symbols.append({
                    'symbol': row[0],
                    'name': row[1],
                    'hot_value': float(row[2]) if row[2] else 0,
                    'latest_price': float(row[3]) if row[3] else 0,
                    'change_rate': float(row[4]) if row[4] else 0,
                    'volume': int(row[5]) if row[5] else 0,
                    'turnover': float(row[6]) if row[6] else 0
                })
                
        return jsonify({'status': 'success', 'data': symbols})
        
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500
```

```html
<!-- src/web/templates/config/index.html -->
{% extends "base.html" %}
{% block title %}配置管理 - 可转债量化交易系统{% endblock %}

{% block content %}
<div class="row">
    <div class="col-12">
        <h2><i class="fa fa-cog"></i> 配置管理</h2>
        <hr>
    </div>
</div>

<div class="row">
    <!-- 当前配置 -->
    <div class="col-md-6">
        <div class="card">
            <div class="card-header">
                <h5><i class="fa fa-info-circle"></i> 当前配置</h5>
            </div>
            <div class="card-body">
                <div id="current-config">
                    <div class="text-center">
                        <div class="spinner-border" role="status">
                            <span class="visually-hidden">加载中...</span>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>
    
    <!-- 修改配置 -->
    <div class="col-md-6">
        <div class="card">
            <div class="card-header">
                <h5><i class="fa fa-edit"></i> 修改配置</h5>
            </div>
            <div class="card-body">
                <form id="config-form">
                    <div class="mb-3">
                        <label for="max_symbols" class="form-label">最大标的数量</label>
                        <input type="number" class="form-control" id="max_symbols" 
                               min="1" max="100" value="2" required>
                        <div class="form-text">选择热度最高的标的数量</div>
                    </div>
                    
                    <div class="mb-3">
                        <label class="form-label">订阅级别</label>
                        <div class="form-check">
                            <input class="form-check-input" type="checkbox" value="L1" 
                                   id="level_l1" checked>
                            <label class="form-check-label" for="level_l1">
                                L1 - 5档行情
                            </label>
                        </div>
                        <div class="form-check">
                            <input class="form-check-input" type="checkbox" value="L2" 
                                   id="level_l2" checked>
                            <label class="form-check-label" for="level_l2">
                                L2 - 逐笔成交
                            </label>
                        </div>
                        <div class="form-check">
                            <input class="form-check-input" type="checkbox" value="L10" 
                                   id="level_l10" checked>
                            <label class="form-check-label" for="level_l10">
                                L10 - 10档行情
                            </label>
                        </div>
                    </div>
                    
                    <div class="mb-3">
                        <label for="hot_threshold" class="form-label">热度阈值</label>
                        <input type="number" class="form-control" id="hot_threshold" 
                               min="0" max="100" step="0.1" value="0" required>
                        <div class="form-text">只选择热度值高于此阈值的标的</div>
                    </div>
                    
                    <button type="submit" class="btn btn-primary">
                        <i class="fa fa-save"></i> 保存配置
                    </button>
                </form>
            </div>
        </div>
    </div>
</div>

<div class="row mt-4">
    <div class="col-12">
        <div class="card">
            <div class="card-header">
                <h5><i class="fa fa-list"></i> 快捷操作</h5>
            </div>
            <div class="card-body">
                <a href="/config/symbols" class="btn btn-outline-primary">
                    <i class="fa fa-th-list"></i> 标的管理
                </a>
                <button class="btn btn-outline-success" onclick="refreshData()">
                    <i class="fa fa-refresh"></i> 刷新数据
                </button>
                <button class="btn btn-outline-warning" onclick="testConnection()">
                    <i class="fa fa-plug"></i> 测试连接
                </button>
            </div>
        </div>
    </div>
</div>

<script>
// 加载当前配置
function loadCurrentConfig() {
    $.get('/config/api/current', function(response) {
        if (response.status === 'success') {
            const config = response.data;
            
            $('#current-config').html(`
                <table class="table table-sm">
                    <tr>
                        <th>配置日期：</th>
                        <td>${config.date}</td>
                    </tr>
                    <tr>
                        <th>最大标的数：</th>
                        <td>${config.max_symbols}</td>
                    </tr>
                    <tr>
                        <th>订阅级别：</th>
                        <td>${config.subscription_levels.join(', ')}</td>
                    </tr>
                    <tr>
                        <th>热度阈值：</th>
                        <td>${config.hot_threshold}</td>
                    </tr>
                </table>
            `);
            
            // 更新表单
            $('#max_symbols').val(config.max_symbols);
            $('#hot_threshold').val(config.hot_threshold);
            
            // 更新复选框
            $('input[type="checkbox"]').prop('checked', false);
            config.subscription_levels.forEach(level => {
                $(`#level_${level.toLowerCase()}`).prop('checked', true);
            });
        }
    });
}

// 保存配置
$('#config-form').submit(function(e) {
    e.preventDefault();
    
    const levels = [];
    $('input[type="checkbox"]:checked').each(function() {
        levels.push($(this).val());
    });
    
    const data = {
        max_symbols: parseInt($('#max_symbols').val()),
        subscription_levels: levels,
        hot_threshold: parseFloat($('#hot_threshold').val())
    };
    
    $.ajax({
        url: '/config/api/update',
        method: 'POST',
        contentType: 'application/json',
        data: JSON.stringify(data),
        success: function(response) {
            if (response.status === 'success') {
                alert('配置保存成功！');
                loadCurrentConfig();
            } else {
                alert('保存失败：' + response.message);
            }
        },
        error: function() {
            alert('保存失败，请稍后重试');
        }
    });
});

// 页面加载时
$(document).ready(function() {
    loadCurrentConfig();
});
</script>
{% endblock %}
```

### 步骤4：K线图可视化（参考东方财富）
```html
<!-- src/web/templates/visualization/kline.html -->
{% extends "base.html" %}
{% block title %}K线图 - 可转债量化交易系统{% endblock %}

{% block extra_css %}
<style>
/* 参考东方财富的maincharts样式 */
.maincharts {
    background: #fff;
    border: 1px solid #e5e5e5;
    border-radius: 4px;
    padding: 0;
}

.chart-header {
    background: linear-gradient(to bottom, #f8f8f8, #efefef);
    border-bottom: 1px solid #e5e5e5;
    padding: 10px 15px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.chart-title {
    font-size: 16px;
    font-weight: bold;
    color: #333;
}

.chart-info {
    display: flex;
    gap: 20px;
    font-size: 14px;
}

.price-up { color: #f00; }
.price-down { color: #090; }
.price-flat { color: #666; }

.chart-controls {
    background: #f5f5f5;
    border-bottom: 1px solid #e5e5e5;
    padding: 8px 15px;
    display: flex;
    gap: 15px;
    align-items: center;
}

.chart-btn {
    padding: 4px 12px;
    border: 1px solid #ddd;
    background: #fff;
    cursor: pointer;
    font-size: 13px;
    border-radius: 3px;
}

.chart-btn:hover {
    background: #f0f0f0;
}

.chart-btn.active {
    background: #1e90ff;
    color: #fff;
    border-color: #1e90ff;
}

.chart-container {
    height: 500px;
    padding: 10px;
}

.volume-container {
    height: 150px;
    padding: 0 10px 10px;
}

.order-book {
    background: #f9f9f9;
    border-left: 1px solid #e5e5e5;
}

.order-book-header {
    background: #f0f0f0;
    padding: 8px 10px;
    font-weight: bold;
    border-bottom: 1px solid #e5e5e5;
}

.order-book-row {
    display: flex;
    padding: 4px 10px;
    font-size: 13px;
    border-bottom: 1px solid #eee;
}

.order-book-row.bid {
    background: #fff5f5;
}

.order-book-row.ask {
    background: #f5fff5;
}
</style>
{% endblock %}

{% block content %}
<div class="row">
    <div class="col-12">
        <!-- 标的选择 -->
        <div class="mb-3">
            <select id="symbol-select" class="form-select" style="width: 200px; display: inline-block;">
                <option value="">请选择标的...</option>
            </select>
            <input type="date" id="date-select" class="form-control" 
                   style="width: 150px; display: inline-block; margin-left: 10px;"
                   value="{{ today }}">
        </div>
        
        <!-- 主图表区域 -->
        <div class="maincharts">
            <!-- 图表头部 -->
            <div class="chart-header">
                <div class="chart-title">
                    <span id="symbol-name">--</span>
                    <span id="symbol-code" class="text-muted">--</span>
                </div>
                <div class="chart-info">
                    <div>
                        最新：<span id="latest-price" class="price-flat">--</span>
                    </div>
                    <div>
                        涨跌：<span id="change-rate" class="price-flat">--</span>
                    </div>
                    <div>
                        成交量：<span id="volume">--</span>
                    </div>
                    <div>
                        成交额：<span id="turnover">--</span>
                    </div>
                </div>
            </div>
            
            <!-- 控制按钮 -->
            <div class="chart-controls">
                <span>周期：</span>
                <div class="chart-btn active" data-period="1min">1分钟</div>
                <div class="chart-btn" data-period="5min">5分钟</div>
                <div class="chart-btn" data-period="15min">15分钟</div>
                <div class="chart-btn" data-period="30min">30分钟</div>
                <div class="chart-btn" data-period="60min">60分钟</div>
                
                <span style="margin-left: 20px;">类型：</span>
                <div class="chart-btn active" data-type="line">分时</div>
                <div class="chart-btn" data-type="candle">K线</div>
                
                <button class="btn btn-sm btn-primary ms-auto" onclick="refreshChart()">
                    <i class="fa fa-refresh"></i> 刷新
                </button>
            </div>
            
            <div class="row g-0">
                <!-- K线图 -->
                <div class="col-md-9">
                    <div id="price-chart" class="chart-container"></div>
                    <div id="volume-chart" class="volume-container"></div>
                </div>
                
                <!-- 买卖档位 -->
                <div class="col-md-3 order-book">
                    <div class="order-book-header">买卖五档</div>
                    <div id="order-book-content">
                        <!-- 动态生成 -->
                    </div>
                </div>
            </div>
        </div>
    </div>
</div>

<!-- 自定义因子面板 -->
<div class="row mt-4">
    <div class="col-12">
        <div class="card">
            <div class="card-header">
                <h5>技术指标</h5>
            </div>
            <div class="card-body">
                <div class="form-check form-check-inline">
                    <input class="form-check-input indicator-check" type="checkbox" 
                           id="ma5" value="ma5">
                    <label class="form-check-label" for="ma5">MA5</label>
                </div>
                <div class="form-check form-check-inline">
                    <input class="form-check-input indicator-check" type="checkbox" 
                           id="ma10" value="ma10">
                    <label class="form-check-label" for="ma10">MA10</label>
                </div>
                <div class="form-check form-check-inline">
                    <input class="form-check-input indicator-check" type="checkbox" 
                           id="ma20" value="ma20">
                    <label class="form-check-label" for="ma20">MA20</label>
                </div>
                <div class="form-check form-check-inline">
                    <input class="form-check-input indicator-check" type="checkbox" 
                           id="volume_ma" value="volume_ma">
                    <label class="form-check-label" for="volume_ma">成交量均线</label>
                </div>
                <div class="form-check form-check-inline">
                    <input class="form-check-input indicator-check" type="checkbox" 
                           id="macd" value="macd">
                    <label class="form-check-label" for="macd">MACD</label>
                </div>
                <div class="form-check form-check-inline">
                    <input class="form-check-input indicator-check" type="checkbox" 
                           id="rsi" value="rsi">
                    <label class="form-check-label" for="rsi">RSI</label>
                </div>
            </div>
        </div>
    </div>
</div>

<!-- 指标图表区域 -->
<div id="indicator-charts" class="row mt-3">
    <!-- 动态生成 -->
</div>

{% endblock %}

{% block extra_js %}
<!-- ECharts -->
<script src="https://cdn.jsdelivr.net/npm/echarts@5.4.3/dist/echarts.min.js"></script>

<script>
// 全局变量
let priceChart = null;
let volumeChart = null;
let currentSymbol = '';
let currentPeriod = '1min';
let currentType = 'line';
let chartData = null;

// 初始化图表
function initCharts() {
    priceChart = echarts.init(document.getElementById('price-chart'));
    volumeChart = echarts.init(document.getElementById('volume-chart'));
    
    // 设置图表基础配置
    const baseOption = {
        animation: false,
        grid: {
            left: '10',
            right: '10',
            top: '10',
            bottom: '30'
        },
        xAxis: {
            type: 'category',
            boundaryGap: false,
            axisLine: { lineStyle: { color: '#8392A5' } }
        },
        yAxis: {
            scale: true,
            axisLine: { lineStyle: { color: '#8392A5' } },
            splitLine: { show: true }
        },
        dataZoom: [
            {
                type: 'inside',
                start: 80,
                end: 100
            }
        ]
    };
    
    priceChart.setOption(baseOption);
    volumeChart.setOption({
        ...baseOption,
        grid: {
            ...baseOption.grid,
            top: '10',
            bottom: '30'
        }
    });
}

// 加载标的列表
function loadSymbols() {
    const date = $('#date-select').val();
    
    $.get(`/config/api/symbols?date=${date}`, function(response) {
        if (response.status === 'success') {
            const select = $('#symbol-select');
            select.empty();
            select.append('<option value="">请选择标的...</option>');
            
            response.data.forEach(symbol => {
                select.append(`<option value="${symbol.symbol}">${symbol.name} (${symbol.symbol})</option>`);
            });
        }
    });
}

// 加载K线数据
function loadChartData() {
    if (!currentSymbol) return;
    
    const date = $('#date-select').val();
    
    $.get(`/api/v1/kline/${currentSymbol}`, {
        date: date,
        period: currentPeriod,
        type: currentType
    }, function(response) {
        if (response.status === 'success') {
            chartData = response.data;
            updateCharts();
            updateOrderBook();
        }
    });
}

// 更新图表
function updateCharts() {
    if (!chartData) return;
    
    // 更新头部信息
    $('#symbol-name').text(chartData.name);
    $('#symbol-code').text(chartData.symbol);
    $('#latest-price').text(chartData.latest_price.toFixed(2));
    $('#change-rate').text(`${chartData.change_rate > 0 ? '+' : ''}${chartData.change_rate.toFixed(2)}%`);
    $('#volume').text((chartData.volume / 10000).toFixed(2) + '万');
    $('#turnover').text((chartData.turnover / 100000000).toFixed(2) + '亿');
    
    // 设置价格颜色
    const priceClass = chartData.change_rate > 0 ? 'price-up' : 
                      chartData.change_rate < 0 ? 'price-down' : 'price-flat';
    $('#latest-price, #change-rate').removeClass('price-up price-down price-flat').addClass(priceClass);
    
    // 更新价格图表
    const priceOption = {
        xAxis: {
            data: chartData.times
        },
        yAxis: {
            min: function(value) {
                return (value.min * 0.98).toFixed(2);
            },
            max: function(value) {
                return (value.max * 1.02).toFixed(2);
            }
        },
        series: [{
            name: '价格',
            type: currentType === 'line' ? 'line' : 'candlestick',
            data: currentType === 'line' ? chartData.prices : chartData.ohlc,
            smooth: true,
            lineStyle: {
                width: 2,
                color: '#1e90ff'
            },
            areaStyle: {
                color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{
                    offset: 0,
                    color: 'rgba(30, 144, 255, 0.3)'
                }, {
                    offset: 1,
                    color: 'rgba(30, 144, 255, 0.1)'
                }])
            }
        }],
        tooltip: {
            trigger: 'axis',
            axisPointer: {
                type: 'cross'
            }
        }
    };
    
    priceChart.setOption(priceOption);
    
    // 更新成交量图表
    const volumeOption = {
        xAxis: {
            data: chartData.times
        },
        yAxis: {
            splitNumber: 2
        },
        series: [{
            name: '成交量',
            type: 'bar',
            data: chartData.volumes,
            itemStyle: {
                color: function(params) {
                    return params.dataIndex > 0 && 
                           chartData.prices[params.dataIndex] >= chartData.prices[params.dataIndex - 1] 
                           ? '#f00' : '#090';
                }
            }
        }]
    };
    
    volumeChart.setOption(volumeOption);
    
    // 联动
    echarts.connect([priceChart, volumeChart]);
}

// 更新买卖档位
function updateOrderBook() {
    if (!chartData || !chartData.order_book) return;
    
    let html = '';
    
    // 卖五档（倒序）
    for (let i = 4; i >= 0; i--) {
        const ask = chartData.order_book.ask[i];
        html += `
            <div class="order-book-row ask">
                <span>卖${5-i}</span>
                <span class="text-end flex-grow-1">${ask.price.toFixed(2)}</span>
                <span class="text-end" style="width: 80px;">${ask.quantity}</span>
            </div>
        `;
    }
    
    // 分隔线
    html += '<div style="border-top: 2px solid #333; margin: 5px 0;"></div>';
    
    // 买五档
    for (let i = 0; i < 5; i++) {
        const bid = chartData.order_book.bid[i];
        html += `
            <div class="order-book-row bid">
                <span>买${i+1}</span>
                <span class="text-end flex-grow-1">${bid.price.toFixed(2)}</span>
                <span class="text-end" style="width: 80px;">${bid.quantity}</span>
            </div>
        `;
    }
    
    $('#order-book-content').html(html);
}

// 事件处理
$('#symbol-select').change(function() {
    currentSymbol = $(this).val();
    if (currentSymbol) {
        loadChartData();
    }
});

$('#date-select').change(function() {
    loadSymbols();
    if (currentSymbol) {
        loadChartData();
    }
});

$('.chart-btn[data-period]').click(function() {
    $('.chart-btn[data-period]').removeClass('active');
    $(this).addClass('active');
    currentPeriod = $(this).data('period');
    loadChartData();
});

$('.chart-btn[data-type]').click(function() {
    $('.chart-btn[data-type]').removeClass('active');
    $(this).addClass('active');
    currentType = $(this).data('type');
    loadChartData();
});

// 技术指标
$('.indicator-check').change(function() {
    const indicator = $(this).val();
    const checked = $(this).is(':checked');
    
    if (checked) {
        addIndicator(indicator);
    } else {
        removeIndicator(indicator);
    }
});

// 刷新图表
function refreshChart() {
    loadChartData();
}

// 页面加载
$(document).ready(function() {
    // 设置默认日期为今天
    $('#date-select').val(new Date().toISOString().split('T')[0]);
    
    initCharts();
    loadSymbols();
    
    // 窗口大小改变时重绘
    $(window).resize(function() {
        priceChart.resize();
        volumeChart.resize();
    });
});
</script>
{% endblock %}
```

### 步骤5：实时数据监控
```python
# src/web/realtime/views.py
from flask import Blueprint, render_template
from flask_socketio import emit, join_room, leave_room

realtime_bp = Blueprint('realtime', __name__)

@realtime_bp.route('/')
def monitor():
    """实时监控页面"""
    return render_template('realtime/monitor.html')

# src/web/realtime/websocket.py
from flask_socketio import SocketIO, emit
import threading
import time
import json

socketio = SocketIO(cors_allowed_origins="*")

class RealtimeDataPusher:
    """实时数据推送器"""
    
    def __init__(self, socketio, db_manager, cache):
        self.socketio = socketio
        self.db = db_manager
        self.cache = cache
        self.is_running = False
        self.subscribed_clients = {}
        
    def start(self):
        """启动推送服务"""
        self.is_running = True
        thread = threading.Thread(target=self._push_loop)
        thread.daemon = True
        thread.start()
        
    def _push_loop(self):
        """推送循环"""
        while self.is_running:
            try:
                # 获取所有订阅的标的
                all_symbols = set()
                for symbols in self.subscribed_clients.values():
                    all_symbols.update(symbols)
                
                if all_symbols:
                    # 获取实时数据
                    realtime_data = self._get_realtime_data(all_symbols)
                    
                    # 推送给相关客户端
                    for client_id, symbols in self.subscribed_clients.items():
                        client_data = {
                            symbol: realtime_data[symbol] 
                            for symbol in symbols 
                            if symbol in realtime_data
                        }
                        
                        if client_data:
                            self.socketio.emit('realtime_update', {
                                'timestamp': time.time(),
                                'data': client_data
                            }, room=client_id)
                
                time.sleep(0.5)  # 500ms推送一次
                
            except Exception as e:
                print(f"推送数据失败: {e}")
                time.sleep(1)
                
    def _get_realtime_data(self, symbols):
        """获取实时数据"""
        data = {}
        
        for symbol in symbols:
            # 先从缓存获取
            cached = self.cache.get_realtime_data(symbol)
            
            if cached:
                data[symbol] = cached
            else:
                # 从数据库获取最新数据
                latest = self._get_latest_from_db(symbol)
                if latest:
                    data[symbol] = latest
                    # 更新缓存
                    self.cache.set_realtime_data(symbol, latest)
                    
        return data
```

```html
<!-- src/web/templates/realtime/monitor.html -->
{% extends "base.html" %}
{% block title %}实时监控 - 可转债量化交易系统{% endblock %}

{% block extra_css %}
<style>
.monitor-card {
    transition: all 0.3s ease;
    cursor: pointer;
    margin-bottom: 15px;
}

.monitor-card:hover {
    transform: translateY(-2px);
    box-shadow: 0 4px 8px rgba(0,0,0,0.1);
}

.price-cell {
    font-size: 20px;
    font-weight: bold;
}

.change-cell {
    font-size: 16px;
}

.volume-bar {
    height: 4px;
    background: #e0e0e0;
    border-radius: 2px;
    overflow: hidden;
    margin-top: 5px;
}

.volume-fill {
    height: 100%;
    background: #1e90ff;
    transition: width 0.3s ease;
}

.lift-indicator {
    position: absolute;
    top: 10px;
    right: 10px;
    padding: 2px 8px;
    border-radius: 12px;
    font-size: 12px;
    font-weight: bold;
}

.lift-high { background: #ff4444; color: white; }
.lift-medium { background: #ffaa00; color: white; }
.lift-low { background: #00aa00; color: white; }

.realtime-stats {
    display: flex;
    gap: 20px;
    margin-bottom: 20px;
}

.stat-item {
    flex: 1;
    text-align: center;
    padding: 15px;
    background: #f8f9fa;
    border-radius: 8px;
}

.stat-value {
    font-size: 24px;
    font-weight: bold;
    color: #333;
}

.stat-label {
    font-size: 14px;
    color: #666;
    margin-top: 5px;
}
</style>
{% endblock %}

{% block content %}
<div class="row">
    <div class="col-12">
        <h2><i class="fa fa-bolt"></i> 实时监控</h2>
        <hr>
    </div>
</div>

<!-- 实时统计 -->
<div class="realtime-stats">
    <div class="stat-item">
        <div class="stat-value" id="total-symbols">0</div>
        <div class="stat-label">监控标的</div>
    </div>
    <div class="stat-item">
        <div class="stat-value" id="update-rate">0</div>
        <div class="stat-label">更新频率(条/秒)</div>
    </div>
    <div class="stat-item">
        <div class="stat-value" id="lift-count">0</div>
        <div class="stat-label">拉升预警</div>
    </div>
    <div class="stat-item">
        <div class="stat-value" id="connection-status">
            <i class="fa fa-circle text-danger"></i> 未连接
        </div>
        <div class="stat-label">连接状态</div>
    </div>
</div>

<!-- 排序控制 -->
<div class="row mb-3">
    <div class="col-12">
        <div class="btn-group" role="group">
            <button type="button" class="btn btn-outline-primary active" data-sort="lift">
                拉升概率排序
            </button>
            <button type="button" class="btn btn-outline-primary" data-sort="change">
                涨跌幅排序
            </button>
            <button type="button" class="btn btn-outline-primary" data-sort="volume">
                成交量排序
            </button>
            <button type="button" class="btn btn-outline-primary" data-sort="hot">
                热度值排序
            </button>
        </div>
        
        <div class="btn-group float-end" role="group">
            <button type="button" class="btn btn-success" id="start-monitor">
                <i class="fa fa-play"></i> 开始监控
            </button>
            <button type="button" class="btn btn-danger" id="stop-monitor" disabled>
                <i class="fa fa-stop"></i> 停止监控
            </button>
        </div>
    </div>
</div>

<!-- 监控面板 -->
<div id="monitor-panel" class="row">
    <!-- 动态生成监控卡片 -->
</div>

<!-- 详情模态框 -->
<div class="modal fade" id="detailModal" tabindex="-1">
    <div class="modal-dialog modal-lg">
        <div class="modal-content">
            <div class="modal-header">
                <h5 class="modal-title" id="modalTitle">标的详情</h5>
                <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
            </div>
            <div class="modal-body" id="modalBody">
                <!-- 动态生成 -->
            </div>
        </div>
    </div>
</div>

{% endblock %}

{% block extra_js %}
<script src="https://cdn.socket.io/4.5.4/socket.io.min.js"></script>

<script>
// WebSocket连接
let socket = null;
let monitorData = {};
let sortBy = 'lift';
let updateCount = 0;
let lastUpdateTime = Date.now();

// 连接WebSocket
function connectWebSocket() {
    socket = io('/monitor');
    
    socket.on('connect', function() {
        console.log('WebSocket连接成功');
        $('#connection-status').html('<i class="fa fa-circle text-success"></i> 已连接');
        
        // 获取监控标的列表
        loadMonitorSymbols();
    });
    
    socket.on('disconnect', function() {
        console.log('WebSocket断开连接');
        $('#connection-status').html('<i class="fa fa-circle text-danger"></i> 未连接');
    });
    
    socket.on('realtime_update', function(data) {
        updateMonitorData(data);
    });
}

// 加载监控标的
function loadMonitorSymbols() {
    $.get('/api/v1/monitor/symbols', function(response) {
        if (response.status === 'success') {
            const symbols = response.data;
            
            // 订阅这些标的
            socket.emit('subscribe', {
                symbols: symbols.map(s => s.symbol)
            });
            
            // 初始化监控数据
            symbols.forEach(symbol => {
                monitorData[symbol.symbol] = {
                    ...symbol,
                    lift_probability: 0,
                    price_trend: []
                };
            });
            
            updateMonitorPanel();
            $('#total-symbols').text(symbols.length);
        }
    });
}

// 更新监控数据
function updateMonitorData(data) {
    const updates = data.data;
    
    Object.keys(updates).forEach(symbol => {
        if (monitorData[symbol]) {
            // 更新数据
            Object.assign(monitorData[symbol], updates[symbol]);
            
            // 计算拉升概率（简化版）
            const changeRate = Math.abs(updates[symbol].change_rate || 0);
            const volumeRatio = (updates[symbol].volume || 0) / (monitorData[symbol].avg_volume || 1);
            monitorData[symbol].lift_probability = Math.min(100, changeRate * 10 + volumeRatio * 20);
            
            // 更新价格趋势
            if (!monitorData[symbol].price_trend) {
                monitorData[symbol].price_trend = [];
            }
            monitorData[symbol].price_trend.push(updates[symbol].latest_price);
            if (monitorData[symbol].price_trend.length > 20) {
                monitorData[symbol].price_trend.shift();
            }
        }
    });
    
    // 更新统计
    updateCount++;
    const now = Date.now();
    if (now - lastUpdateTime > 1000) {
        $('#update-rate').text(updateCount);
        updateCount = 0;
        lastUpdateTime = now;
    }
    
    // 更新面板
    updateMonitorPanel();
}

// 更新监控面板
function updateMonitorPanel() {
    const sortedData = Object.values(monitorData).sort((a, b) => {
        switch (sortBy) {
            case 'lift':
                return (b.lift_probability || 0) - (a.lift_probability || 0);
            case 'change':
                return Math.abs(b.change_rate || 0) - Math.abs(a.change_rate || 0);
            case 'volume':
                return (b.volume || 0) - (a.volume || 0);
            case 'hot':
                return (b.hot_value || 0) - (a.hot_value || 0);
        }
    });
    
    let html = '';
    let liftCount = 0;
    
    sortedData.forEach(data => {
        const priceClass = data.change_rate > 0 ? 'text-danger' : 
                          data.change_rate < 0 ? 'text-success' : 'text-secondary';
        
        const liftLevel = data.lift_probability > 70 ? 'high' : 
                         data.lift_probability > 40 ? 'medium' : 'low';
        
        if (data.lift_probability > 70) liftCount++;
        
        // 计算成交量比例
        const volumePercent = Math.min(100, (data.volume / data.avg_volume) * 100);
        
        html += `
            <div class="col-md-6 col-lg-4" onclick="showDetail('${data.symbol}')">
                <div class="card monitor-card position-relative">
                    <div class="lift-indicator lift-${liftLevel}">
                        ${data.lift_probability.toFixed(0)}%
                    </div>
                    <div class="card-body">
                        <h5 class="card-title">
                            ${data.name}
                            <small class="text-muted">${data.symbol}</small>
                        </h5>
                        <div class="row">
                            <div class="col-6">
                                <div class="price-cell ${priceClass}">
                                    ${(data.latest_price || 0).toFixed(2)}
                                </div>
                                <div class="change-cell ${priceClass}">
                                    ${data.change_rate > 0 ? '+' : ''}${(data.change_rate || 0).toFixed(2)}%
                                </div>
                            </div>
                            <div class="col-6 text-end">
                                <div>量: ${((data.volume || 0) / 10000).toFixed(1)}万</div>
                                <div>额: ${((data.turnover || 0) / 100000000).toFixed(2)}亿</div>
                            </div>
                        </div>
                        <div class="volume-bar">
                            <div class="volume-fill" style="width: ${volumePercent}%"></div>
                        </div>
                    </div>
                </div>
            </div>
        `;
    });
    
    $('#monitor-panel').html(html);
    $('#lift-count').text(liftCount);
}

// 显示详情
function showDetail(symbol) {
    const data = monitorData[symbol];
    if (!data) return;
    
    $('#modalTitle').text(`${data.name} (${data.symbol})`);
    
    // 构建详情内容
    let html = `
        <div class="row">
            <div class="col-md-6">
                <h6>基本信息</h6>
                <table class="table table-sm">
                    <tr><td>最新价：</td><td>${(data.latest_price || 0).toFixed(2)}</td></tr>
                    <tr><td>涨跌幅：</td><td>${(data.change_rate || 0).toFixed(2)}%</td></tr>
                    <tr><td>成交量：</td><td>${((data.volume || 0) / 10000).toFixed(2)}万</td></tr>
                    <tr><td>成交额：</td><td>${((data.turnover || 0) / 100000000).toFixed(2)}亿</td></tr>
                    <tr><td>热度值：</td><td>${(data.hot_value || 0).toFixed(2)}</td></tr>
                </table>
            </div>
            <div class="col-md-6">
                <h6>拉升指标</h6>
                <table class="table table-sm">
                    <tr><td>拉升概率：</td><td>${(data.lift_probability || 0).toFixed(1)}%</td></tr>
                    <tr><td>量比：</td><td>${((data.volume || 0) / (data.avg_volume || 1)).toFixed(2)}</td></tr>
                    <tr><td>买卖比：</td><td>${(data.bid_ask_ratio || 0).toFixed(2)}</td></tr>
                    <tr><td>资金流向：</td><td>${(data.money_flow || 0) > 0 ? '流入' : '流出'}</td></tr>
                </table>
            </div>
        </div>
        
        <div class="mt-3">
            <h6>操作建议</h6>
            <div class="alert alert-${data.lift_probability > 70 ? 'danger' : data.lift_probability > 40 ? 'warning' : 'info'}">
                ${data.lift_probability > 70 ? '强烈关注：可能存在拉升机会' : 
                  data.lift_probability > 40 ? '持续关注：有一定拉升可能' : 
                  '正常波动：暂无明显拉升信号'}
            </div>
        </div>
    `;
    
    $('#modalBody').html(html);
    $('#detailModal').modal('show');
}

// 事件处理
$('#start-monitor').click(function() {
    connectWebSocket();
    $(this).prop('disabled', true);
    $('#stop-monitor').prop('disabled', false);
});

$('#stop-monitor').click(function() {
    if (socket) {
        socket.disconnect();
    }
    $(this).prop('disabled', true);
    $('#start-monitor').prop('disabled', false);
});

$('[data-sort]').click(function() {
    $('[data-sort]').removeClass('active');
    $(this).addClass('active');
    sortBy = $(this).data('sort');
    updateMonitorPanel();
});

// 页面加载
$(document).ready(function() {
    // 自动开始监控
    $('#start-monitor').click();
});
</script>
{% endblock %}
```

## 测试方案

### 单元测试
```python
# tests/test_phase4.py
import pytest
from flask import url_for

class TestPhase4:
    """第四阶段测试"""
    
    def test_app_creation(self, app):
        """测试应用创建"""
        assert app is not None
        assert app.config['TESTING'] == True
        
    def test_config_api(self, client):
        """测试配置API"""
        # 获取配置
        response = client.get('/config/api/current')
        assert response.status_code == 200
        data = response.get_json()
        assert data['status'] == 'success'
        
        # 更新配置
        response = client.post('/config/api/update', json={
            'max_symbols': 5,
            'subscription_levels': ['L1', 'L2'],
            'hot_threshold': 10.0
        })
        assert response.status_code == 200
        
    def test_kline_api(self, client):
        """测试K线API"""
        response = client.get('/api/v1/kline/113039.SH?date=2024-01-05&period=1min')
        assert response.status_code in [200, 404]
        
    def test_pages(self, client):
        """测试页面访问"""
        pages = [
            '/',
            '/config',
            '/config/symbols',
            '/visualization/kline',
            '/realtime'
        ]
        
        for page in pages:
            response = client.get(page)
            assert response.status_code == 200
```

### 前端测试
```javascript
// tests/frontend/test_charts.js
describe('K线图功能测试', () => {
    it('应该正确初始化图表', () => {
        initCharts();
        expect(priceChart).not.toBeNull();
        expect(volumeChart).not.toBeNull();
    });
    
    it('应该正确加载标的列表', async () => {
        const symbols = await loadSymbols();
        expect(symbols.length).toBeGreaterThan(0);
    });
    
    it('应该正确更新图表数据', () => {
        const testData = {
            times: ['09:30', '09:31'],
            prices: [100, 101],
            volumes: [1000, 1200]
        };
        
        updateCharts(testData);
        const option = priceChart.getOption();
        expect(option.series[0].data).toEqual(testData.prices);
    });
});
```

## 验收标准

### 功能验收
- [ ] Flask应用正常启动
- [ ] 配置管理界面功能完整
- [ ] K线图正确显示
- [ ] 实时数据推送正常
- [ ] 技术指标可选择显示

### 界面验收
- [ ] 响应式设计适配不同屏幕
- [ ] 参考东方财富的专业风格
- [ ] 交互流畅无卡顿
- [ ] 错误提示友好

### 性能验收
- [ ] 页面加载时间 < 2秒
- [ ] 图表渲染流畅
- [ ] WebSocket延迟 < 100ms
- [ ] 支持10个标的同时监控

## 常见问题

### Q1: 图表不显示
```javascript
// 检查ECharts是否加载
console.log(typeof echarts);

// 检查容器是否存在
console.log(document.getElementById('price-chart'));

// 检查数据格式
console.log(chartData);
```

### Q2: WebSocket连接失败
```python
# 检查Flask-SocketIO配置
app.config['SECRET_KEY'] = 'your-secret-key'
socketio = SocketIO(app, cors_allowed_origins="*")

# 检查防火墙
# 确保WebSocket端口开放
```

### Q3: 中文乱码
```python
# Flask配置
app.config['JSON_AS_ASCII'] = False

# 响应头设置
response.headers['Content-Type'] = 'application/json; charset=utf-8'
```

## 下一阶段预告
第五阶段将实现因子管理和回测系统，包括：
- 18个核心因子计算
- 因子可视化展示
- 策略回测框架
- 性能评估报告

---
*文档版本：1.0*
*更新日期：2024-01-01*
