#!/usr/bin/env python
# coding: utf-8
"""
XGBoost日级训练脚本（方案B）
使用日级聚合特征训练XGBoost模型
"""
import sys
import yaml
import logging
import argparse
import json
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import datetime, date, timedelta

# 添加父目录到路径
sys.path.insert(0, str(Path(__file__).parent))

from backend.db_manager import DatabaseManager
from backend.data.daily_feature_aggregator import DailyFeatureAggregator
from backend.data.label_generator import LabelGenerator
from backend.model.xgboost_model import DailySurgeXGBoost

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
    """主训练流程（XGBoost日级版本）"""
    logger.info("=" * 80)
    logger.info("XGBoost日级训练脚本（方案B）")
    logger.info("=" * 80)
    
    # 1. 加载配置
    logger.info("\n[1/11] 加载配置...")
    config = load_config(args.config)
    
    xgb_config = config.get('xgboost', {})
    daily_training_config = config.get('daily_training', {})
    factor_names = config['factors']['core_factors']
    
    logger.info(f"  核心因子数量: {len(factor_names)}")
    logger.info(f"  XGBoost参数: n_estimators={xgb_config.get('n_estimators', 200)}")
    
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
    
    logger.info(f"✓ 找到 {len(symbols)} 个标的")
    
    # 限制标的数量
    if len(symbols) > args.max_symbols:
        logger.info(f"  限制为前 {args.max_symbols} 个标的")
        symbols = symbols[:args.max_symbols]
    
    # 4. 初始化日级特征聚合器
    logger.info("\n[4/11] 初始化日级特征聚合器...")
    
    aggregator = DailyFeatureAggregator(
        db_manager=db,
        factor_names=factor_names
    )
    
    logger.info("✓ 特征聚合器初始化完成")
    
    # 5. 初始化标签生成器
    logger.info("\n[5/11] 初始化标签生成器...")
    
    label_generator = LabelGenerator(
        db_manager=db,
        config=config.get('labeling', {})
    )
    
    logger.info("✓ 标签生成器初始化完成")
    
    # 6. 按天聚合特征和生成标签
    logger.info(f"\n[6/11] 按天聚合特征和生成标签（{args.days}天）...")
    
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=args.days)
    
    all_data = []
    
    for trade_date in daterange(start_date, end_date):
        # 跳过周末
        if trade_date.weekday() >= 5:
            continue
        
        for symbol in symbols:
            try:
                # 聚合日级特征
                features = aggregator.aggregate_daily_features(symbol, trade_date)
                
                # 检查数据完整度
                if features['data_completeness'] < 10:  # 至少10%数据
                    logger.debug(f"  跳过 {symbol} {trade_date}: 数据不足")
                    continue
                
                # 生成简单日级标签
                label = label_generator.generate_daily_label_simple(symbol, trade_date)
                
                # 组合
                row = features.copy()
                row['symbol'] = symbol
                row['trade_date'] = trade_date
                row['label'] = label
                
                all_data.append(row)
                
                logger.info(f"  ✓ {symbol} {trade_date}: label={label}")
            
            except Exception as e:
                logger.error(f"  ✗ {symbol} {trade_date} 处理失败: {e}")
                continue
    
    if not all_data:
        logger.error("❌ 没有成功构建任何数据")
        return 1
    
    # 转为DataFrame
    df = pd.DataFrame(all_data)
    
    logger.info(f"✓ 数据聚合完成: {len(df)} 个交易日")
    logger.info(f"  总交易日: {df['trade_date'].nunique()}")
    logger.info(f"  标的数量: {df['symbol'].nunique()}")
    
    # 7. 检查标签分布
    logger.info("\n[7/11] 检查标签分布...")
    
    label_counts = df['label'].value_counts()
    
    logger.info(f"  平稳(0): {label_counts.get(0, 0)}")
    logger.info(f"  拉升(1): {label_counts.get(1, 0)}")
    
    if len(df) < 20:
        logger.error("❌ 样本总数太少（<20），无法训练")
        return 1
    
    # 8. 按日期分层划分数据集
    logger.info("\n[8/11] 按日期分层划分数据集...")
    
    # 获取所有唯一日期并排序
    unique_dates = sorted(df['trade_date'].unique())
    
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
    
    # 划分数据集
    train_df = df[df['trade_date'].isin(train_dates)]
    val_df = df[df['trade_date'].isin(val_dates)]
    test_df = df[df['trade_date'].isin(test_dates)]
    
    logger.info(f"  训练集: {len(train_df)} 样本")
    logger.info(f"  验证集: {len(val_df)} 样本")
    logger.info(f"  测试集: {len(test_df)} 样本")
    
    # 9. 准备特征和标签
    logger.info("\n[9/11] 准备特征和标签...")
    
    # 排除元信息列
    feature_columns = aggregator.get_feature_names()
    
    X_train = train_df[feature_columns].values
    y_train = train_df['label'].values
    
    X_val = val_df[feature_columns].values
    y_val = val_df['label'].values
    
    X_test = test_df[feature_columns].values
    y_test = test_df['label'].values
    
    logger.info(f"  特征维度: {X_train.shape[1]}")
    logger.info("✓ 数据准备完成")
    
    # 10. 初始化并训练XGBoost模型
    logger.info("\n[10/11] 初始化并训练XGBoost模型...")
    logger.info("=" * 80)
    
    model = DailySurgeXGBoost(config=xgb_config)
    
    training_result = model.train(
        X_train=X_train,
        y_train=y_train,
        X_val=X_val,
        y_val=y_val,
        feature_names=feature_columns,
        early_stopping_rounds=50
    )
    
    # 11. 测试集评估
    logger.info("\n[11/11] 测试集评估...")
    
    test_metrics = model.evaluate(X_test, y_test)
    
    logger.info(f"✓ 测试集性能:")
    logger.info(f"  Accuracy: {test_metrics['accuracy']:.4f}")
    logger.info(f"  Precision: {test_metrics['precision']:.4f}")
    logger.info(f"  Recall: {test_metrics['recall']:.4f}")
    logger.info(f"  F1-Score: {test_metrics['f1_score']:.4f}")
    
    # 获取特征重要性
    importance_df = model.get_feature_importance(top_k=20)
    
    logger.info("\nTop 20 重要特征:")
    for idx, row in importance_df.iterrows():
        logger.info(f"  {row['feature']}: {row['importance']:.4f}")
    
    # 保存模型
    logger.info("\n保存模型...")
    
    model_path = Path('models') / 'surge_predictor_xgboost_daily.pkl'
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model.save(str(model_path))
    
    # 保存特征重要性
    importance_path = Path('models') / 'feature_importance_xgboost.csv'
    importance_df.to_csv(importance_path, index=False)
    logger.info(f"✓ 特征重要性已保存: {importance_path}")
    
    # 保存训练报告
    logger.info("\n保存训练报告...")
    
    report = {
        'method': 'XGBoost_daily',
        'config': {
            'xgboost': xgb_config,
            'daily_training': daily_training_config
        },
        'data': {
            'num_symbols': len(symbols),
            'num_days': len(unique_dates),
            'num_samples': len(df),
            'train_samples': len(train_df),
            'val_samples': len(val_df),
            'test_samples': len(test_df),
            'num_features': X_train.shape[1],
            'label_distribution': label_counts.to_dict(),
            'time_range': {
                'start': start_date.isoformat(),
                'end': end_date.isoformat()
            }
        },
        'training': training_result,
        'test': test_metrics,
        'feature_importance': importance_df.head(20).to_dict('records')
    }
    
    report_path = Path('models') / 'training_report_xgboost_daily.json'
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    
    logger.info(f"✓ 训练报告已保存: {report_path}")
    
    # 关闭数据库
    db.close()
    
    logger.info("\n" + "=" * 80)
    logger.info("✓ 训练完成!")
    logger.info("=" * 80)
    logger.info(f"模型: {model_path}")
    logger.info(f"特征重要性: {importance_path}")
    logger.info(f"训练报告: {report_path}")
    logger.info("=" * 80)
    
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='XGBoost日级训练脚本（方案B）')
    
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

