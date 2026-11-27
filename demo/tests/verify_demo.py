"""演示后端验收脚本（不启动服务、不连接数据库）。

用法：
    cd demo/api
    python ../tests/verify_demo.py

检查四件事：
1. 演示后端的路由表与真实后端（demo/tests/expected_routes.txt）逐条一致；
2. 所有读接口返回 200 且关键字段齐全；
3. 代表性写接口能返回可演示的结果；
4. 响应里出现的每一个 /uploads/... 素材，磁盘上真实存在。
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
EXPECTED = ROOT / "tests" / "expected_routes.txt"
client = TestClient(app)

failures: list[str] = []
media_urls: set[str] = set()


def check(condition: bool, message: str) -> None:
    if not condition:
        failures.append(message)


def call(method: str, path: str, *, expect: int = 200, **kwargs: Any) -> Any:
    response = client.request(method, path, follow_redirects=False, **kwargs)
    check(
        response.status_code == expect,
        f"{method} {path} -> {response.status_code}（期望 {expect}）：{response.text[:300]}",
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


def require_keys(payload: dict[str, Any], keys: list[str], where: str) -> None:
    missing = [key for key in keys if key not in payload]
    check(not missing, f"{where} 缺少字段：{missing}")


# ---------------------------------------------------------------------------
# 1. 路由一致性
# ---------------------------------------------------------------------------
actual = set()
for path, operations in app.openapi()["paths"].items():
    for method in operations:
        if method.lower() in {"get", "post", "put", "patch", "delete"}:
            actual.add(f"{method.upper()} {path}")
expected = {line.strip() for line in EXPECTED.read_text(encoding="utf-8").splitlines() if line.strip()}
check(actual == expected, f"路由不一致：缺少 {sorted(expected - actual)}；多出 {sorted(actual - expected)}")

# ---------------------------------------------------------------------------
# 2. 读接口与响应契约
# ---------------------------------------------------------------------------
check(call("GET", "/health")["database"] == "disabled", "/health 未标记 database=disabled")

products = call("GET", "/api/v1/products")
check(isinstance(products, list) and len(products) >= 5, "商品列表数量不足")
require_keys(
    products[0],
    [
        "id", "store_id", "name", "platform", "category", "price", "cost",
        "target_audience", "selling_points", "product_url", "external_product_id",
        "platform_status", "images", "created_at", "updated_at",
    ],
    "Product",
)

for product in products:
    call("GET", f"/api/v1/products/{product['id']}")

detail = call("GET", "/api/v1/products/1")
require_keys(
    detail,
    [
        "skus", "platform_mappings", "competitors", "competitor_monitors",
        "creative_plans", "performance_records", "review_reports",
        "ad_recommendations", "ad_experiments", "promotion_links",
        "generated_assets", "diagnoses", "generation_jobs", "public_link_parse_tasks",
    ],
    "ProductDetail",
)
require_keys(detail["skus"][0], ["inventory_item", "inventory_movements"], "ProductSku")
check(len(detail["generated_assets"]) >= 2, "商品 1 素材不足")
check(len(detail["creative_plans"]) >= 2, "商品 1 创意方案不足")

dashboard = call("GET", "/api/v1/products/1/ad-experiments/dashboard")
require_keys(
    dashboard,
    ["product_id", "total_experiments", "active_experiments", "measured_experiments",
     "total_spend", "total_revenue", "overall_roi", "best_experiment", "rows"],
    "AdExperimentDashboard",
)

stores = call("GET", "/api/v1/stores")
check(len(stores) >= 3, "店铺数量不足")
require_keys(stores[0], ["platform_accounts", "owner_name", "status"], "Store")
call("GET", "/api/v1/stores/1")
summary = call("GET", "/api/v1/stores/1/inventory-summary")
require_keys(summary, ["store_id", "sku_count", "total_quantity", "rows"], "StoreInventorySummary")
call("GET", "/api/v1/stores/1/inventory-movements")
call("POST", "/api/v1/stores/1/inventory-advice", expect=200)

users = call("GET", "/api/v1/users")
check(len(users) == 3, "演示用户数量应为 3")
settings = call("GET", "/api/v1/model-settings")
require_keys(settings, ["text", "image", "video"], "ModelSettings")

workspaces = call("GET", "/api/v1/workspaces")
check(len(workspaces) >= 2, "工作区数量不足")
require_keys(workspaces[0], ["workspace", "membership"], "WorkspaceAccess")

catalog = call("GET", "/api/v1/workspaces/1/agent/catalog")
require_keys(catalog, ["coordinator", "agents", "workflows"], "AgentCatalog")
check(len(catalog["agents"]) == 8, "专业 Agent 数量应为 8")
check(len(catalog["workflows"]) == 7, "工作流数量应为 7")

tasks = call("GET", "/api/v1/workspaces/1/agent/tasks")
require_keys(tasks[0], ["workspace_id", "workflow_key", "status", "risk_level"], "AgentTask")
call("GET", "/api/v1/workspaces/1/agent/tasks/101")
call("GET", "/api/v1/workspaces/1/agent/tasks/101/runs")

approvals = call("GET", "/api/v1/workspaces/1/agent/approvals")
check(len(approvals) >= 1, "待审批列表为空")
require_keys(approvals[0], ["task_id", "run_id", "action_key", "request_payload", "expires_at"], "AgentApproval")

memories = call("GET", "/api/v1/workspaces/1/agent/memories")
check(len(memories) >= 4, "记忆数量不足")
require_keys(memories[0], ["scope_type", "memory_key", "content", "status"], "AgentMemory")

conversations = call("GET", "/api/v1/workspaces/1/agent/conversations")
check(isinstance(conversations, list), "会话列表格式错误")

runs = call("GET", "/api/v1/products/1/agent-runs")
check(len(runs) >= 1, "商品 1 没有 Agent 运行记录")
require_keys(runs[0], ["thread_id", "workflow_key", "status", "draft_output", "events", "reviews"], "AgentRun")
call("GET", "/api/v1/agent-runs/301")

redirect = call("GET", "/api/v1/links/r/demo-oat", expect=307)
check(redirect.headers.get("location", "").startswith("https://"), "短链未返回落地页跳转")

for name in ("products", "sku-inventory", "performance-records", "field-mapping"):
    response = client.get(f"/api/v1/workspace/templates/{name}.csv")
    check(response.status_code == 200, f"模板 {name}.csv 下载失败")
    check(response.content.startswith(b"\xef\xbb\xbf"), f"模板 {name}.csv 缺少 UTF-8 BOM")

# ---------------------------------------------------------------------------
# 3. 写接口
# ---------------------------------------------------------------------------
auth = call("POST", "/api/v1/auth/login", json={"email": "owner@demo.local", "password": "demo123456"})
require_keys(auth, ["access_token", "token_type", "user"], "AuthToken")
call("GET", "/api/v1/auth/me")

call("POST", "/api/v1/model-settings/test", json={"target": "text"})
call("PATCH", "/api/v1/model-settings", json={"text": {"model": "deepseek-chat-demo"}})
call("POST", "/api/v1/workspace/demo-data", expect=201)

csv_text = "商品名称,平台\n演示导入商品,抖音\n"
preview = call(
    "POST", "/api/v1/workspace/imports/products", json={"csv_text": csv_text, "commit": False}
)
require_keys(preview, ["commit", "total_rows", "valid_rows", "created_count", "error_count", "rows"], "ProductImportResult")

created_product = call(
    "POST", "/api/v1/products",
    expect=201,
    json={"name": "演示新建商品", "platform": "douyin", "price": "19.90", "store_id": 1,
          "selling_points": ["演示"], "images": []},
)
check("id" in created_product, "新建商品未返回 id")
call("PATCH", f"/api/v1/products/{created_product['id']}", json={"name": "演示新建商品（已改名）"})
call(
    "POST", f"/api/v1/products/{created_product['id']}/skus",
    expect=201,
    json={"sku_code": "DEMO-SKU", "name": "演示 SKU", "price": "19.90", "cost": "8.00"},
)

call("POST", "/api/v1/stores", expect=201, json={"name": "演示新店", "platform": "jd", "status": "active"})
call("POST", "/api/v1/users", expect=201, json={"email": "new@demo.local", "display_name": "新同事", "role": "operator"})

call(
    "POST", "/api/v1/workspaces/1/agent/tasks",
    expect=201,
    json={"intent": "检查低糖燕麦饼干的库存与投放风险", "workflow_key": "inventory_risk_flow",
          "context_scope": {"product_id": 1}},
)
pending = next((row for row in approvals if row["status"] == "pending"), None)
check(pending is not None, "没有可用于演示的待审批记录")
if pending:
    call(
        "POST", f"/api/v1/workspaces/1/agent/approvals/{pending['id']}/decision",
        json={"decision": "approve", "note": "演示验收通过"},
    )
call(
    "POST", "/api/v1/workspaces/1/agent/memories",
    expect=201,
    json={"memory_key": "demo_note", "scope_type": "workspace", "content": {"note": "演示记忆"}},
)
cancelable = next(
    (row for row in tasks if row["status"] in {"queued", "running", "awaiting_approval"}),
    None,
)
check(cancelable is not None, "没有可取消的演示任务")
if cancelable:
    call("POST", f"/api/v1/workspaces/1/agent/tasks/{cancelable['id']}/cancel")

call("POST", "/api/v1/products/1/diagnoses/generate", expect=201)
call("POST", "/api/v1/products/1/creative-plans/main-images/generate", expect=201)
call("POST", "/api/v1/products/1/creative-plans/video-scripts/generate", expect=201)
call("POST", "/api/v1/products/1/ad-recommendations/generate", expect=201)
call("POST", "/api/v1/products/1/ad-experiments/generate", expect=201)
call("POST", "/api/v1/products/1/promotion-links/generate", expect=201)
call("POST", "/api/v1/products/1/assets/sync")
call("POST", "/api/v1/products/1/review-reports/generate", expect=201)
call(
    "POST", "/api/v1/products/1/performance-records",
    expect=201,
    json={"period_start": "2026-11-01", "period_end": "2026-11-07", "impressions": 10000,
          "clicks": 400, "conversions": 40, "spend": "800.00", "revenue": "3200.00"},
)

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
    "agent_tasks": len(tasks),
    "agent_runs": len(runs),
    "status": "ok",
}, ensure_ascii=False, indent=2))
