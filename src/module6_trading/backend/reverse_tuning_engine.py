#!/usr/bin/env python
# coding: utf-8
"""
逆向调优引擎

思路：
1. 找到每个交易日的最大涨幅区间（理想买卖区间）
2. 记录买点（区间起点）和卖点（区间高点）的因子值
3. 用这些"理想点"的因子快照来反推权重
4. 迭代优化，逐步缩小调整幅度
"""
import numpy as np
import pandas as pd
import logging
import json
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path
from copy import deepcopy

logger = logging.getLogger(__name__)

# 配置路径
CONFIG_DIR = Path(__file__).parent.parent.parent.parent / 'factor_configs'
REVERSE_TUNING_DIR = CONFIG_DIR / 'reverse_tuning'
IDEAL_POINTS_FILE = REVERSE_TUNING_DIR / 'ideal_points.json'
REVERSE_WEIGHTS_FILE = CONFIG_DIR / 'reverse_optimized_weights.json'

# 所有需要的因子（包括区间趋势）
ALL_REQUIRED_FACTORS = [
    # === 实时因子 ===
    'InstantReturn', 'BigOrderInflow', 'VolumeImpulse', 
    'VolumeRatio', 'VolumeConcentration', 'ChaseRisk', 'FollowStrength',
    
    # === 动量趋势因子（核心）===
    'Momentum', 'Acceleration', 'PriceAccelRate', 'PriceBreakout',
    
    # === 技术指标 ===
    'RSI14', 'KDJ', 'MACD', 'MA5', 'MA10', 'MA20', 'RealizedVol',
    
    # === 订单流因子 ===
    'BidAskRatio', 'OrderFlowDiverge', 'OrderEatingSpeed', 
    'OrderWallStability', 'BigOrderWithdraw', 'MoneyFlow',
    
    # === 量价因子 ===
    'VPR', 'VPR_1m', 'VPDivergence', 'NVPR',
    
    # === 信号因子 ===
    'JumpFlag', 'ExhaustionCounter',
]


