# AI 运营指挥中心 `/copilot` 浏览器验收

- 验收脚本：`demo/tests/copilot_acceptance.py`
- 目标页面：`/copilot`（AI 运营指挥中心）
- 截图目录：`demo/tests/screenshots/copilot/`
- 默认地址：Web `http://127.0.0.1:3010`，API `http://127.0.0.1:8021`
- 默认账号：`owner@demo.local / demo123456`（登录页预填，脚本会显式填入后提交）
- 最近校验：2026-11-28

## 1. 安装 Playwright

脚本使用 Playwright 同步 API 驱动 Chromium（Windows 默认优先使用本机 Microsoft Edge，便于播放 H.264 视频）。

```bash
# 国内镜像安装 Python 包
pip install -i https://pypi.tuna.tsinghua.edu.cn/simple playwright

# 安装 Playwright 自带的 Chromium（已安装 Edge 时可跳过，脚本会自动回退）
PLAYWRIGHT_DOWNLOAD_HOST=https://npmmirror.com/mirrors/playwright \
  python -m playwright install chromium
```

验证：

```bash
python -m playwright --version
```

## 2. 运行方式

先确保 Docker 演示栈已启动，且 Web `/login`、API `/health` 均可访问：

```bash
curl -I http://127.0.0.1:3010/login
curl http://127.0.0.1:8021/health
```

执行验收：

```bash
# 默认地址、无头模式
python demo/tests/copilot_acceptance.py

# 有头模式，便于现场观察
python demo/tests/copilot_acceptance.py --headed

# 自定义地址与超时
COPILOT_WEB_URL=http://127.0.0.1:3010 \
COPILOT_API_URL=http://127.0.0.1:8021 \
COPILOT_TIMEOUT_MS=30000 \
  python demo/tests/copilot_acceptance.py

# 指定浏览器通道
python demo/tests/copilot_acceptance.py --browser-channel msedge
```

支持的配置：

| 变量 / 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `COPILOT_WEB_URL` | `http://127.0.0.1:3010` | Web 地址 |
| `COPILOT_API_URL` | `http://127.0.0.1:8021` | API 地址，用于 `/health` 预检 |
| `COPILOT_TIMEOUT_MS` | `20000` | 单步显式等待超时（毫秒） |
| `COPILOT_BROWSER_CHANNEL` | 空 | `msedge` / `chrome`；留空时 Windows 优先 Edge |
| `COPILOT_HEADED` | 空 | 设为 `1` 等价于 `--headed` |
| `--timeout` | `20` | 单步等待超时（秒），优先于环境变量 |
| `--headed` | 关闭 | 有头模式 |
| `--browser-channel` | 空 | 指定 Chromium 通道 |

退出码：`0` 表示全部检查通过；`1` 表示存在失败。

## 3. 验收场景

脚本按顺序执行，失败时给出中文原因并截图：

1. **服务预检**：Web `/login` 返回 200；API `/health` 返回 200，并记录 `mode`。
2. **自动登录**：打开 `/login`；若已登录则直接继续，否则填入演示账号并提交，确认离开登录页。
3. **页面标题**：打开 `/copilot`，可见标题包含「AI 运营指挥中心」，同时记录 `document.title`。
4. **指令卡片**：左侧至少 6 张演示指令卡片可见，文本为工作流全称：商品诊断与优化、创意与素材生产、库存风险巡检、投放实验闭环、竞品持续监控、全店运营巡检，且位于视口左侧。
5. **点击「创意与素材生产」**：出现用户消息气泡（优先 `[data-testid="user-message"]`，其次固定用户目标文本或文本数量增加）。
6. **步骤时间线**：至少 2 个可见步骤（优先 `[data-testid="copilot-step"]`，其次 `data-step` / 步骤列表语义，文本兜底为该工作流的固定步骤标题）。
7. **图片结果**：出现新加载完成的 `<img>`（`complete && naturalWidth > 0`）。
8. **视频结果**：出现新的 `<video>`，满足 `readyState >= 1` 或存在 `src`。
9. **完成态**：「创意与素材生产」流程出现包含「已完成」或「任务完成」的文本。
10. **人工审批**：查找「批准并写入」按钮（优先 `[data-testid="approval-approve"]`）并点击，等待出现「已写入」或「完成」。
11. **一键演示**：点击顶部「一键演示」（优先 `[data-testid="one-click-demo"]`）；该按钮固定运行 `diagnosis-oat`（R2，带审批并自动批准），脚本等待「自动批准」提示与「任务完成」完成态。
12. **右侧编排视图**：右侧 `<aside>` 编排面板出现「编排」或「Agent」字样；头部导航与统计不算通过。
13. **控制台**：收集 `page.on("console")` 的 error 与 `page.on("pageerror")`；存在 error 时失败并输出。

