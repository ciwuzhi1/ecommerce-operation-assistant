# Copilot 单句路由矩阵（30 条）

## 1. 目标

验证现场演示时，用户用一句自然中文提出运营需求，`POST /api/v1/demo/copilot/run` 能否稳定路由到 7 条工作流之一，并暴露关键词、混合意图和兜底策略上的盲区。

- 请求：`{"message": "...", "product_id": 1}` 或 `{"message": "...", "store_id": 1}`
- 观测：`route.workflow_key`、`route.confidence`
- 脚本：[copilot_routing_matrix.py](./copilot_routing_matrix.py)
- 约束：只新增测试与报告，不修改后端/前端代码，不启动或构建 Docker。

## 2. 运行方式

```bash
# 仓库根目录
python demo/tests/copilot_routing_matrix.py

# 指定其他演示 API
python demo/tests/copilot_routing_matrix.py --url http://127.0.0.1:8021
```

退出码：

| 退出码 | 含义 |
| --- | --- |
| 0 | 30 条全部命中 |
| 1 | 存在未命中或单条请求失败 |
| 2 | 后端不可用（`/health` 不通，或 Copilot 路由不存在） |

脚本仅使用标准库 `urllib`，不依赖 `requests`。

## 3. 本次执行状态（2026-11-28）

| 检查项 | 结果 |
| --- | --- |
| `GET http://127.0.0.1:8021/health` | 连接被拒绝（WinError 10061） |
| `GET http://127.0.0.1:8020/health` | 200，可访问 |
| `POST http://127.0.0.1:8020/api/v1/demo/copilot/run` | 404，8020 仍是旧代码 |
| `python -m py_compile demo/tests/copilot_routing_matrix.py` | 通过 |
| 30 条接口实测 | **未执行**，待 8021 部署后运行 |
| Docker | 未启动、未构建 |

按约定，8021 不可用时不改跑 8020，避免用旧代码的 404 或旧路由结果误判准确率。实际运行记录待部署后补充。

当前脚本的不可用提示与退出码已验证：

```text
[不可用] 演示后端健康检查失败，未执行路由矩阵。
  健康检查：http://127.0.0.1:8021/health
  失败原因：<urlopen error [WinError 10061] 由于目标计算机积极拒绝，无法连接。>

请先启动 8021 演示后端；本脚本不会启动或构建 Docker。
提示：8020 可能是旧代码，通常没有 /api/v1/demo/copilot/run，
      不要用 8020 的 404 结果判定路由准确率。
部署完成后重试：python demo/tests/copilot_routing_matrix.py
```

退出码：`2`。

## 4. 30 条指令与预期工作流

上下文列：`pN` 表示 `product_id=N`，`sN` 表示 `store_id=N`。

