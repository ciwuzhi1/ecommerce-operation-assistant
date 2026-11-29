"use client";

import { Bot, ChevronRight, Clock3, Home, LoaderCircle, Play, Send, Sparkles } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { AssistantTurn } from "./CopilotChat";
import { OrchestrationPanel } from "./CopilotOrchestration";
import type { CopilotPreset, CopilotPresetBundle, CopilotRun, CopilotStep } from "./types";
import {
  PRESET_ICONS,
  riskChip,
  TONES,
  toneOf,
  type AssistantMessage,
  type ChatMessage,
  type Decision,
  type UserMessage,
} from "./ui";

const MAX_REVEAL_MS = 8000;
const AUTO_APPROVE_DELAY_MS = 1200;

type SendOptions = { presetId?: string; productId?: number | null; autoApprove?: boolean };

/** 指挥中心主界面：负责对话、运行揭示与审批闸门的唯一状态源。 */
export default function CopilotConsole({ bundle }: { bundle: CopilotPresetBundle }) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [running, setRunning] = useState(false);
  const runningRef = useRef(false);
  const mountedRef = useRef(true);
  const idRef = useRef(0);
  const resolvedApprovals = useRef(new Set<string>());
  const timersRef = useRef<number[]>([]);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    mountedRef.current = true;
    const timers = timersRef.current;
    return () => {
      mountedRef.current = false;
      for (const timer of timers) window.clearTimeout(timer);
    };
  }, []);

  const activeAssistant = getActiveAssistant(messages);
  const activePhase = activeAssistant?.phase ?? null;

  useEffect(() => {
    const element = scrollRef.current;
    if (!element) return;
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    element.scrollTo({ top: element.scrollHeight, behavior: reduceMotion ? "auto" : "smooth" });
  }, [messages]);

  const nextId = () => {
    idRef.current += 1;
    return `copilot-${Date.now()}-${idRef.current}`;
  };

  const setBusy = (value: boolean) => {
    runningRef.current = value;
    setRunning(value);
  };

  const updateAssistant = (id: string, update: Partial<AssistantMessage>) => {
    setMessages((previous) =>
      previous.map((message) =>
        message.role === "assistant" && message.id === id ? { ...message, ...update } : message,
      ),
    );
  };

  const decide = (id: string, run: CopilotRun, decision: Decision, auto = false) => {
    if (resolvedApprovals.current.has(id)) return;
    resolvedApprovals.current.add(id);
    if (decision === "reject") {
      updateAssistant(id, { phase: "rejected" });
      setBusy(false);
      return;
    }
    const approvalIndex = run.steps.findIndex((step) => step.type === "approval");
    const remaining = approvalIndex >= 0 ? run.steps.slice(approvalIndex + 1) : [];
    const appended = remaining.length === 0 ? [buildCompletionStep(run)] : [];
    updateAssistant(id, {
      phase: "approved",
      visibleSteps: run.steps.length + appended.length,
      appendedSteps: appended,
      autoApproved: auto,
    });
    setBusy(false);
  };

  const revealRun = async (run: CopilotRun, id: string, autoApprove: boolean) => {
    const approvalIndex = run.steps.findIndex((step) => step.type === "approval");
    const requiresApproval = Boolean(run.approval?.required && approvalIndex >= 0);
    const endIndex = requiresApproval ? approvalIndex : run.steps.length - 1;
    const plannedMs = run.steps
      .slice(0, endIndex + 1)
      .reduce((total, step) => total + clampDuration(step.duration_ms), 0);
    const scale = plannedMs > MAX_REVEAL_MS ? MAX_REVEAL_MS / plannedMs : 1;

    for (let index = 0; index <= endIndex; index += 1) {
      if (!mountedRef.current) return;
      updateAssistant(id, { visibleSteps: index + 1 });
      const delay = Math.max(340, Math.round(clampDuration(run.steps[index].duration_ms) * scale));
      await sleep(delay);
    }
    if (!mountedRef.current) return;

    if (requiresApproval) {
      updateAssistant(id, { phase: "awaiting", visibleSteps: approvalIndex + 1 });
      if (autoApprove) {
        const timer = window.setTimeout(() => decide(id, run, "approve", true), AUTO_APPROVE_DELAY_MS);
        timersRef.current.push(timer);
      }
      return;
    }
    updateAssistant(id, { phase: "done", visibleSteps: run.steps.length });
    setBusy(false);
  };

  const sendPrompt = async (text: string, options: SendOptions = {}) => {
    const trimmed = text.trim();
    if (!trimmed || runningRef.current) return;

    const id = nextId();
    const userMessage: UserMessage = { id: `${id}-user`, role: "user", text: trimmed };
    const assistantMessage: AssistantMessage = {
      id,
      role: "assistant",
      phase: "thinking",
      run: null,
      visibleSteps: 0,
      appendedSteps: [],
      autoApproved: false,
    };
    setInput("");
    setBusy(true);
    setMessages((previous) => [...previous, userMessage, assistantMessage]);

    try {
      const response = await fetch("/copilot/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: trimmed,
          ...(options.presetId ? { preset_id: options.presetId } : {}),
          ...(typeof options.productId === "number" ? { product_id: options.productId } : {}),
        }),
      });
      if (!response.ok) {
        throw new Error(await readErrorResponse(response));
      }
      const run = (await response.json()) as CopilotRun;
      if (!mountedRef.current) return;
      updateAssistant(id, { run, phase: "running" });
      await revealRun(run, id, Boolean(options.autoApprove));
    } catch (error) {
      if (!mountedRef.current) return;
      updateAssistant(id, {
        phase: "error",
        error: error instanceof Error ? error.message : "演示服务暂不可用",
      });
      setBusy(false);
    }
  };

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void sendPrompt(input);
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void sendPrompt(input);
    }
  };

  const runPreset = (preset: CopilotPreset, autoApprove = false) => {
    void sendPrompt(preset.intent, {
      presetId: preset.id,
      productId: preset.product_id,
      autoApprove,
    });
  };

  const runAutoDemo = () => {
    // 一键演示必须包含人工闸门，优先选 R2 的商品诊断指令。
    const preset =
      bundle.presets.find((item) => item.id === "diagnosis-oat") ??
      bundle.presets.find((item) => item.risk_level === "R2") ??
      bundle.presets[0];
    if (preset) runPreset(preset, true);
  };

  const busyLabel =
    activePhase === "awaiting"
      ? "等待人工审批"
      : activePhase === "thinking"
        ? "意图识别中"
        : "Agent 正在执行";

  return (
    <main className="min-h-screen bg-[#f4f7fb] px-4 py-5 text-slate-950 sm:px-6 lg:px-8">
      <div className="mx-auto flex max-w-[1600px] flex-col gap-4">
        <ConsoleHeader bundle={bundle} running={running} onAutoDemo={runAutoDemo} />

        <div className="flex flex-col gap-4 xl:flex-row xl:items-start">
          <aside className="min-w-0 xl:sticky xl:top-6 xl:w-[280px] xl:shrink-0">
            <div className="rounded-2xl border border-slate-200 bg-white p-3 shadow-sm xl:max-h-[calc(100vh-170px)] xl:overflow-y-auto">
              <div className="flex items-center justify-between px-1 py-1.5">
                <div>
                  <h2 className="text-sm font-semibold text-slate-950">一键指令</h2>
                  <p className="mt-0.5 text-[10px] text-slate-400">点一下，等于说一句</p>
                </div>
                <span className="text-[11px] text-slate-400">{bundle.presets.length} 条</span>
              </div>
              <div className="mt-1 flex gap-2 overflow-x-auto pb-1 xl:flex-col xl:overflow-visible">
                {bundle.presets.map((preset) => (
                  <PresetCard
                    key={preset.id}
                    preset={preset}
                    disabled={running}
                    onSelect={() => runPreset(preset)}
                  />
                ))}
              </div>
            </div>
          </aside>

          <section className="flex min-w-0 flex-1 flex-col">
            <div className="flex h-[calc(100vh-210px)] min-h-[560px] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
              <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-3">
                <div className="flex items-center gap-2">
                  <span className={`h-2 w-2 rounded-full ${running ? "bg-cyan-500" : "bg-emerald-500"}`} aria-hidden="true" />
                  <h2 className="text-sm font-semibold text-slate-950">指挥对话</h2>
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-500">
                    {running ? "执行中" : "就绪"}
                  </span>
                </div>
                <span className="hidden text-[11px] text-slate-400 sm:inline">受控路由 · 逐步执行 · 人工闸门</span>
              </div>

              <div
                ref={scrollRef}
                aria-live="polite"
                aria-busy={running}
                className="flex-1 space-y-5 overflow-y-auto px-4 py-5 sm:px-6"
              >
                {messages.length === 0 ? (
                  <EmptyChat bundle={bundle} onPick={(preset) => runPreset(preset)} />
                ) : (
                  messages.map((message) =>
                    message.role === "user" ? (
                      <div key={message.id} className="flex justify-end copilot-fade-up">
                        <div
                          data-testid="user-message"
                          className="max-w-[85%] rounded-2xl rounded-br-md bg-slate-950 px-4 py-3 text-sm leading-6 text-white"
                        >
                          {message.text}
                        </div>
                      </div>
                    ) : (
                      <AssistantTurn key={message.id} message={message} onDecision={decide} />
                    ),
                  )
                )}
              </div>

              <form onSubmit={handleSubmit} className="sticky bottom-0 z-10 border-t border-slate-100 bg-white/95 p-3 backdrop-blur">
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-2 transition focus-within:border-cyan-400 focus-within:ring-4 focus-within:ring-cyan-100">
                  <textarea
                    value={input}
                    onChange={(event) => setInput(event.target.value)}
                    onKeyDown={handleKeyDown}
                    disabled={running}
                    rows={2}
                    aria-label="输入你的运营目标"
                    placeholder={running ? busyLabel : "例如：帮我看一下低糖燕麦饼干最近转化下滑的原因，并给出优化方案"}
                    className="max-h-32 min-h-11 w-full resize-none bg-transparent px-2 py-1.5 text-sm leading-6 text-slate-800 outline-none placeholder:text-slate-400 disabled:cursor-not-allowed"
                  />
                  <div className="flex items-center justify-between gap-3 px-1">
                    <p className="text-[11px] text-slate-400">
                      {running ? busyLabel : "Enter 发送 · Shift + Enter 换行"}
                    </p>
                    <button
                      type="submit"
                      disabled={running || !input.trim()}
                      aria-label="发送消息"
                      className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-cyan-700 px-3 text-xs font-medium text-white transition hover:bg-cyan-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:bg-slate-300"
                    >
                      {running ? <LoaderCircle className="h-3.5 w-3.5 animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Send className="h-3.5 w-3.5" aria-hidden="true" />}
                      {running ? "执行中" : "发送"}
                    </button>
                  </div>
                </div>
              </form>
            </div>
          </section>

          <aside className="hidden xl:block xl:w-[340px] xl:shrink-0">
            <OrchestrationPanel
              bundle={bundle}
              run={activeAssistant?.run ?? null}
              phase={activePhase}
              visibleSteps={activeAssistant?.visibleSteps ?? 0}
            />
          </aside>
        </div>
      </div>
    </main>
  );
}

