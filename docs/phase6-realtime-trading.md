# 第六阶段：实时交易系统实现

## 阶段目标
实现完整的实时交易系统，包括可转债拉升期监控、预测模型、冒泡式数据展现，以及东财券商接口集成。

## 实施时间
预计：5天

## 前置条件
- 前五阶段已完成
- 因子系统正常运行
- 实时数据流稳定
- 东财账户已开通API权限

## 功能清单

### 6.1 拉升监控系统
- [ ] 实时数据监控框架
- [ ] 拉升概率计算模型
- [ ] 多因子权重配置
- [ ] 异常检测机制
- [ ] 预警通知系统

### 6.2 冒泡式展现
- [ ] 实时排序算法
- [ ] 动态气泡图展示
- [ ] 颜色编码系统
- [ ] 交互式操作
- [ ] 性能优化

### 6.3 东财券商接入
- [ ] 券商API封装
- [ ] 账户认证管理
- [ ] 订单管理系统
- [ ] 持仓查询功能
- [ ] 风险控制模块

### 6.4 交易执行
- [ ] 信号转换器
- [ ] 订单路由系统
- [ ] 成交确认机制
- [ ] 交易日志记录
- [ ] 异常处理

## 详细实现步骤

### 步骤1：拉升监控模型
```python
# src/trading/monitor/lift_model.py
import numpy as np
import pandas as pd
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
import logging
from collections import deque

class LiftPredictionModel:
    """可转债拉升预测模型"""
    
    def __init__(self, factor_manager, cache_manager):
        self.factor_manager = factor_manager
        self.cache = cache_manager
        self.logger = logging.getLogger(__name__)
        
        # 模型参数
        self.window_size = 20  # 观察窗口
        self.threshold = 0.7   # 拉升阈值
        
        # 因子权重配置（可动态调整）
        self.factor_weights = {
            'volume_surge': 0.25,      # 成交量激增
            'price_momentum': 0.20,    # 价格动量
            'bid_ask_pressure': 0.20,  # 买卖压力
            'capital_flow': 0.15,      # 资金流向
            'technical_signal': 0.10,  # 技术指标
            'market_sentiment': 0.10   # 市场情绪
        }
        
        # 历史数据缓存
        self.history_cache = {}
        
    def calculate_lift_probability(self, symbol: str) -> Dict:
        """计算拉升概率"""
        try:
            # 获取实时数据
            realtime_data = self._get_realtime_data(symbol)
            if not realtime_data:
                return self._empty_result(symbol)
                
            # 获取历史数据
            history_data = self._get_history_data(symbol)
            if len(history_data) < self.window_size:
                return self._empty_result(symbol)
                
            # 计算各维度得分
            scores = self._calculate_factor_scores(symbol, realtime_data, history_data)
            
            # 加权计算总分
            total_score = sum(
                scores[factor] * weight 
                for factor, weight in self.factor_weights.items()
                if factor in scores
            )
            
            # 生成预测结果
            result = {
                'symbol': symbol,
                'timestamp': datetime.now(),
                'probability': min(100, total_score * 100),
                'factor_scores': scores,
                'signal_strength': self._get_signal_strength(total_score),
                'recommendation': self._get_recommendation(total_score),
                'risk_level': self._assess_risk(realtime_data, history_data)
            }
            
            # 更新缓存
            self._update_cache(symbol, result)
            
            return result
            
        except Exception as e:
            self.logger.error(f"计算拉升概率失败 {symbol}: {e}")
            return self._empty_result(symbol)
            
    def _calculate_factor_scores(self, symbol: str, realtime: Dict, 
                                history: pd.DataFrame) -> Dict[str, float]:
        """计算各因子得分"""
        scores = {}
        
        # 1. 成交量激增得分
        scores['volume_surge'] = self._calc_volume_surge_score(realtime, history)
        
        # 2. 价格动量得分
        scores['price_momentum'] = self._calc_price_momentum_score(realtime, history)
        
        # 3. 买卖压力得分
        scores['bid_ask_pressure'] = self._calc_bid_ask_pressure_score(realtime)
        
        # 4. 资金流向得分
        scores['capital_flow'] = self._calc_capital_flow_score(realtime, history)
        
        # 5. 技术指标得分
        scores['technical_signal'] = self._calc_technical_signal_score(symbol, history)
        
        # 6. 市场情绪得分
        scores['market_sentiment'] = self._calc_market_sentiment_score(realtime, history)
        
        return scores
        
    def _calc_volume_surge_score(self, realtime: Dict, history: pd.DataFrame) -> float:
        """计算成交量激增得分"""
        current_volume = realtime.get('volume', 0)
        
        # 计算历史平均成交量
        avg_volume = history['volume'].rolling(window=5).mean().iloc[-1]
        
        if avg_volume == 0:
            return 0.0
            
        # 计算成交量比率
        volume_ratio = current_volume / avg_volume
        
        # 转换为得分
        if volume_ratio <= 1:
            return 0.0
        elif volume_ratio <= 2:
            return (volume_ratio - 1) * 0.5
        elif volume_ratio <= 5:
            return 0.5 + (volume_ratio - 2) * 0.1
        else:
            return min(1.0, 0.8 + (volume_ratio - 5) * 0.02)
            
    def _calc_price_momentum_score(self, realtime: Dict, history: pd.DataFrame) -> float:
        """计算价格动量得分"""
        current_price = realtime.get('latest_price', 0)
        
        # 短期动量（5分钟）
        short_momentum = (current_price - history['close'].iloc[-5]) / history['close'].iloc[-5]
        
        # 中期动量（20分钟）
        medium_momentum = (current_price - history['close'].iloc[-20]) / history['close'].iloc[-20]
        
        # 加速度
        if len(history) >= 10:
            recent_change = (history['close'].iloc[-1] - history['close'].iloc[-5]) / history['close'].iloc[-5]
            prev_change = (history['close'].iloc[-5] - history['close'].iloc[-10]) / history['close'].iloc[-10]
            acceleration = recent_change - prev_change
        else:
            acceleration = 0
            
        # 综合得分
        score = 0.0
        
        # 短期动量权重
        if short_momentum > 0.02:  # 2%以上涨幅
            score += min(0.4, short_momentum * 10)
            
        # 中期动量权重
        if medium_momentum > 0.03:  # 3%以上涨幅
            score += min(0.3, medium_momentum * 5)
            
        # 加速度权重
        if acceleration > 0:
            score += min(0.3, acceleration * 20)
            
        return min(1.0, score)
        
    def _calc_bid_ask_pressure_score(self, realtime: Dict) -> float:
        """计算买卖压力得分"""
        # 获取买卖档数据
        bid_volume = sum(realtime.get(f'bid{i}_volume', 0) for i in range(1, 6))
        ask_volume = sum(realtime.get(f'ask{i}_volume', 0) for i in range(1, 6))
        
        if ask_volume == 0:
            return 1.0
            
        # 买卖比
        bid_ask_ratio = bid_volume / ask_volume
        
        # 价差
        bid1_price = realtime.get('bid1_price', 0)
        ask1_price = realtime.get('ask1_price', 0)
        
        if ask1_price > 0:
            spread = (ask1_price - bid1_price) / ask1_price
        else:
            spread = 0
            
        # 综合得分
        score = 0.0
        
        # 买卖比得分
        if bid_ask_ratio > 2:
            score += 0.6
        elif bid_ask_ratio > 1.5:
            score += 0.4
        elif bid_ask_ratio > 1:
            score += 0.2
            
        # 价差得分（价差越小越好）
        if spread < 0.001:  # 0.1%以内
            score += 0.4
        elif spread < 0.002:  # 0.2%以内
            score += 0.2
            
        return min(1.0, score)
        
    def _calc_capital_flow_score(self, realtime: Dict, history: pd.DataFrame) -> float:
        """计算资金流向得分"""
        # 主动买入成交额（简化计算）
        active_buy = realtime.get('active_buy_amount', 0)
        active_sell = realtime.get('active_sell_amount', 0)
        
        total_amount = active_buy + active_sell
        
        if total_amount == 0:
            # 使用价格和成交量估算
            price_change = realtime.get('change_rate', 0)
            volume = realtime.get('volume', 0)
            
            if price_change > 0:
                return min(1.0, price_change * 10)
            else:
                return 0.0
                
        # 资金流入比例
        inflow_ratio = active_buy / total_amount
        
        # 转换为得分
        if inflow_ratio > 0.7:
            return 1.0
        elif inflow_ratio > 0.6:
            return 0.7
        elif inflow_ratio > 0.5:
            return 0.4
        else:
            return 0.0
            
    def _calc_technical_signal_score(self, symbol: str, history: pd.DataFrame) -> float:
        """计算技术指标得分"""
        if len(history) < 20:
            return 0.5  # 数据不足，给中性分
            
        # 使用因子管理器计算技术指标
        factor_names = ['RSI14', 'MACD', 'BB20']
        factors = self.factor_manager.calculate_factors(
            symbol, 
            history.index[0], 
            history.index[-1],
            factor_names
        )
        
        if factors.empty:
            return 0.5
            
        score = 0.0
        count = 0
        
        # RSI信号
        if 'RSI14' in factors.columns:
            rsi = factors['RSI14'].iloc[-1]
            if 30 < rsi < 70:
                score += 0.5 + (rsi - 50) / 40  # 50-70区间正分
            count += 1
            
        # MACD信号
        if 'MACD' in factors.columns:
            macd = factors['MACD'].iloc[-1]
            if macd > 0:
                score += min(1.0, macd * 10)
            count += 1
            
        # 布林带信号
        if 'BB20' in factors.columns:
            bb = factors['BB20'].iloc[-1]
            if 0.5 < bb < 0.8:  # 中上区间
                score += (bb - 0.5) * 2
            count += 1
            
        return score / count if count > 0 else 0.5
        
    def _calc_market_sentiment_score(self, realtime: Dict, history: pd.DataFrame) -> float:
        """计算市场情绪得分"""
        # 涨跌幅
        change_rate = realtime.get('change_rate', 0)
        
        # 相对强度（相对于市场）
        market_change = realtime.get('market_change', 0)  # 需要外部提供
        relative_strength = change_rate - market_change
        
        # 连续上涨天数
        consecutive_ups = 0
        for i in range(len(history) - 1, 0, -1):
            if history['close'].iloc[i] > history['close'].iloc[i-1]:
                consecutive_ups += 1
            else:
                break
                
        # 综合得分
        score = 0.0
        
        # 相对强度得分
        if relative_strength > 0.02:  # 跑赢市场2%
            score += 0.5
        elif relative_strength > 0.01:  # 跑赢市场1%
            score += 0.3
            
        # 连续上涨得分
        if consecutive_ups >= 5:
            score += 0.5
        elif consecutive_ups >= 3:
            score += 0.3
            
        return min(1.0, score)
        
    def _get_signal_strength(self, score: float) -> str:
        """获取信号强度"""
        if score >= 0.8:
            return "极强"
        elif score >= 0.6:
            return "强"
        elif score >= 0.4:
            return "中等"
        elif score >= 0.2:
            return "弱"
        else:
            return "极弱"
            
    def _get_recommendation(self, score: float) -> str:
        """获取操作建议"""
        if score >= 0.8:
            return "强烈关注，可能即将拉升"
        elif score >= 0.6:
            return "密切关注，有拉升迹象"
        elif score >= 0.4:
            return "持续观察，存在拉升可能"
        elif score >= 0.2:
            return "一般关注，拉升概率较低"
        else:
            return "暂不关注，无明显拉升信号"
            
    def _assess_risk(self, realtime: Dict, history: pd.DataFrame) -> str:
        """评估风险等级"""
        # 波动率
        volatility = history['close'].pct_change().std()
        
        # 当前涨幅
        change_rate = realtime.get('change_rate', 0)
        
        # 成交量异常度
        volume_ratio = realtime.get('volume', 0) / history['volume'].mean()
        
        # 风险评分
        risk_score = 0
        
        if volatility > 0.05:  # 高波动
            risk_score += 2
        elif volatility > 0.03:
            risk_score += 1
            
        if abs(change_rate) > 0.05:  # 大幅波动
            risk_score += 2
        elif abs(change_rate) > 0.03:
            risk_score += 1
            
        if volume_ratio > 5:  # 成交量异常
            risk_score += 1
            
        # 风险等级
        if risk_score >= 4:
            return "高"
        elif risk_score >= 2:
            return "中"
        else:
            return "低"
            
    def _empty_result(self, symbol: str) -> Dict:
        """返回空结果"""
        return {
            'symbol': symbol,
            'timestamp': datetime.now(),
            'probability': 0,
            'factor_scores': {},
            'signal_strength': "无",
            'recommendation': "数据不足",
            'risk_level': "未知"
        }
```