| # | 用户指令 | 上下文 | 预期工作流 | 设计意图 |
| --- | --- | --- | --- | --- |
| 1 | 这款燕麦饼干最近转化不行，帮我看看问题出在哪 | p1 | product_diagnosis_flow | 口语，诊断基准 |
| 2 | 咖啡卖得没以前好了，帮我做个诊断 | p2 | product_diagnosis_flow | 口语，商品名简称 |
| 3 | 这个杯子的详情页总觉得差点意思，你分析一下 | p3 | product_diagnosis_flow | 口语，详情页诊断 |
| 4 | 这款点击率低，是不是图有问题？帮我分析下 | p3 | product_diagnosis_flow | 省略商品名，只靠上下文 |
| 5 | 我这款面膜评价一般，你给看看还能怎么优化 | p4 | product_diagnosis_flow | 口语，优化诉求 |
| 6 | 把这款燕麦饼干的主图重新做一版，要突出低糖 | p1 | creative_production_flow | 生产动作，主图重做 |
| 7 | 给我出三条短视频脚本，讲讲这个咖啡的口感 | p2 | creative_production_flow | 生产动作，脚本 |
| 8 | 这套素材太旧了，帮我重新生成图片和视频 | p3 | creative_production_flow | 省略商品名，素材生产 |
| 9 | 新品要上了，给我准备一套主图和详情页文案 | p5 | creative_production_flow | 混合诉求，主图 + 文案 |
| 10 | 仓库里这款咖啡还剩多少？会不会断货 | p2 | inventory_risk_flow | 省略主语，断货风险 |
| 11 | 燕麦饼干最近压货有点多，帮我看看库存风险 | p1 | inventory_risk_flow | 口语，压货 |
| 12 | 杯子快没货了，要不要补一下 | p3 | inventory_risk_flow | 省略主语，“没货/补一下” |
| 13 | 帮我把全店库存盘一遍，哪些要补哪些要清 | s1 | inventory_risk_flow | 混合范围，“全店 + 库存盘点” |
| 14 | 这个面膜的库存周转是不是太慢了 | p4 | inventory_risk_flow | 口语，周转 |
| 15 | 给咖啡开个投放计划，先小额试试 | p2 | growth_experiment_flow | 投放基准 |
| 16 | 这款燕麦饼干的广告 ROI 太低了，帮我调一下 | p1 | growth_experiment_flow | 中英混合，ROI |
| 17 | 我想测一下新主图对点击率有没有帮助，做个投放实验 | p3 | growth_experiment_flow | 混合，创意 + 投放实验 |
| 18 | 帮这款杯子生成推广链接，再给个出价建议 | p3 | growth_experiment_flow | 推广链接 + 出价 |
| 19 | 这款咖啡最近卖不动，帮我看看图和投放 | p2 | growth_experiment_flow | 混合，诊断 + 创意 + 投放 |
| 20 | 帮我看下这个月店铺经营情况，做个复盘 | s1 | operations_review_flow | 混合，店铺 + 复盘 |
| 21 | 上周的销售数据怎么样？给我一份经营分析 | s1 | operations_review_flow | 泛指令，无商品词 |
| 22 | 月底了，帮我总结下这个月卖得咋样 | p2 | operations_review_flow | 省略商品名，时间 + 总结 |
| 23 | 把最近 30 天的投放和销售一起复盘下 | s1 | operations_review_flow | 混合，投放 + 复盘 |
| 24 | 盯着点隔壁那家竞品，他们最近降价了 | p1 | competitor_intelligence_flow | 口语，竞品降价 |
| 25 | 帮我看看同类目对手最近上了什么新品 | s1 | competitor_intelligence_flow | 泛指令，无商品词 |
| 26 | 竞品的主图换了，帮我监控一下他们的变化 | p2 | competitor_intelligence_flow | 混合，竞品 + 创意 |
| 27 | 帮我做一次全店巡检，看看哪里有问题 | s1 | full_ops_review_flow | 全店巡检基准 |
| 28 | 店里最近整体不太对劲，你全面检查一下 | s1 | full_ops_review_flow | 泛指令，无商品词，全面检查 |
| 29 | 把所有商品都过一遍，给我一份运营体检报告 | s1 | full_ops_review_flow | 泛指令，无商品词，体检 |
| 30 | 这个店从商品到库存到投放，帮我整体盘一盘 | s1 | full_ops_review_flow | 混合，跨域 + 整体盘点 |

### 覆盖统计

| 工作流 | 条数 | 指令序号 |
| --- | --- | --- |
| product_diagnosis_flow | 5 | 1–5 |
| creative_production_flow | 4 | 6–9 |
| inventory_risk_flow | 5 | 10–14 |
| growth_experiment_flow | 5 | 15–19 |
| operations_review_flow | 4 | 20–23 |
| competitor_intelligence_flow | 3 | 24–26 |
| full_ops_review_flow | 4 | 27–30 |
| **合计** | **30** | — |

覆盖了口语、商品名简称、省略主语、中英混合、跨意图、无商品词的店铺级泛指令；`product_id` 覆盖 1–5，`store_id` 覆盖 1。

脚本启动时会校验：恰好 30 条、指令不重复、7 条工作流全部覆盖、每条至少提供一个上下文 ID；校验失败时直接以退出码 2 结束，避免矩阵本身失真。

## 5. 实测结果

**待部署后运行。** 8021 当前不可用，因此没有可记录的接口准确率与 miss 明细。部署完成后执行：

```bash
python demo/tests/copilot_routing_matrix.py --url http://127.0.0.1:8021
```

脚本会输出逐条表格，以及如下结构的 JSON：

```json
{
  "accuracy": "xx.x%",
  "total": 30,
  "matched": 0,
  "misses": [
    {
      "index": 1,
      "message": "……",
      "context": "p1",
      "expected_workflow": "……",
      "actual_workflow": "……",
      "confidence": "0.94",
      "reason": "workflow_mismatch",
      "error": null
    }
  ]
}
```

## 6. 离线参考推演（非接口实测）

为提前定位盲区，用当前工作区源码中的路由实现做了一次离线推演。`demo/api/app/domains/copilot.py::run_copilot` 在未命中预置指令时调用 `demo/api/app/domains/agent.py::_route_intent`，规则是**按固定顺序做关键词子串匹配，首个命中即返回，全部不中则兜底商品诊断**。

当前顺序：

