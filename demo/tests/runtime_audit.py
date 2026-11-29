#!/usr/bin/env python
"""Runtime audit for the fixed-data demo backend.

Every mode runs in its own process so module-level in-memory state starts from
the imported snapshot. Run from anywhere; the script inserts demo/api on
sys.path itself.

Modes:
  import-audit   import app.main and report loaded DB/queue/HTTP client modules
  env-audit      set DATABASE_URL/REDIS_URL/etc. to garbage, then serve /health
  network-audit  block non-loopback sockets, exercise every GET + POSTs
  state-create   count products, create one, count again (fresh process)
  state-verify   count products and confirm an id is gone (fresh process)
  state-cycle    run state-create then state-verify in fresh subprocesses
  snapshot       fixed-order GET responses as canonical JSON (fresh process)
  determinism    run snapshot twice in fresh subprocesses and compare bytes
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
API_DIR = TEST_DIR.parent / "api"
ROUTES_FILE = TEST_DIR / "expected_routes.txt"

# Third-party clients that would imply a database / queue / external service.
FORBIDDEN_THIRD_PARTY = {
    "sqlalchemy",
    "pymysql",
    "psycopg",
    "psycopg2",
    "asyncpg",
    "redis",
    "celery",
    "kombu",
    "alembic",
    "httpx",
    "httpx2",
    "requests",
    "openai",
    "boto3",
    "urllib3",
}

PARAM_VALUES = {
    "run_id": "301",
    "product_id": "1",
    "short_code": "demo-oat",
    "store_id": "1",
    "workspace_id": "1",
    "task_id": "101",
}

# Representative writes: create/update paths across every domain. Invalid
# bodies still prove no outbound call happens; these are valid where cheap.
POST_CASES: list[tuple[str, dict | None]] = [
    ("/api/v1/auth/login", {"email": "owner@demo.local", "password": "demo123456"}),
    ("/api/v1/products", {"name": "网络审计临时商品", "store_id": 1, "price": "1.23"}),
    ("/api/v1/stores", {"name": "网络审计临时店铺", "platform": "douyin"}),
    ("/api/v1/users", {"name": "审计用户", "email": "audit@demo.local"}),
    ("/api/v1/products/1/skus", {"sku_code": "AUDIT-1", "name": "审计规格", "price": "9.90"}),
    (
        "/api/v1/products/1/skus/1/inventory-movements",
        {"movement_type": "inbound", "quantity_delta": 1},
    ),
    ("/api/v1/products/1/diagnoses/generate", None),
    ("/api/v1/products/1/ad-recommendations/generate", None),
    ("/api/v1/products/1/promotion-links/generate", None),
    ("/api/v1/products/1/creative-plans/video-scripts/generate", None),
    ("/api/v1/products/1/review-reports/generate", None),
    ("/api/v1/products/1/agent-runs", {"intent": "检查库存"}),
    ("/api/v1/workspaces/1/agent/tasks", {"intent": "生成商品诊断"}),
    ("/api/v1/workspaces/1/agent/conversations", {"title": "审计会话"}),
    (
        "/api/v1/workspaces/1/agent/memories",
        {"scope_type": "workspace", "memory_key": "audit.key", "content": {"note": "audit"}},
    ),
    ("/api/v1/workspaces/1/agent/approvals/201/decision", {"decision": "approve"}),
    ("/api/v1/model-settings/test", {"target": "text"}),
    ("/api/v1/workspace/imports/products", {"csv_text": "name,platform\n审计商品,douyin\n", "commit": False}),
    ("/api/v1/products/1/assets/sync", None),
    ("/api/v1/products/1/competitors/import-url", {"url": "https://example.com/item/1"}),
    ("/api/v1/workspace/competitor-monitors/run-due", None),
    # Keep last: this endpoint restores the demo snapshot.
    ("/api/v1/workspace/demo-data", None),
]


def _load_app():
    api_dir = str(API_DIR)
    if api_dir not in sys.path:
        sys.path.insert(0, api_dir)
    import app.main as main_module

    return main_module.app


def _client(app, *, follow_redirects: bool = False):
    from fastapi.testclient import TestClient

    return TestClient(app, follow_redirects=follow_redirects)


def read_expected_routes() -> list[tuple[str, str]]:
    routes: list[tuple[str, str]] = []
    for raw in ROUTES_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        method, path = line.split(None, 1)
        routes.append((method.upper(), path.strip()))
    return routes


def _fill_path(path: str) -> str:
    def repl(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in PARAM_VALUES:
            raise KeyError(f"no audit value for path parameter {name!r} in {path}")
        return PARAM_VALUES[name]

    return re.sub(r"\{([a-z_]+)\}", repl, path)


def _json_print(payload: dict) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


# ---------------------------------------------------------------------------
# 1) import audit
# ---------------------------------------------------------------------------


def cmd_import_audit() -> None:
    before = set(sys.modules)
    app = _load_app()
    imported = set(sys.modules) - before
    roots = {name.split(".")[0] for name in sys.modules}
    forbidden = sorted(roots & FORBIDDEN_THIRD_PARTY)
    socket_loaded = "socket" in sys.modules
    openapi_paths = len(app.openapi().get("paths", {}))
    result = {
        "mode": "import-audit",
        "forbidden_third_party_loaded": forbidden,
        "stdlib_socket_loaded": socket_loaded,
        "socket_origin": (
            "stdlib socket comes in transitively via fastapi.websockets -> "
            "starlette.websockets -> anyio._core._sockets; demo/api code never imports it"
            if socket_loaded
            else "not loaded"
        ),
        "modules_imported_by_app_main": len(imported),
        "openapi_path_count": openapi_paths,
        "pass": not forbidden,
    }
    _json_print(result)
    raise SystemExit(0 if result["pass"] else 1)


# ---------------------------------------------------------------------------
# 2) environment independence
# ---------------------------------------------------------------------------


def cmd_env_audit() -> None:
    garbage = {
        "DATABASE_URL": "postgresql+psycopg://garbage:garbage@203.0.113.9:5432/garbage",
        "REDIS_URL": "redis://203.0.113.9:6379/0",
        "MYSQL_URL": "mysql+pymysql://garbage:garbage@203.0.113.9:3306/garbage",
        "POSTGRES_PASSWORD": "garbage-should-not-be-read",
        "CELERY_BROKER_URL": "redis://203.0.113.9:6379/1",
        "OPENAI_API_KEY": "sk-garbage-should-not-be-read",
    }
    os.environ.update(garbage)
    app = _load_app()
    with _client(app) as client:
        health = client.get("/health")
        products = client.get("/api/v1/products")
        detail = client.get("/api/v1/products/1")
    result = {
        "mode": "env-audit",
        "garbage_env_set": sorted(garbage),
        "health_status": health.status_code,
        "health_body": health.json(),
        "products_status": products.status_code,
        "products_count": len(products.json()),
        "product_detail_status": detail.status_code,
        "pass": (
            health.status_code == 200
            and health.json().get("database") == "disabled"
            and products.status_code == 200
            and len(products.json()) == 5
            and detail.status_code == 200
        ),
    }
    _json_print(result)
    raise SystemExit(0 if result["pass"] else 1)


# ---------------------------------------------------------------------------
# 3) network audit
# ---------------------------------------------------------------------------


class NetworkGuard:
    """Allow loopback (needed by asyncio's Windows self-pipe), block the rest."""

    def __init__(self) -> None:
        self.outbound: list[tuple[str, object]] = []
        self.loopback_count = 0
        self._originals: dict[str, object] = {}

    @staticmethod
    def _is_local(address: object) -> bool:
        if isinstance(address, (str, bytes)):
            host = address.decode() if isinstance(address, bytes) else address
            return host in {"localhost", "127.0.0.1", "::1", ""}
        if isinstance(address, tuple) and address:
            host = str(address[0])
            return host in {"localhost", "127.0.0.1", "::1", ""} or host.startswith("127.")
        return False

    def install(self) -> None:
        guard = self
        socket_module = socket

        self._originals["connect"] = socket_module.socket.connect
        self._originals["connect_ex"] = socket_module.socket.connect_ex
        self._originals["create_connection"] = socket_module.create_connection
        self._originals["getaddrinfo"] = socket_module.getaddrinfo

        original_connect = self._originals["connect"]
        original_connect_ex = self._originals["connect_ex"]
        original_create_connection = self._originals["create_connection"]
        original_getaddrinfo = self._originals["getaddrinfo"]

        def guarded_connect(sock, address):
            if guard._is_local(address):
                guard.loopback_count += 1
                return original_connect(sock, address)  # type: ignore[misc]
            guard.outbound.append(("connect", address))
            raise RuntimeError(f"outbound network blocked: connect {address!r}")

        def guarded_connect_ex(sock, address):
            if guard._is_local(address):
                guard.loopback_count += 1
                return original_connect_ex(sock, address)  # type: ignore[misc]
            guard.outbound.append(("connect_ex", address))
            raise RuntimeError(f"outbound network blocked: connect_ex {address!r}")

        def guarded_create_connection(address, *args, **kwargs):
            if guard._is_local(address):
                guard.loopback_count += 1
                return original_create_connection(address, *args, **kwargs)  # type: ignore[misc]
            guard.outbound.append(("create_connection", address))
            raise RuntimeError(f"outbound network blocked: create_connection {address!r}")

        def guarded_getaddrinfo(host, *args, **kwargs):
            if host is None or guard._is_local(host):
                return original_getaddrinfo(host, *args, **kwargs)  # type: ignore[misc]
            guard.outbound.append(("getaddrinfo", host))
            raise RuntimeError(f"outbound DNS blocked: getaddrinfo {host!r}")

        socket_module.socket.connect = guarded_connect  # type: ignore[assignment]
        socket_module.socket.connect_ex = guarded_connect_ex  # type: ignore[assignment]
        socket_module.create_connection = guarded_create_connection  # type: ignore[assignment]
        socket_module.getaddrinfo = guarded_getaddrinfo  # type: ignore[assignment]

    def remove(self) -> None:
        socket.socket.connect = self._originals["connect"]  # type: ignore[assignment]
        socket.socket.connect_ex = self._originals["connect_ex"]  # type: ignore[assignment]
        socket.create_connection = self._originals["create_connection"]  # type: ignore[assignment]
        socket.getaddrinfo = self._originals["getaddrinfo"]  # type: ignore[assignment]


def cmd_network_audit() -> None:
    guard = NetworkGuard()
    app = _load_app()
    statuses: dict[str, int] = {}
    errors: list[str] = []
    guard.install()
    try:
        with _client(app) as client:
            for method, path in read_expected_routes():
                if method != "GET":
                    continue
                filled = _fill_path(path)
                try:
                    response = client.request(method, filled)
                    statuses[f"{method} {filled}"] = response.status_code
                except Exception as exc:  # noqa: BLE001 - record, do not hide
                    errors.append(f"{method} {filled}: {type(exc).__name__}: {exc}")
            for path, body in POST_CASES:
                try:
                    response = client.post(path, json=body) if body is not None else client.post(path)
                    statuses[f"POST {path}"] = response.status_code
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"POST {path}: {type(exc).__name__}: {exc}")
    finally:
        guard.remove()

    result = {
        "mode": "network-audit",
        "requests": len(statuses),
        "nonlocal_connection_attempts": guard.outbound,
        "loopback_self_pipe_connects_allowed": guard.loopback_count,
        "request_errors": errors,
        "status_histogram": _histogram(statuses.values()),
        "non_2xx": {k: v for k, v in statuses.items() if not 200 <= v < 300},
        "pass": not guard.outbound and not errors,
    }
    _json_print(result)
    raise SystemExit(0 if result["pass"] else 1)


