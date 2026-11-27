# Docker 演示打包验收记录

- 验收对象：`docker-compose.demo.yml`、`.env.demo.example`、`demo/api/Dockerfile`、`demo/api/requirements.txt`、`demo/api/.dockerignore`、`web/Dockerfile`
- 环境：Windows 10.0.26200 x64 / Git Bash / Docker 29.2.1 / Docker Compose v5.0.2
- 工作区：`D:\workspace\Commerce-Operations-Assistant-demo`（分支 `feature/docker-demo`）
- 验收日期：2026-11-27
- 结论：**PASS**（全部验收项通过，无需修改任何文件）

> 说明：本次验收只读运行，未修改 `docker-compose.demo.yml`、`.env.demo.example`、`demo/api/Dockerfile`、`demo/api/requirements.txt`、`demo/api/.dockerignore` 以及任何应用代码/`web/**`。仓库中其他未提交改动由并行工作产生，不属于本次验收。

## 1. Compose 配置校验

```bash
cd /d/workspace/Commerce-Operations-Assistant-demo
docker compose --env-file .env.demo.example -f docker-compose.demo.yml config
```

- 结果：退出码 0，无 warning/error；解析出 `api`、`web` 两个服务，端口 `8020`/`3000`，`NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8020`，`web.depends_on.api.condition=service_healthy`。
- 修正：无需修改配置。
- 备注：`--env-file` 可直接读取 `.env.demo.example`；实际演示时按 README 复制为 `.env.demo`（已被 `.gitignore` 忽略）。本次验证用的临时 `.env.demo` 已在收尾时删除。

## 2. API 镜像构建与单容器验证

构建：

```bash
time docker build -t eoa-demo-api:test demo/api
```

- 结果：成功，耗时 **3m09s**（受镜像/依赖下载影响），镜像大小 **268 MB**。
- 构建期安装：`fastapi 0.165.0`、`starlette 1.10.0`、`uvicorn 0.54.0`、`pydantic 2.14.4`（requirements 为范围约束，非精确锁定）。
- 镜像内确认无数据库/队列依赖：

```bash
docker exec eoa-demo-api-test sh -c 'python -c "import importlib.util as u; print({m: bool(u.find_spec(m)) for m in [\"sqlalchemy\",\"pymysql\",\"psycopg\",\"redis\",\"celery\"]})"'
# {'sqlalchemy': False, 'pymysql': False, 'psycopg': False, 'redis': False, 'celery': False}
```

运行（宿主机 8031）：

```bash
docker run -d --name eoa-demo-api-test -p 8031:8000 eoa-demo-api:test
```

HTTP 证据：

| 请求 | 结果 |
| --- | --- |
| `GET /health` | `200` `{"status":"ok","mode":"demo","database":"disabled"}` |
| `GET /api/v1/products` | `200`，数组长度 **5**，id `[1,2,3,4,5]` |
| `GET /api/v1/products/1` | `200`，含 `skus`(2)、`creative_plans`(2)、`generated_assets`(4) |
| `GET /uploads/generated/main-image-plan-7-2e43f113e78b4d4c9be0195f071d5966.png` | `200`，`Content-Type: image/png`，255519 bytes |
| `POST /api/v1/auth/login`（`{"email":"owner@demo.local","password":"demo123456"}`） | `200`，返回 `access_token=demo-fixed-token` 与 owner 用户 |

日志与数据库检查：

```bash
docker logs eoa-demo-api-test 2>&1 | grep -Eic "mysql|redis|postgres|sqlalchemy|psycopg|pymysql|connection refused"
# 0
```

日志仅有 uvicorn 启动与上述 200 访问记录，无任何数据库连接/重试。

## 3. Web 镜像构建与单容器验证

构建（浏览器端后端地址在构建期烘焙）：

```bash
time docker build --build-arg NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8031 -t eoa-demo-web:test web
```

- 结果：成功，耗时 **16m54s**（npm ci + Next.js 生产构建），四阶段构建（deps/builder/prod-deps/runner），Next.js **16.3.1**。

运行（宿主机 3002，BFF 指向 API 容器）：

```bash
API_IP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' eoa-demo-api-test)
docker run -d --name eoa-demo-web-test -p 3002:3000 \
  -e API_INTERNAL_BASE_URL=http://$API_IP:8000 \
  -e NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8031 \
  eoa-demo-web:test
```

HTTP 证据：

| 请求 | 结果 |
| --- | --- |
| `GET /login` | `200`，`text/html; charset=utf-8`，11537 bytes |
| `GET /` | `200`，63288 bytes |
| `GET /products/1?tab=assets` | `200`，72498 bytes |
| 同上 HTML 中的素材地址 | **26** 处 `http://127.0.0.1:8031/uploads/...`（`src`/`href` 指向 8031） |

样例（服务端渲染出的素材 HTML）：

