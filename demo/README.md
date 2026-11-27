# demo/api · 固定数据演示后端

这是电商运营助手的演示后端模块。它与完整版 `api/` 共用同一套 HTTP 路径与响应结构，但**不连接 MySQL / Redis / PostgreSQL，也不启动 Celery**：所有数据都是进程内的固定 Python 列表，写操作只改当前进程，重启即恢复初始快照。

演示版的目标是让前端和产品演示在没有数据库、没有模型密钥的机器上直接跑起来。交付与启动方式见根目录 [README-DEMO.md](../README-DEMO.md)。

---

## 目录结构

```text
demo/
├── api/
│   ├── app/
│   │   ├── main.py          # FastAPI 入口，挂载 /api/v1 与 /uploads
│   │   ├── constants.py     # 固定 ID、DEMO_NOW、时间与媒体路径常量
│   │   ├── common.py        # next_id / find / 404 / 参数归一化
│   │   └── domains/
│   │       ├── catalog.py   # 店铺、商品、SKU、库存、平台映射、竞品
│   │       ├── creative.py  # 诊断、创意方案、生成任务、素材、投放、复盘
│   │       ├── agent.py     # 工作区、Agent 目录、任务、运行、审批、记忆、会话
│   │       └── misc.py      # 健康检查、登录、用户、模型设置、导入、模板、短链
│   ├── assets/uploads/      # 13 个固定图片 / 视频素材（6 图 + 7 视频）
│   ├── Dockerfile           # 只装 fastapi + uvicorn 的运行镜像
│   └── requirements.txt
└── tests/
    ├── verify_demo.py       # 88 路由 + 响应契约 + 写接口 + 素材存在性验收
    ├── expected_routes.txt  # 真实后端接口清单基线（88 条）
    ├── docker_verify.md     # Docker 打包验收记录
    ├── frontend_acceptance.md # 19 页面/页签 + 15 项交互验收记录
    ├── screenshots/         # 验收截图
    └── e2e/                 # 可重复浏览器 E2E：run_e2e.py + README.md + last_run.txt
```

---

## 本地启动

```bash
cd demo/api
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --port 8030
```

- 健康检查：<http://127.0.0.1:8030/health>
- Swagger：<http://127.0.0.1:8030/docs>
- 素材：<http://127.0.0.1:8030/uploads/generated/...>

`/health` 固定返回：

```json
{"status": "ok", "mode": "demo", "database": "disabled"}
```

进程退出后所有写入丢失，重新启动会重新导入模块级列表，恢复初始数据。

---

## 数据按域组织

| 文件 | 主要内容 | 关键列表 / 常量 |
|---|---|---|
| `app/constants.py` | 跨域共享的 ID、固定时间、媒体路径 | `DEMO_NOW`、`ts()`、`date_str()`、`STORE_*`、`PRODUCT_*`、`IMG_*`、`VID_*` |
| `app/domains/catalog.py` | 店铺与商品主数据 | `STORES`、`PRODUCTS`、`SKUS`、`INVENTORY_MOVEMENTS`、`PLATFORM_MAPPINGS`、`COMPETITORS`、`COMPETITOR_MONITORS` |
| `app/domains/creative.py` | 商品诊断、创意与投放 | `DIAGNOSES`、`CREATIVE_PLANS`、`GENERATION_JOBS`、`GENERATED_ASSETS`、`AD_RECOMMENDATIONS`、`AD_EXPERIMENTS`、`PERFORMANCE_RECORDS`、`REVIEW_REPORTS`、`PROMOTION_LINKS` |
| `app/domains/agent.py` | 智能体平台 | `WORKSPACES`、`MEMBERSHIPS`、`CATALOG`、`TASKS`、`RUNS`、`APPROVALS`、`MEMORIES`、`CONVERSATIONS` |
| `app/domains/misc.py` | 账号与工作区杂项 | `USERS`、`MODEL_SETTINGS`、CSV 模板、导入预览、演示数据初始化 |

约定：

- 所有相对时间用 `ts()` / `date_str()` 从 `DEMO_NOW` 推导，不写 `datetime.now()`，保证每次请求结果稳定；
- 金额统一用两位小数字符串（如 `"29.90"`），与前端类型和真实后端一致；
- 跨域引用的 ID 与素材路径放在 `constants.py`，业务模块只引用常量；
- 列表元素就是“数据库行”，读接口直接序列化，写接口原地修改；
- 新增记录用整数 ID，避免与现有固定数据冲突；`common.next_id()` 可用于写接口动态分配。

---

## 如何新增一条 fixture

以新增一条演示数据为例：

