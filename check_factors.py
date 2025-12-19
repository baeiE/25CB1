import psycopg2
c=psycopg2.connect(host='localhost',database='trading_db',user='postgres',password='postgres')
c.autocommit=True
cur=c.cursor()

print('=== 最近5分钟的因子类型 ===')
cur.execute("""SELECT DISTINCT factor_name, COUNT(*) FROM factor_values 
               WHERE timestamp > NOW() - INTERVAL '5 minutes' 
               GROUP BY factor_name ORDER BY COUNT(*) DESC""")
for r in cur.fetchall():
    print(f'  {r[0]}: {r[1]} 条')

print('\n=== 检查关键因子 (InstantReturn, BigOrderInflow, VolumeImpulse) ===')
cur.execute("""SELECT factor_name, COUNT(*), AVG(factor_value), MAX(timestamp)
               FROM factor_values 
               WHERE timestamp > NOW() - INTERVAL '5 minutes'
                 AND factor_name IN ('InstantReturn', 'BigOrderInflow', 'VolumeImpulse')
               GROUP BY factor_name""")
rows = cur.fetchall()
if rows:
    for r in rows:
        print(f'  {r[0]}: {r[1]}条, 平均值={r[2]:.4f}, 最新={r[3]}')
else:
    print('  没有这些因子的数据！')

c.close()

