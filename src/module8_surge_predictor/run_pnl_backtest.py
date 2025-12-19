#!/usr/bin/env python
# coding: utf-8
"""
盈利导向回测运行脚本

使用示例：
    python run_pnl_backtest.py --model models/profit_predictor_best.pth --symbols all --start 2025-11-01 --end 2025-12-01
"""
import sys
import os
import argparse
import logging
import yaml
import torch
import json
from datetime import datetime
from pathlib import Path

# 添加路径
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../common'))

from backend.model.profit_predictor import ProfitPredictorNet
from backend.data.feature_builder import FeatureBuilder
from backend.backtest.pnl_backtester import PnLBacktester
from backend.db_manager import DBManager

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def load_model(model_path: str, device: str = 'cpu') -> ProfitPredictorNet:
    """加载训练好的模型"""
    logger.info(f"加载模型: {model_path}")
    
    checkpoint = torch.load(model_path, map_location=device)
    
    model_config = checkpoint.get('config', {})
    
    model = ProfitPredictorNet(
        input_dim=model_config.get('input_dim', 18),
        hidden_dim=model_config.get('hidden_dim', 64),
        num_layers=model_config.get('num_layers', 2),
        dropout=model_config.get('dropout', 0.2),
        use_transformer=True
    )
    
    model.load_state_dict(checkpoint['model_state_dict'])
    model.to(device)
    model.eval()
    
    logger.info(f"模型加载成功 (epoch {checkpoint.get('epoch', 'unknown')})")
    
    return model


def get_symbols(db_manager, symbols_arg: str) -> list:
    """获取标的列表"""
    if symbols_arg == 'all':
        try:
            conn = db_manager.get_connection()
            cursor = conn.cursor()
            cursor.execute("""
                SELECT DISTINCT level2_symbol
                FROM market_data
                WHERE level3_type = 'INFO'
                ORDER BY level2_symbol
                LIMIT 30
            """)
            symbols = [row[0] for row in cursor.fetchall()]
            cursor.close()
            return symbols
        except Exception as e:
            logger.error(f"获取标的列表失败: {e}")
            return []
    else:
        return symbols_arg.split(',')


def main():
    parser = argparse.ArgumentParser(description='运行盈利导向回测')
    parser.add_argument('--config', type=str, default='configs/module8_config.yaml',
                        help='配置文件路径')
    parser.add_argument('--model', type=str, default='models/profit_predictor_best.pth',
                        help='模型文件路径')
    parser.add_argument('--symbols', type=str, default='all',
                        help='标的列表（逗号分隔）或 all')
    parser.add_argument('--start', type=str, required=True,
                        help='开始日期 (YYYY-MM-DD)')
    parser.add_argument('--end', type=str, required=True,
                        help='结束日期 (YYYY-MM-DD)')
    parser.add_argument('--capital', type=float, default=100000,
                        help='初始资金')
    parser.add_argument('--output', type=str, default=None,
                        help='结果输出路径')
    
    args = parser.parse_args()
    
    # 加载配置
    base_dir = Path(__file__).parent
    config_path = base_dir / args.config
    
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    # 初始化数据库
    db_config_path = config.get('database', {}).get('config_path', '../../../configs/database.yaml')
    db = DBManager(db_config_path)
    
    # 获取标的
    symbols = get_symbols(db, args.symbols)
    if not symbols:
        logger.error("没有可用的标的")
        return
    
    logger.info(f"回测标的: {len(symbols)} 个")
    
    # 加载模型
    model_path = base_dir / args.model
    if not model_path.exists():
        logger.error(f"模型文件不存在: {model_path}")
        return
    
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    model = load_model(str(model_path), device)
    
    # 初始化特征构建器
    factor_names = config.get('factors', {}).get('core_factors', [])
    seq_length = config.get('model', {}).get('seq_length', 30)
    
    feature_builder = FeatureBuilder(
        db,
        factor_names,
        seq_length=seq_length
    )
    
    # 回测配置
    backtest_config = {
        'initial_capital': args.capital,
        'commission_rate': config.get('backtest', {}).get('commission_rate', 0.0003),
        'slippage': config.get('backtest', {}).get('slippage', 0.0001),
        'max_position_pct': config.get('backtest', {}).get('max_position_pct', 0.3),
        'max_total_positions': 5,
        'stop_loss': config.get('backtest', {}).get('stop_loss', 0.02),
        'take_profit': config.get('backtest', {}).get('take_profit', 0.05),
        'trailing_stop': 0.005,
        'min_expected_return': 0.002,
        'min_confidence': 0.6,
        'max_volatility': 0.015,
        'device': device
    }
    
    # 创建回测器
    backtester = PnLBacktester(
        model=model,
        db_manager=db,
        feature_builder=feature_builder,
        config=backtest_config
    )
    
    # 运行回测
    def progress_callback(progress, message):
        logger.info(f"[{progress}%] {message}")
    
    results = backtester.run_backtest(
        symbols=symbols,
        start_date=args.start,
        end_date=args.end,
        progress_callback=progress_callback
    )
    
    # 保存结果
    if args.output:
        output_path = Path(args.output)
    else:
        output_path = base_dir / 'test_reports' / f'pnl_backtest_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json'
    
    output_path.parent.mkdir(parents=True, exist_ok=True)
    backtester.save_results(results, str(output_path))
    
    # 打印摘要
    if results.get('success'):
        stats = results.get('stats', {})
        
        print("\n" + "=" * 60)
        print("回测结果摘要")
        print("=" * 60)
        print(f"  总收益率: {stats.get('total_return_pct', 0):.2f}%")
        print(f"  夏普比率: {stats.get('sharpe_ratio', 0):.2f}")
        print(f"  最大回撤: {stats.get('max_drawdown_pct', 0):.2f}%")
        print(f"  胜率: {stats.get('win_rate_pct', 0):.1f}%")
        print(f"  总交易: {stats.get('total_trades', 0)} 笔")
        print(f"  盈利因子: {stats.get('profit_factor', 0):.2f}")
        print(f"  平均盈亏: {stats.get('avg_pnl_pct', 0):.3f}%")
        print(f"  平均持仓: {stats.get('avg_hold_time', 0):.0f} 秒")
        print(f"  最终权益: {stats.get('final_equity', 0):,.2f}")
        print("=" * 60)
        
        # 预期 vs 实际
        expected_vs_actual = stats.get('expected_vs_actual', {})
        if expected_vs_actual:
            print(f"  预期收益(均值): {expected_vs_actual.get('avg_expected', 0)*100:.3f}%")
            print(f"  实际收益(均值): {expected_vs_actual.get('avg_actual', 0)*100:.3f}%")
            print(f"  预期-实际相关性: {expected_vs_actual.get('correlation', 0):.4f}")
            print("=" * 60)
    else:
        print("\n回测失败!")
        print(f"错误: {results.get('message', 'Unknown error')}")
    
    print(f"\n结果已保存: {output_path}")


if __name__ == '__main__':
    main()
