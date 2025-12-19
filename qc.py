import psycopg2
c=psycopg2.connect(host='localhost',database='trading_db',user='postgres',password='postgres')
c.autocommit=True
cur=c.cursor()
cur.execute("SELECT COUNT(*) FROM factor_values WHERE timestamp > NOW() - INTERVAL '5 minutes'")
print(f'Recent factors: {cur.fetchone()[0]}')
cur.execute("SELECT COUNT(*) FROM surge_predictions WHERE timestamp > NOW() - INTERVAL '1 hour'")
print(f'Recent predictions: {cur.fetchone()[0]}')
cur.execute("SELECT COUNT(*) FROM pg_stat_activity WHERE datname='trading_db' AND state='idle in transaction'")
print(f'Idle transactions: {cur.fetchone()[0]}')
c.close()

