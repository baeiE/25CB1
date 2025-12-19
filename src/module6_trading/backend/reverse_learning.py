#!/usr/bin/env python
# coding: utf-8
"""
逆向学习（只记录，不参与前向微调）：

标签定义（用户确认）：
- 基于回测真实买点时间 t_buy
- 在 [t_buy - w, t_buy + w]（默认w=3秒）内找一个时刻 t*
- 使未来X秒收益 (P(t*+X)-P(t*)) / P(t*) 最大
- 记录 t* 时刻的区间因子快照（T1/T2/L10/L1）以及该未来收益
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Any, List, Optional, Tuple
from datetime import timedelta

import numpy as np
import pandas as pd

from .l2_factor_engine import L2FactorEngine
from .l10_factor_engine import L10FactorEngine
from .l1_factor_engine import L1FactorEngine


@dataclass
class ReverseSample:
    buy_time: Any
    best_time: Any
    horizon_seconds: int
    best_future_return: float
    factors: Dict[str, Any]


def _find_price_at_or_after(df: pd.DataFrame, t) -> Optional[float]:
    """df需按time升序；返回time>=t的第一笔价格"""
    if df.empty:
        return None
    idx = df["time"].searchsorted(t, side="left")
    if idx >= len(df):
        return None
    return float(df["price"].iloc[idx])


def reverse_learn_for_day(
    symbol_l2: pd.DataFrame,
    symbol_l10: pd.DataFrame,
    symbol_l1: pd.DataFrame,
    buy_times: List,
    horizon_seconds: int = 20,
    window_seconds: int = 3,
    big_amount_threshold: float = 500000.0,
) -> Dict[str, Any]:
    """
    返回：
    - samples: 每个买点一个样本（best_time、best_future_return、因子快照）
    - summary: 每个因子在样本中的统计量（p10/p50/p90/mean）
    """
    if symbol_l2.empty or not buy_times:
        return {"samples": [], "summary": {}}

    l2 = symbol_l2.sort_values("time").reset_index(drop=True)
    l10 = symbol_l10.sort_values("time").reset_index(drop=True) if (symbol_l10 is not None and not symbol_l10.empty) else pd.DataFrame()
    l1 = symbol_l1.sort_values("time").reset_index(drop=True) if (symbol_l1 is not None and not symbol_l1.empty) else pd.DataFrame()

    # 预生成候选时刻集合：买点±w秒内的逐笔时刻
    candidates = set()
    for bt in buy_times:
        start = bt - timedelta(seconds=window_seconds)
        end = bt + timedelta(seconds=window_seconds)
        sub = l2[(l2["time"] >= start) & (l2["time"] <= end)]
        for t in sub["time"].tolist():
            candidates.add(t)
    if not candidates:
        return {"samples": [], "summary": {}}

    # 先计算每个候选时刻的未来收益，并为每个buy_time选最佳
    cand_list = sorted(candidates)
    cand_ret: Dict[Any, float] = {}
    for t0 in cand_list:
        p0 = _find_price_at_or_after(l2, t0)
        p1 = _find_price_at_or_after(l2, t0 + timedelta(seconds=horizon_seconds))
        if p0 is None or p1 is None or p0 <= 0:
            cand_ret[t0] = float("-inf")
        else:
            cand_ret[t0] = float((p1 - p0) / p0)

    best_times: List[Tuple[Any, Any, float]] = []
    for bt in buy_times:
        start = bt - timedelta(seconds=window_seconds)
        end = bt + timedelta(seconds=window_seconds)
        # 该buy对应的候选
        local = [t for t in cand_list if start <= t <= end]
        if not local:
            continue
        t_star = max(local, key=lambda t: cand_ret.get(t, float("-inf")))
        r_star = cand_ret.get(t_star, float("-inf"))
        if r_star == float("-inf"):
            continue
        best_times.append((bt, t_star, r_star))

    if not best_times:
        return {"samples": [], "summary": {}}

    # 单次回放逐笔，遇到best_time就取因子快照（同时推进L10/L1）
    target_times = {t for _, t, _ in best_times}
    samples: List[ReverseSample] = []

    l2_eng = L2FactorEngine(big_amount_threshold=big_amount_threshold)
    l10_eng = L10FactorEngine()
    l1_eng = L1FactorEngine()
    i10 = 0
    i1 = 0

    # 固定输出字段
    def pack(t1, t2, t3, t4, t5, t6):
        return {
            "T1": dict(t1 or {}),
            "T2": dict(t2 or {}),
            "T3": dict(t3 or {}),
            "T4": dict(t4 or {}),
            "T5": dict(t5 or {}),
            "T6": dict(t6 or {}),
        }

    # map best_time -> (buy_time, ret)
    info = {t: (bt, rr) for bt, t, rr in best_times}

    for row in l2.itertuples(index=False):
        t = row.time
        l2_eng.update(t, float(row.price), float(row.volume) if row.volume is not None else 1.0)

        # 推进L10/L1到当前t
        if not l10.empty:
            while i10 < len(l10) and l10["time"].iloc[i10] <= t:
                r10 = l10.iloc[i10]
                l10_eng.update(
                    r10["time"],
                    float(getattr(r10, "bid1_quantity", 0) or 0),
                    float(getattr(r10, "ask1_quantity", 0) or 0),
                    float(getattr(r10, "bid_total", 0) or 0),
                    float(getattr(r10, "ask_total", 0) or 0),
                )
                i10 += 1
        if not l1.empty:
            while i1 < len(l1) and l1["time"].iloc[i1] <= t:
                r1 = l1.iloc[i1]
                l1_eng.update(r1["time"], float(r1["price"]), float(getattr(r1, "volume", 0) or 0))
                i1 += 1

        if t in target_times:
            bt, rr = info[t]
            t1, t2 = l2_eng.snapshot()
            t3, t4 = l10_eng.snapshot()
            t5, t6 = l1_eng.snapshot()
            samples.append(
                ReverseSample(
                    buy_time=bt,
                    best_time=t,
                    horizon_seconds=int(horizon_seconds),
                    best_future_return=float(rr),
                    factors=pack(t1, t2, t3, t4, t5, t6),
                )
            )

    # summary：对每个因子做分位数/均值（只针对T1/T2/L10/L1常用字段）
    flat: Dict[str, List[float]] = {}
    for s in samples:
        for interval_key, snap in s.factors.items():
            for k, v in (snap or {}).items():
                if isinstance(v, (int, float)) and np.isfinite(v):
                    flat.setdefault(f"{interval_key}.{k}", []).append(float(v))

    summary: Dict[str, Any] = {}
    for k, vals in flat.items():
        if not vals:
            continue
        arr = np.array(vals, dtype=float)
        summary[k] = {
            "n": int(len(arr)),
            "mean": float(arr.mean()),
            "p10": float(np.quantile(arr, 0.10)),
            "p50": float(np.quantile(arr, 0.50)),
            "p90": float(np.quantile(arr, 0.90)),
        }

    # samples序列化
    samples_out = []
    for s in samples:
        samples_out.append({
            "buy_time": str(s.buy_time),
            "best_time": str(s.best_time),
            "horizon_seconds": s.horizon_seconds,
            "best_future_return": s.best_future_return,
            "factors": s.factors,
        })

    return {
        "label": {
            "type": "max_future_return_near_buy",
            "window_seconds": int(window_seconds),
            "horizon_seconds": int(horizon_seconds),
        },
        "samples": samples_out,
        "summary": summary,
    }


