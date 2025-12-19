# coding: utf-8
"""
东方财富交易客户端
基于jvQuant券商交易接口实现
参考: https://jvquant.com/wiki/券商交易接口/交易接入.html
"""
import logging
import requests
import hashlib
import time
import json
from typing import Dict, Any, List, Optional
from .broker_client import BrokerClient

logger = logging.getLogger(__name__)


class DongCaiClient(BrokerClient):
    """东方财富交易客户端"""
    
    def __init__(self, config: Dict[str, Any]):
        """
        初始化东财客户端
        
        Args:
            config: 配置字典 {
                'counter_address': 柜台地址,
                'api_key': API密钥,
                'api_secret': API密钥（用于签名）
            }
        """
        super().__init__(config)
        
        self.counter_address = config.get('counter_address', '')
        self.api_key = config.get('api_key', '')
        self.api_secret = config.get('api_secret', '')
        self.session = requests.Session()
        self.session_id = None
        
        # 设置请求头
        self.session.headers.update({
            'Content-Type': 'application/json',
            'X-API-Key': self.api_key
        })
        
        logger.info(f"DongCaiClient initialized, counter={self.counter_address}")
    
    def connect(self) -> bool:
        """连接柜台服务器"""
        try:
            logger.info("Connecting to DongCai counter...")
            
            # 测试连接
            response = self.session.get(
                f"{self.counter_address}/api/ping",
                timeout=10
            )
            
            if response.status_code == 200:
                self.is_connected = True
                logger.info("Connected to DongCai counter successfully")
                return True
            else:
                logger.error(f"Connection failed: HTTP {response.status_code}")
                return False
                
        except Exception as e:
            logger.error(f"Failed to connect: {e}")
            return False
    
    def login(self, account_no: str, password: str) -> bool:
        """
        登录账户
        
        Args:
            account_no: 资金账号
            password: 交易密码
        
        Returns:
            True: 登录成功
            False: 登录失败
        """
        try:
            logger.info(f"Logging in account: {account_no}")
            
            # 构建登录请求
            login_data = {
                'account_no': account_no,
                'password': self._encrypt_password(password),
                'timestamp': int(time.time() * 1000)
            }
            
            # 添加签名
            login_data['sign'] = self._generate_sign(login_data)
            
            # 发送登录请求
            response = self.session.post(
                f"{self.counter_address}/api/login",
                json=login_data,
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                if result.get('code') == 0:
                    self.session_id = result.get('data', {}).get('session_id')
                    self.is_logged_in = True
                    self.account_info = {
                        'account_no': account_no,
                        'session_id': self.session_id
                    }
                    logger.info("Login successful")
                    return True
                else:
                    logger.error(f"Login failed: {result.get('message')}")
                    return False
            else:
                logger.error(f"Login request failed: HTTP {response.status_code}")
                return False
                
        except Exception as e:
            logger.error(f"Login error: {e}")
            return False
    
    def query_balance(self) -> Optional[Dict[str, Any]]:
        """查询资金余额"""
        if not self.is_ready():
            logger.error("Not ready: must connect and login first")
            return None
        
        try:
            params = {
                'session_id': self.session_id,
                'timestamp': int(time.time() * 1000)
            }
            params['sign'] = self._generate_sign(params)
            
            response = self.session.get(
                f"{self.counter_address}/api/balance",
                params=params,
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                if result.get('code') == 0:
                    data = result.get('data', {})
                    return {
                        'available': float(data.get('available', 0)),
                        'total_asset': float(data.get('total_asset', 0)),
                        'market_value': float(data.get('market_value', 0)),
                        'frozen': float(data.get('frozen', 0))
                    }
            
            logger.error(f"Query balance failed: {response.text}")
            return None
            
        except Exception as e:
            logger.error(f"Query balance error: {e}")
            return None
    
    def query_positions(self) -> List[Dict[str, Any]]:
        """查询持仓"""
        if not self.is_ready():
            logger.error("Not ready: must connect and login first")
            return []
        
        try:
            params = {
                'session_id': self.session_id,
                'timestamp': int(time.time() * 1000)
            }
            params['sign'] = self._generate_sign(params)
            
            response = self.session.get(
                f"{self.counter_address}/api/positions",
                params=params,
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                if result.get('code') == 0:
                    return result.get('data', [])
            
            logger.error(f"Query positions failed: {response.text}")
            return []
            
        except Exception as e:
            logger.error(f"Query positions error: {e}")
            return []
    
    def place_order(self, symbol: str, side: str, price: float, quantity: int,
                   order_type: str = 'LIMIT') -> Dict[str, Any]:
        """下单"""
        if not self.is_ready():
            return {
                'success': False,
                'message': 'Not ready: must connect and login first'
            }
        
        try:
            logger.info(f"Placing order: {side} {symbol} {quantity}@{price}")
            
            order_data = {
                'session_id': self.session_id,
                'symbol': symbol,
                'side': side.upper(),
                'price': price,
                'quantity': quantity,
                'order_type': order_type.upper(),
                'timestamp': int(time.time() * 1000)
            }
            
            # 添加签名
            order_data['sign'] = self._generate_sign(order_data)
            
            response = self.session.post(
                f"{self.counter_address}/api/order/place",
                json=order_data,
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                if result.get('code') == 0:
                    data = result.get('data', {})
                    return {
                        'success': True,
                        'order_id': data.get('order_id'),
                        'broker_order_id': data.get('broker_order_id'),
                        'status': data.get('status', 'SUBMITTED'),
                        'message': '下单成功'
                    }
                else:
                    return {
                        'success': False,
                        'message': result.get('message', '下单失败')
                    }
            else:
                return {
                    'success': False,
                    'message': f'HTTP error: {response.status_code}'
                }
                
        except Exception as e:
            logger.error(f"Place order error: {e}")
            return {
                'success': False,
                'message': str(e)
            }
    
    def cancel_order(self, order_id: str) -> bool:
        """撤单"""
        if not self.is_ready():
            logger.error("Not ready")
            return False
        
        try:
            cancel_data = {
                'session_id': self.session_id,
                'order_id': order_id,
                'timestamp': int(time.time() * 1000)
            }
            cancel_data['sign'] = self._generate_sign(cancel_data)
            
            response = self.session.post(
                f"{self.counter_address}/api/order/cancel",
                json=cancel_data,
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                return result.get('code') == 0
            
            return False
            
        except Exception as e:
            logger.error(f"Cancel order error: {e}")
            return False
    
    def query_orders(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        """查询订单"""
        if not self.is_ready():
            return []
        
        try:
            params = {
                'session_id': self.session_id,
                'timestamp': int(time.time() * 1000)
            }
            
            if status:
                params['status'] = status
            
            params['sign'] = self._generate_sign(params)
            
            response = self.session.get(
                f"{self.counter_address}/api/orders",
                params=params,
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                if result.get('code') == 0:
                    return result.get('data', [])
            
            return []
            
        except Exception as e:
            logger.error(f"Query orders error: {e}")
            return []
    
    def query_order_status(self, order_id: str) -> Optional[Dict[str, Any]]:
        """查询单个订单状态"""
        if not self.is_ready():
            return None
        
        try:
            params = {
                'session_id': self.session_id,
                'order_id': order_id,
                'timestamp': int(time.time() * 1000)
            }
            params['sign'] = self._generate_sign(params)
            
            response = self.session.get(
                f"{self.counter_address}/api/order/status",
                params=params,
                timeout=10
            )
            
            if response.status_code == 200:
                result = response.json()
                if result.get('code') == 0:
                    return result.get('data')
            
            return None
            
        except Exception as e:
            logger.error(f"Query order status error: {e}")
            return None
    
    def _encrypt_password(self, password: str) -> str:
        """加密密码"""
        # 使用MD5加密（实际应使用更安全的加密方式）
        return hashlib.md5(password.encode()).hexdigest()
    
    def _generate_sign(self, data: Dict[str, Any]) -> str:
        """
        生成签名
        
        Args:
            data: 请求数据
        
        Returns:
            签名字符串
        """
        # 按照jvQuant文档的签名算法
        # 1. 将参数按key排序
        sorted_keys = sorted([k for k in data.keys() if k != 'sign'])
        
        # 2. 拼接参数字符串
        param_str = '&'.join([f"{k}={data[k]}" for k in sorted_keys])
        
        # 3. 加上secret
        sign_str = param_str + '&secret=' + self.api_secret
        
        # 4. MD5签名
        sign = hashlib.md5(sign_str.encode()).hexdigest().upper()
        
        return sign

