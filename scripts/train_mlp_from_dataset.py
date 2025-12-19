#!/usr/bin/env python
# coding: utf-8
"""
从 generate_l2_mlp_dataset_h60.py 输出的TSV训练一个小型MLP（二分类：买/不买）。
纯numpy实现，避免额外依赖。

输出：
- model.json（包含特征列、robust标准化参数、MLP权重）
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import List, Tuple

import numpy as np
import pandas as pd


def robust_scale_fit(X: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    med = np.nanmedian(X, axis=0)
    p25 = np.nanpercentile(X, 25, axis=0)
    p75 = np.nanpercentile(X, 75, axis=0)
    iqr = np.maximum(p75 - p25, 1e-9)
    return med, iqr


def robust_scale_apply(X: np.ndarray, med: np.ndarray, iqr: np.ndarray) -> np.ndarray:
    return (X - med) / iqr


def sigmoid(z: np.ndarray) -> np.ndarray:
    z = np.clip(z, -50, 50)
    return 1.0 / (1.0 + np.exp(-z))


def relu(z: np.ndarray) -> np.ndarray:
    return np.maximum(z, 0.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset_tsv", default="reports/backtest/mlp_dataset_h60_l2.tsv")
    ap.add_argument("--out_json", default="reports/backtest/mlp_buy_h60_l2.json")
    ap.add_argument("--hidden", type=int, default=32)
    ap.add_argument("--lr", type=float, default=0.02)
    ap.add_argument("--l2", type=float, default=1e-3)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--clip_x", type=float, default=5.0)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    df = pd.read_csv(args.dataset_tsv, sep="\t")
    if df.empty:
        raise SystemExit("dataset empty")
    feat_cols: List[str] = [c for c in df.columns if c.startswith(("T1_", "T2_"))]
    feat_cols = sorted(feat_cols)
    X_raw = df[feat_cols].apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
    X_raw = np.nan_to_num(X_raw, nan=0.0, posinf=0.0, neginf=0.0)
    y = df["y"].astype(int).to_numpy()

    med, iqr = robust_scale_fit(X_raw)
    X = robust_scale_apply(X_raw, med, iqr)
    if float(args.clip_x) > 0:
        X = np.clip(X, -float(args.clip_x), float(args.clip_x))

    rng = np.random.default_rng(int(args.seed))
    n, d = X.shape
    h = int(args.hidden)

    # class weights: emphasize avoiding false positives -> give negative a bit more weight
    pos = float(np.mean(y))
    w_pos = 0.5 / max(pos, 1e-9)
    w_neg = 0.5 / max(1.0 - pos, 1e-9)
    sample_w = np.where(y == 1, w_pos, w_neg).astype(float)

    # init
    W1 = rng.normal(0, 0.05, size=(d, h))
    b1 = np.zeros(h)
    W2 = rng.normal(0, 0.05, size=(h, 1))
    b2 = np.zeros(1)

    idx = np.arange(n)
    bs = int(args.batch)
    lr0 = float(args.lr)

    for ep in range(int(args.epochs)):
        rng.shuffle(idx)
        for start in range(0, n, bs):
            j = idx[start : start + bs]
            Xb = X[j]
            yb = y[j].reshape(-1, 1).astype(float)
            wb = sample_w[j].reshape(-1, 1)

            z1 = Xb @ W1 + b1
            a1 = relu(z1)
            z2 = a1 @ W2 + b2
            p = sigmoid(z2)

            # weighted BCE gradient
            diff = (p - yb) * wb  # (B,1)
            gW2 = (a1.T @ diff) / len(j) + float(args.l2) * W2
            gb2 = np.mean(diff, axis=0)

            da1 = diff @ W2.T
            dz1 = da1 * (z1 > 0)
            gW1 = (Xb.T @ dz1) / len(j) + float(args.l2) * W1
            gb1 = np.mean(dz1, axis=0)

            lr = lr0 / (1.0 + 0.05 * ep)
            W2 -= lr * gW2
            b2 -= lr * gb2
            W1 -= lr * gW1
            b1 -= lr * gb1

    out = {
        "feature_cols": feat_cols,
        "robust_scale": {"median": med.tolist(), "iqr": iqr.tolist(), "clip_x": float(args.clip_x)},
        "mlp": {
            "hidden": h,
            "W1": W1.tolist(),
            "b1": b1.tolist(),
            "W2": W2.reshape(-1).tolist(),
            "b2": float(b2[0]),
        },
        "meta": {"n_samples": int(n), "pos_rate": float(pos)},
    }
    out_path = Path(args.out_json)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"trained mlp: n={n} pos_rate={pos:.4f} -> {out_path}")


if __name__ == "__main__":
    main()


