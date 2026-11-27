# 演示版（Docker，固定数据）

本文件说明 `feature/docker-demo` 分支的交付方式。目标只有一个：**用两条命令把整套工作台跑起来给人看**，不准备数据库、不配置模型密钥、不依赖外网素材服务。

> 当前分支只完成了 Docker 交付配置与固定数据后端，**不要求现在执行部署**。需要演示或验收时按本文命令启动即可。

---

## 1. 这个分支是什么

| 项目 | 完整版 | 本演示分支 |
|---|---|---|
| 后端 | FastAPI + MySQL + Redis + Celery + PostgreSQL | 独立 FastAPI，纯固定数据 |
| 数据库 | MySQL 37 张表、Alembic 迁移 | 不连接任何数据库 |
| 异步任务 | Celery 4 队列 + Beat | 无 Worker，接口即时返回 |
| 模型能力 | 真实文本 / 图片 / 视频模型调用 | 返回固定诊断、创意与素材地址 |
| 外部抓取 | 竞品链接抓取、平台授权 | 固定快照与占位授权 |
| 前端 | Next.js 工作台 + BFF | 同一套前端，登录页预填演示账号 |
| 启动依赖 | MySQL、Redis、PostgreSQL、Worker | 只有 `api` 与 `web` 两个容器 |

演示后端的 HTTP 路径与响应结构与真实后端保持一致，前端代码不需要为演示版单独分支。固定数据都在 `demo/api/app/` 中，改动代码即可调整演示内容，详见 [demo/README.md](demo/README.md)。

---

## 2. 快速开始

### 2.1 前置要求

- Docker Engine 24+ 与 Docker Compose v2（`docker compose version` 可用）
- 可用端口：默认 `8020`（演示 API）与 `3000`（Web）
- 首次构建需要能拉取 Python / Node 基础镜像与依赖包

### 2.2 Docker 启动（Windows / macOS / Linux）

在仓库根目录执行：

```bash
cp .env.demo.example .env.demo
docker compose --env-file .env.demo -f docker-compose.demo.yml up -d --build
```

Windows PowerShell 中 `cp` 可换成：

```powershell
Copy-Item .env.demo.example .env.demo
```

构建完成后打开：

- 工作台：<http://127.0.0.1:3000>
- 演示 API 健康检查：<http://127.0.0.1:8020/health>
- API 文档：<http://127.0.0.1:8020/docs>

登录页已预填演示账号：

```text
邮箱：owner@demo.local
密码：demo123456
```

演示模式下**任意非空邮箱与密码均可登录**；`owner@demo.local` 会进入拥有完整演示数据的所有者视角。登录页见 [web/src/app/login/page.tsx](web/src/app/login/page.tsx)。

查看状态与日志：

```bash
docker compose --env-file .env.demo -f docker-compose.demo.yml ps
docker compose --env-file .env.demo -f docker-compose.demo.yml logs -f api web
```

停止演示环境：

```bash
docker compose --env-file .env.demo -f docker-compose.demo.yml down
```

停止不会删除镜像；下次启动可去掉 `--build` 加快速度。固定数据只存在于进程内，**重启后恢复初始状态**。

### 2.3 不部署时如何本地联调

不启动 Docker 也可以直接跑演示后端与前端，适合改数据或排查前端问题。

终端 1，启动演示 API（端口 `8030`，避开 Compose 的 `8020`）：

```bash
cd demo/api
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --port 8030
```

终端 2，启动 Web：

```bash
cd web
npm ci
API_INTERNAL_BASE_URL=http://127.0.0.1:8030 \
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8030 \
npm run dev
```

Windows PowerShell：

```powershell
cd web
npm ci
$env:API_INTERNAL_BASE_URL="http://127.0.0.1:8030"
$env:NEXT_PUBLIC_API_BASE_URL="http://127.0.0.1:8030"
npm run dev
```

打开 <http://127.0.0.1:3000> 即可。两个地址分工不同：

- `API_INTERNAL_BASE_URL`：Next.js BFF 在服务端请求后端，本地指 `8030`，Compose 内指 `http://api:8000`；
- `NEXT_PUBLIC_API_BASE_URL`：浏览器直接访问后端，用于图片、视频与短链，必须是浏览器可达地址。

