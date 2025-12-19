#!/usr/bin/env python
# coding: utf-8
"""
模型对比脚本
比较LSTM和XGBoost两个模型的性能
"""
import sys
import yaml
import logging
import json
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import datetime, date, timedelta

# 添加路径
sys.path.insert(0, str(Path(__file__).parent))

from backend.db_manager import DatabaseManager
from backend.data.feature_builder import FeatureBuilder
from backend.data.daily_feature_aggregator import DailyFeatureAggregator
from backend.backtest.surge_backtester import SurgeBacktester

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


def load_lstm_model(model_path: str, scaler_path: str, config: dict):
    """加载LSTM模型"""
    from backend.model.lstm_attention import SurgePredictor
    from backend.model.predictor import RealTimePredictor
    
    # 加载模型
    model = SurgePredictor(
        input_dim=config['model']['input_dim'],
        hidden_dim=config['model']['hidden_dim'],
        num_layers=config['model']['num_layers'],
        dropout=config['model']['dropout'],
        attention_dim=config['model'].get('attention_dim', 16)
    )
    
    import torch
    checkpoint = torch.load(model_path, map_location='cpu')
    model.load_state_dict(checkpoint['model_state_dict'])
    model.eval()
    
    logger.info(f"✓ LSTM模型已加载: {model_path}")
    
    return model


def load_xgboost_model(model_path: str):
    """加载XGBoost模型"""
    from backend.model.xgboost_model import DailySurgeXGBoost
    
    model = DailySurgeXGBoost()
    model.load(model_path)
    
    logger.info(f"✓ XGBoost模型已加载: {model_path}")
    
    return model


def compare_models(config: dict, test_days: int = 30):
    """对比两个模型"""
    logger.info("=" * 80)
    logger.info("模型对比")
    logger.info("=" * 80)
    
    # 初始化数据库
    db = DatabaseManager()
    
    # 获取测试数据
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=test_days)
    
    symbols = db.get_available_symbols(days=test_days)[:5]  # 限制5个标的
    
    logger.info(f"测试期间: {start_date} ~ {end_date}")
    logger.info(f"测试标的: {symbols}")
    
    # 加载模型
    lstm_model_path = Path('models') / 'surge_predictor_daily_best.pth'
    xgb_model_path = Path('models') / 'surge_predictor_xgboost_daily.pkl'
    
    results = {
        'test_period': {
            'start': start_date.isoformat(),
            'end': end_date.isoformat(),
            'days': test_days
        },
        'symbols': symbols,
        'models': {}
    }
    
    # LSTM模型评估
    if lstm_model_path.exists():
        logger.info("\n" + "=" * 80)
        logger.info("评估LSTM模型")
        logger.info("=" * 80)
        
        try:
            lstm_model = load_lstm_model(
                str(lstm_model_path),
                'models/scaler_daily.pkl',
                config
            )
            
            # TODO: 实现LSTM回测逻辑
            lstm_metrics = {
                'model_type': 'LSTM',
                'accuracy': 0.0,
                'sharpe_ratio': 0.0,
                'note': '需要实现完整回测'
            }
            
            results['models']['LSTM'] = lstm_metrics
            
            logger.info("LSTM评估完成")
        
        except Exception as e:
            logger.error(f"LSTM评估失败: {e}")
            results['models']['LSTM'] = {'error': str(e)}
    else:
        logger.warning(f"LSTM模型不存在: {lstm_model_path}")
    
    # XGBoost模型评估
    if xgb_model_path.exists():
        logger.info("\n" + "=" * 80)
        logger.info("评估XGBoost模型")
        logger.info("=" * 80)
        
        try:
            xgb_model = load_xgboost_model(str(xgb_model_path))
            
            # TODO: 实现XGBoost回测逻辑
            xgb_metrics = {
                'model_type': 'XGBoost',
                'accuracy': 0.0,
                'sharpe_ratio': 0.0,
                'note': '需要实现完整回测'
            }
            
            results['models']['XGBoost'] = xgb_metrics
            
            logger.info("XGBoost评估完成")
        
        except Exception as e:
            logger.error(f"XGBoost评估失败: {e}")
            results['models']['XGBoost'] = {'error': str(e)}
    else:
        logger.warning(f"XGBoost模型不存在: {xgb_model_path}")
    
    # 保存对比报告
    report_path = Path('models') / f'model_comparison_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json'
    with open(report_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    
    logger.info(f"\n✓ 对比报告已保存: {report_path}")
    
    # 生成Markdown报告
    md_report = generate_markdown_report(results)
    md_path = report_path.with_suffix('.md')
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write(md_report)
    
    logger.info(f"✓ Markdown报告已保存: {md_path}")
    
    db.close()
    
    return results


def generate_markdown_report(results: dict) -> str:
    """生成Markdown格式的对比报告"""
    lines = []
    lines.append("# Module8 模型对比报告\n")
    lines.append(f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    lines.append(f"**测试期间**: {results['test_period']['start']} ~ {results['test_period']['end']}\n")
    lines.append(f"**测试天数**: {results['test_period']['days']}天\n")
    lines.append(f"**测试标的**: {', '.join(results['symbols'])}\n\n")
    
    lines.append("## 模型对比\n\n")
    
    if 'LSTM' in results['models'] and 'XGBoost' in results['models']:
        lines.append("| 指标 | LSTM | XGBoost |\n")
        lines.append("|------|------|--------|\n")
        
        lstm = results['models']['LSTM']
        xgb = results['models']['XGBoost']
        
        if 'error' not in lstm and 'error' not in xgb:
            lines.append(f"| 准确率 | {lstm.get('accuracy', 0):.4f} | {xgb.get('accuracy', 0):.4f} |\n")
            lines.append(f"| 夏普比率 | {lstm.get('sharpe_ratio', 0):.4f} | {xgb.get('sharpe_ratio', 0):.4f} |\n")
        else:
            if 'error' in lstm:
                lines.append(f"| LSTM错误 | {lstm['error']} | - |\n")
            if 'error' in xgb:
                lines.append(f"| XGBoost错误 | - | {xgb['error']} |\n")
    
    lines.append("\n## 总结\n\n")
    lines.append("两个模型各有优势：\n\n")
    lines.append("- **LSTM**: 能够捕捉时序模式，适合秒级预测\n")
    lines.append("- **XGBoost**: 训练快速，可解释性强，适合日级预测\n\n")
    lines.append("建议根据具体使用场景选择合适的模型。\n")
    
    return "".join(lines)


def main():
    """主函数"""
    config = load_config()
    
    test_days = config.get('model_comparison', {}).get('test_days', 30)
    
    results = compare_models(config, test_days)
    
    logger.info("\n" + "=" * 80)
    logger.info("对比完成！")
    logger.info("=" * 80)
    
    return 0


if __name__ == '__main__':
    sys.exit(main())

