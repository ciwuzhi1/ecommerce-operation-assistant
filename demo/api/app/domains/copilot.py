"""演示域 · AI 运营指挥中心单条指令执行编排。

把一句自然语言指令组合成前端可逐帧播放的多智能体执行编排：
意图路由 → 协调 Agent → 专业 Agent → 质量复核 → 人工审批 → 结果。
不调用模型、不连接数据库，所有内容都由 agent.py / constants.py 的固定数据组合生成。

路由仅用于演示播放，因此 router 级别设置 include_in_schema=False，不进入 OpenAPI
的 88 条路由基线；预期路由清单与 verify_demo.py 无需改动。
"""

from __future__ import annotations

import copy
from typing import Annotated, Any, Final

from fastapi import APIRouter, Body, HTTPException, status

from app.common import reject
from app.constants import (
    IMG_COFFEE_ALT,
    IMG_COFFEE_MAIN,
    IMG_MASK_MAIN,
    IMG_OAT_ALT,
    IMG_OAT_MAIN,
    PRODUCT_COFFEE,
    PRODUCT_CUP,
    PRODUCT_EARBUDS,
    PRODUCT_MASK,
    PRODUCT_OAT,
    STORE_DOUYIN,
    VID_COFFEE_1,
    VID_OAT_1,
)
from app.domains.agent import (
    AGENTS,
    COORDINATOR,
    DRAFT_SPECS,
    PRODUCT_META,
    TOOLS,
    WORKFLOWS,
    _route_intent_scored,
    _text,
    _workflow_or_none,
)

router = APIRouter(tags=["demo-copilot"], include_in_schema=False)

# 与 verify_demo.py / expected_routes.txt 保持一致的演示基线，仅用于展示统计。
ROUTE_COUNT: Final[int] = 88
ASSET_COUNT: Final[int] = 13

# 店铺对外展示名：与前端指令示例保持一致，不复制店铺域的可变数据。
STORE_NAMES: dict[int, str] = {
    STORE_DOUYIN: "抖音旗舰店",
    2: "天猫旗舰店",
    3: "京东旗舰店",
}

AGENT_NAMES: dict[str, str] = {
    "market_intel": "市场情报 Agent",
    "product_strategy": "商品策略 Agent",
    "creative_strategy": "创意策略 Agent",
    "content_production": "素材生产 Agent",
    "growth_experiment": "增长实验 Agent",
    "operations_review": "经营复盘 Agent",
    "inventory_ops": "库存运营 Agent",
    "quality_compliance": "质量合规 Agent",
}

AGENT_ROLES: dict[str, str] = {
    "market_intel": "竞品变化、市场机会与卖点趋势",
    "product_strategy": "商品定位、价格带与卖点诊断",
    "creative_strategy": "主图、视频脚本与标题策略",
    "content_production": "候选素材生产与版本编排",
    "growth_experiment": "推广链接、投放建议与实验假设",
    "operations_review": "经营数据与周期复盘",
    "inventory_ops": "库存风险、补货与调拨建议",
    "quality_compliance": "事实、合规与结构质量审核",
    "coordinator": "意图识别与受控路由",
}

AGENT_TOOLS: dict[str, list[str]] = {agent["key"]: list(agent["tools"]) for agent in AGENTS}
AGENT_TOOLS["coordinator"] = list(COORDINATOR["tools"])


def _agent_name(agent_key: str) -> str:
    if agent_key == "coordinator":
        return "协调 Agent"
    return AGENT_NAMES.get(agent_key, agent_key)


def _agent_role(agent_key: str) -> str:
    return AGENT_ROLES.get(agent_key, "")


def _agent_payload(agent_key: str) -> dict[str, Any]:
    """运行参与 Agent 的展示投影；协调 Agent 单独描述，不占用 8 个专业角色统计。"""
    return {
        "key": agent_key,
        "name": _agent_name(agent_key),
        "role": _agent_role(agent_key),
        "tools": copy.deepcopy(AGENT_TOOLS.get(agent_key, [])),
        "status": "completed",
    }


# ---------------------------------------------------------------------------
# 素材与展示元数据
# ---------------------------------------------------------------------------

# 常量命名与实际画面并不完全一致，这里按真实内容重新映射，避免演示时商品对不上素材。
# 102：燕麦饼干包装特写；103：燕麦饼干抽屉囤货；20：办公室吃燕麦饼干；
# 95：燕麦饼干低糖包装海报；19：咖啡器具特写。
IMAGES_BY_PRODUCT: dict[int, list[str]] = {
    PRODUCT_OAT: [IMG_OAT_MAIN, IMG_COFFEE_ALT],
    PRODUCT_COFFEE: [IMG_COFFEE_MAIN],
    # 保温杯、面膜与耳机没有语义相符的已生成素材，保持空数组。
    PRODUCT_CUP: [],
    PRODUCT_MASK: [],
    PRODUCT_EARBUDS: [],
}

# 视频 2：厨房吃饼干；视频 106：下午三点办公室提神。
VIDEOS_BY_PRODUCT: dict[int, list[str]] = {
    PRODUCT_OAT: [VID_COFFEE_1],
    PRODUCT_COFFEE: [VID_OAT_1],
    PRODUCT_CUP: [],
    PRODUCT_MASK: [],
    PRODUCT_EARBUDS: [],
}

IMAGE_META: dict[str, tuple[str, str]] = {
    IMG_OAT_MAIN: ("包装特写 · 低糖燕麦饼干", "1024 × 1024"),
    IMG_OAT_ALT: ("抽屉囤货 · 低糖燕麦饼干", "1024 × 1024"),
    IMG_COFFEE_ALT: ("办公室加餐 · 低糖燕麦饼干", "1024 × 1024"),
    IMG_MASK_MAIN: ("低糖包装海报 · 低糖燕麦饼干", "1024 × 1024"),
    IMG_COFFEE_MAIN: ("咖啡器具 · 便携冷萃咖啡液", "1024 × 1024"),
}

VIDEO_META: dict[str, tuple[str, str]] = {
    VID_COFFEE_1: ("办公室加餐场景", "5s · 720p"),
    VID_OAT_1: ("下午三点提神场景", "5s · 720p"),
}