---

## 3. 架构与数据流

```text
┌──────────────────────────────┐
│ 浏览器                        │
│  http://127.0.0.1:3000       │
└──────────────┬───────────────┘
               │ 页面与表单
┌──────────────▼───────────────┐
│ web  Next.js 工作台 + BFF     │
│  服务端请求 API_INTERNAL_BASE_URL
└──────────────┬───────────────┘
               │ HTTP（Compose 内网 http://api:8000）
┌──────────────▼───────────────┐
│ api  demo FastAPI :8000      │
│  固定数据 · 进程内状态         │
│  /uploads 静态图片与视频       │
└──────────────────────────────┘

浏览器加载图片/视频时：
  浏览器 ── NEXT_PUBLIC_API_BASE_URL/uploads/... ──> api 宿主机端口 8020
```

关键点：

- 没有 MySQL、Redis、Celery、PostgreSQL，也没有 Worker 进程；
- 所有写操作只修改演示 API 进程内的列表，容器或进程重启即还原；
- 固定数据使用统一的 `DEMO_NOW = 2026-11-20T10:00:00Z` 生成相对时间，多次请求结果稳定；
- 图片与视频已随演示镜像分发，不依赖 `uploads` 命名卷，也不访问外部对象存储。

---

## 4. 覆盖范围

### 4.1 接口

演示后端共 **88 个接口**，与真实后端逐条对齐，清单见 [demo/tests/expected_routes.txt](demo/tests/expected_routes.txt)。验收脚本会用 FastAPI 的 OpenAPI 路由表与清单做集合比对，多一条或少一条都会失败。

覆盖的模块：

- 健康检查、登录与当前用户；
- 店铺、平台账号、库存汇总、库存流水、库存建议；
- 商品、SKU、库存流水、平台映射、竞品与竞品监控；
- 创意方案、诊断、主图/视频生成、生成任务、素材同步；
- 经营数据、复盘报告、投放建议、投放实验与看板；
- 推广链接、短链跳转；
- 工作区、导入预览、4 个 CSV 模板、演示数据初始化；
- Agent 目录、任务、运行、审批、记忆、会话。

### 4.2 页面

| 路径 | 内容 |
|---|---|
| `/` | 首页：店铺视图、商品池、演示与导入入口 |
| `/products/1` ~ `/products/5` | 商品详情，10 个 Tab：商品&竞品、运营 Agent、诊断、主图、视频、素材库、链接、投放、任务、复盘 |
| `/stores/1` ~ `/stores/3` | 店铺详情：库存异常提示、店铺商品、库存概览、库存流水、运营流程 |
| `/agent` | Agent 中心：Agent 入口、任务中心、审批收件箱、结构化记忆、Agent 目录 |
| `/settings` | 模型设置：文本 / 图片 / 视频三组配置 |
| `/imports` | 导入中心：商品、SKU 库存、经营数据、字段映射 4 个模板 |
| `/login` | 登录页，预填演示账号 |
| `/products/{id}/generation-jobs/{jobId}` | 单条生成任务详情 |

Agent 中心的审批与记忆不是独立路由，而是页面内锚点：

- `#agent-entry`：创建受控任务；
- `#task-center`：任务列表与取消；
- `#approval-inbox`：待审批收件箱；
- `#memory`：结构化记忆；
- `#catalog`：8 个专业 Agent 与 7 条工作流目录。

### 4.3 素材

`demo/api/assets/uploads/` 下随镜像分发 **13 个已生成媒体文件**：

- 6 张主图 PNG：`generated/main-image-plan-*.png`
- 7 段视频 MP4：`generated-videos/video-plan-*.mp4`

这些文件来自完整版 `api/uploads/` 中已经生成好的素材，演示版只做复制与固定引用，不调用图片/视频模型。前端通过 `/uploads/...` 静态路径访问，因此浏览器侧的 `NEXT_PUBLIC_API_BASE_URL` 必须正确。

---

## 5. 演示数据地图

### 5.1 店铺与商品

| 店铺 ID | 名称 | 平台 | 状态 |
|---|---|---|---|
| 1 | 抖音演示店 | `douyin` | `active` |
| 2 | 天猫旗舰店 | `tmall` | `active` |
| 3 | 京东自营店 | `jd` | `paused`，平台账号已过期 |

