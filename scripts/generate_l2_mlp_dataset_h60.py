#!/usr/bin/env python
# coding: utf-8
"""
生成用于MLP训练的 L2 分类数据集（按秒抽样 + 未来60秒最大涨幅打标签）。

标签：
- y=1: future_max_ret_60s >= pos_ret（默认2%）
- y=0: future_max_ret_60s <= neg_ret（默认0.5%）
中间区域丢弃（避免噪声）

特征：
- 仅使用在线可算的 L2 因子（T1_/T2_），由 L2FactorEngine 生成

输出：
out_tsv: 每行一个(日期,标的,时间点)样本
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Dict, Any, List, Tuple

import numpy as np
import pandas as pd
import yaml
import psycopg2

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.module6_trading.backend.optimized_state_machine import _normalize_db_config, DataLoader
from src.module6_trading.backend.l2_factor_engine import L2FactorEngine


L2_KEYS = [
    "price_momentum_10s", "acceleration_10s", "breakout_strength",
    "big_trade_inflow_ratio", "big_trade_outflow_ratio", "buy_sell_amount_ratio",
    "vwap", "atr_proxy", "chase_risk",
    "pullback_pct", "pullback_speed", "trade_speed", "pulse_intensity",
]


def forward_max_return_1s(price_1s: pd.Series, horizon_s: int) -> pd.Series:
    s = price_1s.astype(float)
    s_future = s.shift(-1)
    fwd_max = s_future[::-1].rolling(window=horizon_s, min_periods=horizon_s).max()[::-1]
    return (fwd_max - s) / s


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
    ap.add_argument("--out_tsv", default="reports/backtest/mlp_dataset_h60_l2.tsv")
    ap.add_argument("--start", default="")
    ap.add_argument("--end", default="")
    ap.add_argument("--max_days", type=int, default=0)
    ap.add_argument("--top_symbols", type=int, default=5)
    ap.add_argument("--horizon", type=int, default=60)
    ap.add_argument("--pos_ret", type=float, default=0.02)
    ap.add_argument("--neg_ret", type=float, default=0.005)
    ap.add_argument("--max_samples_per_day_symbol", type=int, default=300, help="每个(天,标的)最多抽样多少个时间点")
    ap.add_argument("--neg_pos_ratio", type=float, default=2.0, help="负样本相对正样本的最大倍数")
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

    out_path = Path(args.out_tsv)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # header
    cols = ["date", "symbol", "time", "y", "fwd_max_ret"] + [f"T1_{k}" for k in L2_KEYS] + [f"T2_{k}" for k in L2_KEYS]
    out_path.write_text("\t".join(cols) + "\n", encoding="utf-8")

    rng = np.random.default_rng(7)

    for d in dates:
        syms = get_top_symbols_by_l2(db, d, int(args.top_symbols))
        for sym in syms:
            l2 = loader.load_l2_series(sym, d)
            if l2 is None or l2.empty:
                continue
            l2 = l2.sort_values("time")

            # 1s price series + label by future max return
            price_1s = (
                l2.set_index("time")["price"]
                .astype(float)
                .resample("1s")
                .last()
                .dropna()
            )
            if len(price_1s) < int(args.horizon) + 5:
                continue
            fwd = forward_max_return_1s(price_1s, int(args.horizon))
            df1 = pd.DataFrame({"price": price_1s, "fwd_max_ret": fwd}).dropna()
            pos = df1[df1["fwd_max_ret"] >= float(args.pos_ret)]
            neg = df1[df1["fwd_max_ret"] <= float(args.neg_ret)]
            if pos.empty and neg.empty:
                continue

            # sample times
            max_n = int(args.max_samples_per_day_symbol)
            pos_times = pos.index.to_list()
            neg_times = neg.index.to_list()
            rng.shuffle(pos_times)
            rng.shuffle(neg_times)
            pos_times = pos_times[: max(1, min(len(pos_times), max_n // 3))]
            neg_cap = int(len(pos_times) * float(args.neg_pos_ratio)) if pos_times else max_n
            neg_times = neg_times[: max(1, min(len(neg_times), max_n, neg_cap))]
            target_times = sorted([pd.Timestamp(t) for t in pos_times] + [pd.Timestamp(t) for t in neg_times])

            # replay ticks and snapshot when reaching each target second
            eng = L2FactorEngine(big_amount_threshold=float(args.big_amount))
            ti = 0
            target = target_times[ti]
            for row in l2.itertuples(index=False):
                t = pd.Timestamp(row.time)
                eng.update(t.to_pydatetime(), float(row.price), float(row.volume) if row.volume is not None else 1.0)
                sec = t.floor("s")
                while sec >= target:
                    t1, t2 = eng.snapshot()
                    snap = {f"T1_{k}": (t1 or {}).get(k, 0.0) for k in L2_KEYS}
                    snap.update({f"T2_{k}": (t2 or {}).get(k, 0.0) for k in L2_KEYS})

                    fwd_ret = float(df1.loc[target, "fwd_max_ret"]) if target in df1.index else float("nan")
                    y = 1 if fwd_ret >= float(args.pos_ret) else 0
                    line = [d, sym, str(target), str(y), f"{fwd_ret:.8f}"]
                    line += [str(snap[c]) for c in cols[5:]]  # features only
                    out_path.open("a", encoding="utf-8").write("\t".join(line) + "\n")

                    ti += 1
                    if ti >= len(target_times):
                        break
                    target = target_times[ti]
                if ti >= len(target_times):
                    break

    print(f"wrote dataset: {out_path}")


if __name__ == "__main__":
    main()


