#!/usr/bin/env python
# coding: utf-8
"""
扫描历史数据质量脚本
"""
import sys
import yaml
import logging
import argparse
from pathlib import Path
from datetime import datetime, date, timedelta

# 添加路径
sys.path.insert(0, str(Path(__file__).parent))

from backend.db_manager import DatabaseManager
from backend.data.data_quality_checker import DataQualityChecker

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


def main(args):
    """主函数"""
    logger.info("=" * 80)
    logger.info("数据质量扫描工具")
    logger.info("=" * 80)
    
    # 1. 加载配置
    logger.info("\n[1/6] 加载配置...")
    config = load_config(args.config)
    
    factor_names = config['factors']['core_factors']
    data_quality_config = config.get('data_quality', {})
    
    min_segment_duration = data_quality_config.get('min_segment_duration', 180)
    gap_tolerance = data_quality_config.get('gap_tolerance', 30)
    
    logger.info(f"  核心因子数量: {len(factor_names)}")
    logger.info(f"  最小片段时长: {min_segment_duration}秒")
    logger.info(f"  间隔容忍度: {gap_tolerance}秒")
    
    # 2. 连接数据库
    logger.info("\n[2/6] 连接数据库...")
    db = DatabaseManager()
    conn = db.get_connection()
    
    if not conn:
        logger.error("❌ 数据库连接失败")
        return 1
    
    logger.info("✓ 数据库连接成功")
    
    # 3. 创建表（如果不存在）
    logger.info("\n[3/6] 创建数据质量表...")
    
    sql_file = Path(__file__).parent.parent.parent / 'sql' / 'module8_daily_tables.sql'
    
    if sql_file.exists():
        try:
            with open(sql_file, 'r', encoding='utf-8') as f:
                sql_script = f.read()
            
            cursor = conn.cursor()
            cursor.execute(sql_script)
            conn.commit()
            
            logger.info("✓ 数据质量表创建成功")
        except Exception as e:
            logger.warning(f"执行SQL脚本时出错（可能表已存在）: {e}")
    else:
        logger.warning(f"SQL脚本不存在: {sql_file}")
    
    # 4. 获取标的列表
    logger.info(f"\n[4/6] 获取标的列表（最近{args.days}天）...")
    
    if args.symbols == 'auto':
        symbols = db.get_available_symbols(days=args.days)
    else:
        symbols = args.symbols.split(',')
    
    if not symbols:
        logger.error("❌ 没有可用的标的")
        return 1
    
    logger.info(f"✓ 找到 {len(symbols)} 个标的")
    
    if len(symbols) > 10:
        logger.info(f"  前10个: {symbols[:10]}")
    else:
        logger.info(f"  标的列表: {symbols}")
    
    # 5. 初始化数据质量检查器
    logger.info("\n[5/6] 初始化数据质量检查器...")
    
    checker = DataQualityChecker(
        db_manager=db,
        min_segment_duration=min_segment_duration,
        gap_tolerance=gap_tolerance
    )
    
    logger.info("✓ 检查器初始化完成")
    
    # 6. 扫描数据质量
    logger.info(f"\n[6/6] 扫描数据质量（最近{args.days}天）...")
    logger.info("=" * 80)
    
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=args.days)
    
    logger.info(f"时间范围: {start_date} ~ {end_date}")
    logger.info("")
    
    results = checker.analyze_date_range(
        symbols=symbols,
        start_date=start_date,
        end_date=end_date,
        factor_names=factor_names,
        save_to_db=True
    )
    
    logger.info("\n" + "=" * 80)
    logger.info(f"✓ 扫描完成！共分析 {len(results)} 个交易日")
    logger.info("=" * 80)
    
    # 7. 生成报告
    if results and not args.no_report:
        logger.info("\n生成数据质量报告...")
        
        report = checker.generate_report(results)
        
        # 保存报告
        report_path = Path('logs') / f'data_quality_report_{datetime.now().strftime("%Y%m%d_%H%M%S")}.md'
        report_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(report)
        
        logger.info(f"✓ 报告已保存: {report_path}")
        
        # 显示摘要
        logger.info("\n" + "=" * 80)
        logger.info("数据质量摘要")
        logger.info("=" * 80)
        
        import pandas as pd
        df = pd.DataFrame(results)
        
        logger.info(f"平均数据完整度: {df['data_completeness'].mean():.1f}%")
        logger.info(f"平均因子覆盖率: {df['factor_coverage'].mean():.1f}%")
        logger.info(f"总有效片段数: {sum([len(r['valid_segments']) for r in results])}")
        logger.info(f"总tick数: {df['total_ticks'].sum():,}")
    
    # 关闭数据库
    db.close()
    
    logger.info("\n✓ 全部完成！")
    
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='扫描历史数据质量')
    
    parser.add_argument(
        '--config',
        type=str,
        default='configs/module8_config.yaml',
        help='配置文件路径'
    )
    
    parser.add_argument(
        '--days',
        type=int,
        default=30,
        help='扫描最近N天的数据'
    )
    
    parser.add_argument(
        '--symbols',
        type=str,
        default='auto',
        help='标的列表（逗号分隔）或 auto 自动获取'
    )
    
    parser.add_argument(
        '--no-report',
        action='store_true',
        help='不生成报告'
    )
    
    args = parser.parse_args()
    
    sys.exit(main(args))

