#!/usr/bin/env python
# coding: utf-8
"""
批量生成 points 数据集（未来60秒大涨幅段 -> 买卖点 -> 点因子快照）

用于训练“全因子权重模型”：
- 每日选择TopN L2最活跃标的
- 对每个标的生成 intervals_*.tsv 与 points_*.tsv
- 支持断点续跑（已存在文件则跳过）

输出目录结构：
out_dir/
  points/points_{date}_{symbol}_h60.tsv
  intervals/intervals_{date}_{symbol}_h60.tsv
  progress.jsonl
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

import numpy as np
import pandas as pd
import yaml
import psycopg2

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.module6_trading.backend.optimized_state_machine import _normalize_db_config, DataLoader
from src.module6_trading.backend.l2_factor_engine import L2FactorEngine
from src.module6_trading.backend.l10_factor_engine import L10FactorEngine
from src.module6_trading.backend.l1_factor_engine import L1FactorEngine


def forward_max_return(series: pd.Series, horizon_s: int) -> pd.Series:
    s = series.astype(float)
    s_future = s.shift(-1)
    fwd_max = s_future[::-1].rolling(window=horizon_s, min_periods=horizon_s).max()[::-1]
    return (fwd_max - s) / s


def pick_topk_times(df_1s: pd.DataFrame, *, k: int, min_gap_seconds: int, min_ret: float) -> List[pd.Timestamp]:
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


def find_best_sell_in_window(l2_ticks: pd.DataFrame, buy_time: pd.Timestamp, horizon_s: int) -> Optional[pd.Timestamp]:
    end = buy_time + pd.Timedelta(seconds=horizon_s)
    start = buy_time + pd.Timedelta(seconds=1)
    sub = l2_ticks[(l2_ticks["time"] >= start) & (l2_ticks["time"] <= end)]
    if sub.empty:
        return None
    i = sub["price"].astype(float).idxmax()
    return pd.Timestamp(sub.loc[i, "time"])


def snapshots_at_times(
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
        eng2.update(t.to_pydatetime(), float(row.price), float(row.volume) if row.volume is not None else 1.0)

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


def get_dates(db: dict) -> List[str]:
    conn = psycopg2.connect(**db)
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT level1_date
                FROM market_data
                WHERE COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                ORDER BY level1_date ASC
                """
            )
            return [str(r[0]) for r in cur.fetchall()]
    finally:
        conn.close()


