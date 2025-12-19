#!/usr/bin/env python
# coding: utf-8
"""
批量生成历史信号数据
从Module2收集的历史市场数据生成Module8预测信号
用于Module6的历史回测功能
"""
import sys
import io
from pathlib import Path
from datetime import datetime, timedelta, time as dt_time
import json
import argparse
import numpy as np
import pandas as pd

# 设置UTF-8输出
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, str(Path(__file__).parent))

print("=" * 80)
print("Module8 - 批量生成历史信号")
print("=" * 80)

# 导入模块
from backend.db_manager import DatabaseManager
from backend.model.predictor import RealtimePredictor
from backend.model.lstm_attention import SurgePredictor
from backend.data.feature_builder import FeatureBuilder
from backend.score_calculator import ScoreCalculator


def parse_args():
    """解析命令行参数"""
    parser = argparse.ArgumentParser(description='批量生成历史信号数据')
    parser.add_argument('--start-date', type=str, help='开始日期 YYYY-MM-DD')
    parser.add_argument('--end-date', type=str, help='结束日期 YYYY-MM-DD')
    parser.add_argument('--days', type=int, default=30, help='处理最近N天数据（默认30）')
    parser.add_argument('--symbols', type=str, nargs='*', help='指定标的列表（不指定则处理所有）')
    parser.add_argument('--min-samples', type=int, default=30, help='最少样本数（默认30）')
    parser.add_argument('--skip-existing', action='store_true', help='跳过已有信号的日期')
    parser.add_argument('--batch-size', type=int, default=100, help='批量保存大小（默认100）')
    return parser.parse_args()


def check_model():
    """检查模型是否存在"""
    model_path = Path('models/surge_predictor_best.pth')
    if not model_path.exists():
        print("\n❌ 错误: 未找到训练好的模型")
        print("\n请先训练模型:")
        print("  cd src/module8_surge_predictor")
        print("  python train.py --days 7 --max-symbols 5")
        sys.exit(1)
    
    scaler_path = Path('models/scaler.pkl')
    if not scaler_path.exists():
        scaler_path = Path('models/test_scaler.pkl')
    
    return model_path, scaler_path


def get_date_range(args, db_manager):
    """获取要处理的日期范围"""
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    
    # 查询数据库中的日期范围
    cursor.execute("""
        SELECT MIN(level1_date), MAX(level1_date), COUNT(DISTINCT level1_date)
        FROM market_data
    """)
    min_date, max_date, total_days = cursor.fetchone()
    
    print(f"\n数据库日期范围: {min_date} 至 {max_date} ({total_days} 天)")
    
    # 确定处理范围
    if args.start_date and args.end_date:
        start_date = datetime.strptime(args.start_date, '%Y-%m-%d').date()
        end_date = datetime.strptime(args.end_date, '%Y-%m-%d').date()
    elif args.days:
        end_date = max_date
        start_date = end_date - timedelta(days=args.days)
    else:
        start_date = min_date
        end_date = max_date
    
    print(f"处理日期范围: {start_date} 至 {end_date}")
    
    return start_date, end_date


def get_symbols_for_date(cursor, target_date, min_samples, symbol_filter=None):
    """获取指定日期有足够数据的标的"""
    cursor.execute("""
        SELECT symbol, COUNT(*) as factor_count
        FROM factor_values
        WHERE DATE(timestamp) = %s
        GROUP BY symbol
        HAVING COUNT(*) >= %s
        ORDER BY COUNT(*) DESC
    """, (target_date, min_samples))
    
    symbols = [(row[0], row[1]) for row in cursor.fetchall()]
    
    # 如果指定了标的过滤
    if symbol_filter:
        symbols = [(sym, cnt) for sym, cnt in symbols if sym in symbol_filter]
    
    return symbols


def check_existing_signals(cursor, target_date):
    """检查是否已有指定日期的信号"""
    cursor.execute("""
        SELECT COUNT(*) FROM surge_predictions
        WHERE DATE(timestamp) = %s
    """, (target_date,))
    
    count = cursor.fetchone()[0]
    return count > 0


