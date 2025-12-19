# coding: utf-8
"""
Module 2启动脚本
"""
import sys
import os
import signal
import logging

# 添加项目根目录到路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import app, initialize_components

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 全局标志
shutdown_flag = False

def signal_handler(signum, frame):
    """处理关闭信号"""
    global shutdown_flag
    logger.info(f"Received signal {signum}, shutting down gracefully...")
    shutdown_flag = True
    sys.exit(0)

if __name__ == '__main__':
    print("=" * 60)
    print("Module 2: jvQuant Real-time Data Collector")
    print("=" * 60)
    print("[INFO] Initializing components...")
    
    try:
        # 初始化组件
        if not initialize_components():
            print("[ERROR] Component initialization failed!")
            print("[ERROR] Please check the configuration and try again.")
            sys.exit(1)
        
        print("[INFO] All components initialized successfully")
        print("[INFO] Starting Flask application...")
        print("[INFO] Access URL: http://127.0.0.1:8002")
        print("[INFO] Press Ctrl+C to stop")
        print("=" * 60 + "\n")
        
        # 启动Flask应用（生产模式，更稳定）
        app.run(
            host='0.0.0.0', 
            port=8002, 
            debug=False,  # 关闭debug模式提高稳定性
            use_reloader=False,  # 禁用自动重载
            threaded=True  # 启用多线程支持
        )
        
    except KeyboardInterrupt:
        logger.info("\nKeyboard interrupt received, shutting down...")
        sys.exit(0)
    except Exception as e:
        logger.error(f"Application error: {e}")
        import traceback
        logger.error(traceback.format_exc())
        sys.exit(1)

