# Module6 快速启动和测试指南

## 🚀 快速启动（5步完成）

### 步骤 1：执行数据库迁移

```bash
# 方法1：使用 psql 命令行
psql -U postgres -d trading_db -f sql/module6_enhanced_tables.sql

# 方法2：使用 Python 脚本
python -c "
import psycopg2
conn = psycopg2.connect(host='localhost', port=5432, dbname='trading_db', user='postgres', password='postgres')
with open('sql/module6_enhanced_tables.sql', 'r', encoding='utf-8') as f:
    conn.cursor().execute(f.read())
    conn.commit()
print('✓ 数据库表创建完成')
"
```

### 步骤 2：确保 Module8 运行中

```bash
# 检查 Module8 状态
curl http://localhost:8008/api/realtime/status

# 如果未运行，启动 Module8
python src/module8_surge_predictor/app.py
```

### 步骤 3：启动 Module6

```bash
cd d:\25CB1
python src/module6_trading/app.py
```

**预期输出**：
```
✓ 配置文件加载成功
✓ 数据库管理器初始化完成
✓ Module8信号客户端连接成功
✓ 本地信号生成器初始化完成
✓ 模拟交易引擎初始化完成
✓ 收益分析器初始化完成
✓ 历史回测引擎初始化完成
✓ 所有组件初始化完成
尝试自动启动 Module8 实时打分...
✓ Module8 实时打分已自动启动
✓ 打分监控线程已启动
打分系统监控循环启动，检查间隔: 30秒
启动Module 6交易系统: http://0.0.0.0:8006
⚠ 模拟交易模式，不会执行实盘交易
```

### 步骤 4：访问界面

打开浏览器：**http://localhost:8006**

### 步骤 5：启用自动交易

1. 查看 **Module8 状态面板**：
   - ✅ Module8 状态：已连接（绿色）
   - ✅ 实时打分：运行中（绿色）

2. 打开 **信号监控** 开关

3. 打开 **自动交易** 开关

4. 观察信号列表，应该能看到实时信号（带得分和置信度）

5. 系统将自动执行交易！

## 🧪 功能测试

### 测试 1：Module8 状态监控

**操作**：
1. 访问 http://localhost:8006
2. 查看"Module8 状态"面板

**预期**：
- Module8 状态：已连接（绿色圆点）
- 实时打分：运行中（绿色圆点）
- 最后检查时间显示

**验证 API**：
```bash
curl http://localhost:8006/api/module8/scoring_status
```

**预期响应**：
```json
{
  "success": true,
  "module8_connected": true,
  "scoring_active": true,
  "message": "",
  "last_check_time": "2024-11-13T10:00:00"
}
```

### 测试 2：手动启动打分

**操作**：
1. 点击"停止打分"按钮
2. 等待确认
3. 观察状态变为"已停止"
4. 点击"启动打分"按钮
5. 观察状态变为"运行中"

**预期**：
- 状态正确切换
- 显示成功通知
- 日志记录操作

### 测试 3：自动重启机制

**操作**：
1. 在 Module8 中停止打分（访问 Module8 界面或 API）
2. 等待 30-60 秒
3. 观察 Module6 日志

**预期日志**：
```
[打分监控] 健康检查失败: 打分系统未运行
[打分监控] 尝试自动重启打分系统...
✓ Module8 实时打分已启动
[打分监控] ✓ 打分系统已自动重启
```

### 测试 4：实时信号显示

**操作**：
1. 确保打分系统运行中
2. 查看"实时信号"面板

**预期**：
- 显示多个信号卡片
- 每个卡片包含：
  - 标的代码
  - 信号类型（BUY/SELL）
  - 综合得分（数字）
  - 置信度（百分比）
  - 价格
  - 执行按钮

**验证 API**：
```bash
curl http://localhost:8006/api/signals
```

### 测试 5：自动交易执行

**操作**：
1. 启用"信号监控"
2. 启用"自动交易"
3. 等待满足条件的信号出现
4. 观察日志和持仓

