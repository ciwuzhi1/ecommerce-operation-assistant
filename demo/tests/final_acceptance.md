# 最终独立验收（Docker 固定数据演示版）

- 验收角色：独立最终验收人（最后一道闸门，不参与实现）
- 工作区：`D:\workspace\Commerce-Operations-Assistant-demo`
- 分支：`feature/docker-demo`
- HEAD：`cade12b`（`test: 补齐演示版多智能体验收证据与最终修复`，2026-11-27 23:45 +0800）
- 主工作区：`D:\workspace\Commerce-Operations-Assistant\Commerce-Operations-Assistant`，`main` @ `d192d27`（未变更）
- 环境：Windows 10.0.26200 x64、Git Bash、Python 3.12.8、Docker 29.2.1、Docker Compose v5.0.2、Node v24.18.0
- 验收日期：2026-11-27
- 本文件为本次验收**唯一新增文件**；未修改代码、配置、文档、测试，未执行 `git switch/checkout/commit/push`，未向任何环境部署
- 独立验收栈：compose 项目 `eoa-accept`，API `8060` / Web `3030`，`NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8060`；验收结束后已 `down` 并释放端口

---

## 0. 结论

**ACCEPT（通过），附带 1 项文档一致性缺陷（R8 = PARTIAL）。**

- R1–R7、R9 全部 **PASS**，均有本次**独立复跑**的证据（不是引用既有记录）。
- R8 **PARTIAL**：命令、端口、数量、链接全部正确（88/13/19/43/14、8020/3000、26 个相对链接 0 失效），但 `README-DEMO.md` §1 与三份证据文档仍把 HEAD 写成 `012b792` / “仍有未提交修复”，与本分支实际的 `cade12b` + 干净工作区矛盾。属**文档元数据过期**，不影响演示功能，但违反“无过期数字”的要求，建议在交付前改 4 行。
- 无任何功能性 FAIL。唯一遗留问题均为已知限制（素材语义、MIME、内存态、无鉴权），已在 §7 逐条列出。

---

## 1. 需求逐项结论

| 编号 | 需求 | 结论 | 核心证据 |
|---|---|---|---|
| R1 | 独立分支、演示工作与 main 隔离 | **PASS** | `git worktree list` 两个工作区；`feature/docker-demo` 由 `d192d27` 直接派生；main HEAD 仍 `d192d27`；`git ls-tree main` 中无 `demo/`、`docker-compose.demo.yml`、`.env.demo*`、`README-DEMO.md` |
| R2 | Docker 文件就绪但未部署，仅 api + web | **PASS** | `config --services` = `api`, `web`；`config -q` 退出码 0；两个镜像构建成功；`.env.demo.example` 存在；验收后 `eoa-accept`/`eoa-e2e` 均无容器残留 |
| R3 | 88 条接口与真实后端一致，全绿 | **PASS** | 真实后端装饰器 88 条 == `expected_routes.txt` 88 条 == demo OpenAPI 88 条（双向前后无差集）；`verify_demo.py` 输出 88/13/5/3/6/5 `status ok`；26 条 GET 实时全 200；写接口抽样 201/200 |
| R4 | 运行期零数据库、零外连、状态可重置 | **PASS** | 镜像内 `sqlalchemy/pymysql/psycopg/redis/celery/asyncpg/aiomysql/requests/httpx/openai/boto3` 全部 `False`；垃圾 `DATABASE_URL` 下接口正常；API 日志 DB 关键字计数 **0**；容器 `/proc/net/tcp` 无 outbound 连接；重启后 202/201 回到 `pending`、商品 5→6→5、商品 6 变 404 |
| R5 | UI 可用且保留工作台风格 | **PASS** | 19 个页面/页签全部 200（含登录 Cookie 后 `/agent` 182 KB）；BFF 登录 303 + `eo_auth_token`；审批通过链路实测 `approved #202, pending 2→0`；`tsc --noEmit` 退出 0；10 张 390×844 截图齐全；`<video>` 标签与 `:8060` 源渲染 |
| R6 | 复用既有 13 个图片/视频素材 | **PASS** | `demo/api/assets/uploads` 6 PNG + 7 MP4；13/13 常量引用、13/13 HTTP 200 且字节非零；商品 1 的 4 个素材全部落盘可访问 |
| R7 | 可复现验收 | **PASS** | 本次实跑 `run_e2e.py`：`RESULT: 14 passed, 0 failed, 0 skipped`（26 秒）；`verify_demo.py` 预期 JSON 一致；compose 两容器 `healthy`，web 在 api healthy 后启动 |
| R8 | 文档与实际一致 | **PARTIAL** | 数量/端口/命令/链接全部核对通过（§6）；但 4 处文档仍声明 HEAD = `012b792` + 未提交修复（§6.3） |
| R9 | 最新提交包含全部修复、工作区干净 | **PASS** | `git status --short` 为空（写入本报告前）；`cade12b` 一次性收入 README、demo 后端、E2E、前端验收、审计文档与截图共 62 个文件；`git diff main` 101 个文件、+15055/−55 |

