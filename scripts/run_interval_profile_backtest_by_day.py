#!/usr/bin/env python
# coding: utf-8
"""
多日批量：区间提取(大涨幅段) -> 买卖点因子快照(points) -> 画像(profile)回测 -> 输出按日收益表

默认配置：
- horizon=60s（用户确认）
- min_ret=2%（抓大涨幅段）

用法：
python scripts/run_interval_profile_backtest_by_day.py --start 2025-12-09 --end 2025-12-12
python scripts/run_interval_profile_backtest_by_day.py --max_days 10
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


def choose_default_symbol(db: dict, date: str) -> str:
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


def forward_max_return(series: pd.Series, horizon_s: int) -> pd.Series:
    s = series.astype(float)
    s_future = s.shift(-1)
    fwd_max = s_future[::-1].rolling(window=horizon_s, min_periods=horizon_s).max()[::-1]
    return (fwd_max - s) / s


def pick_topk_times(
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


def find_best_sell_in_window(l2_ticks: pd.DataFrame, buy_time: pd.Timestamp, horizon_s: int) -> Optional[Tuple[pd.Timestamp, float]]:
    end = buy_time + pd.Timedelta(seconds=horizon_s)
    start = buy_time + pd.Timedelta(seconds=1)
    sub = l2_ticks[(l2_ticks["time"] >= start) & (l2_ticks["time"] <= end)]
    if sub.empty:
        return None
    i = sub["price"].astype(float).idxmax()
    return pd.Timestamp(sub.loc[i, "time"]), float(sub.loc[i, "price"])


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


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def robust_scale_fit(X: np.ndarray):
    med = np.nanmedian(X, axis=0)
    p25 = np.nanpercentile(X, 25, axis=0)
    p75 = np.nanpercentile(X, 75, axis=0)
    iqr = np.maximum(p75 - p25, 1e-9)
    return med, iqr


def robust_scale_apply(X: np.ndarray, med: np.ndarray, iqr: np.ndarray):
    return (X - med) / iqr


def profile_backtest_day(
    loader: DataLoader,
    date: str,
    symbol: str,
    points_df: pd.DataFrame,
    *,
    buy_th: float,
    sell_th: float,
    margin: float,
    buy_exit_th: float,
    min_hold_seconds: int,
    fee: float,
    big_amount: float,
) -> float:
    pts_buy = points_df[points_df["kind"] == "BUY"].copy()
    pts_sell = points_df[points_df["kind"] == "SELL"].copy()
    if pts_buy.empty or pts_sell.empty:
        return 0.0

    feat_cols = [c for c in points_df.columns if c.startswith(("T1_", "T2_", "T3_", "T4_", "T5_", "T6_"))]
    if not feat_cols:
        return 0.0

    X_all = points_df[feat_cols].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    med, iqr = robust_scale_fit(X_all)

    Xb = robust_scale_apply(pts_buy[feat_cols].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float), med, iqr)
    Xs = robust_scale_apply(pts_sell[feat_cols].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float), med, iqr)
    buy_proto = np.nanmean(Xb, axis=0)
    sell_proto = np.nanmean(Xs, axis=0)

    l2 = loader.load_l2_series(symbol, date).sort_values("time")
    if l2.empty:
        return 0.0
    l10 = loader.load_l10_series(symbol, date)
    l1 = loader.load_l1_series(symbol, date)
    if l10 is not None and not l10.empty:
        l10 = l10.sort_values("time")
    if l1 is not None and not l1.empty:
        l1 = l1.sort_values("time")

    eng2 = L2FactorEngine(big_amount_threshold=float(big_amount))
    eng10 = L10FactorEngine()
    eng1 = L1FactorEngine()
    i10 = 0
    i1 = 0

    cash = 1.0
    pos = 0.0
    entry_time = None
    last_sec = None

    for row in l2.itertuples(index=False):
        t = pd.Timestamp(row.time)
        price = float(row.price)
        vol = float(row.volume) if row.volume is not None else 1.0
        eng2.update(t.to_pydatetime(), price, vol)

        if l10 is not None and not l10.empty:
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

        if l1 is not None and not l1.empty:
            while i1 < len(l1) and pd.Timestamp(l1["time"].iloc[i1]) <= t:
                r1 = l1.iloc[i1]
                eng1.update(pd.Timestamp(r1["time"]).to_pydatetime(), float(r1["price"]), float(getattr(r1, "volume", 0) or 0))
                i1 += 1

        sec = t.floor("s")
        if last_sec is None:
            last_sec = sec
        if sec == last_sec:
            continue
        last_sec = sec

        t1, t2 = eng2.snapshot()
        t3, t4 = eng10.snapshot()
        t5, t6 = eng1.snapshot()
        snap = {
            **{f"T1_{k}": v for k, v in (t1 or {}).items()},
            **{f"T2_{k}": v for k, v in (t2 or {}).items()},
            **{f"T3_{k}": v for k, v in (t3 or {}).items()},
            **{f"T4_{k}": v for k, v in (t4 or {}).items()},
            **{f"T5_{k}": v for k, v in (t5 or {}).items()},
            **{f"T6_{k}": v for k, v in (t6 or {}).items()},
        }
        x = np.array([float(snap.get(c, 0.0) or 0.0) for c in feat_cols], dtype=float)
        x = robust_scale_apply(x[None, :], med, iqr)[0]
        sim_buy = cosine(x, buy_proto)
        sim_sell = cosine(x, sell_proto)

        if pos == 0.0:
            if sim_buy >= buy_th and (sim_buy - sim_sell) >= margin:
                cash_after_fee = cash * (1.0 - fee)
                pos = cash_after_fee / price
                cash = 0.0
                entry_time = t
        else:
            hold_ok = True
            if entry_time is not None:
                hold_ok = (t - entry_time).total_seconds() >= int(min_hold_seconds)
            if hold_ok and (sim_sell >= sell_th or sim_buy <= buy_exit_th):
                cash = pos * price * (1.0 - fee)
                pos = 0.0

    if pos != 0.0:
        price = float(l2["price"].iloc[-1])
        cash = pos * price * (1.0 - fee)
        pos = 0.0

    return float(cash - 1.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="src/module6_trading/configs/module6_config.yaml")
    ap.add_argument("--start", default="")
    ap.add_argument("--end", default="")
    ap.add_argument("--max_days", type=int, default=0)
    ap.add_argument("--symbol", default="", help="指定单标；不填则每日自动选L2最多的标的")
    ap.add_argument("--horizon", type=int, default=60, choices=[20, 40, 60])
    ap.add_argument("--topk", type=int, default=20)
    ap.add_argument("--min_gap", type=int, default=10)
    ap.add_argument("--min_ret", type=float, default=0.02)
    ap.add_argument("--big_amount", type=float, default=500000.0)
    ap.add_argument("--buy_th", type=float, default=0.65)
    ap.add_argument("--sell_th", type=float, default=0.65)
    ap.add_argument("--margin", type=float, default=0.05)
    ap.add_argument("--buy_exit_th", type=float, default=0.35)
    ap.add_argument("--min_hold_seconds", type=int, default=3)
    ap.add_argument("--fee", type=float, default=0.0002)
    ap.add_argument("--out_dir", default="reports/backtest/interval_profile_by_day")
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    db = _normalize_db_config(cfg["database"])
    loader = DataLoader(db)

    # dates
    import psycopg2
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
            dates = [str(r[0]) for r in cur.fetchall()]
    finally:
        conn.close()

    if args.start:
        dates = [d for d in dates if d >= args.start]
    if args.end:
        dates = [d for d in dates if d <= args.end]
    if args.max_days and len(dates) > args.max_days:
        dates = dates[-args.max_days :]

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "daily.tsv"
    lines = ["date\tsymbol\tintervals\tday_return"]

    for d in dates:
        sym = args.symbol.strip() or choose_default_symbol(db, d)

        l2 = loader.load_l2_series(sym, d)
        if l2.empty:
            lines.append(f"{d}\t{sym}\t0\t0.0")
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

        intervals: List[Interval] = []
        for bt in buy_times:
            if bt not in l2_1s.index:
                continue
            buy_price = float(l2_1s.loc[bt, "price"])
            sell = find_best_sell_in_window(l2, bt, int(args.horizon))
            if not sell:
                continue
            st, sell_price = sell
            if buy_price <= 0:
                continue
            ret = (sell_price - buy_price) / buy_price
            if ret < float(args.min_ret):
                continue
            intervals.append(Interval(pd.Timestamp(bt), pd.Timestamp(st), buy_price, sell_price, ret, float((pd.Timestamp(st) - pd.Timestamp(bt)).total_seconds())))

        if not intervals:
            lines.append(f"{d}\t{sym}\t0\t0.0")
            continue

        l10 = loader.load_l10_series(sym, d)
        l1 = loader.load_l1_series(sym, d)
        point_times = []
        for itv in intervals:
            point_times.append(itv.buy_time)
            point_times.append(itv.sell_time)
        snaps = snapshots_at_times(l2, l10, l1, point_times, big_amount_threshold=float(args.big_amount))

        rows = []
        for itv in intervals:
            for kind, t in (("BUY", itv.buy_time), ("SELL", itv.sell_time)):
                s = snaps.get(pd.Timestamp(t)) or {}
                row = {"kind": kind}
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
        points_df = pd.DataFrame(rows)

        day_ret = profile_backtest_day(
            loader,
            d,
            sym,
            points_df,
            buy_th=float(args.buy_th),
            sell_th=float(args.sell_th),
            margin=float(args.margin),
            buy_exit_th=float(args.buy_exit_th),
            min_hold_seconds=int(args.min_hold_seconds),
            fee=float(args.fee),
            big_amount=float(args.big_amount),
        )
        lines.append(f"{d}\t{sym}\t{len(intervals)}\t{day_ret:.6f}")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote: {out_path} rows={len(lines)-1}")


if __name__ == "__main__":
    main()