**预期**：
- 日志显示：`[自动交易] 买入信号触发: xxx, 得分=xx, 置信度=xx%`
- 日志显示：`[自动交易] ✓ 买入成功: xxx, 数量=xxx`
- 持仓列表出现新持仓
- 资金减少

**验证 API**：
```bash
# 查看持仓
curl http://localhost:8006/api/positions

# 查看交易记录
curl http://localhost:8006/api/trades
```

### 测试 6：收益分析页面

**操作**：
1. 执行几笔交易（手动或自动）
2. 切换到"收益分析"标签页

**预期**：
- 关键指标卡片显示正确数据
- 资金曲线图显示
- 每日盈亏图显示
- 交易明细表显示

**验证 API**：
```bash
curl http://localhost:8006/api/performance/stats
curl http://localhost:8006/api/performance/equity_curve
curl http://localhost:8006/api/performance/daily_pnl?days=7
```

### 测试 7：历史回测

**操作**：
1. 切换到"历史回测"标签页
2. 设置日期范围（如：最近7天）
3. 点击"开始回测"
4. 等待完成

**预期**：
- 显示回测进度
- 完成后显示摘要（交易次数、收益等）
- 回测历史列表出现新记录

**验证 API**：
```bash
# 执行回测
curl -X POST http://localhost:8006/api/backtest/run \
  -H "Content-Type: application/json" \
  -d '{
    "start_date": "2024-11-06",
    "end_date": "2024-11-13",
    "min_score": 70,
    "max_positions": 5
  }'

# 查看回测结果
curl http://localhost:8006/api/backtest/results
```

## 📊 数据验证

### 检查数据库表

```sql
-- 检查交易记录
SELECT COUNT(*), order_side, 
       SUM(pnl) as total_pnl
FROM trading_orders 
GROUP BY order_side;

-- 检查持仓
SELECT * FROM positions WHERE status = 'open';

-- 检查会话
SELECT * FROM trading_sessions ORDER BY created_at DESC LIMIT 5;

-- 检查资金曲线
SELECT COUNT(*) FROM equity_curve;

-- 检查每日盈亏视图
SELECT * FROM v_daily_pnl LIMIT 10;

-- 检查交易统计视图
SELECT * FROM v_trading_stats;
```

## 🐛 故障排查

### 问题：Module6 启动但打分未自动启动

**检查**：
```bash
# 1. 查看配置
cat src/module6_trading/configs/module6_config.yaml | grep auto_start_scoring

# 2. 查看日志
tail -f logs/module6.log | grep "打分"

# 3. 手动测试启动
curl -X POST http://localhost:8006/api/module8/start_scoring
```

### 问题：信号列表为空

**检查**：
```bash
# 1. 检查 Module8 打分状态
curl http://localhost:8008/api/signals/scoring-status

# 2. 检查 surge_predictions 表
psql -U postgres -d trading_db -c "SELECT COUNT(*), MAX(timestamp) FROM surge_predictions;"

# 3. 手动启动打分
curl -X POST http://localhost:8008/api/signals/start-scoring
```

### 问题：自动交易未执行

**检查**：
1. 查看日志中是否有信号触发
2. 检查信号得分和置信度是否达标
3. 确认资金是否充足
4. 检查持仓数是否已满

**日志示例（未达标）**：
```
000001.SZ: BUY信号未达标 (得分=75.00, 置信度=65.00%)
```

## 📝 完整测试脚本

创建测试脚本 `test_module6_auto_trading.py`：

