#!/usr/bin/env python
# coding: utf-8
"""
L1聚合行情增量因子引擎

用于多区间：
- T5: 480s
- T6: 900s

输入：按时间排序的L1行情点（time, price, volume）
输出：
- trend_slope: 价格线性回归斜率/均价（趋势强度）
- volatility: std(return)（波动）
- price_position: (P_now - low)/(high-low)
"""

from __future__ import annotations

from dataclasses import dataclass
from collections import deque
from datetime import datetime, timedelta
from typing import Deque, Dict, Any

import math
import numpy as np


@dataclass
class L1Point:
    t: datetime
    price: float
    vol: float


class L1RollingWindow:
    def __init__(self, seconds: int):
        self.seconds = int(seconds)
        self.points: Deque[L1Point] = deque()

    def _expire(self, now: datetime):
        start = now - timedelta(seconds=self.seconds)
        while self.points and self.points[0].t < start:
            self.points.popleft()

    def add(self, t: datetime, price: float, vol: float):
        self.points.append(L1Point(t=t, price=float(price), vol=float(vol or 0.0)))
        self._expire(t)

    def snapshot(self) -> Dict[str, Any]:
        if not self.points:
            return {}
        now = self.points[-1].t
        prices = np.array([p.price for p in self.points], dtype=float)

        mean_p = float(prices.mean()) if len(prices) else 0.0
        high = float(prices.max()) if len(prices) else 0.0
        low = float(prices.min()) if len(prices) else 0.0
        pos = (prices[-1] - low) / (high - low) if high > low else 0.5

        # return volatility
        rets = np.diff(prices) / prices[:-1] if len(prices) > 2 else np.array([], dtype=float)
        volat = float(np.std(rets)) if len(rets) else 0.0

        # slope / mean
        slope_norm = 0.0
        if len(prices) >= 5 and mean_p > 0:
            x = np.arange(len(prices), dtype=float)
            slope = np.polyfit(x, prices, 1)[0]
            slope_norm = float(slope / mean_p)

        return {
            'time': now,
            'current_price': float(prices[-1]),
            'trend_slope': slope_norm,
            'volatility': volat,
            'price_position': float(pos),
            'points': len(self.points)
        }


class L1FactorEngine:
    def __init__(self):
        self.win480 = L1RollingWindow(480)
        self.win900 = L1RollingWindow(900)

    def update(self, t: datetime, price: float, vol: float):
        self.win480.add(t, price, vol)
        self.win900.add(t, price, vol)

    def snapshot(self):
        return self.win480.snapshot(), self.win900.snapshot()


