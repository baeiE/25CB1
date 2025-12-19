#!/usr/bin/env python
# coding: utf-8
"""
自动调度器 - 定时运行实时交易和收盘后优化

功能:
1. 9:20 自动启动实时轮动交易
2. 15:00 收盘后自动运行回测优化
3. 迭代优化状态机参数
4. 时间段分析和参数调整
"""

import logging
import threading
import time
import json
import schedule
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional
import psycopg2
import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# 配置文件路径
CONFIG_DIR = Path(__file__).parent.parent.parent.parent / 'factor_configs'
SCHEDULER_CONFIG_FILE = CONFIG_DIR / 'scheduler_config.json'
TIME_ANALYSIS_FILE = CONFIG_DIR / 'time_period_analysis.json'
ITERATION_LOG_FILE = CONFIG_DIR / 'optimization_iterations.json'


# 默认调度配置
DEFAULT_SCHEDULER_CONFIG = {
    'trading': {
        'auto_start_time': '09:20',       # 自动启动时间
        'force_close_time': '14:57',      # 强制平仓时间
        'market_close_time': '15:00',     # 收盘时间
    },
    'optimization': {
        'auto_optimize_time': '15:05',    # 收盘后自动优化时间
        'optimization_enabled': True,      # 是否启用自动优化
        'max_iterations': 50,             # 最大迭代次数
        'min_adjustment_rate': 0.01,      # 最小调整幅度
        'adjustment_decay': 0.85,         # 调整幅度衰减率
    },
    'time_periods': {
        # 时间段配置：哪些时段拉升确定性更高
        'high_confidence': [
            {'start': '09:30', 'end': '09:45', 'weight': 1.5, 'name': '早盘开盘'},
            {'start': '09:45', 'end': '10:30', 'weight': 1.2, 'name': '早盘活跃'},
            {'start': '13:00', 'end': '13:30', 'weight': 1.3, 'name': '午盘开盘'},
            {'start': '14:00', 'end': '14:30', 'weight': 1.1, 'name': '午盘活跃'},
        ],
        'low_confidence': [
            {'start': '11:00', 'end': '11:30', 'weight': 0.7, 'name': '午休前'},
            {'start': '14:30', 'end': '14:57', 'weight': 0.6, 'name': '尾盘'},
        ]
    }
}


