#!/usr/bin/env python
# coding: utf-8
"""
对 walk-forward 训练出来的“每日MLP模型”做阈值网格搜索（不重复训练）。

前置：先运行 scripts/walkforward_mlp_rotation_backtest.py --save_models
会生成 out_dir/models/model_{date}.json

本脚本：
- 读取 models_dir 下所有 model_*.json（按日期）
- 对每个阈值组合(buy_prob_th, sell_prob_th, max_hold_seconds)跑日内轮动回测
- 统计：win_days、trade_days、cum_return_pct、avg_day_return_pct 等
- 输出：out_tsv
"""

from __future__ import annotations

import argparse
import json
import warnings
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


def mlp_predict_prob(m: MLPModel, snap: Dict[str, Any]) -> float:
    x = np.array([float(snap.get(c, 0.0) or 0.0) for c in m.feat_cols], dtype=float)
    x = (x - m.med) / m.iqr
    if m.clip_x and m.clip_x > 0:
        x = np.clip(x, -m.clip_x, m.clip_x)
    h = relu(x @ m.W1 + m.b1)
    z = float(h @ m.W2 + m.b2)
    return sigmoid(z)


def load_model(path: Path) -> Tuple[str, MLPModel]:
    p = json.loads(path.read_text(encoding="utf-8"))
    date = path.stem.replace("model_", "")
    feat_cols = list(p["feature_cols"])
    med = np.array(p["robust_scale"]["median"], dtype=float)
    iqr = np.array(p["robust_scale"]["iqr"], dtype=float)
    clip_x = float(p["robust_scale"].get("clip_x", 0.0))
    W1 = np.array(p["mlp"]["W1"], dtype=float)
    b1 = np.array(p["mlp"]["b1"], dtype=float)
    W2 = np.array(p["mlp"]["W2"], dtype=float)
    b2 = float(p["mlp"]["b2"])
    return date, MLPModel(feat_cols=feat_cols, med=med, iqr=iqr, clip_x=clip_x, W1=W1, b1=b1, W2=W2, b2=b2)


def get_top_symbols_by_l2(db: dict, date: str, top_n: int) -> List[str]:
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
                LIMIT %s
                """,
                (date, int(top_n)),
            )
            return [r[0] for r in cur.fetchall()]
    finally:
        conn.close()


def backtest_one_day(
    db: dict,
    loader: DataLoader,
    date: str,
    model: MLPModel,
    *,
    top_n_trade: int,
    stale_seconds: int,
    fee: float,
    min_hold_seconds: int,
    max_hold_seconds: int,
    buy_prob_th: float,
    sell_prob_th: float,
    big_amount: float,
) -> Tuple[float, int, int, int]:
    syms = get_top_symbols_by_l2(db, date, int(top_n_trade))
    per_sym_l2: Dict[str, pd.DataFrame] = {}
    for s in syms:
        df = loader.load_l2_series(s, date)
        if df is None or df.empty:
            continue
        per_sym_l2[s] = df.sort_values("time")[["time", "price", "volume"]].copy()
    if not per_sym_l2:
        return 0.0, len(syms), 0, 0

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

    if pos_sym is not None:
        last_price = float(per_sym_l2[pos_sym]["price"].iloc[-1])
        cash = pos_qty * last_price * (1.0 - float(fee))
        pos_sym = None

    return float(cash - 1.0), len(syms), len(per_sym_l2), trades


def precompute_day_matrix(
    db: dict,
    loader: DataLoader,
    date: str,
    model: MLPModel,
    *,
    top_n_trade: int,
    stale_seconds: int,
    big_amount: float,
) -> Tuple[List[pd.Timestamp], List[str], np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    预计算“每秒、每symbol”的：
    - prob[t,i]：MLP buy 概率（不fresh则为nan）
    - price[t,i]：该秒最新价（没有则为nan）
    - fresh[t,i]：是否fresh
    同时返回 end_price[i]（收盘价，用于强平）。
    """
    syms = get_top_symbols_by_l2(db, date, int(top_n_trade))
    per_sym_l2: Dict[str, pd.DataFrame] = {}
    for s in syms:
        df = loader.load_l2_series(s, date)
        if df is None or df.empty:
            continue
        per_sym_l2[s] = df.sort_values("time")[["time", "price", "volume"]].copy()
    used_syms = list(per_sym_l2.keys())
    if not used_syms:
        return [], syms, np.empty((0, 0)), np.empty((0, 0)), np.empty((0, 0)), np.empty((0,))

    sym_idx = {s: i for i, s in enumerate(used_syms)}

    ticks: List[Tuple[pd.Timestamp, str, float, float]] = []
    for s, df in per_sym_l2.items():
        for r in df.itertuples(index=False):
            ticks.append((pd.Timestamp(r.time), s, float(r.price), float(r.volume) if r.volume is not None else 1.0))
    ticks.sort(key=lambda x: x[0])

    eng2 = {s: L2FactorEngine(big_amount_threshold=float(big_amount)) for s in used_syms}
    latest_price: Dict[str, float] = {s: float("nan") for s in used_syms}
    latest_time: Dict[str, pd.Timestamp] = {s: pd.Timestamp.min for s in used_syms}

    def is_fresh(decision_time: pd.Timestamp, ss: str) -> bool:
        lt = latest_time.get(ss, pd.Timestamp.min)
        if lt == pd.Timestamp.min:
            return False
        return (decision_time - lt).total_seconds() <= int(stale_seconds)

    sec_times: List[pd.Timestamp] = []
    prob_rows: List[np.ndarray] = []
    price_rows: List[np.ndarray] = []
    fresh_rows: List[np.ndarray] = []

    last_sec: Optional[pd.Timestamp] = None
    for t, s, price, vol in ticks:
        eng2[s].update(t.to_pydatetime(), price, vol)
        latest_price[s] = float(price)
        latest_time[s] = pd.Timestamp(t)

        sec = t.floor("s")
        if last_sec is None:
            last_sec = sec
            continue
        if sec == last_sec:
            continue
        # 到了新秒，计算上一秒对应的“决策时刻”
        decision_time = sec
        last_sec = sec

        probs = np.full((len(used_syms),), np.nan, dtype=float)
        prices = np.full((len(used_syms),), np.nan, dtype=float)
        fresh = np.zeros((len(used_syms),), dtype=bool)

        for ss in used_syms:
            if not is_fresh(decision_time, ss):
                continue
            px = float(latest_price.get(ss, float("nan")))
            if not np.isfinite(px) or px <= 0:
                continue
            t1, t2 = eng2[ss].snapshot()
            snap = {**{f"T1_{k}": v for k, v in (t1 or {}).items()}, **{f"T2_{k}": v for k, v in (t2 or {}).items()}}
            pb = mlp_predict_prob(model, snap)
            i = sym_idx[ss]
            probs[i] = float(pb)
            prices[i] = px
            fresh[i] = True

        sec_times.append(decision_time)
        prob_rows.append(probs)
        price_rows.append(prices)
        fresh_rows.append(fresh)

    end_price = np.array([float(per_sym_l2[s]["price"].iloc[-1]) for s in used_syms], dtype=float)
    prob_m = np.vstack(prob_rows) if prob_rows else np.empty((0, len(used_syms)))
    price_m = np.vstack(price_rows) if price_rows else np.empty((0, len(used_syms)))
    fresh_m = np.vstack(fresh_rows) if fresh_rows else np.empty((0, len(used_syms)), dtype=bool)
    return sec_times, used_syms, prob_m, price_m, fresh_m, end_price


