import {
  BadgeCheck,
  Bot,
  Check,
  CheckCircle2,
  Clock3,
  Cpu,
  Gauge,
  GitBranch,
  LoaderCircle,
  ShieldCheck,
  Sparkles,
  XCircle,
} from "lucide-react";

import type {
  CopilotApproval,
  CopilotArtifacts,
  CopilotRun,
  CopilotStep,
  CopilotUsage,
} from "./types";
import {
  clamp,
  EMPTY_ARTIFACTS,
  formatDuration,
  INSIGHT_ICONS,
  mediaUrl,
  PHASE_CHIPS,
  PHASE_LABELS,
  riskChip,
  STEP_ICONS,
  TONES,
  toneOf,
  type AssistantMessage,
  type Decision,
} from "./ui";

/** 单条助手回合：路由、步骤、审批与结果都从这里展开。 */
export function AssistantTurn({
  message,
  onDecision,
}: {
  message: AssistantMessage;
  onDecision: (id: string, run: CopilotRun, decision: Decision) => void;
}) {
  const { run, phase, visibleSteps, appendedSteps, error } = message;
  const combinedSteps = run ? [...run.steps, ...appendedSteps] : [];
  const shownSteps = combinedSteps.slice(0, visibleSteps);
  const currentIndex = phase === "running" ? visibleSteps - 1 : -1;
  const mediaIndex = run ? run.steps.findIndex((step) => step.type === "media") : -1;
  const artifacts = run?.artifacts ?? EMPTY_ARTIFACTS;
  const approval = run?.approval ?? null;
  const completed = phase === "approved" || phase === "done";
  const hasMedia = artifacts.images.length > 0 || artifacts.videos.length > 0;

  return (
    <div className="flex items-start gap-3 copilot-fade-up">
      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-cyan-50 text-cyan-700 ring-1 ring-cyan-100">
        <Bot className="h-4 w-4" aria-hidden="true" />
      </div>
      <div className="min-w-0 flex-1 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold text-slate-950">运营协调 Agent</span>
          <span className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${PHASE_CHIPS[phase]}`}>
            {PHASE_LABELS[phase]}
          </span>
          {run ? <span className="text-[10px] text-slate-400">Run #{run.run_id}</span> : null}
        </div>

        {!run && phase === "thinking" ? <ThinkingCard /> : null}
        {!run && phase === "error" ? <ErrorCard message={error ?? "演示服务暂不可用"} /> : null}

        {run ? (
          <>
            <RouteBar run={run} />

            {shownSteps.length === 0 ? (
              <ShimmerCard />
            ) : (
              <div>
                {shownSteps.map((step, index) => (
                  <div key={`${step.id}-${index}`}>
                    <StepRow
                      step={step}
                      active={index === currentIndex}
                      waiting={step.type === "approval" && (phase === "awaiting" || phase === "rejected")}
                      isLast={index === combinedSteps.length - 1}
                    />
                    {index === mediaIndex && !completed ? <MediaGrid artifacts={artifacts} /> : null}
                  </div>
                ))}
              </div>
            )}

            {phase === "running" ? (
              <p className="flex items-center gap-2 text-[11px] text-cyan-700">
                <LoaderCircle className="h-3.5 w-3.5 animate-spin motion-reduce:animate-none" aria-hidden="true" />
                Agent 正在执行，结果会逐步出现
              </p>
            ) : null}

            {approval?.required && (phase === "awaiting" || phase === "rejected") ? (
              <ApprovalCard
                approval={approval}
                rejected={phase === "rejected"}
                onApprove={() => onDecision(message.id, run, "approve")}
                onReject={() => onDecision(message.id, run, "reject")}
              />
            ) : null}

            {completed ? <CompletionCard run={run} needsApproval={Boolean(approval?.required)} autoApproved={message.autoApproved} /> : null}
            {completed ? <RunResults run={run} /> : null}
            {completed && hasMedia ? (
              <div>
                <p className="mb-1.5 text-[11px] font-medium text-slate-500">本次生成素材</p>
                <MediaGrid artifacts={artifacts} />
              </div>
            ) : null}
          </>
        ) : null}
      </div>
    </div>
  );
}

/** 意图识别阶段的占位反馈。 */
function ThinkingCard() {
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
      <div className="flex items-center gap-2 text-sm font-medium text-slate-700">
        <span className="flex items-center gap-1" aria-hidden="true">
          {[0, 1, 2].map((index) => (
            <span
              key={index}
              className="copilot-dot h-1.5 w-1.5 rounded-full bg-cyan-500"
              style={{ animationDelay: `${index * 0.15}s` }}
            />
          ))}
        </span>
        正在识别意图并从受控工作流中选择…
      </div>
      <div className="mt-3 space-y-2" aria-hidden="true">
        <div className="copilot-shimmer h-2.5 w-4/5 rounded-full bg-slate-100" />
        <div className="copilot-shimmer h-2.5 w-3/5 rounded-full bg-slate-100" />
      </div>
    </div>
  );
}

/** 运行已返回但步骤尚未揭示时的骨架。 */
function ShimmerCard() {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex items-center gap-2 text-sm font-medium text-slate-600">
        <LoaderCircle className="h-4 w-4 animate-spin text-cyan-600 motion-reduce:animate-none" aria-hidden="true" />
        正在调度 Agent…
      </div>
      <div className="mt-3 space-y-2" aria-hidden="true">
        <div className="copilot-shimmer h-2.5 w-full rounded-full bg-slate-100" />
        <div className="copilot-shimmer h-2.5 w-4/5 rounded-full bg-slate-100" />
        <div className="copilot-shimmer h-2.5 w-3/5 rounded-full bg-slate-100" />
      </div>
    </div>
  );
}

/** 路由结果条：工作流、版本、置信度与选择理由。 */
function RouteBar({ run }: { run: CopilotRun }) {
  return (
    <div className="rounded-xl border border-cyan-100 bg-cyan-50/60 px-4 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-950">
          <GitBranch className="h-4 w-4 text-cyan-700" aria-hidden="true" />
          {run.route.workflow_title}
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
          <span className="rounded-md bg-white/70 px-1.5 py-0.5 text-slate-600">v{run.route.workflow_version}</span>
          <span className="rounded-md bg-white/70 px-1.5 py-0.5 text-slate-600">
            置信度 {Math.round(run.route.confidence * 100)}%
          </span>
          <span className={`rounded-md border px-1.5 py-0.5 font-semibold ${riskChip(run.route.risk_level)}`}>
            {run.route.risk_level}
          </span>
        </div>
      </div>
      <p className="mt-1.5 text-xs leading-5 text-slate-600">{run.route.reason}</p>
    </div>
  );
}

/** 单个执行步骤，包含状态、工具、耗时与 chips。 */
function StepRow({
  step,
  active,
  waiting,
  isLast,
}: {
  step: CopilotStep;
  active: boolean;
  waiting: boolean;
  isLast: boolean;
}) {
  const Icon = STEP_ICONS[step.type] ?? Cpu;
  const failed = step.status === "failed";
  return (
    <div data-testid="copilot-step" className="relative flex gap-3 pb-3">
      {!isLast ? (
        <span className="absolute bottom-0 left-[13px] top-7 w-px bg-slate-200" aria-hidden="true" />
      ) : null}
      <div
        className={`relative z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border ${
          failed
            ? "border-rose-200 bg-rose-50 text-rose-600"
            : active
              ? "copilot-pulse-ring border-cyan-300 bg-cyan-50 text-cyan-700"
              : waiting
                ? "border-amber-200 bg-amber-50 text-amber-700"
                : "border-emerald-200 bg-emerald-50 text-emerald-700"
        }`}
      >
        {failed ? (
          <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
        ) : active ? (
          <LoaderCircle className="h-3.5 w-3.5 animate-spin motion-reduce:animate-none" aria-hidden="true" />
        ) : waiting ? (
          <Clock3 className="h-3.5 w-3.5" aria-hidden="true" />
        ) : (
          <Check className="h-3.5 w-3.5" aria-hidden="true" />
        )}
      </div>
      <div
        className={`min-w-0 flex-1 rounded-xl border px-3 py-2.5 ${
          active ? "border-cyan-200 bg-cyan-50/50 shadow-sm" : "border-slate-200 bg-white"
        }`}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex min-w-0 items-center gap-1.5">
            <Icon className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
            <p className="truncate text-xs font-semibold text-slate-900">{step.title}</p>
          </div>
          <span className="shrink-0 text-[10px] tabular-nums text-slate-400">{formatDuration(step.duration_ms)}</span>
        </div>
        <p className="mt-1 text-[11px] leading-5 text-slate-500">{step.detail}</p>
        {step.chips.length > 0 || step.tool ? (
          <div className="mt-1.5 flex flex-wrap items-center gap-1">
            {step.chips.map((chip) => (
              <span key={chip} className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                {chip}
              </span>
            ))}
            {step.tool ? <span className="font-mono text-[10px] text-slate-400">{step.tool}</span> : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}

/** 图片与视频结果，仅在 media 步骤后渲染。 */
function MediaGrid({ artifacts }: { artifacts: CopilotArtifacts }) {
  const images = artifacts.images ?? [];
  const videos = artifacts.videos ?? [];
  if (images.length === 0 && videos.length === 0) return null;
  return (
    <div
      data-testid="result-media"
      aria-label="本次生成素材"
      className="mb-4 flex gap-2 overflow-x-auto pb-1"
    >
      {images.map((image) => (
        <figure
          key={`${image.url}-${image.title}`}
          className="w-36 shrink-0 overflow-hidden rounded-xl border border-slate-200 bg-white"
        >
          {/* 演示素材来自后端静态目录，使用原生 img 避免额外域名配置。 */}
          <img
            src={mediaUrl(image.url)}
            alt={image.title}
            loading="lazy"
            className="aspect-square w-full object-cover"
          />
          <figcaption className="px-2 py-1.5">
            <p className="truncate text-[10px] font-medium text-slate-700">{image.title}</p>
            <p className="text-[9px] text-slate-400">{image.meta}</p>
          </figcaption>
        </figure>
      ))}
      {videos.map((video) => (
        <figure
          key={`${video.url}-${video.title}`}
          className="w-64 shrink-0 overflow-hidden rounded-xl border border-slate-200 bg-white"
        >
          <video
            src={mediaUrl(video.url)}
            controls
            playsInline
            preload="metadata"
            title={video.title}
            className="aspect-video w-full bg-slate-950"
          />
          <figcaption className="px-2 py-1.5">
            <p className="truncate text-[10px] font-medium text-slate-700">{video.title}</p>
            <p className="text-[9px] text-slate-400">{video.meta}</p>
          </figcaption>
        </figure>
      ))}
    </div>
  );
}

/** 人工审批闸门：等待时给出批准/驳回，驳回后保留明确的未写入提示。 */
function ApprovalCard({
  approval,
  rejected,
  onApprove,
  onReject,
}: {
  approval: CopilotApproval;
  rejected: boolean;
  onApprove: () => void;
  onReject: () => void;
}) {
  if (rejected) {
    return (
      <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-700">
          <XCircle className="h-4 w-4" aria-hidden="true" />
          已驳回，未写入任何业务对象
        </div>
        <p className="mt-1.5 text-xs leading-5 text-slate-500">本次结果仅保留在对话中，可重新发起任务。</p>
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-start gap-2">
          <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-amber-100 text-amber-700">
            <ShieldCheck className="h-4 w-4" aria-hidden="true" />
          </span>
          <div>
            <p className="text-sm font-semibold text-amber-950">{approval.title}</p>
            <p className="mt-0.5 text-[11px] text-amber-700">有效期 {approval.expires_in}</p>
          </div>
        </div>
        <span className={`rounded-md border px-1.5 py-0.5 text-[10px] font-semibold ${riskChip(approval.risk_level)}`}>
          {approval.risk_level}
        </span>
      </div>
      <p className="mt-2 text-xs leading-5 text-amber-900/80">{approval.summary}</p>
      {approval.changes.length > 0 ? (
        <div className="mt-2.5 space-y-1">
          {approval.changes.map((change) => (
            <div
              key={`${change.label}-${change.value}`}
              className="flex items-center justify-between gap-3 rounded-lg bg-white/70 px-2.5 py-1.5 text-[11px]"
            >
              <span className="text-amber-700">{change.label}</span>
              <span className="text-right font-medium text-amber-950">{change.value}</span>
            </div>
          ))}
        </div>
      ) : null}
      <div className="mt-3 flex flex-wrap gap-2">
        <button
          type="button"
          onClick={onApprove}
          aria-label="批准并写入业务对象"
          data-testid="approval-approve"
          className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-emerald-700 px-3 text-xs font-medium text-white hover:bg-emerald-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500 focus-visible:ring-offset-2"
        >
          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
          批准并写入
        </button>
        <button
          type="button"
          onClick={onReject}
          aria-label="驳回本次写入"
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-amber-300 bg-white px-3 text-xs font-medium text-amber-900 hover:bg-amber-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-500 focus-visible:ring-offset-2"
        >
          <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
          驳回
        </button>
      </div>
    </div>
  );
}

/** 完成卡片：summary 与下一步动作。 */
function CompletionCard({ run, needsApproval, autoApproved }: { run: CopilotRun; needsApproval: boolean; autoApproved: boolean }) {
  // 审批通过后，后端 summary 仍带着“等待确认”的时态；在完成卡里改成已写入，避免现场语义矛盾。
  const summary = needsApproval
    ? run.summary
        .replace("等待你确认后写入正式业务对象", "已写入正式业务对象")
        .replace("等待审批后创建实验", "审批已通过，实验已创建")
    : run.summary;
  return (
    <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 copilot-pop">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-2 text-sm font-semibold text-emerald-800">
          <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
          {needsApproval ? "审批通过，任务完成" : "任务完成"}
        </p>
        <span className="flex items-center gap-1.5">
          {autoApproved ? (
            <span className="rounded-full border border-emerald-300 bg-white px-2 py-0.5 text-[10px] font-medium text-emerald-700">
              自动批准
            </span>
          ) : null}
          <span className="rounded-full bg-white/70 px-2 py-0.5 text-[10px] text-emerald-700">全部步骤已执行</span>
        </span>
      </div>
      <p className="mt-2 text-sm leading-6 text-emerald-950/85">{summary}</p>
      {run.actions.length > 0 ? (
        <ul className="mt-2.5 space-y-1">
          {run.actions.map((action) => (
            <li key={action} className="flex items-start gap-2 text-xs leading-5 text-emerald-900">
              <Check className="mt-1 h-3 w-3 shrink-0" aria-hidden="true" />
              {action}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/** 结果区：交付物、指标、洞察、质量与用量。 */
function RunResults({ run }: { run: CopilotRun }) {
  const deliverables = run.artifacts?.deliverables ?? [];
  const metrics = run.metrics ?? [];
  const insights = run.insights ?? [];
  return (
    <div className="space-y-2.5 copilot-pop">
      {deliverables.length > 0 ? (
        <div className="flex flex-wrap gap-1.5">
          {deliverables.map((item) => {
            const tone = TONES[toneOf(item.tone)];
            return (
              <span key={item.label} className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[10px] font-medium ${tone.chip}`}>
                <BadgeCheck className="h-3 w-3" aria-hidden="true" />
                {item.label} · {item.count}
              </span>
            );
          })}
        </div>
      ) : null}

      {metrics.length > 0 ? (
        <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
          {metrics.slice(0, 4).map((metric) => {
            const tone = TONES[toneOf(metric.tone)];
            return (
              <div key={metric.label} className="rounded-xl border border-slate-200 bg-white p-3">
                <p className="text-[11px] text-slate-500">{metric.label}</p>
                <p className={`mt-1 text-xl font-semibold ${tone.text}`}>{metric.value}</p>
                <p className="mt-0.5 text-[10px] text-slate-400">{metric.delta}</p>
              </div>
            );
          })}
        </div>
      ) : null}

      {insights.length > 0 ? (
        <div className="grid gap-2 md:grid-cols-3">
          {insights.slice(0, 3).map((insight) => {
            const Icon = INSIGHT_ICONS[insight.icon] ?? Sparkles;
            const tone = TONES[toneOf(insight.tone)];
            return (
              <div key={insight.title} className="rounded-xl border border-slate-200 bg-white p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className={`flex h-7 w-7 items-center justify-center rounded-lg ${tone.icon}`}>
                    <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                  </span>
                  <span className={`rounded-md border px-1.5 py-0.5 text-[10px] font-medium ${tone.chip}`}>
                    {insight.badge}
                  </span>
                </div>
                <p className="mt-2 text-xs font-semibold text-slate-900">{insight.title}</p>
                <p className="mt-1 text-[11px] leading-5 text-slate-500">{insight.detail}</p>
              </div>
            );
          })}
        </div>
      ) : null}

      {run.quality ? (
        <div className="grid gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 sm:grid-cols-[1fr_auto] sm:items-center">
          <QualityBlock score={run.quality.score} checks={run.quality.checks} />
          <UsageBlock usage={run.usage} />
        </div>
      ) : null}
    </div>
  );
}

