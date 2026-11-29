# 电商运营助手 · 云服务器部署指南（单端口演示版）

把 `feature/docker-demo` 分支拉到云服务器，用 Docker Compose 启动两个容器，浏览器只访问 Web 的 80 端口，即可完成整套演示。

文档版本：v1.0 ｜ 更新日期：2026-11-28 ｜ 适用分支：`feature/docker-demo`

> 本文假定该分支已推送到远程仓库。所有固定演示数据随镜像分发，不连接真实店铺，不调用真实模型，不需要数据库，也不需要模型密钥。

## 1. 最短路径

```bash
# 1) 拉取代码
git clone -b feature/docker-demo https://github.com/ciwuzhi1/ecommerce-operation-assistant.git eoa-demo && cd eoa-demo

# 2) 构建并启动（首次约 3–8 分钟）
docker compose -f docker-compose.cloud.yml up -d --build
```

3）浏览器打开 `http://<服务器公网IP>/copilot`，使用预填账号登录。

## 2. 服务器要求

- 64 位 Linux，Docker Engine 24+，Docker Compose v2（`docker compose version` 可正常输出）。
- 内存建议不低于 2GB，4GB 更稳妥；磁盘预留至少 5GB，用于镜像、构建缓存和日志。
- 安全组或防火墙放行 80 端口；如果改用其他端口，则放行 `WEB_PORT` 对应的端口。
- 服务器能访问 Docker Hub 或国内镜像源，首次构建需要下载基础镜像与依赖。

如果服务器尚未安装 Docker，请先用系统包管理器安装 Docker Engine 与 Compose 插件。安装后确认当前用户可以执行 `docker` 命令，或统一使用 `sudo`。服务器上不需要额外安装 Node.js、Python 或数据库，前后端依赖都在镜像构建阶段完成。

## 3. 拉取代码

全新服务器：

```bash
git clone -b feature/docker-demo https://github.com/ciwuzhi1/ecommerce-operation-assistant.git eoa-demo
cd eoa-demo
```

已有仓库：

```bash
cd eoa-demo
git fetch origin
git checkout feature/docker-demo
git pull origin feature/docker-demo
```

如果远端还没有这个分支，先在本机执行 `git push -u origin feature/docker-demo`。本文以“远端已存在该分支”为前提。

## 4. 启动

在仓库根目录执行：

```bash
docker compose -f docker-compose.cloud.yml up -d --build
```

默认只发布 Web 的 80 端口。如果 80 已被占用：

```bash
WEB_PORT=8080 docker compose -f docker-compose.cloud.yml up -d --build
```

此时访问 `http://<服务器公网IP>:8080/copilot`。Compose 只启动 `api` 和 `web` 两个容器，`api` 不发布宿主端口。首次构建通常需要 3–8 分钟，取决于网络和服务器性能。命令可以重复执行，已是最新状态时会快速完成，不会重复下载全部依赖。

查看状态，等待两个服务都显示 `healthy`：

```bash
docker compose -f docker-compose.cloud.yml ps
```

`web` 会等待 `api` 通过健康检查后再启动，因此刚执行完 `up` 时状态可能短暂显示 `starting`，等待 30–60 秒再复查即可。

## 5. 访问与登录

- 直接入口：`http://<服务器公网IP>/copilot`（改端口时带上 `:8080`）。
- 页面入口：打开 `http://<服务器公网IP>/`，点击「AI 指挥中心」进入。
- 演示账号：`owner@demo.local` / `demo123456`，登录页已预填；任意非空邮箱和密码也可以登录。
- 登录后可点击左侧演示指令卡片，或使用顶部「一键演示」。页面提供 6 张演示指令卡片，覆盖商品诊断与优化、创意与素材生产、库存风险巡检、投放实验闭环、竞品持续监控、全店运营巡检六类场景。
- 所有结果来自固定数据，审批、写入等操作仅在当前容器进程内生效；重启容器后恢复初始状态。

## 6. 验证清单

```bash
curl -fsS http://<服务器公网IP>/health
curl -s -o /dev/null -w '%{http_code}\n' http://<服务器公网IP>/login

curl -s -c /tmp/eoa.cookies -o /dev/null -X POST http://<服务器公网IP>/login/submit \
  -d 'email=owner@demo.local&password=demo123456'
curl -s -b /tmp/eoa.cookies -o /dev/null -w '%{http_code}\n' http://<服务器公网IP>/copilot

docker compose -f docker-compose.cloud.yml ps
```