/** 深色品牌头部：一句话定位、三项规模指标、一键演示与工作台入口。 */
function ConsoleHeader({
  bundle,
  running,
  onAutoDemo,
}: {
  bundle: CopilotPresetBundle;
  running: boolean;
  onAutoDemo: () => void;
}) {
  return (
    <header className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-slate-950 via-slate-900 to-slate-950 px-5 py-5 text-white shadow-xl shadow-slate-900/10 sm:px-6">
      <div className="pointer-events-none absolute -right-20 -top-24 h-64 w-64 rounded-full bg-cyan-500/20 blur-3xl" aria-hidden="true" />
      <div className="pointer-events-none absolute left-1/3 top-0 h-40 w-40 rounded-full bg-amber-400/10 blur-3xl" aria-hidden="true" />
      <div className="relative flex flex-col gap-5 xl:flex-row xl:items-center xl:justify-between">
        <div className="flex items-start gap-4">
          <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-gradient-to-br from-cyan-300 to-emerald-400 text-slate-950 shadow-lg shadow-cyan-500/20">
            <Sparkles className="h-6 w-6" aria-hidden="true" />
          </div>
          <div>
            <p className="text-[10px] font-medium uppercase tracking-[0.24em] text-cyan-300">
              Commerce Operations Copilot
            </p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">AI 运营指挥中心</h1>
            <p className="mt-1 text-sm text-slate-400">一句话，指挥一支 AI 运营团队</p>
          </div>
        </div>

        <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
          <div className="grid grid-cols-3 gap-2">
            <HeaderStat label="条工作流" value={bundle.stats.workflows} />
            <HeaderStat label="个专业 Agent" value={bundle.stats.agents} />
            <HeaderStat label="项工具" value={bundle.stats.tools} />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onAutoDemo}
              disabled={running}
              data-testid="one-click-demo"
              aria-label="一键演示：自动运行商品诊断指令并完成审批闭环"
              className="inline-flex h-9 items-center gap-2 rounded-lg bg-amber-400 px-3.5 text-sm font-semibold text-slate-950 transition hover:bg-amber-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-200 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950 disabled:cursor-not-allowed disabled:bg-slate-700 disabled:text-slate-400"
            >
              <Play className="h-4 w-4" aria-hidden="true" />
              一键演示
            </button>
            <Link
              href="/"
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-white/15 bg-white/5 px-3 text-sm font-medium text-slate-200 hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-300 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950"
            >
              <Home className="h-4 w-4" aria-hidden="true" />
              业务工作台
            </Link>
            <Link
              href="/agent"
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-white/15 bg-white/5 px-3 text-sm font-medium text-slate-200 hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-300 focus-visible:ring-offset-2 focus-visible:ring-offset-slate-950"
            >
              <Bot className="h-4 w-4" aria-hidden="true" />
              Agent 中心
            </Link>
          </div>
        </div>
      </div>
    </header>
  );
}