1. `inventory_risk_flow`：库存、缺货、补货、盘点、inventory
2. `competitor_intelligence_flow`：竞品、对手、competitor、monitor
3. `growth_experiment_flow`：投放、广告、实验、推广、`ad `（带空格）
4. `operations_review_flow`：复盘、经营分析、performance
5. `full_ops_review_flow`：全店、巡检、组合、portfolio
6. `creative_production_flow`：图片、视频、素材、脚本、content
7. 兜底 `product_diagnosis_flow`

离线推演结果：**21/30 命中，70.0%**。以下 9 条未命中（**仅代表当前源码规则，不代表 8021 部署后的实测结果**）：

| # | 指令 | 预期 | 当前实际 | 原因 |
| --- | --- | --- | --- | --- |
| 6 | 把这款燕麦饼干的主图重新做一版，要突出低糖 | creative_production_flow | product_diagnosis_flow | “主图”不在创意关键词表 |
| 9 | 新品要上了，给我准备一套主图和详情页文案 | creative_production_flow | product_diagnosis_flow | “主图/详情页文案”不在创意关键词表 |
| 10 | 仓库里这款咖啡还剩多少？会不会断货 | inventory_risk_flow | product_diagnosis_flow | “断货/仓库”不在库存关键词表 |
| 12 | 杯子快没货了，要不要补一下 | inventory_risk_flow | product_diagnosis_flow | “没货/补一下”不在库存关键词表 |
| 22 | 月底了，帮我总结下这个月卖得咋样 | operations_review_flow | product_diagnosis_flow | “月底/总结”不在复盘关键词表 |
| 23 | 把最近 30 天的投放和销售一起复盘下 | operations_review_flow | growth_experiment_flow | 先命中“投放”，早于“复盘” |
| 28 | 店里最近整体不太对劲，你全面检查一下 | full_ops_review_flow | product_diagnosis_flow | “整体/全面检查”不在全店关键词表 |
| 29 | 把所有商品都过一遍，给我一份运营体检报告 | full_ops_review_flow | product_diagnosis_flow | “所有商品/体检”不在全店关键词表 |
| 30 | 这个店从商品到库存到投放，帮我整体盘一盘 | full_ops_review_flow | inventory_risk_flow | 先命中“库存”，早于“整体/全店” |

## 7. 路由盲区分析

### 7.1 关键词覆盖不足

| 工作流 | 当前关键词 | 明显缺口 |
| --- | --- | --- |
| creative_production_flow | 图片、视频、素材、脚本、content | 主图、详情页、文案、标题、封面、海报、卖点图、重做、生成、剪辑、拍摄 |
| inventory_risk_flow | 库存、缺货、补货、盘点、inventory | 断货、没货、仓库、压货、积压、滞销、周转、安全库存、补一下、清仓、调拨 |
| operations_review_flow | 复盘、经营分析、performance | 总结、月底、月初、周报、月报、经营情况、销售数据、业绩、GMV、趋势 |
| full_ops_review_flow | 全店、巡检、组合、portfolio | 全面检查、整体检查、整体盘、体检、排查、异常、哪里有问题、所有商品、店铺 |
| competitor_intelligence_flow | 竞品、对手、competitor、monitor | 同行、友商、对标、同款、隔壁、类目、上新、降价、价格变化 |
| growth_experiment_flow | 投放、广告、实验、推广、`ad ` | ROI、ROAS、出价、预算、跑量、流量、直播间、测图、测款、A/B、点击成本 |
| product_diagnosis_flow | 无显式关键词（兜底） | 卖不动、转化、点击率、评价、详情页、诊断、问题出在哪、优化 |

### 7.2 混合意图缺少优先级

当前是“谁先匹配谁赢”，不是按业务主诉求决策：

- 第 23 条同时有“投放”和“复盘”，实际走投放；用户说的是“一起复盘”，应走周期经营复盘。
- 第 30 条同时有“商品、库存、投放、整体盘”，实际走库存；用户要的是全店整体体检，应走全店巡检。
- 第 13 条同时有“全店”和“库存盘点”，预期走库存；说明“全店 + 具体动作”与“全店 + 巡检/体检”需要区分。
- 第 17 条“新主图 + 投放实验”预期走投放，第 26 条“竞品 + 主图”预期走竞品；说明“素材词”不应压过“实验/竞品”等强业务信号。

### 7.3 兜底策略掩盖未知意图

7 条兜底命中的 miss 中，6 条被直接送入商品诊断，而不是提示“未识别”或要求澄清。更严重的是，`route.confidence` 当前按工作流固定取值，商品诊断固定 `0.94`，而正确的周期经营复盘只有 `0.85`。也就是说，**兜底误判会比正确路由显得更自信**，现场演示时容易误导。

固定置信度参考：