def generate_signals_for_date(
    target_date,
    symbols,
    predictor,
    feature_builder,
    score_calculator,
    db_manager
):
    """为指定日期生成信号"""
    
    predictions = []
    
    for symbol, factor_count in symbols:
        try:
            # 构建该日期的特征
            start_time = datetime.combine(target_date, dt_time(9, 30))
            end_time = datetime.combine(target_date, dt_time(15, 0))
            
            features, timestamps = feature_builder.build_features(
                symbol, start_time, end_time
            )
            
            if len(features) == 0:
                continue
            
            # 批量预测
            probs, attn_weights = predictor.predict(features, return_attention=True)
            
            # 获取该标的的价格数据
            price_df = db_manager.get_market_data(symbol, start_time, end_time)
            
            # 为每个样本生成信号记录
            for i, (prob, attn, ts) in enumerate(zip(probs, attn_weights, timestamps)):
                # 概率: [prob_stable, prob_surge, prob_end]
                prob_stable = float(prob[0])
                prob_surge = float(prob[1])
                prob_end = float(prob[2])
                predicted_label = int(np.argmax(prob))
                
                # 确定信号类型和强度（提高阈值以提高信号质量）
                signal_type = 'HOLD'
                signal_strength = 0.0
                
                # 提高BUY信号阈值：从70%提高到75%，减少假信号
                if predicted_label == 1 and prob_surge >= 0.75:
                    signal_type = 'BUY'
                    signal_strength = prob_surge
                # 提高SELL信号阈值：从60%提高到65%，更及时止损
                elif predicted_label == 2 and prob_end >= 0.65:
                    signal_type = 'SELL'
                    signal_strength = prob_end
                
                # 获取当前价格
                current_price = None
                if not price_df.empty:
                    price_row = price_df[price_df['push_time'] <= ts].tail(1)
                    if not price_row.empty:
                        current_price = float(price_row.iloc[0]['latest_price'])
                
                # 计算综合得分（使用完整的因子计算）
                composite_score = 0.0
                score_breakdown = None
                
                if signal_type in ['BUY', 'SELL']:
                    try:
                        # 尝试从数据库获取因子值进行完整得分计算
                        # 获取该时间点的因子值
                        factor_df = db_manager.get_factor_data(
                            symbol=symbol,
                            start_time=ts - timedelta(minutes=5),  # 向前5分钟查找
                            end_time=ts + timedelta(minutes=1),    # 向后1分钟查找
                            factor_names=None  # 获取所有因子
                        )
                        
                        if not factor_df.empty:
                            # 找到最接近的时间点
                            factor_df['time_diff'] = abs((factor_df.index - ts).total_seconds())
                            closest_row = factor_df.loc[factor_df['time_diff'].idxmin()]
                            
                            # 提取因子值字典
                            factors_dict = {}
                            for factor_name in score_calculator.factor_groups.values():
                                for fname in factor_name:
                                    if fname in closest_row.index:
                                        factors_dict[fname] = float(closest_row[fname])
                            
                            # 使用ScoreCalculator计算完整得分
                            if factors_dict:
                                score_result = score_calculator.calculate_composite_score(
                                    prob_surge=prob_surge if signal_type == 'BUY' else prob_end,
                                    factors=factors_dict,
                                    signal_type=signal_type
                                )
                                composite_score = score_result['composite_score']
                                score_breakdown = score_result['breakdown']
                            else:
                                # 如果没有因子值，使用简化计算但提高基准
                                composite_score = signal_strength * 100
                                score_breakdown = {
                                    'model_confidence': signal_strength * 100 * 0.5,  # 提高模型权重
                                    'price_momentum': 0,
                                    'volume': 0,
                                    'order_flow': 0,
                                    'surge_factors': 0,
                                    'sentiment': 0
                                }
                        else:
                            # 如果没有因子数据，使用简化计算但提高基准
                            composite_score = signal_strength * 100
                            score_breakdown = {
                                'model_confidence': signal_strength * 100 * 0.5,  # 提高模型权重
                                'price_momentum': 0,
                                'volume': 0,
                                'order_flow': 0,
                                'surge_factors': 0,
                                'sentiment': 0
                            }
                    except Exception as e:
                        # 如果获取因子失败，使用简化计算
                        print(f"  警告: 获取因子值失败，使用简化得分计算: {e}")
                        composite_score = signal_strength * 100
                        score_breakdown = {
                            'model_confidence': signal_strength * 100 * 0.5,
                            'price_momentum': 0,
                            'volume': 0,
                            'order_flow': 0,
                            'surge_factors': 0,
                            'sentiment': 0
                        }
                
                # 提取重要因子
                factor_names = feature_builder.factor_names
                top_factors = {}
                if attn is not None and len(attn) > 0:
                    # 注意力权重对应seq_length个时间步
                    # 取最后一个时间步的因子值
                    last_features = features[i][-1]  # [num_factors]
                    
                    # 计算每个因子的重要性（因子值 * 平均注意力）
                    avg_attn = np.mean(attn)
                    factor_importance = {
                        factor_names[j]: float(last_features[j] * avg_attn)
                        for j in range(min(len(factor_names), len(last_features)))
                    }
                    
                    # 取前5个最重要的
                    sorted_factors = sorted(
                        factor_importance.items(),
                        key=lambda x: abs(x[1]),
                        reverse=True
                    )
                    top_factors = dict(sorted_factors[:5])
                
                # 创建预测记录
                prediction = {
                    'symbol': symbol,
                    'timestamp': ts,
                    'prob_stable': prob_stable,
                    'prob_surge': prob_surge,
                    'prob_end': prob_end,
                    'predicted_label': predicted_label,
                    'current_price': current_price,
                    'signal_type': signal_type,
                    'signal_strength': signal_strength,
                    'composite_score': composite_score,
                    'score_breakdown': json.dumps(score_breakdown) if score_breakdown else None,
                    'top_factors': json.dumps(top_factors) if top_factors else None,
                    'attention_weights': ','.join([f'{w:.4f}' for w in attn]) if attn is not None else None,
                    'trigger_price': current_price,
                    'pnl_if_acted': None  # 可以后续计算
                }
                
                predictions.append(prediction)
        
        except Exception as e:
            print(f"  ✗ {symbol} 处理失败: {e}")
            continue
    
    return predictions