/** 头部统计块。 */
function HeaderStat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-xl border border-white/10 bg-white/5 px-3 py-2 text-center">
      <p className="text-lg font-semibold leading-6 text-white">{value}</p>
      <p className="text-[10px] text-slate-400">{label}</p>
    </div>
  );
}

/** 左侧指令卡片；移动端保持横向滑动。 */
function PresetCard({
  preset,
  disabled,
  onSelect,
}: {
  preset: CopilotPreset;
  disabled: boolean;
  onSelect: () => void;
}) {
  const Icon = PRESET_ICONS[preset.icon] ?? Sparkles;
  const tone = TONES[toneOf(preset.accent)];
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onSelect}
      aria-label={`运行演示指令：${preset.title}`}
      className="group w-[252px] shrink-0 rounded-xl border border-slate-200 bg-white p-2.5 text-left transition hover:-translate-y-0.5 hover:border-cyan-300 hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-45 disabled:hover:translate-y-0 disabled:hover:border-slate-200 disabled:hover:shadow-none xl:w-full"
    >
      <div className="flex items-start justify-between gap-2">
        <span className={`flex h-7 w-7 items-center justify-center rounded-lg ${tone.icon}`}>
          <Icon className="h-3.5 w-3.5" aria-hidden="true" />
        </span>
        <span className={`rounded-md border px-1.5 py-0.5 text-[10px] font-semibold ${riskChip(preset.risk_level)}`}>
          {preset.risk_level}
        </span>
      </div>
      <p className="mt-2 text-[13px] font-semibold leading-5 text-slate-950">{preset.title}</p>
      <p className="mt-0.5 line-clamp-1 text-[11px] leading-4 text-slate-500">{preset.subtitle}</p>
      <div className="mt-1.5 flex items-center justify-between text-[10px] text-slate-400">
        <span className="inline-flex items-center gap-1">
          <Clock3 className="h-3 w-3" aria-hidden="true" />
          {preset.eta}
        </span>
        <span className="inline-flex items-center gap-0.5 text-slate-500 group-hover:text-cyan-700">
          运行
          <ChevronRight className="h-3 w-3" aria-hidden="true" />
        </span>
      </div>
    </button>
  );
}

