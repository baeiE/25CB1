#!/usr/bin/env python
# coding: utf-8
"""
Quick Data Check - Fast validation
"""
import sys
import io
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, str(Path(__file__).parent))

print("=" * 60)
print("Quick Data Check")
print("=" * 60)

try:
    from backend.db_manager import DatabaseManager
    
    db = DatabaseManager()
    conn = db.get_connection()
    
    if not conn:
        print("X Database connection failed")
        sys.exit(1)
    
    print("OK Database connected\n")
    
    cursor = conn.cursor()
    
    # Check symbols
    cursor.execute("""
        SELECT COUNT(DISTINCT level2_symbol)
        FROM market_data
        WHERE level1_date >= CURRENT_DATE - 7
    """)
    symbol_count = cursor.fetchone()[0]
    print(f"1. Symbols: {symbol_count}")
    
    # Check factors
    cursor.execute("""
        SELECT COUNT(*)
        FROM factor_values
        WHERE timestamp >= NOW() - INTERVAL '7 days'
    """)
    factor_count = cursor.fetchone()[0]
    print(f"2. Factor records: {factor_count}")
    
    # Check market data
    cursor.execute("""
        SELECT COUNT(*)
        FROM market_data
        WHERE level3_type = 'L1'
          AND push_time >= NOW() - INTERVAL '7 days'
    """)
    market_count = cursor.fetchone()[0]
    print(f"3. Market data (L1): {market_count}")
    
    db.close()
    
    print("\n" + "=" * 60)
    print("Result")
    print("=" * 60)
    
    if symbol_count == 0:
        print("WARNING: No symbols")
        print("\nAction: Start Module2 to collect data")
    elif factor_count == 0:
        print("WARNING: No factor data")
        print("\nAction: Calculate factors in Module3")
        print("  1. cd ../module3_factor")
        print("  2. python app.py")
        print("  3. Visit http://localhost:8003")
    elif factor_count < 100:
        print("WARNING: Limited factor data")
        print("\nAction: Use --force to train anyway")
        print("  python train.py --days 7 --force")
    else:
        print("OK Ready to train!")
        print("\nNext step:")
        print("  python train.py --days 7 --max-symbols 5 --force")
    
    print("=" * 60)

except Exception as e:
    print(f"\nERROR: {e}")
    sys.exit(1)

