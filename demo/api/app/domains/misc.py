"""演示域 · 健康检查 / 登录 / 用户 / 模型配置 / 工作区导入与维护任务。

演示后端不连接数据库、不调用外部模型，也不依赖任何真实凭证：
登录接受任意非空邮箱和密码，用户与模型配置只是进程内固定数据，
导入接口按 CSV 行数返回稳定的预览/提交结果，模板下载返回可直接使用的 UTF-8 CSV。
写操作只修改当前进程里的列表，服务重启后恢复初始演示数据。
"""

from __future__ import annotations

import copy
import csv
from typing import Annotated, Any

from fastapi import APIRouter, Body, Query, status
from fastapi.responses import PlainTextResponse

from app.common import find, next_id, reject, truthy
from app.constants import (
    DEMO_EMAIL,
    DEMO_PASSWORD,
    DEMO_TOKEN,
    PRODUCT_COFFEE,
    PRODUCT_CUP,
    PRODUCT_EARBUDS,
    PRODUCT_MASK,
    PRODUCT_OAT,
    STORE_DOUYIN,
    USER_OPERATOR,
    USER_OWNER,
    USER_VIEWER,
    date_str,
    ts,
)

router = APIRouter(tags=["demo-misc"])
public_router = APIRouter(tags=["demo-health"])

# 模板响应统一带 UTF-8 BOM，避免中文被 Excel 按本地编码打开成乱码。
UTF8_BOM = "\ufeff"


# ---------------------------------------------------------------------------
# 入参归一化小工具
# ---------------------------------------------------------------------------


