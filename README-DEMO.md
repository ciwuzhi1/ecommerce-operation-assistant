# 演示版（Docker，固定数据）

本文件是 `feature/docker-demo` 分支的**交付与验收指南**。目标只有一个：不准备数据库、不配置模型密钥、不访问外部素材服务，用两条命令把整套工作台跑起来给人看。

演示后端在 `demo/api/`，与真实后端共用同一套 HTTP 路径和响应结构；固定数据、素材与验收记录都在 `demo/` 下，模块级说明见 [demo/README.md](demo/README.md)。

---

## 1. 这个分支与工作区隔离

演示版不是主目录里的一组改动，而是一个**独立的 git worktree**。两个目录共用同一个仓库（同一个 `.git`），各自检出不同分支，互不覆盖：

| | 完整版（主工作区） | 演示版（演示工作区） |
|---|---|---|
| 路径 | `D:\workspace\Commerce-Operations-Assistant\Commerce-Operations-Assistant` | `D:\workspace\Commerce-Operations-Assistant-demo` |
| 分支 | `main` | `feature/docker-demo` |
| HEAD | `d192d27` | 以 `git log -1` 为准（验收基线 `cade12b`，随后追加最终验收报告提交） |
| 后端 | FastAPI + MySQL + Redis + Celery + PostgreSQL | 独立 FastAPI，固定数据，无数据库 |
| 启动 | 完整版 `docker-compose.yml` | `docker-compose.demo.yml`（仅 api + web） |
| 端口 | 见完整版 `.env` | 默认 API `8020` / Web `3000`；本机现场演示用 `8021` / `3010` |

分支上的提交：

- `17debef` feat: 新增固定数据 Docker 演示版（88 接口零数据库依赖）
- `012b792` fix: 收紧演示接口契约并修复演示版交互反馈
- `cade12b` test: 补齐演示版多智能体验收证据与最终修复

验收证据（E2E、前端截图、素材审计、零数据库审计、最终验收报告）均已提交，`git status` 应为空。

查看工作区：

```bash
git worktree list
# D:/workspace/Commerce-Operations-Assistant/Commerce-Operations-Assistant  d192d27 [main]
# D:/workspace/Commerce-Operations-Assistant-demo                            <HEAD>  [feature/docker-demo]
```

新建演示工作区（在已有该分支时）：

```bash
cd D:/workspace/Commerce-Operations-Assistant/Commerce-Operations-Assistant
git worktree add D:/workspace/Commerce-Operations-Assistant-demo feature/docker-demo
```

首次创建分支则用 `git worktree add -b feature/docker-demo D:/workspace/Commerce-Operations-Assistant-demo main`。

隔离要点：

- 两个目录可以同时打开，同一个分支不会在两个 worktree 中同时检出；
- 因此**不需要也不应该在演示目录执行 `git switch main`**，`main` 已被主工作区占用，Git 会拒绝；
- 多套 Compose 栈不要抢同一组端口；演示栈默认 `8020/3000`，E2E 使用 `8050/3020`，验收记录使用 `8040/3010`；
- 验收证据均已提交；只有本地生成的 `.env.demo` 未跟踪，删除 worktree 前如需保留请先备份。

---

## 2. 快速开始

### 2.1 前置要求

- Docker Engine 24+ 与 Docker Compose v2（`docker compose version` 可用）
- 默认可用端口：`8020`（演示 API）与 `3000`（Web）
- 首次构建需要能拉取 Python / Node 基础镜像与依赖包

### 2.2 Docker 启动（推荐）

在演示仓库根目录执行：

```bash
cp .env.demo.example .env.demo
docker compose --env-file .env.demo -f docker-compose.demo.yml up -d --build
```

PowerShell 中复制文件：

```powershell
Copy-Item .env.demo.example .env.demo
```

默认打开地址：