1. **确定归属域**：商品/店铺进 `catalog.py`，创意/投放/复盘进 `creative.py`，任务/审批/记忆进 `agent.py`，账号/设置/模板进 `misc.py`。
2. **补常量（可选）**：如果多个域都要引用同一个新 ID 或媒体路径，先在 `constants.py` 里加常量，不要在各模块重复写死。
3. **追加列表元素**：按已有元素补齐字段，时间用 `ts(days_ago=...)`，金额用两位小数字符串，关联 ID 必须指向已存在的记录。
4. **同步引用**：如果新记录需要出现在商品详情、看板或任务关联中，确认对应 `_product_detail()`、看板聚合或运行详情能读到它。
5. **不要新增路由**：fixture 只改数据，路由表必须保持 88 条。确需新增接口时，必须先有真实后端对应实现，并同步更新 `demo/tests/expected_routes.txt` 与真实后端，演示版不能自造端点。
6. **跑验收**：`cd demo/api && python ../tests/verify_demo.py`，确认 `routes` 仍为 88、响应字段齐全、素材存在。

一个最小记录骨架（字段名以对应列表已有元素为准）：

```python
{
    "id": 999,
    "product_id": 1,
    "created_at": ts(days_ago=1),
    "updated_at": ts(days_ago=1),
}
```

如果新增数据会改变文档里写死的数量（商品 5 个、任务 6 条、素材 13 个等），记得同步更新 [README-DEMO.md](../README-DEMO.md) 与本文的数量说明。

---

## 如何新增或替换素材

1. 把文件放到 `assets/uploads/generated/`（图片）或 `assets/uploads/generated-videos/`（视频）；
2. 在 `constants.py` 增加 `IMG_*` / `VID_*` 常量，路径必须是 `/uploads/...` 开头；
3. 在 `creative.py` 的 `IMAGES_BY_PRODUCT` / `VIDEOS_BY_PRODUCT` 或 `GENERATED_ASSETS` 中引用；
4. 确保文件名符合现有命名习惯：`main-image-plan-<计划ID>-<hash>.png`、`video-plan-<计划ID>-<hash>.mp4`；
5. 跑验收脚本，确认响应里的每个 `/uploads/...` 都能在磁盘找到。

素材来自完整版 `api/uploads/` 中已生成的文件，演示版只做复制与固定引用，不调用图片/视频模型，也不会生成新文件；上传/同步类接口只维护已有素材的引用关系。

命名与编码注意：`generated/*.png` 的字节实际是 JPEG（magic `ff d8 ff`），FastAPI 按扩展名返回 `image/png`。浏览器可正常显示；若客户端做严格 MIME 校验，应替换素材或改用 `.jpg` 扩展名并同步常量。

---

## 验收

```bash
cd demo/api
python ../tests/verify_demo.py
```

预期：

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

`agent_runs` 为全量固定运行数（301–305），共 5 条。

脚本行为：

- 用 `app.openapi()["paths"]` 与 `../tests/expected_routes.txt` 做集合比对；
- 遍历商品、店铺、工作区、Agent 任务/审批/记忆/运行等读取接口，校验关键字段；
- 调用登录、新建商品、审批决策、生成诊断/素材、导入预览等代表性写接口；
- 收集响应中所有 `/uploads/` 地址，逐一检查 `assets/uploads/` 下文件是否存在。

`TestClient` 依赖 `httpx`；演示运行镜像不需要它，验收环境若缺失请先：

```bash
python -m pip install "httpx<1"
```

## 浏览器 E2E

需要验证真实浏览器链路（浏览器 → Next BFF → demo API）时，在仓库根目录执行：

```bash
python demo/tests/e2e/run_e2e.py
```

- 自动启动隔离项目 `eoa-e2e`（Web `3020` / API `8050`），跑完拆除并检查端口释放；
- 期望 `RESULT: 14 passed, 0 failed, 0 skipped`（13 个业务场景 + teardown）；
- 结果写入 [tests/e2e/last_run.txt](tests/e2e/last_run.txt)，参数与场景说明见 [tests/e2e/README.md](tests/e2e/README.md)；
- `--no-docker` 只测已启动的栈，且不会重置进程内状态，重复跑前重启演示 API。

## 验收证据

- [tests/verify_demo.py](tests/verify_demo.py)：88 路由与响应契约
- [tests/docker_verify.md](tests/docker_verify.md)：Compose、镜像、素材与零数据库证据
- [tests/frontend_acceptance.md](tests/frontend_acceptance.md)：19 页面/页签、15 项交互
- [tests/screenshots/](tests/screenshots/)：验收截图
- [tests/e2e/](tests/e2e/)：可重复 E2E 与最近一次运行记录

---

## 边界

- 不连接数据库，没有迁移、事务、并发控制；
- 多进程 / 多副本部署会各自持有一份状态，不适合当作共享后端；
- 审批与生成即时完成，没有 Celery 队列、重试、超时与断点恢复；
- 不调用真实模型、不抓取真实竞品链接、不校验真实密码；
- 时间轴固定在 `DEMO_NOW = 2026-11-20T10:00:00Z`，前端在演示模式下按该快照时间计算审批有效期；
- `.png` 素材实际为 JPEG 字节、按扩展名返回 `image/png`，仅对严格 MIME 客户端有影响；
- 固定数据用于演示与联调，不要承接真实经营数据。

更完整的端口、Compose、Docker 与常见问题说明见 [README-DEMO.md](../README-DEMO.md)。