def simulate_thresholds(
    sec_times: List[pd.Timestamp],
    prob_m: np.ndarray,
    price_m: np.ndarray,
    fresh_m: np.ndarray,
    end_price: np.ndarray,
    *,
    fee: float,
    min_hold_seconds: int,
    max_hold_seconds: int,
    buy_prob_th: float,
    sell_prob_th: float,
) -> Tuple[float, int]:
    """
    在预计算矩阵上做阈值回放，返回(day_return, trades)。
    trades 为买/卖动作次数（便于统计是否交易日）。
    """
    if prob_m.size == 0:
        return 0.0, 0
    cash = 1.0
    pos_i = -1
    pos_qty = 0.0
    entry_time: Optional[pd.Timestamp] = None
    trades = 0

    for k, t in enumerate(sec_times):
        # sell
        if pos_i >= 0:
            pb = prob_m[k, pos_i]
            px = price_m[k, pos_i]
            if np.isfinite(pb) and np.isfinite(px) and px > 0:
                hold_ok = True
                if entry_time is not None:
                    hold_ok = (t - entry_time).total_seconds() >= int(min_hold_seconds)
                timed_out = False
                if entry_time is not None and int(max_hold_seconds) > 0:
                    timed_out = (t - entry_time).total_seconds() >= int(max_hold_seconds)
                if (hold_ok and float(pb) <= float(sell_prob_th)) or timed_out:
                    cash = pos_qty * float(px) * (1.0 - float(fee))
                    pos_i = -1
                    pos_qty = 0.0
                    entry_time = None
                    trades += 1

        # buy
        if pos_i < 0:
            probs = prob_m[k, :]
            if probs.size == 0:
                continue
            i = int(np.nanargmax(probs)) if np.isfinite(np.nanmax(probs)) else -1
            if i >= 0:
                pb = probs[i]
                px = price_m[k, i]
                if np.isfinite(pb) and np.isfinite(px) and px > 0 and float(pb) >= float(buy_prob_th):
                    cash_after_fee = cash * (1.0 - float(fee))
                    pos_i = i
                    pos_qty = cash_after_fee / float(px)
                    cash = 0.0
                    entry_time = t
                    trades += 1

    if pos_i >= 0 and pos_qty > 0:
        px = float(end_price[pos_i]) if pos_i < len(end_price) else float("nan")
        if np.isfinite(px) and px > 0:
            cash = pos_qty * px * (1.0 - float(fee))
        pos_i = -1

    return float(cash - 1.0), trades


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="src/module6_trading/configs/module6_config.yaml")
    ap.add_argument("--models_dir", required=True)
    ap.add_argument("--out_tsv", default="reports/backtest/walkforward_threshold_grid.tsv")
    ap.add_argument("--top_n_trade", type=int, default=10)
    ap.add_argument("--stale_seconds", type=int, default=2)
    ap.add_argument("--fee", type=float, default=0.0002)
    ap.add_argument("--min_hold_seconds", type=int, default=3)
    ap.add_argument("--big_amount", type=float, default=500000.0)

    ap.add_argument("--buy_grid", default="0.60,0.65,0.70,0.75,0.80")
    ap.add_argument("--sell_grid", default="0.25,0.30,0.35,0.40,0.45")
    ap.add_argument("--max_hold_grid", default="30,60,120")
    args = ap.parse_args()

    # 静默 pd.read_sql 的DBAPI2 warning，避免刷屏导致命令中断
    warnings.filterwarnings(
        "ignore",
        message=r"pandas only supports SQLAlchemy connectable.*",
        category=UserWarning,
    )

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    db = _normalize_db_config(cfg["database"])
    loader = DataLoader(db)

    models_dir = Path(args.models_dir)
    model_files = sorted(models_dir.glob("model_*.json"))
    if not model_files:
        raise SystemExit(f"no models found in {models_dir}")

    models: List[Tuple[str, MLPModel]] = [load_model(p) for p in model_files]
    models.sort(key=lambda x: x[0])

    buy_grid = [float(x) for x in args.buy_grid.split(",") if x.strip()]
    sell_grid = [float(x) for x in args.sell_grid.split(",") if x.strip()]
    max_hold_grid = [int(x) for x in args.max_hold_grid.split(",") if x.strip()]

    # 先按天预计算概率矩阵（只做一次读库+因子计算），后续组合回放超快
    day_cache = []
    for date, m in models:
        sec_times, used_syms, prob_m, price_m, fresh_m, end_price = precompute_day_matrix(
            db,
            loader,
            date,
            m,
            top_n_trade=int(args.top_n_trade),
            stale_seconds=int(args.stale_seconds),
            big_amount=float(args.big_amount),
        )
        day_cache.append((date, len(used_syms), sec_times, prob_m, price_m, fresh_m, end_price))

    rows = []
    total_combos = len(buy_grid) * len(sell_grid) * len(max_hold_grid)
    done = 0
    for buy_th in buy_grid:
        for sell_th in sell_grid:
            for max_hold in max_hold_grid:
                equity = 1.0
                win_days = 0
                trade_days = 0
                total_trades = 0
                rets = []
                for date, used_n, sec_times, prob_m, price_m, fresh_m, end_price in day_cache:
                    day_ret, trades = simulate_thresholds(
                        sec_times,
                        prob_m,
                        price_m,
                        fresh_m,
                        end_price,
                        fee=float(args.fee),
                        min_hold_seconds=int(args.min_hold_seconds),
                        max_hold_seconds=int(max_hold),
                        buy_prob_th=float(buy_th),
                        sell_prob_th=float(sell_th),
                    )
                    equity *= (1.0 + day_ret)
                    rets.append(day_ret)
                    if trades > 0:
                        trade_days += 1
                        total_trades += trades
                    if day_ret > 0:
                        win_days += 1
                cum_ret = equity - 1.0
                avg = float(np.mean(rets)) if rets else 0.0
                rows.append({
                    "buy_prob_th": buy_th,
                    "sell_prob_th": sell_th,
                    "max_hold_s": max_hold,
                    "days": len(day_cache),
                    "win_days": win_days,
                    "win_rate": win_days / max(len(day_cache), 1),
                    "trade_days": trade_days,
                    "total_trades": total_trades,
                    "avg_day_return_pct": avg * 100.0,
                    "cum_return_pct": cum_ret * 100.0,
                })
                done += 1
                if done % 10 == 0 or done == total_combos:
                    print(f"grid progress: {done}/{total_combos}", flush=True)

    df = pd.DataFrame(rows)
    # 优先：日胜率，其次累计收益，其次交易天数（避免完全不交易）
    df = df.sort_values(["win_rate", "cum_return_pct", "trade_days"], ascending=[False, False, False])

    out_path = Path(args.out_tsv)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_path, sep="\t", index=False, encoding="utf-8")
    print(f"wrote: {out_path}")
    print(df.head(10).to_string(index=False))


if __name__ == "__main__":
    main()



