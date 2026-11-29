"""演示域 · Workspace / Agent 目录 / 任务 / 审批 / 记忆 / 运行 / 会话。

演示后端不连接数据库：下面的列表就是进程内的“数据库”，写接口只修改当前进程的数据，
重启后恢复初始快照。响应结构严格对齐 web/src/types.ts 中的 WorkspaceAccess、
AgentCatalog、AgentTask、AgentApproval、AgentMemory、AgentRun 等类型；时间统一由
constants.ts() 生成，保证演示数据稳定可复现。

审批记录里同时写入完整的 draft_output 与 quality_report，前端审批收件箱因此可以
直接展示“将要写入什么”，不依赖运行详情二次拼装。
"""

from __future__ import annotations

import copy
import json
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Body, Query, Request, status

from app.common import (
    CodedHTTPException,
    find,
    find_or_none,
    next_id,
    not_found,
    reject,
)
from app.constants import (
    PRODUCT_COFFEE,
    PRODUCT_CUP,
    PRODUCT_EARBUDS,
    PRODUCT_MASK,
    PRODUCT_OAT,
    STORE_DOUYIN,
    STORE_TMALL,
    USER_OWNER,
    WORKSPACE_LAB,
    WORKSPACE_MAIN,
    ts,
)

router = APIRouter(tags=["demo-agent"])

RISK_LEVELS = {"R0", "R1", "R2", "R3"}
TASK_TERMINAL_STATUSES = {"completed", "failed", "cancelled"}
RUN_ACTIVE_STATUSES = {"queued", "running", "awaiting_review", "resume_queued"}
APPROVAL_DECISIONS = {"approve", "edit_and_approve", "reject"}
MEMORY_SCOPE_TYPES = {"workspace", "store", "product", "user"}
MEMORY_SOURCE_TYPES = {"user_confirmed", "approved_task", "import"}


# ---------------------------------------------------------------------------
# Workspace 与成员关系
# ---------------------------------------------------------------------------

WORKSPACES: list[dict[str, Any]] = [
    {
        "id": WORKSPACE_MAIN,
        "slug": "demo-workspace",
        "name": "电商运营演示空间",
        "status": "active",
        "settings": {"demo": True, "timezone": "Asia/Shanghai"},
        "created_at": ts(days_ago=60),
        "updated_at": ts(days_ago=2),
    },
    {
        "id": WORKSPACE_LAB,
        "slug": "brand-growth-lab",
        "name": "品牌增长实验室",
        "status": "active",
        "settings": {
            "demo": True,
            "timezone": "Asia/Shanghai",
            "agent_platform_enabled": True,
        },
        "created_at": ts(days_ago=30),
        "updated_at": ts(days_ago=5),
    },
]

MEMBERSHIPS: list[dict[str, Any]] = [
    {
        "id": 1,
        "workspace_id": WORKSPACE_MAIN,
        "user_id": USER_OWNER,
        "role": "owner",
        "status": "active",
        "created_at": ts(days_ago=60),
        "updated_at": ts(days_ago=60),
    },
    {
        "id": 2,
        "workspace_id": WORKSPACE_LAB,
        "user_id": USER_OWNER,
        "role": "owner",
        "status": "active",
        "created_at": ts(days_ago=30),
        "updated_at": ts(days_ago=30),
    },
    {
        "id": 3,
        "workspace_id": WORKSPACE_MAIN,
        "user_id": 2,
        "role": "operator",
        "status": "active",
        "created_at": ts(days_ago=40),
        "updated_at": ts(days_ago=40),
    },
    {
        "id": 4,
        "workspace_id": WORKSPACE_MAIN,
        "user_id": 3,
        "role": "viewer",
        "status": "active",
        "created_at": ts(days_ago=20),
        "updated_at": ts(days_ago=20),
    },
]


# ---------------------------------------------------------------------------
# 商品基础信息（只读投影，用于运行上下文与 404 校验，不复制商品域数据）
# ---------------------------------------------------------------------------

PRODUCT_META: dict[int, dict[str, Any]] = {
    PRODUCT_OAT: {
        "name": "低糖燕麦饼干",
        "store_id": STORE_DOUYIN,
        "price": "29.90",
        "category": "食品/休闲零食",
        "target_audience": "控糖与轻食人群、办公室加餐的上班族",
        "selling_points": ["低糖", "饱腹", "独立包装"],
    },
    PRODUCT_COFFEE: {
        "name": "便携冷萃咖啡液",
        "store_id": STORE_DOUYIN,
        "price": "49.90",
        "category": "饮品/咖啡",
        "target_audience": "通勤、健身与需要快速提神的上班族",
        "selling_points": ["三秒速溶", "低负担", "适合冰饮"],
    },
    PRODUCT_CUP: {
        "name": "轻量保温杯",
        "store_id": STORE_TMALL,
        "price": "129.00",
        "category": "家居/杯具",
        "target_audience": "通勤白领、学生与轻户外人群",
        "selling_points": ["12小时保温", "316不锈钢", "轻至180g"],
    },
    PRODUCT_MASK: {
        "name": "水润修护面膜",
        "store_id": STORE_TMALL,
        "price": "89.00",
        "category": "美妆/面膜",
        "target_audience": "敏感肌、晒后修护与日常补水人群",
        "selling_points": ["敏感肌可用", "玻尿酸", "晒后修护"],
    },
    PRODUCT_EARBUDS: {
        "name": "蓝牙运动耳机",
        # 商品 5 在 catalog 中未绑定店铺，Agent 上下文保持一致，避免两处演示数据互相矛盾。
        "store_id": None,
        "price": "199.00",
        "category": "数码/耳机",
        "target_audience": "跑步、健身与通勤听歌人群",
        "selling_points": ["主动降噪", "30小时续航", "运动防汗"],
    },
}


# ---------------------------------------------------------------------------
# Agent 目录：1 个协调 Agent、8 个专业 Agent、7 个版本化工作流
# ---------------------------------------------------------------------------

COORDINATOR: dict[str, Any] = {
    "key": "coordinator",
    "version": "1.0.0",
    "description": "负责意图识别、受控工作流路由与结果汇总，只从已注册工作流中选择执行路径。",
    "tools": ["artifact.persist"],
}

AGENTS: list[dict[str, Any]] = [
    {
        "key": "market_intel",
        "version": "1.0.0",
        "description": "竞品变化、市场机会与卖点趋势。",
        "tools": ["product.read", "store.read", "competitor.read", "competitor.monitor.run"],
    },
    {
        "key": "product_strategy",
        "version": "1.0.0",
        "description": "商品定位、价格带、人群、卖点与优化动作。",
        "tools": ["product.read", "competitor.read", "diagnosis.draft"],
    },
    {
        "key": "creative_strategy",
        "version": "1.0.0",
        "description": "主图、视频脚本、标题与详情页策略。",
        "tools": ["product.read", "diagnosis.draft", "creative.plan.draft"],
    },
    {
        "key": "content_production",
        "version": "1.0.0",
        "description": "候选素材生产、版本与供应商任务编排。",
        "tools": ["product.read", "content.image.generate", "content.video.generate"],
    },
    {
        "key": "growth_experiment",
        "version": "1.0.0",
        "description": "推广链接、投放建议与实验假设。",
        "tools": [
            "product.read",
            "promotion.link.draft",
            "ad.recommendation.draft",
            "ad.experiment.create",
        ],
    },
    {
        "key": "operations_review",
        "version": "1.0.0",
        "description": "经营数据、素材、实验与周期复盘。",
        "tools": ["product.read", "store.read", "performance.review.draft"],
    },
    {
        "key": "inventory_ops",
        "version": "1.0.0",
        "description": "库存风险、补货、调拨与盘点建议。",
        "tools": [
            "product.read",
            "store.read",
            "inventory.read",
            "inventory.advice.draft",
            "inventory.adjust",
        ],
    },
    {
        "key": "quality_compliance",
        "version": "1.0.0",
        "description": "结构、事实依据、合规、风险与输出质量审核。",
        "tools": [],
    },
]

WORKFLOWS: list[dict[str, Any]] = [
    {
        "key": "product_diagnosis_flow",
        "version": "1.0.0",
        "title": "商品诊断与优化",
        "description": "结合商品与竞品上下文生成诊断和可测试的创意策略。",
        "agents": ["market_intel", "product_strategy", "creative_strategy", "quality_compliance"],
        "required_context_any": ["product_id"],
        "default_risk_level": "R2",
    },
    {
        "key": "creative_production_flow",
        "version": "1.0.0",
        "title": "创意与素材生产",
        "description": "从创意策略生成图片、视频和内容候选版本。",
        "agents": ["creative_strategy", "content_production", "quality_compliance"],
        "required_context_any": ["product_id"],
        "default_risk_level": "R1",
    },
    {
        "key": "inventory_risk_flow",
        "version": "1.0.0",
        "title": "库存风险巡检",
        "description": "识别缺货和积压风险并生成补货、调拨或盘点建议。",
        "agents": ["inventory_ops", "operations_review", "quality_compliance"],
        "required_context_any": ["product_id", "store_id"],
        "default_risk_level": "R1",
    },
    {
        "key": "growth_experiment_flow",
        "version": "1.0.0",
        "title": "投放实验闭环",
        "description": "形成推广链接、投放建议、实验假设和复盘证据链。",
        "agents": ["growth_experiment", "operations_review", "quality_compliance"],
        "required_context_any": ["product_id"],
        "default_risk_level": "R2",
    },
    {
        "key": "operations_review_flow",
        "version": "1.0.0",
        "title": "周期经营复盘",
        "description": "汇总周期经营数据并生成可编辑复盘和行动建议。",
        "agents": ["operations_review", "quality_compliance"],
        "required_context_any": ["product_id", "store_id"],
        "default_risk_level": "R1",
    },
    {
        "key": "competitor_intelligence_flow",
        "version": "1.0.0",
        "title": "竞品持续监控",
        "description": "采集授权竞品快照并形成结构化变化建议。",
        "agents": ["market_intel", "operations_review", "quality_compliance"],
        "required_context_any": ["product_id", "store_id"],
        "default_risk_level": "R1",
    },
    {
        "key": "full_ops_review_flow",
        "version": "1.0.0",
        "title": "全店运营巡检",
        "description": "跨商品发现市场、经营、素材和库存异常并分派建议任务。",
        "agents": [
            "market_intel",
            "product_strategy",
            "operations_review",
            "inventory_ops",
            "quality_compliance",
        ],
        "required_context_any": ["store_id"],
        "default_risk_level": "R2",
    },
]

# 工具目录与真实后端 ToolDefinitionRead 对齐：key / risk_level / description / executable。
# 演示环境不提供真实执行适配以外的能力，16 项工具均标记为可用（与 EXECUTABLE_TOOL_KEYS 一致）。
TOOLS: list[dict[str, Any]] = [
    {"key": "product.read", "risk_level": "R0", "description": "读取商品与经营上下文", "executable": True},
    {"key": "store.read", "risk_level": "R0", "description": "读取店铺组合与经营上下文", "executable": True},
    {"key": "competitor.read", "risk_level": "R0", "description": "读取竞品与监控快照", "executable": True},
    {"key": "competitor.monitor.run", "risk_level": "R1", "description": "生成竞品监控快照", "executable": True},
    {"key": "diagnosis.draft", "risk_level": "R1", "description": "生成商品诊断草稿", "executable": True},
    {"key": "creative.plan.draft", "risk_level": "R1", "description": "生成可编辑创意方案", "executable": True},
    {"key": "content.image.generate", "risk_level": "R1", "description": "调用图片供应商生成候选素材", "executable": True},
    {"key": "content.video.generate", "risk_level": "R1", "description": "调用视频供应商生成候选素材", "executable": True},
    {"key": "promotion.link.draft", "risk_level": "R1", "description": "生成推广链接配置草稿", "executable": True},
    {"key": "ad.recommendation.draft", "risk_level": "R1", "description": "生成投放建议草稿", "executable": True},
    {"key": "ad.experiment.create", "risk_level": "R2", "description": "创建正式投放实验", "executable": True},
    {"key": "performance.review.draft", "risk_level": "R1", "description": "生成周期经营复盘草稿", "executable": True},
    {"key": "inventory.read", "risk_level": "R0", "description": "读取 SKU 与库存状态", "executable": True},
    {"key": "inventory.advice.draft", "risk_level": "R1", "description": "生成库存建议草稿", "executable": True},
    {"key": "inventory.adjust", "risk_level": "R3", "description": "写入真实库存调整流水", "executable": True},
    {"key": "artifact.persist", "risk_level": "R2", "description": "采用草稿并写入正式业务对象", "executable": True},
]

