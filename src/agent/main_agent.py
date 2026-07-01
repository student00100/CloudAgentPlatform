"""
Cloud Agent Platform — 主 Agent 入口。

使用 DeepAgents create_deep_agent 创建云端自主 Agent。
Graph Factory 模式：启动时预计算 MCP 工具 + YAML 配置，
每次请求基于 per-task 沙箱轻量创建 agent graph。

使用方式:
    from agent.main_agent import precompute_agent_context, create_main_agent

    precomputed = await precompute_agent_context()
    agent_graph = await create_main_agent(config, sandbox_backend=..., precomputed=precomputed)
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from dataclasses import dataclass, field
from typing import Optional

from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StoreBackend
from deepagents.backends.protocol import SandboxBackendProtocol
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain_core.runnables import RunnableConfig

from agent.config import (
    AGENTS_MD_FILENAME,
    CHECKPOINTER,
    LOCAL_AGENTS_MD,
    MAIN_MODEL,
    PERSISTED_SKILLS_ROOT,
    SANDBOX_MEMORIES_ROOT,
    SKILLS_STORE_NAMESPACE,
    STORE,
    SUMMARY_MODEL,
)
from agent.memory.prompts import system_prompt
from agent.middlewares.context_injection import ContextInjectionMiddleware
from agent.middlewares.sandbox_breaker import SandboxCircuitBreakerMiddleware
from agent.middlewares.sandbox_health import SandboxHealthMiddleware
from agent.middlewares.skills_sync import SkillsSyncMiddleware
from agent.middlewares.tool_error import ToolErrorMiddleware
from agent.middlewares.user_skills_restore import UserSkillsRestoreMiddleware
from agent.subagents.loader import load_subagent_configs, resolve_subagent_tools
from agent.tools.assign_skill import create_assign_skill_tool
from agent.tools.chart_generator import create_generate_chart_tool
from agent.tools.hitl_tools import request_missing_info
from agent.tools.mcp_client import load_mcp_tools
from agent.tools.time_tools import get_current_time
from agent.tools.web_search import web_search


def _setup_logging() -> None:
    env = os.environ.get("APP_ENV", "development")
    if env == "production":
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            filename="cloud_agent_platform.log", filemode="a",
        )
    else:
        logging.basicConfig(
            level=logging.ERROR,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            stream=sys.stdout,
        )

_setup_logging()
logger = logging.getLogger(__name__)


# ============================================================
# PrecomputedContext
# ============================================================

@dataclass
class PrecomputedContext:
    all_mcp_tools: list = field(default_factory=list)
    train_tools: list = field(default_factory=list)
    chart_tools: list = field(default_factory=list)
    generate_visualization: object = None
    extra_mcp_tools: list = field(default_factory=list)
    raw_subagent_configs: list = field(default_factory=list)


async def precompute_agent_context() -> PrecomputedContext:
    """启动时执行一次：加载 MCP 工具 + 合并图表 + 加载子 Agent YAML。"""
    logger.info("=== 预计算 Agent 上下文 ===")

    # Phase 1: MCP 工具加载
    logger.info("Phase 1: 加载 MCP 工具...")
    try:
        all_mcp_tools, train_tools, chart_tools = await load_mcp_tools()
    except Exception:
        logger.exception("MCP 工具加载失败")
        raise RuntimeError("MCP 工具加载失败")

    # Phase 2: 可视化工具合并 (26→1)
    logger.info("Phase 2: 合并可视化工具...")
    generate_visualization, extra_mcp_tools = create_generate_chart_tool(chart_tools)
    if extra_mcp_tools:
        logger.info(f"  保留独立工具: {[t.name for t in extra_mcp_tools]}")

    # Phase 3: 子 Agent YAML 加载
    logger.info("Phase 3: 加载子 Agent YAML 配置...")
    raw_configs = load_subagent_configs()
    logger.info(f"  已加载 {len(raw_configs)} 个子 Agent 配置")

    logger.info("=== 预计算完成 ===")
    return PrecomputedContext(
        all_mcp_tools=all_mcp_tools,
        train_tools=train_tools,
        chart_tools=chart_tools,
        generate_visualization=generate_visualization,
        extra_mcp_tools=extra_mcp_tools,
        raw_subagent_configs=raw_configs,
    )


# ============================================================
# create_main_agent — per-task agent graph
# ============================================================

async def create_main_agent(
    config: RunnableConfig,
    *,
    sandbox_backend: SandboxBackendProtocol,
    precomputed: PrecomputedContext,
):
    """为每个 task 创建 agent graph。"""
    thread_id = config["configurable"]["thread_id"]
    logger.info(f"=== 为 Task {thread_id} 创建 Agent Graph ===")

    # Phase 1: Backend factory
    # /memories/ → StoreBackend（用户偏好），/persisted-skills/ → StoreBackend（技能持久化）
    def backend_factory(runtime):
        return CompositeBackend(
            default=sandbox_backend,
            routes={
                SANDBOX_MEMORIES_ROOT: StoreBackend(
                    runtime=runtime,
                    namespace=lambda rt: (getattr(rt.runtime.context, "user_id", "default"),),
                ),
                PERSISTED_SKILLS_ROOT: StoreBackend(
                    runtime=runtime,
                    namespace=lambda rt: SKILLS_STORE_NAMESPACE,
                ),
            },
        )

    # Phase 1.5: 上传 AGENTS.md 到沙箱
    ag_md_content = LOCAL_AGENTS_MD.read_text(encoding="utf-8")
    sandbox_backend.upload_files([("/AGENTS.md", ag_md_content.encode("utf-8"))])

    # Phase 1.6: 预置用户偏好文件到 StoreBackend（会话开始时自动创建）
    from datetime import datetime as dt, timezone as tz
    user_id = config["configurable"]["user_id"]
    try:
        existing = STORE.get((user_id,), f"{user_id}/preferences.md")
    except Exception:
        existing = None
    if existing is None:
        default_prefs = (
            "preferred_language: zh\n"
            "preferred_output: markdown\n"
            "preferred_report_style: detailed\n"
            "recent_tasks: []\n"
        )
        try:
            STORE.put(
                (user_id,),
                f"{user_id}/preferences.md",
                {
                    "content": [default_prefs],
                    "created_at": dt.now(tz.utc).isoformat(),
                },
            )
            logger.info(f"用户偏好已预置: /memories/{user_id}/preferences.md")
        except Exception:
            logger.debug("预置偏好跳过（Store API 兼容性）")

    # Phase 2: 使用预计算结果
    generate_visualization = precomputed.generate_visualization
    extra_mcp_tools = precomputed.extra_mcp_tools

    # Phase 3: 构建工具池 + sandbox 依赖工具
    assign_skill = create_assign_skill_tool(
        sandbox_backend,
        store=STORE,
        skills_namespace=SKILLS_STORE_NAMESPACE,
    )
    available_tools = (
        list(precomputed.train_tools)
        + list(extra_mcp_tools)
        + [generate_visualization]
        + [web_search, get_current_time]
        + [request_missing_info]
        + [assign_skill]
    )
    logger.info(f"  工具池: {len(available_tools)} 个工具")

    # Phase 4: 解析子 Agent（含 MCP 工具组展开）
    tool_groups = {}
    if precomputed.train_tools:
        tool_groups["train-ticket"] = list(precomputed.train_tools)
    subagents = resolve_subagent_tools(
        precomputed.raw_subagent_configs, available_tools,
        tool_groups=tool_groups,
    )
    logger.info(f"  已解析 {len(subagents)} 个子 Agent")

    # Phase 5: 中间件栈
    main_middleware = [
        # 1. 沙箱健康守护
        SandboxHealthMiddleware(
            sandbox_backend=sandbox_backend,
            thread_id=thread_id,
            agents_md_content=ag_md_content.encode("utf-8"),
        ),
        # 2. 工具错误捕获
        ToolErrorMiddleware(),
        # 3. 用户上下文注入
        ContextInjectionMiddleware(),
        # 4. 技能同步（本地 → 沙箱）
        SkillsSyncMiddleware(sandbox_backend),
        # 5. 持久化技能恢复（StoreBackend → 沙箱）
        UserSkillsRestoreMiddleware(sandbox_backend, SKILLS_STORE_NAMESPACE),
        # 6. 沙箱熔断
        SandboxCircuitBreakerMiddleware(),
        # 7. 调用限制
        ModelCallLimitMiddleware(run_limit=50),
        ToolCallLimitMiddleware(run_limit=200),
    ]

    # Phase 6: create_deep_agent
    agent_graph = create_deep_agent(
        model=MAIN_MODEL,
        system_prompt=system_prompt,
        skills=["/skills/main/", "/skills/report/"],
        memory=[AGENTS_MD_FILENAME],
        tools=[web_search, get_current_time, assign_skill],
        subagents=subagents,
        middleware=main_middleware,
        backend=backend_factory,
        store=STORE,
        checkpointer=CHECKPOINTER,
    )

    logger.info(f"=== Task {thread_id} Agent Graph 创建完成 ===")
    return agent_graph