def get_top_symbols_by_l2(db: dict, date: str, top_n: int) -> List[str]:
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
                LIMIT %s
                """,
                (date, int(top_n)),
            )
            return [r[0] for r in cur.fetchall()]
    finally:
        conn.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="src/module6_trading/configs/module6_config.yaml")
    ap.add_argument("--out_dir", default="reports/backtest/points_dataset_h60")
    ap.add_argument("--start", default="")
    ap.add_argument("--end", default="")
    ap.add_argument("--max_days", type=int, default=0)
    ap.add_argument("--top_symbols", type=int, default=5)
    ap.add_argument("--horizon", type=int, default=60, choices=[20, 40, 60])
    ap.add_argument("--topk", type=int, default=20)
    ap.add_argument("--min_gap", type=int, default=10)
    ap.add_argument("--min_ret", type=float, default=0.02)
    ap.add_argument("--big_amount", type=float, default=500000.0)
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    db = _normalize_db_config(cfg["database"])
    loader = DataLoader(db)

    dates = get_dates(db)
    if args.start:
        dates = [d for d in dates if d >= args.start]
    if args.end:
        dates = [d for d in dates if d <= args.end]
    if args.max_days and len(dates) > args.max_days:
        dates = dates[-args.max_days :]

    out_dir = Path(args.out_dir)
    points_dir = out_dir / "points"
    intervals_dir = out_dir / "intervals"
    points_dir.mkdir(parents=True, exist_ok=True)
    intervals_dir.mkdir(parents=True, exist_ok=True)
    progress_path = out_dir / "progress.jsonl"

    for d in dates:
        syms = get_top_symbols_by_l2(db, d, int(args.top_symbols))
        for sym in syms:
            points_path = points_dir / f"points_{d}_{sym}_h{args.horizon}.tsv"
            intervals_path = intervals_dir / f"intervals_{d}_{sym}_h{args.horizon}.tsv"
            if points_path.exists() and intervals_path.exists():
                continue

            l2 = loader.load_l2_series(sym, d)
            if l2 is None or l2.empty:
                continue
            l2 = l2.sort_values("time")

            l2_1s = (
                l2.set_index("time")["price"]
                .astype(float)
                .resample("1s")
                .last()
                .dropna()
                .to_frame("price")
            )
            l2_1s["fwd_ret"] = forward_max_return(l2_1s["price"], int(args.horizon))
            buy_times = pick_topk_times(l2_1s, k=int(args.topk), min_gap_seconds=int(args.min_gap), min_ret=float(args.min_ret))

            intervals = []
            for bt in buy_times:
                if bt not in l2_1s.index:
                    continue
                st = find_best_sell_in_window(l2, bt, int(args.horizon))
                if st is None:
                    continue
                bp = float(l2_1s.loc[bt, "price"])
                sp = float(l2[l2["time"] >= st]["price"].iloc[0])
                if bp <= 0:
                    continue
                ret = (sp - bp) / bp
                if ret < float(args.min_ret):
                    continue
                intervals.append((pd.Timestamp(bt), pd.Timestamp(st), bp, sp, float(ret)))

            # 写空文件也要落，便于训练时可统计覆盖率
            df_int = pd.DataFrame([
                {"date": d, "symbol": sym, "buy_time": str(bt), "sell_time": str(st), "buy_price": bp, "sell_price": sp, "future_return": r, "seconds": float((st-bt).total_seconds())}
                for bt, st, bp, sp, r in intervals
            ])
            df_int.to_csv(intervals_path, sep="\t", index=False, encoding="utf-8")

            if not intervals:
                # 写空points
                pd.DataFrame(columns=["date", "symbol", "kind", "time", "interval_return"]).to_csv(points_path, sep="\t", index=False, encoding="utf-8")
                progress_path.open("a", encoding="utf-8").write(json.dumps({"date": d, "symbol": sym, "intervals": 0, "points": 0}, ensure_ascii=False) + "\n")
                continue

            l10 = loader.load_l10_series(sym, d)
            l1 = loader.load_l1_series(sym, d)
            point_times = []
            for bt, st, _, _, _ in intervals:
                point_times.append(bt)
                point_times.append(st)
            snaps = snapshots_at_times(l2, l10, l1, point_times, big_amount_threshold=float(args.big_amount))

            rows = []
            l2_keys = [
                "price_momentum_10s", "acceleration_10s", "breakout_strength",
                "big_trade_inflow_ratio", "big_trade_outflow_ratio", "buy_sell_amount_ratio",
                "vwap", "atr_proxy", "chase_risk",
                "pullback_pct", "pullback_speed", "trade_speed", "pulse_intensity",
            ]
            l10_keys = ["sell_wall_surge", "order_imbalance", "eat_order_speed", "wall_stability"]
            l1_keys = ["trend_slope", "volatility", "price_position"]

            def pick(prefix: str, snap: Dict[str, Any], keys: List[str], row: Dict[str, Any]):
                for k in keys:
                    row[f"{prefix}{k}"] = snap.get(k, "")

            for bt, st, _, _, r in intervals:
                for kind, t in (("BUY", bt), ("SELL", st)):
                    s = snaps.get(pd.Timestamp(t)) or {}
                    row = {"date": d, "symbol": sym, "kind": kind, "time": str(t), "interval_return": float(r)}
                    pick("T1_", (s.get("T1") or {}), l2_keys, row)
                    pick("T2_", (s.get("T2") or {}), l2_keys, row)
                    pick("T3_", (s.get("T3") or {}), l10_keys, row)
                    pick("T4_", (s.get("T4") or {}), l10_keys, row)
                    pick("T5_", (s.get("T5") or {}), l1_keys, row)
                    pick("T6_", (s.get("T6") or {}), l1_keys, row)
                    rows.append(row)

            pd.DataFrame(rows).to_csv(points_path, sep="\t", index=False, encoding="utf-8")
            progress_path.open("a", encoding="utf-8").write(json.dumps({"date": d, "symbol": sym, "intervals": len(intervals), "points": len(rows)}, ensure_ascii=False) + "\n")

    print(f"done. out_dir={out_dir}")


if __name__ == "__main__":
    main()