# 全店巡检最多展示 4 张跨商品素材，避免超过前端网格上限。
ALL_STORE_IMAGES: list[str] = [
    IMG_OAT_MAIN,
    IMG_OAT_ALT,
    IMG_COFFEE_ALT,
    IMG_COFFEE_MAIN,
]


# ---------------------------------------------------------------------------
# 预置指令
# ---------------------------------------------------------------------------

PRESETS: list[dict[str, Any]] = [
    {
        "id": "diagnosis-oat",
        "subtitle": "找出燕麦饼干转化下滑的原因",
        "intent": "帮我看一下低糖燕麦饼干最近转化下滑的原因，并给出优化方案",
        "product_id": PRODUCT_OAT,
        "product_name": "低糖燕麦饼干",
        "workflow_key": "product_diagnosis_flow",
        "icon": "scan",
        "accent": "cyan",
        "eta": "约 18 秒",
        "highlights": ["诊断结论", "3 条创意方案", "人工审批写入"],
    },
    {
        "id": "creative-coffee",
        "subtitle": "给冷萃咖啡做一套主图和短视频",
        "intent": "给便携冷萃咖啡液做一套主图和 5 秒短视频",
        "product_id": PRODUCT_COFFEE,
        "product_name": "便携冷萃咖啡液",
        "workflow_key": "creative_production_flow",
        "icon": "sparkles",
        "accent": "violet",
        "eta": "约 22 秒",
        "highlights": ["1 张主图候选", "1 条 5 秒视频", "可直接进投放"],
    },
    {
        "id": "inventory-cup",
        "subtitle": "看看保温杯有没有缺货风险",
        "intent": "检查一下轻量保温杯的库存，看看哪些 SKU 需要补货或调拨",
        "product_id": PRODUCT_CUP,
        "product_name": "轻量保温杯",
        "workflow_key": "inventory_risk_flow",
        "icon": "boxes",
        "accent": "amber",
        "eta": "约 15 秒",
        "highlights": ["缺货 SKU 清单", "补货与调拨建议", "不写入真实库存"],
    },
    {
        "id": "growth-mask",
        "subtitle": "给面膜设计一个 7 天投放实验",
        "intent": "给水润修护面膜设计一个 7 天投放实验，比较两套素材哪个效果更好",
        "product_id": PRODUCT_MASK,
        "product_name": "水润修护面膜",
        "workflow_key": "growth_experiment_flow",
        "icon": "rocket",
        "accent": "rose",
        "eta": "约 20 秒",
        "highlights": ["实验假设", "人群与预算建议", "审批后创建实验"],
    },
    {
        "id": "competitor-earbuds",
        "subtitle": "盯一下运动耳机的竞品变化",
        "intent": "帮我盯一下蓝牙运动耳机的主要竞品，看看最近价格和卖点有什么变化",
        "product_id": PRODUCT_EARBUDS,
        "product_name": "蓝牙运动耳机",
        "workflow_key": "competitor_intelligence_flow",
        "icon": "radar",
        "accent": "sky",
        "eta": "约 16 秒",
        "highlights": ["竞品价格变化", "卖点差异", "上新提醒"],
    },
    {
        "id": "fullstore-douyin",
        "subtitle": "把抖音旗舰店整体体检一遍",
        "intent": "对抖音旗舰店做一次全店运营巡检，找出最需要处理的三个问题",
        "product_id": None,
        "product_name": "抖音旗舰店",
        "workflow_key": "full_ops_review_flow",
        "icon": "layout",
        "accent": "emerald",
        "eta": "约 24 秒",
        "highlights": ["三个待处理问题", "跨商品诊断", "分派建议"],
    },
]


def _preset_or_none(preset_id: str | None) -> dict[str, Any] | None:
    if not preset_id:
        return None
    for preset in PRESETS:
        if preset["id"] == preset_id:
            return preset
    return None


# ---------------------------------------------------------------------------
# 工作流编排模板
# ---------------------------------------------------------------------------

