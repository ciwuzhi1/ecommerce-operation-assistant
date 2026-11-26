import { redirect } from "next/navigation";
import { NextRequest } from "next/server";

import { API_BASE_URL } from "@/lib/api";
import { authHeaders } from "@/lib/session";

/** 保存结果锚点：与设置页提示容器的 id 保持一致，重定向后浏览器可直接滚到提示处。 */
const SAVE_STATUS_ANCHOR = "model-settings-save-status";
/** 失败原因回传上限，避免把长错误体或网关 HTML 塞进 URL。 */
const MAX_REASON_LENGTH = 200;

/** 处理模型设置/更新请求：读取表单和路径参数，调用后端 API，并按结果重定向回设置页。 */
export async function POST(request: NextRequest) {
  const formData = await request.formData();
  // 设置表单按 text/image/video 分组提交；空 API Key 由后端解释为「保持原密钥不变」。
  const body = {
    text: {
      base_url: value(formData, "text_base_url"),
      api_key: value(formData, "text_api_key"),
      model: value(formData, "text_model"),
    },
    image: {
      provider: value(formData, "image_provider"),
      base_url: value(formData, "image_base_url"),
      api_key: value(formData, "image_api_key"),
      model: value(formData, "image_model"),
      size: value(formData, "image_size"),
      workspace_id: value(formData, "image_workspace_id"),
      poll_interval_seconds: numberValue(formData, "image_poll_interval_seconds"),
      poll_max_attempts: numberValue(formData, "image_poll_max_attempts"),
    },
    video: {
      provider: value(formData, "video_provider"),
      base_url: value(formData, "video_base_url"),
      api_key: value(formData, "video_api_key"),
      model: value(formData, "video_model"),
      size: value(formData, "video_size"),
      duration: numberValue(formData, "video_duration"),
      workspace_id: value(formData, "video_workspace_id"),
      poll_interval_seconds: numberValue(formData, "video_poll_interval_seconds"),
      poll_max_attempts: numberValue(formData, "video_poll_max_attempts"),
    },
  };

  const result = await patchModelSettings(body);

  // 保存结果通过 URL 参数回显，页面重新服务端渲染后读取最新脱敏配置。
  // 失败时附带后端 detail，页面可直接展示可定位的失败原因；锚点让浏览器滚到提示处。
  if (result.ok) {
    redirect(`/settings?save=ok#${SAVE_STATUS_ANCHOR}`);
  }

  const reasonQuery = result.reason ? `&reason=${encodeURIComponent(result.reason)}` : "";
  redirect(`/settings?save=error${reasonQuery}#${SAVE_STATUS_ANCHOR}`);
}

/** 请求后端 PATCH 模型配置，并把非 2xx 响应压缩成可回传的失败原因。 */
async function patchModelSettings(body: unknown): Promise<SaveResult> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/v1/model-settings`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json", ...(await authHeaders()) },
      body: JSON.stringify(body),
    });
  } catch {
    // 后端未启动或网络不通时同样回显失败，避免路由直接 500。
    return { ok: false, reason: "无法连接后端 API 服务，请确认服务已启动" };
  }

  if (response.ok) {
    return { ok: true };
  }
  return { ok: false, reason: await failureReason(response) };
}

type SaveResult = { ok: true } | { ok: false; reason: string };

/** 读取 FastAPI 错误体里的 detail；兼容字符串、校验错误数组和非 JSON 错误页。 */
async function failureReason(response: Response): Promise<string> {
  let raw = "";
  try {
    raw = await response.text();
  } catch {
    return "";
  }
  if (!raw.trim()) {
    return "";
  }
  try {
    const parsed: unknown = JSON.parse(raw);
    return truncateReason(detailText(parsed));
  } catch {
    // 网关或反代返回 HTML 时退化为原始文本，仍比「未知错误」更有助于定位。
    return truncateReason(raw);
  }
}

/** 从已解析的响应体中取出 detail 字段并转成可读文本。 */
function detailText(payload: unknown): string {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    return typeof payload === "string" ? payload : "";
  }
  const detail = (payload as Record<string, unknown>).detail;
  if (typeof detail === "string") {
    return detail;
  }
  if (Array.isArray(detail)) {
    // Pydantic 校验错误形如 [{loc: ["body","text","base_url"], msg: "..."}]。
    return detail
      .map((item) => validationMessage(item))
      .filter((text) => text.length > 0)
      .join("；");
  }
  if (detail && typeof detail === "object") {
    return validationMessage(detail);
  }
  if (detail === undefined || detail === null) {
    return "";
  }
  return String(detail);
}

/** 把单条校验错误或任意错误对象转成「字段: 说明」形式的短文本。 */
function validationMessage(item: unknown): string {
  if (!item || typeof item !== "object") {
    return item === undefined || item === null ? "" : String(item);
  }
  const record = item as Record<string, unknown>;
  const message = typeof record.msg === "string" ? record.msg : "";
  const location = Array.isArray(record.loc)
    ? record.loc.map((part) => String(part)).join(".")
    : "";
  if (message) {
    return location ? `${location}: ${message}` : message;
  }
  try {
    return JSON.stringify(item);
  } catch {
    return "";
  }
}

/** 压缩空白并截断到上限，保证回传的 URL 参数长度可控。 */
function truncateReason(text: string): string {
  const compact = text.replace(/\s+/g, " ").trim();
  if (compact.length <= MAX_REASON_LENGTH) {
    return compact;
  }
  return `${compact.slice(0, MAX_REASON_LENGTH - 3)}...`;
}

/** 值，把不可信表单值转换为去空白字符串。 */
function value(formData: FormData, name: string) {
  return String(formData.get(name) ?? "").trim();
}

/** 数值值，把不可信表单值转换为数字；空值返回 undefined 以便后端保留原配置。 */
function numberValue(formData: FormData, name: string) {
  const raw = value(formData, name);
  return raw ? Number(raw) : undefined;
}
