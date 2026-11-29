#!/usr/bin/env python3
"""End-to-end acceptance suite for the fixed-data Docker demo.

The suite drives the real user journey through the Next.js BFF:

    browser -> Next.js (web) -> FastAPI demo API

It starts an isolated demo stack (Docker Compose project ``eoa-e2e`` on ports
8050/3020 by default), exercises the demo journey, prints a PASS/FAIL table and
exits non-zero if any scenario fails.

Usage:
    python demo/tests/e2e/run_e2e.py                 # start Docker, test, tear down
    python demo/tests/e2e/run_e2e.py --keep          # leave the stack running
    python demo/tests/e2e/run_e2e.py --no-docker     # test an already running stack

Environment:
    WEB_URL   default http://127.0.0.1:3020
    API_URL   default http://127.0.0.1:8050
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any, Callable

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = Path(__file__).resolve().parents[3]
COMPOSE_FILE = ROOT / "docker-compose.demo.yml"

PROJECT = "eoa-e2e"
DEFAULT_API_PORT = 8050
DEFAULT_WEB_PORT = 3020
AUTH_COOKIE = "eo_auth_token"
LOGIN_EMAIL = "owner@demo.local"
LOGIN_PASSWORD = "demo123456"

PRODUCT_NAMES = [
    "低糖燕麦饼干",
    "便携冷萃咖啡液",
    "轻量保温杯",
    "水润修护面膜",
    "蓝牙运动耳机",
]
STORE_NAMES = ["抖音演示店", "天猫旗舰店", "京东自营店"]

MEDIA_RE = re.compile(
    r"""(?:https?://[^"'\s<>\\]+)?/uploads/[^"'\s<>\\]+\.(?:png|jpe?g|webp|mp4)"""
)


# ---------------------------------------------------------------------------
# Output / result reporting
# ---------------------------------------------------------------------------


class Tee:
    """Mirror stdout to the console and to last_run.txt."""

    def __init__(self, stream: Any, path: Path) -> None:
        self.stream = stream
        self.file = path.open("w", encoding="utf-8", newline="\n")

    def write(self, text: str) -> int:
        self.stream.write(text)
        self.file.write(text)
        return len(text)

    def flush(self) -> None:
        self.stream.flush()
        self.file.flush()

    def close(self) -> None:
        try:
            self.flush()
        finally:
            self.file.close()


@dataclass
class Result:
    name: str
    status: str
    detail: str


@dataclass
class Runner:
    results: list[Result] = field(default_factory=list)

    def run(self, name: str, fn: Callable[[], Any]) -> bool:
        print(f"\n[ RUN  ] {name}")
        try:
            detail = fn()
        except Exception as exc:  # noqa: BLE001 - report every scenario failure
            detail = f"{type(exc).__name__}: {exc}"
            self.results.append(Result(name, "FAIL", one_line(detail)))
            print(f"[ FAIL ] {one_line(detail)}")
            return False
        self.results.append(Result(name, "PASS", one_line(detail or "ok")))
        print(f"[ PASS ] {one_line(detail or 'ok')}")
        return True

    def skip(self, name: str, reason: str) -> None:
        self.results.append(Result(name, "SKIP", reason))
        print(f"\n[ SKIP ] {name}: {reason}")

    def add(self, name: str, ok: bool, detail: str) -> None:
        self.results.append(Result(name, "PASS" if ok else "FAIL", one_line(detail)))
        print(f"[{' PASS ' if ok else ' FAIL '}] {name}: {one_line(detail)}")

    def summary(self) -> tuple[int, int, int]:
        passed = sum(1 for item in self.results if item.status == "PASS")
        failed = sum(1 for item in self.results if item.status == "FAIL")
        skipped = sum(1 for item in self.results if item.status == "SKIP")
        return passed, failed, skipped

    def print_table(self) -> None:
        print("\n" + "=" * 104)
        print(f"{'#':<4}{'STATUS':<9}{'SCENARIO':<44}DETAIL")
        print("=" * 104)
        for index, item in enumerate(self.results, start=1):
            print(f"{index:<4}{item.status:<9}{item.name:<44}{item.detail}")
        print("=" * 104)
        passed, failed, skipped = self.summary()
        print(f"RESULT: {passed} passed, {failed} failed, {skipped} skipped")


