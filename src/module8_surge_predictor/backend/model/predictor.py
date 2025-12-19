#!/usr/bin/env python
# coding: utf-8
"""
实时预测器
"""
import torch
import torch.nn as nn
import numpy as np
from typing import Tuple, Dict, List, Optional
import logging
import time
from pathlib import Path

logger = logging.getLogger(__name__)


class RealtimePredictor:
    """
    实时预测器
    快速推理，返回概率和注意力权重
    """
    
    def __init__(
        self,
        model: nn.Module,
        device: str = 'cpu',
        use_quantization: bool = False
    ):
        """
        Args:
            model: 训练好的模型
            device: 设备
            use_quantization: 是否使用量化加速（CPU）
        """
        self.device = device
        self.model = model.to(device)
        self.model.eval()
        
        # 模型量化（CPU加速）
        if use_quantization and device == 'cpu':
            logger.info("应用动态量化...")
            self.model = torch.quantization.quantize_dynamic(
                self.model,
                {nn.LSTM, nn.Linear},
                dtype=torch.qint8
            )
            logger.info("✓ 量化完成")
        
        # 性能统计
        self.inference_times = []
        
        logger.info(f"预测器初始化完成，设备: {device}")
    
    def predict(
        self,
        features: np.ndarray,
        return_attention: bool = True
    ) -> Tuple[np.ndarray, Optional[np.ndarray]]:
        """
        单次预测
        
        Args:
            features: 输入特征 [seq_len, num_factors] 或 [batch, seq_len, num_factors]
            return_attention: 是否返回注意力权重
        
        Returns:
            probabilities: [batch, 3] 概率分布
            attention_weights: [batch, seq_len] (可选)
        """
        start_time = time.time()
        
        # 处理输入维度
        if features.ndim == 2:
            # [seq_len, num_factors] -> [1, seq_len, num_factors]
            features = features[np.newaxis, :]
        
        # 转换为tensor
        x = torch.FloatTensor(features).to(self.device)
        
        # 推理
        with torch.no_grad():
            if return_attention:
                logits, attn_weights = self.model(x, return_attention=True)
                attn_weights = attn_weights.squeeze(-1).cpu().numpy()  # [batch, seq_len]
            else:
                logits = self.model(x)
                attn_weights = None
            
            # 计算概率
            probs = torch.softmax(logits, dim=1).cpu().numpy()
        
        # 记录推理时间
        elapsed = time.time() - start_time
        self.inference_times.append(elapsed * 1000)  # 转换为毫秒
        
        # 保持最近100次记录
        if len(self.inference_times) > 100:
            self.inference_times.pop(0)
        
        return probs, attn_weights
    
    def predict_class(self, features: np.ndarray) -> int:
        """
        预测类别
        
        Args:
            features: 输入特征 [seq_len, num_factors]
        
        Returns:
            predicted_class: 0/1/2
        """
        probs, _ = self.predict(features, return_attention=False)
        return int(np.argmax(probs[0]))
    
    def predict_with_confidence(
        self,
        features: np.ndarray
    ) -> Dict[str, any]:
        """
        预测并返回详细信息
        
        Returns:
            dict: {
                'class': 预测类别,
                'probabilities': 概率分布,
                'confidence': 最高概率,
                'attention_weights': 注意力权重,
                'top_factors': 重要因子排名
            }
        """
        probs, attn_weights = self.predict(features, return_attention=True)
        
        probs = probs[0]  # [3]
        predicted_class = int(np.argmax(probs))
        confidence = float(probs[predicted_class])
        
        result = {
            'class': predicted_class,
            'class_name': ['平稳', '拉升', '结束'][predicted_class],
            'probabilities': probs.tolist(),
            'confidence': confidence,
            'inference_time_ms': self.inference_times[-1] if self.inference_times else 0
        }
        
        # 添加注意力权重信息
        if attn_weights is not None:
            attn = attn_weights[0]  # [seq_len]
            result['attention_weights'] = attn.tolist()
            
            # 找出最重要的时间步
            top_k = 5
            top_indices = np.argsort(attn)[-top_k:][::-1]
            result['top_timesteps'] = [
                {'timestep': int(idx), 'weight': float(attn[idx])}
                for idx in top_indices
            ]
        
        return result
    
    def batch_predict(
        self,
        features_list: List[np.ndarray]
    ) -> List[Dict]:
        """
        批量预测
        
        Args:
            features_list: 特征列表，每个元素 [seq_len, num_factors]
        
        Returns:
            List[Dict]: 预测结果列表
        """
        results = []
        
        for features in features_list:
            result = self.predict_with_confidence(features)
            results.append(result)
        
        return results
    
    def get_performance_stats(self) -> Dict[str, float]:
        """
        获取性能统计
        
        Returns:
            dict: {
                'avg_time_ms': 平均推理时间,
                'min_time_ms': 最小推理时间,
                'max_time_ms': 最大推理时间,
                'std_time_ms': 标准差
            }
        """
        if not self.inference_times:
            return {
                'avg_time_ms': 0,
                'min_time_ms': 0,
                'max_time_ms': 0,
                'std_time_ms': 0
            }
        
        return {
            'avg_time_ms': float(np.mean(self.inference_times)),
            'min_time_ms': float(np.min(self.inference_times)),
            'max_time_ms': float(np.max(self.inference_times)),
            'std_time_ms': float(np.std(self.inference_times)),
            'sample_count': len(self.inference_times)
        }
    
    @staticmethod
    def load_from_checkpoint(
        checkpoint_path: str,
        model_class: type,
        device: str = 'cpu',
        use_quantization: bool = False
    ) -> 'RealtimePredictor':
        """
        从检查点加载预测器
        
        Args:
            checkpoint_path: 检查点文件路径
            model_class: 模型类（如SurgePredictor）
            device: 设备
            use_quantization: 是否量化
        
        Returns:
            RealtimePredictor实例
        """
        logger.info(f"从检查点加载模型: {checkpoint_path}")
        
        # 加载检查点
        checkpoint = torch.load(checkpoint_path, map_location=device)
        
        # 重建模型
        model_config = checkpoint.get('model_config', {})
        
        # 修复旧版本检查点参数不匹配问题
        if 'attention_dim' not in model_config:
            # 检查权重形状推断维度
            state_dict = checkpoint.get('model_state_dict', {})
            for key, value in state_dict.items():
                if 'attention.attention.0.weight' in key:
                    # value shape is [out_features, in_features]
                    # e.g. [32, 64] -> attention_dim=32
                    inferred_dim = value.shape[0]
                    logger.info(f"从权重推断 attention_dim: {inferred_dim}")
                    model_config['attention_dim'] = inferred_dim
                    break
        
        # 强制修复已知问题
        if model_config.get('attention_dim') == 16:
            state_dict = checkpoint.get('model_state_dict', {})
            if 'attention.attention.0.weight' in state_dict:
                weight_shape = state_dict['attention.attention.0.weight'].shape
                if weight_shape[0] == 32:
                    logger.warning(f"检测到配置(16)与权重(32)不匹配，强制修正 attention_dim=32")
                    model_config['attention_dim'] = 32

        model = model_class(**model_config)
        model.load_state_dict(checkpoint['model_state_dict'])
        
        logger.info(f"✓ 模型加载成功")
        logger.info(f"  Epoch: {checkpoint.get('epoch', 'N/A')}")
        logger.info(f"  Val Acc: {checkpoint.get('val_acc', 'N/A'):.4f}")
        
        # 创建预测器
        predictor = RealtimePredictor(
            model=model,
            device=device,
            use_quantization=use_quantization
        )
        
        return predictor