| 用途 | 地址 |
|---|---|
| 工作台 | <http://127.0.0.1:3000> |
| 演示 API 健康检查 | <http://127.0.0.1:8020/health> |
| API 文档 | <http://127.0.0.1:8020/docs> |
| 素材直链示例 | <http://127.0.0.1:8020/uploads/generated/main-image-plan-102-271d81fe8d58431086985fa199270b45.png> |

> 本机已为现场演示配置好 `.env.demo`（Web `3010` / API `8021`），与占用 `3000` 的主开发服务器隔离；**不要再次执行上面的 `cp` 覆盖它**，直接运行 §3 的 `start-demo.cmd` 即可。

演示账号（登录页已预填）：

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

> 端口被占用或需要与别的验收栈并行时，先按 §9 改 `.env.demo` 的端口与 `NEXT_PUBLIC_API_BASE_URL`，再执行 `up -d --build`。只对 web 执行 `up -d` 可以换宿主机端口，但改公开地址必须重建 web。

### 2.3 不部署时如何本地联调

不启动 Docker 也可以直接跑演示后端与前端，适合改固定数据、排查前端问题或做页面验收。

终端 1，启动演示 API（端口 `8030`，避开 Compose 的 `8020`）：

```bash
cd demo/api
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --port 8030
```

终端 2，启动 Web（端口 `3001`，避开 Compose 的 `3000`）：

```bash
cd web
npm ci
API_INTERNAL_BASE_URL=http://127.0.0.1:8030 \
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8030 \
npm run dev -- -p 3001
```

Windows PowerShell：

```powershell
cd web
npm ci
$env:API_INTERNAL_BASE_URL="http://127.0.0.1:8030"
$env:NEXT_PUBLIC_API_BASE_URL="http://127.0.0.1:8030"
npm run dev -- -p 3001
```

打开 <http://127.0.0.1:3001>。两个地址分工不同：

- `API_INTERNAL_BASE_URL`：Next.js BFF 在**服务端**请求后端，本地指 `8030`，Compose 内指 `http://api:8000`；
- `NEXT_PUBLIC_API_BASE_URL`：**浏览器**直接访问后端，用于图片、视频与短链，必须是浏览器可达地址。

> 验收记录为避开并行任务，曾使用 API `8034` / Web `3001`（前端验收）与 `8040` / `3010`（Docker 验收）。端口本身不影响结论；关键是 `NEXT_PUBLIC_API_BASE_URL` 与浏览器实际访问的 API 端口一致。

---

## 3. AI 运营指挥中心（现场演示）

`/copilot` 把 Agent 能力收敛成一条可讲解的演示主线，适合 5–10 分钟现场展示。

**访问地址**：<http://127.0.0.1:3010/copilot>（登录后从首页右上角「AI 指挥中心」进入，账号同 §2.2）

**6 条预置指令**：

| 指令 | 演示重点 |
|---|---|
| 商品诊断 | 商品定位、价格带与痛点结论 |
| 创意素材 | 主图 / 视频方案与已生成素材 |
| 库存巡检 | 库存风险与补货建议 |
| 投放实验 | 投放建议、实验分组与效果看板 |
| 竞品监控 | 竞品价格与卖点变化 |
| 全店巡检 | 多店铺经营异常汇总 |

**一键演示**：点击右上角「一键演示」，系统自动运行「商品诊断」指令并自动批准审批闸门，完整走完 意图识别 → 多 Agent 编排 → 图片/视频产物 → 人工审批 → 写入完成；其余 5 条指令可单条点击「运行」。所有结果均来自固定数据，不调用真实模型。

**素材随镜像分发**：6 张图片与 7 段视频已打包进 `demo/api` 镜像的 `assets/uploads/`，页面直接从 `/uploads/...` 读取，不依赖外部图床或对象存储。

**与主工作区隔离**：演示栈使用 API `8021` / Web `3010`，主工作区开发服务器 `3000` 与本机演示 API `8020` 不受影响，两套栈可同时运行。

启动（Windows 双击，或在仓库根目录执行）：

