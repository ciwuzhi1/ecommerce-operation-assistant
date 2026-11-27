"""演示后端验收脚本（不启动服务、不连接数据库）。

用法：
    cd demo/api
    python ../tests/verify_demo.py

覆盖范围：
1. 路由表与真实后端（demo/tests/expected_routes.txt）逐条一致，写接口状态码一致；
2. 所有读接口返回 200，字段、类型、枚举、时间、金额格式与真实 Pydantic 合同一致；
3. 库存流水 before/after 链、店铺库存汇总、投放看板 ROI/汇总、审批有效期、
   任务与运行关系等跨对象约束成立；
4. 全部 POST/PATCH 接口在真实请求体下返回 2xx 且响应结构完整；
5. 响应里出现的每一个 /uploads/... 素材，磁盘上真实存在。

合同来源：api/app/schemas.py、api/app/api/routes/*.py、web/src/types.ts。
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from fastapi.testclient import TestClient  # noqa: E402

from app.constants import DEMO_NOW  # noqa: E402
from app.main import app  # noqa: E402

ASSETS = ROOT / "api" / "assets" / "uploads"
EXPECTED = ROOT / "tests" / "expected_routes.txt"
client = TestClient(app)

EXPECTED_ROUTES = {
    line.strip() for line in EXPECTED.read_text(encoding="utf-8").splitlines() if line.strip()
}


def _route_pattern(template: str) -> re.Pattern[str]:
    parts = []
    for segment in template.split("/"):
        if segment.startswith("{") and segment.endswith("}"):
            parts.append(r"[^/]+")
        else:
            parts.append(re.escape(segment))
    return re.compile("^" + "/".join(parts) + "$")


ROUTE_PATTERNS = [
    (line, line.split(" ", 1)[0], _route_pattern(line.split(" ", 1)[1]))
    for line in sorted(EXPECTED_ROUTES)
]
exercised_routes: set[str] = set()


def note_route(method: str, path: str) -> None:
    """记录实际调用到的期望路由，用于最终校验“88 条路由都被执行过”。"""
    clean = path.split("?", 1)[0]
    for line, route_method, pattern in ROUTE_PATTERNS:
        if route_method == method and pattern.match(clean):
            exercised_routes.add(line)
            return


failures: list[str] = []
media_urls: set[str] = set()

ISO_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")
DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MONEY = re.compile(r"^-?\d+\.\d{2}$")
RATIO = re.compile(r"^-?\d+\.\d{4}$")

PLATFORMS = {"douyin", "taobao", "tmall", "pinduoduo", "jd", "tiktok_shop", "amazon", "other"}
USER_ROLES = {"owner", "operator", "viewer"}
USER_STATUSES = {"active", "disabled"}
STORE_STATUSES = {"active", "paused", "closed"}
ACCOUNT_STATUSES = {"active", "expired", "disabled"}
SKU_STATUSES = {"active", "inactive"}
MOVEMENT_TYPES = {"inbound", "outbound", "adjustment", "lock", "release"}
PLAN_TYPES = {"main_image", "video_script", "title", "detail"}
PLAN_STATUSES = {"draft", "selected", "archived"}
JOB_KINDS = {"main_image_asset", "video_asset"}
JOB_STATUSES = {"pending", "running", "succeeded", "failed", "cancelled"}
TASK_STATUSES = {"queued", "running", "awaiting_approval", "completed", "failed", "cancelled"}
RUN_STATUSES = {
    "queued", "running", "awaiting_review", "resume_queued",
    "completed", "rejected", "failed", "cancelled",
}
APPROVAL_STATUSES = {"pending", "approved", "rejected", "expired", "cancelled"}
MEMORY_STATUSES = {"active", "revoked", "expired"}
RISK_LEVELS = {"R0", "R1", "R2", "R3"}
WS_STATUSES = {"active", "archived"}
MEMBERSHIP_STATUSES = {"active", "disabled"}
DECISIONS = {"approve", "edit_and_approve", "reject"}
EXPERIMENT_DECISIONS = {"needs_data", "scale", "keep", "pause", "observe"}

ROLE_PERMISSIONS = {
    "owner": {"can_read": True, "can_edit": True, "can_manage_users": True, "can_confirm_ad_actions": True},
    "operator": {"can_read": True, "can_edit": True, "can_manage_users": False, "can_confirm_ad_actions": True},
    "viewer": {"can_read": True, "can_edit": False, "can_manage_users": False, "can_confirm_ad_actions": False},
}

# ---------------------------------------------------------------------------
# 基础断言工具
# ---------------------------------------------------------------------------


def check(condition: bool, message: str) -> None:
    if not condition:
        failures.append(message)


def call(method: str, path: str, *, expect: int | tuple[int, ...] = 200, **kwargs: Any) -> Any:
    note_route(method, path)
    expected = (expect,) if isinstance(expect, int) else expect
    response = client.request(method, path, follow_redirects=False, **kwargs)
    check(
        response.status_code in expected,
        f"{method} {path} -> {response.status_code}（期望 {sorted(expected)}）：{response.text[:300]}",
    )
    if response.headers.get("content-type", "").startswith("application/json"):
        payload = response.json()
        collect_media(payload)
        return payload
    return response


def collect_media(value: Any) -> None:
    if isinstance(value, str):
        if value.startswith("/uploads/"):
            media_urls.add(value)
    elif isinstance(value, dict):
        for item in value.values():
            collect_media(item)
    elif isinstance(value, list):
        for item in value:
            collect_media(item)


def require_keys(payload: Any, keys: list[str], where: str) -> None:
    if not isinstance(payload, dict):
        failures.append(f"{where} 不是对象：{type(payload).__name__}")
        return
    missing = [key for key in keys if key not in payload]
    check(not missing, f"{where} 缺少字段：{missing}")


def check_list(value: Any, where: str) -> None:
    check(isinstance(value, list), f"{where} 不是数组：{value!r}")


def check_dict(value: Any, where: str) -> None:
    check(isinstance(value, dict), f"{where} 不是对象：{value!r}")


def check_int(value: Any, where: str, *, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    check(isinstance(value, int) and not isinstance(value, bool), f"{where} 不是整数：{value!r}")


def check_bool(value: Any, where: str) -> None:
    check(isinstance(value, bool), f"{where} 不是布尔值：{value!r}")


def check_str(value: Any, where: str, *, nullable: bool = False, non_empty: bool = False) -> None:
    if value is None and nullable:
        return
    check(isinstance(value, str), f"{where} 不是字符串：{value!r}")
    if non_empty and isinstance(value, str):
        check(bool(value.strip()), f"{where} 为空字符串")


def check_iso(value: Any, where: str, *, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    if not isinstance(value, str) or not ISO_TS.match(value):
        failures.append(f"{where} 不是 ISO-8601 时间：{value!r}")
        return
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        failures.append(f"{where} 不是可解析时间：{value!r}")


def check_date(value: Any, where: str, *, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    if not isinstance(value, str) or not DATE_ONLY.match(value):
        failures.append(f"{where} 不是 YYYY-MM-DD：{value!r}")
        return
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        failures.append(f"{where} 不是有效日期：{value!r}")


def check_money(value: Any, where: str, *, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    check(isinstance(value, str) and bool(MONEY.match(value)), f"{where} 不是两位小数金额字符串：{value!r}")


def check_ratio(value: Any, where: str, *, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    check(isinstance(value, str) and bool(RATIO.match(value)), f"{where} 不是四位小数比率字符串：{value!r}")


def check_enum(value: Any, allowed: set[str], where: str, *, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    check(value in allowed, f"{where} 枚举值非法：{value!r}")


def check_amounts(payload: dict[str, Any], keys: list[str], where: str) -> None:
    for key in keys:
        check_money(payload.get(key), f"{where}.{key}", nullable=True)


def check_timestamps(payload: dict[str, Any], keys: list[str], where: str) -> None:
    for key in keys:
        check_iso(payload.get(key), f"{where}.{key}", nullable=True)


# ---------------------------------------------------------------------------
# 合同字段清单（来自 api/app/schemas.py）
# ---------------------------------------------------------------------------

PRODUCT_KEYS = [
    "id", "store_id", "name", "platform", "category", "price", "cost",
    "target_audience", "selling_points", "product_url", "external_product_id",
    "platform_status", "images", "created_at", "updated_at",
]
SKU_KEYS = [
    "id", "product_id", "sku_code", "name", "attributes", "price", "cost",
    "status", "created_at", "updated_at", "inventory_item", "inventory_movements",
]
INVENTORY_ITEM_KEYS = [
    "id", "sku_id", "quantity", "locked_quantity", "warning_threshold",
    "location", "created_at", "updated_at",
]
MOVEMENT_KEYS = [
    "id", "inventory_item_id", "sku_id", "movement_type", "quantity_delta",
    "locked_delta", "before_quantity", "after_quantity", "before_locked_quantity",
    "after_locked_quantity", "reason", "reference_type", "reference_id",
    "operator_name", "created_at", "updated_at",
]
STORE_MOVEMENT_KEYS = [
    "id", "product_id", "product_name", "sku_id", "sku_code", "sku_name",
    "movement_type", "quantity_delta", "locked_delta", "before_quantity",
    "after_quantity", "before_locked_quantity", "after_locked_quantity",
    "reason", "operator_name", "created_at",
]
STORE_KEYS = [
    "id", "name", "platform", "status", "external_store_id", "owner_name",
    "note", "platform_accounts", "created_at", "updated_at",
]
ACCOUNT_KEYS = [
    "id", "store_id", "platform", "account_name", "external_account_id",
    "status", "auth_metadata", "note", "created_at", "updated_at",
]
AUTH_KEYS = [
    "account_id", "platform", "status", "auth_type", "state",
    "authorization_url", "next_action", "safety_note", "updated_at",
]
USER_KEYS = [
    "id", "email", "display_name", "role", "status", "permissions",
    "last_login_at", "created_at", "updated_at",
]
PERMISSION_KEYS = ["can_read", "can_edit", "can_manage_users", "can_confirm_ad_actions"]
PLAN_KEYS = [
    "id", "product_id", "agent_run_id", "type", "title", "content",
    "rationale", "status", "created_at", "updated_at",
]
DIAGNOSIS_KEYS = [
    "id", "product_id", "agent_run_id", "source", "positioning", "price_band",
    "audience_insights", "pain_points", "selling_point_analysis", "risks",
    "recommendations", "raw_output", "created_at", "updated_at",
]
JOB_KEYS = [
    "id", "product_id", "creative_plan_id", "kind", "status", "result",
    "error", "attempts", "max_attempts", "locked_at", "locked_by",
    "next_run_at", "started_at", "finished_at", "created_at", "updated_at", "events",
]
JOB_EVENT_KEYS = [
    "id", "job_id", "event_type", "status", "message", "payload",
    "worker_id", "created_at", "updated_at",
]
ASSET_KEYS = [
    "id", "product_id", "creative_plan_id", "generation_job_id", "asset_type",
    "title", "url", "model", "size", "duration", "status", "asset_version",
    "usage_contexts", "rating", "tags", "note", "asset_metadata",
    "created_at", "updated_at",
]
RECOMMENDATION_KEYS = [
    "id", "product_id", "source", "summary", "content", "confirmation_status",
    "confirmed_by_user_id", "confirmed_at", "confirmation_note", "created_at", "updated_at",
]
EXPERIMENT_KEYS = [
    "id", "product_id", "generated_asset_id", "promotion_link_id", "name",
    "objective", "audience", "daily_budget", "status", "success_metric",
    "hypothesis", "note", "created_at", "updated_at",
]
EXPERIMENT_SUMMARY_KEYS = [
    "ad_experiment_id", "name", "status", "generated_asset_id", "promotion_link_id",
    "daily_budget", "record_count", "period_start", "period_end", "impressions",
    "clicks", "conversions", "spend", "revenue", "ctr", "conversion_rate",
    "roi", "cpc", "cpa", "decision", "decision_reason",
]
DASHBOARD_KEYS = [
    "product_id", "total_experiments", "active_experiments", "measured_experiments",
    "total_spend", "total_revenue", "overall_roi", "best_experiment", "rows",
]
LINK_KEYS = [
    "id", "product_id", "label", "url", "link_type", "scenario", "status",
    "tracking_code", "short_code", "tracking_url", "click_count", "note",
    "created_at", "updated_at",
]
PERFORMANCE_KEYS = [
    "id", "product_id", "creative_plan_id", "ad_experiment_id", "promotion_link_id",
    "generated_asset_id", "period_start", "period_end", "impressions", "clicks",
    "ctr", "conversions", "conversion_rate", "spend", "revenue", "roi", "notes",
    "created_at", "updated_at",
]
REVIEW_REPORT_KEYS = [
    "id", "product_id", "period_start", "period_end", "summary", "insights",
    "next_actions", "created_at", "updated_at",
]
PARSE_TASK_KEYS = [
    "id", "product_id", "task_type", "url", "platform", "status", "result",
    "error", "attempts", "max_attempts", "next_run_at", "started_at",
    "finished_at", "created_at", "updated_at",
]
COMPETITOR_KEYS = [
    "id", "product_id", "name", "platform", "url", "price", "sales_hint",
    "title", "main_image", "selling_points", "review_keywords", "created_at", "updated_at",
]
MONITOR_KEYS = [
    "id", "product_id", "competitor_id", "status", "interval_days",
    "last_checked_at", "next_check_at", "note", "created_at", "updated_at", "snapshots",
]
SNAPSHOT_KEYS = [
    "id", "monitor_id", "product_id", "competitor_id", "checked_at", "status",
    "title", "price", "sales_hint", "main_image", "selling_points", "changes",
    "raw_payload", "error",
]
MAPPING_KEYS = [
    "id", "store_id", "product_id", "sku_id", "platform", "external_product_id",
    "external_sku_id", "listing_url", "status", "raw_payload", "created_at", "updated_at",
]
TASK_KEYS = [
    "id", "workspace_id", "conversation_id", "requested_by_user_id", "workflow_key",
    "workflow_version", "title", "intent", "status", "risk_level", "context_scope",
    "input_payload", "result_summary", "version_manifest", "error", "cancelled_at",
    "finished_at", "created_at", "updated_at",
]
RUN_KEYS = [
    "id", "thread_id", "workspace_id", "task_id", "product_id", "requested_by_user_id",
    "workflow_key", "workflow_version", "attempt", "queue_name", "status",
    "current_agent", "revision_count", "max_revisions", "budget", "usage",
    "version_manifest", "context_snapshot", "draft_output", "quality_report",
    "final_output", "error", "lease_owner", "lease_expires_at", "timeout_at",
    "cancel_requested_at", "started_at", "finished_at", "created_at", "updated_at",
    "events", "reviews",
]
RUN_EVENT_KEYS = [
    "id", "event_type", "agent_name", "operation_name", "status", "message",
    "input_snapshot", "output_snapshot", "metrics", "trace_id", "span_id",
    "created_at", "updated_at",
]
RUN_REVIEW_KEYS = [
    "id", "reviewed_by_user_id", "decision", "edited_output", "note",
    "created_at", "updated_at",
]
APPROVAL_KEYS = [
    "id", "workspace_id", "task_id", "run_id", "requested_by_user_id",
    "decided_by_user_id", "action_key", "risk_level", "status", "request_payload",
    "decision_payload", "note", "expires_at", "decided_at", "created_at", "updated_at",
]
MEMORY_KEYS = [
    "id", "workspace_id", "created_by_user_id", "scope_type", "scope_id",
    "memory_key", "schema_version", "content", "source_type", "source_reference",
    "status", "effective_at", "expires_at", "revoked_at", "created_at", "updated_at",
]
CONVERSATION_KEYS = [
    "id", "workspace_id", "created_by_user_id", "title", "status",
    "context_scope", "created_at", "updated_at",
]
MESSAGE_KEYS = [
    "id", "conversation_id", "workspace_id", "author_user_id", "role",
    "content", "structured_content", "created_at", "updated_at",
]
IMPORT_RESULT_KEYS = ["commit", "total_rows", "valid_rows", "created_count", "error_count", "rows"]


# ---------------------------------------------------------------------------
# 单项校验
# ---------------------------------------------------------------------------


def validate_product(product: dict[str, Any], where: str) -> None:
    require_keys(product, PRODUCT_KEYS, where)
    check_enum(product.get("platform"), PLATFORMS, f"{where}.platform")
    check_money(product.get("price"), f"{where}.price", nullable=True)
    check_money(product.get("cost"), f"{where}.cost", nullable=True)
    check_list(product.get("selling_points"), f"{where}.selling_points")
    check_list(product.get("images"), f"{where}.images")
    check_timestamps(product, ["created_at", "updated_at"], where)


def validate_movement(movement: dict[str, Any], where: str) -> None:
    require_keys(movement, MOVEMENT_KEYS, where)
    check_enum(movement.get("movement_type"), MOVEMENT_TYPES, f"{where}.movement_type")
    for key in ("quantity_delta", "locked_delta", "before_quantity", "after_quantity",
                "before_locked_quantity", "after_locked_quantity"):
        check_int(movement.get(key), f"{where}.{key}")
    if all(isinstance(movement.get(key), int) for key in
           ("before_quantity", "quantity_delta", "after_quantity")):
        check(
            movement["before_quantity"] + movement["quantity_delta"] == movement["after_quantity"],
            f"{where} 数量链不连续：{movement['before_quantity']}+{movement['quantity_delta']}"
            f" != {movement['after_quantity']}",
        )
    if all(isinstance(movement.get(key), int) for key in
           ("before_locked_quantity", "locked_delta", "after_locked_quantity")):
        check(
            movement["before_locked_quantity"] + movement["locked_delta"]
            == movement["after_locked_quantity"],
            f"{where} 锁定链不连续：{movement['before_locked_quantity']}+{movement['locked_delta']}"
            f" != {movement['after_locked_quantity']}",
        )
    check_iso(movement.get("created_at"), f"{where}.created_at")
    check_iso(movement.get("updated_at"), f"{where}.updated_at")


def validate_sku(sku: dict[str, Any], where: str) -> None:
    require_keys(sku, SKU_KEYS, where)
    check_enum(sku.get("status"), SKU_STATUSES, f"{where}.status")
    check_money(sku.get("price"), f"{where}.price", nullable=True)
    check_money(sku.get("cost"), f"{where}.cost", nullable=True)
    check_dict(sku.get("attributes"), f"{where}.attributes")
    check_timestamps(sku, ["created_at", "updated_at"], where)
    check_list(sku.get("inventory_movements"), f"{where}.inventory_movements")

    item = sku.get("inventory_item")
    if item is not None:
        require_keys(item, INVENTORY_ITEM_KEYS, f"{where}.inventory_item")
        for key in ("quantity", "locked_quantity", "warning_threshold"):
            check_int(item.get(key), f"{where}.inventory_item.{key}")
        check(
            item.get("locked_quantity", 0) <= item.get("quantity", 0),
            f"{where}.inventory_item 锁定量大于总量",
        )
        check_iso(item.get("created_at"), f"{where}.inventory_item.created_at")

    movements = sorted(
        sku.get("inventory_movements") or [],
        key=lambda row: (str(row.get("created_at")), int(row.get("id", 0))),
    )
    previous_quantity: int | None = None
    previous_locked: int | None = None
    for movement in movements:
        validate_movement(movement, f"{where}.movement[{movement.get('id')}]")
        if previous_quantity is not None:
            check(
                movement.get("before_quantity") == previous_quantity,
                f"{where} 流水 {movement.get('id')} before_quantity 与上一条 after_quantity 不一致",
            )
            check(
                movement.get("before_locked_quantity") == previous_locked,
                f"{where} 流水 {movement.get('id')} before_locked 与上一条 after_locked 不一致",
            )
        previous_quantity = movement.get("after_quantity")
        previous_locked = movement.get("after_locked_quantity")
    if item is not None and previous_quantity is not None:
        check(
            item.get("quantity") == previous_quantity,
            f"{where} 库存档案 quantity 与最后一条流水不一致",
        )
        check(
            item.get("locked_quantity") == previous_locked,
            f"{where} 库存档案 locked_quantity 与最后一条流水不一致",
        )


def validate_store(store: dict[str, Any], where: str) -> None:
    require_keys(store, STORE_KEYS, where)
    check_enum(store.get("platform"), PLATFORMS, f"{where}.platform")
    check_enum(store.get("status"), STORE_STATUSES, f"{where}.status")
    check_list(store.get("platform_accounts"), f"{where}.platform_accounts")
    check_timestamps(store, ["created_at", "updated_at"], where)
    for account in store.get("platform_accounts") or []:
        require_keys(account, ACCOUNT_KEYS, f"{where}.account[{account.get('id')}]")
        check_enum(account.get("platform"), PLATFORMS, f"{where}.account.platform")
        check_enum(account.get("status"), ACCOUNT_STATUSES, f"{where}.account.status")
        check_dict(account.get("auth_metadata"), f"{where}.account.auth_metadata")


def validate_inventory_summary(summary: dict[str, Any], where: str) -> None:
    require_keys(
        summary,
        ["store_id", "sku_count", "total_quantity", "total_locked_quantity",
         "total_available_quantity", "low_stock_count", "rows"],
        where,
    )
    check_list(summary.get("rows"), f"{where}.rows")
    rows = summary.get("rows") or []
    for row in rows:
        require_keys(
            row,
            ["product_id", "product_name", "sku_id", "sku_code", "sku_name",
             "quantity", "locked_quantity", "available_quantity", "warning_threshold",
             "is_low_stock", "location"],
            f"{where}.row[{row.get('sku_id')}]",
        )
        check_bool(row.get("is_low_stock"), f"{where}.row.is_low_stock")
        check(
            row.get("available_quantity") == row.get("quantity", 0) - row.get("locked_quantity", 0),
            f"{where} 行 {row.get('sku_id')} available != quantity-locked",
        )
        expected_low = (
            row.get("warning_threshold", 0) > 0
            and row.get("available_quantity", 0) <= row.get("warning_threshold", 0)
        )
        check(
            row.get("is_low_stock") == expected_low,
            f"{where} 行 {row.get('sku_id')} 低库存标记错误",
        )
    check(summary.get("sku_count") == len(rows), f"{where} sku_count 与 rows 数量不一致")
    check(
        summary.get("total_quantity") == sum(row.get("quantity", 0) for row in rows),
        f"{where} total_quantity 汇总不一致",
    )
    check(
        summary.get("total_locked_quantity") == sum(row.get("locked_quantity", 0) for row in rows),
        f"{where} total_locked_quantity 汇总不一致",
    )
    check(
        summary.get("total_available_quantity")
        == sum(row.get("available_quantity", 0) for row in rows),
        f"{where} total_available_quantity 汇总不一致",
    )
    check(
        summary.get("low_stock_count") == sum(1 for row in rows if row.get("is_low_stock")),
        f"{where} low_stock_count 汇总不一致",
    )


def _dec(value: Any) -> Decimal:
    return Decimal(str(value or "0"))


def _ratio_matches(summary: dict[str, Any], where: str) -> None:
    impressions = summary.get("impressions") or 0
    clicks = summary.get("clicks") or 0
    conversions = summary.get("conversions") or 0
    spend = _dec(summary.get("spend"))
    revenue = _dec(summary.get("revenue"))
    if impressions > 0:
        expected = Decimal(clicks) / Decimal(impressions)
        check(
            summary.get("ctr") is not None
            and abs(_dec(summary["ctr"]) - expected) <= Decimal("0.00015"),
            f"{where} ctr 与 clicks/impressions 不一致",
        )
    if clicks > 0:
        expected = Decimal(conversions) / Decimal(clicks)
        check(
            summary.get("conversion_rate") is not None
            and abs(_dec(summary["conversion_rate"]) - expected) <= Decimal("0.00015"),
            f"{where} conversion_rate 不一致",
        )
    if spend > 0:
        expected_roi = revenue / spend
        check(
            summary.get("roi") is not None
            and abs(_dec(summary["roi"]) - expected_roi) <= Decimal("0.00015"),
            f"{where} roi 不一致",
        )
        if clicks:
            check(
                summary.get("cpc") is not None
                and abs(_dec(summary["cpc"]) - spend / Decimal(clicks)) <= Decimal("0.00015"),
                f"{where} cpc 不一致",
            )
        if conversions:
            check(
                summary.get("cpa") is not None
                and abs(_dec(summary["cpa"]) - spend / Decimal(conversions)) <= Decimal("0.00015"),
                f"{where} cpa 不一致",
            )


def validate_experiment_summary(summary: dict[str, Any], where: str) -> None:
    require_keys(summary, EXPERIMENT_SUMMARY_KEYS, where)
    for key in ("impressions", "clicks", "conversions", "record_count"):
        check_int(summary.get(key), f"{where}.{key}")
    check_money(summary.get("spend"), f"{where}.spend")
    check_money(summary.get("revenue"), f"{where}.revenue")
    check_money(summary.get("daily_budget"), f"{where}.daily_budget", nullable=True)
    for key in ("ctr", "conversion_rate", "roi", "cpc", "cpa"):
        check_ratio(summary.get(key), f"{where}.{key}", nullable=True)
    check_date(summary.get("period_start"), f"{where}.period_start", nullable=True)
    check_date(summary.get("period_end"), f"{where}.period_end", nullable=True)
    check_str(summary.get("decision_reason"), f"{where}.decision_reason", non_empty=True)
    check_enum(summary.get("decision"), EXPERIMENT_DECISIONS, f"{where}.decision")
    _ratio_matches(summary, where)


def validate_dashboard(dashboard: dict[str, Any], where: str) -> None:
    require_keys(dashboard, DASHBOARD_KEYS, where)
    for key in ("total_experiments", "active_experiments", "measured_experiments"):
        check_int(dashboard.get(key), f"{where}.{key}")
    check_money(dashboard.get("total_spend"), f"{where}.total_spend")
    check_money(dashboard.get("total_revenue"), f"{where}.total_revenue")
    check_ratio(dashboard.get("overall_roi"), f"{where}.overall_roi", nullable=True)
    check_list(dashboard.get("rows"), f"{where}.rows")
    rows = dashboard.get("rows") or []
    for row in rows:
        validate_experiment_summary(row, f"{where}.row[{row.get('ad_experiment_id')}]")
    measured = [row for row in rows if row.get("record_count", 0) > 0]
    check(dashboard.get("total_experiments") == len(rows), f"{where} total_experiments 不一致")
    check(dashboard.get("measured_experiments") == len(measured), f"{where} measured_experiments 不一致")
    check(
        dashboard.get("active_experiments") == sum(1 for row in rows if row.get("status") == "active"),
        f"{where} active_experiments 不一致",
    )
    check(
        _dec(dashboard.get("total_spend")) == sum(_dec(row.get("spend")) for row in measured),
        f"{where} total_spend 与 measured rows 不一致",
    )
    check(
        _dec(dashboard.get("total_revenue")) == sum(_dec(row.get("revenue")) for row in measured),
        f"{where} total_revenue 与 measured rows 不一致",
    )
    spend = _dec(dashboard.get("total_spend"))
    if spend > 0:
        check(
            dashboard.get("overall_roi") is not None
            and abs(_dec(dashboard["overall_roi"])
                    - _dec(dashboard.get("total_revenue")) / spend) <= Decimal("0.00015"),
            f"{where} overall_roi 不一致",
        )
    else:
        check(dashboard.get("overall_roi") is None, f"{where} overall_roi 应为 null")
    best = dashboard.get("best_experiment")
    if measured:
        best_roi = max(_dec(row.get("roi")) for row in measured if row.get("roi") is not None)
        check(best is not None and _dec(best.get("roi")) == best_roi, f"{where} best_experiment 不是最高 ROI")
    else:
        check(best is None, f"{where} best_experiment 应为 null")


def validate_task(task: dict[str, Any], where: str) -> None:
    require_keys(task, TASK_KEYS, where)
    check_enum(task.get("status"), TASK_STATUSES, f"{where}.status")
    check_enum(task.get("risk_level"), RISK_LEVELS, f"{where}.risk_level")
    check_dict(task.get("context_scope"), f"{where}.context_scope")
    check_dict(task.get("input_payload"), f"{where}.input_payload")
    check_dict(task.get("result_summary"), f"{where}.result_summary")
    check_dict(task.get("version_manifest"), f"{where}.version_manifest")
    check_timestamps(
        task,
        ["created_at", "updated_at", "finished_at", "cancelled_at"],
        where,
    )
    check_str(task.get("workflow_key"), f"{where}.workflow_key", non_empty=True)
    check_str(task.get("title"), f"{where}.title", non_empty=True)


def validate_run(run: dict[str, Any], where: str) -> None:
    require_keys(run, RUN_KEYS, where)
    check_enum(run.get("status"), RUN_STATUSES, f"{where}.status")
    check_str(run.get("thread_id"), f"{where}.thread_id", non_empty=True)
    check_dict(run.get("budget"), f"{where}.budget")
    check_dict(run.get("usage"), f"{where}.usage")
    check_dict(run.get("version_manifest"), f"{where}.version_manifest")
    check_dict(run.get("context_snapshot"), f"{where}.context_snapshot")
    check_dict(run.get("draft_output"), f"{where}.draft_output")
    check_dict(run.get("quality_report"), f"{where}.quality_report")
    check_dict(run.get("final_output"), f"{where}.final_output")
    check_list(run.get("events"), f"{where}.events")
    check_list(run.get("reviews"), f"{where}.reviews")
    check_timestamps(
        run,
        ["created_at", "updated_at", "started_at", "finished_at", "lease_expires_at",
         "timeout_at", "cancel_requested_at"],
        where,
    )
    for event in run.get("events") or []:
        require_keys(event, RUN_EVENT_KEYS, f"{where}.event[{event.get('id')}]")
        check_iso(event.get("created_at"), f"{where}.event.created_at")
        check_dict(event.get("metrics"), f"{where}.event.metrics")
    for review in run.get("reviews") or []:
        require_keys(review, RUN_REVIEW_KEYS, f"{where}.review[{review.get('id')}]")
        check_enum(review.get("decision"), DECISIONS, f"{where}.review.decision")
        check_iso(review.get("created_at"), f"{where}.review.created_at")
    if run.get("status") in {"completed", "rejected", "failed", "cancelled"}:
        check(run.get("finished_at") is not None, f"{where} 终态缺少 finished_at")


def validate_approval(approval: dict[str, Any], where: str) -> None:
    require_keys(approval, APPROVAL_KEYS, where)
    check_enum(approval.get("status"), APPROVAL_STATUSES, f"{where}.status")
    check_enum(approval.get("risk_level"), RISK_LEVELS, f"{where}.risk_level")
    check_dict(approval.get("request_payload"), f"{where}.request_payload")
    check_dict(approval.get("decision_payload"), f"{where}.decision_payload")
    check_timestamps(
        approval,
        ["created_at", "updated_at", "expires_at", "decided_at"],
        where,
    )
    if approval.get("status") == "pending" and approval.get("expires_at"):
        expires = datetime.fromisoformat(approval["expires_at"].replace("Z", "+00:00"))
        check(expires > DEMO_NOW, f"{where} 待审批记录 expires_at 未晚于 DEMO_NOW")


def validate_memory(memory: dict[str, Any], where: str) -> None:
    require_keys(memory, MEMORY_KEYS, where)
    check_enum(memory.get("status"), MEMORY_STATUSES, f"{where}.status")
    check_enum(memory.get("scope_type"), {"workspace", "store", "product", "user"}, f"{where}.scope_type")
    check_enum(
        memory.get("source_type"),
        {"user_confirmed", "approved_task", "import"},
        f"{where}.source_type",
    )
    check_dict(memory.get("content"), f"{where}.content")
    check_dict(memory.get("source_reference"), f"{where}.source_reference")
    check_timestamps(
        memory,
        ["created_at", "updated_at", "effective_at", "expires_at", "revoked_at"],
        where,
    )


def validate_user(user: dict[str, Any], where: str) -> None:
    require_keys(user, USER_KEYS, where)
    check_enum(user.get("role"), USER_ROLES, f"{where}.role")
    check_enum(user.get("status"), USER_STATUSES, f"{where}.status")
    require_keys(user.get("permissions"), PERMISSION_KEYS, f"{where}.permissions")
    for key in PERMISSION_KEYS:
        check_bool(user["permissions"].get(key), f"{where}.permissions.{key}")
    expected = ROLE_PERMISSIONS.get(user.get("role"), {})
    check(user.get("permissions") == expected, f"{where}.permissions 与角色不一致")
    check_timestamps(user, ["created_at", "updated_at", "last_login_at"], where)


def validate_job(job: dict[str, Any], where: str) -> None:
    require_keys(job, JOB_KEYS, where)
    check_enum(job.get("kind"), JOB_KINDS, f"{where}.kind")
    check_enum(job.get("status"), JOB_STATUSES, f"{where}.status")
    check_dict(job.get("result"), f"{where}.result")
    check_list(job.get("events"), f"{where}.events")
    check_timestamps(
        job,
        ["created_at", "updated_at", "started_at", "finished_at", "locked_at",
         "next_run_at"],
        where,
    )
    for event in job.get("events") or []:
        require_keys(event, JOB_EVENT_KEYS, f"{where}.event[{event.get('id')}]")
        check_iso(event.get("created_at"), f"{where}.event.created_at")


def validate_plan(plan: dict[str, Any], where: str) -> None:
    require_keys(plan, PLAN_KEYS, where)
    check_enum(plan.get("type"), PLAN_TYPES, f"{where}.type")
    check_enum(plan.get("status"), PLAN_STATUSES, f"{where}.status")
    check_dict(plan.get("content"), f"{where}.content")
    check_timestamps(plan, ["created_at", "updated_at"], where)


def validate_parse_task(task: dict[str, Any], where: str) -> None:
    require_keys(task, PARSE_TASK_KEYS, where)
    check_enum(task.get("platform"), PLATFORMS, f"{where}.platform")
    check_dict(task.get("result"), f"{where}.result")
    check_timestamps(
        task,
        ["created_at", "updated_at", "started_at", "finished_at", "next_run_at"],
        where,
    )


def validate_import_result(result: dict[str, Any], where: str) -> None:
    require_keys(result, IMPORT_RESULT_KEYS, where)
    for key in ("total_rows", "valid_rows", "created_count", "error_count"):
        check_int(result.get(key), f"{where}.{key}")
    check_bool(result.get("commit"), f"{where}.commit")
    check_list(result.get("rows"), f"{where}.rows")
    for row in result.get("rows") or []:
        check_int(row.get("row_number"), f"{where}.row.row_number")
        check_str(row.get("status"), f"{where}.row.status", non_empty=True)
        check_list(row.get("errors"), f"{where}.row.errors")
        # 行结果里的可选归属字段来自 ProductImportRowResult / SkuInventoryImportRowResult /
        # PerformanceImportRowResult；只校验实际出现的字段，避免把三种导入模型混为一谈。
        for key in ("product_id", "sku_id", "record_id"):
            if key in row:
                check_int(row.get(key), f"{where}.row.{key}", nullable=True)
        for key in ("product_name", "store_name", "sku_code", "sku_name"):
            if key in row:
                check_str(row.get(key), f"{where}.row.{key}", nullable=True)
        if row.get("platform") is not None:
            check_enum(row.get("platform"), PLATFORMS, f"{where}.row.platform")
        for key in ("period_start", "period_end"):
            if key in row:
                check_date(row.get(key), f"{where}.row.{key}", nullable=True)
    check(result.get("total_rows") == len(result.get("rows") or []), f"{where} total_rows 不一致")


# ---------------------------------------------------------------------------
# 1. 路由一致性
# ---------------------------------------------------------------------------
actual = set()
for path, operations in app.openapi()["paths"].items():
    for method in operations:
        if method.lower() in {"get", "post", "put", "patch", "delete"}:
            actual.add(f"{method.upper()} {path}")
check(
    actual == EXPECTED_ROUTES,
    f"路由不一致：缺少 {sorted(EXPECTED_ROUTES - actual)}；多出 {sorted(actual - EXPECTED_ROUTES)}",
)

# ---------------------------------------------------------------------------
# 2. 读接口与响应契约
# ---------------------------------------------------------------------------
check(call("GET", "/health")["database"] == "disabled", "/health 未标记 database=disabled")

products = call("GET", "/api/v1/products")
check_list(products, "products")
check(isinstance(products, list) and len(products) >= 5, "商品列表数量不足")
for product in products or []:
    validate_product(product, f"Product[{product.get('id')}]")

page = call("GET", "/api/v1/products?offset=1&limit=2")
check(len(page) == 2, "商品分页参数未生效")

details: dict[int, dict[str, Any]] = {}
for product in products or []:
    product_id = product["id"]
    detail = call("GET", f"/api/v1/products/{product_id}")
    details[product_id] = detail
    require_keys(
        detail,
        ["skus", "platform_mappings", "competitors", "competitor_monitors",
         "creative_plans", "performance_records", "review_reports",
         "ad_recommendations", "ad_experiments", "promotion_links",
         "generated_assets", "diagnoses", "generation_jobs", "public_link_parse_tasks"],
        f"ProductDetail[{product_id}]",
    )
    for key in ("skus", "platform_mappings", "competitors", "competitor_monitors",
                "creative_plans", "performance_records", "review_reports",
                "ad_recommendations", "ad_experiments", "promotion_links",
                "generated_assets", "diagnoses", "generation_jobs",
                "public_link_parse_tasks"):
        check_list(detail.get(key), f"ProductDetail[{product_id}].{key}")

    plan_ids = {plan.get("id") for plan in detail.get("creative_plans") or []}
    job_ids = {job.get("id") for job in detail.get("generation_jobs") or []}
    for asset in detail.get("generated_assets") or []:
        check(
            asset.get("creative_plan_id") in plan_ids,
            f"ProductDetail[{product_id}] 素材 {asset.get('id')} 指向不存在的创意方案",
        )
        if asset.get("generation_job_id") is not None:
            check(
                asset.get("generation_job_id") in job_ids,
                f"ProductDetail[{product_id}] 素材 {asset.get('id')} 指向不存在的生成任务",
            )
    for job in detail.get("generation_jobs") or []:
        check(
            job.get("creative_plan_id") in plan_ids,
            f"ProductDetail[{product_id}] 生成任务 {job.get('id')} 指向不存在的创意方案",
        )
        if job.get("status") == "succeeded":
            check(bool(job.get("result")), f"生成任务 {job.get('id')} 成功但 result 为空")
            check(job.get("finished_at") is not None, f"生成任务 {job.get('id')} 成功但缺少 finished_at")
        if job.get("status") == "failed":
            check(bool(job.get("error")), f"生成任务 {job.get('id')} 失败但缺少 error")
        for event in job.get("events") or []:
            check(event.get("job_id") == job.get("id"), f"生成任务 {job.get('id')} 事件归属错误")

detail = details[1]
check(len(detail["generated_assets"]) >= 2, "商品 1 素材不足")
check(len(detail["creative_plans"]) >= 2, "商品 1 创意方案不足")

for product_id, item in details.items():
    for sku in item.get("skus") or []:
        validate_sku(sku, f"Product[{product_id}].sku[{sku.get('id')}]")
    for plan in item.get("creative_plans") or []:
        validate_plan(plan, f"Product[{product_id}].plan[{plan.get('id')}]")
    for diagnosis in item.get("diagnoses") or []:
        require_keys(diagnosis, DIAGNOSIS_KEYS, f"Product[{product_id}].diagnosis[{diagnosis.get('id')}]")
        check_timestamps(diagnosis, ["created_at", "updated_at"], "diagnosis")
        for key in ("audience_insights", "pain_points", "selling_point_analysis", "risks",
                    "recommendations"):
            check_list(diagnosis.get(key), f"diagnosis.{key}")
        check_dict(diagnosis.get("raw_output"), "diagnosis.raw_output")
    for record in item.get("performance_records") or []:
        require_keys(record, PERFORMANCE_KEYS, f"Product[{product_id}].performance[{record.get('id')}]")
        check_date(record.get("period_start"), "performance.period_start")
        check_date(record.get("period_end"), "performance.period_end")
        check_amounts(record, ["spend", "revenue"], f"performance[{record.get('id')}]")
        for key in ("ctr", "conversion_rate", "roi"):
            check_ratio(record.get(key), f"performance[{record.get('id')}].{key}", nullable=True)
        check_timestamps(record, ["created_at", "updated_at"], "performance")
    for report in item.get("review_reports") or []:
        require_keys(report, REVIEW_REPORT_KEYS, f"Product[{product_id}].review_report[{report.get('id')}]")
        check_date(report.get("period_start"), "review_report.period_start")
        check_date(report.get("period_end"), "review_report.period_end")
        check_list(report.get("insights"), "review_report.insights")
        check_list(report.get("next_actions"), "review_report.next_actions")
    for recommendation in item.get("ad_recommendations") or []:
        require_keys(recommendation, RECOMMENDATION_KEYS, "ad_recommendation")
        check_dict(recommendation.get("content"), "ad_recommendation.content")
        check_timestamps(recommendation, ["created_at", "updated_at", "confirmed_at"], "ad_recommendation")
    for experiment in item.get("ad_experiments") or []:
        require_keys(experiment, EXPERIMENT_KEYS, "ad_experiment")
        check_money(experiment.get("daily_budget"), "ad_experiment.daily_budget", nullable=True)
        check_timestamps(experiment, ["created_at", "updated_at"], "ad_experiment")
    for link in item.get("promotion_links") or []:
        require_keys(link, LINK_KEYS, "promotion_link")
        check_str(link.get("url"), "promotion_link.url", non_empty=True)
        check_int(link.get("click_count"), "promotion_link.click_count")
        check_timestamps(link, ["created_at", "updated_at"], "promotion_link")
        check(str(link.get("url", "")).startswith("http"), "promotion_link.url 不是 URL")
        if link.get("tracking_url"):
            check(str(link["tracking_url"]).startswith("http"), "promotion_link.tracking_url 不是 URL")
    for asset in item.get("generated_assets") or []:
        require_keys(asset, ASSET_KEYS, "generated_asset")
        check_enum(asset.get("asset_type"), {"image", "video"}, "generated_asset.asset_type")
        check_list(asset.get("usage_contexts"), "generated_asset.usage_contexts")
        check_list(asset.get("tags"), "generated_asset.tags")
        check_dict(asset.get("asset_metadata"), "generated_asset.asset_metadata")
        check_int(asset.get("asset_version"), "generated_asset.asset_version")
        check_timestamps(asset, ["created_at", "updated_at"], "generated_asset")
        check(str(asset.get("url", "")).startswith("/uploads/"), "generated_asset.url 不是 /uploads 路径")
    for job in item.get("generation_jobs") or []:
        validate_job(job, f"generation_job[{job.get('id')}]")
    for parse_task in item.get("public_link_parse_tasks") or []:
        validate_parse_task(parse_task, f"parse_task[{parse_task.get('id')}]")
    for competitor in item.get("competitors") or []:
        require_keys(competitor, COMPETITOR_KEYS, "competitor")
        check_enum(competitor.get("platform"), PLATFORMS, "competitor.platform")
        check_money(competitor.get("price"), "competitor.price", nullable=True)
    for monitor in item.get("competitor_monitors") or []:
        require_keys(monitor, MONITOR_KEYS, "competitor_monitor")
        check_list(monitor.get("snapshots"), "competitor_monitor.snapshots")
        for snapshot in monitor.get("snapshots") or []:
            require_keys(snapshot, SNAPSHOT_KEYS, "competitor_monitor.snapshot")
            check_money(snapshot.get("price"), "snapshot.price", nullable=True)
            check_iso(snapshot.get("checked_at"), "snapshot.checked_at")
    for mapping in item.get("platform_mappings") or []:
        require_keys(mapping, MAPPING_KEYS, "platform_mapping")
        check_enum(mapping.get("platform"), PLATFORMS, "platform_mapping.platform")
        check_dict(mapping.get("raw_payload"), "platform_mapping.raw_payload")

for product in products or []:
    dashboard = call("GET", f"/api/v1/products/{product['id']}/ad-experiments/dashboard")
    validate_dashboard(dashboard, f"dashboard[{product['id']}]")

product_runs: dict[int, list[dict[str, Any]]] = {}
for product in products or []:
    product_runs[product["id"]] = call("GET", f"/api/v1/products/{product['id']}/agent-runs")
    check_list(product_runs[product["id"]], "product runs")
    for run in product_runs[product["id"]]:
        validate_run(run, f"AgentRun[{run.get('id')}]")
        check(run.get("product_id") == product["id"], f"运行 {run.get('id')} 商品归属错误")

stores = call("GET", "/api/v1/stores")
check(len(stores) >= 3, "店铺数量不足")
for store in stores or []:
    validate_store(store, f"Store[{store.get('id')}]")
store_page = call("GET", "/api/v1/stores?offset=0&limit=2")
check(len(store_page) == 2, "店铺分页参数未生效")

store_details: dict[int, dict[str, Any]] = {}
for store in stores or []:
    store_id = store["id"]
    store_details[store_id] = call("GET", f"/api/v1/stores/{store_id}")
    summary = call("GET", f"/api/v1/stores/{store_id}/inventory-summary")
    validate_inventory_summary(summary, f"StoreInventorySummary[{store_id}]")
    movements = call("GET", f"/api/v1/stores/{store_id}/inventory-movements")
    check_list(movements, "store movements")
    for movement in movements or []:
        require_keys(movement, STORE_MOVEMENT_KEYS, "StoreInventoryMovementRow")
        check_enum(movement.get("movement_type"), MOVEMENT_TYPES, "store movement.movement_type")
        check(
            movement["before_quantity"] + movement["quantity_delta"] == movement["after_quantity"],
            f"店铺库存流水 {movement.get('id')} 数量链不连续",
        )
        check(
            movement["before_locked_quantity"] + movement["locked_delta"]
            == movement["after_locked_quantity"],
            f"店铺库存流水 {movement.get('id')} 锁定链不连续",
        )
        check_iso(movement.get("created_at"), "store movement.created_at")
    advice = call("POST", f"/api/v1/stores/{store_id}/inventory-advice")
    require_keys(
        advice,
        ["source", "summary", "risks", "replenishment_actions", "operation_actions",
         "ad_controls", "raw_output"],
        "StoreInventoryAdvice",
    )
    for key in ("risks", "replenishment_actions", "operation_actions", "ad_controls"):
        check_list(advice.get(key), f"inventory advice.{key}")
    check_dict(advice.get("raw_output"), "inventory advice.raw_output")

users = call("GET", "/api/v1/users")
check(len(users) == 3, "演示用户数量应为 3")
for user in users or []:
    validate_user(user, f"User[{user.get('id')}]")

settings = call("GET", "/api/v1/model-settings")
require_keys(settings, ["text", "image", "video"], "ModelSettings")
require_keys(settings["text"], ["base_url", "api_key_masked", "has_api_key", "model"], "ModelSettings.text")
require_keys(
    settings["image"],
    ["provider", "base_url", "api_key_masked", "has_api_key", "model", "size",
     "workspace_id", "poll_interval_seconds", "poll_max_attempts"],
    "ModelSettings.image",
)
require_keys(
    settings["video"],
    ["provider", "base_url", "api_key_masked", "has_api_key", "model", "size",
     "duration", "workspace_id", "poll_interval_seconds", "poll_max_attempts"],
    "ModelSettings.video",
)
for target in ("text", "image", "video"):
    check_bool(settings[target]["has_api_key"], f"ModelSettings.{target}.has_api_key")

workspaces = call("GET", "/api/v1/workspaces")
check(len(workspaces) >= 2, "工作区数量不足")
for access in workspaces or []:
    require_keys(access, ["workspace", "membership"], "WorkspaceAccess")
    workspace = access["workspace"]
    membership = access["membership"]
    require_keys(
        workspace,
        ["id", "slug", "name", "status", "settings", "created_at", "updated_at"],
        "Workspace",
    )
    require_keys(
        membership,
        ["id", "workspace_id", "user_id", "role", "status", "created_at", "updated_at"],
        "Membership",
    )
    check_enum(workspace.get("status"), WS_STATUSES, "workspace.status")
    check_enum(membership.get("role"), USER_ROLES, "membership.role")
    check_enum(membership.get("status"), MEMBERSHIP_STATUSES, "membership.status")
    check_dict(workspace.get("settings"), "workspace.settings")
    check_timestamps(workspace, ["created_at", "updated_at"], "workspace")

catalog = call("GET", "/api/v1/workspaces/1/agent/catalog")
require_keys(catalog, ["coordinator", "agents", "tools", "workflows"], "AgentCatalog")
require_keys(catalog["coordinator"], ["key", "version", "description", "tools"], "AgentCatalog.coordinator")
check_list(catalog["coordinator"]["tools"], "coordinator.tools")
check(len(catalog["agents"]) == 8, "专业 Agent 数量应为 8")
check(len(catalog["workflows"]) == 7, "工作流数量应为 7")
check_list(catalog.get("tools"), "catalog.tools")
check(len(catalog["tools"]) == 16, "工具目录数量应为 16")
for agent in catalog["agents"]:
    require_keys(agent, ["key", "version", "description", "tools"], "AgentDefinition")
    check_list(agent.get("tools"), "agent.tools")
tool_keys = {tool.get("key") for tool in catalog.get("tools") or []}
check(len(tool_keys) == len(catalog.get("tools") or []), "工具目录 key 重复")
agent_keys = {agent.get("key") for agent in catalog["agents"]}
check(len(agent_keys) == len(catalog["agents"]), "Agent key 重复")
check(catalog["coordinator"].get("key") not in agent_keys, "协调 Agent 不应出现在专业 Agent 列表中")
for agent in [catalog["coordinator"], *catalog["agents"]]:
    unknown = set(agent.get("tools") or []) - tool_keys
    check(not unknown, f"Agent {agent.get('key')} 引用了未登记工具：{sorted(unknown)}")
for tool in catalog.get("tools") or []:
    require_keys(tool, ["key", "risk_level", "description", "executable"], "ToolDefinition")
    check_enum(tool.get("risk_level"), RISK_LEVELS, "tool.risk_level")
    check_bool(tool.get("executable"), "tool.executable")
    check_str(tool.get("description"), "tool.description", non_empty=True)
workflow_keys = set()
for workflow in catalog["workflows"]:
    require_keys(
        workflow,
        ["key", "version", "title", "description", "agents", "required_context_any",
         "default_risk_level"],
        "WorkflowDefinition",
    )
    check_enum(workflow.get("default_risk_level"), RISK_LEVELS, "workflow.default_risk_level")
    check_list(workflow.get("agents"), "workflow.agents")
    check_list(workflow.get("required_context_any"), "workflow.required_context_any")
    workflow_keys.add(workflow.get("key"))
    unknown_agents = set(workflow.get("agents") or []) - agent_keys
    check(not unknown_agents, f"工作流 {workflow.get('key')} 引用了未登记 Agent：{sorted(unknown_agents)}")
check(len(workflow_keys) == len(catalog["workflows"]), "工作流 key 重复")

all_tasks: dict[int, dict[str, Any]] = {}
for access in workspaces or []:
    workspace_id = access["workspace"]["id"]
    tasks = call("GET", f"/api/v1/workspaces/{workspace_id}/agent/tasks")
    check_list(tasks, "agent tasks")
    completed = call("GET", f"/api/v1/workspaces/{workspace_id}/agent/tasks?task_status=completed")
    check_list(completed, "filtered tasks")
    check(all(task.get("status") == "completed" for task in completed), "task_status 过滤未生效")
    for task in tasks or []:
        validate_task(task, f"AgentTask[{task.get('id')}]")
        check(task.get("workspace_id") == workspace_id, f"任务 {task.get('id')} workspace 归属错误")
        all_tasks[task["id"]] = task
        task_detail = call("GET", f"/api/v1/workspaces/{workspace_id}/agent/tasks/{task['id']}")
        validate_task(task_detail, f"AgentTaskDetail[{task['id']}]")
        task_runs = call("GET", f"/api/v1/workspaces/{workspace_id}/agent/tasks/{task['id']}/runs")
        check_list(task_runs, "task runs")
        for run in task_runs or []:
            validate_run(run, f"TaskRun[{run.get('id')}]")
            check(run.get("task_id") == task["id"], f"运行 {run.get('id')} task_id 错误")
            check(run.get("workspace_id") == workspace_id, f"运行 {run.get('id')} workspace 错误")
            check(run.get("workflow_key") == task.get("workflow_key"), f"运行 {run.get('id')} workflow 与任务不一致")
            task_product = (task.get("context_scope") or {}).get("product_id")
            if task_product is not None and run.get("product_id") is not None:
                check(
                    run.get("product_id") == task_product,
                    f"运行 {run.get('id')} product 与任务上下文不一致",
                )
            if run.get("status") == "awaiting_review":
                check(
                    task.get("status") == "awaiting_approval",
                    f"运行 {run.get('id')} 待复核但任务 {task.get('id')} 状态为 {task.get('status')}",
                )
        # 任务状态必须能由它的运行状态解释，避免前端任务中心展示互相矛盾的进度。
        run_statuses = {run.get("status") for run in task_runs or []}
        expected_run_status = {
            "awaiting_approval": "awaiting_review",
            "running": "running",
            "completed": "completed",
            "failed": "failed",
        }.get(task.get("status"))
        if expected_run_status is not None:
            check(
                expected_run_status in run_statuses,
                f"任务 {task.get('id')} 状态 {task.get('status')} 但运行状态为 {sorted(run_statuses)}",
            )
        if task.get("status") in {"completed", "failed", "cancelled"}:
            check(task.get("finished_at") is not None, f"终态任务 {task.get('id')} 缺少 finished_at")
            check(task.get("cancelled_at") is not None or task.get("status") != "cancelled",
                  f"已取消任务 {task.get('id')} 缺少 cancelled_at")

all_runs: dict[int, dict[str, Any]] = {}
for run in [run for rows in product_runs.values() for run in rows]:
    all_runs[run["id"]] = run
for task_id, task in all_tasks.items():
    workspace_id = task["workspace_id"]
    for run in call("GET", f"/api/v1/workspaces/{workspace_id}/agent/tasks/{task_id}/runs") or []:
        all_runs[run["id"]] = run
for run_id in sorted(all_runs):
    run = call("GET", f"/api/v1/agent-runs/{run_id}")
    validate_run(run, f"AgentRunDetail[{run_id}]")
    if run.get("task_id") is not None:
        task = all_tasks.get(run["task_id"])
        check(task is not None, f"运行 {run_id} 引用了不存在的任务 {run['task_id']}")
        if task is not None:
            check(task["workspace_id"] == run.get("workspace_id"), f"运行 {run_id} 与任务 workspace 不一致")
            check(task["workflow_key"] == run.get("workflow_key"), f"运行 {run_id} 与任务 workflow 不一致")

approvals = call("GET", "/api/v1/workspaces/1/agent/approvals")
check(len(approvals) >= 1, "待审批列表为空")
for approval in approvals or []:
    validate_approval(approval, f"AgentApproval[{approval.get('id')}]")
    check(approval["workspace_id"] == 1, "审批 workspace 归属错误")
    check(approval["task_id"] in all_tasks, f"审批 {approval['id']} 引用了不存在的任务")
    check(approval["run_id"] in all_runs, f"审批 {approval['id']} 引用了不存在的运行")
approved = call("GET", "/api/v1/workspaces/1/agent/approvals?approval_status=approved")
check(all(item.get("status") == "approved" for item in approved), "approval_status 过滤未生效")

all_approvals = call("GET", "/api/v1/workspaces/1/agent/approvals?approval_status=all")
check_list(all_approvals, "全部审批列表")
check(len(all_approvals) >= len(approvals), "approval_status=all 未返回更多记录")
for approval in all_approvals or []:
    validate_approval(approval, f"AgentApproval[{approval.get('id')}]")
    task = all_tasks.get(approval.get("task_id"))
    run = all_runs.get(approval.get("run_id"))
    status = approval.get("status")
    if status == "pending":
        check(
            task is not None and task.get("status") == "awaiting_approval",
            f"待审批 {approval.get('id')} 的任务状态不是 awaiting_approval",
        )
        check(
            run is not None and run.get("status") == "awaiting_review",
            f"待审批 {approval.get('id')} 的运行状态不是 awaiting_review",
        )
    if status in {"approved", "rejected"}:
        check(approval.get("decided_by_user_id") is not None, f"审批 {approval.get('id')} 缺少决策人")
        check(approval.get("decided_at") is not None, f"审批 {approval.get('id')} 缺少决策时间")
    if status == "approved":
        check(
            run is not None and run.get("status") in {"completed", "resume_queued"},
            f"已通过审批 {approval.get('id')} 的运行状态异常",
        )
    if status == "rejected":
        check(run is not None and run.get("status") == "rejected", f"已驳回审批 {approval.get('id')} 的运行状态异常")
    if status == "expired":
        check(approval.get("decided_at") is not None, f"已过期审批 {approval.get('id')} 缺少 decided_at")
        expires = approval.get("expires_at")
        check(
            expires is not None
            and datetime.fromisoformat(expires.replace("Z", "+00:00")) <= DEMO_NOW,
            f"已过期审批 {approval.get('id')} 的 expires_at 未早于 DEMO_NOW",
        )

memories = call("GET", "/api/v1/workspaces/1/agent/memories")
check(len(memories) >= 4, "记忆数量不足")
for memory in memories or []:
    validate_memory(memory, f"AgentMemory[{memory.get('id')}]")
    check(memory["status"] == "active", "默认记忆列表包含非 active 记录")
inactive_memories = call("GET", "/api/v1/workspaces/1/agent/memories?include_inactive=true")
check(len(inactive_memories) >= len(memories), "include_inactive 未返回更多记录")
for memory in inactive_memories:
    validate_memory(memory, f"AgentMemory[{memory.get('id')}]")

conversations = call("GET", "/api/v1/workspaces/1/agent/conversations")
check_list(conversations, "会话列表格式错误")
for conversation in conversations or []:
    require_keys(conversation, CONVERSATION_KEYS, f"AgentConversation[{conversation.get('id')}]")
    check_dict(conversation.get("context_scope"), "conversation.context_scope")
    check_timestamps(conversation, ["created_at", "updated_at"], "conversation")

redirect = call("GET", "/api/v1/links/r/demo-oat", expect=307)
check(redirect.headers.get("location", "").startswith("https://"), "短链未返回落地页跳转")

for name in ("products", "sku-inventory", "performance-records", "field-mapping"):
    note_route("GET", f"/api/v1/workspace/templates/{name}.csv")
    response = client.get(f"/api/v1/workspace/templates/{name}.csv")
    check(response.status_code == 200, f"模板 {name}.csv 下载失败")
    check(response.content.startswith(b"\xef\xbb\xbf"), f"模板 {name}.csv 缺少 UTF-8 BOM")

# ---------------------------------------------------------------------------
# 3. 写接口（全部 POST / PATCH）
# ---------------------------------------------------------------------------
auth = call("POST", "/api/v1/auth/login", json={"email": "owner@demo.local", "password": "demo123456"})
require_keys(auth, ["access_token", "token_type", "user"], "AuthToken")
check(auth.get("token_type") == "bearer", "AuthToken.token_type 不是 bearer")
validate_user(auth["user"], "AuthToken.user")
me = call("GET", "/api/v1/auth/me")
validate_user(me, "AuthMe")

settings = call("PATCH", "/api/v1/model-settings", json={
    "text": {"model": "deepseek-chat-demo"},
    "image": {"poll_interval_seconds": 6, "poll_max_attempts": 24},
    "video": {"duration": 6},
})
check(settings["text"]["model"] == "deepseek-chat-demo", "model-settings PATCH 未生效")
test_result = call("POST", "/api/v1/model-settings/test", json={"target": "text"})
require_keys(test_result, ["target", "ok", "message"], "ModelSettingsTestResult")
check(test_result.get("ok") is True, "模型连通测试未返回 ok")

created_user = call("POST", "/api/v1/users", expect=201, json={
    "email": "qa-user@demo.local", "display_name": "QA 用户", "role": "viewer",
})
validate_user(created_user, "CreatedUser")
updated_user = call("PATCH", f"/api/v1/users/{created_user['id']}", json={
    "display_name": "QA 用户（改）", "role": "operator", "status": "active",
})
validate_user(updated_user, "UpdatedUser")
check(updated_user["role"] == "operator", "用户角色未更新")
check(updated_user["permissions"]["can_edit"] is True, "用户权限未随角色重算")

created_product = call("POST", "/api/v1/products", expect=201, json={
    "name": "QA 演示商品", "platform": "douyin", "price": "19.90", "store_id": 1,
    "category": "食品", "target_audience": "QA 人群",
    "selling_points": ["演示"], "images": [], "product_url": "https://example.com/p/1",
})
validate_product(created_product, "CreatedProduct")
product_id = created_product["id"]
updated_product = call("PATCH", f"/api/v1/products/{product_id}", json={
    "name": "QA 演示商品（已改名）", "price": "21.5", "images": [],
})
validate_product(updated_product, "UpdatedProduct")
check(updated_product["price"] == "21.50", "商品价格未格式化为两位小数字符串")

created_sku = call("POST", f"/api/v1/products/{product_id}/skus", expect=201, json={
    "sku_code": "QA-SKU", "name": "QA 规格", "attributes": {"规格": "1 件"},
    "price": "21.50", "cost": "9.00", "initial_quantity": 10,
    "warning_threshold": 3, "location": "QA 仓",
})
validate_sku(created_sku, "CreatedSku")
sku_id = created_sku["id"]
check(created_sku["inventory_item"]["quantity"] == 10, "新建 SKU 初始库存未写入")
check(len(created_sku["inventory_movements"]) == 1, "新建 SKU 初始库存流水缺失")
check(
    created_sku["inventory_movements"][0]["after_quantity"] == 10,
    "初始库存流水 after_quantity 错误",
)

updated_sku = call("PATCH", f"/api/v1/products/{product_id}/skus/{sku_id}", json={
    "name": "QA 规格（改）", "status": "active", "warning_threshold": 4,
})
validate_sku(updated_sku, "UpdatedSku")
check(updated_sku["inventory_item"]["warning_threshold"] == 4, "SKU 预警线未更新")

movement = call(
    "POST", f"/api/v1/products/{product_id}/skus/{sku_id}/inventory-movements",
    expect=201,
    json={"movement_type": "inbound", "quantity_delta": 5, "locked_delta": 0,
          "reason": "QA 补货", "reference_type": "purchase_order",
          "reference_id": "QA-PO-1", "operator_name": "QA"},
)
require_keys(movement, MOVEMENT_KEYS, "InventoryMovement")
check(movement["before_quantity"] == 10 and movement["after_quantity"] == 15, "库存流水 before/after 错误")
sku_detail = call("GET", f"/api/v1/products/{product_id}")
validate_sku(sku_detail["skus"][0], "SkuAfterMovement")
check(sku_detail["skus"][0]["inventory_item"]["quantity"] == 15, "库存档案未同步")

mapping = call("POST", f"/api/v1/products/{product_id}/platform-mappings", expect=201, json={
    "store_id": 1, "sku_id": sku_id, "platform": "douyin",
    "external_product_id": "qa-ext-1", "external_sku_id": "qa-ext-sku-1",
    "listing_url": "https://example.com/p/1", "status": "active",
    "raw_payload": {"qa": True},
})
require_keys(mapping, MAPPING_KEYS, "PlatformProductMapping")
check_enum(mapping.get("platform"), PLATFORMS, "mapping.platform")

competitor = call("POST", f"/api/v1/products/{product_id}/competitors", expect=201, json={
    "name": "QA 竞品", "platform": "douyin", "url": "https://example.com/c/1",
    "price": "18.50", "sales_hint": "月销 100+", "title": "QA 竞品标题",
    "selling_points": ["便宜"], "review_keywords": ["一般"],
})
require_keys(competitor, COMPETITOR_KEYS, "Competitor")
check_money(competitor.get("price"), "competitor.price")
imported = call("POST", f"/api/v1/products/{product_id}/competitors/import-url", expect=201, json={
    "url": "https://example.com/c/2", "platform": "douyin",
})
require_keys(imported, COMPETITOR_KEYS, "ImportedCompetitor")
parse_task = call("POST", "/api/v1/products/1/competitors/import-url-tasks", expect=201, json={
    "url": "https://example.com/c/3", "platform": "douyin",
})
validate_parse_task(parse_task, "CompetitorParseTask")
product_tasks = call("GET", "/api/v1/products/1")["public_link_parse_tasks"]
check(
    any(task["id"] == parse_task["id"] for task in product_tasks),
    "新建公开链接解析任务未出现在商品详情中",
)
parsed_new_task = call("POST", f"/api/v1/products/1/link-parse-tasks/{parse_task['id']}/run")
check(parsed_new_task["url"] == parse_task["url"], "执行解析任务时命中了错误的记录")

monitor = call("POST", "/api/v1/products/3/competitors/4/monitor", expect=201, json={
    "interval_days": 2, "note": "QA 监控",
})
require_keys(monitor, MONITOR_KEYS, "CompetitorMonitor")
check(monitor["status"] == "active", "新建竞品监控未启用")
product3_monitors = call("GET", "/api/v1/products/3")["competitor_monitors"]
check(any(row["id"] == monitor["id"] for row in product3_monitors), "新建竞品监控未出现在商品详情")
snapshot = call("POST", "/api/v1/products/1/competitor-monitors/1/run", expect=201)
require_keys(snapshot, SNAPSHOT_KEYS, "CompetitorMonitorSnapshot")
check(snapshot["status"] == "succeeded", "竞品监控立即检查未成功")
monitor_after = call("GET", "/api/v1/products/1")
monitor_rows = [row for row in monitor_after["competitor_monitors"] if row["id"] == 1]
check(monitor_rows and monitor_rows[0]["snapshots"][0]["id"] == snapshot["id"], "新快照未排在监控首位")

plan = call("POST", "/api/v1/products/1/creative-plans", expect=201, json={
    "type": "main_image", "title": "QA 主图方案",
    "content": {"angle": "QA"}, "rationale": "QA", "status": "draft",
})
validate_plan(plan, "CreatedPlan")
updated_plan = call("PATCH", f"/api/v1/products/1/creative-plans/{plan['id']}", json={
    "title": "QA 主图方案（改）", "status": "selected",
})
validate_plan(updated_plan, "UpdatedPlan")
check(updated_plan["status"] == "selected", "创意方案状态未更新")

seed_plan = next(row for row in details[1]["creative_plans"] if row["id"] == 101)
seed_asset = seed_plan["content"]["generated_images"][0]
asset_update = call("PATCH", "/api/v1/products/1/creative-plans/101/assets", json={
    "url": seed_asset["url"], "asset_type": "image", "rating": 5,
    "tags": ["QA"], "note": "QA 审核", "status": "通过",
    "asset_version": 2, "usage_contexts": ["主图首屏"],
})
validate_plan(asset_update, "PlanAfterAssetUpdate")
check(asset_update["content"]["generated_images"][0]["rating"] == 5, "方案素材评分未更新")

diagnosis = call("POST", "/api/v1/products/1/diagnoses/generate", expect=201)
require_keys(diagnosis, DIAGNOSIS_KEYS, "ProductDiagnosis")
diagnosis_updated = call("PATCH", f"/api/v1/products/1/diagnoses/{diagnosis['id']}", json={
    "positioning": "QA 定位", "risks": ["QA 风险"],
})
require_keys(diagnosis_updated, DIAGNOSIS_KEYS, "UpdatedDiagnosis")
check(diagnosis_updated["positioning"] == "QA 定位", "诊断定位未更新")

image_plans = call("POST", "/api/v1/products/1/creative-plans/main-images/generate", expect=201)
check_list(image_plans, "generated main image plans")
check(len(image_plans) == 2, "主图方案应生成 2 条")
for item in image_plans:
    validate_plan(item, "GeneratedMainImagePlan")
video_plans = call("POST", "/api/v1/products/1/creative-plans/video-scripts/generate", expect=201,
                   json={"duration_seconds": 8})
check(len(video_plans) == 2, "视频脚本应生成 2 条")
for item in video_plans:
    validate_plan(item, "GeneratedVideoPlan")
    check(item["content"]["duration_seconds"] == 8, "视频脚本时长未按请求设置")

image_job = call("POST", "/api/v1/products/1/creative-plans/101/images/generate", expect=202)
validate_job(image_job, "GeneratedImageJob")
video_job = call("POST", "/api/v1/products/1/creative-plans/102/videos/generate", expect=202)
validate_job(video_job, "GeneratedVideoJob")

cancelled_job = call("POST", "/api/v1/products/4/generation-jobs/1007/cancel")
validate_job(cancelled_job, "CancelledJob")
check(cancelled_job["status"] == "cancelled", "生成任务未取消")
retried_job = call("POST", "/api/v1/products/2/generation-jobs/1004/retry", expect=202)
validate_job(retried_job, "RetriedJob")
check(retried_job["status"] == "succeeded", "失败任务重试后未成功")
sync_result = call("POST", "/api/v1/products/1/assets/sync")
require_keys(sync_result, ["created"], "AssetSyncResult")
check_int(sync_result["created"], "assets sync.created")
parse_run = call("POST", "/api/v1/products/1/link-parse-tasks/1/run")
validate_parse_task(parse_run, "ParsedLinkTask")
check(parse_run["status"] == "succeeded", "链接解析任务未成功")

created_experiment = call("POST", "/api/v1/products/1/ad-experiments", expect=201, json={
    "generated_asset_id": 1, "promotion_link_id": 1, "name": "QA 实验",
    "objective": "QA 目标", "audience": "QA 人群", "daily_budget": "88.8",
    "status": "active", "success_metric": "ROI ≥ 2", "hypothesis": "QA", "note": "QA",
})
require_keys(created_experiment, EXPERIMENT_KEYS, "AdExperiment")
check(created_experiment["daily_budget"] == "88.80", "实验预算未格式化为两位小数")
generated_experiment = call("POST", "/api/v1/products/1/ad-experiments/generate", expect=201)
require_keys(generated_experiment, EXPERIMENT_KEYS, "GeneratedAdExperiment")
patched_experiment = call("PATCH", "/api/v1/products/3/ad-experiments/3", json={
    "status": "archived", "note": "QA 归档",
})
require_keys(patched_experiment, EXPERIMENT_KEYS, "UpdatedAdExperiment")
check(patched_experiment["status"] == "archived", "实验状态未更新")

recommendation = call("POST", "/api/v1/products/1/ad-recommendations/generate", expect=201)
require_keys(recommendation, RECOMMENDATION_KEYS, "AdRecommendation")
confirmed = call("PATCH", f"/api/v1/products/1/ad-recommendations/{recommendation['id']}/confirmation", json={
    "confirmation_status": "confirmed", "confirmation_note": "QA 确认",
})
require_keys(confirmed, RECOMMENDATION_KEYS, "ConfirmedAdRecommendation")
check(confirmed["confirmation_status"] == "confirmed", "投放建议确认未生效")
check(confirmed["confirmed_at"] is not None, "投放建议缺少 confirmed_at")

record = call("POST", "/api/v1/products/1/performance-records", expect=201, json={
    "creative_plan_id": 101, "ad_experiment_id": created_experiment["id"],
    "promotion_link_id": 1, "generated_asset_id": 1,
    "period_start": "2026-11-10", "period_end": "2026-11-16",
    "impressions": 20000, "clicks": 800, "conversions": 40,
    "spend": "400.00", "revenue": "1600.00", "notes": "QA 数据",
})
require_keys(record, PERFORMANCE_KEYS, "PerformanceRecord")
check(record["ctr"] == "0.0400", "CTR 未按 clicks/impressions 计算")
check(record["conversion_rate"] == "0.0500", "转化率未按 conversions/clicks 计算")
check(record["roi"] == "4.0000", "ROI 未按 revenue/spend 计算")
bulk = call("POST", "/api/v1/products/1/performance-records/bulk", expect=201, json={
    "records": [
        {"period_start": "2026-11-17", "period_end": "2026-11-18",
         "impressions": 1000, "clicks": 40, "conversions": 2,
         "spend": "20.00", "revenue": "80.00"},
        {"period_start": "2026-11-19", "period_end": "2026-11-20",
         "impressions": 1200, "clicks": 48, "conversions": 3,
         "spend": "24.00", "revenue": "96.00"},
    ]
})
check(len(bulk) == 2, "批量经营数据应返回 2 条")
for row in bulk:
    require_keys(row, PERFORMANCE_KEYS, "BulkPerformanceRecord")

dashboard = call("GET", "/api/v1/products/1/ad-experiments/dashboard")
validate_dashboard(dashboard, "DashboardAfterWrites")
new_row = next(
    (row for row in dashboard["rows"] if row["ad_experiment_id"] == created_experiment["id"]),
    None,
)
check(new_row is not None, "新建实验未出现在看板")
if new_row is not None:
    check(new_row["record_count"] == 1, "新建实验记录数未更新")
    check(new_row["spend"] == "400.00", "新建实验花费汇总错误")

review_report = call("POST", "/api/v1/products/1/review-reports", expect=201, json={
    "period_start": "2026-11-10", "period_end": "2026-11-16",
    "summary": "QA 复盘", "insights": ["QA 洞察"], "next_actions": ["QA 动作"],
})
require_keys(review_report, REVIEW_REPORT_KEYS, "ReviewReport")
generated_report = call("POST", "/api/v1/products/1/review-reports/generate", expect=201)
require_keys(generated_report, REVIEW_REPORT_KEYS, "GeneratedReviewReport")
updated_report = call("PATCH", f"/api/v1/products/1/review-reports/{review_report['id']}", json={
    "summary": "QA 复盘（改）", "insights": ["QA 洞察 2"],
})
require_keys(updated_report, REVIEW_REPORT_KEYS, "UpdatedReviewReport")
check(updated_report["summary"] == "QA 复盘（改）", "复盘总结未更新")
check(updated_report["insights"] == ["QA 洞察 2"], "复盘洞察未更新")

link = call("POST", "/api/v1/products/1/promotion-links", expect=201, json={
    "label": "QA 链接", "url": "https://example.com/landing",
    "link_type": "tracking", "scenario": "QA 场景", "status": "active", "note": "QA",
})
require_keys(link, LINK_KEYS, "PromotionLink")
check(link["tracking_url"].startswith("https://"), "推广链接缺少追踪参数")
check("eo_tracking_code=" in link["tracking_url"], "推广链接缺少追踪码参数")
generated_links = call("POST", "/api/v1/products/1/promotion-links/generate", expect=201)
check(len(generated_links) == 3, "推广链接应生成 3 条")
existing_codes = {row["short_code"] for row in details[1]["promotion_links"]}
existing_codes.add(link["short_code"])
for item in generated_links:
    require_keys(item, LINK_KEYS, "GeneratedPromotionLink")
    check(item["short_code"] not in existing_codes, "短码重复")

created_store = call("POST", "/api/v1/stores", expect=201, json={
    "name": "QA 店铺", "platform": "jd", "status": "active",
    "external_store_id": "qa-store", "owner_name": "QA", "note": "QA",
})
validate_store(created_store, "CreatedStore")
store_id = created_store["id"]
updated_store = call("PATCH", f"/api/v1/stores/{store_id}", json={
    "name": "QA 店铺（改）", "status": "paused",
})
validate_store(updated_store, "UpdatedStore")
check(updated_store["status"] == "paused", "店铺状态未更新")
empty_summary = call("GET", f"/api/v1/stores/{store_id}/inventory-summary")
validate_inventory_summary(empty_summary, "EmptyStoreSummary")
check(empty_summary["sku_count"] == 0, "新店铺不应有库存行")

account = call("POST", f"/api/v1/stores/{store_id}/platform-accounts", expect=201, json={
    "platform": "jd", "account_name": "QA 账号",
    "external_account_id": "qa-acct", "status": "active",
    "auth_metadata": {"channel": "official_api"}, "note": "QA",
})
require_keys(account, ACCOUNT_KEYS, "PlatformAccount")
authorization = call("POST", f"/api/v1/stores/{store_id}/platform-accounts/{account['id']}/authorization/start", json={
    "auth_type": "oauth2", "redirect_uri": "https://example.com/callback",
    "scopes": ["read"], "callback_url": "https://example.com/cb", "note": "QA",
})
require_keys(authorization, AUTH_KEYS, "PlatformAuthorization")
check(authorization["status"] == "pending", "授权发起后状态应为 pending")
check(not authorization["safety_note"] == "", "授权响应缺少安全说明")
callback = call(
    "POST",
    f"/api/v1/stores/{store_id}/platform-accounts/{account['id']}/authorization/callback-placeholder",
    json={"state": authorization["state"], "status": "authorized",
          "external_account_id": "qa-acct-2", "metadata": {"qa": True}, "note": "QA 回调"},
)
require_keys(callback, AUTH_KEYS, "PlatformAuthorizationCallback")
check(callback["status"] == "authorized", "授权回调状态未更新")

demo_data = call("POST", "/api/v1/workspace/demo-data", expect=201)
require_keys(demo_data, ["store_id", "product_ids", "sku_ids", "message"], "DemoWorkspace")
check_list(demo_data["product_ids"], "demo_data.product_ids")
check_list(demo_data["sku_ids"], "demo_data.sku_ids")

product_import = call("POST", "/api/v1/workspace/imports/products", json={
    "csv_text": "store_name,platform,name,category,price,cost\n"
                "抖音演示店,douyin,QA 导入商品,食品,19.90,9.90\n",
    "commit": True,
})
validate_import_result(product_import, "ProductImportResult")
check(product_import["created_count"] == 1, "商品导入 created_count 错误")
check(product_import["rows"][0]["status"] == "created", "商品导入行状态错误")
check_enum(product_import["rows"][0]["platform"], PLATFORMS, "product_import.row.platform")

sku_import = call("POST", "/api/v1/workspace/imports/sku-inventory", json={
    "csv_text": "product_name,sku_code,sku_name,price,cost,initial_quantity,warning_threshold,location\n"
                "低糖燕麦饼干,QA-1,QA 规格,19.90,9.90,10,2,A-1\n",
    "commit": True,
})
validate_import_result(sku_import, "SkuInventoryImportResult")
check(sku_import["created_count"] == 1, "SKU 导入 created_count 错误")
check(sku_import["rows"][0]["product_id"] == 1, "SKU 导入未解析到商品")

performance_import = call("POST", "/api/v1/workspace/imports/performance-records", json={
    "csv_text": "period_end,external_product_id,period_start,impressions,clicks\n"
                "2026-11-07,demo-oat-cookie,2026-11-01,1000,40\n",
    "commit": True,
})
validate_import_result(performance_import, "PerformanceImportResult")
check(performance_import["created_count"] == 1, "经营数据导入 created_count 错误")
check(performance_import["rows"][0]["period_start"] == "2026-11-01", "经营数据周期列解析错误")
check(performance_import["rows"][0]["period_end"] == "2026-11-07", "经营数据 period_end 解析错误")

scheduler = call("POST", "/api/v1/workspace/competitor-monitors/run-due")
require_keys(
    scheduler,
    ["checked_count", "succeeded_count", "failed_count", "skipped_count", "monitor_ids", "errors"],
    "CompetitorMonitorSchedulerRunResult",
)
check_list(scheduler["monitor_ids"], "scheduler.monitor_ids")
sweep = call("POST", "/api/v1/workspace/generation-jobs/sweep-timeouts")
require_keys(sweep, ["timeout_minutes", "processed_count"], "GenerationJobTimeoutSweepResult")
check_int(sweep["processed_count"], "sweep.processed_count")

pending = next((row for row in approvals if row["status"] == "pending"), None)
check(pending is not None, "没有可用于演示的待审批记录")
if pending:
    decided = call(
        "POST", f"/api/v1/workspaces/1/agent/approvals/{pending['id']}/decision",
        json={"decision": "approve", "note": "演示验收通过"},
    )
    validate_approval(decided, "DecidedApproval")
    check(decided["status"] == "approved", "审批决策未生效")
    decided_task = call("GET", f"/api/v1/workspaces/1/agent/tasks/{pending['task_id']}")
    check(decided_task["status"] == "completed", "审批通过后任务未进入 completed")

conversation = call("POST", "/api/v1/workspaces/1/agent/conversations", expect=201, json={
    "title": "QA 会话", "context_scope": {"product_id": 1},
})
require_keys(conversation, CONVERSATION_KEYS, "CreatedConversation")
message = call(
    "POST", f"/api/v1/workspaces/1/agent/conversations/{conversation['id']}/messages",
    expect=201,
    json={"content": "QA 消息", "structured_content": {"qa": True}},
)
require_keys(message, MESSAGE_KEYS, "AgentConversationMessage")
check(message["role"] == "user", "消息 role 默认值错误")

memory = call("POST", "/api/v1/workspaces/1/agent/memories", expect=201, json={
    "scope_type": "product", "scope_id": "1", "memory_key": "qa_memory",
    "schema_version": "1.0", "content": {"qa": True},
    "source_type": "user_confirmed", "source_reference": {"qa": True},
})
validate_memory(memory, "CreatedMemory")
revoked = call("POST", f"/api/v1/workspaces/1/agent/memories/{memory['id']}/revoke")
validate_memory(revoked, "RevokedMemory")
check(revoked["status"] == "revoked", "记忆撤销未生效")
check(revoked["revoked_at"] is not None, "撤销记忆缺少 revoked_at")

created_task = call("POST", "/api/v1/workspaces/1/agent/tasks", expect=202, json={
    "intent": "检查低糖燕麦饼干的库存与投放风险",
    "workflow_key": "inventory_risk_flow",
    "context_scope": {"product_id": 1},
    "input_payload": {"qa": True},
})
validate_task(created_task, "CreatedTask")
check(created_task["status"] == "queued", "新建任务状态应为 queued")
created_task_runs = call("GET", f"/api/v1/workspaces/1/agent/tasks/{created_task['id']}/runs")
check(len(created_task_runs) == 1, "新建任务应同步创建 1 条运行")
validate_run(created_task_runs[0], "CreatedTaskRun")
check(created_task_runs[0]["status"] == "queued", "新建任务运行状态应为 queued")
cancelled_task = call(
    "POST", f"/api/v1/workspaces/1/agent/tasks/{created_task['id']}/cancel"
)
validate_task(cancelled_task, "CancelledTask")
check(cancelled_task["status"] == "cancelled", "任务取消未生效")
cancelled_runs = call("GET", f"/api/v1/workspaces/1/agent/tasks/{created_task['id']}/runs")
check(all(run["status"] == "cancelled" for run in cancelled_runs), "任务取消未同步取消运行")

new_run = call("POST", "/api/v1/products/1/agent-runs", expect=202, json={
    "workflow_key": "product_diagnosis_flow",
})
validate_run(new_run, "CreatedProductRun")
check(new_run["task_id"] is None, "商品级运行不应绑定任务")
check(new_run["product_id"] == 1, "商品级运行 product_id 错误")
check(
    any(run["id"] == new_run["id"] for run in call("GET", "/api/v1/products/1/agent-runs")),
    "新建商品运行未出现在运行列表",
)

# 跨接口一致性：写接口创建的对象必须能被读接口看到。
detail_after = call("GET", "/api/v1/products/1")
for section, created_id in (
    ("creative_plans", plan["id"]),
    ("diagnoses", diagnosis["id"]),
    ("ad_experiments", created_experiment["id"]),
    ("ad_recommendations", recommendation["id"]),
    ("promotion_links", link["id"]),
    ("performance_records", record["id"]),
    ("review_reports", review_report["id"]),
    ("generation_jobs", image_job["id"]),
):
    check(
        any(row["id"] == created_id for row in detail_after[section]),
        f"新建 {section} 记录 {created_id} 未出现在商品详情",
    )

qa_detail = call("GET", f"/api/v1/products/{product_id}")
check(
    any(row["id"] == mapping["id"] for row in qa_detail["platform_mappings"]),
    "新建平台映射未出现在商品详情",
)
check(
    any(row["id"] == competitor["id"] for row in qa_detail["competitors"]),
    "新建竞品未出现在商品详情",
)
store_after = call("GET", f"/api/v1/stores/{store_id}")
check(
    any(row["id"] == account["id"] for row in store_after["platform_accounts"]),
    "新建平台账号未出现在店铺详情",
)
check(
    any(row["id"] == created_user["id"] for row in call("GET", "/api/v1/users")),
    "新建用户未出现在用户列表",
)

review_candidates: list[dict[str, Any]] = []
for task_id in all_tasks:
    review_candidates.extend(
        call("GET", f"/api/v1/workspaces/1/agent/tasks/{task_id}/runs") or []
    )
review_target = next(
    (run for run in review_candidates if run["status"] in {"awaiting_review", "running"}),
    None,
)
check(review_target is not None, "没有可复核的运行")
if review_target:
    before = len(review_target["reviews"])
    reviewed = call("POST", f"/api/v1/agent-runs/{review_target['id']}/review", expect=202, json={
        "decision": "approve", "note": "QA 复核",
    })
    validate_run(reviewed, "ReviewedAgentRun")
    check(len(reviewed["reviews"]) == before + 1, "复核记录未追加")
    check(reviewed["status"] == "completed", "复核通过后运行未完成")

# ---------------------------------------------------------------------------
# 3.1 404 / 409 回归：错误路径也属于合同的一部分
# ---------------------------------------------------------------------------
for missing_path in (
    "/api/v1/products/999999",
    "/api/v1/stores/999999",
    "/api/v1/agent-runs/999999",
    "/api/v1/workspaces/1/agent/tasks/999999",
):
    call("GET", missing_path, expect=404)
call("PATCH", "/api/v1/users/999999", expect=404, json={"display_name": "不存在"})
call("GET", "/api/v1/links/r/missing-short-code", expect=404)
call("PATCH", "/api/v1/products/999999", expect=404, json={"name": "不存在"})
call("POST", "/api/v1/products/999999/skus", expect=404, json={"sku_code": "X", "name": "X"})
call("POST", "/api/v1/products/1/skus/999999/inventory-movements", expect=404,
     json={"movement_type": "inbound", "quantity_delta": 1})
call("POST", "/api/v1/products/1/creative-plans/999999/images/generate", expect=404)
call("POST", "/api/v1/products/4/generation-jobs/999999/cancel", expect=404)
call("POST", "/api/v1/workspaces/1/agent/approvals/999999/decision", expect=404,
     json={"decision": "approve"})
call("POST", f"/api/v1/stores/{store_id}/platform-accounts/999999/authorization/start",
     expect=404, json={"auth_type": "oauth2"})

duplicate = call("POST", "/api/v1/users", expect=409, json={
    "email": created_user["email"], "display_name": "重复邮箱",
})
check_str(duplicate.get("detail"), "重复邮箱响应.detail", non_empty=True)
call("POST", "/api/v1/workspaces/1/agent/tasks/101/cancel", expect=409)
call("POST", "/api/v1/workspaces/1/agent/memories/5/revoke", expect=409)
decided_twice = call(
    "POST", f"/api/v1/workspaces/1/agent/approvals/{pending['id']}/decision",
    expect=409, json={"decision": "approve"},
)
check(
    decided_twice.get("code") == "APPR_ALREADY_DECIDED",
    f"重复审批缺少 APPR_ALREADY_DECIDED 错误码：{decided_twice}",
)
expired_approval = next((row for row in all_approvals if row.get("status") == "expired"), None)
check(expired_approval is not None, "缺少可验证的已过期审批")
if expired_approval is not None:
    expired_decision = call(
        "POST", f"/api/v1/workspaces/1/agent/approvals/{expired_approval['id']}/decision",
        expect=409, json={"decision": "approve"},
    )
    check(
        expired_decision.get("code") == "APPR_EXPIRED",
        f"过期审批缺少 APPR_EXPIRED 错误码：{expired_decision}",
    )

# 全部 88 条路由都必须被本脚本真实调用过，而不只是出现在 OpenAPI 表中。
uncalled = sorted(EXPECTED_ROUTES - exercised_routes)
check(not uncalled, f"以下路由未被验收脚本实际调用：{uncalled}")

# ---------------------------------------------------------------------------
# 4. 素材存在性
# ---------------------------------------------------------------------------
check(len(media_urls) >= 10, f"响应中素材地址过少：{len(media_urls)}")
for url in sorted(media_urls):
    relative = url.removeprefix("/uploads/")
    check((ASSETS / relative).is_file(), f"素材不存在：{url}")

# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
if failures:
    print(f"FAILED ({len(failures)}):")
    for item in failures:
        print(" -", item)
    raise SystemExit(1)

print(json.dumps({
    "routes": len(actual),
    "media_files": len(media_urls),
    "products": len(products),
    "stores": len(stores),
    "agent_tasks": len(all_tasks),
    "agent_runs": len(all_runs),
    "status": "ok",
}, ensure_ascii=False, indent=2))
