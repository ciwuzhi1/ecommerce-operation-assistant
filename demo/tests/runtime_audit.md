# 演示后端零数据库 / 零外部依赖运行时审计

- 审计日期：2026-11-27
- 工作树：`D:\workspace\Commerce-Operations-Assistant-demo`，分支 `feature/docker-demo`
- HEAD：`012b79260d60cf1151aa0fd2afd28480cbdddbd0`
- 运行环境：Windows 10.0.26200 x64、Python 3.12.8、FastAPI 0.139.2、Starlette 1.6.0、Docker 29.2.1、Docker Compose v5.0.2
- 审计对象：当前**工作树文件**（审计前已存在未提交改动：`demo/api/app/main.py`、`common.py`、`agent.py`，以及 web/tests/docs 若干；本审计未修改任何代码/配置/文档）
- 新增文件：本文件、`demo/tests/runtime_audit.py`（审计脚本，可重复执行）

## 结论总览

| # | 检查项 | 结果 | 关键证据 |
|---|---|---|---|
| 1 | 静态：无数据库/队列/外部服务客户端 | **PASS** | 9 类关键词仅 1 处注释命中，无 socket/HTTP 客户端调用 |
| 2 | 导入：不加载第三方 DB/队列/HTTP 库 | **PASS** | 350 个模块中禁用库 0 个；stdlib `socket` 仅由 FastAPI 传递引入 |
| 2b | 环境变量无关性 | **PASS** | `DATABASE_URL`/`REDIS_URL` 等设为垃圾值后 `/health`、商品接口正常 |
| 3 | 网络：无任何外连尝试 | **PASS** | 26 个 GET + 22 个 POST，48 次请求，非回环连接尝试 0 次 |
| 4 | 状态：写操作仅进程内，重启复原 | **PASS** | 5 → 创建后 6 → 新进程 5，新商品 404 |
| 5 | Compose：仅 api + web，无 DB/队列/卷 | **PASS** | `config --services` = api, web；无 volumes、无 external network |
| 6 | 密钥：无真实凭据入库/入镜像 | **PASS** | 高置信度密钥模式 0 命中；仅演示账号与掩码占位 |
| 7 | 固定数据确定性 | **PASS（有 1 条风险）** | 26 个 GET 的 99,052 字节响应两次进程逐字节一致；短链 GET 会累加点击 |

---

## 1. 静态审计

### 1.1 禁用库关键词

```bash
grep -rniE "sqlalchemy|pymysql|psycopg|asyncpg|redis|celery|kombu|alembic|httpx|requests|openai|boto3" \
  demo/api --include=*.py | grep -v __pycache__
```

输出（唯一命中，且只是返回体描述文字）：

```text
demo/api/app/main.py:22:    description="不连接 MySQL / Redis / PostgreSQL，所有接口返回固定的可演示数据。",
```

### 1.2 socket / HTTP 客户端 / 连接调用

```bash
grep -rnE "socket|urllib\.request|urlopen|http\.client|aiohttp|connect\(" \
  demo/api --include=*.py | grep -v __pycache__
# exit=1，无任何命中
```

`demo/api` 中没有 `import socket`、`requests`、`httpx`、`urllib.request`，也没有 `connect(` 调用。唯一与 URL 相关的导入是 `catalog.py:12` 的 `from urllib.parse import urlsplit`（纯字符串解析）。

补充检索 `kafka|rabbit|mongo|elasticsearch|s3|firebase|stripe|sentry|datadog`：无命中。

代码中存在 15 个外部主机名（`api.deepseek.com`、`visual.volcengineapi.com`、`detail.tmall.com`、`haohuo.jinritemai.com`、`item.jd.com`、`item.taobao.com`、`www.douyin.com`、`demo.local`），但全部是展示用字符串（模型配置的 `base_url`、商品/竞品 URL）。`POST /api/v1/model-settings/test` 的实现（`misc.py:709-720`）明确“不发起真实请求，固定返回成功结果”；网络审计也确认该请求无外连。

### 1.3 环境变量读取

```bash
grep -rnE "os\.environ|getenv|DATABASE_URL|REDIS_URL" demo/api --include=*.py | grep -v __pycache__
# exit=1，无任何命中
```

应用代码完全不读取环境变量；`docker-compose.demo.yml:38` 的 `DEMO_MODE=true` 也未被任何代码读取，属于无效但无害的声明。