```bat
start-demo.cmd
```

停止：

```bat
stop-demo.cmd
```

### 云服务器部署（单端口）

把本目录上传到云服务器（或 `git clone` 后切到 `feature/docker-demo`），在仓库根目录执行：

```bash
docker compose -f docker-compose.cloud.yml up -d --build
```

默认只暴露 Web 的 **80** 端口，访问：

```text
http://<服务器公网 IP>/copilot
```

如果 80 已被占用，指定 `WEB_PORT`：

```bash
WEB_PORT=8080 docker compose -f docker-compose.cloud.yml up -d --build
# 访问 http://<服务器公网 IP>:8080/copilot
```

- 安全组只需要放行 80（或你设置的 `WEB_PORT`）；
- API 不发布宿主端口，图片、视频、推广短链由 Next.js 的 `/uploads` 与 `/api/v1` 反向代理到内网 `api:8000`；
- `/health` 同样由 Web 代理，部署后可直接访问 `http://<服务器公网 IP>/health` 做健康检查；
- 不需要在构建期填写公网 IP，也不需要对外暴露 8021；
- 固定数据在容器内，重启恢复初始快照；13 个图片/视频素材随镜像分发，不依赖外网。

部署后可运行验收（把地址换成服务器地址）：

```bash
COPILOT_WEB_URL=http://<服务器公网 IP> \
COPILOT_API_URL=http://<服务器公网 IP> \
  python demo/tests/copilot_acceptance.py

python demo/tests/copilot_routing_matrix.py --url http://<服务器公网 IP>
```

### 汇报材料

| 文件 | 用途 |
|---|---|
| `demo/AI运营指挥中心-管理层汇报.pptx` | 12 页 PPT，含讲稿备注，适合现场投影 |
| `demo/AI运营指挥中心-管理层汇报.pdf` | 同内容 PDF，方便预览或发群 |
| `demo/AI运营指挥中心-多智能体协作业务方案.pdf` | 业务层多智能体协作方案，含角色分工、协作机制、前后端解耦 |
| `demo/DEMO-SCRIPT.md` | 两分钟现场演示讲解稿 |

---

## 4. 架构与数据流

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

- 没有 MySQL、Redis、PostgreSQL、Celery，也没有 Worker 进程；`/health` 固定返回 `database=disabled`；
- 所有写操作只修改演示 API 进程内的列表，容器或进程重启即还原；
- 固定数据使用统一的 `DEMO_NOW = 2026-11-20T10:00:00Z` 生成相对时间，多次请求结果稳定；
- 图片与视频在镜像构建时由 `COPY assets ./assets` 打进 api 镜像，不依赖 `uploads` 命名卷，也不访问外部对象存储；
- 浏览器侧素材地址在 `next build` 阶段由 `NEXT_PUBLIC_API_BASE_URL` 内联，运行时改环境变量不会生效。

---

## 5. 覆盖范围与演示数据

### 5.1 接口：88 个

演示后端共 **88 个接口**，与真实后端逐条对齐，清单见 [demo/tests/expected_routes.txt](demo/tests/expected_routes.txt)。验收脚本用 FastAPI 的 OpenAPI 路由表与该清单做集合比对，多一条或少一条都会失败。

覆盖模块：

- 健康检查、登录与当前用户；
- 店铺、平台账号、库存汇总、库存流水、库存建议；
- 商品、SKU、库存流水、平台映射、竞品与竞品监控；
- 创意方案、诊断、主图/视频生成、生成任务、素材同步；
- 经营数据、复盘报告、投放建议、投放实验与看板；
- 推广链接、短链跳转；
- 工作区、导入预览、4 个 CSV 模板、演示数据初始化；
- Agent 目录、任务、运行、审批、记忆、会话。

### 5.2 页面：19 个页面 / 页签