```python
#!/usr/bin/env python
# coding: utf-8
"""Module6 自动交易功能测试"""
import requests
import time

BASE_URL = 'http://localhost:8006'
MODULE8_URL = 'http://localhost:8008'

def test_module8_connection():
    """测试 Module8 连接"""
    print("\n[测试1] Module8 连接测试")
    try:
        response = requests.get(f"{MODULE8_URL}/api/realtime/status", timeout=5)
        if response.status_code == 200:
            print("  ✓ Module8 连接正常")
            return True
        else:
            print(f"  ✗ Module8 返回错误: {response.status_code}")
            return False
    except Exception as e:
        print(f"  ✗ Module8 连接失败: {e}")
        return False

def test_scoring_status():
    """测试打分系统状态"""
    print("\n[测试2] 打分系统状态")
    try:
        response = requests.get(f"{BASE_URL}/api/module8/scoring_status", timeout=5)
        data = response.json()
        
        print(f"  Module8 连接: {'✓' if data['module8_connected'] else '✗'}")
        print(f"  打分运行: {'✓' if data['scoring_active'] else '✗'}")
        print(f"  状态消息: {data.get('message', '-')}")
        
        return data['module8_connected'] and data['scoring_active']
    except Exception as e:
        print(f"  ✗ 获取状态失败: {e}")
        return False

def test_start_scoring():
    """测试启动打分"""
    print("\n[测试3] 启动打分系统")
    try:
        response = requests.post(f"{BASE_URL}/api/module8/start_scoring", timeout=10)
        data = response.json()
        
        if data['success']:
            print("  ✓ 打分系统启动成功")
            return True
        else:
            print(f"  ✗ 启动失败: {data.get('message')}")
            return False
    except Exception as e:
        print(f"  ✗ 启动异常: {e}")
        return False

def test_get_signals():
    """测试获取信号"""
    print("\n[测试4] 获取实时信号")
    try:
        response = requests.get(f"{BASE_URL}/api/signals", timeout=5)
        data = response.json()
        
        if data['success']:
            signals = data.get('data', [])
            print(f"  ✓ 获取到 {len(signals)} 个信号")
            
            if signals:
                for i, sig in enumerate(signals[:3], 1):
                    print(f"    {i}. {sig.get('symbol')}: {sig.get('signal_type')} "
                          f"(得分: {sig.get('composite_score', 0):.1f}, "
                          f"置信度: {sig.get('confidence', 0)*100:.1f}%)")
            else:
                print("  ⚠ 无可用信号，可能需要等待数据更新")
            
            return True
        else:
            print(f"  ✗ 获取信号失败: {data.get('message')}")
            return False
    except Exception as e:
        print(f"  ✗ 获取信号异常: {e}")
        return False

def test_auto_trading_config():
    """测试自动交易配置"""
    print("\n[测试5] 自动交易配置")
    try:
        response = requests.get(f"{BASE_URL}/api/auto_trading/status", timeout=5)
        data = response.json()
        
        print(f"  自动交易状态: {'已启用' if data['auto_trading_enabled'] else '已停用'}")
        
        config = data.get('config', {})
        auto_buy = config.get('auto_buy', {})
        auto_sell = config.get('auto_sell', {})
        
        print(f"  买入阈值: 得分>={auto_buy.get('min_score', 0)}, 置信度>={auto_buy.get('min_confidence', 0)*100}%")
        print(f"  最大持仓: {config.get('max_positions', 0)}")
        
        return True
    except Exception as e:
        print(f"  ✗ 获取配置失败: {e}")
        return False

def test_performance_api():
    """测试收益分析 API"""
    print("\n[测试6] 收益分析 API")
    try:
        response = requests.get(f"{BASE_URL}/api/performance/stats", timeout=5)
        data = response.json()
        
        if data['success']:
            stats = data['data']
            print(f"  ✓ 统计数据正常")
            print(f"    总资产: ¥{stats.get('current_capital', 0):,.2f}")
            print(f"    总交易: {stats.get('total_orders', 0)} 笔")
            print(f"    胜率: {stats.get('win_rate', 0)*100:.1f}%")
            return True
        else:
            print(f"  ✗ 获取统计失败: {data.get('message')}")
            return False
    except Exception as e:
        print(f"  ✗ API 异常: {e}")
        return False

if __name__ == '__main__':
    print("=" * 60)
    print("Module6 自动交易功能测试")
    print("=" * 60)
    
    results = []
    
    # 执行测试
    results.append(("Module8连接", test_module8_connection()))
    results.append(("打分状态", test_scoring_status()))
    
    # 如果打分未运行，尝试启动
    if not results[-1][1]:
        print("\n  打分系统未运行，尝试启动...")
        results.append(("启动打分", test_start_scoring()))
        time.sleep(2)  # 等待启动完成
    
    results.append(("获取信号", test_get_signals()))
    results.append(("自动交易配置", test_auto_trading_config()))
    results.append(("收益分析API", test_performance_api()))
    
    # 汇总结果
    print("\n" + "=" * 60)
    print("测试结果汇总")
    print("=" * 60)
    
    for name, passed in results:
        status = "✓ 通过" if passed else "✗ 失败"
        print(f"  {name}: {status}")
    
    total = len(results)
    passed = sum(1 for _, p in results if p)
    
    print(f"\n总计: {passed}/{total} 项测试通过")
    
    if passed == total:
        print("\n🎉 所有测试通过！系统可以正常使用。")
        print("\n下一步：")
        print("  1. 访问 http://localhost:8006")
        print("  2. 启用'信号监控'和'自动交易'")
        print("  3. 观察自动交易执行")
    else:
        print("\n⚠ 部分测试失败，请检查日志排查问题。")
```

