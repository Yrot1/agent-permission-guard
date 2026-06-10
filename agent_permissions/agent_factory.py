"""
Agent 工厂 —— 创建真正的 LangChain Agent

每个 Agent 绑定一个 LLM + 一套受权限控制的 SQL 工具。
Agent 通过自然语言与用户交互，LLM 自主决定调用哪些 SQL 工具。

适配 langchain 1.2.x，使用 create_agent（返回 CompiledStateGraph）。
"""

import os
from pathlib import Path

from langchain_openai import ChatOpenAI
from langchain.agents import create_agent
from langchain_core.messages import HumanMessage

from agent_permissions.models import Agent
from agent_permissions.sql_tools import (
    create_sql_query_tool,
    create_sql_write_tool,
    create_schema_tool,
    create_describe_table_tool,
)

# 自动加载 .env
try:
    from dotenv import load_dotenv
    _env_path = Path(__file__).resolve().parent.parent / ".env"
    load_dotenv(_env_path)
except ImportError:
    pass

# ── LLM 单例 ──────────────────────────────────────────────

_llm: ChatOpenAI | None = None


def get_llm() -> ChatOpenAI:
    """获取 LLM 单例（智谱 AI GLM-4 兼容 OpenAI 接口）"""
    global _llm
    if _llm is None:
        _llm = ChatOpenAI(
            model=os.getenv("CHAT_MODEL_NAME", "glm-4.5-air"),
            openai_api_key=os.getenv("ZHIPUAI_API_KEY", ""),
            openai_api_base=os.getenv("OPENAI_API_BASE", "https://open.bigmodel.cn/api/paas/v4"),
            temperature=0.1,
            max_tokens=1024,
        )
    return _llm


# ── Agent 创建 ─────────────────────────────────────────────

SYSTEM_PROMPT = """你是一个数据库操作助手，名字叫 {agent_name}，角色是 {agent_role}。

你的工作是根据用户的自然语言请求，操作 MySQL 数据库 ds_data。
数据库中有这些表：order_info（订单信息）、order_detail（订单详情）、
user_info（用户信息）、sku_info（商品表）、base_province（省份表）、base_region（地区表）。

你可以使用提供的工具来查询和操作数据库。
- 查询数据使用 sql_query 工具
- 修改/删除数据使用 sql_write 工具
- 查看表结构使用 list_tables 和 describe_table 工具

重要规则：
1. 先查表结构再写 SQL，确保列名和表名正确
2. 只执行用户要求的操作，不要自作主张
3. 每个工具都附带了你的权限说明，遵守工具描述的权限规则
4. 如果权限被拒绝，如实告诉用户原因
5. 用中文回复用户
"""


def create_agent_graph(agent_model: Agent):
    """
    创建一个 LangChain Agent Graph，绑定指定角色和权限。

    参数:
        agent_model: 包含 agent_id 和 role 的 Agent 模型

    返回:
        CompiledStateGraph — 调用 .invoke({"messages": [...]}) 执行任务
    """
    llm = get_llm()

    # 根据角色创建工具集
    tools = [
        create_schema_tool(agent_model),
        create_describe_table_tool(agent_model),
        create_sql_query_tool(agent_model),
        create_sql_write_tool(agent_model),
    ]

    system_prompt = SYSTEM_PROMPT.format(
        agent_name=agent_model.agent_id,
        agent_role=agent_model.role.name,
    )

    graph = create_agent(
        model=llm,
        tools=tools,
        system_prompt=system_prompt,
    )

    return graph


def agent_invoke(graph, user_input: str) -> str:
    """
    调用 Agent Graph 执行一次任务，返回 Agent 的文本回复。

    参数:
        graph:      CompiledStateGraph（由 create_agent_graph 创建）
        user_input: 用户自然语言指令

    返回:
        Agent 的最终文本回复
    """
    result = graph.invoke({
        "messages": [HumanMessage(content=user_input)],
    })

    # 取最后一条 AI 消息的内容
    messages = result.get("messages", [])
    for msg in reversed(messages):
        if hasattr(msg, "content") and msg.content and msg.type == "ai":
            return msg.content
    return "（Agent 未返回有效回复）"