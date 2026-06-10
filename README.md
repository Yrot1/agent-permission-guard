# AI Agent 权限控制系统

一个面向多 Agent 系统的权限控制框架，支持 RBAC + Capability 混合权限模型、即时冻结机制和完整审计日志。

## 架构概览

采用**三层防御模型**：

| 层级 | 职责 | 核心组件 |
|------|------|----------|
| 策略层 | 定义"谁能做什么" | 角色权限规则 + Capability Token |
| 执行层 | 拦截每次操作，实时检查权限 | PermissionGuard（4层检查） |
| 审计层 | 记录所有操作（含被拒绝的） | Redis Stream + JSONL 文件 |

![架构图](diagrams/图_1_整体系统架构_三层防御模型.png)

## 核心特性

### 1. RBAC + Capability 混合权限模型

- **RBAC**：Agent 绑定角色（如 RetrievalAgent、AdminAgent），角色定义 allowed/denied 操作列表
- **Capability Token**：中/高风险操作（写数据、删除数据）需额外签发临时授权令牌，Redis SETEX 实现，TTL 自动过期
- **操作分级**：READ（低风险）/ WRITE（中风险）/ IRREVERSIBLE（高风险不可逆）

### 2. 即时冻结机制（<1 秒生效）

- **内存通道**：Python dict O(1) 查询，即时生效
- **Redis 通道**：持久化标记，重启后恢复
- **PubSub 广播**：多实例部署时所有节点同步
- 先写 Redis 再写内存，保证任何情况下状态一致

### 3. 完整审计日志

- Redis Stream 存储（append-only，不可修改）
- 同时写入 `logs/audit.log` 文件（JSONL 格式）
- 被拒绝的操作同样记录，发现攻击模式
- Web 面板支持过滤、统计图表

### 4. 真正的 AI Agent 操作数据库

- 基于 LangChain + 智谱 AI GLM-4 构建
- Agent 通过自然语言与用户交互，LLM 自主决定 SQL 操作
- 所有 SQL 执行经过 PermissionGuard 检查，Agent 无法绕过
- 连接真实 MySQL 数据库（ds_data 库）

## 技术栈

- **Python 3.12**
- **Redis 5.x** — 权限存储、冻结标记、能力令牌、审计日志
- **MySQL 8.x** — 业务数据库（ds_data）
- **LangChain 1.2.x** — Agent 框架
- **智谱 AI GLM-4** — LLM 模型（OpenAI 兼容接口）
- **SQLAlchemy** — 数据库连接
- **Streamlit** — Web 控制面板
- **Plotly** — 统计图表

## 项目结构

```
RBAC_Capabiliby/
── README.md
├── .env                              # 环境变量配置
├── requirements.txt                  # 全局依赖（已移至 agent_permissions/）
├── diagrams/                         # 架构图（7 张 PNG）
│   ├── 图_1_整体系统架构_三层防御模型.png
│   ├── 图_2_权限模型_RBAC_Capability_混合.png
│   ├── 图_3_冻结机制_双通道设计.png
│   ├── 图_4_审计日志系统.png
│   ├── 图_5_完整请求处理流程_核心数据流.png
│   ├── 图_6_系统组件关系_类图.png
│   └── 图_7_部署架构_多实例场景.png
│
└── agent_permissions/                # 核心代码
    ├── __init__.py
    ├── models.py                     # 数据模型（Agent/Role/Action/AuditEvent/RiskLevel）
    ├── redis_client.py               # Redis 连接管理（单例）
    ├── db_client.py                  # MySQL 连接（SQLAlchemy）
    ├── permission_store.py           # 角色权限 CRUD（Redis HSET）
    ├── capability.py                 # 能力令牌签发/验证（SETEX + TTL）
    ├── freeze_manager.py             # 双通道冻结/解冻（SET + PubSub）
    ├── audit_logger.py               # 审计日志（Redis Stream + 文件双写）
    ├── guard.py                      # 权限守卫核心（4 层检查流程）
    ├── sql_tools.py                  # 带权限检查的 LangChain SQL 工具
    ├── agent_factory.py              # LangChain Agent 创建
    ├── demo.py                       # 交互式 REPL 演示脚本
    ├── dashboard.py                  # Streamlit Web 控制面板
    ├── requirements.txt               # 项目依赖
    ── .env.example                  # 配置示例
```