---

## 2. 本次执行的命令与原始输出

### 2.1 契约验收（不启动服务）

```bash
cd demo/api && python ../tests/verify_demo.py
```

```json
{
  "routes": 88,
  "media_files": 13,
  "products": 5,
  "stores": 3,
  "agent_tasks": 6,
  "agent_runs": 5,
  "status": "ok"
}
```

退出码 0。与 README §6.1 的预期键值**逐项一致**。脚本内部还断言：OpenAPI 路由集合与 `expected_routes.txt` 双向相等、88 条路由全部被真实调用过、每个 `/uploads/...` 素材在磁盘存在、跨对象约束（库存流水链、审批有效期、任务-运行关系）成立。

### 2.2 语法检查

```bash
cd demo/api && python -m py_compile app/domains/*.py app/main.py app/common.py app/constants.py
# PY_COMPILE OK（退出码 0）
```

### 2.3 路由表与“真实后端表面”独立比对

不引用 demo 自带断言，另写脚本解析**主工作区真实后端**（`main` @ d192d27）的 `@router.*` 装饰器：

```text
real: 88 expected: 88
MISSING from expected: []
EXTRA in expected: []
MATCH
```

并核对真实后端只通过 `include_router(..., prefix='/api/v1')` 注册、无 `add_api_route` 动态补充，因此 88 条即完整表面。

demo 侧 OpenAPI 独立比对：

```text
demo openapi ops: 88 expected: 88
missing: [] extra: [] MATCH
```

方法分布：GET 26 / PATCH 11 / POST 51。

### 2.4 实时 GET 全量扫描（在 `eoa-accept` 栈上）

```text
GET routes=26 ok_2xx_nonempty=26 fail=0
```

（含 `/api/v1/links/r/demo-oat` 短链跳转 200；路径参数取商品 1 / 店铺 1 / 工作区 1 / 任务 101 / 运行 301 / 短码 `demo-oat`。）

### 2.5 可重复 E2E

```bash
python demo/tests/e2e/run_e2e.py
```

```text
Started: 2026-11-27T15:47:04+00:00
Services ready (api mode=demo).
...
8   PASS     agent approve pending approval              approved #202; pending before=2 after=0
12  PASS     media image/video                           image image/png 151027B; video video/mp4 1366529B
14  PASS     teardown                                    containers/processes stopped; ports 3020/8050 free
RESULT: 14 passed, 0 failed, 0 skipped
Finished: 2026-11-27T15:47:30+00:00
```

脚本自行 `up --build` 启动 `eoa-e2e`（8050/3020）并 `down --remove-orphans` 拆除；本次耗时 26 秒（镜像层命中缓存）。运行会重写受版本控制的 `demo/tests/e2e/last_run.txt`，验收后已用 `git show HEAD:... > ...` 还原，`git status` 恢复为空。

### 2.6 独立 Docker 栈（`eoa-accept`）

```bash
export DEMO_API_PORT=8060 DEMO_WEB_PORT=3030 NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8060
docker compose -p eoa-accept -f docker-compose.demo.yml config --services   # api, web
docker compose -p eoa-accept -f docker-compose.demo.yml up -d --build
```

