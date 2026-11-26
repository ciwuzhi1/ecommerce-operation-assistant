import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";

import { API_BASE_URL } from "@/lib/api";
import { authHeaders } from "@/lib/session";

/** 处理模型设置/users/创建请求：读取表单和路径参数，调用后端 API，并按结果响应或重定向。 */
export async function POST(request: Request) {
  const formData = await request.formData();
  const response = await fetch(`${API_BASE_URL}/api/v1/users`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(await authHeaders()) },
    body: JSON.stringify({
      email: formData.get("email")?.toString() ?? "",
      display_name: formData.get("display_name")?.toString() ?? "",
      role: formData.get("role")?.toString() ?? "operator",
      status: "active",
      password: formData.get("password")?.toString() || null,
    }),
  });

  const reason = response.ok ? "" : await failureReason(response);
  revalidatePath("/settings");
  const params = new URLSearchParams({ user: response.ok ? "created" : "failed" });
  if (reason) {
    params.set("user_reason", reason);
  }
  redirect(`/settings?${params.toString()}#user-create-status`);
}

/** 读取后端错误体里的 detail，截断到 200 字符，供页面直接展示可定位的原因。 */
async function failureReason(response: Response): Promise<string> {
  try {
    const payload = (await response.json()) as { detail?: unknown };
    if (typeof payload?.detail === "string") {
      return payload.detail.trim().slice(0, 200);
    }
  } catch {
    // 非 JSON 错误页不阻塞流程，页面会退回到通用提示。
  }
  return "";
}

