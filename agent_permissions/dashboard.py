"""
审计日志面板 + Agent 状态监控 + 实时操作流 + Token 管理 + 权限规则编辑 + 操作统计 — Streamlit 页面

运行：
  streamlit run agent_permissions/dashboard.py
"""

import sys
import os
import time
import json
from collections import Counter

# 确保 agent_permissions 包可导入
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st
from agent_permissions.permission_store import get_role, save_role, list_actions
from agent_permissions.models import Role
from agent_permissions.freeze_manager import list_frozen, freeze, unfreeze
from agent_permissions.audit_logger import query_all
from agent_permissions.redis_client import get_redis

# ── 页面配置 ──────────────────────────────────────────────

st.set_page_config(
    page_title="AI Agent 权限控制面板",
    page_icon="🛡️",
    layout="wide",
)

# ── 自动刷新脚本：每 3 秒自动刷新页面（实现实时效果）──

st.markdown("""
<script>
setTimeout(function(){ location.reload(); }, 3000);
</script>
""", unsafe_allow_html=True)

# ── 标题 ──────────────────────────────────────────────────

st.title("🛡️ AI Agent 权限控制系统")
st.caption("审计日志 · Agent 状态 · 冻结管理 · Token · 实时操作流 · 权限规则 · 操作统计")

# ── 辅助函数 ──────────────────────────────────────────────

def get_result_emoji(result: str) -> str:
    return {"allowed": "✅", "denied": "❌", "frozen": ""}.get(result, "⚪")

def render_live_events():
    """渲染实时操作流列表"""
    live_events = query_all(count=20)
    for ev in reversed(live_events):
        ts = ev.get("timestamp", "")[:26]
        agent = ev.get("agent_id", "")
        action = ev.get("action", "")
        result = ev.get("result", "")
        reason = ev.get("reason", "")[:60]
        emoji = get_result_emoji(result)

        if result == "denied":
            st.error(f"{emoji} **{ts}** | {agent} 尝试 `{action}` | 拒绝: {reason}")
        elif result == "frozen":
            st.warning(f"{emoji} **{ts}** | {agent} 尝试 `{action}` | 冻结: {reason}")
        else:
            st.success(f"{emoji} **{ts}** | {agent} 执行 `{action}` | 允许")
    if not live_events:
        st.info("暂无操作记录...")

# 操作说明
ACTION_DESCRIPTIONS = {
    "read_data": "读取数据（SELECT 查询）— 低风险操作",
    "write_data": "写入数据（INSERT/UPDATE）— 中风险操作，需 capability token",
    "delete_data": "删除数据（DELETE/DROP）— 高风险不可逆操作，需 capability token",
}

# ── 常量 ──────────────────────────────────────────────────

KNOWN_AGENTS = {
    "retrieval-001": "RetrievalAgent",
    "admin-001": "AdminAgent",
}

AVAILABLE_ACTIONS = ["read_data", "write_data", "delete_data"]

# ── Tab 页签 ──────────────────────────────────────────────

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📊 审计日志",
    "🔑 Token 管理",
    " 实时操作流",
    "✏️ 权限规则",
    "📈 操作统计",
])

# ═══════════════════════════════════════════════════════════
# Tab 1: 审计日志 + Agent 状态（第一优先级）
# ═══════════════════════════════════════════════════════════

with tab1:
    st.sidebar.header("Agent 状态")
    frozen_set = set(list_frozen())

    for agent_id, role_name in KNOWN_AGENTS.items():
        frozen = agent_id in frozen_set
        status_icon = "🔒" if frozen else "🔓"
        status_text = "已冻结" if frozen else "正常"

        st.sidebar.markdown(f"**{status_icon} {agent_id}** — {role_name}")
        st.sidebar.caption(status_text)

        if frozen:
            if st.sidebar.button("解冻", key=f"unfreeze_{agent_id}"):
                unfreeze(agent_id)
                st.sidebar.success(f"已解冻 {agent_id}")
                st.rerun()
        else:
            if st.sidebar.button("冻结", key=f"freeze_{agent_id}"):
                freeze(agent_id)
                st.sidebar.warning(f"已冻结 {agent_id}")
                st.rerun()

        st.sidebar.divider()

    st.sidebar.header("角色权限规则")
    for agent_id, role_name in KNOWN_AGENTS.items():
        role = get_role(role_name)
        if role:
            st.sidebar.markdown(f"**{role_name}**")
            st.sidebar.text(f"允许: {', '.join(sorted(role.allowed_actions)) or '无'}")
            st.sidebar.text(f"禁止: {', '.join(sorted(role.denied_actions)) or '无'}")
            st.sidebar.divider()

    # 顶部统计
    events = query_all(count=100)
    total = len(events)
    allowed_count = sum(1 for e in events if e.get("result") == "allowed")
    denied_count = sum(1 for e in events if e.get("result") == "denied")
    frozen_count = sum(1 for e in events if e.get("result") == "frozen")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("总操作数", total)
    col2.metric("允许", allowed_count, delta_color="normal")
    col3.metric("拒绝", denied_count, delta_color="inverse")
    col4.metric("冻结", frozen_count)

    st.subheader("审计日志")
    filter_col1, filter_col2, filter_col3 = st.columns(3)

    with filter_col1:
        agent_filter = st.selectbox("按 Agent 过滤", ["全部"] + list(KNOWN_AGENTS.keys()), key="log_agent")
    with filter_col2:
        result_filter = st.selectbox("按结果过滤", ["全部", "allowed", "denied", "frozen"], key="log_result")
    with filter_col3:
        action_filter = st.selectbox("按操作过滤", ["全部"] + AVAILABLE_ACTIONS, key="log_action")

    filtered = events
    if agent_filter != "全部":
        filtered = [e for e in filtered if e.get("agent_id") == agent_filter]
    if result_filter != "全部":
        filtered = [e for e in filtered if e.get("result") == result_filter]
    if action_filter != "全部":
        filtered = [e for e in filtered if e.get("action") == action_filter]

    # 按时间倒序排列（最新在最上面）
    filtered = list(reversed(filtered))

    if filtered:
        df_data = []
        for ev in filtered:
            ts = ev.get("timestamp", "")[:26]
            df_data.append({
                "⏰ 时间": ts,
                "🤖 Agent": ev.get("agent_id", ""),
                " 角色": ev.get("agent_role", ""),
                "⚡ 操作": ev.get("action", ""),
                "📋 结果": get_result_emoji(ev.get("result", "")) + " " + ev.get("result", ""),
                " 原因": ev.get("reason", ""),
                "🔑 Token": ev.get("capability_token", "")[:8] if ev.get("capability_token") else "",
                "📝 资源": (ev.get("resource", "") or "")[:40],
            })
        st.dataframe(df_data, use_container_width=True, hide_index=True)
    else:
        st.info("暂无审计日志，先与 Agent 对话产生操作记录后这里会显示。")