### 步骤2：冒泡式展现系统
```python
# src/trading/monitor/bubble_display.py
from typing import Dict, List, Optional
import threading
import time
import heapq

class BubbleDisplaySystem:
    """冒泡式展现系统"""
    
    def __init__(self, lift_model, max_display: int = 20):
        self.lift_model = lift_model
        self.max_display = max_display
        self.logger = logging.getLogger(__name__)
        
        # 数据存储
        self.bubble_data = {}  # symbol -> data
        self.display_queue = []  # 优先队列
        
        # 更新锁
        self.lock = threading.Lock()
        
        # 颜色方案
        self.color_scheme = {
            'extreme_high': '#FF0000',  # 红色 - 极高概率
            'high': '#FF6600',         # 橙色 - 高概率
            'medium': '#FFCC00',       # 黄色 - 中等概率
            'low': '#66CC00',          # 绿色 - 低概率
            'very_low': '#0099CC'      # 蓝色 - 极低概率
        }
        
    def update_bubble(self, symbol: str, prediction: Dict):
        """更新气泡数据"""
        with self.lock:
            # 更新数据
            self.bubble_data[symbol] = {
                'symbol': symbol,
                'name': prediction.get('name', symbol),
                'probability': prediction['probability'],
                'change_rate': prediction.get('change_rate', 0),
                'volume': prediction.get('volume', 0),
                'signal_strength': prediction['signal_strength'],
                'risk_level': prediction['risk_level'],
                'color': self._get_color(prediction['probability']),
                'size': self._get_size(prediction),
                'position': self._calculate_position(prediction),
                'momentum': self._calculate_momentum(prediction),
                'updated_at': time.time()
            }
            
            # 重建优先队列
            self._rebuild_queue()
            
    def get_display_data(self) -> List[Dict]:
        """获取展示数据"""
        with self.lock:
            # 获取前N个高概率标的
            display_list = []
            
            # 使用堆获取top N
            temp_heap = list(self.display_queue)
            
            for _ in range(min(self.max_display, len(temp_heap))):
                if temp_heap:
                    priority, symbol = heapq.heappop(temp_heap)
                    if symbol in self.bubble_data:
                        display_list.append(self.bubble_data[symbol])
                        
            return display_list
            
    def _rebuild_queue(self):
        """重建优先队列"""
        self.display_queue = []
        
        for symbol, data in self.bubble_data.items():
            # 使用负概率作为优先级（最大堆）
            priority = -data['probability']
            heapq.heappush(self.display_queue, (priority, symbol))
            
    def _get_color(self, probability: float) -> str:
        """根据概率获取颜色"""
        if probability >= 80:
            return self.color_scheme['extreme_high']
        elif probability >= 60:
            return self.color_scheme['high']
        elif probability >= 40:
            return self.color_scheme['medium']
        elif probability >= 20:
            return self.color_scheme['low']
        else:
            return self.color_scheme['very_low']
            
    def _get_size(self, prediction: Dict) -> float:
        """计算气泡大小"""
        # 基础大小
        base_size = 50
        
        # 概率影响
        prob_factor = prediction['probability'] / 100 * 30
        
        # 成交量影响
        volume = prediction.get('volume', 0)
        avg_volume = prediction.get('avg_volume', volume)
        
        if avg_volume > 0:
            volume_factor = min(20, (volume / avg_volume - 1) * 10)
        else:
            volume_factor = 0
            
        # 风险调整
        risk_adjustment = {
            '低': 1.0,
            '中': 0.9,
            '高': 0.8
        }.get(prediction['risk_level'], 1.0)
        
        return (base_size + prob_factor + volume_factor) * risk_adjustment
        
    def _calculate_position(self, prediction: Dict) -> Dict[str, float]:
        """计算气泡位置"""
        # 使用概率和涨跌幅决定位置
        x = prediction['probability']  # X轴：拉升概率
        y = prediction.get('change_rate', 0) * 10 + 50  # Y轴：涨跌幅
        
        # 限制范围
        x = max(0, min(100, x))
        y = max(0, min(100, y))
        
        return {'x': x, 'y': y}
        
    def _calculate_momentum(self, prediction: Dict) -> Dict[str, float]:
        """计算动量（用于动画）"""
        # 基于因子变化计算动量
        factor_scores = prediction.get('factor_scores', {})
        
        # X方向动量（概率变化）
        dx = factor_scores.get('price_momentum', 0) * 5
        
        # Y方向动量（涨跌变化）
        dy = factor_scores.get('volume_surge', 0) * 3
        
        return {'dx': dx, 'dy': dy}
        
    def get_statistics(self) -> Dict:
        """获取统计信息"""
        with self.lock:
            total = len(self.bubble_data)
            
            if total == 0:
                return {
                    'total': 0,
                    'high_probability': 0,
                    'average_probability': 0,
                    'risk_distribution': {}
                }
                
            # 统计高概率标的
            high_prob = sum(1 for d in self.bubble_data.values() if d['probability'] >= 60)
            
            # 平均概率
            avg_prob = sum(d['probability'] for d in self.bubble_data.values()) / total
            
            # 风险分布
            risk_dist = {}
            for data in self.bubble_data.values():
                risk = data['risk_level']
                risk_dist[risk] = risk_dist.get(risk, 0) + 1
                
            return {
                'total': total,
                'high_probability': high_prob,
                'average_probability': round(avg_prob, 2),
                'risk_distribution': risk_dist
            }
```

