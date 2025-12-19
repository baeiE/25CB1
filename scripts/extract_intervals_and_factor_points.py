#!/usr/bin/env python
# coding: utf-8
"""
先区间提取，再在关键点取因子快照（快版工作流）

用户确认：未来窗口 X = 60 秒

流程：
1) 从L2逐笔数据构造“候选买点”：按1秒重采样（last price），计算 forward_max_return_60s
2) 选择 forward_max_return_60s 最大的TopK点作为“上涨区间买点”（并做最小间隔去重）
3) 对每个买点，在未来60秒内找最高价的时间作为卖点，得到上涨区间 [buy, sell]
4) 仅在 buy/sell 两个时刻取区间因子快照（T1/T2/L10/L1），输出点表

输出：
- intervals.tsv：每个区间的 buy/sell/收益/跨度
- points.tsv：buy/sell点对应的T1/T2/T3/T4/T5/T6因子快照（用于核对/后续学习）
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

import numpy as np
import pandas as pd
import yaml

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.module6_trading.backend.optimized_state_machine import _normalize_db_config, DataLoader
from src.module6_trading.backend.l2_factor_engine import L2FactorEngine
from src.module6_trading.backend.l10_factor_engine import L10FactorEngine
from src.module6_trading.backend.l1_factor_engine import L1FactorEngine


@dataclass
class Interval:
    buy_time: pd.Timestamp
    sell_time: pd.Timestamp
    buy_price: float
    sell_price: float
    future_return: float
    seconds: float


def _choose_default_symbol(db: dict, date: str) -> str:
    import psycopg2
    conn = psycopg2.connect(**db)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT level2_symbol, COUNT(*) AS n
                FROM market_data
                WHERE level1_date=%s AND level3_type='L2' AND trade_price>0
                GROUP BY level2_symbol
                ORDER BY n DESC
                LIMIT 1
                """,
                (date,),
            )
            row = cur.fetchone()
            if not row:
                raise RuntimeError(f"date={date} no L2 data")
            return row[0]
    finally:
        conn.close()


def _forward_max_return(series: pd.Series, horizon_s: int) -> pd.Series:
    """
    series为1s索引的price；
    forward return 使用“未来horizon秒内的最大价格（不含当前秒）”：
      fwd_max[t] = max(price[t+1 ... t+horizon])
      ret[t] = (fwd_max[t] - price[t]) / price[t]
    """
    s = series.astype(float)
    s_future = s.shift(-1)
    fwd_max = s_future[::-1].rolling(window=horizon_s, min_periods=horizon_s).max()[::-1]
    return (fwd_max - s) / s


def _pick_topk_times(
    df_1s: pd.DataFrame,
    *,
    k: int,
    min_gap_seconds: int,
    min_ret: float,
) -> List[pd.Timestamp]:
    cand = df_1s.dropna(subset=["fwd_ret"]).copy()
    cand = cand[cand["fwd_ret"] >= min_ret]
    cand = cand.sort_values("fwd_ret", ascending=False)
    picked: List[pd.Timestamp] = []
    for t in cand.index:
        if len(picked) >= k:
            break
        ok = True
        for pt in picked:
            if abs((pd.Timestamp(t) - pt).total_seconds()) < min_gap_seconds:
                ok = False
                break
        if ok:
            picked.append(pd.Timestamp(t))
    return picked


def _find_best_sell_in_window(
    l2_ticks: pd.DataFrame,
    buy_time: pd.Timestamp,
    horizon_s: int,
) -> Optional[Tuple[pd.Timestamp, float]]:
    end = buy_time + pd.Timedelta(seconds=horizon_s)
    start = buy_time + pd.Timedelta(seconds=1)
    sub = l2_ticks[(l2_ticks["time"] >= start) & (l2_ticks["time"] <= end)]
    if sub.empty:
        return None
    i = sub["price"].astype(float).idxmax()
    return pd.Timestamp(sub.loc[i, "time"]), float(sub.loc[i, "price"])


