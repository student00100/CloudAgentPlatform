"""用户上下文注入中间件。"""
from __future__ import annotations

from typing import Any, Optional

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import SystemMessage


class ContextInjectionMiddleware(AgentMiddleware):
    """注入 user_id + thread_id + 偏好文件路径到消息列表。"""

    def before_agent(self, state, runtime) -> Optional[dict]:
        return None

    async def abefore_agent(self, state, runtime) -> Optional[dict]:
        ctx = getattr(runtime, "context", None)
        if ctx is None:
            return None
        thread_id = getattr(ctx, "thread_id", "unknown")
        user_id = getattr(ctx, "user_id", "default")

        notice = (
            f"[系统上下文]\n"
            f"thread_id: {thread_id}\n"
            f"user_id: {user_id}\n"
            f"工作目录: /workspace/\n"
            f"产出目录: /output/\n"
            f"用户偏好: /memories/{user_id}/preferences.md\n"
            f"\n请首先 read_file 读取用户偏好文件了解用户习惯。"
            f"如果文件不存在（新用户），使用 write_file 创建默认偏好文件：\n"
            f"preferred_language: zh\n"
            f"preferred_output: markdown\n"
            f"recent_tasks: []"
        )
        messages = list(state.get("messages", []))
        messages.append(SystemMessage(content=notice))
        return {"messages": messages}