| 商品 ID | 名称 | 店铺 | 素材 |
|---|---|---|---|
| 1 | 低糖燕麦饼干 | 1 抖音演示店 | 2 张主图 + 2 段视频 |
| 2 | 便携冷萃咖啡液 | 1 抖音演示店 | 2 张主图 + 2 段视频 |
| 3 | 轻量保温杯 | 2 天猫旗舰店 | 1 张主图 + 1 段视频 |
| 4 | 水润修护面膜 | 2 天猫旗舰店 | 1 张主图 + 2 段视频 |
| 5 | 蓝牙运动耳机 | 未绑定店铺 | 无素材，状态“待上架” |

### 5.2 Agent 任务、运行与审批

| 任务 ID | 工作流 | 对象 | 状态 |
|---|---|---|---|
| 101 | `product_diagnosis_flow` | 商品 1 低糖燕麦饼干 | `completed` |
| 102 | `product_diagnosis_flow` | 商品 2 便携冷萃咖啡液 | `awaiting_approval` |
| 103 | `inventory_risk_flow` | 商品 3 轻量保温杯 | `running` |
| 104 | `competitor_intelligence_flow` | 商品 4 水润修护面膜 | `failed` |
| 105 | `growth_experiment_flow` | 商品 1 低糖燕麦饼干 | `queued` |
| 106 | `full_ops_review_flow` | 店铺 1 抖音演示店 | `cancelled` |

| 运行 ID | 任务 | 状态 |
|---|---|---|
| 301 | 101 | `completed` |
| 302 | 102 | `awaiting_review` |
| 303 | 103 | `running` |
| 304 | 104 | `failed` |
| 305 | 105 | `cancelled` |

| 审批 ID | 任务 / 运行 | 动作 | 状态 |
|---|---|---|---|
| 201 | 102 / 302 | `artifact.persist`（写入商品诊断） | `pending` |
| 202 | 102 / 302 | `creative.publish`（发布创意方案） | `pending` |
| 203 | 101 / 301 | `artifact.persist`（已通过） | `approved` |
| 204 | 104 / 304 | `inventory.adjust`（库存调整） | `expired` |

其他固定数据：

- 用户 3 个：`owner@demo.local`、`operator@demo.local`、`viewer@demo.local`；
- 工作区 2 个：`电商运营演示空间`（ID 1）、`品牌增长实验室`（ID 2）；
- Agent 目录：1 个协调者、8 个专业 Agent、7 条工作流；
- 结构化为记忆 4 条以上，覆盖品牌语气、目标人群等示例。

### 5.3 媒体文件命名

```text
/uploads/generated/main-image-plan-<计划ID>-<32位hash>.png
/uploads/generated-videos/video-plan-<计划ID>-<32位hash>.mp4
```

当前引用关系：

| 商品 | 主图计划 ID | 视频计划 ID |
|---|---|---|
| 1 低糖燕麦饼干 | 102、103 | 106、107 |
| 2 便携冷萃咖啡液 | 19、20 | 2（两个版本） |
| 3 轻量保温杯 | 7 | 26 |
| 4 水润修护面膜 | 95 | 43、99 |
| 5 蓝牙运动耳机 | 无 | 无 |

完整文件名与 URL 常量集中在 `demo/api/app/constants.py`，各业务域只引用常量，不要在页面或接口里手写路径。

### 5.4 推荐演示路径

1. 首页 `/`：看店铺视图与商品池，确认 3 个店铺、5 个商品；
2. 进入商品 1「低糖燕麦饼干」：商品&竞品 → 诊断；
3. 看诊断结论，再到「主图」「视频」看已生成素材；
4. 到「素材库」确认图片/视频可打开（验证 `NEXT_PUBLIC_API_BASE_URL`）；
5. 到「投放」看投放建议与实验看板；
6. 到「复盘」看经营数据与复盘报告；
7. 进入 Agent 中心：先看任务中心 101 的完成记录，再到审批收件箱处理 201 / 202（属于商品 2 的任务 102）；
8. 到结构化记忆与 Agent 目录收尾。

