# coding: utf-8
"""
配置加载器 - 支持共享配置和模块配置合并
创建时间: 2025-11-09
说明: 
  - 支持加载 common.yaml （共享配置）
  - 支持加载模块特定配置并合并
  - 模块配置优先级高于共享配置
  - 支持环境变量覆盖
"""

import yaml
import os
from pathlib import Path
from typing import Dict, Any, Optional
import logging


logger = logging.getLogger(__name__)


class ConfigLoader:
    """配置加载器 - 支持加载共享配置和模块特定配置"""
    
    def __init__(self, module_config_file: Optional[str] = None, load_common: bool = True):
        """
        初始化配置加载器
        
        Args:
            module_config_file: 模块配置文件路径（相对于configs目录）
            load_common: 是否加载共享配置文件
        """
        # 查找configs目录
        current_path = Path(__file__).resolve()
        project_root = current_path.parent.parent.parent
        self.configs_dir = project_root / 'configs'
        
        if not self.configs_dir.exists():
            logger.warning(f"Configs directory not found: {self.configs_dir}")
            self.configs_dir = Path.cwd() / 'configs'
        
        self.config = {}
        
        # 1. 加载共享配置（common.yaml）
        if load_common:
            common_config = self._load_yaml('common.yaml')
            if common_config:
                self.config = common_config
                logger.info("✓ Loaded common configuration")
        
        # 2. 加载模块配置并合并
        if module_config_file:
            module_config = self._load_yaml(module_config_file)
            if module_config:
                self.config = self._deep_merge(self.config, module_config)
                logger.info(f"✓ Loaded and merged module configuration: {module_config_file}")
        
        # 3. 应用环境变量覆盖
        self._apply_env_overrides(self.config)
    
    def _load_yaml(self, config_file: str) -> Dict[str, Any]:
        """加载YAML配置文件"""
        config_path = self.configs_dir / config_file
        
        if not config_path.exists():
            logger.warning(f"Config file not found: {config_path}")
            return {}
        
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                config = yaml.safe_load(f)
                return config if config else {}
        except Exception as e:
            logger.error(f"Failed to load config from {config_path}: {e}")
            return {}
    
    def _deep_merge(self, base: Dict, override: Dict) -> Dict:
        """
        深度合并两个字典（override优先级更高）
        
        Args:
            base: 基础字典
            override: 覆盖字典
            
        Returns:
            合并后的字典
        """
        result = base.copy()
        
        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                # 递归合并嵌套字典
                result[key] = self._deep_merge(result[key], value)
            else:
                # 直接覆盖
                result[key] = value
        
        return result
    
    def _apply_env_overrides(self, config: Dict[str, Any], prefix: str = 'CONFIG_', path: str = ''):
        """
        递归应用环境变量覆盖
        
        Args:
            config: 配置字典
            prefix: 环境变量前缀
            path: 当前路径
        """
        for key, value in config.items():
            env_key = f"{prefix}{path}{key}".upper()
            
            if isinstance(value, dict):
                self._apply_env_overrides(value, prefix, f"{path}{key}_")
            else:
                if env_key in os.environ:
                    env_value = os.environ[env_key]
                    # 尝试转换类型
                    if isinstance(value, bool):
                        config[key] = env_value.lower() in ('true', '1', 'yes')
                    elif isinstance(value, int):
                        config[key] = int(env_value)
                    elif isinstance(value, float):
                        config[key] = float(env_value)
                    else:
                        config[key] = env_value
    
    def get(self, key: str, default=None):
        """
        获取配置项（支持点号分隔的嵌套键）
        
        Args:
            key: 配置键（如 'database.postgresql.host'）
            default: 默认值
            
        Returns:
            配置值
        """
        keys = key.split('.')
        value = self.config
        
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        
        return value
    
    def get_database_config(self) -> dict:
        """获取数据库配置"""
        return self.get('database.postgresql', {})
    
    def get_logging_config(self) -> dict:
        """获取日志配置"""
        return self.get('logging', {})
    
    def get_redis_config(self) -> dict:
        """获取Redis配置"""
        return self.get('redis', {})
    
    def get_trading_hours(self) -> dict:
        """获取交易时间配置"""
        return self.get('system.trading_hours', {})
    
    def is_redis_enabled(self) -> bool:
        """检查Redis是否启用"""
        return self.get('redis.enabled', False)
    
    def is_notification_enabled(self) -> bool:
        """检查通知是否启用"""
        return self.get('notification.enabled', False)


# 兼容旧版本的函数式API
def load_config(config_path: str = 'configs/database.yaml') -> Dict[str, Any]:
    """
    加载配置文件（兼容旧版本）
    
    支持环境变量覆盖，格式: CONFIG_KEY_PATH=value
    例如: CONFIG_DATABASE_POSTGRESQL_HOST=localhost
    
    Args:
        config_path: 配置文件路径
        
    Returns:
        配置字典
    """
    # 提取文件名
    config_file = Path(config_path).name
    
    # 使用新的ConfigLoader加载
    loader = ConfigLoader(module_config_file=config_file, load_common=True)
    return loader.config