## 快速开始

### 前置条件

1. **Redis** 运行在 `localhost:6379`
2. **MySQL** 运行在 `localhost:3306`，包含 `ds_data` 库（含 order_info、user_info、sku_info 等表）
3. **智谱 AI API Key**（在 `.env` 中配置）

### 安装依赖

```bash
cd agent_permissions
pip install -r requirements.txt
```

### 配置环境变量

编辑项目根目录的 `.env` 文件：

```env
# Redis 连接配置
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0

# MySQL 连接配置
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=root
MYSQL_DB=ds_data

# 智谱 AI API（OpenAI 兼容接口）
ZHIPUAI_API_KEY=your_api_key
OPENAI_API_BASE=https://open.bigmodel.cn/api/paas/v4
CHAT_MODEL_NAME=glm-4.5-air
```

### 运行方式

#### 方式一：交互式 REPL（与 Agent 对话）

```bash
cd agent_permissions
python demo.py
```

可用命令：
- 直接输入文字 → 与 Agent 对话
- `switch <agent_id>` → 切换 Agent
- `freeze <agent_id>` → 冻结 Agent
- `unfreeze <agent_id>` → 解冻 Agent
- `token <agent_id> <action> [resource] [ttl]` → 签发 capability token
- `logs [count]` → 查看审计日志
- `list_agents` → 列出可用 Agent
- `exit` → 退出

#### 方式二：Web 控制面板

```bash
cd agent_permissions
streamlit run dashboard.py
```

浏览器访问 `http://localhost:8501`，提供：
- 审计日志表格（过滤、排序）
- Agent 状态管理（冻结/解冻按钮）
- Capability Token 管理（签发/吊销）
- 实时操作流（每 3 秒自动刷新）
- 角色权限规则编辑（可视化修改）
- 操作统计图表（饼图、柱状图、通过率）

## 权限检查流程

每次 Agent 操作经过 4 层检查：

```
第 1 层：冻结检查    → Agent 被冻结？→ 直接拒绝（最高优先级）
第 2 层：操作定义     → 操作存在吗？风险等级是什么？
第 3 层：角色权限     → denied 列表有？→ 拒绝
                       allowed 列表有？→ 继续
                       都没有？→ 拒绝
第 4 层：Capability   → 写/删除操作 → 需要 token 验证
                       只读操作   → 跳过
```

## 数据流示例

```
用户："帮我查一下 user_info 有多少记录"
  │
  ▼
LangChain Agent 决定调用 sql_query 工具
  │
  ▼
sql_query 工具调用 check(agent, "read_data", resource=SQL)
  │
  ▼
guard.py 4 层检查 → ALLOWED
  │
  ▼
写入审计日志（Redis Stream + 文件）
  │
  ▼
db_client 执行 SELECT COUNT(*) FROM user_info
  │
  ▼
用户看到：查询成功，返回 250000 行
```

## 设计决策说明

| 决策 | 选择 | 为什么 |
|------|------|--------|
| 权限模型 | RBAC + Capability 混合 | RBAC 管静态规则，Capability 管临时授权 |
| 操作分级 | read/write/irreversible | 不是所有操作风险一样，分级才能精细化控制 |
| 冻结实现 | 内存 + Redis + PubSub | 即时生效 + 持久化 + 多实例同步 |
| 审计日志 | Redis Stream + 文件双写 | 查询快 + 永久存储，append-only 防篡改 |
| 工具封装 | SQL 操作包在 LangChain Tool 里 | Agent 无法绕过权限检查 |
| Guard 集中化 | 所有操作过同一个 check() | 统一管控，规则变更只改一处 |

## 架构图

- [整体系统架构](diagrams/图_1_整体系统架构_三层防御模型.png)
- [权限模型](diagrams/图_2_权限模型_RBAC_Capability_混合.png)
- [冻结机制](diagrams/图_3_冻结机制_双通道设计.png)
- [审计日志系统](diagrams/图_4_审计日志系统.png)
- [完整请求处理流程](diagrams/图_5_完整请求处理流程_核心数据流.png)
- [系统组件关系](diagrams/图_6_系统组件关系_类图.png)
- [部署架构](diagrams/图_7_部署架构_多实例场景.png)

## 许可证

MIT