### 1.4 依赖清单

`demo/api/requirements.txt`（全文 2 行）：

```text
1  fastapi>=0.115,<1.0
2  uvicorn[standard]>=0.30,<1.0
```

没有数据库驱动、ORM、迁移工具、Redis/Celery 客户端、HTTP 客户端或云 SDK。

### 1.5 Dockerfile

`demo/api/Dockerfile` 关键行：

```text
10  ARG PYTHON_IMAGE=python:3.12-slim
12  FROM ${PYTHON_IMAGE}
23  COPY requirements.txt ./
24  RUN pip install --no-cache-dir -r requirements.txt
27  COPY app ./app
28  COPY assets ./assets
30-32  groupadd/useradd/chown（UID/GID 10001）
34  USER demo
38-39  HEALTHCHECK ... urllib.request.urlopen('http://127.0.0.1:8000/health')
41  CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

没有 `apt-get`/`apk`/`curl`/`wget`，没有数据库客户端，没有额外 pip 包。唯一的网络调用是容器内回环健康检查 `127.0.0.1:8000`。

**结果：PASS。**

---

## 2. 导入审计

### 2.1 全新进程导入 `app.main`

```bash
cd demo/api && python ../tests/runtime_audit.py import-audit
```

```json
{
  "forbidden_third_party_loaded": [],
  "mode": "import-audit",
  "modules_imported_by_app_main": 350,
  "openapi_path_count": 78,
  "pass": true,
  "socket_origin": "stdlib socket comes in transitively via fastapi.websockets -> starlette.websockets -> anyio._core._sockets; demo/api code never imports it",
  "stdlib_socket_loaded": true
}
```

说明：

- 禁用的第三方根模块（sqlalchemy/pymysql/psycopg/asyncpg/redis/celery/kombu/alembic/httpx/requests/openai/boto3/urllib3）**一个都没有加载**。
- 标准库 `socket` 会被加载，但来源是 FastAPI 自身：`python -X importtime` 显示 `fastapi.websockets -> starlette.websockets -> anyio._core._sockets -> socket`；`demo/api` 源码没有导入它，运行时也没有用它建立连接（见第 3 项）。
- 78 个 OpenAPI path 对应 `expected_routes.txt` 的 88 个 method+path 组合（同一 path 多个方法）。

### 2.2 环境变量垃圾值

```bash
cd demo/api && python ../tests/runtime_audit.py env-audit
```

设置 `DATABASE_URL`、`REDIS_URL`、`MYSQL_URL`、`POSTGRES_PASSWORD`、`CELERY_BROKER_URL`、`OPENAI_API_KEY` 为不可达/垃圾值后再导入并请求：

```json
{
  "garbage_env_set": ["CELERY_BROKER_URL","DATABASE_URL","MYSQL_URL","OPENAI_API_KEY","POSTGRES_PASSWORD","REDIS_URL"],
  "health_body": {"database": "disabled", "mode": "demo", "status": "ok"},
  "health_status": 200,
  "product_detail_status": 200,
  "products_count": 5,
  "pass": true,
  "products_status": 200
}
```

`/health` 明确返回 `"database": "disabled"`，商品列表仍为固定的 5 条。**结果：PASS。**

---

## 3. 网络审计

方法：在每个请求前把 `socket.socket.connect`、`connect_ex`、`socket.create_connection`、`socket.getaddrinfo` 替换为守卫；非回环地址记录并抛异常。Windows 上 asyncio 会为 TestClient 事件循环建立本地回环 self-pipe，因此允许 `127.0.0.1/::1/localhost` 并单独计数。TestClient 关闭重定向跟随，避免 307 跳到外部商品页。

```bash
cd demo/api && python ../tests/runtime_audit.py network-audit
```

```json
{
  "loopback_self_pipe_connects_allowed": 1,
  "mode": "network-audit",
  "non_2xx": {"GET /api/v1/links/r/demo-oat": 307},
  "nonlocal_connection_attempts": [],
  "pass": true,
  "request_errors": [],
  "requests": 48,
  "status_histogram": {"200": 31, "201": 14, "202": 2, "307": 1}
}
```

- 26 个 GET 全部执行（`expected_routes.txt` 中所有 GET）；另执行 22 个代表性 POST（登录、建商品/店铺/用户/SKU、库存流水、诊断/广告/短链/视频脚本/复盘生成、Agent 任务/会话/记忆/审批、模型连通性测试、CSV 导入、素材同步、竞品导入、定时任务、demo-data 重置）。
- **非回环连接尝试 0 次，DNS 查询 0 次，请求异常 0 次。**
- 唯一非 2xx 是短链接口的预期 `307` 重定向（`Location` 指向演示商品页，未跟随）。
- 第 1 次回环连接是 TestClient 在 Windows 上创建 asyncio self-pipe 所需，不是应用逻辑。

**结果：PASS。**

---

## 4. 状态审计

方法：子进程 1 中新建商品并统计；子进程 2 全新启动后统计并查询该商品。

```bash
cd demo/api && python ../tests/runtime_audit.py state-cycle
```

```json
{
  "mode": "state-cycle",
  "pass": true,
  "process_1": {
    "mode": "state-create",
    "count_before": 5,
    "create_status": 201,
    "created_id": 6,
    "count_after": 6,
    "created_visible_via_get": 200,
    "pass": true
  },
  "process_2": {
    "mode": "state-verify",
    "count": 5,
    "created_id": 6,
    "created_id_status": 404,
    "names": ["低糖燕麦饼干","便携冷萃咖啡液","轻量保温杯","水润修护面膜","蓝牙运动耳机"],
    "pass": true
  }
}
```

进程 1 内：5 → 6，且可通过 `GET /api/v1/products/6` 读到。进程 2 重启后：恢复到 5 条固定商品，`GET /api/v1/products/6` 返回 404，原始 5 个商品名完整恢复。

内存“数据库”就是模块级列表，例如 `catalog.py:102 STORES`、`catalog.py:185 PRODUCTS`、`catalog.py:278 SKUS`、`creative.py:1742 PROMOTION_LINKS`、`agent.py:834 RUNS`。**结果：PASS。**

---

## 5. Compose 审计

```bash
docker compose --env-file .env.demo.example -f docker-compose.demo.yml config --services
# api
# web