### 步骤3：东财券商接口
```python
# src/trading/broker/eastmoney_api.py
import requests
import hashlib
import json
import time
from typing import Dict, List, Optional
from datetime import datetime

class EastMoneyBrokerAPI:
    """东财券商API接口"""
    
    def __init__(self, config: Dict):
        self.config = config
        self.logger = logging.getLogger(__name__)
        
        # API配置
        self.base_url = config.get('api_url', 'https://jvquant.com/api/trading')
        self.account = config.get('account')
        self.password = config.get('password')
        self.broker_id = config.get('broker_id', 'eastmoney')
        
        # 会话管理
        self.session = requests.Session()
        self.token = None
        self.client_id = None
        
        # 订单缓存
        self.order_cache = {}
        
    def connect(self) -> bool:
        """连接券商"""
        try:
            # 登录请求
            login_data = {
                'broker': self.broker_id,
                'account': self.account,
                'password': self._encrypt_password(self.password),
                'timestamp': int(time.time() * 1000)
            }
            
            response = self.session.post(
                f"{self.base_url}/login",
                json=login_data,
                timeout=30
            )
            
            if response.status_code == 200:
                result = response.json()
                
                if result.get('code') == 0:
                    self.token = result['data']['token']
                    self.client_id = result['data']['client_id']
                    
                    # 设置session headers
                    self.session.headers.update({
                        'Authorization': f'Bearer {self.token}',
                        'Client-ID': self.client_id
                    })
                    
                    self.logger.info("东财券商连接成功")
                    return True
                else:
                    self.logger.error(f"登录失败: {result.get('msg')}")
                    
            return False
            
        except Exception as e:
            self.logger.error(f"连接券商失败: {e}")
            return False
            
    def _encrypt_password(self, password: str) -> str:
        """密码加密"""
        # 使用MD5加密（示例，实际可能需要其他加密方式）
        return hashlib.md5(password.encode()).hexdigest()
        
    def place_order(self, order: Dict) -> Optional[str]:
        """
        下单
        
        Args:
            order: {
                'symbol': '113039.SH',
                'price': 120.50,
                'quantity': 100,
                'side': 'BUY',  # BUY/SELL
                'order_type': 'LIMIT',  # LIMIT/MARKET
                'time_in_force': 'DAY'  # DAY/GTC/IOC
            }
        """
        try:
            # 参数验证
            required = ['symbol', 'quantity', 'side', 'order_type']
            if not all(k in order for k in required):
                self.logger.error("订单参数不完整")
                return None
                
            # 构建订单请求
            order_request = {
                'security_code': order['symbol'],
                'exchange': self._get_exchange(order['symbol']),
                'price': order.get('price', 0),
                'quantity': order['quantity'],
                'trade_side': 1 if order['side'] == 'BUY' else 2,
                'order_type': self._get_order_type(order['order_type']),
                'client_order_id': self._generate_order_id(),
                'timestamp': int(time.time() * 1000)
            }
            
            # 发送订单
            response = self.session.post(
                f"{self.base_url}/order/place",
                json=order_request,
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                
                if result.get('code') == 0:
                    order_id = result['data']['order_id']
                    
                    # 缓存订单信息
                    self.order_cache[order_id] = {
                        **order,
                        'order_id': order_id,
                        'status': 'PENDING',
                        'created_at': datetime.now()
                    }
                    
                    self.logger.info(f"订单提交成功: {order_id}")
                    return order_id
                else:
                    self.logger.error(f"下单失败: {result.get('msg')}")
                    
            return None
            
        except Exception as e:
            self.logger.error(f"下单异常: {e}")
            return None
            
    def cancel_order(self, order_id: str) -> bool:
        """撤单"""
        try:
            cancel_request = {
                'order_id': order_id,
                'timestamp': int(time.time() * 1000)
            }
            
            response = self.session.post(
                f"{self.base_url}/order/cancel",
                json=cancel_request,
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                
                if result.get('code') == 0:
                    # 更新缓存
                    if order_id in self.order_cache:
                        self.order_cache[order_id]['status'] = 'CANCELLED'
                        
                    self.logger.info(f"撤单成功: {order_id}")
                    return True
                else:
                    self.logger.error(f"撤单失败: {result.get('msg')}")
                    
            return False
            
        except Exception as e:
            self.logger.error(f"撤单异常: {e}")
            return False
            
    def query_orders(self, status: Optional[str] = None) -> List[Dict]:
        """查询委托"""
        try:
            query_params = {
                'timestamp': int(time.time() * 1000)
            }
            
            if status:
                query_params['status'] = status
                
            response = self.session.get(
                f"{self.base_url}/order/query",
                params=query_params,
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                
                if result.get('code') == 0:
                    orders = result['data']['orders']
                    
                    # 更新缓存
                    for order in orders:
                        order_id = order['order_id']
                        if order_id in self.order_cache:
                            self.order_cache[order_id].update(order)
                            
                    return orders
                    
            return []
            
        except Exception as e:
            self.logger.error(f"查询委托异常: {e}")
            return []
            
    def query_position(self, symbol: Optional[str] = None) -> List[Dict]:
        """查询持仓"""
        try:
            query_params = {
                'timestamp': int(time.time() * 1000)
            }
            
            if symbol:
                query_params['security_code'] = symbol
                
            response = self.session.get(
                f"{self.base_url}/position/query",
                params=query_params,
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                
                if result.get('code') == 0:
                    return result['data']['positions']
                    
            return []
            
        except Exception as e:
            self.logger.error(f"查询持仓异常: {e}")
            return []
            
    def query_balance(self) -> Dict:
        """查询资金"""
        try:
            response = self.session.get(
                f"{self.base_url}/account/balance",
                params={'timestamp': int(time.time() * 1000)},
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                
                if result.get('code') == 0:
                    return result['data']['balance']
                    
            return {}
            
        except Exception as e:
            self.logger.error(f"查询资金异常: {e}")
            return {}
            
    def _get_exchange(self, symbol: str) -> str:
        """获取交易所代码"""
        if symbol.endswith('.SH'):
            return 'SH'
        elif symbol.endswith('.SZ'):
            return 'SZ'
        else:
            return 'SH'  # 默认上海
            
    def _get_order_type(self, order_type: str) -> int:
        """转换订单类型"""
        type_map = {
            'LIMIT': 1,    # 限价单
            'MARKET': 2,   # 市价单
            'STOP': 3,     # 止损单
            'STOP_LIMIT': 4  # 止损限价单
        }
        return type_map.get(order_type, 1)
        
    def _generate_order_id(self) -> str:
        """生成客户端订单ID"""
        return f"CB_{int(time.time() * 1000)}_{self.account[:4]}"
```