WORKFLOW_SCRIPTS: dict[str, dict[str, Any]] = {
    "product_diagnosis_flow": {
        "confidence": 0.94,
        "intent_label": "商品诊断意图",
        "reason": "识别到「诊断 / 转化 / 下滑」等商品分析意图，路由到商品诊断与优化工作流。",
        "specialists": [
            {
                "agent_key": "market_intel",
                "tool": "competitor.read",
                "title": "采集竞品与类目上下文",
                "detail": "读取 3 个授权竞品的价格与卖点快照，建立 {product} 的对比基线。",
                "risk_level": "R0",
                "duration_ms": 1180,
                "chips": ["3 个竞品", "近 14 天快照"],
            },
            {
                "agent_key": "product_strategy",
                "tool": "diagnosis.draft",
                "title": "生成商品诊断草稿",
                "detail": "围绕 {product} 的人群、价格带与卖点生成诊断，定位转化下滑原因。",
                "risk_level": "R1",
                "duration_ms": 1520,
                "chips": ["转化归因", "3 条优化建议"],
            },
            {
                "agent_key": "creative_strategy",
                "tool": "creative.plan.draft",
                "title": "生成 3 条创意方案",
                "detail": "基于诊断结论输出 3 个创意方向：{plan_titles}。",
                "risk_level": "R1",
                "duration_ms": 1680,
                "chips": ["3 条方案", "主图 + 标题"],
            },
        ],
        "media": {
            "title": "生成主图与视频候选",
            "detail": "基于 3 条创意方案输出 {image_count} 张主图和 1 条 5 秒短视频。",
            "tool": "content.image.generate",
            "duration_ms": 2200,
            "chips": ["{image_count} 张主图", "1 条 5 秒视频"],
        },
        "score": 94,
        "approval_required": True,
        "approval_summary": "本次将把诊断结论与 3 条创意方案写入商品 {product_id} 的正式记录。",
        "approval_changes": [{"label": "将写入", "value": "商品诊断 1 条 + 创意方案 3 条"}],
        "usage": {"tokens": 14820, "latency_ms": 18200, "cost": "¥0.42"},
        "deliverables": [
            {"label": "商品诊断报告", "count": 1, "tone": "cyan"},
            {"label": "创意方案", "count": 3, "tone": "violet"},
            {"label": "质量复核", "count": 1, "tone": "emerald"},
        ],
        "metrics": [
            {"label": "预计 CTR 提升", "value": "+18.6%", "delta": "对比近 7 日均值", "tone": "emerald"},
            {"label": "待测主图方案", "value": "3 套", "delta": "进入 A/B 队列", "tone": "cyan"},
            {"label": "诊断置信度", "value": "94%", "delta": "基于固定演示数据", "tone": "violet"},
        ],
        "insights": [
            {
                "title": "主图点击率低于类目均值",
                "detail": "近 7 天 CTR 2.1%，类目均值 2.8%，需要强化第一眼卖点。",
                "badge": "诊断",
                "tone": "cyan",
                "icon": "trending",
            },
            {
                "title": "竞品把配料表放在第一屏",
                "detail": "头部竞品将配料表与单片热量前置，用户停留时长高出约 12%。",
                "badge": "竞品",
                "tone": "violet",
                "icon": "radar",
            },
            {
                "title": "价格带仍有上移空间",
                "detail": "当前 29.90 元位于 25-35 元带下沿，可尝试加量装验证价格弹性。",
                "badge": "价格带",
                "tone": "amber",
                "icon": "target",
            },
        ],
        "summary": "已生成 1 份诊断与 3 条可执行方案，等待你确认后写入正式业务对象。",
        "actions": ["先看主图方案 A 的点击率假设", "让素材 Agent 再出一版视频钩子", "批准后进入投放实验"],
    },
    "creative_production_flow": {
        "confidence": 0.96,
        "intent_label": "创意生产意图",
        "reason": "识别到「主图 / 短视频 / 素材」等创意生产意图，路由到创意与素材生产工作流。",
        "specialists": [
            {
                "agent_key": "creative_strategy",
                "tool": "creative.plan.draft",
                "title": "制定主图与视频脚本",
                "detail": "围绕 {product} 的核心卖点生成主图方向、5 秒视频脚本与标题。",
                "risk_level": "R1",
                "duration_ms": 1460,
                "chips": ["3 个创意方向", "5 秒脚本"],
            },
            {
                "agent_key": "content_production",
                "tool": "content.image.generate",
                "title": "生成主图候选",
                "detail": "调用图片工具生成 {image_count} 张主图候选，覆盖不同场景与证明点。",
                "risk_level": "R1",
                "duration_ms": 2260,
                "chips": ["{image_count} 张主图", "1024 × 1024"],
            },
            {
                "agent_key": "content_production",
                "tool": "content.video.generate",
                "title": "生成短视频候选",
                "detail": "按脚本生成 1 条 5 秒短视频，突出第一眼钩子与使用场景。",
                "risk_level": "R1",
                "duration_ms": 2380,
                "chips": ["1 条视频", "5s · 720p"],
            },
        ],
        "media": {
            "title": "校验素材规格并打包",
            "detail": "检查分辨率、时长与文件大小，输出可直接预览的素材包。",
            "tool": None,
            "duration_ms": 980,
            "chips": ["规格校验通过", "可预览素材包"],
        },
        "score": 92,
        "approval_required": False,
        "usage": {"tokens": 16240, "latency_ms": 21300, "cost": "¥0.48"},
        "deliverables": [
            {"label": "主图候选", "count": 1, "tone": "cyan"},
            {"label": "短视频候选", "count": 1, "tone": "violet"},
            {"label": "创意方案", "count": 3, "tone": "emerald"},
        ],
        "metrics": [
            {"label": "预计制作时长", "value": "-62%", "delta": "对比人工外包", "tone": "emerald"},
            {"label": "候选素材", "value": "3 张主图 + 1 条视频", "delta": "可直接预览", "tone": "cyan"},
            {"label": "预计 CTR 提升", "value": "+18.6%", "delta": "参考同类目均值", "tone": "emerald"},
            {"label": "合规检查", "value": "3 项通过", "delta": "全部完成", "tone": "violet"},
        ],
        "insights": [
            {
                "title": "主图先证明三秒速溶",
                "detail": "把计时器与冰块同框，比单纯产品特写更容易建立口感预期。",
                "badge": "主图",
                "tone": "cyan",
                "icon": "target",
            },
            {
                "title": "视频钩子用通勤场景",
                "detail": "前 2 秒给出地铁与随手杯画面，完播率预计比棚拍高 9%。",
                "badge": "视频",
                "tone": "violet",
                "icon": "sparkles",
            },
            {
                "title": "A/B 版本只改一个变量",
                "detail": "保持标题与价格一致，只对比场景特写与计时证明两种主图。",
                "badge": "实验",
                "tone": "emerald",
                "icon": "trending",
            },
        ],
        "summary": "已产出 3 张主图与 1 条 5 秒短视频候选，可直接预览并交给投放。",
        "actions": ["预览 3 张主图并选择 A/B 版本", "把短视频钩子换成通勤场景", "确认后同步到商品素材库"],
    },
    "inventory_risk_flow": {
        "confidence": 0.91,
        "intent_label": "库存巡检意图",
        "reason": "识别到「库存 / 缺货 / 补货」等库存风险意图，路由到库存风险巡检工作流。",
        "specialists": [
            {
                "agent_key": "inventory_ops",
                "tool": "inventory.read",
                "title": "读取 SKU 库存与预警线",
                "detail": "核对 {product} 的可用库存、锁定库存与近 7 天销量。",
                "risk_level": "R0",
                "duration_ms": 1240,
                "chips": ["可用库存", "7 天预警线"],
            },
            {
                "agent_key": "inventory_ops",
                "tool": "inventory.advice.draft",
                "title": "生成补货与调拨建议",
                "detail": "识别 1 个缺货风险 SKU，给出补货 120 件与调拨建议。",
                "risk_level": "R1",
                "duration_ms": 1580,
                "chips": ["缺货 SKU 1 个", "补货 120 件"],
            },
            {
                "agent_key": "operations_review",
                "tool": "performance.review.draft",
                "title": "评估库存对经营节奏的影响",
                "detail": "判断补货到仓前是否需要收紧投放，避免超卖与延迟发货。",
                "risk_level": "R1",
                "duration_ms": 1420,
                "chips": ["投放节奏", "超卖风险"],
            },
        ],
        "media": None,
        "score": 88,
        "approval_required": False,
        "usage": {"tokens": 11200, "latency_ms": 14600, "cost": "¥0.33"},
        "deliverables": [
            {"label": "缺货预警", "count": 1, "tone": "rose"},
            {"label": "补货建议", "count": 2, "tone": "cyan"},
            {"label": "调拨方案", "count": 1, "tone": "violet"},
        ],
        "metrics": [
            {"label": "缺货 SKU", "value": "1 个", "delta": "低于 7 天预警线", "tone": "rose"},
            {"label": "可售天数", "value": "4.2 天", "delta": "按近 7 日均销量", "tone": "amber"},
            {"label": "建议补货", "value": "120 件", "delta": "预计 3 天到仓", "tone": "cyan"},
        ],
        "insights": [
            {
                "title": "1 个 SKU 已低于预警线",
                "detail": "500ml 奶白色可售 4.2 天，低于 7 天安全库存，需要优先补货。",
                "badge": "缺货",
                "tone": "rose",
                "icon": "alert",
            },
            {
                "title": "2 个 SKU 存在积压",
                "detail": "礼盒装与限定色合计 680 件，周转天数超过 45 天。",
                "badge": "积压",
                "tone": "amber",
                "icon": "package",
            },
            {
                "title": "可先从其他店铺调拨",
                "detail": "天猫仓有 60 件可调拨，能覆盖补货到仓前的缺口。",
                "badge": "调拨",
                "tone": "cyan",
                "icon": "target",
            },
        ],
        "summary": "识别到 1 个缺货风险 SKU，已给出补货与调拨建议，本次不写入真实库存。",
        "actions": ["查看缺货 SKU 的补货建议", "核对积压 SKU 的调拨方案", "设置库存预警提醒"],
    },
    "growth_experiment_flow": {
        "confidence": 0.89,
        "intent_label": "投放实验意图",
        "reason": "识别到「投放 / 实验 / 推广」等增长实验意图，路由到投放实验闭环工作流。",
        "specialists": [
            {
                "agent_key": "growth_experiment",
                "tool": "promotion.link.draft",
                "title": "生成推广链接草稿",
                "detail": "为 {product} 生成带 UTM 的推广链接与落地页参数。",
                "risk_level": "R1",
                "duration_ms": 1320,
                "chips": ["UTM 参数", "落地页校验"],
            },
            {
                "agent_key": "growth_experiment",
                "tool": "ad.recommendation.draft",
                "title": "生成投放建议",
                "detail": "基于人群与素材给出 2 套投放组合，日预算控制在 300 元。",
                "risk_level": "R1",
                "duration_ms": 1660,
                "chips": ["2 套组合", "日预算 ¥300"],
            },
            {
                "agent_key": "operations_review",
                "tool": "performance.review.draft",
                "title": "设计 7 天实验假设",
                "detail": "拆分为 A/B 两组，明确转化率与 ROI 的观测口径。",
                "risk_level": "R1",
                "duration_ms": 1480,
                "chips": ["A/B 两组", "7 天周期"],
            },
        ],
        "media": None,
        "score": 91,
        "approval_required": True,
        "approval_summary": "本次将创建正式投放实验，并把推广链接写入商品 {product_id} 的投放配置。",
        "approval_changes": [{"label": "将创建", "value": "投放实验 1 个 + 推广链接 1 条"}],
        "usage": {"tokens": 13480, "latency_ms": 16800, "cost": "¥0.39"},
        "deliverables": [
            {"label": "推广链接草稿", "count": 1, "tone": "cyan"},
            {"label": "投放建议", "count": 2, "tone": "violet"},
            {"label": "实验假设", "count": 1, "tone": "rose"},
        ],
        "metrics": [
            {"label": "预计 ROI", "value": "2.4", "delta": "7 天实验目标", "tone": "emerald"},
            {"label": "日预算", "value": "¥300", "delta": "可随时调整", "tone": "amber"},
            {"label": "实验分组", "value": "2 组", "delta": "A/B 素材对比", "tone": "cyan"},
            {"label": "预计曝光", "value": "12000", "delta": "演示估算", "tone": "violet"},
        ],
        "insights": [
            {
                "title": "敏感肌人群先小预算测试",
                "detail": "近 7 天该人群转化率 3.8%，高于全店均值，适合作为种子人群。",
                "badge": "人群",
                "tone": "cyan",
                "icon": "target",
            },
            {
                "title": "成分证明素材更适合拉新",
                "detail": "成分表与肤感对比素材的点击率高于纯场景图 14%。",
                "badge": "素材",
                "tone": "violet",
                "icon": "sparkles",
            },
            {
                "title": "预算分两阶段释放",
                "detail": "前 3 天各 100 元验证素材，后 4 天把预算加到表现更好的组合。",
                "badge": "预算",
                "tone": "amber",
                "icon": "trending",
            },
        ],
        "summary": "已形成 1 条推广链接、2 条投放建议与 A/B 实验假设，等待审批后创建实验。",
        "actions": ["检查推广链接的落地页", "把预算拆到两套素材", "批准后创建 7 天实验"],
    },
    "competitor_intelligence_flow": {
        "confidence": 0.93,
        "intent_label": "竞品监控意图",
        "reason": "识别到「竞品 / 对手 / 监控」等竞品情报意图，路由到竞品持续监控工作流。",
        "specialists": [
            {
                "agent_key": "market_intel",
                "tool": "competitor.monitor.run",
                "title": "采集竞品快照",
                "detail": "抓取 3 个授权竞品的价格、主图、卖点与上新记录。",
                "risk_level": "R1",
                "duration_ms": 1840,
                "chips": ["3 个竞品", "授权快照"],
            },
            {
                "agent_key": "market_intel",
                "tool": "competitor.read",
                "title": "对比竞品差异",
                "detail": "对比 {product} 与竞品的价格带、第一屏卖点与促销方式。",
                "risk_level": "R0",
                "duration_ms": 1160,
                "chips": ["价格带", "第一屏卖点"],
            },
            {
                "agent_key": "operations_review",
                "tool": "performance.review.draft",
                "title": "生成监控结论",
                "detail": "按变化幅度排序，输出需要跟进的价格、卖点与上新动作。",
                "risk_level": "R1",
                "duration_ms": 1380,
                "chips": ["按影响排序", "3 条跟进动作"],
            },
        ],
        "media": None,
        "score": 87,
        "approval_required": False,
        "usage": {"tokens": 9860, "latency_ms": 12800, "cost": "¥0.28"},
        "deliverables": [
            {"label": "竞品快照", "count": 3, "tone": "cyan"},
            {"label": "卖点差异", "count": 3, "tone": "violet"},
            {"label": "上新提醒", "count": 1, "tone": "amber"},
        ],
        "metrics": [
            {"label": "竞品数量", "value": "3 个", "delta": "授权监控范围", "tone": "cyan"},
            {"label": "价格变化", "value": "2 个下调", "delta": "近 14 天", "tone": "amber"},
            {"label": "竞品上新", "value": "1 个", "delta": "近 7 天", "tone": "rose"},
        ],
        "insights": [
            {
                "title": "两个竞品下调价格",
                "detail": "同类降噪耳机从 219 元降到 199 元，正压住当前价格带。",
                "badge": "价格",
                "tone": "rose",
                "icon": "trending",
            },
            {
                "title": "竞品主图强调运动稳固",
                "detail": "耳挂结构与跑步场景成为第一屏共识，当前主图缺少佩戴演示。",
                "badge": "卖点",
                "tone": "violet",
                "icon": "target",
            },
            {
                "title": "一个竞品本周上新",
                "detail": "新增薄荷绿配色并绑定晨跑话题，建议加入持续监控。",
                "badge": "上新",
                "tone": "cyan",
                "icon": "radar",
            },
        ],
        "summary": "已汇总 3 个授权竞品的价格、卖点与上新变化，生成监控结论。",
        "actions": ["查看竞品价格变化明细", "对比主图与卖点差异", "把上新竞品加入持续监控"],
    },
    "full_ops_review_flow": {
        "confidence": 0.87,
        "intent_label": "全店巡检意图",
        "reason": "识别到「全店 / 巡检 / 组合」等全店经营意图，路由到全店运营巡检工作流。",
        "specialists": [
            {
                "agent_key": "market_intel",
                "tool": "competitor.read",
                "title": "扫描市场与竞品变化",
                "detail": "扫描 {store} 所在类目的竞品价格与卖点上新，标记外部压力。",
                "risk_level": "R0",
                "duration_ms": 1260,
                "chips": ["跨类目扫描", "竞品变化"],
            },
            {
                "agent_key": "product_strategy",
                "tool": "diagnosis.draft",
                "title": "诊断全店商品表现",
                "detail": "对 5 个商品做点击、转化与价格带诊断，找出最弱环节。",
                "risk_level": "R1",
                "duration_ms": 1880,
                "chips": ["5 个商品", "转化诊断"],
            },
            {
                "agent_key": "inventory_ops",
                "tool": "inventory.read",
                "title": "检查全店库存风险",
                "detail": "核对 SKU 可售天数，标记缺货与积压风险。",
                "risk_level": "R0",
                "duration_ms": 1440,
                "chips": ["缺货风险", "积压风险"],
            },
        ],
        "media": {
            "title": "汇总跨商品素材证据",
            "detail": "从商品素材池中挑选 {image_count} 张跨商品主图与 1 条混剪视频作为巡检证据。",
            "tool": "content.image.generate",
            "duration_ms": 1960,
            "chips": ["{image_count} 张跨商品主图", "1 条混剪视频"],
        },
        "score": 90,
        "approval_required": True,
        "approval_summary": "本次将把全店巡检结论与 3 条分派建议写入{store}的运营记录。",
        "approval_changes": [{"label": "将写入", "value": "全店巡检结论 1 份 + 分派建议 3 条"}],
        "usage": {"tokens": 18420, "latency_ms": 23400, "cost": "¥0.54"},
        "deliverables": [
            {"label": "待处理问题", "count": 3, "tone": "rose"},
            {"label": "跨商品诊断", "count": 3, "tone": "cyan"},
            {"label": "库存建议", "count": 2, "tone": "amber"},
            {"label": "质量复核", "count": 1, "tone": "emerald"},
        ],
        "metrics": [
            {"label": "待处理问题", "value": "3 个", "delta": "按影响排序", "tone": "rose"},
            {"label": "涉及商品", "value": "5 个", "delta": "跨店铺组合", "tone": "cyan"},
            {"label": "预计挽回 GMV", "value": "+¥4,200", "delta": "7 天估算", "tone": "emerald"},
        ],
        "insights": [
            {
                "title": "保温杯 1 个 SKU 即将缺货",
                "detail": "可售天数 4.2 天，低于 7 天预警线，建议优先补货或调拨。",
                "badge": "问题一",
                "tone": "rose",
                "icon": "alert",
            },
            {
                "title": "燕麦饼干主图点击率最低",
                "detail": "近 7 天 CTR 2.1%，低于全店均值 2.7%，需要重做第一屏卖点。",
                "badge": "问题二",
                "tone": "cyan",
                "icon": "trending",
            },
            {
                "title": "面膜投放素材差异度不足",
                "detail": "两套素材场景重叠度高，实验前应补充成分证明版本。",
                "badge": "问题三",
                "tone": "violet",
                "icon": "sparkles",
            },
        ],
        "summary": "全店巡检完成，按影响排序给出 3 个最需要处理的问题与分派建议。",
        "actions": ["先处理库存预警的 SKU", "再优化点击率最低的主图", "生成三条分派任务给负责人"],
    },
    "operations_review_flow": {
        "confidence": 0.85,
        "intent_label": "经营复盘意图",
        "reason": "识别到「复盘 / 经营分析」等周期复盘意图，路由到周期经营复盘工作流。",
        "specialists": [
            {
                "agent_key": "operations_review",
                "tool": "store.read",
                "title": "汇总周期经营数据",
                "detail": "读取店铺与商品的近 7 天曝光、点击、转化与 GMV。",
                "risk_level": "R0",
                "duration_ms": 1220,
                "chips": ["近 7 天", "全量商品"],
            },
            {
                "agent_key": "operations_review",
                "tool": "performance.review.draft",
                "title": "生成经营复盘草稿",
                "detail": "定位波动最大的指标，输出 3 条可执行行动建议。",
                "risk_level": "R1",
                "duration_ms": 1560,
                "chips": ["异常指标", "3 条建议"],
            },
        ],
        "media": None,
        "score": 86,
        "approval_required": False,
        "usage": {"tokens": 8420, "latency_ms": 11600, "cost": "¥0.24"},
        "deliverables": [
            {"label": "经营复盘", "count": 1, "tone": "cyan"},
            {"label": "行动建议", "count": 3, "tone": "violet"},
        ],
        "metrics": [
            {"label": "复盘周期", "value": "7 天", "delta": "近一周", "tone": "cyan"},
            {"label": "行动建议", "value": "3 条", "delta": "可编辑草稿", "tone": "violet"},
            {"label": "预计提升", "value": "+12.4%", "delta": "转化率", "tone": "emerald"},
        ],
        "insights": [
            {
                "title": "转化下滑集中在周末",
                "detail": "周末转化率比工作日低 0.6 个百分点，与客服响应变慢相关。",
                "badge": "经营",
                "tone": "rose",
                "icon": "trending",
            },
            {
                "title": "短视频素材贡献主要增量",
                "detail": "短视频带来的成交占比提升到 38%，建议保持更新频率。",
                "badge": "素材",
                "tone": "cyan",
                "icon": "sparkles",
            },
            {
                "title": "实验回收周期偏长",
                "detail": "当前实验平均 9 天才有结论，可缩短到 7 天并固定观测口径。",
                "badge": "实验",
                "tone": "amber",
                "icon": "target",
            },
        ],
        "summary": "已完成近 7 天经营复盘，输出 3 条可执行行动建议。",
        "actions": ["查看复盘中的异常指标", "把行动建议转成任务", "下周同一时间再复盘一次"],
    },
}


