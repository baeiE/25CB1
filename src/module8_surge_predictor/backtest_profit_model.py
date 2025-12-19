#!/usr/bin/env python
# coding: utf-8
"""
盈利预测模型 - 仅回测脚本
加载已训练的模型，进行全日期回测
"""
import sys
import os
import yaml
import torch
import torch.nn as nn
import numpy as np
import pandas as pd
from datetime import datetime, timedelta, date, time
from pathlib import Path
import logging
import json
from typing import Dict, List, Optional

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../common'))

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class SimpleProfitPredictor(nn.Module):
    """简化版盈利预测模型"""
    
    def __init__(self, input_dim: int = 18, hidden_dim: int = 64, dropout: float = 0.2):
        super().__init__()
        self.input_dim = input_dim
        self.lstm = nn.LSTM(input_size=input_dim, hidden_size=hidden_dim, 
                           num_layers=2, batch_first=True, dropout=dropout)
        self.attention = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2), nn.Tanh(),
            nn.Linear(hidden_dim // 2, 1, bias=False)
        )
        self.fc = nn.Sequential(
            nn.Linear(hidden_dim, 32), nn.ReLU(), nn.Dropout(dropout), nn.Linear(32, 1)
        )
        self.confidence = nn.Sequential(
            nn.Linear(hidden_dim, 16), nn.ReLU(), nn.Linear(16, 1), nn.Sigmoid()
        )
    
    def forward(self, x):
        lstm_out, _ = self.lstm(x)
        scores = self.attention(lstm_out)
        weights = torch.softmax(scores, dim=1)
        context = torch.sum(weights * lstm_out, dim=1)
        return self.fc(context), self.confidence(context)


