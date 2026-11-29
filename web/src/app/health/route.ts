import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const API_BASE_URL =
  process.env.API_INTERNAL_BASE_URL ??
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  "http://127.0.0.1:8000";

/**
 * 云服务器单端口部署时的健康检查入口。
 *
 * 浏览器或运维只需要访问 Web 的 /health，由这里转发到内网 api:8000；
 * 演示 API 本身不对公网暴露端口。
 */
export async function GET() {
  try {
    const upstream = await fetch(`${API_BASE_URL}/health`, { cache: "no-store" });
    return new NextResponse(await upstream.text(), {
      status: upstream.status,
      headers: { "content-type": "application/json; charset=utf-8" },
    });
  } catch {
    return NextResponse.json({ status: "error", mode: "demo" }, { status: 502 });
  }
}