### 步骤4：交易执行引擎
```python
# src/trading/execution/trade_engine.py
from typing import Dict, List, Optional, Callable
import threading
import queue
import time

class TradeExecutionEngine:
    """交易执行引擎"""
    
    def __init__(self, broker_api, risk_manager):
        self.broker = broker_api
        self.risk_manager = risk_manager
        self.logger = logging.getLogger(__name__)
        
        # 订单队列
        self.order_queue = queue.Queue()
        self.execution_thread = None
        self.is_running = False
        
        # 回调函数
        self.on_order_filled: Optional[Callable] = None
        self.on_order_rejected: Optional[Callable] = None
        
        # 执行记录
        self.execution_history = []
        
    def start(self):
        """启动执行引擎"""
        if not self.broker.connect():
            self.logger.error("无法连接券商，执行引擎启动失败")
            return False
            
        self.is_running = True
        self.execution_thread = threading.Thread(target=self._execution_loop)
        self.execution_thread.daemon = True
        self.execution_thread.start()
        
        self.logger.info("交易执行引擎已启动")
        return True
        
    def stop(self):
        """停止执行引擎"""
        self.is_running = False
        
        if self.execution_thread:
            self.execution_thread.join(timeout=5)
            
        self.logger.info("交易执行引擎已停止")
        
    def submit_order(self, signal: Dict) -> bool:
        """
        提交订单
        
        Args:
            signal: {
                'symbol': '113039.SH',
                'action': 'BUY',  # BUY/SELL
                'quantity': 100,
                'price': 120.50,  # None表示市价
                'signal_strength': 0.8,
                'source': 'lift_monitor'
            }
        """
        try:
            # 风险检查
            risk_check = self.risk_manager.check_order(signal)
            
            if not risk_check['approved']:
                self.logger.warning(f"订单被风控拒绝: {risk_check['reason']}")
                
                if self.on_order_rejected:
                    self.on_order_rejected(signal, risk_check['reason'])
                    
                return False
                
            # 调整订单参数
            adjusted_order = self.risk_manager.adjust_order(signal)
            
            # 加入执行队列
            self.order_queue.put(adjusted_order)
            
            self.logger.info(f"订单已提交: {adjusted_order['symbol']} {adjusted_order['action']}")
            return True
            
        except Exception as e:
            self.logger.error(f"提交订单失败: {e}")
            return False
            
    def _execution_loop(self):
        """执行循环"""
        while self.is_running:
            try:
                # 获取订单（超时1秒）
                order = self.order_queue.get(timeout=1)
                
                # 执行订单
                self._execute_order(order)
                
            except queue.Empty:
                # 检查未完成订单状态
                self._check_pending_orders()
                
            except Exception as e:
                self.logger.error(f"执行循环异常: {e}")
                time.sleep(1)
                
    def _execute_order(self, order: Dict):
        """执行订单"""
        try:
            # 构建券商订单
            broker_order = {
                'symbol': order['symbol'],
                'price': order.get('price'),
                'quantity': order['quantity'],
                'side': order['action'],
                'order_type': 'LIMIT' if order.get('price') else 'MARKET',
                'time_in_force': 'DAY'
            }
            
            # 提交订单
            order_id = self.broker.place_order(broker_order)
            
            if order_id:
                # 记录执行
                execution = {
                    'order_id': order_id,
                    'signal': order,
                    'broker_order': broker_order,
                    'status': 'SUBMITTED',
                    'submitted_at': datetime.now(),
                    'filled_at': None,
                    'fill_price': None,
                    'fill_quantity': None
                }
                
                self.execution_history.append(execution)
                
                # 等待成交确认
                self._wait_for_fill(order_id, execution)
                
            else:
                self.logger.error(f"订单提交失败: {order['symbol']}")
                
                if self.on_order_rejected:
                    self.on_order_rejected(order, "券商拒绝")
                    
        except Exception as e:
            self.logger.error(f"执行订单异常: {e}")
            
    def _wait_for_fill(self, order_id: str, execution: Dict):
        """等待成交"""
        max_wait = 30  # 最多等待30秒
        check_interval = 0.5  # 每0.5秒检查一次
        
        start_time = time.time()
        
        while time.time() - start_time < max_wait:
            # 查询订单状态
            orders = self.broker.query_orders()
            
            for order in orders:
                if order['order_id'] == order_id:
                    status = order.get('status', '')
                    
                    if status == 'FILLED':
                        # 订单成交
                        execution['status'] = 'FILLED'
                        execution['filled_at'] = datetime.now()
                        execution['fill_price'] = order.get('fill_price')
                        execution['fill_quantity'] = order.get('fill_quantity')
                        
                        self.logger.info(f"订单成交: {order_id} @ {execution['fill_price']}")
                        
                        if self.on_order_filled:
                            self.on_order_filled(execution)
                            
                        return
                        
                    elif status in ['CANCELLED', 'REJECTED']:
                        # 订单失败
                        execution['status'] = status
                        
                        self.logger.warning(f"订单失败: {order_id} - {status}")
                        
                        if self.on_order_rejected:
                            self.on_order_rejected(execution['signal'], status)
                            
                        return
                        
            time.sleep(check_interval)
            
        # 超时
        self.logger.warning(f"订单超时未成交: {order_id}")
        
    def _check_pending_orders(self):
        """检查未完成订单"""
        # 获取所有未完成的执行记录
        pending = [e for e in self.execution_history 
                  if e['status'] == 'SUBMITTED']
        
        if not pending:
            return
            
        # 批量查询订单状态
        orders = self.broker.query_orders()
        order_map = {o['order_id']: o for o in orders}
        
        for execution in pending:
            order_id = execution['order_id']
            
            if order_id in order_map:
                order = order_map[order_id]
                status = order.get('status', '')
                
                if status == 'FILLED':
                    execution['status'] = 'FILLED'
                    execution['filled_at'] = datetime.now()
                    execution['fill_price'] = order.get('fill_price')
                    execution['fill_quantity'] = order.get('fill_quantity')
                    
                    if self.on_order_filled:
                        self.on_order_filled(execution)
                        
                elif status in ['CANCELLED', 'REJECTED']:
                    execution['status'] = status
                    
                    if self.on_order_rejected:
                        self.on_order_rejected(execution['signal'], status)
                        
    def get_execution_stats(self) -> Dict:
        """获取执行统计"""
        total = len(self.execution_history)
        
        if total == 0:
            return {
                'total_orders': 0,
                'filled': 0,
                'pending': 0,
                'rejected': 0,
                'fill_rate': 0
            }
            
        filled = sum(1 for e in self.execution_history if e['status'] == 'FILLED')
        pending = sum(1 for e in self.execution_history if e['status'] == 'SUBMITTED')
        rejected = sum(1 for e in self.execution_history 
                      if e['status'] in ['CANCELLED', 'REJECTED'])
        
        return {
            'total_orders': total,
            'filled': filled,
            'pending': pending,
            'rejected': rejected,
            'fill_rate': round(filled / total * 100, 2) if total > 0 else 0
        }
```

