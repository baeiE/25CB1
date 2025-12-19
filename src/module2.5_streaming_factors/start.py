#!/usr/bin/env python
# coding: utf-8
"""
启动脚本 - 确保UTF-8环境
"""
import sys
import os

# 强制UTF-8模式
os.environ['PYTHONUTF8'] = '1'
os.environ['PYTHONIOENCODING'] = 'utf-8'

# 确保正确的工作目录
script_dir = os.path.dirname(os.path.abspath(__file__))
os.chdir(script_dir)

# 重新导入并运行app
if __name__ == '__main__':
    # 动态导入app模块
    import importlib.util
    spec = importlib.util.spec_from_file_location("app", os.path.join(script_dir, "app.py"))
    app_module = importlib.util.module_from_spec(spec)
    sys.modules["app"] = app_module
    spec.loader.exec_module(app_module)

