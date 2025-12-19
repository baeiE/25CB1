#!/usr/bin/env python
# coding: utf-8
"""
L2逐笔因子增量计算引擎（逐笔全跑，不抽样）

特点：
- 维护滚动窗口（按时间戳弹出过期tick），增量更新统计量
- 支持 T1(20s)/T2(40s) 两个窗口的因子快照
- 不依赖L10字段（若后续需要，可在上层对齐补充）

因子（基于用户当前确认的逐笔字段：time, price, quantity/volume）：
- price_momentum_10s: (P_now - P_10s_ago)/P_10s_ago
- accel_10s: price_momentum_10s 与上一笔的差（近似Δ(10秒涨幅)/10秒）
- breakout_rate: 窗口内“接近新高”的频率（用窗口内距离最高点的占比近似）
- big_trade_inflow_ratio: 成交额>阈值且价格上行(近似买)的金额占比
- volume_cv: std(volume)/mean(volume)
- vwap: Σ(p*q)/Σq
- atr_proxy: (max_price-min_price)/mean_price（用于追涨风险代理）
- chase_risk: (P_now - vwap)/(atr_proxy*P_now+eps)
- pullback_pct: (P_now - peak)/peak
- pullback_speed: pullback_pct / (t_now - t_peak)
- trade_speed: 窗口笔数/秒
- pulse_intensity: 最近3笔为“大单且上行”且总耗时<1s -> 1 else 0
"""

from __future__ import annotations

from dataclasses import dataclass
from collections import deque
from datetime import datetime, timedelta
from typing import Deque, Optional, Dict, Any, Tuple

import math
import numpy as np


@dataclass
class Tick:
    t: datetime
    price: float
    qty: float
    amount: float
    is_up: bool
    is_big: bool


