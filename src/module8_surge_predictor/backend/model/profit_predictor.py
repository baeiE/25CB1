#!/usr/bin/env python
# coding: utf-8
"""
盈利导向神经网络模型 (Profit Predictor)
直接预测收益率，以实时交易收益为正为目标

核心改进：
1. 从分类问题改为收益回归问题
2. 多任务学习：收益+波动率+买入概率
3. 使用Transformer编码时序特征
4. 支持Sharpe Ratio优化
"""
import torch
import torch.nn as nn
import torch.nn.functional as F
import numpy as np
import logging
from typing import Dict, Tuple, Optional

logger = logging.getLogger(__name__)


class PositionalEncoding(nn.Module):
    """位置编码（用于Transformer）"""
    
    def __init__(self, d_model: int, max_len: int = 500, dropout: float = 0.1):
        super().__init__()
        self.dropout = nn.Dropout(p=dropout)
        
        # 创建位置编码
        pe = torch.zeros(max_len, d_model)
        position = torch.arange(0, max_len, dtype=torch.float).unsqueeze(1)
        div_term = torch.exp(torch.arange(0, d_model, 2).float() * (-np.log(10000.0) / d_model))
        
        pe[:, 0::2] = torch.sin(position * div_term)
        if d_model % 2 == 0:
            pe[:, 1::2] = torch.cos(position * div_term)
        else:
            pe[:, 1::2] = torch.cos(position * div_term[:-1])
        
        pe = pe.unsqueeze(0)  # [1, max_len, d_model]
        self.register_buffer('pe', pe)
    
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Args:
            x: [batch, seq_len, d_model]
        Returns:
            [batch, seq_len, d_model]
        """
        x = x + self.pe[:, :x.size(1), :]
        return self.dropout(x)


class TransformerEncoder(nn.Module):
    """Transformer编码器"""
    
    def __init__(
        self,
        input_dim: int = 26,  # 18核心因子 + 8趋势因子
        d_model: int = 64,
        nhead: int = 4,
        num_layers: int = 2,
        dim_feedforward: int = 128,
        dropout: float = 0.1
    ):
        super().__init__()
        
        # 输入投影
        self.input_proj = nn.Linear(input_dim, d_model)
        
        # 位置编码
        self.pos_encoder = PositionalEncoding(d_model, dropout=dropout)
        
        # Transformer编码器层
        encoder_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=nhead,
            dim_feedforward=dim_feedforward,
            dropout=dropout,
            batch_first=True
        )
        self.transformer_encoder = nn.TransformerEncoder(encoder_layer, num_layers=num_layers)
        
        # 层归一化
        self.layer_norm = nn.LayerNorm(d_model)
        
        self.d_model = d_model
    
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Args:
            x: [batch, seq_len, input_dim]
        Returns:
            [batch, d_model] 编码后的特征
        """
        # 输入投影
        x = self.input_proj(x)  # [B, T, d_model]
        
        # 位置编码
        x = self.pos_encoder(x)
        
        # Transformer编码
        x = self.transformer_encoder(x)  # [B, T, d_model]
        
        # 取最后时间步作为输出（或用attention pooling）
        x = x[:, -1, :]  # [B, d_model]
        
        # 归一化
        x = self.layer_norm(x)
        
        return x


