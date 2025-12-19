#!/usr/bin/env python
# coding: utf-8
"""
回测今天数据的脚本
"""
import sys
import io
from pathlib import Path
from datetime import datetime, timedelta
import json

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, str(Path(__file__).parent))

print("=" * 80)
print("Module8 - 今日数据回测")
print("=" * 80)

# 步骤1: 检查模型是否存在
model_path = Path('models/surge_predictor_best.pth')
if not model_path.exists():
    print("\n❌ 错误: 未找到训练好的模型")
    print("\n请先训练模型:")
    print("  python train.py --days 7 --max-symbols 5 --force")
    sys.exit(1)

print("\n✓ 找到训练好的模型")

# 步骤2: 检查今天的数据
from backend.db_manager import DatabaseManager

db = DatabaseManager()
conn = db.get_connection()

if not conn:
    print("\n❌ 数据库连接失败")
    sys.exit(1)

cursor = conn.cursor()

# 获取今天的日期
today = datetime.now().date()
print(f"\n回测日期: {today}")

# 检查今天的标的
cursor.execute("""
    SELECT DISTINCT level2_symbol
    FROM market_data
    WHERE level1_date = %s
    ORDER BY level2_symbol
""", (today,))

symbols_today = [row[0] for row in cursor.fetchall()]

if not symbols_today:
    print("\n❌ 今天没有市场数据")
    print("\n建议:")
    print("  1. 检查Module2是否在运行")
    print("  2. 或者回测其他日期的数据")
    sys.exit(1)

print(f"\n✓ 今天有 {len(symbols_today)} 个标的:")
for sym in symbols_today[:5]:
    print(f"  - {sym}")
if len(symbols_today) > 5:
    print(f"  ... 还有 {len(symbols_today)-5} 个")

# 检查因子数据
cursor.execute("""
    SELECT COUNT(*) 
    FROM factor_values
    WHERE DATE(timestamp) = %s
""", (today,))

factor_count = cursor.fetchone()[0]

print(f"\n✓ 今天的因子记录: {factor_count} 条")

if factor_count == 0:
    print("\n❌ 今天没有因子数据")
    print("\n请先计算因子:")
    print("  1. cd ../module3_factor")
    print("  2. python app.py")
    print("  3. 访问 http://localhost:8003")
    print("  4. 选择今天的标的和时间，计算18个核心因子")
    sys.exit(1)

# 步骤3: 选择回测标的
print("\n" + "=" * 80)
print("选择回测标的")
print("=" * 80)

# 找出有因子数据的标的（动态阈值，自适应数据量）
# 先查询所有有数据的标的
cursor.execute("""
    SELECT symbol, COUNT(*) as factor_count
    FROM factor_values
    WHERE DATE(timestamp) = %s
    GROUP BY symbol
    ORDER BY COUNT(*) DESC
""", (today,))

all_symbols = cursor.fetchall()

if not all_symbols:
    print("\n❌ 今天没有任何标的有因子数据")
    print("\n请先计算因子:")
    print("  1. cd ../module3_factor")
    print("  2. python app.py")
    print("  3. 访问 http://localhost:8003")
    print("  4. 选择今天的标的和时间，计算18个核心因子")
    sys.exit(1)

print(f"\n找到 {len(all_symbols)} 个有数据的标的:")
for sym, count in all_symbols:
    print(f"  {sym}: {count} 条因子数据")

# 动态阈值：至少需要30条数据（降低要求）
min_required = 30
valid_symbols = [(sym, cnt) for sym, cnt in all_symbols if cnt >= min_required]

if not valid_symbols:
    print(f"\n⚠️ 没有标的达到建议的最小数据量({min_required}条)")
    print("   但仍可尝试用现有数据回测")
    # 使用所有可用标的
    valid_symbols = all_symbols[:5]  # 最多取5个
    print(f"\n将使用 {len(valid_symbols)} 个标的进行回测")

else:
    print(f"\n✓ 找到 {len(valid_symbols)} 个可回测标的:")
    for sym, count in valid_symbols:
        print(f"    {sym}: {count} 条因子数据")

# 步骤4: 运行回测
print("\n" + "=" * 80)
print("开始回测")
print("=" * 80)

from backend.model.predictor import RealtimePredictor
from backend.model.lstm_attention import SurgePredictor
from backend.data.feature_builder import FeatureBuilder

