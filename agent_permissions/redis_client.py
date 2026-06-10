"""
Redis 连接管理（单例模式）

所有模块通过 get_redis() 获取同一个连接实例。
Redis 连接参数通过 REDIS_HOST / REDIS_PORT / REDIS_DB / REDIS_PASSWORD 环境变量配置，未设置时使用默认值。
"""

import os
from pathlib import Path
import redis

# 自动加载项目根目录的 .env 文件（如果存在）
try:
    from dotenv import load_dotenv
    _env_path = Path(__file__).resolve().parent.parent / ".env"
    load_dotenv(_env_path)
except ImportError:
    pass  # python-dotenv 未安装时忽略，直接读系统环境变量

_client: redis.Redis | None = None


def get_redis() -> redis.Redis:
    """获取 Redis 单例连接。首次调用时创建连接并测试连通性。"""
    global _client
    if _client is None:
        _client = redis.Redis(
            host=os.getenv("REDIS_HOST", "localhost"),
            port=int(os.getenv("REDIS_PORT", "6379")),
            db=int(os.getenv("REDIS_DB", "0")),
            password=os.getenv("REDIS_PASSWORD") or None,
            decode_responses=True,
        )
        _client.ping()  # 启动即验证连通性
    return _client


def close_redis() -> None:
    """关闭 Redis 连接（程序退出时调用）"""
    global _client
    if _client is not None:
        _client.close()
        _client = None