预期结果：

1. `/health` 返回包含 `"status":"ok"` 与 `"mode":"demo"` 的 JSON，实际内容为 `{"status":"ok","mode":"demo","database":"disabled"}`。
2. `/login` 返回 200。
3. 登录提交返回 307 跳转属于正常；携带 Cookie 访问 `/copilot` 返回 200。
4. `docker compose ps` 中 `api`、`web` 均为 `healthy`。
5. 进入「创意与素材生产」后，主图与短视频可以正常显示、播放。

## 7. 运维命令

```bash
# 状态
docker compose -f docker-compose.cloud.yml ps

# 持续查看日志
docker compose -f docker-compose.cloud.yml logs -f --tail=100 web api

# 重启全部服务
docker compose -f docker-compose.cloud.yml restart

# 停止并删除容器（镜像保留）
docker compose -f docker-compose.cloud.yml down

# 更新代码后重新构建
git pull origin feature/docker-demo
docker compose -f docker-compose.cloud.yml up -d --build

# 只重建 Web 或只重建 API
docker compose -f docker-compose.cloud.yml up -d --build web
docker compose -f docker-compose.cloud.yml up -d --build api

# 只看单个服务日志
docker compose -f docker-compose.cloud.yml logs -f api
```

`down` 只删除容器和网络，不删除镜像与构建缓存，再次 `up -d` 可以直接复用。日志驱动已限制单个文件 10MB、最多保留 3 个，避免长期演示占满磁盘。

## 8. 架构说明

浏览器只面对一个网站：Next.js Web 是前门，FastAPI API 是后场。所有页面、接口、图片、视频和健康检查都从同一个地址进入，浏览器不会直接访问后端端口。

```text
浏览器
  │  http://<服务器公网IP>/（仅 80 或 WEB_PORT）
  ▼
Next.js Web 容器（宿主 80 → 容器 3000）
  ├─ /、/login、/copilot     页面
  ├─ /api/v1/*   ─┐
  ├─ /uploads/*  ─┼─→  api:8000（compose 内网）
  └─ /health     ─┘
                         │
                         ▼
              FastAPI api 容器（仅内网 :8000）
              固定数据 + 13 个图片/视频素材
```

- `/api/v1`、`/uploads`、`/health` 由 Next.js 同源反向代理到 `api:8000`，因此不需要开放 8021。
- Web 与 API 分容器部署，前后端解耦；页面改动重建 `web`，接口或数据改动重建 `api`。
- 图片和视频共用同一代理，视频支持 Range 请求，可正常拖动进度。
- 这样部署后，公网只开一个端口，暴露面更小；浏览器不需要知道后端地址，也不会遇到跨域问题。两个容器都以内置的非 root 用户运行。

## 9. 常见问题

### 9.1 80 端口被占用

用 `sudo ss -lntp | grep ':80 '` 查看占用进程，或直接换端口：

```bash
WEB_PORT=8080 docker compose -f docker-compose.cloud.yml up -d --build
```

同时确认安全组已放行新端口，访问地址也要带 `:8080`。

### 9.2 镜像拉取慢

编排文件支持覆盖基础镜像和依赖源，四个变量均可组合使用：

```bash
PYTHON_IMAGE=docker.m.daocloud.io/library/python:3.12-slim \
NODE_IMAGE=docker.m.daocloud.io/library/node:22-slim \
PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
NPM_REGISTRY=https://registry.npmmirror.com \
docker compose -f docker-compose.cloud.yml up -d --build
```

### 9.3 构建时内存不足

如果构建进程被系统终止（常见退出码 137），先临时增加 2GB Swap，再重新构建：

```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
```

长期方案是升级到 4GB 内存。构建完成后可用 `sudo swapoff /swapfile` 关闭临时 Swap。

### 9.4 502 或页面打不开

先等待 30–60 秒，让 `api` 通过健康检查；再确认容器状态和日志：

```bash
docker compose -f docker-compose.cloud.yml ps
docker compose -f docker-compose.cloud.yml logs --tail=200 web api
```