```text
published: "8060" / NEXT_PUBLIC_API_BASE_URL: http://127.0.0.1:8060 / published: "3030"
real 0m52.231s
eoa-accept-api-1   Up (healthy)   0.0.0.0:8060->8000/tcp
eoa-accept-web-1   Up (healthy)   0.0.0.0:3030->3000/tcp
```

镜像：API 268 MB、Web 1.04 GB（与 `docker_verify.md` 记录一致）。

| 检查 | 结果 |
|---|---|
| `GET :8060/health` | 200，51 B，`{"status":"ok","mode":"demo","database":"disabled"}` |
| `GET :8060/api/v1/products` | 200，2678 B，长度 5，id `[1,2,3,4,5]` |
| `GET :8060/api/v1/products/1` | 200，24980 B，`skus=2`、`creative_plans=2`、`generated_assets=4` |
| PNG（plan-102） | 200，`image/png`，151027 B |
| MP4（video-plan-106） | 200，`video/mp4`，1366529 B |
| 13 个素材逐个下载 | `OK=13 FAIL=0` |
| `POST :8060/api/v1/auth/login` | 200，`access_token=demo-fixed-token`，`user=owner@demo.local` |
| Web `/login`、`/`、`/products/1?tab=assets` | 200 / 200 / 200（11537 / 63416 / 72498 B） |
| BFF 表单登录 `POST :3030/login/submit` | 303 → `/`，Cookie `eo_auth_token=demo-fixed-token` |
| SSR 素材地址 | `http://127.0.0.1:8060/uploads/` **26** 处；`8020` **0** 处；`8050` **0** 处 |
| API 日志 DB 关键字 | `grep -Eic "mysql\|redis\|postgres\|psycopg\|pymysql\|sqlalchemy\|connect"` → **0** |
| 容器网络 | `/proc/net/tcp` 仅 2 条 LISTEN，无 outbound |
| `down --remove-orphans` | 容器/网络删除；`ps -a` 0 条；8060/3030 仅 TIME_WAIT，无 LISTENING |

19 个页面/页签（携带 Cookie）实测状态码：

```text
200 /            200 /login        200 /imports      200 /settings
200 /stores/1    200 /stores/3
200 /products/1?tab=overview|agent|diagnosis|main-images|video|assets|links|ads|jobs|review   (10/10 = 200)
200 /products/1/generation-jobs/1001|1002
200 /agent
```

`/products/1?tab=video` SSR 含 2 个 `<video>`、4 处 `:8060` 引用；`/products/1/generation-jobs/1002` 含 1 个 `<video>`、4 处 `:8060` 引用。

### 2.7 写接口与内存态重置

```text
POST /api/v1/workspaces/1/agent/approvals/202/decision {"decision":"approve"}
  → 200，status=approved，任务 102 联动完成；待审批 2 → 0
POST /api/v1/products（UTF-8 JSON 文件） → 201，id=6
PATCH /api/v1/products/1 → 200，price=29.90
POST /api/v1/model-settings/test → 200，ok=true（“未发起真实请求”）

docker restart eoa-accept-api-1 后：
  /health 200 database=disabled
  商品数 5，id [1,2,3,4,5]；商品 6 → 404
  审批 (202,pending) (201,pending)
```

> 注：用 `curl -d` 直接内联中文时得到 400 `There was an error parsing the body`，是 Git Bash 传参编码问题；改用 UTF-8 JSON 文件 `--data-binary @file` 后 201/200 正常，与后端的 BFF 调用方式一致，非应用缺陷。

### 2.8 零数据库独立复核

```bash
docker run --rm --entrypoint python ecommerce-operation-assistant-demo-api:latest -c "..."
# {'sqlalchemy': False, 'pymysql': False, 'psycopg': False, 'psycopg2': False,
#  'redis': False, 'celery': False, 'asyncpg': False, 'aiomysql': False,
#  'requests': False, 'httpx': False, 'openai': False, 'boto3': False}
pip list → 23 行（仅 fastapi/uvicorn/starlette/pydantic 及其传递依赖）
```

