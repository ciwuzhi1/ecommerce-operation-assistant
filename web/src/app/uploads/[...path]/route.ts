import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const API_BASE_URL =
  process.env.API_INTERNAL_BASE_URL ??
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  "http://127.0.0.1:8000";

/**
 * 把浏览器对 /uploads 的请求转发给演示 API。
 *
 * 云服务器只暴露 Web 一个端口时，图片和视频仍然可以由浏览器直接加载；
 * 这里保留 Range 相关响应头，保证 <video> 可以拖动进度和按需加载。
 */
export async function GET(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  const { path } = await context.params;
  if (path.some((segment) => !segment || segment.includes(".."))) {
    return NextResponse.json({ detail: "非法素材路径" }, { status: 400 });
  }

  const upstreamUrl = `${API_BASE_URL}/uploads/${path.map(encodeURIComponent).join("/")}`;
  const headers: Record<string, string> = {};
  const range = request.headers.get("range");
  if (range) {
    headers.Range = range;
  }

  try {
    const upstream = await fetch(upstreamUrl, { headers, cache: "no-store" });
    const responseHeaders = new Headers();
    for (const name of [
      "content-type",
      "content-length",
      "content-range",
      "accept-ranges",
      "last-modified",
      "etag",
    ]) {
      const value = upstream.headers.get(name);
      if (value) {
        responseHeaders.set(name, value);
      }
    }
    responseHeaders.set("cache-control", "public, max-age=3600");
    return new NextResponse(upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch {
    return NextResponse.json({ detail: "演示素材服务暂不可用" }, { status: 502 });
  }
}
