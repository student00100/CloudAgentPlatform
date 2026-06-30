"""
沙箱管理器 — Per-Task 沙箱生命周期管理 + 预热机制。

与 DeepAgentProject 区别：沙箱绑定到 task（session），而非 user。
每个 task 一个独立沙箱，task 内的多轮对话共享同一个沙箱。
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from pymongo import MongoClient

from agent.backends.sandbox_proxy import SandboxBackendProxy
from agent.config import SANDBOX_CONFIG

logger = logging.getLogger(__name__)

SANDBOX_COLLECTION = "sandbox_registry"

# ---- 全局状态 ----
SANDBOX_BACKENDS: dict[str, SandboxBackendProxy] = {}  # thread_id -> proxy
_warm_reserve: Optional[SandboxBackendProxy] = None
_warm_lock = asyncio.Lock()
_mongo_client: Optional[MongoClient] = None


def _collection():
    if _mongo_client is None:
        raise RuntimeError("沙箱管理器未初始化")
    from agent.config import MONGODB_DB_NAME
    return _mongo_client[MONGODB_DB_NAME][SANDBOX_COLLECTION]


async def initialize(mongo_client: MongoClient) -> None:
    global _mongo_client
    _mongo_client = mongo_client
    _collection().create_index("thread_id", unique=True)
    logger.info("Per-Task 沙箱管理器已初始化")


async def pre_warm() -> None:
    """启动时预热一个沙箱。"""
    global _warm_reserve
    try:
        from agent.backends.sandbox_setup import setup_sandbox
        sandbox_backend = await asyncio.to_thread(setup_sandbox, SANDBOX_CONFIG)
        _warm_reserve = SandboxBackendProxy(sandbox_backend)
        logger.info("预热沙箱就绪: %s", sandbox_backend.id)
    except Exception:
        logger.warning("预热沙箱失败", exc_info=True)
        _warm_reserve = None


async def ensure_sandbox_for_task(thread_id: str) -> SandboxBackendProxy:
    """获取或创建 task 的沙箱。"""
    # 内存缓存
    proxy = SANDBOX_BACKENDS.get(thread_id)
    if proxy is not None:
        try:
            await asyncio.to_thread(proxy.execute, "echo ok")
            return proxy
        except Exception:
            logger.warning("沙箱 %s 不可达，重建中...", proxy.id)
            return await _recreate_sandbox(thread_id, proxy)

    # 认领预热沙箱
    async with _warm_lock:
        global _warm_reserve
        if _warm_reserve is not None:
            proxy = _warm_reserve
            _warm_reserve = None
            SANDBOX_BACKENDS[thread_id] = proxy
            _collection().update_one(
                {"thread_id": thread_id},
                {"$set": {
                    "sandbox_id": proxy.id,
                    "updated_at": datetime.now(timezone.utc),
                    "created_at": datetime.now(timezone.utc),
                }},
                upsert=True,
            )
            asyncio.create_task(_replenish_warm())
            return proxy

    # MongoDB 重连
    doc = _collection().find_one({"thread_id": thread_id})
    if doc and doc.get("sandbox_id"):
        try:
            from agent.backends.sandbox_setup import setup_sandbox
            sandbox_backend = await asyncio.to_thread(
                setup_sandbox, SANDBOX_CONFIG, sandbox_id=doc["sandbox_id"],
            )
            await asyncio.to_thread(sandbox_backend.execute, "echo ok")
        except Exception:
            return await _create_sandbox(thread_id)
        proxy = SandboxBackendProxy(sandbox_backend)
        SANDBOX_BACKENDS[thread_id] = proxy
        return proxy

    # 新建
    return await _create_sandbox(thread_id)


async def ping_sandbox(thread_id: str) -> bool:
    proxy = SANDBOX_BACKENDS.get(thread_id)
    if proxy is None:
        return False
    try:
        await asyncio.to_thread(proxy.execute, "echo ok")
        return True
    except Exception:
        return False


async def recreate_sandbox(thread_id: str) -> SandboxBackendProxy:
    proxy = SANDBOX_BACKENDS.get(thread_id)
    return await _recreate_sandbox(thread_id, proxy)


async def cleanup_task(thread_id: str) -> None:
    proxy = SANDBOX_BACKENDS.pop(thread_id, None)
    if proxy is not None:
        try:
            from opensandbox import SandboxSync
            await asyncio.to_thread(SandboxSync.delete, proxy.id)
        except Exception:
            pass
    _collection().delete_one({"thread_id": thread_id})


async def shutdown() -> None:
    global _warm_reserve, _mongo_client
    for thread_id in list(SANDBOX_BACKENDS.keys()):
        await cleanup_task(thread_id)
    if _warm_reserve is not None:
        try:
            from opensandbox import SandboxSync
            await asyncio.to_thread(SandboxSync.delete, _warm_reserve.id)
        except Exception:
            pass
        _warm_reserve = None
    if _mongo_client is not None:
        _mongo_client.close()
        _mongo_client = None


async def _create_sandbox(thread_id: str) -> SandboxBackendProxy:
    from agent.backends.sandbox_setup import setup_sandbox
    sandbox_backend = await asyncio.to_thread(setup_sandbox, SANDBOX_CONFIG)
    proxy = SandboxBackendProxy(sandbox_backend)
    SANDBOX_BACKENDS[thread_id] = proxy
    _collection().update_one(
        {"thread_id": thread_id},
        {"$set": {
            "sandbox_id": sandbox_backend.id,
            "updated_at": datetime.now(timezone.utc),
            "created_at": datetime.now(timezone.utc),
        }},
        upsert=True,
    )
    return proxy


async def _recreate_sandbox(thread_id: str, existing: Optional[SandboxBackendProxy]) -> SandboxBackendProxy:
    from agent.backends.sandbox_setup import setup_sandbox
    sandbox_backend = await asyncio.to_thread(setup_sandbox, SANDBOX_CONFIG)
    if existing is not None:
        existing.replace_backend(sandbox_backend)
    else:
        existing = SandboxBackendProxy(sandbox_backend)
        SANDBOX_BACKENDS[thread_id] = existing
    old_doc = _collection().find_one({"thread_id": thread_id})
    if old_doc and old_doc.get("sandbox_id"):
        try:
            from opensandbox import SandboxSync
            await asyncio.to_thread(SandboxSync.delete, old_doc["sandbox_id"])
        except Exception:
            pass
    _collection().update_one(
        {"thread_id": thread_id},
        {"$set": {"sandbox_id": sandbox_backend.id, "updated_at": datetime.now(timezone.utc)}},
    )
    return existing


async def _replenish_warm() -> None:
    global _warm_reserve
    if _warm_reserve is not None:
        return
    try:
        from agent.backends.sandbox_setup import setup_sandbox
        sandbox_backend = await asyncio.to_thread(setup_sandbox, SANDBOX_CONFIG)
        async with _warm_lock:
            if _warm_reserve is None:
                _warm_reserve = SandboxBackendProxy(sandbox_backend)
    except Exception:
        pass
