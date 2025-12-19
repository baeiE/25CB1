#!/usr/bin/env python
# coding: utf-8
"""
盈利预测模型训练脚本

使用示例：
    python train_profit_model.py --config configs/module8_config.yaml --symbols all --days 30
"""
import sys
import os
import argparse
import logging
import yaml
import torch
import torch.nn as nn
import torch.optim as optim
import numpy as np
from datetime import datetime, timedelta, time, date
from pathlib import Path
from typing import Dict, List, Optional

# 添加路径
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../common'))

from backend.model.profit_predictor import ProfitPredictorNet, SharpeRatioLoss
from backend.data.profit_label_generator import ProfitLabelGenerator, create_profit_dataset
from backend.data.feature_builder import FeatureBuilder
from backend.db_manager import DatabaseManager

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class ProfitModelTrainer:
    """
    盈利预测模型训练器
    """
    
    def __init__(self, config: Dict):
        """
        Args:
            config: 配置字典
        """
        self.config = config
        
        # 初始化数据库
        db_config_path = config.get('database', {}).get('config_path', '../../../configs/database.yaml')
        self.db = DatabaseManager(db_config_path)
        
        # 因子配置
        self.factor_names = config.get('factors', {}).get('core_factors', [])
        
        # 模型配置
        model_config = config.get('model', {})
        self.input_dim = model_config.get('input_dim', len(self.factor_names))
        self.hidden_dim = model_config.get('hidden_dim', 64)
        self.num_layers = model_config.get('num_layers', 2)
        self.dropout = model_config.get('dropout', 0.2)
        self.seq_length = model_config.get('seq_length', 30)
        
        # 训练配置
        train_config = config.get('training', {})
        self.epochs = train_config.get('epochs', 100)
        self.batch_size = train_config.get('batch_size', 64)
        self.learning_rate = train_config.get('learning_rate', 0.001)
        self.early_stopping_patience = train_config.get('early_stopping_patience', 15)
        
        # 标签配置
        labeling_config = config.get('labeling', {})
        self.label_config = {
            'primary_window': labeling_config.get('lookforward_window', 60),
            'buy_threshold': labeling_config.get('surge_threshold', 0.003),
            'sell_threshold': -labeling_config.get('end_retreat_threshold', 0.002),
            'max_drawdown_limit': 0.01,
            'volatility_limit': 0.02
        }
        
        # 初始化组件
        self.feature_builder = FeatureBuilder(
            self.db,
            self.factor_names,
            seq_length=self.seq_length
        )
        
        self.label_generator = ProfitLabelGenerator(
            self.db,
            self.label_config
        )
        
        # 设备
        self.device = 'cuda' if torch.cuda.is_available() else 'cpu'
        logger.info(f"使用设备: {self.device}")
        
        # 模型保存路径
        self.model_dir = Path(__file__).parent / 'models'
        self.model_dir.mkdir(exist_ok=True)
    
    def get_symbols(self, symbols_arg: str) -> List[str]:
        """获取标的列表"""
        if symbols_arg == 'all':
            # 从数据库获取所有订阅标的
            try:
                conn = self.db.get_connection()
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT DISTINCT level2_symbol
                    FROM market_data
                    WHERE level3_type = 'INFO'
                    ORDER BY level2_symbol
                    LIMIT 50
                """)
                symbols = [row[0] for row in cursor.fetchall()]
                cursor.close()
                return symbols
            except Exception as e:
                logger.error(f"获取标的列表失败: {e}")
                return []
        else:
            return symbols_arg.split(',')
    
    def prepare_data(
        self,
        symbols: List[str],
        start_date: date,
        end_date: date
    ) -> tuple:
        """
        准备训练数据
        
        Returns:
            (features, labels, valid_mask)
        """
        logger.info(f"准备数据: {len(symbols)} 个标的, {start_date} ~ {end_date}")
        
        all_features = []
        all_labels = {
            'future_return': [],
            'future_volatility': [],
            'action_label': []
        }
        
        for symbol in symbols:
            try:
                start_time = datetime.combine(start_date, time(9, 30))
                end_time = datetime.combine(end_date, time(15, 0))
                
                # 构建特征
                features, timestamps = self.feature_builder.build_features(
                    symbol, start_time, end_time
                )
                
                if len(features) == 0:
                    logger.warning(f"  {symbol}: 无特征数据")
                    continue
                
                # 生成标签
                labels = self.label_generator.generate_labels(
                    symbol, timestamps
                )
                
                # 过滤有效样本
                valid_mask = labels['valid_mask']
                valid_features = features[valid_mask]
                
                if len(valid_features) == 0:
                    logger.warning(f"  {symbol}: 无有效样本")
                    continue
                
                all_features.append(valid_features)
                all_labels['future_return'].append(labels['future_return'][valid_mask])
                all_labels['future_volatility'].append(labels['future_volatility'][valid_mask])
                all_labels['action_label'].append(labels['action_label'][valid_mask])
                
                logger.info(f"  {symbol}: {len(valid_features)} 个有效样本")
                
            except Exception as e:
                logger.error(f"  {symbol} 处理失败: {e}")
                continue
        
        if not all_features:
            raise ValueError("没有收集到任何有效数据")
        
        # 合并数据
        features = np.concatenate(all_features, axis=0)
        labels = {
            key: np.concatenate(values, axis=0)
            for key, values in all_labels.items()
        }
        
        logger.info(f"数据准备完成: 总样本 {len(features)}")
        
        return features, labels
    
    def train(
        self,
        symbols: List[str],
        days: int = 30,
        val_split: float = 0.15,
        test_split: float = 0.15
    ) -> Dict:
        """
        训练模型
        
        Args:
            symbols: 标的列表
            days: 训练数据天数
            val_split: 验证集比例
            test_split: 测试集比例
        
        Returns:
            训练结果
        """
        logger.info("=" * 60)
        logger.info("开始训练盈利预测模型")
        logger.info("=" * 60)
        
        # 计算日期范围
        end_date = date.today() - timedelta(days=1)
        start_date = end_date - timedelta(days=days)
        
        # 准备数据
        features, labels = self.prepare_data(symbols, start_date, end_date)
        
        # 数据划分
        n_samples = len(features)
        indices = np.random.permutation(n_samples)
        
        test_size = int(n_samples * test_split)
        val_size = int(n_samples * val_split)
        train_size = n_samples - test_size - val_size
        
        train_indices = indices[:train_size]
        val_indices = indices[train_size:train_size+val_size]
        test_indices = indices[train_size+val_size:]
        
        logger.info(f"数据划分: 训练 {train_size}, 验证 {val_size}, 测试 {test_size}")
        
        # 创建数据集
        X_train = torch.FloatTensor(features[train_indices]).to(self.device)
        X_val = torch.FloatTensor(features[val_indices]).to(self.device)
        X_test = torch.FloatTensor(features[test_indices]).to(self.device)
        
        y_train = {
            key: torch.FloatTensor(value[train_indices]).to(self.device)
            if key != 'action_label' else torch.LongTensor(value[train_indices]).to(self.device)
            for key, value in labels.items()
        }
        y_val = {
            key: torch.FloatTensor(value[val_indices]).to(self.device)
            if key != 'action_label' else torch.LongTensor(value[val_indices]).to(self.device)
            for key, value in labels.items()
        }
        y_test = {
            key: torch.FloatTensor(value[test_indices]).to(self.device)
            if key != 'action_label' else torch.LongTensor(value[test_indices]).to(self.device)
            for key, value in labels.items()
        }
        
        # 创建模型
        model = ProfitPredictorNet(
            input_dim=features.shape[2],
            hidden_dim=self.hidden_dim,
            num_layers=self.num_layers,
            dropout=self.dropout,
            use_transformer=True
        ).to(self.device)
        
        # 损失函数和优化器
        criterion = SharpeRatioLoss(
            return_weight=1.0,
            volatility_weight=0.5,
            action_weight=0.3,
            sharpe_weight=1.0
        )
        
        optimizer = optim.Adam(model.parameters(), lr=self.learning_rate)
        scheduler = optim.lr_scheduler.ReduceLROnPlateau(
            optimizer, mode='min', factor=0.5, patience=5, min_lr=1e-6
        )
        
        # 训练循环
        best_val_loss = float('inf')
        best_epoch = 0
        patience_counter = 0
        history = {'train_loss': [], 'val_loss': [], 'sharpe': []}
        
        for epoch in range(1, self.epochs + 1):
            # 训练
            model.train()
            optimizer.zero_grad()
            
            outputs = model(X_train)
            
            targets = {
                'future_return': y_train['future_return'],
                'future_volatility': y_train['future_volatility'],
                'action_labels': y_train['action_label']
            }
            
            train_loss, train_losses = criterion(outputs, targets)
            train_loss.backward()
            
            # 梯度裁剪
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            
            optimizer.step()
            
            # 验证
            model.eval()
            with torch.no_grad():
                val_outputs = model(X_val)
                val_targets = {
                    'future_return': y_val['future_return'],
                    'future_volatility': y_val['future_volatility'],
                    'action_labels': y_val['action_label']
                }
                val_loss, val_losses = criterion(val_outputs, val_targets)
            
            # 学习率调度
            scheduler.step(val_loss)
            
            # 记录历史
            history['train_loss'].append(train_losses['total_loss'])
            history['val_loss'].append(val_losses['total_loss'])
            history['sharpe'].append(val_losses.get('sharpe_ratio', 0))
            
            # 打印进度
            if epoch % 5 == 0 or epoch == 1:
                logger.info(
                    f"Epoch {epoch}/{self.epochs} - "
                    f"Train Loss: {train_losses['total_loss']:.4f}, "
                    f"Val Loss: {val_losses['total_loss']:.4f}, "
                    f"Sharpe: {val_losses.get('sharpe_ratio', 0):.3f}"
                )
            
            # 早停检查
            if val_loss < best_val_loss:
                best_val_loss = val_loss
                best_epoch = epoch
                patience_counter = 0
                
                # 保存最佳模型
                torch.save({
                    'epoch': epoch,
                    'model_state_dict': model.state_dict(),
                    'optimizer_state_dict': optimizer.state_dict(),
                    'val_loss': best_val_loss,
                    'config': {
                        'input_dim': features.shape[2],
                        'hidden_dim': self.hidden_dim,
                        'num_layers': self.num_layers,
                        'dropout': self.dropout
                    }
                }, self.model_dir / 'profit_predictor_best.pth')
            else:
                patience_counter += 1
            
            if patience_counter >= self.early_stopping_patience:
                logger.info(f"早停触发: {self.early_stopping_patience} 个epoch无改善")
                break
        
        # 加载最佳模型
        checkpoint = torch.load(self.model_dir / 'profit_predictor_best.pth')
        model.load_state_dict(checkpoint['model_state_dict'])
        
        # 测试集评估
        model.eval()
        with torch.no_grad():
            test_outputs = model(X_test)
            test_targets = {
                'future_return': y_test['future_return'],
                'future_volatility': y_test['future_volatility'],
                'action_labels': y_test['action_label']
            }
            test_loss, test_losses = criterion(test_outputs, test_targets)
        
        # 计算测试指标
        pred_return = test_outputs['expected_return'].squeeze().cpu().numpy()
        actual_return = y_test['future_return'].cpu().numpy()
        
        # 策略收益
        pred_direction = np.sign(pred_return)
        strategy_return = pred_direction * actual_return
        
        # 统计
        avg_strategy_return = strategy_return.mean()
        sharpe = avg_strategy_return / (strategy_return.std() + 1e-8) * np.sqrt(252 * 48)  # 假设每天48个5分钟
        
        # 方向准确率
        direction_correct = (pred_direction == np.sign(actual_return)).mean()
        
        logger.info("=" * 60)
        logger.info("训练完成")
        logger.info(f"  最佳Epoch: {best_epoch}")
        logger.info(f"  测试集损失: {test_losses['total_loss']:.4f}")
        logger.info(f"  测试集夏普: {test_losses.get('sharpe_ratio', 0):.3f}")
        logger.info(f"  方向准确率: {direction_correct*100:.1f}%")
        logger.info(f"  策略收益(均值): {avg_strategy_return*100:.3f}%")
        logger.info(f"  年化夏普比率: {sharpe:.2f}")
        logger.info("=" * 60)
        
        # 保存训练报告
        report = {
            'training_time': datetime.now().isoformat(),
            'symbols': symbols,
            'date_range': f"{start_date} ~ {end_date}",
            'samples': {
                'total': n_samples,
                'train': train_size,
                'val': val_size,
                'test': test_size
            },
            'best_epoch': best_epoch,
            'test_metrics': {
                'loss': float(test_losses['total_loss']),
                'sharpe': float(test_losses.get('sharpe_ratio', 0)),
                'direction_accuracy': float(direction_correct),
                'avg_strategy_return': float(avg_strategy_return),
                'annualized_sharpe': float(sharpe)
            },
            'history': {
                key: [float(v) for v in values]
                for key, values in history.items()
            }
        }
        
        import json
        with open(self.model_dir / 'training_report_profit.json', 'w') as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        
        return report


def main():
    parser = argparse.ArgumentParser(description='训练盈利预测模型')
    parser.add_argument('--config', type=str, default='configs/module8_config.yaml',
                        help='配置文件路径')
    parser.add_argument('--symbols', type=str, default='all',
                        help='标的列表（逗号分隔）或 all')
    parser.add_argument('--days', type=int, default=30,
                        help='训练数据天数')
    
    args = parser.parse_args()
    
    # 加载配置
    config_path = Path(__file__).parent / args.config
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    # 创建训练器
    trainer = ProfitModelTrainer(config)
    
    # 获取标的
    symbols = trainer.get_symbols(args.symbols)
    
    if not symbols:
        logger.error("没有可用的标的")
        return
    
    logger.info(f"训练标的: {len(symbols)} 个")
    
    # 训练
    report = trainer.train(symbols, days=args.days)
    
    logger.info("训练完成！")


if __name__ == '__main__':
    main()
