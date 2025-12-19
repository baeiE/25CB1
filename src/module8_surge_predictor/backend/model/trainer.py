#!/usr/bin/env python
# coding: utf-8
"""
模型训练器
"""
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import DataLoader
import numpy as np
from typing import Dict, Optional, Tuple
import logging
import time
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


class ModelTrainer:
    """
    模型训练器
    负责训练、验证和保存模型
    """
    
    def __init__(
        self,
        model: nn.Module,
        device: str = 'cpu',
        learning_rate: float = 0.001,
        class_weights: Optional[np.ndarray] = None
    ):
        """
        Args:
            model: 待训练的模型
            device: 设备 ('cpu' 或 'cuda')
            learning_rate: 学习率
            class_weights: 类别权重（处理不平衡）
        """
        self.model = model.to(device)
        self.device = device
        
        # 优化器
        self.optimizer = optim.Adam(model.parameters(), lr=learning_rate)
        
        # 损失函数
        if class_weights is not None:
            weights = torch.FloatTensor(class_weights).to(device)
            self.criterion = nn.CrossEntropyLoss(weight=weights)
            logger.info(f"使用加权交叉熵损失，权重: {class_weights}")
        else:
            self.criterion = nn.CrossEntropyLoss()
            logger.info("使用标准交叉熵损失")
        
        # 学习率调度器
        self.scheduler = optim.lr_scheduler.ReduceLROnPlateau(
            self.optimizer,
            mode='min',
            factor=0.5,
            patience=5,
            min_lr=1e-5
        )
        
        # 训练历史
        self.history = {
            'train_loss': [],
            'train_acc': [],
            'val_loss': [],
            'val_acc': []
        }
        
        # 最佳模型跟踪
        self.best_val_loss = float('inf')
        self.best_val_acc = 0.0
        self.epochs_no_improve = 0
        
        logger.info(f"训练器初始化完成，设备: {device}")
    
    def train_epoch(self, dataloader: DataLoader) -> Tuple[float, float]:
        """
        训练单个epoch
        
        Args:
            dataloader: 训练数据加载器
        
        Returns:
            avg_loss, avg_acc
        """
        self.model.train()
        
        total_loss = 0
        correct = 0
        total = 0
        
        for batch_idx, (batch_x, batch_y) in enumerate(dataloader):
            batch_x = batch_x.to(self.device)
            batch_y = batch_y.to(self.device)
            
            # 前向传播
            self.optimizer.zero_grad()
            outputs = self.model(batch_x)
            loss = self.criterion(outputs, batch_y)
            
            # 反向传播
            loss.backward()
            self.optimizer.step()
            
            # 统计
            total_loss += loss.item()
            _, predicted = outputs.max(1)
            total += batch_y.size(0)
            correct += predicted.eq(batch_y).sum().item()
        
        avg_loss = total_loss / len(dataloader)
        avg_acc = correct / total
        
        return avg_loss, avg_acc
    
    def evaluate(self, dataloader: DataLoader) -> Tuple[float, float]:
        """
        评估模型
        
        Args:
            dataloader: 验证/测试数据加载器
        
        Returns:
            avg_loss, avg_acc
        """
        self.model.eval()
        
        total_loss = 0
        correct = 0
        total = 0
        
        with torch.no_grad():
            for batch_x, batch_y in dataloader:
                batch_x = batch_x.to(self.device)
                batch_y = batch_y.to(self.device)
                
                outputs = self.model(batch_x)
                loss = self.criterion(outputs, batch_y)
                
                total_loss += loss.item()
                _, predicted = outputs.max(1)
                total += batch_y.size(0)
                correct += predicted.eq(batch_y).sum().item()
        
        avg_loss = total_loss / len(dataloader)
        avg_acc = correct / total
        
        return avg_loss, avg_acc
    
    def train(
        self,
        train_loader: DataLoader,
        val_loader: DataLoader,
        epochs: int = 50,
        early_stopping_patience: int = 10,
        save_dir: str = 'models',
        model_name: str = 'surge_predictor'
    ) -> Dict:
        """
        完整训练流程
        
        Args:
            train_loader: 训练数据加载器
            val_loader: 验证数据加载器
            epochs: 训练轮数
            early_stopping_patience: 早停耐心值
            save_dir: 模型保存目录
            model_name: 模型名称
        
        Returns:
            dict: 训练历史和最终指标
        """
        logger.info("=" * 60)
        logger.info("开始训练")
        logger.info("=" * 60)
        
        # 创建保存目录
        save_path = Path(save_dir)
        save_path.mkdir(parents=True, exist_ok=True)
        
        train_start_time = datetime.now()
        
        for epoch in range(1, epochs + 1):
            epoch_start = time.time()
            
            # 训练
            train_loss, train_acc = self.train_epoch(train_loader)
            
            # 验证
            val_loss, val_acc = self.evaluate(val_loader)
            
            # 学习率调度
            self.scheduler.step(val_loss)
            
            # 记录历史
            self.history['train_loss'].append(train_loss)
            self.history['train_acc'].append(train_acc)
            self.history['val_loss'].append(val_loss)
            self.history['val_acc'].append(val_acc)
            
            # 计算耗时
            epoch_time = time.time() - epoch_start
            
            # 打印进度
            logger.info(
                f"Epoch {epoch}/{epochs} ({epoch_time:.1f}s) - "
                f"Train Loss: {train_loss:.4f}, Train Acc: {train_acc:.4f} - "
                f"Val Loss: {val_loss:.4f}, Val Acc: {val_acc:.4f}"
            )
            
            # 保存最佳模型
            if val_loss < self.best_val_loss:
                self.best_val_loss = val_loss
                self.best_val_acc = val_acc
                self.epochs_no_improve = 0
                
                best_model_path = save_path / f"{model_name}_best.pth"
                self.save_checkpoint(best_model_path, epoch, val_loss, val_acc)
                
                logger.info(f"✓ 保存最佳模型: {best_model_path}")
            else:
                self.epochs_no_improve += 1
            
            # 早停检查
            if self.epochs_no_improve >= early_stopping_patience:
                logger.info(f"早停触发: {early_stopping_patience} 个epoch无改善")
                break
        
        train_end_time = datetime.now()
        total_time = (train_end_time - train_start_time).total_seconds()
        
        logger.info("=" * 60)
        logger.info("训练完成")
        logger.info(f"总耗时: {total_time/60:.1f} 分钟")
        logger.info(f"最佳验证损失: {self.best_val_loss:.4f}")
        logger.info(f"最佳验证准确率: {self.best_val_acc:.4f}")
        logger.info("=" * 60)
        
        return {
            'history': self.history,
            'best_val_loss': self.best_val_loss,
            'best_val_acc': self.best_val_acc,
            'total_epochs': len(self.history['train_loss']),
            'total_time': total_time,
            'train_start_time': train_start_time,
            'train_end_time': train_end_time
        }
    
    def save_checkpoint(
        self,
        filepath: str,
        epoch: int,
        val_loss: float,
        val_acc: float
    ):
        """
        保存模型检查点
        
        Args:
            filepath: 保存路径
            epoch: 当前epoch
            val_loss: 验证损失
            val_acc: 验证准确率
        """
        checkpoint = {
            'epoch': epoch,
            'model_state_dict': self.model.state_dict(),
            'optimizer_state_dict': self.optimizer.state_dict(),
            'scheduler_state_dict': self.scheduler.state_dict(),
            'val_loss': val_loss,
            'val_acc': val_acc,
            'history': self.history,
            'model_config': {
                'input_dim': self.model.input_dim,
                'hidden_dim': self.model.hidden_dim,
                'num_layers': self.model.num_layers
            }
        }
        
        torch.save(checkpoint, filepath)
    
    def load_checkpoint(self, filepath: str) -> Dict:
        """
        加载模型检查点
        
        Args:
            filepath: 检查点文件路径
        
        Returns:
            dict: 检查点信息
        """
        checkpoint = torch.load(filepath, map_location=self.device)
        
        self.model.load_state_dict(checkpoint['model_state_dict'])
        self.optimizer.load_state_dict(checkpoint['optimizer_state_dict'])
        self.scheduler.load_state_dict(checkpoint['scheduler_state_dict'])
        self.history = checkpoint.get('history', self.history)
        
        logger.info(f"✓ 模型加载成功from: {filepath}")
        logger.info(f"  Epoch: {checkpoint['epoch']}")
        logger.info(f"  Val Loss: {checkpoint['val_loss']:.4f}")
        logger.info(f"  Val Acc: {checkpoint['val_acc']:.4f}")
        
        return checkpoint
    
    def get_current_lr(self) -> float:
        """获取当前学习率"""
        return self.optimizer.param_groups[0]['lr']

