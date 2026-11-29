# 前端验收报告（Docker 固定数据演示版）

- 验收工作区：`D:\workspace\Commerce-Operations-Assistant-demo`
- 分支 / 提交：`feature/docker-demo` · `012b792`
- 验收范围：`web/src/**` 前端页面与浏览器可见交互；只读使用 `demo/api`（未修改）
- 验收时间：2026-11-27
- 浏览器：Playwright 1.65.1 驱动本机 Microsoft Edge（Chromium，支持 H.264）
- 视口：主验收 1440×900；响应式抽查 390×844
- 账号：`owner@demo.local / demo123456`（表单预填，直接提交）

## 0. 结论

**通过。** 19 个页面/页签均返回 200，无控制台错误、无 Next.js 错误浮层、无页面级横向溢出；图片与视频均 200 且可播放；15 项端到端交互全部通过，包括此前未复测的 **审批通过（approve）成功链路**。

本轮修复 2 个演示版专属问题（审批倒计时误报“已过期”、390px 首页头部逐字换行），均在 `web/src` 内完成，未改动视觉风格。`npx tsc --noEmit` 与 `npm run build`（演示环境变量）均通过。

## 1. 运行环境与复现方式

```bash
# 独立演示 API（本次使用 8034，避免与其他实例冲突）
cd demo/api
python -m uvicorn app.main:app --host 127.0.0.1 --port 8034

# 前端
cd web
API_INTERNAL_BASE_URL=http://127.0.0.1:8034 \
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8034 \
npm run dev -- -p 3001
```

> `NEXT_PUBLIC_API_BASE_URL` 决定浏览器侧图片/视频/短链地址；本次为 8034，生产 Docker 由构建参数烘焙为 `http://127.0.0.1:8020`。

## 2. 页面矩阵（1440×900）

判定口径：HTTP 状态、关键内容是否渲染、控制台 error、Next 错误浮层、`documentElement` 横向溢出、媒体加载/播放。

| # | 页面 | HTTP | 关键内容 | 控制台错误 | 错误浮层 | 横向溢出 | 媒体 | 截图 |
|---|------|------|----------|-----------|----------|----------|------|------|
| 1 | `/` | 200 | 多平台店铺运营工作台、3 店铺 / 5 商品 | 0 | 无 | 无 | - | `1440-home.png` |
| 2 | `/login` | 200 | 登录工作台、演示账号提示、预填表单 | 0 | 无 | 无 | - | `1440-login.png` |
| 3 | `/imports` | 200 | 导入中心、4 个模板下载、3 组 CSV 导入 | 0 | 无 | 无 | - | `1440-imports.png` |
| 4 | `/settings` | 200 | 模型配置中心、文本/图片/视频三栏、用户管理 | 0 | 无 | 无 | - | `1440-settings.png` |
| 5 | `/stores/1` | 200 | 抖音演示店、库存汇总、库存流水、AI 建议 | 0 | 无 | 无 | - | `1440-store1.png` |
| 6 | `/stores/3` | 200 | 京东自营店（暂停）、空态与流程入口 | 0 | 无 | 无 | - | `1440-store3.png` |
| 7 | `/products/1?tab=overview` | 200 | 商品&竞品、SKU/库存、平台映射、竞品监控 | 0 | 无 | 无 | - | `1440-product-overview.png` |
| 8 | `?tab=agent` | 200 | 运营 Agent、运行轨迹、启动入口 | 0 | 无 | 无 | - | `1440-product-agent.png` |
| 9 | `?tab=diagnosis` | 200 | 诊断结果、定位/价格带/痛点/建议 | 0 | 无 | 无 | - | `1440-product-diagnosis.png` |
| 10 | `?tab=main-images` | 200 | 主图方案、状态操作 | 0 | 无 | 无 | 2 图，均 200 `image/png` | `1440-product-main-images.png` |
| 11 | `?tab=video` | 200 | 视频脚本、视频预览 | 0 | 无 | 无 | 2 视频，均 `readyState=4`、10.125s、1344×768、可播放 | `1440-product-video.png` |
| 12 | `?tab=assets` | 200 | 素材库、素材卡片 | 0 | 无 | 无 | 2 图 200；2 视频可播放 | `1440-product-assets.png` |
| 13 | `?tab=links` | 200 | 推广链接、短链、创建入口 | 0 | 无 | 无 | - | `1440-product-links.png` |
| 14 | `?tab=ads` | 200 | 投放工作台、实验看板、投放建议 | 0 | 无 | 无 | - | `1440-product-ads.png` |
| 15 | `?tab=jobs` | 200 | 生成任务列表 #1001/#1002 | 0 | 无 | 无 | - | `1440-product-jobs.png` |
| 16 | `?tab=review` | 200 | 复盘报告、周期指标 | 0 | 无 | 无 | - | `1440-product-review.png` |
| 17 | `/products/1/generation-jobs/1001` | 200 | 图片生成任务、结果图 | 0 | 无 | 无 | 1 图 200 `image/png` | `1440-job-image.png` |
| 18 | `/products/1/generation-jobs/1002` | 200 | 视频生成任务、播放器 | 0 | 无 | 无 | 1 视频 `readyState=4`，`play()` 后 `currentTime≈0.86s` | `1440-job-video.png` |
| 19 | `/agent` | 200 | 统一运营 Agent 中心、任务/审批/记忆/目录 | 0 | 无 | 无 | - | `1440-agent.png` |

