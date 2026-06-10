"""
权限存储 — 角色-权限映射的 CRUD

Redis 结构：
  HSET permissions:role:<name>  allowed  <json_array>
  HSET permissions:role:<name>  denied   <json_array>
  HSET permissions:actions      <name>   <json>
"""

import json
from agent_permissions.redis_client import get_redis
from agent_permissions.models import Role, Action, RiskLevel


def _action_to_json(action: Action) -> str:
    return json.dumps({
        "name": action.name,
        "description": action.description,
        "risk_level": action.risk_level.value,
    })


def _json_to_action(data: str) -> Action:
    d = json.loads(data)
    return Action(name=d["name"], description=d["description"], risk_level=RiskLevel(d["risk_level"]))


# ── Action 注册表 ────────────────────────────────────────

def register_action(action: Action) -> None:
    """注册一个操作定义到全局 action 注册表"""
    r = get_redis()
    r.hset("permissions:actions", action.name, _action_to_json(action))


def get_action(name: str) -> Action | None:
    """按名称获取操作定义"""
    r = get_redis()
    data = r.hget("permissions:actions", name)
    return _json_to_action(data) if data else None


def list_actions() -> list[Action]:
    """列出所有已注册的操作"""
    r = get_redis()
    return [_json_to_action(v) for v in r.hgetall("permissions:actions").values()]


# ── Role CRUD ────────────────────────────────────────────

def save_role(role: Role) -> None:
    """保存角色及其权限规则到 Redis"""
    r = get_redis()
    key = f"permissions:role:{role.name}"
    r.hset(key, "allowed", json.dumps(list(role.allowed_actions)))
    r.hset(key, "denied", json.dumps(list(role.denied_actions)))


def get_role(name: str) -> Role | None:
    """按名称获取角色定义"""
    r = get_redis()
    key = f"permissions:role:{name}"
    data = r.hgetall(key)
    if not data:
        return None
    return Role(
        name=name,
        allowed_actions=set(json.loads(data.get("allowed", "[]"))),
        denied_actions=set(json.loads(data.get("denied", "[]"))),
    )


def delete_role(name: str) -> None:
    """删除角色定义"""
    r = get_redis()
    r.delete(f"permissions:role:{name}")


def list_roles() -> list[Role]:
    """列出所有已定义的角色"""
    r = get_redis()
    roles = []
    for key in r.scan_iter("permissions:role:*"):
        name = key.rsplit(":", 1)[-1]
        role = get_role(name)
        if role:
            roles.append(role)
    return roles