docker compose --env-file .env.demo.example -f docker-compose.demo.yml config --volumes
# （空）

docker compose --env-file .env.demo.example -f docker-compose.demo.yml config --images
# ecommerce-operation-assistant-demo-api:latest
# ecommerce-operation-assistant-demo-web:latest

docker compose --env-file .env.demo.example -f docker-compose.demo.yml config --format json
```

解析结果：

| 项目 | 值 |
|---|---|
| services | `api`, `web`（恰好 2 个） |
| volumes | 无（服务级、顶层均为空） |
| networks | 仅默认网络 `ecommerce-operation-assistant-demo_default`，`external` 为 `null` |
| secrets | 无 |
| `env_file` | 无（`.env.demo` 只用于变量插值，不注入容器） |
| api 环境变量 | `DEMO_MODE=true` |
| web 环境变量 | `API_INTERNAL_BASE_URL=http://api:8000`、`NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8020` |
| api 端口 | `8020:8000` |
| web 端口 | `3000:3000` |
| web 依赖 | `depends_on: api (service_healthy)` |

`docker-compose.demo.yml` 中针对数据库/队列的检索只命中第 8 行注释（说明“不启动 MySQL / Redis / PostgreSQL / Celery Worker”），没有 db/redis/postgres/worker 服务，没有 `env_file:`、`secrets:`、`external:`、`driver_opts:`。

镜像上下文与注入：

- `demo/api/.dockerignore` 排除 `tests/`（22 行）、`.env`/`.env.*`（27-28 行）、`*.pem`/`*.key`（29-30 行）、`*.db`（33 行）。
- `demo/api/Dockerfile` 只 `COPY requirements.txt`、`app/`、`assets/`（23、27、28 行），不存在 `COPY . .`，因此 `.env` 即使存在也不会入镜像。
- 两份 env 示例文件均不在 `demo/api` 或 `web` 构建上下文内：`.env.demo.example` 只含演示端口、公开地址和镜像/依赖源；根目录 `.env.example` 是**完整栈**模板，含 `replace_with_random_...` 占位数据库密码、`dev-auth-secret-change-me` 占位开发密钥和空的 `LLM_API_KEY`/`IMAGE_API_KEY`/`VIDEO_API_KEY`，不含任何真实凭据，也不被 `docker-compose.demo.yml` 使用。

**结果：PASS。** 未执行 `docker build`（该步骤需要访问 PyPI/npm 镜像，属于构建期网络；运行期不依赖外网）。

---

## 6. 密钥审计