| 路径 | 内容 |
|---|---|
| `/` | 首页：店铺视图、商品池、演示与导入入口 |
| `/login` | 登录页，预填演示账号 |
| `/imports` | 导入中心：4 个模板下载、3 组 CSV 导入 |
| `/settings` | 模型设置：文本 / 图片 / 视频三组配置与用户管理 |
| `/stores/1` ~ `/stores/3` | 店铺详情：库存异常提示、店铺商品、库存概览、库存流水、运营流程 |
| `/products/1` ~ `/products/5` | 商品详情，10 个 Tab：商品&竞品、运营 Agent、诊断、主图、视频、素材库、链接、投放、任务、复盘 |
| `/products/{id}/generation-jobs/{jobId}` | 单条生成任务详情（商品 1 固定有 1001 图片、1002 视频） |
| `/agent` | Agent 中心：Agent 入口、任务中心、审批收件箱、结构化记忆、Agent 目录 |

Agent 中心的审批与记忆不是独立路由，而是页面内锚点：

- `#agent-entry`：创建受控任务；
- `#task-center`：任务列表与取消；
- `#approval-inbox`：待审批收件箱；
- `#memory`：结构化记忆；
- `#catalog`：1 个协调者 + 8 个专业 Agent + 7 条工作流目录。

前端验收覆盖其中 **19 个页面/页签组合**，明细见 §7.4。

### 5.3 素材：6 张图片 + 7 段视频

`demo/api/assets/uploads/` 下随镜像分发 **13 个已生成媒体文件**：

- 6 张主图：`generated/main-image-plan-*.png`
- 7 段视频：`generated-videos/video-plan-*.mp4`

这些文件来自完整版 `api/uploads/` 中已经生成好的素材，演示版只做复制与固定引用，不调用图片/视频模型。前端通过 `/uploads/...` 静态路径访问。

> **MIME 提示**：6 个 `.png` 文件的字节实际是 JPEG（magic `ff d8 ff`），FastAPI `StaticFiles` 按扩展名返回 `image/png`。浏览器可正常显示；若客户端做严格 MIME 校验，需要替换素材或改用 `.jpg` 扩展名。

引用关系：

| 商品 | 主图计划 ID | 视频计划 ID |
|---|---|---|
| 1 低糖燕麦饼干 | 102、103 | 106、107 |
| 2 便携冷萃咖啡液 | 19、20 | 2（两个版本） |
| 3 轻量保温杯 | 7 | 26 |
| 4 水润修护面膜 | 95 | 43、99 |
| 5 蓝牙运动耳机 | 无 | 无 |

文件名与 URL 常量集中在 `demo/api/app/constants.py`，各业务域只引用常量，不要在页面或接口里手写路径。

### 5.4 演示数据地图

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

Agent 任务（101–106）：

| 任务 ID | 工作流 | 对象 | 状态 |
|---|---|---|---|
| 101 | `product_diagnosis_flow` | 商品 1 低糖燕麦饼干 | `completed` |
| 102 | `product_diagnosis_flow` | 商品 2 便携冷萃咖啡液 | `awaiting_approval` |
| 103 | `inventory_risk_flow` | 商品 3 轻量保温杯 | `running` |
| 104 | `competitor_intelligence_flow` | 商品 4 水润修护面膜 | `failed` |
| 105 | `growth_experiment_flow` | 商品 1 低糖燕麦饼干 | `queued` |
| 106 | `full_ops_review_flow` | 店铺 1 抖音演示店 | `cancelled` |

运行（301–305）：

| 运行 ID | 任务 | 状态 |
|---|---|---|
| 301 | 101 | `completed` |
| 302 | 102 | `awaiting_review` |
| 303 | 103 | `running` |
| 304 | 104 | `failed` |
| 305 | 105 | `cancelled` |

审批（201–204）：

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
- 结构化记忆 5 条：4 条 `active`、1 条 `revoked`，覆盖品牌语气、目标人群、库存策略等示例；
- 生成任务 8 条（1001–1008）：商品 1–4 各有 1 条图片 + 1 条视频，商品 1 对应 1001 图片、1002 视频。

