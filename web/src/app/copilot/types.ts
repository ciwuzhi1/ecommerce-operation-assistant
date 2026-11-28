/** AI 运营指挥中心相关的后端契约类型。 */

export type CopilotTone =
  | "cyan"
  | "emerald"
  | "amber"
  | "rose"
  | "violet"
  | "sky"
  | "slate";

export type CopilotStepType =
  | "route"
  | "agent"
  | "media"
  | "quality"
  | "approval"
  | "complete";

export type CopilotStepStatus =
  | "pending"
  | "running"
  | "completed"
  | "awaiting_approval"
  | "failed"
  | "skipped";

export type CopilotStats = {
  workflows: number;
  agents: number;
  tools: number;
  routes: number;
  assets: number;
};

export type CopilotWorkflow = {
  key: string;
  title: string;
  description: string;
  agents: string[];
  risk_level: string;
};

export type CopilotAgentInfo = {
  key: string;
  name: string;
  role: string;
  tools: string[];
};

export type CopilotPreset = {
  id: string;
  title: string;
  subtitle: string;
  intent: string;
  product_id: number | null;
  product_name: string;
  workflow_key: string;
  workflow_title: string;
  risk_level: string;
  icon: string;
  accent: string;
  eta: string;
  highlights: string[];
};

export type CopilotPresetBundle = {
  mode: string;
  stats: CopilotStats;
  workflows: CopilotWorkflow[];
  agents: CopilotAgentInfo[];
  presets: CopilotPreset[];
};

export type CopilotProduct = {
  id: number;
  name: string;
  price: string | null;
  category: string | null;
  store_name: string | null;
  image: string | null;
};

export type CopilotRoute = {
  workflow_key: string;
  workflow_title: string;
  workflow_version: string;
  confidence: number;
  reason: string;
  risk_level: string;
};

export type CopilotAgentState = {
  key: string;
  name: string;
  role: string;
  tools: string[];
  status: string;
};

export type CopilotStep = {
  id: number;
  type: CopilotStepType;
  agent_key: string;
  agent_name: string;
  title: string;
  detail: string;
  tool: string | null;
  risk_level: string;
  duration_ms: number;
  status: CopilotStepStatus;
  chips: string[];
};

export type CopilotApprovalChange = {
  label: string;
  value: string;
};

export type CopilotApproval = {
  required: boolean;
  risk_level: string;
  title: string;
  summary: string;
  expires_in: string;
  changes: CopilotApprovalChange[];
};

export type CopilotImageAsset = {
  url: string;
  title: string;
  meta: string;
};

export type CopilotVideoAsset = {
  url: string;
  title: string;
  meta: string;
};

export type CopilotDeliverable = {
  label: string;
  count: number;
  tone: string;
};

export type CopilotArtifacts = {
  images: CopilotImageAsset[];
  videos: CopilotVideoAsset[];
  deliverables: CopilotDeliverable[];
};

export type CopilotMetric = {
  label: string;
  value: string;
  delta: string;
  tone: string;
};

export type CopilotInsight = {
  title: string;
  detail: string;
  badge: string;
  tone: string;
  icon: string;
};

export type CopilotQualityCheck = {
  label: string;
  passed: boolean;
};

export type CopilotQuality = {
  score: number;
  checks: CopilotQualityCheck[];
};

export type CopilotUsage = {
  tokens: number;
  latency_ms: number;
  cost: string;
};

export type CopilotRun = {
  mode: string;
  run_id: number;
  message: string;
  intent: string;
  product: CopilotProduct | null;
  route: CopilotRoute;
  agents: CopilotAgentState[];
  steps: CopilotStep[];
  approval?: CopilotApproval | null;
  artifacts: CopilotArtifacts;
  metrics: CopilotMetric[];
  insights: CopilotInsight[];
  quality: CopilotQuality;
  usage: CopilotUsage;
  summary: string;
  actions: string[];
};

export type CopilotRunRequest = {
  message: string;
  preset_id?: string;
  product_id?: number;
};
