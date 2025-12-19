# coding: utf-8
"""
券商交易客户端基类
定义所有券商客户端的统一接口
"""
import logging
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)


class BrokerClient(ABC):
    """券商交易客户端基类"""
    
    def __init__(self, config: Dict[str, Any]):
        """
        初始化券商客户端
        
        Args:
            config: 券商配置字典
        """
        self.config = config
        self.is_connected = False
        self.is_logged_in = False
        self.account_info = {}
        
        logger.info(f"Broker client initialized: {self.__class__.__name__}")
    
    @abstractmethod
    def connect(self) -> bool:
        """
        连接券商服务器
        
        Returns:
            True: 连接成功
            False: 连接失败
        """
        pass
    
    @abstractmethod
    def login(self, account_no: str, password: str) -> bool:
        """
        登录账户
        
        Args:
            account_no: 账户号
            password: 密码
        
        Returns:
            True: 登录成功
            False: 登录失败
        """
        pass
    
    @abstractmethod
    def query_balance(self) -> Optional[Dict[str, Any]]:
        """
        查询资金余额
        
        Returns:
            资金信息字典 {
                'available': 可用资金,
                'total_asset': 总资产,
                'market_value': 持仓市值,
                'frozen': 冻结资金
            }
        """
        pass
    
    @abstractmethod
    def query_positions(self) -> List[Dict[str, Any]]:
        """
        查询持仓
        
        Returns:
            持仓列表 [{
                'symbol': 证券代码,
                'quantity': 持仓数量,
                'available': 可用数量,
                'avg_cost': 成本价,
                'current_price': 最新价,
                'market_value': 市值,
                'profit_loss': 浮动盈亏
            }, ...]
        """
        pass
    
    @abstractmethod
    def place_order(self, symbol: str, side: str, price: float, quantity: int, 
                   order_type: str = 'LIMIT') -> Dict[str, Any]:
        """
        下单
        
        Args:
            symbol: 证券代码
            side: 买卖方向 ('BUY'/'SELL')
            price: 价格
            quantity: 数量
            order_type: 订单类型 ('LIMIT'/'MARKET')
        
        Returns:
            订单结果 {
                'order_id': 订单号,
                'broker_order_id': 券商订单号,
                'status': 订单状态,
                'message': 提示信息
            }
        """
        pass
    
    @abstractmethod
    def cancel_order(self, order_id: str) -> bool:
        """
        撤单
        
        Args:
            order_id: 订单号
        
        Returns:
            True: 撤单成功
            False: 撤单失败
        """
        pass
    
    @abstractmethod
    def query_orders(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        查询订单
        
        Args:
            status: 订单状态筛选 (None=全部, 'PENDING', 'FILLED', etc.)
        
        Returns:
            订单列表
        """
        pass
    
    @abstractmethod
    def query_order_status(self, order_id: str) -> Optional[Dict[str, Any]]:
        """
        查询单个订单状态
        
        Args:
            order_id: 订单号
        
        Returns:
            订单详情
        """
        pass
    
    def disconnect(self):
        """断开连接"""
        self.is_connected = False
        self.is_logged_in = False
        logger.info(f"{self.__class__.__name__} disconnected")
    
    def get_account_info(self) -> Dict[str, Any]:
        """获取账户信息"""
        return self.account_info
    
    def is_ready(self) -> bool:
        """判断是否就绪（已连接并登录）"""
        return self.is_connected and self.is_logged_in