`api` 未就绪时，Web 的代理会返回 502。确认安全组已放行访问端口，并使用 `http://` 而非 `https://` 访问。如果容器根本未能启动，应回到构建日志查找第一条错误；常见原因是镜像下载超时、依赖源不可达或内存不足。

### 9.5 登录后页面空白

确认 Web 容器内的后端地址正确：

```bash
docker compose -f docker-compose.cloud.yml exec web printenv API_INTERNAL_BASE_URL
```

期望输出 `http://api:8000`。再检查 `api` 是否 `healthy`，并查看 `web` 日志。必要时执行 `docker compose -f docker-compose.cloud.yml restart`。

### 9.6 图片或视频不显示

打开浏览器开发者工具的 Network 面板，筛选 `uploads`，确认请求返回 200。若为 404 或 502：

- 确认访问的是 Web 地址，由 `/uploads` 代理转发，不需要也不能直接访问 `api:8000`。
- 确认 `api` 容器健康，且镜像中包含素材目录。
- 查看 `web` 与 `api` 日志中的代理错误。

视频首次播放会按需请求分片，Network 中出现少量 206 响应或已中止的 `.mp4` 请求属于正常现象，只要画面能播放即可。

### 9.7 浏览器缓存或端口未放行

先强制刷新（Ctrl+F5）或使用无痕窗口；再确认安全组入方向已放行 80 或 `WEB_PORT`，且访问地址的端口与实际映射一致。

## 10. 数据与安全

- 使用固定演示数据，13 个素材（6 张图片、7 段视频）随 `api` 镜像分发，不依赖外部存储。
- 不连接数据库；容器重启后数据恢复初始状态，页面上的写操作只修改进程内状态。
- 不接入真实店铺，不调用真实模型，不包含任何密钥或长期凭证。
- 仅 Web 端口对外，API 只在 Compose 内网可达。
- 本项目用于演示与验收，不要作为生产系统使用，也不要录入真实客户或交易数据。

## 11. 验收脚本（可选）

服务器具备 Python 3.10+ 与 Playwright 浏览器依赖时，可运行完整浏览器验收：

```bash
cd eoa-demo
python3 -m venv .venv
. .venv/bin/activate
pip install -i https://pypi.tuna.tsinghua.edu.cn/simple playwright
python -m playwright install chromium

COPILOT_WEB_URL=http://<服务器公网IP> \
COPILOT_API_URL=http://<服务器公网IP> \
  python demo/tests/copilot_acceptance.py
```

若提示缺少系统库，可在 Debian/Ubuntu 上以 root 或 sudo 执行 `python -m playwright install --with-deps chromium`。脚本退出码为 0 表示全部检查通过，并会在终端输出 JSON 报告。完整验收会检查登录、页面标题、指令卡片、步骤时间线、图片、视频、审批按钮和完成态；控制台错误也会计入结果。

只验证 30 条单句路由时，不需要 Playwright：

```bash
python3 demo/tests/copilot_routing_matrix.py --url http://<服务器公网IP>
```

因为 `/api/v1` 已由 Web 同源代理，两个脚本的地址都填 Web 入口即可。路由脚本会先检查 `/health`，再逐条请求 `/api/v1/demo/copilot/run`，退出码 0 表示 30 条全部命中。服务器没有 Python 或浏览器依赖时，完成第 6 节的 `curl` 检查即可。

## 12. 文件清单

| 路径 | 是否必需 | 说明 |
| --- | --- | --- |
| `docker-compose.cloud.yml` | 必需 | 云服务器单端口编排 |
| `demo/api/` | 必需 | API 镜像上下文：代码、依赖、固定数据与素材 |
| `web/` | 必需 | Web 镜像上下文：Next.js 源码与构建配置 |
| `demo/tests/` | 可选 | 浏览器验收与路由矩阵 |
| `demo/` 下的 PPT、PDF、报告 | 可选 | 汇报材料，不参与运行 |
| `api/`、`infra/` | 不需要 | 真实后端与基础设施，演示不依赖 |
| `node_modules/`、`.next/` | 不需要 | 由镜像构建阶段生成 |

直接 `git clone` 整个仓库最省事；只上传运行必需目录也能启动，但要保持目录相对位置不变，否则 Compose 的构建上下文会找不到。分支推送完成后，按第 1 节的三步即可完成部署。
