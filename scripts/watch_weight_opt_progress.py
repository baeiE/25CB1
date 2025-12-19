#!/usr/bin/env python
# coding: utf-8
"""
轻量进度监控：定时从jsonl日志读取最后一行的 saved 日期，并写入TSV。
避免PowerShell转义问题。
"""

from __future__ import annotations

import argparse
import os
import re
import time
from datetime import datetime
from pathlib import Path


SAVED_RE = re.compile(r'"saved"\s*:\s*"([0-9]{4}-[0-9]{2}-[0-9]{2})"')


def tail_last_line(path: Path, max_bytes: int = 1024 * 256) -> str:
    if not path.exists():
        return ""
    size = path.stat().st_size
    if size <= 0:
        return ""
    read_size = min(size, max_bytes)
    with path.open("rb") as f:
        f.seek(-read_size, os.SEEK_END)
        chunk = f.read(read_size)
    # 找最后一个换行
    idx = chunk.rfind(b"\n")
    if idx == -1:
        line = chunk
    else:
        line = chunk[idx + 1 :]
    try:
        return line.decode("utf-8", errors="replace").strip()
    except Exception:
        return ""

def find_last_saved_in_tail(path: Path, max_bytes: int = 1024 * 1024) -> str:
    """从文件尾部块中找最后一个saved日期（避免最后一行为空导致读不到）"""
    if not path.exists():
        return ""
    size = path.stat().st_size
    if size <= 0:
        return ""
    read_size = min(size, max_bytes)
    with path.open("rb") as f:
        f.seek(-read_size, os.SEEK_END)
        chunk = f.read(read_size)
    text = chunk.decode("utf-8", errors="replace")
    matches = list(SAVED_RE.finditer(text))
    return matches[-1].group(1) if matches else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--interval", type=int, default=120)
    args = ap.parse_args()

    log_path = Path(args.log)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if not out_path.exists():
        out_path.write_text("timestamp\tlast_saved\tlog_bytes\tlog_mtime\n", encoding="utf-8")

    while True:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        last_saved = ""
        log_bytes = ""
        log_mtime = ""

        if log_path.exists():
            st = log_path.stat()
            log_bytes = str(st.st_size)
            log_mtime = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            last_saved = find_last_saved_in_tail(log_path)

        with out_path.open("a", encoding="utf-8") as f:
            f.write(f"{ts}\t{last_saved}\t{log_bytes}\t{log_mtime}\n")
            f.flush()

        time.sleep(max(5, int(args.interval)))


if __name__ == "__main__":
    main()


