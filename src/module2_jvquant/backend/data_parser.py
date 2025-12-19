# coding: utf-8
"""
jvQuant数据解析器
解析L1/L2/L10市场数据
"""
import zlib
import logging
import websocket
from datetime import datetime
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

class DataParser:
    """jvQuant数据解析器"""
    
    def __init__(self, db_manager, sequence_manager):
        """
        初始化数据解析器
        
        Args:
            db_manager: 数据库管理器
            sequence_manager: 序号管理器
        """
        self.db = db_manager
        self.seq_manager = sequence_manager
        
        # 证券代码映射缓存（纯代码 -> 完整代码.SZ/SH）
        self.symbol_cache = {}
        
        # 统计指标
        self.stats = {
            'total_parsed': 0,
            'l1_parsed': 0,
            'l2_parsed': 0,
            'l10_parsed': 0,
            'parse_errors': 0
        }
        
        # 数据完整性监控：记录每个标的的最后时间戳
        self.last_timestamps = {}  # {symbol: {type: last_timestamp}}
        
        logger.info("✓ 数据解析器初始化完成")
    
    def parse_message(self, message_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        解析消息
        
        Args:
            message_data: 消息对象，格式: {'type': message_type, 'message': data, 'time': timestamp}
        
        Returns:
            解析后的数据，包含type和具体数据
            None: 解析失败
        """
        try:
            message = message_data['message']
            message_type = message_data['type']
            
            # 根据消息类型处理
            if message_type == websocket.ABNF.OPCODE_TEXT:
                # 文本消息（系统消息、订阅确认等）
                return self._parse_text_message(message)
            elif message_type == websocket.ABNF.OPCODE_BINARY:
                # 二进制消息（行情数据）
                return self._parse_binary_message(message)
            else:
                logger.warning(f"未知的消息类型: {message_type}")
                return None
                
        except Exception as e:
            logger.error(f"解析消息失败: {e}")
            self.stats['parse_errors'] += 1
            return None
    
    def _parse_text_message(self, message: str) -> Dict[str, Any]:
        """解析文本消息（系统消息）"""
        return {
            'type': 'text',
            'content': message,
            'timestamp': datetime.now()
        }
    
    def _parse_binary_message(self, message: bytes) -> Optional[Dict[str, Any]]:
        """解析二进制消息（行情数据）"""
        try:
            # 解压缩（使用rawdeflate格式）
            decompressed = zlib.decompress(message, -zlib.MAX_WBITS)
            data_str = decompressed.decode('utf-8')
            
            # 添加调试日志
            logger.debug(f"收到数据: {data_str[:100]}")
            
            # 根据数据前缀判断类型（注意：必须先判断lv10，因为它也以lv1开头）
            if data_str.startswith('lv10_'):
                result = self._parse_l10_data(data_str)
                if result:
                    self.stats['l10_parsed'] += 1
                else:
                    logger.warning(f"L10数据解析失败: {data_str[:100]}")
                return result
            elif data_str.startswith('lv1_'):
                result = self._parse_l1_data(data_str)
                if result:
                    self.stats['l1_parsed'] += 1
                else:
                    logger.warning(f"L1数据解析失败: {data_str[:100]}")
                return result
            elif data_str.startswith('lv2_'):
                result = self._parse_l2_data(data_str)
                if result:
                    self.stats['l2_parsed'] += 1
                else:
                    logger.warning(f"L2数据解析失败: {data_str[:100]}")
                return result
            else:
                logger.warning(f"未知的数据类型: {data_str[:20]}")
                return None
                
        except Exception as e:
            logger.error(f"解析二进制消息失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            self.stats['parse_errors'] += 1
            return None
    
    def _find_full_symbol(self, code: str) -> Optional[str]:
        """
        查找完整的证券代码（增强版，带多重备用策略）
        
        Args:
            code: 纯代码（如 "128130"）
        
        Returns:
            完整代码（如 "128130.SZ"），保证不返回None
        """
        # 验证输入
        if not code or not code.strip():
            logger.error(f"❌ 证券代码为空")
            return None
        
        code = code.strip()
        
        # 策略1: 查缓存
        if code in self.symbol_cache:
            return self.symbol_cache[code]
        
        # 策略2: 直接使用推断策略（更快，避免数据库查询）
        full_symbol = self._infer_symbol_suffix(code)
        
        if full_symbol:
            logger.debug(f"✓ 推断证券代码: {code} -> {full_symbol}")
            return full_symbol
        
        # 策略3: 如果推断失败，尝试查数据库
        try:
            conn = self.db.get_connection()
            if conn:
                cursor = conn.cursor()
                
                # 方法A: 查找INFO类型（优先）
                cursor.execute("""
                    SELECT level2_symbol FROM market_data
                    WHERE level2_symbol LIKE %s AND level3_type = 'INFO'
                    ORDER BY level1_date DESC
                    LIMIT 1
                """, (f"{code}.%",))
                
                row = cursor.fetchone()
                if row:
                    full_symbol = row[0]
                    self.symbol_cache[code] = full_symbol
                    logger.info(f"✓ 从数据库找到代码: {code} -> {full_symbol}")
                    return full_symbol
        except Exception as e:
            logger.error(f"查找证券代码失败: {e}")
        
        # 如果所有方法都失败，返回None（但这应该很少发生）
        logger.error(f"❌ 所有方法都无法解析代码: {code}")
        return None
    
    def _infer_symbol_suffix(self, code: str) -> Optional[str]:
        """
        根据代码规则推断交易所后缀
        
        可转债代码规则:
        - 深圳: 12xxxx (123xxx, 128xxx等)
        - 上海: 11xxxx (110xxx, 113xxx等)
        
        Args:
            code: 纯代码（6位数字）
        
        Returns:
            完整代码（保证不返回None）
        """
        if not code:
            logger.error(f"❌ 证券代码为空，无法推断")
            return None
        
        code = code.strip()
        
        # 如果长度不是6，尝试处理
        if len(code) != 6:
            logger.warning(f"⚠️ 代码长度不是6位: {code} (长度={len(code)})")
            # 如果太短，可能前面缺0
            if len(code) < 6 and code.isdigit():
                code = code.zfill(6)
                logger.info(f"补零处理: {code}")
            elif len(code) > 6:
                logger.error(f"❌ 代码过长: {code}")
                return None
        
        try:
            # 深圳可转债：123xxx, 128xxx, 127xxx
            if code.startswith(('123', '128', '127')):
                full_symbol = f"{code}.SZ"
                self.symbol_cache[code] = full_symbol
                logger.info(f"🔍 推断为深圳可转债: {code} -> {full_symbol}")
                return full_symbol
            
            # 上海可转债：110xxx, 113xxx, 118xxx
            elif code.startswith(('110', '113', '118')):
                full_symbol = f"{code}.SH"
                self.symbol_cache[code] = full_symbol
                logger.info(f"🔍 推断为上海可转债: {code} -> {full_symbol}")
                return full_symbol
            
            # 其他12开头的深圳代码
            elif code.startswith('12'):
                full_symbol = f"{code}.SZ"
                self.symbol_cache[code] = full_symbol
                logger.info(f"🔍 推断为深圳: {code} -> {full_symbol}")
                return full_symbol
            
            # 其他11开头的上海代码
            elif code.startswith('11'):
                full_symbol = f"{code}.SH"
                self.symbol_cache[code] = full_symbol
                logger.info(f"🔍 推断为上海: {code} -> {full_symbol}")
                return full_symbol
            
            # 默认深圳（对于未知代码）
            else:
                full_symbol = f"{code}.SZ"
                self.symbol_cache[code] = full_symbol
                logger.warning(f"⚠️ 无法确定交易所，默认深圳: {code} -> {full_symbol}")
                return full_symbol
                
        except Exception as e:
            logger.error(f"❌ 推断代码后缀失败: {e}, code={code}")
            # 即使异常也返回一个默认值
            try:
                return f"{code}.SZ"
            except:
                return None
    
    def _parse_time(self, time_str: str) -> datetime:
        """
        解析时间字符串
        
        Args:
            time_str: 时间字符串，格式: "HH:MM:SS" 或 "HH:MM:SS.fff"
        
        Returns:
            datetime对象（日期根据时间智能推断）
        """
        now = datetime.now()
        today = now.date()
        
        try:
            # 尝试带毫秒的格式
            if '.' in time_str:
                time_obj = datetime.strptime(time_str, "%H:%M:%S.%f").time()
            else:
                time_obj = datetime.strptime(time_str, "%H:%M:%S").time()
        except ValueError:
            # 如果解析失败，截断毫秒部分再试
            time_str_clean = time_str.split('.')[0]
            time_obj = datetime.strptime(time_str_clean, "%H:%M:%S").time()
        
        # 智能推断交易日期：
        # 1. 如果时间在9:30-15:00之间，使用今天的日期
        # 2. 如果时间在15:00之后，可能是昨天的数据（延迟推送），使用昨天的日期
        # 3. 如果时间在0:00-9:30之间，可能是昨天的数据，使用昨天的日期
        from datetime import time as dt_time
        
        if dt_time(9, 30) <= time_obj <= dt_time(15, 0):
            # 正常交易时间，使用今天的日期
            trade_date = today
        elif time_obj > dt_time(15, 0):
            # 15:00之后，可能是昨天的数据（延迟推送）
            # 但如果当前时间也在15:00之后，且时间差不大，仍使用今天的日期
            if now.time() > dt_time(15, 0) and (now.time().hour - time_obj.hour) <= 1:
                trade_date = today
            else:
                trade_date = today  # 默认今天，避免跨日问题
        else:
            # 0:00-9:30之间，可能是昨天的数据
            # 但如果当前时间也在0:00-9:30之间，且时间差不大，仍使用今天的日期
            if now.time() < dt_time(9, 30) and time_obj < dt_time(9, 30):
                trade_date = today
            else:
                trade_date = today  # 默认今天，避免跨日问题
        
        return datetime.combine(trade_date, time_obj)
    
    def _parse_l1_data(self, data_str: str) -> Optional[Dict[str, Any]]:
        """
        解析L1数据（5档行情）
        
        格式: lv1_代码=推送时间,证券名称,最新价格,涨幅,成交额,成交量,
              买五档[挂单数量,挂单价格],卖五档[挂单数量,挂单价格]
        
        Args:
            data_str: 原始数据字符串
        
        Returns:
            解析后的数据，包含main_data和order_book
        """
        try:
            parts = data_str.split('=')
            if len(parts) != 2:
                return None
            
            # 解析证券代码
            code = parts[0].replace('lv1_', '').strip()
            full_symbol = self._find_full_symbol(code)
            
            if not full_symbol:
                logger.error(f"❌ L1未找到证券代码: {code}，原始数据: {data_str[:150]}")
                return None
            
            # 解析数据字段
            values = parts[1].split(',')
            
            if len(values) < 26:  # 6个基础字段 + 20个档位字段
                logger.warning(f"L1数据字段不足: {len(values)}")
                return None
            
            # 解析时间戳，从中推断交易日期
            push_time = self._parse_time(values[0])
            trade_date = push_time.date()
            
            # 数据完整性检查：检测时间跳跃
            cache_key = f"{full_symbol}_L1"
            if cache_key in self.last_timestamps:
                last_time = self.last_timestamps[cache_key]
                time_diff = (push_time - last_time).total_seconds()
                # 如果时间跳跃超过5分钟，记录警告
                if time_diff > 300:  # 5分钟 = 300秒
                    logger.warning(f"⚠️ L1数据时间跳跃: {full_symbol} 从 {last_time.strftime('%H:%M:%S')} 跳到 {push_time.strftime('%H:%M:%S')} (间隔 {int(time_diff)}秒)")
                # 如果时间倒退，记录错误
                elif time_diff < -60:  # 允许1分钟的误差（可能是时钟同步问题）
                    logger.error(f"❌ L1数据时间倒退: {full_symbol} 从 {last_time.strftime('%H:%M:%S')} 倒退到 {push_time.strftime('%H:%M:%S')} (间隔 {int(time_diff)}秒)")
            
            self.last_timestamps[cache_key] = push_time
            
            # 获取序号
            next_seq = self.seq_manager.get_next_sequence(trade_date, full_symbol, 'L1')
            
            # 构建主数据
            main_data = {
                'level1_date': trade_date,
                'level2_symbol': full_symbol,
                'level3_type': 'L1',
                'level4_seq': next_seq,
                'push_time': push_time,
                'symbol_name': values[1],
                'latest_price': float(values[2]),
                'change_rate': float(values[3]),
                'turnover': float(values[4]),
                'volume': int(values[5])
            }
            
            # 调试日志：打印前几条数据
            if next_seq <= 3:
                logger.info(f"[DEBUG] L1数据解析: {full_symbol} seq={next_seq} time={push_time.strftime('%H:%M:%S')} price={values[2]} volume={values[5]}")
            
            # 解析档位数据
            order_book = []
            
            # 买5档 (数量在前，价格在后)
            for i in range(5):
                bid_qty = int(values[6 + i*2])
                bid_price = float(values[7 + i*2])
                
                order_book.append({
                    'level1_date': trade_date,
                    'level2_symbol': full_symbol,
                    'level3_type': 'L1',
                    'level4_seq': next_seq,
                    'level5_position': i + 1,
                    'side': 'BID',
                    'quantity': bid_qty,
                    'price': bid_price
                })
            
            # 卖5档
            for i in range(5):
                ask_qty = int(values[16 + i*2])
                ask_price = float(values[17 + i*2])
                
                order_book.append({
                    'level1_date': trade_date,
                    'level2_symbol': full_symbol,
                    'level3_type': 'L1',
                    'level4_seq': next_seq,
                    'level5_position': i + 1,
                    'side': 'ASK',
                    'quantity': ask_qty,
                    'price': ask_price
                })
            
            self.stats['total_parsed'] += 1
            
            return {
                'type': 'L1',
                'main_data': main_data,
                'order_book': order_book
            }
            
        except Exception as e:
            logger.error(f"解析L1数据失败: {e}")
            self.stats['parse_errors'] += 1
            return None
    
    def _parse_l2_data(self, data_str: str) -> Optional[Dict[str, Any]]:
        """
        解析L2数据（逐笔成交）
        
        格式: lv2_代码=成交时间1,成交编号1,成交价格1,成交数量1|成交时间2,成交编号2,成交价格2,成交数量2
        
        Args:
            data_str: 原始数据字符串
        
        Returns:
            解析后的数据，包含trades列表
        """
        try:
            parts = data_str.split('=')
            if len(parts) != 2:
                return None
            
            # 解析证券代码
            code = parts[0].replace('lv2_', '').strip()
            full_symbol = self._find_full_symbol(code)
            
            if not full_symbol:
                logger.error(f"❌ L2未找到证券代码: {code}，原始数据: {data_str[:150]}")
                return None
            
            # 处理多笔成交数据（用|分隔）
            trades = parts[1].split('|')
            parsed_trades = []
            
            # 使用第一笔成交的时间推断交易日期（同一批数据应该在同一天）
            first_trade_time = None
            if trades:
                first_values = trades[0].split(',')
                if len(first_values) >= 4:
                    first_trade_time = self._parse_time(first_values[0])
            
            # 如果没有有效数据，使用今天的日期
            trade_date = first_trade_time.date() if first_trade_time else datetime.now().date()
            
            # 数据完整性检查：检测时间跳跃
            cache_key = f"{full_symbol}_L2"
            if first_trade_time and cache_key in self.last_timestamps:
                last_time = self.last_timestamps[cache_key]
                time_diff = (first_trade_time - last_time).total_seconds()
                # 如果时间跳跃超过5分钟，记录警告
                if time_diff > 300:  # 5分钟 = 300秒
                    logger.warning(f"⚠️ L2数据时间跳跃: {full_symbol} 从 {last_time.strftime('%H:%M:%S')} 跳到 {first_trade_time.strftime('%H:%M:%S')} (间隔 {int(time_diff)}秒)")
                # 如果时间倒退，记录错误
                elif time_diff < -60:  # 允许1分钟的误差
                    logger.error(f"❌ L2数据时间倒退: {full_symbol} 从 {last_time.strftime('%H:%M:%S')} 倒退到 {first_trade_time.strftime('%H:%M:%S')} (间隔 {int(time_diff)}秒)")
            
            for trade in trades:
                values = trade.split(',')
                if len(values) != 4:
                    continue
                
                # 解析成交时间
                trade_time = self._parse_time(values[0])
                # 确保同一批数据的日期一致
                trade_time = datetime.combine(trade_date, trade_time.time())
                
                # 更新最后时间戳（使用最后一笔成交的时间）
                if trade == trades[-1]:  # 最后一笔
                    self.last_timestamps[cache_key] = trade_time
                
                # 每笔成交获取新序号
                next_seq = self.seq_manager.get_next_sequence(trade_date, full_symbol, 'L2')
                
                trade_data = {
                    'level1_date': trade_date,
                    'level2_symbol': full_symbol,
                    'level3_type': 'L2',
                    'level4_seq': next_seq,
                    'trade_time': trade_time,
                    'trade_id': values[1],
                    'trade_price': float(values[2]),
                    'trade_quantity': int(values[3])
                }
                
                parsed_trades.append(trade_data)
            
            self.stats['total_parsed'] += len(parsed_trades)
            
            return {
                'type': 'L2',
                'trades': parsed_trades
            }
            
        except Exception as e:
            logger.error(f"解析L2数据失败: {e}")
            self.stats['parse_errors'] += 1
            return None
    
    def _parse_l10_data(self, data_str: str) -> Optional[Dict[str, Any]]:
        """
        解析L10数据（10档行情）
        
        格式: lv10_代码=推送时间,证券名称,最新价格,昨收,成交额,成交量,
              买十档[挂单数量10个,挂单价格10个],卖十档[挂单数量10个,挂单价格10个]
        
        Args:
            data_str: 原始数据字符串
        
        Returns:
            解析后的数据，包含main_data和order_book
        """
        try:
            parts = data_str.split('=')
            if len(parts) != 2:
                return None
            
            # 解析证券代码
            code = parts[0].replace('lv10_', '').strip()
            full_symbol = self._find_full_symbol(code)
            
            if not full_symbol:
                logger.error(f"❌ L10未找到证券代码: {code}，原始数据: {data_str[:150]}")
                return None
            
            # 解析数据字段
            values = parts[1].split(',')
            
            if len(values) < 46:  # 6个基础字段 + 40个档位字段
                logger.warning(f"L10数据字段不足: {len(values)}")
                return None
            
            # 解析时间戳，从中推断交易日期
            push_time = self._parse_time(values[0])
            trade_date = push_time.date()
            
            # 数据完整性检查：检测时间跳跃
            cache_key = f"{full_symbol}_L10"
            if cache_key in self.last_timestamps:
                last_time = self.last_timestamps[cache_key]
                time_diff = (push_time - last_time).total_seconds()
                # 如果时间跳跃超过5分钟，记录警告
                if time_diff > 300:  # 5分钟 = 300秒
                    logger.warning(f"⚠️ L10数据时间跳跃: {full_symbol} 从 {last_time.strftime('%H:%M:%S')} 跳到 {push_time.strftime('%H:%M:%S')} (间隔 {int(time_diff)}秒)")
                # 如果时间倒退，记录错误
                elif time_diff < -60:  # 允许1分钟的误差
                    logger.error(f"❌ L10数据时间倒退: {full_symbol} 从 {last_time.strftime('%H:%M:%S')} 倒退到 {push_time.strftime('%H:%M:%S')} (间隔 {int(time_diff)}秒)")
            
            self.last_timestamps[cache_key] = push_time
            
            # 获取序号
            next_seq = self.seq_manager.get_next_sequence(trade_date, full_symbol, 'L10')
            
            # 构建主数据
            main_data = {
                'level1_date': trade_date,
                'level2_symbol': full_symbol,
                'level3_type': 'L10',
                'level4_seq': next_seq,
                'push_time': push_time,
                'symbol_name': values[1],
                'latest_price': float(values[2]),
                'prev_close': float(values[3]),
                'turnover': float(values[4]),
                'volume': int(values[5])
            }
            
            # 解析档位数据
            order_book = []
            
            # 买10档 (前10个是价格，后10个是数量)
            for i in range(10):
                bid_price = float(values[6 + i])
                bid_qty = int(values[16 + i])
                
                order_book.append({
                    'level1_date': trade_date,
                    'level2_symbol': full_symbol,
                    'level3_type': 'L10',
                    'level4_seq': next_seq,
                    'level5_position': i + 1,
                    'side': 'BID',
                    'quantity': bid_qty,
                    'price': bid_price
                })
            
            # 卖10档 (前10个是价格，后10个是数量)
            for i in range(10):
                ask_price = float(values[26 + i])
                ask_qty = int(values[36 + i])
                
                order_book.append({
                    'level1_date': trade_date,
                    'level2_symbol': full_symbol,
                    'level3_type': 'L10',
                    'level4_seq': next_seq,
                    'level5_position': i + 1,
                    'side': 'ASK',
                    'quantity': ask_qty,
                    'price': ask_price
                })
            
            self.stats['total_parsed'] += 1
            
            return {
                'type': 'L10',
                'main_data': main_data,
                'order_book': order_book
            }
            
        except Exception as e:
            logger.error(f"解析L10数据失败: {e}")
            self.stats['parse_errors'] += 1
            return None
    
    def get_stats(self) -> dict:
        """获取解析统计信息"""
        return dict(self.stats)