# ---------------------------------------------------------------------------
# 构造辅助
# ---------------------------------------------------------------------------

_run_counter = 9000


def _next_run_id() -> int:
    """指令播放 ID 从 9001 开始自增；进程重启后恢复。"""
    global _run_counter
    _run_counter += 1
    return _run_counter


def _render(template: str, context: dict[str, Any]) -> str:
    return template.format(**context)


def _chips(items: list[str] | tuple[str, ...], context: dict[str, Any]) -> list[str]:
    return [_render(item, context) for item in items]


def _step(
    step_id: int,
    step_type: str,
    agent_key: str,
    title: str,
    detail: str,
    *,
    tool: str | None,
    risk_level: str,
    duration_ms: int,
    status_value: str = "completed",
    chips: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "id": step_id,
        "type": step_type,
        "agent_key": agent_key,
        "agent_name": _agent_name(agent_key),
        "title": title,
        "detail": detail,
        "tool": tool,
        "risk_level": risk_level,
        "duration_ms": duration_ms,
        "status": status_value,
        "chips": chips or [],
    }


def _product_payload(product_id: int | None) -> dict[str, Any] | None:
    """商品展示投影；全店巡检没有单一商品，返回 null。"""
    if product_id is None:
        return None
    meta = PRODUCT_META[int(product_id)]
    images = IMAGES_BY_PRODUCT.get(int(product_id), [])
    return {
        "id": int(product_id),
        "name": meta["name"],
        "price": meta["price"],
        "category": meta["category"],
        "store_name": STORE_NAMES.get(meta.get("store_id"), ""),
        "image": images[0] if images else "",
    }


