#!/usr/bin/env python
# coding: utf-8
"""
训练模型并回测今天数据的一体化脚本
自动完成：训练 → 回测今天 → 生成报告
"""
import sys
import io
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, str(Path(__file__).parent))

import logging
from datetime import datetime, timedelta
import json

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

print("=" * 80)
print("训练并回测今天数据 - 一体化流程")
print("=" * 80)

# ==================== 第一部分：训练模型 ====================
print("\n" + "=" * 80)
print("第一部分：训练模型")
print("=" * 80)

model_path = Path('models/surge_predictor_best.pth')

if model_path.exists():
    print(f"\n✓ 已存在训练好的模型: {model_path}")
    use_existing = input("是否使用现有模型？(y/n，默认y): ").strip().lower()
    
    if use_existing == '' or use_existing == 'y':
        print("✓ 使用现有模型，跳过训练")
    else:
        print("\n开始重新训练...")
        import subprocess
        result = subprocess.run([
            sys.executable, 'train.py',
            '--days', '7',
            '--max-symbols', '5',
            '--force'
        ])
        
        if result.returncode != 0:
            print("\n❌ 训练失败")
            sys.exit(1)
else:
    print("\n未找到模型，开始训练...")
    print("参数: --days 7 --max-symbols 5 --force")
    
    import subprocess
    result = subprocess.run([
        sys.executable, 'train.py',
        '--days', '7',
        '--max-symbols', '5',
        '--force'
    ])
    
    if result.returncode != 0:
        print("\n❌ 训练失败")
        sys.exit(1)
    
    print("\n✓ 模型训练完成")

# ==================== 第二部分：回测今天数据 ====================
print("\n" + "=" * 80)
print("第二部分：回测今天数据")
print("=" * 80)

from backend.db_manager import DatabaseManager
from backend.model.predictor import RealtimePredictor
from backend.model.lstm_attention import SurgePredictor
from backend.data.feature_builder import FeatureBuilder
import numpy as np

# 连接数据库
db = DatabaseManager()
conn = db.get_connection()

if not conn:
    print("\n❌ 数据库连接失败")
    sys.exit(1)

today = datetime.now().date()
print(f"\n回测日期: {today}")

# 检查今天的数据
cursor = conn.cursor()
cursor.execute("""
    SELECT DISTINCT level2_symbol
    FROM market_data
    WHERE level1_date = %s
    ORDER BY level2_symbol
""", (today,))

symbols_today = [row[0] for row in cursor.fetchall()]

if not symbols_today:
    print("\n⚠️ 今天没有市场数据")
    print("将使用最近一天的数据...")
    
    cursor.execute("""
        SELECT DISTINCT level1_date
        FROM market_data
        WHERE level1_date >= CURRENT_DATE - 7
        ORDER BY level1_date DESC
        LIMIT 1
    """)
    
    recent_date = cursor.fetchone()
    if recent_date:
        today = recent_date[0]
        print(f"使用日期: {today}")
        
        cursor.execute("""
            SELECT DISTINCT level2_symbol
            FROM market_data
            WHERE level1_date = %s
        """, (today,))
        
        symbols_today = [row[0] for row in cursor.fetchall()]
    else:
        print("\n❌ 没有任何历史数据")
        sys.exit(1)

print(f"\n✓ 找到 {len(symbols_today)} 个标的: {symbols_today}")

# 检查因子数据
cursor.execute("""
    SELECT symbol, COUNT(*) as cnt
    FROM factor_values
    WHERE DATE(timestamp) = %s
    GROUP BY symbol
    HAVING COUNT(*) > 50
    ORDER BY COUNT(*) DESC
    LIMIT 5
""", (today,))

valid_symbols = cursor.fetchall()

if not valid_symbols:
    print("\n⚠️ 没有足够的因子数据")
    print("\n选项:")
    print("  A. 使用原始数据实时计算因子（较慢）")
    print("  B. 先去Module3计算因子（推荐）")
    
    choice = input("\n选择 (A/B，默认A): ").strip().upper()
    
    if choice == 'B' or choice == '':
        print("\n请先计算因子:")
        print("  cd ../module3_factor")
        print("  python app.py")
        print("  访问 http://localhost:8003")
        sys.exit(0)
    
    print("\n使用原始数据实时计算因子...")
    # TODO: 实现实时因子计算
    valid_symbols = [(s, 0) for s in symbols_today[:3]]

print(f"\n将回测 {len(valid_symbols)} 个标的")

# 加载模型
print("\n[1/3] 加载模型...")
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

# 配置因子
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

# 回测每个标的
print("\n[2/3] 开始回测...")

backtest_results = []

for symbol, factor_count in valid_symbols[:3]:
    print(f"\n标的: {symbol} (因子数: {factor_count})")
    
    # 构建特征
    start_time = datetime.combine(today, datetime.min.time())
    end_time = datetime.combine(today, datetime.max.time())
    
    try:
        features, timestamps = feature_builder.build_features(
            symbol, start_time, end_time
        )
        
        if len(features) == 0:
            print(f"  ✗ 无特征数据，跳过")
            continue
        
        print(f"  ✓ 特征数: {len(features)} 个样本")
        
        # 预测
        predictions = []
        for feat, ts in zip(features, timestamps):
            result = predictor.predict_with_confidence(feat)
            result['timestamp'] = ts
            result['symbol'] = symbol
            predictions.append(result)
        
        # 统计
        classes = [p['class'] for p in predictions]
        surge_count = classes.count(1)
        end_count = classes.count(2)
        
        print(f"  预测: 平稳={classes.count(0)}, 拉升={surge_count}, 结束={end_count}")
        
        # 高置信度信号
        surge_signals = [p for p in predictions if p['class'] == 1 and p['confidence'] > 0.70]
        end_signals = [p for p in predictions if p['class'] == 2 and p['confidence'] > 0.60]
        
        print(f"  信号: 拉升={len(surge_signals)}, 结束={len(end_signals)}")
        
        backtest_results.append({
            'symbol': symbol,
            'total_samples': len(predictions),
            'surge_signals': len(surge_signals),
            'end_signals': len(end_signals),
            'predictions': predictions
        })
        
    except Exception as e:
        print(f"  ✗ 处理失败: {e}")
        continue

# 保存结果
print("\n[3/3] 保存回测结果...")

report_dir = Path('test_reports')
report_dir.mkdir(exist_ok=True)

timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
report_path = report_dir / f'backtest_{today}_{timestamp}.json'

with open(report_path, 'w', encoding='utf-8') as f:
    json.dump(backtest_results, f, indent=2, ensure_ascii=False, default=str)

print(f"✓ 报告已保存: {report_path}")

# 总结
print("\n" + "=" * 80)
print("回测完成")
print("=" * 80)

total_surge = sum(r['surge_signals'] for r in backtest_results)
total_end = sum(r['end_signals'] for r in backtest_results)

print(f"回测标的: {len(backtest_results)} 个")
print(f"拉升信号: {total_surge} 个")
print(f"结束信号: {total_end} 个")
print(f"\n详细报告: {report_path}")
print("=" * 80)

db.close()