CATALOG: dict[str, Any] = {
    "coordinator": COORDINATOR,
    "agents": AGENTS,
    "tools": TOOLS,
    "workflows": WORKFLOWS,
}


# ---------------------------------------------------------------------------
# 固定草稿素材：按商品生成诊断与三条创意方案
# ---------------------------------------------------------------------------

DRAFT_SPECS: dict[int, dict[str, Any]] = {
    PRODUCT_OAT: {
        "positioning": "轻负担、可随时加餐的低糖燕麦零食。",
        "price_band": "25-35 元",
        "audience_insights": [
            "办公室下午茶更看重独立包装与不脏手。",
            "控糖人群会主动查看配料表与单片热量。",
        ],
        "pain_points": ["担心饼干甜腻与升糖", "下午饥饿但不想吃重油零食"],
        "selling_point_analysis": [
            "低糖是需要被证明的核心承诺，需配合配料表露出。",
            "饱腹感来自膳食纤维，适合与咖啡或茶搭配。",
        ],
        "risks": ["低糖表述需与检测报告一致，避免绝对化。", "独立包装成本较高，促销空间有限。"],
        "recommendations": ["主图突出配料表与单片热量。", "详情页增加 7 天加餐打卡场景。"],
        "plan_titles": ["办公室下午茶场景", "配料表可信证明", "黑咖啡搭配推荐"],
        "angles": ["场景痛点", "成分可信", "搭配推荐"],
        "visual_focus": [
            "办公桌与独立小包装",
            "配料表与单片热量特写",
            "与黑咖啡的搭配俯拍",
        ],
        "headlines": ["下午三点，来片不甜的", "配料表很短，饱腹感很长", "黑咖啡配低糖饼干，刚刚好"],
        "sub_headlines": [
            "独立包装，办公室随时加餐",
            "低糖配方与膳食纤维，一片约 90 大卡",
            "轻负担的下午茶组合",
        ],
    },
    PRODUCT_COFFEE: {
        "positioning": "面向通勤与健身场景的便携冷萃咖啡。",
        "price_band": "40-55 元",
        "audience_insights": ["早高峰更在意出杯速度与携带便利。", "健身人群关注糖脂与咖啡因含量。"],
        "pain_points": ["速溶咖啡口感寡淡", "外带咖啡排队耗时"],
        "selling_point_analysis": [
            "三秒速溶与冷萃口感需同时证明。",
            "低负担适合控制糖脂但仍需要提神的人群。",
        ],
        "risks": ["咖啡因提示与不适宜人群需明确。", "冷萃工艺表述需可验证。"],
        "recommendations": ["用计时对比呈现三秒溶解。", "强化冰饮与健身后场景。"],
        "plan_titles": ["早高峰通勤", "健身后冰饮", "办公室提神"],
        "angles": ["效率", "口感", "成分"],
        "visual_focus": ["地铁通勤与随手杯", "冰块与咖啡液融合", "工位上的极简杯"],
        "headlines": ["三秒，冰咖啡好了", "通勤路上也能喝到冷萃", "0 糖 0 脂，提神不负担"],
        "sub_headlines": ["冷萃咖啡液，加水加冰即溶", "便携条装，包里不占地方", "适合健身与控糖人群"],
    },
    PRODUCT_CUP: {
        "positioning": "轻量、可单手携带的通勤保温杯。",
        "price_band": "99-149 元",
        "audience_insights": ["通勤人群关注重量与密封。", "学生群体对价格更敏感。"],
        "pain_points": ["传统保温杯偏重", "杯盖结构复杂难清洗"],
        "selling_point_analysis": ["180g 轻量需要对比展示。", "316 不锈钢与 12 小时保温需要实测。"],
        "risks": ["保温时长受环境温度影响。", "轻量表述避免绝对化。"],
        "recommendations": ["详情页展示称重与保温实测。", "补充杯盖拆洗步骤。"],
        "plan_titles": ["通勤轻装", "保温实测", "礼赠场景"],
        "angles": ["轻量", "实测", "礼物"],
        "visual_focus": ["单手提杯通勤", "温度计与时间记录", "礼盒陈列"],
        "headlines": ["180g，通勤轻一点", "12 小时，热水还是热的", "316 不锈钢，天天用也安心"],
        "sub_headlines": ["轻量保温杯，单手提不费力", "实测保温曲线，早晚都够用", "可拆洗杯盖，清洁无死角"],
    },
    PRODUCT_MASK: {
        "positioning": "敏感肌可用的日常补水与晒后修护面膜。",
        "price_band": "79-99 元",
        "audience_insights": ["敏感肌用户更关注成分与刺激反馈。", "晒后修护是夏季强需求。"],
        "pain_points": ["精华黏腻", "敷后泛红"],
        "selling_point_analysis": ["玻尿酸补水需与肤感结合。", "敏感肌适用需有测试依据。"],
        "risks": ["化妆品功效表述需符合合规要求。", "不得承诺医疗修护效果。"],
        "recommendations": ["主图突出成分表与肤感。", "增加晒后使用步骤。"],
        "plan_titles": ["敏感肌日常", "晒后急救", "换季维稳"],
        "angles": ["成分安全", "场景急救", "肤感体验"],
        "visual_focus": ["成分表与面膜质地", "晒后使用步骤", "换季梳妆台"],
        "headlines": ["敏感肌的日常补水", "晒后 15 分钟，敷回稳定", "玻尿酸加乘，肤感不黏腻"],
        "sub_headlines": ["成分精简，敏感肌可用", "晒后修护步骤，一盒搞定", "精华清爽，敷完不闷痘"],
    },
    PRODUCT_EARBUDS: {
        "positioning": "面向运动与通勤场景的轻量降噪耳机。",
        "price_band": "169-219 元",
        "audience_insights": ["运动人群关注佩戴稳固与防汗。", "通勤人群关注降噪与续航。"],
        "pain_points": ["运动时容易掉落", "续航不足需要频繁充电"],
        "selling_point_analysis": ["主动降噪需要在通勤场景中演示。", "30 小时续航适合出差与长通勤。"],
        "risks": ["降噪效果受佩戴方式影响。", "防水等级需明确边界。"],
        "recommendations": ["主图展示耳挂结构与运动场景。", "详情页补充续航实测。"],
        "plan_titles": ["晨跑稳固佩戴", "地铁降噪通勤", "长续航出差"],
        "angles": ["运动稳固", "通勤降噪", "续航"],
        "visual_focus": ["晨跑侧脸与耳挂结构", "地铁车厢与降噪波形", "差旅包与充电盒"],
        "headlines": ["跑起来，也不掉", "地铁里的安静角落", "30 小时，一路有电"],
        "sub_headlines": ["运动防汗，耳挂稳固", "主动降噪，通勤更专注", "充电盒续航，出差够用"],
    },
}


# ---------------------------------------------------------------------------
# 通用构造小工具
# ---------------------------------------------------------------------------


def _text(value: Any) -> str | None:
    """把任意输入转成去空白字符串；空值统一返回 None。"""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_int(value: Any) -> int | None:
    """可空整数：空字符串、None 表示未绑定。"""
    if value is None or str(value).strip() == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _dict_or_empty(value: Any) -> dict[str, Any]:
    """确保 JSON 对象字段始终可被安全读取。"""
    return copy.deepcopy(value) if isinstance(value, dict) else {}


def _workflow_or_none(workflow_key: str | None) -> dict[str, Any] | None:
    """按 key 查找已注册工作流。"""
    if not workflow_key:
        return None
    for workflow in WORKFLOWS:
        if workflow["key"] == workflow_key:
            return workflow
    return None


# 意图信号表：按“用户最终想做的业务动作”加权，避免单个通用词抢先。
# 元组顺序即平分时的优先级（前面优先）：
# 库存 > 竞品 > 复盘 > 投放 > 全店 > 创意 > 诊断。
_ROUTE_SIGNALS: tuple[tuple[str, dict[str, int]], ...] = (
    (
        "inventory_risk_flow",
        {
            "库存": 4,
            "缺货": 5,
            "断货": 5,
            "补货": 5,
            "补一下": 5,
            "盘点": 4,
            "盘一遍": 4,
            "积压": 5,
            "压货": 5,
            "周转": 5,
            "仓库": 4,
            "没货": 5,
            "安全库存": 5,
            "调拨": 5,
            "要清": 4,
            "剩多少": 4,
            "inventory": 2,
        },
    ),
    (
        "competitor_intelligence_flow",
        {
            "竞品": 6,
            "对手": 6,
            "同行": 5,
            "友商": 5,
            "同类目": 5,
            "对标": 5,
            "监控": 3,
            "降价": 2,
            "上新": 2,
            "新品": 2,
            "同款": 4,
            "competitor": 2,
            "monitor": 2,
        },
    ),
    (
        "operations_review_flow",
        {
            "复盘": 6,
            "经营分析": 6,
            "经营情况": 5,
            "总结": 5,
            "月底": 5,
            "周报": 5,
            "月报": 5,
            "销售数据": 5,
            "gmv": 5,
            "销售": 2,
            "卖得咋样": 4,
            "卖得怎么样": 4,
            "30天": 3,
            "周期": 3,
            "performance": 2,
        },
    ),
    (
        "growth_experiment_flow",
        {
            "投放": 5,
            "广告": 5,
            "实验": 5,
            "推广": 5,
            "roi": 5,
            "roas": 5,
            "出价": 5,
            "预算": 3,
            "跑量": 4,
            "测图": 4,
            "测一下": 3,
            "小额试试": 4,
            "点击率有没有帮助": 3,
            "流量": 2,
            "直播间": 2,
            "a/b": 4,
            "投产": 4,
            "ad": 2,
        },
    ),
    (
        "full_ops_review_flow",
        {
            "全店": 4,
            "巡检": 4,
            "全面检查": 5,
            "体检": 5,
            "所有商品": 5,
            "整体盘": 5,
            "盘一盘": 4,
            "从商品到库存": 5,
            "运营体检": 5,
            "排查": 4,
            "店铺整体": 4,
            "整体": 2,
            "店里": 2,
            "异常": 2,
            "组合": 2,
            "portfolio": 2,
        },
    ),
    (
        "creative_production_flow",
        {
            "主图": 5,
            "详情页": 3,
            "文案": 4,
            "脚本": 5,
            "短视频": 5,
            "视频": 4,
            "图片": 4,
            "素材": 4,
            "生成": 2,
            "重做": 4,
            "拍摄": 4,
            "封面": 4,
            "海报": 5,
            "重新做一版": 5,
            "准备一套": 4,
            "content": 2,
        },
    ),
    (
        "product_diagnosis_flow",
        {
            "诊断": 5,
            "转化": 5,
            "点击率": 5,
            "分析": 2,
            "优化": 2,
            "问题出在哪": 4,
            "卖不动": 4,
            "卖得没以前好": 4,
            "评价一般": 4,
            "差点意思": 4,
            "怎么回事": 3,
            "为什么": 3,
            "看看问题": 3,
            "问题": 2,
        },
    ),
)


