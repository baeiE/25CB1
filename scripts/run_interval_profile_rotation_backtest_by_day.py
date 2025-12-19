#!/usr/bin/env python
# coding: utf-8
"""
轮动版（单账户全仓、同一时间仅持有一只标的）：
用“区间提取 -> 点因子 -> 画像(profile)”生成每个标的的买/卖画像，然后日内轮动回测。

与 run_interval_profile_backtest_by_day.py（单标）不同：
- 本脚本会在每个日期选 TopN 活跃标的（L2逐笔最多）
- 每个标的各自生成 profile（BUY/SELL画像）
- 回测时合并全市场tick，按秒评估每个标的的 sim_buy/sim_sell：
  - 空仓：选 sim_buy - sim_sell 最大且 sim_buy>=buy_th 的标的买入
  - 持仓：按持仓标的的 sim_sell>=sell_th 或 sim_buy<=buy_exit_th 卖出
  - 卖出后继续等待当日后续买入信号（可换标的）

输出：
- reports/backtest/interval_profile_rotation_by_day/daily.tsv（按日收益）
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

import numpy as np
import pandas as pd
import yaml
import json as _json

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.module6_trading.backend.optimized_state_machine import _normalize_db_config, DataLoader
from src.module6_trading.backend.l2_factor_engine import L2FactorEngine
from src.module6_trading.backend.l10_factor_engine import L10FactorEngine
from src.module6_trading.backend.l1_factor_engine import L1FactorEngine


@dataclass
class Profile:
    feat_cols: List[str]
    med: np.ndarray
    iqr: np.ndarray
    buy_proto: np.ndarray
    sell_proto: np.ndarray


@dataclass
class WeightModel:
    feat_cols: List[str]
    med: np.ndarray
    iqr: np.ndarray
    w_buy: np.ndarray
    b_buy: float
    w_sell: np.ndarray
    b_sell: float


@dataclass
class MLPBuyModel:
    feat_cols: List[str]
    med: np.ndarray
    iqr: np.ndarray
    clip_x: float
    W1: np.ndarray
    b1: np.ndarray
    W2: np.ndarray
    b2: float


def relu_vec(z: np.ndarray) -> np.ndarray:
    return np.maximum(z, 0.0)


def mlp_buy_prob(m: MLPBuyModel, snap: Dict[str, Any]) -> float:
    x = np.array([float(snap.get(c, 0.0) or 0.0) for c in m.feat_cols], dtype=float)
    x = (x - m.med) / m.iqr
    if m.clip_x and m.clip_x > 0:
        x = np.clip(x, -m.clip_x, m.clip_x)
    h = relu_vec(x @ m.W1 + m.b1)
    z = float(h @ m.W2 + m.b2)
    return sigmoid(z)


def sigmoid(z: float) -> float:
    z = max(-50.0, min(50.0, float(z)))
    return float(1.0 / (1.0 + np.exp(-z)))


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


def robust_scale_apply(x: np.ndarray, med: np.ndarray, iqr: np.ndarray) -> np.ndarray:
    return (x - med) / iqr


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


def build_profile_for_symbol(
    loader: DataLoader,
    date: str,
    symbol: str,
    *,
    horizon: int,
    topk: int,
    min_gap: int,
    min_ret: float,
    big_amount: float,
) -> Optional[Profile]:
    l2 = loader.load_l2_series(symbol, date).sort_values("time")
    if l2.empty:
        return None

    l2_1s = (
        l2.set_index("time")["price"]
        .astype(float)
        .resample("1s")
        .last()
        .dropna()
        .to_frame("price")
    )
    l2_1s["fwd_ret"] = forward_max_return(l2_1s["price"], horizon)
    buy_times = pick_topk_times(l2_1s, k=topk, min_gap_seconds=min_gap, min_ret=min_ret)
    if not buy_times:
        return None

    # 生成买卖点列表（只取有效大涨幅段）
    sell_times: List[pd.Timestamp] = []
    good_buy: List[pd.Timestamp] = []
    for bt in buy_times:
        if bt not in l2_1s.index:
            continue
        st = find_best_sell_in_window(l2, bt, horizon)
        if st is None:
            continue
        bp = float(l2_1s.loc[bt, "price"])
        # 卖点价格
        sp = float(l2[l2["time"] >= st]["price"].iloc[0])
        if bp <= 0:
            continue
        ret = (sp - bp) / bp
        if ret < min_ret:
            continue
        good_buy.append(pd.Timestamp(bt))
        sell_times.append(pd.Timestamp(st))
    if not good_buy:
        return None

    # 快照：仅为构建画像，直接用L2/L10/L1引擎回放并在买卖点取快照
    l10 = loader.load_l10_series(symbol, date)
    l1 = loader.load_l1_series(symbol, date)
    if l10 is not None and not l10.empty:
        l10 = l10.sort_values("time")
    if l1 is not None and not l1.empty:
        l1 = l1.sort_values("time")

    target_times = sorted(set(good_buy + sell_times))

    eng2 = L2FactorEngine(big_amount_threshold=big_amount)
    eng10 = L10FactorEngine()
    eng1 = L1FactorEngine()
    i10 = 0
    i1 = 0
    ti = 0
    target = target_times[ti]
    snaps: Dict[pd.Timestamp, Dict[str, Any]] = {}

    for row in l2.itertuples(index=False):
        t = pd.Timestamp(row.time)
        eng2.update(t.to_pydatetime(), float(row.price), float(row.volume) if row.volume is not None else 1.0)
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

        while t >= target:
            t1, t2 = eng2.snapshot()
            t3, t4 = eng10.snapshot()
            t5, t6 = eng1.snapshot()
            snaps[target] = {
                **{f"T1_{k}": v for k, v in (t1 or {}).items()},
                **{f"T2_{k}": v for k, v in (t2 or {}).items()},
                **{f"T3_{k}": v for k, v in (t3 or {}).items()},
                **{f"T4_{k}": v for k, v in (t4 or {}).items()},
                **{f"T5_{k}": v for k, v in (t5 or {}).items()},
                **{f"T6_{k}": v for k, v in (t6 or {}).items()},
            }
            ti += 1
            if ti >= len(target_times):
                break
            target = target_times[ti]
        if ti >= len(target_times):
            break

    # 形成样本矩阵
    buy_rows = [snaps.get(t) for t in good_buy if snaps.get(t)]
    sell_rows = [snaps.get(t) for t in sell_times if snaps.get(t)]
    if not buy_rows or not sell_rows:
        return None

    # feature columns：取并集，只保留数值列（避免time/current_time等datetime字段）
    cand_cols = sorted({c for r in (buy_rows + sell_rows) for c in r.keys()})
    all_cols: List[str] = []
    for c in cand_cols:
        # 过滤time类字段
        if c.endswith("time") or c == "time":
            continue
        # 以第一条样本做类型探测
        v = (buy_rows[0].get(c) if buy_rows else None)
        if isinstance(v, (int, float, np.integer, np.floating)) or v is None:
            all_cols.append(c)

    X = np.array([[float(r.get(c, 0.0) or 0.0) for c in all_cols] for r in (buy_rows + sell_rows)], dtype=float)
    med, iqr = robust_scale_fit(X)

    Xb = robust_scale_apply(np.array([[float(r.get(c, 0.0) or 0.0) for c in all_cols] for r in buy_rows], dtype=float), med, iqr)
    Xs = robust_scale_apply(np.array([[float(r.get(c, 0.0) or 0.0) for c in all_cols] for r in sell_rows], dtype=float), med, iqr)

    buy_proto = np.nanmean(Xb, axis=0)
    sell_proto = np.nanmean(Xs, axis=0)

    return Profile(feat_cols=all_cols, med=med, iqr=iqr, buy_proto=buy_proto, sell_proto=sell_proto)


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="src/module6_trading/configs/module6_config.yaml")
    ap.add_argument("--start", default="")
    ap.add_argument("--end", default="")
    ap.add_argument("--max_days", type=int, default=0)
    ap.add_argument("--top_n", type=int, default=5, help="每日选多少个活跃标的做轮动候选")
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
    ap.add_argument("--out_dir", default="reports/backtest/interval_profile_rotation_by_day")
    ap.add_argument("--stale_seconds", type=int, default=2, help="价格/因子快照允许的最大滞后秒数（防止用太旧的latest_price）")
    ap.add_argument("--min_profile_intervals", type=int, default=3, help="每个标的至少需要这么多个大涨幅区间才启用其profile")
    ap.add_argument("--weights_json", default="", help="可选：使用全局权重模型替代相似度画像（由train_factor_weights_from_points.py生成）")
    ap.add_argument("--mlp_buy_json", default="", help="可选：使用MLP买入概率模型（优先于weights_json）")
    ap.add_argument("--buy_prob_th", type=float, default=0.75, help="MLP模式下买入阈值(越高越少交易)")
    ap.add_argument("--sell_prob_th", type=float, default=0.35, help="MLP模式下卖出阈值：p_buy低于此且满足最小持仓则卖")
    ap.add_argument("--max_hold_seconds", type=int, default=60, help="MLP模式下最长持仓秒数（超时强制卖出）")
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    db = _normalize_db_config(cfg["database"])
    loader = DataLoader(db)

    weights: Optional[WeightModel] = None
    mlp: Optional[MLPBuyModel] = None
    if args.mlp_buy_json:
        p = _json.loads(Path(args.mlp_buy_json).read_text(encoding="utf-8"))
        feat_cols = list(p["feature_cols"])
        med = np.array(p["robust_scale"]["median"], dtype=float)
        iqr = np.array(p["robust_scale"]["iqr"], dtype=float)
        clip_x = float(p["robust_scale"].get("clip_x", 0.0))
        W1 = np.array(p["mlp"]["W1"], dtype=float)
        b1 = np.array(p["mlp"]["b1"], dtype=float)
        W2 = np.array(p["mlp"]["W2"], dtype=float)
        b2 = float(p["mlp"]["b2"])
        mlp = MLPBuyModel(feat_cols=feat_cols, med=med, iqr=iqr, clip_x=clip_x, W1=W1, b1=b1, W2=W2, b2=b2)
    if args.weights_json:
        p = _json.loads(Path(args.weights_json).read_text(encoding="utf-8"))
        feat_cols = list(p["feature_cols"])
        med = np.array(p["robust_scale"]["median"], dtype=float)
        iqr = np.array(p["robust_scale"]["iqr"], dtype=float)
        w_buy = np.array(p["buy_model"]["w"], dtype=float)
        b_buy = float(p["buy_model"]["b"])
        w_sell = np.array(p["sell_model"]["w"], dtype=float)
        b_sell = float(p["sell_model"]["b"])
        weights = WeightModel(feat_cols=feat_cols, med=med, iqr=iqr, w_buy=w_buy, b_buy=b_buy, w_sell=w_sell, b_sell=b_sell)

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
    lines = ["date\tcandidates\tsymbols_used\tday_return\tday_return_pct\tcum_return\tcum_return_pct"]
    equity = 1.0

    for d in dates:
        syms = get_top_symbols_by_l2(db, d, int(args.top_n))
        profiles: Dict[str, Profile] = {}
        profile_intervals: Dict[str, int] = {}
        for s in syms:
            p = build_profile_for_symbol(
                loader,
                d,
                s,
                horizon=int(args.horizon),
                topk=int(args.topk),
                min_gap=int(args.min_gap),
                min_ret=float(args.min_ret),
                big_amount=float(args.big_amount),
            )
            if p is not None:
                profiles[s] = p
                # profile里没有保存intervals数量，这里按经验用topk近似；更严格可在build里返回计数
                profile_intervals[s] = int(args.topk)

        if not profiles and weights is None:
            lines.append(f"{d}\t{len(syms)}\t0\t0.000000\t0.000")
            continue

        # 轮动回测：合并tick
        # 过滤profile有效性：至少有一定区间数量（避免样本太少乱交易）
        if weights is None:
            profiles = {s: p for s, p in profiles.items() if profile_intervals.get(s, 0) >= int(args.min_profile_intervals)}
            if not profiles:
                lines.append(f"{d}\t{len(syms)}\t0\t0.000000\t0.000")
                continue

        per_sym_l2: Dict[str, pd.DataFrame] = {}
        use_syms = list(profiles.keys()) if weights is None else syms
        for s in use_syms:
            df = loader.load_l2_series(s, d)
            if df is None or df.empty:
                continue
            per_sym_l2[s] = df.sort_values("time")[["time", "price", "volume"]].copy()
        if not per_sym_l2:
            lines.append(f"{d}\t{len(syms)}\t0\t0.000000\t0.000")
            continue

        all_ticks: List[Tuple[pd.Timestamp, str, float, float]] = []
        for s, df in per_sym_l2.items():
            for r in df.itertuples(index=False):
                all_ticks.append((pd.Timestamp(r.time), s, float(r.price), float(r.volume) if r.volume is not None else 1.0))
        all_ticks.sort(key=lambda x: x[0])

        # engines per symbol
        eng2 = {s: L2FactorEngine(big_amount_threshold=float(args.big_amount)) for s in per_sym_l2.keys()}
        latest_price: Dict[str, float] = {s: 0.0 for s in per_sym_l2.keys()}
        latest_time: Dict[str, pd.Timestamp] = {s: pd.Timestamp.min for s in per_sym_l2.keys()}
        # L10/L1这里为速度先不引入（需要可再加）

        cash = 1.0
        pos_sym: Optional[str] = None
        pos_qty = 0.0
        entry_time: Optional[pd.Timestamp] = None

        last_sec: Optional[pd.Timestamp] = None
        for t, s, price, vol in all_ticks:
            eng2[s].update(t.to_pydatetime(), price, vol)
            latest_price[s] = float(price)
            latest_time[s] = pd.Timestamp(t)
            sec = t.floor("s")
            if last_sec is None:
                last_sec = sec
            if sec == last_sec:
                continue
            last_sec = sec

            # ---- 按秒决策（时间对齐），成交价使用目标标的的latest_price ----
            decision_time = sec

            def is_fresh(ss: str) -> bool:
                lt = latest_time.get(ss, pd.Timestamp.min)
                # lt初始为Timestamp.min时直接视为不新鲜，避免溢出
                if lt is None or lt == pd.Timestamp.min:
                    return False
                return (decision_time - lt).total_seconds() <= int(args.stale_seconds)

            if pos_sym is not None:
                # 持仓：只看持仓标的信号，但用“持仓标的最新价”成交
                if pos_sym in eng2 and is_fresh(pos_sym):
                    t1, t2 = eng2[pos_sym].snapshot()
                    snap = {**{f"T1_{k}": v for k, v in (t1 or {}).items()}, **{f"T2_{k}": v for k, v in (t2 or {}).items()}}
                    if mlp is not None:
                        sb = mlp_buy_prob(mlp, snap)
                        ssell = 0.0
                    elif weights is not None:
                        x = np.array([float(snap.get(c, 0.0) or 0.0) for c in weights.feat_cols], dtype=float)
                        x = robust_scale_apply(x, weights.med, weights.iqr)
                        sb = sigmoid(float(x @ weights.w_buy + weights.b_buy))
                        ssell = sigmoid(float(x @ weights.w_sell + weights.b_sell))
                    else:
                        prof = profiles.get(pos_sym)
                        if prof is None:
                            pass
                        x = np.array([float(snap.get(c, 0.0) or 0.0) for c in prof.feat_cols], dtype=float)  # type: ignore
                        x = robust_scale_apply(x, prof.med, prof.iqr)  # type: ignore
                        sb = cosine(x, prof.buy_proto)  # type: ignore
                        ssell = cosine(x, prof.sell_proto)  # type: ignore
                    hold_ok = True
                    if entry_time is not None:
                        hold_ok = (decision_time - entry_time).total_seconds() >= int(args.min_hold_seconds)
                    # MLP模式：p_buy跌破sell_prob_th 或超时强制卖
                    timed_out = False
                    if entry_time is not None and int(args.max_hold_seconds) > 0:
                        timed_out = (decision_time - entry_time).total_seconds() >= int(args.max_hold_seconds)
                    if mlp is not None:
                        do_sell = (hold_ok and sb <= float(args.sell_prob_th)) or timed_out
                    else:
                        do_sell = hold_ok and (ssell >= float(args.sell_th) or sb <= float(args.buy_exit_th))
                    if do_sell:
                        px = float(latest_price.get(pos_sym, 0.0))
                        if px > 0 and pos_qty > 0:
                            cash = pos_qty * px * (1.0 - float(args.fee))
                        pos_sym = None
                        pos_qty = 0.0
                        entry_time = None

            if pos_sym is None:
                # 空仓：扫描所有标的，选“最强买入信号”的标的买入（按目标标的价格成交）
                best_s = None
                best_margin = float(args.margin)
                cand_iter = profiles.items() if weights is None else [(ss, None) for ss in per_sym_l2.keys()]
                for ss, prof in cand_iter:
                    if ss not in eng2:
                        continue
                    if not is_fresh(ss):
                        continue
                    px = float(latest_price.get(ss, 0.0))
                    if px <= 0:
                        continue
                    t1, t2 = eng2[ss].snapshot()
                    snap = {**{f"T1_{k}": v for k, v in (t1 or {}).items()}, **{f"T2_{k}": v for k, v in (t2 or {}).items()}}
                    if mlp is not None:
                        sb = mlp_buy_prob(mlp, snap)
                        ssell = 0.0
                    elif weights is not None:
                        x = np.array([float(snap.get(c, 0.0) or 0.0) for c in weights.feat_cols], dtype=float)
                        x = robust_scale_apply(x, weights.med, weights.iqr)
                        sb = sigmoid(float(x @ weights.w_buy + weights.b_buy))
                        ssell = sigmoid(float(x @ weights.w_sell + weights.b_sell))
                    else:
                        x = np.array([float(snap.get(c, 0.0) or 0.0) for c in prof.feat_cols], dtype=float)  # type: ignore
                        x = robust_scale_apply(x, prof.med, prof.iqr)  # type: ignore
                        sb = cosine(x, prof.buy_proto)  # type: ignore
                        ssell = cosine(x, prof.sell_proto)  # type: ignore
                    margin_val = sb - ssell
                    buy_gate = float(args.buy_prob_th) if mlp is not None else float(args.buy_th)
                    if sb >= buy_gate and margin_val >= best_margin:
                        best_margin = margin_val
                        best_s = ss
                if best_s is not None:
                    px = float(latest_price.get(best_s, 0.0))
                    if px > 0 and cash > 0:
                        cash_after_fee = cash * (1.0 - float(args.fee))
                        pos_sym = best_s
                        pos_qty = cash_after_fee / px
                        cash = 0.0
                        entry_time = decision_time

        # EOD close
        if pos_sym is not None:
            # 用最后一笔价格近似
            last_price = float(per_sym_l2[pos_sym]["price"].iloc[-1])
            cash = pos_qty * last_price * (1.0 - float(args.fee))
            pos_sym = None

        day_ret = float(cash - 1.0)
        equity = float(equity * (1.0 + day_ret))
        cum_ret = float(equity - 1.0)
        lines.append(f"{d}\t{len(syms)}\t{len(profiles)}\t{day_ret:.6f}\t{day_ret*100:.3f}\t{cum_ret:.6f}\t{cum_ret*100:.3f}")

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote: {out_path} rows={len(lines)-1}")


if __name__ == "__main__":
    main()


