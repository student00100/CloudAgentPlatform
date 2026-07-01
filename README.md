# Cloud Agent Platform

云端自主 Agent 运行平台。用户提交自然语言任务后，平台在隔离沙箱中启动 Agent，自主调用 LLM 推理、使用工具、循环迭代直到任务完成，最终返回结果。

---

## 目录

- [核心能力](#核心能力)
- [项目架构](#项目架构)
- [技术栈](#技术栈)
- [环境准备与运行](#环境准备与运行)
- [项目结构](#项目结构)
- [核心模块详解](#核心模块详解)
- [配置说明](#配置说明)
- [API 端点](#api-端点)

---

## 核心能力

| 能力 | 实现方式 | 说明 |
|------|---------|------|
| **代码仓库分析** | `git clone` + Python 脚本 | 浅克隆到沙箱 → 浏览结构 → 扫描 TODO/FIXME/HACK |
| **火车票查询** | MCP + 子 Agent | 魔塔社区 MCP 提供工具，通过 HITL 中断补充缺失信息 |
| **报告生成** | 子 Agent + 图表 | 26 种可视化图表（柱/线/饼/雷达/地图等） |
| **联网搜索** | 智谱 AI 搜狗搜索 | 通用知识、行业资讯、最新信息 |
| **技能管理** | 下载/创建/测试/分配 | ZIP 下载解压 → 沙箱验证 → StoreBackend 持久化 |
| **长期记忆** | StoreBackend + YAML | per-user 偏好文件，跨会话保留语言/格式/历史任务 |

### 典型对话示例

```
用户: 读取 https://github.com/xxx/demo，找出所有 TODO，查一下明天北京到上海的火车，最后生成一份综合报告

Agent: [制定计划]
  1. git clone 仓库 → 搜索 TODO → 找到 12 条
  2. 委派 train-ticket-agent → 补全缺失信息(日期) → 查询车次
  3. 委派 report-generator → 生成 /output/report.md
```

---

## 项目架构

### 整体架构图

```
┌──────────────────────────────────────────────────┐
│                    Vue 3 前端 (:3000)              │
│  App.vue → Sidebar / ChatArea / InputArea         │
│  chat.js (SSE 流式) + history.js (会话 CRUD)       │
└──────────────────────┬───────────────────────────┘
                       │ SSE + REST
┌──────────────────────▼───────────────────────────┐
│             FastAPI 网关 (:8090)                   │
│  web_main.py → lifespan → 路由注册                │
│  ├── /api/chat/stream     SSE 流式对话             │
│  ├── /api/chat/{id}/resume  中断恢复               │
│  └── /api/history         会话 CRUD               │
└──────────────────────┬───────────────────────────┘
                       │
┌──────────────────────▼───────────────────────────┐
│              AgentLoader (单例)                    │
│  initialize() → MongoDB + 预计算 + 预热沙箱        │
│  create_agent_for_task() → per-task agent graph   │
│  save/load display_messages → MongoDB             │
└──────────────────────┬───────────────────────────┘
                       │
┌──────────────────────▼───────────────────────────┐
│           主 Agent (Coordinator)                   │
│                                                   │
│  工具: web_search, get_current_time, assign_skill │
│  中间件栈 (7 层)                                   │
│  ┌─────────────────────────────────────────────┐ │
│  │ 1. SandboxHealth    → 健康检查 + 自动恢复     │ │
│  │ 2. ToolError        → 异常 → ToolMessage     │ │
│  │ 3. ContextInjection → 注入 user_id + 偏好路径 │ │
│  │ 4. SkillsSync       → 本地技能 → 沙箱同步     │ │
│  │ 5. SkillsRestore    → StoreBackend → 沙箱恢复 │ │
│  │ 6. CircuitBreaker   → 连续错误 ≥2 → 熔断      │ │
│  │ 7. CallLimits       → 模型≤50 / 工具≤200      │ │
│  └─────────────────────────────────────────────┘ │
│                                                   │
│  子 Agent:                                        │
│  ├── train-ticket-agent  (火车票查询)              │
│  └── report-generator    (报告生成)               │
└──────────────────────┬───────────────────────────┘
                       │
         ┌─────────────┼─────────────┐
         ▼             ▼             ▼
┌────────────┐ ┌───────────┐ ┌──────────────┐
│ MongoDB     │ │OpenSandbox│ │ MCP Servers   │
│ checkpoint  │ │  per-task │ │  analysis     │
│ session msg │ │ 隔离容器  │ │  train-ticket │
└────────────┘ └───────────┘ └──────────────┘
```

### 数据流

```
用户发送消息
    │
    ▼
POST /api/chat/stream  {message, thread_id, user_id}
    │
    ▼
agent_loader.create_agent_for_task(thread_id)
    ├── sandbox_manager.ensure_sandbox_for_task() → per-task 沙箱
    └── create_main_agent(config, sandbox, precomputed) → agent graph
    │
    ▼
agent.astream() → SSE 事件流
    ├── token       → AI 文本片段 (逐字渲染)
    ├── tool_start  → 工具开始调用
    ├── tool_args   → 工具参数
    ├── tool_result → 工具执行结果
    ├── tool_end    → 工具调用结束
    ├── interrupt   → HITL 中断 (数据补充 / 审批)
    ├── done        → 流正常结束
    └── error       → 异常
    │
    ▼
display_messages → MongoDB (session_display_messages 集合)
    │
    ▼
前端 GET /api/history → 侧边栏会话列表
```

### 沙箱生命周期（五状态）

```
启动时:
  pre_warm() → 创建预热沙箱 → _warm_reserve

请求时:
  ensure_sandbox_for_task(thread_id):
    1. 内存缓存命中 → ping → 健康则返回 (< 0.1s)
    2. 认领预热沙箱 → 绑定 thread_id → 异步补充预热
    3. MongoDB 重连 → 查找 sandbox_id → connect → ping
    4. 全新创建 → setup_sandbox() → venv + pip install
    5. 故障重建 → 旧沙箱不可达 → replace_backend 热替换
```

---

## 技术栈

| 层次 | 技术 |
|------|------|
| **Agent 框架** | LangGraph 1.x, DeepAgents 0.4.x, LangChain 1.x |
| **后端** | Python 3.10+, FastAPI, Uvicorn, SSE |
| **前端** | Vue 3 (Composition API), Vite 5, Axios, markdown-it, highlight.js |
| **AI 模型** | DeepSeek v4 Pro（主推理）, DeepSeek v4 Flash（摘要）, 智谱 GLM-5.2（备用） |
| **MCP 协议** | FastMCP, langchain-mcp-adapters, MultiServerMCPClient |
| **沙箱** | OpenSandbox（阿里开源，per-task 容器隔离） |
| **数据库** | MongoDB（checkpoint 持久化 + 沙箱注册表 + 会话消息） |
| **外部能力** | 智谱 AI 搜狗搜索, 魔塔社区可视化 MCP（26 种图表） |

---

## 环境准备与运行

### 1. 前置依赖

| 依赖 | 版本 | 说明 |
|------|------|------|
| Python | 3.10 - 3.12 | |
| Node.js | 18+ | 前端构建 |
| MongoDB | 4.0+ | Checkpointer + 会话消息 |
| OpenSandbox | 已部署 | 阿里云容器服务 |

opensandbox参照以下进行部署：

- 安装python环境

```
#创建 python环境
conda create --name sandbox python=3.11
 
#切换python环境
conda activate sandbox
```

- 安装依赖-Code Interpreter SDK

```
pip install opensandbox-code-interpreter
```

- 安装 Opensandbox-Server

```
pip install opensandbox-server
```

- 配置 Opensandbox-Server

```
opensandbox-server init-config ~/.sandbox.toml --example docker-zh


编辑： vi.sandbox.xml

把ip改成linux节点ip:
```

![img](https://my.feishu.cn/space/api/box/stream/download/asynccode/?code=ZTI5OTQ0OTVlNzI0MzQyMTM0NWY0ZThhOWFhZWU4ZWJfUW5zT085OFl0dHEwajB2RzMxVDUzWHZjMXNnWXR1elZfVG9rZW46VjIyRmJUYlJTb1p5VU94UE11dWNkb3RLbjJiXzE3ODI4MzM0ODU6MTc4MjgzNzA4NV9WNA&add_watermark=true&scene_type=CCM)

![img](https://my.feishu.cn/space/api/box/stream/download/asynccode/?code=NDM0MzZlMTQzZTg0MzQxNDBlZDBhY2NjYzYxODBlNDlfSlQzVzN1M1MyMXBJbElMSE1Wek52QkVvcndIbGIwckVfVG9rZW46VGY5aWJmSzZFb3BiZ1B4OGwyMWM2TjJubjJnXzE3ODI4MzM0ODU6MTc4MjgzNzA4NV9WNA&add_watermark=true&scene_type=CCM)

- 启动 Opensandbox-Server

```
opensandbox-server
 
# 新开窗口Show help，查看帮助命令
opensandbox-server -h
```

- window本地测试sandbox是否正常可以连接

```
浏览器输入：http://192.168.1.100:8080/health ,可以看到{"status":"healthy"}就为正常。
```

- 手动拉取镜像

```
docker pull sandbox-registry.cn-zhangjiakou.cr.aliyuncs.com/opensandbox/code-interpreter:v1.0.2
```



### 2. 克隆并安装

```bash
git clone <repo-url>
cd CloudAgentPlatform

# Python 虚拟环境
python -m venv .venv
source .venv/bin/activate   # Linux/Mac
# .venv\Scripts\activate    # Windows

# Python 依赖
pip install -r requirements.txt

# 前端依赖
cd frontend && npm install && cd ..
```

### 3. 配置 .env

复制 `.env.example` 并重命名为 `.env`，然后编辑填写你的 API Key：

```bash
cp .env.example .env
```

编辑项目根目录 `.env`，填入 `DEEPSEEK_API_KEY` 和 `ZHIPU_API_KEY`：

```bash
# 必填 — AI 模型（替换为你的 Key）
DEEPSEEK_API_KEY=sk-your-deepseek-api-key
DEEPSEEK_BASE_URL=https://api.deepseek.com
ZHIPU_API_KEY=your-zhipu-api-key   # web_search 使用

# 必填 — 基础设施
OPENSANDBOX_DOMAIN=http://your-sandbox-server:8080
MONGODB_URI=mongodb://root:123456@39.100.100.28:27017/?authSource=admin
MONGODB_DB_NAME=cloud_agent_db

# 可选 — MCP（不填也能启动，功能受限）
MCP_ANALYSIS_URL=https://mcp.api-inference.modelscope.net/3fe4efb2b3b547/mcp
MCP_TRAIN_TICKET_URL=https://mcp.api-inference.modelscope.net/c7086ddf766946/mcp
```

### 4. 启动

```bash
# 一键启动（推荐）
python start_web.py

# 或分别启动
cd src && python -m uvicorn api_view.web_main:app --host 0.0.0.0 --port 8090 --reload
cd frontend && npm run dev
```

前端 `http://localhost:3000`，后端 `http://localhost:8090`，API 文档 `http://localhost:8090/docs`。

注意，启动后要等待5分钟左右，等待控制台显示 INFO:     Application startup complete. 后方可访问

### 5. 验证

```bash
curl http://localhost:8090/health
# → {"status":"healthy","service":"Cloud Agent Platform","version":"1.0.0"}
```

启动日志关键行：

```
[AgentLoader] MongoDB 连接已建立
[MCP] 魔塔社区工具: 27 个
预热沙箱就绪: sandbox-xxx
[AgentLoader] 初始化完成（沙箱已就绪）
DeepAgent Chat API 启动成功!
```

---

## 项目结构

```
CloudAgentPlatform/
├── .env                        # 环境变量（API Key + 数据库 + MCP URL）
├── pyproject.toml              # Python 项目元数据
├── langgraph.json              # LangGraph CLI 配置
├── requirements.txt            # Python 依赖
├── start_web.py                # 一键启动脚本
│
├── src/
│   ├── agent/                  # Agent 核心
│   │   ├── config.py           # 全局配置（模型、沙箱、路径、数据库）
│   │   ├── env_utils.py        # 环境变量加载
│   │   ├── schema.py           # Pydantic 数据模型（请求/响应/SSE事件）
│   │   ├── log_utils.py        # 日志配置
│   │   ├── main_agent.py       # ★ Graph Factory：预计算 + per-task agent 创建
│   │   │
│   │   ├── memory/             # Agent 行为准则
│   │   │   ├── AGENTS.md       # 沙箱内只读行为手册
│   │   │   └── prompts.py      # system_prompt（主 Agent）
│   │   │
│   │   ├── backends/           # 沙箱后端
│   │   │   ├── sandbox_proxy.py     # SandboxBackendProxy（热替换代理）
│   │   │   ├── sandbox_manager.py   # Per-task 五状态沙箱生命周期
│   │   │   ├── sandbox_setup.py     # 沙箱创建 + venv + 技能播种
│   │   │   └── custom_opensandbox.py # OpenSandbox 后端封装
│   │   │
│   │   ├── middlewares/        # Agent 中间件栈
│   │   │   ├── sandbox_health.py         # 沙箱健康检查 + 自动恢复
│   │   │   ├── tool_error.py             # 工具异常 → ToolMessage(error)
│   │   │   ├── context_injection.py      # 注入 user_id + 偏好路径
│   │   │   ├── skills_sync.py            # 本地技能 → 沙箱增量同步
│   │   │   ├── user_skills_restore.py    # StoreBackend → 沙箱恢复
│   │   │   └── sandbox_breaker.py        # 沙箱熔断器
│   │   │
│   │   ├── subagents/          # 子 Agent YAML 配置
│   │   │   ├── loader.py       # YAML → SubAgent dict 加载器
│   │   │   └── configs/
│   │   │       ├── train_ticket_agent.yaml   # 火车票查询
│   │   │       └── report_generator.yaml     # 报告生成
│   │   │
│   │   ├── tools/              # Agent 工具集
│   │   │   ├── mcp_client.py        # MultiServerMCPClient + 工具分组
│   │   │   ├── web_search.py        # 智谱 AI 搜狗搜索
│   │   │   ├── chart_generator.py   # 26 图表合并（generate_visualization）
│   │   │   ├── hitl_tools.py        # HITL 中断工具（request_missing_info）
│   │   │   ├── time_tools.py        # 获取当前时间
│   │   │   ├── assign_skill.py      # 技能分配 + StoreBackend 持久化
│   │   │   └── download_sandbox_file.py  # 沙箱文件下载
│   │   │
│   │   └── skills/             # 技能文件（自动播种到沙箱）
│   │       ├── code-explorer/
│   │       │   └── scan_todos.py    # TODO 扫描脚本
│   │       ├── report/
│   │       │   └── SKILL.md         # 报告生成指南
│   │       └── main/
│   │           └── skill-management/    # 技能生命周期管理
│   │               ├── SKILL.md
│   │               └── scripts/download_skill.py
│   │
│   ├── api_view/               # FastAPI Web 层
│   │   ├── web_main.py         # 应用入口 + lifespan + CORS
│   │   ├── web_config.py       # API 元数据 + 数据库连接配置
│   │   ├── agent_loader.py     # AgentLoader 单例（初始化 + 会话管理）
│   │   └── api/
│   │       ├── chat.py         # ★ SSE 流式对话 + 中断恢复 + 消息持久化
│   │       └── history.py      # 会话 CRUD（列表/消息/删除）
│   │
│   └── test/
│       └── agent_test.py       # 命令行交互式测试
│
└── frontend/                   # Vue 3 前端
    ├── index.html
    ├── package.json
    ├── vite.config.js          # Vite 配置（代理 /api → :8090）
    └── src/
        ├── main.js             # Vue 应用入口
        ├── App.vue             # ★ 根组件（会话/SSE/中断状态管理）
        ├── api/
        │   ├── chat.js         # SSE 流式客户端（fetch + ReadableStream）
        │   └── history.js      # 会话 CRUD API
        ├── components/
        │   ├── Sidebar.vue          # 侧边栏（会话列表 + 新建）
        │   ├── ChatArea.vue         # 空状态 / 消息列表
        │   ├── MessageItem.vue      # 用户/AI/工具 消息渲染
        │   ├── InputArea.vue        # 文本输入 + 发送/停止
        │   ├── InterruptBanner.vue  # HITL 中断横幅
        │   ├── MarkdownRenderer.vue # Markdown 渲染
        │   └── ToolCallPanel.vue    # 工具调用详情面板
        └── styles/
            └── main.css
```

---

## 核心模块详解

### 1. Graph Factory 模式 (`main_agent.py`)

启动时执行一次 `precompute_agent_context()`：
- 加载 MCP 工具（魔塔社区图表 + 火车票）
- 合并 26 种图表为统一入口 `generate_visualization`
- 加载子 Agent YAML 配置

每次请求执行 `create_main_agent()`：
- per-task 沙箱获取/创建
- CompositeBackend 组装（沙箱 + StoreBackend 记忆 + StoreBackend 技能）
- 工具链组装（MCP + 图表 + 搜索 + HITL + 技能 + 时间）
- 子 Agent 解析（YAML 工具名 → 实际工具对象）
- 中间件栈组装
- `create_deep_agent()` 创建 agent graph

### 2. 沙箱隔离 (`backends/`)

**SandboxBackendProxy**：代理模式，包装真实的沙箱对象。`replace_backend()` 实现热替换——底层容器故障后换新，代理引用不变，上层组件无感知。

**SandboxManager**：per-task 五状态生命周期——
1. 内存缓存命中（最快，< 0.1s）
2. 认领预热沙箱（启动时已创建好）
3. MongoDB 重连（跨进程恢复）
4. 全新创建（兜底）
5. 故障重建（Health 中间件触发）

**SandboxSetup**：沙箱初始化——创建容器 → 预建目录 → 播种技能文件 → 创建 Python venv → pip 安装 numpy/pandas/matplotlib/requests/beautifulsoup4。

### 3. 中间件栈 (`middlewares/`)

7 层，按执行顺序：

| # | 中间件 | 触发时机 | 作用 |
|---|--------|---------|------|
| 1 | SandboxHealth | 每个 step 前 | ping 沙箱 → 失败则自动重建 |
| 2 | ToolError | 工具调用时 | 异常 → ToolMessage(status="error") |
| 3 | ContextInjection | 对话开始前 | 注入 user_id + 偏好文件路径 |
| 4 | SkillsSync | 对话开始前 | 本地技能 → 沙箱 MD5 增量同步 |
| 5 | UserSkillsRestore | 对话开始前 | StoreBackend 持久化技能 → 沙箱恢复 |
| 6 | SandboxCircuitBreaker | 模型调用前 | 连续沙箱错误 ≥ 2 → jump_to=end 熔断 |
| 7 | Model/Tool CallLimit | 每次调用 | 模型 ≤ 50 次 / 工具 ≤ 200 次 |

### 4. 子 Agent 系统 (`subagents/`)

YAML 驱动：每个子 Agent 一个配置文件，声明 `name`、`description`、`tools`（字符串名列表）、`skills`、`system_prompt`。`loader.py` 启动时加载所有 YAML，运行时解析工具名到实际对象（前缀匹配）。

**train-ticket-agent**：火车票查询专家。配有多步校验流程——
1. 提取出发地/目的地/日期
2. 信息不完整 → `request_missing_info` → HITL 中断 → 用户补全
3. 站点模糊 → `query_stations` 确认
4. `search_trains` 查询 → 格式化返回

**report-generator**：报告生成专家。接收上游数据 → 组织 Markdown → 调用 `generate_visualization` 生成图表 → 写入 `/output/report_{timestamp}.md`。

### 5. 长期记忆系统

**存储机制**：`/memories/{user_id}/preferences.md` 路由到 StoreBackend（LangGraph Store），跨沙箱生命周期持久化。Agent 使用 `read_file`/`write_file` 操作，框架自动路由。

**偏好字段**：
```yaml
preferred_language: zh            # 语言偏好
preferred_output: markdown        # 输出格式
preferred_report_style: detailed  # 报告风格
recent_tasks: []                  # 最近任务（系统自动维护）
```

**自动更新**：ContextInjectionMiddleware 每次对话前注入偏好文件路径，Agent 主动读取。用户明确变更偏好时 Agent 更新对应字段。

### 6. 技能系统 (`skills/`)

完整生命周期：下载 ZIP → 解压校验 → 沙箱测试 → `assign_skill` 分配 → StoreBackend 持久化。

- `skills/main/skill-management/`：技能管理指南 + 下载脚本（纯标准库）
- `skills/code-explorer/scan_todos.py`：代码仓库 TODO 扫描
- `skills/report/SKILL.md`：报告生成指南

SkillsSyncMiddleware 本地增量同步，UserSkillsRestoreMiddleware 从 StoreBackend 恢复持久化技能。

### 7. MCP 集成 (`tools/mcp_client.py`)

MultiServerMCPClient 同时连接两个 MCP 服务器：
- `analysis`（魔塔社区）：26 种可视化 + 其他工具
- `train-ticket`：火车票查询（可选，未配置时自动跳过）

工具按前缀分组：`generate_*` → 图表工具 → `create_generate_chart_tool()` 合并为 `generate_visualization`。

### 8. Human-in-the-Loop

**数据补充层**：`request_missing_info` 工具调用 `langgraph.types.interrupt()` → Agent 暂停 → 前端弹出表单 → 用户填写 → `Command(resume=...)` 恢复执行。

**审批确认层**：子 Agent YAML 中配置 `interrupt_on` 规则 → 工具执行前触发 → 用户 approve/reject。

中断状态通过 MongoDB Checkpointer 持久化，服务重启后可恢复。

### 9. SSE 流式通信

`chat.py` 核心流程：
- `agent.astream(stream_mode=["messages", "values"], version="v2")`
- `values` 流：中断检测（`chunk.interrupts`）
- `messages` 流：token / tool_start / tool_args / tool_result / tool_end
- 工具 ID 用 LangChain 真实 `tool_call_id` 精确匹配，避免多工具并发时结果错位
- `display_messages` 累积完整消息 → 流结束后存 MongoDB

---

## API 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/health` | 健康检查 |
| GET | `/` | API 基本信息 |
| POST | `/api/chat/stream` | SSE 流式对话 |
| POST | `/api/chat/{thread_id}/resume` | 中断恢复 |
| GET | `/api/chat/{thread_id}` | 会话状态 |
| GET | `/api/history?user_id=&offset=&limit=` | 会话列表 |
| GET | `/api/history/{thread_id}/messages` | 会话消息 |
| DELETE | `/api/history/{thread_id}` | 删除会话 |

### SSE 事件类型

| type | 触发时机 | 关键字段 |
|------|---------|---------|
| `token` | AI 生成文本片段 | content, source |
| `tool_start` | 工具开始调用 | tool_call_id, tool_name, source |
| `tool_args` | 工具参数 | args, source |
| `tool_result` | 工具执行完成 | tool_name, text, images, source |
| `tool_end` | 工具调用结束 | tool_name, tool_call_id |
| `interrupt` | HITL 中断 | interrupt_type, missing_fields, collected_data |
| `done` | 流正常结束 | thread_id, content |
| `error` | 异常 | message |
