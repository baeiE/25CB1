# coding: utf-8
"""
账户管理器
管理多个交易账户，处理账户连接、持仓同步等
"""
import logging
from typing import Dict, Any, List, Optional
from .dongcai_client import DongCaiClient

logger = logging.getLogger(__name__)


class AccountManager:
    """交易账户管理器"""
    
    def __init__(self, db_manager):
        """
        初始化账户管理器
        
        Args:
            db_manager: 数据库管理器
        """
        self.db = db_manager
        self.active_clients = {}  # account_id -> BrokerClient
        
        logger.info("AccountManager initialized")
    
    def add_account(self, broker: str, account_no: str, account_name: str,
                   counter_address: str, api_key: str, api_secret: str) -> Optional[int]:
        """
        添加交易账户
        
        Args:
            broker: 券商名称
            account_no: 账户号
            account_name: 账户名称
            counter_address: 柜台地址
            api_key: API密钥
            api_secret: API密钥
        
        Returns:
            account_id: 账户ID，失败返回None
        """
        try:
            conn = self.db.conn
            cursor = conn.cursor()
            
            cursor.execute("""
                INSERT INTO trading_accounts (
                    broker, account_no, account_name, counter_address, api_key, api_secret, status
                ) VALUES (%s, %s, %s, %s, %s, %s, 'active')
                RETURNING account_id
            """, (broker, account_no, account_name, counter_address, api_key, api_secret))
            
            account_id = cursor.fetchone()[0]
            conn.commit()
            
            logger.info(f"Account added: {account_no} (ID={account_id})")
            return account_id
            
        except Exception as e:
            logger.error(f"Failed to add account: {e}")
            if conn:
                conn.rollback()
            return None
    
    def connect_account(self, account_id: int) -> bool:
        """
        连接账户
        
        Args:
            account_id: 账户ID
        
        Returns:
            True: 连接成功
            False: 连接失败
        """
        try:
            # 从数据库获取账户信息
            account = self._get_account_from_db(account_id)
            if not account:
                logger.error(f"Account not found: {account_id}")
                return False
            
            # 根据券商类型创建客户端
            if account['broker'] == '东方财富':
                client = DongCaiClient({
                    'counter_address': account['counter_address'],
                    'api_key': account['api_key'],
                    'api_secret': account['api_secret']
                })
                
                # 连接
                if client.connect():
                    self.active_clients[account_id] = client
                    logger.info(f"Account {account_id} connected")
                    return True
                else:
                    logger.error(f"Failed to connect account {account_id}")
                    return False
            else:
                logger.error(f"Unsupported broker: {account['broker']}")
                return False
                
        except Exception as e:
            logger.error(f"Connect account error: {e}")
            return False
    
    def login_account(self, account_id: int, password: str) -> bool:
        """
        登录账户
        
        Args:
            account_id: 账户ID
            password: 交易密码
        
        Returns:
            True: 登录成功
            False: 登录失败
        """
        client = self.active_clients.get(account_id)
        if not client:
            logger.error(f"Account {account_id} not connected")
            return False
        
        account = self._get_account_from_db(account_id)
        if not account:
            return False
        
        return client.login(account['account_no'], password)
    
    def sync_positions(self, account_id: int) -> bool:
        """
        同步持仓到数据库
        
        Args:
            account_id: 账户ID
        
        Returns:
            True: 同步成功
            False: 同步失败
        """
        client = self.active_clients.get(account_id)
        if not client or not client.is_ready():
            logger.error(f"Account {account_id} not ready")
            return False
        
        try:
            # 查询持仓
            positions = client.query_positions()
            
            # 同步到数据库
            conn = self.db.conn
            cursor = conn.cursor()
            
            # 先清空旧持仓
            cursor.execute("DELETE FROM live_positions WHERE account_id = %s", (account_id,))
            
            # 插入新持仓
            for pos in positions:
                cursor.execute("""
                    INSERT INTO live_positions (
                        account_id, symbol, quantity, available_quantity,
                        avg_cost, current_price, market_value, profit_loss
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    account_id,
                    pos.get('symbol'),
                    pos.get('quantity', 0),
                    pos.get('available', 0),
                    pos.get('avg_cost', 0),
                    pos.get('current_price', 0),
                    pos.get('market_value', 0),
                    pos.get('profit_loss', 0)
                ))
            
            conn.commit()
            logger.info(f"Synced {len(positions)} positions for account {account_id}")
            return True
            
        except Exception as e:
            logger.error(f"Sync positions error: {e}")
            if self.db.conn:
                self.db.conn.rollback()
            return False
    
    def place_order(self, account_id: int, symbol: str, side: str, 
                   price: float, quantity: int) -> Dict[str, Any]:
        """
        下单
        
        Args:
            account_id: 账户ID
            symbol: 证券代码
            side: 买卖方向
            price: 价格
            quantity: 数量
        
        Returns:
            订单结果
        """
        client = self.active_clients.get(account_id)
        if not client or not client.is_ready():
            return {
                'success': False,
                'message': f'Account {account_id} not ready'
            }
        
        # 调用券商接口下单
        result = client.place_order(symbol, side, price, quantity)
        
        # 如果成功，记录到数据库
        if result.get('success'):
            self._save_order_to_db(account_id, symbol, side, price, quantity, result)
        
        return result
    
    def _save_order_to_db(self, account_id: int, symbol: str, side: str,
                         price: float, quantity: int, result: Dict[str, Any]):
        """保存订单到数据库"""
        try:
            conn = self.db.conn
            cursor = conn.cursor()
            
            cursor.execute("""
                INSERT INTO live_orders (
                    order_id, account_id, symbol, side, order_type,
                    price, quantity, status, broker_order_id, submit_time
                ) VALUES (%s, %s, %s, %s, 'LIMIT', %s, %s, %s, %s, CURRENT_TIMESTAMP)
            """, (
                result.get('order_id'),
                account_id,
                symbol,
                side,
                price,
                quantity,
                result.get('status', 'SUBMITTED'),
                result.get('broker_order_id')
            ))
            
            conn.commit()
            logger.info(f"Order saved to database: {result.get('order_id')}")
            
        except Exception as e:
            logger.error(f"Failed to save order: {e}")
            if self.db.conn:
                self.db.conn.rollback()
    
    def get_positions(self, account_id: int) -> List[Dict[str, Any]]:
        """从数据库获取持仓"""
        try:
            cursor = self.db.conn.cursor()
            cursor.execute("""
                SELECT symbol, quantity, available_quantity, avg_cost,
                       current_price, market_value, profit_loss, update_time
                FROM live_positions
                WHERE account_id = %s
                ORDER BY symbol
            """, (account_id,))
            
            columns = [desc[0] for desc in cursor.description]
            positions = []
            
            for row in cursor.fetchall():
                positions.append(dict(zip(columns, row)))
            
            return positions
            
        except Exception as e:
            logger.error(f"Failed to get positions: {e}")
            return []
    
    def _get_account_from_db(self, account_id: int) -> Optional[Dict[str, Any]]:
        """从数据库获取账户信息"""
        try:
            cursor = self.db.conn.cursor()
            cursor.execute("""
                SELECT account_id, broker, account_no, account_name,
                       counter_address, api_key, api_secret, status
                FROM trading_accounts
                WHERE account_id = %s
            """, (account_id,))
            
            row = cursor.fetchone()
            if row:
                columns = [desc[0] for desc in cursor.description]
                return dict(zip(columns, row))
            
            return None
            
        except Exception as e:
            logger.error(f"Failed to get account: {e}")
            return None
    
    def disconnect_account(self, account_id: int):
        """断开账户连接"""
        client = self.active_clients.get(account_id)
        if client:
            client.disconnect()
            del self.active_clients[account_id]
            logger.info(f"Account {account_id} disconnected")
    
    def get_all_active_accounts(self) -> List[int]:
        """获取所有活跃账户ID"""
        return list(self.active_clients.keys())