说明：后端固定数据中，「创意与素材生产」工作流本身不要求人工审批，页面不会出现「批准并写入」。脚本检测到右侧显示「无需人工审批」时，会自动改用「商品诊断与优化」指令验证人工审批按钮；若两个流程都没有审批按钮，则该项记为 `skip` 并在 JSON 中说明原因，其余检查照常执行。

### 控制台噪声过滤

以下已知噪声不计入失败，但仍记录在输出日志中：

- 视频元数据加载后主动中止分片请求导致的 `net::ERR_ABORTED`（仅限 `.mp4` / `/uploads/` / video 相关 URL）；
- 开发模式 `favicon.ico` 404；
- React DevTools 提示。

其余 `console.error` 与任何 `pageerror` 均判定失败。

## 4. 预期结果

全部检查通过时，退出码为 `0`，stdout 输出类似（字段结构与实际运行一致）：

```json
{
  "status": "ok",
  "checks": [
    {
      "name": "打开 /copilot 并显示页面标题",
      "status": "pass",
      "detail": "页面标题可见；URL=http://127.0.0.1:3010/copilot；...",
      "screenshot": null
    },
    {
      "name": "左侧 6 张演示指令卡片可见",
      "status": "pass",
      "detail": "6 张卡片均可见且位于左侧：商品诊断与优化(x=...)、...",
      "screenshot": null
    }
  ],
  "screenshots": [
    "demo/tests/screenshots/copilot/01-copilot-title.png",
    "demo/tests/screenshots/copilot/02-script-cards.png",
    "demo/tests/screenshots/copilot/03-creative-result.png",
    "demo/tests/screenshots/copilot/04-approval-written.png",
    "demo/tests/screenshots/copilot/05-one-click.png",
    "demo/tests/screenshots/copilot/06-orchestration.png",
    "demo/tests/screenshots/copilot/07-final.png"
  ],
  "console_errors": []
}
```

失败时 `status` 为 `fail`，`checks` 中对应项 `status` 为 `fail` 并带 `screenshot`，`console_errors` 输出具体错误；退出码为 `1`。

进度信息写入 stderr，stdout 只保留最终 JSON，可直接重定向保存：

```bash
python demo/tests/copilot_acceptance.py > copilot-result.json
```

## 5. 截图约定

- 目录：`demo/tests/screenshots/copilot/`
- 命名：`<序号>-<步骤>.png`，失败截图为 `<序号>-fail-<步骤>.png`，最终整页截图为 `<序号>-final.png`
- 截图均使用 `full_page=True`，便于定位布局或遮挡问题

## 6. 本次实际运行情况

**已实际运行并通过。**

- 运行时间：2026-11-28（本地）
- 环境：Web `http://127.0.0.1:3010`，API `http://127.0.0.1:8021`（`/health` 返回 `mode=demo`）
- 浏览器：Playwright 1.65.2 + Microsoft Edge 158（`msedge` 通道），无头模式，视口 1440×900
- 账号：`owner@demo.local / demo123456`
- 结果：**16 项检查全部通过，0 失败，0 跳过，`console_errors` 为空，退出码 0**

关键结果：

| 检查 | 结果 |
| --- | --- |
| Web `/login` / API `/health` | 均 HTTP 200，API `mode=demo` |
| 自动登录 | 使用演示账号提交成功 |
| 页面标题 | 可见「AI 运营指挥中心」；`document.title` 为「电商运营助手」 |
| 左侧指令卡片 | 6 张全部可见，标题为工作流全称，x≈56px |
| 用户消息气泡 | `[data-testid="user-message"]` 命中 |
| 步骤时间线 | 检测到 2 个可见步骤（满足至少 2 步） |
| 图片结果 | PNG 已加载（8021 `/uploads/generated/...`） |
| 视频结果 | MP4 `readyState=4` |
| 创意流程完成态 | 最终完成卡片「任务完成」 |
| 人工审批 | 创意指令无需审批，自动改用「商品诊断与优化」并点击「批准并写入」，出现「任务完成」 |
| 一键演示 | 观察到「自动批准」，随后出现「任务完成」 |
| 右侧编排视图 | 「编排」位于右侧 `<aside>`（x≈1112px） |
| 控制台 | 无 `console.error`，无 `pageerror` |

标题判定以页面可见的「AI 运营指挥中心」为准；`document.title` 仅记录，当前为
「电商运营助手」，不参与失败判定。

本次截图（JSON `screenshots` 字段）：

```text
demo/tests/screenshots/copilot/01-copilot-title.png
demo/tests/screenshots/copilot/02-script-cards.png
demo/tests/screenshots/copilot/03-creative-result.png
demo/tests/screenshots/copilot/04-approval-written.png
demo/tests/screenshots/copilot/05-one-click.png
demo/tests/screenshots/copilot/06-orchestration.png
demo/tests/screenshots/copilot/07-final.png
```