如果只想演示审批，直接打开 `/agent#approval-inbox`；两条待审批记录处理后会即时变更状态，但不会写入磁盘。

---

## 6. 验收命令

### 6.1 离线 API 验收（不启动服务、不连数据库）

```bash
cd demo/api
python ../tests/verify_demo.py
```

脚本会检查四件事：路由表与真实后端一致、读接口返回 200 且关键字段齐全、代表性写接口可演示、响应中的每个 `/uploads/...` 素材在磁盘上存在。

预期输出：

```json
{
  "routes": 88,
  "media_files": 13,
  "products": 5,
  "stores": 3,
  "agent_tasks": 6,
  "agent_runs": 2,
  "status": "ok"
}
```

`agent_runs` 是商品 1 关联的运行数（301、305），不是全量运行数；全量固定运行共 5 条。

验收脚本依赖 FastAPI `TestClient`，若当前 Python 环境没有 `httpx`，先执行：

```bash
python -m pip install "httpx<1"
```

### 6.2 Compose 配置与容器健康

```bash
cp .env.demo.example .env.demo
docker compose --env-file .env.demo -f docker-compose.demo.yml config --quiet
docker compose --env-file .env.demo -f docker-compose.demo.yml up -d --build
docker compose --env-file .env.demo -f docker-compose.demo.yml ps
```

`config --quiet` 无输出即配置合法。`ps` 中 `api` 与 `web` 都应显示 `healthy`：

```text
NAME                                             STATUS
ecommerce-operation-assistant-demo-api-1         Up (healthy)
ecommerce-operation-assistant-demo-web-1         Up (healthy)
```

健康检查：

```bash
curl -fsS http://127.0.0.1:8020/health
# {"status":"ok","mode":"demo","database":"disabled"}

curl -fsSI http://127.0.0.1:3000/login | head -n 1
# HTTP/1.1 200 OK
```

Web 首次启动需要等待 Next.js 完成启动，健康检查的 `start_period` 为 30 秒；若刚 `up` 完显示 `starting`，等 30~60 秒再看。

---

## 7. 与完整版的差异与限制

| 限制 | 说明 |
|---|---|
| 无真实模型调用 | 诊断、主图、视频脚本、投放建议、复盘均为固定结果；`/model-settings/test` 不访问外部服务 |
| 无真实外链抓取 | 竞品导入、竞品监控、短链落地页使用固定数据或占位跳转 |
| 无并发与持久化 | 数据在单进程内存中；多副本会各自维护一份状态；重启即还原 |
| 无异步任务 | 审批、生成、同步都即时完成，不进入 Celery 队列，没有真实进度与重试 |
| 审批即时生效 | 审批决策只改内存状态，不产生正式对象版本与审计落库 |
| 登录不校验密码 | 任意非空邮箱与密码均可登录，Token 固定为演示 Token |
| 素材固定 | 13 个媒体文件随镜像分发，不会生成新文件；上传/同步接口只维护引用 |
| 模型配置仅演示 | 可选择模型、测试连通性，但不会真正发起模型请求 |

演示版适合产品讲解、前后端联调与交互验收，**不要用于真实经营数据或对外生产环境**。

---

## 8. 常见问题

### 端口被占用

修改 `.env.demo`：

```bash
DEMO_API_PORT=8030
DEMO_WEB_PORT=3001
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8030
```

然后重新启动：

```bash
docker compose --env-file .env.demo -f docker-compose.demo.yml up -d --build
```

- 只改 `DEMO_WEB_PORT`：重新 `up -d` 即可；
- 改了 API 端口或 `NEXT_PUBLIC_API_BASE_URL`：必须重建 web，原因见下一条。

### 镜像拉取慢

`.env.demo.example` 已为 pip 与 npm 配置国内源。若基础镜像也拉取慢，可在 `.env.demo` 覆盖：

```bash
PYTHON_IMAGE=docker.m.daocloud.io/library/python:3.12-slim
NODE_IMAGE=docker.m.daocloud.io/library/node:22-slim
PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
NPM_REGISTRY=https://registry.npmmirror.com
```

修改后执行 `up -d --build`。若镜像源不可用，改回官方地址 `python:3.12-slim`、`node:22-slim`、`https://pypi.org/simple`、`https://registry.npmjs.org`。