补充说明：

- 开发模式下页面存在空的 `<nextjs-portal>`（Next Dev Indicator），不含任何错误文本，**不视为错误浮层**；验收按浮层文本中出现 `Application error / Unhandled Runtime Error / Build Error` 判定失败，本次 0 例。
- 视频页面的 `net::ERR_ABORTED` 来自 `<video>` 元数据加载后主动中止分片请求，属浏览器正常行为；`readyState=4`、`duration=10.125`、`play()` 可推进播放时间，判定为正常。

## 3. 页面内锚点（`/agent`）

| 锚点 | 目标存在 | 点击后滚动到目标 | URL hash（点击 0.7s 后） |
|------|----------|------------------|--------------------------|
| `#agent-entry` | 是 | 是（top=0） | `#agent-entry` |
| `#task-center` | 是 | 是（top=0） | `#task-center` |
| `#approval-inbox` | 是 | 是（top=0） | 间歇为空* |
| `#memory` | 是 | 是（top=0） | `#memory` |
| `#catalog` | 是 | 是（top=0，页面已到底） | `#catalog` |

\* 任务自动刷新每 2s 调用一次 `router.refresh()`，约 2s 后会把地址栏 hash 清空（滚动位置保留）。见“剩余问题”。

## 4. 390px 响应式抽查

| 页面 | HTTP | 横向溢出 | 观察 |
|------|------|----------|------|
| `/` | 200 | 无 | 修复前头部「张运营/退出/模型配置」逐字竖排；修复后正常换行 |
| `/login` | 200 | 无 | 表单、按钮可用 |
| `/imports` | 200 | 无 | 文件选择与按钮可用 |
| `/settings` | 200 | 无 | 三栏纵向堆叠，输入框可编辑 |
| `/stores/1` | 200 | 无 | 指标卡纵向堆叠 |
| `/products/1?tab=overview` | 200 | 无 | 页签容器 `overflow-x:auto`（730/350），可横向滑动 |
| `/products/1?tab=ads` | 200 | 无 | 卡片纵向排列 |
| `/agent` | 200 | 无 | 导航换行、指标卡单列 |

截图：`390-home.png`、`390-login.png`、`390-imports.png`、`390-settings.png`、`390-stores_1.png`、`390-products_1_tab_overview.png`、`390-products_1_tab_ads.png`、`390-agent.png`、`390-product-tabs-scrolled.png`。

## 5. 端到端交互回归（真实浏览器）

所有操作均在同一会话中连续执行，并在每步后确认 `eo_auth_token` 仍存在、未被踢回 `/login`。

| # | 操作 | 结果 | 成功反馈 / 后端状态 | 截图 |
|---|------|------|---------------------|------|
| 1 | 登录 | 通过 | 302/跳转 `/`，写入 httpOnly `eo_auth_token` | - |
| 2 | 退出 → 重新登录 | 通过 | 退出清除 Cookie 并回 `/login`；再登录恢复 | - |
| 3 | 新建商品 | 通过 | `/?create=created`，提示“商品已创建…”；商品数 5→6 | `action-create-product.png` |
| 4 | 新建店铺 | 通过 | `/?storeStatus=created`，提示“店铺已创建…”；店铺数 3→4 | `action-create-store.png` |
| 5 | 生成诊断 | 通过 | `?tab=diagnosis&diagnosis=ok`，提示“诊断已更新” | `action-generate-diagnosis.png` |
| 6 | 生成投放建议 | 通过 | `?tab=ads&ads=ok`，提示“投放建议已更新” | `action-generate-ad-recommendation.png` |
| 7 | 生成投放实验 | 通过 | `?tab=ads&experiment=generated`，提示“已生成投放实验计划” | `action-generate-ad-experiment.png` |
| 8 | **审批通过（关键回归）** | **通过** | `result=approved`，提示“操作已提交”；审批 202→`approved`，任务 102→`completed` | `action-approve-approval.png` |
| 9 | 撤销记忆 | 通过 | `result=memory-revoked`，提示“操作已提交”；该记忆从列表移除 | `action-revoke-memory.png` |
| 10 | 创建 Agent 任务 | 通过 | `result=created`，提示“操作已提交” | `action-create-agent-task.png` |
| 11 | 入库 5 件 | 通过 | `?inventory=updated`，提示“库存流水已登记”；SKU 1 现货 36→41 | `action-inventory-inbound.png` |
| 12 | 下载导入模板 | 通过 | 200、`text/csv; charset=utf-8`、`Content-Disposition: attachment; …csv`，非空 | - |
| 13 | 生成演示数据 | 通过 | `/?demo=created`，提示“演示数据已准备好” | `action-demo-data.png` |
| 14 | 模型配置保存 | 通过 | `?save=ok#model-settings-save-status`，提示“配置已保存” | `action-settings-save.png` |
| 15 | 模型连通性测试 | 通过 | `?test=text&status=ok`，提示“文本模型测试通过：演示模式…” | `action-settings-test.png` |

