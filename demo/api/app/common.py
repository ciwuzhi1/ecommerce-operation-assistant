"""演示 API 的通用小工具：ID 分配、查找、错误响应。"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status


def next_id(rows: list[dict[str, Any]]) -> int:
    """返回列表中的下一个整数 ID。"""
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def find(rows: list[dict[str, Any]], row_id: int, *, resource: str = "记录") -> dict[str, Any]:
    """按 ID 查找，找不到时返回 404（保持与真实后端一致的语义）。"""
    for row in rows:
        if int(row.get("id", -1)) == int(row_id):
            return row
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{resource}不存在：{row_id}")


def find_or_none(rows: list[dict[str, Any]], row_id: int) -> dict[str, Any] | None:
    for row in rows:
        if int(row.get("id", -1)) == int(row_id):
            return row
    return None


def not_found(resource: str, row_id: int) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{resource}不存在：{row_id}")


class CodedHTTPException(HTTPException):
    """携带机器可读错误码的 HTTP 异常（对齐真实后端 app.core.errors.CodedHTTPException）。"""

    def __init__(
        self,
        status_code: int,
        detail: str,
        *,
        code: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.code = code


def reject(detail: str, *, code: int = status.HTTP_400_BAD_REQUEST) -> None:
    """演示模式下的输入校验失败：统一抛 HTTPException。"""
    raise HTTPException(status_code=code, detail=detail)


def truthy(value: Any) -> bool:
    """把表单/JSON 里可能出现的 "true"/"1" 统一成布尔值。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in {"1", "true", "yes", "on"}