def _histogram(values) -> dict[str, int]:
    hist: dict[str, int] = {}
    for value in values:
        key = str(value)
        hist[key] = hist.get(key, 0) + 1
    return dict(sorted(hist.items()))


# ---------------------------------------------------------------------------
# 4) state audit
# ---------------------------------------------------------------------------


def cmd_state_create() -> None:
    app = _load_app()
    with _client(app) as client:
        before_rows = client.get("/api/v1/products").json()
        created = client.post(
            "/api/v1/products",
            json={"name": "审计临时商品-重启验证", "store_id": 1, "price": "1.23"},
        )
        after_rows = client.get("/api/v1/products").json()
        fetched = client.get(f"/api/v1/products/{created.json()['id']}")
    result = {
        "mode": "state-create",
        "count_before": len(before_rows),
        "create_status": created.status_code,
        "created_id": created.json().get("id"),
        "count_after": len(after_rows),
        "created_visible_via_get": fetched.status_code,
        "pass": (
            created.status_code == 201
            and len(after_rows) == len(before_rows) + 1
            and fetched.status_code == 200
        ),
    }
    _json_print(result)
    raise SystemExit(0 if result["pass"] else 1)


def cmd_state_verify() -> None:
    created_id = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    app = _load_app()
    with _client(app) as client:
        rows = client.get("/api/v1/products").json()
        fetched = client.get(f"/api/v1/products/{created_id}")
        names = [row.get("name") for row in rows]
    result = {
        "mode": "state-verify",
        "count": len(rows),
        "names": names,
        "created_id": created_id,
        "created_id_status": fetched.status_code,
        "pass": len(rows) == 5 and fetched.status_code == 404,
    }
    _json_print(result)
    raise SystemExit(0 if result["pass"] else 1)


