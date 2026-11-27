# Docker 演示打包验收记录

- 验收对象：`docker-compose.demo.yml`、`.env.demo.example`、`demo/api/Dockerfile`、`demo/api/requirements.txt`、`demo/api/.dockerignore`、`web/Dockerfile`
- 环境：Windows 10.0.26200 x64 / Git Bash / Docker 29.2.1 / Docker Compose v5.0.2
- 工作区：`D:\workspace\Commerce-Operations-Assistant-demo`（分支 `feature/docker-demo`）
- 提交：`012b79260d60cf1151aa0fd2afd28480cbdddbd0`（`012b792 fix: 收紧演示接口契约并修复演示版交互反馈`），工作区干净
- 隔离 compose 项目：`eoa-final`，宿主机端口 **8040**（API）/ **3010**（Web）
- 验收日期：2026-11-27
- 结论：**PASS**（全部验收项通过，未修改任何配置/代码文件）

> 说明：本次验收只读运行。仅创建了被 `.gitignore` 忽略的临时 `.env.demo`（已删除），并更新本记录文件。未触碰 `3000/8020/8030/3001` 端口，也未操作其他 compose 项目（`eoa-e2e`）。

## 1. Compose 配置校验

```bash
cd /d/workspace/Commerce-Operations-Assistant-demo
docker compose --env-file .env.demo.example -f docker-compose.demo.yml config
```

- 退出码 **0**，无 warning/error。
- 解析出 `api`、`web` 两个服务；默认端口 `8020`/`3000`；`NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8020`；`web.depends_on.api.condition=service_healthy`；`api` 使用 `python:3.12-slim`，`web` 使用 `node:22-slim`。
- 修正：无需修改。

## 2. 临时 .env.demo

```bash
cat > .env.demo <<'EOF'
DEMO_API_PORT=8040
DEMO_WEB_PORT=3010
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8040
PYTHON_IMAGE=python:3.12-slim
NODE_IMAGE=node:22-slim
PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
NPM_REGISTRY=https://registry.npmmirror.com
EOF
```

- `git check-ignore -v .env.demo` → `.gitignore:5:.env.demo`（确认未入库）。
- `docker compose -p eoa-final --env-file .env.demo ... config` 解析结果：项目名 `eoa-final`，端口 `3010→3000`（web）、`8040→8000`（api），两处 `NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8040`。

## 3. 构建并启动全栈

```bash
time docker compose -p eoa-final --env-file .env.demo -f docker-compose.demo.yml up -d --build
```

- 结果：成功，退出码 **0**，**构建 + 启动合计 62 秒**（API/Web 构建层均命中本机缓存，未重新下载依赖、未重跑 `next build`）。
- 构建阶段无 warning/error。
- 镜像（验证时刻）：

| 镜像 | image id | `docker images` 大小 |
| --- | --- | --- |
| `ecommerce-operation-assistant-demo-api:latest` | `22daec2d616e` | 268 MB |
| `ecommerce-operation-assistant-demo-web:latest` | `594c17ad4be3` | 1.04 GB |

启动顺序符合预期：`api` 先 `Healthy`，随后 `web` 才启动（`depends_on: service_healthy`）。

`docker compose ps`：

```text
NAME              SERVICE   STATUS                   PORTS
eoa-final-api-1   api       Up 2 minutes (healthy)   0.0.0.0:8040->8000/tcp, [::]:8040->8000/tcp
eoa-final-web-1   web       Up 2 minutes (healthy)   0.0.0.0:3010->3000/tcp, [::]:3010->3000/tcp
```

`docker compose ... config --services` 仅输出 `api`、`web`，无 MySQL/Redis/PostgreSQL/Worker 等额外服务。

## 4. API 验收证据