/** 质量分环形进度与通过项。 */
function QualityBlock({ score, checks }: { score: number; checks: Array<{ label: string; passed: boolean }> }) {
  const safeScore = clamp(Math.round(score), 0, 100);
  return (
    <div className="flex items-center gap-3">
      <div className="relative h-14 w-14 shrink-0">
        <svg viewBox="0 0 36 36" className="h-14 w-14 -rotate-90" aria-hidden="true">
          <circle cx="18" cy="18" r="15.5" fill="none" stroke="#e2e8f0" strokeWidth="3" />
          <circle
            cx="18"
            cy="18"
            r="15.5"
            fill="none"
            stroke="#14b8a6"
            strokeWidth="3"
            strokeLinecap="round"
            strokeDasharray={`${safeScore} ${100 - safeScore}`}
            pathLength={100}
          />
        </svg>
        <span className="absolute inset-0 flex items-center justify-center text-sm font-semibold text-slate-900">
          {safeScore}
        </span>
      </div>
      <div className="min-w-0">
        <p className="flex items-center gap-1.5 text-xs font-semibold text-slate-700">
          <Gauge className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
          质量校验
        </p>
        <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1">
          {checks.map((check) => (
            <span key={check.label} className={`inline-flex items-center gap-1 text-[10px] ${check.passed ? "text-emerald-700" : "text-rose-700"}`}>
              {check.passed ? <Check className="h-3 w-3" aria-hidden="true" /> : <XCircle className="h-3 w-3" aria-hidden="true" />}
              {check.label}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}

/** 用量信息，保持小字展示。 */
function UsageBlock({ usage }: { usage: CopilotUsage }) {
  return (
    <div className="grid grid-cols-3 gap-3 text-left sm:text-right">
      <div>
        <p className="text-[10px] text-slate-400">Token</p>
        <p className="text-[11px] font-semibold text-slate-700">{usage.tokens.toLocaleString("zh-CN")}</p>
      </div>
      <div>
        <p className="text-[10px] text-slate-400">耗时</p>
        <p className="text-[11px] font-semibold text-slate-700">{(usage.latency_ms / 1000).toFixed(1)}s</p>
      </div>
      <div>
        <p className="text-[10px] text-slate-400">成本</p>
        <p className="text-[11px] font-semibold text-slate-700">{usage.cost}</p>
      </div>
    </div>
  );
}

/** 失败卡片。 */
function ErrorCard({ message }: { message: string }) {
  return (
    <div className="rounded-xl border border-rose-200 bg-rose-50 p-4">
      <p className="flex items-center gap-2 text-sm font-semibold text-rose-800">
        <XCircle className="h-4 w-4" aria-hidden="true" />
        执行失败
      </p>
      <p className="mt-1.5 text-xs leading-5 text-rose-700">{message}</p>
      <p className="mt-1 text-[11px] text-rose-500">请确认演示服务已启动，或点击左侧指令重新发起。</p>
    </div>
  );
}
