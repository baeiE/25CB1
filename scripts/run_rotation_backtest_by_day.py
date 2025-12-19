#!/usr/bin/env python
# coding: utf-8
"""
按天分批跑“日内轮动逐笔回测”（单账户）：
- 每次运行处理 batch_size 天
- 结果追加写入 JSONL，便于断点续跑
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.module6_trading.backend.optimized_state_machine import (
    _normalize_db_config,
    run_daily_rotation_backtest_t1t2_one_day,
)


def read_done_dates(path: Path) -> set[str]:
    if not path.exists():
        return set()
    done = set()
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                d = obj.get("date")
                if d:
                    done.add(str(d))
            except Exception:
                continue
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="src/module6_trading/configs/module6_config.yaml")
    ap.add_argument("--out", default="reports/backtest/rotation_t1t2_daily.jsonl")
    ap.add_argument("--batch_size", type=int, default=1)
    ap.add_argument("--buy", type=float, default=35)
    ap.add_argument("--sell", type=float, default=3)
    ap.add_argument("--fee", type=float, default=0.0002)
    ap.add_argument("--big_amount", type=float, default=500000.0)
    ap.add_argument("--min_ticks", type=int, default=200)
    ap.add_argument("--min_span_seconds", type=int, default=60)
    ap.add_argument("--sell_streak", type=int, default=3)
    ap.add_argument("--min_hold_seconds", type=float, default=1.0)
    ap.add_argument("--max_ticks_per_symbol", type=int, default=0)
    ap.add_argument("--max_dates", type=int, default=0)
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    db = _normalize_db_config(cfg["database"])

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

    if args.max_dates and len(dates) > args.max_dates:
        dates = dates[-args.max_dates:]

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    done = read_done_dates(out_path)
    pending = [d for d in dates if d not in done]

    if not pending:
        print(json.dumps({"status": "complete", "days": len(dates), "out": str(out_path)}, ensure_ascii=False))
        return

    batch = pending[: max(1, args.batch_size)]
    with out_path.open("a", encoding="utf-8") as f:
        for d in batch:
            row = run_daily_rotation_backtest_t1t2_one_day(
                db_config=db,
                date=d,
                buy_threshold=args.buy,
                sell_threshold=args.sell,
                fee_rate=args.fee,
                big_amount_threshold=args.big_amount,
                min_ticks_per_symbol=args.min_ticks,
                min_span_seconds=args.min_span_seconds,
                sell_streak_required=args.sell_streak,
                min_hold_seconds=args.min_hold_seconds,
                max_ticks_per_symbol=args.max_ticks_per_symbol,
                strategy_params=None,
            )
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            print(json.dumps({"done_date": d, "row": row}, ensure_ascii=False))

    print(json.dumps({"status": "partial", "processed": len(batch), "remaining": len(pending) - len(batch), "out": str(out_path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()