### 6.1 高置信度真实凭据模式

```bash
git grep -nIE "AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{16,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|xox[baprs]-[A-Za-z0-9-]{10,}|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}" -- .
# exit=1，无命中
```

### 6.2 字面量密码/Token

```bash
git grep -nIiE "(password|passwd|api[_-]?key|secret|access[_-]?token|private[_-]?key)[\"']?[[:space:]]*[:=][[:space:]]*[\"'][^\"']+[\"']" \
  -- demo docker-compose.demo.yml .env.demo.example README-DEMO.md
```

| 位置 | 内容 | 判定 |
|---|---|---|
| `demo/api/app/constants.py:35` | `DEMO_PASSWORD = "demo123456"` | 公开演示账号，README 明示，非真实凭据 |
| `demo/api/app/constants.py:36` | `DEMO_TOKEN = "demo-fixed-token"` | 固定演示 Token，非真实凭据 |
| `demo/tests/verify_demo.py:1242` | 测试请求体中的 `demo123456` | 测试用演示账号 |
| `demo/api/app/domains/misc.py:163/170/181` | `"sk-****demo"`、`"AK****:SK****"` | 掩码占位，不是可用密钥 |

未发现 AWS/OpenAI/GitHub/Slack/Google 真实密钥，未发现私钥块。

根目录 `.env.example`（完整栈模板，非演示 compose 使用）中的敏感字段均为占位或空值：

```text
MYSQL_ROOT_PASSWORD=replace_with_random_urlsafe_32_char_secret
REDIS_PASSWORD=replace_with_random_urlsafe_32_char_secret
AGENT_POSTGRES_PASSWORD=replace_with_random_32_char_secret
AUTH_SECRET_KEY=dev-auth-secret-change-me
LLM_API_KEY=
IMAGE_API_KEY=
VIDEO_API_KEY=
```

高置信度模式扫描（含该文件）0 命中；它们是明确标注的占位串，不是可用凭据。

### 6.3 忽略与镜像排除

```bash
git check-ignore -v .env.demo
# .gitignore:5:.env.demo    .env.demo
find demo/api -maxdepth 1 -name '.env*' -print
# （空）
```

- `.env.demo` 被 `.gitignore:5` 忽略；仓库中只有 `.env.demo.example` 和 `.env.example`（仅端口/镜像源/公开地址，无凭据），二者均已跟踪。
- `demo/api` 下不存在任何 `.env*` 文件。
- `demo/api/.dockerignore` 排除 `.env`、`.env.*`、`*.pem`、`*.key`；Dockerfile 只 COPY `requirements.txt`、`app`、`assets`。

**结果：PASS。**

---

## 7. 固定数据确定性

### 7.1 两个全新进程逐字节比较

```bash
cd demo/api && python ../tests/runtime_audit.py determinism
```

```json
{
  "byte_identical": true,
  "first_difference": null,
  "mode": "determinism",
  "pass": true,
  "snapshot_1_bytes": 99052,
  "snapshot_1_sha256": "594153f941a97f582ddf9b882ace96d535f43e700f05b6f4c5f08bab9217a0a0",
  "snapshot_2_bytes": 99052,
  "snapshot_2_sha256": "594153f941a97f582ddf9b882ace96d535f43e700f05b6f4c5f08bab9217a0a0"
}
```

快照覆盖 `expected_routes.txt` 中全部 26 个 GET 的 `status`、`content-type`、`location`、原始响应字节（`body_sha256` + JSON 正文）。两个独立 Python 进程输出 **99,052 字节完全一致**。时间戳全部由 `constants.py` 的固定 `DEMO_NOW = 2026-11-20T10:00:00Z` 生成；代码中没有 `datetime.now`/`utcnow`/`time.time`/`random`/`uuid`（静态 grep 无命中）。

### 7.2 跨墙钟时间

```bash
cd demo/api
python ../tests/runtime_audit.py snapshot > /tmp/snapA.json
sleep 3
python ../tests/runtime_audit.py snapshot > /tmp/snapB.json
sha256sum /tmp/snapA.json /tmp/snapB.json
# 594153f941a97f582ddf9b882ace96d535f43e700f05b6f4c5f08bab9217a0a0  /tmp/snapA.json
# 594153f941a97f582ddf9b882ace96d535f43e700f05b6f4c5f08bab9217a0a0  /tmp/snapB.json
# BYTE-IDENTICAL across 3s gap
```