class RollingWindow:
    def __init__(self, seconds: int, big_amount_threshold: float = 500000.0):
        self.seconds = int(seconds)
        self.big_amount_threshold = float(big_amount_threshold)

        self.ticks: Deque[Tick] = deque()
        self.sum_qty = 0.0
        self.sum_amount = 0.0
        self.sum_price = 0.0
        self.sum_price2 = 0.0
        self.sum_qty2 = 0.0

        self.max_price = -math.inf
        self.min_price = math.inf
        self.peak_price = -math.inf
        self.peak_time: Optional[datetime] = None

        self.big_buy_amount = 0.0
        self.big_sell_amount = 0.0
        self.up_amount = 0.0
        self.down_amount = 0.0

        self.last_price: Optional[float] = None
        self.last_momentum_10s: Optional[float] = None

        self.recent3: Deque[Tick] = deque(maxlen=3)

    def _expire(self, now: datetime):
        start = now - timedelta(seconds=self.seconds)
        changed_extrema = False

        while self.ticks and self.ticks[0].t < start:
            old = self.ticks.popleft()
            self.sum_qty -= old.qty
            self.sum_amount -= old.amount
            self.sum_price -= old.price
            self.sum_price2 -= old.price * old.price
            self.sum_qty2 -= old.qty * old.qty
            if old.is_big and old.is_up:
                self.big_buy_amount -= old.amount
            if old.is_big and (not old.is_up):
                self.big_sell_amount -= old.amount
            if old.is_up:
                self.up_amount -= old.amount
            else:
                self.down_amount -= old.amount
            # extrema可能失效
            if old.price == self.max_price or old.price == self.min_price:
                changed_extrema = True
            if self.peak_time is not None and old.t == self.peak_time:
                changed_extrema = True

        if changed_extrema:
            self._recompute_extrema()

    def _recompute_extrema(self):
        self.max_price = -math.inf
        self.min_price = math.inf
        self.peak_price = -math.inf
        self.peak_time = None
        for tk in self.ticks:
            if tk.price > self.max_price:
                self.max_price = tk.price
            if tk.price < self.min_price:
                self.min_price = tk.price
            if tk.price > self.peak_price:
                self.peak_price = tk.price
                self.peak_time = tk.t

        if not self.ticks:
            self.max_price = -math.inf
            self.min_price = math.inf
            self.peak_price = -math.inf
            self.peak_time = None

    def add_tick(self, t: datetime, price: float, qty: float):
        if qty is None:
            qty = 1.0
        qty = float(qty)
        price = float(price)
        amount = price * qty

        is_up = True
        if self.last_price is not None:
            is_up = price >= self.last_price
        is_big = amount >= self.big_amount_threshold

        tk = Tick(t=t, price=price, qty=qty, amount=amount, is_up=is_up, is_big=is_big)
        self.ticks.append(tk)
        self.recent3.append(tk)

        self.sum_qty += qty
        self.sum_amount += amount
        self.sum_price += price
        self.sum_price2 += price * price
        self.sum_qty2 += qty * qty
        if is_big and is_up:
            self.big_buy_amount += amount
        if is_big and (not is_up):
            self.big_sell_amount += amount
        if is_up:
            self.up_amount += amount
        else:
            self.down_amount += amount

        if price > self.max_price:
            self.max_price = price
        if price < self.min_price:
            self.min_price = price
        if price > self.peak_price:
            self.peak_price = price
            self.peak_time = t

        self.last_price = price
        self._expire(t)

    def _price_at_or_after(self, target: datetime) -> Optional[float]:
        # 逐笔数据同秒多笔，取窗口内“第一笔 >= target”的价格，近似10s前价
        for tk in self.ticks:
            if tk.t >= target:
                return tk.price
        return None

    def snapshot(self) -> Dict[str, Any]:
        if not self.ticks:
            return {}

        now = self.ticks[-1].t
        price_now = self.ticks[-1].price
        start_time = now - timedelta(seconds=self.seconds)

        # momentum over 10s inside this window
        p_10 = self._price_at_or_after(now - timedelta(seconds=10))
        if p_10 is None or p_10 <= 0:
            momentum_10s = 0.0
        else:
            momentum_10s = (price_now - p_10) / p_10

        accel_10s = 0.0
        if self.last_momentum_10s is not None:
            accel_10s = momentum_10s - self.last_momentum_10s
        self.last_momentum_10s = momentum_10s

        n = len(self.ticks)
        duration = max((now - start_time).total_seconds(), 1e-9)
        trade_speed = n / duration

        mean_price = (self.sum_price / n) if n else 0.0
        var_price = (self.sum_price2 / n - mean_price * mean_price) if n else 0.0
        std_price = math.sqrt(max(var_price, 0.0))

        mean_qty = (self.sum_qty / n) if n else 0.0
        var_qty = (self.sum_qty2 / n - mean_qty * mean_qty) if n else 0.0
        std_qty = math.sqrt(max(var_qty, 0.0))
        volume_cv = (std_qty / mean_qty) if mean_qty > 0 else 0.0

        vwap = (self.sum_amount / self.sum_qty) if self.sum_qty > 0 else price_now

        atr_proxy = 0.0
        if mean_price > 0 and self.max_price > -math.inf and self.min_price < math.inf:
            atr_proxy = (self.max_price - self.min_price) / mean_price

        chase_risk = 0.0
        denom = (atr_proxy * price_now) + 1e-9
        chase_risk = (price_now - vwap) / denom

        big_trade_inflow_ratio = (self.big_buy_amount / self.sum_amount) if self.sum_amount > 0 else 0.0
        big_trade_outflow_ratio = (self.big_sell_amount / self.sum_amount) if self.sum_amount > 0 else 0.0
        # 买卖金额比：down_amount 可能为0（短窗内全涨），做裁剪避免爆炸
        buy_sell_amount_ratio = (self.up_amount + 1e-6) / (self.down_amount + 1e-6) if self.sum_amount > 0 else 1.0
        buy_sell_amount_ratio = float(max(0.01, min(100.0, buy_sell_amount_ratio)))

        # breakout proxy: how close current is to window max; and how often near max
        breakout_strength = 0.0
        if self.max_price > 0 and self.max_price > -math.inf:
            breakout_strength = price_now / self.max_price

        pullback_pct = 0.0
        pullback_speed = 0.0
        if self.peak_price > 0 and self.peak_price > -math.inf:
            pullback_pct = (price_now - self.peak_price) / self.peak_price
            if self.peak_time is not None:
                # 同一时间多笔会导致dt≈0，引入最小dt并裁剪
                dt = max((now - self.peak_time).total_seconds(), 0.5)
                pullback_speed = pullback_pct / dt
                pullback_speed = float(max(-0.05, min(0.05, pullback_speed)))  # 每秒回落/回升幅度裁剪到±5%

        pulse_intensity = 0.0
        if len(self.recent3) == 3:
            a, b, c = self.recent3[0], self.recent3[1], self.recent3[2]
            dt = (c.t - a.t).total_seconds()
            if dt < 1.0 and a.is_big and b.is_big and c.is_big and a.is_up and b.is_up and c.is_up:
                pulse_intensity = 1.0

        return {
            'time': now,
            'current_price': price_now,
            'price_momentum_10s': float(momentum_10s),
            'acceleration_10s': float(accel_10s),
            'breakout_strength': float(breakout_strength),
            'big_trade_inflow_ratio': float(big_trade_inflow_ratio),
            'big_trade_outflow_ratio': float(big_trade_outflow_ratio),
            'buy_sell_amount_ratio': float(buy_sell_amount_ratio),
            'volume_cv': float(volume_cv),
            'vwap': float(vwap),
            'atr_proxy': float(atr_proxy),
            'chase_risk': float(chase_risk),
            'pullback_pct': float(pullback_pct),
            'pullback_speed': float(pullback_speed),
            'trade_speed': float(trade_speed),
            'pulse_intensity': float(pulse_intensity),
            'points': n,
        }


class L2FactorEngine:
    def __init__(self, big_amount_threshold: float = 500000.0):
        self.win20 = RollingWindow(20, big_amount_threshold=big_amount_threshold)
        self.win40 = RollingWindow(40, big_amount_threshold=big_amount_threshold)

    def update(self, t: datetime, price: float, qty: float):
        self.win20.add_tick(t, price, qty)
        self.win40.add_tick(t, price, qty)

    def snapshot(self) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        return self.win20.snapshot(), self.win40.snapshot()