# ═══════════════════════════════════════════════════════════
# Tab 2: Capability Token 管理（第二优先级）
# ═══════════════════════════════════════════════════════════

with tab2:
    st.subheader("🔑 有效 Capability Token 列表")

    r = get_redis()
    tokens_info = []

    for key in r.scan_iter("cap:*"):
        token_id = key.rsplit(":", 1)[-1]
        ttl = r.ttl(key)
        payload = r.get(key)
        if payload:
            data = json.loads(payload)
            tokens_info.append({
                "Agent": data.get("agent_id", ""),
                "操作": data.get("action", ""),
                "资源": data.get("resource", "") or "（通配）",
                "剩余": f"{ttl} 秒" if ttl > 0 else "已过期",
                "签发人": data.get("issued_by", ""),
                "token_raw": token_id,
            })

    if tokens_info:
        for t in tokens_info:
            with st.container(border=True):
                st.markdown("**完整 Token ID：**")
                st.code(t['token_raw'], language=None)
                cols = st.columns([1, 1, 1, 1, 1])
                cols[0].text(f"Agent: {t['Agent']}")
                cols[1].text(f"操作: {t['操作']}")
                cols[2].text(f"资源: {t['资源']}")
                cols[3].text(f"剩余: {t['剩余']}")
                cols[4].text(f"签发人: {t['签发人']}")
                if st.button("吊销", key=f"revoke_{t['token_raw']}"):
                    r.delete(f"cap:{t['token_raw']}")
                    st.success("已吊销 token")
                    st.rerun()
    else:
        st.info("当前没有有效的 capability token。")

    st.divider()
    st.subheader("签发新 Token")

    token_col1, token_col2, token_col3, token_col4 = st.columns(4)
    with token_col1:
        token_agent = st.selectbox("Agent", list(KNOWN_AGENTS.keys()), key="new_token_agent")
    with token_col2:
        token_action = st.selectbox("操作", AVAILABLE_ACTIONS, key="new_token_action")
    with token_col3:
        token_ttl = st.number_input("有效期（秒）", min_value=30, max_value=3600, value=300, step=30, key="new_token_ttl")
    with token_col4:
        st.write("")
        if st.button("签发 Token", type="primary"):
            from agent_permissions.capability import issue as issue_cap
            token = issue_cap(token_agent, token_action, "", token_ttl, "dashboard")
            st.success(f"已签发：`{token}`")
            st.info(f"有效期 {token_ttl} 秒，对话时将此 token 发送给 Agent 即可授权。")
            st.rerun()

# ═══════════════════════════════════════════════════════════
# Tab 3: 实时操作流（第二优先级）
# ═══════════════════════════════════════════════════════════

with tab3:
    st.subheader("📡 实时操作监控")
    st.caption("点击「立即刷新」或勾选「自动刷新」查看最新记录")

    auto_refresh = st.checkbox("自动刷新（每 3 秒重新加载页面）", value=False)
    manual = st.button("立即刷新")

    if manual:
        st.rerun()

    render_live_events()

    if auto_refresh:
        time.sleep(3)
        st.rerun()

# ═══════════════════════════════════════════════════════════
# Tab 4: 权限规则编辑（第三优先级）
# ═══════════════════════════════════════════════════════════

