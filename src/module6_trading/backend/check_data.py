#!/usr/bin/env python
# coding: utf-8
"""检查数据"""

import psycopg

conn = psycopg.connect('host=localhost port=5432 dbname=trading_db user=postgres password=postgres')

# Check data for recent dates
cur = conn.execute("""
    SELECT level1_date, COUNT(*), MIN(latest_price), MAX(latest_price)
    FROM market_data 
    WHERE level3_type = 'L1' AND level1_date >= '2025-12-09'
    GROUP BY level1_date
    ORDER BY level1_date
""")

print('Date | Count | MinPrice | MaxPrice')
for row in cur.fetchall():
    print(f'{row[0]} | {row[1]} | {row[2]:.2f} | {row[3]:.2f}')

# Check symbol data
print('\nSymbol sample for 2025-12-09 (price > 0):')
cur = conn.execute("""
    SELECT level2_symbol, COUNT(*), MIN(latest_price), MAX(latest_price)
    FROM market_data 
    WHERE level3_type = 'L1' AND level1_date = '2025-12-09' AND latest_price > 0
    GROUP BY level2_symbol
    LIMIT 5
""")
for row in cur.fetchall():
    print(f'{row[0]} | {row[1]} rows | {row[2]:.2f} - {row[3]:.2f}')

# Check price changes
print('\nPrice changes for first symbol on 2025-12-09:')
cur = conn.execute("""
    SELECT level2_symbol, push_time, latest_price
    FROM market_data 
    WHERE level3_type = 'L1' AND level1_date = '2025-12-09'
    ORDER BY level2_symbol, push_time
    LIMIT 20
""")
prev_price = None
for row in cur.fetchall():
    if prev_price:
        change = (row[2] - prev_price) / prev_price * 100
        print(f'{row[0]} | {row[1]} | {row[2]:.2f} | {change:+.2f}%')
    else:
        print(f'{row[0]} | {row[1]} | {row[2]:.2f}')
    prev_price = row[2]

conn.close()

