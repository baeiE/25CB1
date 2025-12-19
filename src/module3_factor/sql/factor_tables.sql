-- 因子管理系统数据库表
-- Module 3: Factor Management Tables

-- 因子定义表
CREATE TABLE IF NOT EXISTS factor_definitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    factor_code VARCHAR(50) UNIQUE NOT NULL,      -- 因子代码(英文,用于计算)
    factor_name_cn VARCHAR(100) NOT NULL,         -- 因子中文名称
    factor_category VARCHAR(50) NOT NULL,         -- 类别: price/volume/technical/orderflow/composite
    description TEXT,                             -- 因子描述
    formula TEXT,                                 -- 计算公式或Python代码
    parameters TEXT,                              -- 参数配置(JSON格式)
    is_active INTEGER DEFAULT 1,                  -- 是否启用
    file_path VARCHAR(255),                       -- 如果存储为文件,记录路径
    storage_type VARCHAR(20) DEFAULT 'database',  -- 存储类型: database/file
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 因子分组表(用于更灵活的分类)
CREATE TABLE IF NOT EXISTS factor_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_code VARCHAR(50) UNIQUE NOT NULL,
    group_name_cn VARCHAR(100) NOT NULL,
    parent_id INTEGER,
    sort_order INTEGER DEFAULT 0,
    icon VARCHAR(50),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 因子与分组关联表
CREATE TABLE IF NOT EXISTS factor_group_mapping (
    factor_id INTEGER NOT NULL,
    group_id INTEGER NOT NULL,
    PRIMARY KEY (factor_id, group_id),
    FOREIGN KEY (factor_id) REFERENCES factor_definitions(id) ON DELETE CASCADE,
    FOREIGN KEY (group_id) REFERENCES factor_groups(id) ON DELETE CASCADE
);

-- 创建索引
CREATE INDEX IF NOT EXISTS idx_factor_category ON factor_definitions(factor_category);
CREATE INDEX IF NOT EXISTS idx_factor_active ON factor_definitions(is_active);
CREATE INDEX IF NOT EXISTS idx_factor_code ON factor_definitions(factor_code);

-- 插入默认分组
INSERT OR IGNORE INTO factor_groups (group_code, group_name_cn, sort_order, icon) VALUES
('price', '价格类因子', 1, '💰'),
('volume', '量能类因子', 2, '📊'),
('technical', '技术指标因子', 3, '📈'),
('orderflow', '订单流因子', 4, '🔄'),
('composite', '复合类因子', 5, '🔗');

-- 插入示例因子定义（基于现有因子）
INSERT OR IGNORE INTO factor_definitions (factor_code, factor_name_cn, factor_category, description, parameters, is_active, storage_type) VALUES
-- 价格类
('last_price', '最新价', 'price', '最新成交价格', '{}', 1, 'database'),
('bid_price', '买一价', 'price', '买盘一档价格', '{}', 1, 'database'),
('ask_price', '卖一价', 'price', '卖盘一档价格', '{}', 1, 'database'),
('mid_price', '中间价', 'price', '(买一价+卖一价)/2', '{}', 1, 'database'),
('weighted_mid_price', '加权中间价', 'price', '买卖盘量加权中间价', '{}', 1, 'database'),
('price_change', '价格变化', 'price', '价格变化量', '{"period": 1}', 1, 'database'),
('price_change_rate', '价格变化率', 'price', '价格变化率(%)', '{"period": 1}', 1, 'database'),

-- 量能类
('volume', '成交量', 'volume', '成交量', '{}', 1, 'database'),
('turnover', '成交额', 'volume', '成交金额', '{}', 1, 'database'),
('bid_volume', '买盘量', 'volume', '买一档挂单量', '{}', 1, 'database'),
('ask_volume', '卖盘量', 'volume', '卖一档挂单量', '{}', 1, 'database'),
('total_bid_volume', '总买盘量', 'volume', '五档总买盘量', '{}', 1, 'database'),
('total_ask_volume', '总卖盘量', 'volume', '五档总卖盘量', '{}', 1, 'database'),
('volume_ratio', '量比', 'volume', '成交量比率', '{"period": 5}', 1, 'database'),
('vwap', '成交均价', 'volume', '成交额加权平均价', '{"period": 5}', 1, 'database'),

-- 技术指标类
('ma', '移动平均线', 'technical', '简单移动平均', '{"period": 5}', 1, 'database'),
('ema', '指数移动平均', 'technical', '指数移动平均', '{"period": 5}', 1, 'database'),
('std', '标准差', 'technical', '价格标准差', '{"period": 20}', 1, 'database'),
('volatility', '波动率', 'technical', '价格波动率', '{"period": 20}', 1, 'database'),
('rsi', '相对强弱指标', 'technical', 'RSI技术指标', '{"period": 14}', 1, 'database'),
('macd', 'MACD', 'technical', '指数平滑异同移动平均线', '{"fast": 12, "slow": 26, "signal": 9}', 1, 'database'),
('bollinger_upper', '布林上轨', 'technical', '布林带上轨', '{"period": 20, "std_multiplier": 2}', 1, 'database'),
('bollinger_lower', '布林下轨', 'technical', '布林带下轨', '{"period": 20, "std_multiplier": 2}', 1, 'database'),

-- 订单流类
('bid_ask_spread', '买卖价差', 'orderflow', '卖一价-买一价', '{}', 1, 'database'),
('bid_ask_spread_rate', '买卖价差率', 'orderflow', '价差/中间价', '{}', 1, 'database'),
('order_imbalance', '委托失衡', 'orderflow', '(买量-卖量)/(买量+卖量)', '{}', 1, 'database'),
('price_impact', '价格冲击', 'orderflow', '成交对价格的影响', '{"period": 1}', 1, 'database'),

-- 复合类
('momentum', '动量因子', 'composite', '价格动量指标', '{"period": 5}', 1, 'database'),
('mean_reversion', '均值回归', 'composite', '价格偏离均值程度', '{"period": 20}', 1, 'database'),
('liquidity_score', '流动性评分', 'composite', '综合流动性指标', '{"period": 5}', 1, 'database');

COMMIT;