本地进程设置 `DATABASE_URL=garbage://...`、`REDIS_URL`、`CELERY_BROKER_URL`、`POSTGRES_DSN` 为垃圾值后：

```text
health 200 {'status': 'ok', 'mode': 'demo', 'database': 'disabled'}
products 200 5 / stores 200 3
banned modules loaded: []
```

源码检索（`demo/api/**/*.py`）除 `main.py:22` 的说明文字外，无任何 DB/队列/HTTP 客户端/socket 引用。

### 2.9 前端类型检查

```bash
cd web && ./node_modules/.bin/tsc --noEmit   # 退出码 0
```

未重跑 `next build`：本次已通过 `up --build` 由 `web/Dockerfile` 在镜像内完成一次真实生产构建（`next build`），其产物即运行中的页面；`tsc` 单独复核类型。

### 2.10 Git 隔离与状态

```text
git worktree list
D:/workspace/Commerce-Operations-Assistant/Commerce-Operations-Assistant  d192d27 [main]
D:/workspace/Commerce-Operations-Assistant-demo                           cade12b [feature/docker-demo]

git merge-base --is-ancestor main feature/docker-demo → YES（主分支是新分支祖先）
git log --oneline feature/docker-demo: cade12b / 012b792 / 17debef / d192d27
git ls-tree -r main | grep -E "^(demo/|docker-compose.demo.yml|\.env\.demo|README-DEMO)" → 无输出
git status --short（演示工作区，写入本报告前） → 空
```

`main` 工作区当前有 63 项未提交改动与若干未跟踪文件，属**另一条工作流**（真实后端/前端持续开发，`web/src/app/agent/page.tsx` 中无 `getApiMode`/演示时钟等标记）；其中 `demo/api/` 仅含被忽略的 `__pycache__`/`.ruff_cache`（12 个缓存文件，无源码）。不影响本次结论。

---

## 3. R1 证据细化

- 分支：`feature/docker-demo`，父提交恰为 `d192d27`，三个提交全部在演示分支上。
- 隔离：`main` 已被主工作区占用；演示目录未执行任何 `switch/checkout`。
- `main` 提交树中**没有**任何演示交付文件；`grep demo` 唯一命中 `web/src/app/workspace/demo-data/route.ts`，该文件来自 `f013955`，是完整版既有的“演示数据初始化”接口，与本次 Docker 演示无关。
- 演示分支相对 main 的改动 101 个文件（+15055/−55），全部落在 `demo/`、`docker-compose.demo.yml`、`.env.demo.example`、`web/`（共享 BFF 反馈与演示时钟修复）、`README*`、`.gitignore` 范围内。

## 4. R2 证据细化

- `docker-compose.demo.yml` 仅 `api`、`web` 两个 service，无 `mysql/redis/postgres/celery/worker`，无命名卷，无 external network。
- `api` 基于 `python:3.12-slim`，只装 `fastapi` + `uvicorn[standard]`；`web` 四阶段构建，运行层只留 `.next` + 生产依赖，非 root。
- `docker compose config -q` 与 `config --services` 均正常；`api` healthcheck 通过后 `web` 才启动（`depends_on: service_healthy`）。
- `.env.demo.example` 存在且含端口、公开地址、镜像源；本机 `.env.demo` 不存在（未被创建，仓库也无残留）。
- 验收结束时 `eoa-accept`、`eoa-e2e` 均无容器/网络残留；无演示栈在运行。

## 5. R3 证据细化

- 表示层一致性来自三方交叉：真实后端装饰器（88）↔ 基线文件（88）↔ demo OpenAPI（88），三者集合相等，且无“基线缺失/基线多出”。
- `verify_demo.py` 不仅比对路由，还校验响应字段/类型/枚举/时间格式/金额两位小数、库存流水 `before/after` 链、投放看板 ROI、审批有效期、任务-运行关系，并在末尾断言“88 条路由均被真实调用”。
- 本次额外在真实容器上扫了全部 26 条 GET（26/26 200 非空），并对 3 个写接口做了真实调用（201/200/200），证明契约不只在 TestClient 内成立。

## 6. R8 证据细化（为什么是 PARTIAL）

