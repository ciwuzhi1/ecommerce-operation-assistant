import { redirect } from "next/navigation";

import { API_BASE_URL } from "@/lib/api";
import { authHeaders } from "@/lib/session";

type RouteContext = {
  params: Promise<{ id: string }>;
};

/** 成片时长允许范围（秒）。旧模型仅支持 6/10 秒，新模型可覆盖 4–15 秒。 */
const MIN_DURATION_SECONDS = 4;
const MAX_DURATION_SECONDS = 15;
const DEFAULT_DURATION_SECONDS = 10;

/** 把表单里的时长解析成整数，非法值回落默认值，并夹到允许范围。 */
function parseDurationSeconds(rawValue: FormDataEntryValue | null): number {
  const parsed = Number.parseInt(String(rawValue ?? ""), 10);
  if (!Number.isFinite(parsed)) {
    return DEFAULT_DURATION_SECONDS;
  }
  return Math.min(MAX_DURATION_SECONDS, Math.max(MIN_DURATION_SECONDS, parsed));
}

/** 处理商品/创意plans/视频scripts/生成请求：读取表单和路径参数，调用后端 API，并按结果响应或重定向。 */
export async function POST(request: Request, context: RouteContext) {
  const { id } = await context.params;
  const formData = await request.formData();
  const durationSeconds = parseDurationSeconds(formData.get("duration_seconds"));

  const response = await fetch(`${API_BASE_URL}/api/v1/products/${id}/creative-plans/video-scripts/generate`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(await authHeaders()),
    },
    body: JSON.stringify({ duration_seconds: durationSeconds }),
  });

  if (!response.ok) {
    redirect(`/products/${id}?tab=video&videoScripts=failed`);
  }

  redirect(`/products/${id}?tab=video&videoScripts=generated`);
}