### 审批通过链路细节（此前未复测的回归点）

- 初始待审批 2 条（#202 `creative.publish`、#201 `artifact.persist`），均属于任务 #102。
- 点击 #202 的「通过」后，BFF 返回 `303 Location: /agent?workspace=1&result=approved#approval-inbox`。
- 页面展示绿色“操作已提交，任务状态会持续更新。”；地址栏与 Cookie 均保持 127.0.0.1 会话。
- 后端回查：`approval#202.status = approved`，`task#102.status = completed`，`run#302` 收尾。
- 全程 0 控制台错误；审批前页面 **不再** 显示“已过期”。

## 6. 本轮修复（仅 `web/src`）

### 6.1 待审批卡片误显示“已过期”（演示版专属）

- **现象**：`/agent` 两条待审批卡片全部显示红色“已过期 / 审批已超过有效期…”，但点击「通过」实际成功，文案与行为矛盾；容易让验收人误以为审批流程不可用。
- **原因**：演示后端使用固定快照时间轴（`DEMO_NOW = 2026-11-20T10:00Z`，审批有效期在 11-20/11-21），而 `ApprovalCountdown` 用浏览器真实时间（2026-11-27）计算剩余时间。
- **修复**：
  - `src/lib/api.ts`：新增 `getApiMode()`，读取后端 `/health` 的 `mode`。
  - `src/app/agent/page.tsx`：仅在 `mode === "demo"` 时，用任务/审批/记忆中最新的 `updated_at` 作为演示“当前时间”，传给倒计时；真实环境不改变行为。
  - `src/components/approval-countdown.tsx`：新增可选 `referenceNowMs`，挂载时计算一次时钟偏移，之后仍按真实秒数走动，视觉与交互不变。
- **结果**：修复后倒计时显示 `6h 19m` / `18h 19m`（演示时间轴），审批仍可正常通过。前后对比：`action-countdown-expired.png`、`action-countdown-fixed.png`。

### 6.2 390px 首页头部文字逐字竖排

- **现象**：小屏下“张运营”“退出”“模型配置”被挤成每行 1–2 个字，按钮高度不变但内容竖排。
- **原因**：头部操作区 `flex justify-end gap-2` 不允许换行，子项也未禁止文本换行。
- **修复**：`src/app/page.tsx` 顶部操作区改为 `flex flex-wrap justify-end gap-2`，并给用户徽标/退出/登录/模型配置/Agent 入口加 `whitespace-nowrap`。
- **结果**：390px 下头部改为两行，文字保持横排；1440px 布局不变。对比：修复前后 `390-home.png` 与 `390-home-fixed.png`。

## 7. 剩余问题与观察（非阻塞）

1. **锚点 hash 被自动刷新清空（低）**：`/agent` 每 2s `router.refresh()` 会在约 2s 后清掉地址栏 `#approval-inbox` 等 hash；滚动位置保留，锚点功能可用，仅影响地址栏可复制性。属既有行为，本次未改（修复需侵入刷新组件，收益低）。
2. **生成任务详情时间格式不统一（低）**：`/products/1/generation-jobs/<id>` 直接显示 `2026-11-14T09:52:00Z`，其他页面用本地化时间。仅观感问题，未改。
3. **视频分片请求 `ERR_ABORTED`（无影响）**：`<video>` 加载元数据后中止后续分片请求所致，播放、时长、分辨率均正常。
4. **演示数据为进程内状态**：写操作在 API 重启后恢复初始快照（设计如此）；本轮用重启 API 验证了初始态与变更态。
5. **并行工作区改动**：`git status` 中 `demo/api/**`、`demo/tests/verify_demo.py`、`demo/tests/docker_verify.md` 的未提交改动不是本次前端验收产生的，本次未触碰；本次只修改了 `web/src` 下 4 个文件并新增本报告与截图。

## 8. 构建与类型检查

```bash
cd web
npx tsc --noEmit                     # exit 0
API_INTERNAL_BASE_URL=http://127.0.0.1:8034 \
NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8034 \
npm run build                        # exit 0，全部路由编译通过
```

## 9. 截图索引（`demo/tests/screenshots/`）

- 页面矩阵：`1440-{home,login,imports,settings,store1,store3}.png`
- 商品页签：`1440-product-{overview,agent,diagnosis,main-images,video,assets,links,ads,jobs,review}.png`
- 生成任务：`1440-job-image.png`、`1440-job-video.png`
- Agent：`1440-agent.png`
- 390px：`390-{home,login,imports,settings,stores_1,products_1_tab_overview,products_1_tab_ads,agent,product-tabs-scrolled,home-fixed}.png`
- 交互成功态：`action-{create-product,create-store,generate-diagnosis,generate-ad-recommendation,generate-ad-experiment,approve-approval,revoke-memory,create-agent-task,inventory-inbound,demo-data,settings-save,settings-test}.png`
- 修复前后：`action-countdown-expired.png` → `action-countdown-fixed.png`
