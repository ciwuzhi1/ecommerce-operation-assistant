"""Copilot 单句指令路由矩阵测试（现场演示自然语言入口）。

用途：
    逐条向 `POST /api/v1/demo/copilot/run` 发送 30 条用户口吻的中文指令，
    对照预期工作流，输出实际路由、置信度和命中情况，并给出 JSON 汇总。

用法：
    # 在仓库根目录执行
    python demo/tests/copilot_routing_matrix.py

    # 指定地址（默认 http://127.0.0.1:8021）
    python demo/tests/copilot_routing_matrix.py --url http://127.0.0.1:8021

退出码：
    0  全部命中
    1  存在未命中或单条请求失败
    2  后端不可用（/health 不通，或 run 接口不存在）

依赖：仅标准库（urllib / json / argparse），不启动、不构建 Docker。
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Final

DEFAULT_URL: Final[str] = "http://127.0.0.1:8021"
HEALTH_PATH: Final[str] = "/health"
RUN_PATH: Final[str] = "/api/v1/demo/copilot/run"
DEFAULT_TIMEOUT: Final[float] = 10.0

WORKFLOW_KEYS: Final[tuple[str, ...]] = (
    "product_diagnosis_flow",
    "creative_production_flow",
    "inventory_risk_flow",
    "growth_experiment_flow",
    "operations_review_flow",
    "competitor_intelligence_flow",
    "full_ops_review_flow",
)


@dataclass(frozen=True)
class Instruction:
    """一条待验证的自然语言指令。

    product_id / store_id 至少提供一个；接口按商品域或店铺域执行对应指令。
    """

    message: str
    expected_workflow: str
    product_id: int | None = None
    store_id: int | None = None

    def context_label(self) -> str:
        parts: list[str] = []
        if self.product_id is not None:
            parts.append(f"p{self.product_id}")
        if self.store_id is not None:
            parts.append(f"s{self.store_id}")
        return "+".join(parts) if parts else "-"


# 30 条指令覆盖 7 条工作流，混合口语、省略、跨意图和无商品词的泛指令。
# 预期工作流按“用户最终想要的主要动作”标注；跨意图的优先级见同名 .md 文档。
MATRIX: Final[tuple[Instruction, ...]] = (
    # --- 商品诊断与优化（5）---
    Instruction("这款燕麦饼干最近转化不行，帮我看看问题出在哪", "product_diagnosis_flow", product_id=1),
    Instruction("咖啡卖得没以前好了，帮我做个诊断", "product_diagnosis_flow", product_id=2),
    Instruction("这个杯子的详情页总觉得差点意思，你分析一下", "product_diagnosis_flow", product_id=3),
    Instruction("这款点击率低，是不是图有问题？帮我分析下", "product_diagnosis_flow", product_id=3),
    Instruction("我这款面膜评价一般，你给看看还能怎么优化", "product_diagnosis_flow", product_id=4),
    # --- 创意与素材生产（4）---
    Instruction("把这款燕麦饼干的主图重新做一版，要突出低糖", "creative_production_flow", product_id=1),
    Instruction("给我出三条短视频脚本，讲讲这个咖啡的口感", "creative_production_flow", product_id=2),
    Instruction("这套素材太旧了，帮我重新生成图片和视频", "creative_production_flow", product_id=3),
    Instruction("新品要上了，给我准备一套主图和详情页文案", "creative_production_flow", product_id=5),
    # --- 库存风险巡检（5）---
    Instruction("仓库里这款咖啡还剩多少？会不会断货", "inventory_risk_flow", product_id=2),
    Instruction("燕麦饼干最近压货有点多，帮我看看库存风险", "inventory_risk_flow", product_id=1),
    Instruction("杯子快没货了，要不要补一下", "inventory_risk_flow", product_id=3),
    Instruction("帮我把全店库存盘一遍，哪些要补哪些要清", "inventory_risk_flow", store_id=1),
    Instruction("这个面膜的库存周转是不是太慢了", "inventory_risk_flow", product_id=4),
    # --- 投放实验闭环（5）---
    Instruction("给咖啡开个投放计划，先小额试试", "growth_experiment_flow", product_id=2),
    Instruction("这款燕麦饼干的广告 ROI 太低了，帮我调一下", "growth_experiment_flow", product_id=1),
    Instruction("我想测一下新主图对点击率有没有帮助，做个投放实验", "growth_experiment_flow", product_id=3),
    Instruction("帮这款杯子生成推广链接，再给个出价建议", "growth_experiment_flow", product_id=3),
    Instruction("这款咖啡最近卖不动，帮我看看图和投放", "growth_experiment_flow", product_id=2),
    # --- 周期经营复盘（4）---
    Instruction("帮我看下这个月店铺经营情况，做个复盘", "operations_review_flow", store_id=1),
    Instruction("上周的销售数据怎么样？给我一份经营分析", "operations_review_flow", store_id=1),
    Instruction("月底了，帮我总结下这个月卖得咋样", "operations_review_flow", product_id=2),
    Instruction("把最近 30 天的投放和销售一起复盘下", "operations_review_flow", store_id=1),
    # --- 竞品持续监控（3）---
    Instruction("盯着点隔壁那家竞品，他们最近降价了", "competitor_intelligence_flow", product_id=1),
    Instruction("帮我看看同类目对手最近上了什么新品", "competitor_intelligence_flow", store_id=1),
    Instruction("竞品的主图换了，帮我监控一下他们的变化", "competitor_intelligence_flow", product_id=2),
    # --- 全店运营巡检（4）---
    Instruction("帮我做一次全店巡检，看看哪里有问题", "full_ops_review_flow", store_id=1),
    Instruction("店里最近整体不太对劲，你全面检查一下", "full_ops_review_flow", store_id=1),
    Instruction("把所有商品都过一遍，给我一份运营体检报告", "full_ops_review_flow", store_id=1),
    Instruction("这个店从商品到库存到投放，帮我整体盘一盘", "full_ops_review_flow", store_id=1),
)


class BackendUnavailable(RuntimeError):
    """健康检查失败或连接中断：属于环境问题，退出码 2。"""


class EndpointMissing(RuntimeError):
    """run 接口不存在：说明后端版本不对，退出码 2。"""


class RequestFailed(RuntimeError):
    """单条请求返回非 2xx：记录为该条失败，不中止整轮。"""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(f"HTTP {status_code}: {detail}")
        self.status_code = status_code
        self.detail = detail


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


def _normalize_url(raw: str) -> str:
    value = raw.strip().rstrip("/")
    if not value:
        raise ValueError("--url 不能为空")
    if not value.startswith(("http://", "https://")):
        raise ValueError(f"--url 必须以 http:// 或 https:// 开头：{raw}")
    return value


def _decode_body(raw: bytes) -> str:
    return raw.decode("utf-8", errors="replace").strip()


def _read_http_error(exc: urllib.error.HTTPError) -> str:
    try:
        return _decode_body(exc.read())
    except OSError:
        return ""
    finally:
        exc.close()


def check_health(base_url: str, timeout: float) -> tuple[bool, str]:
    """访问 /health；只有 2xx 才视为后端已就绪。"""
    url = f"{base_url}{HEALTH_PATH}"
    request = urllib.request.Request(url, method="GET", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if 200 <= response.status < 300:
                return True, f"HTTP {response.status}"
            return False, f"HTTP {response.status}"
    except urllib.error.HTTPError as exc:
        detail = _read_http_error(exc)
        return False, f"HTTP {exc.code}" + (f"：{detail[:200]}" if detail else "")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return False, str(exc)


def _post_run(base_url: str, instruction: Instruction, timeout: float) -> dict[str, Any]:
    body: dict[str, Any] = {"message": instruction.message}
    if instruction.product_id is not None:
        body["product_id"] = instruction.product_id
    if instruction.store_id is not None:
        body["store_id"] = instruction.store_id

    request = urllib.request.Request(
        f"{base_url}{RUN_PATH}",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = _read_http_error(exc)
        if exc.code in (404, 405):
            raise EndpointMissing(
                f"{RUN_PATH} 不存在（HTTP {exc.code}）。后端可能仍是旧版本，"
                f"或 --url 指向了没有 Copilot 路由的服务。响应：{detail[:200]}"
            ) from exc
        raise RequestFailed(exc.code, detail[:300]) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise BackendUnavailable(f"请求 {RUN_PATH} 失败：{exc}") from exc

    text = _decode_body(raw)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RequestFailed(200, f"响应不是合法 JSON：{text[:200]}") from exc
    if not isinstance(payload, dict):
        raise RequestFailed(200, f"响应顶层不是 JSON 对象：{text[:200]}")
    return payload


# ---------------------------------------------------------------------------
# 结果解析与展示
# ---------------------------------------------------------------------------


def _extract_route(payload: dict[str, Any]) -> tuple[str | None, Any]:
    """兼容 route 嵌套与顶层字段，返回 (workflow_key, confidence)。"""
    route = payload.get("route")
    route_dict = route if isinstance(route, dict) else {}
    workflow_key = route_dict.get("workflow_key")
    if workflow_key is None:
        workflow_key = payload.get("workflow_key")
    confidence = route_dict.get("confidence")
    if confidence is None:
        confidence = payload.get("confidence")
    if isinstance(workflow_key, str):
        workflow_key = workflow_key.strip() or None
    return (str(workflow_key) if workflow_key is not None else None, confidence)


def _format_confidence(value: Any) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number <= 1.0:
        return f"{number:.2f}"
    return f"{number:.1f}"


def _char_width(char: str) -> int:
    return 2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1


def _display_width(text: str) -> int:
    return sum(_char_width(char) for char in text)


def _truncate(text: str, limit: int) -> str:
    if _display_width(text) <= limit:
        return text
    result: list[str] = []
    width = 0
    for char in text:
        char_width = _char_width(char)
        if width + char_width > limit - 1:
            break
        result.append(char)
        width += char_width
    return "".join(result) + "…"


def _cell(text: str, width: int) -> str:
    return text + " " * max(0, width - _display_width(text))


def _print_table(rows: list[dict[str, Any]]) -> None:
    columns: tuple[tuple[str, int], ...] = (
        ("#", 3),
        ("指令", 38),
        ("预期工作流", 28),
        ("实际工作流", 28),
        ("置信度", 8),
        ("结果", 6),
    )
    header = "  ".join(_cell(name, width) for name, width in columns)
    print(header)
    print("-" * _display_width(header))
    for row in rows:
        cells = (
            _cell(str(row["index"]), 3),
            _cell(_truncate(row["message"], 38), 38),
            _cell(row["expected_workflow"], 28),
            _cell(row["actual_workflow"], 28),
            _cell(row["confidence"], 8),
            _cell(row["result"], 6),
        )
        print("  ".join(cells))


def _build_result(
    index: int,
    instruction: Instruction,
    actual_workflow: str | None,
    confidence: Any,
    error: str | None,
) -> dict[str, Any]:
    if error is not None:
        result = "错误"
    elif actual_workflow == instruction.expected_workflow:
        result = "命中"
    else:
        result = "未中"
    return {
        "index": index,
        "message": instruction.message,
        "expected_workflow": instruction.expected_workflow,
        "actual_workflow": actual_workflow or "—",
        "confidence": _format_confidence(confidence),
        "result": result,
        "context": instruction.context_label(),
        "error": error,
    }


def _validate_matrix() -> None:
    if len(MATRIX) != 30:
        raise ValueError(f"矩阵应为 30 条，当前 {len(MATRIX)} 条")
    if len({item.message for item in MATRIX}) != len(MATRIX):
        raise ValueError("矩阵中存在重复指令")
    covered = {item.expected_workflow for item in MATRIX}
    if covered != set(WORKFLOW_KEYS):
        missing = set(WORKFLOW_KEYS) - covered
        unknown = covered - set(WORKFLOW_KEYS)
        raise ValueError(f"工作流覆盖不完整：缺少 {sorted(missing)}，未知 {sorted(unknown)}")
    for index, item in enumerate(MATRIX, start=1):
        if item.product_id is None and item.store_id is None:
            raise ValueError(f"第 {index} 条既没有 product_id 也没有 store_id")
        if item.expected_workflow not in WORKFLOW_KEYS:
            raise ValueError(f"第 {index} 条预期工作流未注册：{item.expected_workflow}")


def _unavailable_message(base_url: str, detail: str) -> None:
    print("[不可用] 演示后端健康检查失败，未执行路由矩阵。")
    print(f"  健康检查：{base_url}{HEALTH_PATH}")
    print(f"  失败原因：{detail}")
    print("")
    print("请先启动 8021 演示后端；本脚本不会启动或构建 Docker。")
    print("提示：8020 可能是旧代码，通常没有 /api/v1/demo/copilot/run，")
    print("      不要用 8020 的 404 结果判定路由准确率。")
    print("部署完成后重试：python demo/tests/copilot_routing_matrix.py")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Copilot 自然语言路由矩阵测试")
    parser.add_argument("--url", default=DEFAULT_URL, help=f"演示 API 基地址（默认 {DEFAULT_URL}）")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="单次请求超时秒数")
    args = parser.parse_args(argv)

    try:
        base_url = _normalize_url(args.url)
    except ValueError as exc:
        print(f"[参数错误] {exc}", file=sys.stderr)
        return 2

    try:
        _validate_matrix()
    except ValueError as exc:
        print(f"[矩阵错误] {exc}", file=sys.stderr)
        return 2

    healthy, health_detail = check_health(base_url, args.timeout)
    if not healthy:
        _unavailable_message(base_url, health_detail)
        return 2

    print(f"后端健康检查通过：{base_url}{HEALTH_PATH}（{health_detail}）")
    print(f"开始执行 {len(MATRIX)} 条指令，接口 {base_url}{RUN_PATH}")
    print("")

    rows: list[dict[str, Any]] = []
    misses: list[dict[str, Any]] = []
    matched = 0

    for index, instruction in enumerate(MATRIX, start=1):
        try:
            payload = _post_run(base_url, instruction, args.timeout)
        except EndpointMissing as exc:
            print("")
            print(f"[不可用] {exc}")
            print("请部署包含 Copilot 路由的新版演示后端后重试。")
            return 2
        except BackendUnavailable as exc:
            print("")
            print(f"[不可用] {exc}")
            return 2
        except RequestFailed as exc:
            row = _build_result(index, instruction, None, None, f"HTTP {exc.status_code}: {exc.detail}")
            rows.append(row)
            misses.append(
                {
                    "index": index,
                    "message": instruction.message,
                    "context": instruction.context_label(),
                    "expected_workflow": instruction.expected_workflow,
                    "actual_workflow": "—",
                    "confidence": "—",
                    "reason": "request_failed",
                    "error": f"HTTP {exc.status_code}: {exc.detail}",
                }
            )
            continue

        actual_workflow, confidence = _extract_route(payload)
        error = None if actual_workflow is not None else "响应缺少 route.workflow_key"
        row = _build_result(index, instruction, actual_workflow, confidence, error)
        rows.append(row)

        if row["result"] == "命中":
            matched += 1
        else:
            misses.append(
                {
                    "index": index,
                    "message": instruction.message,
                    "context": instruction.context_label(),
                    "expected_workflow": instruction.expected_workflow,
                    "actual_workflow": row["actual_workflow"],
                    "confidence": row["confidence"],
                    "reason": "missing_route" if error else "workflow_mismatch",
                    "error": error,
                }
            )

    _print_table(rows)

    accuracy = (matched / len(MATRIX) * 100) if MATRIX else 0.0
    summary = {
        "accuracy": f"{accuracy:.1f}%",
        "total": len(MATRIX),
        "matched": matched,
        "misses": misses,
    }

    print("")
    print(f"命中 {matched}/{len(MATRIX)}，准确率 {summary['accuracy']}")
    print("")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    return 0 if matched == len(MATRIX) else 1


if __name__ == "__main__":
    raise SystemExit(main())