**运行测试**：
```bash
python test_module6_auto_trading.py
```

## 📈 监控和观察

### 实时监控

**查看日志**（实时）：
```bash
# Windows
Get-Content logs\module6.log -Wait -Tail 50

# 或使用 Python
python -c "
import time
with open('logs/module6.log', 'r', encoding='utf-8') as f:
    f.seek(0, 2)
    while True:
        line = f.readline()
        if line:
            print(line, end='')
        time.sleep(0.1)
"
```

### 关键日志关键词

搜索这些关键词确认功能正常：

- `✓ Module8 实时打分已自动启动` - 自动启动成功
- `[打分监控] 打分系统运行正常` - 监控正常
- `[自动交易] 买入信号触发` - 检测到买入信号
- `[自动交易] ✓ 买入成功` - 买入执行成功
- `[自动交易] 卖出信号触发` - 检测到卖出信号
- `[自动交易] ✓ 卖出成功` - 卖出执行成功

### 数据库监控

```sql
-- 实时查看交易记录（每5秒刷新）
SELECT symbol, order_side, price, quantity, pnl, created_at 
FROM trading_orders 
ORDER BY created_at DESC 
LIMIT 10;

-- 查看当前持仓
SELECT * FROM positions WHERE status = 'open';

-- 查看今日统计
SELECT * FROM v_daily_pnl WHERE trade_date = CURRENT_DATE;
```

## ✅ 验收标准

系统正常运行的标准：

- [ ] Module6 启动无错误
- [ ] Module8 状态显示"已连接"（绿色）
- [ ] 实时打分显示"运行中"（绿色）
- [ ] 信号列表显示实时信号（有得分和置信度）
- [ ] 启用自动交易后，满足条件的信号自动执行
- [ ] 交易记录保存到 trading_orders 表
- [ ] 持仓列表正确显示
- [ ] 收益分析页面图表正常渲染
- [ ] 历史回测功能可以执行
- [ ] 日志记录完整清晰

## 🎯 下一步操作

系统测试通过后：

1. **日常使用**：
   - 保持 Module6 和 Module8 运行
   - 定期查看收益分析
   - 根据收益情况调整策略参数

2. **参数优化**：
   - 调整得分阈值（config: min_score）
   - 调整置信度阈值（config: min_confidence）
   - 调整最大持仓数（config: max_positions）

3. **策略验证**：
   - 使用历史回测验证不同参数的效果
   - 对比实时交易和回测结果
   - 优化买卖条件

---

**文档版本**：v1.0  
**更新日期**：2024-11-13  
**适用系统**：Module6 v2.0 + Module8 集成