def _context_for(
    workflow_key: str, product_id: int | None, store_name: str
) -> dict[str, Any]:
    product_name = PRODUCT_META[product_id]["name"] if product_id is not None else store_name
    spec = DRAFT_SPECS.get(product_id if product_id is not None else PRODUCT_OAT, {})
    plan_titles = "、".join(spec.get("plan_titles", []))
    image_count = (
        len(ALL_STORE_IMAGES)
        if product_id is None
        else len(IMAGES_BY_PRODUCT.get(product_id, []))
    )
    return {
        "product": product_name,
        "product_id": product_id if product_id is not None else "",
        "store": store_name,
        "plan_titles": plan_titles or "场景、成分与搭配",
        "image_count": image_count,
        "score": WORKFLOW_SCRIPTS[workflow_key]["score"],
    }


def _route_confidence(score: int) -> float:
    """把加权得分映射为 0.62~0.98 的置信度，便于前端展示路由把握。"""
    if score <= 0:
        return 0.62
    return min(0.98, round(0.72 + score * 0.02, 2))


def _route_reason(workflow: dict[str, Any], hits: list[str]) -> str:
    if hits:
        signals = "、".join(hits[:3])
        return f"识别到『{signals}』等信号，匹配{workflow['title']}工作流。"
    return f"未识别到明确业务信号，按兜底策略匹配{workflow['title']}工作流。"


