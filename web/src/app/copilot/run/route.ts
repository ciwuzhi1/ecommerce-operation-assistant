import { NextResponse } from "next/server";

import { API_BASE_URL } from "@/lib/api";
import { authHeaders } from "@/lib/session";

/** 演示运行 BFF：转发受控路由请求，后端错误状态与 JSON 原样透传。 */
export async function POST(request: Request) {
  let payload: unknown;
  try {
    payload = await request.json();
  } catch {
    return NextResponse.json({ detail: "请求体不是合法 JSON" }, { status: 400 });
  }

  if (!payload || typeof payload !== "object") {
    return NextResponse.json({ detail: "请求体格式不正确" }, { status: 400 });
  }

  const record = payload as Record<string, unknown>;
  const message = typeof record.message === "string" ? record.message.trim() : "";
  if (!message) {
    return NextResponse.json({ detail: "请先输入你的运营目标" }, { status: 400 });
  }

  const forward: Record<string, unknown> = { message };
  if (typeof record.preset_id === "string" && record.preset_id) {
    forward.preset_id = record.preset_id;
  }
  if (
    typeof record.product_id === "number" &&
    Number.isInteger(record.product_id) &&
    record.product_id > 0
  ) {
    forward.product_id = record.product_id;
  }

  try {
    const response = await fetch(`${API_BASE_URL}/api/v1/demo/copilot/run`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(await authHeaders()),
      },
      body: JSON.stringify(forward),
      cache: "no-store",
    });
    return new NextResponse(await response.text(), {
      status: response.status,
      headers: {
        "Content-Type": response.headers.get("Content-Type") ?? "application/json",
      },
    });
  } catch {
    return NextResponse.json({ detail: "演示服务暂不可用，请稍后重试" }, { status: 502 });
  }
}