def save_predictions_batch(predictions, db_manager):
    """批量保存预测结果到数据库"""
    if not predictions:
        return 0
    
    success = db_manager.save_predictions(predictions)
    return len(predictions) if success else 0


def main():
    """主函数"""
    args = parse_args()
    
    # 1. 检查模型
    print("\n[1/6] 检查模型...")
    model_path, scaler_path = check_model()
    print(f"✓ 模型: {model_path}")
    print(f"✓ Scaler: {scaler_path}")
    
    # 2. 连接数据库
    print("\n[2/6] 连接数据库...")
    db_manager = DatabaseManager()
    conn = db_manager.get_connection()
    if not conn:
        print("❌ 数据库连接失败")
        sys.exit(1)
    print("✓ 数据库连接成功")
    
    # 3. 确定日期范围
    print("\n[3/6] 确定处理范围...")
    start_date, end_date = get_date_range(args, db_manager)
    
    # 4. 加载模型和工具
    print("\n[4/6] 加载模型...")
    predictor = RealtimePredictor.load_from_checkpoint(
        str(model_path),
        SurgePredictor,
        device='cpu'
    )
    print("✓ 模型加载成功")
    
    # 配置因子列表
    factor_names = [
        'InstantReturn', 'Acceleration', 'PriceBreakout',
        'BigOrderInflow', 'VolumeConcentration', 'VPDivergence',
        'OrderEatingSpeed', 'OrderWallStability', 'BigOrderWithdraw',
        'FollowStrength', 'ChaseRisk', 'PulseIntensity',
        'ExhaustionCounter', 'VWAP', 'BigOrderRatio',
        'VolumeImpulse', 'RSI14', 'Momentum'
    ]
    
    feature_builder = FeatureBuilder(
        db_manager=db_manager,
        factor_names=factor_names,
        seq_length=30
    )
    
    if scaler_path.exists():
        feature_builder.load_scaler(str(scaler_path))
        print("✓ Scaler加载成功")
    
    # 初始化得分计算器（使用默认配置）
    score_calculator = ScoreCalculator()
    
    # 5. 按日期处理
    print("\n[5/6] 开始批量处理...")
    print("=" * 80)
    
    cursor = conn.cursor()
    current_date = start_date
    total_predictions = 0
    processed_days = 0
    skipped_days = 0
    
    while current_date <= end_date:
        print(f"\n处理日期: {current_date}")
        
        # 检查是否已有该日期的数据
        if args.skip_existing and check_existing_signals(cursor, current_date):
            print(f"  ⊙ 已有信号数据，跳过")
            skipped_days += 1
            current_date += timedelta(days=1)
            continue
        
        # 获取该日期的标的列表
        symbols = get_symbols_for_date(
            cursor,
            current_date,
            args.min_samples,
            args.symbols
        )
        
        if not symbols:
            print(f"  ✗ 无符合条件的标的")
            current_date += timedelta(days=1)
            continue
        
        print(f"  找到 {len(symbols)} 个标的:")
        for sym, cnt in symbols[:5]:
            print(f"    - {sym}: {cnt} 条因子")
        if len(symbols) > 5:
            print(f"    ... 还有 {len(symbols)-5} 个")
        
        # 生成信号
        predictions = generate_signals_for_date(
            current_date,
            symbols,
            predictor,
            feature_builder,
            score_calculator,
            db_manager
        )
        
        # 保存到数据库
        if predictions:
            saved_count = save_predictions_batch(predictions, db_manager)
            total_predictions += saved_count
            processed_days += 1
            print(f"  ✓ 保存 {saved_count} 条信号")
        else:
            print(f"  ✗ 未生成信号")
        
        current_date += timedelta(days=1)
    
    # 6. 汇总统计
    print("\n" + "=" * 80)
    print("[6/6] 处理完成")
    print("=" * 80)
    print(f"\n统计:")
    print(f"  处理天数: {processed_days}")
    print(f"  跳过天数: {skipped_days}")
    print(f"  生成信号: {total_predictions} 条")
    
    # 查询数据库最终统计
    cursor.execute("""
        SELECT 
            COUNT(*) as total,
            COUNT(DISTINCT symbol) as symbols,
            MIN(timestamp) as min_time,
            MAX(timestamp) as max_time,
            AVG(composite_score) as avg_score
        FROM surge_predictions
    """)
    total, symbols_count, min_time, max_time, avg_score = cursor.fetchone()
    
    print(f"\n数据库统计:")
    print(f"  总信号数: {total}")
    print(f"  标的数量: {symbols_count}")
    print(f"  时间范围: {min_time} 至 {max_time}")
    print(f"  平均得分: {avg_score:.2f}" if avg_score else "  平均得分: N/A")
    
    print("\n✓ 历史信号生成完成！")
    print("\n现在可以在 Module6 (http://127.0.0.1:8006) 使用历史回测功能了。")


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n用户中断")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ 错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

