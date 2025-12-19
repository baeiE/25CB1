#!/usr/bin/env python
# coding: utf-8
"""
按日walk-forward生成“每日参数”并落库：
- 用昨日参数交易今日（回测）
- 收盘后在今日数据上做局部网格，找今日最优
- 用递减学习率将参数向今日最优靠拢，作为明日参数
- 每日写入 daily_strategy_params（trade_date -> params_json, metrics_json）

注意：不造模拟数据；只读库中真实数据。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import math

import yaml
import psycopg2

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.module6_trading.backend.optimized_state_machine import (
    _normalize_db_config,
    run_daily_rotation_backtest_t1t2_one_day,
)
from src.module6_trading.backend.reverse_learning import reverse_learn_for_day
from src.module6_trading.backend.rotation_preload import prepare_rotation_day_data


def ensure_table(conn):
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS daily_strategy_params (
                trade_date DATE PRIMARY KEY,
                params_json JSONB NOT NULL,
                metrics_json JSONB,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_daily_strategy_params_created_at
            ON daily_strategy_params(created_at)
        """)
    conn.commit()

def acquire_lock(conn) -> bool:
    """
    防并发：同一时间只允许一个walk-forward写 daily_strategy_params。
    使用pg advisory lock，不影响其他表。
    """
    with conn.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(%s)", (60606061,))
        ok = cur.fetchone()[0]
    conn.commit()
    return bool(ok)


def already_done(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT trade_date FROM daily_strategy_params")
        return {str(r[0]) for r in cur.fetchall()}


def load_latest_state(conn):
    """断点续跑：读取最新一日的 next_params 与 eta。"""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT trade_date, params_json FROM daily_strategy_params ORDER BY trade_date DESC LIMIT 1"
        )
        row = cur.fetchone()
        if not row:
            return None
        d, p = row
        p = p or {}
        next_params = (p.get("next_params") or {})
        model_params = (p.get("model_params") or {})
        eta = float(p.get("eta") or 0.0)
        buy = float(next_params.get("buy_threshold") or 0.0)
        sell = float(next_params.get("sell_threshold") or 0.0)
        return {"last_date": str(d), "buy": buy, "sell": sell, "eta": eta, "model": model_params}


