#!/usr/bin/env python
# coding: utf-8
"""
Walk-forward MLP 轮动回测（按天滚动训练/测试）

目标：每天用“之前N天”的数据训练一个小型MLP(buy prob)，然后只回测当天（单仓轮动）。

训练数据（每个(天,标的)）：
- 正样本：未来60秒最大涨幅 >= pos_ret
- 负样本：未来60秒最大涨幅 <= neg_ret
- 特征：L2(T1/T2) 因子快照（在线可算）

回测：
- 单账户全仓，同一时间只持有一只标的
- 空仓：扫描候选标的（TopN活跃），买入 p_buy 最大且 >= buy_prob_th 的标的
- 持仓：p_buy <= sell_prob_th 且满足最小持仓 或 超过 max_hold_seconds 强制卖出
- 成交价：目标标的在该时刻的 latest_price（按秒对齐）

输出：
out_dir/daily.tsv：按日收益与累计收益（百分比）
out_dir/models/model_{date}.json：每日日模型（可选保存）
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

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


@dataclass
class MLPModel:
    feat_cols: List[str]
    med: np.ndarray
    iqr: np.ndarray
    clip_x: float
    W1: np.ndarray
    b1: np.ndarray
    W2: np.ndarray
    b2: float


def relu(z: np.ndarray) -> np.ndarray:
    return np.maximum(z, 0.0)


def sigmoid(z: float) -> float:
    z = max(-50.0, min(50.0, float(z)))
    return float(1.0 / (1.0 + np.exp(-z)))


def robust_scale_fit(X: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    med = np.nanmedian(X, axis=0)
    p25 = np.nanpercentile(X, 25, axis=0)
    p75 = np.nanpercentile(X, 75, axis=0)
    iqr = np.maximum(p75 - p25, 1e-9)
    return med, iqr


def robust_scale_apply(X: np.ndarray, med: np.ndarray, iqr: np.ndarray, clip_x: float) -> np.ndarray:
    X = (X - med) / iqr
    if clip_x and clip_x > 0:
        X = np.clip(X, -clip_x, clip_x)
    return X


def mlp_predict_prob(m: MLPModel, snap: Dict[str, Any]) -> float:
    x = np.array([float(snap.get(c, 0.0) or 0.0) for c in m.feat_cols], dtype=float)
    x = robust_scale_apply(x, m.med, m.iqr, m.clip_x)
    h = relu(x @ m.W1 + m.b1)
    z = float(h @ m.W2 + m.b2)
    return sigmoid(z)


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


def build_training_samples_for_day_symbol(
    loader: DataLoader,
    date: str,
    symbol: str,
    *,
    horizon: int,
    pos_ret: float,
    neg_ret: float,
    max_samples: int,
    neg_pos_ratio: float,
    big_amount: float,
    rng: np.random.Generator,
) -> Tuple[np.ndarray, np.ndarray]:
    l2 = loader.load_l2_series(symbol, date)
    if l2 is None or l2.empty:
        return np.zeros((0, 0)), np.zeros((0,))
    l2 = l2.sort_values("time")

    price_1s = (
        l2.set_index("time")["price"]
        .astype(float)
        .resample("1s")
        .last()
        .dropna()
    )
    if len(price_1s) < horizon + 5:
        return np.zeros((0, 0)), np.zeros((0,))
    fwd = forward_max_return_1s(price_1s, horizon)
    df1 = pd.DataFrame({"fwd": fwd}).dropna()
    pos = df1[df1["fwd"] >= pos_ret]
    neg = df1[df1["fwd"] <= neg_ret]
    if pos.empty and neg.empty:
        return np.zeros((0, 0)), np.zeros((0,))

    pos_times = pos.index.to_list()
    neg_times = neg.index.to_list()
    rng.shuffle(pos_times)
    rng.shuffle(neg_times)
    pos_times = pos_times[: max(1, min(len(pos_times), max_samples // 3))]
    neg_cap = int(len(pos_times) * neg_pos_ratio) if pos_times else max_samples
    neg_times = neg_times[: max(1, min(len(neg_times), max_samples, neg_cap))]
    target_times = sorted([pd.Timestamp(t) for t in pos_times] + [pd.Timestamp(t) for t in neg_times])
    if not target_times:
        return np.zeros((0, 0)), np.zeros((0,))

    eng = L2FactorEngine(big_amount_threshold=big_amount)
    feat_cols = [f"T1_{k}" for k in L2_KEYS] + [f"T2_{k}" for k in L2_KEYS]
    X_rows: List[List[float]] = []
    y_rows: List[int] = []

    ti = 0
    target = target_times[ti]
    for row in l2.itertuples(index=False):
        t = pd.Timestamp(row.time)
        eng.update(t.to_pydatetime(), float(row.price), float(row.volume) if row.volume is not None else 1.0)
        sec = t.floor("s")
        while sec >= target:
            t1, t2 = eng.snapshot()
            snap = {f"T1_{k}": float((t1 or {}).get(k, 0.0) or 0.0) for k in L2_KEYS}
            snap.update({f"T2_{k}": float((t2 or {}).get(k, 0.0) or 0.0) for k in L2_KEYS})
            X_rows.append([snap[c] for c in feat_cols])
            fwdv = float(df1.loc[target, "fwd"]) if target in df1.index else float("nan")
            y_rows.append(1 if fwdv >= pos_ret else 0)
            ti += 1
            if ti >= len(target_times):
                break
            target = target_times[ti]
        if ti >= len(target_times):
            break

    X = np.array(X_rows, dtype=float)
    y = np.array(y_rows, dtype=int)
    return X, y


def train_mlp(X: np.ndarray, y: np.ndarray, *, hidden: int, lr: float, l2: float, epochs: int, batch: int, clip_x: float, seed: int) -> MLPModel:
    feat_cols = [f"T1_{k}" for k in L2_KEYS] + [f"T2_{k}" for k in L2_KEYS]
    med, iqr = robust_scale_fit(X)
    Xs = robust_scale_apply(X, med, iqr, clip_x)
    yb = y.reshape(-1, 1).astype(float)

    rng = np.random.default_rng(seed)
    n, d = Xs.shape
    h = int(hidden)

    pos = float(np.mean(y))
    w_pos = 0.5 / max(pos, 1e-9)
    w_neg = 0.5 / max(1.0 - pos, 1e-9)
    sample_w = np.where(y == 1, w_pos, w_neg).astype(float).reshape(-1, 1)

    W1 = rng.normal(0, 0.05, size=(d, h))
    b1 = np.zeros(h)
    W2 = rng.normal(0, 0.05, size=(h,))
    b2 = 0.0

    idx = np.arange(n)
    bs = int(batch)
    lr0 = float(lr)

    for ep in range(int(epochs)):
        rng.shuffle(idx)
        for start in range(0, n, bs):
            j = idx[start : start + bs]
            Xb = Xs[j]
            ybj = yb[j]
            wbj = sample_w[j]

            z1 = Xb @ W1 + b1
            a1 = relu(z1)
            z2 = a1 @ W2 + b2
            p = 1.0 / (1.0 + np.exp(-np.clip(z2, -50, 50)))
            diff = (p.reshape(-1, 1) - ybj) * wbj  # (B,1)

            gW2 = (a1.T @ diff).reshape(-1) / len(j) + l2 * W2
            gb2 = float(np.mean(diff))
            da1 = diff @ W2.reshape(1, -1)
            dz1 = da1 * (z1 > 0)
            gW1 = (Xb.T @ dz1) / len(j) + l2 * W1
            gb1 = np.mean(dz1, axis=0)

            lr_t = lr0 / (1.0 + 0.05 * ep)
            W2 -= lr_t * gW2
            b2 -= lr_t * gb2
            W1 -= lr_t * gW1
            b1 -= lr_t * gb1

    return MLPModel(feat_cols=feat_cols, med=med, iqr=iqr, clip_x=float(clip_x), W1=W1, b1=b1, W2=W2, b2=float(b2))


def backtest_one_day_rotation_mlp(
    db: dict,
    loader: DataLoader,
    date: str,
    model: MLPModel,
    *,
    top_n: int,
    stale_seconds: int,
    fee: float,
    min_hold_seconds: int,
    max_hold_seconds: int,
    buy_prob_th: float,
    sell_prob_th: float,
    big_amount: float,
) -> Tuple[float, int, int]:
    syms = get_top_symbols_by_l2(db, date, int(top_n))
    per_sym_l2: Dict[str, pd.DataFrame] = {}
    for s in syms:
        df = loader.load_l2_series(s, date)
        if df is None or df.empty:
            continue
        per_sym_l2[s] = df.sort_values("time")[["time", "price", "volume"]].copy()
    if not per_sym_l2:
        return 0.0, len(syms), 0

    ticks: List[Tuple[pd.Timestamp, str, float, float]] = []
    for s, df in per_sym_l2.items():
        for r in df.itertuples(index=False):
            ticks.append((pd.Timestamp(r.time), s, float(r.price), float(r.volume) if r.volume is not None else 1.0))
    ticks.sort(key=lambda x: x[0])

    eng2 = {s: L2FactorEngine(big_amount_threshold=float(big_amount)) for s in per_sym_l2.keys()}
    latest_price: Dict[str, float] = {s: 0.0 for s in per_sym_l2.keys()}
    latest_time: Dict[str, pd.Timestamp] = {s: pd.Timestamp.min for s in per_sym_l2.keys()}

    cash = 1.0
    pos_sym: Optional[str] = None
    pos_qty = 0.0
    entry_time: Optional[pd.Timestamp] = None
    trades = 0

    def is_fresh(decision_time: pd.Timestamp, ss: str) -> bool:
        lt = latest_time.get(ss, pd.Timestamp.min)
        if lt == pd.Timestamp.min:
            return False
        return (decision_time - lt).total_seconds() <= int(stale_seconds)

    last_sec: Optional[pd.Timestamp] = None
    for t, s, price, vol in ticks:
        eng2[s].update(t.to_pydatetime(), price, vol)
        latest_price[s] = float(price)
        latest_time[s] = pd.Timestamp(t)

        sec = t.floor("s")
        if last_sec is None:
            last_sec = sec
        if sec == last_sec:
            continue
        last_sec = sec
        decision_time = sec

        # sell
        if pos_sym is not None and pos_sym in eng2 and is_fresh(decision_time, pos_sym):
            t1, t2 = eng2[pos_sym].snapshot()
            snap = {**{f"T1_{k}": v for k, v in (t1 or {}).items()}, **{f"T2_{k}": v for k, v in (t2 or {}).items()}}
            pb = mlp_predict_prob(model, snap)
            hold_ok = True
            if entry_time is not None:
                hold_ok = (decision_time - entry_time).total_seconds() >= int(min_hold_seconds)
            timed_out = False
            if entry_time is not None and int(max_hold_seconds) > 0:
                timed_out = (decision_time - entry_time).total_seconds() >= int(max_hold_seconds)
            if (hold_ok and pb <= float(sell_prob_th)) or timed_out:
                px = float(latest_price.get(pos_sym, 0.0))
                if px > 0 and pos_qty > 0:
                    cash = pos_qty * px * (1.0 - float(fee))
                pos_sym = None
                pos_qty = 0.0
                entry_time = None
                trades += 1

        # buy
        if pos_sym is None:
            best_s = None
            best_pb = float(buy_prob_th)
            for ss in per_sym_l2.keys():
                if ss not in eng2:
                    continue
                if not is_fresh(decision_time, ss):
                    continue
                px = float(latest_price.get(ss, 0.0))
                if px <= 0:
                    continue
                t1, t2 = eng2[ss].snapshot()
                snap = {**{f"T1_{k}": v for k, v in (t1 or {}).items()}, **{f"T2_{k}": v for k, v in (t2 or {}).items()}}
                pb = mlp_predict_prob(model, snap)
                if pb >= best_pb:
                    best_pb = pb
                    best_s = ss
            if best_s is not None:
                px = float(latest_price.get(best_s, 0.0))
                if px > 0 and cash > 0:
                    cash_after_fee = cash * (1.0 - float(fee))
                    pos_sym = best_s
                    pos_qty = cash_after_fee / px
                    cash = 0.0
                    entry_time = decision_time
                    trades += 1

    # EOD close
    if pos_sym is not None:
        last_price = float(per_sym_l2[pos_sym]["price"].iloc[-1])
        cash = pos_qty * last_price * (1.0 - float(fee))
        pos_sym = None

    return float(cash - 1.0), len(syms), len(per_sym_l2), trades


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="src/module6_trading/configs/module6_config.yaml")
    ap.add_argument("--out_dir", default="reports/backtest/walkforward_mlp_rotation_h60")
    ap.add_argument("--start", default="")
    ap.add_argument("--end", default="")
    ap.add_argument("--max_days", type=int, default=0)

    ap.add_argument("--horizon", type=int, default=60)
    ap.add_argument("--pos_ret", type=float, default=0.02)
    ap.add_argument("--neg_ret", type=float, default=0.005)
    ap.add_argument("--train_window_days", type=int, default=10)
    ap.add_argument("--top_symbols_train", type=int, default=5)
    ap.add_argument("--max_samples_per_day_symbol", type=int, default=300)
    ap.add_argument("--neg_pos_ratio", type=float, default=2.0)
    ap.add_argument("--big_amount", type=float, default=500000.0)

    ap.add_argument("--hidden", type=int, default=32)
    ap.add_argument("--lr", type=float, default=0.02)
    ap.add_argument("--l2", type=float, default=1e-3)
    ap.add_argument("--epochs", type=int, default=15)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--clip_x", type=float, default=5.0)
    ap.add_argument("--seed", type=int, default=7)

    ap.add_argument("--top_n_trade", type=int, default=10)
    ap.add_argument("--stale_seconds", type=int, default=2)
    ap.add_argument("--fee", type=float, default=0.0002)
    ap.add_argument("--min_hold_seconds", type=int, default=3)
    ap.add_argument("--max_hold_seconds", type=int, default=60)
    ap.add_argument("--buy_prob_th", type=float, default=0.85)
    ap.add_argument("--sell_prob_th", type=float, default=0.35)
    ap.add_argument("--save_models", action="store_true")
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
    out_dir.mkdir(parents=True, exist_ok=True)
    models_dir = out_dir / "models"
    if args.save_models:
        models_dir.mkdir(parents=True, exist_ok=True)

    lines = ["date\ttrain_days\ttrain_samples\tcandidates\tsymbols_used\ttrades\tday_return\tday_return_pct\tcum_return\tcum_return_pct"]
    equity = 1.0
    rng = np.random.default_rng(int(args.seed))

    for i in range(len(dates)):
        test_date = dates[i]
        train_start = max(0, i - int(args.train_window_days))
        train_dates = dates[train_start:i]
        if len(train_dates) < max(3, int(args.train_window_days) // 2):
            # warmup skip
            lines.append(f"{test_date}\t{len(train_dates)}\t0\t0\t0\t0.000000\t0.000\t{equity-1.0:.6f}\t{(equity-1.0)*100:.3f}")
            continue

        Xs: List[np.ndarray] = []
        ys: List[np.ndarray] = []
        for d in train_dates:
            syms = get_top_symbols_by_l2(db, d, int(args.top_symbols_train))
            for sym in syms:
                X, y = build_training_samples_for_day_symbol(
                    loader,
                    d,
                    sym,
                    horizon=int(args.horizon),
                    pos_ret=float(args.pos_ret),
                    neg_ret=float(args.neg_ret),
                    max_samples=int(args.max_samples_per_day_symbol),
                    neg_pos_ratio=float(args.neg_pos_ratio),
                    big_amount=float(args.big_amount),
                    rng=rng,
                )
                if X.size == 0:
                    continue
                Xs.append(X)
                ys.append(y)
        if not Xs:
            lines.append(f"{test_date}\t{len(train_dates)}\t0\t0\t0\t0.000000\t0.000\t{equity-1.0:.6f}\t{(equity-1.0)*100:.3f}")
            continue

        X_all = np.vstack(Xs)
        y_all = np.concatenate(ys)
        model = train_mlp(
            X_all,
            y_all,
            hidden=int(args.hidden),
            lr=float(args.lr),
            l2=float(args.l2),
            epochs=int(args.epochs),
            batch=int(args.batch),
            clip_x=float(args.clip_x),
            seed=int(args.seed),
        )

        if args.save_models:
            mp = models_dir / f"model_{test_date}.json"
            mp.write_text(
                json.dumps(
                    {
                        "feature_cols": model.feat_cols,
                        "robust_scale": {"median": model.med.tolist(), "iqr": model.iqr.tolist(), "clip_x": model.clip_x},
                        "mlp": {
                            "W1": model.W1.tolist(),
                            "b1": model.b1.tolist(),
                            "W2": model.W2.tolist(),
                            "b2": model.b2,
                        },
                        "meta": {"train_dates": train_dates, "train_samples": int(len(y_all)), "pos_rate": float(np.mean(y_all))},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

        day_ret, cand, used, trades = backtest_one_day_rotation_mlp(
            db,
            loader,
            test_date,
            model,
            top_n=int(args.top_n_trade),
            stale_seconds=int(args.stale_seconds),
            fee=float(args.fee),
            min_hold_seconds=int(args.min_hold_seconds),
            max_hold_seconds=int(args.max_hold_seconds),
            buy_prob_th=float(args.buy_prob_th),
            sell_prob_th=float(args.sell_prob_th),
            big_amount=float(args.big_amount),
        )

        equity *= (1.0 + day_ret)
        cum_ret = equity - 1.0
        lines.append(
            f"{test_date}\t{len(train_dates)}\t{len(y_all)}\t{cand}\t{used}\t{trades}\t{day_ret:.6f}\t{day_ret*100:.3f}\t{cum_ret:.6f}\t{cum_ret*100:.3f}"
        )

    out_path = out_dir / "daily.tsv"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote: {out_path}")


if __name__ == "__main__":
    main()