---

## 6. 推荐 5 分钟演示脚本

按下面顺序走，覆盖“数据 → 素材 → 投放 → 任务 → 审批 → 记忆 → 配置”的完整故事：

| 时间 | 页面 | 讲解点 |
|---|---|---|
| 0:00 | `/` | 多平台工作台：3 个店铺、5 个商品；说明无数据库、演示账号与数据边界 |
| 0:40 | `/products/1?tab=overview` | 商品 1「低糖燕麦饼干」：2 个 SKU、库存、平台映射、竞品监控 |
| 1:10 | 同页 `?tab=diagnosis` | 固定诊断结论：定位、价格带、痛点与建议 |
| 1:40 | `?tab=main-images`、`?tab=video`、`?tab=assets` | 2 张主图 + 2 段视频均为真实文件；切到素材库确认可打开、可播放（验证 `NEXT_PUBLIC_API_BASE_URL`） |
| 2:20 | `?tab=ads` | 投放建议、实验看板与投放实验数据 |
| 2:50 | `?tab=jobs` | 生成任务 1001（图片）/ 1002（视频），点进详情看结果与事件 |
| 3:10 | `/agent` | 任务中心：101 完成、102 待审批、103 运行中、104 失败、105 排队、106 已取消 |
| 3:40 | `/agent#approval-inbox` | 通过 **#202**：页面提示“操作已提交”；任务 102 变为 `completed`，运行 302 收尾，同任务的 #201 自动转为 `cancelled`，待审批箱清空 |
| 4:10 | `/agent#memory` | 5 条结构化记忆（4 条生效、1 条已撤销），演示撤销一条后从生效列表移除 |
| 4:30 | `/settings`、`/imports` | 三组模型配置与连通性测试（演示模式固定成功）、4 个 CSV 模板与 3 组导入 |
| 4:50 | 收尾 | 强调所有写操作只改进程内存，重启即恢复初始数据 |

只想演示审批时，直接打开 <http://127.0.0.1:3000/agent#approval-inbox>。审批决策与同任务剩余审批的联动只改内存，不会写入磁盘；重启 api 后 #201 / #202 会恢复为 `pending`。

---

## 7. 验证与验收

三份证据文件与截图目录：

- [demo/tests/docker_verify.md](demo/tests/docker_verify.md) —— Docker 构建、健康、素材、零数据库证据
- [demo/tests/frontend_acceptance.md](demo/tests/frontend_acceptance.md) —— 19 个页面/页签与 15 项交互验收
- [demo/tests/e2e/README.md](demo/tests/e2e/README.md) + [demo/tests/e2e/last_run.txt](demo/tests/e2e/last_run.txt) —— 可重复 E2E 套件与最近一次结果
- [demo/tests/screenshots/](demo/tests/screenshots/) —— 43 张截图（1440、390、交互成功态、修复前后）

### 7.1 API 契约验收（不启动服务）

```bash
cd demo/api
python ../tests/verify_demo.py
```

脚本检查：路由表与真实后端一致、读接口返回 200 且关键字段齐全、代表性写接口可演示、响应中的每个 `/uploads/...` 素材在磁盘上存在。

预期输出（当前实测）：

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

`agent_runs` 是脚本遍历到的全量固定运行数（301–305），共 5 条。

验收脚本依赖 FastAPI `TestClient`；若当前 Python 环境没有 `httpx`，先执行：

```bash
python -m pip install "httpx<1"
```

### 7.2 浏览器 E2E（一条命令）

在仓库根目录执行：

```bash
python demo/tests/e2e/run_e2e.py
```

脚本会启动隔离的 Compose 项目 `eoa-e2e`（Web `3020` / API `8050`），依次走完登录、首页、商品页签、生成诊断/投放、创建任务、审批、撤销记忆、库存入库、CSV 模板、媒体、退出与清理，最后拆除栈并检查端口释放。

