# Module 3: 因子计算引擎

## 概述
从数据库读取Module 2采集的行情数据，计算18+个核心因子，存储结果供回测和交易系统使用。

## 端口
- **8003**

## 功能特性

### 已实现的因子（25个）

#### 价格类因子（6个）
- MA5, MA10, MA20：移动平均线
- PriceBreakout：突破强度
- InstantReturn：瞬时涨幅
- Acceleration：加速度

#### 量能类因子（5个）
- **VPR（核心）**：量价比，巨量推动微小价格变动表示阻力/支撑强
- VolumeRatio：量比
- BigOrderInflow：大单流入率
- VolumeConcentration：量能聚集度
- VPDivergence：量价背离度

#### 技术类因子（4个）
- RSI14：相对强弱指标
- MACD：指数平滑移动平均
- BB20：布林带
- KDJ：随机指标

#### 订单流因子（3个，需要L10数据）
- OrderEatingSpeed：吃单速度
- OrderWallStability：挂单墙稳定性
- BigOrderWithdraw：大单撤离率

#### 复合因子（5个）
- Momentum：动量
- BidAskRatio：买卖比
- MoneyFlow：资金流向
- FollowStrength：跟风盘强度
- ChaseRisk：追涨风险值

## 启动方式

### 1. 安装依赖
```bash
pip install -r requirements.txt
```

### 2. 配置数据库
编辑 `configs/module3_config.yaml`，确保数据库连接正确。

### 3. 启动服务
```bash
cd src/module3_factor
python app.py
```

### 4. 访问Web界面
```
http://localhost:8003
```

## Web界面使用

### 因子选择
- 全选/取消全选
- 按类别选择（价格类/量能类/技术类等）
- 单独勾选

### 标的选择
- 手动输入标的代码（回车添加）
- 从数据库加载有数据的标的

### 时间设置
- 自定义开始/结束时间
- 快捷按钮：今天/最近7天/最近30天

### 计算触发
- 点击"开始计算"启动批量计算
- 实时显示进度和状态
- 自动保存到数据库

### 结果查看
- 输入标的代码和时间范围
- 查询已计算的因子值
- 表格形式展示

## API接口

### 获取因子列表
```
GET /api/factors
```

### 获取可用标的
```
GET /api/symbols?days=7
```

### 触发计算
```
POST /api/calculate
Content-Type: application/json

{
  "symbols": ["113039.SH", "128130.SZ"],
  "factor_names": ["MA5", "VPR", "RSI14"],  // null表示全部
  "start_time": "2025-10-17T09:30:00",
  "end_time": "2025-10-17T15:00:00"
}
```

### 查询计算状态
```
GET /api/calculation/status
```

### 查询因子值
```
GET /api/factor_values?symbol=113039.SH&factor_names=MA5&factor_names=VPR&start_time=...&end_time=...
```

## 数据库表结构

### factor_values
```sql
CREATE TABLE factor_values (
    id SERIAL PRIMARY KEY,
    symbol VARCHAR(20) NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    factor_name VARCHAR(50) NOT NULL,
    factor_value DOUBLE PRECISION,
    factor_category VARCHAR(20),
    calculation_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(symbol, timestamp, factor_name)
);
```

## VPR因子详解

VPR（Volume Price Ratio，量价比）是核心因子，基于以下逻辑：

**公式**：
```
VPR = 总成交量 / 绝对价格变化
```

**意义**：
- **高VPR值**：巨量推动微小价格变动
  - 强支撑/阻力位，多空交换筹码
  - 流动性好
  - 重要信息发布前的观望
  
- **低VPR值**：少量推动巨大价格变动
  - 流动性匮乏
  - 趋势加速期
  - 市场一致预期

**计算步骤**：
1. 将逐笔数据按30秒窗口重采样
2. 计算每个窗口的总成交量和绝对价格变化
3. VPR = 总成交量 / 绝对价格变化
4. 异常值截断（99%分位数）

## 注意事项

1. **数据依赖**：需要Module 2已采集行情数据
2. **订单流因子**：需要L10订单簿数据才能正常计算
3. **计算时间**：大量标的和因子可能需要较长时间
4. **内存占用**：批量计算会占用较多内存

## 下一步

完成Module 3后，可以开发：
- **Module 4**：回测系统（使用这些因子进行策略回测）
- **Module 6**：交易系统（使用因子信号进行实时交易）


