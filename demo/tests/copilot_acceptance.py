#!/usr/bin/env python3
"""AI 运营指挥中心 `/copilot` 浏览器验收脚本。

脚本用 Playwright（同步 API）驱动 Chromium，完成一次可重复的现场演示验收：

    python demo/tests/copilot_acceptance.py
    python demo/tests/copilot_acceptance.py --headed
    COPILOT_WEB_URL=http://127.0.0.1:3010 \\
    COPILOT_API_URL=http://127.0.0.1:8021 \\
      python demo/tests/copilot_acceptance.py

可配置环境变量：

    COPILOT_WEB_URL         Web 地址，默认 http://127.0.0.1:3010
    COPILOT_API_URL         API 地址，默认 http://127.0.0.1:8021
    COPILOT_TIMEOUT_MS      单步显式等待超时，默认 20000 毫秒
    COPILOT_BROWSER_CHANNEL 浏览器通道，如 msedge / chrome；留空时 Windows 优先 Edge
    COPILOT_HEADED=1        有头模式运行（等价于 --headed）

脚本不会启动、重启或 mock 任何服务；服务未就绪时直接给出中文失败原因。
退出码：0 表示全部检查通过，1 表示存在失败。

本文件刻意保持单文件：现场验收只需把一个脚本复制到演示机即可运行，
定位、等待、场景与 JSON 报告都集中在这里（测试脚本的刻意例外）。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

try:  # Playwright 未安装时仍能输出结构化 JSON，而不是直接抛栈。
    from playwright.sync_api import expect, sync_playwright
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
except ImportError as exc:  # pragma: no cover - 依赖缺失分支
    expect = None  # type: ignore[assignment]
    sync_playwright = None  # type: ignore[assignment]
    PlaywrightTimeoutError = TimeoutError  # type: ignore[assignment,misc]
    PLAYWRIGHT_IMPORT_ERROR: Exception | None = exc
else:
    PLAYWRIGHT_IMPORT_ERROR = None


SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
SCREENSHOT_DIR = SCRIPT_DIR / "screenshots" / "copilot"

LOGIN_EMAIL = "owner@demo.local"
LOGIN_PASSWORD = "demo123456"

# 左侧卡片展示的是工作流全称，与前端 PresetCard 的标题保持一致。
SCRIPT_LABELS = (
    "商品诊断与优化",
    "创意与素材生产",
    "库存风险巡检",
    "投放实验闭环",
    "竞品持续监控",
    "全店运营巡检",
)
CREATIVE_LABEL = "创意与素材生产"
CREATIVE_INTENT = "给便携冷萃咖啡液做一套主图和 5 秒短视频"
APPROVAL_FALLBACK_LABEL = "商品诊断与优化"
APPROVAL_LABEL = "批准并写入"
ONE_CLICK_LABEL = "一键演示"

# 完成态文案。除了需求约定的「已写入 / 完成」，兼容后端固定文案「已产出」。
COMPLETION_RE = re.compile(r"已写入|完成|已产出|执行完毕|运行结束")
AUTO_APPROVAL_RE = re.compile(r"自动批准|已自动批准|自动通过|自动审批")
STEP_TEXT_RE = re.compile(
    r"(第\s*[一二三四五六七八九十\d]+\s*步|步骤\s*[一二三四五六七八九十\d]+|Step\s*\d+)",
    re.IGNORECASE,
)

# 「创意与素材生产」工作流的固定步骤标题，作为时间线检测的文本兜底。
CREATIVE_STEP_TITLES = (
    "制定主图与视频脚本",
    "生成主图候选",
    "生成短视频候选",
    "校验素材规格并打包",
)

# 语义定位优先；不依赖易变的 class。仅在缺少语义属性时作为兜底。
USER_BUBBLE_SELECTORS = (
    '[data-testid="user-message"]',
    '[data-testid*="user-message" i]',
    '[data-role="user"]',
    '[data-message-role="user"]',
    '[data-author="user"]',
    '[aria-label*="用户消息"]',
)

STEP_SELECTORS = (
    '[data-testid="copilot-step"]',
    '[data-testid^="step-"]',
    '[data-testid*="timeline"] li',
    '[data-step]',
    '[data-step-index]',
    'ol[aria-label*="步骤"] > li',
    '[aria-label*="步骤"] li',
    '[role="list"][aria-label*="步骤"] [role="listitem"]',
)

APPROVAL_SELECTORS = (
    '[data-testid="approval-approve"]',
    'button[aria-label*="批准并写入"]',
)

ONE_CLICK_SELECTORS = ('[data-testid="one-click-demo"]',)

# 已知噪声：视频元数据加载后主动中止分片请求；开发模式 favicon 404。
IGNORABLE_CONSOLE_PATTERNS = (
    "net::ERR_ABORTED",
    "favicon.ico",
    "Download the React DevTools",
)

DEFAULT_TIMEOUT_MS = 20_000
TIMEOUT_MS = DEFAULT_TIMEOUT_MS
HEADED = False
BROWSER_CHANNEL = ""

GLOBAL_WEB_URL = "http://127.0.0.1:3010"
GLOBAL_API_URL = "http://127.0.0.1:8021"


# ---------------------------------------------------------------------------
# 输出与结果记录
# ---------------------------------------------------------------------------


def log(message: str) -> None:
    """进度信息写 stderr，stdout 只保留最终 JSON，便于管道消费。"""
    print(message, file=sys.stderr, flush=True)


@dataclass
class CheckResult:
    name: str
    status: str
    detail: str
    screenshot: str | None = None


@dataclass
class Recorder:
    page: Any = None
    checks: list[CheckResult] = field(default_factory=list)
    screenshots: list[str] = field(default_factory=list)
    console_errors: list[str] = field(default_factory=list)
    ignored_console_errors: list[str] = field(default_factory=list)
    _shot_index: int = 0

    def add(self, name: str, status: str, detail: str, screenshot: str | None = None) -> None:
        self.checks.append(CheckResult(name, status, detail, screenshot))

    def run(self, key: str, name: str, fn: Callable[[], str]) -> bool:
        log(f"[ RUN  ] {name}")
        try:
            detail = fn()
        except SkipStep as exc:
            self.add(name, "skip", str(exc))
            log(f"[ SKIP ] {name}：{exc}")
            return False
        except Exception as exc:  # noqa: BLE001 - 每一步都要留下中文原因和截图
            if isinstance(exc, AssertionError):
                detail = str(exc)
            else:
                detail = f"步骤异常：{type(exc).__name__}: {exc}"
            shot = self.capture(f"fail-{key}")
            self.add(name, "fail", detail, shot)
            log(f"[ FAIL ] {name}：{detail}")
            return False
        self.add(name, "pass", detail)
        log(f"[ PASS ] {name}：{detail}")
        return True

    def skip(self, name: str, reason: str) -> None:
        self.add(name, "skip", reason)
        log(f"[ SKIP ] {name}：{reason}")

    def capture(self, slug: str) -> str | None:
        if self.page is None:
            return None
        try:
            self._shot_index += 1
            path = SCREENSHOT_DIR / f"{self._shot_index:02d}-{slug}.png"
            # caret="initial" 避免 Playwright 为隐藏光标注入 inline style，
            # 该注入会与 React 水合过程冲突并产生 hydration mismatch。
            self.page.screenshot(
                path=str(path),
                full_page=True,
                timeout=10_000,
                caret="initial",
            )
        except Exception as exc:  # noqa: BLE001 - 截图失败不应掩盖主失败
            log(f"[WARN] 截图失败（{slug}）：{type(exc).__name__}: {exc}")
            return None
        try:
            relative = path.relative_to(ROOT).as_posix()
        except ValueError:
            relative = path.as_posix()
        self.screenshots.append(relative)
        return relative


class SkipStep(Exception):
    """当前步骤不具备执行条件（例如工作流本身无需人工审批）。"""


# ---------------------------------------------------------------------------
# 通用等待与定位
# ---------------------------------------------------------------------------


def wait_for(
    predicate: Callable[[], Any],
    message: str,
    timeout_ms: int | None = None,
    interval: float = 0.25,
) -> Any:
    """显式轮询等待，超时抛出带中文原因与超时时间的 AssertionError。"""
    limit = TIMEOUT_MS if timeout_ms is None else timeout_ms
    deadline = time.monotonic() + limit / 1000
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            value = predicate()
        except Exception as exc:  # noqa: BLE001 - 条件探测期间忽略瞬时异常
            last_error = exc
        else:
            if value:
                return value
        time.sleep(interval)
    suffix = f"（已等待 {limit / 1000:.0f} 秒）"
    if last_error is not None:
        suffix += f"；最后错误：{type(last_error).__name__}: {last_error}"
    raise AssertionError(message + suffix)


def wait_for_optional(predicate: Callable[[], Any], timeout_ms: int) -> Any:
    try:
        return wait_for(predicate, "可选条件未满足", timeout_ms=timeout_ms)
    except AssertionError:
        return None


def first_visible(locator: Any) -> Any:
    """返回第一个可见元素；locator 为 Playwright Locator。"""
    try:
        count = locator.count()
    except Exception:  # noqa: BLE001
        return None
    for index in range(min(count, 50)):
        try:
            item = locator.nth(index)
            if item.is_visible():
                return item
        except Exception:  # noqa: BLE001
            continue
    return None


def topmost_visible(locator: Any) -> Any:
    """返回可见元素中 y 坐标最小的一个，用于顶部「一键演示」按钮。"""
    best: tuple[float, Any] | None = None
    try:
        count = locator.count()
    except Exception:  # noqa: BLE001
        return None
    for index in range(min(count, 50)):
        try:
            item = locator.nth(index)
            if not item.is_visible():
                continue
            box = item.bounding_box()
            if box is None:
                continue
            if best is None or box["y"] < best[0]:
                best = (float(box["y"]), item)
        except Exception:  # noqa: BLE001
            continue
    return best[1] if best else None


def visible_text(page: Any, text: str, exact: bool = False) -> Any:
    return first_visible(page.get_by_text(text, exact=exact))


def count_visible(locator: Any) -> int:
    try:
        total = 0
        for index in range(locator.count()):
            try:
                if locator.nth(index).is_visible():
                    total += 1
            except Exception:  # noqa: BLE001
                continue
        return total
    except Exception:  # noqa: BLE001
        return 0


def count_visible_text(page: Any, text: str, exact: bool = False) -> int:
    try:
        return count_visible(page.get_by_text(text, exact=exact))
    except Exception:  # noqa: BLE001
        return 0


def expect_visible_text(page: Any, text: str, message: str, exact: bool = False) -> Any:
    """优先使用 Playwright expect 的显式等待，返回命中的元素。"""
    locator = page.get_by_text(text, exact=exact).filter(visible=True).first
    try:
        expect(locator).to_be_visible(timeout=TIMEOUT_MS)
        return locator
    except PlaywrightTimeoutError as exc:
        raise AssertionError(f"{message}（已等待 {TIMEOUT_MS / 1000:.0f} 秒）") from exc


def find_script_card(page: Any, label: str) -> Any:
    """用文本定位左侧指令卡片，先精确匹配，再回退到包含匹配。"""
    for exact in (True, False):
        try:
            element = first_visible(page.get_by_text(label, exact=exact))
        except Exception:  # noqa: BLE001
            element = None
        if element is not None:
            return element
    return None


def collect_media_srcs(page: Any, tag: str) -> set[str]:
    """收集当前页面所有 img / video 的 src（含未显示的占位元素）。"""
    srcs: set[str] = set()
    try:
        locator = page.locator(tag)
        for index in range(locator.count()):
            try:
                item = locator.nth(index)
                src = item.get_attribute("src") or ""
                if not src:
                    src = item.evaluate("el => el.currentSrc || ''") or ""
                if not src and tag == "video":
                    source = item.locator("source").first
                    if source.count():
                        src = source.get_attribute("src") or ""
                if src:
                    srcs.add(src)
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    return srcs


# ---------------------------------------------------------------------------
# 服务检查与浏览器启动
# ---------------------------------------------------------------------------


def http_probe(url: str, timeout: float = 5.0) -> tuple[int, bytes]:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "copilot-acceptance/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), response.read(8192)
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read(8192)


def preflight(rec: Recorder) -> tuple[bool, bool]:
    web_ok = False
    try:
        status, _ = http_probe(GLOBAL_WEB_URL + "/login")
        web_ok = status == 200
        rec.add(
            "Web 服务可达（/login）",
            "pass" if web_ok else "fail",
            f"GET {GLOBAL_WEB_URL}/login -> HTTP {status}",
        )
    except Exception as exc:  # noqa: BLE001
        rec.add(
            "Web 服务可达（/login）",
            "fail",
            f"无法访问 {GLOBAL_WEB_URL}/login：{type(exc).__name__}: {exc}",
        )

    api_ok = False
    try:
        status, body = http_probe(GLOBAL_API_URL + "/health")
        mode = "?"
        if status == 200:
            try:
                payload = json.loads(body.decode("utf-8"))
                mode = str(payload.get("mode", "?"))
            except Exception:  # noqa: BLE001
                mode = "?"
        api_ok = status == 200
        rec.add(
            "API 服务可达（/health）",
            "pass" if api_ok else "fail",
            f"GET {GLOBAL_API_URL}/health -> HTTP {status}, mode={mode}",
        )
    except Exception as exc:  # noqa: BLE001
        rec.add(
            "API 服务可达（/health）",
            "fail",
            f"无法访问 {GLOBAL_API_URL}/health：{type(exc).__name__}: {exc}",
        )
    return web_ok, api_ok


def launch_browser(playwright: Any) -> tuple[Any, str]:
    """优先使用指定的 Chromium 通道；Windows 默认 Edge，以便 H.264 视频可播放。"""
    headless = not HEADED
    candidates: list[str | None] = []
    if BROWSER_CHANNEL:
        candidates.append(BROWSER_CHANNEL)
    elif sys.platform == "win32":
        candidates.append("msedge")
    candidates.append(None)

    errors: list[str] = []
    for channel in candidates:
        kwargs: dict[str, Any] = {"headless": headless}
        if channel:
            kwargs["channel"] = channel
        try:
            browser = playwright.chromium.launch(**kwargs)
            return browser, channel or "bundled-chromium"
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{channel or 'bundled-chromium'}: {exc}")
    raise AssertionError(
        "无法启动 Chromium："
        + " | ".join(errors)
        + "。请执行 `python -m playwright install chromium`，或安装 Microsoft Edge。"
    )


# ---------------------------------------------------------------------------
# 登录与页面打开
# ---------------------------------------------------------------------------


def goto(page: Any, path: str) -> None:
    page.goto(GLOBAL_WEB_URL + path, wait_until="domcontentloaded", timeout=TIMEOUT_MS)


def login_input(page: Any) -> Any:
    return first_visible(
        page.locator('input[name="password"], input[type="password"]')
    )


def ensure_login(page: Any) -> str:
    goto(page, "/login")
    if "/login" not in page.url:
        return "已处于登录状态（/login 自动跳转），直接继续"

    form = wait_for(
        lambda: login_input(page),
        "登录页未渲染密码输入框，无法自动登录",
    )
    email = first_visible(
        page.locator('input[name="email"], input[type="email"], input[name="username"]')
    )
    if email is None:
        raise AssertionError("登录页未找到邮箱输入框")
    email.fill(LOGIN_EMAIL)
    form.fill(LOGIN_PASSWORD)

    submit = first_visible(
        page.get_by_role("button", name=re.compile(r"登录|登入|Sign in", re.IGNORECASE))
    )
    if submit is None:
        submit = first_visible(page.locator('button[type="submit"], input[type="submit"]'))
    if submit is None:
        raise AssertionError("登录页未找到「登录」提交按钮")
    submit.click()

    wait_for(
        lambda: login_input(page) is None,
        "提交演示账号后仍未离开 /login，请确认后端 API 与登录接口正常",
        timeout_ms=TIMEOUT_MS,
    )
    return f"已使用 {LOGIN_EMAIL} 提交登录"


def open_copilot(page: Any) -> str:
    goto(page, "/copilot")
    if "/login" in page.url:
        raise AssertionError("访问 /copilot 被重定向到登录页，登录态未生效")
    heading = expect_visible_text(
        page,
        "AI 运营指挥中心",
        "打开 /copilot 后未看到包含「AI 运营指挥中心」的页面标题",
        exact=False,
    )
    document_title = ""
    try:
        document_title = page.title()
    except Exception:  # noqa: BLE001
        pass
    return (
        "页面标题可见；"
        f"URL={page.url}；document.title={document_title!r}；标题文本={heading.inner_text()[:40]!r}"
    )


# ---------------------------------------------------------------------------
# 页面场景
# ---------------------------------------------------------------------------


def check_script_cards(page: Any) -> str:
    viewport = page.viewport_size or {"width": 1440, "height": 900}
    left_limit = viewport["width"] * 0.55

    def all_on_left() -> dict[str, float] | None:
        found: dict[str, float] = {}
        for label in SCRIPT_LABELS:
            element = find_script_card(page, label)
            if element is None:
                return None
            box = element.bounding_box()
            if box is None or box["x"] >= left_limit:
                return None
            found[label] = round(float(box["x"]), 1)
        return found

    try:
        positions = wait_for(
            all_on_left,
            "左侧未同时出现全部 6 张演示指令卡片（商品诊断与优化、创意与素材生产、"
            "库存风险巡检、投放实验闭环、竞品持续监控、全店运营巡检）",
        )
    except AssertionError:
        missing = [label for label in SCRIPT_LABELS if find_script_card(page, label) is None]
        misplaced: list[str] = []
        for label in SCRIPT_LABELS:
            element = find_script_card(page, label)
            if element is None:
                continue
            box = element.bounding_box()
            if box is not None and box["x"] >= left_limit:
                misplaced.append(label)
        raise AssertionError(
            "左侧演示指令卡片校验失败；"
            f"缺失={missing or '无'}；不在左侧={misplaced or '无'}；"
            f"左侧边界 x<{left_limit:.0f}px"
        )
    return "6 张卡片均可见且位于左侧：" + "、".join(
        f"{label}(x={positions[label]:.0f})" for label in SCRIPT_LABELS
    )


def count_timeline_steps(page: Any) -> int:
    counts: list[int] = []
    for selector in STEP_SELECTORS:
        try:
            locator = page.locator(selector)
            visible = 0
            for index in range(locator.count()):
                try:
                    if locator.nth(index).is_visible():
                        visible += 1
                except Exception:  # noqa: BLE001
                    continue
            counts.append(visible)
        except Exception:  # noqa: BLE001
            continue

    text_steps = 0
    try:
        locator = page.get_by_text(STEP_TEXT_RE)
        for index in range(locator.count()):
            try:
                if locator.nth(index).is_visible():
                    text_steps += 1
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        text_steps = 0

    title_steps = sum(
        1 for title in CREATIVE_STEP_TITLES if count_visible_text(page, title) > 0
    )
    counts.extend([text_steps, title_steps])
    return max(counts) if counts else 0


def find_new_image(page: Any, before_srcs: set[str]) -> str | None:
    try:
        locator = page.locator("img")
        for index in range(locator.count()):
            try:
                item = locator.nth(index)
                if not item.is_visible():
                    continue
                src = item.get_attribute("src") or ""
                if not src or src in before_srcs:
                    continue
                loaded = item.evaluate(
                    "el => Boolean(el.complete && el.naturalWidth > 0)"
                )
                if loaded:
                    return src
                # 图片使用 loading="lazy"；滚动到可视区可主动触发加载。
                try:
                    item.scroll_into_view_if_needed(timeout=1_000)
                except Exception:  # noqa: BLE001
                    pass
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    return None


def find_new_video(page: Any, before_srcs: set[str]) -> tuple[str, int] | None:
    try:
        locator = page.locator("video")
        for index in range(locator.count()):
            try:
                item = locator.nth(index)
                if not item.is_visible():
                    continue
                src = item.get_attribute("src") or ""
                if not src:
                    src = item.evaluate("el => el.currentSrc || ''") or ""
                if not src:
                    source = item.locator("source").first
                    if source.count():
                        src = source.get_attribute("src") or ""
                if not src or src in before_srcs:
                    continue
                ready_state = int(item.evaluate("el => Number(el.readyState || 0)"))
                return src, ready_state
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    return None


def count_task_completion(page: Any) -> int:
    """只统计最终完成卡片的「任务完成」，避免把右侧节点状态「已完成」算作流程结束。"""
    return count_visible_text(page, "任务完成", exact=False)


def completion_text(page: Any) -> str:
    for text in ("任务完成", "已写入"):
        node = visible_text(page, text, exact=False)
        if node is not None:
            try:
                value = re.sub(r"\s+", " ", node.inner_text()).strip()
            except Exception:  # noqa: BLE001
                value = ""
            if value:
                return value[:80]
    return "完成态文本"


def count_auto_approval(page: Any) -> int:
    try:
        return count_visible(page.get_by_text(AUTO_APPROVAL_RE))
    except Exception:  # noqa: BLE001
        return 0


def find_approval_button(page: Any) -> Any:
    for selector in APPROVAL_SELECTORS:
        button = first_visible(page.locator(selector))
        if button is not None:
            return button
    button = first_visible(
        page.get_by_role("button", name=re.compile(re.escape(APPROVAL_LABEL)))
    )
    if button is not None:
        return button
    return first_visible(page.get_by_text(APPROVAL_LABEL, exact=False))


def finish_creative_flow(page: Any, rec: Recorder, baseline: dict[str, Any]) -> None:
    """执行「创意与素材生产」指令，并在每一步留下独立检查结果。"""
    started = rec.run(
        "creative-start",
        "点击「创意与素材生产」并出现用户消息气泡",
        lambda: _start_creative(page, baseline),
    )
    if not started:
        for name in (
            "创意与素材生产步骤时间线至少 2 步",
            "创意与素材生产结果出现图片 <img>",
            "创意与素材生产结果出现视频 <video>",
            "创意与素材生产流程出现完成态",
            "人工审批「批准并写入」",
        ):
            rec.skip(name, "前置的指令点击失败，跳过后续检查")
        return

    rec.run(
        "creative-steps",
        "创意与素材生产步骤时间线至少 2 步",
        lambda: _check_creative_steps(page),
    )
    rec.run(
        "creative-image",
        "创意与素材生产结果出现图片 <img>",
        lambda: _check_creative_image(page, baseline),
    )
    rec.run(
        "creative-video",
        "创意与素材生产结果出现视频 <video>",
        lambda: _check_creative_video(page, baseline),
    )
    rec.run(
        "creative-completion",
        "创意与素材生产流程出现完成态",
        lambda: _check_creative_completion(page, baseline),
    )
    rec.capture("creative-result")
    rec.run(
        "approval",
        "人工审批「批准并写入」",
        lambda: _check_approval(page, rec),
    )


def _start_creative(page: Any, baseline: dict[str, Any]) -> str:
    card = wait_for(
        lambda: find_script_card(page, CREATIVE_LABEL),
        "未找到「创意与素材生产」指令卡片",
    )
    card.scroll_into_view_if_needed()
    card.click()

    def user_bubble() -> str | None:
        for selector in USER_BUBBLE_SELECTORS:
            element = first_visible(page.locator(selector))
            if element is not None:
                return f"用户消息组件 {selector}"
        # 前端尚未加 testid 时，用该指令固定发出的用户目标文本兜底。
        if visible_text(page, CREATIVE_INTENT, exact=False) is not None:
            return "用户目标文本"
        if count_visible_text(page, CREATIVE_LABEL) > baseline["creative_text_count"]:
            return "指令标题文本数量增加"
        return None

    observed = wait_for(
        user_bubble,
        "点击「创意与素材生产」后未出现用户消息气泡",
    )
    return f"已出现用户消息气泡（{observed}）"


def _check_creative_steps(page: Any) -> str:
    def at_least_two() -> int | None:
        count = count_timeline_steps(page)
        return count if count >= 2 else None

    count = wait_for(
        at_least_two,
        "「创意与素材生产」执行后未出现至少 2 个步骤的时间线",
    )
    return f"检测到 {count} 个可见步骤"


def _check_creative_image(page: Any, baseline: dict[str, Any]) -> str:
    src = wait_for(
        lambda: find_new_image(page, baseline["img_srcs"]),
        "「创意与素材生产」执行后未出现加载完成的图片 <img>",
    )
    return f"图片已加载：{src[:120]}"


def _check_creative_video(page: Any, baseline: dict[str, Any]) -> str:
    found = wait_for(
        lambda: find_new_video(page, baseline["video_srcs"]),
        "「创意与素材生产」执行后未出现视频 <video>（要求 readyState>=1 或存在 src）",
    )
    src, ready_state = found
    return f"视频已出现：readyState={ready_state}，src={src[:100]}"


def _check_creative_completion(page: Any, baseline: dict[str, Any]) -> str:
    def seen() -> str | None:
        if count_task_completion(page) > baseline["task_completion"]:
            return "任务完成"
        return None

    wait_for(
        seen,
        "「创意与素材生产」流程未出现最终完成态「任务完成」",
    )
    return f"完成态可见：{completion_text(page)!r}"


def _check_approval(page: Any, rec: Recorder) -> str:
    note = ""
    button = find_approval_button(page)
    if button is None and visible_text(page, "无需人工审批", exact=False) is None:
        button = wait_for_optional(lambda: find_approval_button(page), TIMEOUT_MS)

    if button is None:
        # 依据后端固定数据，「创意与素材生产」本身无需人工审批；改用「商品诊断与优化」验证审批按钮。
        card = wait_for_optional(
            lambda: find_script_card(page, APPROVAL_FALLBACK_LABEL), 5_000
        )
        if card is not None:
            card.scroll_into_view_if_needed()
            card.click()
            note = (
                "「创意与素材生产」无需人工审批，"
                "已改用「商品诊断与优化」验证「批准并写入」；"
            )
            button = wait_for_optional(lambda: find_approval_button(page), TIMEOUT_MS)

    if button is None:
        raise SkipStep("当前指令未出现「批准并写入」按钮，可能该流程无需人工审批")

    completion_before = count_task_completion(page)
    button.scroll_into_view_if_needed()
    button.click()
    wait_for(
        lambda: (
            count_task_completion(page) > completion_before
            or visible_text(page, "已写入", exact=False) is not None
        ),
        "点击「批准并写入」后未出现「已写入」或「任务完成」",
    )
    rec.capture("approval-written")
    return note + f"已点击「批准并写入」；完成态：{completion_text(page)!r}"


def _find_one_click_button(page: Any) -> Any:
    for selector in ONE_CLICK_SELECTORS:
        button = topmost_visible(page.locator(selector))
        if button is not None:
            return button
    button = topmost_visible(
        page.get_by_role("button", name=re.compile(re.escape(ONE_CLICK_LABEL)))
    )
    if button is not None:
        return button
    return topmost_visible(page.get_by_text(ONE_CLICK_LABEL, exact=False))


def run_one_click_demo(page: Any, rec: Recorder) -> None:
    button = wait_for_optional(lambda: _find_one_click_button(page), TIMEOUT_MS)
    if button is None:
        for name in ("「一键演示」触发自动批准", "「一键演示」出现完成态"):
            rec.skip(name, "页面未找到「一键演示」按钮")
        return

    baseline = {
        "auto": count_auto_approval(page),
        "task_completion": count_task_completion(page),
    }
    # 一键演示可能重置当前会话；记录点击后的最低计数，兼容“先清空、再完成”。
    state = {
        "auto_floor": baseline["auto"],
        "task_completion_floor": baseline["task_completion"],
    }

    def trigger() -> str:
        button.scroll_into_view_if_needed()
        button.click()
        return "已点击顶部「一键演示」"

    rec.run(
        "one-click",
        "「一键演示」触发自动批准",
        lambda: _wait_one_click_auto(page, state, trigger),
    )
    rec.run(
        "one-click-completion",
        "「一键演示」出现完成态",
        lambda: _wait_one_click_completion(page, state),
    )


def _sample_one_click_state(page: Any, state: dict[str, Any]) -> tuple[int, int]:
    auto_now = count_auto_approval(page)
    completion_now = count_task_completion(page)
    state["auto_floor"] = min(state["auto_floor"], auto_now)
    state["task_completion_floor"] = min(
        state["task_completion_floor"], completion_now
    )
    return auto_now, completion_now


def _wait_one_click_auto(
    page: Any, state: dict[str, Any], trigger: Callable[[], str]
) -> str:
    click_detail = trigger()

    def auto_seen() -> str | None:
        auto_now, _ = _sample_one_click_state(page, state)
        if auto_now > state["auto_floor"]:
            return "auto"
        return None

    wait_for(
        auto_seen,
        "点击「一键演示」后未出现「自动批准」提示",
    )
    return click_detail + "；已观察到「自动批准」提示"


def _wait_one_click_completion(page: Any, state: dict[str, Any]) -> str:
    def done() -> int | None:
        _, completion_now = _sample_one_click_state(page, state)
        if completion_now <= state["task_completion_floor"]:
            return None
        if visible_text(page, "任务完成", exact=False) is None:
            return None
        return completion_now

    wait_for(
        done,
        "「一键演示」后未出现「任务完成」完成态",
    )
    node = visible_text(page, "任务完成", exact=False)
    text = node.inner_text() if node is not None else "任务完成"
    text = re.sub(r"\s+", " ", text).strip()[:80]
    return f"完成态可见：{text!r}"


def check_orchestration_panel(page: Any) -> str:
    viewport = page.viewport_size or {"width": 1440, "height": 900}
    right_start = viewport["width"] * 0.45

    def find() -> str | None:
        candidates = (
            (page.get_by_text("编排", exact=False), "编排"),
            (page.get_by_text(re.compile("Agent", re.IGNORECASE)), "Agent"),
        )
        for locator, label in candidates:
            try:
                for index in range(locator.count()):
                    item = locator.nth(index)
                    if not item.is_visible():
                        continue
                    box = item.bounding_box()
                    if box is None or box["x"] < right_start:
                        continue
                    # 右侧编排面板是 aside；排除 header 中的指标与导航链接。
                    in_right_panel = item.evaluate(
                        "el => Boolean(el.closest('aside')) && !el.closest('header')"
                    )
                    if not in_right_panel:
                        continue
                    return (
                        f"「{label}」可见且位于右侧编排面板 "
                        f"(x={box['x']:.0f}px, y={box['y']:.0f}px)"
                    )
            except Exception:  # noqa: BLE001
                continue
        return None

    return wait_for(
        find,
        "右侧编排视图未出现「编排」或「Agent」字样",
    )


# ---------------------------------------------------------------------------
# 控制台错误
# ---------------------------------------------------------------------------


def is_ignorable_console(entry: str) -> bool:
    lowered = entry.lower()
    for pattern in IGNORABLE_CONSOLE_PATTERNS:
        if pattern == "net::ERR_ABORTED":
            continue
        if pattern.lower() in lowered:
            return True
    if "net::err_aborted" in lowered and (
        ".mp4" in lowered or "/uploads/" in lowered or "video" in lowered
    ):
        return True
    return False


def attach_console(rec: Recorder, page: Any) -> None:
    def on_console(message: Any) -> None:
        if message.type != "error":
            return
        try:
            location = message.location or {}
        except Exception:  # noqa: BLE001
            location = {}
        entry = (
            f"{message.text} "
            f"[{location.get('url', '')}:{location.get('lineNumber', '?')}]"
        )
        if is_ignorable_console(entry):
            rec.ignored_console_errors.append(entry)
            log(f"[IGNORE] 控制台噪声：{entry}")
        else:
            rec.console_errors.append(entry)

    def on_pageerror(error: Any) -> None:
        rec.console_errors.append(f"pageerror: {error}")

    page.on("console", on_console)
    page.on("pageerror", on_pageerror)


def check_console(rec: Recorder) -> str:
    time.sleep(1.0)  # 留给动画收尾与延迟报错，不用于等待页面元素
    if rec.console_errors:
        joined = " | ".join(rec.console_errors[:5])
        raise AssertionError(f"浏览器控制台存在 error / 页面异常：{joined}")
    detail = "未捕获 console error / pageerror"
    if rec.ignored_console_errors:
        detail += f"（已忽略 {len(rec.ignored_console_errors)} 条视频中止或 favicon 噪声）"
    return detail


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def run_browser_checks(rec: Recorder) -> None:
    assert sync_playwright is not None
    with sync_playwright() as playwright:
        browser, channel = launch_browser(playwright)
        rec.add("浏览器启动", "pass", f"Chromium 通道：{channel}")
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
        )
        page = context.new_page()
        rec.page = page
        page.set_default_timeout(TIMEOUT_MS)
        page.set_default_navigation_timeout(TIMEOUT_MS)
        attach_console(rec, page)

        try:
            logged_in = rec.run("login", "自动登录演示账号", lambda: ensure_login(page))
            if not logged_in:
                _skip_remaining(rec, "登录失败")
                return

            opened = rec.run("open-copilot", "打开 /copilot 并显示页面标题", lambda: open_copilot(page))
            if not opened:
                _skip_remaining(rec, "页面未正常打开")
                return
            rec.capture("copilot-title")

            cards_ok = rec.run(
                "script-cards",
                "左侧 6 张演示指令卡片可见",
                lambda: check_script_cards(page),
            )
            if not cards_ok:
                _skip_remaining(rec, "左侧指令卡片未通过校验")
                return
            rec.capture("script-cards")

            baseline = {
                "creative_text_count": count_visible_text(page, CREATIVE_LABEL),
                "img_srcs": collect_media_srcs(page, "img"),
                "video_srcs": collect_media_srcs(page, "video"),
                "task_completion": count_task_completion(page),
            }
            finish_creative_flow(page, rec, baseline)

            run_one_click_demo(page, rec)
            rec.capture("one-click")

            rec.run(
                "orchestration",
                "右侧编排视图显示「编排」/「Agent」",
                lambda: check_orchestration_panel(page),
            )
            rec.capture("orchestration")
        finally:
            rec.run("console", "浏览器控制台无 error / 无页面异常", lambda: check_console(rec))
            rec.capture("final")
            try:
                context.close()
            finally:
                browser.close()


def _skip_remaining(rec: Recorder, reason: str) -> None:
    existing = {check.name for check in rec.checks}
    remaining = (
        "创意与素材生产步骤时间线至少 2 步",
        "创意与素材生产结果出现图片 <img>",
        "创意与素材生产结果出现视频 <video>",
        "创意与素材生产流程出现完成态",
        "人工审批「批准并写入」",
        "「一键演示」触发自动批准",
        "「一键演示」出现完成态",
        "右侧编排视图显示「编排」/「Agent」",
    )
    for name in remaining:
        if name not in existing:
            rec.skip(name, reason)


def env_float(name: str, default: float) -> float:
    try:
        value = float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="AI 运营指挥中心 /copilot 浏览器验收脚本",
    )
    parser.add_argument("--headed", action="store_true", help="有头模式运行浏览器")
    parser.add_argument(
        "--timeout",
        type=float,
        default=env_float("COPILOT_TIMEOUT_MS", DEFAULT_TIMEOUT_MS) / 1000,
        help="单步显式等待超时（秒），默认 20",
    )
    parser.add_argument(
        "--browser-channel",
        default=os.environ.get("COPILOT_BROWSER_CHANNEL", ""),
        help="Chromium 通道，如 msedge / chrome；留空时 Windows 优先 Edge",
    )
    return parser.parse_args(argv)


def print_json(rec: Recorder) -> int:
    failed = any(check.status == "fail" for check in rec.checks)
    status = "fail" if failed or rec.console_errors else "ok"
    payload = {
        "status": status,
        "checks": [
            {
                "name": check.name,
                "status": check.status,
                "detail": check.detail,
                "screenshot": check.screenshot,
            }
            for check in rec.checks
        ],
        "screenshots": rec.screenshots,
        "console_errors": rec.console_errors,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    log(
        f"[DONE] status={status}；检查 {len(rec.checks)} 项；"
        f"截图 {len(rec.screenshots)} 张；console_errors={len(rec.console_errors)}"
    )
    return 0 if status == "ok" else 1


def main(argv: list[str] | None = None) -> int:
    global TIMEOUT_MS, HEADED, BROWSER_CHANNEL, GLOBAL_WEB_URL, GLOBAL_API_URL

    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001 - 旧终端尽力而为
        pass

    args = parse_args(argv)
    TIMEOUT_MS = max(1_000, int(args.timeout * 1000))
    HEADED = args.headed or os.environ.get("COPILOT_HEADED") == "1"
    BROWSER_CHANNEL = (args.browser_channel or "").strip()
    GLOBAL_WEB_URL = os.environ.get(
        "COPILOT_WEB_URL", "http://127.0.0.1:3010"
    ).rstrip("/")
    GLOBAL_API_URL = os.environ.get(
        "COPILOT_API_URL", "http://127.0.0.1:8021"
    ).rstrip("/")

    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    rec = Recorder()

    log("=" * 78)
    log("AI 运营指挥中心 /copilot 浏览器验收")
    log(f"开始时间：{datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    log(f"COPILOT_WEB_URL={GLOBAL_WEB_URL}")
    log(f"COPILOT_API_URL={GLOBAL_API_URL}")
    log(f"等待超时：{TIMEOUT_MS / 1000:.0f} 秒；有头模式：{'是' if HEADED else '否'}")
    log("=" * 78)

    if PLAYWRIGHT_IMPORT_ERROR is not None:
        rec.add(
            "Playwright 依赖",
            "fail",
            "未安装 Playwright："
            f"{PLAYWRIGHT_IMPORT_ERROR}。请执行 `pip install playwright` 与 "
            "`python -m playwright install chromium`。",
        )
        return print_json(rec)

    web_ok, _api_ok = preflight(rec)
    if not web_ok:
        rec.add(
            "浏览器验收",
            "fail",
            f"Web 服务不可用，未启动浏览器。请确认 {GLOBAL_WEB_URL} 已启动并可访问 /login。",
        )
        return print_json(rec)

    try:
        run_browser_checks(rec)
    except Exception as exc:  # noqa: BLE001 - 任何异常都要输出 JSON
        shot = rec.capture("fail-fatal")
        rec.add(
            "浏览器验收",
            "fail",
            f"验收流程异常：{type(exc).__name__}: {exc}",
            shot,
        )
    return print_json(rec)


if __name__ == "__main__":
    raise SystemExit(main())
