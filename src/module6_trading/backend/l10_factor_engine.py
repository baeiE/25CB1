#!/usr/bin/env python
# coding: utf-8
"""
L10(十档盘口)增量因子引擎

用于多区间：
- T3: 120s
- T4: 300s

输入：按时间排序的盘口快照（至少包含 bid1_quantity/ask1_quantity，可选 bid_total/ask_total）
输出：窗口快照指标（按用户定义近似）：
- eat_order_speed: ask1_quantity 的负向变化事件/秒（卖一厚度减少速度）
- wall_stability: bid1_quantity 波动率(标准差/均值)
- sell_wall_surge: ask_total 或 ask1_quantity 的突增强度（用于“卖墙突增”代理）
- order_imbalance: (bid_total-ask_total)/(bid_total+ask_total)
"""

from __future__ import annotations

from dataclasses import dataclass
from collections import deque
from datetime import datetime, timedelta
from typing import Deque, Dict, Any, Optional

import math
import numpy as np


@dataclass
class BookSnap:
    t: datetime
    bid1_qty: float
    ask1_qty: float
    bid_total: float
    ask_total: float


class L10RollingWindow:
    def __init__(self, seconds: int):
        self.seconds = int(seconds)
        self.snaps: Deque[BookSnap] = deque()
        self.last_ask1: Optional[float] = None
        self.ask1_decrease_events = 0
        self.ask_total_prev: Optional[float] = None
        self.max_ask_total_jump = 0.0

    def _expire(self, now: datetime):
        start = now - timedelta(seconds=self.seconds)
        changed = False
        while self.snaps and self.snaps[0].t < start:
            self.snaps.popleft()
            changed = True
        if changed:
            # 过期后重新计算事件与跳变（窗口短，重算成本可接受）
            self._recompute_events()

    def _recompute_events(self):
        self.ask1_decrease_events = 0
        self.max_ask_total_jump = 0.0
        prev_ask1 = None
        prev_ask_total = None
        for s in self.snaps:
            if prev_ask1 is not None and s.ask1_qty < prev_ask1:
                self.ask1_decrease_events += 1
            if prev_ask_total is not None:
                self.max_ask_total_jump = max(self.max_ask_total_jump, s.ask_total - prev_ask_total)
            prev_ask1 = s.ask1_qty
            prev_ask_total = s.ask_total

    def add_snapshot(self, t: datetime, bid1_qty: float, ask1_qty: float, bid_total: float, ask_total: float):
        bid1_qty = float(bid1_qty or 0.0)
        ask1_qty = float(ask1_qty or 0.0)
        bid_total = float(bid_total or 0.0)
        ask_total = float(ask_total or 0.0)

        snap = BookSnap(t=t, bid1_qty=bid1_qty, ask1_qty=ask1_qty, bid_total=bid_total, ask_total=ask_total)
        self.snaps.append(snap)

        # 增量更新事件
        if self.last_ask1 is not None and ask1_qty < self.last_ask1:
            self.ask1_decrease_events += 1
        self.last_ask1 = ask1_qty

        if self.ask_total_prev is not None:
            self.max_ask_total_jump = max(self.max_ask_total_jump, ask_total - self.ask_total_prev)
        self.ask_total_prev = ask_total

        self._expire(t)

    def snapshot(self) -> Dict[str, Any]:
        if not self.snaps:
            return {}
        now = self.snaps[-1].t
        start = now - timedelta(seconds=self.seconds)
        dur = max((now - start).total_seconds(), 1e-9)

        bid1 = np.array([s.bid1_qty for s in self.snaps], dtype=float)
        ask1 = np.array([s.ask1_qty for s in self.snaps], dtype=float)
        bid_total = float(self.snaps[-1].bid_total)
        ask_total = float(self.snaps[-1].ask_total)

        mean_bid1 = float(bid1.mean()) if len(bid1) else 0.0
        std_bid1 = float(bid1.std()) if len(bid1) else 0.0
        wall_stability = (std_bid1 / mean_bid1) if mean_bid1 > 0 else 0.0

        eat_order_speed = float(self.ask1_decrease_events / dur)
        # 卖墙突增：ask_total正向跳变（按数量，后续可乘价格近似金额）
        sell_wall_surge = float(max(0.0, self.max_ask_total_jump) / max(ask_total, 1.0))

        denom = bid_total + ask_total
        order_imbalance = float((bid_total - ask_total) / denom) if denom > 0 else 0.0

        return {
            'time': now,
            'bid1_qty': float(self.snaps[-1].bid1_qty),
            'ask1_qty': float(self.snaps[-1].ask1_qty),
            'bid_total': bid_total,
            'ask_total': ask_total,
            'eat_order_speed': eat_order_speed,
            'wall_stability': wall_stability,
            'sell_wall_surge': sell_wall_surge,
            'order_imbalance': order_imbalance,
            'points': len(self.snaps)
        }


class L10FactorEngine:
    def __init__(self):
        self.win120 = L10RollingWindow(120)
        self.win300 = L10RollingWindow(300)

    def update(self, t: datetime, bid1_qty: float, ask1_qty: float, bid_total: float, ask_total: float):
        self.win120.add_snapshot(t, bid1_qty, ask1_qty, bid_total, ask_total)
        self.win300.add_snapshot(t, bid1_qty, ask1_qty, bid_total, ask_total)

    def snapshot(self):
        return self.win120.snapshot(), self.win300.snapshot()


