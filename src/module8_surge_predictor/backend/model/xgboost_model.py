#!/usr/bin/env python
# coding: utf-8
"""
XGBoost拉升预测模型（方案B）
基于日级聚合特征的轻量级模型
"""
import xgboost as xgb
import numpy as np
import pandas as pd
from sklearn.model_selection import cross_val_score
from sklearn.metrics import accuracy_score, precision_recall_fscore_support
from typing import Dict, Tuple, Optional
import logging
import pickle
from pathlib import Path

logger = logging.getLogger(__name__)


class DailySurgeXGBoost:
    """
    基于日级聚合特征的XGBoost模型
    
    特点：
    - 输入：日级聚合特征（~200维）
    - 输出：3分类（平稳/拉升/结束）
    - 快速训练和推理
    - 可解释性强（特征重要性）
    """
    
    def __init__(self, config: Optional[Dict] = None):
        """
        Args:
            config: XGBoost配置，包含n_estimators, max_depth等
        """
        if config is None:
            config = {}
        
        self.config = config
        
        # 初始化XGBoost分类器
        self.model = xgb.XGBClassifier(
            n_estimators=config.get('n_estimators', 200),
            max_depth=config.get('max_depth', 6),
            learning_rate=config.get('learning_rate', 0.05),
            subsample=config.get('subsample', 0.8),
            colsample_bytree=config.get('colsample_bytree', 0.8),
            min_child_weight=config.get('min_child_weight', 1),
            gamma=config.get('gamma', 0),
            reg_alpha=config.get('reg_alpha', 0),
            reg_lambda=config.get('reg_lambda', 1),
            objective='multi:softmax',
            num_class=3,
            eval_metric='mlogloss',
            use_label_encoder=False,
            random_state=42,
            n_jobs=-1  # 使用所有CPU核心
        )
        
        self.is_trained = False
        self.feature_names = None
        self.feature_importance = None
        
        logger.info("XGBoost模型初始化完成")
        logger.info(f"  参数: n_estimators={self.model.n_estimators}, max_depth={self.model.max_depth}")
    
    def train(
        self,
        X_train: np.ndarray,
        y_train: np.ndarray,
        X_val: Optional[np.ndarray] = None,
        y_val: Optional[np.ndarray] = None,
        feature_names: Optional[list] = None,
        early_stopping_rounds: int = 50
    ) -> Dict:
        """
        训练模型
        
        Args:
            X_train: 训练特征 [num_samples, num_features]
            y_train: 训练标签 [num_samples]
            X_val: 验证特征
            y_val: 验证标签
            feature_names: 特征名称列表
            early_stopping_rounds: 早停轮数
        
        Returns:
            dict: 训练历史和指标
        """
        logger.info("=" * 60)
        logger.info("开始训练XGBoost模型")
        logger.info("=" * 60)
        
        logger.info(f"训练集大小: {X_train.shape}")
        if X_val is not None:
            logger.info(f"验证集大小: {X_val.shape}")
        
        # 保存特征名称
        if feature_names:
            self.feature_names = feature_names
        else:
            self.feature_names = [f"feature_{i}" for i in range(X_train.shape[1])]
        
        # 准备评估集
        eval_set = [(X_train, y_train)]
        if X_val is not None and y_val is not None:
            eval_set.append((X_val, y_val))
        
        # 训练
        self.model.fit(
            X_train,
            y_train,
            eval_set=eval_set,
            verbose=True,
            early_stopping_rounds=early_stopping_rounds if X_val is not None else None
        )
        
        self.is_trained = True
        
        # 计算特征重要性
        self.feature_importance = self.model.feature_importances_
        
        # 评估
        train_acc = self.model.score(X_train, y_train)
        
        val_acc = None
        if X_val is not None and y_val is not None:
            val_acc = self.model.score(X_val, y_val)
        
        logger.info("=" * 60)
        logger.info("训练完成")
        logger.info(f"训练集准确率: {train_acc:.4f}")
        if val_acc:
            logger.info(f"验证集准确率: {val_acc:.4f}")
        logger.info("=" * 60)
        
        # 返回训练历史
        result = {
            'train_acc': train_acc,
            'val_acc': val_acc,
            'best_iteration': self.model.best_iteration if hasattr(self.model, 'best_iteration') else None,
            'num_features': X_train.shape[1]
        }
        
        return result
    
    def predict(self, X: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """
        预测
        
        Args:
            X: 特征 [num_samples, num_features]
        
        Returns:
            predictions: 预测类别 [num_samples]
            probabilities: 预测概率 [num_samples, 3]
        """
        if not self.is_trained:
            raise ValueError("模型未训练，请先调用train()")
        
        # 预测概率
        # 注意：XGBoost的predict_proba可能返回各类别的概率
        # 对于multi:softmax目标，需要特殊处理
        
        # 先预测类别
        predictions = self.model.predict(X)
        
        # 尝试获取概率（需要重新训练为multi:softprob）
        # 这里简化处理：将预测类别转为one-hot形式
        num_samples = len(predictions)
        probabilities = np.zeros((num_samples, 3))
        
        for i, pred in enumerate(predictions):
            probabilities[i, int(pred)] = 1.0
        
        return predictions, probabilities
    
    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """
        预测概率（如果模型支持）
        
        Args:
            X: 特征
        
        Returns:
            probabilities: [num_samples, 3]
        """
        if not self.is_trained:
            raise ValueError("模型未训练")
        
        # 对于multi:softmax，XGBoost不直接返回概率
        # 需要改用multi:softprob目标
        # 这里返回简化的预测结果
        predictions = self.model.predict(X)
        
        num_samples = len(predictions)
        probabilities = np.zeros((num_samples, 3))
        
        for i, pred in enumerate(predictions):
            probabilities[i, int(pred)] = 1.0
        
        return probabilities
    
    def evaluate(self, X_test: np.ndarray, y_test: np.ndarray) -> Dict:
        """
        评估模型
        
        Returns:
            dict: 评估指标
        """
        if not self.is_trained:
            raise ValueError("模型未训练")
        
        # 预测
        predictions, probabilities = self.predict(X_test)
        
        # 计算指标
        accuracy = accuracy_score(y_test, predictions)
        precision, recall, f1, support = precision_recall_fscore_support(
            y_test, predictions, average='weighted', zero_division=0
        )
        
        # 按类别统计
        precision_per_class, recall_per_class, f1_per_class, support_per_class = \
            precision_recall_fscore_support(y_test, predictions, average=None, zero_division=0)
        
        metrics = {
            'accuracy': float(accuracy),
            'precision': float(precision),
            'recall': float(recall),
            'f1_score': float(f1),
            'per_class': {
                'precision': precision_per_class.tolist(),
                'recall': recall_per_class.tolist(),
                'f1_score': f1_per_class.tolist(),
                'support': support_per_class.tolist()
            }
        }
        
        logger.info("测试集评估结果:")
        logger.info(f"  准确率: {accuracy:.4f}")
        logger.info(f"  精确率: {precision:.4f}")
        logger.info(f"  召回率: {recall:.4f}")
        logger.info(f"  F1分数: {f1:.4f}")
        
        return metrics
    
    def get_feature_importance(self, top_k: int = 20) -> pd.DataFrame:
        """
        获取特征重要性
        
        Args:
            top_k: 返回前K个重要特征
        
        Returns:
            DataFrame: 特征重要性排序
        """
        if not self.is_trained:
            raise ValueError("模型未训练")
        
        if self.feature_importance is None:
            return pd.DataFrame()
        
        importance_df = pd.DataFrame({
            'feature': self.feature_names,
            'importance': self.feature_importance
        })
        
        importance_df = importance_df.sort_values('importance', ascending=False)
        
        if top_k:
            importance_df = importance_df.head(top_k)
        
        return importance_df
    
    def save(self, filepath: str):
        """
        保存模型
        
        Args:
            filepath: 保存路径（.pkl或.json）
        """
        if not self.is_trained:
            logger.warning("模型未训练，但仍然保存")
        
        filepath = Path(filepath)
        filepath.parent.mkdir(parents=True, exist_ok=True)
        
        # 保存模型状态
        model_state = {
            'model': self.model,
            'config': self.config,
            'feature_names': self.feature_names,
            'feature_importance': self.feature_importance,
            'is_trained': self.is_trained
        }
        
        with open(filepath, 'wb') as f:
            pickle.dump(model_state, f)
        
        logger.info(f"✓ 模型已保存到: {filepath}")
    
    def load(self, filepath: str):
        """
        加载模型
        
        Args:
            filepath: 模型文件路径
        """
        with open(filepath, 'rb') as f:
            model_state = pickle.load(f)
        
        self.model = model_state['model']
        self.config = model_state['config']
        self.feature_names = model_state['feature_names']
        self.feature_importance = model_state['feature_importance']
        self.is_trained = model_state['is_trained']
        
        logger.info(f"✓ 模型已加载from: {filepath}")
        logger.info(f"  特征数量: {len(self.feature_names) if self.feature_names else 'Unknown'}")
        logger.info(f"  训练状态: {'已训练' if self.is_trained else '未训练'}")

