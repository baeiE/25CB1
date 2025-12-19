#!/usr/bin/env python
# coding: utf-8
"""
调度脚本：串联 Module3 因子计算与 Module8 实时预测/打分

功能一览：
1. 定期获取最近活跃标的列表（默认最近 3 天）
2. 触发 Module3 的实时因子计算接口，补齐最新 5 分钟数据
3. 确保 Module8 的实时预测流和得分引擎保持运行
4. 将状态输出到日志，便于后台运行或 Windows 计划任务调用

运行示例：
    python scripts/run_realtime_pipeline.py

建议搭配 Windows 任务计划程序，每分钟或自定义间隔常驻执行。
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from datetime import datetime
from typing import List, Optional

import requests

LOGGER = logging.getLogger("realtime_pipeline")

DEFAULT_MODULE3_URL = os.getenv("MODULE3_URL", "http://127.0.0.1:8003")
DEFAULT_MODULE8_URL = os.getenv("MODULE8_URL", "http://127.0.0.1:8008")


def _http_get(url: str, **kwargs):
    kwargs.setdefault("timeout", 5)
    return requests.get(url, **kwargs)


def _http_post(url: str, **kwargs):
    kwargs.setdefault("timeout", 10)
    return requests.post(url, **kwargs)


def fetch_active_symbols(
    base_url: str,
    lookback_days: int,
    limit: Optional[int] = None,
) -> List[str]:
    """调用 Module3 的 /api/symbols，获取最近活跃标的"""
    try:
        resp = _http_get(
            f"{base_url.rstrip('/')}/api/symbols",
            params={"days": max(1, lookback_days)},
        )
        resp.raise_for_status()
        payload = resp.json()
        if not payload.get("success"):
            LOGGER.warning("获取标的失败: %s", payload.get("message"))
            return []
        symbols = payload.get("data", [])
        if limit:
            symbols = symbols[:limit]
        return symbols
    except Exception as exc:
        LOGGER.error("获取标的列表异常: %s", exc)
        return []


def trigger_module3_realtime(
    base_url: str,
    symbols: List[str],
    batch_size: int,
    per_symbol_delay: float,
) -> None:
    """逐个触发实时因子计算，覆盖最近 5 分钟窗口"""
    if not symbols:
        LOGGER.debug("无可用标的，跳过实时因子计算")
        return

    now_iso = datetime.utcnow().isoformat()
    for idx, symbol in enumerate(symbols[:batch_size]):
        payload = {"symbol": symbol, "end_time": now_iso}
        try:
            resp = _http_post(
                f"{base_url.rstrip('/')}/api/calculate/realtime",
                json=payload,
            )
            if resp.status_code != 200:
                LOGGER.warning(
                    "实时因子计算触发失败: %s status=%s body=%s",
                    symbol,
                    resp.status_code,
                    resp.text,
                )
            else:
                LOGGER.debug("实时因子触发成功: %s", symbol)
        except Exception as exc:
            LOGGER.error("实时因子计算异常 %s: %s", symbol, exc)
        time.sleep(max(0.0, per_symbol_delay))


def ensure_module8_realtime(base_url: str, symbols: List[str]) -> None:
    """确保 Module8 实时预测流处于运行状态"""
    try:
        resp = _http_get(f"{base_url.rstrip('/')}/api/realtime/status")
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("status") != "success":
            LOGGER.warning("查询 Module8 实时状态失败: %s", payload)
            return
        realtime = payload.get("realtime", {})
        if realtime.get("is_running"):
            LOGGER.debug("Module8 实时预测运行中")
            return

        LOGGER.info("Module8 实时预测未运行，尝试启动...")
        post_body = {}
        if symbols:
            post_body["symbols"] = symbols
        start_resp = _http_post(
            f"{base_url.rstrip('/')}/api/realtime/start",
            json=post_body,
        )
        if start_resp.status_code == 200:
            LOGGER.info("Module8 实时预测已启动")
        else:
            LOGGER.error(
                "启动 Module8 实时预测失败: status=%s body=%s",
                start_resp.status_code,
                start_resp.text,
            )
    except Exception as exc:
        LOGGER.error("检查/启动 Module8 实时预测异常: %s", exc)


def ensure_module8_scoring(base_url: str) -> None:
    """确保 Module8 得分引擎运行"""
    try:
        resp = _http_get(f"{base_url.rstrip('/')}/api/signals/scoring-status")
        resp.raise_for_status()
        payload = resp.json()
        status = payload.get("status")
        scoring = payload.get("scoring", {})
        is_running = scoring.get("is_running") or payload.get("scoring_active")
        if status == "success" and is_running:
            LOGGER.debug("Module8 得分引擎运行中")
            return

        LOGGER.info("Module8 得分引擎未运行，尝试启动...")
        start_resp = _http_post(
            f"{base_url.rstrip('/')}/api/signals/start-scoring",
            json={},
        )
        if start_resp.status_code == 200:
            LOGGER.info("Module8 得分引擎启动成功")
        else:
            LOGGER.error(
                "启动得分引擎失败: status=%s body=%s",
                start_resp.status_code,
                start_resp.text,
            )
    except Exception as exc:
        LOGGER.error("查询/启动 Module8 得分引擎异常: %s", exc)


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="调度 Module3/Module8 的实时因子与预测流水线",
    )
    parser.add_argument(
        "--module3-url",
        default=DEFAULT_MODULE3_URL,
        help="Module3 服务地址 (默认: %(default)s)",
    )
    parser.add_argument(
        "--module8-url",
        default=DEFAULT_MODULE8_URL,
        help="Module8 服务地址 (默认: %(default)s)",
    )
    parser.add_argument(
        "--interval-seconds",
        type=int,
        default=60,
        help="每轮调度间隔秒数 (默认: %(default)s)",
    )
    parser.add_argument(
        "--symbol-refresh-interval",
        type=int,
        default=300,
        help="刷新标的列表的间隔秒数 (默认: %(default)s)",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=3,
        help="标的活跃度回溯天数 (默认: %(default)s)",
    )
    parser.add_argument(
        "--symbol-limit",
        type=int,
        default=30,
        help="每轮最多处理的标的数量 (默认: %(default)s)",
    )
    parser.add_argument(
        "--symbols-per-cycle",
        type=int,
        default=15,
        help="单次实时计算触发的标的数上限 (默认: %(default)s)",
    )
    parser.add_argument(
        "--symbol-delay",
        type=float,
        default=0.2,
        help="触发单个标的实时计算后的延迟秒数 (默认: %(default)s)",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="日志等级 (默认: %(default)s)",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s - %(levelname)s - %(message)s",
    )

    LOGGER.info("实时调度脚本启动")
    LOGGER.info("Module3: %s | Module8: %s", args.module3_url, args.module8_url)

    active_symbols: List[str] = []
    last_symbol_refresh = 0.0

    try:
        while True:
            now = time.time()

            # 定期刷新标的列表
            if now - last_symbol_refresh >= max(30, args.symbol_refresh_interval):
                active_symbols = fetch_active_symbols(
                    args.module3_url,
                    lookback_days=args.lookback_days,
                    limit=args.symbol_limit,
                )
                last_symbol_refresh = now
                LOGGER.info("活跃标的数量: %s -> %s", args.symbol_limit, len(active_symbols))

            # 触发 Module3 实时因子计算
            trigger_module3_realtime(
                args.module3_url,
                active_symbols,
                batch_size=args.symbols_per_cycle,
                per_symbol_delay=args.symbol_delay,
            )

            # 确保 Module8 的实时预测和得分引擎运行
            ensure_module8_realtime(args.module8_url, active_symbols)
            ensure_module8_scoring(args.module8_url)

            LOGGER.debug("调度循环完成，休眠 %s 秒", args.interval_seconds)
            time.sleep(max(1, args.interval_seconds))

    except KeyboardInterrupt:
        LOGGER.info("收到中断信号，退出调度脚本")
        return 0
    except Exception as exc:
        LOGGER.exception("调度脚本异常退出: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())