| 请求 | 结果 |
| --- | --- |
| `GET /health` | `200`，`application/json`，51 bytes，`{"status":"ok","mode":"demo","database":"disabled"}` |
| `GET /api/v1/products` | `200`，2678 bytes，数组长度 **5**，id `[1,2,3,4,5]` |
| `GET /api/v1/products/1` | `200`，24980 bytes；`skus` **2**、`creative_plans` **2**、`generated_assets` **4** |
| `GET /uploads/generated/main-image-plan-7-...png` | `200`，`image/png`，**255519** bytes |
| `GET /uploads/generated/main-image-plan-102-...png` | `200`，`image/png`，**151027** bytes |
| `GET /uploads/generated-videos/video-plan-106-...mp4` | `200`，`video/mp4`，**1366529** bytes |
| `GET /uploads/generated-videos/video-plan-2-523b...mp4` | `200`，`video/mp4`，**473105** bytes |
| `POST /api/v1/auth/login`（`owner@demo.local` / `demo123456`） | `200`，`access_token=demo-fixed-token`，返回 owner 用户 |
| `GET /api/v1/auth/me`（Bearer `demo-fixed-token`） | `200`，owner 用户 |

全量素材检查（镜像内 13 个文件逐一下载）：

```text
OK=13 FAIL=0
```

每个请求均为 `200` 且 `bytes > 0`。

关键响应片段：

```json
{"status":"ok","mode":"demo","database":"disabled"}
```

```json
{"id":1,"product_id":1,"creative_plan_id":101,"asset_type":"image",
 "url":"/uploads/generated/main-image-plan-102-271d81fe8d58431086985fa199270b45.png", ...}
```

## 5. Web 验收证据

| 请求 | 结果 |
| --- | --- |
| `GET /login` | `200`，`text/html; charset=utf-8`，**11537** bytes |
| `GET /` | `200`，`text/html`，**63288** bytes |
| `GET /products/1?tab=assets` | `200`，`text/html`，**72498** bytes |
| 上述页面 SSR HTML 中 `http://127.0.0.1:8040/uploads/` | **26** 处（含重复引用；覆盖 2 张 PNG 与视频路径） |
| `POST /login/submit`（表单登录） | 最终 `200`（跟随重定向到 `/`），写入 Cookie `eo_auth_token=demo-fixed-token`（httpOnly） |
| `GET /agent`（携带 Cookie） | `200`，`text/html`，**182263** bytes |

SSR 素材地址样例（确认为 8040，而非默认 8020）：

```html
src="http://127.0.0.1:8040/uploads/generated/main-image-plan-102-271d81fe8d58431086985fa199270b45.png"
```

说明：素材 URL 只在 `?tab=assets` 标签页渲染，`/` 与 `/login` 本身不含素材地址，属预期。

## 6. 日志与「零数据库」验证

API 日志中数据库/连接类关键字计数：

```bash
docker logs eoa-final-api-1 2>&1 | grep -Eic "mysql|redis|postgres|psycopg|pymysql|sqlalchemy|connect"
# 0
```

日志只有 uvicorn 启动、健康检查与 HTTP 200 访问记录，无任何数据库连接、重试或 `connection refused`。Web 容器通过 compose 内网访问 API（`172.24.0.3` 调用 `/api/v1/products`、`/api/v1/stores`、`/api/v1/products/1` 等），均为 `200 OK`。

镜像内依赖检查：

```bash
docker run --rm --entrypoint python ecommerce-operation-assistant-demo-api:latest -c \
  "import importlib.util as u; print({m: bool(u.find_spec(m)) for m in ['sqlalchemy','pymysql','psycopg','psycopg2','redis','celery','asyncpg','aiomysql']})"
# {'sqlalchemy': False, 'pymysql': False, 'psycopg': False, 'psycopg2': False,
#  'redis': False, 'celery': False, 'asyncpg': False, 'aiomysql': False}
```

`pip list` 共 22 个包：`annotated-doc`、`annotated-types`、`anyio`、`click`、`fastapi`、`h11`、`httptools`、`idna`、`opentelemetry-api`、`pip`、`pydantic`、`pydantic_core`、`python-dotenv`、`PyYAML`、`starlette`、`typing_extensions`、`typing-inspection`、`uvicorn`、`uvloop`、`watchfiles`、`websockets` 等；**无任何数据库或队列驱动**。

实际解析版本：`fastapi 0.165.0`、`starlette 1.10.0`、`uvicorn 0.54.0`、`pydantic 2.14.4`（requirements 为范围约束，非精确锁定）。

## 7. 镜像内容检查

API 镜像 `/app/assets/uploads`：

```text
generated/*.png                       6 个
generated-videos/*.mp4                7 个
COUNT=13
```