def _route_intent_scored(intent: str | None) -> tuple[dict[str, Any], int, list[str]]:
    """加权匹配工作流，返回 (工作流, 得分, 命中的信号词)。

    零命中时兜底商品诊断；得分用于前端解释“为什么选这条工作流”。
    """
    normalized = (intent or "").strip().lower().replace(" ", "").replace("　", "")
    best_key: str | None = None
    best_score = 0
    best_hits: list[str] = []
    for workflow_key, signals in _ROUTE_SIGNALS:
        hits = [keyword for keyword in signals if keyword in normalized]
        score = sum(signals[keyword] for keyword in hits)
        # 严格大于：平分时保留信号表里更靠前的业务动作。
        if score > best_score:
            best_key, best_score, best_hits = workflow_key, score, hits
    workflow = _workflow_or_none(best_key) if best_key else None
    if workflow is None:
        workflow = _workflow_or_none("product_diagnosis_flow") or WORKFLOWS[0]
        return workflow, 0, []
    return workflow, best_score, best_hits


def _route_intent(intent: str | None) -> dict[str, Any]:
    """演示版意图路由：加权匹配已注册工作流，零命中兜底商品诊断。"""
    return _route_intent_scored(intent)[0]


def _version_manifest(workflow: dict[str, Any]) -> dict[str, Any]:
    """版本清单：工作流、参与 Agent 与策略版本，便于前端展示可追溯信息。"""
    versions = {agent["key"]: agent["version"] for agent in AGENTS}
    return {
        "workflow": {"key": workflow["key"], "version": workflow["version"]},
        "agents": {agent_key: versions.get(agent_key, "1.0.0") for agent_key in workflow["agents"]},
        "policies": {"risk_policy": "1.0.0", "tool_gateway": "1.0.0"},
    }


def _context_snapshot(
    product_id: int | None, scope: dict[str, Any] | None = None
) -> dict[str, Any]:
    """运行上下文快照：商品基础信息 + 任务上下文，供 Agent 与前端复核。"""
    snapshot: dict[str, Any] = {"source": "demo", "captured_at": ts()}
    meta = PRODUCT_META.get(int(product_id)) if product_id is not None else None
    if meta is not None:
        snapshot.update(
            {
                "product_id": int(product_id),
                "store_id": meta["store_id"],
                "product_name": meta["name"],
                "price": meta["price"],
                "category": meta["category"],
                "target_audience": meta["target_audience"],
                "selling_points": list(meta["selling_points"]),
            }
        )
    if scope:
        snapshot.update(copy.deepcopy(scope))
    return snapshot


def _build_draft(product_id: int, *, days_ago: int = 1) -> dict[str, Any]:
    """生成固定诊断与三条创意方案草稿。"""
    meta = PRODUCT_META[product_id]
    spec = DRAFT_SPECS[product_id]
    selling_points = list(meta["selling_points"])
    generated_at = ts(days_ago=days_ago)
    plans: list[dict[str, Any]] = []
    for index in range(3):
        plans.append(
            {
                "title": f"{meta['name']} · {spec['plan_titles'][index]}",
                "angle": spec["angles"][index],
                "layout": "主图左侧标题 + 右侧商品主体，第二屏展示证明点，第三屏承接使用场景。",
                "headline": spec["headlines"][index],
                "sub_headline": spec["sub_headlines"][index],
                "visual_focus": spec["visual_focus"][index],
                "proof_points": [
                    selling_points[index % len(selling_points)],
                    selling_points[(index + 1) % len(selling_points)],
                ],
                "suitable_audience": meta["target_audience"],
                "image_prompt": (
                    f"电商主图，{meta['name']}，{spec['visual_focus'][index]}，"
                    f"自然光、干净背景，突出{selling_points[0]}，避免夸张功效表述"
                ),
                "source": "llm",
                "provenance": {
                    "source": "demo",
                    "model": "demo-fixed-llm",
                    "plan_index": index,
                    "generated_at": generated_at,
                },
            }
        )
    return {
        "diagnosis": {
            "source": "llm",
            "positioning": spec["positioning"],
            "price_band": spec["price_band"],
            "audience_insights": list(spec["audience_insights"]),
            "pain_points": list(spec["pain_points"]),
            "selling_point_analysis": list(spec["selling_point_analysis"]),
            "risks": list(spec["risks"]),
            "recommendations": list(spec["recommendations"]),
            "provenance": {
                "source": "demo",
                "evidence": ["product_meta", "competitor_snapshot"],
                "generated_at": generated_at,
            },
        },
        "creative_plans": plans,
    }


def _quality(
    score: int,
    *,
    passed: bool = True,
    issues: list[dict[str, Any]] | None = None,
    revision_recommended: bool = False,
    rules: list[str] | None = None,
) -> dict[str, Any]:
    """构造质量报告，字段与 AgentQualityReport 对齐。"""
    return {
        "passed": passed,
        "score": score,
        "issues": copy.deepcopy(issues or []),
        "revision_recommended": revision_recommended,
        "checked_rules": list(
            rules or ["structure", "evidence", "differentiation", "compliance"]
        ),
    }


