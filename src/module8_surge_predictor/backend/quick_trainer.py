#!/usr/bin/env python
# coding: utf-8
"""
快速训练器
用于Web端一键启动时的快速模型训练
"""
import logging
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np

logger = logging.getLogger(__name__)


class QuickTrainer:
    """快速训练器 - 使用最少数据快速训练"""
    
    def __init__(self, db_manager, config):
        """
        初始化
        
        Args:
            db_manager: DatabaseManager实例
            config: Module8配置
        """
        self.db = db_manager
        self.config = config
        self.callbacks = []  # 进度回调函数列表
    
    def add_callback(self, callback):
        """添加进度回调函数"""
        self.callbacks.append(callback)
    
    def _notify(self, message, progress=None):
        """通知进度"""
        for callback in self.callbacks:
            try:
                callback(message, progress)
            except:
                pass
    
    def train_minimal(self, days=3, max_symbols=5, epochs=30):
        """
        使用最少数据快速训练
        
        Args:
            days: 训练天数
            max_symbols: 最大标的数
            epochs: 训练轮数
            
        Returns:
            tuple: (success, message, model_path)
        """
        try:
            self._notify("开始快速训练...")
            
            # 1. 获取标的
            self._notify("获取训练标的...", 5)
            symbols = self.db.get_available_symbols(days=days)
            
            if not symbols:
                return False, "无可用标的，请先启动Module1/2/3采集数据", None
            
            if len(symbols) > max_symbols:
                symbols = symbols[:max_symbols]
            
            self._notify(f"找到 {len(symbols)} 个标的", 10)
            
            # 2. 构建特征
            self._notify("构建训练特征...", 15)
            
            from backend.data.feature_builder import FeatureBuilder
            from backend.data.label_generator import LabelGenerator
            
            feature_builder = FeatureBuilder(
                db_manager=self.db,
                factor_names=self.config['factors']['core_factors'],
                seq_length=self.config['model']['seq_length']
            )
            
            end_time = datetime.now()
            start_time = end_time - timedelta(days=days)
            
            features, timestamps, symbol_labels = feature_builder.build_features_batch(
                symbols, start_time, end_time
            )
            
            if len(features) == 0:
                return False, "无特征数据，请确保Module3已计算因子", None
            
            self._notify(f"特征构建完成: {len(features)} 样本", 25)
            
            # 3. 生成标签
            self._notify("生成训练标签...", 30)
            
            label_gen = LabelGenerator(
                db_manager=self.db,
                config=self.config['labeling']
            )
            
            labels = label_gen.generate_labels_batch(
                timestamps, symbol_labels, start_time, end_time
            )
            
            if len(labels) == 0:
                return False, "无标签数据", None
            
            self._notify(f"标签生成完成: {len(labels)} 个", 35)
            
            # 4. 数据集划分
            self._notify("划分数据集...", 40)
            
            from sklearn.model_selection import train_test_split
            
            X = np.array(features)
            y = np.array(labels)
            
            X_train, X_temp, y_train, y_temp = train_test_split(
                X, y, test_size=0.3, random_state=42, stratify=y
            )
            X_val, X_test, y_val, y_test = train_test_split(
                X_temp, y_temp, test_size=0.5, random_state=42, stratify=y_temp
            )
            
            self._notify(f"训练集: {len(X_train)}, 验证集: {len(X_val)}", 45)
            
            # 5. 创建模型
            self._notify("创建模型...", 50)
            
            from backend.model.lstm_attention import SurgePredictor
            
            model = SurgePredictor(
                input_dim=self.config['model']['input_dim'],
                hidden_dim=self.config['model']['hidden_dim'],
                num_layers=self.config['model']['num_layers'],
                dropout=self.config['model']['dropout'],
                attention_dim=self.config['model']['attention_dim']
            )
            
            # 6. 训练
            self._notify("开始训练模型...", 55)
            
            from backend.model.trainer import ModelTrainer
            import torch
            from torch.utils.data import TensorDataset, DataLoader
            
            # 准备数据加载器
            train_dataset = TensorDataset(
                torch.FloatTensor(X_train),
                torch.LongTensor(y_train)
            )
            val_dataset = TensorDataset(
                torch.FloatTensor(X_val),
                torch.LongTensor(y_val)
            )
            
            train_loader = DataLoader(train_dataset, batch_size=32, shuffle=True)
            val_loader = DataLoader(val_dataset, batch_size=32)
            
            # 创建训练器
            trainer = ModelTrainer(model, config=self.config['training'])
            
            # 训练（带进度回调）
            def epoch_callback(epoch, total_epochs, metrics):
                progress = 55 + (epoch / total_epochs) * 35
                self._notify(f"Epoch {epoch}/{total_epochs}, 准确率: {metrics.get('val_accuracy', 0):.2%}", progress)
            
            best_model, history = trainer.train(
                train_loader, 
                val_loader, 
                epochs=epochs,
                epoch_callback=epoch_callback
            )
            
            # 7. 保存模型
            self._notify("保存模型...", 92)
            
            models_dir = Path(__file__).parent.parent / 'models'
            models_dir.mkdir(exist_ok=True)
            
            model_path = models_dir / 'surge_predictor_best.pth'
            scaler_path = models_dir / 'scaler.pkl'
            
            torch.save(best_model.state_dict(), model_path)
            
            # 保存scaler
            if hasattr(feature_builder, 'scaler') and feature_builder.scaler:
                import pickle
                with open(scaler_path, 'wb') as f:
                    pickle.dump(feature_builder.scaler, f)
            
            self._notify("模型保存完成", 95)
            
            # 8. 评估
            test_dataset = TensorDataset(
                torch.FloatTensor(X_test),
                torch.LongTensor(y_test)
            )
            test_loader = DataLoader(test_dataset, batch_size=32)
            
            test_acc = trainer.evaluate(best_model, test_loader)
            
            self._notify(f"✓ 训练完成！测试准确率: {test_acc:.2%}", 100)
            
            logger.info(f"✓ 快速训练完成，准确率: {test_acc:.2%}")
            logger.info(f"✓ 模型已保存: {model_path}")
            
            return True, f"训练成功，准确率: {test_acc:.2%}", str(model_path)
            
        except Exception as e:
            logger.error(f"快速训练失败: {e}")
            import traceback
            traceback.print_exc()
            return False, f"训练失败: {str(e)}", None