with tab4:
    st.subheader("✏️ 角色权限规则编辑")
    st.caption("可视化编辑角色的 allowed/denied 操作，修改后实时生效。修改后建议重启 Agent 实例以加载最新规则。")

    all_actions = [a.name for a in list_actions()] if list_actions() else AVAILABLE_ACTIONS

    edit_col1, edit_col2 = st.columns(2)

    for role_name in [KNOWN_AGENTS[aid] for aid in KNOWN_AGENTS]:
        role = get_role(role_name)
        if not role:
            continue

        with edit_col1 if role_name == "RetrievalAgent" else edit_col2:
            with st.container(border=True):
                st.markdown(f"**{role_name}**")

                # 允许的操作（多选框）
                st.markdown("**允许的操作**")
                new_allowed = set()
                for act in all_actions:
                    desc = ACTION_DESCRIPTIONS.get(act, "")
                    checked = st.checkbox(
                        f"{act} — {desc}",
                        value=act in role.allowed_actions,
                        key=f"allowed_{role_name}_{act}",
                    )
                    if checked:
                        new_allowed.add(act)

                # 禁止的操作（多选框）
                st.markdown("**禁止的操作**")
                new_denied = set()
                for act in all_actions:
                    desc = ACTION_DESCRIPTIONS.get(act, "")
                    checked = st.checkbox(
                        f"{act} — {desc}",
                        value=act in role.denied_actions,
                        key=f"denied_{role_name}_{act}",
                    )
                    if checked:
                        new_denied.add(act)

                # 保存按钮
                if st.button(f"保存 {role_name} 规则", key=f"save_{role_name}"):
                    updated_role = Role(
                        name=role_name,
                        allowed_actions=new_allowed,
                        denied_actions=new_denied,
                    )
                    save_role(updated_role)
                    st.success(f"✅ {role_name} 权限规则已更新")
                    st.info("请重启 Agent 实例以加载最新规则")

# ═══════════════════════════════════════════════════════════
# Tab 5: 操作统计（第三优先级）
# ═══════════════════════════════════════════════════════════

with tab5:
    st.subheader("📈 操作统计分析")

    # 获取全量日志
    all_events = query_all(count=500)

    if all_events:
        import plotly.graph_objects as go
        import plotly.express as px
        import pandas as pd

        # ── 饼图：允许 vs 拒绝比例 ──
        result_counts = Counter(e.get("result", "unknown") for e in all_events)
        result_labels = {"allowed": "允许", "denied": "拒绝", "frozen": "冻结"}
        pie_fig = go.Figure(data=[go.Pie(
            labels=[result_labels.get(k, k) for k in result_counts.keys()],
            values=list(result_counts.values()),
            hole=0.4,
        )])
        pie_fig.update_layout(title="操作结果分布", height=350)
        st.plotly_chart(pie_fig, use_container_width=True)

        st.divider()

        # ── 柱状图：各 Agent 的操作次数 ──
        agent_counts = Counter(e.get("agent_id", "unknown") for e in all_events)
        bar_fig = px.bar(
            x=list(agent_counts.keys()),
            y=list(agent_counts.values()),
            labels={"x": "Agent", "y": "操作次数"},
            color=list(agent_counts.keys()),
        )
        bar_fig.update_layout(title="各 Agent 操作次数", showlegend=False, height=350)
        st.plotly_chart(bar_fig, use_container_width=True)

        st.divider()

        # ── 堆叠柱状图：按操作类型分类 ─
        action_agent_counts = {}
        for e in all_events:
            action = e.get("action", "unknown")
            agent = e.get("agent_id", "unknown")
            action_agent_counts.setdefault(action, {})
            action_agent_counts[action][agent] = action_agent_counts[action].get(agent, 0) + 1

        rows = []
        for action, agents in action_agent_counts.items():
            for agent, count in agents.items():
                rows.append({"操作": action, "Agent": agent, "次数": count})
        if rows:
            df = pd.DataFrame(rows)
            stack_fig = px.bar(
                df, x="操作", y="次数", color="Agent",
                labels={"操作": "操作类型", "次数": "次数"},
                barmode="stack",
            )
            stack_fig.update_layout(title="各操作类型分布", height=350)
            st.plotly_chart(stack_fig, use_container_width=True)

        st.divider()

        # ─ 按操作类型统计明细 ──
        st.subheader("操作类型明细")
        action_result_counts = {}
        for e in all_events:
            action = e.get("action", "unknown")
            result = e.get("result", "unknown")
            action_result_counts.setdefault(action, {"allowed": 0, "denied": 0, "frozen": 0})
            action_result_counts[action][result] += 1

        summary_data = []
        for action, counts in action_result_counts.items():
            total = sum(counts.values())
            summary_data.append({
                "操作类型": action,
                "总次数": total,
                "✅ 允许": counts.get("allowed", 0),
                " 拒绝": counts.get("denied", 0),
                "🔒 冻结": counts.get("frozen", 0),
                "通过率": f"{counts.get('allowed', 0) / total * 100:.1f}%" if total else "N/A",
            })

        st.dataframe(summary_data, use_container_width=True, hide_index=True)
    else:
        st.info("暂无操作记录，先与 Agent 对话后再来查看统计。")