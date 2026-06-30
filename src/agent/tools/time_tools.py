"""时间工具 — 获取准确的当前时间。"""
from datetime import datetime, timezone, timedelta
from langchain_core.tools import tool


@tool
def get_current_time() -> str:
    """获取当前准确的日期和时间。

    返回包含日期、时间、星期、时区的完整信息。
    任何涉及时间、日期的操作（如计算"明天"、"下周"、判断日期范围等）
    都应先调用此工具获取准确的时间基准。

    Returns:
        格式化的当前时间字符串，例如:
        "北京时间 2026-07-01 14:30:00 (周二)"
    """
    # 北京时间 (UTC+8)
    tz = timezone(timedelta(hours=8))
    now = datetime.now(tz)
    weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    return f"北京时间 {now.strftime('%Y-%m-%d %H:%M:%S')} ({weekdays[now.weekday()]})"
