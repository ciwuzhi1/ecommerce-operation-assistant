import { Bot, RefreshCw, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { redirect } from "next/navigation";

import { API_BASE_URL } from "@/lib/api";
import { authHeaders, getAuthToken } from "@/lib/session";

import CopilotConsole from "./CopilotConsole";
import type { CopilotPresetBundle } from "./types";

export const dynamic = "force-dynamic";

/** AI 运营指挥中心入口；在服务端读取演示指令，失败时展示可恢复的错误页。 */
export default async function CopilotPage() {
  const token = await getAuthToken();
  if (!token) {
    redirect("/login");
  }

  const bundle = await loadPresetBundle();
  if (!bundle) {
    return <CopilotLoadError />;
  }

  return <CopilotConsole bundle={bundle} />;
}

/** 读取指令配置，并把后端不可用或结构异常统一收敛为 null。 */
async function loadPresetBundle(): Promise<CopilotPresetBundle | null> {
  try {
    const response = await fetch(`${API_BASE_URL}/api/v1/demo/copilot/presets`, {
      headers: await authHeaders(),
      cache: "no-store",
    });
    if (!response.ok) {
      return null;
    }
    return parsePresetBundle(await response.json());
  } catch {
    return null;
  }
}

/** 只放行页面真正需要的顶层结构，避免异常响应在渲染阶段造成白屏。 */
function parsePresetBundle(value: unknown): CopilotPresetBundle | null {
  if (!value || typeof value !== "object") {
    return null;
  }
  const candidate = value as Partial<CopilotPresetBundle>;
  if (
    !candidate.stats ||
    !Array.isArray(candidate.workflows) ||
    !Array.isArray(candidate.agents) ||
    !Array.isArray(candidate.presets)
  ) {
    return null;
  }
  return candidate as CopilotPresetBundle;
}

/** 指令服务不可用时的兜底页面，保留登录与重试两个恢复路径。 */
function CopilotLoadError() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-[#f4f7fb] px-5 py-10 text-slate-950">
      <section className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-8 text-center shadow-sm">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-rose-50 text-rose-600">
          <TriangleAlert className="h-6 w-6" aria-hidden="true" />
        </div>
        <h1 className="mt-5 text-xl font-semibold">演示服务暂不可用</h1>
        <p className="mt-2 text-sm leading-6 text-slate-500">
          暂时无法加载演示指令。请确认演示 API 已启动，或稍后重新进入指挥中心。
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-2">
          <Link
            href="/login"
            className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500 focus-visible:ring-offset-2"
          >
            <Bot className="h-4 w-4" aria-hidden="true" />
            返回登录
          </Link>
          <Link
            href="/copilot"
            className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-slate-950 px-4 text-sm font-medium text-white hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500 focus-visible:ring-offset-2"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            重试
          </Link>
        </div>
      </section>
    </main>
  );
}