class ProfitModelBacktester:
    """盈利模型回测器"""
    
    def __init__(self, config_path: str = 'configs/module8_config.yaml'):
        base_dir = Path(__file__).parent
        with open(base_dir / config_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f)
        
        from backend.db_manager import DatabaseManager
        self.db = DatabaseManager(self.config.get('database', {}).get('config_path'))
        
        self.factor_names = self.config.get('factors', {}).get('core_factors', [])
        self.seq_length = self.config.get('model', {}).get('seq_length', 30)
        self.device = 'cuda' if torch.cuda.is_available() else 'cpu'
        
        # 加载模型
        model_path = base_dir / 'models' / 'profit_predictor_best.pth'
        if model_path.exists():
            checkpoint = torch.load(model_path, map_location=self.device)
            model_config = checkpoint.get('config', {})
            self.model = SimpleProfitPredictor(
                input_dim=model_config.get('input_dim', len(self.factor_names)),
                hidden_dim=model_config.get('hidden_dim', 64),
                dropout=model_config.get('dropout', 0.2)
            )
            self.model.load_state_dict(checkpoint['model_state_dict'])
            self.model.to(self.device)
            self.model.eval()
            logger.info(f"模型加载成功: {model_path}")
        else:
            logger.error(f"模型文件不存在: {model_path}")
            self.model = None
        
        # 回测参数
        self.stop_loss = 0.02
        self.take_profit = 0.03
        self.commission = 0.0003
        self.slippage = 0.0001
    
    def get_dates(self) -> List[date]:
        conn = self.db.get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT DATE(timestamp) FROM factor_values ORDER BY 1")
        dates = [row[0] for row in cursor.fetchall()]
        cursor.close()
        return dates
    
    def get_symbols(self, trade_date: date) -> List[str]:
        conn = self.db.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT DISTINCT symbol FROM factor_values 
            WHERE DATE(timestamp) = %s LIMIT 20
        """, (trade_date,))
        symbols = [row[0] for row in cursor.fetchall()]
        cursor.close()
        return symbols
    
    def backtest_symbol(self, trade_date: date, symbol: str) -> Optional[Dict]:
        """回测单个标的"""
        day_start = datetime.combine(trade_date, time(9, 30))
        day_end = datetime.combine(trade_date, time(15, 0))
        
        # 获取因子
        conn = self.db.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT timestamp, factor_name, factor_value
            FROM factor_values WHERE symbol=%s AND timestamp BETWEEN %s AND %s
            ORDER BY timestamp
        """, (symbol, day_start, day_end))
        rows = cursor.fetchall()
        cursor.close()
        
        if not rows:
            return None
        
        df = pd.DataFrame(rows, columns=['timestamp', 'factor_name', 'factor_value'])
        pivot = df.pivot(index='timestamp', columns='factor_name', values='factor_value')
        pivot = pivot.ffill().fillna(0)
        
        for f in self.factor_names:
            if f not in pivot.columns:
                pivot[f] = 0
        pivot = pivot[self.factor_names]
        
        # 获取价格
        price_df = self.db.get_raw_market_data(symbol, day_start, day_end, level='L1')
        if price_df.empty:
            return None
        
        if 'timestamp' in price_df.columns:
            price_df = price_df.set_index('timestamp')
        if 'price' not in price_df.columns:
            if 'last_price' in price_df.columns:
                price_df['price'] = price_df['last_price']
            else:
                return None
        price_df = price_df.sort_index()
        
        factor_values = pivot.values
        factor_index = pivot.index.tolist()
        
        # 收集所有预测
        predictions = []
        
        for i in range(self.seq_length, min(len(factor_values), self.seq_length + 200)):
            window = factor_values[i-self.seq_length:i]
            current_time = factor_index[i]
            
            # 时段过滤
            t = current_time.time() if isinstance(current_time, datetime) else current_time
            if not ((time(9, 35) <= t <= time(11, 25)) or (time(13, 5) <= t <= time(14, 50))):
                continue
            
            # 预测
            x = torch.FloatTensor(window).unsqueeze(0).to(self.device)
            with torch.no_grad():
                pred, conf = self.model(x)
                pred = float(pred[0])
                conf = float(conf[0])
            
            predictions.append({
                'time': current_time,
                'pred': pred,
                'conf': conf,
                'score': pred * conf
            })
        
        if not predictions:
            return None
        
        # 选择最佳信号（预测值最高的）
        best = max(predictions, key=lambda x: x['score'])
        
        # 只有正预测才入场
        if best['pred'] <= 0:
            return None
        
        entry_time = best['time']
        
        # 入场
        entry_prices = price_df[price_df.index >= entry_time]['price']
        if entry_prices.empty:
            return None
        
        entry_price = float(entry_prices.iloc[0]) * (1 + self.slippage)
        
        # 持仓
        max_hold = timedelta(seconds=300)
        hold_prices = price_df[(price_df.index >= entry_time) & 
                               (price_df.index <= entry_time + max_hold)]['price']
        
        if hold_prices.empty:
            return None
        
        # 止损止盈
        exit_price = None
        exit_reason = 'timeout'
        
        for ts, price in hold_prices.items():
            pnl = (price - entry_price) / entry_price
            
            if pnl <= -self.stop_loss:
                exit_price = price * (1 - self.slippage)
                exit_reason = 'stop_loss'
                break
            
            if pnl >= self.take_profit:
                exit_price = price * (1 - self.slippage)
                exit_reason = 'take_profit'
                break
        
        if exit_price is None:
            exit_price = float(hold_prices.iloc[-1]) * (1 - self.slippage)
        
        pnl = (exit_price - entry_price) / entry_price
        net_pnl = pnl - self.commission * 2
        
        return {
            'symbol': symbol,
            'entry_time': str(entry_time),
            'entry_price': round(entry_price, 3),
            'exit_price': round(exit_price, 3),
            'pred': round(best['pred'] * 100, 4),
            'conf': round(best['conf'], 3),
            'pnl': round(pnl * 100, 3),
            'net_pnl': round(net_pnl * 100, 3),
            'reason': exit_reason
        }
    
    def run_full_backtest(self) -> Dict:
        """全日期回测"""
        if self.model is None:
            return {'success': False, 'message': '模型未加载'}
        
        dates = self.get_dates()
        logger.info(f"回测日期: {dates[0]} ~ {dates[-1]}, 共 {len(dates)} 天")
        
        daily_results = []
        cumulative_pnl = 0
        
        for i, trade_date in enumerate(dates):
            symbols = self.get_symbols(trade_date)
            trades = []
            
            for symbol in symbols:
                try:
                    trade = self.backtest_symbol(trade_date, symbol)
                    if trade:
                        trades.append(trade)
                except Exception as e:
                    continue
            
            if trades:
                total_pnl = sum(t['net_pnl'] for t in trades)
                wins = len([t for t in trades if t['net_pnl'] > 0])
                win_rate = wins / len(trades) * 100
            else:
                total_pnl = 0
                win_rate = 0
            
            cumulative_pnl += total_pnl
            
            daily_results.append({
                'date': str(trade_date),
                'trades_count': len(trades),
                'total_pnl_pct': round(total_pnl, 3),
                'win_rate': round(win_rate, 1),
                'trades': trades
            })
            
            if len(trades) > 0:
                logger.info(
                    f"[{i+1}/{len(dates)}] {trade_date}: "
                    f"交易 {len(trades)} 笔, "
                    f"日收益 {total_pnl:+.2f}%, "
                    f"胜率 {win_rate:.0f}%, "
                    f"累计 {cumulative_pnl:+.2f}%"
                )
        
        # 汇总
        all_trades = [t for dr in daily_results for t in dr['trades']]
        total_trades = len(all_trades)
        
        if total_trades > 0:
            wins = [t for t in all_trades if t['net_pnl'] > 0]
            loses = [t for t in all_trades if t['net_pnl'] <= 0]
            
            avg_win = np.mean([t['net_pnl'] for t in wins]) if wins else 0
            avg_lose = np.mean([t['net_pnl'] for t in loses]) if loses else 0
            
            profit = sum(t['net_pnl'] for t in wins) if wins else 0
            loss = abs(sum(t['net_pnl'] for t in loses)) if loses else 0
            pf = profit / loss if loss > 0 else float('inf')
            
            daily_rets = [dr['total_pnl_pct'] for dr in daily_results if dr['trades_count'] > 0]
            sharpe = np.mean(daily_rets) / np.std(daily_rets) * np.sqrt(252) if daily_rets and np.std(daily_rets) > 0 else 0
            
            # 预测相关性
            preds = [t['pred'] for t in all_trades]
            actuals = [t['net_pnl'] for t in all_trades]
            corr = np.corrcoef(preds, actuals)[0, 1] if len(preds) > 2 else 0
            
            stats = {
                'total_trades': total_trades,
                'win_trades': len(wins),
                'lose_trades': len(loses),
                'win_rate': round(len(wins) / total_trades * 100, 1),
                'cumulative_return': round(cumulative_pnl, 2),
                'sharpe_ratio': round(sharpe, 2),
                'avg_win': round(avg_win, 3),
                'avg_lose': round(avg_lose, 3),
                'profit_factor': round(pf, 2),
                'pred_corr': round(corr, 3) if not np.isnan(corr) else 0
            }
        else:
            stats = {'total_trades': 0, 'cumulative_return': 0}
        
        return {
            'success': True,
            'stats': stats,
            'daily_results': daily_results
        }
    
    def print_results(self, results: Dict):
        if not results.get('success'):
            print("回测失败!")
            return
        
        stats = results['stats']
        
        print("\n" + "=" * 60)
        print("            盈利预测模型 - 全日期回测结果")
        print("=" * 60)
        print(f"  总交易: {stats.get('total_trades', 0)} 笔")
        print(f"  盈利:   {stats.get('win_trades', 0)} 笔")
        print(f"  亏损:   {stats.get('lose_trades', 0)} 笔")
        print(f"  胜率:   {stats.get('win_rate', 0)}%")
        print("-" * 60)
        print(f"  累计收益: {stats.get('cumulative_return', 0):+.2f}%")
        print(f"  夏普比率: {stats.get('sharpe_ratio', 0):.2f}")
        print(f"  盈利因子: {stats.get('profit_factor', 0):.2f}")
        print("-" * 60)
        print(f"  平均盈利: {stats.get('avg_win', 0):+.3f}%")
        print(f"  平均亏损: {stats.get('avg_lose', 0):+.3f}%")
        print(f"  预测相关: {stats.get('pred_corr', 0):.3f}")
        print("=" * 60)
        
        print("\n每日明细:")
        print("-" * 55)
        print(f"{'日期':<12} {'交易':<6} {'收益率':<10} {'胜率':<8} {'累计':<10}")
        print("-" * 55)
        
        cum = 0
        for dr in results['daily_results']:
            if dr['trades_count'] > 0:
                cum += dr['total_pnl_pct']
                print(f"{dr['date']:<12} {dr['trades_count']:<6} {dr['total_pnl_pct']:+.2f}%     {dr['win_rate']:.0f}%      {cum:+.2f}%")
        
        print("-" * 55)


def main():
    print("\n" + "=" * 60)
    print("       盈利预测模型 - 全日期回测")
    print("=" * 60 + "\n")
    
    backtester = ProfitModelBacktester()
    results = backtester.run_full_backtest()
    backtester.print_results(results)
    
    # 保存
    output_path = Path(__file__).parent / 'test_reports' / f'profit_full_backtest_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json'
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2, ensure_ascii=False, default=str)
    print(f"\n结果已保存: {output_path}")


if __name__ == '__main__':
    main()