def _route_payload(
    workflow: dict[str, Any],
    preset: dict[str, Any] | None,
    score: int,
    hits: list[str],
) -> dict[str, Any]:
    script = WORKFLOW_SCRIPTS[workflow["key"]]
    if preset is not None:
        confidence = script["confidence"]
        reason = script["reason"]
    else:
        confidence = _route_confidence(score)
        reason = _route_reason(workflow, hits)
    return {
        "workflow_key": workflow["key"],
        "workflow_title": workflow["title"],
        "workflow_version": workflow["version"],
        "confidence": confidence,
        "reason": reason,
        "risk_level": workflow["default_risk_level"],
    }


def _build_agents(workflow: dict[str, Any]) -> list[dict[str, Any]]:
    rows = [_agent_payload("coordinator")]
    seen: set[str] = {"coordinator"}
    for agent_key in workflow["agents"]:
        if agent_key in seen:
            continue
        seen.add(agent_key)
        rows.append(_agent_payload(agent_key))
    return rows


def _build_steps(
    workflow: dict[str, Any], route: dict[str, Any], context: dict[str, Any]
) -> list[dict[str, Any]]:
    script = WORKFLOW_SCRIPTS[workflow["key"]]
    confidence_percent = round(float(script["confidence"]) * 100)
    steps = [
        _step(
            1,
            "route",
            "coordinator",
            "意图识别与路由",
            f"识别到{script['intent_label']}，选择已注册工作流 {workflow['key']} v{workflow['version']}。",
            tool=None,
            risk_level="R0",
            duration_ms=820,
            chips=[f"置信度 {confidence_percent}%", f"{len(WORKFLOWS)} 条工作流中匹配 1 条"],
        )
    ]

    for item in script["specialists"]:
        steps.append(
            _step(
                len(steps) + 1,
                "agent",
                item["agent_key"],
                item["title"],
                _render(item["detail"], context),
                tool=item["tool"],
                risk_level=item["risk_level"],
                duration_ms=item["duration_ms"],
                chips=_chips(item["chips"], context),
            )
        )

    media = script.get("media")
    if media:
        steps.append(
            _step(
                len(steps) + 1,
                "media",
                "content_production",
                media["title"],
                _render(media["detail"], context),
                tool=media["tool"],
                risk_level="R1",
                duration_ms=media["duration_ms"],
                chips=_chips(media["chips"], context),
            )
        )

    steps.append(
        _step(
            len(steps) + 1,
            "quality",
            "quality_compliance",
            "质量复核",
            f"事实依据、合规表述与结构完整性检查通过，评分 {script['score']}。",
            tool=None,
            risk_level="R0",
            duration_ms=1280,
            chips=[f"评分 {script['score']}", "3 项检查通过"],
        )
    )

    if script["approval_required"]:
        risk_level = str(route["risk_level"])
        steps.append(
            _step(
                len(steps) + 1,
                "approval",
                "coordinator",
                "等待人工审批",
                f"结果满足 {risk_level} 风险策略，已放入审批收件箱，等待人工确认后写入。",
                tool=None,
                risk_level=risk_level,
                duration_ms=900,
                status_value="pending",
                chips=["有效期 24 小时", "需要人工确认"],
            )
        )
    else:
        steps.append(
            _step(
                len(steps) + 1,
                "complete",
                "coordinator",
                "执行完成",
                "本次执行不涉及正式业务对象写入，结果已归档到演示运行记录。",
                tool=None,
                risk_level="R0",
                duration_ms=700,
                chips=["无需人工审批", "结果已归档"],
            )
        )
    return steps