def one_line(text: str, limit: int = 220) -> str:
    compact = re.sub(r"\s+", " ", str(text)).strip()
    return compact if len(compact) <= limit else compact[: limit - 3] + "..."


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


# ---------------------------------------------------------------------------
# Minimal HTTP client: httpx when installed, stdlib urllib otherwise
# ---------------------------------------------------------------------------


class Response:
    def __init__(self, status: int, headers: dict[str, str], content: bytes, url: str) -> None:
        self.status = status
        self.headers = headers
        self.content = content
        self.url = url

    def header(self, name: str, default: str = "") -> str:
        lower = name.lower()
        for key, value in self.headers.items():
            if key.lower() == lower:
                return value
        return default

    @property
    def text(self) -> str:
        content_type = self.header("content-type")
        charset = "utf-8"
        match = re.search(r"charset=([\w-]+)", content_type, re.IGNORECASE)
        if match:
            charset = match.group(1)
        return self.content.decode(charset, errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)


class HttpClient:
    """Small no-redirect HTTP helper with cookie persistence."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self._impl = "httpx"
        try:
            import httpx  # type: ignore
        except ImportError:
            self._impl = "urllib"
            self._jar = CookieJar()
            self._opener = urllib.request.build_opener(
                urllib.request.HTTPCookieProcessor(self._jar),
                _NoRedirectHandler(),
            )
        else:
            self._client = httpx.Client(
                base_url=self.base_url,
                follow_redirects=False,
                timeout=30.0,
            )

    def request(
        self,
        method: str,
        path: str,
        data: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Response:
        method = method.upper()
        if self._impl == "httpx":
            response = self._client.request(
                method,
                path,
                data=data,
                headers=headers,
            )
            return Response(
                response.status_code,
                dict(response.headers),
                response.content,
                str(response.url),
            )
        return self._urllib_request(method, path, data, headers)

    def get(self, path: str) -> Response:
        return self.request("GET", path)

    def post(self, path: str, data: dict[str, Any] | None = None) -> Response:
        return self.request("POST", path, data=data)

    def cookie(self, name: str) -> str | None:
        if self._impl == "httpx":
            return self._client.cookies.get(name)
        for cookie in self._jar:
            if cookie.name == name:
                return cookie.value
        return None

    def close(self) -> None:
        if self._impl == "httpx":
            self._client.close()

    def _urllib_request(
        self,
        method: str,
        path: str,
        data: dict[str, Any] | None,
        headers: dict[str, str] | None,
    ) -> Response:
        url = path if path.startswith(("http://", "https://")) else urllib.parse.urljoin(
            self.base_url + "/", path.lstrip("/")
        )
        body: bytes | None = None
        request_headers = dict(headers or {})
        if method in {"POST", "PUT", "PATCH"}:
            body = urllib.parse.urlencode(data or {}).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
        request = urllib.request.Request(url, data=body, headers=request_headers, method=method)
        try:
            with self._opener.open(request, timeout=30) as raw:
                return Response(
                    raw.status,
                    dict(raw.headers),
                    raw.read(),
                    raw.geturl(),
                )
        except urllib.error.HTTPError as error:
            return Response(
                error.code,
                dict(error.headers or {}),
                error.read(),
                url,
            )


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Disable automatic redirects so the suite can assert Location itself."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


# ---------------------------------------------------------------------------
# Process / stack orchestration
# ---------------------------------------------------------------------------


def docker_binary() -> str | None:
    return shutil.which("docker")


def docker_available() -> bool:
    binary = docker_binary()
    if not binary:
        return False
    try:
        completed = subprocess.run(
            [binary, "version", "--format", "{{.Server.Version}}"],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return completed.returncode == 0


def run_command(command: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> None:
    print("$ " + " ".join(command))
    completed = subprocess.run(command, cwd=str(cwd) if cwd else None, env=env)
    if completed.returncode != 0:
        raise RuntimeError(f"command failed with exit code {completed.returncode}: {command[0]}")


def compose_base() -> list[str]:
    binary = docker_binary()
    if not binary:
        raise RuntimeError("docker not found")
    return [binary, "compose", "-p", PROJECT, "-f", str(COMPOSE_FILE)]


def start_docker(api_port: int, web_port: int, web_url: str, api_url: str, build: bool) -> str:
    env = os.environ.copy()
    env.update(
        {
            "DEMO_API_PORT": str(api_port),
            "DEMO_WEB_PORT": str(web_port),
            "NEXT_PUBLIC_API_BASE_URL": api_url,
        }
    )
    command = compose_base() + ["up", "-d", "--force-recreate"]
    if build:
        command.append("--build")
    command += ["api", "web"]
    run_command(command, cwd=ROOT, env=env)
    wait_for_services(web_url, api_url, timeout=300)
    return "docker"


def stop_docker() -> None:
    run_command(
        compose_base() + ["down", "--remove-orphans"],
        cwd=ROOT,
        env=os.environ.copy(),
    )


def start_local(api_port: int, web_port: int, api_url: str, web_url: str) -> "LocalRuntime":
    npm = shutil.which("npm")
    if not npm:
        raise RuntimeError("npm not found; cannot start the local web fallback")
    if not (ROOT / "web" / "node_modules").exists():
        raise RuntimeError("web/node_modules missing; run `npm ci` in web/ or use Docker")

    api_env = os.environ.copy()
    api_env["PYTHONPATH"] = str(ROOT / "demo" / "api")
    api_process = spawn(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(api_port),
        ],
        cwd=ROOT / "demo" / "api",
        env=api_env,
    )

    web_env = os.environ.copy()
    web_env["API_INTERNAL_BASE_URL"] = api_url
    web_env["NEXT_PUBLIC_API_BASE_URL"] = api_url
    web_env["PORT"] = str(web_port)
    if os.name == "nt":
        web_command = ["cmd.exe", "/c", npm, "run", "dev", "--", "--port", str(web_port)]
    else:
        web_command = [npm, "run", "dev", "--", "--port", str(web_port)]
    web_process = spawn(web_command, cwd=ROOT / "web", env=web_env)

    runtime = LocalRuntime(api_process, web_process)
    try:
        wait_for_services(web_url, api_url, timeout=240)
    except Exception:
        runtime.stop()
        raise
    return runtime


@dataclass
class LocalRuntime:
    api_process: subprocess.Popen[Any]
    web_process: subprocess.Popen[Any]

    def stop(self) -> None:
        for process in (self.web_process, self.api_process):
            stop_process(process)


def spawn(command: list[str], cwd: Path, env: dict[str, str]) -> subprocess.Popen[Any]:
    kwargs: dict[str, Any] = {
        "cwd": str(cwd),
        "env": env,
        "stdout": None,
        "stderr": subprocess.STDOUT,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(command, **kwargs)


def stop_process(process: subprocess.Popen[Any]) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            capture_output=True,
            text=True,
        )
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
        return
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass


def wait_for_services(web_url: str, api_url: str, timeout: int) -> None:
    print(f"Waiting for web {web_url}/login and api {api_url}/health ...")
    web_client = HttpClient(web_url)
    api_client = HttpClient(api_url)
    deadline = time.time() + timeout
    last_error = "not started"
    try:
        while time.time() < deadline:
            try:
                web_response = web_client.get("/login")
                api_response = api_client.get("/health")
                if web_response.status == 200 and api_response.status == 200:
                    payload = api_response.json()
                    print(f"Services ready (api mode={payload.get('mode', '?')}).")
                    return
                last_error = f"web={web_response.status} api={api_response.status}"
            except Exception as exc:  # noqa: BLE001 - keep polling during startup
                last_error = f"{type(exc).__name__}: {exc}"
            time.sleep(2)
    finally:
        web_client.close()
        api_client.close()
    raise RuntimeError(f"services did not become ready in {timeout}s ({last_error})")


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def wait_for_ports_free(ports: list[int], timeout: int = 15) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        busy = [port for port in ports if not port_free(port)]
        if not busy:
            return
        time.sleep(1)
    busy = [port for port in ports if not port_free(port)]
    raise RuntimeError(f"ports still in use: {busy}")


# ---------------------------------------------------------------------------
# Journey helpers
# ---------------------------------------------------------------------------


def follow(client: HttpClient, response: Response, expected_prefix: str = "") -> tuple[Response, str]:
    """Read Location and follow it with a GET, as a browser would after a form POST."""
    location = response.header("location")
    require(bool(location), f"response has no Location header (status {response.status})")
    if expected_prefix:
        require(
            location.startswith(expected_prefix),
            f"Location {location!r} does not start with {expected_prefix!r}",
        )
    page = client.get(location)
    require(page.status == 200, f"GET {location} -> {page.status}, expected 200")
    return page, location


def parse_sku_quantity(html: str, sku_code: str) -> int:
    index = html.find(sku_code)
    require(index >= 0, f"SKU {sku_code} not found on product page")
    segment = html[index : index + 2500]
    match = re.search(
        r'<span class="font-medium text-slate-800">\s*(\d+)\s*</span>',
        segment,
    )
    require(match is not None, f"quantity for {sku_code} not found in page HTML")
    return int(match.group(1))


def form_action_ids(html: str, prefix: str, suffix: str) -> list[str]:
    pattern = re.escape(prefix) + r"(\d+)" + re.escape(suffix)
    return re.findall(pattern, html)


def media_path(url: str) -> str:
    if url.startswith(("http://", "https://")):
        return urllib.parse.urlsplit(url).path
    return url.split("?", 1)[0]


# ---------------------------------------------------------------------------
# Test scenarios
# ---------------------------------------------------------------------------


def run_suite(web: HttpClient, api: HttpClient, runner: Runner) -> None:
    state: dict[str, Any] = {}

    def login() -> str:
        response = web.post(
            "/login/submit",
            data={"email": LOGIN_EMAIL, "password": LOGIN_PASSWORD},
        )
        require(
            response.status in (303, 307),
            f"POST /login/submit -> {response.status}, expected 303/307",
        )
        location = response.header("location")
        require(location == "/" or location.endswith("/"), f"unexpected login redirect {location!r}")
        set_cookie = response.header("set-cookie")
        require(AUTH_COOKIE in set_cookie, f"Set-Cookie missing {AUTH_COOKIE}: {set_cookie!r}")
        require(web.cookie(AUTH_COOKIE) is not None, "session cookie was not stored by the client")
        page, _ = follow(web, response, "/")
        require("商品池" in page.text, "home page did not render after login")
        return f"{response.status} -> {location}; {AUTH_COOKIE} captured"

    if not runner.run("login + capture session cookie", login):
        for name in (
            "home shows 5 products and 3 stores",
            "product 1 tabs return data",
            "generate diagnosis",
            "generate ad recommendation",
            "generate ad experiment",
            "agent create task",
            "agent approve pending approval",
            "agent revoke memory",
            "inventory inbound changes quantity",
            "CSV template BOM/header",
            "media image/video",
            "logout invalidates session",
        ):
            runner.skip(name, "blocked by login failure")
        return

    def home() -> str:
        page = web.get("/")
        require(page.status == 200, f"GET / -> {page.status}")
        html = page.text
        missing = [name for name in PRODUCT_NAMES if name not in html]
        require(not missing, f"missing products on home: {missing}")
        missing_stores = [name for name in STORE_NAMES if name not in html]
        require(not missing_stores, f"missing stores on home: {missing_stores}")
        product_ids = set(re.findall(r'href="/products/(\d+)(?:[?"#])', html))
        store_ids = set(re.findall(r'href="/stores/(\d+)(?:[?"#])', html))
        require(
            {"1", "2", "3", "4", "5"}.issubset(product_ids),
            f"expected product ids 1-5, saw {sorted(product_ids)}",
        )
        require(
            {"1", "2", "3"}.issubset(store_ids),
            f"expected store ids 1-3, saw {sorted(store_ids)}",
        )
        return f"{len(PRODUCT_NAMES)} product names, {len(STORE_NAMES)} store names visible"

    runner.run("home shows 5 products and 3 stores", home)

    def tabs() -> str:
        expectations = {
            "diagnosis": ["商品诊断", "定位判断", "价格带判断"],
            "main-images": ["主图方案", "生成主图"],
            "video": ["短视频脚本"],
            "assets": ["素材资产库", "个素材", "早餐场景首屏"],
            "jobs": ["生成任务中心", "已完成", "1001"],
            "ads": ["投放建议", "人群建议", "预算"],
        }
        media: set[str] = set()
        for tab, needles in expectations.items():
            page = web.get(f"/products/1?tab={tab}")
            require(page.status == 200, f"/products/1?tab={tab} -> {page.status}")
            missing = [needle for needle in needles if needle not in page.text]
            require(not missing, f"tab {tab} missing content: {missing}")
            media.update(MEDIA_RE.findall(page.text))
        state["media"] = media
        image_count = sum(1 for url in media if url.lower().endswith((".png", ".jpg", ".jpeg", ".webp")))
        video_count = sum(1 for url in media if url.lower().endswith(".mp4"))
        require(image_count > 0, "no image URLs found in product tabs")
        require(video_count > 0, "no video URLs found in product tabs")
        return f"{len(expectations)} tabs ok; {image_count} image / {video_count} video URLs"

    runner.run("product 1 tabs return data", tabs)

    def generate_diagnosis() -> str:
        response = web.post("/products/1/diagnoses/generate")
        require(response.status in (303, 307), f"diagnosis generate -> {response.status}")
        page, location = follow(web, response, "/products/1?tab=diagnosis")
        require("diagnosis=ok" in location, f"missing diagnosis=ok in {location!r}")
        require("诊断已更新" in page.text, "diagnosis success banner not rendered")
        return f"{response.status} -> {location}"

    runner.run("generate diagnosis", generate_diagnosis)

    def generate_ad() -> str:
        response = web.post("/products/1/ad-recommendations/generate")
        require(response.status in (303, 307), f"ad recommendation generate -> {response.status}")
        page, location = follow(web, response, "/products/1?tab=ads")
        require("ads=ok" in location, f"missing ads=ok in {location!r}")
        require("投放建议已更新" in page.text, "ad recommendation success banner not rendered")
        return f"{response.status} -> {location}"

    runner.run("generate ad recommendation", generate_ad)

    def generate_experiment() -> str:
        response = web.post("/products/1/ad-experiments/generate")
        require(response.status in (303, 307), f"ad experiment generate -> {response.status}")
        page, location = follow(web, response, "/products/1?tab=ads")
        require("experiment=generated" in location, f"missing experiment=generated in {location!r}")
        require("已生成投放实验计划" in page.text, "ad experiment success banner not rendered")
        return f"{response.status} -> {location}"

    runner.run("generate ad experiment", generate_experiment)

    def agent_task() -> str:
        response = web.post(
            "/agent/tasks/create",
            data={
                "workspace_id": "1",
                "product_id": "1",
                "workflow_key": "product_diagnosis_flow",
                "intent": "E2E 生成诊断",
            },
        )
        require(response.status in (303, 307), f"create agent task -> {response.status}")
        page, location = follow(web, response, "/agent?")
        require("result=created" in location, f"missing result=created in {location!r}")
        require("操作已提交" in page.text, "agent success banner not rendered")
        require("E2E 生成诊断" in page.text, "new agent task not visible in task center")
        return f"{response.status} -> {location}"

    runner.run("agent create task", agent_task)

    def agent_approval() -> str:
        before = web.get("/agent?workspace=1")
        require(before.status == 200, f"/agent -> {before.status}")
        pending = form_action_ids(
            before.text, 'action="/agent/approvals/', '/decision"'
        )
        require(bool(pending), "no pending approval form found in approval inbox")
        approval_id = pending[0]
        response = web.post(
            f"/agent/approvals/{approval_id}/decision",
            data={
                "workspace_id": "1",
                "decision": "approve",
                "note": "E2E approval",
            },
        )
        require(response.status in (303, 307), f"approval decision -> {response.status}")
        page, location = follow(web, response, "/agent?")
        require("result=approved" in location, f"missing result=approved in {location!r}")
        require("操作已提交" in page.text, "approval success banner not rendered")
        after = web.get("/agent?workspace=1")
        remaining = form_action_ids(
            after.text, 'action="/agent/approvals/', '/decision"'
        )
        require(
            approval_id not in remaining,
            f"approval #{approval_id} still pending after approval",
        )
        return f"approved #{approval_id}; pending before={len(pending)} after={len(remaining)}"

    runner.run("agent approve pending approval", agent_approval)

    def agent_memory() -> str:
        before = web.get("/agent?workspace=1")
        require(before.status == 200, f"/agent -> {before.status}")
        active = form_action_ids(before.text, 'action="/agent/memories/', '/revoke"')
        require(bool(active), "no active memory revoke form found")
        memory_id = active[0]
        response = web.post(
            f"/agent/memories/{memory_id}/revoke",
            data={"workspace_id": "1"},
        )
        require(response.status in (303, 307), f"memory revoke -> {response.status}")
        page, location = follow(web, response, "/agent?")
        require("result=memory-revoked" in location, f"missing result=memory-revoked in {location!r}")
        require("操作已提交" in page.text, "memory success banner not rendered")
        after = web.get("/agent?workspace=1")
        remaining = form_action_ids(after.text, 'action="/agent/memories/', '/revoke"')
        require(memory_id not in remaining, f"memory #{memory_id} still active after revoke")
        return f"revoked #{memory_id}; active before={len(active)} after={len(remaining)}"

    runner.run("agent revoke memory", agent_memory)

    def inventory() -> str:
        before_page = web.get("/products/1?tab=overview")
        require(before_page.status == 200, f"overview -> {before_page.status}")
        before_quantity = parse_sku_quantity(before_page.text, "OAT-12")
        response = web.post(
            "/products/1/skus/1/inventory-movements/create",
            data={
                "movement_type": "inbound",
                "quantity": "5",
                "reason": "E2E inbound",
                "operator_name": "E2E",
            },
        )
        require(response.status in (303, 307), f"inventory movement -> {response.status}")
        page, location = follow(web, response, "/products/1?tab=overview")
        require("inventory=updated" in location, f"missing inventory=updated in {location!r}")
        require("库存流水已登记" in page.text, "inventory success banner not rendered")
        after_quantity = parse_sku_quantity(page.text, "OAT-12")
        require(
            after_quantity == before_quantity + 5,
            f"OAT-12 quantity {before_quantity} -> {after_quantity}, expected +5",
        )
        return f"OAT-12 {before_quantity} -> {after_quantity}"

    runner.run("inventory inbound changes quantity", inventory)

    def templates() -> str:
        bff = web.get("/workspace/templates/products")
        require(bff.status == 200, f"BFF template -> {bff.status}")
        require("text/csv" in bff.header("content-type"), "BFF template is not CSV")
        require(
            "attachment" in bff.header("content-disposition").lower(),
            "BFF template is missing Content-Disposition attachment",
        )
        bff_first_line = bff.text.splitlines()[0].lstrip("\ufeff") if bff.text else ""
        require(
            bff_first_line.startswith("store_name,platform,name"),
            f"unexpected BFF CSV header: {bff_first_line[:80]!r}",
        )

        upstream = api.get("/api/v1/workspace/templates/products.csv")
        require(upstream.status == 200, f"upstream template -> {upstream.status}")
        require(
            upstream.content.startswith(b"\xef\xbb\xbf"),
            "upstream CSV template is missing the UTF-8 BOM",
        )
        upstream_text = upstream.content.decode("utf-8-sig")
        upstream_first_line = upstream_text.splitlines()[0]
        require(
            upstream_first_line.startswith("store_name,platform,name"),
            f"unexpected upstream CSV header: {upstream_first_line[:80]!r}",
        )
        return "BFF header ok; upstream UTF-8 BOM + header ok"

    runner.run("CSV template BOM/header", templates)

    def media() -> str:
        found: set[str] = set(state.get("media") or set())
        if not any(url.lower().endswith(".mp4") for url in found) or not any(
            url.lower().endswith((".png", ".jpg", ".jpeg", ".webp")) for url in found
        ):
            page = web.get("/products/1?tab=assets")
            found.update(MEDIA_RE.findall(page.text))
        images = [url for url in found if url.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))]
        videos = [url for url in found if url.lower().endswith(".mp4")]
        require(bool(images), "no image media URL found")
        require(bool(videos), "no video media URL found")

        image_response = api.get(media_path(images[0]))
        require(image_response.status == 200, f"image -> {image_response.status}")
        image_type = image_response.header("content-type")
        require(image_type.lower().startswith("image/"), f"image content-type {image_type!r}")
        require(len(image_response.content) > 1000, "image body is suspiciously small")

        video_response = api.get(media_path(videos[0]))
        require(video_response.status == 200, f"video -> {video_response.status}")
        video_type = video_response.header("content-type")
        require("video/mp4" in video_type.lower(), f"video content-type {video_type!r}")
        require(len(video_response.content) > 10000, "video body is suspiciously small")

        return (
            f"image {image_type} {len(image_response.content)}B; "
            f"video {video_type} {len(video_response.content)}B"
        )

    runner.run("media image/video", media)

    def logout() -> str:
        response = web.post("/logout")
        require(response.status in (303, 307), f"logout -> {response.status}")
        location = response.header("location")
        require(location == "/login" or location.endswith("/login"), f"logout redirect {location!r}")
        require(web.cookie(AUTH_COOKIE) is None, "auth cookie still present after logout")
        protected = web.get("/agent?workspace=1")
        require(
            protected.status in (303, 307),
            f"/agent after logout -> {protected.status}, expected redirect",
        )
        protected_location = protected.header("location")
        require(
            "/login" in protected_location,
            f"/agent after logout redirected to {protected_location!r}",
        )
        home_page = web.get("/")
        require(home_page.status == 200, f"home after logout -> {home_page.status}")
        require("登录" in home_page.text, "logged-out home is missing the login link")
        require("退出" not in home_page.text, "logged-out home still shows the logout control")
        return "cookie cleared; /agent -> /login; home shows login"

    runner.run("logout invalidates session", logout)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--keep",
        action="store_true",
        help="leave Docker containers / local processes running after the suite",
    )
    parser.add_argument(
        "--no-docker",
        action="store_true",
        help="do not start or stop anything; test the services at WEB_URL/API_URL",
    )
    parser.add_argument(
        "--no-build",
        action="store_true",
        help="reuse cached Docker images instead of passing --build to docker compose",
    )
    parser.add_argument(
        "--log",
        default=str(SCRIPT_DIR / "last_run.txt"),
        help="output log path (default: demo/tests/e2e/last_run.txt)",
    )
    parser.add_argument("--no-log", action="store_true", help="do not write an output log")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001 - best effort on older consoles
        pass

    log_path = Path(args.log).resolve()
    tee: Tee | None = None
    if not args.no_log:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        tee = Tee(sys.stdout, log_path)
        sys.stdout = tee  # type: ignore[assignment]

    web_url = os.environ.get("WEB_URL", f"http://127.0.0.1:{DEFAULT_WEB_PORT}").rstrip("/")
    api_url = os.environ.get("API_URL", f"http://127.0.0.1:{DEFAULT_API_PORT}").rstrip("/")
    web_port = urllib.parse.urlsplit(web_url).port or DEFAULT_WEB_PORT
    api_port = urllib.parse.urlsplit(api_url).port or DEFAULT_API_PORT

    print("=" * 104)
    print("Commerce Operations Assistant - fixed-data demo E2E")
    print(f"Started: {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    print(f"WEB_URL={web_url}")
    print(f"API_URL={api_url}")
    print(f"ROOT={ROOT}")
    print(f"Mode: {'external (--no-docker)' if args.no_docker else 'docker compose preferred'}")
    print("=" * 104)

    runtime_kind: str | None = None
    local_runtime: LocalRuntime | None = None
    setup_error: str | None = None

    if not args.no_docker:
        try:
            if not docker_available():
                raise RuntimeError("Docker daemon is not available")
            runtime_kind = start_docker(
                api_port,
                web_port,
                web_url,
                api_url,
                build=not args.no_build,
            )
        except Exception as exc:  # noqa: BLE001 - fall back to local uvicorn + next dev
            setup_error = f"{type(exc).__name__}: {exc}"
            print(f"\nDocker startup failed: {setup_error}")
            print("Falling back to local uvicorn + next dev on the same ports ...")
            try:
                stop_docker()
            except Exception:  # noqa: BLE001 - best-effort cleanup of partial stack
                pass
            try:
                local_runtime = start_local(api_port, web_port, api_url, web_url)
                runtime_kind = "local"
            except Exception as local_exc:  # noqa: BLE001
                print(f"\nLocal fallback also failed: {type(local_exc).__name__}: {local_exc}")
                print(f"Docker error: {setup_error}")
                if tee:
                    tee.close()
                    sys.stdout = sys.__stdout__
                return 1
    else:
        try:
            wait_for_services(web_url, api_url, timeout=20)
        except Exception as exc:  # noqa: BLE001
            print(f"\nExternal services are not ready: {type(exc).__name__}: {exc}")
            if tee:
                tee.close()
                sys.stdout = sys.__stdout__
            return 1

    web = HttpClient(web_url)
    api = HttpClient(api_url)
    runner = Runner()
    exit_code = 0
    try:
        run_suite(web, api, runner)
    except Exception as exc:  # noqa: BLE001 - never lose the report
        runner.add("suite crashed", False, f"{type(exc).__name__}: {exc}")
    finally:
        web.close()
        api.close()
        if args.keep:
            runner.add("teardown", True, "skipped because --keep was provided")
            print("\nKeeping the stack running (--keep).")
            if runtime_kind == "docker":
                print(
                    "Stop it with: docker compose -p eoa-e2e "
                    f"-f {COMPOSE_FILE} down"
                )
            elif local_runtime is not None:
                print(
                    f"Local processes: api pid={local_runtime.api_process.pid}, "
                    f"web pid={local_runtime.web_process.pid}"
                )
        elif args.no_docker:
            runner.add("teardown", True, "external services left untouched (--no-docker)")
        else:
            try:
                if runtime_kind == "docker":
                    stop_docker()
                elif runtime_kind == "local" and local_runtime is not None:
                    local_runtime.stop()
                wait_for_ports_free([web_port, api_port])
                runner.add(
                    "teardown",
                    True,
                    f"containers/processes stopped; ports {web_port}/{api_port} free",
                )
            except Exception as exc:  # noqa: BLE001
                runner.add("teardown", False, f"{type(exc).__name__}: {exc}")

    runner.print_table()
    passed, failed, _ = runner.summary()
    print(f"\nWEB_URL={web_url}")
    print(f"API_URL={api_url}")
    if failed:
        print("Some scenarios failed.")
        exit_code = 1
    else:
        print("All scenarios passed.")
    if not args.no_log:
        print(f"Log written to {log_path}")
    print(f"Finished: {datetime.now(timezone.utc).isoformat(timespec='seconds')}")

    if tee:
        tee.close()
        sys.stdout = sys.__stdout__
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
