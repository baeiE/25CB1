#!/usr/bin/env python
# coding: utf-8

from __future__ import annotations

import argparse
from pathlib import Path

import psycopg2
import yaml

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.module6_trading.backend.optimized_state_machine import _normalize_db_config


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="src/module6_trading/configs/module6_config.yaml")
    ap.add_argument("--limit", type=int, default=0, help="输出最近N行（0表示全量）")
    ap.add_argument("--out", default="", help="可选：输出到TSV文件")
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    db = _normalize_db_config(cfg["database"])

    conn = psycopg2.connect(**db)
    try:
        with conn.cursor() as cur:
            if args.limit and args.limit > 0:
                cur.execute(
                    "SELECT trade_date, params_json, metrics_json "
                    "FROM daily_strategy_params "
                    "ORDER BY trade_date DESC "
                    "LIMIT %s",
                    (args.limit,)
                )
                rows = cur.fetchall()
            else:
                cur.execute(
                    "SELECT trade_date, params_json, metrics_json "
                    "FROM daily_strategy_params "
                    "ORDER BY trade_date ASC"
                )
                rows = cur.fetchall()
    finally:
        conn.close()

    lines = []
    lines.append("trade_date\tbuy\tsell\tday_return\tequity\tcum_return\ttrade_count\tsymbols\talpha_t1\tw_t1_m\tw_t2_m")
    equity = 1.0
    tmp = []

    # 如果是limit模式，rows是倒序（DESC），为了得到正确的累计收益，需要先按时间升序计算
    ordered = list(reversed(rows)) if (args.limit and args.limit > 0) else rows

    for d, p, m in ordered:
        p = p or {}
        m = m or {}
        next_params = p.get("next_params") or {}
        model_params = p.get("model_params") or {}
        trade = (m.get("trade") or {})
        buy = float(next_params.get("buy_threshold") or 0.0)
        sell = float(next_params.get("sell_threshold") or 0.0)
        day_return = float(trade.get("day_return") or 0.0)
        trade_count = int(trade.get("trade_count") or 0)
        symbols = int(trade.get("symbols") or 0)
        alpha_t1 = float(model_params.get("alpha_t1") or 0.0) if model_params else 0.0
        w1 = (model_params.get("l2_weights_t1") or {})
        w2 = (model_params.get("l2_weights_t2") or {})
        w_t1_m = float(w1.get("m") or 0.0) if model_params else 0.0
        w_t2_m = float(w2.get("m") or 0.0) if model_params else 0.0
        equity *= (1.0 + day_return)
        cum_return = equity - 1.0
        tmp.append((d, buy, sell, day_return, equity, cum_return, trade_count, symbols, alpha_t1, w_t1_m, w_t2_m))

    # 输出顺序：limit模式保持DESC；全量模式保持ASC
    out_rows = reversed(tmp) if (args.limit and args.limit > 0) else tmp
    for d, buy, sell, day_return, equity, cum_return, trade_count, symbols, alpha_t1, w_t1_m, w_t2_m in out_rows:
        lines.append(
            f"{d}\t{buy:.2f}\t{sell:.2f}\t{day_return:.6f}\t{equity:.6f}\t{cum_return:.6f}\t{trade_count}\t{symbols}\t"
            f"{alpha_t1:.4f}\t{w_t1_m:.2f}\t{w_t2_m:.2f}"
        )

    out = "\n".join(lines)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(out + "\n", encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()


