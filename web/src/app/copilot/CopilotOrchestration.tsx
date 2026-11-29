import { Check, Film, Radar, Workflow, XCircle } from "lucide-react";

import type { CopilotArtifacts, CopilotPresetBundle, CopilotRun } from "./types";
import { EMPTY_ARTIFACTS, mediaUrl, RISK_DARK, type Phase } from "./ui";

/** 右侧深色编排面板：只展示本次参与的 Agent，并按揭示进度同步高亮。 */
export function OrchestrationPanel({
  bundle,
  run,
  phase,
  visibleSteps,
}: {
  bundle: CopilotPresetBundle;
  run: CopilotRun | null;
  phase: Phase | null;
  visibleSteps: number;
}) {
  const live = phase === "thinking" || phase === "running" || phase === "awaiting";
  const nodes = run ? buildFlowNodes(run) : [];
  const artifactCount = run ? (run.artifacts?.images.length ?? 0) + (run.artifacts?.videos.length ?? 0) : 0;
  const productLabel = run ? describeRunProduct(run, bundle) : "";

  return (
    <div className="sticky top-6 overflow-hidden rounded-2xl bg-slate-950 p-5 text-white shadow-xl shadow-slate-900/10">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Radar className="h-4 w-4 text-cyan-300" aria-hidden="true" />
          <h2 className="text-sm font-semibold">编排视图</h2>
        </div>
        <span className="inline-flex items-center gap-1.5 text-[10px] text-slate-400">
          <span className={`relative flex h-1.5 w-1.5 ${live ? "text-cyan-400" : "text-slate-500"}`}>
            {live ? <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-cyan-400 opacity-60 motion-reduce:hidden" /> : null}
            <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-current" />
          </span>
          {phase === "awaiting" ? "等待审批" : live ? "实时编排" : "就绪"}
        </span>
      </div>

      {!run ? (
        <>
          <div className="mt-4 rounded-xl border border-dashed border-white/15 px-4 py-6 text-center">
            <Workflow className="mx-auto h-7 w-7 text-slate-500" aria-hidden="true" />
            <p className="mt-3 text-sm font-medium text-slate-300">等待第一条指令</p>
            <p className="mt-1 text-[11px] leading-5 text-slate-500">发起对话后，Agent 编排会在这里实时展开。</p>
          </div>
          <div className="mt-4">
            <p className="text-[10px] font-medium uppercase tracking-wider text-slate-500">已注册工作流</p>
            <div className="mt-2 grid grid-cols-2 gap-1.5">
              {bundle.workflows.map((workflow) => (
                <span key={workflow.key} className="truncate rounded-md border border-white/10 bg-white/5 px-2 py-1 text-[10px] text-slate-400">
                  {workflow.title}
                </span>
              ))}
            </div>
          </div>
        </>
      ) : (
        <>
          <div className="mt-4 rounded-xl border border-white/10 bg-white/5 p-3">
            <p className="text-[10px] text-slate-400">当前工作流</p>
            <p className="mt-0.5 truncate text-sm font-semibold text-white">{run.route.workflow_title}</p>
            <p className="mt-0.5 truncate text-[10px] text-slate-400">{productLabel}</p>
            <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[10px]">
              <span className="rounded-md bg-white/5 px-1.5 py-0.5 text-slate-400">v{run.route.workflow_version}</span>
              <span className="rounded-md bg-white/5 px-1.5 py-0.5 text-slate-400">
                置信度 {Math.round(run.route.confidence * 100)}%
              </span>
              <span className={`rounded-md border px-1.5 py-0.5 font-semibold ${RISK_DARK[run.route.risk_level] ?? RISK_DARK.R1}`}>
                {run.route.risk_level}
              </span>
            </div>
          </div>

          <div className="mt-4">
            {nodes.map((node, index) => (
              <FlowNodeView
                key={node.key}
                node={node}
                index={index}
                state={flowNodeState(node, run, phase, visibleSteps)}
                isLast={index === nodes.length - 1}
              />
            ))}
          </div>

          <div className="mt-4 grid grid-cols-2 gap-2">
            <DarkStat label="质量分" value={String(run.quality?.score ?? "-")} accent />
            <DarkStat label="风险等级" value={run.route.risk_level} />
            <DarkStat label="Token" value={(run.usage?.tokens ?? 0).toLocaleString("zh-CN")} />
            <DarkStat label="耗时" value={`${((run.usage?.latency_ms ?? 0) / 1000).toFixed(1)}s`} />
          </div>

          <div className="mt-4">
            <div className="flex items-center justify-between">
              <p className="text-[11px] font-medium text-slate-300">本次素材</p>
              <span className="text-[10px] text-slate-500">{artifactCount} 项</span>
            </div>
            <ArtifactStrip artifacts={run.artifacts ?? EMPTY_ARTIFACTS} />
          </div>
        </>
      )}
    </div>
  );
}

/** 商品级运行展示店铺与商品；全店巡检没有 product 时回退到指令中的店铺名。 */
function describeRunProduct(run: CopilotRun, bundle: CopilotPresetBundle): string {
  if (run.product) {
    const parts = [run.product.store_name, run.product.name].filter(
      (part): part is string => Boolean(part),
    );
    return parts.length > 0 ? parts.join(" · ") : "商品上下文";
  }
  const preset = bundle.presets.find(
    (item) => item.intent === run.intent || item.intent === run.message,
  );
  return preset ? `${preset.product_name} · 全店巡检` : "全店范围 · 全店巡检";
}

type FlowNode = { key: string; name: string; role: string; kind: "agent" | "quality" | "approval" };
type FlowState = "pending" | "active" | "done" | "rejected" | "auto";

/** 以 run.agents 为本次参与范围，再补质量节点与人工闸门。 */
function buildFlowNodes(run: CopilotRun): FlowNode[] {
  const agents = run.agents.length > 0
    ? run.agents
    : [{ key: "coordinator", name: "协调 Agent", role: "意图识别与受控路由", tools: [], status: "completed" }];
  const nodes: FlowNode[] = agents.map((agent) => ({
    key: agent.key,
    name: agent.name,
    role: agent.role,
    kind: "agent",
  }));
  if (!nodes.some((node) => /quality|compliance|audit|review/i.test(node.key))) {
    nodes.push({ key: "quality", name: "质量与合规", role: "事实校验与风险复核", kind: "quality" });
  }
  nodes.push({
    key: "approval",
    name: "人工审批闸门",
    role: run.approval?.required ? "写入前人工确认" : "本次无需人工审批",
    kind: "approval",
  });
  return nodes;
}

/** 依据已揭示步骤推导节点状态，保证右侧与中间对话同步。 */
function flowNodeState(node: FlowNode, run: CopilotRun, phase: Phase | null, visibleSteps: number): FlowState {
  if (node.kind === "approval") {
    if (!run.approval?.required) {
      return phase === "done" || phase === "approved" ? "auto" : "pending";
    }
    if (phase === "approved") return "done";
    if (phase === "rejected") return "rejected";
    if (phase === "awaiting") return "active";
    return "pending";
  }
  if (node.kind === "quality") {
    const qualityIndex = run.steps.findIndex((step) => step.type === "quality");
    if (qualityIndex < 0) {
      return phase === "done" || phase === "approved" ? "done" : "pending";
    }
    if (visibleSteps - 1 >= qualityIndex) {
      return phase === "running" && visibleSteps - 1 === qualityIndex ? "active" : "done";
    }
    return "pending";
  }
  const indices = run.steps
    .map((step, index) => (step.agent_key === node.key && index < visibleSteps ? index : -1))
    .filter((index) => index >= 0);
  if (indices.length === 0) return "pending";
  const lastIndex = indices[indices.length - 1];
  return phase === "running" && lastIndex === visibleSteps - 1 ? "active" : "done";
}

/** 纵向流程节点。 */
function FlowNodeView({
  node,
  index,
  state,
  isLast,
}: {
  node: FlowNode;
  index: number;
  state: FlowState;
  isLast: boolean;
}) {
  const active = state === "active";
  const done = state === "done" || state === "auto";
  const rejected = state === "rejected";
  const stateLabel: Record<FlowState, string> = {
    pending: "待执行",
    active: node.kind === "approval" ? "等待审批" : "执行中",
    done: node.kind === "approval" ? "已批准" : "已完成",
    rejected: "已驳回",
    auto: "自动放行",
  };
  const stateTone = active
    ? "text-cyan-200"
    : rejected
      ? "text-rose-300"
      : done
        ? "text-emerald-300"
        : "text-slate-500";
  return (
    <div className="relative flex gap-3">
      <div className="flex flex-col items-center">
        <div
          className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border text-[10px] font-semibold ${
            active
              ? "copilot-pulse-ring border-cyan-300 bg-cyan-400 text-slate-950"
              : rejected
                ? "border-rose-400/30 bg-rose-400/10 text-rose-300"
                : done
                  ? "border-emerald-400/30 bg-emerald-400/10 text-emerald-300"
                  : "border-white/10 bg-white/5 text-slate-500"
          }`}
        >
          {done ? (
            <Check className="h-3.5 w-3.5" aria-hidden="true" />
          ) : rejected ? (
            <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
          ) : active ? (
            <span className="h-1.5 w-1.5 rounded-full bg-slate-950" aria-hidden="true" />
          ) : (
            index + 1
          )}
        </div>
        {!isLast ? <span className="mt-1 w-px flex-1 bg-white/10" aria-hidden="true" /> : null}
      </div>
      <div className={`min-w-0 flex-1 ${isLast ? "pb-0" : "pb-4"}`}>
        <div className="flex items-center justify-between gap-2">
          <p className={`truncate text-xs font-medium ${active ? "text-cyan-100" : done ? "text-slate-200" : "text-slate-400"}`}>
            {node.name}
          </p>
          <span className={`shrink-0 text-[10px] ${stateTone}`}>{stateLabel[state]}</span>
        </div>
        <p className="mt-0.5 line-clamp-1 text-[10px] text-slate-500">{node.role}</p>
      </div>
    </div>
  );
}

/** 深色面板指标块。 */
function DarkStat({ label, value, accent = false }: { label: string; value: string; accent?: boolean }) {
  return (
    <div className="rounded-lg border border-white/10 bg-white/5 px-2.5 py-2">
      <p className="text-[10px] text-slate-500">{label}</p>
      <p className={`mt-0.5 truncate text-sm font-semibold ${accent ? "text-cyan-300" : "text-white"}`}>{value}</p>
    </div>
  );
}

/** 素材缩略图横条；没有素材时展示空态。 */
function ArtifactStrip({ artifacts }: { artifacts: CopilotArtifacts }) {
  const images = (artifacts.images ?? []).slice(0, 4);
  const videos = (artifacts.videos ?? []).slice(0, 2);
  if (images.length === 0 && videos.length === 0) {
    return (
      <div className="mt-2 rounded-lg border border-dashed border-white/10 px-3 py-4 text-center text-[10px] text-slate-500">
        本次运行暂无素材
      </div>
    );
  }
  return (
    <div className="mt-2 flex gap-2 overflow-x-auto pb-1">
      {images.map((image) => (
        <img
          key={image.url}
          src={mediaUrl(image.url)}
          alt={image.title}
          loading="lazy"
          className="h-14 w-14 shrink-0 rounded-lg border border-white/10 object-cover"
        />
      ))}
      {videos.map((video) => (
        <div
          key={video.url}
          className="flex h-14 w-14 shrink-0 flex-col items-center justify-center rounded-lg border border-white/10 bg-white/5 text-cyan-300"
          title={video.title}
        >
          <Film className="h-4 w-4" aria-hidden="true" />
          <span className="mt-0.5 text-[9px] text-slate-400">视频</span>
        </div>
      ))}
    </div>
  );
}