排障记录：首轮运行时，Playwright 截图默认 `caret="hide"` 会向聚焦的 textarea 注入
`caret-color: transparent`，恰逢 React 水合而触发 hydration mismatch。脚本已改为
`caret="initial"`，复跑后控制台零错误。目录中若仍保留首轮的 `07-fail-console.png`
与旧的 `08-final.png`，属于该次诊断运行的遗留截图，不代表当前页面失败；以本文和
JSON 中的 01–07 为准。

复跑命令：

```bash
python demo/tests/copilot_acceptance.py --headed
```

## 7. 常见失败排查

### 7.1 页面打不开 / 端口不通

**现象**：预检 `Web 服务可达（/login）` 或 `API 服务可达（/health）` 失败，脚本不启动浏览器。

排查：

```bash
curl -I http://127.0.0.1:3010/login
curl http://127.0.0.1:8021/health
```

- 确认 Docker 演示栈按 `Web 3010 / API 8021` 启动，且没有其他栈占用端口；
- 若改过端口，确认 `NEXT_PUBLIC_API_BASE_URL` 与实际浏览器访问的 API 端口一致；
- API 必须能从宿主机直接访问，否则 `/health` 预检会失败。

### 7.2 登录失败

**现象**：提示「提交演示账号后 20 秒内仍未离开 /login」。

排查：

- 确认 `/login` 正常渲染邮箱、密码输入框与「登录」按钮；
- 确认 API 已启动；登录失败的页面通常会停留在 `/login`；
- 清理浏览器旧会话或换一个 Playwright 用户目录后重试；
- 手动用 `owner@demo.local / demo123456` 登录，确认能进入首页。

### 7.3 后端未启动或接口 404

**现象**：页面能打开，但标题、指令卡片、消息或结果区为空；`/health` 返回非 200。

排查：

- `curl http://127.0.0.1:8021/api/v1/demo/copilot/presets` 应返回 6 条预置指令；
- 检查 Docker 日志中 API 容器是否 healthy；
- 若浏览器控制台出现 404/500，脚本会失败并输出具体 URL。

### 7.4 动画或生成超时

**现象**：提示步骤时间线不足 2 步、图片/视频未出现、完成态超时。

排查：

- 默认单步等待 20 秒；演示机较慢时可临时放宽：

  ```bash
  python demo/tests/copilot_acceptance.py --timeout 30
  # 或
  COPILOT_TIMEOUT_MS=30000 python demo/tests/copilot_acceptance.py
  ```

- 若使用 `next dev`，首次访问 `/copilot` 会触发按需编译，可能超过 20 秒；先手工打开一次页面预热，或临时放宽超时；
- 确认页面动画没有被暂停、标签页未被切到后台节流；
- 查看失败截图 `demo/tests/screenshots/copilot/fail-*.png` 与 stdout JSON 中的 `console_errors`；
- 不要用 `networkidle` 判断完成，页面存在视频/长连接时它不会稳定触发；脚本已改用显式等待。

### 7.5 找不到「批准并写入」

**现象**：审批项为 `skip`，或提示「当前指令未出现批准按钮」。

说明：

- 「创意与素材生产」在固定演示数据中无需人工审批，按钮不出现属于预期；
- 脚本会自动改点「商品诊断与优化」验证人工审批；
- 若「商品诊断与优化」也没有按钮，检查右侧编排面板是否显示「本次无需人工审批」，以及按钮是否带 `data-testid="approval-approve"`、文案是否仍为「批准并写入」。

### 7.6 一键演示没有出现「自动批准」

**现象**：「「一键演示」触发自动批准」超时。

说明：

- 一键演示运行的是 `diagnosis-oat`（R2，带审批），审批卡片出现后约 1.2 秒自动通过；
- 完成态应同时出现「自动批准」提示与「任务完成」文案；
- 若页面只有「任务完成」没有「自动批准」，检查前端是否渲染了 `autoApproved` 标记，以及按钮是否带 `data-testid="one-click-demo"`。

### 7.7 视频 `readyState=0`

**现象**：视频元素存在但无法播放，或验收超时。

排查：

- 使用 Microsoft Edge 或完整 Chrome：`--browser-channel msedge`；
- Playwright 自带 Chromium 可能缺少 H.264 解码能力；
- 脚本允许「存在 `src`」通过，但现场演示前仍建议确认视频可播放。

### 7.8 控制台 error 导致失败

**现象**：最后一项「浏览器控制台无 error / 无页面异常」失败。

排查：

- 按 JSON 中的 `console_errors` 定位资源 404、接口 500 或前端运行时异常；
- 视频分片 `net::ERR_ABORTED` 与 favicon 404 已过滤，不会导致失败；
- 修复后重跑，必要时先重启演示 API 以恢复固定数据初始状态。