/** 空态引导，示例 chip 直接复用指令，不产生额外文案。 */
function EmptyChat({ bundle, onPick }: { bundle: CopilotPresetBundle; onPick: (preset: CopilotPreset) => void }) {
  return (
    <div className="flex min-h-full flex-col items-center justify-center py-10 text-center">
      <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-slate-950 text-cyan-300 shadow-lg shadow-slate-900/15">
        <Sparkles className="h-7 w-7" aria-hidden="true" />
      </div>
      <h2 className="mt-5 text-2xl font-semibold tracking-tight text-slate-950">告诉 Agent 你想达成什么</h2>
      <p className="mt-2 max-w-lg text-sm leading-6 text-slate-500">
        选一条指令，或直接说出你的目标。协调 Agent 只从已注册的 {bundle.stats.workflows} 条工作流中路由，每一步都可追踪、可审批。
      </p>
      <div className="mt-5 flex max-w-2xl flex-wrap justify-center gap-2">
        {bundle.presets.slice(0, 4).map((preset) => (
          <button
            key={preset.id}
            type="button"
            onClick={() => onPick(preset)}
            className="rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-600 transition hover:border-cyan-300 hover:text-cyan-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500 focus-visible:ring-offset-2"
          >
            {preset.subtitle}
          </button>
        ))}
      </div>
      <p className="mt-5 text-[11px] text-slate-400">不自由拼装高风险动作，所有写入都经过受控工作流与人工闸门。</p>
    </div>
  );
}