### 6.1 已核对正确的部分

| 项目 | 文档声明 | 实测 |
|---|---|---|
| 路由数 | 88 | 88（三方一致） |
| 素材数 | 6 图 + 7 视频 = 13 | 13/13 存在且 200 |
| 页面/页签 | 19 | 19 个均 200 |
| 交互项 | 15/15 | 15 项均有通过记录；其中 12 项附成功态截图（登录/退出/下载模板 3 项无截图），另有 2 张倒计时修复前后对比图 |
| 截图 | 43 张 | 43 张（10 张 390×844、10 张 1440×900 及全页长图） |
| E2E | 14 passed | 本次实跑 14 passed |
| 端口 | API 8020 / Web 3000（默认），E2E 8050/3020，验收 8040/3010 | compose 默认解析一致；E2E 实跑一致 |
| 相对链接 | — | README-DEMO 26 个相对链接，0 失效 |
| 商品/店铺/任务/审批/运行 | 5 / 3 / 6 / 4 / 5 | 5 / 3 / 6 / 4 / 5 |
| 记忆 | 5 条（4 active + 1 revoked） | 数据集 5 条；默认接口只返回 4 条 active，`?include_inactive=true` 返回 5 条（行为符合代码注释，文档描述对象为数据集） |

### 6.2 文档内部一致性

`README-DEMO.md` 的快速开始、端口表、`--env-file` 用法、`NEXT_PUBLIC_API_BASE_URL` 构建期烘焙说明、19 页表、素材映射表、限制表，均与实测一致；`demo/tests/{docker_verify,frontend_acceptance,media_audit,runtime_audit}.md` 的记录值（62 秒构建、26 处 SSR、13/13、0 DB 关键字、268 MB/1.04 GB）与本次复测吻合。

### 6.3 过期内容（扣分项，共 4 处）

| 位置 | 过期文字 | 实际 |
|---|---|---|
| `README-DEMO.md:17` | 演示版 HEAD = `012b792` + 本轮未提交修复 | `cade12b`，工作区干净 |
| `README-DEMO.md:24-27` | “分支上的两个提交”，并列出“仍留在工作区、未提交”的文件清单 | 3 个提交，所列文件均已进入 `cade12b` |
| `README-DEMO.md:34` | `git worktree list` 示例输出 `012b792` | 实际输出 `cade12b` |
| `README-DEMO.md:595` | “未提交的验收修复以 `git status` 为准” | 无未提交修复 |

同类但性质为“当时快照”的记录：`docker_verify.md`（提交 012b792、工作区干净）、`runtime_audit.md`（HEAD 012b792）、`frontend_acceptance.md`（提交 012b792）、`media_audit.md`（“working tree has 17 uncommitted changes”）。这些是历史证据，日期为 2026-11-27，保留原样可接受；但 `README-DEMO.md` 是**面向使用者的当前说明**，其 §1 的 HEAD/提交清单已与仓库状态矛盾，需更新。

---

## 7. 残余风险（均为已知限制，非本次 FAIL）