| 工作流 | 固定 confidence |
| --- | --- |
| creative_production_flow | 0.96 |
| product_diagnosis_flow | 0.94 |
| competitor_intelligence_flow | 0.93 |
| inventory_risk_flow | 0.91 |
| growth_experiment_flow | 0.89 |
| full_ops_review_flow | 0.87 |
| operations_review_flow | 0.85 |

### 7.4 店铺上下文没有参与路由

当前 `run` 接口只读取 `product_id`，`store_id` 没有进入路由决策；全店巡检还会固定使用抖音旗舰店。对于“上周销售数据怎么样”“同类目对手上了什么新品”这类只有店铺上下文的指令，路由完全依赖文本关键词，容易落到商品诊断。

### 7.5 商品别名不完整

`_infer_product_id` 对保温杯只配置了“保温杯”，没有“杯子/水杯”；第 3、4、12、18 条如果不显式传 `product_id`，只靠“杯子”无法推断到商品 3，会兜底到商品 1。当前矩阵显式传了 `product_id`，所以不会触发，但现场用户很可能省略商品 ID。

### 7.6 英文与标点匹配脆弱

`ad ` 依赖尾随空格，`ROI`、`ROAS`、`A/B` 未覆盖；中文里夹英文、全角空格、标点时容易漏匹配。建议先做小写化、全半角归一和标点清洗，再匹配。

## 8. 建议（只写建议，不改代码）

### 8.1 补充关键词

优先补齐第 7.1 节的缺口，尤其是：

- 创意：主图、详情页文案、标题、封面、海报、重做/生成/拍摄/剪辑
- 库存：断货、没货、仓库、压货、积压、周转、安全库存、补一下、清仓、调拨
- 复盘：总结、月底、周报、月报、经营情况、销售数据、业绩、GMV
- 全店：全面检查、整体检查、整体盘、体检、排查、异常、所有商品、店铺
- 竞品：同行、友商、对标、同款、类目、上新、降价
- 投放：ROI、ROAS、出价、预算、跑量、流量、直播间、测图、测款、A/B

### 8.2 从“首个关键词命中”改为“加权评分”

建议每个工作流维护关键词及权重，命中后累加，取最高分；同分时按明确优先级或要求澄清：

1. 明确范围信号：`全店/所有商品/整体/全面检查/体检/巡检` → full_ops
2. 明确竞品信号：`竞品/对手/同行/监控/对标` → competitor
3. 明确库存动作：`库存/缺货/断货/补货/盘点/调拨` → inventory
4. 明确实验动作：`投放/广告/实验/推广/ROI/出价` → growth
5. 明确生产动作：`主图/视频/脚本/素材/生成/重做` → creative
6. 明确时间复盘：`复盘/总结/周报/月报/经营分析` → operations_review
7. 其余 → product_diagnosis，并降低置信度

同时处理范围与动作的组合：

- `全店 + 库存盘点/补货` → inventory（第 13 条）
- `全店/整体 + 巡检/体检/全面检查` → full_ops（第 27–30 条）
- `投放 + 复盘` → operations_review（第 23 条）
- `主图 + 投放实验` → growth（第 17 条）
- `竞品 + 主图` → competitor（第 26 条）

### 8.3 让置信度反映证据强度

- 不要按工作流写死 confidence；按命中关键词数量、权重、是否命中强信号、是否存在冲突意图计算。
- 无显式关键词、仅靠兜底时，confidence 应低于 0.6，并返回“候选工作流”或提示补充信息。
- 建议阈值：`>= 0.75` 直接执行；`0.5–0.75` 展示候选让用户确认；`< 0.5` 追问一句关键信息（商品/店铺/时间范围）。
- 至少保证兜底商品诊断的 confidence 不高于明确命中的复盘/全店巡检。

### 8.4 让上下文参与路由

- 接收并校验 `store_id`，店铺级指令优先在 `operations_review_flow`、`full_ops_review_flow`、`competitor_intelligence_flow` 中选。
- 有 `product_id` 且无店铺级范围词时，优先商品级工作流。
- 补全商品别名：杯子/水杯 → 3，咖啡/冷萃 → 2，面膜 → 4，耳机 → 5，燕麦/饼干 → 1。
- 返回 `route.reason` 或 `route.candidates`，便于现场解释“为什么选这条工作流”。

### 8.5 回归与验收

- 8021 部署后运行本矩阵，建议门禁：整体准确率 `>= 90%`，7 条工作流各至少 1 条命中。
- 把第 23、30 条作为混合意图回归用例，把第 28、29 条作为“无商品词泛指令”回归用例。
- 额外断言兜底路径的 confidence 低于明确命中路径，防止“错得更自信”。
- 若短期不扩充关键词，至少让 6 条兜底 miss 返回低置信度并要求澄清，避免现场直接执行错误工作流。
