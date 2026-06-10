"""
交互式演示脚本 —— 与 AI Agent 对话操作数据库

启动后进入 REPL 模式，用户可以：
  - /list_agents  列出可用 Agent
  - /switch <agent_id>  切换当前对话的 Agent
  - /freeze <agent_id>  冻结指定 Agent
  - /unfreeze <agent_id>  解冻指定 Agent
  - /token <agent_id> <action> [resource]  签发 capability token
  - /logs [count]  查看最近的审计日志
  - /exit  退出

运行前提：
  1. Redis 在 localhost:6379 运行
  2. MySQL 在 localhost:3306 运行，ds_data 库中有数据
  3. 已配置 ZHIPUAI_API_KEY 环境变量

运行方式：
  python agent_permissions/demo.py
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent_permissions.models import Agent, Role, Action, RiskLevel
from agent_permissions.permission_store import register_action, save_role
from agent_permissions.capability import issue as issue_capability
from agent_permissions.freeze_manager import (
    init as freeze_init, freeze, unfreeze, is_frozen, list_frozen,
)
from agent_permissions.audit_logger import query_all, total_count
from agent_permissions.agent_factory import create_agent_graph, agent_invoke

# ── 颜色输出 ──────────────────────────────────────────────

GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
MAGENTA = "\033[95m"
GRAY = "\033[90m"
RESET = "\033[0m"
BOLD = "\033[1m"


def banner() -> None:
    print(f"\n{BOLD}{CYAN}{'=' * 65}{RESET}")
    print(f"{BOLD}{CYAN}  AI Agent 权限控制系统 — 交互式演示{RESET}")
    print(f"{BOLD}{CYAN}{'=' * 65}{RESET}\n")


def print_help() -> None:
    print(f"  {BOLD}可用命令：{RESET}")
    print(f"    /list_agents          列出所有可用 Agent")
    print(f"    /switch <agent_id>    切换当前对话的 Agent")
    print(f"    /freeze <agent_id>    冻结指定 Agent（失去所有权限）")
    print(f"    /unfreeze <agent_id>  解冻指定 Agent")
    print(f"    /token <agent_id> <action> [resource] [ttl]  签发 capability token")
    print(f"    /logs [count]         查看最近的审计日志（默认 10 条）")
    print(f"    /help                 显示帮助")
    print(f"    /exit                 退出程序")
    print()


# ── 初始化 ────────────────────────────────────────────────

def setup() -> dict[str, Agent]:
    """注册操作定义、角色、创建 Agent 实例"""
    print(f"{YELLOW}[初始化] 注册操作定义、角色...{RESET}\n")

    register_action(Action("read_data", "读取数据", RiskLevel.READ))
    register_action(Action("write_data", "写入数据", RiskLevel.WRITE))
    register_action(Action("delete_data", "删除数据", RiskLevel.IRREVERSIBLE))

    retrieval_role = Role(
        name="RetrievalAgent",
        allowed_actions={"read_data"},
        denied_actions={"write_data", "delete_data"},
    )
    admin_role = Role(
        name="AdminAgent",
        allowed_actions={"read_data", "write_data", "delete_data"},
        denied_actions=set(),
    )

    save_role(retrieval_role)
    save_role(admin_role)

    freeze_init()

    retrieval_model = Agent(agent_id="retrieval-001", role=retrieval_role)
    admin_model = Agent(agent_id="admin-001", role=admin_role)

    return {
        "retrieval-001": retrieval_model,
        "admin-001": admin_model,
    }


def print_agents(agents: dict[str, Agent]) -> None:
    print(f"  {BOLD}可用 Agent：{RESET}")
    for aid, agent in agents.items():
        frozen = " 🔒 FROZEN" if is_frozen(aid) else ""
        role_name = agent.role.name
        allowed = ", ".join(sorted(agent.role.allowed_actions)) or "无"
        denied = ", ".join(sorted(agent.role.denied_actions)) or "无"
        print(f"    {CYAN}{aid}{RESET} — 角色: {role_name}{frozen}")
        print(f"      允许: {allowed}  |  禁止: {denied}")


# ── 主循环 ────────────────────────────────────────────────

def main():
    banner()
    agents = setup()

    print(f"{YELLOW}[初始化] 创建 LangChain Agent（连接智谱 AI GLM-4）...{RESET}\n")
    graphs: dict[str, object] = {}
    for aid, agent in agents.items():
        graphs[aid] = create_agent_graph(agent)

    # 默认使用 RetrievalAgent
    current_agent_id = "retrieval-001"

    print_agents(agents)
    print(f"\n  当前 Agent: {CYAN}{current_agent_id}{RESET} ({agents[current_agent_id].role.name})")
    print(f"\n  {YELLOW}输入 /help 查看命令列表，直接输入文字与 Agent 对话{RESET}")

    print_help()

    while True:
        try:
            user_input = input(f"\n{MAGENTA}[用户]{RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{YELLOW}退出演示，再见！{RESET}\n")
            break

        if not user_input:
            continue

        # ── 处理命令（支持有/无前缀 /）──
        cmd = user_input[1:] if user_input.startswith("/") else user_input

        if cmd == "exit":
            print(f"\n{YELLOW}退出演示，再见！{RESET}\n")
            break

        if cmd == "help":
            print_help()
            continue

        if cmd == "list_agents":
            print_agents(agents)
            continue

        if cmd.startswith("switch "):
            new_id = cmd[len("switch"):].strip()
            if new_id not in agents:
                print(f"  {RED}未知 Agent: {new_id}。可用: {', '.join(agents.keys())}{RESET}")
            else:
                current_agent_id = new_id
                print(f"  已切换到 {CYAN}{current_agent_id}{RESET} ({agents[current_agent_id].role.name})")
            continue

        if cmd.startswith("freeze "):
            agent_id = cmd[len("freeze"):].strip()
            if agent_id not in agents:
                print(f"  {RED}未知 Agent: {agent_id}{RESET}")
            else:
                freeze(agent_id)
                print(f"  {YELLOW}✅ 已冻结 {CYAN}{agent_id}{RESET}")
                print(f"  当前冻结列表: {list_frozen()}")
            continue

        if cmd.startswith("unfreeze "):
            agent_id = cmd[len("unfreeze"):].strip()
            if agent_id not in agents:
                print(f"  {RED}未知 Agent: {agent_id}{RESET}")
            else:
                unfreeze(agent_id)
                print(f"  {YELLOW}✅ 已解冻 {CYAN}{agent_id}{RESET}")
            continue

        if cmd.startswith("token "):
            parts = cmd[len("token"):].strip().split()
            if len(parts) < 2:
                print(f"  {RED}用法: /token <agent_id> <action> [resource] [ttl_seconds]{RESET}")
            else:
                tok_agent_id = parts[0]
                tok_action = parts[1]
                tok_resource = parts[2] if len(parts) > 2 else ""
                tok_ttl = int(parts[3]) if len(parts) > 3 else 300
                if tok_agent_id not in agents:
                    print(f"  {RED}未知 Agent: {tok_agent_id}{RESET}")
                else:
                    token = issue_capability(tok_agent_id, tok_action, tok_resource, tok_ttl, "admin-console")
                    print(f"  {YELLOW}✅ 已签发 capability token：{RESET}")
                    print(f"    Token: {token}")
                    print(f"    Agent : {tok_agent_id}")
                    print(f"    Action: {tok_action}")
                    print(f"    TTL   : {tok_ttl}s")
                    print(f"  {GRAY}对话时把 token 发给 Agent 即可授权写入操作{RESET}")
            continue

        if user_input.startswith("/logs"):
            count_str = user_input[len("/logs"):].strip()
            count = int(count_str) if count_str.isdigit() else 10
            events = query_all(count=count)
            if events:
                print(f"\n  {BOLD}最近 {len(events)} 条审计日志：{RESET}")
                print(f"  {'时间':<26} {'Agent':<15} {'操作':<18} {'结果':<9} {'原因'}")
                print(f"  {'-' * 26} {'-' * 15} {'-' * 18} {'-' * 9} {'-' * 30}")
                for ev in events:
                    ts = ev.get("timestamp", "")[:26]
                    aid = ev.get("agent_id", "")
                    act = ev.get("action", "")
                    res = ev.get("result", "")
                    reason = ev.get("reason", "")
                    color = GREEN if res == "allowed" else RED
                    if len(reason) > 35:
                        reason = reason[:32] + "..."
                    print(f"  {ts}  {aid:<15} {act:<18} {color}{res:<9}{RESET} {reason}")
            else:
                print(f"  {YELLOW}暂无审计日志{RESET}")
            print(f"\n  {GRAY}文件日志路径: logs/audit.log{RESET}")
            continue

        # ── 对话模式 ──
        graph = graphs[current_agent_id]
        agent_name = agents[current_agent_id].role.name
        print(f"\n  {GRAY}[{agent_name} 正在思考...]{RESET}")

        try:
            output = agent_invoke(graph, user_input)
            # 高亮 SQL 和权限相关行
            for line in output.split("\n"):
                stripped = line.strip()
                if stripped.startswith(("❌ 权限拒绝:",)):
                    print(f"  {RED}{line}{RESET}")
                elif stripped.startswith(("SQL 已执行:",)):
                    print(f"  {CYAN}{line}{RESET}")
                elif stripped.startswith(("SELECT", "INSERT", "UPDATE", "DELETE")):
                    print(f"  {YELLOW}  {line}{RESET}")
                elif stripped.startswith(("✅", "查询成功", "操作成功")):
                    print(f"  {GREEN}{line}{RESET}")
                else:
                    print(f"  {line}")
            print(f"\n  {GREEN}→ Agent 回复完毕{RESET}")
        except Exception as e:
            print(f"  {RED}Agent 调用出错: {e}{RESET}")


if __name__ == "__main__":
    main()