class TimePeriodAnalyzer:
    """时间段分析器 - 分析哪些时间段拉升确定性更高"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        self.period_stats = {}  # {period_name: {win_rate, avg_gain, trade_count}}
    
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def analyze_historical_trades(self, days: int = 30) -> Dict:
        """分析历史交易在不同时间段的表现"""
        logger.info(f"分析最近 {days} 天的时间段表现...")
        
        # 定义时间段
        time_periods = [
            ('09:30', '09:45', '早盘开盘'),
            ('09:45', '10:30', '早盘活跃'),
            ('10:30', '11:00', '盘中平稳'),
            ('11:00', '11:30', '午休前'),
            ('13:00', '13:30', '午盘开盘'),
            ('13:30', '14:00', '午盘平稳'),
            ('14:00', '14:30', '午盘活跃'),
            ('14:30', '15:00', '尾盘'),
        ]
        
        conn = self._get_connection()
        try:
            # 分析每个时间段的价格变化
            results = {}
            
            for start_time, end_time, name in time_periods:
                df = pd.read_sql(f'''
                    WITH price_changes AS (
                        SELECT 
                            level2_symbol,
                            level1_date,
                            MIN(CASE WHEN push_time::time >= '{start_time}' THEN latest_price END) as start_price,
                            MAX(CASE WHEN push_time::time <= '{end_time}' THEN latest_price END) as end_price,
                            MAX(latest_price) as high_price,
                            MIN(latest_price) as low_price,
                            AVG(volume) as avg_volume
                        FROM market_data
                        WHERE level1_date >= CURRENT_DATE - INTERVAL '{days} days'
                          AND push_time::time >= '{start_time}'
                          AND push_time::time <= '{end_time}'
                          AND latest_price > 0
                        GROUP BY level2_symbol, level1_date
                        HAVING MIN(CASE WHEN push_time::time >= '{start_time}' THEN latest_price END) > 0
                    )
                    SELECT 
                        COUNT(*) as total_count,
                        AVG((end_price - start_price) / start_price * 100) as avg_gain,
                        AVG((high_price - start_price) / start_price * 100) as avg_max_gain,
                        SUM(CASE WHEN end_price > start_price THEN 1 ELSE 0 END)::float / COUNT(*) as win_rate,
                        STDDEV((end_price - start_price) / start_price * 100) as gain_std
                    FROM price_changes
                ''', conn)
                
                if not df.empty and df['total_count'].iloc[0] > 0:
                    results[name] = {
                        'start_time': start_time,
                        'end_time': end_time,
                        'total_count': int(df['total_count'].iloc[0]),
                        'avg_gain': float(df['avg_gain'].iloc[0]) if df['avg_gain'].iloc[0] else 0,
                        'avg_max_gain': float(df['avg_max_gain'].iloc[0]) if df['avg_max_gain'].iloc[0] else 0,
                        'win_rate': float(df['win_rate'].iloc[0]) if df['win_rate'].iloc[0] else 0,
                        'gain_std': float(df['gain_std'].iloc[0]) if df['gain_std'].iloc[0] else 0,
                    }
                    
                    # 计算确定性得分 (胜率高 + 收益稳定)
                    win_rate = results[name]['win_rate']
                    gain_std = results[name]['gain_std']
                    avg_gain = results[name]['avg_gain']
                    
                    # 确定性得分 = 胜率 * (1 - 波动性/10) * (1 + 平均收益/5)
                    certainty_score = win_rate * max(0.5, 1 - gain_std / 10) * (1 + avg_gain / 5)
                    results[name]['certainty_score'] = certainty_score
            
            # 保存分析结果
            self._save_analysis(results)
            
            return results
            
        finally:
            conn.close()
    
    def _save_analysis(self, results: Dict):
        """保存分析结果"""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        
        output = {
            'analyzed_at': datetime.now().isoformat(),
            'periods': results,
            'recommended_weights': self._calculate_recommended_weights(results)
        }
        
        with open(TIME_ANALYSIS_FILE, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        
        logger.info(f"时间段分析结果已保存到 {TIME_ANALYSIS_FILE}")
    
    def _calculate_recommended_weights(self, results: Dict) -> Dict[str, float]:
        """根据分析结果计算推荐权重"""
        if not results:
            return {}
        
        # 按确定性得分排序
        sorted_periods = sorted(
            results.items(),
            key=lambda x: x[1].get('certainty_score', 0),
            reverse=True
        )
        
        # 归一化权重
        max_score = sorted_periods[0][1].get('certainty_score', 1)
        
        weights = {}
        for name, data in sorted_periods:
            score = data.get('certainty_score', 0)
            weight = 0.5 + 1.0 * (score / max_score) if max_score > 0 else 1.0
            weights[name] = round(weight, 2)
        
        return weights
    
    def get_current_period_weight(self) -> float:
        """获取当前时间段的权重"""
        try:
            if TIME_ANALYSIS_FILE.exists():
                with open(TIME_ANALYSIS_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                now = datetime.now().time()
                periods = data.get('periods', {})
                weights = data.get('recommended_weights', {})
                
                for name, info in periods.items():
                    start = datetime.strptime(info['start_time'], '%H:%M').time()
                    end = datetime.strptime(info['end_time'], '%H:%M').time()
                    
                    if start <= now <= end:
                        return weights.get(name, 1.0)
            
            return 1.0
        except Exception as e:
            logger.warning(f"获取时间段权重失败: {e}")
            return 1.0


class OrderBookAnalyzer:
    """
    挂单数据分析器
    
    数据来源：
    - L10 (order_book_detail表): 十档挂单数据（BID/ASK委托）
    - L2 (market_data表): 逐笔成交数据（trade_price, trade_quantity）
    """
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        self.prev_order_book = {}  # 用于检测撤单
    
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def get_order_book_signals(self, symbol: str, timestamp: datetime = None) -> Dict:
        """
        获取挂单和成交信号
        
        返回:
        - bid_total: 买盘总量（十档）
        - ask_total: 卖盘总量（十档）
        - order_imbalance: 买卖盘失衡度 (-1到1，正数看多)
        - big_bid_count: 大买单数量（单笔>10000）
        - big_ask_count: 大卖单数量
        - withdraw_signal: 撤单信号（负数表示大量买单撤单，正数表示卖单撤单）
        - trade_buy_volume: L2成交买入量
        - trade_sell_volume: L2成交卖出量
        - big_trade_ratio: 大单成交占比
        - signal_strength: 综合信号强度
        """
        timestamp = timestamp or datetime.now()
        date_str = timestamp.strftime('%Y-%m-%d')
        
        conn = self._get_connection()
        try:
            signals = {
                'bid_total': 0,           # 买盘总量
                'ask_total': 0,           # 卖盘总量
                'order_imbalance': 0,     # 挂单失衡度
                'big_bid_count': 0,       # 大买单数量
                'big_ask_count': 0,       # 大卖单数量
                'withdraw_signal': 0,     # 撤单信号
                'trade_buy_volume': 0,    # 成交买入量
                'trade_sell_volume': 0,   # 成交卖出量
                'big_trade_ratio': 0,     # 大单成交占比
                'signal_strength': 0      # 综合信号强度
            }
            
            # ========== 从L10获取十档挂单数据 (order_book_detail表) ==========
            # 获取最新的挂单快照
            df_orderbook = pd.read_sql('''
                SELECT 
                    side,
                    level5_position as position,
                    price,
                    quantity
                FROM order_book_detail
                WHERE level2_symbol = %s 
                  AND level1_date = %s
                  AND level3_type = 'L10'
                  AND level4_seq = (
                      SELECT MAX(level4_seq) FROM order_book_detail
                      WHERE level2_symbol = %s AND level1_date = %s AND level3_type = 'L10'
                  )
                ORDER BY side, level5_position
            ''', conn, params=(symbol, date_str, symbol, date_str))
            
            if not df_orderbook.empty:
                # 计算买卖盘总量
                bid_df = df_orderbook[df_orderbook['side'] == 'BID']
                ask_df = df_orderbook[df_orderbook['side'] == 'ASK']
                
                bid_total = bid_df['quantity'].sum() if not bid_df.empty else 0
                ask_total = ask_df['quantity'].sum() if not ask_df.empty else 0
                
                signals['bid_total'] = int(bid_total)
                signals['ask_total'] = int(ask_total)
                
                # 挂单失衡度
                total = bid_total + ask_total
                if total > 0:
                    signals['order_imbalance'] = (bid_total - ask_total) / total
                
                # 大单统计（单笔委托量>10000视为大单）
                big_threshold = 10000
                signals['big_bid_count'] = len(bid_df[bid_df['quantity'] > big_threshold])
                signals['big_ask_count'] = len(ask_df[ask_df['quantity'] > big_threshold])
                
                # 检测撤单（与上一次快照对比）
                current_book = {
                    'bid_total': bid_total,
                    'ask_total': ask_total
                }
                
                prev_book = self.prev_order_book.get(symbol, {})
                if prev_book:
                    prev_bid = prev_book.get('bid_total', bid_total)
                    prev_ask = prev_book.get('ask_total', ask_total)
                    
                    # 买单撤单：之前有但现在减少
                    bid_withdraw = max(0, prev_bid - bid_total)
                    # 卖单撤单
                    ask_withdraw = max(0, prev_ask - ask_total)
                    
                    # 撤单信号（正数=卖单撤单多，利好；负数=买单撤单多，利空）
                    if bid_withdraw + ask_withdraw > 0:
                        signals['withdraw_signal'] = (ask_withdraw - bid_withdraw) / (bid_withdraw + ask_withdraw + 1)
                
                self.prev_order_book[symbol] = current_book
            
            # ========== 从L2获取逐笔成交数据 (market_data表) ==========
            df_trades = pd.read_sql('''
                SELECT 
                    trade_price,
                    trade_quantity,
                    trade_price * trade_quantity as trade_amount
                FROM market_data
                WHERE level2_symbol = %s 
                  AND level1_date = %s
                  AND level3_type = 'L2'
                  AND trade_price > 0
                ORDER BY trade_time DESC
                LIMIT 100
            ''', conn, params=(symbol, date_str))
            
            if not df_trades.empty:
                # 大单阈值（金额>5万视为大单）
                big_amount_threshold = 50000
                
                total_amount = df_trades['trade_amount'].sum()
                big_trades = df_trades[df_trades['trade_amount'] > big_amount_threshold]
                big_amount = big_trades['trade_amount'].sum()
                
                # 大单成交占比
                if total_amount > 0:
                    signals['big_trade_ratio'] = big_amount / total_amount
                
                # 注：L2逐笔成交没有买卖方向字段，需要通过其他方式判断
                # 这里使用总成交量
                signals['trade_buy_volume'] = int(df_trades['trade_quantity'].sum())
            
            # ========== 计算综合信号强度 ==========
            # 综合信号 = 挂单失衡 * 0.3 + 大单比例 * 0.3 + 撤单信号 * 0.2 + 大单成交占比 * 0.2
            signal_strength = (
                signals['order_imbalance'] * 0.3 +
                (signals['big_bid_count'] - signals['big_ask_count']) / max(1, signals['big_bid_count'] + signals['big_ask_count']) * 0.3 +
                signals['withdraw_signal'] * 0.2 +
                (signals['big_trade_ratio'] - 0.3) * 0.2  # 大单占比超过30%视为正向
            )
            signals['signal_strength'] = signal_strength
            
            return signals
            
        finally:
            conn.close()
    
    def calculate_order_score(self, signals: Dict) -> float:
        """根据挂单信号计算得分 (0-100)"""
        score = 50  # 基础分
        
        # 挂单失衡度贡献 (-30 到 +30)
        imbalance = signals.get('order_imbalance', 0)
        score += imbalance * 30
        
        # 大单比例贡献 (-10 到 +10)
        big_bid = signals.get('big_bid_count', 0)
        big_ask = signals.get('big_ask_count', 0)
        if big_bid + big_ask > 0:
            score += (big_bid - big_ask) / (big_bid + big_ask) * 10
        
        # 撤单信号贡献 (-10 到 +10)
        withdraw = signals.get('withdraw_signal', 0)
        score += withdraw * 10
        
        # 大单成交占比贡献 (0 到 +10)
        big_trade = signals.get('big_trade_ratio', 0)
        score += min(10, big_trade * 20)
        
        return max(0, min(100, score))


class StateMachineOptimizer:
    """状态机参数迭代优化器"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        self.iteration_count = 0
        self.adjustment_rate = 0.15  # 初始调整幅度 15%
        self.min_adjustment_rate = 0.01  # 最小调整幅度 1%
        self.decay_rate = 0.85  # 衰减率
        self.best_score = float('-inf')
        self.best_params = {}
        self.history = []
    
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def load_iteration_state(self):
        """加载迭代状态"""
        if ITERATION_LOG_FILE.exists():
            try:
                with open(ITERATION_LOG_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                self.iteration_count = data.get('iteration_count', 0)
                self.adjustment_rate = data.get('adjustment_rate', 0.15)
                self.best_score = data.get('best_score', float('-inf'))
                self.best_params = data.get('best_params', {})
                self.history = data.get('history', [])
                
                logger.info(f"加载迭代状态: 第{self.iteration_count}次, 调整幅度{self.adjustment_rate*100:.1f}%, 最佳得分{self.best_score:.2f}")
            except Exception as e:
                logger.warning(f"加载迭代状态失败: {e}")
    
    def save_iteration_state(self):
        """保存迭代状态"""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        
        data = {
            'iteration_count': self.iteration_count,
            'adjustment_rate': self.adjustment_rate,
            'best_score': self.best_score,
            'best_params': self.best_params,
            'history': self.history[-100:],  # 只保留最近100条
            'updated_at': datetime.now().isoformat()
        }
        
        with open(ITERATION_LOG_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    
    def run_optimization_iteration(self, current_params: Dict) -> Dict:
        """运行一次优化迭代"""
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        from reverse_optimization_pipeline import (
            DEFAULT_THRESHOLDS, INTERVALS, Backtester, DataScanner
        )
        
        self.load_iteration_state()
        self.iteration_count += 1
        
        logger.info("="*60)
        logger.info(f"状态机参数优化 - 第 {self.iteration_count} 次迭代")
        logger.info(f"当前调整幅度: {self.adjustment_rate*100:.1f}%")
        logger.info("="*60)
        
        # 生成候选参数（基于当前最佳参数微调）
        base_params = self.best_params if self.best_params else current_params
        candidate_params = self._generate_candidate_params(base_params)
        
        # 评估候选参数
        scanner = DataScanner(self.db_config)
        backtester = Backtester(self.db_config)
        
        units = scanner.scan_available_units()
        valid_units = [u for u in units if u.factor_count >= 5][:20]  # 用前20个单元快速评估
        
        if not valid_units:
            logger.warning("没有有效的评估单元")
            return base_params
        
        # 评估当前参数
        current_score = self._evaluate_params(backtester, valid_units, base_params)
        
        # 评估候选参数
        candidate_score = self._evaluate_params(backtester, valid_units, candidate_params)
        
        logger.info(f"当前参数得分: {current_score:.2f}")
        logger.info(f"候选参数得分: {candidate_score:.2f}")
        
        # 记录历史
        self.history.append({
            'iteration': self.iteration_count,
            'timestamp': datetime.now().isoformat(),
            'current_score': current_score,
            'candidate_score': candidate_score,
            'adjustment_rate': self.adjustment_rate,
            'improved': candidate_score > current_score
        })
        
        # 判断是否改进
        if candidate_score > current_score:
            logger.info("✓ 找到更优参数！")
            self.best_score = candidate_score
            self.best_params = candidate_params
            result_params = candidate_params
        else:
            logger.info("✗ 未改进，缩小调整幅度")
            # 衰减调整幅度
            self.adjustment_rate *= self.decay_rate
            self.adjustment_rate = max(self.adjustment_rate, self.min_adjustment_rate)
            result_params = base_params
        
        # 保存状态
        self.save_iteration_state()
        
        # 保存优化后的阈值
        self._save_optimized_thresholds(result_params)
        
        return result_params
    
    def _generate_candidate_params(self, base_params: Dict) -> Dict:
        """生成候选参数（微调）"""
        from reverse_optimization_pipeline import DEFAULT_THRESHOLDS
        
        candidate = {}
        base = base_params or DEFAULT_THRESHOLDS
        
        for transition, intervals in base.items():
            candidate[transition] = {}
            for interval, thresholds in intervals.items():
                candidate[transition][interval] = {}
                for param, value in thresholds.items():
                    if isinstance(value, (int, float)):
                        # 随机微调
                        direction = np.random.choice([-1, 1])
                        adjustment = direction * self.adjustment_rate * abs(value)
                        new_value = value + adjustment
                        
                        # 确保值在合理范围
                        if 'pct' in param:
                            new_value = max(0.1, min(10, new_value))
                        elif 'ratio' in param:
                            new_value = max(0.5, min(10, new_value))
                        elif 'acceleration' in param:
                            new_value = max(0.0001, min(0.01, new_value))
                        
                        candidate[transition][interval][param] = new_value
                    else:
                        candidate[transition][interval][param] = value
        
        return candidate
    
    def _evaluate_params(self, backtester: 'Backtester', units: List, params: Dict) -> float:
        """评估参数得分"""
        try:
            results = backtester.backtest_all_with_state_machine(units, params)
            
            # 计算综合得分
            successful = [r for r in results if r.get('success') and r.get('total_trades', 0) > 0]
            
            if not successful:
                return 0
            
            total_return = sum(r.get('return_pct', 0) for r in successful)
            avg_win_rate = np.mean([r.get('win_rate', 0) for r in successful])
            total_trades = sum(r.get('total_trades', 0) for r in successful)
            
            # 综合得分 = 收益 * 胜率 * log(交易次数+1)
            score = total_return * (0.5 + avg_win_rate) * np.log1p(total_trades)
            
            return score
        except Exception as e:
            logger.error(f"评估参数失败: {e}")
            return 0
    
    def _save_optimized_thresholds(self, params: Dict):
        """保存优化后的阈值"""
        THRESHOLDS_FILE = CONFIG_DIR / 'interval_thresholds.json'
        
        output = {
            'thresholds': params,
            'iteration': self.iteration_count,
            'score': self.best_score,
            'adjustment_rate': self.adjustment_rate,
            'updated_at': datetime.now().isoformat()
        }
        
        THRESHOLDS_FILE.parent.mkdir(parents=True, exist_ok=True)
        
        with open(THRESHOLDS_FILE, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        
        logger.info(f"优化阈值已保存到 {THRESHOLDS_FILE}")


class DataStreamOptimizer:
    """
    数据流优化器 - 分区间L1+L2+L10融合
    
    数据分配策略：
    - T1(20秒), T2(40秒): L2逐笔成交 - 高频数据捕捉快速变化
    - T3(2分钟), T4(5分钟): L10十档挂单 - 检测挂单压力和撤单
    - T5(8分钟), T6(15分钟): L1基础行情 - 中长期趋势
    
    数据来源：
    - L1 (market_data表): 基础行情（最新价、涨跌幅、成交量等）
    - L2 (market_data表): 逐笔成交数据（trade_price, trade_quantity, trade_time）
    - L10 (order_book_detail表): 十档挂单数据（BID/ASK委托价量）
    """
    
    # 区间数据源配置
    INTERVAL_DATA_SOURCE = {
        'T1': {'primary': 'L2', 'secondary': None, 'seconds': 20},      # 20秒用L2逐笔
        'T2': {'primary': 'L2', 'secondary': None, 'seconds': 40},      # 40秒用L2逐笔
        'T3': {'primary': 'L10', 'secondary': 'L2', 'seconds': 120},    # 2分钟用L10挂单
        'T4': {'primary': 'L10', 'secondary': 'L1', 'seconds': 300},    # 5分钟用L10+L1
        'T5': {'primary': 'L1', 'secondary': 'L10', 'seconds': 480},    # 8分钟用L1
        'T6': {'primary': 'L1', 'secondary': None, 'seconds': 900},     # 15分钟用L1
    }
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        self.order_analyzer = OrderBookAnalyzer(db_config)
    
    def _get_connection(self):
        return psycopg2.connect(**self.db_config)
    
    def get_fused_market_data(self, symbol: str, timestamp: datetime = None) -> Dict:
        """
        获取融合后的市场数据
        
        融合策略：
        1. L1提供基础行情（价格、成交量）
        2. L10提供十档挂单深度（买卖盘压力）
        3. L2提供逐笔成交（大单检测、成交速度）
        """
        timestamp = timestamp or datetime.now()
        date_str = timestamp.strftime('%Y-%m-%d')
        
        conn = self._get_connection()
        try:
            result = {
                'symbol': symbol,
                'timestamp': timestamp.isoformat(),
                'price': 0,
                'volume': 0,
                'change_rate': 0,
                'l1_data': {},
                'l2_trades': {},
                'l10_orderbook': {},
                'fused_signals': {}
            }
            
            # ========== L1数据 - 基础行情 (market_data表) ==========
            l1_df = pd.read_sql('''
                SELECT 
                    latest_price, change_rate, turnover, volume,
                    prev_close, push_time
                FROM market_data
                WHERE level2_symbol = %s AND level1_date = %s
                  AND level3_type = 'L1'
                  AND latest_price > 0
                ORDER BY push_time DESC
                LIMIT 1
            ''', conn, params=(symbol, date_str))
            
            if not l1_df.empty:
                result['price'] = float(l1_df['latest_price'].iloc[0]) if l1_df['latest_price'].iloc[0] else 0
                result['volume'] = int(l1_df['volume'].iloc[0]) if l1_df['volume'].iloc[0] else 0
                result['change_rate'] = float(l1_df['change_rate'].iloc[0]) if l1_df['change_rate'].iloc[0] else 0
                result['l1_data'] = {
                    'latest_price': result['price'],
                    'change_rate': result['change_rate'],
                    'turnover': float(l1_df['turnover'].iloc[0]) if l1_df['turnover'].iloc[0] else 0,
                    'volume': result['volume'],
                    'prev_close': float(l1_df['prev_close'].iloc[0]) if l1_df['prev_close'].iloc[0] else 0
                }
            
            # ========== L10数据 - 十档挂单 (order_book_detail表) ==========
            l10_df = pd.read_sql('''
                SELECT 
                    side,
                    level5_position as position,
                    price,
                    quantity
                FROM order_book_detail
                WHERE level2_symbol = %s 
                  AND level1_date = %s
                  AND level3_type = 'L10'
                  AND level4_seq = (
                      SELECT MAX(level4_seq) FROM order_book_detail
                      WHERE level2_symbol = %s AND level1_date = %s AND level3_type = 'L10'
                  )
                ORDER BY side, level5_position
            ''', conn, params=(symbol, date_str, symbol, date_str))
            
            if not l10_df.empty:
                # 分离买卖盘
                bid_df = l10_df[l10_df['side'] == 'BID'].sort_values('position')
                ask_df = l10_df[l10_df['side'] == 'ASK'].sort_values('position')
                
                # 十档数据
                bid_prices = bid_df['price'].tolist()[:10]
                bid_volumes = bid_df['quantity'].tolist()[:10]
                ask_prices = ask_df['price'].tolist()[:10]
                ask_volumes = ask_df['quantity'].tolist()[:10]
                
                bid_total = sum(bid_volumes)
                ask_total = sum(ask_volumes)
                
                result['l10_orderbook'] = {
                    'bid_prices': [float(p) for p in bid_prices],
                    'bid_volumes': [int(v) for v in bid_volumes],
                    'ask_prices': [float(p) for p in ask_prices],
                    'ask_volumes': [int(v) for v in ask_volumes],
                    'bid_total': int(bid_total),
                    'ask_total': int(ask_total),
                    'spread': float(ask_prices[0] - bid_prices[0]) if bid_prices and ask_prices else 0
                }
                
                # 计算挂单压力
                if bid_total + ask_total > 0:
                    result['fused_signals']['order_pressure'] = (bid_total - ask_total) / (bid_total + ask_total)
                
                # 大单委托检测（单笔>10000）
                big_bid = len(bid_df[bid_df['quantity'] > 10000])
                big_ask = len(ask_df[ask_df['quantity'] > 10000])
                result['fused_signals']['big_order_imbalance'] = (big_bid - big_ask) / max(1, big_bid + big_ask)
            
            # ========== L2数据 - 逐笔成交 (market_data表) ==========
            l2_df = pd.read_sql('''
                SELECT 
                    trade_price,
                    trade_quantity,
                    trade_time,
                    trade_price * trade_quantity as trade_amount
                FROM market_data
                WHERE level2_symbol = %s AND level1_date = %s
                  AND level3_type = 'L2'
                  AND trade_price > 0
                ORDER BY trade_time DESC
                LIMIT 200
            ''', conn, params=(symbol, date_str))
            
            if not l2_df.empty:
                # 成交统计
                total_trades = len(l2_df)
                total_amount = l2_df['trade_amount'].sum()
                avg_amount = l2_df['trade_amount'].mean()
                
                # 大单成交（金额>5万）
                big_threshold = 50000
                big_trades = l2_df[l2_df['trade_amount'] > big_threshold]
                big_trade_count = len(big_trades)
                big_trade_amount = big_trades['trade_amount'].sum()
                
                # 成交速度（最近30秒的成交笔数）
                if 'trade_time' in l2_df.columns and l2_df['trade_time'].iloc[0]:
                    recent_time = l2_df['trade_time'].iloc[0]
                    if isinstance(recent_time, str):
                        recent_time = pd.to_datetime(recent_time)
                    recent_trades = l2_df[l2_df['trade_time'] >= recent_time - timedelta(seconds=30)]
                    trade_speed = len(recent_trades)
                else:
                    trade_speed = min(total_trades, 30)
                
                result['l2_trades'] = {
                    'total_trades': total_trades,
                    'total_amount': float(total_amount),
                    'avg_amount': float(avg_amount),
                    'big_trade_count': big_trade_count,
                    'big_trade_amount': float(big_trade_amount),
                    'big_trade_ratio': float(big_trade_amount / total_amount) if total_amount > 0 else 0,
                    'trade_speed': trade_speed  # 成交速度（笔/30秒）
                }
                
                # 成交活跃度信号
                result['fused_signals']['trade_activity'] = min(1.0, trade_speed / 50)  # 归一化
                result['fused_signals']['big_trade_signal'] = result['l2_trades']['big_trade_ratio']
            
            # ========== 融合信号计算 ==========
            order_signals = self.order_analyzer.get_order_book_signals(symbol, timestamp)
            result['fused_signals']['order_score'] = self.order_analyzer.calculate_order_score(order_signals)
            result['fused_signals'].update(order_signals)
            
            # 综合强度得分 (0-100)
            composite_score = 50  # 基础分
            
            # 挂单压力贡献 (-20 到 +20)
            order_pressure = result['fused_signals'].get('order_pressure', 0)
            composite_score += order_pressure * 20
            
            # 大单委托贡献 (-10 到 +10)
            big_imbalance = result['fused_signals'].get('big_order_imbalance', 0)
            composite_score += big_imbalance * 10
            
            # 成交活跃度贡献 (0 到 +10)
            trade_activity = result['fused_signals'].get('trade_activity', 0)
            composite_score += trade_activity * 10
            
            # 大单成交贡献 (0 到 +10)
            big_trade = result['fused_signals'].get('big_trade_signal', 0)
            composite_score += (big_trade - 0.3) * 20  # 超过30%视为正向
            
            result['fused_signals']['composite_score'] = max(0, min(100, composite_score))
            
            return result
            
        finally:
            conn.close()
    
    def get_realtime_snapshot(self, symbols: List[str]) -> Dict[str, Dict]:
        """批量获取多个标的的实时快照"""
        result = {}
        for symbol in symbols:
            try:
                result[symbol] = self.get_fused_market_data(symbol)
            except Exception as e:
                logger.warning(f"获取 {symbol} 数据失败: {e}")
        return result
    
    def get_interval_data(self, symbol: str, interval: str, timestamp: datetime = None) -> Dict:
        """
        根据区间获取对应级别的数据
        
        Args:
            symbol: 标的代码
            interval: 区间名称 (T1-T6)
            timestamp: 时间戳
        
        Returns:
            该区间专用的市场数据
        """
        timestamp = timestamp or datetime.now()
        date_str = timestamp.strftime('%Y-%m-%d')
        
        config = self.INTERVAL_DATA_SOURCE.get(interval, {'primary': 'L1', 'seconds': 60})
        primary_source = config['primary']
        secondary_source = config.get('secondary')
        lookback_seconds = config['seconds']
        
        conn = self._get_connection()
        try:
            result = {
                'symbol': symbol,
                'interval': interval,
                'timestamp': timestamp.isoformat(),
                'data_source': primary_source,
                'price': 0,
                'volume': 0,
                'signals': {}
            }
            
            # ========== L2数据源（短区间T1/T2） ==========
            if primary_source == 'L2':
                df = pd.read_sql('''
                    SELECT 
                        trade_price,
                        trade_quantity,
                        trade_time,
                        trade_price * trade_quantity as trade_amount
                    FROM market_data
                    WHERE level2_symbol = %s AND level1_date = %s
                      AND level3_type = 'L2'
                      AND trade_price > 0
                      AND trade_time >= %s::timestamp - INTERVAL '%s seconds'
                    ORDER BY trade_time DESC
                ''', conn, params=(symbol, date_str, timestamp, lookback_seconds))
                
                if not df.empty:
                    result['price'] = float(df['trade_price'].iloc[0])
                    result['volume'] = int(df['trade_quantity'].sum())
                    
                    # 大单检测（金额>5万）
                    big_threshold = 50000
                    big_trades = df[df['trade_amount'] > big_threshold]
                    
                    # 成交速度（每秒笔数）
                    trade_speed = len(df) / max(1, lookback_seconds) * 10  # 归一化到10秒
                    
                    # 大单占比
                    total_amount = df['trade_amount'].sum()
                    big_amount = big_trades['trade_amount'].sum()
                    big_ratio = big_amount / total_amount if total_amount > 0 else 0
                    
                    # 价格动量（最新价vs区间均价）
                    avg_price = df['trade_price'].mean()
                    price_momentum = (result['price'] - avg_price) / avg_price if avg_price > 0 else 0
                    
                    result['signals'] = {
                        'trade_count': len(df),
                        'trade_speed': trade_speed,
                        'big_trade_count': len(big_trades),
                        'big_trade_ratio': big_ratio,
                        'price_momentum': price_momentum,
                        'avg_trade_amount': float(df['trade_amount'].mean()),
                        # 综合得分：速度 + 大单 + 动量
                        'score': min(100, 50 + trade_speed * 5 + big_ratio * 30 + price_momentum * 100)
                    }
            
            # ========== L10数据源（中区间T3/T4） ==========
            elif primary_source == 'L10':
                # 获取十档挂单
                df = pd.read_sql('''
                    SELECT 
                        side,
                        level5_position as position,
                        price,
                        quantity
                    FROM order_book_detail
                    WHERE level2_symbol = %s 
                      AND level1_date = %s
                      AND level3_type = 'L10'
                      AND level4_seq = (
                          SELECT MAX(level4_seq) FROM order_book_detail
                          WHERE level2_symbol = %s AND level1_date = %s AND level3_type = 'L10'
                      )
                ''', conn, params=(symbol, date_str, symbol, date_str))
                
                if not df.empty:
                    bid_df = df[df['side'] == 'BID']
                    ask_df = df[df['side'] == 'ASK']
                    
                    bid_total = bid_df['quantity'].sum() if not bid_df.empty else 0
                    ask_total = ask_df['quantity'].sum() if not ask_df.empty else 0
                    
                    # 挂单失衡
                    total = bid_total + ask_total
                    order_imbalance = (bid_total - ask_total) / total if total > 0 else 0
                    
                    # 大单委托（>10000）
                    big_bid = len(bid_df[bid_df['quantity'] > 10000])
                    big_ask = len(ask_df[ask_df['quantity'] > 10000])
                    
                    # 价差
                    bid_price1 = bid_df[bid_df['position'] == 1]['price'].iloc[0] if len(bid_df[bid_df['position'] == 1]) > 0 else 0
                    ask_price1 = ask_df[ask_df['position'] == 1]['price'].iloc[0] if len(ask_df[ask_df['position'] == 1]) > 0 else 0
                    spread = float(ask_price1 - bid_price1) if bid_price1 > 0 and ask_price1 > 0 else 0
                    
                    result['price'] = float(bid_price1) if bid_price1 > 0 else float(ask_price1)
                    
                    result['signals'] = {
                        'bid_total': int(bid_total),
                        'ask_total': int(ask_total),
                        'order_imbalance': order_imbalance,
                        'big_bid_count': big_bid,
                        'big_ask_count': big_ask,
                        'spread': spread,
                        # 综合得分：挂单失衡 + 大单差异
                        'score': min(100, 50 + order_imbalance * 40 + (big_bid - big_ask) * 5)
                    }
                
                # 辅助数据源（L2成交）
                if secondary_source == 'L2':
                    l2_df = pd.read_sql('''
                        SELECT trade_price, trade_quantity, trade_price * trade_quantity as amount
                        FROM market_data
                        WHERE level2_symbol = %s AND level1_date = %s
                          AND level3_type = 'L2' AND trade_price > 0
                        ORDER BY trade_time DESC
                        LIMIT 50
                    ''', conn, params=(symbol, date_str))
                    
                    if not l2_df.empty:
                        result['signals']['recent_trade_volume'] = int(l2_df['trade_quantity'].sum())
                        result['signals']['recent_avg_amount'] = float(l2_df['amount'].mean())
            
            # ========== L1数据源（长区间T5/T6） ==========
            elif primary_source == 'L1':
                df = pd.read_sql('''
                    SELECT 
                        push_time, latest_price, change_rate, volume, turnover
                    FROM market_data
                    WHERE level2_symbol = %s AND level1_date = %s
                      AND level3_type = 'L1'
                      AND latest_price > 0
                      AND push_time >= %s::timestamp - INTERVAL '%s seconds'
                    ORDER BY push_time DESC
                ''', conn, params=(symbol, date_str, timestamp, lookback_seconds))
                
                if not df.empty:
                    result['price'] = float(df['latest_price'].iloc[0])
                    result['volume'] = int(df['volume'].sum()) if 'volume' in df.columns else 0
                    
                    # 区间内价格变化
                    if len(df) > 1:
                        start_price = df['latest_price'].iloc[-1]
                        end_price = df['latest_price'].iloc[0]
                        price_change = (end_price - start_price) / start_price if start_price > 0 else 0
                        
                        # 最高最低价
                        high_price = df['latest_price'].max()
                        low_price = df['latest_price'].min()
                        volatility = (high_price - low_price) / start_price if start_price > 0 else 0
                    else:
                        price_change = 0
                        volatility = 0
                    
                    # 成交量趋势
                    if 'volume' in df.columns and len(df) > 1:
                        recent_vol = df['volume'].iloc[:len(df)//2].sum()
                        earlier_vol = df['volume'].iloc[len(df)//2:].sum()
                        vol_trend = (recent_vol - earlier_vol) / max(1, earlier_vol)
                    else:
                        vol_trend = 0
                    
                    result['signals'] = {
                        'price_change': price_change,
                        'volatility': volatility,
                        'volume_trend': vol_trend,
                        'data_points': len(df),
                        # 综合得分：趋势 + 放量
                        'score': min(100, 50 + price_change * 500 + vol_trend * 20)
                    }
                
                # 辅助数据源（L10挂单）
                if secondary_source == 'L10':
                    signals = self.order_analyzer.get_order_book_signals(symbol, timestamp)
                    result['signals']['order_imbalance'] = signals.get('order_imbalance', 0)
                    result['signals']['order_score'] = self.order_analyzer.calculate_order_score(signals)
            
            return result
            
        finally:
            conn.close()
    
    def get_multi_interval_data(self, symbol: str, timestamp: datetime = None) -> Dict[str, Dict]:
        """获取所有区间的数据"""
        result = {}
        for interval in self.INTERVAL_DATA_SOURCE.keys():
            result[interval] = self.get_interval_data(symbol, interval, timestamp)
        return result


class AutoScheduler:
    """自动调度器主类"""
    
    def __init__(self, db_config: dict):
        self.db_config = db_config
        self.is_running = False
        self.scheduler_thread = None
        
        # 组件
        self.time_analyzer = TimePeriodAnalyzer(db_config)
        self.state_optimizer = StateMachineOptimizer(db_config)
        self.data_optimizer = DataStreamOptimizer(db_config)
        
        # 加载配置
        self.config = self._load_config()
        
        # 轮动引擎引用
        self.rotation_engine = None
    
    def _load_config(self) -> Dict:
        """加载调度配置"""
        if SCHEDULER_CONFIG_FILE.exists():
            try:
                with open(SCHEDULER_CONFIG_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                pass
        return DEFAULT_SCHEDULER_CONFIG
    
    def _save_config(self):
        """保存调度配置"""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        
        with open(SCHEDULER_CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(self.config, f, indent=2, ensure_ascii=False)
    
    def start(self):
        """启动调度器"""
        if self.is_running:
            logger.warning("调度器已在运行")
            return
        
        self.is_running = True
        
        # 设置定时任务
        trading_config = self.config.get('trading', {})
        opt_config = self.config.get('optimization', {})
        
        # 9:20 启动实时交易
        start_time = trading_config.get('auto_start_time', '09:20')
        schedule.every().day.at(start_time).do(self._start_trading)
        logger.info(f"已设置 {start_time} 自动启动实时交易")
        
        # 15:05 收盘后自动优化
        if opt_config.get('optimization_enabled', True):
            opt_time = opt_config.get('auto_optimize_time', '15:05')
            schedule.every().day.at(opt_time).do(self._run_post_market_optimization)
            logger.info(f"已设置 {opt_time} 自动运行收盘优化")
        
        # 启动调度线程
        self.scheduler_thread = threading.Thread(target=self._scheduler_loop, daemon=True)
        self.scheduler_thread.start()
        
        logger.info("自动调度器已启动")
    
    def stop(self):
        """停止调度器"""
        self.is_running = False
        schedule.clear()
        logger.info("自动调度器已停止")
    
    def _scheduler_loop(self):
        """调度循环"""
        while self.is_running:
            schedule.run_pending()
            time.sleep(1)
    
    def _start_trading(self):
        """启动实时交易"""
        logger.info("="*60)
        logger.info("自动启动实时轮动交易")
        logger.info("="*60)
        
        try:
            import sys
            sys.path.insert(0, str(Path(__file__).parent))
            from reverse_optimization_pipeline import (
                MultiSymbolRotationEngine, FULL_POSITION_RISK_CONFIG
            )
            
            # 加载优化后的阈值
            thresholds = self._load_optimized_thresholds()
            weights = self._load_optimized_weights()
            
            # 创建轮动引擎
            self.rotation_engine = MultiSymbolRotationEngine(
                self.db_config, thresholds, weights, FULL_POSITION_RISK_CONFIG
            )
            
            # 获取订阅标的
            conn = psycopg2.connect(**self.db_config)
            try:
                with conn.cursor() as cur:
                    cur.execute('''
                        SELECT DISTINCT level2_symbol 
                        FROM market_data 
                        WHERE level1_date = CURRENT_DATE
                        LIMIT 50
                    ''')
                    symbols = [row[0] for row in cur.fetchall()]
            finally:
                conn.close()
            
            if symbols:
                self.rotation_engine.initialize_symbols(symbols)
                logger.info(f"实时交易已启动，监控 {len(symbols)} 个标的")
            else:
                logger.warning("没有可监控的标的")
                
        except Exception as e:
            logger.error(f"启动实时交易失败: {e}")
            import traceback
            traceback.print_exc()
    
    def _run_post_market_optimization(self):
        """收盘后自动优化"""
        logger.info("="*60)
        logger.info("收盘后自动优化开始")
        logger.info("="*60)
        
        try:
            # 1. 分析时间段表现
            logger.info("\n[步骤1] 分析时间段表现...")
            time_results = self.time_analyzer.analyze_historical_trades(days=30)
            
            for name, data in sorted(time_results.items(), key=lambda x: x[1].get('certainty_score', 0), reverse=True):
                logger.info(f"  {name}: 胜率={data['win_rate']*100:.1f}%, 确定性={data['certainty_score']:.2f}")
            
            # 2. 运行状态机参数优化
            logger.info("\n[步骤2] 状态机参数迭代优化...")
            current_thresholds = self._load_optimized_thresholds()
            optimized_thresholds = self.state_optimizer.run_optimization_iteration(current_thresholds)
            
            # 3. 运行全盘回测
            logger.info("\n[步骤3] 全盘回测验证...")
            from reverse_optimization_pipeline import RotationBacktester
            
            backtester = RotationBacktester(self.db_config)
            today = datetime.now().strftime('%Y-%m-%d')
            result = backtester.backtest_date(today, optimized_thresholds)
            
            if result.get('success'):
                logger.info(f"今日回测结果: 交易{result['total_trades']}次, 收益{result['total_return_pct']:.2f}%")
            
            logger.info("\n" + "="*60)
            logger.info("收盘优化完成")
            logger.info(f"迭代次数: {self.state_optimizer.iteration_count}")
            logger.info(f"当前调整幅度: {self.state_optimizer.adjustment_rate*100:.2f}%")
            logger.info(f"最佳得分: {self.state_optimizer.best_score:.2f}")
            logger.info("="*60)
            
        except Exception as e:
            logger.error(f"收盘优化失败: {e}")
            import traceback
            traceback.print_exc()
    
    def _load_optimized_thresholds(self) -> Dict:
        """加载优化后的阈值"""
        thresholds_file = CONFIG_DIR / 'interval_thresholds.json'
        default_thresholds = DEFAULT_SCHEDULER_CONFIG.get('thresholds', {})
        
        if thresholds_file.exists():
            try:
                with open(thresholds_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                return data.get('thresholds', default_thresholds)
            except:
                pass
        return default_thresholds
    
    def _load_optimized_weights(self) -> Dict:
        """加载优化后的权重"""
        weights_file = CONFIG_DIR / 'interval_weights.json'
        
        if weights_file.exists():
            try:
                with open(weights_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                return data.get('weights', {})
            except:
                pass
        return {}
    
    def run_manual_optimization(self):
        """手动运行一次优化（用于测试）"""
        logger.info("手动运行状态机优化...")
        
        current_thresholds = self._load_optimized_thresholds()
        optimized = self.state_optimizer.run_optimization_iteration(current_thresholds)
        
        return {
            'success': True,
            'iteration': self.state_optimizer.iteration_count,
            'adjustment_rate': self.state_optimizer.adjustment_rate,
            'best_score': self.state_optimizer.best_score
        }
    
    def get_status(self) -> Dict:
        """获取调度器状态"""
        return {
            'is_running': self.is_running,
            'config': self.config,
            'optimization_state': {
                'iteration_count': self.state_optimizer.iteration_count,
                'adjustment_rate': self.state_optimizer.adjustment_rate,
                'best_score': self.state_optimizer.best_score,
                'min_adjustment_rate': self.state_optimizer.min_adjustment_rate
            },
            'rotation_engine_active': self.rotation_engine is not None
        }


# 全局调度器实例
_scheduler_instance: Optional[AutoScheduler] = None


def get_scheduler(db_config: dict) -> AutoScheduler:
    """获取调度器实例"""
    global _scheduler_instance
    if _scheduler_instance is None:
        _scheduler_instance = AutoScheduler(db_config)
    return _scheduler_instance


# 命令行入口
if __name__ == '__main__':
    import yaml
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # 加载配置
    config_path = Path(__file__).parent.parent / 'configs' / 'module6_config.yaml'
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    db_config = config['database']
    
    # 创建调度器
    scheduler = get_scheduler(db_config)
    
    # 运行一次手动优化
    print("运行手动优化测试...")
    result = scheduler.run_manual_optimization()
    print(f"优化结果: {result}")

