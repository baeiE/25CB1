#!/usr/bin/env python
# coding: utf-8
"""
为“按日多次trial调参”做预加载缓存：同一天只读一次数据库。
"""

from __future__ import annotations

from typing import Dict, Any, Optional

from .optimized_state_machine import DataLoader, _normalize_db_config


def prepare_rotation_day_data(
    db_config: dict,
    date: str,
    *,
    symbol: Optional[str] = None,
    min_ticks_per_symbol: int = 200,
    min_span_seconds: int = 60,
    max_ticks_per_symbol: int = 0,
) -> Dict[str, Any]:
    """
    返回可传给 run_daily_rotation_backtest_t1t2_one_day(prepared_data=...) 的结构：
    - per_symbol_l2/l10/l1
    - all_ticks
    """
    db = _normalize_db_config(db_config)
    loader = DataLoader(db)

    # symbols：单标或全市场
    if symbol:
        symbols = [symbol]
    else:
        import psycopg2
        conn = psycopg2.connect(**db)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT DISTINCT level2_symbol
                    FROM market_data
                    WHERE level1_date = %s AND COALESCE(NULLIF(latest_price, 0), trade_price) > 0
                    ORDER BY level2_symbol
                    """,
                    (date,)
                )
                symbols = [r[0] for r in cur.fetchall()]
        finally:
            conn.close()

    per_symbol_l2: Dict[str, Any] = {}
    per_symbol_l10: Dict[str, Any] = {}
    per_symbol_l1: Dict[str, Any] = {}

    for sym in symbols:
        l2_df = loader.load_l2_series(sym, date)
        if l2_df.empty:
            continue
        l2_df = l2_df.sort_values("time")
        if max_ticks_per_symbol and len(l2_df) > max_ticks_per_symbol:
            l2_df = l2_df.iloc[:max_ticks_per_symbol]

        if len(l2_df) < min_ticks_per_symbol:
            continue
        span = (l2_df["time"].iloc[-1] - l2_df["time"].iloc[0]).total_seconds()
        if span < min_span_seconds:
            continue

        per_symbol_l2[sym] = l2_df[["time", "price", "volume"]].copy()

        l10_df = loader.load_l10_series(sym, date)
        if l10_df is not None and not l10_df.empty:
            per_symbol_l10[sym] = l10_df.sort_values("time")

        l1_df = loader.load_l1_series(sym, date)
        if l1_df is not None and not l1_df.empty:
            per_symbol_l1[sym] = l1_df[["time", "price", "volume"]].copy().sort_values("time")

    all_ticks = []
    for sym, df in per_symbol_l2.items():
        for row in df.itertuples(index=False):
            all_ticks.append((row.time, sym, float(row.price), float(row.volume) if row.volume is not None else 1.0))
    all_ticks.sort(key=lambda x: x[0])

    return {
        "date": date,
        "symbols": list(per_symbol_l2.keys()),
        "per_symbol_l2": per_symbol_l2,
        "per_symbol_l10": per_symbol_l10,
        "per_symbol_l1": per_symbol_l1,
        "all_ticks": all_ticks,
    }


