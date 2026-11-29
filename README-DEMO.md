# 电商运营助手 · Docker 演示版

一个可以直接演示的电商运营工作台 + **AI 运营指挥中心**：不连接 MySQL / Redis / PostgreSQL，不需要模型密钥。88 个后端接口全部返回固定演示数据，6 张图片与 7 段视频随镜像分发；支持本机 Docker、云服务器单端口两种跑法。

- **分支**：`feature/docker-demo`（独立 worktree，不影响 `main`）
- **账号**：`owner@demo.local / demo123456`（任意非空密码均可登录）
- **入口**：工作台 `/`，AI 指挥中心 `/copilot`
- **编排**：`docker-compose.demo.yml`（api + web）/ `docker-compose.cloud.yml`（仅 Web 对外）

## 运行截图

### AI 运营指挥中心

<table>
  <tr>
    <td width="50%" align="center"><img src="demo/tests/screenshots/readme/copilot-title.jpg" alt="AI 运营指挥中心" width="100%" /><br /><sub>AI 运营指挥中心</sub></td>
    <td width="50%" align="center"><img src="demo/tests/screenshots/readme/copilot-orchestration.jpg" alt="多 Agent 步骤编排" width="100%" /><br /><sub>多 Agent 步骤编排</sub></td>
  </tr>
  <tr>
    <td width="50%" align="center"><img src="demo/tests/screenshots/readme/copilot-one-click.jpg" alt="一键演示" width="100%" /><br /><sub>一键演示</sub></td>
    <td width="50%" align="center"><img src="demo/tests/screenshots/readme/copilot-approval.jpg" alt="审批后写入完成" width="100%" /><br /><sub>审批后写入完成</sub></td>
  </tr>
</table>

### 运营工作台

<table>
  <tr>
    <td width="50%" align="center"><img src="demo/tests/screenshots/readme/workbench-home.jpg" alt="运营工作台首页" width="100%" /><br /><sub>运营工作台首页</sub></td>
    <td width="50%" align="center"><img src="demo/tests/screenshots/readme/workbench-creative.jpg" alt="创意方案与素材库" width="100%" /><br /><sub>创意方案与素材库</sub></td>
  </tr>
  <tr>
    <td width="50%" align="center"><img src="demo/tests/screenshots/readme/workbench-ads.jpg" alt="投放实验看板" width="100%" /><br /><sub>投放实验看板</sub></td>
    <td width="50%" align="center"><img src="demo/tests/screenshots/readme/workbench-agent.jpg" alt="统一 Agent 中心" width="100%" /><br /><sub>统一 Agent 中心</sub></td>
  </tr>
</table>

> 截图为统一 16:10 缩略图；完整页面（登录、诊断、生成任务、设置、店铺、移动端）见 [`demo/tests/screenshots/`](demo/tests/screenshots/)。

## 快速开始

### 现场一键启动（Windows）

```bat
start-demo.cmd
```

工作台 <http://127.0.0.1:3010>，指挥中心 <http://127.0.0.1:3010/copilot>，API 健康检查 <http://127.0.0.1:8021/health>。端口取自 `.env.demo`；新环境默认 `3000 / 8020`。停止：

```bat
stop-demo.cmd
```

### Docker 通用启动

```bash
cp .env.demo.example .env.demo          # Windows: copy .env.demo.example .env.demo
docker compose --env-file .env.demo -f docker-compose.demo.yml up -d --build
```

打开 <http://127.0.0.1:3000>，登录后从首页右上角进入「AI 指挥中心」。

### 云服务器单端口部署

```bash
docker compose -f docker-compose.cloud.yml up -d --build
```

只暴露 Web 的 **80** 端口，访问 `http://<公网 IP>/copilot`；API 不发布宿主端口，`/api/v1`、`/uploads`、`/health` 由 Next.js 反向代理。详见 [DEPLOY-CLOUD.md](DEPLOY-CLOUD.md)。

### 不部署，本地联调

```bash
# 终端 1：演示后端（无数据库）
cd demo/api && python -m uvicorn app.main:app --host 127.0.0.1 --port 8030

# 终端 2：前端
cd web
API_INTERNAL_BASE_URL=http://127.0.0.1:8030 \
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8030 \
npm run dev -- -p 3001
```

## AI 运营指挥中心

`/copilot` 把多智能体能力收敛成一条可讲解的演示主线：6 条预置指令、7 条工作流路由、步骤编排、图片/视频产物与人工审批。