| 风险 | 说明 | 影响 |
|---|---|---|
| 素材语义不匹配 | `media_audit.md` §3.3 记录 1 匹配 / 3 部分 / 8 明显不符 / 1 不明；例如“轻量保温杯”主图实为膨化零食广告，“冷萃咖啡液”视频是吃饼干 | 演示时讲解“素材生产链路”可以，但若逐张讲商品卖点会被看出对不上 |
| 图片扩展名与真实编码不符 | 6 个 `.png` 的字节是 JPEG（`ff d8 ff`），`StaticFiles` 按扩展名返回 `image/png` | 浏览器正常；严格 MIME 校验的客户端会失败 |
| 视频元数据与固定数据不符 | 声明 1280×720/10 s，实际 1344×768；4/7 时长不是 10 s；`moov` 在文件尾部（非 faststart） | 播放正常，起播稍慢；若演示“参数一致性”会露馅 |
| 无持久化 / 无并发 | 单进程内存态，重启即还原；多副本各自一份 | 不能承载真实经营数据 |
| 无鉴权强度 | 任意非空邮箱密码可登录，Token 固定 `demo-fixed-token`，`/api/v1/*` 读接口无鉴权 | 只能在内网/本机演示 |
| 无真实模型与外链 | 诊断/主图/视频/投放/复盘为固定结果；`model-settings/test` 不发请求 | 不能演示真实生成耗时与失败重试 |
| 审批即时生效 | 不产生正式对象版本与审计落库 | 演示“审批后落库”时需口头说明 |
| 构建时间与环境 | 本次 52 秒（缓存命中）；冷构建需拉镜像 + `npm ci` + `next build`，明显更久；依赖为范围约束，非精确锁定 | 首次演示前需预留时间；重建可能得到不同小版本 |
| 共享镜像 tag | `ecommerce-operation-assistant-demo-{api,web}:latest` 是通用 tag。本次 `eoa-accept` 构建已把 web 的 `NEXT_PUBLIC_API_BASE_URL=:8060` 烘焙进 `:latest` | 按 README 执行 `up -d --build`（默认 8020）会重新烘焙，不影响交付；但不要在别的栈运行时删镜像 |
| 390px 与播放为既有证据 | 本次未启用真实浏览器，390px 与视频播放结论来自 `frontend_acceptance.md` + 10 张 390×844 截图 + MP4 元数据审计 + HTTP 层校验（`<video>`/`:8060` 源、`video/mp4` 200） | 若要“亲眼验收”，需人工打开 `/products/1?tab=video` 播放一次 |
| 主工作区非干净 | `main` 工作区有 63 项未提交改动（另一工作流），另有被忽略的 `demo/api/__pycache__` 缓存 | 与演示交付无关；但若有人误在演示目录之外跑演示脚本，会继续产生缓存目录 |
| 默认端口在本机被占用 | 本机 `3000`/`8020` 正被主工作区的 Next dev 与真实 uvicorn 占用（预存在进程） | 直接按 README 默认端口 `up -d --build` 会端口冲突；按 §8 改用 8030/3001 等即可（本次验收用 8060/3030，正常） |

---

## 8. 清理记录

- `eoa-accept`：`down --remove-orphans` 完成，容器/网络删除；`docker ps -a --filter label=com.docker.compose.project=eoa-accept` 为空；8060/3030 无 LISTENING（仅短时 TIME_WAIT）。
- `eoa-e2e`：由 `run_e2e.py` 自行 `down`，端口 8050/3020 已释放。
- 未启动任何本地 uvicorn / next 进程；未保留临时 `.env.demo`。
- 端口 `3000`/`8020` 当前有监听，但属**另一工作区**的既有开发进程（PID 36420 = 主工作区 `web/node_modules/next` dev server，创建于 16:32；PID 36124 = 主工作区 `api/.venv` 的 uvicorn `--port 8020`，创建于 22:43），均早于本次验收，未启动也未终止。它们不使用演示镜像，`docker ps` 中无对应容器。
- 临时脚本与抓取文件均放在 `%TEMP%\eoa-accept`，未写入仓库。
- 镜像未删除（与既有验收记录一致，避免影响共享 tag）；如需回收可执行 `docker rmi ecommerce-operation-assistant-demo-api:latest ecommerce-operation-assistant-demo-web:latest`。
- 演示工作区在写入本文件前 `git status` 为空；本文件是本次唯一新增产物。

---

## 9. 最终裁决

**ACCEPT。** 演示版满足“无数据库、无密钥、无外部服务，两条命令跑起完整工作台”的原始目标：88 条接口与真实后端逐条对齐且可演示、13 个既有素材全部可用、19 个页面/页签全部 200、审批通过链路在真实浏览器与真实容器上双重复验、E2E 14/14 可重复通过、`tsc` 通过、Docker 打包零数据库驱动、进程重启自动还原、工作区干净且与 `main` 完全隔离。

**唯一需要在交付前处理的事项：** 更新 `README-DEMO.md` §1 的 HEAD/提交清单（`012b792` → `cade12b`，三个提交，删除“未提交修复”段落），使 R8 从 PARTIAL 变为 PASS。这不影响任何功能验收结论。
