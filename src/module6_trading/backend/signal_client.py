#!/usr/bin/env python
# coding: utf-8
"""
Module8信号客户端
通过HTTP API从Module8获取实时信号
"""
import logging
import requests
from typing import List, Dict, Optional
from datetime import datetime

logger = logging.getLogger(__name__)


class Module8SignalClient:
    """Module8信号客户端"""
    
    def __init__(self, module8_url: str = 'http://localhost:8008', timeout: int = 5):
        """
        初始化信号客户端
        
        Args:
            module8_url: Module8的基础URL
            timeout: 请求超时时间（秒）
        """
        self.module8_url = module8_url.rstrip('/')
        self.timeout = timeout
        self.last_error = None
        self.is_connected = False
        
        logger.info(f"Module8信号客户端初始化: {self.module8_url}")
    
    def check_connection(self) -> bool:
        """检查与Module8的连接"""
        try:
            response = requests.get(
                f"{self.module8_url}/api/realtime/status",
                timeout=self.timeout
            )
            self.is_connected = response.status_code == 200
            if self.is_connected:
                logger.info("✓ Module8连接正常")
            return self.is_connected
        except Exception as e:
            self.is_connected = False
            self.last_error = str(e)
            logger.warning(f"✗ Module8连接失败: {e}")
            return False
    
    def get_realtime_signals(
        self, 
        min_score: float = 60.0,
        signal_type: Optional[str] = None,
        limit: int = 20,
        minutes: int = 10
    ) -> Dict:
        """
        获取实时信号列表
        
        Args:
            min_score: 最低综合得分阈值
            signal_type: 信号类型过滤 ('BUY', 'SELL', None表示全部)
            limit: 返回信号数量限制
            minutes: 获取最近N分钟的信号
            
        Returns:
            {
                'success': bool,
                'signals': List[Dict],  # 信号列表
                'count': int,
                'is_trading_time': bool,
                'update_time': str
            }
        """
        try:
            params = {
                'min_score': min_score,
                'limit': limit,
                'minutes': minutes
            }
            
            if signal_type:
                params['signal_type'] = signal_type
            
            response = requests.get(
                f"{self.module8_url}/api/realtime_signals",
                params=params,
                timeout=self.timeout
            )
            
            if response.status_code == 200:
                data = response.json()
                self.is_connected = True
                logger.info(f"获取到 {data.get('count', 0)} 个实时信号")
                return data
            else:
                error_msg = f"API返回错误: {response.status_code}"
                logger.error(error_msg)
                self.last_error = error_msg
                return {
                    'success': False,
                    'message': error_msg,
                    'signals': [],
                    'count': 0
                }
        
        except requests.exceptions.Timeout:
            error_msg = "请求超时"
            logger.error(f"获取实时信号超时: {self.module8_url}")
            self.last_error = error_msg
            self.is_connected = False
            return {
                'success': False,
                'message': error_msg,
                'signals': [],
                'count': 0
            }
        
        except requests.exceptions.ConnectionError:
            error_msg = "连接失败，Module8可能未启动"
            logger.error(f"无法连接到Module8: {self.module8_url}")
            self.last_error = error_msg
            self.is_connected = False
            return {
                'success': False,
                'message': error_msg,
                'signals': [],
                'count': 0
            }
        
        except Exception as e:
            error_msg = f"未知错误: {str(e)}"
            logger.error(f"获取实时信号异常: {e}")
            self.last_error = error_msg
            self.is_connected = False
            return {
                'success': False,
                'message': error_msg,
                'signals': [],
                'count': 0
            }
    
    def get_signal_detail(self, symbol: str, minutes: int = 5) -> Dict:
        """
        获取单个标的的详细信号
        
        Args:
            symbol: 标的代码
            minutes: 获取最近N分钟的信号
            
        Returns:
            {
                'success': bool,
                'signal': Dict  # 信号详情
            }
        """
        try:
            params = {'minutes': minutes}
            
            response = requests.get(
                f"{self.module8_url}/api/signal/{symbol}",
                params=params,
                timeout=self.timeout
            )
            
            if response.status_code == 200:
                data = response.json()
                self.is_connected = True
                return data
            elif response.status_code == 404:
                return {
                    'success': False,
                    'message': f'未找到标的 {symbol} 的信号'
                }
            else:
                error_msg = f"API返回错误: {response.status_code}"
                self.last_error = error_msg
                return {
                    'success': False,
                    'message': error_msg
                }
        
        except Exception as e:
            error_msg = f"获取信号详情失败: {str(e)}"
            logger.error(f"获取标的 {symbol} 信号详情异常: {e}")
            self.last_error = error_msg
            self.is_connected = False
            return {
                'success': False,
                'message': error_msg
            }
    
    def get_buy_signals(self, min_score: float = 70.0, min_confidence: float = 0.70) -> List[Dict]:
        """
        获取符合条件的买入信号
        
        Args:
            min_score: 最低综合得分
            min_confidence: 最低置信度
            
        Returns:
            List[Dict]: 符合条件的信号列表
        """
        result = self.get_realtime_signals(
            min_score=min_score,
            signal_type='BUY',
            limit=50,
            minutes=10
        )
        
        if not result.get('success'):
            return []
        
        # 过滤出高置信度的信号
        signals = result.get('signals', [])
        filtered_signals = [
            sig for sig in signals 
            if sig.get('confidence', 0) >= min_confidence
        ]
        
        logger.info(f"获取到 {len(filtered_signals)} 个符合条件的买入信号 (得分>={min_score}, 置信度>={min_confidence})")
        return filtered_signals
    
    def get_sell_signals(self, min_score: float = 60.0, min_confidence: float = 0.60) -> List[Dict]:
        """
        获取符合条件的卖出信号
        
        Args:
            min_score: 最低综合得分
            min_confidence: 最低置信度
            
        Returns:
            List[Dict]: 符合条件的信号列表
        """
        result = self.get_realtime_signals(
            min_score=min_score,
            signal_type='SELL',
            limit=50,
            minutes=10
        )
        
        if not result.get('success'):
            return []
        
        # 过滤出高置信度的信号
        signals = result.get('signals', [])
        filtered_signals = [
            sig for sig in signals 
            if sig.get('confidence', 0) >= min_confidence
        ]
        
        logger.info(f"获取到 {len(filtered_signals)} 个符合条件的卖出信号 (得分>={min_score}, 置信度>={min_confidence})")
        return filtered_signals
    
    def get_status(self) -> Dict:
        """获取客户端状态"""
        return {
            'module8_url': self.module8_url,
            'is_connected': self.is_connected,
            'last_error': self.last_error,
            'timeout': self.timeout
        }
    
    # ========== 层级趋势信号方法（新增） ==========
    
    def get_hierarchical_signals(
        self, 
        signal_type: Optional[str] = None,
        top_n: int = 10
    ) -> Dict:
        """
        获取层级趋势信号（包含区间因子数据）
        
        Args:
            signal_type: 筛选信号类型 (STRONG_BUY/BUY/SELL/HOLD)
            top_n: 返回数量限制
            
        Returns:
            {
                'success': bool,
                'signals': List[Dict],
                'stats': Dict
            }
        """
        try:
            params = {'top_n': top_n}
            if signal_type:
                params['signal_type'] = signal_type
            
            response = requests.get(
                f"{self.module8_url}/api/hierarchical/signals",
                params=params,
                timeout=self.timeout
            )
            
            if response.status_code == 200:
                data = response.json()
                self.is_connected = True
                
                signals = data.get('signals', [])
                logger.info(f"获取到 {len(signals)} 个层级趋势信号")
                
                return {
                    'success': True,
                    'signals': signals,
                    'stats': data.get('stats', {}),
                    'count': len(signals)
                }
            else:
                error_msg = f"API返回错误: {response.status_code}"
                logger.error(error_msg)
                self.last_error = error_msg
                return {
                    'success': False,
                    'message': error_msg,
                    'signals': [],
                    'count': 0
                }
        
        except Exception as e:
            error_msg = f"获取层级信号失败: {str(e)}"
            logger.error(error_msg)
            self.last_error = error_msg
            self.is_connected = False
            return {
                'success': False,
                'message': error_msg,
                'signals': [],
                'count': 0
            }
    
    def get_buy_candidates_with_trend(
        self, 
        min_score: float = 60.0,
        min_trend_score: float = 50.0,
        top_n: int = 10
    ) -> List[Dict]:
        """
        获取带趋势确认的买入候选
        
        Args:
            min_score: 最低综合得分
            min_trend_score: 最低趋势得分
            top_n: 返回数量限制
            
        Returns:
            List[Dict]: 符合条件的买入信号，包含趋势因子数据
        """
        try:
            result = self.get_hierarchical_signals(
                signal_type='BUY',
                top_n=top_n * 2  # 获取更多再过滤
            )
            
            if not result.get('success'):
                # 降级：尝试获取普通信号
                logger.warning("获取层级信号失败，尝试获取普通信号")
                return self.get_buy_signals(min_score=min_score)
            
            signals = result.get('signals', [])
            
            # 过滤条件：得分 + 趋势得分
            filtered = []
            for sig in signals:
                score = sig.get('score', 0)
                trend_score = sig.get('trend_score', sig.get('layer_states', {}).get('trend_score', 0))
                
                if score >= min_score and trend_score >= min_trend_score:
                    sig['trend_confirmed'] = True
                    filtered.append(sig)
            
            logger.info(f"获取到 {len(filtered)} 个趋势确认的买入候选 (得分>={min_score}, 趋势>={min_trend_score})")
            return filtered[:top_n]
        
        except Exception as e:
            logger.error(f"获取趋势确认买入候选失败: {e}")
            return []
    
    def get_trend_factors(self, symbol: str) -> Dict[str, float]:
        """
        获取指定标的的区间趋势因子数据
        
        Args:
            symbol: 标的代码
            
        Returns:
            Dict[str, float]: 趋势因子字典
        """
        try:
            response = requests.get(
                f"{self.module8_url}/api/hierarchical/signal/{symbol}",
                timeout=self.timeout
            )
            
            if response.status_code == 200:
                data = response.json()
                signal = data.get('signal', {})
                layer_states = signal.get('layer_states', {})
                trend_factors = layer_states.get('trend_factors', {})
                
                return trend_factors
            else:
                return {}
        
        except Exception as e:
            logger.debug(f"获取 {symbol} 趋势因子失败: {e}")
            return {}
    
    # ========== 实时打分控制方法（新增） ==========
    
    def start_scoring(self) -> Dict:
        """
        启动 Module8 实时打分系统
        
        Returns:
            {
                'success': bool,
                'message': str,
                'scoring_active': bool
            }
        """
        try:
            logger.info("正在启动 Module8 实时打分系统...")
            
            response = requests.post(
                f"{self.module8_url}/api/signals/start-scoring",
                timeout=self.timeout
            )
            
            if response.status_code == 200:
                data = response.json()
                self.is_connected = True

                status_value = data.get('status')
                message = data.get('message', '')

                if status_value == 'success' or data.get('success'):
                    logger.info("✓ Module8 实时打分已启动")
                    self.last_error = None
                    return {
                        'success': True,
                        'message': message or '实时打分已启动',
                        'scoring_active': True
                    }

                logger.warning(f"✗ 启动打分失败: {message or data}")
                self.last_error = message or data.get('error', '启动失败')
                return {
                    'success': False,
                    'message': message or data.get('error', '启动失败'),
                    'scoring_active': False
                }
            else:
                error_msg = f"API 返回错误: {response.status_code}"
                logger.error(error_msg)
                self.last_error = error_msg
                return {
                    'success': False,
                    'message': error_msg,
                    'scoring_active': False
                }
        
        except requests.exceptions.Timeout:
            error_msg = "启动请求超时"
            logger.error(f"启动 Module8 打分超时: {self.module8_url}")
            self.last_error = error_msg
            self.is_connected = False
            return {
                'success': False,
                'message': error_msg,
                'scoring_active': False
            }
        
        except requests.exceptions.ConnectionError:
            error_msg = "连接失败，Module8 可能未启动"
            logger.error(f"无法连接到 Module8: {self.module8_url}")
            self.last_error = error_msg
            self.is_connected = False
            return {
                'success': False,
                'message': error_msg,
                'scoring_active': False
            }
        
        except Exception as e:
            error_msg = f"启动打分异常: {str(e)}"
            logger.error(f"启动 Module8 打分异常: {e}")
            import traceback
            traceback.print_exc()
            self.last_error = error_msg
            return {
                'success': False,
                'message': error_msg,
                'scoring_active': False
            }
    
    def stop_scoring(self) -> Dict:
        """
        停止 Module8 实时打分系统
        
        Returns:
            {
                'success': bool,
                'message': str,
                'scoring_active': bool
            }
        """
        try:
            logger.info("正在停止 Module8 实时打分系统...")
            
            response = requests.post(
                f"{self.module8_url}/api/signals/stop-scoring",
                timeout=self.timeout
            )
            
            if response.status_code == 200:
                data = response.json()
                self.is_connected = True

                status_value = data.get('status')
                message = data.get('message', '')

                if status_value == 'success' or data.get('success'):
                    logger.info("✓ Module8 实时打分已停止")
                    self.last_error = None
                    return {
                        'success': True,
                        'message': message or '实时打分已停止',
                        'scoring_active': False
                    }

                logger.warning(f"✗ 停止打分失败: {message or data}")
                self.last_error = message or data.get('error', '停止失败')
                return {
                    'success': False,
                    'message': message or data.get('error', '停止失败'),
                    'scoring_active': True
                }
            else:
                error_msg = f"API 返回错误: {response.status_code}"
                logger.error(error_msg)
                self.last_error = error_msg
                return {
                    'success': False,
                    'message': error_msg,
                    'scoring_active': True
                }
        
        except Exception as e:
            error_msg = f"停止打分异常: {str(e)}"
            logger.error(f"停止 Module8 打分异常: {e}")
            self.last_error = error_msg
            return {
                'success': False,
                'message': error_msg,
                'scoring_active': True
            }
    
    def get_scoring_status(self) -> Dict:
        """
        获取 Module8 打分系统状态
        
        Returns:
            {
                'success': bool,
                'scoring_active': bool,
                'message': str,
                'details': Dict  # 详细状态信息
            }
        """
        try:
            response = requests.get(
                f"{self.module8_url}/api/signals/scoring-status",
                timeout=self.timeout
            )
            
            if response.status_code == 200:
                data = response.json()
                self.is_connected = True

                status_value = data.get('status')
                scoring = data.get('scoring', {})
                message = scoring.get('message') or data.get('message', '')
                is_running = scoring.get('is_running', False)

                result = {
                    'success': status_value == 'success' or data.get('success', False),
                    'scoring_active': is_running,
                    'message': message,
                    'details': scoring
                }
                if result['success']:
                    self.last_error = None
                else:
                    self.last_error = message or '获取打分状态失败'
                return result
            else:
                logger.warning(f"获取打分状态失败: {response.status_code}")
                return {
                    'success': False,
                    'scoring_active': False,
                    'message': f'API 返回错误: {response.status_code}',
                    'details': {}
                }
        
        except Exception as e:
            logger.debug(f"获取打分状态异常: {e}")
            self.is_connected = False
            return {
                'success': False,
                'scoring_active': False,
                'message': f'获取状态失败: {str(e)}',
                'details': {}
            }
    
    def check_scoring_health(self) -> Dict:
        """
        健康检查：检查 Module8 连接和打分系统状态
        
        Returns:
            {
                'healthy': bool,
                'module8_connected': bool,
                'scoring_active': bool,
                'message': str
            }
        """
        try:
            # 检查连接
            connected = self.check_connection()
            
            if not connected:
                return {
                    'healthy': False,
                    'module8_connected': False,
                    'scoring_active': False,
                    'message': 'Module8 连接失败'
                }
            
            # 检查打分状态
            status = self.get_scoring_status()
            
            if not status.get('success'):
                return {
                    'healthy': False,
                    'module8_connected': True,
                    'scoring_active': False,
                    'message': '无法获取打分状态'
                }
            
            scoring_active = status.get('scoring_active', False)
            
            return {
                'healthy': connected and scoring_active,
                'module8_connected': connected,
                'scoring_active': scoring_active,
                'message': '健康' if (connected and scoring_active) else '打分系统未运行'
            }
        
        except Exception as e:
            logger.error(f"健康检查异常: {e}")
            return {
                'healthy': False,
                'module8_connected': False,
                'scoring_active': False,
                'message': f'健康检查失败: {str(e)}'
            }


if __name__ == '__main__':
    # 测试代码
    logging.basicConfig(level=logging.INFO)
    
    client = Module8SignalClient()
    
    print("1. 测试连接...")
    connected = client.check_connection()
    print(f"连接状态: {connected}\n")
    
    if connected:
        print("2. 获取实时信号...")
        result = client.get_realtime_signals(min_score=60, limit=5)
        print(f"成功: {result.get('success')}")
        print(f"信号数量: {result.get('count')}")
        print(f"交易时间: {result.get('is_trading_time')}\n")
        
        if result.get('signals'):
            print("前3个信号:")
            for sig in result.get('signals', [])[:3]:
                print(f"  - {sig['symbol']}: {sig['signal_type']} "
                      f"(得分: {sig['composite_score']:.2f}, "
                      f"置信度: {sig['confidence']:.2%})")
        
        print("\n3. 获取买入信号...")
        buy_signals = client.get_buy_signals(min_score=70, min_confidence=0.70)
        print(f"符合条件的买入信号: {len(buy_signals)} 个")
        
        print("\n4. 客户端状态:")
        status = client.get_status()
        for key, value in status.items():
            print(f"  {key}: {value}")
