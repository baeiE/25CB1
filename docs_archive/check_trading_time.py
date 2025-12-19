from datetime import datetime
import pytz

now = datetime.now(pytz.timezone('Asia/Shanghai'))
print(f'当前北京时间: {now.strftime("%Y-%m-%d %H:%M:%S")}')
print(f'星期: {now.weekday()} (0=周一, 6=周日)')
print(f'小时: {now.hour}')

# 检查是否在交易时间
is_trading_day = now.weekday() < 5  # 周一到周五
is_morning = (now.hour == 9 and now.minute >= 30) or (now.hour >= 10 and now.hour < 11) or (now.hour == 11 and now.minute < 30)
is_afternoon = now.hour == 13 or (now.hour == 14 and now.minute < 57)
is_trading_time = is_trading_day and (is_morning or is_afternoon)

print(f'是否交易日: {is_trading_day}')
print(f'是否上午交易时间: {is_morning}')
print(f'是否下午交易时间: {is_afternoon}')
print(f'是否在交易时间: {is_trading_time}')

