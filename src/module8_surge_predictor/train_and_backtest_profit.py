#!/usr/bin/env python
# coding: utf-8
"""
盈利预测模型 - 训练 + 回测一体化脚本
目标：实现实时交易收益为正
"""
import sys
import os
import yaml
import torch
import torch.nn as nn
import torch.optim as optim
import numpy as np
import pandas as pd
from datetime import datetime, timedelta, date, time
from pathlib import Path
import logging
import json
from typing import Dict, List, Tuple, Optional

# 添加路径
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../common'))

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ==================== 模型定义 ====================

class SimpleProfitPredictor(nn.Module):
    """简化版盈利预测模型"""
    
    def __init__(self, input_dim: int = 18, hidden_dim: int = 64, dropout: float = 0.2):
        super().__init__()
        
        self.input_dim = input_dim
        
        # LSTM编码器
        self.lstm = nn.LSTM(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=2,
            batch_first=True,
            dropout=dropout
        )
        
        # 注意力层
        self.attention = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.Tanh(),
            nn.Linear(hidden_dim // 2, 1, bias=False)
        )
        
        # 输出层
        self.fc = nn.Sequential(
            nn.Linear(hidden_dim, 32),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(32, 1)  # 预测收益率
        )
        
        # 置信度输出
        self.confidence = nn.Sequential(
            nn.Linear(hidden_dim, 16),
            nn.ReLU(),
            nn.Linear(16, 1),
            nn.Sigmoid()
        )
    
    def forward(self, x):
        # LSTM编码
        lstm_out, _ = self.lstm(x)  # [B, T, H]
        
        # 注意力
        scores = self.attention(lstm_out)  # [B, T, 1]
        weights = torch.softmax(scores, dim=1)
        context = torch.sum(weights * lstm_out, dim=1)  # [B, H]
        
        # 输出
        return_pred = self.fc(context)  # [B, 1]
        conf = self.confidence(context)  # [B, 1]
        
        return return_pred, conf


# ==================== 数据处理 ====================

