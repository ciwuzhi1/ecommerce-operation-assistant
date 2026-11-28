import {
  Boxes,
  CheckCircle2,
  Cpu,
  GitBranch,
  ImageIcon,
  LayoutDashboard,
  Package,
  Palette,
  Radar,
  Rocket,
  ScanLine,
  ShieldCheck,
  Sparkles,
  Store,
  Target,
  TrendingUp,
  TriangleAlert,
} from "lucide-react";

import type { CopilotArtifacts, CopilotRun, CopilotStep, CopilotTone } from "./types";

/** 指挥中心前端共享的展示常量与状态类型。 */

export type IconType = typeof Sparkles;
export type Phase = "thinking" | "running" | "awaiting" | "approved" | "rejected" | "done" | "error";
export type Decision = "approve" | "reject";

export type UserMessage = { id: string; role: "user"; text: string };
export type AssistantMessage = {
  id: string;
  role: "assistant";
  phase: Phase;
  run: CopilotRun | null;
  visibleSteps: number;
  appendedSteps: CopilotStep[];
  autoApproved: boolean;
  error?: string;
};
export type ChatMessage = UserMessage | AssistantMessage;

// 云服务器单端口部署时留空，媒体走同源 /uploads 代理；本地开发可指向 API 端口。
const MEDIA_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "";
const TONE_KEYS: CopilotTone[] = ["cyan", "emerald", "amber", "rose", "violet", "sky", "slate"];

export const TONES: Record<CopilotTone, { chip: string; icon: string; text: string }> = {
  cyan: { chip: "border-cyan-200 bg-cyan-50 text-cyan-700", icon: "bg-cyan-100 text-cyan-700", text: "text-cyan-700" },
  emerald: { chip: "border-emerald-200 bg-emerald-50 text-emerald-700", icon: "bg-emerald-100 text-emerald-700", text: "text-emerald-700" },
  amber: { chip: "border-amber-200 bg-amber-50 text-amber-800", icon: "bg-amber-100 text-amber-800", text: "text-amber-700" },
  rose: { chip: "border-rose-200 bg-rose-50 text-rose-700", icon: "bg-rose-100 text-rose-700", text: "text-rose-700" },
  violet: { chip: "border-violet-200 bg-violet-50 text-violet-700", icon: "bg-violet-100 text-violet-700", text: "text-violet-700" },
  sky: { chip: "border-sky-200 bg-sky-50 text-sky-700", icon: "bg-sky-100 text-sky-700", text: "text-sky-700" },
  slate: { chip: "border-slate-200 bg-slate-50 text-slate-600", icon: "bg-slate-100 text-slate-600", text: "text-slate-600" },
};

export const RISK_CHIPS: Record<string, string> = {
  R0: "border-sky-200 bg-sky-50 text-sky-700",
  R1: "border-emerald-200 bg-emerald-50 text-emerald-700",
  R2: "border-amber-200 bg-amber-50 text-amber-800",
  R3: "border-rose-200 bg-rose-50 text-rose-700",
};

export const RISK_DARK: Record<string, string> = {
  R0: "border-sky-400/20 bg-sky-400/10 text-sky-300",
  R1: "border-emerald-400/20 bg-emerald-400/10 text-emerald-300",
  R2: "border-amber-400/20 bg-amber-400/10 text-amber-300",
  R3: "border-rose-400/20 bg-rose-400/10 text-rose-300",
};

export const PRESET_ICONS: Record<string, IconType> = {
  scan: ScanLine,
  scanline: ScanLine,
  palette: Palette,
  creative: Palette,
  package: Package,
  inventory: Package,
  boxes: Boxes,
  growth: TrendingUp,
  trending: TrendingUp,
  rocket: Rocket,
  layout: LayoutDashboard,
  dashboard: LayoutDashboard,
  competitor: Radar,
  radar: Radar,
  store: Store,
  storefront: Store,
};

export const INSIGHT_ICONS: Record<string, IconType> = {
  trending: TrendingUp,
  target: Target,
  alert: TriangleAlert,
  warning: TriangleAlert,
  package: Package,
  sparkles: Sparkles,
  radar: Radar,
};

export const STEP_ICONS: Record<string, IconType> = {
  route: GitBranch,
  agent: Cpu,
  media: ImageIcon,
  quality: ShieldCheck,
  approval: ShieldCheck,
  complete: CheckCircle2,
};

export const PHASE_LABELS: Record<Phase, string> = {
  thinking: "意图识别中",
  running: "Agent 执行中",
  awaiting: "等待审批",
  approved: "已写入",
  rejected: "已驳回",
  done: "已完成",
  error: "执行失败",
};

export const PHASE_CHIPS: Record<Phase, string> = {
  thinking: "border-cyan-200 bg-cyan-50 text-cyan-700",
  running: "border-cyan-200 bg-cyan-50 text-cyan-700",
  awaiting: "border-amber-200 bg-amber-50 text-amber-800",
  approved: "border-emerald-200 bg-emerald-50 text-emerald-700",
  rejected: "border-slate-200 bg-slate-100 text-slate-600",
  done: "border-emerald-200 bg-emerald-50 text-emerald-700",
  error: "border-rose-200 bg-rose-50 text-rose-700",
};

export const EMPTY_ARTIFACTS: CopilotArtifacts = { images: [], videos: [], deliverables: [] };

export function toneOf(value: string | undefined): CopilotTone {
  return value && (TONE_KEYS as string[]).includes(value) ? (value as CopilotTone) : "cyan";
}

export function riskChip(risk: string): string {
  return RISK_CHIPS[risk] ?? "border-slate-200 bg-slate-50 text-slate-600";
}

export function mediaUrl(path: string): string {
  if (/^https?:\/\//.test(path)) return path;
  return `${MEDIA_BASE_URL}${path.startsWith("/") ? "" : "/"}${path}`;
}

export function formatDuration(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} 秒` : `${Math.max(0, Math.round(ms))} 毫秒`;
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}
