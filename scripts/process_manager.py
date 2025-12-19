#!/usr/bin/env python
# coding: utf-8
"""
进程管理工具
用于启动、停止、检查Python模块进程
"""
import subprocess
import os
import sys
import time
import psutil
from pathlib import Path

PID_FILE = Path(__file__).parent.parent / 'logs' / 'pids.txt'


def ensure_logs_dir():
    """确保logs目录存在"""
    logs_dir = Path(__file__).parent.parent / 'logs'
    logs_dir.mkdir(exist_ok=True)
    return logs_dir


def start_module(module_name, module_path, port, log_file=None):
    """
    启动模块
    
    Args:
        module_name: 模块名称（如'Module1'）
        module_path: 模块路径（相对于项目根目录）
        port: 端口号
        log_file: 日志文件路径（可选）
    
    Returns:
        int: 进程ID，失败返回None
    """
    try:
        # 确保logs目录存在
        logs_dir = ensure_logs_dir()
        
        # 设置日志文件
        if not log_file:
            log_file = logs_dir / f'{module_name.lower()}.log'
        
        # 项目根目录
        root_dir = Path(__file__).parent.parent
        work_dir = root_dir / module_path
        
        if not work_dir.exists():
            print(f"错误: 模块目录不存在: {work_dir}")
            return None
        
        # 打开日志文件
        log_handle = open(log_file, 'a', encoding='utf-8')
        
        # Windows下隐藏窗口启动
        creationflags = 0
        if sys.platform == 'win32':
            creationflags = subprocess.CREATE_NO_WINDOW
        
        # 启动进程
        proc = subprocess.Popen(
            [sys.executable, 'app.py'],
            cwd=str(work_dir),
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            creationflags=creationflags
        )
        
        # 等待一下确保进程启动
        time.sleep(0.5)
        
        # 检查进程是否还在运行
        if proc.poll() is not None:
            print(f"错误: {module_name} 启动后立即退出")
            return None
            
        # 等待端口启动 (最多30秒)
        start_time = time.time()
        last_print_time = start_time
        while time.time() - start_time < 30:
            if check_port(port):
                print(f"✓ {module_name} 已启动 (PID: {proc.pid}, 端口: {port})")
                return proc.pid
            
            # 每5秒打印一次等待提示
            if time.time() - last_print_time > 5:
                print(f"  ... 等待 {module_name} 启动 (已等待 {int(time.time() - start_time)} 秒)...")
                last_print_time = time.time()
                
            time.sleep(0.5)
            
        # 如果超时未启动端口，认为启动失败
        print(f"错误: {module_name} 启动超时 (30秒内未监听端口 {port})")
        try:
            proc.terminate()
            proc.wait(timeout=1)
        except:
            proc.kill()
        return None
        
    except Exception as e:
        print(f"错误: 启动 {module_name} 失败: {e}")
        return None


def save_pid(module_name, pid):
    """
    保存进程ID到文件
    
    Args:
        module_name: 模块名称
        pid: 进程ID
    """
    try:
        ensure_logs_dir()
        
        with open(PID_FILE, 'a', encoding='utf-8') as f:
            f.write(f"{module_name}|{pid}\n")
        
        return True
    except Exception as e:
        print(f"错误: 保存PID失败: {e}")
        return False


def load_pids():
    """
    加载所有进程ID
    
    Returns:
        dict: {module_name: pid}
    """
    pids = {}
    
    if not PID_FILE.exists():
        return pids
    
    try:
        with open(PID_FILE, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                
                parts = line.split('|')
                if len(parts) == 2:
                    module_name = parts[0]
                    pid = int(parts[1])
                    pids[module_name] = pid
        
        return pids
    except Exception as e:
        print(f"错误: 读取PID文件失败: {e}")
        return {}


def stop_process(pid):
    """
    停止进程
    
    Args:
        pid: 进程ID
    
    Returns:
        bool: 是否成功
    """
    try:
        # 检查进程是否存在
        if not psutil.pid_exists(pid):
            return False
        
        # 获取进程对象
        proc = psutil.Process(pid)
        
        # 终止进程
        proc.terminate()
        
        # 等待进程结束（最多5秒）
        try:
            proc.wait(timeout=5)
        except psutil.TimeoutExpired:
            # 强制杀死
            proc.kill()
        
        return True
        
    except psutil.NoSuchProcess:
        return False
    except Exception as e:
        print(f"错误: 停止进程 {pid} 失败: {e}")
        return False


def stop_all_modules():
    """
    停止所有模块
    
    Returns:
        dict: {module_name: success}
    """
    pids = load_pids()
    results = {}
    
    for module_name, pid in pids.items():
        success = stop_process(pid)
        results[module_name] = success
        
        if success:
            print(f"✓ {module_name} 已停止 (PID: {pid})")
        else:
            print(f"✗ {module_name} 停止失败或已退出 (PID: {pid})")
    
    return results


def clear_pid_file():
    """清除PID文件"""
    try:
        if PID_FILE.exists():
            PID_FILE.unlink()
        return True
    except Exception as e:
        print(f"错误: 清除PID文件失败: {e}")
        return False


def check_port(port):
    """
    检查端口是否在监听
    
    Args:
        port: 端口号
    
    Returns:
        bool: 是否在监听
    """
    try:
        for conn in psutil.net_connections():
            if conn.laddr.port == port and conn.status == 'LISTEN':
                return True
        return False
    except:
        return False


def check_process_status(pid):
    """
    检查进程状态
    
    Args:
        pid: 进程ID
    
    Returns:
        str: 'running', 'not_found', 'zombie'
    """
    try:
        if not psutil.pid_exists(pid):
            return 'not_found'
        
        proc = psutil.Process(pid)
        if proc.status() == psutil.STATUS_ZOMBIE:
            return 'zombie'
        
        return 'running'
    except:
        return 'not_found'


if __name__ == '__main__':
    # 命令行接口
    if len(sys.argv) < 2:
        print("用法:")
        print("  python process_manager.py start <模块名> <路径> <端口>")
        print("  python process_manager.py stop_all")
        print("  python process_manager.py status")
        sys.exit(1)
    
    command = sys.argv[1]
    
    if command == 'start' and len(sys.argv) == 5:
        module_name = sys.argv[2]
        module_path = sys.argv[3]
        port = int(sys.argv[4])
        
        pid = start_module(module_name, module_path, port)
        if pid:
            save_pid(module_name, pid)
            sys.exit(0)
        else:
            sys.exit(1)
    
    elif command == 'stop_all':
        results = stop_all_modules()
        clear_pid_file()
        sys.exit(0 if all(results.values()) else 1)
    
    elif command == 'status':
        pids = load_pids()
        for module_name, pid in pids.items():
            status = check_process_status(pid)
            print(f"{module_name}: PID={pid}, Status={status}")
        sys.exit(0)
    
    else:
        print("未知命令")
        sys.exit(1)