# 加载模型
print("\n[1/4] 加载模型...")
predictor = RealtimePredictor.load_from_checkpoint(
    str(model_path),
    SurgePredictor,
    device='cpu'
)
print("✓ 模型加载成功")

# 加载scaler
scaler_path = Path('models/scaler.pkl')
if not scaler_path.exists():
    scaler_path = Path('models/test_scaler.pkl')

# 配置因子列表
factor_names = [
    'InstantReturn', 'Acceleration', 'PriceBreakout',
    'BigOrderInflow', 'VolumeConcentration', 'VPDivergence',
    'FollowStrength', 'ChaseRisk', 'RSI14', 'Momentum',
    'VWAP', 'BigOrderRatio', 'VolumeImpulse'
]

feature_builder = FeatureBuilder(
    db_manager=db,
    factor_names=factor_names,
    seq_length=30
)

if scaler_path.exists():
    feature_builder.load_scaler(str(scaler_path))
    print("✓ Scaler加载成功")

# 对每个标的进行回测
print("\n[2/4] 构建特征...")

backtest_results = []

for symbol, _ in valid_symbols[:3]:  # 只测试前3个
    print(f"\n处理标的: {symbol}")
    
    # 构建特征
    start_time = datetime.combine(today, datetime.min.time())
    end_time = datetime.combine(today, datetime.max.time())
    
    features, timestamps = feature_builder.build_features(
        symbol, start_time, end_time
    )
    
    if len(features) == 0:
        print(f"  ✗ {symbol}: 无特征数据")
        continue
    
    print(f"  ✓ {symbol}: {len(features)} 个样本")
    
    # 步骤3: 预测
    print(f"\n[3/4] 预测 {symbol}...")
    
    import numpy as np
    predictions = []
    
    for i, (feat, ts) in enumerate(zip(features, timestamps)):
        result = predictor.predict_with_confidence(feat)
        result['timestamp'] = ts
        result['symbol'] = symbol
        predictions.append(result)
    
    # 统计预测分布
    classes = [p['class'] for p in predictions]
    class_names = ['平稳', '拉升', '结束']
    
    print(f"  预测分布:")
    for i in range(3):
        count = classes.count(i)
        pct = count / len(classes) * 100 if classes else 0
        print(f"    {class_names[i]}: {count} ({pct:.1f}%)")
    
    # 找出高置信度的拉升信号
    surge_signals = [p for p in predictions if p['class'] == 1 and p['confidence'] > 0.70]
    end_signals = [p for p in predictions if p['class'] == 2 and p['confidence'] > 0.60]
    
    print(f"\n  高置信度信号:")
    print(f"    拉升信号: {len(surge_signals)} 个")
    print(f"    结束信号: {len(end_signals)} 个")
    
    backtest_results.append({
        'symbol': symbol,
        'total_samples': len(predictions),
        'predictions': predictions,
        'surge_signals': surge_signals,
        'end_signals': end_signals
    })

# 步骤4: 保存回测结果
print("\n[4/4] 保存回测结果...")

report_dir = Path('test_reports')
report_dir.mkdir(exist_ok=True)

timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
report_path = report_dir / f'backtest_today_{timestamp}.json'

with open(report_path, 'w', encoding='utf-8') as f:
    json.dump(backtest_results, f, indent=2, ensure_ascii=False, default=str)

print(f"✓ 回测报告已保存: {report_path}")

# 打印总结
print("\n" + "=" * 80)
print("回测总结")
print("=" * 80)

total_surge = sum(len(r['surge_signals']) for r in backtest_results)
total_end = sum(len(r['end_signals']) for r in backtest_results)

print(f"回测标的: {len(backtest_results)} 个")
print(f"拉升信号: {total_surge} 个")
print(f"结束信号: {total_end} 个")

# 显示拉升信号详情
if total_surge > 0:
    print(f"\n拉升信号详情:")
    for result in backtest_results:
        for signal in result['surge_signals'][:3]:  # 每个标的最多显示3个
            print(f"  {result['symbol']} @ {signal['timestamp']}")
            print(f"    概率: {signal['probabilities']}")
            print(f"    置信度: {signal['confidence']:.2%}")

print("\n" + "=" * 80)

db.close()