def _snapshots_at_times(
    l2: pd.DataFrame,
    l10: pd.DataFrame,
    l1: pd.DataFrame,
    times: List[pd.Timestamp],
    big_amount_threshold: float,
) -> Dict[pd.Timestamp, Dict[str, Any]]:
    times = sorted(pd.Timestamp(t) for t in times)
    if not times:
        return {}
    l2 = l2.sort_values("time").reset_index(drop=True)
    l10 = l10.sort_values("time").reset_index(drop=True) if (l10 is not None and not l10.empty) else pd.DataFrame()
    l1 = l1.sort_values("time").reset_index(drop=True) if (l1 is not None and not l1.empty) else pd.DataFrame()

    eng2 = L2FactorEngine(big_amount_threshold=big_amount_threshold)
    eng10 = L10FactorEngine()
    eng1 = L1FactorEngine()

    i10 = 0
    i1 = 0

    out: Dict[pd.Timestamp, Dict[str, Any]] = {}
    ti = 0
    target = times[ti]

    for row in l2.itertuples(index=False):
        t = pd.Timestamp(row.time)
        price = float(row.price)
        vol = float(row.volume) if row.volume is not None else 1.0
        eng2.update(t.to_pydatetime(), price, vol)

        if not l10.empty:
            while i10 < len(l10) and pd.Timestamp(l10["time"].iloc[i10]) <= t:
                r10 = l10.iloc[i10]
                eng10.update(
                    pd.Timestamp(r10["time"]).to_pydatetime(),
                    float(getattr(r10, "bid1_quantity", 0) or 0),
                    float(getattr(r10, "ask1_quantity", 0) or 0),
                    float(getattr(r10, "bid_total", 0) or 0),
                    float(getattr(r10, "ask_total", 0) or 0),
                )
                i10 += 1

        if not l1.empty:
            while i1 < len(l1) and pd.Timestamp(l1["time"].iloc[i1]) <= t:
                r1 = l1.iloc[i1]
                eng1.update(pd.Timestamp(r1["time"]).to_pydatetime(), float(r1["price"]), float(getattr(r1, "volume", 0) or 0))
                i1 += 1

        while t >= target:
            t1, t2 = eng2.snapshot()
            t3, t4 = eng10.snapshot()
            t5, t6 = eng1.snapshot()
            out[target] = {"T1": t1, "T2": t2, "T3": t3, "T4": t4, "T5": t5, "T6": t6}
            ti += 1
            if ti >= len(times):
                return out
            target = times[ti]

    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="src/module6_trading/configs/module6_config.yaml")
    ap.add_argument("--date", required=True)
    ap.add_argument("--symbol", default="")
    ap.add_argument("--horizon", type=int, default=60, choices=[20, 40, 60])
    ap.add_argument("--topk", type=int, default=20, help="选多少个上涨区间（按fwd_ret排序）")
    ap.add_argument("--min_gap", type=int, default=10, help="买点最小间隔秒数（去重）")
    ap.add_argument("--min_ret", type=float, default=0.02, help="最小未来收益阈值（过滤弱信号，默认抓>=2%%的大涨幅段）")
    ap.add_argument("--big_amount", type=float, default=500000.0)
    ap.add_argument("--out_dir", default="reports/backtest/interval_extract")
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    db = _normalize_db_config(cfg["database"])
    loader = DataLoader(db)

    date = args.date
    sym = args.symbol.strip() or _choose_default_symbol(db, date)

    l2 = loader.load_l2_series(sym, date)
    if l2.empty:
        raise RuntimeError(f"{date} {sym} L2 empty")
    l2 = l2.sort_values("time")

    l2_1s = (
        l2.set_index("time")["price"]
        .astype(float)
        .resample("1s")
        .last()
        .dropna()
        .to_frame("price")
    )
    l2_1s["fwd_ret"] = _forward_max_return(l2_1s["price"], args.horizon)

    buy_times = _pick_topk_times(l2_1s, k=int(args.topk), min_gap_seconds=int(args.min_gap), min_ret=float(args.min_ret))

    intervals: List[Interval] = []
    for bt in buy_times:
        if bt not in l2_1s.index:
            continue
        buy_price = float(l2_1s.loc[bt, "price"])
        sell = _find_best_sell_in_window(l2, bt, args.horizon)
        if not sell:
            continue
        st, sell_price = sell
        if buy_price <= 0:
            continue
        ret = (sell_price - buy_price) / buy_price
        if ret < float(args.min_ret):
            continue
        intervals.append(
            Interval(
                buy_time=pd.Timestamp(bt),
                sell_time=pd.Timestamp(st),
                buy_price=float(buy_price),
                sell_price=float(sell_price),
                future_return=float(ret),
                seconds=float((pd.Timestamp(st) - pd.Timestamp(bt)).total_seconds()),
            )
        )

    l10 = loader.load_l10_series(sym, date)
    l1 = loader.load_l1_series(sym, date)

    point_times = []
    for itv in intervals:
        point_times.append(itv.buy_time)
        point_times.append(itv.sell_time)
    snaps = _snapshots_at_times(l2, l10, l1, point_times, big_amount_threshold=float(args.big_amount))

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    intervals_path = out_dir / f"intervals_{date}_{sym}_h{args.horizon}.tsv"
    points_path = out_dir / f"points_{date}_{sym}_h{args.horizon}.tsv"

    df_int = pd.DataFrame(
        [
            {
                "date": date,
                "symbol": sym,
                "buy_time": str(i.buy_time),
                "sell_time": str(i.sell_time),
                "buy_price": i.buy_price,
                "sell_price": i.sell_price,
                "future_return": i.future_return,
                "seconds": i.seconds,
            }
            for i in intervals
        ]
    )
    df_int.to_csv(intervals_path, sep="\t", index=False, encoding="utf-8")

    rows = []
    for itv in intervals:
        for kind, t in (("BUY", itv.buy_time), ("SELL", itv.sell_time)):
            s = snaps.get(pd.Timestamp(t)) or {}
            row = {
                "date": date,
                "symbol": sym,
                "kind": kind,
                "time": str(t),
                "interval_return": float(itv.future_return),
            }

            def pick(prefix: str, snap: Dict[str, Any], keys: List[str]):
                for k in keys:
                    row[f"{prefix}{k}"] = snap.get(k, "")

            l2_keys = [
                "price_momentum_10s", "acceleration_10s", "breakout_strength",
                "big_trade_inflow_ratio", "big_trade_outflow_ratio", "buy_sell_amount_ratio",
                "vwap", "atr_proxy", "chase_risk",
                "pullback_pct", "pullback_speed", "trade_speed", "pulse_intensity",
            ]
            l10_keys = ["sell_wall_surge", "order_imbalance", "eat_order_speed", "wall_stability"]
            l1_keys = ["trend_slope", "volatility", "price_position"]

            pick("T1_", (s.get("T1") or {}), l2_keys)
            pick("T2_", (s.get("T2") or {}), l2_keys)
            pick("T3_", (s.get("T3") or {}), l10_keys)
            pick("T4_", (s.get("T4") or {}), l10_keys)
            pick("T5_", (s.get("T5") or {}), l1_keys)
            pick("T6_", (s.get("T6") or {}), l1_keys)
            rows.append(row)

    pd.DataFrame(rows).to_csv(points_path, sep="\t", index=False, encoding="utf-8")

    print(f"symbol={sym} date={date} horizon={args.horizon}s intervals={len(df_int)}")
    print(f"wrote: {intervals_path}")
    print(f"wrote: {points_path}")


if __name__ == "__main__":
    main()


