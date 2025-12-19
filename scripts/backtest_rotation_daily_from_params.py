#!/usr/bin/env python
# coding: utf-8
"""
按日期全量回测：单账户、全仓、同一时间仅持有一只标的（轮动）。

逻辑符合用户描述：
- 当天只允许同时持有一只标的（全仓）
- 卖出后，再等待当天后续买入信号（可能换标的，也可能同标的再次买入）
- 每天使用 daily_strategy_params 里该日期的 trade_params + model_params

输出：每个日期一行（day_return、equity、trade_count、win_rate、回撤等）

用法：
python scripts/backtest_rotation_daily_from_params.py --out reports/backtest/rotation_daily_from_params.tsv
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
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default="", help="可选：起始日期 YYYY-MM-DD")
    ap.add_argument("--end", default="", help="可选：结束日期 YYYY-MM-DD")
    ap.add_argument("--heartbeat", type=float, default=0.0)
    ap.add_argument("--max_ticks_per_symbol", type=int, default=0)
    ap.add_argument("--min_ticks_per_symbol", type=int, default=200)
    ap.add_argument("--min_span_seconds", type=int, default=60)
    ap.add_argument("--sell_streak_required", type=int, default=3)
    ap.add_argument("--min_hold_seconds", type=float, default=1.0)
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    db = _normalize_db_config(cfg["database"])

    conn = psycopg2.connect(**db)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT trade_date, params_json FROM daily_strategy_params ORDER BY trade_date ASC")
            rows = cur.fetchall()
    finally:
        conn.close()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    equity = 1.0
    lines = []
    lines.append(
        "trade_date\tday_return\tequity\tcum_return\ttrade_count\twin_rate\tmax_drawdown\treturn_vol\tmax_loss_streak\tsymbols"
    )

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
            res = {
                "date": d_str,
                "symbols": 0,
                "day_return": 0.0,
                "trade_count": 0,
                "win_rate": 0.0,
                "max_drawdown": 0.0,
                "return_vol": 0.0,
                "max_loss_streak": 0,
            }
        else:
            res = run_daily_rotation_backtest_t1t2_one_day(
                db_config=db,
                date=d_str,
                buy_threshold=buy,
                sell_threshold=sell,
                fee_rate=fee,
                big_amount_threshold=big_amount,
                min_ticks_per_symbol=args.min_ticks_per_symbol,
                min_span_seconds=args.min_span_seconds,
                sell_streak_required=args.sell_streak_required,
                min_hold_seconds=args.min_hold_seconds,
                max_ticks_per_symbol=args.max_ticks_per_symbol,
                heartbeat_seconds=args.heartbeat,
                strategy_params=model_params,
                return_trades=False,
                symbol=None,  # 轮动：同一时间只持有一只标的
            )

        day_ret = float(res.get("day_return", 0.0) or 0.0)
        equity *= (1.0 + day_ret)
        cum = equity - 1.0
        tc = int(res.get("trade_count", 0) or 0)
        win = float(res.get("win_rate", 0.0) or 0.0)
        dd = float(res.get("max_drawdown", 0.0) or 0.0)
        vol = float(res.get("return_vol", 0.0) or 0.0)
        streak = int(res.get("max_loss_streak", 0) or 0)
        symbols = int(res.get("symbols", 0) or 0)

        lines.append(
            f"{d_str}\t{day_ret:.6f}\t{equity:.6f}\t{cum:.6f}\t{tc}\t{win:.4f}\t{dd:.6f}\t{vol:.6f}\t{streak}\t{symbols}"
        )

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote: {out_path}  rows={len(lines)-1}")


if __name__ == "__main__":
    main()