def _event(
    event_id: int,
    event_type: str,
    created_at: str,
    *,
    trace_id: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """构造运行事件，未提供的可选字段统一为空值。"""
    return {
        "id": event_id,
        "event_type": event_type,
        "agent_name": extra.get("agent_name"),
        "operation_name": extra.get("operation_name"),
        "status": extra.get("status"),
        "message": extra.get("message"),
        "input_snapshot": copy.deepcopy(extra.get("input_snapshot") or {}),
        "output_snapshot": copy.deepcopy(extra.get("output_snapshot") or {}),
        "metrics": copy.deepcopy(extra.get("metrics") or {}),
        "trace_id": trace_id,
        "span_id": extra.get("span_id"),
        "created_at": created_at,
        "updated_at": created_at,
    }


def _review(
    review_id: int,
    decision: str,
    note: str | None,
    created_at: str,
    edited_output: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """构造人工复核记录。"""
    return {
        "id": review_id,
        "reviewed_by_user_id": USER_OWNER,
        "decision": decision,
        "edited_output": copy.deepcopy(edited_output or {}),
        "note": note,
        "created_at": created_at,
        "updated_at": created_at,
    }


DEFAULT_BUDGET: dict[str, Any] = {
    "max_model_calls": 12,
    "max_total_tokens": 24000,
    "max_cost_usd": 0.80,
}


def _usage(calls: int, input_tokens: int, output_tokens: int) -> dict[str, Any]:
    """构造用量统计；成本按演示单价粗略折算，仅用于展示。"""
    total_tokens = input_tokens + output_tokens
    return {
        "calls": calls,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "cost_usd": round(total_tokens / 1_000_000 * 3, 4),
    }


def _empty_usage() -> dict[str, Any]:
    return _usage(0, 0, 0)


# ---------------------------------------------------------------------------
# 固定演示数据：Agent 任务
# ---------------------------------------------------------------------------

TASKS: list[dict[str, Any]] = [
    {
        "id": 101,
        "workspace_id": WORKSPACE_MAIN,
        "conversation_id": 1,
        "requested_by_user_id": USER_OWNER,
        "workflow_key": "product_diagnosis_flow",
        "workflow_version": "1.0.0",
        "title": "低糖燕麦饼干诊断与创意优化",
        "intent": "诊断低糖燕麦饼干近期转化下滑的原因，并给出可测试的主图与标题方向。",
        "status": "completed",
        "risk_level": "R2",
        "context_scope": {"product_id": PRODUCT_OAT, "store_id": STORE_DOUYIN},
        "input_payload": {"focus": "转化率与主图点击率", "competitor_limit": 3},
        "result_summary": {
            "summary": "生成 1 份商品诊断与 3 个创意方案，已人工通过并写入正式对象。",
            "diagnosis_id": 11,
            "creative_plan_ids": [21, 22, 23],
            "quality_score": 94,
        },
        "version_manifest": _version_manifest(_workflow_or_none("product_diagnosis_flow") or {}),
        "error": None,
        "cancelled_at": None,
        "finished_at": ts(days_ago=1),
        "created_at": ts(days_ago=2, hours=1),
        "updated_at": ts(days_ago=1),
    },
    {
        "id": 102,
        "workspace_id": WORKSPACE_MAIN,
        "conversation_id": None,
        "requested_by_user_id": USER_OWNER,
        "workflow_key": "product_diagnosis_flow",
        "workflow_version": "1.0.0",
        "title": "冷萃咖啡液草稿采用审批",
        "intent": "为便携冷萃咖啡液生成新的卖点诊断与创意方案，等待审批写入正式对象。",
        "status": "awaiting_approval",
        "risk_level": "R2",
        "context_scope": {"product_id": PRODUCT_COFFEE, "store_id": STORE_DOUYIN},
        "input_payload": {"focus": "通勤与健身场景", "revision_allowed": True},
        "result_summary": {
            "summary": "草稿已生成，等待审批采用为正式诊断与创意方案。",
            "run_id": 302,
            "quality_score": 91,
            "pending_approvals": [201, 202],
        },
        "version_manifest": _version_manifest(_workflow_or_none("product_diagnosis_flow") or {}),
        "error": None,
        "cancelled_at": None,
        "finished_at": None,
        "created_at": ts(hours=6),
        "updated_at": ts(hours=1),
    },
    {
        "id": 103,
        "workspace_id": WORKSPACE_MAIN,
        "conversation_id": None,
        "requested_by_user_id": USER_OWNER,
        "workflow_key": "inventory_risk_flow",
        "workflow_version": "1.0.0",
        "title": "保温杯库存风险巡检",
        "intent": "检查轻量保温杯的可用库存、锁定库存与补货节奏，识别缺货风险。",
        "status": "running",
        # 该任务可能触发库存调整写入，演示中把风险等级提升到 R3。
        "risk_level": "R3",
        "context_scope": {"product_id": PRODUCT_CUP, "store_id": STORE_TMALL},
        "input_payload": {"warning_days": 7, "include_locked": True},
        "result_summary": {
            "summary": "正在核对 SKU 可用库存与在途补货。",
            "run_id": 303,
            "current_step": "operations_review",
        },
        "version_manifest": _version_manifest(_workflow_or_none("inventory_risk_flow") or {}),
        "error": None,
        "cancelled_at": None,
        "finished_at": None,
        "created_at": ts(hours=4),
        "updated_at": ts(minutes=20),
    },
    {
        "id": 104,
        "workspace_id": WORKSPACE_MAIN,
        "conversation_id": None,
        "requested_by_user_id": USER_OWNER,
        "workflow_key": "competitor_intelligence_flow",
        "workflow_version": "1.0.0",
        "title": "面膜竞品监控与卖点复盘",
        "intent": "抓取授权竞品最新快照，复盘水润修护面膜的卖点差异。",
        "status": "failed",
        "risk_level": "R1",
        "context_scope": {"product_id": PRODUCT_MASK, "store_id": STORE_TMALL},
        "input_payload": {"competitor_ids": [5], "compare_days": 14},
        "result_summary": {
            "summary": "竞品快照采集失败，未生成可用的复盘结论。",
            "run_id": 304,
            "attempts": 2,
        },
        "version_manifest": _version_manifest(
            _workflow_or_none("competitor_intelligence_flow") or {}
        ),
        "error": "竞品数据源连续两次超时，运行失败（演示错误）。",
        "cancelled_at": None,
        "finished_at": ts(days_ago=2, hours=1),
        "created_at": ts(days_ago=2, hours=4),
        "updated_at": ts(days_ago=2, hours=1),
    },
    {
        "id": 105,
        "workspace_id": WORKSPACE_MAIN,
        "conversation_id": None,
        "requested_by_user_id": USER_OWNER,
        "workflow_key": "growth_experiment_flow",
        "workflow_version": "1.0.0",
        "title": "燕麦饼干投放实验闭环",
        "intent": "为低糖燕麦饼干设计 7 天投放实验，比较场景痛点与成分可信两套素材。",
        "status": "queued",
        "risk_level": "R2",
        "context_scope": {"product_id": PRODUCT_OAT, "store_id": STORE_DOUYIN},
        "input_payload": {"duration_days": 7, "daily_budget": 300},
        "result_summary": {
            "summary": "上一次运行已取消，任务重新排队等待新的运行。",
            "cancelled_run_id": 305,
        },
        "version_manifest": _version_manifest(_workflow_or_none("growth_experiment_flow") or {}),
        "error": None,
        "cancelled_at": None,
        "finished_at": None,
        "created_at": ts(hours=8),
        "updated_at": ts(hours=4),
    },
    {
        "id": 106,
        "workspace_id": WORKSPACE_MAIN,
        "conversation_id": None,
        "requested_by_user_id": USER_OWNER,
        "workflow_key": "full_ops_review_flow",
        "workflow_version": "1.0.0",
        "title": "全店经营巡检（已取消）",
        "intent": "对抖音演示店做一次全店巡检，汇总商品、素材与库存异常。",
        "status": "cancelled",
        # 全店巡检只读汇总，默认风险等级为 R0。
        "risk_level": "R0",
        "context_scope": {"store_id": STORE_DOUYIN},
        "input_payload": {"sections": ["market", "inventory", "creative"]},
        "result_summary": {"summary": "任务已由用户取消，未执行受控动作。"},
        "version_manifest": _version_manifest(_workflow_or_none("full_ops_review_flow") or {}),
        "error": None,
        "cancelled_at": ts(days_ago=2, hours=2),
        "finished_at": ts(days_ago=2, hours=2),
        "created_at": ts(days_ago=2, hours=3),
        "updated_at": ts(days_ago=2, hours=2),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：Agent 运行
# ---------------------------------------------------------------------------

RUNS: list[dict[str, Any]] = [
    {
        "id": 301,
        "thread_id": "thread-demo-301",
        "workspace_id": WORKSPACE_MAIN,
        "task_id": 101,
        "product_id": PRODUCT_OAT,
        "requested_by_user_id": USER_OWNER,
        "workflow_key": "product_diagnosis_flow",
        "workflow_version": "1.0.0",
        "attempt": 1,
        "queue_name": "agent-runs",
        "status": "completed",
        "current_agent": None,
        "revision_count": 1,
        "max_revisions": 1,
        "budget": copy.deepcopy(DEFAULT_BUDGET),
        "usage": _usage(6, 14820, 6120),
        "version_manifest": _version_manifest(_workflow_or_none("product_diagnosis_flow") or {}),
        "context_snapshot": _context_snapshot(PRODUCT_OAT),
        "draft_output": _build_draft(PRODUCT_OAT),
        "quality_report": _quality(94),
        "final_output": {
            "decision": "approve",
            "persisted": {"diagnosis_id": 11, "creative_plan_ids": [21, 22, 23]},
            "note": "人工复核通过并写入正式对象。",
        },
        "error": None,
        "lease_owner": None,
        "lease_expires_at": None,
        "timeout_at": None,
        "cancel_requested_at": None,
        "started_at": ts(days_ago=1, hours=3),
        "finished_at": ts(days_ago=1),
        "created_at": ts(days_ago=1, hours=3),
        "updated_at": ts(days_ago=1),
        "events": [
            _event(
                3011,
                "queued",
                ts(days_ago=1, hours=3),
                trace_id="trace-demo-301",
                status="queued",
                message="任务已进入 Agent 队列。",
            ),
            _event(
                3012,
                "workflow_started",
                ts(days_ago=1, hours=2, minutes=55),
                trace_id="trace-demo-301",
                operation_name="workflow.start",
                status="running",
                message="工作流 product_diagnosis_flow v1.0.0 启动。",
            ),
            _event(
                3013,
                "agent_step_started",
                ts(days_ago=1, hours=2, minutes=45),
                trace_id="trace-demo-301",
                agent_name="product_strategy",
                operation_name="diagnosis.draft",
                status="running",
                message="商品策略 Agent 开始生成诊断草稿。",
            ),
            _event(
                3014,
                "agent_step_completed",
                ts(days_ago=1, hours=2, minutes=10),
                trace_id="trace-demo-301",
                agent_name="product_strategy",
                operation_name="diagnosis.draft",
                status="completed",
                message="诊断草稿生成完成。",
                metrics={"latency_ms": 15200},
            ),
            _event(
                3015,
                "agent_step_completed",
                ts(days_ago=1, hours=1, minutes=20),
                trace_id="trace-demo-301",
                agent_name="creative_strategy",
                operation_name="creative.plan.draft",
                status="completed",
                message="创意策略返回 3 个候选方案。",
                output_snapshot={"creative_plan_count": 3},
                metrics={"latency_ms": 18400},
            ),
            _event(
                3016,
                "revision_requested",
                ts(days_ago=1, hours=1, minutes=5),
                trace_id="trace-demo-301",
                agent_name="quality_compliance",
                operation_name="quality.review",
                status="running",
                message="质量审核要求补充证据链，已触发一次返修。",
            ),
            _event(
                3017,
                "human_review_requested",
                ts(days_ago=1, minutes=40),
                trace_id="trace-demo-301",
                agent_name="human_review_gate",
                operation_name="interrupt.wait",
                status="awaiting_review",
                message="草稿已生成，等待人工确认。",
            ),
            _event(
                3018,
                "human_review_received",
                ts(days_ago=1, minutes=10),
                trace_id="trace-demo-301",
                agent_name="human_review_gate",
                operation_name="interrupt.resume",
                status="completed",
                message="收到人工审核决定：approve。",
            ),
        ],
        "reviews": [
            _review(
                401,
                "approve",
                "诊断结论与创意方向符合品牌基调，同意采用。",
                ts(days_ago=1, minutes=5),
            )
        ],
    },
    {
        "id": 302,
        "thread_id": "thread-demo-302",
        "workspace_id": WORKSPACE_MAIN,
        "task_id": 102,
        "product_id": PRODUCT_COFFEE,
        "requested_by_user_id": USER_OWNER,
        "workflow_key": "product_diagnosis_flow",
        "workflow_version": "1.0.0",
        "attempt": 1,
        "queue_name": "agent-runs",
        "status": "awaiting_review",
        "current_agent": "human_review_gate",
        "revision_count": 0,
        "max_revisions": 1,
        "budget": copy.deepcopy(DEFAULT_BUDGET),
        "usage": _usage(4, 9860, 4210),
        "version_manifest": _version_manifest(_workflow_or_none("product_diagnosis_flow") or {}),
        "context_snapshot": _context_snapshot(PRODUCT_COFFEE),
        "draft_output": _build_draft(PRODUCT_COFFEE),
        "quality_report": _quality(
            91,
            issues=[
                {
                    "code": "CREATIVE_DIFFERENTIATION",
                    "severity": "warning",
                    "message": "方案二与方案一的场景重叠度较高，建议人工复核时微调。",
                    "field": "creative_plans[1].angle",
                }
            ],
            revision_recommended=True,
        ),
        "final_output": {},
        "error": None,
        "lease_owner": None,
        "lease_expires_at": None,
        "timeout_at": None,
        "cancel_requested_at": None,
        "started_at": ts(hours=5),
        "finished_at": None,
        "created_at": ts(hours=5),
        "updated_at": ts(hours=1),
        "events": [
            _event(
                3021,
                "queued",
                ts(hours=5),
                trace_id="trace-demo-302",
                status="queued",
                message="任务已进入 Agent 队列。",
            ),
            _event(
                3022,
                "workflow_started",
                ts(hours=4, minutes=50),
                trace_id="trace-demo-302",
                operation_name="workflow.start",
                status="running",
                message="工作流 product_diagnosis_flow v1.0.0 启动。",
            ),
            _event(
                3023,
                "agent_step_started",
                ts(hours=4, minutes=40),
                trace_id="trace-demo-302",
                agent_name="product_strategy",
                operation_name="diagnosis.draft",
                status="running",
                message="商品策略 Agent 开始分析通勤与健身场景。",
            ),
            _event(
                3024,
                "agent_step_completed",
                ts(hours=3, minutes=40),
                trace_id="trace-demo-302",
                agent_name="product_strategy",
                operation_name="diagnosis.draft",
                status="completed",
                message="诊断草稿生成完成。",
                metrics={"latency_ms": 16800},
            ),
            _event(
                3025,
                "agent_step_completed",
                ts(hours=2, minutes=20),
                trace_id="trace-demo-302",
                agent_name="creative_strategy",
                operation_name="creative.plan.draft",
                status="completed",
                message="创意策略返回 3 个候选方案。",
                output_snapshot={"creative_plan_count": 3},
                metrics={"latency_ms": 19300},
            ),
            _event(
                3026,
                "quality_gate_rejected",
                ts(hours=1, minutes=30),
                trace_id="trace-demo-302",
                agent_name="quality_compliance",
                operation_name="quality.review",
                status="awaiting_review",
                message="结构检查通过，但方案差异度不足，交由人工复核。",
            ),
            _event(
                3027,
                "human_review_requested",
                ts(hours=1),
                trace_id="trace-demo-302",
                agent_name="human_review_gate",
                operation_name="interrupt.wait",
                status="awaiting_review",
                message="草稿已生成，等待人工确认、编辑或驳回。",
            ),
        ],
        "reviews": [],
    },
    {
        "id": 303,
        "thread_id": "thread-demo-303",
        "workspace_id": WORKSPACE_MAIN,
        "task_id": 103,
        "product_id": PRODUCT_CUP,
        "requested_by_user_id": USER_OWNER,
        "workflow_key": "inventory_risk_flow",
        "workflow_version": "1.0.0",
        "attempt": 1,
        "queue_name": "agent-runs",
        "status": "running",
        "current_agent": "operations_review",
        "revision_count": 0,
        "max_revisions": 1,
        "budget": copy.deepcopy(DEFAULT_BUDGET),
        "usage": _usage(2, 4200, 1350),
        "version_manifest": _version_manifest(_workflow_or_none("inventory_risk_flow") or {}),
        "context_snapshot": _context_snapshot(PRODUCT_CUP),
        "draft_output": _build_draft(PRODUCT_CUP),
        "quality_report": _quality(88, rules=["structure", "inventory", "compliance"]),
        "final_output": {},
        "error": None,
        "lease_owner": "demo-worker-1",
        "lease_expires_at": ts(minutes=-30),
        "timeout_at": ts(minutes=-30),
        "cancel_requested_at": None,
        "started_at": ts(hours=3),
        "finished_at": None,
        "created_at": ts(hours=3),
        "updated_at": ts(minutes=20),
        "events": [
            _event(
                3031,
                "queued",
                ts(hours=3),
                trace_id="trace-demo-303",
                status="queued",
                message="任务已进入 Agent 队列。",
            ),
            _event(
                3032,
                "workflow_started",
                ts(hours=2, minutes=50),
                trace_id="trace-demo-303",
                operation_name="workflow.start",
                status="running",
                message="工作流 inventory_risk_flow v1.0.0 启动。",
            ),
            _event(
                3033,
                "agent_step_started",
                ts(hours=2, minutes=40),
                trace_id="trace-demo-303",
                agent_name="inventory_ops",
                operation_name="inventory.advice.draft",
                status="running",
                message="库存运营 Agent 开始核对可用库存与预警线。",
            ),
            _event(
                3034,
                "agent_step_completed",
                ts(hours=1, minutes=50),
                trace_id="trace-demo-303",
                agent_name="inventory_ops",
                operation_name="inventory.advice.draft",
                status="completed",
                message="库存建议草稿生成完成：1 个 SKU 低于预警线。",
                output_snapshot={"low_stock_sku_ids": [4]},
                metrics={"latency_ms": 12100},
            ),
            _event(
                3035,
                "agent_step_started",
                ts(minutes=20),
                trace_id="trace-demo-303",
                agent_name="operations_review",
                operation_name="performance.review.draft",
                status="running",
                message="经营复盘 Agent 正在评估补货对投放节奏的影响。",
            ),
        ],
        "reviews": [],
    },
    {
        "id": 304,
        "thread_id": "thread-demo-304",
        "workspace_id": WORKSPACE_MAIN,
        "task_id": 104,
        "product_id": PRODUCT_MASK,
        "requested_by_user_id": USER_OWNER,
        "workflow_key": "competitor_intelligence_flow",
        "workflow_version": "1.0.0",
        "attempt": 2,
        "queue_name": "agent-runs",
        "status": "failed",
        "current_agent": None,
        "revision_count": 1,
        "max_revisions": 1,
        "budget": copy.deepcopy(DEFAULT_BUDGET),
        "usage": _usage(3, 5400, 900),
        "version_manifest": _version_manifest(
            _workflow_or_none("competitor_intelligence_flow") or {}
        ),
        "context_snapshot": _context_snapshot(PRODUCT_MASK),
        # 失败运行仍保留已生成的草稿，便于人工排查质量问题。
        "draft_output": _build_draft(PRODUCT_MASK),
        "quality_report": _quality(
            58,
            passed=False,
            issues=[
                {
                    "code": "EVIDENCE_MISSING",
                    "severity": "error",
                    "message": "竞品快照缺失，无法完成卖点对比。",
                    "field": "diagnosis.selling_point_analysis",
                }
            ],
            revision_recommended=True,
            rules=["structure", "evidence"],
        ),
        "final_output": {},
        "error": "竞品数据源连续两次超时，运行失败（演示错误）。",
        "lease_owner": None,
        "lease_expires_at": None,
        "timeout_at": None,
        "cancel_requested_at": None,
        "started_at": ts(days_ago=2, hours=3, minutes=30),
        "finished_at": ts(days_ago=2, hours=1),
        "created_at": ts(days_ago=2, hours=4),
        "updated_at": ts(days_ago=2, hours=1),
        "events": [
            _event(
                3041,
                "queued",
                ts(days_ago=2, hours=4),
                trace_id="trace-demo-304",
                status="queued",
                message="任务已进入 Agent 队列。",
            ),
            _event(
                3042,
                "workflow_started",
                ts(days_ago=2, hours=3, minutes=50),
                trace_id="trace-demo-304",
                operation_name="workflow.start",
                status="running",
                message="工作流 competitor_intelligence_flow v1.0.0 启动。",
            ),
            _event(
                3043,
                "agent_step_started",
                ts(days_ago=2, hours=3, minutes=30),
                trace_id="trace-demo-304",
                agent_name="market_intel",
                operation_name="competitor.monitor.run",
                status="running",
                message="市场情报 Agent 开始采集竞品快照。",
            ),
            _event(
                3044,
                "agent_step_failed",
                ts(days_ago=2, hours=1, minutes=10),
                trace_id="trace-demo-304",
                agent_name="market_intel",
                operation_name="competitor.monitor.run",
                status="failed",
                message="竞品数据源超时，重试一次后仍失败。",
                metrics={"retry_count": 1, "latency_ms": 84000},
            ),
            _event(
                3045,
                "task_failed",
                ts(days_ago=2, hours=1),
                trace_id="trace-demo-304",
                status="failed",
                message="运行失败，保留失败原因供人工排查。",
            ),
        ],
        "reviews": [],
    },
    {
        "id": 305,
        "thread_id": "thread-demo-305",
        "workspace_id": WORKSPACE_MAIN,
        "task_id": 105,
        "product_id": PRODUCT_OAT,
        "requested_by_user_id": USER_OWNER,
        "workflow_key": "growth_experiment_flow",
        "workflow_version": "1.0.0",
        "attempt": 1,
        "queue_name": "agent-runs",
        "status": "cancelled",
        "current_agent": None,
        "revision_count": 0,
        "max_revisions": 1,
        "budget": copy.deepcopy(DEFAULT_BUDGET),
        "usage": _usage(1, 1200, 180),
        "version_manifest": _version_manifest(_workflow_or_none("growth_experiment_flow") or {}),
        "context_snapshot": _context_snapshot(PRODUCT_OAT),
        # 取消前已生成的草稿保留在运行归档中，但不会写入正式对象。
        "draft_output": _build_draft(PRODUCT_OAT),
        "quality_report": {},
        "final_output": {},
        # 这是一次被取消的历史尝试；任务 105 已重新排队等待新的运行。
        "error": "上一次运行已被取消，任务重新排队。",
        "lease_owner": None,
        "lease_expires_at": None,
        "timeout_at": None,
        "cancel_requested_at": ts(hours=4),
        "started_at": ts(hours=5, minutes=1),
        "finished_at": ts(hours=4),
        "created_at": ts(hours=5),
        "updated_at": ts(hours=4),
        "events": [
            _event(
                3051,
                "queued",
                ts(hours=5),
                trace_id="trace-demo-305",
                status="queued",
                message="任务已进入 Agent 队列。",
            ),
            _event(
                3052,
                "workflow_started",
                ts(hours=4, minutes=58),
                trace_id="trace-demo-305",
                operation_name="workflow.start",
                status="running",
                message="工作流 growth_experiment_flow v1.0.0 启动。",
            ),
            _event(
                3053,
                "agent_step_started",
                ts(hours=4, minutes=50),
                trace_id="trace-demo-305",
                agent_name="growth_experiment",
                operation_name="ad.recommendation.draft",
                status="running",
                message="增长实验 Agent 开始生成投放假设。",
            ),
            _event(
                3054,
                "cancel_requested",
                ts(hours=4, minutes=5),
                trace_id="trace-demo-305",
                agent_name="growth_experiment",
                operation_name="workflow.cancel",
                status="cancelled",
                message="收到取消请求，停止后续工具调用。",
            ),
            _event(
                3055,
                "run_cancelled",
                ts(hours=4),
                trace_id="trace-demo-305",
                status="cancelled",
                message="运行已取消，任务重新排队。",
            ),
        ],
        "reviews": [],
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：人工审批
# ---------------------------------------------------------------------------

APPROVALS: list[dict[str, Any]] = [
    {
        "id": 201,
        "workspace_id": WORKSPACE_MAIN,
        "task_id": 102,
        "run_id": 302,
        "requested_by_user_id": USER_OWNER,
        "decided_by_user_id": None,
        "action_key": "artifact.persist",
        "risk_level": "R2",
        "status": "pending",
        "request_payload": {
            "product_id": PRODUCT_COFFEE,
            "product_name": PRODUCT_META[PRODUCT_COFFEE]["name"],
            "target_object": "product_diagnosis",
            "requested_agent": "product_strategy",
            "draft_output": _build_draft(PRODUCT_COFFEE),
            "quality_report": _quality(
                91,
                issues=[
                    {
                        "code": "CREATIVE_DIFFERENTIATION",
                        "severity": "warning",
                        "message": "方案二与方案一的场景重叠度较高，建议人工复核时微调。",
                        "field": "creative_plans[1].angle",
                    }
                ],
                revision_recommended=True,
            ),
            "change_summary": [
                "写入 1 份商品诊断：定位、价格带与人群结论。",
                "写入 3 个创意方案，进入素材生产候选池。",
            ],
        },
        "decision_payload": {},
        "note": None,
        # 相对 DEMO_NOW 的未来时间，保证 ApprovalCountdown 有剩余时间。
        "expires_at": ts(hours=-18),
        "decided_at": None,
        "created_at": ts(hours=3),
        "updated_at": ts(hours=3),
    },
    {
        "id": 202,
        "workspace_id": WORKSPACE_MAIN,
        "task_id": 102,
        "run_id": 302,
        "requested_by_user_id": USER_OWNER,
        "decided_by_user_id": None,
        "action_key": "creative.publish",
        "risk_level": "R2",
        "status": "pending",
        "request_payload": {
            "product_id": PRODUCT_COFFEE,
            "product_name": PRODUCT_META[PRODUCT_COFFEE]["name"],
            "target_object": "creative_plan",
            "requested_agent": "creative_strategy",
            "creative_plan_titles": [
                plan["title"]
                for plan in _build_draft(PRODUCT_COFFEE)["creative_plans"]
            ],
            "draft_output": _build_draft(PRODUCT_COFFEE),
            "quality_report": _quality(91, revision_recommended=True),
            "change_summary": [
                "将 3 个创意方案标记为可发布候选。",
                "发布仅生成草稿版本，不直接产生广告花费。",
            ],
        },
        "decision_payload": {},
        "note": None,
        "expires_at": ts(hours=-6),
        "decided_at": None,
        "created_at": ts(hours=2, minutes=50),
        "updated_at": ts(hours=2, minutes=50),
    },
    {
        "id": 203,
        "workspace_id": WORKSPACE_MAIN,
        "task_id": 101,
        "run_id": 301,
        "requested_by_user_id": USER_OWNER,
        "decided_by_user_id": USER_OWNER,
        "action_key": "artifact.persist",
        "risk_level": "R2",
        "status": "approved",
        "request_payload": {
            "product_id": PRODUCT_OAT,
            "product_name": PRODUCT_META[PRODUCT_OAT]["name"],
            "target_object": "product_diagnosis",
            "requested_agent": "product_strategy",
            "draft_output": _build_draft(PRODUCT_OAT),
            "quality_report": _quality(94),
            "change_summary": ["采用诊断与 3 个创意方案。"],
        },
        "decision_payload": {"decision": "approve", "note": "同意采用。"},
        "note": "诊断结论与创意方向符合品牌基调，同意采用。",
        "expires_at": ts(hours=2),
        "decided_at": ts(days_ago=1, minutes=50),
        "created_at": ts(days_ago=1, hours=1),
        "updated_at": ts(days_ago=1, minutes=50),
    },
    {
        "id": 204,
        "workspace_id": WORKSPACE_MAIN,
        "task_id": 104,
        "run_id": 304,
        "requested_by_user_id": USER_OWNER,
        "decided_by_user_id": None,
        "action_key": "inventory.adjust",
        "risk_level": "R3",
        "status": "expired",
        "request_payload": {
            "product_id": PRODUCT_MASK,
            "product_name": PRODUCT_META[PRODUCT_MASK]["name"],
            "sku_id": 5,
            "sku_code": "MASK-10",
            "before_quantity": 120,
            "quantity_delta": -30,
            "after_quantity": 90,
            "reason": "清理临期库存并调整安全库存水位。",
            "quality_report": _quality(72, rules=["inventory", "compliance"]),
        },
        "decision_payload": {},
        "note": "审批超时自动失效，未执行库存调整。",
        "expires_at": ts(days_ago=1, hours=6),
        "decided_at": ts(days_ago=1, hours=6),
        "created_at": ts(days_ago=2, hours=2),
        "updated_at": ts(days_ago=1, hours=6),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：结构化记忆
# ---------------------------------------------------------------------------

MEMORIES: list[dict[str, Any]] = [
    {
        "id": 1,
        "workspace_id": WORKSPACE_MAIN,
        "created_by_user_id": USER_OWNER,
        "scope_type": "workspace",
        "scope_id": None,
        "memory_key": "brand_tone",
        "schema_version": "1.0",
        "content": {
            "tone": "克制、可信、不过度承诺",
            "phrases": ["把证据放在前面", "避免绝对化用语"],
            "banned_words": ["第一", "最有效", "立刻见效"],
        },
        "source_type": "user_confirmed",
        "source_reference": {"source": "agent_center", "confirmed_at": ts(days_ago=12)},
        "status": "active",
        "effective_at": ts(days_ago=12),
        "expires_at": None,
        "revoked_at": None,
        "created_at": ts(days_ago=12),
        "updated_at": ts(days_ago=12),
    },
    {
        "id": 2,
        "workspace_id": WORKSPACE_MAIN,
        "created_by_user_id": USER_OWNER,
        "scope_type": "workspace",
        "scope_id": None,
        "memory_key": "target_audience",
        "schema_version": "1.0",
        "content": {
            "primary": "25-35 岁城市上班族",
            "secondary": ["控糖人群", "轻食爱好者"],
            "channel_bias": {"douyin": "短视频与直播", "tmall": "搜索与详情页"},
        },
        "source_type": "user_confirmed",
        "source_reference": {"source": "agent_center", "confirmed_at": ts(days_ago=10)},
        "status": "active",
        "effective_at": ts(days_ago=10),
        "expires_at": None,
        "revoked_at": None,
        "created_at": ts(days_ago=10),
        "updated_at": ts(days_ago=10),
    },
    {
        "id": 3,
        "workspace_id": WORKSPACE_MAIN,
        "created_by_user_id": USER_OWNER,
        "scope_type": "store",
        "scope_id": str(STORE_DOUYIN),
        "memory_key": "inventory_policy",
        "schema_version": "1.0",
        "content": {
            "warning_days": 7,
            "safety_stock_days": 10,
            "lock_review_threshold": 0.5,
            "note": "可用库存低于 7 天销量时暂停放量。",
        },
        "source_type": "approved_task",
        "source_reference": {"task_id": 103, "run_id": 303},
        "status": "active",
        "effective_at": ts(days_ago=6),
        "expires_at": None,
        "revoked_at": None,
        "created_at": ts(days_ago=6),
        "updated_at": ts(days_ago=6),
    },
    {
        "id": 4,
        "workspace_id": WORKSPACE_MAIN,
        "created_by_user_id": USER_OWNER,
        "scope_type": "product",
        "scope_id": str(PRODUCT_OAT),
        "memory_key": "product_positioning",
        "schema_version": "1.0",
        "content": {
            "positioning": "轻负担的办公室加餐",
            "price_band": "25-35 元",
            "must_show": ["配料表", "单片热量", "独立包装"],
        },
        "source_type": "approved_task",
        "source_reference": {"task_id": 101, "run_id": 301},
        "status": "active",
        "effective_at": ts(days_ago=1),
        "expires_at": None,
        "revoked_at": None,
        "created_at": ts(days_ago=1),
        "updated_at": ts(days_ago=1),
    },
    {
        "id": 5,
        "workspace_id": WORKSPACE_MAIN,
        "created_by_user_id": USER_OWNER,
        "scope_type": "product",
        "scope_id": str(PRODUCT_COFFEE),
        "memory_key": "content_guideline",
        "schema_version": "1.0",
        "content": {
            "claim": "三秒速溶",
            "evidence": "旧版脚本未提供计时对比，已驳回。",
            "replacement": "以计时器画面证明三秒溶解。",
        },
        "source_type": "user_confirmed",
        "source_reference": {"source": "agent_center", "confirmed_at": ts(days_ago=8)},
        "status": "revoked",
        "effective_at": ts(days_ago=8),
        "expires_at": None,
        "revoked_at": ts(days_ago=3),
        "created_at": ts(days_ago=8),
        "updated_at": ts(days_ago=3),
    },
]


# ---------------------------------------------------------------------------
# 固定演示数据：会话与消息
# ---------------------------------------------------------------------------

CONVERSATIONS: list[dict[str, Any]] = [
    {
        "id": 1,
        "workspace_id": WORKSPACE_MAIN,
        "created_by_user_id": USER_OWNER,
        "title": "燕麦饼干诊断与投放讨论",
        "status": "active",
        "context_scope": {"product_id": PRODUCT_OAT, "store_id": STORE_DOUYIN},
        "created_at": ts(days_ago=2, hours=2),
        "updated_at": ts(days_ago=2, hours=1),
        # 演示数据直接内嵌消息，GET 会话列表即可看到完整上下文。
        "messages": [
            {
                "id": 1,
                "conversation_id": 1,
                "workspace_id": WORKSPACE_MAIN,
                "author_user_id": USER_OWNER,
                "role": "user",
                "content": "帮我看看低糖燕麦饼干最近为什么转化下滑。",
                "structured_content": {},
                "created_at": ts(days_ago=2, hours=2),
                "updated_at": ts(days_ago=2, hours=2),
            },
            {
                "id": 2,
                "conversation_id": 1,
                "workspace_id": WORKSPACE_MAIN,
                "author_user_id": None,
                "role": "assistant",
                "content": "已创建商品诊断工作流，先核对主图点击率与竞品卖点差异。",
                "structured_content": {
                    "task_id": 101,
                    "workflow_key": "product_diagnosis_flow",
                },
                "created_at": ts(days_ago=2, hours=1),
                "updated_at": ts(days_ago=2, hours=1),
            },
        ],
    },
]


# ---------------------------------------------------------------------------
# 查询与写操作辅助函数
# ---------------------------------------------------------------------------


def _require_workspace(workspace_id: int) -> dict[str, Any]:
    """校验 Workspace 存在，不存在时返回 404。"""
    return find(WORKSPACES, workspace_id, resource="工作区")


def _find_scoped(
    rows: list[dict[str, Any]], workspace_id: int, row_id: int, resource: str
) -> dict[str, Any]:
    """在指定 Workspace 内按 ID 查找，防止跨租户读取或修改。"""
    return find(
        [row for row in rows if int(row.get("workspace_id", -1)) == int(workspace_id)],
        row_id,
        resource=resource,
    )


def _require_product(product_id: int) -> dict[str, Any]:
    """商品只在演示元数据中校验，不复制商品域的可变数据。"""
    meta = PRODUCT_META.get(int(product_id))
    if meta is None:
        raise not_found("商品", product_id)
    return meta


def _all_messages() -> list[dict[str, Any]]:
    """摊平所有会话消息，用于分配全局唯一 ID。"""
    return [message for conversation in CONVERSATIONS for message in conversation.get("messages", [])]


def _all_reviews() -> list[dict[str, Any]]:
    """摊平所有运行复核记录，用于分配全局唯一 ID。"""
    return [review for run in RUNS for review in run.get("reviews", [])]


def _all_run_events() -> list[dict[str, Any]]:
    """摊平所有运行事件，用于分配全局唯一 ID。"""
    return [event for run in RUNS for event in run.get("events", [])]


def _append_run_event(
    run: dict[str, Any],
    event_type: str,
    *,
    agent_name: str | None = None,
    operation_name: str | None = None,
    event_status: str | None = None,
    message: str | None = None,
    output_snapshot: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """向运行追加事件；事件 ID 在全局范围内保持递增。"""
    event = _event(
        next_id(_all_run_events()),
        event_type,
        ts(),
        trace_id=f"trace-demo-{run['id']}",
        agent_name=agent_name,
        operation_name=operation_name,
        status=event_status,
        message=message,
        output_snapshot=output_snapshot,
    )
    run.setdefault("events", []).append(event)
    return event


def _close_pending_approvals(task_id: int | None, *, except_id: int | None = None) -> None:
    """任务进入终态时，同任务的其他待审批动作一并取消，避免审批箱残留。"""
    if task_id is None:
        return
    now = ts()
    for approval in APPROVALS:
        if approval.get("task_id") != task_id:
            continue
        if except_id is not None and approval.get("id") == except_id:
            continue
        if approval.get("status") != "pending":
            continue
        approval["status"] = "cancelled"
        approval["decided_by_user_id"] = USER_OWNER
        approval["decided_at"] = now
        approval["updated_at"] = now
        approval["note"] = "同任务的其他审批已随任务结束取消。"


def _task_result_update(task: dict[str, Any], summary: str, **extra: Any) -> None:
    """合并任务结果摘要，保留已有字段。"""
    current = task.get("result_summary")
    result = dict(current) if isinstance(current, dict) else {}
    result.update({"summary": summary, **extra})
    task["result_summary"] = result


def _new_run(
    *,
    run_id: int,
    workspace_id: int,
    task_id: int | None,
    product_id: int | None,
    workflow: dict[str, Any],
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """构造一条 queued 状态的 AgentRun，并写入首条事件。"""
    now = ts()
    run: dict[str, Any] = {
        "id": run_id,
        "thread_id": f"thread-demo-{run_id}",
        "workspace_id": workspace_id,
        "task_id": task_id,
        "product_id": product_id,
        "requested_by_user_id": USER_OWNER,
        "workflow_key": workflow["key"],
        "workflow_version": workflow["version"],
        "attempt": 1,
        "queue_name": "agent-runs",
        "status": "queued",
        "current_agent": None,
        "revision_count": 0,
        "max_revisions": 1,
        "budget": copy.deepcopy(DEFAULT_BUDGET),
        "usage": _empty_usage(),
        "version_manifest": _version_manifest(workflow),
        "context_snapshot": _context_snapshot(product_id, scope),
        "draft_output": {},
        "quality_report": {},
        "final_output": {},
        "error": None,
        "lease_owner": None,
        "lease_expires_at": None,
        "timeout_at": None,
        "cancel_requested_at": None,
        "started_at": None,
        "finished_at": None,
        "created_at": now,
        "updated_at": now,
        "events": [],
        "reviews": [],
    }
    run["events"].append(
        _event(
            next_id(_all_run_events()),
            "queued",
            now,
            trace_id=f"trace-demo-{run_id}",
            status="queued",
            message="任务已进入 Agent 队列。",
        )
    )
    return run


def _coerce_json_object(value: Any) -> dict[str, Any] | None:
    """把 JSON 对象或 JSON 文本转换成 dict；无法解析时返回 None。"""
    if isinstance(value, dict):
        return copy.deepcopy(value)
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


async def _read_request_payload(request: Request) -> dict[str, Any]:
    """审批决策同时兼容 JSON 与 form 提交。"""
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        try:
            data = await request.json()
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}
    try:
        form = await request.form()
    except Exception:
        return {}
    return {key: form.get(key) for key in form}


def _normalize_decision(value: Any) -> str | None:
    """把常见写法归一化为三种审批/复核决策。"""
    text = (_text(value) or "").lower()
    aliases = {
        "approve": "approve",
        "approved": "approve",
        "edit_and_approve": "edit_and_approve",
        "reject": "reject",
        "rejected": "reject",
    }
    return aliases.get(text)


def _is_expired(expires_at: str | None) -> bool:
    """判断审批有效期是否已过；解析失败时按未过期处理，避免误伤演示数据。"""
    if not expires_at:
        return False
    try:
        expires = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        current = datetime.fromisoformat(ts().replace("Z", "+00:00"))
    except ValueError:
        return False
    return expires <= current


# ---------------------------------------------------------------------------
# Workspace / 目录 / 会话接口
# ---------------------------------------------------------------------------


@router.get("/workspaces")
def list_workspaces() -> list[dict[str, Any]]:
    """返回演示 owner 可访问的 Workspace 与成员关系。"""
    result: list[dict[str, Any]] = []
    for membership in MEMBERSHIPS:
        if membership["user_id"] != USER_OWNER or membership["status"] != "active":
            continue
        workspace = find(WORKSPACES, membership["workspace_id"], resource="工作区")
        result.append(
            {"workspace": copy.deepcopy(workspace), "membership": copy.deepcopy(membership)}
        )
    return result


@router.get("/workspaces/{workspace_id}/agent/catalog")
def get_agent_catalog(workspace_id: int) -> dict[str, Any]:
    """Agent 目录：协调 Agent、专业 Agent 与已启用工作流。"""
    _require_workspace(workspace_id)
    return copy.deepcopy(CATALOG)


@router.get("/workspaces/{workspace_id}/agent/conversations")
def list_conversations(
    workspace_id: int,
    limit: int = Query(default=50, ge=1, le=100),
) -> list[dict[str, Any]]:
    """会话列表：按 ID 倒序返回，演示数据内嵌消息便于查看。"""
    _require_workspace(workspace_id)
    rows = [
        conversation
        for conversation in CONVERSATIONS
        if conversation["workspace_id"] == workspace_id
    ]
    rows = sorted(rows, key=lambda item: int(item["id"]), reverse=True)
    return copy.deepcopy(rows[:limit])


@router.post(
    "/workspaces/{workspace_id}/agent/conversations",
    status_code=status.HTTP_201_CREATED,
)
def create_conversation(
    workspace_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """创建会话；只写进程内列表，重启后恢复初始快照。"""
    _require_workspace(workspace_id)
    data = payload or {}
    now = ts()
    conversation = {
        "id": next_id(CONVERSATIONS),
        "workspace_id": workspace_id,
        "created_by_user_id": USER_OWNER,
        "title": _text(data.get("title")) or "新的运营对话",
        "status": "active",
        "context_scope": _dict_or_empty(data.get("context_scope")),
        "created_at": now,
        "updated_at": now,
        "messages": [],
    }
    CONVERSATIONS.append(conversation)
    return copy.deepcopy(conversation)


@router.post(
    "/workspaces/{workspace_id}/agent/conversations/{conversation_id}/messages",
    status_code=status.HTTP_201_CREATED,
)
def create_conversation_message(
    workspace_id: int,
    conversation_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """向会话追加用户消息。"""
    _require_workspace(workspace_id)
    conversation = _find_scoped(CONVERSATIONS, workspace_id, conversation_id, "会话")
    data = payload or {}
    content = _text(data.get("content"))
    if content is None:
        reject("消息内容不能为空")

    now = ts()
    message = {
        "id": next_id(_all_messages()),
        "conversation_id": conversation_id,
        "workspace_id": workspace_id,
        "author_user_id": USER_OWNER,
        "role": _text(data.get("role")) or "user",
        "content": content,
        "structured_content": _dict_or_empty(data.get("structured_content")),
        "created_at": now,
        "updated_at": now,
    }
    conversation.setdefault("messages", []).append(message)
    conversation["updated_at"] = now
    return copy.deepcopy(message)


# ---------------------------------------------------------------------------
# 任务接口
# ---------------------------------------------------------------------------


@router.get("/workspaces/{workspace_id}/agent/tasks")
def list_tasks(
    workspace_id: int,
    task_status: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
) -> list[dict[str, Any]]:
    """任务列表：按 ID 倒序，可按状态过滤。"""
    _require_workspace(workspace_id)
    rows = [
        task
        for task in TASKS
        if task["workspace_id"] == workspace_id
        and (task_status is None or task["status"] == task_status)
    ]
    rows = sorted(rows, key=lambda item: int(item["id"]), reverse=True)
    return copy.deepcopy(rows[:limit])


@router.post(
    "/workspaces/{workspace_id}/agent/tasks",
    status_code=status.HTTP_202_ACCEPTED,
)
def create_task(
    workspace_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """创建任务并同步创建一条 queued 运行，前端任务中心可立即看到。"""
    _require_workspace(workspace_id)
    data = payload or {}
    workflow_key = _text(data.get("workflow_key"))
    intent = _text(data.get("intent"))

    if workflow_key is None and intent is None:
        reject("workflow_key 或 intent 至少提供一个")
    if workflow_key is not None:
        workflow = _workflow_or_none(workflow_key)
        if workflow is None:
            reject(f"工作流未注册：{workflow_key}", code=status.HTTP_422_UNPROCESSABLE_CONTENT)
    else:
        workflow = _route_intent(intent)

    context_scope = _dict_or_empty(data.get("context_scope"))
    input_payload = _dict_or_empty(data.get("input_payload"))
    conversation_id = _optional_int(data.get("conversation_id"))
    if conversation_id is not None:
        _find_scoped(CONVERSATIONS, workspace_id, conversation_id, "会话")

    risk_level = _text(data.get("risk_level"))
    if risk_level not in RISK_LEVELS:
        risk_level = workflow["default_risk_level"]

    title = _text(data.get("title"))
    if title is None:
        suffix = (intent or workflow["title"])[:24]
        title = f"{workflow['title']} · {suffix}"

    now = ts()
    task_id = next_id(TASKS)
    task = {
        "id": task_id,
        "workspace_id": workspace_id,
        "conversation_id": conversation_id,
        "requested_by_user_id": USER_OWNER,
        "workflow_key": workflow["key"],
        "workflow_version": workflow["version"],
        "title": title,
        "intent": intent,
        "status": "queued",
        "risk_level": risk_level,
        "context_scope": context_scope,
        "input_payload": input_payload,
        "result_summary": {"summary": "任务已创建，等待协调 Agent 派发。"},
        "version_manifest": _version_manifest(workflow),
        "error": None,
        "cancelled_at": None,
        "finished_at": None,
        "created_at": now,
        "updated_at": now,
    }
    TASKS.append(task)

    run_id = next_id(RUNS)
    product_id = _optional_int(context_scope.get("product_id"))
    run = _new_run(
        run_id=run_id,
        workspace_id=workspace_id,
        task_id=task_id,
        product_id=product_id,
        workflow=workflow,
        scope=context_scope,
    )
    RUNS.append(run)
    _task_result_update(
        task,
        "任务已创建，已生成排队中的运行。",
        queued_run_id=run_id,
    )
    return copy.deepcopy(task)


@router.get("/workspaces/{workspace_id}/agent/tasks/{task_id}")
def get_task(workspace_id: int, task_id: int) -> dict[str, Any]:
    """任务详情。"""
    _require_workspace(workspace_id)
    return copy.deepcopy(_find_scoped(TASKS, workspace_id, task_id, "Agent 任务"))


@router.post("/workspaces/{workspace_id}/agent/tasks/{task_id}/cancel")
def cancel_task(workspace_id: int, task_id: int) -> dict[str, Any]:
    """取消任务，并同步取消该任务下仍在进行或排队的运行。"""
    _require_workspace(workspace_id)
    task = _find_scoped(TASKS, workspace_id, task_id, "Agent 任务")
    if task["status"] in TASK_TERMINAL_STATUSES:
        reject("当前任务状态不允许取消", code=status.HTTP_409_CONFLICT)

    now = ts()
    previous_status = task["status"]
    task["status"] = "cancelled"
    task["cancelled_at"] = now
    task["finished_at"] = now
    task["updated_at"] = now
    task["error"] = None
    _task_result_update(
        task,
        "任务已取消，未继续执行受控动作。",
        previous_status=previous_status,
    )

    for run in RUNS:
        if run.get("task_id") != task_id or run["status"] not in RUN_ACTIVE_STATUSES:
            continue
        run["status"] = "cancelled"
        run["current_agent"] = None
        run["cancel_requested_at"] = now
        run["finished_at"] = now
        run["updated_at"] = now
        run["error"] = "任务已取消，运行终止。"
        _append_run_event(
            run,
            "cancel_requested",
            operation_name="workflow.cancel",
            event_status="cancelled",
            message="收到任务取消请求，运行终止。",
        )
    _close_pending_approvals(task_id)
    return copy.deepcopy(task)


@router.get("/workspaces/{workspace_id}/agent/tasks/{task_id}/runs")
def list_task_runs(workspace_id: int, task_id: int) -> list[dict[str, Any]]:
    """任务下的运行列表，按 ID 倒序。"""
    _require_workspace(workspace_id)
    _find_scoped(TASKS, workspace_id, task_id, "Agent 任务")
    rows = [
        run
        for run in RUNS
        if run["workspace_id"] == workspace_id and run.get("task_id") == task_id
    ]
    rows = sorted(rows, key=lambda item: int(item["id"]), reverse=True)
    return copy.deepcopy(rows)


# ---------------------------------------------------------------------------
# 审批接口
# ---------------------------------------------------------------------------


@router.get("/workspaces/{workspace_id}/agent/approvals")
def list_approvals(
    workspace_id: int,
    approval_status: str | None = "pending",
) -> list[dict[str, Any]]:
    """审批列表：默认只返回待审批记录，传 approval_status=all 可查看全部。"""
    _require_workspace(workspace_id)
    status_filter = (approval_status or "").lower()
    rows = [
        approval
        for approval in APPROVALS
        if approval["workspace_id"] == workspace_id
        and (status_filter in {"", "all"} or approval["status"] == status_filter)
    ]
    rows = sorted(rows, key=lambda item: int(item["id"]), reverse=True)
    return copy.deepcopy(rows)


@router.post("/workspaces/{workspace_id}/agent/approvals/{approval_id}/decision")
async def decide_approval(
    workspace_id: int,
    approval_id: int,
    request: Request,
) -> dict[str, Any]:
    """处理审批决策；通过后把任务与关联运行推进到终态。"""
    _require_workspace(workspace_id)
    data = await _read_request_payload(request)
    decision = _normalize_decision(data.get("decision"))
    if decision not in APPROVAL_DECISIONS:
        reject("不支持的审批决策，仅支持 approve / edit_and_approve / reject")

    approval = _find_scoped(APPROVALS, workspace_id, approval_id, "审批记录")
    now = ts()
    if _is_expired(approval.get("expires_at")):
        # 与真实后端一致：过期优先于重复决策判断，返回 409 + APPR_EXPIRED。
        if approval["status"] == "pending":
            approval["status"] = "expired"
            approval["decided_at"] = now
            approval["updated_at"] = now
            approval["note"] = "审批已超过有效期，未执行受控动作。"
            task = find_or_none(TASKS, approval["task_id"])
            if task is not None:
                task["status"] = "cancelled"
                task["cancelled_at"] = now
                task["finished_at"] = now
                task["updated_at"] = now
                _task_result_update(task, "审批超时失效，任务已取消。")
            run = find_or_none(RUNS, approval["run_id"])
            if run is not None:
                run["status"] = "cancelled"
                run["finished_at"] = now
                run["updated_at"] = now
        raise CodedHTTPException(
            status.HTTP_409_CONFLICT, "Approval has expired", code="APPR_EXPIRED"
        )
    if approval["status"] != "pending":
        raise CodedHTTPException(
            status.HTTP_409_CONFLICT,
            "Approval target is no longer awaiting review",
            code="APPR_ALREADY_DECIDED",
        )
    approval_task = find_or_none(TASKS, approval["task_id"])
    approval_run = find_or_none(RUNS, approval["run_id"])
    if (
        approval_task is not None
        and approval_task["status"] != "awaiting_approval"
    ) or (
        approval_run is not None
        and (
            approval_run["status"] != "awaiting_review"
            or approval_run.get("cancel_requested_at") is not None
        )
    ):
        raise CodedHTTPException(
            status.HTTP_409_CONFLICT,
            "Approval target is no longer awaiting review",
            code="APPR_ALREADY_DECIDED",
        )

    edited_output: dict[str, Any] | None = None
    edited_value = data.get("edited_output")
    if decision == "edit_and_approve":
        edited_output = _coerce_json_object(edited_value)
        if not edited_output:
            reject("「修改后通过」需要提供非空的 edited_output")
    elif edited_value not in (None, "", "null"):
        # 与真实后端一致：其他决策不接受 edited_output。
        reject("edited_output 只允许在 edit_and_approve 时提供")

    note = _text(data.get("note"))
    approval["status"] = "rejected" if decision == "reject" else "approved"
    approval["decided_by_user_id"] = USER_OWNER
    approval["decided_at"] = now
    approval["updated_at"] = now
    approval["note"] = note or (
        "审批驳回，受控动作未执行。" if decision == "reject" else "审批通过，允许执行受控动作。"
    )

    decision_payload = _dict_or_empty(data.get("decision_payload"))
    decision_payload["decision"] = decision
    if edited_output is not None:
        decision_payload["edited_output"] = copy.deepcopy(edited_output)
    if note:
        decision_payload["note"] = note
    approval["decision_payload"] = decision_payload

    task = find_or_none(TASKS, approval["task_id"])
    run = find_or_none(RUNS, approval["run_id"])

    if task is not None:
        task["updated_at"] = now
        if decision == "reject":
            task["status"] = "cancelled"
            task["cancelled_at"] = now
            task["finished_at"] = now
            task["error"] = "审批被驳回，任务已终止。"
            _task_result_update(
                task,
                "审批被驳回，任务已终止。",
                approval_id=approval_id,
                decision=decision,
            )
        else:
            task["status"] = "completed"
            task["finished_at"] = now
            task["cancelled_at"] = None
            task["error"] = None
            _task_result_update(
                task,
                "审批通过，结果已写入正式对象。",
                approval_id=approval_id,
                decision=decision,
                edited_output_applied=edited_output is not None,
            )

    if run is not None:
        run["updated_at"] = now
        run["finished_at"] = now
        run["current_agent"] = None
        if decision == "reject":
            run["status"] = "rejected"
            run["final_output"] = {
                "decision": "reject",
                "note": note,
                "approval_id": approval_id,
            }
            run["error"] = note or "审批驳回。"
            _append_run_event(
                run,
                "approval_rejected",
                agent_name="human_review_gate",
                operation_name="approval.decide",
                event_status="rejected",
                message=note or "审批已驳回，受控动作未执行。",
            )
        else:
            run["status"] = "completed"
            if edited_output is not None:
                run["draft_output"] = copy.deepcopy(edited_output)
            run["final_output"] = {
                "decision": decision,
                "approved_output": copy.deepcopy(
                    edited_output if edited_output is not None else run.get("draft_output", {})
                ),
                "approval_id": approval_id,
            }
            run["error"] = None
            _append_run_event(
                run,
                "approval_accepted",
                agent_name="human_review_gate",
                operation_name="approval.decide",
                event_status="completed",
                message="审批通过，结果已写入正式对象。",
            )

    _close_pending_approvals(approval.get("task_id"), except_id=approval_id)
    return copy.deepcopy(approval)


# ---------------------------------------------------------------------------
# 结构化记忆接口
# ---------------------------------------------------------------------------


@router.get("/workspaces/{workspace_id}/agent/memories")
def list_memories(
    workspace_id: int,
    include_inactive: bool = False,
) -> list[dict[str, Any]]:
    """记忆列表：默认只返回生效中的记录。"""
    _require_workspace(workspace_id)
    rows = [
        memory
        for memory in MEMORIES
        if memory["workspace_id"] == workspace_id
        and (include_inactive or memory["status"] == "active")
    ]
    rows = sorted(rows, key=lambda item: int(item["id"]), reverse=True)
    return copy.deepcopy(rows)


@router.post(
    "/workspaces/{workspace_id}/agent/memories",
    status_code=status.HTTP_201_CREATED,
)
def create_memory(
    workspace_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """创建一条已确认的结构化记忆，默认立即生效。"""
    _require_workspace(workspace_id)
    data = payload or {}

    scope_type = _text(data.get("scope_type")) or ""
    if scope_type not in MEMORY_SCOPE_TYPES:
        reject("scope_type 必须是 workspace / store / product / user")
    memory_key = _text(data.get("memory_key"))
    if memory_key is None:
        reject("memory_key 不能为空")
    content = _dict_or_empty(data.get("content"))
    if not content:
        reject("content 必须是非空 JSON 对象")

    source_type = _text(data.get("source_type")) or "user_confirmed"
    if source_type not in MEMORY_SOURCE_TYPES:
        reject("source_type 必须是 user_confirmed / approved_task / import")

    now = ts()
    memory = {
        "id": next_id(MEMORIES),
        "workspace_id": workspace_id,
        "created_by_user_id": USER_OWNER,
        "scope_type": scope_type,
        "scope_id": _text(data.get("scope_id")),
        "memory_key": memory_key,
        "schema_version": _text(data.get("schema_version")) or "1.0",
        "content": content,
        "source_type": source_type,
        "source_reference": _dict_or_empty(data.get("source_reference")),
        "status": "active",
        "effective_at": _text(data.get("effective_at")) or now,
        "expires_at": _text(data.get("expires_at")),
        "revoked_at": None,
        "created_at": now,
        "updated_at": now,
    }
    MEMORIES.append(memory)
    return copy.deepcopy(memory)


@router.post("/workspaces/{workspace_id}/agent/memories/{memory_id}/revoke")
def revoke_memory(workspace_id: int, memory_id: int) -> dict[str, Any]:
    """撤销一条结构化记忆；撤销后不再参与 Agent 上下文。"""
    _require_workspace(workspace_id)
    memory = _find_scoped(MEMORIES, workspace_id, memory_id, "记忆")
    if memory["status"] != "active":
        reject("只有生效中的记忆可以撤销", code=status.HTTP_409_CONFLICT)

    now = ts()
    memory["status"] = "revoked"
    memory["revoked_at"] = now
    memory["updated_at"] = now
    return copy.deepcopy(memory)


# ---------------------------------------------------------------------------
# 商品运行与运行详情接口
# ---------------------------------------------------------------------------


def runs_for_product(product_id: int) -> list[dict[str, Any]]:
    """返回指定商品的运行记录副本，供其它域按需复用。"""
    rows = [run for run in RUNS if run.get("product_id") == int(product_id)]
    rows = sorted(rows, key=lambda item: int(item["id"]), reverse=True)
    return copy.deepcopy(rows)


@router.get("/products/{product_id}/agent-runs")
def list_product_agent_runs(
    product_id: int,
    limit: int = Query(default=10, ge=1, le=50),
) -> list[dict[str, Any]]:
    """商品最近运行列表，按 ID 倒序。"""
    _require_product(product_id)
    return runs_for_product(product_id)[:limit]


@router.post(
    "/products/{product_id}/agent-runs",
    status_code=status.HTTP_202_ACCEPTED,
)
def create_product_agent_run(
    product_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """为商品创建一条排队中的运行；未指定工作流时使用商品诊断流。"""
    meta = _require_product(product_id)
    data = payload or {}
    workflow_key = _text(data.get("workflow_key")) or "product_diagnosis_flow"
    workflow = _workflow_or_none(workflow_key)
    if workflow is None:
        reject(f"工作流未注册：{workflow_key}", code=status.HTTP_422_UNPROCESSABLE_CONTENT)

    run_id = next_id(RUNS)
    scope = {"product_id": product_id, "store_id": meta.get("store_id")}
    run = _new_run(
        run_id=run_id,
        workspace_id=WORKSPACE_MAIN,
        task_id=None,
        product_id=product_id,
        workflow=workflow,
        scope=scope,
    )
    RUNS.append(run)
    return copy.deepcopy(run)


@router.get("/agent-runs/{run_id}")
def get_agent_run(run_id: int) -> dict[str, Any]:
    """运行详情，包含事件时间线与人工复核记录。"""
    return copy.deepcopy(find(RUNS, run_id, resource="Agent 运行"))


@router.post(
    "/agent-runs/{run_id}/review",
    status_code=status.HTTP_202_ACCEPTED,
)
def review_agent_run(
    run_id: int,
    payload: Annotated[dict[str, Any] | None, Body()] = None,
) -> dict[str, Any]:
    """人工复核运行草稿：通过、修改后通过或驳回。"""
    run = find(RUNS, run_id, resource="Agent 运行")
    if run["status"] not in {"awaiting_review", "running"}:
        reject("当前运行状态不允许复核", code=status.HTTP_409_CONFLICT)

    data = payload or {}
    decision = _normalize_decision(data.get("decision"))
    if decision not in APPROVAL_DECISIONS:
        reject("不支持的复核决策，仅支持 approve / edit_and_approve / reject")

    edited_output: dict[str, Any] | None = None
    if decision == "edit_and_approve":
        edited_output = _coerce_json_object(data.get("edited_output"))
        if (
            not edited_output
            or "diagnosis" not in edited_output
            or not isinstance(edited_output.get("creative_plans"), list)
        ):
            reject("「修改后通过」需要包含 diagnosis 与 creative_plans 的完整结构")
    elif data.get("edited_output") not in (None, "", "null"):
        reject("edited_output 只允许在 edit_and_approve 时提供")

    note = _text(data.get("note"))
    now = ts()
    run["finished_at"] = now
    run["updated_at"] = now
    run["current_agent"] = None

    review = _review(
        next_id(_all_reviews()),
        decision,
        note,
        now,
        edited_output=edited_output,
    )
    run.setdefault("reviews", []).append(review)

    task = find_or_none(TASKS, run.get("task_id"))
    if decision == "reject":
        run["status"] = "rejected"
        run["error"] = note or "人工复核驳回，未写入正式对象。"
        run["final_output"] = {"decision": "reject", "note": note}
        if task is not None:
            task["status"] = "cancelled"
            task["cancelled_at"] = now
            task["finished_at"] = now
            task["updated_at"] = now
            task["error"] = note or "人工复核驳回，任务终止。"
            _task_result_update(task, "人工复核驳回，任务终止。", reviewed_run_id=run_id)
        _append_run_event(
            run,
            "human_review_received",
            agent_name="human_review_gate",
            operation_name="interrupt.resume",
            event_status="rejected",
            message=note or "收到人工审核决定：reject。",
        )
    else:
        run["status"] = "completed"
        run["error"] = None
        if edited_output is not None:
            # 人工修改后的完整结构直接成为运行草稿与最终结果。
            run["draft_output"] = copy.deepcopy(edited_output)
        run["final_output"] = {
            "decision": decision,
            "approved_output": copy.deepcopy(
                run.get("draft_output", {}) if edited_output is None else edited_output
            ),
            "review_id": review["id"],
        }
        if task is not None:
            task["status"] = "completed"
            task["finished_at"] = now
            task["cancelled_at"] = None
            task["updated_at"] = now
            task["error"] = None
            _task_result_update(
                task,
                "人工复核通过，结果已写入正式对象。",
                reviewed_run_id=run_id,
                edited_output_applied=edited_output is not None,
            )
        _append_run_event(
            run,
            "human_review_received",
            agent_name="human_review_gate",
            operation_name="interrupt.resume",
            event_status="completed",
            message=note or "收到人工审核决定：approve。",
        )

    _close_pending_approvals(run.get("task_id"))
    return copy.deepcopy(run)
