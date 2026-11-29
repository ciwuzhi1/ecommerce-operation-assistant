"""AI 运营指挥中心指令接口自检（不启动服务、不连接网络）。

用法：
    cd demo/api
    python ../tests/verify_copilot.py

覆盖：
1. 预置接口返回 6 条指令、7 个工作流、8 个专业 Agent 与正确统计；
2. 6 条预置各执行一次，路由、步骤、审批状态与风险等级符合契约；
3. 非预置指令使用加权得分动态计算置信度与命中信号文案；
4. 全店巡检支持 store_id 覆盖店铺名；
5. 所有素材地址以 /uploads/ 开头且磁盘文件存在；
6. 指令路由未进入 OpenAPI 的 88 条基线；
7. 错误输入返回 400 / 404 且文案为中文。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

ASSETS = ROOT / "api" / "assets" / "uploads"
client = TestClient(app)

failures: list[str] = []
checks = 0


def check(condition: bool, message: str) -> None:
    global checks
    checks += 1
    if not condition:
        failures.append(message)


def _check_media(payload: dict[str, Any], preset_id: str) -> None:
    artifacts = payload["artifacts"]
    check(
        len(artifacts["images"]) <= 4,
        f"{preset_id}: 图片超过前端网格上限 4 张",
    )
    for kind in ("images", "videos"):
        for item in artifacts[kind]:
            url = item["url"]
            check(
                url.startswith("/uploads/"),
                f"{preset_id}: {kind} 地址未以 /uploads/ 开头：{url}",
            )
            relative = url.removeprefix("/uploads/")
            check(
                (ASSETS / relative).is_file(),
                f"{preset_id}: 素材文件不存在：{url}",
            )
            check(
                "保温杯" not in item["title"] and "面膜" not in item["title"],
                f"{preset_id}: 素材标题与真实画面不符：{item['title']}",
            )


def _check_steps(payload: dict[str, Any], preset_id: str, workflow_key: str) -> None:
    steps = payload["steps"]
    check(len(steps) >= 4, f"{preset_id}: steps 少于 4 条")
    check(steps[0]["type"] == "route", f"{preset_id}: 首步不是 route")
    check(
        any(step["type"] == "quality" for step in steps),
        f"{preset_id}: 缺少 quality 步骤",
    )
    check(
        all(700 <= int(step["duration_ms"]) <= 2400 for step in steps),
        f"{preset_id}: 存在不在 700~2400ms 区间的步骤",
    )
    check(
        [step["id"] for step in steps] == list(range(1, len(steps) + 1)),
        f"{preset_id}: step id 未从 1 连续递增",
    )
    if workflow_key == "full_ops_review_flow":
        check(
            any(step["type"] == "media" for step in steps),
            f"{preset_id}: 全店巡检缺少 media 步骤",
        )


def main() -> int:
    presets_response = client.get("/api/v1/demo/copilot/presets")
    check(presets_response.status_code == 200, "GET /presets 未返回 200")
    presets_data: dict[str, Any] = presets_response.json()

    check(presets_data.get("mode") == "demo", "预置响应 mode 不是 demo")
    presets = presets_data.get("presets", [])
    workflows = presets_data.get("workflows", [])
    agents = presets_data.get("agents", [])
    stats = presets_data.get("stats", {})

    check(len(presets) == 6, f"预置指令数量不是 6：{len(presets)}")
    check(len(workflows) == 7, f"工作流数量不是 7：{len(workflows)}")
    check(len(agents) == 8, f"专业 Agent 数量不是 8：{len(agents)}")
    check(
        stats
        == {"workflows": 7, "agents": 8, "tools": 16, "routes": 88, "assets": 13},
        f"stats 不符合契约：{stats}",
    )

    expected_workflows = {
        "diagnosis-oat": "product_diagnosis_flow",
        "creative-coffee": "creative_production_flow",
        "inventory-cup": "inventory_risk_flow",
        "growth-mask": "growth_experiment_flow",
        "competitor-earbuds": "competitor_intelligence_flow",
        "fullstore-douyin": "full_ops_review_flow",
    }
    preset_map = {preset["id"]: preset for preset in presets}
    check(set(preset_map) == set(expected_workflows), "预置 id 集合不符合契约")

    expected_media = {
        "diagnosis-oat": (2, 1),
        "creative-coffee": (1, 1),
        "inventory-cup": (0, 0),
        "growth-mask": (0, 0),
        "competitor-earbuds": (0, 0),
        "fullstore-douyin": (4, 1),
    }
    expected_confidence = {
        "diagnosis-oat": 0.94,
        "creative-coffee": 0.96,
        "inventory-cup": 0.91,
        "growth-mask": 0.89,
        "competitor-earbuds": 0.93,
        "fullstore-douyin": 0.87,
    }

    run_ids: set[int] = set()
    for preset_id, workflow_key in expected_workflows.items():
        preset = preset_map[preset_id]
        check(
            preset["workflow_key"] == workflow_key,
            f"{preset_id}: 工作流不是 {workflow_key}",
        )
        body: dict[str, Any] = {"message": preset["intent"], "preset_id": preset_id}
        response = client.post("/api/v1/demo/copilot/run", json=body)
        check(response.status_code == 200, f"{preset_id}: run 未返回 200")
        payload: dict[str, Any] = response.json()

        check(payload.get("mode") == "demo", f"{preset_id}: run mode 不是 demo")
        check(payload.get("message") == preset["intent"], f"{preset_id}: message 未回显")
        check(payload.get("intent") == preset["intent"], f"{preset_id}: intent 未回显")
        check(payload["route"]["workflow_key"] == workflow_key, f"{preset_id}: 路由错误")
        check(payload["route"]["risk_level"] in {"R0", "R1", "R2", "R3"}, f"{preset_id}: 风险等级非法")
        check(payload["route"]["workflow_version"] == "1.0.0", f"{preset_id}: 工作流版本错误")
        check(
            payload["route"]["confidence"] == expected_confidence[preset_id],
            f"{preset_id}: 预置置信度应为固定高置信度 {expected_confidence[preset_id]}",
        )
        check(
            bool(payload["route"]["reason"]),
            f"{preset_id}: 预置路由原因不应为空",
        )

        run_id = int(payload["run_id"])
        check(run_id >= 9001, f"{preset_id}: run_id 小于 9001")
        check(run_id not in run_ids, f"{preset_id}: run_id 重复：{run_id}")
        run_ids.add(run_id)

        _check_steps(payload, preset_id, workflow_key)
        _check_media(payload, preset_id)

        approval = payload["approval"]
        risk_level = payload["route"]["risk_level"]
        if risk_level == "R1":
            check(approval["required"] is False, f"{preset_id}: R1 却要求审批")
            check(approval["changes"] == [], f"{preset_id}: R1 approval.changes 非空")
            check(
                approval["title"] == "本次执行无需人工审批",
                f"{preset_id}: R1 approval.title 错误",
            )
            check(
                any(
                    step["type"] == "complete" and step["status"] == "completed"
                    for step in payload["steps"]
                ),
                f"{preset_id}: R1 缺少 completed 的 complete 步骤",
            )
        else:
            check(approval["required"] is True, f"{preset_id}: R2 未要求审批")
            check(
                len(approval["changes"]) > 0,
                f"{preset_id}: R2 approval.changes 为空",
            )
            check(
                any(
                    step["type"] == "approval" and step["status"] == "pending"
                    for step in payload["steps"]
                ),
                f"{preset_id}: R2 缺少 pending 的 approval 步骤",
            )

        check(len(payload["insights"]) == 3, f"{preset_id}: insights 不是 3 条")
        check(
            3 <= len(payload["metrics"]) <= 4,
            f"{preset_id}: metrics 不在 3~4 条",
        )
        check(
            2 <= len(payload["artifacts"]["deliverables"]) <= 4,
            f"{preset_id}: deliverables 不在 2~4 条",
        )
        check(len(payload["actions"]) == 3, f"{preset_id}: actions 不是 3 条")
        check(
            all(item["passed"] is True for item in payload["quality"]["checks"]),
            f"{preset_id}: 质量检查存在未通过项",
        )

        expected_images, expected_videos = expected_media[preset_id]
        check(
            len(payload["artifacts"]["images"]) == expected_images,
            f"{preset_id}: 图片数量不是 {expected_images}",
        )
        check(
            len(payload["artifacts"]["videos"]) == expected_videos,
            f"{preset_id}: 视频数量不是 {expected_videos}",
        )

        if preset_id == "fullstore-douyin":
            check(payload["product"] is None, f"{preset_id}: 全店指令 product 应为 null")
            check(
                "抖音旗舰店" in payload["approval"]["summary"],
                f"{preset_id}: 默认店铺名不是抖音旗舰店",
            )
        else:
            check(
                payload["product"]["id"] == preset["product_id"],
                f"{preset_id}: product.id 错误",
            )
            if expected_images == 0:
                check(
                    payload["product"]["image"] == "",
                    f"{preset_id}: 无匹配素材时 product.image 应为空字符串",
                )

    # 未命中预置时按关键词路由，并默认商品 1。
    fallback = client.post(
        "/api/v1/demo/copilot/run", json={"message": "帮我看看最近转化下滑的原因"}
    )
    check(fallback.status_code == 200, "无预置路由未返回 200")
    check(
        fallback.json()["route"]["workflow_key"] == "product_diagnosis_flow",
        "无预置路由未落到商品诊断工作流",
    )
    check(fallback.json()["product"]["id"] == 1, "无法识别商品时未默认商品 1")
    check(
        fallback.json()["route"]["confidence"] == 0.82,
        "非预置路由未按得分计算置信度",
    )
    check(
        "转化" in fallback.json()["route"]["reason"],
        "非预置路由原因未包含命中信号",
    )

    scored = client.post(
        "/api/v1/demo/copilot/run", json={"message": "检查一下库存和补货"}
    )
    check(scored.status_code == 200, "加权路由请求未返回 200")
    check(
        scored.json()["route"]["workflow_key"] == "inventory_risk_flow",
        "加权路由未匹配库存风险巡检",
    )
    check(
        scored.json()["route"]["confidence"] == 0.90,
        "加权路由置信度计算错误",
    )
    check(
        scored.json()["route"]["reason"] == "识别到『库存、补货』等信号，匹配库存风险巡检工作流。",
        "加权路由原因文案错误",
    )

    zero_hit = client.post("/api/v1/demo/copilot/run", json={"message": "早上好"})
    check(zero_hit.status_code == 200, "零命中请求未返回 200")
    check(
        zero_hit.json()["route"]["confidence"] == 0.62,
        "零命中置信度应为 0.62",
    )
    check(
        zero_hit.json()["route"]["workflow_key"] == "product_diagnosis_flow",
        "零命中未兜底商品诊断",
    )

    # 全店巡检按 store_id 取店铺名；未知店铺 404。
    store_override = client.post(
        "/api/v1/demo/copilot/run",
        json={
            "message": "对店铺做一次全店巡检",
            "preset_id": "fullstore-douyin",
            "store_id": 2,
        },
    )
    check(store_override.status_code == 200, "store_id 覆盖请求未返回 200")
    check(
        "天猫旗舰店" in store_override.json()["approval"]["summary"],
        "store_id 未覆盖全店巡检店铺名",
    )
    unknown_store = client.post(
        "/api/v1/demo/copilot/run",
        json={"message": "全店巡检", "store_id": 999},
    )
    check(unknown_store.status_code == 404, "未知店铺未返回 404")

    # 错误输入：空指令 400、未知预置 404、未知商品 404。
    empty = client.post("/api/v1/demo/copilot/run", json={"message": "   "})
    check(empty.status_code == 400, "空 message 未返回 400")
    check(empty.json().get("detail") == "请先描述你的运营目标", "空 message 文案错误")

    unknown_preset = client.post(
        "/api/v1/demo/copilot/run",
        json={"message": "随便看看", "preset_id": "not-exists"},
    )
    check(unknown_preset.status_code == 404, "未知预置未返回 404")

    unknown_product = client.post(
        "/api/v1/demo/copilot/run",
        json={"message": "看看这个商品", "product_id": 999},
    )
    check(unknown_product.status_code == 404, "未知商品未返回 404")

    paths = app.openapi().get("paths", {})
    check(
        "/api/v1/demo/copilot/run" not in paths,
        "指令 run 路由不应进入 OpenAPI",
    )
    check(
        "/api/v1/demo/copilot/presets" not in paths,
        "指令 presets 路由不应进入 OpenAPI",
    )

    result = {
        "status": "ok" if not failures else "failed",
        "presets": len(presets),
        "workflows": len(workflows),
        "checks": checks,
        "failures": failures,
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
