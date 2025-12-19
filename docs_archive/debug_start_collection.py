# coding: utf-8
import sys, os
sys.path.insert(0, r'd:\25CB1\src\module2_jvquant')
os.chdir(r'd:\25CB1\src\module2_jvquant')

from backend.db_manager import DatabaseManager
from backend.subscription_manager import SubscriptionManager
from backend.data_parser import DataParser
from backend.sequence_manager import SequenceManager
from backend.batch_writer_fixed import FixedBatchWriter
from backend.trading_calendar import TradingCalendar
from backend.auto_scheduler import AutoScheduler
import yaml
import logging

# 设置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

logger = logging.getLogger(__name__)

def load_config():
    """加载配置"""
    config_path = 'configs/jvquant_config.yaml'
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    except Exception as e:
        logger.error(f"加载配置失败: {e}")
        return None

print("=" * 80)
print("Debugging start_collection API")
print("=" * 80)

# 模拟 Flask 全局变量
db_manager = None
subscription_manager = None
data_parser = None
seq_manager = None
batch_writer = None
trading_calendar = None
auto_scheduler = None

def initialize_components():
    """初始化所有组件"""
    global db_manager, subscription_manager, data_parser, seq_manager, batch_writer, trading_calendar, auto_scheduler

    try:
        # 1. 加载配置
        config = load_config()
        if not config:
            raise Exception("配置加载失败")

        # 2. 数据库管理器
        db_manager = DatabaseManager()
        logger.info("✓ 数据库管理器初始化完成")

        # 3. 序号管理器
        seq_manager = SequenceManager(db_manager)

        # 4. 批量写入器（修复版，支持L2快速通道）
        data_config = config['jvquant']['data_config']
        batch_writer = FixedBatchWriter(db_manager, data_config)
        batch_writer.start()

        # 5. 数据解析器
        data_parser = DataParser(db_manager, seq_manager)

        # 6. 订阅管理器（3独立通道，启动时才创建实例）
        logger.info("✓ 组件初始化准备完成（订阅管理器将在启动时创建）")

        # 7. 交易日历管理器
        tushare_token = config['jvquant'].get('tushare_token', '')
        trading_calendar = TradingCalendar(tushare_token)

        # 8. 自动调度器
        auto_scheduler = AutoScheduler(config, trading_calendar, lambda: None, lambda: None)

        logger.info("✓ 所有组件初始化完成")
        return True

    except Exception as e:
        logger.error(f"组件初始化失败: {e}")
        import traceback
        traceback.print_exc()
        return False

def start_collection_simulation():
    """模拟 start_collection 函数"""
    global subscription_manager, data_parser, batch_writer

    try:
        # 步骤1: 获取订阅标的
        logger.info("步骤1: 获取订阅标的...")
        config = load_config()
        subs, auto_added = db_manager.get_subscriptions(auto_add_if_empty=True, config=config)

        if not subs:
            logger.warning("无订阅标的，跳过启动")
            return {'status': 'error', 'message': '无法获取或自动添加标的，请检查配置'}, 500

        logger.info(f"✓ 准备订阅 {len(subs)} 个标的" + (" (自动添加)" if auto_added else ""))

        # 步骤2&3: 创建并启动订阅管理器（3独立通道）
        logger.info("步骤2: 创建3独立订阅通道...")
        try:
            subscription_manager = SubscriptionManager(config['jvquant'], data_parser, batch_writer)
            success = subscription_manager.start(subs)

            if not success:
                logger.error("✗ 订阅管理器启动失败")

                # 获取失败详细信息
                status = subscription_manager.get_status()
                channels_detail = []
                for level, ch_data in status.get('channels', {}).items():
                    channels_detail.append(f"{level}:连接={ch_data.get('connected')}")

                return {
                    'status': 'error',
                    'message': '订阅管理器启动失败',
                    'details': ', '.join(channels_detail) if channels_detail else '无详细信息'
                }, 500

            # 记录服务器状态（使用第一个通道的信息）
            channel_status = subscription_manager.get_status()
            if channel_status:
                # 正确的访问路径：channels -> L1 -> server
                channels = channel_status.get('channels', {})
                first_channel = channels.get('L1', {})

                server_ip = first_channel.get('server', '未知')
                logger.info(f"✓ 3独立订阅通道启动成功 (服务器: {server_ip})")

                return {
                    'status': 'success',
                    'message': '数据采集已启动（3独立通道）',
                    'subscriptions': len(subs),
                    'channels': 3
                }

        except Exception as e:
            logger.error(f"订阅管理器启动失败: {e}")
            import traceback
            traceback.print_exc()

            return {
                'status': 'error',
                'message': f'订阅管理器启动失败: {str(e)}'
            }, 500

    except Exception as e:
        logger.error(f"启动数据采集失败: {e}")
        import traceback
        traceback.print_exc()

        return {
            'status': 'error',
            'message': f'启动失败: {str(e)}'
        }, 500

# 主流程
try:
    print("\n1. Initializing components...")
    if not initialize_components():
        print("\n[ERROR] Component initialization failed!")
        sys.exit(1)

    print("\n2. Simulating start_collection API call...")
    response = start_collection_simulation()

    if isinstance(response, tuple):
        result, status_code = response
    else:
        result = response
        status_code = 200 if result.get('status') == 'success' else 500

    print(f"\nAPI Response (Status: {status_code}):")
    print(f"  Status: {result.get('status')}")
    print(f"  Message: {result.get('message')}")
    if 'details' in result:
        print(f"  Details: {result.get('details')}")

    if result.get('status') == 'success':
        print("\n3. Waiting for connections to establish...")
        import time
        time.sleep(8)  # Wait longer for WebSocket connections

        print("\n4. Checking final status...")
        if subscription_manager:
            status = subscription_manager.get_status()
            print(f"   Total received: {status['total_received']}")
            print(f"   Total parsed: {status['total_parsed']}")
            print(f"   Total written: {status['total_written']}")

            for level, ch_data in status['channels'].items():
                print(f"\n   {level} Channel:")
                print(f"     - Connected: {ch_data['connected']}")
                print(f"     - Subscribed: {ch_data['subscribed']}")
                print(f"     - Server: {ch_data.get('server')}")
                print(f"     - Available Quota: {ch_data.get('available_quota')}")

        print("\n[SUCCESS] start_collection simulation completed!")
    else:
        print("\n[FAILED] start_collection simulation failed!")

except Exception as e:
    print(f"\n[ERROR] {e}")
    import traceback
    traceback.print_exc()

print("\n" + "=" * 80)