def cmd_state_cycle() -> None:
    create = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "state-create"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(API_DIR),
    )
    if create.returncode != 0:
        print(create.stdout)
        print(create.stderr, file=sys.stderr)
        raise SystemExit(create.returncode)
    created = json.loads(create.stdout)
    verify = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "state-verify", str(created["created_id"])],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(API_DIR),
    )
    if verify.returncode != 0:
        print(verify.stdout)
        print(verify.stderr, file=sys.stderr)
        raise SystemExit(verify.returncode)
    verified = json.loads(verify.stdout)
    result = {
        "mode": "state-cycle",
        "process_1": created,
        "process_2": verified,
        "pass": created["pass"] and verified["pass"],
    }
    _json_print(result)
    raise SystemExit(0 if result["pass"] else 1)


# ---------------------------------------------------------------------------
# 5) fixed-data determinism
# ---------------------------------------------------------------------------


def cmd_snapshot() -> None:
    app = _load_app()
    records: list[dict] = []
    with _client(app) as client:
        for method, path in read_expected_routes():
            if method != "GET":
                continue
            filled = _fill_path(path)
            response = client.get(filled)
            body = response.content
            record = {
                "method": method,
                "path": filled,
                "status": response.status_code,
                "content_type": response.headers.get("content-type"),
                "location": response.headers.get("location"),
                "body_len": len(body),
                "body_sha256": hashlib.sha256(body).hexdigest(),
            }
            if "json" in (record["content_type"] or ""):
                record["body"] = response.json()
            else:
                record["body_text"] = body.decode("utf-8", errors="replace")
            records.append(record)
    snapshot = {"mode": "snapshot", "count": len(records), "responses": records}
    # Emit raw UTF-8 bytes; no newline translation, so comparisons are byte-exact.
    sys.stdout.buffer.write(
        json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )


def cmd_determinism() -> None:
    snapshots: list[bytes] = []
    for _ in range(2):
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "snapshot"],
            capture_output=True,
            cwd=str(API_DIR),
        )
        if proc.returncode != 0:
            print(proc.stdout.decode("utf-8", errors="replace"))
            print(proc.stderr.decode("utf-8", errors="replace"), file=sys.stderr)
            raise SystemExit(proc.returncode)
        snapshots.append(proc.stdout)
    first, second = snapshots
    identical = first == second
    detail = None
    if not identical:
        one = json.loads(first.decode("utf-8"))
        two = json.loads(second.decode("utf-8"))
        for left, right in zip(one["responses"], two["responses"]):
            if left != right:
                detail = {"path": left["path"], "first": left, "second": right}
                break
    result = {
        "mode": "determinism",
        "snapshot_1_bytes": len(first),
        "snapshot_2_bytes": len(second),
        "snapshot_1_sha256": hashlib.sha256(first).hexdigest(),
        "snapshot_2_sha256": hashlib.sha256(second).hexdigest(),
        "byte_identical": identical,
        "first_difference": detail,
        "pass": identical,
    }
    _json_print(result)
    raise SystemExit(0 if result["pass"] else 1)


MODES = {
    "import-audit": cmd_import_audit,
    "env-audit": cmd_env_audit,
    "network-audit": cmd_network_audit,
    "state-create": cmd_state_create,
    "state-verify": cmd_state_verify,
    "state-cycle": cmd_state_cycle,
    "snapshot": cmd_snapshot,
    "determinism": cmd_determinism,
}


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in MODES:
        print(f"usage: {Path(__file__).name} {{{'|'.join(MODES)}}}", file=sys.stderr)
        raise SystemExit(2)
    MODES[sys.argv[1]]()


if __name__ == "__main__":
    main()