### 步骤5：风险控制模块
```python
# src/trading/risk/risk_manager.py
class RiskManager:
    """风险管理器"""
    
    def __init__(self, config: Dict):
        self.config = config
        self.logger = logging.getLogger(__name__)
        
        # 风控参数
        self.max_position_size = config.get('max_position_size', 100000)
        self.max_loss_per_trade = config.get('max_loss_per_trade', 0.02)
        self.max_daily_loss = config.get('max_daily_loss', 0.05)
        self.max_positions = config.get('max_positions', 5)
        self.min_signal_strength = config.get('min_signal_strength', 0.6)
        
        # 状态跟踪
        self.positions = {}
        self.daily_pnl = 0
        self.trade_count = 0
        
    def check_order(self, order: Dict) -> Dict:
        """检查订单风险"""
        reasons = []
        
        # 1. 信号强度检查
        if order.get('signal_strength', 0) < self.min_signal_strength:
            reasons.append(f"信号强度不足: {order.get('signal_strength', 0)}")
            
        # 2. 仓位数量检查
        if len(self.positions) >= self.max_positions and order['action'] == 'BUY':
            reasons.append(f"持仓数量已达上限: {self.max_positions}")
            
        # 3. 仓位大小检查
        position_value = order['quantity'] * order.get('price', 0)
        if position_value > self.max_position_size:
            reasons.append(f"仓位过大: {position_value} > {self.max_position_size}")
            
        # 4. 日内亏损检查
        if self.daily_pnl < -self.max_daily_loss:
            reasons.append(f"日内亏损超限: {self.daily_pnl}")
            
        # 5. 个股集中度检查
        symbol = order['symbol']
        if symbol in self.positions:
            current_value = self.positions[symbol]['value']
            new_value = current_value + position_value
            
            if new_value > self.max_position_size * 1.5:
                reasons.append(f"个股集中度过高: {new_value}")
                
        approved = len(reasons) == 0
        
        return {
            'approved': approved,
            'reason': '; '.join(reasons) if reasons else 'OK'
        }
        
    def adjust_order(self, order: Dict) -> Dict:
        """调整订单参数"""
        adjusted = order.copy()
        
        # 调整数量
        max_quantity = self._calculate_max_quantity(order)
        if order['quantity'] > max_quantity:
            adjusted['quantity'] = max_quantity
            self.logger.info(f"调整订单数量: {order['quantity']} -> {max_quantity}")
            
        # 设置止损价格
        if order['action'] == 'BUY':
            adjusted['stop_loss'] = order.get('price', 0) * (1 - self.max_loss_per_trade)
            
        return adjusted
        
    def update_position(self, symbol: str, quantity: int, price: float, action: str):
        """更新持仓"""
        if action == 'BUY':
            if symbol in self.positions:
                # 加仓
                pos = self.positions[symbol]
                new_quantity = pos['quantity'] + quantity
                new_cost = (pos['quantity'] * pos['avg_cost'] + quantity * price) / new_quantity
                
                pos['quantity'] = new_quantity
                pos['avg_cost'] = new_cost
                pos['value'] = new_quantity * price
            else:
                # 新建仓位
                self.positions[symbol] = {
                    'quantity': quantity,
                    'avg_cost': price,
                    'value': quantity * price,
                    'unrealized_pnl': 0
                }
                
        elif action == 'SELL':
            if symbol in self.positions:
                pos = self.positions[symbol]
                
                # 计算盈亏
                pnl = (price - pos['avg_cost']) * quantity
                self.daily_pnl += pnl
                
                # 更新仓位
                pos['quantity'] -= quantity
                
                if pos['quantity'] <= 0:
                    del self.positions[symbol]
                else:
                    pos['value'] = pos['quantity'] * price
                    
    def _calculate_max_quantity(self, order: Dict) -> int:
        """计算最大允许数量"""
        # 基于风险限制计算
        price = order.get('price', 0)
        
        if price <= 0:
            return order['quantity']
            
        # 单笔最大金额
        max_value = min(self.max_position_size, 
                       self.max_position_size - self.positions.get(order['symbol'], {}).get('value', 0))
        
        max_quantity = int(max_value / price)
        
        return max(1, min(max_quantity, order['quantity']))
```

