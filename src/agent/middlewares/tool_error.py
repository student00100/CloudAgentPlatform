"""工具错误捕获中间件 — 异常转 ToolMessage(status="error")。"""
from __future__ import annotations

import logging
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage

logger = logging.getLogger(__name__)


class ToolErrorMiddleware(AgentMiddleware):
    """包裹工具调用，单工具异常不中断 Agent。"""

    def wrap_tool_call(self, tool_call: dict, handler, **kwargs) -> Any:
        try:
            return handler(tool_call, **kwargs)
        except Exception as e:
            logger.warning(f"工具 {tool_call.get('name', 'unknown')} 执行失败: {e}")
            return ToolMessage(
                content=f"工具执行失败: {str(e)}",
                tool_call_id=tool_call["id"],
                status="error",
            )

    async def awrap_tool_call(self, tool_call: dict, handler, **kwargs) -> Any:
        try:
            return await handler(tool_call, **kwargs)
        except Exception as e:
            logger.warning(f"工具 {tool_call.get('name', 'unknown')} 执行失败: {e}")
            return ToolMessage(
                content=f"工具执行失败: {str(e)}",
                tool_call_id=tool_call["id"],
                status="error",
            )