class ReverseFactorTuner:
    """逆向因子调优器"""
    
    def __init__(self, db_manager, config: dict):
        """初始化"""
        self.db = db_manager
        self.config = config
        
        # 确保目录存在
        REVERSE_TUNING_DIR.mkdir(parents=True, exist_ok=True)
        
        # 优化参数
        self.min_weight = 0.01
        self.max_weight = 0.30
        self.initial_adjustment_rate = 0.20
        self.min_adjustment_rate = 0.02
        self.decay_rate = 0.85
        
        # 加载历史
        self.ideal_points = self._load_ideal_points()
        self.optimized_weights = self._load_optimized_weights()
        
        logger.info("逆向因子调优器初始化完成")
    
    def _load_ideal_points(self) -> List[Dict]:
        """加载理想点记录"""
        if IDEAL_POINTS_FILE.exists():
            try:
                with open(IDEAL_POINTS_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                pass
        return []
    
    def _save_ideal_points(self):
        """保存理想点记录"""
        with open(IDEAL_POINTS_FILE, 'w', encoding='utf-8') as f:
            json.dump(self.ideal_points, f, indent=2, ensure_ascii=False, default=str)
    
    def _load_optimized_weights(self) -> Dict:
        """加载优化后的权重"""
        if REVERSE_WEIGHTS_FILE.exists():
            try:
                with open(REVERSE_WEIGHTS_FILE, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                pass
        return {
            'weights': {f: 1.0 / len(ALL_REQUIRED_FACTORS) for f in ALL_REQUIRED_FACTORS},
            'score': 0,
            'iteration': 0,
            'adjustment_rate': self.initial_adjustment_rate,
            'ideal_points_count': 0
        }
    
    def _save_optimized_weights(self):
        """保存优化后的权重"""
        self.optimized_weights['updated_at'] = datetime.now().isoformat()
        with open(REVERSE_WEIGHTS_FILE, 'w', encoding='utf-8') as f:
            json.dump(self.optimized_weights, f, indent=2, ensure_ascii=False)
    
    def find_max_gain_intervals(
        self, 
        symbol: str, 
        date: str,
        min_gain_pct: float = 0.5,  # 最小涨幅 0.5%
        min_duration_sec: int = 30,  # 最小持续时间 30秒
        max_duration_sec: int = 1800  # 最大持续时间 30分钟
    ) -> List[Dict]:
        """
        找到最大涨幅区间
        
        返回: [{
            'start_time': 买点时间,
            'end_time': 卖点时间,
            'start_price': 买点价格,
            'end_price': 卖点价格,
            'gain_pct': 涨幅百分比,
            'duration_sec': 持续秒数
        }, ...]
        """
        # 加载价格数据 - 使用独立连接避免超时
        import psycopg2
        try:
            conn = psycopg2.connect(
                host=self.config.get('database', {}).get('host', 'localhost'),
                port=self.config.get('database', {}).get('port', 5432),
                dbname=self.config.get('database', {}).get('dbname', 'trading_db'),
                user=self.config.get('database', {}).get('user', 'postgres'),
                password=self.config.get('database', {}).get('password', 'postgres'),
                connect_timeout=10
            )
            query = """
                SELECT push_time as timestamp, 
                       COALESCE(NULLIF(latest_price, 0), trade_price) as price
                FROM market_data
                WHERE level2_symbol = %s 
                  AND level1_date = %s
                  AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                ORDER BY push_time
            """
            df = pd.read_sql(query, conn, params=(symbol, date))
            conn.close()
        except Exception as e:
            logger.error(f"加载价格数据失败: {e}")
            return []
        
        if df.empty or len(df) < 100:
            logger.warning(f"价格数据不足: {symbol} @ {date}")
            return []
        
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        df = df.set_index('timestamp').sort_index()
        
        # 重采样到1秒，便于分析
        df = df.resample('1s').last().ffill()
        
        intervals = []
        prices = df['price'].values
        times = df.index.values
        n = len(prices)
        
        # 滑动窗口找涨幅区间
        for i in range(n):
            for j in range(i + min_duration_sec, min(i + max_duration_sec, n)):
                gain = (prices[j] - prices[i]) / prices[i]
                if gain >= min_gain_pct / 100:
                    # 检查区间内是否有更高点
                    max_idx = i + np.argmax(prices[i:j+1])
                    actual_gain = (prices[max_idx] - prices[i]) / prices[i]
                    
                    intervals.append({
                        'start_time': pd.Timestamp(times[i]),
                        'peak_time': pd.Timestamp(times[max_idx]),
                        'end_time': pd.Timestamp(times[j]),
                        'start_price': float(prices[i]),
                        'peak_price': float(prices[max_idx]),
                        'end_price': float(prices[j]),
                        'gain_pct': float(actual_gain * 100),
                        'duration_sec': int((times[j] - times[i]) / np.timedelta64(1, 's'))
                    })
        
        # 按涨幅排序，取不重叠的top区间
        intervals.sort(key=lambda x: -x['gain_pct'])
        
        selected = []
        used_times = set()
        
        for interval in intervals:
            start_sec = int(interval['start_time'].timestamp())
            end_sec = int(interval['end_time'].timestamp())
            
            # 检查是否与已选区间重叠
            overlap = False
            for t in range(start_sec, end_sec + 1, 10):  # 每10秒检查
                if t in used_times:
                    overlap = True
                    break
            
            if not overlap:
                selected.append(interval)
                for t in range(start_sec, end_sec + 1):
                    used_times.add(t)
                
                if len(selected) >= 10:  # 最多选10个区间
                    break
        
        logger.info(f"找到 {len(selected)} 个涨幅区间 ({symbol} @ {date})")
        return selected
    
    def get_factor_snapshot(
        self, 
        symbol: str, 
        timestamp: pd.Timestamp,
        window_sec: int = 5
    ) -> Dict[str, float]:
        """
        获取某时刻的因子快照
        
        Args:
            symbol: 标的代码
            timestamp: 时间点
            window_sec: 时间窗口（前后各几秒取平均）
        
        Returns:
            因子名 -> 因子值 的字典
        """
        import psycopg2
        try:
            conn = psycopg2.connect(
                host=self.config.get('database', {}).get('host', 'localhost'),
                port=self.config.get('database', {}).get('port', 5432),
                dbname=self.config.get('database', {}).get('dbname', 'trading_db'),
                user=self.config.get('database', {}).get('user', 'postgres'),
                password=self.config.get('database', {}).get('password', 'postgres'),
                connect_timeout=10
            )
            start_time = timestamp - timedelta(seconds=window_sec)
            end_time = timestamp + timedelta(seconds=window_sec)
            
            query = """
                SELECT factor_name, AVG(factor_value) as avg_value
                FROM factor_values
                WHERE symbol = %s 
                  AND timestamp BETWEEN %s AND %s
                GROUP BY factor_name
            """
            df = pd.read_sql(query, conn, params=(symbol, start_time, end_time))
            conn.close()
        except Exception as e:
            logger.error(f"获取因子快照失败: {e}")
            return {}
        
        if df.empty:
            return {}
        
        return dict(zip(df['factor_name'], df['avg_value']))
    
    def record_ideal_point(
        self,
        symbol: str,
        date: str,
        interval: Dict,
        buy_factors: Dict[str, float],
        sell_factors: Dict[str, float]
    ) -> Dict:
        """记录一个理想买卖点"""
        record = {
            'symbol': symbol,
            'date': date,
            'buy_time': str(interval['start_time']),
            'sell_time': str(interval['peak_time']),
            'buy_price': interval['start_price'],
            'sell_price': interval['peak_price'],
            'gain_pct': interval['gain_pct'],
            'buy_factors': buy_factors,
            'sell_factors': sell_factors,
            'recorded_at': datetime.now().isoformat()
        }
        
        self.ideal_points.append(record)
        self._save_ideal_points()
        
        return record
    
    def extract_ideal_points_for_unit(
        self,
        symbol: str,
        date: str,
        min_gain_pct: float = 0.5
    ) -> List[Dict]:
        """
        为一个调优单元提取理想买卖点
        
        Returns:
            记录的理想点列表
        """
        logger.info(f"提取理想点: {symbol} @ {date}")
        
        # 1. 找到最大涨幅区间
        intervals = self.find_max_gain_intervals(symbol, date, min_gain_pct=min_gain_pct)
        
        if not intervals:
            logger.warning(f"未找到有效涨幅区间")
            return []
        
        recorded = []
        for interval in intervals:
            # 2. 获取买点因子快照
            buy_factors = self.get_factor_snapshot(symbol, interval['start_time'])
            
            # 3. 获取卖点因子快照
            sell_factors = self.get_factor_snapshot(symbol, interval['peak_time'])
            
            if not buy_factors or not sell_factors:
                logger.warning(f"因子数据不足，跳过区间")
                continue
            
            # 4. 记录
            record = self.record_ideal_point(symbol, date, interval, buy_factors, sell_factors)
            recorded.append(record)
            
            logger.info(f"  记录: 涨幅{interval['gain_pct']:.2f}%, "
                       f"买点{len(buy_factors)}因子, 卖点{len(sell_factors)}因子")
        
        return recorded
    
    def optimize_from_ideal_points(
        self,
        iterations: int = 50
    ) -> Dict:
        """
        基于理想点优化权重
        
        思路：
        - 买点时，因子值高的应该权重高（触发买入）
        - 卖点时，某些因子变化大的应该权重高（触发卖出）
        - 迭代调整，最大化"正确信号"比例
        """
        if len(self.ideal_points) < 3:
            return {'success': False, 'message': f'理想点数量不足: {len(self.ideal_points)}'}
        
        logger.info(f"基于 {len(self.ideal_points)} 个理想点优化权重")
        
        # 收集所有买点因子值
        buy_factor_values = {f: [] for f in ALL_REQUIRED_FACTORS}
        sell_factor_values = {f: [] for f in ALL_REQUIRED_FACTORS}
        
        for point in self.ideal_points:
            for factor in ALL_REQUIRED_FACTORS:
                if factor in point['buy_factors']:
                    buy_factor_values[factor].append(point['buy_factors'][factor])
                if factor in point['sell_factors']:
                    sell_factor_values[factor].append(point['sell_factors'][factor])
        
        # 计算每个因子的"信号强度"（买点时的平均标准化值）
        factor_importance = {}
        for factor in ALL_REQUIRED_FACTORS:
            buy_vals = buy_factor_values[factor]
            if len(buy_vals) >= 3:
                # 买点时因子值越高越重要
                mean_val = np.mean(buy_vals)
                std_val = np.std(buy_vals) if np.std(buy_vals) > 0 else 1
                # 信号一致性：标准差小 = 更可靠
                importance = abs(mean_val) / (std_val + 0.001)
                factor_importance[factor] = importance
            else:
                factor_importance[factor] = 0.1
        
        # 归一化为权重
        total = sum(factor_importance.values())
        if total > 0:
            base_weights = {f: max(self.min_weight, v / total) for f, v in factor_importance.items()}
        else:
            base_weights = {f: 1.0 / len(ALL_REQUIRED_FACTORS) for f in ALL_REQUIRED_FACTORS}
        
        # 归一化
        total = sum(base_weights.values())
        base_weights = {f: v / total for f, v in base_weights.items()}
        
        # 渐进式微调
        current_weights = deepcopy(self.optimized_weights.get('weights', base_weights))
        adjustment_rate = self.optimized_weights.get('adjustment_rate', self.initial_adjustment_rate)
        best_weights = current_weights
        best_score = self._evaluate_weights(current_weights)
        
        for i in range(iterations):
            # 生成候选
            candidates = []
            
            # 向理想权重靠近
            candidate = {}
            for f in ALL_REQUIRED_FACTORS:
                current = current_weights.get(f, 0.03)
                target = base_weights.get(f, 0.03)
                new_val = current + adjustment_rate * (target - current)
                candidate[f] = max(self.min_weight, min(self.max_weight, new_val))
            total = sum(candidate.values())
            candidates.append({f: v / total for f, v in candidate.items()})
            
            # 随机扰动
            for _ in range(5):
                candidate = deepcopy(current_weights)
                for f in ALL_REQUIRED_FACTORS:
                    noise = np.random.uniform(-adjustment_rate, adjustment_rate)
                    candidate[f] = max(self.min_weight, min(self.max_weight, 
                                      candidate.get(f, 0.03) * (1 + noise)))
                total = sum(candidate.values())
                candidates.append({f: v / total for f, v in candidate.items()})
            
            # 评估
            improved = False
            for candidate in candidates:
                score = self._evaluate_weights(candidate)
                if score > best_score:
                    best_score = score
                    best_weights = candidate
                    improved = True
            
            if improved:
                current_weights = best_weights
            else:
                # 衰减调整幅度
                adjustment_rate = max(self.min_adjustment_rate, adjustment_rate * self.decay_rate)
        
        # 保存结果
        self.optimized_weights = {
            'weights': best_weights,
            'score': best_score,
            'iteration': self.optimized_weights.get('iteration', 0) + iterations,
            'adjustment_rate': adjustment_rate,
            'ideal_points_count': len(self.ideal_points),
            'factor_importance': factor_importance
        }
        self._save_optimized_weights()
        
        return {
            'success': True,
            'best_score': best_score,
            'weights': best_weights,
            'ideal_points_used': len(self.ideal_points),
            'adjustment_rate': adjustment_rate
        }
    
    def _evaluate_weights(self, weights: Dict[str, float]) -> float:
        """
        评估权重：计算在理想点能产生多少正确信号
        
        - 买点时，加权因子得分应该高（>阈值）
        - 卖点时，某些因子变化应该触发卖出
        """
        if not self.ideal_points:
            return 0
        
        correct_buy = 0
        correct_sell = 0
        total = len(self.ideal_points)
        
        for point in self.ideal_points:
            # 计算买点得分
            buy_score = 0
            for factor, weight in weights.items():
                if factor in point['buy_factors']:
                    val = point['buy_factors'][factor]
                    # 标准化到 0-1
                    normalized = min(1, max(0, (val + 1) / 2)) if val is not None else 0.5
                    buy_score += weight * normalized
            
            # 买点得分应该高
            if buy_score > 0.5:
                correct_buy += 1
            
            # 计算卖点相对买点的变化
            sell_delta = 0
            for factor, weight in weights.items():
                buy_val = point['buy_factors'].get(factor, 0)
                sell_val = point['sell_factors'].get(factor, 0)
                if buy_val != 0:
                    change = (sell_val - buy_val) / abs(buy_val)
                    # 大变化应该触发卖出
                    sell_delta += weight * abs(change)
            
            if sell_delta > 0.1:
                correct_sell += 1
        
        # 综合得分
        buy_rate = correct_buy / total if total > 0 else 0
        sell_rate = correct_sell / total if total > 0 else 0
        
        return (buy_rate * 60 + sell_rate * 40)  # 买信号更重要
    
    def run_full_reverse_tuning(
        self,
        tuning_units: List[Tuple[str, str]],  # [(symbol, date), ...]
        min_gain_pct: float = 0.5,
        iterations: int = 50
    ) -> Dict:
        """
        运行完整的逆向调优流程
        
        Args:
            tuning_units: 调优单元列表
            min_gain_pct: 最小涨幅阈值
            iterations: 优化迭代次数
        """
        logger.info(f"开始逆向调优: {len(tuning_units)} 个单元")
        
        # 1. 为每个单元提取理想点
        total_points = 0
        for symbol, date in tuning_units:
            try:
                records = self.extract_ideal_points_for_unit(symbol, date, min_gain_pct)
                total_points += len(records)
            except Exception as e:
                logger.error(f"提取理想点失败 {symbol}@{date}: {e}")
        
        logger.info(f"共提取 {total_points} 个理想点")
        
        # 2. 基于理想点优化权重
        result = self.optimize_from_ideal_points(iterations)
        
        return {
            'total_units': len(tuning_units),
            'ideal_points': total_points,
            'optimization_result': result
        }
    
    def get_optimized_weights(self) -> Dict:
        """获取优化后的权重"""
        return self.optimized_weights
    
    def reset(self):
        """重置所有记录"""
        self.ideal_points = []
        self.optimized_weights = {
            'weights': {f: 1.0 / len(ALL_REQUIRED_FACTORS) for f in ALL_REQUIRED_FACTORS},
            'score': 0,
            'iteration': 0,
            'adjustment_rate': self.initial_adjustment_rate,
            'ideal_points_count': 0
        }
        self._save_ideal_points()
        self._save_optimized_weights()
        logger.info("逆向调优器已重置")

