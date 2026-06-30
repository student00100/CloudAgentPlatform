"""MCP 工具客户端 — 连接多个 MCP Server，按分组筛选工具。"""
from typing import List, Tuple

from langchain_mcp_adapters.client import MultiServerMCPClient

from agent.env_utils import MCP_ANALYSIS_URL, MCP_TRAIN_TICKET_URL

# MCP Server 连接配置（URL 从 .env 读取）
def _build_config() -> dict:
    config = {}
    if MCP_ANALYSIS_URL:
        config["analysis"] = {
            "url": MCP_ANALYSIS_URL,
            "transport": "streamable_http",
        }
    if MCP_TRAIN_TICKET_URL:
        config["train-ticket"] = {
            "url": MCP_TRAIN_TICKET_URL,
            "transport": "streamable_http",
        }
    return config


# 工具分组规则
CHART_TOOL_PREFIXES = ("generate_",)


async def load_mcp_tools(
    server_config: dict | None = None,
) -> Tuple[List, List, List]:
    """连接 MCP Server，加载全部工具并分组。

    Returns:
        (all_tools, train_tools, chart_tools)
    """
    if server_config is None:
        server_config = _build_config()

    mcp_client = MultiServerMCPClient(server_config)

    # 火车票 MCP
    train_tools = []
    if "train-ticket" in server_config:
        try:
            train_tools = await mcp_client.get_tools(server_name="train-ticket")
            print(f"[MCP] 火车票工具: {len(train_tools)} 个")
        except Exception:
            print("[MCP] 火车票 MCP 连接失败（可能未配置），跳过")

    # 图表 MCP（魔塔社区）
    chart_tools = []
    analysis_tools = []
    if "analysis" in server_config:
        try:
            analysis_tools = await mcp_client.get_tools(server_name="analysis")
            print(f"[MCP] 魔塔社区工具: {len(analysis_tools)} 个")
        except Exception:
            print("[MCP] 魔塔社区 MCP 连接失败，跳过")

    # 按前缀分组图表工具
    chart_tools = [t for t in analysis_tools if t.name.startswith(CHART_TOOL_PREFIXES)]
    other_tools = [t for t in analysis_tools if not t.name.startswith(CHART_TOOL_PREFIXES)]

    all_tools = list(train_tools) + list(analysis_tools)
    print(
        f"[MCP] 工具分组完成: "
        f"火车票 {len(train_tools)} 个, "
        f"图表 {len(chart_tools)} 个, "
        f"其他 {len(other_tools)} 个"
    )
    return all_tools, train_tools, chart_tools