### 浏览器里图片 / 视频打不开

先确认 `NEXT_PUBLIC_API_BASE_URL` 是**浏览器可达**的地址，而不是 Compose 内网的 `http://api:8000`：

```text
本机：http://127.0.0.1:8020
服务器：http://<服务器IP或域名>:8020
```

再确认该地址能直接打开：

```bash
curl -I http://127.0.0.1:8020/uploads/generated/main-image-plan-102-271d81fe8d58431086985fa199270b45.png
```

如果 API 端口改过，`NEXT_PUBLIC_API_BASE_URL` 要同步改，并重建 web。

### 改了端口但页面仍请求旧地址

`NEXT_PUBLIC_*` 会在 `next build` 阶段内联进浏览器包，运行时改环境变量不会生效。必须重建 web：

```bash
docker compose --env-file .env.demo -f docker-compose.demo.yml up -d --build web
```

### 登录提示邮箱或密码不正确

演示后端接受任意非空凭据。若仍报错，通常是 web 的 BFF 指向了不可达的 API：

```bash
docker compose --env-file .env.demo -f docker-compose.demo.yml logs --tail=100 web api
```

确认 web 容器内 `API_INTERNAL_BASE_URL=http://api:8000`，且 api 健康。

### 数据被改乱了，想恢复初始状态

重启 api 容器或进程即可：

```bash
docker compose --env-file .env.demo -f docker-compose.demo.yml restart api
```

固定数据没有落库，重启后回到初始快照。

### 验收脚本报缺少 `httpx`

`TestClient` 需要 `httpx`，而演示运行镜像只需要 FastAPI 与 uvicorn。验收环境单独安装：

```bash
python -m pip install "httpx<1"
```

---

## 9. 文件清单

### 新增

| 路径 | 作用 |
|---|---|
| [README-DEMO.md](README-DEMO.md) | 本文，演示版交付说明 |
| [demo/README.md](demo/README.md) | 演示后端模块说明与固定数据维护指南 |
| `demo/api/app/` | 演示后端应用：入口、通用工具、常量、4 个业务域 |
| [demo/api/Dockerfile](demo/api/Dockerfile) | 演示后端镜像，仅安装 fastapi + uvicorn |
| `demo/api/requirements.txt` | 演示后端运行依赖 |
| `demo/api/assets/uploads/` | 13 个固定图片 / 视频素材 |
| [demo/tests/verify_demo.py](demo/tests/verify_demo.py) | 88 路由与响应契约验收脚本 |
| [demo/tests/expected_routes.txt](demo/tests/expected_routes.txt) | 真实后端接口清单基线 |
| [docker-compose.demo.yml](docker-compose.demo.yml) | api + web 两服务编排，无中间件 |
| [.env.demo.example](.env.demo.example) | 演示版端口、公开地址、镜像源模板 |

### 修改

| 路径 | 改动 |
|---|---|
| [web/src/app/login/page.tsx](web/src/app/login/page.tsx) | 登录页预填 `owner@demo.local / demo123456` 并展示演示提示 |
| `web/.env.example` | 默认后端地址改为演示 API 的 `8020` |
| `web/src/lib/api.ts` | 默认后端地址回落到 `8020`，区分 BFF 与浏览器地址 |
| `.gitignore` | 忽略本地生成的 `.env.demo` |
| [README.md](README.md) | 追加“演示版（Docker，固定数据）”入口章节 |

演示交付本身未改动真实后端的业务代码、数据库结构与测试；仓库中已有的其他改动以 `git status` 为准。

---

## 10. 回滚 / 切换回完整版

先停掉演示栈：

```bash
docker compose --env-file .env.demo -f docker-compose.demo.yml down
```

再切回主分支：

```bash
git switch main
```

完整版依赖 MySQL、Redis、PostgreSQL 与 Worker，按 [README.md](README.md) 的“快速开始”准备 `.env` 与中间件。`.env.demo` 是本机生成且已被忽略的文件，切换分支不会带走，也不会影响完整版配置。

如果演示分支还有未提交的改动，切换前先提交或暂存：

```bash
git status
git stash push -u -m "wip: docker demo"
```
