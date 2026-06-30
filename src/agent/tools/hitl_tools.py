"""
Human-in-the-Loop 工具集。

提供运行时人工交互所需的工具。
工具通过 langgraph.types.interrupt() 暂停执行，等待人工输入后恢复。

使用方式:
    from agent.tools.hitl_tools import request_missing_info
"""
from __future__ import annotations

import json

from langchain_core.tools import tool
from langgraph.types import interrupt


@tool
def request_missing_info(missing_fields: str, collected_data: str) -> str:
    """当查询信息不完整时（如缺少出发地、目的地、日期），请求人工补充。

    调用此工具会暂停 Agent 执行，前端弹出表单等待用户输入，
    用户提交后 Agent 自动恢复并继续查询。

    Args:
        missing_fields: 缺少的字段列表及说明，如:
            "出发地（必填，如'北京'）
            目的地（必填，如'上海'）
            日期（必填，如'2026-07-01'）"
        collected_data: 已收集到的数据，如:
            "出发地=北京, 日期=2026-07-01"

    Returns:
        人工补充的数据（JSON 字符串），如:
        {"出发地": "北京", "日期": "2026-07-01"}
    """
    response = interrupt({
        "type": "missing_info_request",
        "missing_fields": missing_fields,
        "collected_data": collected_data,
    })
    return json.dumps(response, ensure_ascii=False)
