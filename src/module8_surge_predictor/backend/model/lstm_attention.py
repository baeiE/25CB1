#!/usr/bin/env python
# coding: utf-8
"""
LSTM + Attention 拉升预测模型
"""
import torch
import torch.nn as nn
import torch.nn.functional as F
import logging

logger = logging.getLogger(__name__)


class AttentionLayer(nn.Module):
    """
    注意力层
    计算序列中每个时间步的重要性权重
    """
    
    def __init__(self, hidden_dim: int = 32, attention_dim: int = 16):
        """
        Args:
            hidden_dim: LSTM隐藏层维度
            attention_dim: 注意力中间层维度
        """
        super().__init__()
        
        self.attention = nn.Sequential(
            nn.Linear(hidden_dim, attention_dim),
            nn.Tanh(),
            nn.Linear(attention_dim, 1, bias=False)
        )
    
    def forward(self, lstm_out: torch.Tensor) -> tuple:
        """
        前向传播
        
        Args:
            lstm_out: LSTM输出 [batch, seq_len, hidden_dim]
        
        Returns:
            context: 加权上下文向量 [batch, hidden_dim]
            weights: 注意力权重 [batch, seq_len, 1]
        """
        # 计算注意力分数
        scores = self.attention(lstm_out)  # [B, T, 1]
        
        # Softmax归一化
        weights = F.softmax(scores, dim=1)  # [B, T, 1]
        
        # 加权求和
        context = torch.sum(weights * lstm_out, dim=1)  # [B, H]
        
        return context, weights


class SurgePredictor(nn.Module):
    """
    拉升预测模型
    
    架构：
    Input → LSTM → Attention → Classifier → Output
    
    输入：[batch, seq_len, num_factors]
    输出：[batch, 3] (平稳/拉升/结束的概率logits)
    """
    
    def __init__(
        self,
        input_dim: int = 18,
        hidden_dim: int = 64,
        num_layers: int = 2,
        dropout: float = 0.2,
        attention_dim: int = 32
    ):
        """
        Args:
            input_dim: 输入特征维度（因子数量）
            hidden_dim: LSTM隐藏层维度
            num_layers: LSTM层数
            dropout: Dropout比例
            attention_dim: 注意力层维度
        """
        super().__init__()
        
        self.input_dim = input_dim
        self.hidden_dim = hidden_dim
        self.num_layers = num_layers
        
        # LSTM层
        self.lstm = nn.LSTM(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0
        )
        
        # 注意力层
        self.attention = AttentionLayer(hidden_dim, attention_dim)
        
        # 分类器
        self.classifier = nn.Sequential(
            nn.Linear(hidden_dim, 16),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(16, 3)  # 3分类：平稳/拉升/结束
        )
        
        # 参数统计
        total_params = sum(p.numel() for p in self.parameters())
        trainable_params = sum(p.numel() for p in self.parameters() if p.requires_grad)
        
        logger.info(f"模型初始化完成:")
        logger.info(f"  输入维度: {input_dim}")
        logger.info(f"  隐藏维度: {hidden_dim}")
        logger.info(f"  LSTM层数: {num_layers}")
        logger.info(f"  总参数: {total_params:,}")
        logger.info(f"  可训练参数: {trainable_params:,}")
    
    def forward(
        self,
        x: torch.Tensor,
        return_attention: bool = False
    ) -> tuple:
        """
        前向传播
        
        Args:
            x: 输入特征 [batch, seq_len, input_dim]
            return_attention: 是否返回注意力权重
        
        Returns:
            logits: 分类logits [batch, 3]
            attn_weights: 注意力权重 [batch, seq_len, 1] (如果return_attention=True)
        """
        # LSTM编码
        lstm_out, (h_n, c_n) = self.lstm(x)  # lstm_out: [B, T, H]
        
        # 注意力聚合
        context, attn_weights = self.attention(lstm_out)  # context: [B, H]
        
        # 分类
        logits = self.classifier(context)  # [B, 3]
        
        if return_attention:
            return logits, attn_weights
        
        return logits
    
    def predict_proba(self, x: torch.Tensor) -> torch.Tensor:
        """
        输出概率分布
        
        Args:
            x: 输入特征 [batch, seq_len, input_dim]
        
        Returns:
            probs: 概率 [batch, 3]
        """
        self.eval()
        with torch.no_grad():
            logits = self.forward(x)
            probs = F.softmax(logits, dim=1)
        
        return probs
    
    def predict_class(self, x: torch.Tensor) -> torch.Tensor:
        """
        输出预测类别
        
        Args:
            x: 输入特征 [batch, seq_len, input_dim]
        
        Returns:
            classes: 预测类别 [batch]
        """
        probs = self.predict_proba(x)
        classes = torch.argmax(probs, dim=1)
        
        return classes


def count_parameters(model: nn.Module) -> dict:
    """
    统计模型参数
    
    Returns:
        dict: 各层参数统计
    """
    stats = {}
    
    for name, module in model.named_children():
        params = sum(p.numel() for p in module.parameters())
        trainable = sum(p.numel() for p in module.parameters() if p.requires_grad)
        
        stats[name] = {
            'total': params,
            'trainable': trainable
        }
    
    total = sum(p.numel() for p in model.parameters())
    trainable_total = sum(p.numel() for p in model.parameters() if p.requires_grad)
    
    stats['model_total'] = {
        'total': total,
        'trainable': trainable_total
    }
    
    return stats


if __name__ == '__main__':
    # 测试模型
    logging.basicConfig(level=logging.INFO)
    
    print("=" * 60)
    print("测试 SurgePredictor 模型")
    print("=" * 60)
    
    # 创建模型
    model = SurgePredictor(
        input_dim=18,
        hidden_dim=32,
        num_layers=1,
        dropout=0.2
    )
    
    # 测试输入
    batch_size = 4
    seq_length = 30
    num_factors = 18
    
    x = torch.randn(batch_size, seq_length, num_factors)
    
    print(f"\n输入形状: {x.shape}")
    
    # 前向传播
    logits, attn_weights = model(x, return_attention=True)
    
    print(f"输出logits形状: {logits.shape}")
    print(f"注意力权重形状: {attn_weights.shape}")
    
    # 预测概率
    probs = model.predict_proba(x)
    print(f"概率分布形状: {probs.shape}")
    print(f"概率样本:\n{probs[0]}")
    
    # 预测类别
    classes = model.predict_class(x)
    print(f"预测类别: {classes}")
    
    # 参数统计
    stats = count_parameters(model)
    print(f"\n参数统计:")
    for name, info in stats.items():
        print(f"  {name}: {info['trainable']:,} / {info['total']:,}")
    
    print("\n✓ 模型测试通过!")