```html
src="http://127.0.0.1:8031/uploads/generated/main-image-plan-102-271d81fe8d58431086985fa199270b45.png"
```

说明：素材 URL 只在 `?tab=assets` 标签页渲染；`/` 与 `/login` 本身不含素材地址，属预期。

## 4. 全栈 Compose 联调（推荐路径）

临时 `.env.demo`：

```bash
cat > .env.demo <<'EOF'
DEMO_API_PORT=8032
DEMO_WEB_PORT=3003
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8032
PYTHON_IMAGE=python:3.12-slim
NODE_IMAGE=node:22-slim
PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
NPM_REGISTRY=https://registry.npmmirror.com
EOF

time docker compose --env-file .env.demo -f docker-compose.demo.yml up -d --build
```

- 结果：成功，耗时 **2m36s**（复用构建缓存）。
- `docker compose ps`：`api` 在 `8032->8000`、`web` 在 `3003->3000`，两者均 `healthy`（API 健康检查通过后 web 才启动）。

HTTP 证据：

| 请求 | 结果 |
| --- | --- |
| `GET http://127.0.0.1:3003/login` | `200`，`text/html` |
| `GET http://127.0.0.1:3003/` | `200`，`text/html` |
| `GET http://127.0.0.1:8032/health` | `200`，`{"status":"ok","mode":"demo","database":"disabled"}` |
| `GET http://127.0.0.1:8032/api/v1/products` | `200`，count **5** |
| `GET http://127.0.0.1:8032/uploads/generated/main-image-plan-7-...png` | `200`，`image/png`，255519 bytes |
| `POST http://127.0.0.1:8032/api/v1/auth/login` | `200` |
| `GET http://127.0.0.1:3003/products/1?tab=assets` | `200`，HTML 中 **26** 处 `http://127.0.0.1:8032/uploads/...` |

容器间调用（API 日志）：

```text
172.24.0.3:49432 - "GET /api/v1/stores HTTP/1.1" 200 OK
127.0.0.1:47398 - "GET /health HTTP/1.1" 200 OK
172.24.0.1:33818 - "GET /health HTTP/1.1" 200 OK
```

API 日志中数据库相关关键字计数为 **0**；web 日志仅有 Next.js 启动信息，无报错。

关闭：

```bash
docker compose --env-file .env.demo -f docker-compose.demo.yml down
```

## 5. 清理

```bash
docker compose --env-file .env.demo -f docker-compose.demo.yml down
docker rm -f eoa-demo-api-test eoa-demo-web-test
docker rmi eoa-demo-api:test eoa-demo-web:test \
  ecommerce-operation-assistant-demo-api:latest \
  ecommerce-operation-assistant-demo-web:latest
rm -f .env.demo
```

- 清理后 8031/8032/3002/3003 均已关闭，无相关容器运行。
- 遗留 `ecommerce-operation-assistant-demo-api:test` 镜像（image id `73984e43351d`）非本次构建产物（本次 API 测试镜像 id 为 `518d63bdba7e`），推测为并行任务创建，未删除。
- 构建缓存未清理（不影响运行）。

## 6. 失败与修正

本次验收未出现构建/启动/接口失败，未做任何文件修改。

观察到的非阻塞项：

1. **构建耗时**：web 镜像首次构建约 17 分钟（npm ci + `next build`），高于 API 的 10 分钟预算。首次演示部署需预留时间；后续利用构建缓存可降至约 2–3 分钟。
2. **素材扩展名与实际编码不一致**：`assets/uploads/generated/*.png` 的字节实际为 JPEG（`file` 识别为 JPEG/JFIF，1024x1024），由 StaticFiles 按扩展名返回 `image/png`。浏览器可正常显示，本次验收按“200 + image/png”判定通过；若后续有严格按 MIME 校验的客户端，需替换素材或改用 JPEG 扩展名。
3. **依赖未精确锁定**：`requirements.txt` 使用范围约束，本次解析到 `fastapi 0.165.0` / `starlette 1.10.0` / `uvicorn 0.54.0`。当前构建可用，但不同时间重建可能拉到不同版本；如需可复现构建，建议锁定精确版本（本次未改动，避免超出验收范围）。
4. **并行改动**：验收期间工作区存在其他并行任务产生的未提交改动（`demo/api/app/domains/*`、`web/src/**`），本次镜像包含构建时刻的工作区内容；结论仅对本次构建快照有效。

## 7. 最终结论

**PASS**：API 与 Web 镜像均可独立构建并运行；API 无数据库依赖且 `/health` 明确 `database=disabled`；演示数据（5 个商品、SKU/创意方案/生成素材）完整；PNG 素材以 `200 image/png` 提供；登录接口 `200`；Web 的 `/login`、`/` 均 `200`，素材 URL 正确指向配置的公开 API 端口；全栈 compose（8032/3003）健康检查通过、联调正常；测试容器与镜像已清理，无遗留进程。