预期结果：

```text
RESULT: 14 passed, 0 failed, 0 skipped
```

最近一次实测见 [demo/tests/e2e/last_run.txt](demo/tests/e2e/last_run.txt)：13 个业务场景 + 1 项 teardown 全部通过；审批场景为 `approved #202; pending before=2 after=0`。

常用参数：

```bash
python demo/tests/e2e/run_e2e.py --no-build   # 复用镜像
python demo/tests/e2e/run_e2e.py --keep       # 保留栈便于手工检查
python demo/tests/e2e/run_e2e.py --no-docker  # 只测已启动的栈
```

Docker 不可用时会自动回落到本地进程（同一组 `3020/8050` 端口），但 `--no-docker` 不会重置进程内状态，重复跑前需重启演示 API。

### 7.3 Docker 打包验收摘要

依据 [demo/tests/docker_verify.md](demo/tests/docker_verify.md)：

| 项目 | 结果 |
|---|---|
| Compose 配置 | `docker compose config` 退出码 0，仅 `api`、`web` 两个服务 |
| 隔离项目 / 端口 | `eoa-final`，API `8040` / Web `3010`（自定义 `.env.demo`） |
| 构建 | 缓存命中，构建 + 启动合计 **62 秒**（冷构建更久） |
| 健康 | `api`、`web` 均 `healthy`，web 在 api healthy 后启动 |
| 镜像 | API **268 MB**，Web **1.04 GB** |
| 素材 | 镜像内 13 个文件，逐一下载 **13/13 HTTP 200**，字节非零 |
| SSR | `/products/1?tab=assets` HTML 中 **26 处** `http://127.0.0.1:8040/uploads/` 引用 |
| 零数据库 | 镜像内无 `sqlalchemy`/`pymysql`/`psycopg`/`redis`/`celery` 等驱动；API 日志数据库关键字计数 0 |
| 清理 | `down --remove-orphans` 后容器、网络、端口全部释放 |

### 7.4 前端验收摘要

依据 [demo/tests/frontend_acceptance.md](demo/tests/frontend_acceptance.md)：

- **19 个页面/页签** 全部 HTTP 200，无控制台错误、无 Next.js 错误浮层、无页面级横向溢出；
- **15/15 项真实浏览器交互**通过，包括此前失败的**审批通过 #202**（#202 → `approved`，任务 102 → `completed`，运行 302 收尾）；
- 390×844 响应式抽查 8 个页面/页签（另含页签横向滚动截图），无横向溢出，首页头部不再逐字竖排；
- 图片均 200 `image/png`；视频 `readyState=4`、可播放；
- `npx tsc --noEmit` 与 `npm run build`（演示环境变量）均退出码 0。

截图目录：[demo/tests/screenshots/](demo/tests/screenshots/)（1440 页面矩阵、390 响应式、交互成功态、倒计时修复前后）。

---

## 8. 已知限制与注意事项

