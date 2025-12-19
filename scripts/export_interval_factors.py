#!/usr/bin/env python
# coding: utf-8
"""
导出“区间因子值”明细表，方便人工核对计算是否正确。

输出列：
- time, trade_id, price, volume
- T1_* (L2 20s窗口快照)
- T2_* (L2 40s窗口快照)
- T3_* (L10 120s窗口快照)
- T4_* (L10 300s窗口快照)
- T5_* (L1 480s窗口快照)
- T6_* (L1 900s窗口快照)

用法示例：
python scripts/export_interval_factors.py --date 2025-12-10 --symbol 000001.SZ --out reports/backtest/factors_2025-12-10_000001.tsv --sample_every_ticks 10
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Dict, Any, List

import yaml

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.module6_trading.backend.optimized_state_machine import _normalize_db_config, DataLoader
from src.module6_trading.backend.l2_factor_engine import L2FactorEngine
from src.module6_trading.backend.l10_factor_engine import L10FactorEngine
from src.module6_trading.backend.l1_factor_engine import L1FactorEngine


def _prefixed(d: Dict[str, Any], prefix: str, keys: List[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k in keys:
        out[f"{prefix}{k}"] = d.get(k, "")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="src/module6_trading/configs/module6_config.yaml")
    ap.add_argument("--date", required=True)
    ap.add_argument("--symbol", default="", help="不填则自动选当日L2数据量最大的标的")
    ap.add_argument("--out", required=True)
    ap.add_argument("--sample_every_ticks", type=int, default=10, help="每N笔导出一行（降低文件体积）")
    ap.add_argument("--max_rows", type=int, default=5000, help="最多导出多少行（采样后）")
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    db = _normalize_db_config(cfg["database"])
    loader = DataLoader(db)

    date = args.date
    sym = args.symbol.strip()

    if not sym:
        # 选当日L2最多的标的，确保有数据可核对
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
                    LIMIT 1
                    """,
                    (date,)
                )
                row = cur.fetchone()
                if not row:
                    raise RuntimeError(f"date={date} no L2 data")
                sym = row[0]
        finally:
            conn.close()

    l2 = loader.load_l2_series(sym, date).sort_values("time")
    if l2.empty:
        raise RuntimeError(f"{sym} {date} L2 empty")

    l10 = loader.load_l10_series(sym, date)
    if not l10.empty:
        l10 = l10.sort_values("time")

    l1 = loader.load_l1_series(sym, date)
    if not l1.empty:
        l1 = l1.sort_values("time")

    l2_eng = L2FactorEngine()
    l10_eng = L10FactorEngine()
    l1_eng = L1FactorEngine()

    i10 = 0
    i1 = 0

    # 固定输出的字段集合（确保列稳定）
    l2_keys = [
        "price_momentum_10s", "acceleration_10s", "breakout_strength",
        "big_trade_inflow_ratio", "big_trade_outflow_ratio", "buy_sell_amount_ratio",
        "volume_cv", "vwap", "atr_proxy", "chase_risk",
        "pullback_pct", "pullback_speed", "trade_speed", "pulse_intensity", "points"
    ]
    l10_keys = ["eat_order_speed", "wall_stability", "sell_wall_surge", "order_imbalance", "points"]
    l1_keys = ["trend_slope", "volatility", "price_position", "points"]

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    header_cols = [
        "date", "symbol", "time", "trade_id", "price", "volume",
        *[f"T1_{k}" for k in l2_keys],
        *[f"T2_{k}" for k in l2_keys],
        *[f"T3_{k}" for k in l10_keys],
        *[f"T4_{k}" for k in l10_keys],
        *[f"T5_{k}" for k in l1_keys],
        *[f"T6_{k}" for k in l1_keys],
    ]

    n_out = 0
    with out_path.open("w", encoding="utf-8") as f:
        f.write("\t".join(header_cols) + "\n")

        for idx, row in enumerate(l2.itertuples(index=False)):
            t = row.time
            price = float(row.price)
            vol = float(row.volume) if row.volume is not None else 1.0
            trade_id = getattr(row, "trade_id", "")

            l2_eng.update(t, price, vol)
            t1, t2 = l2_eng.snapshot()

            if not l10.empty:
                while i10 < len(l10) and l10["time"].iloc[i10] <= t:
                    r10 = l10.iloc[i10]
                    l10_eng.update(
                        r10["time"],
                        float(getattr(r10, "bid1_quantity", 0) or 0),
                        float(getattr(r10, "ask1_quantity", 0) or 0),
                        float(getattr(r10, "bid_total", 0) or 0),
                        float(getattr(r10, "ask_total", 0) or 0),
                    )
                    i10 += 1
            t3, t4 = l10_eng.snapshot()

            if not l1.empty:
                while i1 < len(l1) and l1["time"].iloc[i1] <= t:
                    r1 = l1.iloc[i1]
                    l1_eng.update(r1["time"], float(r1["price"]), float(getattr(r1, "volume", 0) or 0))
                    i1 += 1
            t5, t6 = l1_eng.snapshot()

            if args.sample_every_ticks and (idx % args.sample_every_ticks != 0):
                continue

            line = {
                "date": date,
                "symbol": sym,
                "time": str(t),
                "trade_id": str(trade_id),
                "price": price,
                "volume": vol,
            }
            line.update(_prefixed(t1, "T1_", l2_keys))
            line.update(_prefixed(t2, "T2_", l2_keys))
            line.update(_prefixed(t3, "T3_", l10_keys))
            line.update(_prefixed(t4, "T4_", l10_keys))
            line.update(_prefixed(t5, "T5_", l1_keys))
            line.update(_prefixed(t6, "T6_", l1_keys))

            f.write("\t".join(str(line.get(c, "")) for c in header_cols) + "\n")
            n_out += 1
            if n_out >= args.max_rows:
                break

    print(f"exported: {out_path}  rows={n_out}  date={date} symbol={sym}")


if __name__ == "__main__":
    main()


