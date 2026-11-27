# Demo E2E acceptance suite

Repeatable browser-level acceptance tests for the fixed-data demo. The suite drives
the same HTTP journey a user takes through the Next.js BFF:

```text
test client -> Next.js web/BFF (:3020) -> FastAPI demo API (:8050)
```

Direct API calls are used only for browser assets and the upstream CSV download
(images, videos, and the UTF-8 BOM check on the template file itself).

## One-command usage

From the repository root:

```bash
python demo/tests/e2e/run_e2e.py
```

The script starts an isolated Docker Compose project named `eoa-e2e` on
`127.0.0.1:3020` (web) and `127.0.0.1:8050` (api), runs every scenario, writes
the table to `demo/tests/e2e/last_run.txt`, then tears the stack down and checks
that both ports are free.

Always use the project name above: it avoids colliding with a demo started from
the README (`ecommerce-operation-assistant-demo`) or other worktrees on 3000/8020.

## Prerequisites

Docker path (preferred):

- Docker Engine 24+ with Compose v2 (`docker compose version`)
- Free ports `3020` and `8050`
- Network access on first run for base images / npm and pip packages

Local fallback (used automatically when Docker is unavailable or startup fails):

- Python 3.11+ with `demo/api/requirements.txt` installed
  (`fastapi`, `uvicorn[standard]`)
- Node.js 20+ and `web/node_modules` (`npm ci` in `web/`)
- The same free ports `3020` and `8050`; the fallback never uses 3000/3001/8030

`httpx` is used when installed; otherwise the suite falls back to the Python
standard library (`urllib` + `http.cookiejar`).

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `WEB_URL` | `http://127.0.0.1:3020` | Next.js web/BFF base URL |
| `API_URL` | `http://127.0.0.1:8050` | Browser-reachable demo API base URL |

The Docker orchestration passes these values as `DEMO_WEB_PORT`,
`DEMO_API_PORT`, and `NEXT_PUBLIC_API_BASE_URL`, so the browser-facing asset
links match `API_URL`.

## Options

| Flag | Effect |
| --- | --- |
| `--keep` | Leave containers/processes running after the suite |
| `--no-docker` | Do not start or stop anything; test `WEB_URL` / `API_URL` as-is |
| `--no-build` | Reuse cached Docker images (skip `docker compose --build`) |
| `--log PATH` | Write the transcript somewhere other than `last_run.txt` |
| `--no-log` | Do not write a transcript |

Examples:

```bash
# Test an already running stack, no orchestration
WEB_URL=http://127.0.0.1:3020 API_URL=http://127.0.0.1:8050 \
  python demo/tests/e2e/run_e2e.py --no-docker

# Start the stack, test it, and leave it up for manual inspection
python demo/tests/e2e/run_e2e.py --keep

# Faster repeat run using cached images
python demo/tests/e2e/run_e2e.py --no-build
```

## Scenarios

1. **Login**: `POST /login/submit` with form data, capture the `Set-Cookie`
   (`eo_auth_token`), follow the redirect, and render the home page.
2. **Home**: 5 fixed products and 3 fixed stores are visible.
3. **Product 1 tabs**: diagnosis, main image plans, video scripts, generated
   assets, generation jobs, and ad recommendations all render data.
4. **Generate diagnosis**: BFF POST succeeds and the page shows the success banner.
5. **Generate ad recommendation**: same success flow.
6. **Generate ad experiment**: same success flow.
7. **Agent task**: create a `product_diagnosis_flow` task and see it in the task center.
8. **Agent approval**: approve the first pending approval; it disappears from the inbox.
9. **Agent memory**: revoke an active memory; it disappears from the active list.
10. **Inventory**: an inbound movement of 5 increases SKU `OAT-12` by exactly 5.
11. **CSV template**: BFF download has the CSV header and attachment header; the
    upstream template has the UTF-8 BOM (`EF BB BF`) and the same header.
12. **Media**: a generated PNG returns `200 image/*`; a generated MP4 returns
    `200 video/mp4`.
13. **Logout**: the auth cookie is cleared, `/agent` redirects to `/login`, and the
    home page shows the login link instead of the logout control.

## Expected output

```text
========================================================================================================
#   STATUS   SCENARIO                                    DETAIL
========================================================================================================
1   PASS     login + capture session cookie              303 -> /; eo_auth_token captured
2   PASS     home shows 5 products and 3 stores          5 product names, 3 store names visible
3   PASS     product 1 tabs return data                  6 tabs ok; 4 image / 4 video URLs
4   PASS     generate diagnosis                          307 -> /products/1?tab=diagnosis&diagnosis=ok
5   PASS     generate ad recommendation                 307 -> /products/1?tab=ads&ads=ok
6   PASS     generate ad experiment                      307 -> /products/1?tab=ads&experiment=generated
7   PASS     agent create task                           303 -> /agent?workspace=1&result=created#task-center
8   PASS     agent approve pending approval              approved #202; pending before=2 after=0
9   PASS     agent revoke memory                         revoked #4; active before=4 after=3
10  PASS     inventory inbound changes quantity          OAT-12 36 -> 41
11  PASS     CSV template BOM/header                     BFF header ok; upstream UTF-8 BOM + header ok
12  PASS     media image/video                           image image/png 151027B; video video/mp4 1366529B
13  PASS     logout invalidates session                  cookie cleared; /agent -> /login; home shows login
14  PASS     teardown                                    containers/processes stopped; ports 3020/8050 free
========================================================================================================
RESULT: 14 passed, 0 failed, 0 skipped
```

Exit code is `0` only when every scenario (and teardown, unless `--keep` /
`--no-docker`) passes. The transcript, including orchestration command lines, scenario details
and the final table, is written to `last_run.txt` on every run. Docker's own
build progress is streamed to the console but is not duplicated into the file.

## Notes and known gaps

- Docker runs use `--force-recreate`, so the demo API starts from its fixed
  initial state on every invocation. This is required because the demo keeps
  writes in process memory. `--no-docker` does **not** reset state: restart the
  demo API container/process before re-running against a long-lived stack,
  otherwise the pending approvals have already been consumed.
- The Next.js template route re-encodes the upstream CSV through
  `response.text()`, which drops the UTF-8 BOM. The suite therefore asserts the
  BOM on the upstream template URL (`API_URL/api/v1/workspace/templates/...`)
  and asserts the header plus `Content-Disposition` through the BFF route. Fixing
  the BFF to forward raw bytes would let the BOM assertion move fully to the BFF.
- The suite assumes the fixed seed data: product 1, SKU 1 (`OAT-12`), workspace 1,
  two pending approvals, and at least one active memory. Changes to
  `demo/api/app/domains/*.py` seed data may require updating these assertions.
- Tests run sequentially against one shared session because the demo has no user
  isolation.
