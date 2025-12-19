#!/usr/bin/env python
# coding: utf-8
"""
用 daily_strategy_params 里“每日参数”做全量按日回测（全仓单标）。

说明：
- 每日使用该日记录的 trade_params + model_params
- 交易逻辑复用 run_daily_rotation_backtest_t1t2_one_day，但限定 symbol=单标（等价全仓单标）
- 输出：日期、日收益、累计权益、交易数、胜率、回撤等

用法：
python scripts/backtest_single_symbol_daily_from_params.py --symbol 113672.SH --out reports/backtest/single_symbol_daily.tsv
"""

from __future__ import annotations

import argparse
from pathlib import Path

import psycopg2
import yaml

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.module6_trading.backend.optimized_state_machine import (
    _normalize_db_config,
    run_daily_rotation_backtest_t1t2_one_day,
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="src/module6_trading/configs/module6_config.yaml")
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default="", help="可选：起始日期 YYYY-MM-DD")
    ap.add_argument("--end", default="", help="可选：结束日期 YYYY-MM-DD")
    ap.add_argument("--heartbeat", type=float, default=0.0)
    ap.add_argument("--max_ticks_per_symbol", type=int, default=0)
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    db = _normalize_db_config(cfg["database"])

    conn = psycopg2.connect(**db)
    try:
        with conn.cursor() as cur:
            q = "SELECT trade_date, params_json FROM daily_strategy_params ORDER BY trade_date ASC"
            cur.execute(q)
            rows = cur.fetchall()
    finally:
        conn.close()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    equity = 1.0
    lines = []
    lines.append("trade_date\tsymbol\tday_return\tequity\tcum_return\ttrade_count\twin_rate\tmax_drawdown\treturn_vol\tmax_loss_streak")

    for d, p in rows:
        d_str = str(d)
        if args.start and d_str < args.start:
            continue
        if args.end and d_str > args.end:
            continue

        p = p or {}
        trade_params = p.get("trade_params") or {}
        model_params = p.get("model_params") or None
        buy = float(trade_params.get("buy_threshold") or 0.0)
        sell = float(trade_params.get("sell_threshold") or 0.0)
        fee = float(trade_params.get("fee_rate") or 0.0002)
        big_amount = float(trade_params.get("big_amount_threshold") or 500000.0)

        if buy <= 0 or sell <= 0:
            # 没有参数就跳过（或当0处理）
            day_ret = 0.0
            tc = 0
            win = 0.0
            dd = 0.0
            vol = 0.0
            streak = 0
        else:
            res = run_daily_rotation_backtest_t1t2_one_day(
                db_config=db,
                date=d_str,
                buy_threshold=buy,
                sell_threshold=sell,
                fee_rate=fee,
                big_amount_threshold=big_amount,
                min_ticks_per_symbol=200,
                min_span_seconds=60,
                sell_streak_required=3,
                min_hold_seconds=1.0,
                max_ticks_per_symbol=args.max_ticks_per_symbol,
                heartbeat_seconds=args.heartbeat,
                strategy_params=model_params,
                return_trades=False,
                symbol=args.symbol,
            )
            day_ret = float(res.get("day_return", 0.0) or 0.0)
            tc = int(res.get("trade_count", 0) or 0)
            win = float(res.get("win_rate", 0.0) or 0.0)
            dd = float(res.get("max_drawdown", 0.0) or 0.0)
            vol = float(res.get("return_vol", 0.0) or 0.0)
            streak = int(res.get("max_loss_streak", 0) or 0)

        equity *= (1.0 + day_ret)
        cum = equity - 1.0
        lines.append(
            f"{d_str}\t{args.symbol}\t{day_ret:.6f}\t{equity:.6f}\t{cum:.6f}\t{tc}\t{win:.4f}\t{dd:.6f}\t{vol:.6f}\t{streak}"
        )

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote: {out_path}  rows={len(lines)-1}")


if __name__ == "__main__":
    main()


