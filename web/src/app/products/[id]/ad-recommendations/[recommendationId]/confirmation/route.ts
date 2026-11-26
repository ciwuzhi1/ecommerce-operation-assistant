import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { NextRequest } from "next/server";

import { API_BASE_URL } from "@/lib/api";
import { authHeaders } from "@/lib/session";

/** 处理商品/投放建议/确认请求：读取表单和路径参数，调用后端 API，并按结果响应或重定向。 */
export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ id: string; recommendationId: string }> },
) {
  const { id, recommendationId } = await params;
  const formData = await request.formData();
  const body = {
    confirmation_status: value(formData, "confirmation_status"),
    confirmation_note: value(formData, "confirmation_note") || null,
  };

  // 这里仅转发人工确认结论，不携带任何广告平台预算或投放执行参数。
  const response = await fetch(
    `${API_BASE_URL}/api/v1/products/${id}/ad-recommendations/${recommendationId}/confirmation`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json", ...(await authHeaders()) },
      body: JSON.stringify(body),
    },
  );

  revalidatePath(`/products/${id}`);

  // 失败必须回显原因：之前只重定向不回传，权限不足或参数错误时页面看起来「什么都没发生」。
  if (!response.ok) {
    const reason = await failureReason(response);
    const failed = new URLSearchParams({ tab: "ads", adConfirm: "error" });
    if (reason) {
      failed.set("adReason", reason);
    }
    redirect(`/products/${id}?${failed.toString()}#ad-confirm-status`);
  }

  redirect(`/products/${id}?tab=ads&adConfirm=ok#ad-confirm-status`);
}

/** 读取后端错误体里的 detail，截断到 160 字符，供页面展示可定位的原因。 */
async function failureReason(response: Response): Promise<string> {
  try {
    const payload = (await response.json()) as { detail?: unknown };
    if (typeof payload?.detail === "string") {
      return payload.detail.trim().slice(0, 160);
    }
  } catch {
    // 非 JSON 错误页不阻塞流程，页面会退回到通用提示。
  }
  return "";
}

/** 值，把不可信表单或 JSON 值转换为页面逻辑可安全使用的类型。 */
function value(formData: FormData, name: string) {
  return String(formData.get(name) ?? "").trim();
}