def save_row(conn, d: str, params: dict, metrics: dict):
    def _json_default(o):
        # pandas.Timestamp / datetime
        if hasattr(o, "to_pydatetime"):
            try:
                return o.to_pydatetime().isoformat(sep=" ")
            except Exception:
                return str(o)
        if hasattr(o, "isoformat"):
            try:
                return o.isoformat()
            except Exception:
                return str(o)
        # numpy scalar
        if hasattr(o, "item"):
            try:
                return o.item()
            except Exception:
                return str(o)
        return str(o)

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO daily_strategy_params(trade_date, params_json, metrics_json)
            VALUES (%s, %s::jsonb, %s::jsonb)
            ON CONFLICT(trade_date) DO UPDATE
            SET params_json=EXCLUDED.params_json,
                metrics_json=EXCLUDED.metrics_json
            """,
            (
                d,
                json.dumps(params, ensure_ascii=False, default=_json_default),
                json.dumps(metrics, ensure_ascii=False, default=_json_default),
            )
        )
    conn.commit()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="src/module6_trading/configs/module6_config.yaml")
    ap.add_argument("--start_buy", type=float, default=35)
    ap.add_argument("--start_sell", type=float, default=3)
    ap.add_argument("--fee", type=float, default=0.0002)
    ap.add_argument("--big_amount", type=float, default=500000.0)
    ap.add_argument("--min_ticks", type=int, default=200)
    ap.add_argument("--min_span_seconds", type=int, default=60)
    ap.add_argument("--max_ticks_per_symbol", type=int, default=0)
    ap.add_argument("--eta0", type=float, default=0.6)
    ap.add_argument("--eta_decay", type=float, default=0.9)
    ap.add_argument("--max_days", type=int, default=0)
    ap.add_argument("--grid_n", type=int, default=0, help="每个日期的网格边长；0表示不做网格，仅跑一次回测用于落库/快速验证")
    ap.add_argument("--heartbeat", type=float, default=5.0, help="回测心跳秒数；0关闭")
    ap.add_argument("--resume", action="store_true", help="断点续跑：从daily_strategy_params最新日期的下一天继续")
    ap.add_argument("--recompute_all", action="store_true", help="从最早有数据的日期开始按天顺序重算，并覆盖写入（用于完整学习路径）")
    ap.add_argument("--search_trials", type=int, default=30, help="每日局部搜索次数（含权重/过滤/阈值）。0表示不搜索")
    ap.add_argument("--search_seed", type=int, default=0, help="随机种子；0表示按日期hash")
    ap.add_argument("--search_method", default="random", choices=["random", "spsa"], help="每日调参方法：random随机搜索 或 spsa两点评估")
    ap.add_argument("--spsa_iters", type=int, default=15, help="SPSA迭代次数（每次2次评估）")
    ap.add_argument("--spsa_a", type=float, default=0.25, help="SPSA步长系数a")
    ap.add_argument("--spsa_c", type=float, default=0.15, help="SPSA扰动幅度c")
    ap.add_argument("--spsa_patience", type=int, default=5, help="SPSA若连续patience次无提升则提前停止")
    ap.add_argument("--reverse_horizon", type=int, default=20, choices=[20, 40, 60], help="逆向学习：未来X秒收益窗口")
    ap.add_argument("--reverse_window", type=int, default=3, help="逆向学习：买点前后±w秒")
    ap.add_argument("--record_trades", action="store_true", help="写入trades到metrics_json（体积大，默认关闭）")
    ap.add_argument("--enable_reverse_learning", action="store_true", help="启用逆向学习并写入reverse_learning（默认关闭）")
    ap.add_argument("--log", default="", help="可选：将每日日志追加写入JSONL文件")
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config, "r", encoding="utf-8"))
    db = _normalize_db_config(cfg["database"])
    conn = psycopg2.connect(**db)
    ensure_table(conn)

    if not acquire_lock(conn):
        print(json.dumps({"error": "another_walkforward_is_running"}, ensure_ascii=False))
        conn.close()
        return

    done = already_done(conn)

    with conn.cursor() as cur:
        cur.execute("""
            SELECT DISTINCT level1_date
            FROM market_data
            WHERE COALESCE(NULLIF(latest_price, 0), trade_price) > 0
            ORDER BY level1_date ASC
        """)
        dates = [str(r[0]) for r in cur.fetchall()]

    if args.max_days and len(dates) > args.max_days:
        dates = dates[-args.max_days:]

    buy = float(args.start_buy)
    sell = float(args.start_sell)
    eta = float(args.eta0)

    # 可学习模型参数（T1/T2权重 + L10/L1阈值 + soft权重）
    model = {
        "alpha_t1": 0.6,
        "l2_weights_t1": {
            "m": 30.0, "a": 15.0, "b_in": 20.0, "bs": 10.0,
            "b_out": -25.0, "sp": 15.0, "pu": 15.0,
            "risk": -20.0, "pb": -20.0, "br": 0.0,
        },
        "l2_weights_t2": {
            "m": 30.0, "a": 15.0, "b_in": 20.0, "bs": 10.0,
            "b_out": -25.0, "sp": 15.0, "pu": 15.0,
            "risk": -20.0, "pb": -20.0, "br": 0.0,
        },
        "l10_weights": {"imb": 0.0, "surge": 0.0},
        "l1_weights": {"trend": 0.0, "pos": 0.0, "vol": 0.0},
        "l10_max_sell_wall_surge": 0.15,
        "l10_min_order_imbalance": -0.25,
        "l1_min_trend_slope": 0.0,
        "l1_min_price_position": 0.4,
    }

    # 完整重算：从最早日期开始，覆盖写入（不使用resume）
    if args.recompute_all:
        done = set()
        args.resume = False

    # 断点续跑：从库中最新日期的下一天开始，并沿用 next_params
    if args.resume and not args.recompute_all:
        state = load_latest_state(conn)
        if state and state["buy"] > 0 and state["sell"] > 0:
            buy = float(state["buy"])
            sell = float(state["sell"])
            if state.get("model"):
                model = state["model"]
            eta = (float(state["eta"]) * float(args.eta_decay)) if state["eta"] else float(args.eta0)
            last_date = state["last_date"]
            dates = [d for d in dates if d > last_date]

    log_fp = None
    if args.log:
        Path(args.log).parent.mkdir(parents=True, exist_ok=True)
        log_fp = open(args.log, "a", encoding="utf-8")

    def objective(m: dict) -> float:
        """稳定目标：收益/胜率/交易数 - 回撤/波动"""
        r = float(m.get("day_return", 0.0) or 0.0)
        win = float(m.get("win_rate", 0.0) or 0.0)
        tc = int(m.get("trade_count", 0) or 0)
        dd = float(m.get("max_drawdown", 0.0) or 0.0)
        vol = float(m.get("return_vol", 0.0) or 0.0)
        # trade_bonus：避免1笔运气；但不鼓励高频
        trade_bonus = 8.0 * math.log(1.0 + tc)
        score = (r * 160.0) + (win * 70.0) + trade_bonus - (dd * 80.0) - (vol * 30.0)
        return float(score)

    def clamp_model(md: dict) -> dict:
        md = dict(md)
        md["alpha_t1"] = float(max(0.0, min(1.0, md.get("alpha_t1", 0.6))))
        md["l10_max_sell_wall_surge"] = float(max(0.01, min(0.8, md.get("l10_max_sell_wall_surge", 0.15))))
        md["l10_min_order_imbalance"] = float(max(-1.0, min(1.0, md.get("l10_min_order_imbalance", -0.25))))
        md["l1_min_trend_slope"] = float(max(-0.01, min(0.01, md.get("l1_min_trend_slope", 0.0))))
        md["l1_min_price_position"] = float(max(0.0, min(1.0, md.get("l1_min_price_position", 0.4))))
        md["l2_weights_t1"] = dict(md.get("l2_weights_t1") or {})
        md["l2_weights_t2"] = dict(md.get("l2_weights_t2") or {})
        md["l10_weights"] = dict(md.get("l10_weights") or {})
        md["l1_weights"] = dict(md.get("l1_weights") or {})
        return md

    def propose(md: dict, rng: random.Random, step: float) -> dict:
        """生成一个候选：微调权重、阈值、alpha"""
        md = clamp_model(md)
        out = json.loads(json.dumps(md))  # 深拷贝（纯json）
        # alpha
        out["alpha_t1"] = float(out["alpha_t1"]) + rng.uniform(-0.15, 0.15) * step
        # l2 weights perturb (T1/T2分别扰动)
        for k in out["l2_weights_t1"].keys():
            out["l2_weights_t1"][k] = float(out["l2_weights_t1"][k]) + rng.uniform(-10.0, 10.0) * step
        for k in out["l2_weights_t2"].keys():
            out["l2_weights_t2"][k] = float(out["l2_weights_t2"][k]) + rng.uniform(-10.0, 10.0) * step
        # 过滤阈值
        out["l10_max_sell_wall_surge"] = float(out["l10_max_sell_wall_surge"]) + rng.uniform(-0.05, 0.05) * step
        out["l10_min_order_imbalance"] = float(out["l10_min_order_imbalance"]) + rng.uniform(-0.15, 0.15) * step
        out["l1_min_trend_slope"] = float(out["l1_min_trend_slope"]) + rng.uniform(-0.002, 0.002) * step
        out["l1_min_price_position"] = float(out["l1_min_price_position"]) + rng.uniform(-0.15, 0.15) * step
        # soft weights（允许学习）
        out["l10_weights"]["imb"] = float(out["l10_weights"].get("imb", 0.0)) + rng.uniform(-20.0, 20.0) * step
        out["l10_weights"]["surge"] = float(out["l10_weights"].get("surge", 0.0)) + rng.uniform(-20.0, 20.0) * step
        out["l1_weights"]["trend"] = float(out["l1_weights"].get("trend", 0.0)) + rng.uniform(-20.0, 20.0) * step
        out["l1_weights"]["pos"] = float(out["l1_weights"].get("pos", 0.0)) + rng.uniform(-20.0, 20.0) * step
        out["l1_weights"]["vol"] = float(out["l1_weights"].get("vol", 0.0)) + rng.uniform(-20.0, 20.0) * step
        return clamp_model(out)

    def _flatten_params(md: dict) -> list[tuple[str, str]]:
        """
        将可学习参数展开成键路径列表，用于SPSA同时扰动全部权重/阈值。
        返回形如 [("alpha_t1",""), ("l2_weights_t1","m"), ...]
        """
        keys: list[tuple[str, str]] = []
        keys.append(("alpha_t1", ""))
        for wname in ("l2_weights_t1", "l2_weights_t2"):
            for k in (md.get(wname) or {}).keys():
                keys.append((wname, k))
        for k in (md.get("l10_weights") or {}).keys():
            keys.append(("l10_weights", k))
        for k in (md.get("l1_weights") or {}).keys():
            keys.append(("l1_weights", k))
        for k in ["l10_max_sell_wall_surge", "l10_min_order_imbalance", "l1_min_trend_slope", "l1_min_price_position"]:
            keys.append((k, ""))
        return keys

    def _get(md: dict, path: tuple[str, str]) -> float:
        a, b = path
        if b:
            return float((md.get(a) or {}).get(b) or 0.0)
        return float(md.get(a) or 0.0)

    def _set(md: dict, path: tuple[str, str], v: float) -> None:
        a, b = path
        if b:
            md.setdefault(a, {})
            md[a][b] = float(v)
        else:
            md[a] = float(v)

    def spsa_optimize_model(
        base_model: dict,
        *,
        iters: int,
        rng: random.Random,
        used_buy: float,
        used_sell: float,
        prepared: dict,
    ) -> dict:
        """
        SPSA：每次两点评估，更新所有权重与阈值。
        只返回最佳模型，不直接修改base_model。
        """
        md = clamp_model(base_model)
        paths = _flatten_params(md)
        best = {"model": md, "objective": float("-inf"), "metrics": None}
        no_improve = 0

        # baseline
        base_metrics = run_daily_rotation_backtest_t1t2_one_day(
            db_config=db,
            date=d,
            buy_threshold=used_buy,
            sell_threshold=used_sell,
            fee_rate=args.fee,
            big_amount_threshold=args.big_amount,
            min_ticks_per_symbol=args.min_ticks,
            min_span_seconds=args.min_span_seconds,
            max_ticks_per_symbol=args.max_ticks_per_symbol,
            heartbeat_seconds=0.0,
            strategy_params=md,
            return_trades=False,
            prepared_data=prepared,
        )
        base_obj = objective(base_metrics)
        best = {"model": md, "objective": base_obj, "metrics": base_metrics}

        for k in range(max(1, int(iters))):
            # decayed step sizes
            ak = float(args.spsa_a) / ((k + 1) ** 0.602)
            ck = float(args.spsa_c) / ((k + 1) ** 0.101)

            delta = {p: (1.0 if rng.random() < 0.5 else -1.0) for p in paths}

            mp = json.loads(json.dumps(md))
            mm = json.loads(json.dumps(md))
            for p in paths:
                v = _get(md, p)
                _set(mp, p, v + ck * delta[p])
                _set(mm, p, v - ck * delta[p])
            mp = clamp_model(mp)
            mm = clamp_model(mm)

            met_p = run_daily_rotation_backtest_t1t2_one_day(
                db_config=db,
                date=d,
                buy_threshold=used_buy,
                sell_threshold=used_sell,
                fee_rate=args.fee,
                big_amount_threshold=args.big_amount,
                min_ticks_per_symbol=args.min_ticks,
                min_span_seconds=args.min_span_seconds,
                max_ticks_per_symbol=args.max_ticks_per_symbol,
                heartbeat_seconds=0.0,
                strategy_params=mp,
                return_trades=False,
                prepared_data=prepared,
            )
            met_m = run_daily_rotation_backtest_t1t2_one_day(
                db_config=db,
                date=d,
                buy_threshold=used_buy,
                sell_threshold=used_sell,
                fee_rate=args.fee,
                big_amount_threshold=args.big_amount,
                min_ticks_per_symbol=args.min_ticks,
                min_span_seconds=args.min_span_seconds,
                max_ticks_per_symbol=args.max_ticks_per_symbol,
                heartbeat_seconds=0.0,
                strategy_params=mm,
                return_trades=False,
                prepared_data=prepared,
            )
            obj_p = objective(met_p)
            obj_m = objective(met_m)

            # gradient estimate & update
            for p in paths:
                g = (obj_p - obj_m) / (2.0 * ck * delta[p])
                v = _get(md, p)
                _set(md, p, v + ak * g)
            md = clamp_model(md)

            # evaluate updated
            met_u = run_daily_rotation_backtest_t1t2_one_day(
                db_config=db,
                date=d,
                buy_threshold=used_buy,
                sell_threshold=used_sell,
                fee_rate=args.fee,
                big_amount_threshold=args.big_amount,
                min_ticks_per_symbol=args.min_ticks,
                min_span_seconds=args.min_span_seconds,
                max_ticks_per_symbol=args.max_ticks_per_symbol,
                heartbeat_seconds=0.0,
                strategy_params=md,
                return_trades=False,
                prepared_data=prepared,
            )
            obj_u = objective(met_u)
            if obj_u > best["objective"]:
                best = {"model": md, "objective": obj_u, "metrics": met_u}
                no_improve = 0
            else:
                no_improve += 1
                if args.spsa_patience and no_improve >= int(args.spsa_patience):
                    break

        return best

    def blend(a: dict, b: dict, lr: float) -> dict:
        """a向b靠拢（lr），用于eta递减更新"""
        a = clamp_model(a)
        b = clamp_model(b)
        out = json.loads(json.dumps(a))
        out["alpha_t1"] = (1 - lr) * float(a["alpha_t1"]) + lr * float(b["alpha_t1"])
        for k in out["l2_weights_t1"].keys():
            out["l2_weights_t1"][k] = (1 - lr) * float(a["l2_weights_t1"][k]) + lr * float(b["l2_weights_t1"].get(k, a["l2_weights_t1"][k]))
        for k in out["l2_weights_t2"].keys():
            out["l2_weights_t2"][k] = (1 - lr) * float(a["l2_weights_t2"][k]) + lr * float(b["l2_weights_t2"].get(k, a["l2_weights_t2"][k]))
        for k in out["l10_weights"].keys():
            out["l10_weights"][k] = (1 - lr) * float(a["l10_weights"][k]) + lr * float(b["l10_weights"].get(k, a["l10_weights"][k]))
        for k in out["l1_weights"].keys():
            out["l1_weights"][k] = (1 - lr) * float(a["l1_weights"][k]) + lr * float(b["l1_weights"].get(k, a["l1_weights"][k]))
        for k in ["l10_max_sell_wall_surge", "l10_min_order_imbalance", "l1_min_trend_slope", "l1_min_price_position"]:
            out[k] = (1 - lr) * float(a[k]) + lr * float(b.get(k, a[k]))
        return clamp_model(out)

    for i, d in enumerate(dates):
        if (not args.recompute_all) and d in done:
            # 已有记录时，使用库中参数作为当前参数继续（简单策略：不读取，沿用当前buy/sell）
            continue

        # 0) 预加载当日数据（一次读库，多次trial复用）
        prepared = prepare_rotation_day_data(
            db_config=db,
            date=d,
            symbol=None,
            min_ticks_per_symbol=args.min_ticks,
            min_span_seconds=args.min_span_seconds,
            max_ticks_per_symbol=args.max_ticks_per_symbol,
        )

        # 本日实际用于交易的阈值（更新前）
        used_buy = float(buy)
        used_sell = float(sell)

        # 1) 用昨日参数“交易”今日（回测）
        trade_metrics = run_daily_rotation_backtest_t1t2_one_day(
            db_config=db,
            date=d,
            buy_threshold=used_buy,
            sell_threshold=used_sell,
            fee_rate=args.fee,
            big_amount_threshold=args.big_amount,
            min_ticks_per_symbol=args.min_ticks,
            min_span_seconds=args.min_span_seconds,
            max_ticks_per_symbol=args.max_ticks_per_symbol,
            heartbeat_seconds=args.heartbeat,
            strategy_params=model,
            return_trades=bool(args.record_trades or args.enable_reverse_learning),
            prepared_data=prepared,
        )

        # 2) 今日局部网格找最优（收盘后学习）- 阈值网格（可选）
        best = None
        if args.grid_n and args.grid_n > 0:
            # 以当前buy/sell为中心构造小网格
            # grid_n=2 -> 2x2=4次；grid_n=3 -> 3x3=9次
            if args.grid_n == 1:
                buy_grid = [buy]
                sell_grid = [sell]
            else:
                # 生成对称偏移：例如n=2 -> [-5, +5]；n=3 -> [-5, 0, +5]
                step_b = 5.0
                step_s = 1.0
                mid = (args.grid_n - 1) / 2.0
                buy_grid = [max(5.0, buy + (k - mid) * step_b) for k in range(args.grid_n)]
                sell_grid = [max(1.0, sell + (k - mid) * step_s) for k in range(args.grid_n)]

            for b in buy_grid:
                for s in sell_grid:
                    if s >= b:
                        continue
                    m = run_daily_rotation_backtest_t1t2_one_day(
                        db_config=db,
                        date=d,
                        buy_threshold=b,
                        sell_threshold=s,
                        fee_rate=args.fee,
                        big_amount_threshold=args.big_amount,
                        min_ticks_per_symbol=args.min_ticks,
                        min_span_seconds=args.min_span_seconds,
                        max_ticks_per_symbol=args.max_ticks_per_symbol,
                        heartbeat_seconds=args.heartbeat,
                        strategy_params=model,
                        prepared_data=prepared,
                    )
                    if best is None or m.get("day_return", 0) > best["metrics"].get("day_return", 0):
                        best = {"buy": float(b), "sell": float(s), "metrics": m}

        # 2.1) 每日局部搜索：学习模型权重/过滤阈值/alpha（可选）
        best_model = None
        best_obj = None
        base_obj = objective(trade_metrics)
        if args.search_method == "random" and args.search_trials and args.search_trials > 0:
            seed = args.search_seed if args.search_seed else abs(hash(d)) % (2**31 - 1)
            rng = random.Random(seed)
            step = 1.0
            for _ in range(int(args.search_trials)):
                cand_model = propose(model, rng, step=step)
                cand_metrics = run_daily_rotation_backtest_t1t2_one_day(
                    db_config=db,
                    date=d,
                    buy_threshold=used_buy,
                    sell_threshold=used_sell,
                    fee_rate=args.fee,
                    big_amount_threshold=args.big_amount,
                    min_ticks_per_symbol=args.min_ticks,
                    min_span_seconds=args.min_span_seconds,
                    max_ticks_per_symbol=args.max_ticks_per_symbol,
                    heartbeat_seconds=0.0,
                    strategy_params=cand_model,
                    return_trades=False,
                    prepared_data=prepared,
                )
                cand_obj = objective(cand_metrics)
                if best_obj is None or cand_obj > best_obj:
                    best_obj = cand_obj
                    best_model = {"model": cand_model, "metrics": cand_metrics, "objective": cand_obj}
        elif args.search_method == "spsa" and args.spsa_iters and int(args.spsa_iters) > 0:
            seed = args.search_seed if args.search_seed else abs(hash(d)) % (2**31 - 1)
            rng = random.Random(seed)
            bm = spsa_optimize_model(
                model,
                iters=int(args.spsa_iters),
                rng=rng,
                used_buy=used_buy,
                used_sell=used_sell,
                prepared=prepared,
            )
            best_model = bm
            best_obj = bm.get("objective")

        # 3) 递减学习率更新明日参数
        if best:
            buy = (1 - eta) * buy + eta * best["buy"]
            sell = (1 - eta) * sell + eta * best["sell"]
        else:
            # 无网格：用极轻量的“方向性”更新，先确保每日可迭代可落库
            dr = float(trade_metrics.get("day_return", 0.0) or 0.0)
            if dr < 0:
                # 亏损：更保守（提高买阈、提高卖阈）
                buy = buy + eta * 1.0
                sell = sell + eta * 0.5
            elif dr > 0:
                # 盈利：略放宽（降低买阈、降低卖阈）
                buy = max(5.0, buy - eta * 0.5)
                sell = max(1.0, sell - eta * 0.25)

        # 约束
        sell = min(sell, buy - 1.0)
        buy = float(round(buy, 2))
        sell = float(round(sell, 2))

        # 3.1) 更新模型参数：向当日最优模型靠拢（eta递减）
        if best_model and best_obj is not None and best_obj > base_obj:
            model = blend(model, best_model["model"], lr=eta)

        # 4) 逆向学习：只记录，不用于参数更新（用户要求）
        reverse = None
        if args.enable_reverse_learning:
            reverse = {
                "label": {
                    "type": "max_future_return_near_buy",
                    "window_seconds": int(args.reverse_window),
                    "horizon_seconds": int(args.reverse_horizon),
                },
                "samples": [],
                "summary": {},
                "note": "no_buy_trades_or_no_symbol",
            }
            try:
                trades = trade_metrics.get("trades") or []
                buy_trades = [t for t in trades if t.get("type") == "BUY"]
                buy_times = []
                sym = None
                for t in buy_trades:
                    sym = t.get("symbol") or sym
                if buy_trades and sym:
                    from src.module6_trading.backend.optimized_state_machine import DataLoader
                    loader = DataLoader(db)
                    l2 = loader.load_l2_series(sym, d)
                    l10 = loader.load_l10_series(sym, d)
                    l1 = loader.load_l1_series(sym, d)
                    import pandas as pd
                    for t in buy_trades:
                        bt = pd.to_datetime(t.get("time"))
                        if pd.notna(bt):
                            buy_times.append(bt.to_pydatetime())
                    reverse = reverse_learn_for_day(
                        symbol_l2=l2,
                        symbol_l10=l10,
                        symbol_l1=l1,
                        buy_times=buy_times,
                        horizon_seconds=int(args.reverse_horizon),
                        window_seconds=int(args.reverse_window),
                        big_amount_threshold=float(args.big_amount),
                    )
            except Exception:
                reverse = {"error": "reverse_learning_failed"}

        record = {
            "trade_params": {
                "buy_threshold": float(round(used_buy, 2)),
                "sell_threshold": float(round(used_sell, 2)),
                "fee_rate": args.fee,
                "big_amount_threshold": args.big_amount,
            },
            "model_params": model,
            "next_params": {
                "buy_threshold": buy,
                "sell_threshold": sell,
            },
            "eta": eta,
        }
        metrics = {
            "trade": trade_metrics,
            "best_in_day": best,
            "objective": base_obj,
            "best_model_in_day": best_model,
            **({"reverse_learning": reverse} if reverse is not None else {}),
        }

        save_row(conn, d, record, metrics)
        out = {"saved": d, "trade": trade_metrics, "best": best, "next": {"buy": buy, "sell": sell}, "eta": eta}
        line = json.dumps(out, ensure_ascii=False)
        print(line)
        if log_fp:
            log_fp.write(line + "\n")
            log_fp.flush()
        eta *= float(args.eta_decay)

    if log_fp:
        log_fp.close()
    conn.close()


if __name__ == "__main__":
    main()



