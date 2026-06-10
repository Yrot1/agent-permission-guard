"""
数据模型：Agent、Role、Action、AuditEvent

Agent     — 执行操作的主体，绑定一个 Role
Role      — 角色定义，包含允许/禁止的 Action 列表
Action    — 原子操作，关联风险等级
AuditEvent— 审计事件，记录每一次权限检查的结果
"""

from dataclasses import dataclass, field
from enum import Enum
from datetime import datetime, timezone, timedelta
from typing import Any

# 北京时间（UTC+8）
CST = timezone(timedelta(hours=8))


# ── 风险等级 ────────────────────────────────────────────

class RiskLevel(Enum):
    READ = "read"        # 只读 → 低风险，角色匹配即可
    WRITE = "write"      # 写入 → 中风险，需要角色 + capability
    IRREVERSIBLE = "irreversible"  # 不可逆 → 高风险，需要角色 + capability + 时间窗口确认


# ── 操作定义 ────────────────────────────────────────────

@dataclass(frozen=True)
class Action:
    name: str               # 操作名，如 "query_knowledge_base"
    description: str        # 人类可读的描述
    risk_level: RiskLevel   # 风险等级


# ── 角色定义 ────────────────────────────────────────────

@dataclass
class Role:
    name: str                        # 角色名，如 "RetrievalAgent"
    allowed_actions: set[str] = field(default_factory=set)  # 允许的操作名集合
    denied_actions: set[str] = field(default_factory=set)   # 显式禁止的操作（优先级高于 allowed）


# ── Agent 定义 ───────────────────────────────────────────

@dataclass
class Agent:
    agent_id: str
    role: Role


# ── 权限检查结果 ────────────────────────────────────────

class CheckResult(Enum):
    ALLOWED = "allowed"
    DENIED = "denied"


# ── 审计事件 ────────────────────────────────────────────

@dataclass
class AuditEvent:
    timestamp: str                     # ISO 8601 毫秒精度
    agent_id: str
    agent_role: str
    action: str
    resource: str
    result: str                        # "allowed" / "denied" / "frozen"
    reason: str                        # 允许/拒绝原因
    capability_token: str | None = None
    request_id: str | None = None

    @classmethod
    def now(cls, **kwargs: Any) -> "AuditEvent":
        """工厂方法：自动填充时间戳（北京时间）"""
        return cls(
            timestamp=datetime.now(CST).isoformat(timespec="milliseconds"),
            **kwargs,
        )