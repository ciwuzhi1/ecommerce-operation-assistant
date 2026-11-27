"""固定演示数据共用的 ID、时间与媒体地址常量。

演示后端不连接数据库：所有数据都在进程内，响应内容固定且可复现。
这里集中定义跨域引用的 ID 和素材路径，避免各领域模块各写一套导致前后端对不上。
"""

from datetime import datetime, timedelta, timezone

# 固定“当前时间”，让所有演示数据的相对时间稳定，避免每次请求都漂移。
DEMO_NOW = datetime(2026, 11, 20, 10, 0, 0, tzinfo=timezone.utc)


def ts(days_ago: int = 0, hours: int = 0, minutes: int = 0, seconds: int = 0) -> str:
    """返回相对 DEMO_NOW 的 ISO-8601 UTC 时间字符串。"""
    value = DEMO_NOW - timedelta(days=days_ago, hours=hours, minutes=minutes, seconds=seconds)
    return value.isoformat().replace("+00:00", "Z")


def date_str(days_ago: int = 0) -> str:
    """返回相对 DEMO_NOW 的日期字符串（YYYY-MM-DD）。"""
    return (DEMO_NOW - timedelta(days=days_ago)).date().isoformat()


# ---------------------------------------------------------------------------
# 用户 / 工作区
# ---------------------------------------------------------------------------
USER_OWNER = 1
USER_OPERATOR = 2
USER_VIEWER = 3

WORKSPACE_MAIN = 1
WORKSPACE_LAB = 2

DEMO_EMAIL = "owner@demo.local"
DEMO_PASSWORD = "demo123456"
DEMO_TOKEN = "demo-fixed-token"

# ---------------------------------------------------------------------------
# 店铺 / 商品
# ---------------------------------------------------------------------------
STORE_DOUYIN = 1
STORE_TMALL = 2
STORE_JD = 3

PRODUCT_OAT = 1
PRODUCT_COFFEE = 2
PRODUCT_CUP = 3
PRODUCT_MASK = 4
PRODUCT_EARBUDS = 5

# ---------------------------------------------------------------------------
# 已生成的图片 / 视频素材（从 api/uploads 复制而来，随演示镜像一起分发）
# ---------------------------------------------------------------------------
IMG_OAT_MAIN = "/uploads/generated/main-image-plan-102-271d81fe8d58431086985fa199270b45.png"
IMG_OAT_ALT = "/uploads/generated/main-image-plan-103-05b5fdc26d494c1fb3f9d59526fc1fc6.png"
IMG_COFFEE_MAIN = "/uploads/generated/main-image-plan-19-8736fd09d4cc446f8ed2fb40e75e8057.png"
IMG_COFFEE_ALT = "/uploads/generated/main-image-plan-20-1a744ee95007480194b6aaca5968e9f8.png"
IMG_CUP_MAIN = "/uploads/generated/main-image-plan-7-2e43f113e78b4d4c9be0195f071d5966.png"
IMG_MASK_MAIN = "/uploads/generated/main-image-plan-95-5eaef2f386214677b96da465f814e872.png"

VID_OAT_1 = "/uploads/generated-videos/video-plan-106-5919ee1005994a16b12f7c2a74f39fc9.mp4"
VID_OAT_2 = "/uploads/generated-videos/video-plan-107-c1ba0ac8e8914dc98d511fb1e18e3410.mp4"
VID_COFFEE_1 = "/uploads/generated-videos/video-plan-2-523b0f3963404d04b5a1bad84348f613.mp4"
VID_COFFEE_2 = "/uploads/generated-videos/video-plan-2-84e57cd1089648cc8c577128bcecd698.mp4"
VID_CUP = "/uploads/generated-videos/video-plan-26-f406d64b7c7e4f81ab32f2fb1d405b7c.mp4"
VID_MASK = "/uploads/generated-videos/video-plan-43-2dc85e90778a4069b58ae10a1c59884c.mp4"
VID_EXTRA = "/uploads/generated-videos/video-plan-99-5beaf762f7c34306bb410979ba6ff47f.mp4"

# 商品创建时间等基础时间点（供各领域复用）。
CREATED_AT = ts(days_ago=45)
UPDATED_AT = ts(days_ago=2)
