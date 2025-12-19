#!/usr/bin/env python
# coding: utf-8
"""
LSTM日级训练脚本（方案A）
使用日级数据片段训练LSTM+Attention模型
"""
import sys
import yaml
import logging
import argparse
import json
import numpy as np
from pathlib import Path
from datetime import datetime, date, timedelta

# 添加父目录到路径
sys.path.insert(0, str(Path(__file__).parent))

from backend.db_manager import DatabaseManager
from backend.data.feature_builder import FeatureBuilder
from backend.data.label_generator import LabelGenerator
from backend.data.data_loader import DataLoaderFactory
from backend.model.lstm_attention import SurgePredictor
from backend.model.trainer import ModelTrainer

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def load_config(config_path='configs/module8_config.yaml'):
    """加载配置文件"""
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    return config


def daterange(start_date: date, end_date: date):
    """日期范围生成器"""
    for n in range(int((end_date - start_date).days) + 1):
        yield start_date + timedelta(n)


def main(args):
    """主训练流程（日级版本）"""
    logger.info("=" * 80)
    logger.info("LSTM日级训练脚本（方案A）")
    logger.info("=" * 80)
    
    # 1. 加载配置
    logger.info("\n[1/12] 加载配置...")
    config = load_config(args.config)
    
    model_config = config['model']
    training_config = config['training']
    daily_training_config = config.get('daily_training', {})
    labeling_config = config['labeling']
    data_quality_config = config.get('data_quality', {})
    factor_names = config['factors']['core_factors']
    
    min_segment_duration = data_quality_config.get('min_segment_duration', 180)
    
    logger.info(f"  核心因子数量: {len(factor_names)}")
    logger.info(f"  序列长度: {model_config['seq_length']}秒")
    logger.info(f"  训练epochs: {training_config['epochs']}")
    logger.info(f"  最小片段时长: {min_segment_duration}秒")
    
    # 2. 连接数据库
    logger.info("\n[2/12] 连接数据库...")
    db = DatabaseManager()
    conn = db.get_connection()
    
    if not conn:
        logger.error("❌ 数据库连接失败")
        return 1
    
    logger.info("✓ 数据库连接成功")
    
    # 3. 获取训练标的列表
    logger.info(f"\n[3/12] 获取训练标的列表（最近{args.days}天）...")
    
    if args.symbols == 'auto':
        symbols = db.get_available_symbols(days=args.days)
    else:
        symbols = args.symbols.split(',')
    
    if not symbols:
        logger.error("❌ 没有可用的训练标的")
        return 1
    
    logger.info(f"✓ 找到 {len(symbols)} 个标的")
    
    # 限制标的数量
    if len(symbols) > args.max_symbols:
        logger.info(f"  限制为前 {args.max_symbols} 个标的")
        symbols = symbols[:args.max_symbols]
    
    # 4. 初始化特征构建器
    logger.info("\n[4/12] 初始化特征构建器...")
    
    feature_builder = FeatureBuilder(
        db_manager=db,
        factor_names=factor_names,
        seq_length=model_config['seq_length']
    )
    
    logger.info("✓ 特征构建器初始化完成")
    
    # 5. 初始化标签生成器
    logger.info("\n[5/12] 初始化标签生成器...")
    
    label_generator = LabelGenerator(
        db_manager=db,
        config=labeling_config
    )
    
    logger.info("✓ 标签生成器初始化完成")
    
    # 6. 按天构建特征和标签
    logger.info(f"\n[6/12] 按天构建特征和标签（{args.days}天）...")
    
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=args.days)
    
    all_features = []
    all_labels = []
    daily_metadata = []
    
    for trade_date in daterange(start_date, end_date):
        # 跳过周末
        if trade_date.weekday() >= 5:
            continue
        
        for symbol in symbols:
            try:
                # 构建日级特征
                features, timestamps, segment_info = feature_builder.build_features_by_day_segments(
                    symbol=symbol,
                    trade_date=trade_date,
                    min_segment_duration=min_segment_duration
                )
                
                if len(features) == 0:
                    logger.debug(f"  跳过 {symbol} {trade_date}: 无有效片段")
                    continue
                
                # 生成日级标签
                labels, label_stats = label_generator.generate_labels_by_day_segments(
                    symbol=symbol,
                    trade_date=trade_date,
                    timestamps=timestamps,
                    segment_info=segment_info
                )
                
                # 过滤掉无效样本（label=-1）
                valid_mask = labels != -1
                valid_features = features[valid_mask]
                valid_labels = labels[valid_mask]
                
                if len(valid_features) < daily_training_config.get('min_samples_per_day', 10):
                    logger.debug(f"  跳过 {symbol} {trade_date}: 有效样本不足({len(valid_features)})")
                    continue
                
                # 保存
                all_features.append(valid_features)
                all_labels.append(valid_labels)
                
                # 记录元数据
                for i in range(len(valid_features)):
                    daily_metadata.append({
                        'symbol': symbol,
                        'date': trade_date,
                        'sample_index': i
                    })
                
                logger.info(f"  ✓ {symbol} {trade_date}: {len(valid_features)} 个有效样本")
            
            except Exception as e:
                logger.error(f"  ✗ {symbol} {trade_date} 构建失败: {e}")
                continue
    
    if not all_features:
        logger.error("❌ 没有成功构建任何特征")
        return 1
    
    # 合并所有特征和标签
    features = np.concatenate(all_features, axis=0)
    labels = np.concatenate(all_labels, axis=0)
    
    logger.info(f"✓ 特征和标签构建完成: {features.shape}")
    logger.info(f"  总交易日: {len(set([m['date'] for m in daily_metadata]))}")
    logger.info(f"  总样本数: {len(features)}")
    
    # 保存scaler
    scaler_path = Path('models') / 'scaler_daily.pkl'
    scaler_path.parent.mkdir(parents=True, exist_ok=True)
    feature_builder.save_scaler(str(scaler_path))
    
    # 7. 检查标签分布
    logger.info("\n[7/12] 检查标签分布...")
    
    distribution = label_generator.get_label_distribution(labels)
    
    logger.info(f"  {distribution}")
    
    if len(labels) < 50:
        logger.error("❌ 样本总数太少（<50），无法训练")
        return 1
    
    # 8. 按日期分层划分数据集
    logger.info("\n[8/12] 按日期分层划分数据集...")
    
    # 获取所有唯一日期并排序
    unique_dates = sorted(set([m['date'] for m in daily_metadata]))
    
    logger.info(f"  总交易日: {len(unique_dates)}")
    
    # 按比例划分日期
    train_ratio = daily_training_config.get('train_ratio', 0.7)
    val_ratio = daily_training_config.get('val_ratio', 0.15)
    
    train_cutoff = int(len(unique_dates) * train_ratio)
    val_cutoff = int(len(unique_dates) * (train_ratio + val_ratio))
    
    train_dates = set(unique_dates[:train_cutoff])
    val_dates = set(unique_dates[train_cutoff:val_cutoff])
    test_dates = set(unique_dates[val_cutoff:])
    
    logger.info(f"  训练日期: {len(train_dates)} 天")
    logger.info(f"  验证日期: {len(val_dates)} 天")
    logger.info(f"  测试日期: {len(test_dates)} 天")
    
    # 根据日期过滤样本
    train_mask = np.array([daily_metadata[i]['date'] in train_dates for i in range(len(daily_metadata))])
    val_mask = np.array([daily_metadata[i]['date'] in val_dates for i in range(len(daily_metadata))])
    test_mask = np.array([daily_metadata[i]['date'] in test_dates for i in range(len(daily_metadata))])
    
    X_train, y_train = features[train_mask], labels[train_mask]
    X_val, y_val = features[val_mask], labels[val_mask]
    X_test, y_test = features[test_mask], labels[test_mask]
    
    logger.info(f"  训练集: {X_train.shape[0]} 样本")
    logger.info(f"  验证集: {X_val.shape[0]} 样本")
    logger.info(f"  测试集: {X_test.shape[0]} 样本")
    
    # 9. 创建数据加载器
    logger.info("\n[9/12] 创建数据加载器...")
    
    from backend.data.data_loader import SurgeDataset
    from torch.utils.data import DataLoader
    
    train_dataset = SurgeDataset(X_train, y_train)
    val_dataset = SurgeDataset(X_val, y_val)
    test_dataset = SurgeDataset(X_test, y_test)
    
    train_loader = DataLoader(
        train_dataset,
        batch_size=training_config['batch_size'],
        shuffle=True,
        num_workers=0
    )
    
    val_loader = DataLoader(
        val_dataset,
        batch_size=training_config['batch_size'],
        shuffle=False,
        num_workers=0
    )
    
    test_loader = DataLoader(
        test_dataset,
        batch_size=training_config['batch_size'],
        shuffle=False,
        num_workers=0
    )
    
    logger.info("✓ 数据加载器创建完成")
    
    # 10. 初始化模型
    logger.info("\n[10/12] 初始化LSTM模型...")
    
    model = SurgePredictor(
        input_dim=model_config['input_dim'],
        hidden_dim=model_config['hidden_dim'],
        num_layers=model_config['num_layers'],
        dropout=model_config['dropout'],
        attention_dim=model_config.get('attention_dim', 16)
    )
    
    logger.info("✓ 模型初始化完成")
    
    # 11. 初始化训练器并训练
    logger.info("\n[11/12] 初始化训练器并开始训练...")
    
    # 计算类别权重
    class_weights = train_dataset.get_class_weights()
    
    trainer = ModelTrainer(
        model=model,
        device='cpu',
        learning_rate=training_config['learning_rate'],
        class_weights=class_weights
    )
    
    logger.info("=" * 80)
    
    training_result = trainer.train(
        train_loader=train_loader,
        val_loader=val_loader,
        epochs=training_config['epochs'],
        early_stopping_patience=training_config['early_stopping_patience'],
        save_dir='models',
        model_name='surge_predictor_daily'
    )
    
    # 12. 测试集评估
    logger.info("\n[12/12] 测试集评估...")
    
    test_loss, test_acc = trainer.evaluate(test_loader)
    
    logger.info(f"✓ 测试集性能:")
    logger.info(f"  Loss: {test_loss:.4f}")
    logger.info(f"  Accuracy: {test_acc:.4f}")
    
    # 保存训练报告
    logger.info("\n保存训练报告...")
    
    report = {
        'method': 'LSTM_daily',
        'config': {
            'model': model_config,
            'training': training_config,
            'daily_training': daily_training_config,
            'labeling': labeling_config
        },
        'data': {
            'num_symbols': len(symbols),
            'num_days': len(unique_dates),
            'num_samples': len(features),
            'train_samples': len(X_train),
            'val_samples': len(X_val),
            'test_samples': len(X_test),
            'label_distribution': distribution,
            'time_range': {
                'start': start_date.isoformat(),
                'end': end_date.isoformat()
            }
        },
        'training': {
            'total_epochs': training_result['total_epochs'],
            'total_time_seconds': training_result['total_time'],
            'best_val_loss': training_result['best_val_loss'],
            'best_val_acc': training_result['best_val_acc']
        },
        'test': {
            'test_loss': test_loss,
            'test_acc': test_acc
        },
        'history': training_result['history']
    }
    
    report_path = Path('models') / 'training_report_lstm_daily.json'
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    
    logger.info(f"✓ 训练报告已保存: {report_path}")
    
    # 关闭数据库
    db.close()
    
    logger.info("\n" + "=" * 80)
    logger.info("✓ 训练完成!")
    logger.info("=" * 80)
    logger.info(f"最佳模型: models/surge_predictor_daily_best.pth")
    logger.info(f"Scaler: {scaler_path}")
    logger.info(f"训练报告: {report_path}")
    logger.info("=" * 80)
    
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='LSTM日级训练脚本（方案A）')
    
    parser.add_argument(
        '--config',
        type=str,
        default='configs/module8_config.yaml',
        help='配置文件路径'
    )
    
    parser.add_argument(
        '--days',
        type=int,
        default=30,
        help='训练数据天数'
    )
    
    parser.add_argument(
        '--symbols',
        type=str,
        default='auto',
        help='标的列表（逗号分隔）或 auto 自动获取'
    )
    
    parser.add_argument(
        '--max-symbols',
        type=int,
        default=10,
        help='最大标的数量'
    )
    
    args = parser.parse_args()
    
    sys.exit(main(args))