def benchmark_predictor(
    predictor: RealtimePredictor,
    seq_length: int = 30,
    num_factors: int = 18,
    num_iterations: int = 100
) -> Dict:
    """
    性能基准测试
    
    Args:
        predictor: 预测器实例
        seq_length: 序列长度
        num_factors: 因子数量
        num_iterations: 测试迭代次数
    
    Returns:
        dict: 性能统计
    """
    logger.info(f"开始基准测试: {num_iterations} 次迭代")
    
    # 生成随机测试数据
    test_features = np.random.randn(seq_length, num_factors).astype(np.float32)
    
    # 预热
    for _ in range(10):
        predictor.predict(test_features, return_attention=False)
    
    # 重置统计
    predictor.inference_times = []
    
    # 基准测试
    start_time = time.time()
    
    for i in range(num_iterations):
        predictor.predict(test_features, return_attention=True)
    
    total_time = time.time() - start_time
    
    # 统计
    stats = predictor.get_performance_stats()
    stats['total_time_s'] = total_time
    stats['throughput_qps'] = num_iterations / total_time
    
    logger.info(f"✓ 基准测试完成:")
    logger.info(f"  平均推理时间: {stats['avg_time_ms']:.2f} ms")
    logger.info(f"  最小/最大: {stats['min_time_ms']:.2f} / {stats['max_time_ms']:.2f} ms")
    logger.info(f"  吞吐量: {stats['throughput_qps']:.1f} QPS")
    
    return stats


if __name__ == '__main__':
    # 测试预测器
    logging.basicConfig(level=logging.INFO)
    
    from .lstm_attention import SurgePredictor
    
    print("=" * 60)
    print("测试 RealtimePredictor")
    print("=" * 60)
    
    # 创建模型
    model = SurgePredictor(input_dim=18, hidden_dim=32)
    
    # 创建预测器
    predictor = RealtimePredictor(model, device='cpu')
    
    # 测试单次预测
    test_features = np.random.randn(30, 18).astype(np.float32)
    
    result = predictor.predict_with_confidence(test_features)
    
    print(f"\n预测结果:")
    print(f"  类别: {result['class']} ({result['class_name']})")
    print(f"  概率: {[f'{p:.3f}' for p in result['probabilities']]}")
    print(f"  置信度: {result['confidence']:.3f}")
    print(f"  推理时间: {result['inference_time_ms']:.2f} ms")
    
    # 性能基准测试
    print("\n" + "=" * 60)
    stats = benchmark_predictor(predictor, num_iterations=100)
    
    print("\n✓ 测试完成!")

