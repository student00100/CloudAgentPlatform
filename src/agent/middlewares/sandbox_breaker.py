"""沙箱熔断中间件 — 连续错误超阈值 → 跳转到 end。"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from langchain.agents.middleware import AgentMiddleware, AgentState, hook_config
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langgraph.runtime import Runtime

logger = logging.getLogger(__name__)
THRESHOLD = 2
MARKER = "SandboxCircuitBreaker"
_KEYWORDS = ["SandboxError", "ConnectionError", "TimeoutError", "sandbox", "沙箱", "不可达", "超时", "连接"]


def _is_sandbox_error(text: str) -> bool:
    text_lower = text.lower()
    return any(kw.lower() in text_lower for kw in _KEYWORDS)


def _count_errors(messages: Sequence[BaseMessage]) -> int:
    count = 0
    for msg in reversed(messages):
        if isinstance(msg, ToolMessage):
            content = str(msg.content) if not isinstance(msg.content, list) else " ".join(
                b.get("text", "") if isinstance(b, dict) else str(b) for b in msg.content
            )
            if getattr(msg, "status", None) == "error" and _is_sandbox_error(content):
                count += 1
                continue
            break
        elif isinstance(msg, AIMessage) and MARKER in str(getattr(msg, "content", "")):
            return 0
        elif getattr(msg, "type", "") in {"human", "system"}:
            break
    return count


class SandboxCircuitBreakerMiddleware(AgentMiddleware):
    state_schema = AgentState

    def __init__(self, threshold: int = THRESHOLD):
        super().__init__()
        self.threshold = threshold

    @hook_config(can_jump_to=["end"])
    def before_model(self, state: AgentState, runtime: Runtime) -> dict | None:
        count = _count_errors(state.get("messages", []))
        if count <= self.threshold:
            return None
        logger.warning("沙箱熔断: 连续 %d 次错误", count)
        return {"jump_to": "end", "messages": [AIMessage(content=f"{MARKER}: 连续 {count} 次沙箱操作失败，已熔断。")]}

    @hook_config(can_jump_to=["end"])
    async def abefore_model(self, state: AgentState, runtime: Runtime) -> dict | None:
        return self.before_model(state, runtime)