### 步骤6：Web界面整合
```html
<!-- src/web/templates/trading/realtime_monitor.html -->
{% extends "base.html" %}
{% block title %}实时交易监控 - 可转债量化交易系统{% endblock %}

{% block extra_css %}
<style>
/* 冒泡图样式 */
.bubble-container {
    position: relative;
    width: 100%;
    height: 600px;
    background: #0a0a0a;
    border-radius: 10px;
    overflow: hidden;
}

.bubble {
    position: absolute;
    border-radius: 50%;
    cursor: pointer;
    transition: all 0.3s ease;
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: bold;
    color: white;
    box-shadow: 0 0 20px rgba(255, 255, 255, 0.3);
}

.bubble:hover {
    transform: scale(1.1);
    z-index: 1000;
}

.bubble-label {
    font-size: 12px;
    text-align: center;
}

/* 控制面板 */
.control-panel {
    background: #1a1a1a;
    border-radius: 8px;
    padding: 15px;
    color: white;
}

.factor-weight {
    margin: 10px 0;
}

.factor-weight label {
    display: inline-block;
    width: 120px;
    color: #ccc;
}

.factor-weight input[type="range"] {
    width: 200px;
}

.factor-weight .weight-value {
    display: inline-block;
    width: 50px;
    text-align: right;
    color: #4CAF50;
}

/* 统计面板 */
.stats-panel {
    background: #f8f9fa;
    border-radius: 8px;
    padding: 20px;
    margin-bottom: 20px;
}

.stat-item {
    text-align: center;
    padding: 10px;
}

.stat-value {
    font-size: 32px;
    font-weight: bold;
    color: #333;
}

.stat-label {
    font-size: 14px;
    color: #666;
    margin-top: 5px;
}

/* 交易面板 */
.trade-panel {
    background: white;
    border-radius: 8px;
    padding: 20px;
    box-shadow: 0 2px 4px rgba(0,0,0,0.1);
}

.trade-action {
    margin: 10px 0;
}

.btn-buy {
    background: #4CAF50;
    color: white;
}

.btn-sell {
    background: #f44336;
    color: white;
}
</style>
{% endblock %}

{% block content %}
<div class="container-fluid">
    <h2><i class="fa fa-chart-line"></i> 实时交易监控</h2>
    <hr>
    
    <!-- 统计信息 -->
    <div class="stats-panel">
        <div class="row">
            <div class="col-md-3">
                <div class="stat-item">
                    <div class="stat-value" id="monitoring-count">0</div>
                    <div class="stat-label">监控标的</div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="stat-item">
                    <div class="stat-value" id="high-prob-count">0</div>
                    <div class="stat-label">高概率标的</div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="stat-item">
                    <div class="stat-value" id="position-count">0</div>
                    <div class="stat-label">持仓数量</div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="stat-item">
                    <div class="stat-value" id="daily-pnl">0.00%</div>
                    <div class="stat-label">今日盈亏</div>
                </div>
            </div>
        </div>
    </div>
    
    <div class="row">
        <!-- 冒泡图 -->
        <div class="col-md-8">
            <div class="bubble-container" id="bubble-chart">
                <!-- 动态生成气泡 -->
            </div>
            
            <!-- 图例 -->
            <div class="mt-2 text-center">
                <span class="badge" style="background: #FF0000;">极高(>80%)</span>
                <span class="badge" style="background: #FF6600;">高(60-80%)</span>
                <span class="badge" style="background: #FFCC00;">中(40-60%)</span>
                <span class="badge" style="background: #66CC00;">低(20-40%)</span>
                <span class="badge" style="background: #0099CC;">极低(<20%)</span>
            </div>
        </div>
        
        <!-- 控制面板 -->
        <div class="col-md-4">
            <div class="control-panel">
                <h5>因子权重配置</h5>
                <div class="factor-weight">
                    <label>成交量激增</label>
                    <input type="range" id="volume_surge" min="0" max="100" value="25">
                    <span class="weight-value">25%</span>
                </div>
                <div class="factor-weight">
                    <label>价格动量</label>
                    <input type="range" id="price_momentum" min="0" max="100" value="20">
                    <span class="weight-value">20%</span>
                </div>
                <div class="factor-weight">
                    <label>买卖压力</label>
                    <input type="range" id="bid_ask_pressure" min="0" max="100" value="20">
                    <span class="weight-value">20%</span>
                </div>
                <div class="factor-weight">
                    <label>资金流向</label>
                    <input type="range" id="capital_flow" min="0" max="100" value="15">
                    <span class="weight-value">15%</span>
                </div>
                <div class="factor-weight">
                    <label>技术指标</label>
                    <input type="range" id="technical_signal" min="0" max="100" value="10">
                    <span class="weight-value">10%</span>
                </div>
                <div class="factor-weight">
                    <label>市场情绪</label>
                    <input type="range" id="market_sentiment" min="0" max="100" value="10">
                    <span class="weight-value">10%</span>
                </div>
                
                <button class="btn btn-primary btn-block mt-3" onclick="updateWeights()">
                    应用权重
                </button>
            </div>
            
            <!-- 交易面板 -->
            <div class="trade-panel mt-3">
                <h5>快速交易</h5>
                <div id="selected-symbol-info">
                    <p class="text-muted">点击气泡选择标的</p>
                </div>
            </div>
        </div>
    </div>
    
    <!-- 持仓列表 -->
    <div class="row mt-4">
        <div class="col-12">
            <div class="card">
                <div class="card-header">
                    <h5>当前持仓</h5>
                </div>
                <div class="card-body">
                    <table class="table table-striped" id="position-table">
                        <thead>
                            <tr>
                                <th>标的代码</th>
                                <th>标的名称</th>
                                <th>持仓数量</th>
                                <th>成本价</th>
                                <th>现价</th>
                                <th>盈亏</th>
                                <th>盈亏率</th>
                                <th>操作</th>
                            </tr>
                        </thead>
                        <tbody>
                            <!-- 动态生成 -->
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
    </div>
</div>

<!-- 交易确认模态框 -->
<div class="modal fade" id="tradeModal" tabindex="-1">
    <div class="modal-dialog">
        <div class="modal-content">
            <div class="modal-header">
                <h5 class="modal-title">交易确认</h5>
                <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
            </div>
            <div class="modal-body" id="trade-confirm-body">
                <!-- 动态生成 -->
            </div>
            <div class="modal-footer">
                <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">取消</button>
                <button type="button" class="btn btn-primary" onclick="confirmTrade()">确认</button>
            </div>
        </div>
    </div>
</div>

<script>
// 全局变量
let bubbleData = {};
let selectedSymbol = null;
let ws = null;

// 初始化WebSocket连接
function initWebSocket() {
    ws = new WebSocket('ws://localhost:8765/monitor');
    
    ws.onopen = function() {
        console.log('WebSocket连接成功');
        // 请求初始数据
        ws.send(JSON.stringify({type: 'subscribe', symbols: 'all'}));
    };
    
    ws.onmessage = function(event) {
        const data = JSON.parse(event.data);
        
        if (data.type === 'bubble_update') {
            updateBubbles(data.bubbles);
        } else if (data.type === 'stats_update') {
            updateStats(data.stats);
        } else if (data.type === 'position_update') {
            updatePositions(data.positions);
        }
    };
    
    ws.onerror = function(error) {
        console.error('WebSocket错误:', error);
    };
}

// 更新气泡图
function updateBubbles(bubbles) {
    const container = document.getElementById('bubble-chart');
    const containerWidth = container.offsetWidth;
    const containerHeight = container.offsetHeight;
    
    // 清空现有气泡
    container.innerHTML = '';
    
    // 创建新气泡
    bubbles.forEach(bubble => {
        const div = document.createElement('div');
        div.className = 'bubble';
        div.id = `bubble-${bubble.symbol}`;
        
        // 设置大小和颜色
        const size = bubble.size;
        div.style.width = size + 'px';
        div.style.height = size + 'px';
        div.style.backgroundColor = bubble.color;
        
        // 设置位置
        const x = (bubble.position.x / 100) * containerWidth - size / 2;
        const y = (bubble.position.y / 100) * containerHeight - size / 2;
        div.style.left = x + 'px';
        div.style.top = y + 'px';
        
        // 添加标签
        div.innerHTML = `
            <div class="bubble-label">
                <div>${bubble.symbol}</div>
                <div>${bubble.probability.toFixed(0)}%</div>
            </div>
        `;
        
        // 添加点击事件
        div.onclick = () => selectBubble(bubble);
        
        container.appendChild(div);
        
        // 保存数据
        bubbleData[bubble.symbol] = bubble;
    });
}

// 选择气泡
function selectBubble(bubble) {
    selectedSymbol = bubble.symbol;
    
    // 更新选中状态
    document.querySelectorAll('.bubble').forEach(b => {
        b.style.border = 'none';
    });
    document.getElementById(`bubble-${bubble.symbol}`).style.border = '3px solid white';
    
    // 更新交易面板
    document.getElementById('selected-symbol-info').innerHTML = `
        <h6>${bubble.name} (${bubble.symbol})</h6>
        <p>拉升概率: ${bubble.probability.toFixed(1)}%</p>
        <p>信号强度: ${bubble.signal_strength}</p>
        <p>风险等级: ${bubble.risk_level}</p>
        <div class="trade-action">
            <button class="btn btn-buy" onclick="showTradeDialog('BUY')">
                <i class="fa fa-arrow-up"></i> 买入
            </button>
            <button class="btn btn-sell" onclick="showTradeDialog('SELL')">
                <i class="fa fa-arrow-down"></i> 卖出
            </button>
        </div>
    `;
}

// 显示交易对话框
function showTradeDialog(action) {
    if (!selectedSymbol) return;
    
    const bubble = bubbleData[selectedSymbol];
    
    document.getElementById('trade-confirm-body').innerHTML = `
        <p><strong>标的:</strong> ${bubble.name} (${bubble.symbol})</p>
        <p><strong>操作:</strong> ${action === 'BUY' ? '买入' : '卖出'}</p>
        <p><strong>当前价格:</strong> ${bubble.latest_price || '--'}</p>
        <p><strong>拉升概率:</strong> ${bubble.probability.toFixed(1)}%</p>
        <div class="form-group mt-3">
            <label>数量</label>
            <input type="number" class="form-control" id="trade-quantity" value="100">
        </div>
        <div class="form-group mt-2">
            <label>价格</label>
            <input type="number" class="form-control" id="trade-price" 
                   value="${bubble.latest_price || ''}" step="0.01">
        </div>
    `;
    
    $('#tradeModal').modal('show');
}

// 确认交易
function confirmTrade() {
    const quantity = parseInt(document.getElementById('trade-quantity').value);
    const price = parseFloat(document.getElementById('trade-price').value);
    
    if (!quantity || quantity <= 0) {
        alert('请输入有效数量');
        return;
    }
    
    // 发送交易请求
    ws.send(JSON.stringify({
        type: 'trade',
        symbol: selectedSymbol,
        action: 'BUY',  // 从对话框获取
        quantity: quantity,
        price: price || null
    }));
    
    $('#tradeModal').modal('hide');
}

// 更新权重
function updateWeights() {
    const weights = {};
    
    document.querySelectorAll('.factor-weight input[type="range"]').forEach(input => {
        weights[input.id] = parseInt(input.value) / 100;
    });
    
    // 发送权重更新
    ws.send(JSON.stringify({
        type: 'update_weights',
        weights: weights
    }));
}

// 权重滑块事件
document.querySelectorAll('.factor-weight input[type="range"]').forEach(input => {
    input.addEventListener('input', function() {
        this.nextElementSibling.textContent = this.value + '%';
        
        // 自动归一化
        normalizeWeights();
    });
});

// 归一化权重
function normalizeWeights() {
    const inputs = document.querySelectorAll('.factor-weight input[type="range"]');
    let total = 0;
    
    inputs.forEach(input => {
        total += parseInt(input.value);
    });
    
    if (total !== 100) {
        // 自动调整最后一个
        const lastInput = inputs[inputs.length - 1];
        const adjustment = 100 - (total - parseInt(lastInput.value));
        
        if (adjustment >= 0 && adjustment <= 100) {
            lastInput.value = adjustment;
            lastInput.nextElementSibling.textContent = adjustment + '%';
        }
    }
}

// 页面加载完成
document.addEventListener('DOMContentLoaded', function() {
    initWebSocket();
});
</script>
{% endblock %}
```

