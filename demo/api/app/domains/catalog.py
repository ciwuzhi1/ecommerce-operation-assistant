"""演示域 · 店铺 / 商品 / SKU / 库存 / 平台映射 / 竞品监控。

演示后端不做真实持久化：这里的列表就是进程内的“数据库”，写接口只修改当前进程的数据，
重启后恢复初始快照。响应结构严格对齐 web/src/types.ts 中的 Product、Store、ProductSku 等类型，
金额统一用两位小数字符串，时间统一由 constants.ts() 生成，保证演示数据稳定可复现。
"""

from __future__ import annotations

import copy
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, Query, status

from app.common import find, next_id, reject
from app.constants import (
    IMG_COFFEE_ALT,
    IMG_COFFEE_MAIN,
    IMG_CUP_MAIN,
    IMG_MASK_MAIN,
    IMG_OAT_ALT,
    IMG_OAT_MAIN,
    ts,
)

router = APIRouter(tags=["demo-catalog"])

# 库存动作的合法取值，与真实后端 InventoryMovementType 保持一致。
MOVEMENT_TYPES = {"inbound", "outbound", "adjustment", "lock", "release"}
ACCOUNT_STATUS_BY_AUTH = {
    "authorized": "active",
    "expired": "expired",
    "disabled": "disabled",
    "failed": "disabled",
}


# ---------------------------------------------------------------------------
# 入参归一化小工具
# ---------------------------------------------------------------------------


