# coding: utf-8
import psycopg2
import pandas as pd
from datetime import datetime, timedelta

conn = psycopg2.connect(host='localhost',database='trading_db',user='postgres',password='postgres')
conn.autocommit = True

# 1. Test surge_predictions query
print("=== 1. surge_predictions 查询 ===")
minutes = 10
time_threshold = datetime.now() - timedelta(minutes=minutes)
query = """
    SELECT COUNT(*) FROM surge_predictions WHERE timestamp >= %s
"""
df = pd.read_sql(query, conn, params=(time_threshold,))
print(f"最近{minutes}分钟预测数: {df.iloc[0,0]}")

# 2. Test all surge_predictions
print("\n=== 2. 全部 surge_predictions ===")
df2 = pd.read_sql("SELECT COUNT(*) FROM surge_predictions", conn)
print(f"总记录数: {df2.iloc[0,0]}")

# 3. Test factor_values fallback
print("\n=== 3. factor_values 回退查询 ===")
fallback_query = """
    SELECT symbol, 
           MAX(timestamp) as timestamp,
           MAX(CASE WHEN factor_name = 'InstantReturn' THEN factor_value END) as instant_return,
           MAX(CASE WHEN factor_name = 'BigOrderInflow' THEN factor_value END) as big_order_inflow,
           MAX(CASE WHEN factor_name = 'VolumeImpulse' THEN factor_value END) as volume_impulse
    FROM factor_values
    WHERE timestamp > NOW() - INTERVAL '10 minutes'
    GROUP BY symbol
    HAVING COUNT(*) > 0
    ORDER BY MAX(timestamp) DESC
    LIMIT 10
"""
df3 = pd.read_sql(fallback_query, conn)
print(f"回退查询返回: {len(df3)} 行")
if not df3.empty:
    for _, row in df3.iterrows():
        instant_return = float(row['instant_return']) if pd.notna(row['instant_return']) else 0
        big_order = float(row['big_order_inflow']) if pd.notna(row['big_order_inflow']) else 0
        volume_impulse = float(row['volume_impulse']) if pd.notna(row['volume_impulse']) else 0
        basic_score = 50 + instant_return * 10 + big_order * 10 + volume_impulse * 5
        basic_score = max(0, min(100, basic_score))
        signal_type = 'BUY' if basic_score >= 55 else 'HOLD'
        print(f"  {row['symbol']}: score={basic_score:.1f}, signal={signal_type}")

conn.close()
print("\n[完成]")

