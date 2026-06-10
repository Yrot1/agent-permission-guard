"""
审计日志 — 基于 Redis Stream 的事件溯源

Redis 结构：
  XADD audit:stream  *  <field1> <val1> <field2> <val2> ...
  XRANGE audit:stream - + COUNT <n>   — 按时间范围查询
  XLEN audit:stream                   — 总记录数

Stream 天然 append-only，不可修改，符合审计日志安全要求。
"""

import json
from pathlib import Path
from agent_permissions.redis_client import get_redis
from agent_permissions.models import AuditEvent

STREAM_KEY = "audit:stream"

# 文件日志路径（项目根目录 logs/audit.log）
_log_dir = Path(__file__).resolve().parent.parent / "logs"
_log_path = _log_dir / "audit.log"


def _write_to_file(event: AuditEvent) -> None:
    """追加写入文件日志（JSONL 格式）"""
    _log_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": event.timestamp,
        "agent_id": event.agent_id,
        "agent_role": event.agent_role,
        "action": event.action,
        "resource": event.resource,
        "result": event.result,
        "reason": event.reason,
        "capability_token": event.capability_token or "",
        "request_id": event.request_id or "",
    }
    with open(_log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def log(event: AuditEvent) -> None:
    """追加一条审计事件到 Redis Stream 和文件"""
    r = get_redis()
    r.xadd(STREAM_KEY, {
        "timestamp": event.timestamp,
        "agent_id": event.agent_id,
        "agent_role": event.agent_role,
        "action": event.action,
        "resource": event.resource,
        "result": event.result,
        "reason": event.reason,
        "capability_token": event.capability_token or "",
        "request_id": event.request_id or "",
    }, maxlen=10000)  # 保留最近 10000 条，防止无限增长
    _write_to_file(event)


def query(agent_id: str | None = None, count: int = 50) -> list[dict]:
    """
    查询最近的审计日志。

    agent_id 为 None 时查询所有 Agent 的记录。
    返回按时间升序排列的事件列表（最旧在前）。
    使用 xrevrange 从最新往旧读，确保拿到的是最近的数据。
    """
    r = get_redis()
    events: list[dict] = []
    for _, fields in r.xrevrange(STREAM_KEY, "+", "-", count=count):
        if agent_id and fields.get("agent_id") != agent_id:
            continue
        events.append(fields)
    # 反转回时间升序（最旧在前，表格最新在最上需要再反转）
    events.reverse()
    return events


def query_all(count: int = 100) -> list[dict]:
    """查询全部审计日志（不按 Agent 过滤）"""
    return query(agent_id=None, count=count)


def total_count() -> int:
    """审计日志总条数"""
    r = get_redis()
    return r.xlen(STREAM_KEY)


def clear() -> None:
    """清空审计日志（仅用于测试/Demo 重置）"""
    r = get_redis()
    r.delete(STREAM_KEY)