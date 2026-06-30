"""沙箱健康检查 + 自动恢复中间件。"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from langchain.agents.middleware import AgentMiddleware

from agent.backends.sandbox_proxy import SandboxBackendProxy

logger = logging.getLogger(__name__)


class SandboxHealthMiddleware(AgentMiddleware):
    """每个 Agent step 前 ping 沙箱，不可用时自动重建。"""

    def __init__(self, *, sandbox_backend: SandboxBackendProxy, thread_id: str, agents_md_content: bytes) -> None:
        super().__init__()
        self._backend = sandbox_backend
        self._thread_id = thread_id
        self._agents_md = agents_md_content

    def before_agent(self, state, runtime) -> Optional[dict]:
        return None

    async def abefore_agent(self, state, runtime) -> Optional[dict]:
        try:
            await asyncio.to_thread(self._backend.execute, "echo ok")
            return None
        except Exception:
            logger.warning("沙箱无响应，触发自动恢复...")
            from agent.backends.sandbox_manager import recreate_sandbox
            await recreate_sandbox(self._thread_id)
            await asyncio.to_thread(self._backend.upload_files, [("/AGENTS.md", self._agents_md)])
            return None
