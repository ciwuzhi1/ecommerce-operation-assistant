import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const API_BASE_URL =
  process.env.API_INTERNAL_BASE_URL ??
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  "http://127.0.0.1:8000";

const FORWARDED_HEADERS = ["accept", "authorization", "content-type", "x-workspace-id", "range"];

/**
 * 浏览器侧 /api/v1 请求的反向代理。
 *
 * 大多数页面走 Next BFF，不需要这里；推广短链和少量浏览器直连在云服务器单端口
 * 部署时会命中该路由，由它转发到同网络的 api 服务。
 */
async function proxy(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  if (path.some((segment) => !segment || segment.includes(".."))) {
    return NextResponse.json({ detail: "非法接口路径" }, { status: 400 });
  }

  const target = `${API_BASE_URL}/api/v1/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;
  const headers: Record<string, string> = {};
  for (const name of FORWARDED_HEADERS) {
    const value = request.headers.get(name);
    if (value) {
      headers[name] = value;
    }
  }

  const method = request.method.toUpperCase();
  const body = method === "GET" || method === "HEAD" ? undefined : await request.text();

  try {
    const upstream = await fetch(target, {
      method,
      headers,
      body,
      cache: "no-store",
      redirect: "manual",
    });
    const responseHeaders = new Headers();
    for (const name of ["content-type", "location", "set-cookie"]) {
      const value = upstream.headers.get(name);
      if (value) {
        responseHeaders.append(name, value);
      }
    }
    return new NextResponse(upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch {
    return NextResponse.json({ detail: "演示服务暂不可用" }, { status: 502 });
  }
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export const HEAD = proxy;
