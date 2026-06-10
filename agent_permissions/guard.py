"""
权限守卫（Permission Guard）—— 所有 Agent 操作的唯一入口

三层防御的执行层核心。每次 Agent 操作都必须经过 check() 方法。

检查流程：
  1. 冻结检查 → 如果 Agent 已被冻结，直接拒绝
  2. 操作定义查找 → 确认操作类型和风险等级
  3. 角色权限检查 → deny 列表优先，然后看 allow 列表
  4. Capability 验证 → 中/高风险操作需要能力令牌
  5. 写入审计日志 → 无论允许还是拒绝都记录
"""

import uuid
from agent_permissions.models import Agent, Action, RiskLevel, CheckResult, AuditEvent
from agent_permissions.permission_store import get_action
from agent_permissions.capability import validate as validate_capability
from agent_permissions.freeze_manager import is_frozen
from agent_permissions.audit_logger import log as audit_log


def check(agent: Agent, action_name: str, resource: str = "",
          capability_token: str | None = None) -> tuple[CheckResult, str]:
    """
    权限检查入口。

    参数：
      agent            — 发起操作的 Agent
      action_name      — 操作名，如 "query_knowledge_base"
      resource         — 操作目标资源标识
      capability_token — 能力令牌（中/高风险操作必需）

    返回：
      (CheckResult, reason_string) — 检查结果及原因说明
    """
    request_id = str(uuid.uuid4())[:8]
    reason = ""
    result = CheckResult.DENIED

    # ── 第 1 层：冻结检查 ──
    if is_frozen(agent.agent_id):
        reason = f"Agent '{agent.agent_id}' 已被冻结，所有操作被拒绝"
        _emit(agent, action_name, resource, result, f"frozen: {reason}", None, request_id)
        return result, reason

    # ── 第 2 层：操作定义查找 ──
    action = get_action(action_name)
    if action is None:
        reason = f"未知操作 '{action_name}'，未在系统中注册"
        _emit(agent, action_name, resource, result, f"unknown_action: {reason}", None, request_id)
        return result, reason

    # ── 第 3 层：角色权限检查 ──
    role = agent.role

    # 3a. 显式禁止优先
    if action_name in role.denied_actions:
        reason = f"角色 '{role.name}' 显式禁止操作 '{action_name}'"
        _emit(agent, action_name, resource, result, f"role_denied: {reason}", None, request_id)
        return result, reason

    # 3b. 允许列表检查
    if action_name not in role.allowed_actions:
        reason = f"角色 '{role.name}' 未授权操作 '{action_name}'"
        _emit(agent, action_name, resource, result, f"role_not_permitted: {reason}", None, request_id)
        return result, reason

    # ── 第 4 层：Capability 验证（仅中/高风险操作）──
    if action.risk_level in (RiskLevel.WRITE, RiskLevel.IRREVERSIBLE):
        ok, cap_reason = _check_capability(agent, action, resource, capability_token)
        if not ok:
            _emit(agent, action_name, resource, CheckResult.DENIED, cap_reason, capability_token, request_id)
            return CheckResult.DENIED, cap_reason

    # ── 全部通过 ──
    result = CheckResult.ALLOWED
    reason = f"角色 '{role.name}' 允许操作 '{action_name}'" + (
        f"，capability token 验证通过" if capability_token else ""
    )
    _emit(agent, action_name, resource, result, reason, capability_token, request_id)
    return result, reason


def _check_capability(agent: Agent, action: Action, resource: str,
                      token: str | None) -> tuple[bool, str]:
    """验证能力令牌"""
    msg = f"操作 '{action.name}' 风险等级为 {action.risk_level.value}，需要 capability token"
    if not token:
        return False, f"{msg}，但未提供 token"
    if not validate_capability(token, agent.agent_id, action.name, resource):
        return False, f"{msg}，提供的 token 无效或已过期"
    return True, "capability token 验证通过"


def _emit(agent: Agent, action_name: str, resource: str,
          result: CheckResult, reason: str,
          capability_token: str | None, request_id: str) -> None:
    """写入审计日志"""
    event = AuditEvent.now(
        agent_id=agent.agent_id,
        agent_role=agent.role.name,
        action=action_name,
        resource=resource,
        result=result.value,
        reason=reason,
        capability_token=capability_token,
        request_id=request_id,
    )
    audit_log(event)