"""通用工具函数。"""
from __future__ import annotations

from datetime import datetime, timezone

UTC = timezone.utc


def utcnow() -> str:
    """返回当前 UTC 时间，ISO-8601 秒级字符串（YYYY-MM-DDTHH:MM:SSZ）。

    全库时间字段统一使用该格式保存，字典序即时间序。
    """
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def utcnow_ms() -> str:
    """返回当前 UTC 时间，含毫秒（用于需要更高精度的场景）。"""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{datetime.now(UTC).microsecond // 1000:03d}Z"


def seconds_since(iso_str: str | None) -> float | None:
    """返回自某个 ISO-8601 UTC 时间以来的秒数；为空时返回 None。"""
    if not iso_str:
        return None
    dt = datetime.strptime(iso_str, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    return (datetime.now(UTC) - dt).total_seconds()


def parse_cursor(raw: str | None) -> tuple[str | None, int | None]:
    """安全解析 `<created_at>:<id>` 游标；格式非法时返回 (None, None)。"""
    if not raw or not isinstance(raw, str):
        return None, None
    parts = raw.rsplit(":", 1)
    if len(parts) != 2 or not parts[0]:
        return None, None
    try:
        cursor_id = int(parts[1])
    except ValueError:
        return None, None
    if cursor_id <= 0:
        return None, None
    return parts[0], cursor_id


def escape_like(value: str) -> str:
    """转义 SQL LIKE 中的通配符（\\、% 与 _），配合 `ESCAPE '\\'` 使用。"""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def mask_payload(token: str | None, status: str | None, deleted_at: str | None) -> dict:
    """构造统一面具公开载荷：账号已注销时保留原编号并标记 status='deleted'。"""
    resolved_status = "deleted" if deleted_at else (status or "active")
    return {"token": token or "", "status": resolved_status}
