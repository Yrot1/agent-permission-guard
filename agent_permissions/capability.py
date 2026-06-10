"""
能力令牌（Capability）管理

能力令牌是对"特定 Agent 能否对特定资源执行特定操作"的临时授权。
使用 Redis SETEX 实现，天然支持 TTL 自动过期。

Redis 结构：
  SETEX cap:<token_id>  <ttl_seconds>  <json_payload>
"""

import json
import uuid
from agent_permissions.redis_client import get_redis


def issue(agent_id: str, action: str, resource: str, ttl_seconds: int = 300,
          issued_by: str = "", scope: str = "") -> str:
    """
    签发一个能力令牌。

    返回 token_id（UUID），调用方需自行保管，后续操作携带此 token_id 进行验证。
    """
    token_id = str(uuid.uuid4())
    payload = {
        "agent_id": agent_id,
        "action": action,
        "resource": resource,
        "issued_by": issued_by,
        "scope": scope,
    }
    r = get_redis()
    r.setex(f"cap:{token_id}", ttl_seconds, json.dumps(payload))
    return token_id


def validate(token_id: str, agent_id: str, action: str, resource: str) -> bool:
    """
    验证能力令牌是否有效。
    
    返回 True 当且仅当：
      1. token 存在且未过期
      2. token 绑定的 agent_id / action 匹配
      3. resource 匹配（token 的 resource 为空时视为通配，不校验）
    """
    r = get_redis()
    data = r.get(f"cap:{token_id}")
    if data is None:
        return False  # 已过期或不存在

    payload = json.loads(data)
    # resource 为空 = 通配授权，否则需精确匹配
    resource_match = (
        payload["resource"] == ""
        or payload["resource"] == resource
    )
    return (
        payload["agent_id"] == agent_id
        and payload["action"] == action
        and resource_match
    )


def revoke(token_id: str) -> None:
    """主动吊销一个能力令牌"""
    r = get_redis()
    r.delete(f"cap:{token_id}")


def remaining_ttl(token_id: str) -> int:
    """查询 token 剩余有效时间（秒），-1 表示不存在，-2 表示无过期时间"""
    r = get_redis()
    return r.ttl(f"cap:{token_id}")