## 测试方案

### 单元测试
```python
# tests/test_phase6.py
import pytest
from unittest.mock import Mock, patch
import pandas as pd

class TestPhase6:
    """第六阶段测试"""
    
    def test_lift_prediction_model(self):
        """测试拉升预测模型"""
        # 模拟数据
        realtime_data = {
            'symbol': '113039.SH',
            'latest_price': 120.5,
            'change_rate': 2.5,
            'volume': 100000,
            'bid1_volume': 500,
            'ask1_volume': 300
        }
        
        history_data = pd.DataFrame({
            'close': [118, 119, 119.5, 120, 120.2],
            'volume': [80000, 85000, 90000, 95000, 98000]
        })
        
        model = LiftPredictionModel(Mock(), Mock())
        
        # 测试得分计算
        scores = model._calculate_factor_scores('113039.SH', realtime_data, history_data)
        
        assert 'volume_surge' in scores
        assert 'price_momentum' in scores
        assert 0 <= scores['volume_surge'] <= 1
        
    def test_bubble_display(self):
        """测试冒泡展示系统"""
        bubble_system = BubbleDisplaySystem(Mock())
        
        # 添加测试数据
        predictions = [
            {'symbol': 'A', 'probability': 80, 'change_rate': 2.5},
            {'symbol': 'B', 'probability': 60, 'change_rate': 1.5},
            {'symbol': 'C', 'probability': 40, 'change_rate': 0.5}
        ]
        
        for pred in predictions:
            bubble_system.update_bubble(pred['symbol'], pred)
            
        # 测试排序
        display_data = bubble_system.get_display_data()
        
        assert len(display_data) == 3
        assert display_data[0]['symbol'] == 'A'  # 最高概率
        assert display_data[0]['color'] == '#FF0000'  # 红色
        
    def test_broker_api(self):
        """测试券商API"""
        with patch('requests.Session') as mock_session:
            # 模拟登录成功
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                'code': 0,
                'data': {'token': 'test_token', 'client_id': 'test_client'}
            }
            mock_session.return_value.post.return_value = mock_response
            
            api = EastMoneyBrokerAPI({'account': 'test', 'password': 'test'})
            
            assert api.connect() == True
            assert api.token == 'test_token'
            
    def test_risk_manager(self):
        """测试风险管理"""
        config = {
            'max_position_size': 100000,
            'max_positions': 5,
            'min_signal_strength': 0.6
        }
        
        risk_manager = RiskManager(config)
        
        # 测试订单检查
        order = {
            'symbol': '113039.SH',
            'action': 'BUY',
            'quantity': 1000,
            'price': 120,
            'signal_strength': 0.8
        }
        
        check_result = risk_manager.check_order(order)
        assert check_result['approved'] == True
        
        # 测试信号强度不足
        weak_order = order.copy()
        weak_order['signal_strength'] = 0.4
        
        check_result = risk_manager.check_order(weak_order)
        assert check_result['approved'] == False
```