### 7.3 同一进程内重复 GET

26 个 GET 各调用两次，逐字节比较：`differences: []`，全部一致。

### 7.4 固定数据中的唯一可变读接口（风险）

对模块级列表做状态哈希，比较“调用全部 GET 前后”的状态：

```text
mutated by GETs excluding short-link: {}
mutated by GETs including short-link:
  {'app.domains.creative.PROMOTION_LINKS': ('f26e54d3...', '7a5d2191...')}
```

只有 `GET /api/v1/links/r/{short_code}`（`creative.py:2969-2980`）会执行 `link["click_count"] += 1` 和 `updated_at = const.ts()`。因此：

- 每个全新进程、按固定顺序请求时，响应仍逐字节确定（本项 PASS）。
- 但同一进程内“先点短链、再看商品详情”会让 `promotion_links[].click_count` 从 128 变成 129（快照中 Product 1 的 `demo-oat` 即 129）。这不是重启级持久化，但说明“读接口”并非纯函数。
- 重启进程后该计数恢复为 128。

**结果：PASS（附上述风险）。**

---

## 风险与限制

1. **短链 GET 有副作用**：`GET /api/v1/links/r/{short_code}` 会累加进程内 `click_count` 并更新 `updated_at`。固定数据在“固定请求序列 + 单进程”下仍确定，但不是不可变；如需绝对只读，应把计数改为 POST 或去掉累加。
2. **演示版无鉴权**：`/auth/login` 接受任意非空邮箱和密码并返回固定 `demo-fixed-token`；`/auth/me` 及其他接口不校验 `Authorization`。叠加 compose 将 `8020`/`3000` 发布到宿主机所有网卡（未绑定 `127.0.0.1`），**不要部署到不可信网络**。
3. **固定口令/Token 可被扫描器识别**：`demo123456`、`demo-fixed-token` 是公开演示值，不是泄露的真实密钥；但会触发通用 secret 扫描告警，且不能复用到真实环境。
4. **构建期需要外网**：Dockerfile 从 `PIP_INDEX_URL` 安装依赖，web 构建从 npm registry 安装；运行期容器不依赖外网（web BFF 仅访问内部 `http://api:8000`，浏览器访问 `127.0.0.1:8020`）。离线构建需预置缓存/私有源。
5. **`uvicorn[standard]` 传递依赖**：会带入 `websockets`、`watchfiles`、`python-dotenv` 等可选包（不含数据库驱动）。镜像内没有 `.env`，uvicorn 也未使用 `--env-file`，因此 `python-dotenv` 不会被触发；若要进一步收窄攻击面，可改为 `uvicorn` 基础包或显式固定 extras。
6. **审计使用进程内 TestClient**：网络守卫证明应用代码没有外连，但未启动真实 uvicorn 监听端口做抓包；uvicorn 本身是标准 ASGI 服务器，未增加业务外连。若需端到端证据，可对容器做 `tcpdump`/`nsenter` 级别的出站校验。
7. **审计对象是脏工作树**：HEAD 与当前 `demo/api/app/{main,common,agent}.py` 存在未提交差异；本报告结论对应审计时的工作树内容。提交后建议重跑 `runtime_audit.py` 全模式。
8. **导入期文件系统写入**：`main.py:48` 在导入时 `UPLOADS_DIR.mkdir(parents=True, exist_ok=True)`。当前镜像 `/app` 对 `demo` 用户可写，工作正常；若未来启用 `read_only: true` 根文件系统，需要把 `assets/uploads` 挂成可写卷或去掉该 mkdir。
9. **compose 未做额外加固**：未设置 `read_only`、`cap_drop`、资源限制、日志轮转之外的安全选项；这是演示部署的常规取舍，不影响“零数据库/零外部服务”的结论。

---

## 复现命令汇总

```bash
cd demo/api
python ../tests/runtime_audit.py import-audit
python ../tests/runtime_audit.py env-audit
python ../tests/runtime_audit.py network-audit
python ../tests/runtime_audit.py state-cycle
python ../tests/runtime_audit.py determinism

cd ../..
docker compose --env-file .env.demo.example -f docker-compose.demo.yml config
docker compose --env-file .env.demo.example -f docker-compose.demo.yml config --services
docker compose --env-file .env.demo.example -f docker-compose.demo.yml config --volumes
```

所有模式退出码均为 `0`（PASS）。