def _build_approval(
    workflow: dict[str, Any], route: dict[str, Any], context: dict[str, Any]
) -> dict[str, Any]:
    script = WORKFLOW_SCRIPTS[workflow["key"]]
    if not script["approval_required"]:
        return {
            "required": False,
            "risk_level": route["risk_level"],
            "title": "本次执行无需人工审批",
            "summary": "本次仅生成只读草稿与建议，不写入正式业务对象。",
            "expires_in": "无需审批",
            "changes": [],
        }
    return {
        "required": True,
        "risk_level": route["risk_level"],
        "title": "写入正式业务对象前需要人工确认",
        "summary": _render(script["approval_summary"], context),
        "expires_in": "24 小时",
        "changes": copy.deepcopy(script["approval_changes"]),
    }


def _build_artifacts(workflow_key: str, product_id: int | None) -> dict[str, Any]:
    if workflow_key == "full_ops_review_flow":
        image_urls = list(ALL_STORE_IMAGES)
        video_urls = [VID_OAT_1]
    else:
        image_urls = list(IMAGES_BY_PRODUCT.get(product_id or 0, []))
        video_urls = list(VIDEOS_BY_PRODUCT.get(product_id or 0, []))
    images = [
        {
            "url": url,
            "title": IMAGE_META.get(url, ("候选主图", "1024 × 1024"))[0],
            "meta": IMAGE_META.get(url, ("候选主图", "1024 × 1024"))[1],
        }
        for url in image_urls
    ]
    videos = [
        {
            "url": url,
            "title": VIDEO_META.get(url, ("候选短视频", "5s · 720p"))[0],
            "meta": VIDEO_META.get(url, ("候选短视频", "5s · 720p"))[1],
        }
        for url in video_urls
    ]
    deliverables = copy.deepcopy(WORKFLOW_SCRIPTS[workflow_key]["deliverables"])
    return {"images": images, "videos": videos, "deliverables": deliverables}


def _infer_product_id(message: str) -> int | None:
    """从指令中匹配商品名；匹配不到时由调用方兜底商品 1。"""
    for product_id, meta in PRODUCT_META.items():
        if meta["name"] in message:
            return product_id
    aliases = {
        PRODUCT_OAT: ("燕麦", "饼干"),
        PRODUCT_COFFEE: ("咖啡",),
        PRODUCT_CUP: ("保温杯",),
        PRODUCT_MASK: ("面膜",),
        PRODUCT_EARBUDS: ("耳机",),
    }
    for product_id, words in aliases.items():
        if any(word in message for word in words):
            return product_id
    return None


def _coerce_product_id(value: Any) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        reject("product_id 必须是整数")


def _coerce_store_id(value: Any) -> int:
    """全店巡检的店铺上下文，默认抖音旗舰店（store_id=1）。"""
    if value is None or str(value).strip() == "":
        return STORE_DOUYIN
    try:
        store_id = int(value)
    except (TypeError, ValueError):
        reject("store_id 必须是整数")
    if store_id not in STORE_NAMES:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"店铺不存在：{store_id}",
        )
    return store_id


def _require_product(product_id: int) -> None:
    if product_id not in PRODUCT_META:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"商品不存在：{product_id}",
        )


