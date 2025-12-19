#!/usr/bin/env python
# coding: utf-8
"""
PyTorch数据加载器
"""
import torch
from torch.utils.data import Dataset, DataLoader, WeightedRandomSampler
import numpy as np
from typing import Tuple, Optional
import logging

logger = logging.getLogger(__name__)


class SurgeDataset(Dataset):
    """
    拉升预测数据集
    """
    
    def __init__(self, features: np.ndarray, labels: np.ndarray):
        """
        Args:
            features: [num_samples, seq_length, num_factors]
            labels: [num_samples]
        """
        self.features = torch.FloatTensor(features)
        self.labels = torch.LongTensor(labels)
        
        logger.info(f"数据集初始化: {len(self)} 个样本")
        logger.info(f"  特征形状: {self.features.shape}")
        logger.info(f"  标签形状: {self.labels.shape}")
    
    def __len__(self) -> int:
        return len(self.labels)
    
    def __getitem__(self, idx: int) -> Tuple[torch.Tensor, torch.Tensor]:
        return self.features[idx], self.labels[idx]
    
    def get_class_weights(self) -> np.ndarray:
        """
        计算类别权重（用于处理不平衡）
        
        Returns:
            weights: [num_classes]
        """
        unique, counts = np.unique(self.labels.numpy(), return_counts=True)
        
        # 计算权重：类别越少，权重越大
        total = len(self.labels)
        weights = np.zeros(3)  # 3个类别
        
        for label, count in zip(unique, counts):
            weights[label] = total / (len(unique) * count)
        
        logger.info(f"类别权重: {weights}")
        
        return weights


class DataLoaderFactory:
    """
    数据加载器工厂
    负责创建训练/验证/测试数据加载器
    """
    
    @staticmethod
    def create_train_val_test_loaders(
        features: np.ndarray,
        labels: np.ndarray,
        batch_size: int = 32,
        val_split: float = 0.15,
        test_split: float = 0.15,
        use_weighted_sampler: bool = True,
        num_workers: int = 0
    ) -> Tuple[DataLoader, DataLoader, DataLoader]:
        """
        创建三个数据加载器
        
        Args:
            features: 所有特征
            labels: 所有标签
            batch_size: 批次大小
            val_split: 验证集比例
            test_split: 测试集比例
            use_weighted_sampler: 是否使用加权采样（处理类别不平衡）
            num_workers: 数据加载线程数
        
        Returns:
            train_loader, val_loader, test_loader
        """
        logger.info("创建数据加载器...")
        
        # 计算划分点
        total = len(features)
        test_size = int(total * test_split)
        val_size = int(total * val_split)
        train_size = total - test_size - val_size
        
        # 随机打乱
        indices = np.random.permutation(total)
        
        train_indices = indices[:train_size]
        val_indices = indices[train_size:train_size+val_size]
        test_indices = indices[train_size+val_size:]
        
        # 创建数据集
        train_dataset = SurgeDataset(
            features[train_indices],
            labels[train_indices]
        )
        val_dataset = SurgeDataset(
            features[val_indices],
            labels[val_indices]
        )
        test_dataset = SurgeDataset(
            features[test_indices],
            labels[test_indices]
        )
        
        logger.info(f"数据划分:")
        logger.info(f"  训练集: {len(train_dataset)} ({len(train_dataset)/total*100:.1f}%)")
        logger.info(f"  验证集: {len(val_dataset)} ({len(val_dataset)/total*100:.1f}%)")
        logger.info(f"  测试集: {len(test_dataset)} ({len(test_dataset)/total*100:.1f}%)")
        
        # 创建加载器
        if use_weighted_sampler:
            # 加权采样（处理类别不平衡）
            sampler = DataLoaderFactory._create_weighted_sampler(
                labels[train_indices]
            )
            train_loader = DataLoader(
                train_dataset,
                batch_size=batch_size,
                sampler=sampler,
                num_workers=num_workers
            )
        else:
            train_loader = DataLoader(
                train_dataset,
                batch_size=batch_size,
                shuffle=True,
                num_workers=num_workers
            )
        
        val_loader = DataLoader(
            val_dataset,
            batch_size=batch_size,
            shuffle=False,
            num_workers=num_workers
        )
        
        test_loader = DataLoader(
            test_dataset,
            batch_size=batch_size,
            shuffle=False,
            num_workers=num_workers
        )
        
        logger.info("✓ 数据加载器创建完成")
        
        return train_loader, val_loader, test_loader
    
    @staticmethod
    def _create_weighted_sampler(labels: np.ndarray) -> WeightedRandomSampler:
        """
        创建加权随机采样器
        
        Args:
            labels: 训练集标签
        
        Returns:
            WeightedRandomSampler
        """
        # 计算每个类别的样本数
        unique, counts = np.unique(labels, return_counts=True)
        class_counts = dict(zip(unique, counts))
        
        # 计算权重
        total = len(labels)
        class_weights = {}
        for label, count in class_counts.items():
            class_weights[label] = total / (len(unique) * count)
        
        # 为每个样本分配权重
        sample_weights = np.array([class_weights[int(label)] for label in labels])
        
        # 创建采样器
        sampler = WeightedRandomSampler(
            weights=sample_weights,
            num_samples=len(sample_weights),
            replacement=True
        )
        
        logger.info(f"加权采样器创建完成:")
        for label, weight in class_weights.items():
            label_name = ['平稳', '拉升', '结束'][int(label)]
            logger.info(f"  类别{label}({label_name}): 权重={weight:.3f}, 样本数={class_counts[label]}")
        
        return sampler
    
    @staticmethod
    def create_single_loader(
        features: np.ndarray,
        labels: Optional[np.ndarray] = None,
        batch_size: int = 32,
        shuffle: bool = False
    ) -> DataLoader:
        """
        创建单个数据加载器（用于推理）
        
        Args:
            features: 特征数据
            labels: 标签（可选，用于评估）
            batch_size: 批次大小
            shuffle: 是否打乱
        
        Returns:
            DataLoader
        """
        if labels is None:
            # 推理模式：创建伪标签
            labels = np.zeros(len(features), dtype=np.int64)
        
        dataset = SurgeDataset(features, labels)
        
        loader = DataLoader(
            dataset,
            batch_size=batch_size,
            shuffle=shuffle,
            num_workers=0
        )
        
        return loader

