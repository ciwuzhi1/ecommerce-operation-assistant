import { NextResponse } from "next/server";

import { API_BASE_URL } from "@/lib/api";
import { extractAgentErrorCode } from "@/lib/agent-error";
import { workspaceAuthHeaders } from "@/lib/session";

type RouteContext = { params: Promise<{ taskId: string }> };

/** 处理Agent/任务/取消请求：读取表单和路径参数，调用后端 API，并按结果重定向回任务中心。 */
export async function POST(request: Request, context: RouteContext) {
  const { taskId } = await context.params;
  const formData = await request.formData();
  const workspaceId = Number(formData.get("workspace_id"));
  const valid = Number.isInteger(workspaceId) && workspaceId > 0 && /^\d+$/.test(taskId);
  let result = "failed";
  if (valid) {
    const response = await fetch(
      `${API_BASE_URL}/api/v1/workspaces/${workspaceId}/agent/tasks/${taskId}/cancel`,
      { method: "POST", headers: await workspaceAuthHeaders(workspaceId) },
    );
    result = response.ok ? "cancelled" : await extractAgentErrorCode(response);
  }
  // 用相对 Location 而不是 new URL("/agent", request.url)：开发/容器环境里
  // request.url 的 host 可能是 localhost，绝对跳转会把 127.0.0.1 的会话 Cookie 丢掉。
  const params = new URLSearchParams();
  if (valid) params.set("workspace", String(workspaceId));
  params.set("result", result);
  return new NextResponse(null, {
    status: 303,
    headers: { Location: `/agent?${params.toString()}#task-center` },
  });
}
