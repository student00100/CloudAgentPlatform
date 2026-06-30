"""
技能分配工具

将 /skills/main/ 下已验证的技能分配给指定 Agent，持久化到 StoreBackend。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from agent.config import SCOPE_MAP


def create_assign_skill_tool(sandbox_backend, store, skills_namespace):
    """创建 assign_skill 工具工厂函数。"""
    from langchain_core.tools import tool

    @tool
    async def assign_skill(skill_name: str, agent_name: str) -> str:
        """
        将已验证的技能分配给指定 Agent，并持久化到长期存储。

        Args:
            skill_name: 技能目录名（如 "web-scraper"）
            agent_name: 目标 Agent:
                - "main" — 主 Agent
                - "train-ticket-agent" — 火车票查询子 Agent
                - "report-generator" — 报告生成子 Agent

        Returns:
            分配确认或错误信息。
        """
        if agent_name not in SCOPE_MAP:
            available = ", ".join(SCOPE_MAP.keys())
            return f"错误：未知 Agent '{agent_name}'。可用: {available}"

        scope = SCOPE_MAP[agent_name]
        source_dir = f"/skills/main/{skill_name}"
        target_dir = f"/skills/{scope}/{skill_name}"

        # 检查源技能
        check = sandbox_backend.execute(f"test -f {source_dir}/SKILL.md")
        if check.exit_code != 0:
            return f"错误：技能 '{skill_name}' 在 {source_dir}/ 下不存在。"

        # 复制到目标 scope
        if agent_name == "main":
            cp_result = "（主 Agent 技能已就位，无需移动）"
        else:
            result = sandbox_backend.execute(f"mkdir -p {target_dir} && cp -r {source_dir}/* {target_dir}/")
            if result.exit_code != 0:
                return f"错误：复制技能文件失败:\n{result.output}"
            verify = sandbox_backend.execute(f"ls {target_dir}/")
            cp_result = f"已复制到沙箱 {target_dir}/\n文件:\n{verify.output.strip()}"

        # 持久化到 StoreBackend
        persist_report = await _persist_skill(sandbox_backend, store, skills_namespace, skill_name, scope)

        # 清理压缩包
        cleanup_report = _cleanup_packages(sandbox_backend)

        return (
            f"技能 '{skill_name}' 已分配给 Agent '{agent_name}'（scope: {scope}）\n"
            f"{cp_result}\n"
            f"{persist_report}\n"
            f"{cleanup_report}"
        )

    assign_skill.name = "assign_skill"
    return assign_skill


async def _persist_skill(sandbox_backend, store, namespace, skill_name: str, scope: str) -> str:
    """将技能文件写入 StoreBackend。"""
    source_dir = f"/skills/main/{skill_name}"
    now = datetime.now(timezone.utc).isoformat()

    ls_result = sandbox_backend.execute(f"find {source_dir} -type f")
    if ls_result.exit_code != 0:
        return f"持久化失败：无法列出 {source_dir}/ 下的文件"

    file_paths = [p.strip() for p in ls_result.output.strip().split("\n") if p.strip()]
    if not file_paths:
        return "持久化跳过：源目录为空"

    persisted = 0
    for sandbox_path in file_paths:
        rel = sandbox_path[len("/skills/main/"):]
        store_key = f"/{scope}/{rel}"
        try:
            dl = sandbox_backend.download_files([sandbox_path])
            if not dl or dl[0].error:
                continue
            content_bytes = dl[0].content
            content_str = content_bytes.decode("utf-8") if isinstance(content_bytes, bytes) else str(content_bytes)
        except Exception:
            continue

        try:
            await store.aput(namespace, store_key, {
                "content": [content_str],
                "created_at": now,
                "modified_at": now,
            })
            persisted += 1
        except Exception:
            pass

    return f"持久化完成：{persisted} 个文件 → StoreBackend"


def _cleanup_packages(sandbox_backend) -> str:
    """删除 /skills/main/ 下的压缩包。"""
    cmd = "cd /skills/main/ && rm -f *.zip *.tar.gz *.tar *.tgz *.tar.bz2 *.tar.xz 2>/dev/null; echo done"
    sandbox_backend.execute(cmd)
    return "压缩包已清理"
