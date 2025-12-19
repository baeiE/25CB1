#!/usr/bin/env python
# coding: utf-8
"""
端到端训练脚本
"""
import sys
import yaml
import logging
import argparse
from pathlib import Path
from datetime import datetime, timedelta
import json
import numpy as np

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


def main(args):
    """主训练流程"""
    logger.info("=" * 80)
    logger.info("可转债拉升预测模型 - 训练脚本")
    logger.info("=" * 80)
    
    # 1. 加载配置
    logger.info("\n[1/11] 加载配置...")
    config = load_config(args.config)
    
    model_config = config['model']
    training_config = config['training']
    labeling_config = config['labeling']
    factor_names = config['factors']['core_factors']
    
    logger.info(f"  核心因子数量: {len(factor_names)}")
    logger.info(f"  序列长度: {model_config['seq_length']}秒")
    logger.info(f"  训练epochs: {training_config['epochs']}")
    
    # 2. 连接数据库
    logger.info("\n[2/11] 连接数据库...")
    db = DatabaseManager()
    conn = db.get_connection()
    
    if not conn:
        logger.error("❌ 数据库连接失败")
        return 1
    
    logger.info("✓ 数据库连接成功")
    
    # 3. 获取训练标的列表
    logger.info(f"\n[3/11] 获取训练标的列表（最近{args.days}天）...")
    
    if args.symbols == 'auto':
        symbols = db.get_available_symbols(days=args.days)
    else:
        symbols = args.symbols.split(',')
    
    if not symbols:
        logger.error("❌ 没有可用的训练标的")
        return 1
    
    logger.info(f"✓ 找到 {len(symbols)} 个标的: {symbols[:5]}...")
    
    # 限制标的数量（避免数据量过大）
    if len(symbols) > args.max_symbols:
        logger.info(f"  限制为前 {args.max_symbols} 个标的")
        symbols = symbols[:args.max_symbols]
    
    # 4. 构建特征
    logger.info("\n[4/11] 构建特征...")
    
    feature_builder = FeatureBuilder(
        db_manager=db,
        factor_names=factor_names,
        seq_length=model_config['seq_length']
    )
    
    # 计算时间范围（使用交易时间）
    from backend.trading_time_filter import TradingTimeFilter
    
    end_time = TradingTimeFilter.get_valid_training_end_time()
    start_time = end_time - timedelta(days=args.days)
    
    logger.info(f"  时间范围: {start_time} ~ {end_time}")
    logger.info(f"  (使用交易时间数据)")
    
    features, timestamps, symbol_labels = feature_builder.build_features_batch(
        symbols, start_time, end_time
    )
    
    if len(features) == 0:
        logger.error("❌ 没有特征数据")
        return 1
    
    logger.info(f"✓ 特征构建完成: {features.shape}")
    
    # 保存scaler
    scaler_path = Path('models') / 'scaler.pkl'
    scaler_path.parent.mkdir(parents=True, exist_ok=True)
    feature_builder.save_scaler(str(scaler_path))
    
    # 5. 生成标签
    logger.info("\n[5/11] 生成标签...")
    
    label_generator = LabelGenerator(
        db_manager=db,
        config=labeling_config
    )
    
    # 为每个时间戳生成标签（需要知道对应的标的）
    labels_list = []
    
    for symbol in set(symbol_labels):
        # 找到该标的的所有时间戳
        symbol_indices = [i for i, s in enumerate(symbol_labels) if s == symbol]
        symbol_timestamps = [timestamps[i] for i in symbol_indices]
        
        # 生成标签
        symbol_labels_array = label_generator.generate_labels(symbol, symbol_timestamps)
        
        # 按原始顺序插入
        for idx, label in zip(symbol_indices, symbol_labels_array):
            labels_list.append((idx, label))
    
    # 排序并提取标签
    labels_list.sort(key=lambda x: x[0])
    labels = np.array([l for _, l in labels_list])
    
    logger.info(f"✓ 标签生成完成: {len(labels)} 个样本")
    
    # 6. 检查标签分布
    logger.info("\n[6/11] 检查标签分布...")
    
    distribution = label_generator.get_label_distribution(labels)
    
    logger.info(f"  {distribution}")
    
    # 检查样本数量（不再硬性限制，给出建议即可）
    surge_count = distribution.get('surge', 0)
    end_count = distribution.get('end', 0)
    total_count = len(labels)
    
    # 动态阈值：建议样本数（不强制）
    suggested_min = 10
    
    if total_count < 5:
        logger.error("❌ 样本总数太少（<5），无法训练")
        logger.error("建议：积累更多数据或增加--days参数")
        return 1
    
    if surge_count < suggested_min or end_count < suggested_min:
        logger.warning(f"⚠️ 拉升({surge_count})或结束({end_count})样本少于建议值({suggested_min})")
        logger.warning("   训练效果可能不理想，但仍可继续")
        logger.warning("   建议：积累更多数据后重新训练以获得更好效果")
        # 不再强制退出，只给出警告
    
    # 7. 划分数据集
    logger.info("\n[7/11] 划分数据集...")
    
    train_loader, val_loader, test_loader = DataLoaderFactory.create_train_val_test_loaders(
        features=features,
        labels=labels,
        batch_size=training_config['batch_size'],
        val_split=training_config['validation_split'],
        test_split=training_config['test_split'],
        use_weighted_sampler=True,
        num_workers=0
    )
    
    logger.info("✓ 数据加载器创建完成")
    
    # 8. 初始化模型
    logger.info("\n[8/11] 初始化模型...")
    
    model = SurgePredictor(
        input_dim=model_config['input_dim'],
        hidden_dim=model_config['hidden_dim'],
        num_layers=model_config['num_layers'],
        dropout=model_config['dropout'],
        attention_dim=model_config.get('attention_dim', 16)
    )
    
    logger.info("✓ 模型初始化完成")
    
    # 9. 初始化训练器
    logger.info("\n[9/11] 初始化训练器...")
    
    # 计算类别权重
    from backend.data.data_loader import SurgeDataset
    temp_dataset = SurgeDataset(features[:10], labels[:10])  # 临时数据集
    class_weights = temp_dataset.get_class_weights()
    
    trainer = ModelTrainer(
        model=model,
        device='cpu',  # CPU训练
        learning_rate=training_config['learning_rate'],
        class_weights=class_weights
    )
    
    logger.info("✓ 训练器初始化完成")
    
    # 10. 开始训练
    logger.info("\n[10/11] 开始训练...")
    logger.info("=" * 80)
    
    training_result = trainer.train(
        train_loader=train_loader,
        val_loader=val_loader,
        epochs=training_config['epochs'],
        early_stopping_patience=training_config['early_stopping_patience'],
        save_dir='models',
        model_name='surge_predictor'
    )
    
    # 11. 测试集评估
    logger.info("\n[11/11] 测试集评估...")
    
    test_loss, test_acc = trainer.evaluate(test_loader)
    
    logger.info(f"✓ 测试集性能:")
    logger.info(f"  Loss: {test_loss:.4f}")
    logger.info(f"  Accuracy: {test_acc:.4f}")
    
    # 保存训练报告
    logger.info("\n保存训练报告...")
    
    report = {
        'config': {
            'model': model_config,
            'training': training_config,
            'labeling': labeling_config
        },
        'data': {
            'num_symbols': len(symbols),
            'num_samples': len(features),
            'label_distribution': distribution,
            'time_range': {
                'start': start_time.isoformat(),
                'end': end_time.isoformat()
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
    
    report_path = Path('models') / 'training_report.json'
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    
    logger.info(f"✓ 训练报告已保存: {report_path}")
    
    # 保存到数据库
    db.save_training_metrics({
        'model_name': 'SurgePredictor',
        'train_start_time': training_result['train_start_time'],
        'train_end_time': training_result['train_end_time'],
        'epochs': training_result['total_epochs'],
        'final_train_loss': training_result['history']['train_loss'][-1],
        'final_val_loss': training_result['best_val_loss'],
        'final_train_acc': training_result['history']['train_acc'][-1],
        'final_val_acc': training_result['best_val_acc'],
        'test_acc': test_acc,
        'test_f1': None,  # TODO: 计算F1
        'model_path': 'models/surge_predictor_best.pth',
        'config': report['config']
    })
    
    # 关闭数据库连接
    db.close()
    
    logger.info("\n" + "=" * 80)
    logger.info("✓ 训练完成!")
    logger.info("=" * 80)
    logger.info(f"最佳模型: models/surge_predictor_best.pth")
    logger.info(f"Scaler: {scaler_path}")
    logger.info(f"训练报告: {report_path}")
    logger.info("=" * 80)
    
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='训练可转债拉升预测模型')
    
    parser.add_argument(
        '--config',
        type=str,
        default='configs/module8_config.yaml',
        help='配置文件路径'
    )
    
    parser.add_argument(
        '--days',
        type=int,
        default=7,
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
    
    parser.add_argument(
        '--force',
        action='store_true',
        help='强制训练（即使样本不足）'
    )
    
    args = parser.parse_args()
    
    sys.exit(main(args))