def _resolve_workflow_and_product(
    message: str,
    preset: dict[str, Any] | None,
    requested_product_id: int | None,
    requested_store_id: int,
) -> tuple[dict[str, Any], int | None, str, int, list[str]]:
    """确定工作流、商品、店铺展示名与路由依据；预置优先，product_id 可覆盖商品。"""
    route_score = 0
    route_hits: list[str] = []
    if preset is not None:
        workflow = _workflow_or_none(preset["workflow_key"])
        if workflow is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"工作流未注册：{preset['workflow_key']}",
            )
        product_id = (
            requested_product_id
            if requested_product_id is not None
            else preset.get("product_id")
        )
    else:
        workflow, route_score, route_hits = _route_intent_scored(message)
        product_id = requested_product_id or _infer_product_id(message)

    if workflow["key"] == "full_ops_review_flow":
        # 全店巡检是店铺级指令，不使用单一商品上下文。
        store_name = STORE_NAMES.get(requested_store_id, STORE_NAMES[STORE_DOUYIN])
        return workflow, None, store_name, route_score, route_hits

    if product_id is None:
        product_id = PRODUCT_OAT
    _require_product(product_id)
    meta = PRODUCT_META[product_id]
    store_name = STORE_NAMES.get(meta.get("store_id"), "")
    return workflow, product_id, store_name, route_score, route_hits


# ---------------------------------------------------------------------------
# 接口
# ---------------------------------------------------------------------------


@router.get("/demo/copilot/presets")
def get_copilot_presets() -> dict[str, Any]:
    """返回指挥中心可播放的工作流、Agent 与 6 条预置指令。"""
    workflows: list[dict[str, Any]] = []
    for workflow in WORKFLOWS:
        workflows.append(
            {
                "key": workflow["key"],
                "title": workflow["title"],
                "description": workflow["description"],
                "agents": list(workflow["agents"]),
                "risk_level": workflow["default_risk_level"],
            }
        )

    agents = [
        {
            "key": agent["key"],
            "name": AGENT_NAMES.get(agent["key"], agent["key"]),
            "role": AGENT_ROLES.get(agent["key"], agent["description"]),
            "tools": list(agent["tools"]),
        }
        for agent in AGENTS
    ]

    presets: list[dict[str, Any]] = []
    for preset in PRESETS:
        workflow = _workflow_or_none(preset["workflow_key"])
        if workflow is None:
            continue
        presets.append(
            {
                "id": preset["id"],
                "title": workflow["title"],
                "subtitle": preset["subtitle"],
                "intent": preset["intent"],
                "product_id": preset["product_id"],
                "product_name": preset["product_name"],
                "workflow_key": workflow["key"],
                "workflow_title": workflow["title"],
                "risk_level": workflow["default_risk_level"],
                "icon": preset["icon"],
                "accent": preset["accent"],
                "eta": preset["eta"],
                "highlights": list(preset["highlights"]),
            }
        )

    return {
        "mode": "demo",
        "stats": {
            "workflows": len(WORKFLOWS),
            "agents": len(AGENTS),
            "tools": len(TOOLS),
            "routes": ROUTE_COUNT,
            "assets": ASSET_COUNT,
        },
        "workflows": workflows,
        "agents": agents,
        "presets": presets,
    }


@router.post("/demo/copilot/run")
def run_copilot(
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """把一句运营指令组合成可逐帧播放的多智能体执行编排。"""
    data = payload or {}
    message = _text(data.get("message"))
    if message is None:
        reject("请先描述你的运营目标")

    preset_id = _text(data.get("preset_id"))
    preset = _preset_or_none(preset_id)
    if preset_id is not None and preset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"预置指令不存在：{preset_id}",
        )

    requested_product_id = _coerce_product_id(data.get("product_id"))
    if requested_product_id is not None:
        _require_product(requested_product_id)
    requested_store_id = _coerce_store_id(data.get("store_id"))

    workflow, product_id, store_name, route_score, route_hits = (
        _resolve_workflow_and_product(
            message, preset, requested_product_id, requested_store_id
        )
    )
    script = WORKFLOW_SCRIPTS[workflow["key"]]
    context = _context_for(workflow["key"], product_id, store_name)
    route = _route_payload(workflow, preset, route_score, route_hits)
    artifacts = _build_artifacts(workflow["key"], product_id)
    metrics = copy.deepcopy(script["metrics"])
    summary = script["summary"]
    actions = list(script["actions"])

    # 创意素材数量随商品真实可用素材变化，避免出现“文案写 3 张、页面只展示 1 张”。
    if workflow["key"] == "creative_production_flow":
        image_count = len(artifacts["images"])
        video_count = len(artifacts["videos"])
        summary = (
            f"已产出 {image_count} 张主图与 {video_count} 条 5 秒短视频候选，"
            "可直接预览并交给投放。"
        )
        for metric in metrics:
            if metric["label"] == "候选素材":
                metric["value"] = f"{image_count} 张主图 + {video_count} 条视频"
        for item in artifacts["deliverables"]:
            if item["label"] == "主图候选":
                item["count"] = image_count
            elif item["label"] == "短视频候选":
                item["count"] = video_count
        actions = [
            (
                f"预览 {image_count} 张主图并选择 A/B 版本"
                if image_count > 1
                else "预览主图候选并确认 A/B 版本"
            ),
            "把短视频钩子换成更贴近商品的场景",
            "确认后同步到商品素材库",
        ]

    return {
        "mode": "demo",
        "run_id": _next_run_id(),
        "message": message,
        "intent": message,
        "product": _product_payload(product_id),
        "route": route,
        "agents": _build_agents(workflow),
        "steps": _build_steps(workflow, route, context),
        "approval": _build_approval(workflow, route, context),
        "artifacts": artifacts,
        "metrics": metrics,
        "insights": copy.deepcopy(script["insights"]),
        "quality": {
            "score": script["score"],
            "checks": [
                {"label": "事实依据", "passed": True},
                {"label": "合规表述", "passed": True},
                {"label": "结构完整", "passed": True},
            ],
        },
        "usage": copy.deepcopy(script["usage"]),
        "summary": summary,
        "actions": actions,
    }
