"""时钟：调度与刷新都从这里取当前时间。

单独放一个模块，是为了让单测能整体替换掉时间（假时钟）：到期重取、快照过期重派
这些判断只认这里的 now_utc()，测试里把它换成固定时间就能验证“到期”而不必真的等一天。
"""

from __future__ import annotations

from datetime import UTC, datetime


def now_utc() -> datetime:
    return datetime.now(UTC)


def iso(value: datetime | None) -> str | None:
    """带时区的 ISO 8601 字符串；契约要求时间统一 UTC。"""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()