| 限制 | 说明 |
|---|---|
| 无真实模型调用 | 诊断、主图、视频脚本、投放建议、复盘均为固定结果；`/model-settings/test` 不访问外部服务，整个演示后端不发起真实模型或外网请求 |
| 无真实外链抓取 | 竞品导入、竞品监控、短链落地页使用固定数据或占位跳转 |
| 无并发与持久化 | 数据在单进程内存中；多副本会各自维护一份状态；重启即还原 |
| 无异步任务 | 审批、生成、同步都即时完成，不进入 Celery 队列，没有真实进度与重试 |
| 审批即时生效 | 审批决策只改内存状态，不产生正式对象版本与审计落库 |
| 登录不校验密码 | 任意非空邮箱与密码均可登录，Token 固定为 `demo-fixed-token` |
| 素材固定 | 13 个媒体文件随镜像分发，不会生成新文件；上传/同步接口只维护引用 |
| 素材语义仅占位 | 图片与视频是历史生成结果直接复用，个别商品的主图/视频内容与商品名称不完全对应（详见 `demo/tests/media_audit.md` §3.3），仅用于演示素材生产链路 |
| 演示时钟 | 数据时间轴固定在 `DEMO_NOW = 2026-11-20T10:00:00Z`；前端在 `mode=demo` 时用最新 `updated_at` 作为参考时钟，避免真实时间把审批误判为“已过期” |
| PNG/JPEG MIME | `.png` 文件实际是 JPEG 字节，按扩展名返回 `image/png`；浏览器正常，严格 MIME 客户端需替换素材 |
| 构建时间 | 缓存命中约 62 秒；冷构建需拉基础镜像、npm 依赖并跑 `next build`，明显更久 |
| 构建期烘焙 | `NEXT_PUBLIC_API_BASE_URL` 在 `next build` 时内联，改公开地址必须重建 web |
| 镜像 tag 共享 | `ecommerce-operation-assistant-demo-{api,web}:latest` 是通用 tag，并行栈（如 `eoa-e2e`）会共用；不要在别的栈运行时强制删除镜像 |
| 依赖未精确锁定 | `requirements.txt` 为范围约束，不同时间重建可能得到不同版本（验收时 fastapi 0.165.0 / uvicorn 0.54.0） |

演示版适合产品讲解、前后端联调与交互验收，**不要用于真实经营数据或对外生产环境**。

---

## 9. 常见问题

### 端口被占用 / 与另一个验收栈冲突

修改 `.env.demo`（或直接在命令前加环境变量）：

```bash
DEMO_API_PORT=8030
DEMO_WEB_PORT=3001
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8030
```

然后重建：

```bash
docker compose --env-file .env.demo -f docker-compose.demo.yml up -d --build
```

- 只改 `DEMO_WEB_PORT`：重新 `up -d` 即可；
- 改了 API 端口或 `NEXT_PUBLIC_API_BASE_URL`：必须重建 web，原因见下一条。

常用端口分配（互不冲突）：

| 用途 | API | Web | Compose 项目 |
|---|---|---|---|
| README 默认 | `8020` | `3000` | `ecommerce-operation-assistant-demo` |
| Docker 验收记录 | `8040` | `3010` | `eoa-final` |
| E2E 套件 | `8050` | `3020` | `eoa-e2e` |
| 本地无 Docker 联调 | `8030` | `3001` | 无 |

### 改了端口但页面仍请求旧地址

`NEXT_PUBLIC_*` 会在 `next build` 阶段内联进浏览器包，运行时改环境变量不会生效。必须重建 web：

```bash
docker compose --env-file .env.demo -f docker-compose.demo.yml up -d --build web
```

可在页面源码或浏览器网络面板确认实际请求的是新地址。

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

### 如何删除演示 worktree

先停栈，确认本地 `.env.demo` 等未跟踪文件已备份（验收证据已提交），然后**在主工作区**执行：

```bash
cd D:/workspace/Commerce-Operations-Assistant/Commerce-Operations-Assistant
git worktree remove D:/workspace/Commerce-Operations-Assistant-demo
git worktree prune
```

有未跟踪文件时 Git 会拒绝删除；确认不再需要后再加 `--force`。删除前请确认 `feature/docker-demo` 的提交已合并或另行保留，否则目录内的未提交改动会丢失。

---

## 10. 文件清单与回滚

### 10.1 新增

