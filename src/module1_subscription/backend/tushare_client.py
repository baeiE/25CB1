"""
Tushare客户端
获取可转债日行情数据
"""

import tushare as ts
import pandas as pd
import logging
from typing import Optional
from datetime import datetime, date


class TushareClient:
    """Tushare API客户端"""
    
    def __init__(self, token: str):
        self.token = token
        ts.set_token(token)
        self.pro = ts.pro_api()
        self.logger = logging.getLogger(__name__)
        self._last_cache_date = None
        self._calendar_cache = []
        
    def get_convertible_bonds(self, trade_date: Optional[str] = None) -> pd.DataFrame:
        """
        获取可转债日行情数据
        
        Args:
            trade_date: 交易日期 YYYYMMDD，默认最新交易日
            
        Returns:
            DataFrame with columns: ts_code, name, close, pct_chg, vol/volume, amount/turnover
        """
        try:
            if trade_date is None:
                trade_date = datetime.now().strftime('%Y%m%d')
            
            self.logger.info(f"正在获取可转债数据: {trade_date}")
            df = self.pro.cb_daily(trade_date=trade_date)
            
            if df.empty:
                self.logger.warning(f"未获取到数据: {trade_date}")
                return pd.DataFrame()
            
            # 数据清洗
            df = df[df['close'].notna()]  # 移除停牌
            df = df[(df.get('vol', df.get('volume', 0)) > 0)]  # 移除零成交
            
            # 标准化列名
            if 'vol' in df.columns:
                df['volume'] = df['vol']
            if 'amount' in df.columns:
                df['turnover'] = df['amount']
            if 'pct_chg' in df.columns:
                df['change_rate'] = df['pct_chg']
            
            self.logger.info(f"获取可转债数据成功: {len(df)}条")
            return df
            
        except Exception as e:
            self.logger.error(f"获取可转债数据失败: {e}")
            return pd.DataFrame()
    
    def is_trading_day(self, trade_date: date) -> bool:
        """判断是否交易日"""
        try:
            df = self.pro.trade_cal(
                exchange='SSE',
                start_date=trade_date.strftime('%Y%m%d'),
                end_date=trade_date.strftime('%Y%m%d')
            )
            
            if not df.empty:
                return df.iloc[0]['is_open'] == 1
            
            return False
            
        except Exception as e:
            self.logger.error(f"查询交易日失败: {e}")
            return False
    
    def get_previous_trading_day(self, target_date: date) -> Optional[date]:
        """获取指定日期的上一个交易日"""
        try:
            df = self.pro.trade_cal(
                exchange='SSE',
                start_date='20200101',
                end_date=target_date.strftime('%Y%m%d')
            )
            
            if not df.empty:
                # 筛选交易日并按日期排序
                trading_days = df[df['is_open'] == 1].sort_values('cal_date', ascending=False)
                
                if len(trading_days) > 0:
                    prev_day_str = trading_days.iloc[0]['cal_date']
                    return datetime.strptime(prev_day_str, '%Y%m%d').date()
            
            return None
            
        except Exception as e:
            self.logger.error(f"获取上一个交易日失败: {e}")
            return None
