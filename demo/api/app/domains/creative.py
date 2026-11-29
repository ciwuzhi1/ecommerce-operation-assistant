"""创意、诊断、投放、推广、经营数据与复盘领域的固定演示数据与接口。

本模块只使用进程内固定数据，不连接数据库、不调用模型服务、不投递后台任务。
所有写操作只修改当前进程里的列表，服务重启后自动恢复为初始演示数据。
"""

from __future__ import annotations

import copy
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from fastapi import APIRouter, Body, HTTPException, status
from fastapi.responses import RedirectResponse

from app import constants as const
from app.common import next_id, not_found, reject

router = APIRouter(tags=["demo-creative"])


# ---------------------------------------------------------------------------
# 商品基础资料（仅本领域内使用，商品主数据由 catalog 领域维护）
# ---------------------------------------------------------------------------
PRODUCTS: dict[int, dict[str, Any]] = {
    const.PRODUCT_OAT: {
        "name": "低糖燕麦饼干",
        "category": "食品/休闲零食",
        "price": "29.90",
        "target_audience": "控糖与轻食人群、办公室加餐的上班族",
        "selling_points": ["低糖", "饱腹", "独立包装"],
        "product_url": "https://haohuo.jinritemai.com/views/product/detail?id=demo-oat-cookie",
        "platform": "douyin",
    },
    const.PRODUCT_COFFEE: {
        "name": "便携冷萃咖啡液",
        "category": "饮品/咖啡",
        "price": "49.90",
        "target_audience": "通勤、健身与需要快速提神的上班族",
        "selling_points": ["三秒速溶", "低负担", "适合冰饮"],
        "product_url": "https://haohuo.jinritemai.com/views/product/detail?id=demo-coldbrew",
        "platform": "douyin",
    },
    const.PRODUCT_CUP: {
        "name": "轻量保温杯",
        "category": "家居/杯具",
        "price": "129.00",
        "target_audience": "通勤白领、学生与轻户外人群",
        "selling_points": ["12小时保温", "316不锈钢", "轻至180g"],
        "product_url": "https://detail.tmall.com/item.htm?id=demo-cup-500",
        "platform": "tmall",
    },
    const.PRODUCT_MASK: {
        "name": "水润修护面膜",
        "category": "美妆/面膜",
        "price": "89.00",
        "target_audience": "敏感肌、晒后修护与日常补水人群",
        "selling_points": ["敏感肌可用", "玻尿酸", "晒后修护"],
        "product_url": "https://detail.tmall.com/item.htm?id=demo-mask-10",
        "platform": "tmall",
    },
    const.PRODUCT_EARBUDS: {
        "name": "蓝牙运动耳机",
        "category": "数码/耳机",
        "price": "199.00",
        "target_audience": "跑步、健身与通勤听歌人群",
        "selling_points": ["主动降噪", "30小时续航", "运动防汗"],
        "product_url": "https://item.jd.com/demo-earbuds-1.html",
        "platform": "jd",
    },
}

# 商品对应的已生成媒体，与 constants 中的路径严格一致。
IMAGES_BY_PRODUCT: dict[int, list[str]] = {
    const.PRODUCT_OAT: [const.IMG_OAT_MAIN, const.IMG_OAT_ALT],
    const.PRODUCT_COFFEE: [const.IMG_COFFEE_MAIN, const.IMG_COFFEE_ALT],
    const.PRODUCT_CUP: [const.IMG_CUP_MAIN],
    const.PRODUCT_MASK: [const.IMG_MASK_MAIN],
    const.PRODUCT_EARBUDS: [],
}

VIDEOS_BY_PRODUCT: dict[int, list[str]] = {
    const.PRODUCT_OAT: [const.VID_OAT_1, const.VID_OAT_2],
    const.PRODUCT_COFFEE: [const.VID_COFFEE_1, const.VID_COFFEE_2],
    const.PRODUCT_CUP: [const.VID_CUP],
    const.PRODUCT_MASK: [const.VID_MASK, const.VID_EXTRA],
    const.PRODUCT_EARBUDS: [],
}


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _require_product(product_id: int) -> dict[str, Any]:
    """确认演示商品存在，否则返回与真实后端一致的 404。"""
    product = PRODUCTS.get(product_id)
    if product is None:
        raise not_found("商品", product_id)
    return product


def _require_row(
    rows: list[dict[str, Any]],
    row_id: int,
    product_id: int,
    resource: str,
) -> dict[str, Any]:
    """按商品归属查找记录，避免跨商品读取或改写演示数据。"""
    for row in rows:
        if int(row.get("id", -1)) == int(row_id) and int(row.get("product_id", -1)) == int(product_id):
            return row
    raise not_found(resource, row_id)


def _dec(value: Any) -> Decimal | None:
    """把数字或数字字符串转成 Decimal，非法值按缺失处理。"""
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (ArithmeticError, ValueError):
        return None


def _int_or_none(value: Any) -> int | None:
    """把输入转成整数，保留 None 语义。"""
    number = _dec(value)
    if number is None:
        return None
    return int(number)


def _ratio_str(numerator: Any, denominator: Any, quantum: str = "0.0001") -> str | None:
    """计算比率并输出固定小数位字符串；分母为 0 时返回 None。"""
    num = _dec(numerator)
    den = _dec(denominator)
    if num is None or den is None or den <= 0:
        return None
    return str((num / den).quantize(Decimal(quantum), rounding=ROUND_HALF_UP))


def _quantize_text(value: Any, quantum: str) -> str | None:
    """把外部填写的指标统一成字符串小数位。"""
    number = _dec(value)
    if number is None:
        return None
    return str(number.quantize(Decimal(quantum), rounding=ROUND_HALF_UP))


def _money_str(value: Any) -> str | None:
    """金额统一输出两位小数字符串。"""
    return _quantize_text(value, "0.01")


def _asset_entry(
    url: str,
    asset_type: str,
    *,
    size: str,
    rating: int,
    usage_contexts: list[str],
    tags: list[str],
    note: str,
    status: str = "通过",
    duration: int | None = None,
) -> dict[str, Any]:
    """构造创意方案 content 中内嵌的生成素材摘要。"""
    entry: dict[str, Any] = {
        "url": url,
        "model": "demo",
        "size": size,
        "status": status,
        "asset_version": 1,
        "usage_contexts": usage_contexts,
        "rating": rating,
        "tags": tags,
        "note": note,
    }
    if duration is not None:
        entry["duration"] = duration
    return entry


def _event(
    event_id: int,
    job_id: int,
    event_type: str,
    job_status: str | None,
    message: str,
    *,
    payload: dict[str, Any] | None = None,
    worker_id: str | None = None,
    created_at: str,
) -> dict[str, Any]:
    """构造生成任务事件。"""
    return {
        "id": event_id,
        "job_id": job_id,
        "event_type": event_type,
        "status": job_status,
        "message": message,
        "payload": payload or {},
        "worker_id": worker_id,
        "created_at": created_at,
        "updated_at": created_at,
    }


def _append_event(
    job: dict[str, Any],
    event_type: str,
    job_status: str | None,
    message: str,
    *,
    payload: dict[str, Any] | None = None,
    worker_id: str | None = None,
) -> dict[str, Any]:
    """向内存任务追加事件，事件 ID 在所有任务之间保持递增。"""
    existing_ids = [
        int(event.get("id", 0))
        for item in GENERATION_JOBS
        for event in item.get("events", [])
        if isinstance(event, dict)
    ]
    existing_ids.extend(int(event.get("id", 0)) for event in job.get("events", []))
    now = const.ts()
    event = _event(
        max(existing_ids, default=0) + 1,
        int(job["id"]),
        event_type,
        job_status,
        message,
        payload=payload,
        worker_id=worker_id,
        created_at=now,
    )
    job.setdefault("events", []).append(event)
    return event


def _media_url(product_id: int, kind: str, *, offset: int = 0) -> str:
    """为演示生成任务挑选一个可用的媒体地址。"""
    if kind == "video_asset":
        urls = VIDEOS_BY_PRODUCT.get(product_id) or [const.VID_OAT_1]
    else:
        urls = IMAGES_BY_PRODUCT.get(product_id) or [const.IMG_OAT_MAIN]
    return urls[offset % len(urls)]


def _pick_media(plan: dict[str, Any], kind: str) -> str:
    """优先选择方案里尚未出现过的媒体，保证重复生成时仍有可见变化。"""
    key = "generated_videos" if kind == "video_asset" else "generated_images"
    used = {
        str(item.get("url"))
        for item in plan.get("content", {}).get(key, [])
        if isinstance(item, dict)
    }
    product_id = int(plan["product_id"])
    urls = VIDEOS_BY_PRODUCT.get(product_id) if kind == "video_asset" else IMAGES_BY_PRODUCT.get(product_id)
    urls = urls or [_media_url(product_id, kind)]
    for url in urls:
        if url not in used:
            return url
    return urls[-1]


def _append_plan_media(plan: dict[str, Any], kind: str, url: str) -> dict[str, Any]:
    """把生成结果写回创意方案 content；同一 URL 不重复追加。"""
    content = plan.setdefault("content", {})
    key = "generated_videos" if kind == "video_asset" else "generated_images"
    items = content.get(key)
    if not isinstance(items, list):
        items = []
    existing = {
        str(item.get("url"))
        for item in items
        if isinstance(item, dict)
    }
    if url in existing:
        content[key] = items
        return content

    entry = _asset_entry(
        url,
        "video" if kind == "video_asset" else "image",
        size="1280*720" if kind == "video_asset" else "1024*1024",
        rating=4,
        usage_contexts=["待分配"],
        tags=["demo生成"],
        note="演示环境即时生成，可继续在素材库中审核和评分。",
        status="待审核",
        duration=int(content.get("duration_seconds", 10)) if kind == "video_asset" else None,
    )
    content[key] = [entry, *items]
    return content


def _ensure_asset_record(
    product_id: int,
    plan: dict[str, Any],
    kind: str,
    url: str,
    *,
    job_id: int | None = None,
) -> dict[str, Any]:
    """把生成结果同步到素材库；同一商品同一 URL 只保留一条记录。"""
    for asset in GENERATED_ASSETS:
        if int(asset["product_id"]) == int(product_id) and asset["url"] == url:
            if job_id is not None and asset.get("generation_job_id") is None:
                asset["generation_job_id"] = job_id
            return asset

    now = const.ts()
    asset = {
        "id": next_id(GENERATED_ASSETS),
        "product_id": int(product_id),
        "creative_plan_id": int(plan["id"]),
        "generation_job_id": job_id,
        "asset_type": "video" if kind == "video_asset" else "image",
        "title": plan.get("title"),
        "url": url,
        "model": "demo",
        "size": "1280*720" if kind == "video_asset" else "1024*1024",
        "duration": int(plan.get("content", {}).get("duration_seconds", 10)) if kind == "video_asset" else None,
        "status": "待审核",
        "asset_version": 1,
        "usage_contexts": ["待分配"],
        "rating": None,
        "tags": ["demo生成"],
        "note": "演示环境即时生成，可继续在素材库中审核和评分。",
        "asset_metadata": {
            "provider": "demo",
            "source": "creative_plan_generation",
            "creative_plan_type": plan.get("type"),
        },
        "created_at": now,
        "updated_at": now,
    }
    GENERATED_ASSETS.append(asset)
    return asset


def _create_generation_job(plan: dict[str, Any], kind: str) -> dict[str, Any]:
    """演示环境没有 worker：创建任务后立即写成功结果和完整事件链。"""
    product_id = int(plan["product_id"])
    url = _pick_media(plan, kind)
    now = const.ts()
    job = {
        "id": next_id(GENERATION_JOBS),
        "product_id": product_id,
        "creative_plan_id": int(plan["id"]),
        "kind": kind,
        "status": "succeeded",
        "result": {"url": url},
        "error": None,
        "attempts": 1,
        "max_attempts": 3,
        "locked_at": None,
        "locked_by": None,
        "next_run_at": None,
        "started_at": now,
        "finished_at": now,
        "events": [],
        "created_at": now,
        "updated_at": now,
    }
    GENERATION_JOBS.append(job)
    _append_event(job, "queued", "pending", "生成任务已入队。", payload={"kind": kind, "max_attempts": 3})
    _append_event(job, "started", "running", "worker 已开始执行生成任务。", payload={"attempts": 1}, worker_id="demo-worker")
    _append_event(job, "succeeded", "succeeded", "生成任务执行成功。", payload={"result_url": url, "attempts": 1}, worker_id="demo-worker")

    _append_plan_media(plan, kind, url)
    _ensure_asset_record(product_id, plan, kind, url, job_id=job["id"])
    return job


def _with_utm(url: str, *, campaign: str, tracking_code: str, content: str | None = None) -> str:
    """在原有链接上追加稳定 UTM 参数，不覆盖商家已有查询参数。"""
    separator = "&" if "?" in url else "?"
    params = [
        "utm_source=ecommerce_operation_assistant",
        "utm_medium=short_link",
        f"utm_campaign={campaign}",
    ]
    if content:
        params.append(f"utm_content={content}")
    params.append(f"eo_tracking_code={tracking_code}")
    return f"{url}{separator}{'&'.join(params)}"


def _unique_short_code() -> str:
    """为演示链接生成不冲突的短码。"""
    existing = {str(link.get("short_code")) for link in PROMOTION_LINKS}
    serial = next_id(PROMOTION_LINKS)
    candidate = f"demo-l{serial}"
    while candidate in existing:
        serial += 1
        candidate = f"demo-l{serial}"
    return candidate


def _build_promotion_link(
    product_id: int,
    *,
    label: str,
    scenario: str | None,
    link_type: str = "tracking",
    url: str | None = None,
    note: str | None = None,
    status_value: str = "active",
) -> dict[str, Any]:
    """按推广链接的真实字段结构构造一条演示记录。"""
    product = _require_product(product_id)
    base_url = url or str(product["product_url"])
    serial = next_id(PROMOTION_LINKS)
    short_code = _unique_short_code()
    tracking_code = f"p{product_id}-{link_type}-{serial:04d}"
    now = const.ts()
    return {
        "id": serial,
        "product_id": int(product_id),
        "label": label,
        "url": base_url,
        "link_type": link_type,
        "scenario": scenario,
        "status": status_value,
        "tracking_code": tracking_code,
        "short_code": short_code,
        "tracking_url": _with_utm(
            base_url,
            campaign=short_code.replace("-", "_"),
            tracking_code=tracking_code,
            content=short_code,
        ),
        "click_count": 0,
        "note": note,
        "created_at": now,
        "updated_at": now,
    }


