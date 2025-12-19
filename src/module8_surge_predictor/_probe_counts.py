#!/usr/bin/env python
# coding: utf-8
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from backend.db_manager import DatabaseManager

def main():
    db = DatabaseManager()
    conn = db.get_connection()
    if not conn:
        print("DB=FAIL")
        return 1
    cur = conn.cursor()
    cur.execute("SELECT COUNT(DISTINCT level2_symbol) FROM market_data WHERE level1_date >= CURRENT_DATE - 7")
    print("SYMBOLS", cur.fetchone()[0])
    cur.execute("SELECT COUNT(*) FROM factor_values WHERE timestamp >= NOW() - INTERVAL '7 days'")
    print("FACTORS", cur.fetchone()[0])
    cur.execute("SELECT COUNT(*) FROM market_data WHERE level3_type='L1' AND push_time >= NOW() - INTERVAL '7 days'")
    print("L1", cur.fetchone()[0])
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
