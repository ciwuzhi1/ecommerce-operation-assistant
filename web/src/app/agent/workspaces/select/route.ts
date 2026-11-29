import { cookies } from "next/headers";
import { NextResponse } from "next/server";

import { WORKSPACE_COOKIE_NAME } from "@/lib/session";

/** 处理Agent/Workspace/选择请求：把选中的 Workspace 写入会话 Cookie 并跳回 Agent 中心。 */
export async function POST(request: Request) {
  const formData = await request.formData();
  const workspaceId = Number(formData.get("workspace_id"));
  if (!Number.isInteger(workspaceId) || workspaceId <= 0) {
    return redirectRelative("/agent?result=failed");
  }
  const cookieStore = await cookies();
  cookieStore.set(WORKSPACE_COOKIE_NAME, String(workspaceId), {
    httpOnly: true,
    sameSite: "lax",
    path: "/",
  });
  return redirectRelative(`/agent?workspace=${workspaceId}`);
}

/** 用相对 Location 跳回 Agent 中心，避免 request.url 的 host 与浏览器地址不一致时丢会话 Cookie。 */
function redirectRelative(location: string) {
  return new NextResponse(null, { status: 303, headers: { Location: location } });
}
