#!/usr/bin/env python
# coding: utf-8
"""
检查jvQuant账户状态
"""
import requests
import yaml

# 加载配置获取token
with open('src/module2_jvquant/configs/jvquant_config.yaml', 'r', encoding='utf-8') as f:
    config = yaml.safe_load(f)

app_token = config['jvquant']['app_token']
print(f"Token: {app_token}")
print("="*60)

# 检查账户信息
print("\n检查账户信息...")
try:
    # 尝试不同的API端点
    endpoints = [
        f"https://jvquant.com/query/account?token={app_token}",
        f"https://jvquant.com/api/account?token={app_token}",
        f"https://jvquant.com/query/quota?token={app_token}",
    ]
    
    for url in endpoints:
        print(f"\n尝试: {url}")
        try:
            resp = requests.get(url, timeout=10)
            print(f"  状态码: {resp.status_code}")
            if resp.status_code == 200:
                print(f"  响应: {resp.text[:500]}")
        except Exception as e:
            print(f"  失败: {e}")
            
except Exception as e:
    print(f"失败: {e}")

# 再次检查服务器API，看看完整响应
print("\n" + "="*60)
print("\n检查服务器API完整响应...")
try:
    params = {
        'market': 'ab',
        'type': 'websocket',
        'token': app_token
    }
    response = requests.get('https://jvquant.com/query/server', params=params, timeout=12)
    print(f"状态码: {response.status_code}")
    print(f"完整响应: {response.text}")
    print(f"响应头: {dict(response.headers)}")
except Exception as e:
    print(f"失败: {e}")

print("\n" + "="*60)