## 验收标准

### 功能验收
- [ ] 拉升预测模型运行正常
- [ ] 冒泡图实时更新
- [ ] 因子权重可调整
- [ ] 东财券商连接成功
- [ ] 交易执行无误

### 性能验收  
- [ ] 预测计算 < 100ms
- [ ] 冒泡图刷新流畅
- [ ] 支持50+标的监控
- [ ] 订单延迟 < 500ms

### 风控验收
- [ ] 仓位控制有效
- [ ] 止损机制正常
- [ ] 风险提示及时
- [ ] 异常处理完善

## 常见问题

### Q1: 券商连接失败
```python
# 检查网络
ping jvquant.com

# 验证账户
# 确保账户已开通API权限
# 检查IP白名单设置
```

### Q2: 拉升预测不准
```python
# 调整因子权重
weights = {
    'volume_surge': 0.3,  # 增加成交量权重
    'price_momentum': 0.25
}

# 检查历史数据
print(f"历史数据长度: {len(history_data)}")
```

### Q3: 交易执行失败
```python
# 检查风控
risk_check = risk_manager.check_order(order)
print(f"风控结果: {risk_check}")

# 检查持仓
positions = broker.query_position()
print(f"当前持仓: {positions}")
```

## 系统部署

### 生产环境配置
```yaml
# configs/production.yaml
broker:
  eastmoney:
    api_url: "https://jvquant.com/api/trading"
    account: "your_account"
    password: "your_password"
    
risk:
  max_position_size: 100000
  max_daily_loss: 0.05
  max_positions: 10
  
monitor:
  symbols: ["113039.SH", "123254.SZ", ...]
  update_interval: 0.5
```

---
*文档版本：1.0*
*更新日期：2024-01-01*
