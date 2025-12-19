#!/usr/bin/env python
# coding: utf-8
"""
用“买卖点因子特征”构建 profile，然后在整天上回测（快版验证）。

思路：
- 从 points.tsv 中取 BUY 行的因子向量 -> buy_proto
- 从 points.tsv 中取 SELL 行的因子向量 -> sell_proto
- 在当日逐笔上按秒评估因子快照，计算与 buy_proto/sell_proto 的余弦相似度
- 交易规则（单仓）：
    buy: sim_buy >= buy_th 且 sim_buy - sim_sell >= margin
    sell: sim_sell >= sell_th 或 sim_buy <= buy_exit_th

说明：
- 这是“用点特征回测”的最小闭环验证，用于检验因子画像是否有区分度
- 后续可以把 proto 替换为线性权重/分类器
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import List, Dict, Any

import numpy as np
import pandas as pd
import yaml

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.module6_trading.backend.optimized_state_machine import _normalize_db_config, DataLoader
from src.module6_trading.backend.l2_factor_engine import L2FactorEngine
from src.module6_trading.backend.l10_factor_engine import L10FactorEngine
from src.module6_trading.backend.l1_factor_engine import L1FactorEngine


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="src/module6_trading/configs/module6_config.yaml")
    ap.add_argument("--date", required=True)
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--points", required=True, help="points_*.tsv")
    ap.add_argument("--out", default="reports/backtest/profile_backtest.tsv")
    ap.add_argument("--buy_th", type=float, default=0.65)
    ap.add_argument("--sell_th", type=float, default=0.65)
    ap.add_argument("--margin", type=float, default=0.05)
    ap.add_argument("--buy_exit_th", type=float, default=0.35)
    ap.add_argument("--min_hold_seconds", type=int, default=3)
    ap.add_argument("--fee", type=float, default=0.0002)
    ap.add_argument("--big_amount", type=float, default=500000.0)
    args = ap.parse_args()

    pts = pd.read_csv(args.points, sep="\t")
    pts_buy = pts[pts["kind"] == "BUY"].copy()
    pts_sell = pts[pts["kind"] == "SELL"].copy()
    if pts_buy.empty or pts_sell.empty:
        raise RuntimeError("points file must contain BUY and SELL rows")

    # 选用的特征列：所有以T1_/T2_/T3_/T4_/T5_/T6_开头的数值列
    feat_cols: List[str] = []
    for c in pts.columns:
        if c.startswith(("T1_", "T2_", "T3_", "T4_", "T5_", "T6_")):
            feat_cols.append(c)
    if not feat_cols:
        raise RuntimeError("no feature columns found in points.tsv")

    X_all = pts[feat_cols].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    med, iqr = robust_scale_fit(X_all)

    Xb = robust_scale_apply(pts_buy[feat_cols].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float), med, iqr)
    Xs = robust_scale_apply(pts_sell[feat_cols].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float), med, iqr)
    buy_proto = np.nanmean(Xb, axis=0)
    sell_proto = np.nanmean(Xs, axis=0)

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    db = _normalize_db_config(cfg["database"])
    loader = DataLoader(db)

    l2 = loader.load_l2_series(args.symbol, args.date).sort_values("time")
    if l2.empty:
        raise RuntimeError("no L2 data")
    l10 = loader.load_l10_series(args.symbol, args.date)
    l1 = loader.load_l1_series(args.symbol, args.date)
    if l10 is not None and not l10.empty:
        l10 = l10.sort_values("time")
    if l1 is not None and not l1.empty:
        l1 = l1.sort_values("time")

    eng2 = L2FactorEngine(big_amount_threshold=float(args.big_amount))
    eng10 = L10FactorEngine()
    eng1 = L1FactorEngine()
    i10 = 0
    i1 = 0

    cash = 1.0
    pos = 0.0
    entry_price = 0.0
    entry_time = None

    rows: List[Dict[str, Any]] = []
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

        action = ""
        if pos == 0.0:
            if sim_buy >= args.buy_th and (sim_buy - sim_sell) >= args.margin:
                cash_after_fee = cash * (1.0 - args.fee)
                pos = cash_after_fee / price
                cash = 0.0
                entry_price = price
                entry_time = t
                action = "BUY"
        else:
            hold_ok = True
            if entry_time is not None:
                hold_ok = (t - entry_time).total_seconds() >= int(args.min_hold_seconds)
            if hold_ok and (sim_sell >= args.sell_th or sim_buy <= args.buy_exit_th):
                cash = pos * price * (1.0 - args.fee)
                pos = 0.0
                action = "SELL"

        equity = cash if pos == 0.0 else pos * price
        rows.append({
            "time": str(t),
            "price": price,
            "sim_buy": sim_buy,
            "sim_sell": sim_sell,
            "action": action,
            "equity": equity,
        })

    # EOD close
    if pos != 0.0:
        price = float(l2["price"].iloc[-1])
        cash = pos * price * (1.0 - args.fee)
        pos = 0.0

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out_path, sep="\t", index=False, encoding="utf-8")
    day_return = cash - 1.0
    print(f"date={args.date} symbol={args.symbol} day_return={day_return:.6f} wrote={out_path}")


if __name__ == "__main__":
    main()


