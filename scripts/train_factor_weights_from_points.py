#!/usr/bin/env python
# coding: utf-8
"""
从区间提取的 points_*.tsv 训练“因子权重”（逻辑回归，纯numpy实现）

目标：
- 训练 buy_model：BUY=1, SELL=0
- 训练 sell_model：SELL=1, BUY=0

说明：
- 只使用 L2 可在线计算的特征：T1_* 与 T2_*（避免轮动回测时缺失L10/L1）
- 输出 weights.json + weights.tsv，供轮动回测脚本读取
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import List, Dict, Any, Tuple

import numpy as np
import pandas as pd


def sigmoid(z: np.ndarray) -> np.ndarray:
    z = np.clip(z, -50, 50)
    return 1.0 / (1.0 + np.exp(-z))


def robust_scale_fit(X: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    med = np.nanmedian(X, axis=0)
    p25 = np.nanpercentile(X, 25, axis=0)
    p75 = np.nanpercentile(X, 75, axis=0)
    iqr = np.maximum(p75 - p25, 1e-9)
    return med, iqr


def robust_scale_apply(X: np.ndarray, med: np.ndarray, iqr: np.ndarray) -> np.ndarray:
    return (X - med) / iqr


def fit_logreg(
    X: np.ndarray,
    y: np.ndarray,
    *,
    lr: float = 0.1,
    l2: float = 1e-3,
    iters: int = 500,
) -> Tuple[np.ndarray, float]:
    """
    L2正则逻辑回归（batch GD）
    返回 (w, b)
    """
    n, d = X.shape
    w = np.zeros(d, dtype=float)
    b = 0.0
    # class balance
    pos = float(np.mean(y))
    w_pos = 0.5 / max(pos, 1e-9)
    w_neg = 0.5 / max(1.0 - pos, 1e-9)

    for step in range(int(iters)):
        p = sigmoid(X @ w + b)
        # weighted gradient
        wt = np.where(y > 0.5, w_pos, w_neg)
        diff = (p - y) * wt
        gw = (X.T @ diff) / n + l2 * w
        gb = float(np.mean(diff))
        # mild lr decay for stability
        lr_t = float(lr) / (1.0 + 0.002 * step)
        w -= lr_t * gw
        b -= lr_t * gb
    return w, float(b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--points_glob", default="reports/backtest/interval_extract/points_*_h60.tsv")
    ap.add_argument("--out_dir", default="reports/backtest/factor_weights")
    ap.add_argument("--lr", type=float, default=0.12)
    ap.add_argument("--l2", type=float, default=5e-2, help="正则建议>=1e-2，避免权重爆炸")
    ap.add_argument("--iters", type=int, default=1200)
    ap.add_argument("--clip_x", type=float, default=5.0, help="robust标准化后对特征做裁剪（winsorize）")
    ap.add_argument("--clip_w", type=float, default=10.0, help="训练后对权重做裁剪，避免极端系数")
    args = ap.parse_args()

    files = sorted(Path(".").glob(args.points_glob))
    if not files:
        raise SystemExit(f"no points files matched: {args.points_glob}")

    dfs = []
    for f in files:
        df = pd.read_csv(f, sep="\t")
        df["__file__"] = str(f)
        dfs.append(df)
    pts = pd.concat(dfs, ignore_index=True)

    # features: T1_*/T2_* numeric columns
    feat_cols: List[str] = []
    for c in pts.columns:
        if c.startswith(("T1_", "T2_")):
            feat_cols.append(c)
    feat_cols = sorted(feat_cols)
    if not feat_cols:
        raise SystemExit("no T1_/T2_ features found")

    X_raw = pts[feat_cols].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    X_raw = np.nan_to_num(X_raw, nan=0.0, posinf=0.0, neginf=0.0)
    med, iqr = robust_scale_fit(X_raw)
    X = robust_scale_apply(X_raw, med, iqr)
    if float(args.clip_x) > 0:
        X = np.clip(X, -float(args.clip_x), float(args.clip_x))

    kind = pts["kind"].astype(str).to_numpy()
    y_buy = (kind == "BUY").astype(float)
    y_sell = (kind == "SELL").astype(float)

    w_buy, b_buy = fit_logreg(X, y_buy, lr=float(args.lr), l2=float(args.l2), iters=int(args.iters))
    w_sell, b_sell = fit_logreg(X, y_sell, lr=float(args.lr), l2=float(args.l2), iters=int(args.iters))
    if float(args.clip_w) > 0:
        w_buy = np.clip(w_buy, -float(args.clip_w), float(args.clip_w))
        w_sell = np.clip(w_sell, -float(args.clip_w), float(args.clip_w))

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / "weights_h60_l2.json"
    out_tsv = out_dir / "weights_h60_l2.tsv"

    payload: Dict[str, Any] = {
        "feature_cols": feat_cols,
        "robust_scale": {"median": med.tolist(), "iqr": iqr.tolist()},
        "buy_model": {"w": w_buy.tolist(), "b": b_buy},
        "sell_model": {"w": w_sell.tolist(), "b": b_sell},
        "meta": {"points_files": [str(f) for f in files], "n_samples": int(len(pts))},
    }
    out_json.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    dfw = pd.DataFrame({
        "feature": feat_cols,
        "w_buy": w_buy,
        "w_sell": w_sell,
    })
    dfw.to_csv(out_tsv, sep="\t", index=False, encoding="utf-8")
    print(f"trained on {len(pts)} samples from {len(files)} files")
    print(f"wrote: {out_json}")
    print(f"wrote: {out_tsv}")


if __name__ == "__main__":
    main()