| 路径 | 作用 |
|---|---|
| [README-DEMO.md](README-DEMO.md) | 本文，演示版交付、验收与运维指南 |
| [demo/README.md](demo/README.md) | 演示后端模块说明与固定数据维护指南 |
| `demo/api/app/` | 演示后端：入口、常量、通用工具、4 个业务域 |
| [demo/api/Dockerfile](demo/api/Dockerfile) | 演示后端镜像，仅安装 fastapi + uvicorn，素材随镜像分发 |
| `demo/api/.dockerignore`、`demo/api/requirements.txt` | 构建忽略与运行依赖 |
| `demo/api/assets/uploads/` | 6 张图片 + 7 段视频，共 13 个固定素材 |
| [demo/tests/verify_demo.py](demo/tests/verify_demo.py) | 88 路由、响应契约、写接口与素材存在性验收 |
| [demo/tests/expected_routes.txt](demo/tests/expected_routes.txt) | 真实后端 88 接口清单基线 |
| [demo/tests/docker_verify.md](demo/tests/docker_verify.md) | Docker 打包验收记录 |
| [demo/tests/frontend_acceptance.md](demo/tests/frontend_acceptance.md) | 前端页面与交互验收记录 |
| [demo/tests/e2e/](demo/tests/e2e/) | 可重复浏览器 E2E 套件（`run_e2e.py`、`README.md`、`last_run.txt`） |
| [demo/tests/screenshots/](demo/tests/screenshots/) | 43 张验收截图 |
| [docker-compose.demo.yml](docker-compose.demo.yml) | api + web 两服务编排，无中间件 |
| [.env.demo.example](.env.demo.example) | 演示版端口、公开地址、镜像源模板 |
| [start-demo.cmd](start-demo.cmd)、[stop-demo.cmd](stop-demo.cmd) | Windows 一键启动 / 停止演示栈 |
| `.env.demo` | 本机生成且已被忽略的端口与镜像源配置（现场演示用 `3010/8021`） |

### 10.2 修改

| 路径 | 改动 |
|---|---|
| [web/src/app/login/page.tsx](web/src/app/login/page.tsx) | 登录页预填 `owner@demo.local / demo123456` 并展示演示提示 |
| `.gitignore` | 忽略本机 `.env.demo`，放行 `demo/api/assets/uploads/` 入库 |
| [README.md](README.md) | 追加“演示版（Docker，固定数据）”入口 |
| `web/src/lib/api.ts` | 新增 `getApiMode()`，按后端 `mode` 判断演示时钟（未改默认后端地址，仍为 `8000`） |
| `web/src/app/agent/page.tsx`、`web/src/components/approval-countdown.tsx` | 演示模式使用快照参考时间，修复审批被误判“已过期” |
| `web/src/app/page.tsx` | 首页头部允许换行，修复 390px 文字逐字竖排 |
| `demo/api/app/**`、`demo/tests/verify_demo.py` | 收紧 88 接口契约、补齐校验与演示反馈 |
| `web/src/app/**/route.ts` | BFF 表单与操作反馈归一化，保证成功/失败提示一致 |

演示交付未改动真实后端的业务代码、数据库结构与既有测试；验收修复与证据均已提交，`git status` 应为空。

### 10.3 回滚 / 切换回完整版

主工作区与演示工作区是彼此独立的目录，**切换 = 打开另一个目录**，不需要在演示目录 checkout：

```bash
# 停止演示栈
cd D:/workspace/Commerce-Operations-Assistant-demo
docker compose --env-file .env.demo -f docker-compose.demo.yml down

# 回到主工作区继续完整版（main 已在此检出）
cd D:/workspace/Commerce-Operations-Assistant/Commerce-Operations-Assistant
git status
```

完整版依赖 MySQL、Redis、PostgreSQL 与 Worker，按 [README.md](README.md) 的“快速开始”准备 `.env` 与中间件。`.env.demo` 是本机生成且已被忽略的文件，不会影响完整版配置。

如果要把演示改动合入 `main`：

```bash
cd D:/workspace/Commerce-Operations-Assistant/Commerce-Operations-Assistant
git merge feature/docker-demo
```

如果只想丢弃演示工作区（**会丢失未提交的本地改动与 `.env.demo`；已提交的证据仍在分支上**）：

```bash
cd D:/workspace/Commerce-Operations-Assistant/Commerce-Operations-Assistant
git worktree remove --force D:/workspace/Commerce-Operations-Assistant-demo
git worktree prune
```