def _text(value: Any) -> str | None:
    """把任意输入转成去空白字符串；空值统一返回 None。"""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _int_or_none(value: Any) -> int | None:
    """宽松地把 JSON/表单值转成整数，非法值返回 None。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _mask_api_key(value: Any) -> str | None:
    """演示用脱敏：保留前四位，其余用星号代替；空值视为不更新。"""
    text = _text(value)
    if text is None:
        return None
    return f"{text[:4]}****"


# ---------------------------------------------------------------------------
# 固定演示数据：用户与角色权限
# ---------------------------------------------------------------------------

# 权限完全由角色派生，避免用户记录里出现与角色不一致的权限布尔值。
ROLE_PERMISSIONS: dict[str, dict[str, bool]] = {
    "owner": {
        "can_read": True,
        "can_edit": True,
        "can_manage_users": True,
        "can_confirm_ad_actions": True,
    },
    "operator": {
        "can_read": True,
        "can_edit": True,
        "can_manage_users": False,
        "can_confirm_ad_actions": True,
    },
    "viewer": {
        "can_read": True,
        "can_edit": False,
        "can_manage_users": False,
        "can_confirm_ad_actions": False,
    },
}

USER_ROLES = set(ROLE_PERMISSIONS)
USER_STATUSES = {"active", "disabled"}

# 演示账号提示：owner@demo.local / demo123456；登录接口本身接受任意非空凭据。
DEMO_CREDENTIALS = {"email": DEMO_EMAIL, "password": DEMO_PASSWORD}

USERS: list[dict[str, Any]] = [
    {
        "id": USER_OWNER,
        "email": DEMO_EMAIL,
        "display_name": "张运营",
        "role": "owner",
        "status": "active",
        "last_login_at": ts(hours=2),
        "created_at": ts(days_ago=90),
        "updated_at": ts(days_ago=1),
    },
    {
        "id": USER_OPERATOR,
        "email": "operator@demo.local",
        "display_name": "李投放",
        "role": "operator",
        "status": "active",
        "last_login_at": ts(days_ago=1),
        "created_at": ts(days_ago=80),
        "updated_at": ts(days_ago=3),
    },
    {
        "id": USER_VIEWER,
        "email": "viewer@demo.local",
        "display_name": "王观察",
        "role": "viewer",
        "status": "active",
        "last_login_at": ts(days_ago=7),
        "created_at": ts(days_ago=70),
        "updated_at": ts(days_ago=5),
    },
]


def _user_read(user: dict[str, Any]) -> dict[str, Any]:
    """按 UserAccount 合同组装用户，权限每次从角色实时派生。"""
    role = str(user.get("role") or "viewer")
    return {
        "id": int(user["id"]),
        "email": user["email"],
        "display_name": user.get("display_name"),
        "role": role,
        "status": user.get("status") or "active",
        "permissions": dict(ROLE_PERMISSIONS.get(role, ROLE_PERMISSIONS["viewer"])),
        "last_login_at": user.get("last_login_at"),
        "created_at": user["created_at"],
        "updated_at": user["updated_at"],
    }


# ---------------------------------------------------------------------------
# 固定演示数据：模型配置
# ---------------------------------------------------------------------------

# 只保留脱敏后的 key，演示进程里不存在明文供应商密钥。
MODEL_SETTINGS: dict[str, dict[str, Any]] = {
    "text": {
        "base_url": "https://api.deepseek.com/v1",
        "api_key_masked": "sk-****demo",
        "has_api_key": True,
        "model": "deepseek-chat",
    },
    "image": {
        "provider": "jimeng",
        "base_url": "https://visual.volcengineapi.com",
        "api_key_masked": "AK****:SK****",
        "has_api_key": True,
        "model": "jimeng-3.0",
        "size": "1024*1024",
        "workspace_id": "demo-workspace",
        "poll_interval_seconds": 5,
        "poll_max_attempts": 24,
    },
    "video": {
        "provider": "jimeng",
        "base_url": "https://visual.volcengineapi.com",
        "api_key_masked": "AK****:SK****",
        "has_api_key": True,
        "model": "jimeng-video-3.0",
        "size": "1280*720",
        "duration": 5,
        "workspace_id": "demo-workspace",
        "poll_interval_seconds": 10,
        "poll_max_attempts": 36,
    },
}

# 每个目标允许更新的字段；api_key 单独处理，不进入该白名单。
MODEL_SETTING_FIELDS: dict[str, set[str]] = {
    "text": {"base_url", "model"},
    "image": {
        "provider",
        "base_url",
        "model",
        "size",
        "workspace_id",
        "poll_interval_seconds",
        "poll_max_attempts",
    },
    "video": {
        "provider",
        "base_url",
        "model",
        "size",
        "duration",
        "workspace_id",
        "poll_interval_seconds",
        "poll_max_attempts",
    },
}

MODEL_SETTING_INT_FIELDS = {"poll_interval_seconds", "poll_max_attempts", "duration"}


# ---------------------------------------------------------------------------
# CSV 模板：表头取自真实 workspace.py，数据行用演示商品补齐
# ---------------------------------------------------------------------------

PRODUCT_TEMPLATE = """store_name,platform,name,category,price,cost,target_audience,selling_points,external_product_id,platform_status
抖音演示店,douyin,低糖燕麦饼干,食品,29.90,12.50,关注控糖和代餐的上班族,"低糖;饱腹;独立包装",demo-oat-cookie,online
抖音演示店,douyin,便携冷萃咖啡液,饮品,49.90,22.00,需要快速提神的办公室人群,"三秒速溶;低负担;适合冰饮",demo-coldbrew,online
天猫旗舰店,tmall,轻量保温杯,家居,129.00,58.00,通勤白领和学生群体,"12小时保温;316不锈钢",tmall-cup-500,online
"""

SKU_INVENTORY_TEMPLATE = """product_name,sku_code,sku_name,price,cost,initial_quantity,warning_threshold,location,external_sku_id
低糖燕麦饼干,OAT-12,12 包装,29.90,12.50,100,20,A-01,demo-oat-12
低糖燕麦饼干,OAT-24,24 包装,54.90,24.00,40,15,A-02,demo-oat-24
便携冷萃咖啡液,COFFEE-10,10 条装,49.90,22.00,60,20,A-03,demo-coffee-10
"""

PERFORMANCE_TEMPLATE = """product_name,external_product_id,period_start,period_end,impressions,clicks,conversions,spend,revenue,notes
低糖燕麦饼干,demo-oat-cookie,2026-05-01,2026-05-07,12000,420,38,860.00,3420.00,首周冷启动
便携冷萃咖啡液,demo-coldbrew,2026-05-08,2026-05-14,9800,360,31,720.00,2850.00,第二周优化素材
低糖燕麦饼干,demo-oat-cookie,2026-05-15,2026-05-21,15300,540,52,1040.00,4310.00,复测主图
"""

FIELD_MAPPING_TEMPLATE = """source_field,target_field,required,description
商品名称,name,yes,商品档案名称
平台,platform,yes,"douyin/taobao/tmall/pinduoduo/jd 等"
售价,price,no,商品或 SKU 售价
曝光,impressions,no,经营数据曝光量
点击,clicks,no,经营数据点击量
成交,conversions,no,经营数据成交数
"""


def _template_response(content: str, filename: str) -> PlainTextResponse:
    """返回带 UTF-8 BOM 的 CSV 文本；BOM 保证 Excel 直接打开中文不乱码。"""
    return PlainTextResponse(
        content=f"{UTF8_BOM}{content}",
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# 导入结果：按非空数据行数生成确定性的预览/提交结果
# ---------------------------------------------------------------------------

# 演示商品名称到固定 ID 的映射，让导入行能指回商品主数据。
PRODUCT_IDS_BY_NAME: dict[str, int] = {
    "低糖燕麦饼干": PRODUCT_OAT,
    "便携冷萃咖啡液": PRODUCT_COFFEE,
    "轻量保温杯": PRODUCT_CUP,
    "水润修护面膜": PRODUCT_MASK,
    "蓝牙运动耳机": PRODUCT_EARBUDS,
}

# 商品主数据已占用 1-5，新建导入行从 6 开始；SKU 主数据已占用 1-6，从 7 开始。
IMPORTED_PRODUCT_ID_BASE = 6
IMPORTED_SKU_ID_BASE = 7


def _csv_cells(line: str) -> list[str]:
    """拆一行 CSV；优先用标准库处理引号内的逗号，解析失败时退化为普通拆分。"""
    try:
        return [cell.strip() for cell in next(csv.reader([line]))]
    except (csv.Error, StopIteration):
        return [cell.strip() for cell in line.split(",")]


def _csv_data_lines(csv_text: str) -> list[str]:
    """去掉 BOM 和表头，只保留非空数据行；演示模式不做复杂换行转义。"""
    lines = [line for line in csv_text.lstrip(UTF8_BOM).splitlines() if line.strip()]
    return lines[1:] if lines else []


def _iter_csv_rows(csv_text: str) -> list[tuple[int, list[str]]]:
    """返回 (行号, 单元格) 列表；行号从 2 开始，与真实后端的 DictReader 口径一致。"""
    return [
        (row_number, _csv_cells(line))
        for row_number, line in enumerate(_csv_data_lines(csv_text), start=2)
    ]


def _import_args(payload: dict[str, Any] | None) -> tuple[str, bool]:
    """读取并校验导入请求体；csv_text 为空直接返回 400，commit 统一转布尔。"""
    data = payload or {}
    csv_text = _text(data.get("csv_text"))
    if csv_text is None:
        reject("csv_text 不能为空")
    return csv_text, truthy(data.get("commit"))


def _import_response(rows: list[dict[str, Any]], commit: bool) -> dict[str, Any]:
    """组装三个导入接口共用的结果结构：演示数据全部有效，不产生错误行。"""
    return {
        "commit": commit,
        "total_rows": len(rows),
        "valid_rows": len(rows),
        "created_count": len(rows) if commit else 0,
        "error_count": 0,
        "rows": rows,
    }


def _product_import_rows(csv_text: str, commit: bool) -> list[dict[str, Any]]:
    """商品导入行：表头顺序为 store_name,platform,name,...。"""
    rows: list[dict[str, Any]] = []
    for index, (row_number, cells) in enumerate(_iter_csv_rows(csv_text)):
        store_name = cells[0] if len(cells) > 0 else None
        platform = (cells[1] if len(cells) > 1 else None) or "douyin"
        product_name = cells[2] if len(cells) > 2 else None
        rows.append(
            {
                "row_number": row_number,
                "status": "created" if commit else "valid",
                "errors": [],
                # 预览阶段尚未创建商品，product_id 保持 None，与真实后端一致。
                "product_id": IMPORTED_PRODUCT_ID_BASE + index if commit else None,
                "product_name": product_name or None,
                "store_name": store_name or None,
                "platform": platform,
            }
        )
    return rows


def _sku_inventory_import_rows(csv_text: str, commit: bool) -> list[dict[str, Any]]:
    """SKU 库存导入行：表头顺序为 product_name,sku_code,sku_name,...。"""
    rows: list[dict[str, Any]] = []
    for index, (row_number, cells) in enumerate(_iter_csv_rows(csv_text)):
        product_name = cells[0] if len(cells) > 0 else None
        sku_code = cells[1] if len(cells) > 1 else None
        sku_name = cells[2] if len(cells) > 2 else None
        rows.append(
            {
                "row_number": row_number,
                "status": "created" if commit else "valid",
                "errors": [],
                "product_id": PRODUCT_IDS_BY_NAME.get(product_name or "", PRODUCT_OAT),
                "product_name": product_name or None,
                # 预览阶段不分配 SKU ID，提交后才给出新 ID。
                "sku_id": IMPORTED_SKU_ID_BASE + index if commit else None,
                "sku_code": sku_code or None,
                "sku_name": sku_name or None,
            }
        )
    return rows


def _performance_import_rows(csv_text: str, commit: bool) -> list[dict[str, Any]]:
    """经营数据导入行：表头顺序为 product_name,external_product_id,period_start,period_end,...。"""
    rows: list[dict[str, Any]] = []
    for index, (row_number, cells) in enumerate(_iter_csv_rows(csv_text)):
        product_name = cells[0] if len(cells) > 0 else None
        period_start = cells[2] if len(cells) > 2 else None
        period_end = cells[3] if len(cells) > 3 else None
        rows.append(
            {
                "row_number": row_number,
                "status": "created" if commit else "valid",
                "errors": [],
                "product_id": PRODUCT_IDS_BY_NAME.get(product_name or "", PRODUCT_OAT),
                "product_name": product_name or None,
                # 缺失周期时回落到相对演示时间，保证响应字段稳定可展示。
                "period_start": period_start or date_str(days_ago=7),
                "period_end": period_end or date_str(days_ago=1),
                # 预览阶段不分配记录 ID，提交后才给出新 ID。
                "record_id": 1 + index if commit else None,
            }
        )
    return rows


# ---------------------------------------------------------------------------
# 健康检查（挂载在根路径 /health，不带 /api/v1 前缀）
# ---------------------------------------------------------------------------


@public_router.get("/health")
def health_check() -> dict[str, str]:
    """返回演示服务的固定健康状态，供容器探针和首页状态展示使用。"""
    return {"status": "ok", "mode": "demo", "database": "disabled"}


# ---------------------------------------------------------------------------
# 登录与当前用户
# ---------------------------------------------------------------------------


@router.post("/auth/login")
def login(payload: Annotated[dict[str, Any] | None, Body()] = None) -> dict[str, Any]:
    """演示登录：任意非空邮箱和密码都返回固定的 owner 登录态。"""
    data = payload or {}
    email = _text(data.get("email"))
    password = _text(data.get("password"))
    if email is None or password is None:
        reject("邮箱和密码不能为空")

    owner = find(USERS, USER_OWNER, resource="用户")
    # 登录时间仍由 constants.ts() 生成，保持演示数据的相对时间稳定。
    owner["last_login_at"] = ts()
    return {
        "access_token": DEMO_TOKEN,
        "token_type": "bearer",
        "user": _user_read(owner),
    }


@router.get("/auth/me")
def get_current_user() -> dict[str, Any]:
    """返回固定的 owner 用户；演示模式不校验 Authorization 头。"""
    return _user_read(find(USERS, USER_OWNER, resource="用户"))


# ---------------------------------------------------------------------------
# 用户管理
# ---------------------------------------------------------------------------


@router.get("/users")
def list_users() -> list[dict[str, Any]]:
    """用户列表：按创建时间倒序返回，权限由角色实时派生。"""
    ordered = sorted(
        USERS, key=lambda item: str(item.get("created_at", "")), reverse=True
    )
    return [_user_read(user) for user in ordered]


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """创建用户；邮箱小写去重，密码仅接受不保存（演示模式不需要真实凭据）。"""
    data = payload or {}
    email = _text(data.get("email"))
    if email is None:
        reject("邮箱不能为空")
    email = email.lower()
    if any(str(user.get("email", "")).lower() == email for user in USERS):
        reject("User email already exists", code=status.HTTP_409_CONFLICT)

    role = _text(data.get("role")) or "operator"
    if role not in USER_ROLES:
        reject("用户角色不合法")

    user_status = _text(data.get("status")) or "active"
    if user_status not in USER_STATUSES:
        reject("用户状态不合法")

    display_name = _text(data.get("display_name")) or email.split("@")[0]
    now = ts()
    user = {
        "id": next_id(USERS),
        "email": email,
        "display_name": display_name,
        "role": role,
        "status": user_status,
        "last_login_at": None,
        "created_at": now,
        "updated_at": now,
    }
    USERS.append(user)
    return _user_read(user)


@router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """更新用户资料；role 变更后权限会自动按新角色重新派生。"""
    user = find(USERS, user_id, resource="用户")
    data = payload or {}

    display_name = _text(data.get("display_name"))
    if display_name is not None:
        user["display_name"] = display_name

    role = _text(data.get("role"))
    if role is not None:
        if role not in USER_ROLES:
            reject("用户角色不合法")
        user["role"] = role

    user_status = _text(data.get("status"))
    if user_status is not None:
        if user_status not in USER_STATUSES:
            reject("用户状态不合法")
        user["status"] = user_status

    # password 只做接收不落库：演示登录不校验密码，避免在代码里保存明文。
    user["updated_at"] = ts()
    return _user_read(user)


# ---------------------------------------------------------------------------
# 模型配置
# ---------------------------------------------------------------------------


@router.get("/model-settings")
def get_model_settings() -> dict[str, Any]:
    """读取模型配置；返回值只包含脱敏 key。"""
    return copy.deepcopy(MODEL_SETTINGS)


@router.patch("/model-settings")
def patch_model_settings(
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """按 text/image/video 局部合并配置；空值不覆盖，新 key 只保存脱敏结果。"""
    data = payload or {}
    for target in ("text", "image", "video"):
        updates = data.get(target)
        if not isinstance(updates, dict):
            continue

        current = MODEL_SETTINGS[target]
        for field, value in updates.items():
            if field == "api_key":
                masked = _mask_api_key(value)
                if masked is not None:
                    current["api_key_masked"] = masked
                    current["has_api_key"] = True
                continue

            if field not in MODEL_SETTING_FIELDS[target]:
                continue
            if isinstance(value, str):
                value = value.strip()
                # 空字符串视为「保持原值」，避免保存表单时误清空演示配置。
                if not value:
                    continue
            elif value is None:
                continue

            if field in MODEL_SETTING_INT_FIELDS:
                number = _int_or_none(value)
                if number is None or number < 1:
                    continue
                value = number

            current[field] = value

    return copy.deepcopy(MODEL_SETTINGS)


@router.post("/model-settings/test")
def test_model_settings(
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """连通性测试：不发起真实请求，固定返回成功结果。"""
    target = _text((payload or {}).get("target")) or "text"
    if target not in {"text", "image", "video"}:
        target = "text"
    return {
        "target": target,
        "ok": True,
        "message": "演示模式：已返回固定连通结果（未发起真实请求）。",
    }


# ---------------------------------------------------------------------------
# 工作区演示数据与 CSV 导入
# ---------------------------------------------------------------------------

# 演示数据端点返回的固定 ID：商品与 SKU 对应 catalog 域的初始快照。
DEMO_PRODUCT_IDS = [
    PRODUCT_OAT,
    PRODUCT_COFFEE,
    PRODUCT_CUP,
    PRODUCT_MASK,
    PRODUCT_EARBUDS,
]
DEMO_SKU_IDS = [1, 2, 3, 4, 5, 6]


@router.post("/workspace/demo-data", status_code=status.HTTP_201_CREATED)
def create_demo_workspace() -> dict[str, Any]:
    """创建演示数据：固定数据已在进程内，直接返回可用的店铺/商品/SKU ID。"""
    return {
        "store_id": STORE_DOUYIN,
        "product_ids": list(DEMO_PRODUCT_IDS),
        "sku_ids": list(DEMO_SKU_IDS),
        "message": "演示数据已就绪（固定数据，无需初始化）。",
    }


@router.get("/workspace/templates/products.csv")
def download_product_template() -> PlainTextResponse:
    """下载商品导入模板。"""
    return _template_response(PRODUCT_TEMPLATE, "products-template.csv")


@router.get("/workspace/templates/sku-inventory.csv")
def download_sku_inventory_template() -> PlainTextResponse:
    """下载 SKU 库存导入模板。"""
    return _template_response(SKU_INVENTORY_TEMPLATE, "sku-inventory-template.csv")


@router.get("/workspace/templates/performance-records.csv")
def download_performance_template() -> PlainTextResponse:
    """下载经营数据导入模板。"""
    return _template_response(PERFORMANCE_TEMPLATE, "performance-records-template.csv")


@router.get("/workspace/templates/field-mapping.csv")
def download_field_mapping_template() -> PlainTextResponse:
    """下载字段映射模板。"""
    return _template_response(FIELD_MAPPING_TEMPLATE, "field-mapping-template.csv")


@router.post("/workspace/imports/products")
def import_products_csv(
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """商品 CSV 导入：commit=false 只预览，commit=true 全部标记为已创建。"""
    csv_text, commit = _import_args(payload)
    return _import_response(_product_import_rows(csv_text, commit), commit)


@router.post("/workspace/imports/sku-inventory")
def import_sku_inventory_csv(
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """SKU 库存 CSV 导入：演示数据全部有效，按行返回确定性的预览/提交结果。"""
    csv_text, commit = _import_args(payload)
    return _import_response(_sku_inventory_import_rows(csv_text, commit), commit)


@router.post("/workspace/imports/performance-records")
def import_performance_csv(
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """经营数据 CSV 导入：预览与提交共用同一套行结果，仅状态和 ID 不同。"""
    csv_text, commit = _import_args(payload)
    return _import_response(_performance_import_rows(csv_text, commit), commit)


# ---------------------------------------------------------------------------
# 维护任务：竞品监控调度与生成任务超时清理
# ---------------------------------------------------------------------------


@router.post("/workspace/competitor-monitors/run-due")
def run_due_competitor_monitors(
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    """手动触发到期竞品监控：演示模式固定返回 1 个成功监控。"""
    # limit 只为兼容真实接口签名，演示数据量固定，返回值不随 limit 变化。
    _ = limit
    return {
        "checked_count": 1,
        "succeeded_count": 1,
        "failed_count": 0,
        "skipped_count": 0,
        "monitor_ids": [1],
        "errors": [],
    }


@router.post("/workspace/generation-jobs/sweep-timeouts")
def sweep_generation_job_timeouts(
    timeout_minutes: int = Query(default=30, ge=1, le=1440),
) -> dict[str, Any]:
    """清理卡住的生成任务：演示模式没有运行中任务，固定返回处理 0 条。"""
    return {"timeout_minutes": timeout_minutes, "processed_count": 0}