class AttentionPooling(nn.Module):
    """注意力池化层"""
    
    def __init__(self, hidden_dim: int):
        super().__init__()
        self.attention = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.Tanh(),
            nn.Linear(hidden_dim // 2, 1, bias=False)
        )
    
    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Args:
            x: [batch, seq_len, hidden_dim]
        Returns:
            [batch, hidden_dim]
        """
        scores = self.attention(x)  # [B, T, 1]
        weights = F.softmax(scores, dim=1)  # [B, T, 1]
        context = torch.sum(weights * x, dim=1)  # [B, H]
        return context


class ProfitPredictorNet(nn.Module):
    """
    盈利预测神经网络
    
    多任务输出：
    1. expected_return: 预期收益率（回归）
    2. volatility: 预期波动率（回归）
    3. action_probs: 动作概率 [持有, 买入, 卖出]
    4. confidence: 预测置信度
    """
    
    def __init__(
        self,
        input_dim: int = 26,
        hidden_dim: int = 64,
        num_layers: int = 2,
        dropout: float = 0.2,
        use_transformer: bool = True,
        seq_length: int = 30
    ):
        """
        Args:
            input_dim: 输入因子维度
            hidden_dim: 隐藏层维度
            num_layers: 编码器层数
            dropout: Dropout比例
            use_transformer: 是否使用Transformer（否则用LSTM）
            seq_length: 序列长度
        """
        super().__init__()
        
        self.input_dim = input_dim
        self.hidden_dim = hidden_dim
        self.use_transformer = use_transformer
        
        # 选择编码器
        if use_transformer:
            self.encoder = TransformerEncoder(
                input_dim=input_dim,
                d_model=hidden_dim,
                nhead=4,
                num_layers=num_layers,
                dim_feedforward=hidden_dim * 2,
                dropout=dropout
            )
            encoder_output_dim = hidden_dim
        else:
            # LSTM备选
            self.encoder = nn.LSTM(
                input_size=input_dim,
                hidden_size=hidden_dim,
                num_layers=num_layers,
                batch_first=True,
                dropout=dropout if num_layers > 1 else 0
            )
            self.attention_pooling = AttentionPooling(hidden_dim)
            encoder_output_dim = hidden_dim
        
        # 共享隐藏层
        self.shared_fc = nn.Sequential(
            nn.Linear(encoder_output_dim, hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.ReLU(),
            nn.Dropout(dropout)
        )
        
        shared_output_dim = hidden_dim // 2
        
        # 多任务预测头
        # 1. 收益预测头（回归）
        self.return_head = nn.Sequential(
            nn.Linear(shared_output_dim, 16),
            nn.ReLU(),
            nn.Linear(16, 1)
        )
        
        # 2. 波动率预测头（回归，正数）
        self.volatility_head = nn.Sequential(
            nn.Linear(shared_output_dim, 16),
            nn.ReLU(),
            nn.Linear(16, 1),
            nn.Softplus()  # 保证正数
        )
        
        # 3. 动作概率头（3分类：持有/买入/卖出）
        self.action_head = nn.Sequential(
            nn.Linear(shared_output_dim, 16),
            nn.ReLU(),
            nn.Linear(16, 3)
        )
        
        # 4. 置信度头（0-1）
        self.confidence_head = nn.Sequential(
            nn.Linear(shared_output_dim, 16),
            nn.ReLU(),
            nn.Linear(16, 1),
            nn.Sigmoid()
        )
        
        # 参数统计
        total_params = sum(p.numel() for p in self.parameters())
        logger.info(f"ProfitPredictorNet 初始化完成:")
        logger.info(f"  输入维度: {input_dim}")
        logger.info(f"  隐藏维度: {hidden_dim}")
        logger.info(f"  编码器: {'Transformer' if use_transformer else 'LSTM'}")
        logger.info(f"  总参数: {total_params:,}")
    
    def forward(
        self,
        x: torch.Tensor,
        return_all: bool = True
    ) -> Dict[str, torch.Tensor]:
        """
        前向传播
        
        Args:
            x: 输入特征 [batch, seq_len, input_dim]
            return_all: 是否返回所有输出
        
        Returns:
            dict: {
                'expected_return': [batch, 1],
                'volatility': [batch, 1],
                'action_logits': [batch, 3],
                'action_probs': [batch, 3],
                'confidence': [batch, 1]
            }
        """
        # 编码
        if self.use_transformer:
            encoded = self.encoder(x)  # [B, hidden_dim]
        else:
            lstm_out, _ = self.encoder(x)  # [B, T, hidden_dim]
            encoded = self.attention_pooling(lstm_out)  # [B, hidden_dim]
        
        # 共享层
        shared = self.shared_fc(encoded)  # [B, hidden_dim//2]
        
        # 多任务输出
        expected_return = self.return_head(shared)  # [B, 1]
        volatility = self.volatility_head(shared)  # [B, 1]
        action_logits = self.action_head(shared)  # [B, 3]
        confidence = self.confidence_head(shared)  # [B, 1]
        
        outputs = {
            'expected_return': expected_return,
            'volatility': volatility,
            'action_logits': action_logits,
            'action_probs': F.softmax(action_logits, dim=1),
            'confidence': confidence
        }
        
        return outputs
    
    def predict_action(self, x: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        """
        预测交易动作
        
        Returns:
            actions: [batch] 动作类别 (0=持有, 1=买入, 2=卖出)
            confidence: [batch] 置信度
        """
        self.eval()
        with torch.no_grad():
            outputs = self.forward(x)
            action_probs = outputs['action_probs']
            confidence = outputs['confidence']
            
            actions = torch.argmax(action_probs, dim=1)
        
        return actions, confidence.squeeze()
    
    def get_trading_signal(
        self,
        x: torch.Tensor,
        min_return: float = 0.002,  # 最小预期收益0.2%
        max_volatility: float = 0.02,  # 最大波动率2%
        min_confidence: float = 0.6,  # 最小置信度60%
        min_buy_prob: float = 0.5  # 最小买入概率50%
    ) -> Dict[str, torch.Tensor]:
        """
        生成交易信号（带风险控制）
        
        Returns:
            dict: {
                'signal': [batch] 0=无信号, 1=买入, -1=卖出
                'expected_return': 预期收益
                'risk_adjusted_return': 风险调整后收益
                'confidence': 置信度
            }
        """
        self.eval()
        with torch.no_grad():
            outputs = self.forward(x)
            
            expected_return = outputs['expected_return'].squeeze()  # [B]
            volatility = outputs['volatility'].squeeze()  # [B]
            action_probs = outputs['action_probs']  # [B, 3]
            confidence = outputs['confidence'].squeeze()  # [B]
            
            # 风险调整收益 (Sharpe-like)
            risk_adjusted_return = expected_return / (volatility + 1e-8)
            
            # 买入信号条件
            buy_prob = action_probs[:, 1]  # 买入概率
            
            buy_condition = (
                (expected_return > min_return) &
                (volatility < max_volatility) &
                (confidence > min_confidence) &
                (buy_prob > min_buy_prob)
            )
            
            # 卖出信号条件
            sell_prob = action_probs[:, 2]  # 卖出概率
            
            sell_condition = (
                (expected_return < -min_return) |
                ((sell_prob > min_buy_prob) & (confidence > min_confidence))
            )
            
            # 生成信号
            signal = torch.zeros_like(expected_return)
            signal[buy_condition] = 1.0
            signal[sell_condition] = -1.0
            
            return {
                'signal': signal,
                'expected_return': expected_return,
                'volatility': volatility,
                'risk_adjusted_return': risk_adjusted_return,
                'confidence': confidence,
                'buy_prob': buy_prob,
                'sell_prob': sell_prob
            }


class SharpeRatioLoss(nn.Module):
    """
    夏普比率优化损失函数
    直接以最大化策略夏普比率为目标
    """
    
    def __init__(
        self,
        return_weight: float = 1.0,
        volatility_weight: float = 0.5,
        action_weight: float = 0.3,
        sharpe_weight: float = 1.0
    ):
        super().__init__()
        self.return_weight = return_weight
        self.volatility_weight = volatility_weight
        self.action_weight = action_weight
        self.sharpe_weight = sharpe_weight
        
        self.mse_loss = nn.MSELoss()
        self.ce_loss = nn.CrossEntropyLoss()
    
    def forward(
        self,
        outputs: Dict[str, torch.Tensor],
        targets: Dict[str, torch.Tensor]
    ) -> Tuple[torch.Tensor, Dict[str, float]]:
        """
        计算损失
        
        Args:
            outputs: 模型输出
            targets: {
                'future_return': 实际未来收益,
                'future_volatility': 实际未来波动率,
                'action_labels': 动作标签（可选）
            }
        
        Returns:
            total_loss, loss_dict
        """
        losses = {}
        
        # 1. 收益预测损失（MSE）
        if 'future_return' in targets:
            return_loss = self.mse_loss(
                outputs['expected_return'].squeeze(),
                targets['future_return']
            )
            losses['return_loss'] = return_loss.item()
        else:
            return_loss = torch.tensor(0.0, device=outputs['expected_return'].device)
        
        # 2. 波动率预测损失（MSE）
        if 'future_volatility' in targets:
            vol_loss = self.mse_loss(
                outputs['volatility'].squeeze(),
                targets['future_volatility']
            )
            losses['volatility_loss'] = vol_loss.item()
        else:
            vol_loss = torch.tensor(0.0, device=outputs['expected_return'].device)
        
        # 3. 动作分类损失（可选）
        if 'action_labels' in targets:
            action_loss = self.ce_loss(
                outputs['action_logits'],
                targets['action_labels']
            )
            losses['action_loss'] = action_loss.item()
        else:
            action_loss = torch.tensor(0.0, device=outputs['expected_return'].device)
        
        # 4. Sharpe比率优化（核心）
        if 'future_return' in targets:
            # 计算策略收益：预测收益方向 × 实际收益
            pred_direction = torch.tanh(outputs['expected_return'].squeeze())  # 归一化到[-1, 1]
            actual_return = targets['future_return']
            
            strategy_return = pred_direction * actual_return
            
            # 计算夏普比率
            mean_return = strategy_return.mean()
            std_return = strategy_return.std() + 1e-8
            sharpe = mean_return / std_return
            
            # 负夏普比率作为损失
            sharpe_loss = -sharpe
            losses['sharpe_ratio'] = -sharpe_loss.item()
        else:
            sharpe_loss = torch.tensor(0.0, device=outputs['expected_return'].device)
        
        # 总损失
        total_loss = (
            self.return_weight * return_loss +
            self.volatility_weight * vol_loss +
            self.action_weight * action_loss +
            self.sharpe_weight * sharpe_loss
        )
        
        losses['total_loss'] = total_loss.item()
        
        return total_loss, losses


class MultiTaskLoss(nn.Module):
    """
    多任务学习损失函数
    自动平衡各任务权重
    """
    
    def __init__(self, num_tasks: int = 4):
        super().__init__()
        # 可学习的任务权重（log空间）
        self.log_vars = nn.Parameter(torch.zeros(num_tasks))
    
    def forward(self, losses: list) -> torch.Tensor:
        """
        Args:
            losses: [loss1, loss2, ...] 各任务损失
        
        Returns:
            加权总损失
        """
        total_loss = 0
        for i, loss in enumerate(losses):
            precision = torch.exp(-self.log_vars[i])
            total_loss += precision * loss + self.log_vars[i]
        
        return total_loss


def count_parameters(model: nn.Module) -> Dict[str, int]:
    """统计模型参数"""
    stats = {}
    for name, module in model.named_children():
        params = sum(p.numel() for p in module.parameters())
        trainable = sum(p.numel() for p in module.parameters() if p.requires_grad)
        stats[name] = {'total': params, 'trainable': trainable}
    
    total = sum(p.numel() for p in model.parameters())
    trainable_total = sum(p.numel() for p in model.parameters() if p.requires_grad)
    stats['model_total'] = {'total': total, 'trainable': trainable_total}
    
    return stats


if __name__ == '__main__':
    # 测试模型
    logging.basicConfig(level=logging.INFO)
    
    print("=" * 60)
    print("测试 ProfitPredictorNet 模型")
    print("=" * 60)
    
    # 创建模型
    model = ProfitPredictorNet(
        input_dim=26,  # 18核心 + 8趋势
        hidden_dim=64,
        num_layers=2,
        dropout=0.2,
        use_transformer=True
    )
    
    # 测试输入
    batch_size = 8
    seq_length = 30
    num_factors = 26
    
    x = torch.randn(batch_size, seq_length, num_factors)
    
    print(f"\n输入形状: {x.shape}")
    
    # 前向传播
    outputs = model(x)
    
    print(f"\n输出:")
    for key, value in outputs.items():
        print(f"  {key}: {value.shape}")
    
    # 测试交易信号生成
    signals = model.get_trading_signal(x)
    print(f"\n交易信号:")
    for key, value in signals.items():
        print(f"  {key}: {value.shape}")
    
    # 测试损失函数
    loss_fn = SharpeRatioLoss()
    
    targets = {
        'future_return': torch.randn(batch_size),
        'future_volatility': torch.abs(torch.randn(batch_size)) * 0.01,
        'action_labels': torch.randint(0, 3, (batch_size,))
    }
    
    total_loss, loss_dict = loss_fn(outputs, targets)
    
    print(f"\n损失:")
    for key, value in loss_dict.items():
        print(f"  {key}: {value:.4f}")
    
    # 参数统计
    stats = count_parameters(model)
    print(f"\n参数统计:")
    for name, info in stats.items():
        print(f"  {name}: {info['trainable']:,} / {info['total']:,}")
    
    print("\n✓ 模型测试通过!")