与仓库 `demo/api/assets/uploads` 的 13 个文件完全一致，均可通过 `/uploads/...` 访问。

密钥扫描（两个镜像）：

```bash
# API
find /app -maxdepth 3 \( -name ".env" -o -name ".env.*" -o -name "*.pem" -o -name "*.key" -o -name "*.p12" \) | wc -l
# 0
# Web
find /app -maxdepth 3 \( -name ".env" -o -name ".env.*" -o -name "*.pem" -o -name "*.key" \) | wc -l
# 0
```

- API 运行用户 `demo`（UID 10001），`/app` 仅含 `app/`、`assets/`、`requirements.txt`。
- Web 运行用户 `node`，`/app` 仅含 `.next/`、`node_modules/`、`package.json`、`public/`；无源码与 `.env*`。

## 8. 关闭与清理

```bash
docker compose -p eoa-final --env-file .env.demo -f docker-compose.demo.yml down --remove-orphans
rm -f .env.demo
```

- `eoa-final-api-1`、`eoa-final-web-1` 已停止并删除，`eoa-final_default` 网络已删除；`down` 退出码 **0**。
- `docker ps -a --filter label=com.docker.compose.project=eoa-final` → **0** 个容器。
- `netstat`：8040/3010 无 `LISTENING`（仅残留短时 `TIME_WAIT`），端口已释放。
- `.env.demo` 已删除；`git status --short` 为空。
- 本次运行创建的容器/网络已全部清理。

镜像删除说明：`docker rmi ecommerce-operation-assistant-demo-{api,web}:latest` 被拒绝，原因是并行的另一个 compose 项目 `eoa-e2e`（端口 8050/3020）正在使用同名 tag 的镜像。为避免影响并行任务，**未强制删除**（`-f`）这两个镜像；`eoa-final` 项目自身已无任何容器/网络占用。

## 9. 失败与修正

本次验收未出现构建、启动或接口失败，未修改任何配置/代码文件。

非阻塞观察项：

1. **构建耗时**：本次 62 秒，因本机已有构建缓存（依赖层与 `next build` 均命中）。冷构建（首次拉依赖 + Next.js 生产构建）会显著更久，首次演示部署需预留时间。
2. **素材扩展名与实际编码不一致（既有问题，非本次引入）**：`assets/uploads/generated/*.png` 的字节实际为 JPEG（magic `ff d8 ff`），由 StaticFiles 按扩展名返回 `image/png`。浏览器可正常显示；本次按「200 + `image/png` + 非零字节」判定通过。若后续有严格 MIME 校验的客户端，需替换素材或改用 `.jpg` 扩展名。
3. **依赖未精确锁定**：`requirements.txt` 使用范围约束，不同时间重建可能得到不同版本；本次解析到 `fastapi 0.165.0` / `starlette 1.10.0` / `uvicorn 0.54.0`。如需可复现构建，建议锁定精确版本。
4. **镜像 tag 共享**：`ecommerce-operation-assistant-demo-api/web:latest` 为通用 tag，并行项目 `eoa-e2e` 也在使用，因此清理时无法安全删除镜像；该项目的容器未做任何操作。
5. 仓库中另有一个早于本次运行的 `ecommerce-operation-assistant-demo-api:test`（id `73984e43351d`，21:48 创建），非本次产物，未删除。

## 10. 最终结论

**PASS**

- `docker compose config` 校验通过（退出码 0）。
- 两个镜像由 commit `012b792` 的干净工作区构建成功，`api`/`web` 均 `healthy`，仅两个服务。
- `/health` 明确 `database=disabled`；API 日志无任何数据库连接；镜像内无 MySQL/Redis/PostgreSQL 驱动。
- 演示数据完整：5 个商品；商品 1 含 2 SKU、2 创意方案、4 生成素材。
- 13 个图片/视频素材全部 `200`、`Content-Type` 正确、字节非零；镜像内 13 个文件齐全。
- 登录接口 `200`；Web `/login`、`/`、`/products/1?tab=assets` 均 `200`；SSR 中 26 处素材地址指向 `http://127.0.0.1:8040`；Cookie 登录后 `/agent` `200`。
- 镜像内无 `.env`/密钥文件；`eoa-final` 已完全关闭，端口释放，工作区干净。