def _build_performance_record(product_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """按经营记录字段构造数据，并在缺失时补算 CTR、转化率和 ROI。"""
    impressions = _int_or_none(payload.get("impressions"))
    clicks = _int_or_none(payload.get("clicks"))
    conversions = _int_or_none(payload.get("conversions"))
    spend = _money_str(payload.get("spend"))
    revenue = _money_str(payload.get("revenue"))

    ctr = _ratio_str(clicks, impressions) or _quantize_text(payload.get("ctr"), "0.0001")
    conversion_rate = _ratio_str(conversions, clicks) or _quantize_text(
        payload.get("conversion_rate"), "0.0001"
    )
    roi = _ratio_str(revenue, spend) or _quantize_text(payload.get("roi"), "0.0001")

    now = const.ts()
    return {
        "id": next_id(PERFORMANCE_RECORDS),
        "product_id": int(product_id),
        "creative_plan_id": _int_or_none(payload.get("creative_plan_id")),
        "ad_experiment_id": _int_or_none(payload.get("ad_experiment_id")),
        "promotion_link_id": _int_or_none(payload.get("promotion_link_id")),
        "generated_asset_id": _int_or_none(payload.get("generated_asset_id")),
        "period_start": str(payload.get("period_start") or const.date_str(7)),
        "period_end": str(payload.get("period_end") or const.date_str(0)),
        "impressions": impressions,
        "clicks": clicks,
        "ctr": ctr,
        "conversions": conversions,
        "conversion_rate": conversion_rate,
        "spend": spend,
        "revenue": revenue,
        "roi": roi,
        "notes": payload.get("notes"),
        "created_at": now,
        "updated_at": now,
    }


def _build_review_report(product_id: int) -> dict[str, Any]:
    """基于最近经营记录生成一份确定性的演示复盘。"""
    product = _require_product(product_id)
    records = [row for row in PERFORMANCE_RECORDS if int(row["product_id"]) == int(product_id)]
    latest = max(records, key=lambda row: (str(row["period_end"]), str(row["created_at"]))) if records else None

    now = const.ts()
    if latest is None:
        period_start = const.date_str(7)
        period_end = const.date_str(0)
        summary = (
            f"商品《{product['name']}》当前周期暂无经营数据回填，本次复盘仅给出补数建议。"
        )
        insights = [
            "尚未回填曝光、点击、成交、花费和收入，无法计算 CTR、转化率与 ROI。",
            "建议先绑定素材、推广链接和投放实验，再补录至少一个完整周期。",
        ]
        next_actions = [
            "补录最近 7 天的投放数据后再生成复盘。",
            "确认经营记录归属的商品与实验，避免混入其他商品数据。",
        ]
    else:
        period_start = str(latest["period_start"])
        period_end = str(latest["period_end"])
        summary = (
            f"{period_start} 至 {period_end}，商品《{product['name']}》累计曝光 "
            f"{latest.get('impressions') or 0}，点击 {latest.get('clicks') or 0}，"
            f"成交 {latest.get('conversions') or 0}，ROI 为 {latest.get('roi') or '-'}。"
        )
        insights = [
            f"本周期 CTR 为 {latest.get('ctr') or '-'}，转化率为 {latest.get('conversion_rate') or '-'}。",
            f"投放花费 {latest.get('spend') or '-'} 元，带来收入 {latest.get('revenue') or '-'} 元。",
        ]
        next_actions = [
            "保持当前高表现素材结构，补充 2-3 个同结构不同卖点版本继续测试。",
            "复核推广链接与实验归因，确保下一周期数据口径一致。",
        ]

    return {
        "id": next_id(REVIEW_REPORTS),
        "product_id": int(product_id),
        "period_start": period_start,
        "period_end": period_end,
        "summary": summary,
        "insights": insights,
        "next_actions": next_actions,
        "created_at": now,
        "updated_at": now,
    }


def _build_diagnosis(product_id: int) -> dict[str, Any]:
    """复制该商品的固定诊断并生成一条新的演示诊断记录。"""
    _require_product(product_id)
    template = next(
        (row for row in DIAGNOSES if int(row["product_id"]) == int(product_id)),
        None,
    )
    if template is None:
        # 理论上每个演示商品都有固定诊断；保留兜底避免演示接口硬失败。
        template = {
            "source": "rules",
            "positioning": "商品定位信息仍偏基础，建议先补齐卖点、人群与价格信息。",
            "price_band": "价格带待补充。",
            "audience_insights": ["目标人群尚未明确，素材表达容易泛化。"],
            "pain_points": ["需要从评价和客服咨询中补充真实顾虑。"],
            "selling_point_analysis": ["核心卖点需要可被画面证明。"],
            "risks": ["信息不足，暂不做放量建议。"],
            "recommendations": ["先补齐商品基础信息，再生成主图与视频方案。"],
            "raw_output": {"source": "demo"},
        }

    now = const.ts()
    record = copy.deepcopy(template)
    record["id"] = next_id(DIAGNOSES)
    record["product_id"] = int(product_id)
    record.setdefault("agent_run_id", None)
    record["created_at"] = now
    record["updated_at"] = now
    record["raw_output"] = dict(record.get("raw_output") or {})
    record["raw_output"]["generated_by"] = "demo-rules"
    return record


def _build_ad_recommendation(product_id: int) -> dict[str, Any]:
    """生成一条可直接展示和人工确认的投放建议。"""
    product = _require_product(product_id)
    plans = [row for row in CREATIVE_PLANS if int(row["product_id"]) == int(product_id)]
    selected = [row for row in plans if row.get("status") == "selected"] or plans[:2]
    primary_plan = selected[0] if selected else None
    selling_point = (product["selling_points"] or ["核心卖点"])[0]
    budget = {
        const.PRODUCT_OAT: "120.00",
        const.PRODUCT_COFFEE: "80.00",
        const.PRODUCT_CUP: "150.00",
        const.PRODUCT_MASK: "100.00",
        const.PRODUCT_EARBUDS: "160.00",
    }.get(int(product_id), "100.00")

    content = {
        "summary": f"围绕「{selling_point}」先用小预算验证素材，再依据 CTR、转化率和 ROI 决定是否放量。",
        "objective": "冷启动验证：用 7 天小预算跑满至少 3 万曝光，确认人群与素材方向。",
        "audience_segments": [
            {
                "name": "核心需求人群",
                "rationale": f"对「{product['category']}」有明确需求，最适合验证基础转化。",
                "targeting": [
                    product["target_audience"],
                    f"关注{selling_point}相关内容的人群",
                    "近 30 天浏览或加购同类商品人群",
                ],
            },
            {
                "name": "竞品兴趣人群",
                "rationale": "竞品用户已被市场教育，适合用差异卖点和价格权益切入。",
                "targeting": ["同类目爆品互动人群", "竞品关键词兴趣人群", "相近价格带消费人群"],
            },
        ],
        "budget_plan": {
            "daily_budget": budget,
            "allocation": [
                "60% 用于已选中素材验证",
                "30% 用于新主图/视频 A/B 测试",
                "10% 预留给临时表现突出的素材加码",
            ],
            "stop_loss_rule": "单素材花费达到目标客单价 1.5 倍仍无转化时暂停。",
        },
        "creative_tests": [
            {
                "name": row["title"],
                "hypothesis": row.get("rationale") or f"验证 {selling_point} 是否能拉动点击和转化。",
                "asset_direction": row.get("content", {}).get("visual_focus")
                or row.get("content", {}).get("hook")
                or "首屏突出核心卖点与使用场景。",
                "success_metric": "CTR、点击成本、转化率和 ROI 同时观察，至少跑满 1000 曝光再判断。",
            }
            for row in selected[:3]
        ]
        or [
            {
                "name": "基础卖点素材",
                "hypothesis": f"直接突出 {selling_point} 能带来第一批点击。",
                "asset_direction": "商品主体清晰，首屏突出价格、利益点和使用场景。",
                "success_metric": "先看 CTR，再看点击到成交转化。",
            }
        ],
        "bid_strategy": [
            "冷启动先用点击目标拿样本，再切成交目标优化。",
            "每个测试组保持同一出价策略，避免变量混杂。",
        ],
        "risk_controls": [
            "样本不足时不直接放量，至少观察点击和转化两层指标。",
            "素材承诺必须与详情页证明一致，避免高点击低转化。",
            "同一素材连续两个周期衰减时优先换首屏表达，而不是只加预算。",
        ],
        "next_steps": [
            "从素材库选择 2-3 个主图或视频建立第一轮 A/B 测试。",
            "为每个素材绑定独立推广链接，便于归因复盘。",
            "跑满一个观察周期后补录经营数据并生成复盘报告。",
        ],
        "llm_model": "demo-rules",
    }

    now = const.ts()
    return {
        "id": next_id(AD_RECOMMENDATIONS),
        "product_id": int(product_id),
        "source": "rules",
        "summary": content["summary"],
        "content": content,
        "confirmation_status": "pending",
        "confirmed_by_user_id": None,
        "confirmed_at": None,
        "confirmation_note": None,
        "created_at": now,
        "updated_at": now,
    }


def _build_ad_experiment(product_id: int) -> dict[str, Any]:
    """根据商品当前素材与链接准备一条 draft 实验草稿。"""
    product = _require_product(product_id)
    assets = [row for row in GENERATED_ASSETS if int(row["product_id"]) == int(product_id)]
    links = [row for row in PROMOTION_LINKS if int(row["product_id"]) == int(product_id)]
    asset = assets[0] if assets else None
    link = links[0] if links else None
    now = const.ts()
    return {
        "id": next_id(AD_EXPERIMENTS),
        "product_id": int(product_id),
        "generated_asset_id": asset["id"] if asset else None,
        "promotion_link_id": link["id"] if link else None,
        "name": f"{product['name']}·自动生成素材测试",
        "objective": "验证当前主推素材在核心人群中的点击率与首单转化表现。",
        "audience": product["target_audience"],
        "daily_budget": "100.00",
        "status": "draft",
        "success_metric": "CTR 不低于 3%，ROI 不低于 1.5。",
        "hypothesis": "首屏直接呈现核心卖点与使用场景，可以降低理解成本并提升点击。",
        "note": "演示环境自动生成，仅作为可编辑的实验草稿。",
        "created_at": now,
        "updated_at": now,
    }


# ---------------------------------------------------------------------------
# 固定演示数据：商品诊断
# ---------------------------------------------------------------------------
DIAGNOSES: list[dict[str, Any]] = [
    {
        "id": 1,
        "product_id": const.PRODUCT_OAT,
        "agent_run_id": None,
        "source": "rules",
        "positioning": "面向注重控糖与早餐效率的都市人群，把「低糖 + 饱腹 + 独立包装」做成可感知的办公室加餐方案。",
        "price_band": "售价 29.90 元，处于同类健康饼干 25-40 元的中位价格带，具备组合装与复购空间。",
        "audience_insights": [
            "核心人群是 25-35 岁通勤上班族，早餐时间被压缩，愿意为省事和相对健康支付溢价。",
            "健身与控糖人群关注配料表和糖含量，需要把「低糖」翻译成具体克数和对比。",
            "办公室下午茶场景对独立包装和分享友好度敏感。",
        ],
        "pain_points": [
            "担心饼干类零食糖分高、吃完负担重。",
            "早餐准备时间不足，又不想随便对付。",
            "大包装不易控制份量，开封后容易受潮。",
        ],
        "selling_point_analysis": [
            "低糖是首要差异化点，但需要配料表和检测信息支撑。",
            "饱腹感能承接办公室加餐与轻食替代需求，适合做主图证明。",
            "独立包装同时解决便携、控量和分享三个场景。",
        ],
        "risks": [
            "「低糖」表达若缺少检测或配料依据，容易引发信任质疑。",
            "健康零食赛道同质化明显，仅靠口号难以形成点击差异。",
            "价格高于普通饼干，需要明确每餐成本与替代价值。",
        ],
        "recommendations": [
            "首屏主图用「早餐 3 秒搞定」场景 + 低糖配料证明，先测点击。",
            "短视频用通勤早晨痛点开场，10 秒内完成痛点—产品—证明—CTA。",
            "先用小预算测试早餐场景与办公室分享两个方向，再决定放量素材。",
        ],
        "raw_output": {
            "competitor_count": 4,
            "competitor_prices": ["29.90", "35.00", "42.00", "49.90"],
            "overlap_points": ["饱腹"],
            "differentiated_points": ["低糖", "独立包装"],
            "model": "rules-v1",
        },
        "created_at": const.ts(days_ago=30),
        "updated_at": const.ts(days_ago=3),
    },
    {
        "id": 2,
        "product_id": const.PRODUCT_COFFEE,
        "agent_run_id": None,
        "source": "rules",
        "positioning": "以「三秒速溶 + 低负担 + 适合冰饮」切入通勤、健身与办公室的快速提神场景。",
        "price_band": "售价 49.90 元/盒，折合单杯约 5 元，位于便利店现磨与速溶之间的性价比带。",
        "audience_insights": [
            "一线与新一线通勤白领是核心人群，早上和午后是主要饮用时段。",
            "健身人群关注低负担和冰饮口感，适合运动后快速补充。",
            "办公室囤货场景重视小条装、易收纳和分享方便。",
        ],
        "pain_points": [
            "通勤路上买咖啡排队耗时，价格也不稳定。",
            "速溶咖啡口感单薄，现磨咖啡又不够方便。",
            "大瓶装咖啡液开封后需冷藏，不适合办公室和差旅。",
        ],
        "selling_point_analysis": [
            "三秒速溶是核心便利点，可直接对应通勤、办公室和健身场景。",
            "低负担需要用配料表和饮用方式说明，避免医疗或减肥暗示。",
            "适合冰饮需要展示加冰、加牛奶等具体冲调方式。",
        ],
        "risks": [
            "咖啡液品类竞争激烈，价格锚点容易被便利店现磨对比。",
            "风味描述若过度抽象，用户难以判断是否符合口味。",
            "条装成本较高，低价促销会侵蚀利润。",
        ],
        "recommendations": [
            "主图用通勤场景 + 单杯不到 5 元的对比，先拉点击。",
            "视频脚本突出「撕开—倒入—加水/牛奶」的 10 秒演示。",
            "用办公室囤货和差旅便携两个场景做 A/B 测试。",
        ],
        "raw_output": {
            "competitor_count": 3,
            "competitor_prices": ["49.00", "69.00", "79.00"],
            "overlap_points": ["冷萃工艺"],
            "differentiated_points": ["三秒速溶", "适合冰饮"],
            "model": "rules-v1",
        },
        "created_at": const.ts(days_ago=28),
        "updated_at": const.ts(days_ago=4),
    },
    {
        "id": 3,
        "product_id": const.PRODUCT_CUP,
        "agent_run_id": None,
        "source": "rules",
        "positioning": "用「12小时保温 + 316不锈钢 + 轻至180g」服务通勤白领、学生与轻户外人群的随身饮水需求。",
        "price_band": "售价 129.00 元，位于 100-160 元主流保温杯价格带中段，需要用轻量和保温时长支撑溢价。",
        "audience_insights": [
            "通勤与办公室人群关注杯体重量、密封性和清洗便利度。",
            "轻户外用户更在意保温时长、抗摔和杯口设计。",
            "女性用户对颜色、手感和包内占用空间敏感。",
        ],
        "pain_points": [
            "传统保温杯偏重，通勤携带负担明显。",
            "杯盖密封性不足，放包里容易漏水。",
            "内胆材质和异味问题影响长期使用信心。",
        ],
        "selling_point_analysis": [
            "轻至180g是第一感知点，适合用重量对比和单手握持演示。",
            "316 不锈钢需要配合检测或材质说明，减少安全顾虑。",
            "12 小时保温可用温度计实拍验证，比口号更有说服力。",
        ],
        "risks": [
            "保温杯市场品牌集中，新品牌需要更强信任背书。",
            "轻量可能被误解为不保温，需要同时证明两项能力。",
            "颜色和容量 SKU 过多会分散素材测试预算。",
        ],
        "recommendations": [
            "主图用「轻到单手拿」与保温时长双证明，建立差异化。",
            "短视频演示通勤装包、单手开盖和温度对比。",
            "先用一个主推颜色跑通转化，再扩展 SKU。",
        ],
        "raw_output": {
            "competitor_count": 5,
            "competitor_prices": ["89.00", "119.00", "139.00", "169.00", "199.00"],
            "overlap_points": ["316不锈钢", "12小时保温"],
            "differentiated_points": ["轻至180g"],
            "model": "rules-v1",
        },
        "created_at": const.ts(days_ago=26),
        "updated_at": const.ts(days_ago=2),
    },
    {
        "id": 4,
        "product_id": const.PRODUCT_MASK,
        "agent_run_id": None,
        "source": "rules",
        "positioning": "面向敏感肌与晒后修护人群的日常补水面膜，强调玻尿酸、舒缓与轻薄服帖。",
        "price_band": "售价 89.00 元/盒，处于国产功效面膜 70-120 元区间，适合做周期护理组合。",
        "audience_insights": [
            "敏感肌人群对成分、膜布材质和刺激反馈高度敏感。",
            "晒后人群关注降温舒缓、补水速度和第二天上妆状态。",
            "复购决策依赖使用感和真实评价，单次低价刺激有限。",
        ],
        "pain_points": [
            "换季、晒后或熬夜后皮肤干燥紧绷，普通面膜补水不持久。",
            "担心膜布粗糙、精华黏腻或闷痘。",
            "敏感肌不敢轻易尝试新品牌，需要成分和测试背书。",
        ],
        "selling_point_analysis": [
            "玻尿酸补水是主需求，需要用使用前后状态和主观感受共同证明。",
            "敏感肌可用是信任门槛，必须避免夸大医疗功效。",
            "晒后修护与轻薄服帖适合视频演示，能直观看到膜布贴合度。",
        ],
        "risks": [
            "护肤功效表达受法规约束，不能使用绝对化或医疗化措辞。",
            "同类面膜价格战激烈，单纯低价会损害品牌信任。",
            "敏感肌个体差异大，需要明确试用建议和售后说明。",
        ],
        "recommendations": [
            "主图突出「晒后/熬夜后补水」场景，搭配玻尿酸与膜布特写。",
            "视频用真实上脸演示服帖度和精华量，避免夸张前后对比。",
            "先以 3 片体验装降低试错门槛，再引导周期装复购。",
        ],
        "raw_output": {
            "competitor_count": 4,
            "competitor_prices": ["69.00", "79.00", "99.00", "129.00"],
            "overlap_points": ["玻尿酸"],
            "differentiated_points": ["敏感肌可用", "晒后修护"],
            "model": "rules-v1",
        },
        "created_at": const.ts(days_ago=24),
        "updated_at": const.ts(days_ago=5),
    },
    {
        "id": 5,
        "product_id": const.PRODUCT_EARBUDS,
        "agent_run_id": None,
        "source": "rules",
        "positioning": "面向跑步、健身与通勤听歌人群的运动蓝牙耳机，用主动降噪、30小时续航和运动防汗覆盖多场景需求。",
        "price_band": "售价 199.00 元，处于入门运动耳机 150-250 元竞争带，需要用续航和防汗能力建立差异。",
        "audience_insights": [
            "跑步与健身人群关注佩戴稳固、防汗和运动中的听音安全。",
            "通勤听歌人群在意降噪效果、连接稳定性和长时间佩戴舒适度。",
            "数码用户会对比续航、延迟、通话质量和实际防水等级。",
        ],
        "pain_points": [
            "低价运动耳机连接不稳，跑步时容易断连或滑落。",
            "出汗后耳机容易损伤，运动防汗能力不明确。",
            "续航不足，通勤加运动一天需要多次充电。",
        ],
        "selling_point_analysis": [
            "主动降噪是通勤场景的核心购买理由，需要用地铁实测呈现。",
            "30小时续航适合用「一周只充一次」的具体数字表达。",
            "运动防汗需要结合跑步、健身场景和防护等级说明证明。",
        ],
        "risks": [
            "数码品类参数透明，虚标会迅速引发差评。",
            "运动防汗与降噪效果难以通过静态主图表达，需要视频承接。",
            "价格带内竞品密集，需要明确运动场景而非全面对标。",
        ],
        "recommendations": [
            "主图用跑步场景 + 30小时续航/运动防汗双参数建立第一印象。",
            "视频演示跑步佩戴稳固性、出汗后使用和通勤降噪。",
            "优先测试跑步与健身场景，再扩展通勤降噪对照。",
        ],
        "raw_output": {
            "competitor_count": 5,
            "competitor_prices": ["149.00", "179.00", "199.00", "249.00", "299.00"],
            "overlap_points": ["主动降噪"],
            "differentiated_points": ["30小时续航", "运动防汗"],
            "model": "rules-v1",
        },
        "created_at": const.ts(days_ago=22),
        "updated_at": const.ts(days_ago=6),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：创意方案
# ---------------------------------------------------------------------------
CREATIVE_PLANS: list[dict[str, Any]] = [
    {
        "id": 101,
        "product_id": const.PRODUCT_OAT,
        "agent_run_id": None,
        "type": "main_image",
        "title": "早餐场景首屏",
        "content": {
            "angle": "用早餐效率和低糖证明承接第一波点击。",
            "headline": "早餐 3 秒搞定，还低糖",
            "sub_headline": "低糖饱腹 · 独立包装 · 29.90 元/盒",
            "visual_focus": "晨光下的餐桌，饼干与牛奶同框，包装正面朝镜头，右下角放低糖标签。",
            "layout": "商品占画面 45%，左上主文案，右下三枚卖点标签，背景留白保证搜索列表可读性。",
            "image_prompt": "明亮晨光早餐桌，低糖燕麦饼干与牛奶，干净背景，中文主文案「早餐3秒搞定」，电商主图风格，高清写实。",
            "proof_points": ["低糖", "饱腹", "独立包装"],
            "suitable_audience": "25-35 岁通勤上班族",
            "source": "rules",
            "generated_images": [
                _asset_entry(
                    const.IMG_OAT_MAIN,
                    "image",
                    size="1024*1024",
                    rating=5,
                    usage_contexts=["主图首屏", "商品卡"],
                    tags=["早餐", "低糖", "场景图"],
                    note="首屏点击测试主版本。",
                ),
                _asset_entry(
                    const.IMG_OAT_ALT,
                    "image",
                    size="1024*1024",
                    rating=4,
                    usage_contexts=["主图第二张", "详情页"],
                    tags=["配料", "证明点"],
                    note="配料与独立包装证明版本。",
                ),
            ],
            "generated_videos": [],
        },
        "rationale": "用早餐效率和低糖证明承接第一波点击。",
        "status": "selected",
        "created_at": const.ts(days_ago=20),
        "updated_at": const.ts(days_ago=2),
    },
    {
        "id": 102,
        "product_id": const.PRODUCT_OAT,
        "agent_run_id": None,
        "type": "video_script",
        "title": "通勤早餐痛点脚本",
        "content": {
            "angle": "先抛通勤早晨时间不够的痛点，再用独立包装和低糖卖点解决。",
            "hook": "早上多睡 10 分钟，还能吃上早餐吗？",
            "script": "0-3s 闹钟响起，主角抓起包出门；3-7s 从包里拿出独立包装，撕开搭配牛奶；7-10s 特写低糖标签并引导点击商品卡。",
            "storyboard": [
                {"shot": "0-3s", "visual": "清晨卧室到玄关的快切，主角匆忙出门。", "voiceover": "早上多睡 10 分钟，早餐又不想随便对付？"},
                {"shot": "3-7s", "visual": "从通勤包取出独立包装，撕开倒入牛奶。", "voiceover": "这一小包燕麦饼干，低糖又顶饱。"},
                {"shot": "7-10s", "visual": "产品与低糖标签特写，画面收尾。", "voiceover": "3 秒搞定，点商品卡看配料表。"},
            ],
            "scenes": [
                {"shot": "0-3s", "visual": "清晨卧室到玄关的快切，主角匆忙出门。", "voiceover": "早上多睡 10 分钟，早餐又不想随便对付？"},
                {"shot": "3-7s", "visual": "从通勤包取出独立包装，撕开倒入牛奶。", "voiceover": "这一小包燕麦饼干，低糖又顶饱。"},
                {"shot": "7-10s", "visual": "产品与低糖标签特写，画面收尾。", "voiceover": "3 秒搞定，点商品卡看配料表。"},
            ],
            "duration_seconds": 10,
            "selling_point_proof": ["低糖", "饱腹", "独立包装"],
            "cta": "点商品卡，先看低糖配料表。",
            "video_prompt": "通勤早晨痛点开场，展示独立包装撕开、搭配牛奶，10 秒竖屏带货短视频，真实自然光。",
            "source": "rules",
            "generated_images": [],
            "generated_videos": [
                _asset_entry(
                    const.VID_OAT_1,
                    "video",
                    size="1280*720",
                    rating=4,
                    usage_contexts=["短视频投放", "信息流"],
                    tags=["痛点", "早餐"],
                    note="痛点钩子版本，用于冷启动测试。",
                    duration=10,
                ),
                _asset_entry(
                    const.VID_OAT_2,
                    "video",
                    size="1280*720",
                    rating=5,
                    usage_contexts=["短视频投放", "详情页"],
                    tags=["场景演示", "产品特写"],
                    note="产品特写版本，适合承接高点击流量。",
                    duration=10,
                ),
            ],
        },
        "rationale": "先抛通勤早晨时间不够的痛点，再用独立包装和低糖卖点解决。",
        "status": "draft",
        "created_at": const.ts(days_ago=18),
        "updated_at": const.ts(days_ago=3),
    },
    {
        "id": 201,
        "product_id": const.PRODUCT_COFFEE,
        "agent_run_id": None,
        "type": "main_image",
        "title": "通勤随身咖啡首屏",
        "content": {
            "angle": "把「单杯不到 5 元」和「条装随包带」放在同一画面，突出性价比与便携。",
            "headline": "包里放一条，随时喝冷萃",
            "sub_headline": "单杯不到 5 元 · 三秒速溶 · 适合冰饮",
            "visual_focus": "通勤包、条装咖啡液与冰水杯同框，条装撕口朝上，背景是地铁站台的虚化光影。",
            "layout": "左侧竖排条装产品，右侧大杯冰咖啡，顶部主文案，底部三枚利益点标签。",
            "image_prompt": "清晨地铁站台虚化背景，通勤包旁摆放条装冷萃咖啡液与冰咖啡杯，中文主文案「包里放一条，随时喝冷萃」，电商主图。",
            "proof_points": ["单杯不到 5 元", "三秒速溶", "适合冰饮"],
            "suitable_audience": "一线城市通勤白领",
            "source": "rules",
            "generated_images": [
                _asset_entry(
                    const.IMG_COFFEE_MAIN,
                    "image",
                    size="1024*1024",
                    rating=5,
                    usage_contexts=["主图首屏", "信息流"],
                    tags=["通勤", "便携", "冷萃"],
                    note="通勤场景首屏主版本。",
                ),
                _asset_entry(
                    const.IMG_COFFEE_ALT,
                    "image",
                    size="1024*1024",
                    rating=4,
                    usage_contexts=["主图第二张", "详情页"],
                    tags=["条装", "冲调演示"],
                    note="条装撕口与冲调步骤版本。",
                ),
            ],
            "generated_videos": [],
        },
        "rationale": "把「单杯不到 5 元」和「条装随包带」放在同一画面，突出性价比与便携。",
        "status": "selected",
        "created_at": const.ts(days_ago=17),
        "updated_at": const.ts(days_ago=2),
    },
    {
        "id": 202,
        "product_id": const.PRODUCT_COFFEE,
        "agent_run_id": None,
        "type": "video_script",
        "title": "办公室冷萃冲调脚本",
        "content": {
            "angle": "用办公室午后犯困的场景，演示 10 秒完成一杯冷萃。",
            "hook": "下午三点，办公室的咖啡又凉了？",
            "script": "0-3s 办公室午后疲惫状态；3-7s 撕开条装倒入冰水，轻摇；7-10s 举杯喝一口并展示低负担标签。",
            "storyboard": [
                {"shot": "0-3s", "visual": "办公室午后，主角看着冷掉的咖啡叹气。", "voiceover": "下午三点，办公室的咖啡又凉了？"},
                {"shot": "3-7s", "visual": "撕开条装倒入冰水杯，轻摇溶解。", "voiceover": "一条冷萃液，三秒就能化开。"},
                {"shot": "7-10s", "visual": "喝一口，镜头切到低负担标签。", "voiceover": "低负担又适合冰饮，放包里随时喝。"},
            ],
            "scenes": [
                {"shot": "0-3s", "visual": "办公室午后，主角看着冷掉的咖啡叹气。", "voiceover": "下午三点，办公室的咖啡又凉了？"},
                {"shot": "3-7s", "visual": "撕开条装倒入冰水杯，轻摇溶解。", "voiceover": "一条冷萃液，三秒就能化开。"},
                {"shot": "7-10s", "visual": "喝一口，镜头切到低负担标签。", "voiceover": "低负担又适合冰饮，放包里随时喝。"},
            ],
            "duration_seconds": 10,
            "selling_point_proof": ["三秒速溶", "低负担", "适合冰饮"],
            "cta": "点商品卡，囤一盒放办公室。",
            "video_prompt": "办公室午后场景，条装冷萃咖啡倒入冰水，10 秒竖屏演示，干净明亮，真实办公环境。",
            "source": "rules",
            "generated_images": [],
            "generated_videos": [
                _asset_entry(
                    const.VID_COFFEE_1,
                    "video",
                    size="1280*720",
                    rating=4,
                    usage_contexts=["短视频投放", "办公室场景"],
                    tags=["办公室", "冲调"],
                    note="办公室午后场景版本。",
                    duration=10,
                ),
                _asset_entry(
                    const.VID_COFFEE_2,
                    "video",
                    size="1280*720",
                    rating=5,
                    usage_contexts=["短视频投放", "信息流"],
                    tags=["口感", "冰饮"],
                    note="冰饮口感特写版本。",
                    duration=10,
                ),
            ],
        },
        "rationale": "用办公室午后犯困的场景，演示 10 秒完成一杯冷萃。",
        "status": "draft",
        "created_at": const.ts(days_ago=16),
        "updated_at": const.ts(days_ago=4),
    },
    {
        "id": 301,
        "product_id": const.PRODUCT_CUP,
        "agent_run_id": None,
        "type": "main_image",
        "title": "轻量通勤首屏",
        "content": {
            "angle": "用单手握持和装包场景证明轻量，同时保留保温时长标签。",
            "headline": "轻到单手拿，12 小时还热",
            "sub_headline": "316 不锈钢 · 通勤不压包 · 129 元",
            "visual_focus": "女性通勤者单手握住杯体，杯身与手机、钥匙同放包内，画面右下角放 12h 保温图标。",
            "layout": "人物手部与杯体占画面中心，左侧主文案竖排，底部三枚功能标签。",
            "image_prompt": "城市通勤场景，女性单手握住轻量保温杯，旁边是通勤包，中文主文案「轻到单手拿，12小时还热」，干净高级，电商主图。",
            "proof_points": ["轻至180g", "316不锈钢", "12小时保温"],
            "suitable_audience": "通勤与轻户外人群",
            "source": "rules",
            "generated_images": [
                _asset_entry(
                    const.IMG_CUP_MAIN,
                    "image",
                    size="1024*1024",
                    rating=5,
                    usage_contexts=["主图首屏", "商品卡"],
                    tags=["通勤", "轻量", "保温"],
                    note="轻量与保温双证明主版本。",
                )
            ],
            "generated_videos": [],
        },
        "rationale": "用单手握持和装包场景证明轻量，同时保留保温时长标签。",
        "status": "selected",
        "created_at": const.ts(days_ago=14),
        "updated_at": const.ts(days_ago=2),
    },
    {
        "id": 302,
        "product_id": const.PRODUCT_CUP,
        "agent_run_id": None,
        "type": "video_script",
        "title": "通勤装包实测脚本",
        "content": {
            "angle": "用装包、单手开盖和温度对比三个镜头证明轻量、密封与保温。",
            "hook": "通勤包已经够重了，水杯还要再加负担吗？",
            "script": "0-3s 通勤包称重与旧保温杯对比；3-7s 新杯放入包内、单手开盖喝水；7-10s 温度计显示 12 小时后仍温热。",
            "storyboard": [
                {"shot": "0-3s", "visual": "通勤包放在桌上，旧保温杯显得笨重。", "voiceover": "通勤包已经够重了，水杯还要再加负担吗？"},
                {"shot": "3-7s", "visual": "轻量杯放入包侧袋，单手开盖喝水。", "voiceover": "这个杯子轻到单手拿，放包里不占地方。"},
                {"shot": "7-10s", "visual": "温度计插入杯中，显示保温效果。", "voiceover": "12 小时还温热，通勤一天够用。"},
            ],
            "scenes": [
                {"shot": "0-3s", "visual": "通勤包放在桌上，旧保温杯显得笨重。", "voiceover": "通勤包已经够重了，水杯还要再加负担吗？"},
                {"shot": "3-7s", "visual": "轻量杯放入包侧袋，单手开盖喝水。", "voiceover": "这个杯子轻到单手拿，放包里不占地方。"},
                {"shot": "7-10s", "visual": "温度计插入杯中，显示保温效果。", "voiceover": "12 小时还温热，通勤一天够用。"},
            ],
            "duration_seconds": 10,
            "selling_point_proof": ["轻至180g", "316不锈钢", "12小时保温"],
            "cta": "点商品卡，选通勤主推色。",
            "video_prompt": "通勤装包实测，轻量保温杯放入包侧袋、单手开盖、温度计验证，10 秒竖屏，真实生活感。",
            "source": "rules",
            "generated_images": [],
            "generated_videos": [
                _asset_entry(
                    const.VID_CUP,
                    "video",
                    size="1280*720",
                    rating=4,
                    usage_contexts=["短视频投放", "通勤场景"],
                    tags=["装包", "保温实测"],
                    note="通勤装包与温度验证版本。",
                    duration=10,
                )
            ],
        },
        "rationale": "用装包、单手开盖和温度对比三个镜头证明轻量、密封与保温。",
        "status": "draft",
        "created_at": const.ts(days_ago=13),
        "updated_at": const.ts(days_ago=3),
    },
    {
        "id": 401,
        "product_id": const.PRODUCT_MASK,
        "agent_run_id": None,
        "type": "main_image",
        "title": "晒后修护补水面膜首屏",
        "content": {
            "angle": "用晒后或熬夜后的干燥紧绷场景切入，强调玻尿酸补水与轻薄服帖。",
            "headline": "晒后第一片，补水又服帖",
            "sub_headline": "敏感肌可用 · 玻尿酸 · 89 元/盒",
            "visual_focus": "面膜平整贴于面部，手指轻压边缘展示服帖度，背景是晒后护理台面与柔和自然光。",
            "layout": "面部特写占右侧 55%，左侧主文案，底部成分与适用人群标签。",
            "image_prompt": "晒后护理场景，女性面部敷着轻薄面膜，手指轻压边缘展示服帖，中文主文案「晒后第一片」，干净高级，电商主图。",
            "proof_points": ["敏感肌可用", "玻尿酸", "晒后修护"],
            "suitable_audience": "敏感肌、晒后修护与日常补水人群",
            "source": "rules",
            "generated_images": [
                _asset_entry(
                    const.IMG_MASK_MAIN,
                    "image",
                    size="1024*1024",
                    rating=4,
                    usage_contexts=["主图首屏", "详情页"],
                    tags=["晒后", "补水", "服帖"],
                    note="晒后修护场景首屏版本。",
                )
            ],
            "generated_videos": [],
        },
        "rationale": "用晒后或熬夜后的干燥紧绷场景切入，强调玻尿酸补水与轻薄服帖。",
        "status": "draft",
        "created_at": const.ts(days_ago=11),
        "updated_at": const.ts(days_ago=5),
    },
    {
        "id": 402,
        "product_id": const.PRODUCT_MASK,
        "agent_run_id": None,
        "type": "video_script",
        "title": "上脸服帖度演示脚本",
        "content": {
            "angle": "用真实上脸和边缘按压展示膜布服帖度，避免夸张前后对比。",
            "hook": "敏感肌敷面膜，最怕膜布不服帖还闷。",
            "script": "0-3s 展示干燥紧绷的面部状态；3-7s 展开面膜并上脸，按压鼻翼和下巴边缘；7-10s 特写服帖效果与精华量，提示先做耳后测试。",
            "storyboard": [
                {"shot": "0-3s", "visual": "夜晚护肤台前，主角轻按干燥的面颊。", "voiceover": "敏感肌敷面膜，最怕膜布不服帖还闷。"},
                {"shot": "3-7s", "visual": "展开面膜上脸，手指按压鼻翼、下巴边缘。", "voiceover": "这片膜布很薄，边角也能贴住。"},
                {"shot": "7-10s", "visual": "特写服帖边缘与精华光泽，画面收尾。", "voiceover": "敏感肌先做耳后测试，再安心补水。"},
            ],
            "scenes": [
                {"shot": "0-3s", "visual": "夜晚护肤台前，主角轻按干燥的面颊。", "voiceover": "敏感肌敷面膜，最怕膜布不服帖还闷。"},
                {"shot": "3-7s", "visual": "展开面膜上脸，手指按压鼻翼、下巴边缘。", "voiceover": "这片膜布很薄，边角也能贴住。"},
                {"shot": "7-10s", "visual": "特写服帖边缘与精华光泽，画面收尾。", "voiceover": "敏感肌先做耳后测试，再安心补水。"},
            ],
            "duration_seconds": 10,
            "selling_point_proof": ["敏感肌可用", "玻尿酸", "晒后修护"],
            "cta": "点商品卡，先看成分和使用建议。",
            "video_prompt": "夜晚护肤场景，真实上脸展示轻薄面膜服帖度，手指按压边缘，10 秒竖屏，柔和暖光，避免夸张对比。",
            "source": "rules",
            "generated_images": [],
            "generated_videos": [
                _asset_entry(
                    const.VID_MASK,
                    "video",
                    size="1280*720",
                    rating=5,
                    usage_contexts=["短视频投放", "护肤种草"],
                    tags=["上脸", "服帖"],
                    note="真实上脸服帖演示版本。",
                    duration=10,
                ),
                _asset_entry(
                    const.VID_EXTRA,
                    "video",
                    size="1280*720",
                    rating=3,
                    usage_contexts=["详情页", "备用素材"],
                    tags=["精华", "特写"],
                    note="精华质地特写备用版本，待复测。",
                    duration=10,
                ),
            ],
        },
        "rationale": "用真实上脸和边缘按压展示膜布服帖度，避免夸张前后对比。",
        "status": "selected",
        "created_at": const.ts(days_ago=10),
        "updated_at": const.ts(days_ago=4),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：生成任务
# ---------------------------------------------------------------------------
GENERATION_JOBS: list[dict[str, Any]] = [
    {
        "id": 1001,
        "product_id": const.PRODUCT_OAT,
        "creative_plan_id": 101,
        "kind": "main_image_asset",
        "status": "succeeded",
        "result": {"url": const.IMG_OAT_MAIN},
        "error": None,
        "attempts": 1,
        "max_attempts": 3,
        "locked_at": None,
        "locked_by": None,
        "next_run_at": None,
        "started_at": const.ts(days_ago=6, minutes=8),
        "finished_at": const.ts(days_ago=6, minutes=6),
        "events": [
            _event(1, 1001, "queued", "pending", "生成任务已入队。", payload={"kind": "main_image_asset", "max_attempts": 3}, created_at=const.ts(days_ago=6, minutes=9)),
            _event(2, 1001, "started", "running", "worker 已开始执行生成任务。", payload={"attempts": 1}, worker_id="demo-worker", created_at=const.ts(days_ago=6, minutes=8)),
            _event(3, 1001, "succeeded", "succeeded", "生成任务执行成功。", payload={"result_url": const.IMG_OAT_MAIN, "attempts": 1}, worker_id="demo-worker", created_at=const.ts(days_ago=6, minutes=6)),
        ],
        "created_at": const.ts(days_ago=6, minutes=9),
        "updated_at": const.ts(days_ago=6, minutes=6),
    },
    {
        "id": 1002,
        "product_id": const.PRODUCT_OAT,
        "creative_plan_id": 102,
        "kind": "video_asset",
        "status": "succeeded",
        "result": {"url": const.VID_OAT_1},
        "error": None,
        "attempts": 1,
        "max_attempts": 3,
        "locked_at": None,
        "locked_by": None,
        "next_run_at": None,
        "started_at": const.ts(days_ago=5, minutes=20),
        "finished_at": const.ts(days_ago=5, minutes=12),
        "events": [
            _event(4, 1002, "queued", "pending", "生成任务已入队。", payload={"kind": "video_asset", "max_attempts": 3}, created_at=const.ts(days_ago=5, minutes=21)),
            _event(5, 1002, "started", "running", "worker 已开始执行生成任务。", payload={"attempts": 1}, worker_id="demo-worker", created_at=const.ts(days_ago=5, minutes=20)),
            _event(6, 1002, "succeeded", "succeeded", "生成任务执行成功。", payload={"result_url": const.VID_OAT_1, "attempts": 1}, worker_id="demo-worker", created_at=const.ts(days_ago=5, minutes=12)),
        ],
        "created_at": const.ts(days_ago=5, minutes=21),
        "updated_at": const.ts(days_ago=5, minutes=12),
    },
    {
        "id": 1003,
        "product_id": const.PRODUCT_COFFEE,
        "creative_plan_id": 201,
        "kind": "main_image_asset",
        "status": "succeeded",
        "result": {"url": const.IMG_COFFEE_MAIN},
        "error": None,
        "attempts": 1,
        "max_attempts": 3,
        "locked_at": None,
        "locked_by": None,
        "next_run_at": None,
        "started_at": const.ts(days_ago=5, minutes=7),
        "finished_at": const.ts(days_ago=5, minutes=5),
        "events": [
            _event(7, 1003, "queued", "pending", "生成任务已入队。", payload={"kind": "main_image_asset", "max_attempts": 3}, created_at=const.ts(days_ago=5, minutes=8)),
            _event(8, 1003, "started", "running", "worker 已开始执行生成任务。", payload={"attempts": 1}, worker_id="demo-worker", created_at=const.ts(days_ago=5, minutes=7)),
            _event(9, 1003, "succeeded", "succeeded", "生成任务执行成功。", payload={"result_url": const.IMG_COFFEE_MAIN, "attempts": 1}, worker_id="demo-worker", created_at=const.ts(days_ago=5, minutes=5)),
        ],
        "created_at": const.ts(days_ago=5, minutes=8),
        "updated_at": const.ts(days_ago=5, minutes=5),
    },
    {
        "id": 1004,
        "product_id": const.PRODUCT_COFFEE,
        "creative_plan_id": 202,
        "kind": "video_asset",
        "status": "failed",
        "result": {},
        "error": "视频供应商连续超时，任务已重试 3 次仍未返回结果。",
        "attempts": 3,
        "max_attempts": 3,
        "locked_at": None,
        "locked_by": None,
        "next_run_at": None,
        "started_at": const.ts(days_ago=4, hours=2),
        "finished_at": const.ts(days_ago=4, hours=1),
        "events": [
            _event(10, 1004, "queued", "pending", "生成任务已入队。", payload={"kind": "video_asset", "max_attempts": 3}, created_at=const.ts(days_ago=4, hours=3)),
            _event(11, 1004, "started", "running", "worker 已开始执行生成任务。", payload={"attempts": 3}, worker_id="demo-worker", created_at=const.ts(days_ago=4, hours=2)),
            _event(12, 1004, "failed", "failed", "视频供应商连续超时，任务已重试 3 次仍未返回结果。", payload={"attempts": 3}, worker_id="demo-worker", created_at=const.ts(days_ago=4, hours=1)),
        ],
        "created_at": const.ts(days_ago=4, hours=3),
        "updated_at": const.ts(days_ago=4, hours=1),
    },
    {
        "id": 1005,
        "product_id": const.PRODUCT_CUP,
        "creative_plan_id": 301,
        "kind": "main_image_asset",
        "status": "succeeded",
        "result": {"url": const.IMG_CUP_MAIN},
        "error": None,
        "attempts": 1,
        "max_attempts": 3,
        "locked_at": None,
        "locked_by": None,
        "next_run_at": None,
        "started_at": const.ts(days_ago=4, minutes=30),
        "finished_at": const.ts(days_ago=4, minutes=27),
        "events": [
            _event(13, 1005, "queued", "pending", "生成任务已入队。", payload={"kind": "main_image_asset", "max_attempts": 3}, created_at=const.ts(days_ago=4, minutes=31)),
            _event(14, 1005, "started", "running", "worker 已开始执行生成任务。", payload={"attempts": 1}, worker_id="demo-worker", created_at=const.ts(days_ago=4, minutes=30)),
            _event(15, 1005, "succeeded", "succeeded", "生成任务执行成功。", payload={"result_url": const.IMG_CUP_MAIN, "attempts": 1}, worker_id="demo-worker", created_at=const.ts(days_ago=4, minutes=27)),
        ],
        "created_at": const.ts(days_ago=4, minutes=31),
        "updated_at": const.ts(days_ago=4, minutes=27),
    },
    {
        "id": 1006,
        "product_id": const.PRODUCT_CUP,
        "creative_plan_id": 302,
        "kind": "video_asset",
        "status": "cancelled",
        "result": {},
        "error": "用户取消生成任务。",
        "attempts": 1,
        "max_attempts": 3,
        "locked_at": None,
        "locked_by": None,
        "next_run_at": None,
        "started_at": const.ts(days_ago=3, minutes=40),
        "finished_at": const.ts(days_ago=3, minutes=35),
        "events": [
            _event(16, 1006, "queued", "pending", "生成任务已入队。", payload={"kind": "video_asset", "max_attempts": 3}, created_at=const.ts(days_ago=3, minutes=41)),
            _event(17, 1006, "started", "running", "worker 已开始执行生成任务。", payload={"attempts": 1}, worker_id="demo-worker", created_at=const.ts(days_ago=3, minutes=40)),
            _event(18, 1006, "cancelled", "cancelled", "用户取消生成任务。", payload={"reason": "user_cancelled"}, created_at=const.ts(days_ago=3, minutes=35)),
        ],
        "created_at": const.ts(days_ago=3, minutes=41),
        "updated_at": const.ts(days_ago=3, minutes=35),
    },
    {
        "id": 1007,
        "product_id": const.PRODUCT_MASK,
        "creative_plan_id": 401,
        "kind": "main_image_asset",
        "status": "running",
        "result": {},
        "error": None,
        "attempts": 1,
        "max_attempts": 3,
        "locked_at": const.ts(hours=1),
        "locked_by": "worker-image-1",
        "next_run_at": None,
        "started_at": const.ts(hours=1),
        "finished_at": None,
        "events": [
            _event(19, 1007, "queued", "pending", "生成任务已入队。", payload={"kind": "main_image_asset", "max_attempts": 3}, created_at=const.ts(hours=1, minutes=5)),
            _event(20, 1007, "started", "running", "worker 已开始执行生成任务。", payload={"attempts": 1}, worker_id="worker-image-1", created_at=const.ts(hours=1)),
        ],
        "created_at": const.ts(hours=1, minutes=5),
        "updated_at": const.ts(hours=1),
    },
    {
        "id": 1008,
        "product_id": const.PRODUCT_MASK,
        "creative_plan_id": 402,
        "kind": "video_asset",
        "status": "succeeded",
        "result": {"url": const.VID_MASK},
        "error": None,
        "attempts": 2,
        "max_attempts": 3,
        "locked_at": None,
        "locked_by": None,
        "next_run_at": None,
        "started_at": const.ts(days_ago=2, hours=3),
        "finished_at": const.ts(days_ago=2, hours=2, minutes=50),
        "events": [
            _event(21, 1008, "queued", "pending", "生成任务已入队。", payload={"kind": "video_asset", "max_attempts": 3}, created_at=const.ts(days_ago=2, hours=3, minutes=5)),
            _event(22, 1008, "started", "running", "worker 已开始执行生成任务。", payload={"attempts": 2}, worker_id="worker-video-2", created_at=const.ts(days_ago=2, hours=3)),
            _event(23, 1008, "succeeded", "succeeded", "生成任务执行成功。", payload={"result_url": const.VID_MASK, "attempts": 2}, worker_id="worker-video-2", created_at=const.ts(days_ago=2, hours=2, minutes=50)),
        ],
        "created_at": const.ts(days_ago=2, hours=3, minutes=5),
        "updated_at": const.ts(days_ago=2, hours=2, minutes=50),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：素材库
# ---------------------------------------------------------------------------
GENERATED_ASSETS: list[dict[str, Any]] = [
    {
        "id": 1,
        "product_id": const.PRODUCT_OAT,
        "creative_plan_id": 101,
        "generation_job_id": 1001,
        "asset_type": "image",
        "title": "早餐场景首屏",
        "url": const.IMG_OAT_MAIN,
        "model": "demo",
        "size": "1024*1024",
        "duration": None,
        "status": "通过",
        "asset_version": 1,
        "usage_contexts": ["主图首屏", "商品卡"],
        "rating": 5,
        "tags": ["早餐", "低糖", "场景图"],
        "note": "首屏点击测试主版本。",
        "asset_metadata": {"provider": "demo", "orientation": "1:1", "source": "fixed_demo"},
        "created_at": const.ts(days_ago=6, minutes=6),
        "updated_at": const.ts(days_ago=2),
    },
    {
        "id": 2,
        "product_id": const.PRODUCT_OAT,
        "creative_plan_id": 101,
        "generation_job_id": None,
        "asset_type": "image",
        "title": "早餐场景首屏·配料证明",
        "url": const.IMG_OAT_ALT,
        "model": "demo",
        "size": "1024*1024",
        "duration": None,
        "status": "通过",
        "asset_version": 1,
        "usage_contexts": ["主图第二张", "详情页"],
        "rating": 4,
        "tags": ["配料", "证明点"],
        "note": "配料与独立包装证明版本。",
        "asset_metadata": {"provider": "demo", "orientation": "1:1", "source": "fixed_demo"},
        "created_at": const.ts(days_ago=6, minutes=4),
        "updated_at": const.ts(days_ago=3),
    },
    {
        "id": 3,
        "product_id": const.PRODUCT_OAT,
        "creative_plan_id": 102,
        "generation_job_id": 1002,
        "asset_type": "video",
        "title": "通勤早餐痛点脚本成片",
        "url": const.VID_OAT_1,
        "model": "demo",
        "size": "1280*720",
        "duration": 10,
        "status": "通过",
        "asset_version": 1,
        "usage_contexts": ["短视频投放", "信息流"],
        "rating": 4,
        "tags": ["痛点", "早餐"],
        "note": "痛点钩子版本，用于冷启动测试。",
        "asset_metadata": {"provider": "demo", "aspect_ratio": "16:9", "source": "fixed_demo"},
        "created_at": const.ts(days_ago=5, minutes=12),
        "updated_at": const.ts(days_ago=2),
    },
    {
        "id": 4,
        "product_id": const.PRODUCT_OAT,
        "creative_plan_id": 102,
        "generation_job_id": None,
        "asset_type": "video",
        "title": "早餐场景产品特写",
        "url": const.VID_OAT_2,
        "model": "demo",
        "size": "1280*720",
        "duration": 10,
        "status": "待审核",
        "asset_version": 1,
        "usage_contexts": ["短视频投放", "详情页"],
        "rating": 3,
        "tags": ["场景演示", "产品特写"],
        "note": "产品特写版本，待复测。",
        "asset_metadata": {"provider": "demo", "aspect_ratio": "16:9", "source": "fixed_demo"},
        "created_at": const.ts(days_ago=5, minutes=10),
        "updated_at": const.ts(days_ago=4),
    },
    {
        "id": 5,
        "product_id": const.PRODUCT_COFFEE,
        "creative_plan_id": 201,
        "generation_job_id": 1003,
        "asset_type": "image",
        "title": "通勤随身咖啡首屏",
        "url": const.IMG_COFFEE_MAIN,
        "model": "demo",
        "size": "1024*1024",
        "duration": None,
        "status": "通过",
        "asset_version": 1,
        "usage_contexts": ["主图首屏", "信息流"],
        "rating": 5,
        "tags": ["通勤", "便携", "冷萃"],
        "note": "通勤场景首屏主版本。",
        "asset_metadata": {"provider": "demo", "orientation": "1:1", "source": "fixed_demo"},
        "created_at": const.ts(days_ago=5, minutes=5),
        "updated_at": const.ts(days_ago=2),
    },
    {
        "id": 6,
        "product_id": const.PRODUCT_COFFEE,
        "creative_plan_id": 201,
        "generation_job_id": None,
        "asset_type": "image",
        "title": "冷萃条装冲调演示",
        "url": const.IMG_COFFEE_ALT,
        "model": "demo",
        "size": "1024*1024",
        "duration": None,
        "status": "待审核",
        "asset_version": 1,
        "usage_contexts": ["主图第二张", "详情页"],
        "rating": 3,
        "tags": ["条装", "冲调演示"],
        "note": "条装撕口与冲调步骤版本。",
        "asset_metadata": {"provider": "demo", "orientation": "1:1", "source": "fixed_demo"},
        "created_at": const.ts(days_ago=5, minutes=3),
        "updated_at": const.ts(days_ago=4),
    },
    {
        "id": 7,
        "product_id": const.PRODUCT_COFFEE,
        "creative_plan_id": 202,
        "generation_job_id": None,
        "asset_type": "video",
        "title": "办公室冷萃冲调成片",
        "url": const.VID_COFFEE_1,
        "model": "demo",
        "size": "1280*720",
        "duration": 10,
        "status": "通过",
        "asset_version": 1,
        "usage_contexts": ["短视频投放", "办公室场景"],
        "rating": 4,
        "tags": ["办公室", "冲调"],
        "note": "办公室午后场景版本。",
        "asset_metadata": {"provider": "demo", "aspect_ratio": "16:9", "source": "fixed_demo"},
        "created_at": const.ts(days_ago=4, hours=6),
        "updated_at": const.ts(days_ago=3),
    },
    {
        "id": 8,
        "product_id": const.PRODUCT_COFFEE,
        "creative_plan_id": 202,
        "generation_job_id": None,
        "asset_type": "video",
        "title": "冷萃冰饮口感特写",
        "url": const.VID_COFFEE_2,
        "model": "demo",
        "size": "1280*720",
        "duration": 10,
        "status": "通过",
        "asset_version": 1,
        "usage_contexts": ["短视频投放", "信息流"],
        "rating": 5,
        "tags": ["口感", "冰饮"],
        "note": "冰饮口感特写版本。",
        "asset_metadata": {"provider": "demo", "aspect_ratio": "16:9", "source": "fixed_demo"},
        "created_at": const.ts(days_ago=4, hours=5),
        "updated_at": const.ts(days_ago=2),
    },
    {
        "id": 9,
        "product_id": const.PRODUCT_CUP,
        "creative_plan_id": 301,
        "generation_job_id": 1005,
        "asset_type": "image",
        "title": "轻量通勤首屏",
        "url": const.IMG_CUP_MAIN,
        "model": "demo",
        "size": "1024*1024",
        "duration": None,
        "status": "通过",
        "asset_version": 1,
        "usage_contexts": ["主图首屏", "商品卡"],
        "rating": 5,
        "tags": ["通勤", "轻量", "保温"],
        "note": "轻量与保温双证明主版本。",
        "asset_metadata": {"provider": "demo", "orientation": "1:1", "source": "fixed_demo"},
        "created_at": const.ts(days_ago=4, minutes=27),
        "updated_at": const.ts(days_ago=2),
    },
    {
        "id": 10,
        "product_id": const.PRODUCT_CUP,
        "creative_plan_id": 302,
        "generation_job_id": None,
        "asset_type": "video",
        "title": "通勤装包实测成片",
        "url": const.VID_CUP,
        "model": "demo",
        "size": "1280*720",
        "duration": 10,
        "status": "待审核",
        "asset_version": 1,
        "usage_contexts": ["短视频投放", "通勤场景"],
        "rating": 4,
        "tags": ["装包", "保温实测"],
        "note": "通勤装包与温度验证版本，待复测。",
        "asset_metadata": {"provider": "demo", "aspect_ratio": "16:9", "source": "fixed_demo"},
        "created_at": const.ts(days_ago=3, minutes=50),
        "updated_at": const.ts(days_ago=2),
    },
    {
        "id": 11,
        "product_id": const.PRODUCT_MASK,
        "creative_plan_id": 401,
        "generation_job_id": None,
        "asset_type": "image",
        "title": "晒后修护补水面膜首屏",
        "url": const.IMG_MASK_MAIN,
        "model": "demo",
        "size": "1024*1024",
        "duration": None,
        "status": "通过",
        "asset_version": 1,
        "usage_contexts": ["主图首屏", "详情页"],
        "rating": 4,
        "tags": ["晒后", "补水", "服帖"],
        "note": "晒后修护场景首屏版本。",
        "asset_metadata": {"provider": "demo", "orientation": "1:1", "source": "fixed_demo"},
        "created_at": const.ts(days_ago=2, hours=8),
        "updated_at": const.ts(days_ago=1),
    },
    {
        "id": 12,
        "product_id": const.PRODUCT_MASK,
        "creative_plan_id": 402,
        "generation_job_id": 1008,
        "asset_type": "video",
        "title": "上脸服帖度演示成片",
        "url": const.VID_MASK,
        "model": "demo",
        "size": "1280*720",
        "duration": 10,
        "status": "通过",
        "asset_version": 1,
        "usage_contexts": ["短视频投放", "护肤种草"],
        "rating": 5,
        "tags": ["上脸", "服帖"],
        "note": "真实上脸服帖演示版本。",
        "asset_metadata": {"provider": "demo", "aspect_ratio": "16:9", "source": "fixed_demo"},
        "created_at": const.ts(days_ago=2, hours=2, minutes=50),
        "updated_at": const.ts(days_ago=1),
    },
    {
        "id": 13,
        "product_id": const.PRODUCT_MASK,
        "creative_plan_id": 402,
        "generation_job_id": None,
        "asset_type": "video",
        "title": "面膜精华质地特写",
        "url": const.VID_EXTRA,
        "model": "demo",
        "size": "1280*720",
        "duration": 10,
        "status": "待审核",
        "asset_version": 1,
        "usage_contexts": ["详情页", "备用素材"],
        "rating": 3,
        "tags": ["精华", "特写"],
        "note": "精华质地特写备用版本，待复测。",
        "asset_metadata": {"provider": "demo", "aspect_ratio": "16:9", "source": "fixed_demo"},
        "created_at": const.ts(days_ago=2, hours=2),
        "updated_at": const.ts(days_ago=1),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：推广链接
# ---------------------------------------------------------------------------
PROMOTION_LINKS: list[dict[str, Any]] = [
    {
        "id": 1,
        "product_id": const.PRODUCT_OAT,
        "label": "低糖燕麦饼干·短视频投放",
        "url": str(PRODUCTS[const.PRODUCT_OAT]["product_url"]),
        "link_type": "tracking",
        "scenario": "短视频投放",
        "status": "active",
        "tracking_code": "p1-short_video-demo01",
        "short_code": "demo-oat",
        "tracking_url": _with_utm(
            str(PRODUCTS[const.PRODUCT_OAT]["product_url"]),
            campaign="short_video",
            tracking_code="p1-short_video-demo01",
            content="demo_oat",
        ),
        "click_count": 128,
        "note": "早餐场景视频主投链接，按素材版本继续细分 utm_content。",
        "created_at": const.ts(days_ago=15),
        "updated_at": const.ts(days_ago=1),
    },
    {
        "id": 2,
        "product_id": const.PRODUCT_COFFEE,
        "label": "冷萃咖啡液·通勤信息流",
        "url": str(PRODUCTS[const.PRODUCT_COFFEE]["product_url"]),
        "link_type": "tracking",
        "scenario": "通勤信息流",
        "status": "active",
        "tracking_code": "p2-short_video-demo02",
        "short_code": "demo-coffee",
        "tracking_url": _with_utm(
            str(PRODUCTS[const.PRODUCT_COFFEE]["product_url"]),
            campaign="commute_feed",
            tracking_code="p2-short_video-demo02",
            content="demo_coffee",
        ),
        "click_count": 86,
        "note": "通勤场景信息流主投链接。",
        "created_at": const.ts(days_ago=13),
        "updated_at": const.ts(days_ago=2),
    },
    {
        "id": 3,
        "product_id": const.PRODUCT_CUP,
        "label": "轻量保温杯·通勤装包",
        "url": str(PRODUCTS[const.PRODUCT_CUP]["product_url"]),
        "link_type": "tracking",
        "scenario": "通勤装包场景",
        "status": "active",
        "tracking_code": "p3-short_video-demo03",
        "short_code": "demo-cup",
        "tracking_url": _with_utm(
            str(PRODUCTS[const.PRODUCT_CUP]["product_url"]),
            campaign="commute_bag",
            tracking_code="p3-short_video-demo03",
            content="demo_cup",
        ),
        "click_count": 54,
        "note": "通勤装包实测视频承接链接。",
        "created_at": const.ts(days_ago=12),
        "updated_at": const.ts(days_ago=2),
    },
    {
        "id": 4,
        "product_id": const.PRODUCT_MASK,
        "label": "修护面膜·晒后急救",
        "url": str(PRODUCTS[const.PRODUCT_MASK]["product_url"]),
        "link_type": "tracking",
        "scenario": "晒后修护场景",
        "status": "active",
        "tracking_code": "p4-short_video-demo04",
        "short_code": "demo-mask",
        "tracking_url": _with_utm(
            str(PRODUCTS[const.PRODUCT_MASK]["product_url"]),
            campaign="late_night_repair",
            tracking_code="p4-short_video-demo04",
            content="demo_mask",
        ),
        "click_count": 37,
        "note": "晒后修护素材承接链接。",
        "created_at": const.ts(days_ago=10),
        "updated_at": const.ts(days_ago=1),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：投放建议
# ---------------------------------------------------------------------------
AD_RECOMMENDATIONS: list[dict[str, Any]] = [
    {
        "id": 1,
        "product_id": const.PRODUCT_OAT,
        "source": "rules",
        "summary": "先用早餐场景主图验证点击，再用短视频承接转化，日预算控制在 120 元内。",
        "content": {
            "summary": "先用早餐场景主图验证点击，再用短视频承接转化，日预算控制在 120 元内。",
            "objective": "冷启动验证早餐场景素材的点击率与首单转化，7 天跑满 5 万曝光再判断是否放量。",
            "audience_segments": [
                {
                    "name": "通勤早餐人群",
                    "rationale": "时间紧、需要快速解决早餐，是低糖燕麦饼干最直接的需求人群。",
                    "targeting": ["25-35 岁一线城市上班族", "关注健康早餐与低糖零食", "近 30 天购买过代餐或燕麦产品"],
                },
                {
                    "name": "健身控糖人群",
                    "rationale": "关注糖分和饱腹感，愿意为配料更干净的产品支付溢价。",
                    "targeting": ["健身轻食兴趣人群", "低糖低卡关键词人群", "相似价格带健康零食购买人群"],
                },
            ],
            "budget_plan": {
                "daily_budget": "120.00",
                "allocation": ["60% 早餐场景主图", "30% 痛点短视频", "10% 表现突出素材加码"],
                "stop_loss_rule": "单个素材花费达到 120 元仍无成交时暂停，回到首屏表达优化。",
            },
            "creative_tests": [
                {
                    "name": "早餐场景首屏",
                    "hypothesis": "早餐效率与低糖标签能同时提升点击和首单转化。",
                    "asset_direction": "晨光餐桌 + 独立包装 + 低糖标签，首屏文案控制在 8 字内。",
                    "success_metric": "CTR ≥ 4%，点击到成交转化率 ≥ 4%。",
                },
                {
                    "name": "通勤早餐痛点脚本",
                    "hypothesis": "先抛时间不够的痛点，比直接讲卖点更容易获得完播和点击。",
                    "asset_direction": "3 秒痛点 + 4 秒产品演示 + 3 秒 CTA。",
                    "success_metric": "3 秒完播率与 CTR 同时观察。",
                },
            ],
            "bid_strategy": ["冷启动先用点击目标拿样本。", "样本稳定后再切成交目标，避免一开始成本过高。"],
            "risk_controls": ["低糖表达必须有配料表或检测信息支撑。", "不在样本不足时连续加预算。"],
            "next_steps": ["建立 2 组素材实验并绑定 demo-oat 链接。", "跑满 7 天后补录经营数据并复盘。"],
            "llm_model": "demo-rules",
        },
        "confirmation_status": "confirmed",
        "confirmed_by_user_id": const.USER_OWNER,
        "confirmed_at": const.ts(days_ago=4),
        "confirmation_note": "早餐场景方向明确，先按 120 元日预算小步测试。",
        "created_at": const.ts(days_ago=6),
        "updated_at": const.ts(days_ago=4),
    },
    {
        "id": 2,
        "product_id": const.PRODUCT_COFFEE,
        "source": "rules",
        "summary": "用通勤条装与单杯成本做冷启动，先验证点击，再观察办公室场景转化。",
        "content": {
            "summary": "用通勤条装与单杯成本做冷启动，先验证点击，再观察办公室场景转化。",
            "objective": "用 80 元日预算验证通勤与办公室两个场景，7 天内找到可复制的素材方向。",
            "audience_segments": [
                {
                    "name": "通勤咖啡刚需人群",
                    "rationale": "每天需要咖啡，但不愿排队，条装冷萃能直接替代部分便利店消费。",
                    "targeting": ["一线城市通勤白领", "近 30 天购买过咖啡液或挂耳", "关注便携咖啡关键词"],
                },
                {
                    "name": "办公室囤货人群",
                    "rationale": "办公室场景更看重方便、可分享和单杯成本。",
                    "targeting": ["开放办公场景人群", "办公室零食咖啡团购兴趣", "相似价格带饮品购买人群"],
                },
            ],
            "budget_plan": {
                "daily_budget": "80.00",
                "allocation": ["50% 通勤条装主图", "40% 办公室冲调视频", "10% 预留测试"],
                "stop_loss_rule": "连续 3 天点击成本高于 2 元且无成交时暂停素材。",
            },
            "creative_tests": [
                {
                    "name": "通勤随身咖啡首屏",
                    "hypothesis": "「单杯不到 5 元」能快速建立性价比认知。",
                    "asset_direction": "通勤包 + 条装 + 冰杯同框，主文案突出随身和成本。",
                    "success_metric": "CTR ≥ 3.5%，点击成本 ≤ 2 元。",
                },
                {
                    "name": "办公室冷萃冲调脚本",
                    "hypothesis": "10 秒冲调演示能降低尝试门槛。",
                    "asset_direction": "办公室午后场景，完整展示撕开、倒水、饮用。",
                    "success_metric": "完播率与转化率同时观察。",
                },
            ],
            "bid_strategy": ["先点击目标，跑出样本后切成交。", "两个场景分开建组，避免预算互相挤压。"],
            "risk_controls": ["不承诺提神、减肥等功效。", "办公室场景注意避免出现真实公司标识。"],
            "next_steps": ["确认建议后创建 draft 实验。", "绑定 demo-coffee 链接并开始小预算测试。"],
            "llm_model": "demo-rules",
        },
        "confirmation_status": "draft",
        "confirmed_by_user_id": None,
        "confirmed_at": None,
        "confirmation_note": None,
        "created_at": const.ts(days_ago=3),
        "updated_at": const.ts(days_ago=3),
    },
    {
        "id": 3,
        "product_id": const.PRODUCT_CUP,
        "source": "rules",
        "summary": "在已跑通的通勤装包素材上小步放量，同时补充轻户外场景对照。",
        "content": {
            "summary": "在已跑通的通勤装包素材上小步放量，同时补充轻户外场景对照。",
            "objective": "保持 ROI 稳定的前提下，把通勤素材预算提高 20%，并验证轻户外场景。",
            "audience_segments": [
                {
                    "name": "通勤轻量人群",
                    "rationale": "已通过装包实测素材验证，核心诉求是轻和密封。",
                    "targeting": ["通勤装包兴趣人群", "轻量水杯关键词人群", "近 30 天购买过保温杯人群"],
                },
                {
                    "name": "轻户外人群",
                    "rationale": "对保温和便携同时敏感，可作为第二增长场景。",
                    "targeting": ["徒步露营兴趣人群", "户外饮水装备关键词", "相似价格带户外用品购买人群"],
                },
            ],
            "budget_plan": {
                "daily_budget": "150.00",
                "allocation": ["70% 通勤装包素材", "20% 轻户外新素材", "10% 机动"],
                "stop_loss_rule": "加预算后 ROI 连续 2 天低于 1.5 时回到原预算。",
            },
            "creative_tests": [
                {
                    "name": "通勤装包实测",
                    "hypothesis": "装包与单手开盖演示能持续稳定转化。",
                    "asset_direction": "保持现有结构，替换不同颜色和人物。",
                    "success_metric": "ROI ≥ 2.0，CPA 不高于当前水平 20%。",
                },
                {
                    "name": "轻户外保温对照",
                    "hypothesis": "户外场景能放大保温时长的价值感。",
                    "asset_direction": "徒步中途喝水 + 温度计验证。",
                    "success_metric": "先看 CTR，再比较 CPA。",
                },
            ],
            "bid_strategy": ["成熟素材维持成交目标。", "新场景先用点击目标低成本测试。"],
            "risk_controls": ["加预算幅度单次不超过 30%。", "轻户外素材避免夸大保温时长。"],
            "next_steps": ["复制通勤实验结构并提高预算。", "准备轻户外对照素材，跑满 5 天再判断。"],
            "llm_model": "demo-rules",
        },
        "confirmation_status": "confirmed",
        "confirmed_by_user_id": const.USER_OWNER,
        "confirmed_at": const.ts(days_ago=8),
        "confirmation_note": "通勤素材表现稳定，同意小步放量并测试轻户外。",
        "created_at": const.ts(days_ago=9),
        "updated_at": const.ts(days_ago=8),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：投放实验
# ---------------------------------------------------------------------------
AD_EXPERIMENTS: list[dict[str, Any]] = [
    {
        "id": 1,
        "product_id": const.PRODUCT_OAT,
        "generated_asset_id": 1,
        "promotion_link_id": 1,
        "name": "燕麦饼干·早餐场景主图 A/B",
        "objective": "验证早餐场景主图对点击率与首单转化的提升。",
        "audience": "25-35 岁通勤上班族",
        "daily_budget": "120.00",
        "status": "active",
        "success_metric": "CTR ≥ 4% 且 ROI ≥ 2.0",
        "hypothesis": "早餐效率 + 低糖标签能同时提升点击和成交。",
        "note": "当前主跑实验，已连续观察 3 个周期。",
        "created_at": const.ts(days_ago=20),
        "updated_at": const.ts(days_ago=1),
    },
    {
        "id": 2,
        "product_id": const.PRODUCT_COFFEE,
        "generated_asset_id": 5,
        "promotion_link_id": 2,
        "name": "冷萃咖啡液·通勤便携冷启动",
        "objective": "用通勤条装素材冷启动，验证单杯成本卖点的点击效率。",
        "audience": "一线城市通勤白领",
        "daily_budget": "80.00",
        "status": "draft",
        "success_metric": "CTR ≥ 3.5% 且 CPA ≤ 25 元",
        "hypothesis": "「单杯不到 5 元」比风味描述更容易带来点击。",
        "note": "建议已生成，等待人工确认后开始投放。",
        "created_at": const.ts(days_ago=5),
        "updated_at": const.ts(days_ago=3),
    },
    {
        "id": 3,
        "product_id": const.PRODUCT_CUP,
        "generated_asset_id": 9,
        "promotion_link_id": 3,
        "name": "保温杯·轻量通勤人群测试",
        "objective": "验证轻量装包素材在通勤人群中的转化效率。",
        "audience": "通勤与轻户外人群",
        "daily_budget": "150.00",
        "status": "completed",
        "success_metric": "ROI ≥ 1.5",
        "hypothesis": "轻量和 12 小时保温双证明能支撑 129 元价格带。",
        "note": "实验已完成，数据保留用于复盘与复制。",
        "created_at": const.ts(days_ago=22),
        "updated_at": const.ts(days_ago=2),
    },
    {
        "id": 4,
        "product_id": const.PRODUCT_MASK,
        "generated_asset_id": 11,
        "promotion_link_id": 4,
        "name": "面膜·晒后修护素材复测",
        "objective": "复测上脸服帖素材对敏感肌人群的转化表现。",
        "audience": "敏感肌、晒后修护与日常补水人群",
        "daily_budget": "100.00",
        "status": "paused",
        "success_metric": "CTR ≥ 3% 且 ROI ≥ 1.2",
        "hypothesis": "真实上脸演示能降低敏感肌用户的尝试顾虑。",
        "note": "因素材审核未完成暂停，待新素材通过后恢复。",
        "created_at": const.ts(days_ago=12),
        "updated_at": const.ts(days_ago=2),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：经营记录
# ---------------------------------------------------------------------------
PERFORMANCE_RECORDS: list[dict[str, Any]] = [
    {
        "id": 1,
        "product_id": const.PRODUCT_OAT,
        "creative_plan_id": 101,
        "ad_experiment_id": 1,
        "promotion_link_id": 1,
        "generated_asset_id": 1,
        "period_start": const.date_str(14),
        "period_end": const.date_str(8),
        "impressions": 48200,
        "clicks": 2280,
        "ctr": "0.0473",
        "conversions": 114,
        "conversion_rate": "0.0500",
        "spend": "520.00",
        "revenue": "1640.00",
        "roi": "3.1538",
        "notes": "早餐场景主图第一周数据，点击和转化均高于预期。",
        "created_at": const.ts(days_ago=8),
        "updated_at": const.ts(days_ago=8),
    },
    {
        "id": 2,
        "product_id": const.PRODUCT_OAT,
        "creative_plan_id": 101,
        "ad_experiment_id": 1,
        "promotion_link_id": 1,
        "generated_asset_id": 1,
        "period_start": const.date_str(7),
        "period_end": const.date_str(1),
        "impressions": 53600,
        "clicks": 2680,
        "ctr": "0.0500",
        "conversions": 142,
        "conversion_rate": "0.0530",
        "spend": "680.00",
        "revenue": "2130.00",
        "roi": "3.1324",
        "notes": "第二周保持稳定，曝光扩大后 CTR 未明显衰减。",
        "created_at": const.ts(days_ago=1),
        "updated_at": const.ts(days_ago=1),
    },
    {
        "id": 3,
        "product_id": const.PRODUCT_OAT,
        "creative_plan_id": 101,
        "ad_experiment_id": 1,
        "promotion_link_id": 1,
        "generated_asset_id": 1,
        "period_start": const.date_str(0),
        "period_end": const.date_str(0),
        "impressions": 8600,
        "clicks": 412,
        "ctr": "0.0479",
        "conversions": 19,
        "conversion_rate": "0.0461",
        "spend": "95.00",
        "revenue": "285.00",
        "roi": "3.0000",
        "notes": "当日数据，样本量较小，仅用于观察趋势。",
        "created_at": const.ts(days_ago=0, hours=2),
        "updated_at": const.ts(days_ago=0, hours=2),
    },
    {
        "id": 4,
        "product_id": const.PRODUCT_CUP,
        "creative_plan_id": 301,
        "ad_experiment_id": 3,
        "promotion_link_id": 3,
        "generated_asset_id": 9,
        "period_start": const.date_str(19),
        "period_end": const.date_str(13),
        "impressions": 39500,
        "clicks": 1580,
        "ctr": "0.0400",
        "conversions": 63,
        "conversion_rate": "0.0399",
        "spend": "720.00",
        "revenue": "1440.00",
        "roi": "2.0000",
        "notes": "实验首周，轻量装包素材点击达标。",
        "created_at": const.ts(days_ago=13),
        "updated_at": const.ts(days_ago=13),
    },
    {
        "id": 5,
        "product_id": const.PRODUCT_CUP,
        "creative_plan_id": 301,
        "ad_experiment_id": 3,
        "promotion_link_id": 3,
        "generated_asset_id": 9,
        "period_start": const.date_str(12),
        "period_end": const.date_str(6),
        "impressions": 42800,
        "clicks": 1498,
        "ctr": "0.0350",
        "conversions": 54,
        "conversion_rate": "0.0360",
        "spend": "780.00",
        "revenue": "1350.00",
        "roi": "1.7308",
        "notes": "第二周点击率回落，承接页转化需要优化。",
        "created_at": const.ts(days_ago=6),
        "updated_at": const.ts(days_ago=6),
    },
    {
        "id": 6,
        "product_id": const.PRODUCT_CUP,
        "creative_plan_id": 301,
        "ad_experiment_id": 3,
        "promotion_link_id": 3,
        "generated_asset_id": 9,
        "period_start": const.date_str(5),
        "period_end": const.date_str(0),
        "impressions": 35100,
        "clicks": 1280,
        "ctr": "0.0365",
        "conversions": 47,
        "conversion_rate": "0.0367",
        "spend": "640.00",
        "revenue": "1080.00",
        "roi": "1.6875",
        "notes": "实验收尾周，ROI 稳定但未达到放量线。",
        "created_at": const.ts(days_ago=0, hours=4),
        "updated_at": const.ts(days_ago=0, hours=4),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：复盘报告
# ---------------------------------------------------------------------------
REVIEW_REPORTS: list[dict[str, Any]] = [
    {
        "id": 1,
        "product_id": const.PRODUCT_OAT,
        "period_start": const.date_str(7),
        "period_end": const.date_str(1),
        "summary": "本周期累计曝光 53600，点击 2680，成交 142，ROI 为 3.13，早餐场景素材表现稳定。",
        "insights": [
            "CTR 5.00% 高于健康零食类目常见水平，早餐场景与低糖标签组合有效。",
            "转化率 5.30% 同步提升，说明素材承诺与详情页承接基本一致。",
            "ROI 3.13 具备小步放量条件，但需要观察加预算后的点击成本变化。",
        ],
        "next_actions": [
            "将日预算提高 20%，同时保留当前素材作为对照。",
            "复制早餐场景结构，制作办公室分享与健身加餐两个版本。",
            "继续绑定 demo-oat 链接，保持归因口径一致。",
        ],
        "created_at": const.ts(days_ago=1),
        "updated_at": const.ts(days_ago=1),
    },
    {
        "id": 2,
        "product_id": const.PRODUCT_CUP,
        "period_start": const.date_str(5),
        "period_end": const.date_str(0),
        "summary": "实验收尾周累计曝光 35100，点击 1280，成交 47，ROI 为 1.69，未达到放量线。",
        "insights": [
            "CTR 3.65% 较首周回落，轻量卖点的首屏吸引力需要更新。",
            "转化率 3.67% 基本稳定，问题更多在点击而不是承接页。",
            "ROI 1.69 高于成本线但低于放量标准，适合保留观察而非加预算。",
        ],
        "next_actions": [
            "实验标记完成，保留数据作为下一轮对照。",
            "下一版主图增加装包对比和使用场景，而不是重复重量数字。",
            "补充轻户外场景素材，寻找第二增长方向。",
        ],
        "created_at": const.ts(days_ago=0, hours=5),
        "updated_at": const.ts(days_ago=0, hours=5),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：公开链接解析任务
# ---------------------------------------------------------------------------
PUBLIC_LINK_PARSE_TASKS: list[dict[str, Any]] = [
    {
        "id": 1,
        "product_id": const.PRODUCT_OAT,
        "task_type": "competitor_import",
        "url": "https://www.douyin.com/product/oat-biscuit-demo",
        "platform": "douyin",
        "status": "succeeded",
        "result": {
            "competitor_id": 201,
            "name": "燕麦饼干竞品 A",
            "message": "已解析公开商品页并创建竞品档案。",
        },
        "error": None,
        "attempts": 1,
        "max_attempts": 3,
        "next_run_at": None,
        "started_at": const.ts(days_ago=7, minutes=3),
        "finished_at": const.ts(days_ago=7, minutes=2),
        "created_at": const.ts(days_ago=7, minutes=4),
        "updated_at": const.ts(days_ago=7, minutes=2),
    },
    {
        "id": 2,
        "product_id": const.PRODUCT_COFFEE,
        "task_type": "competitor_import",
        "url": "https://item.taobao.com/item.htm?id=demo-coffee",
        "platform": "taobao",
        "status": "failed",
        "result": {},
        "error": "页面反爬校验未通过，请稍后重试或手工录入竞品信息。",
        "attempts": 3,
        "max_attempts": 3,
        "next_run_at": None,
        "started_at": const.ts(days_ago=6, hours=1),
        "finished_at": const.ts(days_ago=6),
        "created_at": const.ts(days_ago=6, hours=2),
        "updated_at": const.ts(days_ago=6),
    },
]


# ---------------------------------------------------------------------------
# 供 catalog 领域组装 ProductDetail 使用
# ---------------------------------------------------------------------------
def for_product(product_id: int) -> dict[str, list[dict[str, Any]]]:
    """返回指定商品的创意领域数据切片，键名与 ProductDetail 完全一致。"""
    return {
        "creative_plans": [copy.deepcopy(row) for row in CREATIVE_PLANS if int(row["product_id"]) == int(product_id)],
        "performance_records": [
            copy.deepcopy(row) for row in PERFORMANCE_RECORDS if int(row["product_id"]) == int(product_id)
        ],
        "review_reports": [copy.deepcopy(row) for row in REVIEW_REPORTS if int(row["product_id"]) == int(product_id)],
        "ad_recommendations": [
            copy.deepcopy(row) for row in AD_RECOMMENDATIONS if int(row["product_id"]) == int(product_id)
        ],
        "ad_experiments": [copy.deepcopy(row) for row in AD_EXPERIMENTS if int(row["product_id"]) == int(product_id)],
        "promotion_links": [
            copy.deepcopy(row) for row in PROMOTION_LINKS if int(row["product_id"]) == int(product_id)
        ],
        "generated_assets": [
            copy.deepcopy(row) for row in GENERATED_ASSETS if int(row["product_id"]) == int(product_id)
        ],
        "diagnoses": [copy.deepcopy(row) for row in DIAGNOSES if int(row["product_id"]) == int(product_id)],
        "generation_jobs": [
            copy.deepcopy(row) for row in GENERATION_JOBS if int(row["product_id"]) == int(product_id)
        ],
        "public_link_parse_tasks": [
            copy.deepcopy(row) for row in PUBLIC_LINK_PARSE_TASKS if int(row["product_id"]) == int(product_id)
        ],
    }


# ---------------------------------------------------------------------------
# 商品诊断
# ---------------------------------------------------------------------------
@router.post(
    "/products/{product_id}/diagnoses/generate",
    status_code=status.HTTP_201_CREATED,
)
def generate_diagnosis(product_id: int) -> dict[str, Any]:
    """生成一条新的商品诊断；演示环境直接返回规则版结果。"""
    _require_product(product_id)
    diagnosis = _build_diagnosis(product_id)
    DIAGNOSES.append(diagnosis)
    return diagnosis


@router.patch("/products/{product_id}/diagnoses/{diagnosis_id}")
def update_diagnosis(
    product_id: int,
    diagnosis_id: int,
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """更新商品诊断的可编辑字段。"""
    _require_product(product_id)
    diagnosis = _require_row(DIAGNOSES, diagnosis_id, product_id, "商品诊断")
    allowed = {
        "source",
        "positioning",
        "price_band",
        "audience_insights",
        "pain_points",
        "selling_point_analysis",
        "risks",
        "recommendations",
        "raw_output",
    }
    for field in allowed:
        if field in payload:
            diagnosis[field] = payload[field]
    diagnosis["updated_at"] = const.ts()
    return diagnosis


# ---------------------------------------------------------------------------
# 创意方案
# ---------------------------------------------------------------------------
@router.post(
    "/products/{product_id}/creative-plans",
    status_code=status.HTTP_201_CREATED,
)
def create_creative_plan(
    product_id: int,
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """创建一条可编辑的创意方案。"""
    _require_product(product_id)
    plan_type = str(payload.get("type") or "")
    if plan_type not in {"main_image", "video_script", "title", "detail"}:
        reject("创意方案类型不合法。")
    title = str(payload.get("title") or "").strip()
    if not title:
        reject("创意方案标题不能为空。")
    content = payload.get("content")
    now = const.ts()
    plan = {
        "id": next_id(CREATIVE_PLANS),
        "product_id": int(product_id),
        "agent_run_id": None,
        "type": plan_type,
        "title": title,
        "content": content if isinstance(content, dict) else {},
        "rationale": payload.get("rationale"),
        "status": str(payload.get("status") or "draft"),
        "created_at": now,
        "updated_at": now,
    }
    CREATIVE_PLANS.append(plan)
    return plan


@router.patch("/products/{product_id}/creative-plans/{creative_plan_id}")
def update_creative_plan(
    product_id: int,
    creative_plan_id: int,
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """更新创意方案标题、内容、理由或状态。"""
    _require_product(product_id)
    plan = _require_row(CREATIVE_PLANS, creative_plan_id, product_id, "创意方案")
    for field in ("title", "content", "rationale", "status"):
        if field in payload:
            plan[field] = payload[field]
    plan["updated_at"] = const.ts()
    return plan


@router.patch("/products/{product_id}/creative-plans/{creative_plan_id}/assets")
def update_creative_plan_asset(
    product_id: int,
    creative_plan_id: int,
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """更新方案内已生成素材的审核、评分和标签信息。"""
    _require_product(product_id)
    plan = _require_row(CREATIVE_PLANS, creative_plan_id, product_id, "创意方案")
    url = str(payload.get("url") or "")
    asset_type = str(payload.get("asset_type") or "")
    if not url or asset_type not in {"image", "video"}:
        reject("素材地址和类型不能为空。")

    key = "generated_images" if asset_type == "image" else "generated_videos"
    content = plan.setdefault("content", {})
    assets = content.get(key)
    if not isinstance(assets, list):
        assets = []

    updated = False
    next_assets: list[Any] = []
    for item in assets:
        if not isinstance(item, dict) or item.get("url") != url:
            next_assets.append(item)
            continue
        next_item = dict(item)
        for field in ("rating", "tags", "note", "status", "asset_version", "usage_contexts"):
            if field in payload:
                next_item[field] = payload[field]
        next_assets.append(next_item)
        updated = True

    if not updated:
        raise not_found("生成素材", creative_plan_id)

    content[key] = next_assets
    plan["updated_at"] = const.ts()

    # 方案内素材和素材库是同一次审核操作的两个视图，这里保持同步。
    for asset in GENERATED_ASSETS:
        if int(asset["product_id"]) != int(product_id) or asset["url"] != url:
            continue
        for field in ("rating", "tags", "note", "status", "asset_version", "usage_contexts"):
            if field in payload:
                asset[field] = payload[field]
        asset["updated_at"] = const.ts()
    return plan


def _new_main_image_plan(product_id: int, variant: int) -> dict[str, Any]:
    """构造一条主图方案，演示环境直接附带一张已生成图片。"""
    product = PRODUCTS[product_id]
    focus = (product["selling_points"] or ["核心卖点"])[0]
    images = IMAGES_BY_PRODUCT.get(product_id) or []
    url = images[variant % len(images)] if images else None
    now = const.ts()
    content: dict[str, Any] = {
        "angle": "用具体使用场景承接需求，优先测试点击效率。",
        "headline": f"{focus}，日常更省心",
        "sub_headline": f"{product['category']} · 到手价 {product['price']} 元",
        "visual_focus": f"商品主体清晰，突出「{focus}」对应的使用结果，画面干净明亮。",
        "layout": "商品占画面中心，左上主文案，右下两到三枚卖点标签，保证搜索列表可读性。",
        "image_prompt": f"{product['name']}电商主图，突出{focus}，干净背景，中文主文案，高清写实，适合信息流投放。",
        "proof_points": list(product["selling_points"]),
        "suitable_audience": product["target_audience"],
        "source": "rules",
        "generated_images": [],
        "generated_videos": [],
    }
    if url:
        content["generated_images"].append(
            _asset_entry(
                url,
                "image",
                size="1024*1024",
                rating=4,
                usage_contexts=["主图首屏", "信息流"],
                tags=["演示生成", focus],
                note="演示环境生成的主图方案，可直接继续编辑或复测。",
            )
        )
    return {
        "id": next_id(CREATIVE_PLANS),
        "product_id": int(product_id),
        "agent_run_id": None,
        "type": "main_image",
        "title": f"{product['name']}·场景主图方案 {variant + 1}",
        "content": content,
        "rationale": content["angle"],
        "status": "draft",
        "created_at": now,
        "updated_at": now,
    }


def _new_video_plan(product_id: int, duration_seconds: int, variant: int) -> dict[str, Any]:
    """构造一条短视频脚本方案，演示环境直接附带一条已生成视频。"""
    product = PRODUCTS[product_id]
    focus = (product["selling_points"] or ["核心卖点"])[0]
    videos = VIDEOS_BY_PRODUCT.get(product_id) or []
    url = videos[variant % len(videos)] if videos else None
    now = const.ts()
    scenes = [
        {
            "shot": f"0-{max(1, duration_seconds // 3)}s",
            "visual": "快速展示用户在使用前的困扰或需求场景。",
            "voiceover": f"如果你也在意{focus}，这个方法可以了解一下。",
        },
        {
            "shot": f"{max(1, duration_seconds // 3)}-{max(2, duration_seconds * 2 // 3)}s",
            "visual": f"商品特写，镜头对准「{focus}」对应的使用细节。",
            "voiceover": f"{product['name']}把{focus}做成了日常可用的体验。",
        },
        {
            "shot": f"{max(2, duration_seconds * 2 // 3)}-{duration_seconds}s",
            "visual": "商品与价格权益同框，画面收尾。",
            "voiceover": "点商品卡，看看是否适合你的使用场景。",
        },
    ]
    content: dict[str, Any] = {
        "angle": "痛点钩子开场，再用产品演示和 CTA 完成转化。",
        "hook": f"还在为{focus}反复纠结吗？",
        "script": "；".join(f"{scene['shot']} {scene['voiceover']}" for scene in scenes),
        "storyboard": scenes,
        "scenes": scenes,
        "duration_seconds": duration_seconds,
        "selling_point_proof": list(product["selling_points"]),
        "cta": "点商品卡，先看详情和优惠。",
        "video_prompt": f"{product['name']}短视频，围绕{focus}展示真实使用场景，{duration_seconds} 秒竖屏，自然光线。",
        "source": "rules",
        "generated_images": [],
        "generated_videos": [],
    }
    if url:
        content["generated_videos"].append(
            _asset_entry(
                url,
                "video",
                size="1280*720",
                rating=4,
                usage_contexts=["短视频投放", "信息流"],
                tags=["演示生成", focus],
                note="演示环境生成的短视频方案，可直接继续编辑或复测。",
                duration=duration_seconds,
            )
        )
    return {
        "id": next_id(CREATIVE_PLANS),
        "product_id": int(product_id),
        "agent_run_id": None,
        "type": "video_script",
        "title": f"{product['name']}·短视频脚本方案 {variant + 1}",
        "content": content,
        "rationale": content["angle"],
        "status": "draft",
        "created_at": now,
        "updated_at": now,
    }


@router.post(
    "/products/{product_id}/creative-plans/main-images/generate",
    status_code=status.HTTP_201_CREATED,
)
def generate_main_image_plans(product_id: int) -> list[dict[str, Any]]:
    """生成两条主图方案，并立即附带演示图片。"""
    _require_product(product_id)
    # 逐个构造并立即入列表，保证 next_id 在批次内也能拿到递增 ID。
    plans: list[dict[str, Any]] = []
    for index in range(2):
        plan = _new_main_image_plan(product_id, index)
        CREATIVE_PLANS.append(plan)
        plans.append(plan)
    return plans


@router.post(
    "/products/{product_id}/creative-plans/video-scripts/generate",
    status_code=status.HTTP_201_CREATED,
)
def generate_video_script_plans(
    product_id: int,
    payload: dict[str, Any] | None = Body(default=None),
) -> list[dict[str, Any]]:
    """生成两条视频脚本方案，时长按请求夹到 4-15 秒。"""
    _require_product(product_id)
    raw_duration = (payload or {}).get("duration_seconds", 10)
    try:
        duration_seconds = int(raw_duration)
    except (TypeError, ValueError):
        duration_seconds = 10
    duration_seconds = min(15, max(4, duration_seconds))

    plans: list[dict[str, Any]] = []
    for index in range(2):
        plan = _new_video_plan(product_id, duration_seconds, index)
        CREATIVE_PLANS.append(plan)
        plans.append(plan)
    return plans


# ---------------------------------------------------------------------------
# 生成任务
# ---------------------------------------------------------------------------
@router.post(
    "/products/{product_id}/creative-plans/{creative_plan_id}/images/generate",
    status_code=status.HTTP_202_ACCEPTED,
)
def generate_plan_image(product_id: int, creative_plan_id: int) -> dict[str, Any]:
    """为指定主图方案生成图片；演示环境直接返回成功任务。"""
    _require_product(product_id)
    plan = _require_row(CREATIVE_PLANS, creative_plan_id, product_id, "创意方案")
    if plan.get("type") != "main_image":
        reject("创意方案不是主图方案。")
    return _create_generation_job(plan, "main_image_asset")


@router.post(
    "/products/{product_id}/creative-plans/{creative_plan_id}/videos/generate",
    status_code=status.HTTP_202_ACCEPTED,
)
def generate_plan_video(product_id: int, creative_plan_id: int) -> dict[str, Any]:
    """为指定视频脚本生成成片；演示环境直接返回成功任务。"""
    _require_product(product_id)
    plan = _require_row(CREATIVE_PLANS, creative_plan_id, product_id, "创意方案")
    if plan.get("type") != "video_script":
        reject("创意方案不是视频脚本。")
    return _create_generation_job(plan, "video_asset")


@router.post("/products/{product_id}/generation-jobs/{job_id}/cancel")
def cancel_generation_job(product_id: int, job_id: int) -> dict[str, Any]:
    """取消排队或执行中的生成任务。"""
    _require_product(product_id)
    job = _require_row(GENERATION_JOBS, job_id, product_id, "生成任务")
    if job.get("status") not in {"pending", "running"}:
        reject("只有排队中或执行中的任务可以取消。")
    now = const.ts()
    job["status"] = "cancelled"
    job["error"] = "用户取消生成任务。"
    job["locked_at"] = None
    job["locked_by"] = None
    job["next_run_at"] = None
    job["finished_at"] = now
    job["updated_at"] = now
    _append_event(job, "cancelled", "cancelled", "用户取消生成任务。", payload={"reason": "user_cancelled"})
    return job


@router.post(
    "/products/{product_id}/generation-jobs/{job_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_generation_job(product_id: int, job_id: int) -> dict[str, Any]:
    """重试失败任务；演示环境直接重跑并返回成功结果。"""
    _require_product(product_id)
    job = _require_row(GENERATION_JOBS, job_id, product_id, "生成任务")

    # 已在队列或执行中的任务保持幂等，避免重复点击产生多条生成请求。
    if job.get("status") in {"pending", "running"}:
        return job
    if job.get("status") != "failed":
        reject("只有失败任务可以重试。")

    plan = _require_row(CREATIVE_PLANS, int(job["creative_plan_id"]), product_id, "创意方案")
    kind = str(job["kind"])
    url = _pick_media(plan, kind)
    now = const.ts()
    job["status"] = "succeeded"
    job["result"] = {"url": url}
    job["error"] = None
    job["attempts"] = min(
        int(job.get("attempts") or 0) + 1,
        int(job.get("max_attempts") or 3),
    )
    job["locked_at"] = None
    job["locked_by"] = None
    job["next_run_at"] = None
    job["started_at"] = now
    job["finished_at"] = now
    job["updated_at"] = now
    _append_event(job, "retry_requested", "pending", "用户请求重试生成任务。", payload={"next_run_at": now})
    _append_event(job, "started", "running", "worker 已开始执行生成任务。", payload={"attempts": job["attempts"]}, worker_id="demo-worker")
    _append_event(job, "succeeded", "succeeded", "生成任务执行成功。", payload={"result_url": url, "attempts": job["attempts"]}, worker_id="demo-worker")
    _append_plan_media(plan, kind, url)
    _ensure_asset_record(product_id, plan, kind, url, job_id=int(job["id"]))
    return job


# ---------------------------------------------------------------------------
# 投放建议
# ---------------------------------------------------------------------------
@router.post(
    "/products/{product_id}/ad-recommendations/generate",
    status_code=status.HTTP_201_CREATED,
)
def generate_ad_recommendation(product_id: int) -> dict[str, Any]:
    """生成一条新的投放建议。"""
    _require_product(product_id)
    recommendation = _build_ad_recommendation(product_id)
    AD_RECOMMENDATIONS.append(recommendation)
    return recommendation


@router.patch("/products/{product_id}/ad-recommendations/{recommendation_id}/confirmation")
def confirm_ad_recommendation(
    product_id: int,
    recommendation_id: int,
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """记录人工对投放建议的确认或拒绝结论。"""
    _require_product(product_id)
    recommendation = _require_row(AD_RECOMMENDATIONS, recommendation_id, product_id, "投放建议")
    confirmation_status = str(payload.get("confirmation_status") or "")
    if confirmation_status not in {"confirmed", "rejected"}:
        reject("确认状态只能是 confirmed 或 rejected。")
    recommendation["confirmation_status"] = confirmation_status
    recommendation["confirmation_note"] = payload.get("confirmation_note")
    recommendation["confirmed_by_user_id"] = const.USER_OWNER
    recommendation["confirmed_at"] = const.ts()
    recommendation["updated_at"] = const.ts()
    return recommendation


# ---------------------------------------------------------------------------
# 投放实验
# ---------------------------------------------------------------------------
def _experiment_summary(experiment: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    """汇总单个实验的经营数据并给出人工决策提示。"""
    linked = [row for row in records if row.get("ad_experiment_id") == experiment["id"]]
    impressions = sum(int(row.get("impressions") or 0) for row in linked)
    clicks = sum(int(row.get("clicks") or 0) for row in linked)
    conversions = sum(int(row.get("conversions") or 0) for row in linked)
    spend = sum((_dec(row.get("spend")) or Decimal("0") for row in linked), Decimal("0"))
    revenue = sum((_dec(row.get("revenue")) or Decimal("0") for row in linked), Decimal("0"))
    period_starts = [str(row["period_start"]) for row in linked if row.get("period_start")]
    period_ends = [str(row["period_end"]) for row in linked if row.get("period_end")]

    ctr = _ratio_str(clicks, impressions)
    conversion_rate = _ratio_str(conversions, clicks)
    roi = _ratio_str(revenue, spend)
    cpc = _ratio_str(spend, clicks)
    cpa = _ratio_str(spend, conversions)

    decision, decision_reason = _experiment_decision(
        status=str(experiment.get("status") or "draft"),
        record_count=len(linked),
        ctr=ctr,
        roi=roi,
        spend=spend,
    )
    return {
        "ad_experiment_id": int(experiment["id"]),
        "name": experiment.get("name"),
        "status": experiment.get("status"),
        "generated_asset_id": experiment.get("generated_asset_id"),
        "promotion_link_id": experiment.get("promotion_link_id"),
        "daily_budget": experiment.get("daily_budget"),
        "record_count": len(linked),
        "period_start": min(period_starts) if period_starts else None,
        "period_end": max(period_ends) if period_ends else None,
        "impressions": impressions,
        "clicks": clicks,
        "conversions": conversions,
        "spend": _money_str(spend),
        "revenue": _money_str(revenue),
        "ctr": ctr,
        "conversion_rate": conversion_rate,
        "roi": roi,
        "cpc": cpc,
        "cpa": cpa,
        "decision": decision,
        "decision_reason": decision_reason,
    }


def _experiment_decision(
    *,
    status: str,
    record_count: int,
    ctr: str | None,
    roi: str | None,
    spend: Decimal,
) -> tuple[str, str]:
    """按固定阈值给出决策标签；只作为运营提示，不触发自动动作。"""
    if record_count == 0:
        return "needs_data", "暂无回填数据，先补充实验维度经营数据再判断。"

    roi_value = _dec(roi)
    ctr_value = _dec(ctr)
    if status in {"paused", "archived"}:
        return "observe", "实验已暂停或归档，适合保留为历史样本对照。"
    if roi_value is not None and roi_value >= Decimal("3") and (
        ctr_value is None or ctr_value >= Decimal("0.04")
    ):
        return "scale", "ROI 和点击表现达到小幅放量观察线，建议人工确认后复制或加预算。"
    if roi_value is not None and roi_value >= Decimal("2"):
        return "keep", "ROI 具备继续观察价值，建议维持预算并补充 1-2 个对照样本。"
    if spend > Decimal("0") and (roi_value is None or roi_value < Decimal("1")):
        return "pause", "已有花费但 ROI 偏低，建议暂停或回到素材、链接、人群侧优化。"
    return "observe", "样本仍偏少，继续观察点击与成交稳定性。"


@router.post(
    "/products/{product_id}/ad-experiments",
    status_code=status.HTTP_201_CREATED,
)
def create_ad_experiment(
    product_id: int,
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """创建一条投放实验。"""
    _require_product(product_id)
    name = str(payload.get("name") or "").strip()
    objective = str(payload.get("objective") or "").strip()
    if not name or not objective:
        reject("实验名称和投放目标不能为空。")
    now = const.ts()
    experiment = {
        "id": next_id(AD_EXPERIMENTS),
        "product_id": int(product_id),
        "generated_asset_id": _int_or_none(payload.get("generated_asset_id")),
        "promotion_link_id": _int_or_none(payload.get("promotion_link_id")),
        "name": name,
        "objective": objective,
        "audience": payload.get("audience"),
        "daily_budget": _money_str(payload.get("daily_budget")),
        "status": str(payload.get("status") or "draft"),
        "success_metric": payload.get("success_metric"),
        "hypothesis": payload.get("hypothesis"),
        "note": payload.get("note"),
        "created_at": now,
        "updated_at": now,
    }
    AD_EXPERIMENTS.append(experiment)
    return experiment


@router.post(
    "/products/{product_id}/ad-experiments/generate",
    status_code=status.HTTP_201_CREATED,
)
def generate_ad_experiment(product_id: int) -> dict[str, Any]:
    """生成一条 draft 投放实验草稿。"""
    _require_product(product_id)
    experiment = _build_ad_experiment(product_id)
    AD_EXPERIMENTS.append(experiment)
    return experiment


@router.get("/products/{product_id}/ad-experiments/dashboard")
def get_ad_experiment_dashboard(product_id: int) -> dict[str, Any]:
    """汇总商品的实验数据，返回可直接渲染的看板结构。"""
    _require_product(product_id)
    experiments = [row for row in AD_EXPERIMENTS if int(row["product_id"]) == int(product_id)]
    records = [row for row in PERFORMANCE_RECORDS if int(row["product_id"]) == int(product_id)]
    rows = [_experiment_summary(experiment, records) for experiment in experiments]
    rows.sort(
        key=lambda row: (
            row["record_count"] > 0,
            _dec(row["roi"]) if row["roi"] is not None else Decimal("-1"),
            _dec(row["revenue"]) or Decimal("0"),
        ),
        reverse=True,
    )

    measured_rows = [row for row in rows if row["record_count"] > 0]
    total_spend = sum((_dec(row["spend"]) or Decimal("0") for row in measured_rows), Decimal("0"))
    total_revenue = sum((_dec(row["revenue"]) or Decimal("0") for row in measured_rows), Decimal("0"))

    return {
        "product_id": int(product_id),
        "total_experiments": len(rows),
        "active_experiments": sum(1 for row in experiments if row.get("status") == "active"),
        "measured_experiments": len(measured_rows),
        "total_spend": _money_str(total_spend),
        "total_revenue": _money_str(total_revenue),
        "overall_roi": _ratio_str(total_revenue, total_spend),
        "best_experiment": measured_rows[0] if measured_rows else None,
        "rows": rows,
    }


@router.patch("/products/{product_id}/ad-experiments/{experiment_id}")
def update_ad_experiment(
    product_id: int,
    experiment_id: int,
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """更新实验状态或备注。"""
    _require_product(product_id)
    experiment = _require_row(AD_EXPERIMENTS, experiment_id, product_id, "投放实验")
    for field in ("status", "note"):
        if field in payload:
            experiment[field] = payload[field]
    experiment["updated_at"] = const.ts()
    return experiment


# ---------------------------------------------------------------------------
# 推广链接
# ---------------------------------------------------------------------------
@router.post(
    "/products/{product_id}/promotion-links",
    status_code=status.HTTP_201_CREATED,
)
def create_promotion_link(
    product_id: int,
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """创建一条推广链接，并自动补充追踪参数。"""
    _require_product(product_id)
    label = str(payload.get("label") or "").strip()
    url = str(payload.get("url") or "").strip()
    if not label or not url:
        reject("链接名称和落地页地址不能为空。")
    link = _build_promotion_link(
        product_id,
        label=label,
        scenario=payload.get("scenario"),
        link_type=str(payload.get("link_type") or "landing"),
        url=url,
        note=payload.get("note"),
        status_value=str(payload.get("status") or "active"),
    )
    if payload.get("click_count") is not None:
        link["click_count"] = max(0, _int_or_none(payload.get("click_count")) or 0)
    PROMOTION_LINKS.append(link)
    return link


@router.post(
    "/products/{product_id}/promotion-links/generate",
    status_code=status.HTTP_201_CREATED,
)
def generate_promotion_links(product_id: int) -> list[dict[str, Any]]:
    """为商品生成三条常用承接链接。"""
    _require_product(product_id)
    definitions = [
        ("商品承接页", "自然流量/直播口播", "landing", "用于商品卡、直播间口播和私域转发。"),
        ("短视频投放链接", "短视频投放", "tracking", "用于信息流短视频素材与按素材版本归因。"),
        ("主图测试链接", "主图 A/B 测试", "tracking", "用于主图方向测试，便于和素材评分、CTR、ROI 回看。"),
    ]
    # 逐个入列表，确保短码与自增 ID 在同一批次内不会被重复分配。
    links: list[dict[str, Any]] = []
    for label, scenario, link_type, note in definitions:
        link = _build_promotion_link(
            product_id,
            label=label,
            scenario=scenario,
            link_type=link_type,
            note=note,
        )
        PROMOTION_LINKS.append(link)
        links.append(link)
    return links


@router.get("/links/r/{short_code}", status_code=status.HTTP_307_TEMPORARY_REDIRECT)
def redirect_promotion_link(short_code: str) -> RedirectResponse:
    """短链跳转并累加点击次数；未知短码返回 404。"""
    for link in PROMOTION_LINKS:
        if link.get("short_code") == short_code and link.get("status") == "active":
            link["click_count"] = int(link.get("click_count") or 0) + 1
            link["updated_at"] = const.ts()
            # 短链只做跳转和计数，不触发投放、扣费或库存变化。
            return RedirectResponse(
                url=link.get("tracking_url") or link.get("url"),
                status_code=status.HTTP_307_TEMPORARY_REDIRECT,
            )
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="短链不存在或已停用。",
    )


# ---------------------------------------------------------------------------
# 经营数据
# ---------------------------------------------------------------------------
@router.post(
    "/products/{product_id}/performance-records",
    status_code=status.HTTP_201_CREATED,
)
def create_performance_record(
    product_id: int,
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """创建一条经营数据记录，并补算派生指标。"""
    _require_product(product_id)
    record = _build_performance_record(product_id, payload)
    PERFORMANCE_RECORDS.append(record)
    return record


@router.post(
    "/products/{product_id}/performance-records/bulk",
    status_code=status.HTTP_201_CREATED,
)
def create_performance_records_bulk(
    product_id: int,
    payload: dict[str, Any] = Body(...),
) -> list[dict[str, Any]]:
    """批量创建经营数据记录。"""
    _require_product(product_id)
    rows = payload.get("records")
    if not isinstance(rows, list) or not rows:
        reject("records 不能为空。")
    # 逐条入列表，避免同一批次里的 next_id 计算出重复 ID。
    records: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        record = _build_performance_record(product_id, row)
        PERFORMANCE_RECORDS.append(record)
        records.append(record)
    return records


# ---------------------------------------------------------------------------
# 复盘报告
# ---------------------------------------------------------------------------
@router.post(
    "/products/{product_id}/review-reports",
    status_code=status.HTTP_201_CREATED,
)
def create_review_report(
    product_id: int,
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """创建一条手工复盘报告。"""
    _require_product(product_id)
    summary = str(payload.get("summary") or "").strip()
    if not summary:
        reject("复盘总结不能为空。")
    now = const.ts()
    report = {
        "id": next_id(REVIEW_REPORTS),
        "product_id": int(product_id),
        "period_start": str(payload.get("period_start") or const.date_str(7)),
        "period_end": str(payload.get("period_end") or const.date_str(0)),
        "summary": summary,
        "insights": payload.get("insights") if isinstance(payload.get("insights"), list) else [],
        "next_actions": payload.get("next_actions") if isinstance(payload.get("next_actions"), list) else [],
        "created_at": now,
        "updated_at": now,
    }
    REVIEW_REPORTS.append(report)
    return report


@router.post(
    "/products/{product_id}/review-reports/generate",
    status_code=status.HTTP_201_CREATED,
)
def generate_review_report(product_id: int) -> dict[str, Any]:
    """基于最近经营记录生成一份复盘报告。"""
    _require_product(product_id)
    report = _build_review_report(product_id)
    REVIEW_REPORTS.append(report)
    return report


@router.patch("/products/{product_id}/review-reports/{review_report_id}")
def update_review_report(
    product_id: int,
    review_report_id: int,
    payload: dict[str, Any] = Body(...),
) -> dict[str, Any]:
    """更新复盘报告的可编辑字段。"""
    _require_product(product_id)
    report = _require_row(REVIEW_REPORTS, review_report_id, product_id, "复盘报告")
    for field in ("period_start", "period_end", "summary", "insights", "next_actions"):
        if field in payload:
            report[field] = payload[field]
    report["updated_at"] = const.ts()
    return report


# ---------------------------------------------------------------------------
# 素材同步与链接解析任务
# ---------------------------------------------------------------------------
@router.post("/products/{product_id}/assets/sync")
def sync_generated_assets(product_id: int) -> dict[str, int]:
    """把创意方案 content 中的生成结果同步到素材库，按 URL 去重。"""
    _require_product(product_id)
    created = 0
    for plan in CREATIVE_PLANS:
        if int(plan["product_id"]) != int(product_id):
            continue
        content = plan.get("content") or {}
        for key, kind in (("generated_images", "image"), ("generated_videos", "video")):
            items = content.get(key)
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict) or not isinstance(item.get("url"), str):
                    continue
                url = item["url"]
                if any(
                    int(asset["product_id"]) == int(product_id) and asset["url"] == url
                    for asset in GENERATED_ASSETS
                ):
                    continue
                now = const.ts()
                GENERATED_ASSETS.append(
                    {
                        "id": next_id(GENERATED_ASSETS),
                        "product_id": int(product_id),
                        "creative_plan_id": int(plan["id"]),
                        "generation_job_id": None,
                        "asset_type": kind,
                        "title": plan.get("title"),
                        "url": url,
                        "model": item.get("model"),
                        "size": item.get("size"),
                        "duration": _int_or_none(item.get("duration")),
                        "status": item.get("status") or "待评估",
                        "asset_version": _int_or_none(item.get("asset_version")) or 1,
                        "usage_contexts": item.get("usage_contexts") if isinstance(item.get("usage_contexts"), list) else [],
                        "rating": _int_or_none(item.get("rating")),
                        "tags": item.get("tags") if isinstance(item.get("tags"), list) else [],
                        "note": item.get("note"),
                        "asset_metadata": {
                            "provider": "demo",
                            "source": "assets_sync",
                            "creative_plan_type": plan.get("type"),
                        },
                        "created_at": now,
                        "updated_at": now,
                    }
                )
                created += 1
    return {"created": created}


@router.post("/products/{product_id}/link-parse-tasks/{task_id}/run")
def run_link_parse_task(product_id: int, task_id: int) -> dict[str, Any]:
    """同步执行一条公开链接解析任务；演示环境直接返回成功结果。"""
    _require_product(product_id)
    task = _require_row(PUBLIC_LINK_PARSE_TASKS, task_id, product_id, "公开链接解析任务")
    now = const.ts()
    task["status"] = "succeeded"
    task["max_attempts"] = int(task.get("max_attempts") or 3)
    task["attempts"] = min(int(task.get("attempts") or 0) + 1, task["max_attempts"])
    task["next_run_at"] = None
    task["started_at"] = now
    task["finished_at"] = now
    task["error"] = None
    task["result"] = {
        "competitor_id": 300 + int(task["id"]),
        "name": f"{PRODUCTS[product_id]['name']}竞品（演示解析）",
        "message": "已解析公开商品页并创建竞品档案。",
    }
    task["updated_at"] = now
    return task
