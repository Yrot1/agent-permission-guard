"""
冻结管理 — 双通道 freeze / unfreeze

通道 1（内存）：Python set，O(1) 即时检查
通道 2（持久化）：Redis SET，重启后可恢复
广播：Redis PubSub，多实例同步内存状态

Redis 结构：
  SET frozen:<agent_id>  <scope_json>
  PUBSUB channels: freeze:channel / unfreeze:channel
"""

import json
import threading
from agent_permissions.redis_client import get_redis

# ── 内存冻结集合 ─────────────────────────────────────────

_frozen_agents: dict[str, str] = {}  # agent_id → scope（"" 表示全部冻结）
_lock = threading.Lock()

# ── PubSub 监听（后台线程）────────────────────────────────

_listener_started = False


def _start_listener() -> None:
    """启动后台线程监听 freeze/unfreeze 广播"""
    global _listener_started
    if _listener_started:
        return
    _listener_started = True

    def _listen():
        r = get_redis()
        pubsub = r.pubsub()
        pubsub.subscribe("freeze:channel", "unfreeze:channel")
        for msg in pubsub.listen():
            if msg["type"] != "message":
                continue
            channel = msg["channel"]
            agent_id = msg["data"]
            with _lock:
                if channel == "freeze:channel":
                    _frozen_agents[agent_id] = ""
                elif channel == "unfreeze:channel":
                    _frozen_agents.pop(agent_id, None)

    t = threading.Thread(target=_listen, daemon=True)
    t.start()


# ── 初始化：从 Redis 恢复冻结状态 ─────────────────────────

def _restore_from_redis():
    """启动时从 Redis 回填内存冻结集合"""
    r = get_redis()
    with _lock:
        for key in r.scan_iter("frozen:*"):
            agent_id = key.split(":", 1)[1]
            scope = r.get(key) or ""
            _frozen_agents[agent_id] = scope


def init():
    """初始化冻结管理器（程序启动时调用一次）"""
    _restore_from_redis()
    _start_listener()


# ── 对外 API ─────────────────────────────────────────────

def freeze(agent_id: str, scope: str = "") -> None:
    """
    冻结指定 Agent。

    步骤：
      1. 先写 Redis（持久化标记）
      2. 再更新内存（即时生效）
      3. 广播通知其他实例
    """
    r = get_redis()
    # 1. 持久化
    r.set(f"frozen:{agent_id}", scope)
    # 2. 内存
    with _lock:
        _frozen_agents[agent_id] = scope
    # 3. 广播
    r.publish("freeze:channel", agent_id)


def unfreeze(agent_id: str) -> None:
    """
    解冻指定 Agent。

    步骤：
      1. 先清 Redis
      2. 再清内存
      3. 广播通知其他实例
    """
    r = get_redis()
    # 1. 清持久化
    r.delete(f"frozen:{agent_id}")
    # 2. 清内存
    with _lock:
        _frozen_agents.pop(agent_id, None)
    # 3. 广播
    r.publish("unfreeze:channel", agent_id)


def is_frozen(agent_id: str) -> bool:
    """检查 Agent 是否已被冻结（O(1) 内存查询）"""
    with _lock:
        return agent_id in _frozen_agents


def list_frozen() -> list[str]:
    """列出所有被冻结的 Agent ID"""
    with _lock:
        return list(_frozen_agents.keys())