/** 找到最近一条带运行结果的助手消息，供右栏持续展示。 */
function getActiveAssistant(messages: ChatMessage[]): AssistantMessage | null {
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const message = messages[index];
    if (message.role === "assistant" && message.run) return message;
  }
  return null;
}

/** 批准后若后端没有追加完成步骤，则补一条可读的闭环步骤。 */
function buildCompletionStep(run: CopilotRun): CopilotStep {
  const nextId = Math.max(0, ...run.steps.map((step) => step.id)) + 1;
  return {
    id: nextId,
    type: "complete",
    agent_key: "coordinator",
    agent_name: "协调 Agent",
    title: "写入完成",
    detail: "人工审批已通过，结果已写入业务对象，任务闭环完成。",
    tool: "artifact.persist",
    risk_level: run.route.risk_level,
    duration_ms: 420,
    status: "completed",
    chips: ["审批通过", "结果已落地"],
  };
}

/** 从后端错误体中提取可读提示，非 JSON 时回退到状态码。 */
async function readErrorResponse(response: Response): Promise<string> {
  try {
    const data: unknown = await response.json();
    if (data && typeof data === "object") {
      const record = data as Record<string, unknown>;
      for (const key of ["detail", "message", "error"]) {
        const value = record[key];
        if (typeof value === "string" && value) return value;
      }
    }
  } catch {
    // 非 JSON 错误体使用状态码提示。
  }
  return `演示服务返回 ${response.status}`;
}

function clampDuration(ms: number): number {
  return Math.min(1100, Math.max(450, ms));
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}