def _text(value: Any) -> str | None:
    """把任意输入转成去空白字符串；空值统一返回 None。"""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _int_or(value: Any, default: int = 0) -> int:
    """宽松地把表单字符串转成整数，非法值回落到默认值。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _optional_int(value: Any) -> int | None:
    """可空整数：空字符串、None 表示未绑定。"""
    if value is None or str(value).strip() == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _money(value: Any, default: str | None = None) -> str | None:
    """金额统一格式化为两位小数字符串，例如 29.9 -> "29.90"。"""
    text = _text(value)
    if text is None:
        return default
    try:
        return f"{float(text):.2f}"
    except (TypeError, ValueError):
        return default


def _string_list(value: Any) -> list[str]:
    """列表字段兼容 JSON 数组和逗号分隔字符串两种来源。"""
    if value is None:
        return []
    if isinstance(value, str):
        normalized = value.replace("，", ",").replace("\n", ",")
        return [item.strip() for item in normalized.split(",") if item.strip()]
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return []


def _dict_or_empty(value: Any) -> dict[str, Any]:
    """确保 JSON 对象字段始终可被安全读取。"""
    return dict(value) if isinstance(value, dict) else {}


# ---------------------------------------------------------------------------
# 固定演示数据：店铺与平台账号
# ---------------------------------------------------------------------------

STORES: list[dict[str, Any]] = [
    {
        "id": 1,
        "name": "抖音演示店",
        "platform": "douyin",
        "status": "active",
        "external_store_id": "demo-douyin-store",
        "owner_name": "演示运营",
        "note": "抖音渠道主推低糖食品与便携饮品。",
        "platform_accounts": [
            {
                "id": 1,
                "store_id": 1,
                "platform": "douyin",
                "account_name": "抖音小店主账号",
                "external_account_id": "dy-acct-001",
                "status": "active",
                "auth_metadata": {"auth_channel": "official_api", "region": "cn"},
                "note": "演示授权状态，非真实 token。",
                "created_at": ts(days_ago=55),
                "updated_at": ts(days_ago=3),
            }
        ],
        "created_at": ts(days_ago=60),
        "updated_at": ts(days_ago=1),
    },
    {
        "id": 2,
        "name": "天猫旗舰店",
        "platform": "tmall",
        "status": "active",
        "external_store_id": "demo-tmall-store",
        "owner_name": "李运营",
        "note": "天猫官方旗舰店，覆盖家居与美妆。",
        "platform_accounts": [
            {
                "id": 2,
                "store_id": 2,
                "platform": "tmall",
                "account_name": "天猫旗舰店主账号",
                "external_account_id": "tmall-acct-001",
                "status": "active",
                "auth_metadata": {"auth_channel": "service_provider", "region": "cn"},
                "note": "演示授权状态，非真实 token。",
                "created_at": ts(days_ago=50),
                "updated_at": ts(days_ago=2),
            }
        ],
        "created_at": ts(days_ago=55),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": 3,
        "name": "京东自营店",
        "platform": "jd",
        "status": "paused",
        "external_store_id": "demo-jd-store",
        "owner_name": "王运营",
        "note": "京东自营店暂时停运，仅保留账号与历史数据。",
        "platform_accounts": [
            {
                "id": 3,
                "store_id": 3,
                "platform": "jd",
                "account_name": "京东自营账号",
                "external_account_id": "jd-acct-001",
                "status": "expired",
                "auth_metadata": {"auth_channel": "official_api", "region": "cn"},
                "note": "授权已过期，需重新发起授权。",
                "created_at": ts(days_ago=40),
                "updated_at": ts(days_ago=6),
            }
        ],
        "created_at": ts(days_ago=40),
        "updated_at": ts(days_ago=6),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：商品
# ---------------------------------------------------------------------------

PRODUCTS: list[dict[str, Any]] = [
    {
        "id": 1,
        "store_id": 1,
        "name": "低糖燕麦饼干",
        "platform": "douyin",
        "category": "食品/休闲零食",
        "price": "29.90",
        "cost": "12.50",
        "target_audience": "控糖与轻食人群、办公室加餐的上班族",
        "selling_points": ["低糖", "饱腹", "独立包装"],
        "product_url": "https://haohuo.jinritemai.com/views/product/detail?id=demo-oat-cookie",
        "external_product_id": "demo-oat-cookie",
        "platform_status": "在售",
        "images": [IMG_OAT_MAIN],
        "created_at": ts(days_ago=40),
        "updated_at": ts(days_ago=3),
    },
    {
        "id": 2,
        "store_id": 1,
        "name": "便携冷萃咖啡液",
        "platform": "douyin",
        "category": "饮品/咖啡",
        "price": "49.90",
        "cost": "22.00",
        "target_audience": "通勤、健身与需要快速提神的上班族",
        "selling_points": ["三秒速溶", "低负担", "适合冰饮"],
        "product_url": "https://haohuo.jinritemai.com/views/product/detail?id=demo-coldbrew",
        "external_product_id": "demo-coldbrew",
        "platform_status": "在售",
        "images": [IMG_COFFEE_MAIN],
        "created_at": ts(days_ago=35),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": 3,
        "store_id": 2,
        "name": "轻量保温杯",
        "platform": "tmall",
        "category": "家居/杯具",
        "price": "129.00",
        "cost": "58.00",
        "target_audience": "通勤白领、学生与轻户外人群",
        "selling_points": ["12小时保温", "316不锈钢", "轻至180g"],
        "product_url": "https://detail.tmall.com/item.htm?id=demo-cup-500",
        "external_product_id": "tmall-cup-500",
        "platform_status": "在售",
        "images": [IMG_CUP_MAIN],
        "created_at": ts(days_ago=30),
        "updated_at": ts(days_ago=4),
    },
    {
        "id": 4,
        "store_id": 2,
        "name": "水润修护面膜",
        "platform": "tmall",
        "category": "美妆/面膜",
        "price": "89.00",
        "cost": "36.00",
        "target_audience": "敏感肌、晒后修护与日常补水人群",
        "selling_points": ["敏感肌可用", "玻尿酸", "晒后修护"],
        "product_url": "https://detail.tmall.com/item.htm?id=demo-mask-10",
        "external_product_id": "tmall-mask-10",
        "platform_status": "在售",
        "images": [IMG_MASK_MAIN],
        "created_at": ts(days_ago=25),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": 5,
        "store_id": None,
        "name": "蓝牙运动耳机",
        "platform": "jd",
        "category": "数码/耳机",
        "price": "199.00",
        "cost": "95.00",
        "target_audience": "跑步、健身与通勤听歌人群",
        "selling_points": ["主动降噪", "30小时续航", "运动防汗"],
        "product_url": "https://item.jd.com/demo-earbuds-1.html",
        "external_product_id": None,
        "platform_status": "待上架",
        "images": [],
        "created_at": ts(days_ago=20),
        "updated_at": ts(days_ago=1),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：SKU 与库存档案
# ---------------------------------------------------------------------------

SKUS: list[dict[str, Any]] = [
    {
        "id": 1,
        "product_id": 1,
        "sku_code": "OAT-12",
        "name": "低糖燕麦饼干 12 片装",
        "attributes": {"规格": "12 片/盒", "口味": "原味"},
        "price": "29.90",
        "cost": "12.50",
        "status": "active",
        "inventory_item": {
            "id": 1,
            "sku_id": 1,
            "quantity": 36,
            "locked_quantity": 8,
            "warning_threshold": 20,
            "location": "杭州仓 A-01",
            "created_at": ts(days_ago=40),
            "updated_at": ts(days_ago=5),
        },
        "created_at": ts(days_ago=40),
        "updated_at": ts(days_ago=3),
    },
    {
        "id": 2,
        "product_id": 1,
        "sku_code": "OAT-24",
        "name": "低糖燕麦饼干 24 片家庭装",
        "attributes": {"规格": "24 片/盒", "口味": "原味"},
        "price": "54.90",
        "cost": "24.00",
        "status": "active",
        "inventory_item": {
            "id": 2,
            "sku_id": 2,
            "quantity": 12,
            "locked_quantity": 2,
            "warning_threshold": 15,
            "location": "杭州仓 A-02",
            "created_at": ts(days_ago=38),
            "updated_at": ts(days_ago=3),
        },
        "created_at": ts(days_ago=38),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": 3,
        "product_id": 2,
        "sku_code": "COFFEE-10",
        "name": "便携冷萃咖啡液 10 条装",
        "attributes": {"规格": "10 条/盒", "口味": "无糖"},
        "price": "49.90",
        "cost": "22.00",
        "status": "active",
        "inventory_item": {
            "id": 3,
            "sku_id": 3,
            "quantity": 58,
            "locked_quantity": 6,
            "warning_threshold": 20,
            "location": "杭州仓 A-03",
            "created_at": ts(days_ago=35),
            "updated_at": ts(days_ago=1),
        },
        "created_at": ts(days_ago=35),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": 4,
        "product_id": 3,
        "sku_code": "CUP-500",
        "name": "轻量保温杯 500ml",
        "attributes": {"容量": "500ml", "颜色": "雾白"},
        "price": "129.00",
        "cost": "58.00",
        "status": "active",
        "inventory_item": {
            "id": 4,
            "sku_id": 4,
            "quantity": 8,
            "locked_quantity": 0,
            "warning_threshold": 10,
            "location": "上海仓 B-01",
            "created_at": ts(days_ago=30),
            "updated_at": ts(days_ago=2),
        },
        "created_at": ts(days_ago=30),
        "updated_at": ts(days_ago=4),
    },
    {
        "id": 5,
        "product_id": 4,
        "sku_code": "MASK-10",
        "name": "水润修护面膜 10 片装",
        "attributes": {"规格": "10 片/盒", "肤质": "敏感肌"},
        "price": "89.00",
        "cost": "36.00",
        "status": "active",
        "inventory_item": {
            "id": 5,
            "sku_id": 5,
            "quantity": 120,
            "locked_quantity": 12,
            "warning_threshold": 30,
            "location": "广州仓 C-01",
            "created_at": ts(days_ago=25),
            "updated_at": ts(days_ago=2),
        },
        "created_at": ts(days_ago=25),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": 6,
        "product_id": 5,
        "sku_code": "EARBUDS-1",
        "name": "蓝牙运动耳机 标准版",
        "attributes": {"颜色": "曜石黑", "续航": "30 小时"},
        "price": "199.00",
        "cost": "95.00",
        "status": "active",
        "inventory_item": {
            "id": 6,
            "sku_id": 6,
            "quantity": 45,
            "locked_quantity": 0,
            "warning_threshold": 10,
            "location": "深圳仓 D-01",
            "created_at": ts(days_ago=20),
            "updated_at": ts(days_ago=4),
        },
        "created_at": ts(days_ago=20),
        "updated_at": ts(days_ago=1),
    },
]


# 库存流水集中存放，SKU 详情按 sku_id 组合返回，保证新增流水立即可见。
INVENTORY_MOVEMENTS: list[dict[str, Any]] = [
    {
        "id": 1,
        "inventory_item_id": 1,
        "sku_id": 1,
        "movement_type": "inbound",
        "quantity_delta": 40,
        "locked_delta": 0,
        "before_quantity": 0,
        "after_quantity": 40,
        "before_locked_quantity": 0,
        "after_locked_quantity": 0,
        "reason": "首批入库",
        "reference_type": "purchase_order",
        "reference_id": "PO-2026-001",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=20),
        "updated_at": ts(days_ago=20),
    },
    {
        "id": 2,
        "inventory_item_id": 1,
        "sku_id": 1,
        "movement_type": "lock",
        "quantity_delta": 0,
        "locked_delta": 8,
        "before_quantity": 40,
        "after_quantity": 40,
        "before_locked_quantity": 0,
        "after_locked_quantity": 8,
        "reason": "直播活动预占",
        "reference_type": "campaign",
        "reference_id": "CAMP-2026-01",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=8),
        "updated_at": ts(days_ago=8),
    },
    {
        "id": 3,
        "inventory_item_id": 1,
        "sku_id": 1,
        "movement_type": "outbound",
        "quantity_delta": -4,
        "locked_delta": 0,
        "before_quantity": 40,
        "after_quantity": 36,
        "before_locked_quantity": 8,
        "after_locked_quantity": 8,
        "reason": "订单发货",
        "reference_type": "order",
        "reference_id": "ORD-2026-1001",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=5),
        "updated_at": ts(days_ago=5),
    },
    {
        "id": 4,
        "inventory_item_id": 2,
        "sku_id": 2,
        "movement_type": "inbound",
        "quantity_delta": 20,
        "locked_delta": 0,
        "before_quantity": 0,
        "after_quantity": 20,
        "before_locked_quantity": 0,
        "after_locked_quantity": 0,
        "reason": "首批入库",
        "reference_type": "purchase_order",
        "reference_id": "PO-2026-002",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=18),
        "updated_at": ts(days_ago=18),
    },
    {
        "id": 5,
        "inventory_item_id": 2,
        "sku_id": 2,
        "movement_type": "lock",
        "quantity_delta": 0,
        "locked_delta": 2,
        "before_quantity": 20,
        "after_quantity": 20,
        "before_locked_quantity": 0,
        "after_locked_quantity": 2,
        "reason": "活动预占",
        "reference_type": "campaign",
        "reference_id": "CAMP-2026-02",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=6),
        "updated_at": ts(days_ago=6),
    },
    {
        "id": 6,
        "inventory_item_id": 2,
        "sku_id": 2,
        "movement_type": "outbound",
        "quantity_delta": -8,
        "locked_delta": 0,
        "before_quantity": 20,
        "after_quantity": 12,
        "before_locked_quantity": 2,
        "after_locked_quantity": 2,
        "reason": "订单发货",
        "reference_type": "order",
        "reference_id": "ORD-2026-1002",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=3),
        "updated_at": ts(days_ago=3),
    },
    {
        "id": 7,
        "inventory_item_id": 3,
        "sku_id": 3,
        "movement_type": "inbound",
        "quantity_delta": 60,
        "locked_delta": 0,
        "before_quantity": 0,
        "after_quantity": 60,
        "before_locked_quantity": 0,
        "after_locked_quantity": 0,
        "reason": "补货入库",
        "reference_type": "purchase_order",
        "reference_id": "PO-2026-003",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=16),
        "updated_at": ts(days_ago=16),
    },
    {
        "id": 8,
        "inventory_item_id": 3,
        "sku_id": 3,
        "movement_type": "lock",
        "quantity_delta": 0,
        "locked_delta": 6,
        "before_quantity": 60,
        "after_quantity": 60,
        "before_locked_quantity": 0,
        "after_locked_quantity": 6,
        "reason": "直播活动预占",
        "reference_type": "campaign",
        "reference_id": "CAMP-2026-03",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=4),
        "updated_at": ts(days_ago=4),
    },
    {
        "id": 9,
        "inventory_item_id": 3,
        "sku_id": 3,
        "movement_type": "outbound",
        "quantity_delta": -2,
        "locked_delta": 0,
        "before_quantity": 60,
        "after_quantity": 58,
        "before_locked_quantity": 6,
        "after_locked_quantity": 6,
        "reason": "订单发货",
        "reference_type": "order",
        "reference_id": "ORD-2026-1003",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=1),
        "updated_at": ts(days_ago=1),
    },
    {
        "id": 10,
        "inventory_item_id": 4,
        "sku_id": 4,
        "movement_type": "inbound",
        "quantity_delta": 15,
        "locked_delta": 0,
        "before_quantity": 0,
        "after_quantity": 15,
        "before_locked_quantity": 0,
        "after_locked_quantity": 0,
        "reason": "首批入库",
        "reference_type": "purchase_order",
        "reference_id": "PO-2026-004",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=14),
        "updated_at": ts(days_ago=14),
    },
    {
        "id": 11,
        "inventory_item_id": 4,
        "sku_id": 4,
        "movement_type": "outbound",
        "quantity_delta": -7,
        "locked_delta": 0,
        "before_quantity": 15,
        "after_quantity": 8,
        "before_locked_quantity": 0,
        "after_locked_quantity": 0,
        "reason": "订单发货",
        "reference_type": "order",
        "reference_id": "ORD-2026-1004",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=2),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": 12,
        "inventory_item_id": 5,
        "sku_id": 5,
        "movement_type": "inbound",
        "quantity_delta": 100,
        "locked_delta": 0,
        "before_quantity": 0,
        "after_quantity": 100,
        "before_locked_quantity": 0,
        "after_locked_quantity": 0,
        "reason": "首批入库",
        "reference_type": "purchase_order",
        "reference_id": "PO-2026-005",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=12),
        "updated_at": ts(days_ago=12),
    },
    {
        "id": 13,
        "inventory_item_id": 5,
        "sku_id": 5,
        "movement_type": "inbound",
        "quantity_delta": 30,
        "locked_delta": 0,
        "before_quantity": 100,
        "after_quantity": 130,
        "before_locked_quantity": 0,
        "after_locked_quantity": 0,
        "reason": "补货入库",
        "reference_type": "purchase_order",
        "reference_id": "PO-2026-006",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=9),
        "updated_at": ts(days_ago=9),
    },
    {
        "id": 14,
        "inventory_item_id": 5,
        "sku_id": 5,
        "movement_type": "lock",
        "quantity_delta": 0,
        "locked_delta": 12,
        "before_quantity": 130,
        "after_quantity": 130,
        "before_locked_quantity": 0,
        "after_locked_quantity": 12,
        "reason": "预售订单占用",
        "reference_type": "campaign",
        "reference_id": "CAMP-2026-04",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=5),
        "updated_at": ts(days_ago=5),
    },
    {
        "id": 15,
        "inventory_item_id": 5,
        "sku_id": 5,
        "movement_type": "outbound",
        "quantity_delta": -10,
        "locked_delta": 0,
        "before_quantity": 130,
        "after_quantity": 120,
        "before_locked_quantity": 12,
        "after_locked_quantity": 12,
        "reason": "订单发货",
        "reference_type": "order",
        "reference_id": "ORD-2026-1005",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=2),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": 16,
        "inventory_item_id": 6,
        "sku_id": 6,
        "movement_type": "inbound",
        "quantity_delta": 50,
        "locked_delta": 0,
        "before_quantity": 0,
        "after_quantity": 50,
        "before_locked_quantity": 0,
        "after_locked_quantity": 0,
        "reason": "首批入库",
        "reference_type": "purchase_order",
        "reference_id": "PO-2026-007",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=10),
        "updated_at": ts(days_ago=10),
    },
    {
        "id": 17,
        "inventory_item_id": 6,
        "sku_id": 6,
        "movement_type": "outbound",
        "quantity_delta": -5,
        "locked_delta": 0,
        "before_quantity": 50,
        "after_quantity": 45,
        "before_locked_quantity": 0,
        "after_locked_quantity": 0,
        "reason": "订单发货",
        "reference_type": "order",
        "reference_id": "ORD-2026-1006",
        "operator_name": "演示运营",
        "created_at": ts(days_ago=4),
        "updated_at": ts(days_ago=4),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：平台商品映射
# ---------------------------------------------------------------------------

PLATFORM_MAPPINGS: list[dict[str, Any]] = [
    {
        "id": 1,
        "store_id": 1,
        "product_id": 1,
        "sku_id": 1,
        "platform": "douyin",
        "external_product_id": "demo-oat-cookie",
        "external_sku_id": "dy-oat-12",
        "listing_url": "https://haohuo.jinritemai.com/views/product/detail?id=demo-oat-cookie",
        "status": "active",
        "raw_payload": {"sync_mode": "manual", "note": "演示映射"},
        "created_at": ts(days_ago=20),
        "updated_at": ts(days_ago=3),
    },
    {
        "id": 2,
        "store_id": 1,
        "product_id": 1,
        "sku_id": 2,
        "platform": "douyin",
        "external_product_id": "demo-oat-cookie",
        "external_sku_id": "dy-oat-24",
        "listing_url": "https://haohuo.jinritemai.com/views/product/detail?id=demo-oat-cookie",
        "status": "active",
        "raw_payload": {"sync_mode": "manual", "note": "演示映射"},
        "created_at": ts(days_ago=20),
        "updated_at": ts(days_ago=3),
    },
    {
        "id": 3,
        "store_id": 1,
        "product_id": 2,
        "sku_id": 3,
        "platform": "douyin",
        "external_product_id": "demo-coldbrew",
        "external_sku_id": "dy-coffee-10",
        "listing_url": "https://haohuo.jinritemai.com/views/product/detail?id=demo-coldbrew",
        "status": "active",
        "raw_payload": {"sync_mode": "manual", "note": "演示映射"},
        "created_at": ts(days_ago=16),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": 4,
        "store_id": 2,
        "product_id": 3,
        "sku_id": 4,
        "platform": "tmall",
        "external_product_id": "tmall-cup-500",
        "external_sku_id": "tmall-cup-500-white",
        "listing_url": "https://detail.tmall.com/item.htm?id=demo-cup-500",
        "status": "active",
        "raw_payload": {"sync_mode": "service_provider", "note": "演示映射"},
        "created_at": ts(days_ago=14),
        "updated_at": ts(days_ago=4),
    },
    {
        "id": 5,
        "store_id": 2,
        "product_id": 4,
        "sku_id": 5,
        "platform": "tmall",
        "external_product_id": "tmall-mask-10",
        "external_sku_id": "tmall-mask-10-box",
        "listing_url": "https://detail.tmall.com/item.htm?id=demo-mask-10",
        "status": "active",
        "raw_payload": {"sync_mode": "service_provider", "note": "演示映射"},
        "created_at": ts(days_ago=12),
        "updated_at": ts(days_ago=2),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：竞品与竞品监控
# ---------------------------------------------------------------------------

COMPETITORS: list[dict[str, Any]] = [
    {
        "id": 1,
        "product_id": 1,
        "name": "轻食日记低糖燕麦饼",
        "platform": "douyin",
        "url": "https://haohuo.jinritemai.com/views/product/detail?id=comp-oat-1",
        "price": "27.90",
        "sales_hint": "月销 2.4 万+",
        "title": "轻食日记 低糖燕麦饼干 独立包装 12 片",
        "main_image": IMG_OAT_ALT,
        "selling_points": ["低糖配方", "高纤维饱腹", "独立小包装"],
        "review_keywords": ["不甜", "饱腹感强", "包装便携"],
        "created_at": ts(days_ago=18),
        "updated_at": ts(days_ago=1),
    },
    {
        "id": 2,
        "product_id": 1,
        "name": "谷力方舟全麦脆",
        "platform": "douyin",
        "url": "https://haohuo.jinritemai.com/views/product/detail?id=comp-oat-2",
        "price": "31.50",
        "sales_hint": "月销 8600+",
        "title": "谷力方舟 全麦脆片 早餐代餐",
        "main_image": None,
        "selling_points": ["全麦", "无蔗糖"],
        "review_keywords": ["偏硬", "麦香浓"],
        "created_at": ts(days_ago=15),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": 3,
        "product_id": 2,
        "name": "醒神冷萃咖啡液",
        "platform": "tmall",
        "url": "https://detail.tmall.com/item.htm?id=comp-coffee-1",
        "price": "45.00",
        "sales_hint": "月销 1.1 万+",
        "title": "醒神 冷萃咖啡液 10 条装 无糖",
        "main_image": IMG_COFFEE_ALT,
        "selling_points": ["三秒速溶", "0 糖 0 脂"],
        "review_keywords": ["微苦", "提神快"],
        "created_at": ts(days_ago=14),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": 4,
        "product_id": 3,
        "name": "极简真空保温杯",
        "platform": "tmall",
        "url": "https://detail.tmall.com/item.htm?id=comp-cup-1",
        "price": "119.00",
        "sales_hint": "月销 5300+",
        "title": "极简 真空保温杯 500ml",
        "main_image": None,
        "selling_points": ["316 不锈钢", "6 小时保温"],
        "review_keywords": ["轻", "保温一般"],
        "created_at": ts(days_ago=12),
        "updated_at": ts(days_ago=5),
    },
    {
        "id": 5,
        "product_id": 4,
        "name": "水光玻尿酸面膜",
        "platform": "tmall",
        "url": "https://detail.tmall.com/item.htm?id=comp-mask-1",
        "price": "92.00",
        "sales_hint": "月销 1.8 万+",
        "title": "水光 玻尿酸修护面膜 10 片装",
        "main_image": None,
        "selling_points": ["玻尿酸", "敏感肌适用"],
        "review_keywords": ["精华多", "贴合度好"],
        "created_at": ts(days_ago=10),
        "updated_at": ts(days_ago=1),
    },
]


COMPETITOR_MONITORS: list[dict[str, Any]] = [
    {
        "id": 1,
        "product_id": 1,
        "competitor_id": 1,
        "status": "active",
        "interval_days": 2,
        "last_checked_at": ts(days_ago=1),
        "next_check_at": ts(days_ago=-1),
        "last_snapshot_id": 2,
        "note": "重点跟踪价格与销量提示变化。",
        # 快照按检查时间倒序排列，前端默认取 [0] 作为最新一次结果。
        "snapshots": [
            {
                "id": 2,
                "monitor_id": 1,
                "product_id": 1,
                "competitor_id": 1,
                "checked_at": ts(days_ago=1),
                "status": "succeeded",
                "title": "轻食日记 低糖燕麦饼干 独立包装 12 片",
                "price": "27.90",
                "sales_hint": "月销 2.4 万+",
                "main_image": IMG_OAT_ALT,
                "selling_points": ["低糖配方", "高纤维饱腹", "独立小包装"],
                "changes": [
                    "Price changed: 28.90 -> 27.90",
                    "Sales hint changed: 月销 2.1 万+ -> 月销 2.4 万+",
                ],
                "raw_payload": {
                    "source": "demo",
                    "url": "https://haohuo.jinritemai.com/views/product/detail?id=comp-oat-1",
                },
                "error": None,
            },
            {
                "id": 1,
                "monitor_id": 1,
                "product_id": 1,
                "competitor_id": 1,
                "checked_at": ts(days_ago=3),
                "status": "succeeded",
                "title": "轻食日记 低糖燕麦饼干 独立包装 12 片",
                "price": "28.90",
                "sales_hint": "月销 2.1 万+",
                "main_image": IMG_OAT_ALT,
                "selling_points": ["低糖配方", "高纤维饱腹"],
                "changes": ["Initial snapshot captured"],
                "raw_payload": {
                    "source": "demo",
                    "url": "https://haohuo.jinritemai.com/views/product/detail?id=comp-oat-1",
                },
                "error": None,
            },
        ],
        "created_at": ts(days_ago=14),
        "updated_at": ts(days_ago=1),
    },
    {
        "id": 2,
        "product_id": 1,
        "competitor_id": 2,
        "status": "active",
        "interval_days": 3,
        "last_checked_at": ts(days_ago=2),
        "next_check_at": ts(days_ago=-1),
        "last_snapshot_id": 3,
        "note": "每三天复查一次卖点与价格。",
        "snapshots": [
            {
                "id": 3,
                "monitor_id": 2,
                "product_id": 1,
                "competitor_id": 2,
                "checked_at": ts(days_ago=2),
                "status": "succeeded",
                "title": "谷力方舟 全麦脆片 早餐代餐",
                "price": "31.50",
                "sales_hint": "月销 8600+",
                "main_image": None,
                "selling_points": ["全麦", "无蔗糖"],
                "changes": ["Initial snapshot captured"],
                "raw_payload": {
                    "source": "demo",
                    "url": "https://haohuo.jinritemai.com/views/product/detail?id=comp-oat-2",
                },
                "error": None,
            }
        ],
        "created_at": ts(days_ago=12),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": 3,
        "product_id": 2,
        "competitor_id": 3,
        "status": "active",
        "interval_days": 1,
        "last_checked_at": ts(days_ago=2),
        "next_check_at": ts(days_ago=-1),
        "last_snapshot_id": 4,
        "note": "每日检查咖啡液价格。",
        "snapshots": [
            {
                "id": 4,
                "monitor_id": 3,
                "product_id": 2,
                "competitor_id": 3,
                "checked_at": ts(days_ago=2),
                "status": "succeeded",
                "title": "醒神 冷萃咖啡液 10 条装 无糖",
                "price": "45.00",
                "sales_hint": "月销 1.1 万+",
                "main_image": IMG_COFFEE_ALT,
                "selling_points": ["三秒速溶", "0 糖 0 脂", "冷萃工艺"],
                "changes": ["New selling points: 冷萃工艺"],
                "raw_payload": {
                    "source": "demo",
                    "url": "https://detail.tmall.com/item.htm?id=comp-coffee-1",
                },
                "error": None,
            }
        ],
        "created_at": ts(days_ago=10),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": 4,
        "product_id": 3,
        "competitor_id": 4,
        "status": "paused",
        "interval_days": 7,
        "last_checked_at": ts(days_ago=5),
        "next_check_at": None,
        "last_snapshot_id": 5,
        "note": "暂时暂停，等待新品定价后再开启。",
        "snapshots": [
            {
                "id": 5,
                "monitor_id": 4,
                "product_id": 3,
                "competitor_id": 4,
                "checked_at": ts(days_ago=5),
                "status": "succeeded",
                "title": "极简 真空保温杯 500ml",
                "price": "119.00",
                "sales_hint": "月销 5300+",
                "main_image": None,
                "selling_points": ["316 不锈钢", "6 小时保温"],
                "changes": ["Initial snapshot captured"],
                "raw_payload": {
                    "source": "demo",
                    "url": "https://detail.tmall.com/item.htm?id=comp-cup-1",
                },
                "error": None,
            }
        ],
        "created_at": ts(days_ago=8),
        "updated_at": ts(days_ago=5),
    },
]


# 公开链接解析任务由创意域统一持有：商品详情和 link-parse-tasks/{id}/run
# 都读取同一份列表，避免新建任务在详情里不可见、也不能被执行。
LINK_PARSE_TASKS: list[dict[str, Any]] = []


def _link_parse_task_rows() -> list[dict[str, Any]]:
    """优先复用创意域的公开链接解析任务列表，保持 ID 与详情视图一致。"""
    try:
        from app.domains import creative
    except (ImportError, AttributeError):
        return LINK_PARSE_TASKS
    rows = getattr(creative, "PUBLIC_LINK_PARSE_TASKS", None)
    return rows if isinstance(rows, list) else LINK_PARSE_TASKS


# ---------------------------------------------------------------------------
# 组合视图
# ---------------------------------------------------------------------------


def _store_products(store_id: int) -> list[dict[str, Any]]:
    """取店铺下的商品，按创建时间倒序，贴近真实列表排序。"""
    return sorted(
        (product for product in PRODUCTS if product.get("store_id") == store_id),
        key=lambda item: str(item.get("created_at", "")),
        reverse=True,
    )


def _all_platform_accounts() -> list[dict[str, Any]]:
    """摊平所有店铺的平台账号，用于分配全局唯一 ID。"""
    return [
        account
        for store in STORES
        for account in store.get("platform_accounts", [])
    ]


def _all_snapshots() -> list[dict[str, Any]]:
    """摊平所有监控快照，用于分配全局唯一 ID。"""
    return [
        snapshot
        for monitor in COMPETITOR_MONITORS
        for snapshot in monitor.get("snapshots", [])
    ]


def _find_sku(product_id: int, sku_id: int) -> dict[str, Any]:
    """按商品和 SKU 双条件查找，防止跨商品操作 SKU。"""
    return find(
        [sku for sku in SKUS if sku["product_id"] == product_id],
        sku_id,
        resource="SKU",
    )


def _sku_movements(sku_id: int) -> list[dict[str, Any]]:
    """SKU 流水按时间倒序返回，和真实后端关系排序一致。"""
    return sorted(
        (movement for movement in INVENTORY_MOVEMENTS if movement["sku_id"] == sku_id),
        key=lambda item: (str(item.get("created_at", "")), int(item.get("id", 0))),
        reverse=True,
    )


def _sku_detail(sku: dict[str, Any]) -> dict[str, Any]:
    """组装 ProductSku 详情：SKU 字段 + 库存档案 + 库存流水。"""
    detail = copy.deepcopy(sku)
    detail["inventory_item"] = copy.deepcopy(sku.get("inventory_item"))
    detail["inventory_movements"] = copy.deepcopy(_sku_movements(int(sku["id"])))
    return detail


def _product_sections(product_id: int) -> dict[str, Any]:
    """惰性读取创意/生成域数据，保证本模块在其它域完成前也能导入。"""
    try:
        from app.domains import creative
    except (ImportError, AttributeError):
        return {}
    try:
        sections = creative.for_product(product_id)
    except (ImportError, AttributeError):
        return {}
    return sections if isinstance(sections, dict) else {}


def _product_detail(product: dict[str, Any]) -> dict[str, Any]:
    """组装 ProductDetail：商品基础字段 + 本域四组数据 + 创意域十组数据。"""
    product_id = int(product["id"])
    detail = copy.deepcopy(product)
    detail["skus"] = [
        _sku_detail(sku) for sku in SKUS if sku["product_id"] == product_id
    ]
    detail["platform_mappings"] = copy.deepcopy(
        [mapping for mapping in PLATFORM_MAPPINGS if mapping["product_id"] == product_id]
    )
    detail["competitors"] = copy.deepcopy(
        [competitor for competitor in COMPETITORS if competitor["product_id"] == product_id]
    )
    detail["competitor_monitors"] = copy.deepcopy(
        [monitor for monitor in COMPETITOR_MONITORS if monitor["product_id"] == product_id]
    )

    sections = _product_sections(product_id)
    # 其它域尚未实现时用空列表兜底，避免商品详情页因为缺一个 tab 数据整页失败。
    for key in (
        "creative_plans",
        "performance_records",
        "review_reports",
        "ad_recommendations",
        "ad_experiments",
        "promotion_links",
        "generated_assets",
        "diagnoses",
        "generation_jobs",
        "public_link_parse_tasks",
    ):
        detail[key] = sections.get(key, [])
    return detail


def _store_inventory_rows(store_id: int) -> list[dict[str, Any]]:
    """构建 StoreInventoryRow 列表；只读库存字段，不推断平台真实销量。"""
    rows: list[dict[str, Any]] = []
    for product in _store_products(store_id):
        product_skus = sorted(
            (sku for sku in SKUS if sku["product_id"] == product["id"]),
            key=lambda item: str(item.get("created_at", "")),
            reverse=True,
        )
        for sku in product_skus:
            item = sku.get("inventory_item") or {}
            quantity = int(item.get("quantity", 0))
            locked_quantity = int(item.get("locked_quantity", 0))
            warning_threshold = int(item.get("warning_threshold", 0))
            available_quantity = quantity - locked_quantity
            rows.append(
                {
                    "product_id": product["id"],
                    "product_name": product["name"],
                    "sku_id": sku["id"],
                    "sku_code": sku["sku_code"],
                    "sku_name": sku["name"],
                    "quantity": quantity,
                    "locked_quantity": locked_quantity,
                    "available_quantity": available_quantity,
                    "warning_threshold": warning_threshold,
                    "is_low_stock": warning_threshold > 0
                    and available_quantity <= warning_threshold,
                    "location": item.get("location"),
                }
            )
    return rows


def _build_inventory_advice(
    store: dict[str, Any], rows: list[dict[str, Any]]
) -> dict[str, Any]:
    """基于当前库存行生成规则版建议，固定演示也能随新建 SKU 即时更新。"""
    low_stock_rows = [row for row in rows if row["is_low_stock"]]
    locked_risk_rows = [
        row
        for row in rows
        if row["quantity"] > 0 and row["locked_quantity"] / row["quantity"] >= 0.5
    ]
    no_stock_rows = [row for row in rows if row["available_quantity"] <= 0]

    if not rows:
        summary = f"{store['name']}还没有 SKU 库存数据，建议先补齐 SKU 与初始库存。"
    elif low_stock_rows:
        summary = (
            f"{store['name']}有 {len(low_stock_rows)} 个 SKU 低于预警线，"
            "需要优先处理补货和投放节奏。"
        )
    else:
        summary = f"{store['name']}当前没有低库存 SKU，库存风险较低。"

    risks: list[str] = []
    if low_stock_rows:
        risks.append(f"{len(low_stock_rows)} 个 SKU 可用库存低于或等于预警线。")
    if no_stock_rows:
        risks.append(f"{len(no_stock_rows)} 个 SKU 可用库存为 0，可能影响成交履约。")
    if locked_risk_rows:
        risks.append(
            f"{len(locked_risk_rows)} 个 SKU 锁定库存占比较高，需要检查未发货订单或异常锁定。"
        )
    if not risks:
        risks.append("暂未发现明显库存异常，建议保持每日巡检。")

    replenishment_actions = [
        (
            f"优先补货 {row['product_name']} / {row['sku_code']}，"
            f"当前可用 {row['available_quantity']}，预警线 {row['warning_threshold']}。"
        )
        for row in low_stock_rows[:5]
    ] or ["为核心商品设置预警线，并补齐供应商交期和安全库存。"]

    return {
        "source": "rules",
        "summary": summary,
        "risks": risks,
        "replenishment_actions": replenishment_actions,
        "operation_actions": [
            "检查低库存 SKU 是否仍在主推素材、直播间或投放计划中。",
            "核对锁定库存较高的 SKU，确认是否存在订单未发货或异常占用。",
            "对无平台映射的商品补齐平台商品 ID 和平台 SKU ID，避免跨平台库存对账断点。",
        ],
        "ad_controls": [
            "低库存 SKU 暂缓放量，避免投放带来履约压力。",
            "如果必须继续投放，优先把预算转向库存充足的替代 SKU。",
        ],
        "raw_output": {
            "store_id": store["id"],
            "sku_count": len(rows),
            "low_stock_sku_ids": [row["sku_id"] for row in low_stock_rows],
            "locked_risk_sku_ids": [row["sku_id"] for row in locked_risk_rows],
            "generated_at": ts(),
        },
    }


def _authorization_read(account: dict[str, Any]) -> dict[str, Any]:
    """把账号的授权元数据投影成 PlatformAuthorizationRead。"""
    authorization = _dict_or_empty(
        _dict_or_empty(account.get("auth_metadata")).get("authorization")
    )
    auth_status = authorization.get("status") or "pending"
    return {
        "account_id": account["id"],
        "platform": account["platform"],
        "status": auth_status,
        "auth_type": authorization.get("auth_type") or "oauth2",
        "state": authorization.get("state"),
        "authorization_url": _authorization_url(account, authorization),
        "next_action": _authorization_next_action(auth_status),
        "safety_note": (
            "请使用平台开放 API、服务商 API、用户授权或用户导出的报表；"
            "不要绕过登录、验证码或风控。"
        ),
        "updated_at": account["updated_at"],
    }


def _authorization_url(
    account: dict[str, Any], authorization: dict[str, Any]
) -> str | None:
    """演示授权地址；缺少回调地址或 state 时返回 None。"""
    redirect_uri = authorization.get("redirect_uri")
    state = authorization.get("state")
    if not redirect_uri or not state:
        return None
    return (
        f"{redirect_uri}?platform={account['platform']}"
        f"&account_id={account['id']}&state={state}"
    )


def _authorization_next_action(auth_status: str) -> str:
    """按授权状态给出下一步动作提示。"""
    if auth_status == "pending":
        return "前往平台官方授权页或服务商后台完成授权，然后调用占位回调接口记录结果。"
    if auth_status == "authorized":
        return "授权已记录，后续可以接入官方数据同步任务。"
    if auth_status == "expired":
        return "授权已过期，请重新发起授权。"
    return "授权不可用，请检查平台账号状态或重新授权。"


def _import_competitor_from_url(
    product_id: int, payload: dict[str, Any]
) -> dict[str, Any]:
    """按公开链接导入竞品；同商品同链接幂等返回已有记录。"""
    url = _text(payload.get("url")) or "https://demo.local/competitor"
    for competitor in COMPETITORS:
        if competitor["product_id"] == product_id and competitor.get("url") == url:
            return competitor

    platform = _text(payload.get("platform")) or "douyin"
    host = urlsplit(url).hostname or "公开链接"
    competitor = {
        "id": next_id(COMPETITORS),
        "product_id": product_id,
        "name": f"{host} 竞品",
        "platform": platform,
        "url": url,
        "price": None,
        "sales_hint": None,
        "title": "公开链接导入的竞品商品",
        "main_image": None,
        "selling_points": ["公开链接导入"],
        "review_keywords": [],
        "created_at": ts(),
        "updated_at": ts(),
    }
    COMPETITORS.append(competitor)
    return competitor


# ---------------------------------------------------------------------------
# 商品接口
# ---------------------------------------------------------------------------


@router.get("/products")
def list_products(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[dict[str, Any]]:
    """商品列表：按演示编号正序分页返回 ProductRead，保证首页首条固定为主推商品。"""
    ordered = sorted(PRODUCTS, key=lambda item: int(item.get("id", 0)))
    return ordered[offset : offset + limit]


@router.post("/products", status_code=status.HTTP_201_CREATED)
def create_product(
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """创建商品；只写进程内列表，重启后恢复初始演示数据。"""
    data = payload or {}
    store_id = _optional_int(data.get("store_id"))
    if store_id is not None:
        find(STORES, store_id, resource="店铺")

    product = {
        "id": next_id(PRODUCTS),
        "store_id": store_id,
        "name": _text(data.get("name")) or "未命名商品",
        "platform": _text(data.get("platform")) or "douyin",
        "category": _text(data.get("category")),
        "price": _money(data.get("price")),
        "cost": _money(data.get("cost")),
        "target_audience": _text(data.get("target_audience")),
        "selling_points": _string_list(data.get("selling_points")),
        "product_url": _text(data.get("product_url")),
        "external_product_id": _text(data.get("external_product_id")),
        "platform_status": _text(data.get("platform_status")),
        "images": _string_list(data.get("images")),
        "created_at": ts(),
        "updated_at": ts(),
    }
    PRODUCTS.append(product)
    return product


@router.get("/products/{product_id}")
def get_product(product_id: int) -> dict[str, Any]:
    """商品详情：返回完整的 ProductDetail 合同。"""
    product = find(PRODUCTS, product_id, resource="商品")
    return _product_detail(product)


@router.patch("/products/{product_id}")
def update_product(
    product_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """更新商品基础字段；未传字段保持原值。"""
    product = find(PRODUCTS, product_id, resource="商品")
    data = payload or {}

    if "store_id" in data:
        store_id = _optional_int(data.get("store_id"))
        if store_id is not None:
            find(STORES, store_id, resource="店铺")
        product["store_id"] = store_id
    for field in ("name", "platform"):
        if field in data and _text(data.get(field)) is not None:
            product[field] = _text(data.get(field))
    for field in (
        "category",
        "target_audience",
        "product_url",
        "external_product_id",
        "platform_status",
    ):
        if field in data:
            product[field] = _text(data.get(field))
    for field in ("price", "cost"):
        if field in data:
            product[field] = _money(data.get(field))
    for field in ("selling_points", "images"):
        if field in data:
            product[field] = _string_list(data.get(field))

    product["updated_at"] = ts()
    return product


@router.post("/products/{product_id}/skus", status_code=status.HTTP_201_CREATED)
def create_product_sku(
    product_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """创建 SKU，同时建立库存档案；初始库存会记录一条入库流水。"""
    find(PRODUCTS, product_id, resource="商品")
    data = payload or {}

    sku_id = next_id(SKUS)
    inventory_item = {
        "id": next_id([sku["inventory_item"] for sku in SKUS if sku.get("inventory_item")]),
        "sku_id": sku_id,
        "quantity": 0,
        "locked_quantity": 0,
        "warning_threshold": max(_int_or(data.get("warning_threshold")), 0),
        "location": _text(data.get("location")),
        "created_at": ts(),
        "updated_at": ts(),
    }
    sku = {
        "id": sku_id,
        "product_id": product_id,
        "sku_code": _text(data.get("sku_code")) or f"SKU-{sku_id}",
        "name": _text(data.get("name")) or "未命名规格",
        "attributes": _dict_or_empty(data.get("attributes")),
        "price": _money(data.get("price")),
        "cost": _money(data.get("cost")),
        "status": _text(data.get("status")) or "active",
        "inventory_item": inventory_item,
        "created_at": ts(),
        "updated_at": ts(),
    }
    SKUS.append(sku)

    initial_quantity = max(_int_or(data.get("initial_quantity")), 0)
    if initial_quantity > 0:
        inventory_item["quantity"] = initial_quantity
        movement = {
            "id": next_id(INVENTORY_MOVEMENTS),
            "inventory_item_id": inventory_item["id"],
            "sku_id": sku_id,
            "movement_type": "inbound",
            "quantity_delta": initial_quantity,
            "locked_delta": 0,
            "before_quantity": 0,
            "after_quantity": initial_quantity,
            "before_locked_quantity": 0,
            "after_locked_quantity": 0,
            "reason": "初始库存",
            "reference_type": None,
            "reference_id": None,
            "operator_name": "演示系统",
            "created_at": ts(),
            "updated_at": ts(),
        }
        INVENTORY_MOVEMENTS.append(movement)

    return _sku_detail(sku)


@router.patch("/products/{product_id}/skus/{sku_id}")
def update_product_sku(
    product_id: int,
    sku_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """更新 SKU；预警线和库位写回库存档案。"""
    sku = _find_sku(product_id, sku_id)
    data = payload or {}

    for field in ("sku_code", "name", "status"):
        if field in data and _text(data.get(field)) is not None:
            sku[field] = _text(data.get(field))
    for field in ("price", "cost"):
        if field in data:
            sku[field] = _money(data.get(field))
    if "attributes" in data:
        sku["attributes"] = _dict_or_empty(data.get("attributes"))

    inventory_item = sku.get("inventory_item")
    if inventory_item is None:
        inventory_item = {
            "id": next_id(
                [item["inventory_item"] for item in SKUS if item.get("inventory_item")]
            ),
            "sku_id": sku_id,
            "quantity": 0,
            "locked_quantity": 0,
            "warning_threshold": 0,
            "location": None,
            "created_at": ts(),
            "updated_at": ts(),
        }
        sku["inventory_item"] = inventory_item
    if "warning_threshold" in data:
        inventory_item["warning_threshold"] = max(
            _int_or(data.get("warning_threshold")), 0
        )
    if "location" in data:
        inventory_item["location"] = _text(data.get("location"))
    inventory_item["updated_at"] = ts()
    sku["updated_at"] = ts()
    return _sku_detail(sku)


@router.post(
    "/products/{product_id}/skus/{sku_id}/inventory-movements",
    status_code=status.HTTP_201_CREATED,
)
def create_inventory_movement(
    product_id: int,
    sku_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """写库存流水并同步库存档案；校验规则与真实后端一致。"""
    sku = _find_sku(product_id, sku_id)
    data = payload or {}
    movement_type = _text(data.get("movement_type")) or "adjustment"
    if movement_type not in MOVEMENT_TYPES:
        reject("库存动作类型不合法")

    inventory_item = sku.get("inventory_item")
    if inventory_item is None:
        inventory_item = {
            "id": next_id(
                [item["inventory_item"] for item in SKUS if item.get("inventory_item")]
            ),
            "sku_id": sku_id,
            "quantity": 0,
            "locked_quantity": 0,
            "warning_threshold": 0,
            "location": None,
            "created_at": ts(),
            "updated_at": ts(),
        }
        sku["inventory_item"] = inventory_item

    quantity_delta = _int_or(data.get("quantity_delta"))
    locked_delta = _int_or(data.get("locked_delta"))
    before_quantity = int(inventory_item["quantity"])
    before_locked_quantity = int(inventory_item["locked_quantity"])
    after_quantity = before_quantity + quantity_delta
    after_locked_quantity = before_locked_quantity + locked_delta

    if after_quantity < 0:
        reject("库存数量不能小于 0")
    if after_locked_quantity < 0:
        reject("锁定库存不能小于 0")
    if after_locked_quantity > after_quantity:
        reject("锁定库存不能超过总库存")
    if movement_type == "lock" and locked_delta <= 0:
        reject("锁定库存时 locked_delta 必须大于 0")
    if movement_type == "release" and locked_delta >= 0:
        reject("释放库存时 locked_delta 必须小于 0")

    inventory_item["quantity"] = after_quantity
    inventory_item["locked_quantity"] = after_locked_quantity
    inventory_item["updated_at"] = ts()

    movement = {
        "id": next_id(INVENTORY_MOVEMENTS),
        "inventory_item_id": inventory_item["id"],
        "sku_id": sku_id,
        "movement_type": movement_type,
        "quantity_delta": quantity_delta,
        "locked_delta": locked_delta,
        "before_quantity": before_quantity,
        "after_quantity": after_quantity,
        "before_locked_quantity": before_locked_quantity,
        "after_locked_quantity": after_locked_quantity,
        "reason": _text(data.get("reason")),
        "reference_type": _text(data.get("reference_type")),
        "reference_id": _text(data.get("reference_id")),
        "operator_name": _text(data.get("operator_name")),
        "created_at": ts(),
        "updated_at": ts(),
    }
    INVENTORY_MOVEMENTS.append(movement)
    sku["updated_at"] = ts()
    return movement


@router.post(
    "/products/{product_id}/platform-mappings",
    status_code=status.HTTP_201_CREATED,
)
def create_platform_mapping(
    product_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """创建平台商品映射，校验店铺/商品/SKU 的归属关系。"""
    product = find(PRODUCTS, product_id, resource="商品")
    data = payload or {}

    store_id = _optional_int(data.get("store_id"))
    if (
        store_id is not None
        and product.get("store_id") is not None
        and store_id != product["store_id"]
    ):
        reject("映射店铺与商品所属店铺不一致")
    if store_id is not None:
        find(STORES, store_id, resource="店铺")

    sku_id = _optional_int(data.get("sku_id"))
    if sku_id is not None:
        _find_sku(product_id, sku_id)

    mapping = {
        "id": next_id(PLATFORM_MAPPINGS),
        "store_id": store_id,
        "product_id": product_id,
        "sku_id": sku_id,
        "platform": _text(data.get("platform")) or product["platform"],
        "external_product_id": _text(data.get("external_product_id"))
        or f"demo-external-{product_id}",
        "external_sku_id": _text(data.get("external_sku_id")),
        "listing_url": _text(data.get("listing_url")),
        "status": _text(data.get("status")),
        "raw_payload": _dict_or_empty(data.get("raw_payload")),
        "created_at": ts(),
        "updated_at": ts(),
    }
    PLATFORM_MAPPINGS.append(mapping)
    return mapping


@router.post("/products/{product_id}/competitors", status_code=status.HTTP_201_CREATED)
def create_competitor(
    product_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """手工创建竞品档案。"""
    find(PRODUCTS, product_id, resource="商品")
    data = payload or {}

    competitor = {
        "id": next_id(COMPETITORS),
        "product_id": product_id,
        "name": _text(data.get("name")) or "未命名竞品",
        "platform": _text(data.get("platform")) or "douyin",
        "url": _text(data.get("url")),
        "price": _money(data.get("price")),
        "sales_hint": _text(data.get("sales_hint")),
        "title": _text(data.get("title")),
        "main_image": _text(data.get("main_image")),
        "selling_points": _string_list(data.get("selling_points")),
        "review_keywords": _string_list(data.get("review_keywords")),
        "created_at": ts(),
        "updated_at": ts(),
    }
    COMPETITORS.append(competitor)
    return competitor


@router.post(
    "/products/{product_id}/competitors/import-url",
    status_code=status.HTTP_201_CREATED,
)
def import_competitor_from_url(
    product_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """基于公开商品链接同步导入竞品；同链接幂等。"""
    find(PRODUCTS, product_id, resource="商品")
    return _import_competitor_from_url(product_id, payload or {})


@router.post(
    "/products/{product_id}/competitors/import-url-tasks",
    status_code=status.HTTP_201_CREATED,
)
def create_competitor_url_import_task(
    product_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """创建公开链接解析任务；演示模式直接完成解析，避免任务永远停在等待中。"""
    find(PRODUCTS, product_id, resource="商品")
    data = payload or {}
    url = _text(data.get("url")) or "https://demo.local/competitor"
    platform = _text(data.get("platform")) or "douyin"

    competitor = _import_competitor_from_url(product_id, data)
    tasks = _link_parse_task_rows()
    task = {
        "id": next_id(tasks),
        "product_id": product_id,
        "task_type": "competitor_import",
        "url": url,
        "platform": platform,
        "status": "succeeded",
        "result": {
            "competitor_id": competitor["id"],
            "name": competitor["name"],
            "message": "演示模式已直接完成公开链接解析",
        },
        "error": None,
        "attempts": 1,
        "max_attempts": 3,
        "next_run_at": None,
        "started_at": ts(),
        "finished_at": ts(),
        "created_at": ts(),
        "updated_at": ts(),
    }
    tasks.append(task)
    return task


@router.post(
    "/products/{product_id}/competitors/{competitor_id}/monitor",
    status_code=status.HTTP_201_CREATED,
)
def create_competitor_monitor(
    product_id: int,
    competitor_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """为竞品启用定期监控；同一竞品已启用时幂等返回原监控。"""
    competitor = find(
        [item for item in COMPETITORS if item["product_id"] == product_id],
        competitor_id,
        resource="竞品",
    )
    if not competitor.get("url"):
        reject("竞品缺少链接，无法启用监控")

    for monitor in COMPETITOR_MONITORS:
        if (
            monitor["product_id"] == product_id
            and monitor["competitor_id"] == competitor_id
            and monitor["status"] == "active"
        ):
            return monitor

    data = payload or {}
    interval_days = max(_int_or(data.get("interval_days"), 1), 1)
    monitor = {
        "id": next_id(COMPETITOR_MONITORS),
        "product_id": product_id,
        "competitor_id": competitor_id,
        "status": "active",
        "interval_days": interval_days,
        "last_checked_at": None,
        "next_check_at": ts(days_ago=-interval_days),
        "last_snapshot_id": None,
        "note": _text(data.get("note")),
        "snapshots": [],
        "created_at": ts(),
        "updated_at": ts(),
    }
    COMPETITOR_MONITORS.append(monitor)
    return monitor


@router.post(
    "/products/{product_id}/competitor-monitors/{monitor_id}/run",
    status_code=status.HTTP_201_CREATED,
)
def run_competitor_monitor(
    product_id: int,
    monitor_id: int,
) -> dict[str, Any]:
    """立即执行一次竞品检查，写入快照并推进下次检查时间。"""
    find(PRODUCTS, product_id, resource="商品")
    monitor = find(
        [item for item in COMPETITOR_MONITORS if item["product_id"] == product_id],
        monitor_id,
        resource="竞品监控",
    )
    if monitor["status"] != "active":
        reject("只有启用中的监控可以立即检查")

    competitor = find(COMPETITORS, monitor["competitor_id"], resource="竞品")
    snapshot = {
        "id": next_id(_all_snapshots()),
        "monitor_id": monitor["id"],
        "product_id": product_id,
        "competitor_id": competitor["id"],
        "checked_at": ts(),
        "status": "succeeded",
        "title": competitor.get("title"),
        "price": competitor.get("price"),
        "sales_hint": competitor.get("sales_hint"),
        "main_image": competitor.get("main_image"),
        "selling_points": list(competitor.get("selling_points") or []),
        "changes": ["No obvious change detected"],
        "raw_payload": {"source": "demo", "url": competitor.get("url")},
        "error": None,
    }
    # 新快照插到最前面，前端统一用 snapshots[0] 展示最近一次结果。
    monitor.setdefault("snapshots", []).insert(0, snapshot)
    monitor["last_snapshot_id"] = snapshot["id"]
    monitor["last_checked_at"] = snapshot["checked_at"]
    monitor["next_check_at"] = ts(days_ago=-int(monitor["interval_days"]))
    monitor["updated_at"] = ts()
    return snapshot


# ---------------------------------------------------------------------------
# 店铺接口
# ---------------------------------------------------------------------------


@router.get("/stores")
def list_stores(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[dict[str, Any]]:
    """店铺列表：按创建时间倒序分页返回 StoreRead。"""
    ordered = sorted(
        STORES, key=lambda item: str(item.get("created_at", "")), reverse=True
    )
    return ordered[offset : offset + limit]


@router.post("/stores", status_code=status.HTTP_201_CREATED)
def create_store(
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """创建店铺；平台账号列表初始为空。"""
    data = payload or {}
    store = {
        "id": next_id(STORES),
        "name": _text(data.get("name")) or "未命名店铺",
        "platform": _text(data.get("platform")) or "douyin",
        "status": _text(data.get("status")) or "active",
        "external_store_id": _text(data.get("external_store_id")),
        "owner_name": _text(data.get("owner_name")),
        "note": _text(data.get("note")),
        "platform_accounts": [],
        "created_at": ts(),
        "updated_at": ts(),
    }
    STORES.append(store)
    return store


@router.get("/stores/{store_id}")
def get_store(store_id: int) -> dict[str, Any]:
    """店铺详情，包含平台账号列表。"""
    return find(STORES, store_id, resource="店铺")


@router.patch("/stores/{store_id}")
def update_store(
    store_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """更新店铺基础字段。"""
    store = find(STORES, store_id, resource="店铺")
    data = payload or {}
    for field in (
        "name",
        "platform",
        "status",
        "external_store_id",
        "owner_name",
        "note",
    ):
        if field in data:
            if field == "name" and _text(data.get(field)) is None:
                continue
            store[field] = _text(data.get(field))
    store["updated_at"] = ts()
    return store


@router.get("/stores/{store_id}/inventory-summary")
def get_store_inventory_summary(store_id: int) -> dict[str, Any]:
    """店铺库存汇总：按 SKU 汇总数量、锁定、可用与低库存数量。"""
    find(STORES, store_id, resource="店铺")
    rows = _store_inventory_rows(store_id)
    return {
        "store_id": store_id,
        "sku_count": len(rows),
        "total_quantity": sum(row["quantity"] for row in rows),
        "total_locked_quantity": sum(row["locked_quantity"] for row in rows),
        "total_available_quantity": sum(row["available_quantity"] for row in rows),
        "low_stock_count": sum(1 for row in rows if row["is_low_stock"]),
        "rows": rows,
    }


@router.post("/stores/{store_id}/inventory-advice")
def generate_store_inventory_advice(store_id: int) -> dict[str, Any]:
    """生成库存运营建议；演示模式固定走规则版，不调用外部模型。"""
    store = find(STORES, store_id, resource="店铺")
    return _build_inventory_advice(store, _store_inventory_rows(store_id))


@router.get("/stores/{store_id}/inventory-movements")
def list_store_inventory_movements(
    store_id: int,
    limit: int = Query(default=50, ge=1, le=100),
) -> list[dict[str, Any]]:
    """店铺库存流水：跨 SKU 汇总后按时间倒序返回。"""
    find(STORES, store_id, resource="店铺")
    products_by_id = {
        product["id"]: product for product in _store_products(store_id)
    }
    skus_by_id = {
        sku["id"]: sku
        for sku in SKUS
        if sku["product_id"] in products_by_id
    }

    rows: list[dict[str, Any]] = []
    ordered = sorted(
        INVENTORY_MOVEMENTS,
        key=lambda item: (str(item.get("created_at", "")), int(item.get("id", 0))),
        reverse=True,
    )
    for movement in ordered:
        sku = skus_by_id.get(movement["sku_id"])
        if sku is None:
            continue
        product = products_by_id[sku["product_id"]]
        rows.append(
            {
                "id": movement["id"],
                "product_id": product["id"],
                "product_name": product["name"],
                "sku_id": sku["id"],
                "sku_code": sku["sku_code"],
                "sku_name": sku["name"],
                "movement_type": movement["movement_type"],
                "quantity_delta": movement["quantity_delta"],
                "locked_delta": movement["locked_delta"],
                "before_quantity": movement["before_quantity"],
                "after_quantity": movement["after_quantity"],
                "before_locked_quantity": movement["before_locked_quantity"],
                "after_locked_quantity": movement["after_locked_quantity"],
                "reason": movement.get("reason"),
                "operator_name": movement.get("operator_name"),
                "created_at": movement["created_at"],
            }
        )
        if len(rows) >= limit:
            break
    return rows


@router.post(
    "/stores/{store_id}/platform-accounts",
    status_code=status.HTTP_201_CREATED,
)
def create_platform_account(
    store_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """为店铺新增平台账号；只保存非敏感授权元数据。"""
    store = find(STORES, store_id, resource="店铺")
    data = payload or {}
    account = {
        "id": next_id(_all_platform_accounts()),
        "store_id": store_id,
        "platform": _text(data.get("platform")) or store["platform"],
        "account_name": _text(data.get("account_name"))
        or f"{store['name']} 账号",
        "external_account_id": _text(data.get("external_account_id")),
        "status": _text(data.get("status")) or "active",
        "auth_metadata": _dict_or_empty(data.get("auth_metadata")),
        "note": _text(data.get("note")),
        "created_at": ts(),
        "updated_at": ts(),
    }
    store.setdefault("platform_accounts", []).append(account)
    store["updated_at"] = ts()
    return account


@router.post(
    "/stores/{store_id}/platform-accounts/{account_id}/authorization/start",
)
def start_platform_authorization(
    store_id: int,
    account_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """发起平台授权占位流程；不保存密码、Cookie 或真实 token。"""
    store = find(STORES, store_id, resource="店铺")
    account = find(
        store.get("platform_accounts", []), account_id, resource="平台账号"
    )
    data = payload or {}

    metadata = _dict_or_empty(account.get("auth_metadata"))
    metadata["authorization"] = {
        "status": "pending",
        "auth_type": _text(data.get("auth_type")) or "oauth2",
        "state": f"demo-state-{store_id}-{account_id}",
        "redirect_uri": _text(data.get("redirect_uri")),
        "callback_url": _text(data.get("callback_url")),
        "scopes": _string_list(data.get("scopes")),
        "note": _text(data.get("note")),
        "requested_at": ts(),
        "safety_boundary": (
            "仅支持官方 API、服务商 API、用户授权或用户导出的数据，"
            "不实现绕过登录/验证码/风控的采集。"
        ),
    }
    account["auth_metadata"] = metadata
    account["updated_at"] = ts()
    return _authorization_read(account)


@router.post(
    "/stores/{store_id}/platform-accounts/{account_id}/authorization/callback-placeholder",
)
def record_platform_authorization_callback(
    store_id: int,
    account_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """记录授权回调占位结果；state 不匹配时拒绝，避免串号。"""
    store = find(STORES, store_id, resource="店铺")
    account = find(
        store.get("platform_accounts", []), account_id, resource="平台账号"
    )
    data = payload or {}

    metadata = _dict_or_empty(account.get("auth_metadata"))
    authorization = _dict_or_empty(metadata.get("authorization"))
    if authorization.get("state") != _text(data.get("state")):
        reject("Authorization state mismatch")

    auth_status = _text(data.get("status")) or "failed"
    authorization.update(
        {
            "status": auth_status,
            "external_account_id": _text(data.get("external_account_id")),
            "provider_metadata": _dict_or_empty(data.get("metadata")),
            "note": _text(data.get("note")),
            "updated_at": ts(),
        }
    )
    metadata["authorization"] = authorization
    account["auth_metadata"] = metadata
    external_account_id = _text(data.get("external_account_id"))
    if external_account_id:
        account["external_account_id"] = external_account_id
    account["status"] = ACCOUNT_STATUS_BY_AUTH.get(auth_status, "disabled")
    account["updated_at"] = ts()
    return _authorization_read(account)