| 指令 | 演示重点 |
|---|---|
| 商品诊断 | 定位、价格带、人群与痛点 |
| 创意素材 | 主图 / 视频方案与已生成素材 |
| 库存巡检 | 库存风险与补货建议 |
| 投放实验 | 投放建议、实验分组与看板 |
| 竞品监控 | 竞品价格与卖点变化 |
| 全店巡检 | 多店铺经营异常汇总 |

点击「一键演示」会自动跑完：意图识别 → 多 Agent 编排 → 图片/视频产物 → 人工审批 → 写入完成。所有结果来自固定数据，不调用真实模型。

## 覆盖范围

| 维度 | 固定数据 |
|---|---|
| 接口 | 88 个，与真实后端 OpenAPI 逐条对齐 |
| 页面 | 19 个页面/页签 + AI 指挥中心 |
| 店铺 / 商品 | 3 个店铺、5 个商品 |
| 素材 | 8 个创意方案、13 个文件（6 图 + 7 视频） |
| 投放 / 复盘 | 4 个实验、经营数据、复盘报告 |
| Agent | 9 个角色、7 条工作流、6 个任务、4 个审批、5 次运行 |

**建议演示路线**：首页 → AI 指挥中心 → 一键演示 → 商品诊断 → 素材/视频 → 投放看板 → 审批 → 工作台 Agent 中心。

## 验证

```bash
# 88 接口 + 13 个素材引用
cd demo/api && python ../tests/verify_demo.py

# 浏览器端到端（自动起临时 Docker 栈）
python demo/tests/e2e/run_e2e.py

# AI 指挥中心：浏览器验收 + 意图路由矩阵（需 3010/8021 演示栈）
python demo/tests/copilot_acceptance.py
python demo/tests/copilot_routing_matrix.py --url http://127.0.0.1:8021
```

证据与报告：

- [AI 指挥中心验收](demo/tests/copilot_acceptance.md) · [意图路由矩阵](demo/tests/copilot_routing_matrix.md)
- [最终验收报告](demo/tests/final_acceptance.md) · [前端 19 页验收](demo/tests/frontend_acceptance.md)
- [Docker 构建验证](demo/tests/docker_verify.md) · [零数据库运行时审计](demo/tests/runtime_audit.md) · [素材审计](demo/tests/media_audit.md)

## 目录

```text
demo/
├── api/
│   ├── app/domains/        # catalog / creative / agent / copilot / misc
│   ├── assets/uploads/     # 复用的 6 图 + 7 视频
│   └── Dockerfile
├── tests/                  # verify / e2e / copilot / 审计 / 截图
├── DEMO-SCRIPT.md          # 两分钟讲解稿
└── AI运营指挥中心-*.pptx/pdf
docker-compose.demo.yml     # 本机演示（api + web）
docker-compose.cloud.yml    # 云服务器单端口（仅 web 对外）
start-demo.cmd / stop-demo.cmd
```

## 已知限制

| 限制 | 说明 |
|---|---|
| 无持久化 | 数据在进程内存中，重启恢复固定数据 |
| 无真实模型 | 诊断、创意、投放、复盘、Copilot 均为固定结果，不发起外网请求 |
| 登录不校验密码 | 任意非空邮箱与密码均可登录，Token 固定 |
| 素材仅占位 | 13 个文件为历史生成结果直接复用，个别商品内容与名称不完全对应 |
| 无异步任务 | 生成、审批、同步即时完成，没有真实队列与进度 |
| 演示时钟 | 固定为 2026-11-20，前端按演示模式推导参考时间 |

## 汇报材料

- [管理层汇报 PPT](demo/AI运营指挥中心-管理层汇报.pptx) / [PDF](demo/AI运营指挥中心-管理层汇报.pdf)
- [多智能体协作业务方案](demo/AI运营指挥中心-多智能体协作业务方案.pdf)
- [两分钟演示讲解稿](demo/DEMO-SCRIPT.md)

## 与主分支的关系

演示版在独立 worktree 中开发，`main` 不受影响：

```bash
git worktree list
# ...\Commerce-Operations-Assistant       d192d27 [main]
# ...\Commerce-Operations-Assistant-demo  <HEAD>  [feature/docker-demo]
```

模块说明见 [demo/README.md](demo/README.md)；完整版项目说明见 `main` 分支的 README。
