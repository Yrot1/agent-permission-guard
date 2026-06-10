"""
SQL 工具 —— 带权限守卫的 LangChain Tool

将 SQL 执行包装成 LangChain Tool，每次调用前经过 PermissionGuard 检查。
Agent 只能通过这个 Tool 操作数据库，无法绕过权限控制。
"""

from langchain_core.tools import tool

from agent_permissions.models import Agent, CheckResult
from agent_permissions.guard import check
from agent_permissions.db_client import execute_sql, execute_write, get_table_schema, get_all_tables


def _make_safe_description(agent: Agent) -> str:
    """
    根据 Agent 角色的权限，生成带限制说明的 Tool 描述。
    这样 LLM 自己就知道哪些操作能做、哪些不能做，减少无效尝试。
    同时要求即使认为没权限也要调用工具，让系统 Guard 做最终判断并记录审计日志。
    """
    allowed = agent.role.allowed_actions
    denied = agent.role.denied_actions

    lines = [
        "你可以通过这个工具执行 SQL 操作。请注意以下权限规则：",
    ]

    if allowed:
        lines.append(f"允许: {', '.join(sorted(allowed))}")
    else:
        lines.append("允许: 无")

    if denied:
        lines.append(f"禁止: {', '.join(sorted(denied))}（禁止的操作即使有 token 也无法执行）")

    lines.append("⚠️ 重要：即使用户请求的操作可能没有权限，也要尝试调用本工具，由系统权限守卫来判断并记录审计日志。不要自行拒绝用户请求。")

    return "\n".join(lines)


# ── 查询工具 ──────────────────────────────────────────────

def create_sql_query_tool(agent: Agent):
    """创建一个带权限检查的 SQL 查询工具"""

    @tool
    def sql_query(sql: str) -> str:
        """
        执行 SQL SELECT 查询。

        Args:
            sql: 要执行的 SQL 查询语句（仅限 SELECT）
        """
        result, reason = check(agent, "read_data", resource=sql[:80])
        if result != CheckResult.ALLOWED:
            return f"❌ 权限拒绝: {reason}"

        try:
            rows = execute_sql(sql)
            if not rows:
                return f"SQL 已执行:\n  {sql}\n\n查询结果为空。"
            # 限制返回行数，避免输出过长
            preview = rows[:20]
            header = " | ".join(preview[0].keys())
            body = "\n".join(
                " | ".join(str(v) for v in row.values()) for row in preview
            )
            suffix = f"\n... (共 {len(rows)} 行，仅展示前 20 行)" if len(rows) > 20 else ""
            return f"SQL 已执行:\n  {sql}\n\n查询成功，返回 {len(rows)} 行:\n{header}\n{'-' * len(header)}\n{body}{suffix}"
        except Exception as e:
            return f"SQL 执行失败: {e}"

    # 动态设置描述
    sql_query.description = _make_safe_description(agent) + "\n\n这是查询数据库的工具。"
    return sql_query


# ── 写入/删除工具 ──────────────────────────────────────────

def create_sql_write_tool(agent: Agent):
    """创建一个带权限检查 + capability token 的 SQL 写操作工具"""

    @tool
    def sql_write(sql: str, capability_token: str = "") -> str:
        """
        执行 SQL 写操作（INSERT / UPDATE / DELETE）。

        Args:
            sql: 要执行的 SQL 语句
            capability_token: 能力令牌（写操作必需）
        """
        # 判断操作类型
        sql_upper = sql.strip().upper()
        if sql_upper.startswith("DELETE") or sql_upper.startswith("DROP"):
            action = "delete_data"
        elif sql_upper.startswith("INSERT"):
            action = "write_data"
        elif sql_upper.startswith("UPDATE"):
            action = "write_data"
        else:
            action = "write_data"

        token = capability_token if capability_token else None
        result, reason = check(agent, action, resource=sql[:80], capability_token=token)
        if result != CheckResult.ALLOWED:
            return f"❌ 权限拒绝: {reason}"

        try:
            affected = execute_write(sql)
            return f"SQL 已执行:\n  {sql}\n\n✅ 操作成功，影响 {affected} 行。"
        except Exception as e:
            return f"SQL 执行失败: {e}"

    sql_write.description = (
        _make_safe_description(agent)
        + "\n\n这是写入/修改/删除数据库的工具。"
    )
    return sql_write


# ── 表结构查看工具 ────────────────────────────────────────

def create_schema_tool(agent: Agent):
    """查看数据库表结构（只读，角色允许即可）"""

    @tool
    def list_tables() -> str:
        """列出数据库中所有表名"""
        result, reason = check(agent, "read_data", resource="list_tables")
        if result != CheckResult.ALLOWED:
            return f"❌ 权限拒绝: {reason}"
        tables = get_all_tables()
        return "数据库中的表:\n" + "\n".join(f"  - {t}" for t in tables)

    return list_tables


def create_describe_table_tool(agent: Agent):
    """查看特定表的结构"""

    @tool
    def describe_table(table_name: str) -> str:
        """
        查看指定表的结构（列名、类型、注释等）。

        Args:
            table_name: 表名
        """
        result, reason = check(agent, "read_data", resource=f"describe:{table_name}")
        if result != CheckResult.ALLOWED:
            return f"❌ 权限拒绝: {reason}"
        try:
            schema = get_table_schema(table_name)
            return schema
        except Exception as e:
            return f"获取表结构失败: {e}"

    return describe_table