class DataProcessor:
    """数据处理器"""
    
    def __init__(self, db_manager, factor_names: List[str], seq_length: int = 30):
        self.db = db_manager
        self.factor_names = factor_names
        self.seq_length = seq_length
    
    def get_available_dates(self) -> List[date]:
        """获取所有可用日期"""
        conn = self.db.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT DISTINCT DATE(timestamp) as trade_date
            FROM factor_values
            ORDER BY trade_date
        """)
        dates = [row[0] for row in cursor.fetchall()]
        cursor.close()
        return dates
    
    def get_symbols_for_date(self, trade_date: date) -> List[str]:
        """获取某天的标的"""
        conn = self.db.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT DISTINCT symbol FROM factor_values
            WHERE DATE(timestamp) = %s LIMIT 20
        """, (trade_date,))
        symbols = [row[0] for row in cursor.fetchall()]
        cursor.close()
        return symbols
    
    def build_training_data(self, trade_date: date, symbol: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """构建单日单标的的训练数据"""
        day_start = datetime.combine(trade_date, time(9, 30))
        day_end = datetime.combine(trade_date, time(15, 0))
        
        # 获取因子数据
        conn = self.db.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT timestamp, factor_name, factor_value
            FROM factor_values
            WHERE symbol = %s AND timestamp BETWEEN %s AND %s
            ORDER BY timestamp
        """, (symbol, day_start, day_end))
        rows = cursor.fetchall()
        cursor.close()
        
        if not rows:
            return np.array([]), np.array([]), np.array([])
        
        df = pd.DataFrame(rows, columns=['timestamp', 'factor_name', 'factor_value'])
        pivot = df.pivot(index='timestamp', columns='factor_name', values='factor_value')
        pivot = pivot.ffill().fillna(0)
        
        # 确保因子顺序一致
        available_factors = [f for f in self.factor_names if f in pivot.columns]
        if len(available_factors) < 5:
            return np.array([]), np.array([]), np.array([])
        
        # 填充缺失因子
        for f in self.factor_names:
            if f not in pivot.columns:
                pivot[f] = 0
        pivot = pivot[self.factor_names]
        
        # 获取价格数据
        price_df = self.db.get_raw_market_data(symbol, day_start, day_end, level='L1')
        if price_df.empty:
            return np.array([]), np.array([]), np.array([])
        
        if 'timestamp' in price_df.columns:
            price_df = price_df.set_index('timestamp')
        if 'price' not in price_df.columns:
            if 'last_price' in price_df.columns:
                price_df['price'] = price_df['last_price']
            else:
                return np.array([]), np.array([]), np.array([])
        
        price_df = price_df.sort_index()
        
        # 构建样本
        features = []
        labels = []
        timestamps = []
        
        factor_values = pivot.values
        factor_index = pivot.index.tolist()
        
        for i in range(self.seq_length, len(factor_values) - 60):
            # 特征窗口
            window = factor_values[i-self.seq_length:i]
            current_time = factor_index[i]
            
            # 获取未来60秒的收益
            future_time = current_time + timedelta(seconds=60)
            
            # 找到对应的价格
            current_prices = price_df[price_df.index <= current_time]['price']
            future_prices = price_df[(price_df.index > current_time) & 
                                     (price_df.index <= future_time)]['price']
            
            if current_prices.empty or future_prices.empty:
                continue
            
            current_price = float(current_prices.iloc[-1])
            max_future_price = float(future_prices.max())
            
            if current_price <= 0:
                continue
            
            # 计算最大收益
            future_return = (max_future_price - current_price) / current_price
            
            features.append(window)
            labels.append(future_return)
            timestamps.append(current_time)
        
        if not features:
            return np.array([]), np.array([]), np.array([])
        
        return np.array(features, dtype=np.float32), np.array(labels, dtype=np.float32), timestamps


# ==================== 训练器 ====================

class ProfitModelTrainer:
    """盈利模型训练器"""
    
    def __init__(self, config: Dict):
        self.config = config
        
        from backend.db_manager import DatabaseManager
        self.db = DatabaseManager(config.get('database', {}).get('config_path'))
        
        self.factor_names = config.get('factors', {}).get('core_factors', [])
        self.seq_length = config.get('model', {}).get('seq_length', 30)
        self.device = 'cuda' if torch.cuda.is_available() else 'cpu'
        
        self.processor = DataProcessor(self.db, self.factor_names, self.seq_length)
        
        logger.info(f"训练器初始化: {len(self.factor_names)} 个因子, 设备: {self.device}")
    
    def collect_training_data(self, dates: List[date]) -> Tuple[np.ndarray, np.ndarray]:
        """收集训练数据"""
        logger.info(f"收集训练数据: {len(dates)} 天")
        
        all_features = []
        all_labels = []
        
        for trade_date in dates:
            symbols = self.processor.get_symbols_for_date(trade_date)
            
            for symbol in symbols:
                try:
                    features, labels, _ = self.processor.build_training_data(trade_date, symbol)
                    
                    if len(features) > 0:
                        all_features.append(features)
                        all_labels.append(labels)
                        
                except Exception as e:
                    continue
        
        if not all_features:
            return np.array([]), np.array([])
        
        features = np.concatenate(all_features, axis=0)
        labels = np.concatenate(all_labels, axis=0)
        
        logger.info(f"数据收集完成: {len(features)} 个样本")
        
        return features, labels
    
    def train(self, train_features: np.ndarray, train_labels: np.ndarray, 
              epochs: int = 50, batch_size: int = 64) -> nn.Module:
        """训练模型"""
        logger.info("=" * 60)
        logger.info("开始训练盈利预测模型")
        logger.info("=" * 60)
        
        # 数据划分
        n_samples = len(train_features)
        indices = np.random.permutation(n_samples)
        split = int(n_samples * 0.85)
        
        train_idx = indices[:split]
        val_idx = indices[split:]
        
        X_train = torch.FloatTensor(train_features[train_idx]).to(self.device)
        y_train = torch.FloatTensor(train_labels[train_idx]).to(self.device)
        X_val = torch.FloatTensor(train_features[val_idx]).to(self.device)
        y_val = torch.FloatTensor(train_labels[val_idx]).to(self.device)
        
        logger.info(f"训练集: {len(X_train)}, 验证集: {len(X_val)}")
        
        # 创建模型
        input_dim = train_features.shape[2]
        model = SimpleProfitPredictor(input_dim=input_dim, hidden_dim=64, dropout=0.2)
        model = model.to(self.device)
        
        # 损失和优化器
        criterion = nn.MSELoss()
        optimizer = optim.Adam(model.parameters(), lr=0.001)
        scheduler = optim.lr_scheduler.ReduceLROnPlateau(optimizer, mode='min', factor=0.5, patience=5)
        
        best_val_loss = float('inf')
        best_model_state = None
        patience_counter = 0
        
        for epoch in range(1, epochs + 1):
            # 训练
            model.train()
            
            # Mini-batch训练
            perm = torch.randperm(len(X_train))
            train_loss = 0
            n_batches = 0
            
            for i in range(0, len(X_train), batch_size):
                batch_idx = perm[i:i+batch_size]
                batch_x = X_train[batch_idx]
                batch_y = y_train[batch_idx]
                
                optimizer.zero_grad()
                pred, conf = model(batch_x)
                loss = criterion(pred.squeeze(), batch_y)
                
                # 添加Sharpe优化项
                pred_dir = torch.tanh(pred.squeeze() * 100)  # 放大后取方向
                strategy_return = pred_dir * batch_y
                
                if strategy_return.std() > 0:
                    sharpe_loss = -strategy_return.mean() / (strategy_return.std() + 1e-8)
                    loss = loss + 0.1 * sharpe_loss
                
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()
                
                train_loss += loss.item()
                n_batches += 1
            
            train_loss /= n_batches
            
            # 验证
            model.eval()
            with torch.no_grad():
                val_pred, val_conf = model(X_val)
                val_loss = criterion(val_pred.squeeze(), y_val).item()
                
                # 计算验证集策略收益
                val_dir = torch.sign(val_pred.squeeze())
                val_strategy = val_dir * y_val
                val_sharpe = val_strategy.mean() / (val_strategy.std() + 1e-8) * np.sqrt(252 * 48)
            
            scheduler.step(val_loss)
            
            if epoch % 5 == 0 or epoch == 1:
                logger.info(f"Epoch {epoch}/{epochs} - Train: {train_loss:.6f}, Val: {val_loss:.6f}, Sharpe: {val_sharpe:.2f}")
            
            # 早停
            if val_loss < best_val_loss:
                best_val_loss = val_loss
                best_model_state = model.state_dict().copy()
                patience_counter = 0
            else:
                patience_counter += 1
            
            if patience_counter >= 10:
                logger.info(f"早停触发: epoch {epoch}")
                break
        
        # 加载最佳模型
        if best_model_state:
            model.load_state_dict(best_model_state)
        
        logger.info("训练完成!")
        
        return model


# ==================== 回测器 ====================

class ProfitBacktester:
    """盈利回测器"""
    
    def __init__(self, model: nn.Module, db_manager, factor_names: List[str], 
                 seq_length: int = 30, device: str = 'cpu'):
        self.model = model.to(device)
        self.model.eval()
        self.db = db_manager
        self.factor_names = factor_names
        self.seq_length = seq_length
        self.device = device
        
        self.processor = DataProcessor(db_manager, factor_names, seq_length)
        
        # 回测参数 - 放宽阈值
        self.min_return_threshold = 0.0005  # 最小预期收益 0.05%
        self.min_confidence = 0.3  # 降低置信度要求
        self.stop_loss = 0.02  # 2%
        self.take_profit = 0.03  # 3%
        self.commission = 0.0003
        self.slippage = 0.0001
    
    def backtest_day(self, trade_date: date) -> Dict:
        """回测单日"""
        symbols = self.processor.get_symbols_for_date(trade_date)
        trades = []
        
        for symbol in symbols:
            try:
                trade = self._trade_symbol(trade_date, symbol)
                if trade:
                    trades.append(trade)
            except Exception as e:
                continue
        
        # 日统计
        if trades:
            total_pnl = sum(t['net_pnl'] for t in trades)
            win_trades = [t for t in trades if t['net_pnl'] > 0]
            win_rate = len(win_trades) / len(trades) * 100
        else:
            total_pnl = 0
            win_rate = 0
        
        return {
            'date': str(trade_date),
            'trades_count': len(trades),
            'total_pnl_pct': round(total_pnl, 3),
            'win_rate': round(win_rate, 1),
            'trades': trades
        }
    
    def _trade_symbol(self, trade_date: date, symbol: str) -> Optional[Dict]:
        """交易单个标的"""
        day_start = datetime.combine(trade_date, time(9, 30))
        day_end = datetime.combine(trade_date, time(15, 0))
        
        # 获取因子数据
        conn = self.db.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT timestamp, factor_name, factor_value
            FROM factor_values
            WHERE symbol = %s AND timestamp BETWEEN %s AND %s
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
        
        # 寻找入场点
        best_signal = None
        best_pred = 0
        
        for i in range(self.seq_length, min(len(factor_values), self.seq_length + 100)):
            window = factor_values[i-self.seq_length:i]
            current_time = factor_index[i]
            
            # 时段过滤
            t = current_time.time() if isinstance(current_time, datetime) else current_time
            if not ((time(9, 35) <= t <= time(11, 25)) or (time(13, 5) <= t <= time(14, 50))):
                continue
            
            # 模型预测
            x = torch.FloatTensor(window).unsqueeze(0).to(self.device)
            with torch.no_grad():
                pred_return, confidence = self.model(x)
                pred_return = float(pred_return[0])
                confidence = float(confidence[0])
            
            # 信号条件 - 使用模型预测方向而非绝对值
            # 模型输出范围可能很小，主要看方向
            if pred_return > 0 and confidence > self.min_confidence:
                score = pred_return * confidence
                if score > best_pred:
                    best_pred = score
                    best_signal = {
                        'time': current_time,
                        'pred_return': pred_return,
                        'confidence': confidence
                    }
        
        if not best_signal:
            return None
        
        # 执行交易
        entry_time = best_signal['time']
        
        # 入场价格
        entry_prices = price_df[price_df.index >= entry_time]['price']
        if entry_prices.empty:
            return None
        
        entry_price = float(entry_prices.iloc[0]) * (1 + self.slippage)
        
        # 持仓期间
        max_hold = timedelta(seconds=300)
        hold_prices = price_df[(price_df.index >= entry_time) & 
                               (price_df.index <= entry_time + max_hold)]['price']
        
        if hold_prices.empty:
            return None
        
        # 检查止损止盈
        exit_price = None
        exit_time = None
        exit_reason = 'timeout'
        
        for ts, price in hold_prices.items():
            pnl = (price - entry_price) / entry_price
            
            if pnl <= -self.stop_loss:
                exit_price = price * (1 - self.slippage)
                exit_time = ts
                exit_reason = 'stop_loss'
                break
            
            if pnl >= self.take_profit:
                exit_price = price * (1 - self.slippage)
                exit_time = ts
                exit_reason = 'take_profit'
                break
        
        if exit_price is None:
            exit_price = float(hold_prices.iloc[-1]) * (1 - self.slippage)
            exit_time = hold_prices.index[-1]
        
        # 计算盈亏
        pnl = (exit_price - entry_price) / entry_price
        net_pnl = pnl - self.commission * 2
        
        return {
            'symbol': symbol,
            'entry_time': str(entry_time),
            'exit_time': str(exit_time),
            'entry_price': round(entry_price, 3),
            'exit_price': round(exit_price, 3),
            'pred_return': round(best_signal['pred_return'] * 100, 3),
            'confidence': round(best_signal['confidence'], 3),
            'pnl': round(pnl * 100, 3),
            'net_pnl': round(net_pnl * 100, 3),
            'reason': exit_reason
        }
    
    def run_backtest(self, dates: List[date]) -> Dict:
        """运行完整回测"""
        logger.info("=" * 60)
        logger.info("开始盈利预测模型回测")
        logger.info("=" * 60)
        
        daily_results = []
        cumulative_pnl = 0
        
        for i, trade_date in enumerate(dates):
            day_result = self.backtest_day(trade_date)
            daily_results.append(day_result)
            
            cumulative_pnl += day_result['total_pnl_pct']
            
            if day_result['trades_count'] > 0:
                logger.info(
                    f"[{i+1}/{len(dates)}] {trade_date}: "
                    f"交易 {day_result['trades_count']} 笔, "
                    f"日收益 {day_result['total_pnl_pct']:+.2f}%, "
                    f"胜率 {day_result['win_rate']:.0f}%, "
                    f"累计 {cumulative_pnl:+.2f}%"
                )
        
        # 汇总
        all_trades = []
        for dr in daily_results:
            all_trades.extend(dr['trades'])
        
        total_trades = len(all_trades)
        
        if total_trades > 0:
            win_trades = [t for t in all_trades if t['net_pnl'] > 0]
            lose_trades = [t for t in all_trades if t['net_pnl'] <= 0]
            
            avg_win = np.mean([t['net_pnl'] for t in win_trades]) if win_trades else 0
            avg_lose = np.mean([t['net_pnl'] for t in lose_trades]) if lose_trades else 0
            
            total_profit = sum(t['net_pnl'] for t in win_trades) if win_trades else 0
            total_loss = abs(sum(t['net_pnl'] for t in lose_trades)) if lose_trades else 0
            profit_factor = total_profit / total_loss if total_loss > 0 else float('inf')
            
            # 夏普比率
            daily_returns = [dr['total_pnl_pct'] for dr in daily_results if dr['trades_count'] > 0]
            if daily_returns and np.std(daily_returns) > 0:
                sharpe = np.mean(daily_returns) / np.std(daily_returns) * np.sqrt(252)
            else:
                sharpe = 0
            
            # 预测相关性
            pred_returns = [t['pred_return'] for t in all_trades]
            actual_returns = [t['net_pnl'] for t in all_trades]
            if len(pred_returns) > 2:
                correlation = np.corrcoef(pred_returns, actual_returns)[0, 1]
            else:
                correlation = 0
            
            stats = {
                'total_trades': total_trades,
                'win_trades': len(win_trades),
                'lose_trades': len(lose_trades),
                'win_rate': round(len(win_trades) / total_trades * 100, 1),
                'cumulative_return': round(cumulative_pnl, 2),
                'sharpe_ratio': round(sharpe, 2),
                'avg_win': round(avg_win, 3),
                'avg_lose': round(avg_lose, 3),
                'profit_factor': round(profit_factor, 2),
                'pred_actual_corr': round(correlation, 3) if not np.isnan(correlation) else 0
            }
        else:
            stats = {'total_trades': 0, 'cumulative_return': 0}
        
        return {
            'success': True,
            'stats': stats,
            'daily_results': daily_results
        }


# ==================== 主函数 ====================

def main():
    print("\n" + "=" * 60)
    print("       盈利预测模型 - 训练 + 回测")
    print("=" * 60 + "\n")
    
    # 加载配置
    base_dir = Path(__file__).parent
    with open(base_dir / 'configs/module8_config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    # 初始化训练器
    trainer = ProfitModelTrainer(config)
    
    # 获取所有日期
    all_dates = trainer.processor.get_available_dates()
    
    if len(all_dates) < 5:
        logger.error("数据不足，需要至少5天数据")
        return
    
    # 划分：前70%训练，后30%回测
    split_idx = int(len(all_dates) * 0.7)
    train_dates = all_dates[:split_idx]
    test_dates = all_dates[split_idx:]
    
    logger.info(f"训练期: {train_dates[0]} ~ {train_dates[-1]} ({len(train_dates)}天)")
    logger.info(f"测试期: {test_dates[0]} ~ {test_dates[-1]} ({len(test_dates)}天)")
    
    # 收集训练数据
    features, labels = trainer.collect_training_data(train_dates)
    
    if len(features) < 100:
        logger.error(f"训练样本不足: {len(features)}")
        return
    
    logger.info(f"训练样本: {len(features)}")
    logger.info(f"标签统计: 均值 {labels.mean()*100:.3f}%, 标准差 {labels.std()*100:.3f}%")
    
    # 训练模型
    model = trainer.train(features, labels, epochs=50, batch_size=64)
    
    # 保存模型
    model_path = base_dir / 'models' / 'profit_predictor_best.pth'
    torch.save({
        'model_state_dict': model.state_dict(),
        'config': {
            'input_dim': features.shape[2],
            'hidden_dim': 64,
            'dropout': 0.2
        }
    }, model_path)
    logger.info(f"模型已保存: {model_path}")
    
    # 回测
    backtester = ProfitBacktester(
        model=model,
        db_manager=trainer.db,
        factor_names=trainer.factor_names,
        seq_length=trainer.seq_length,
        device=trainer.device
    )
    
    results = backtester.run_backtest(test_dates)
    
    # 打印结果
    print("\n" + "=" * 60)
    print("                回测结果汇总")
    print("=" * 60)
    
    stats = results['stats']
    print(f"  测试期: {test_dates[0]} ~ {test_dates[-1]}")
    print("-" * 60)
    print(f"  总交易笔数: {stats.get('total_trades', 0)}")
    print(f"  盈利笔数:   {stats.get('win_trades', 0)}")
    print(f"  亏损笔数:   {stats.get('lose_trades', 0)}")
    print(f"  胜率:       {stats.get('win_rate', 0)}%")
    print("-" * 60)
    print(f"  累计收益率: {stats.get('cumulative_return', 0):+.2f}%")
    print(f"  夏普比率:   {stats.get('sharpe_ratio', 0):.2f}")
    print(f"  盈利因子:   {stats.get('profit_factor', 0):.2f}")
    print("-" * 60)
    print(f"  平均盈利:   {stats.get('avg_win', 0):+.3f}%")
    print(f"  平均亏损:   {stats.get('avg_lose', 0):+.3f}%")
    print(f"  预测相关性: {stats.get('pred_actual_corr', 0):.3f}")
    print("=" * 60)
    
    # 每日明细
    print("\n日度收益明细:")
    print("-" * 55)
    print(f"{'日期':<12} {'交易':<6} {'收益率':<10} {'胜率':<8} {'累计':<10}")
    print("-" * 55)
    
    cumulative = 0
    for dr in results['daily_results']:
        if dr['trades_count'] > 0:
            cumulative += dr['total_pnl_pct']
            print(f"{dr['date']:<12} {dr['trades_count']:<6} {dr['total_pnl_pct']:+.2f}%     {dr['win_rate']:.0f}%      {cumulative:+.2f}%")
    
    print("-" * 55)
    
    # 保存结果
    output_path = base_dir / 'test_reports' / f'profit_model_backtest_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json'
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2, ensure_ascii=False, default=str)
    
    print(f"\n结果已保存: {output_path}")


if __name__ == '__main__':
    main()
