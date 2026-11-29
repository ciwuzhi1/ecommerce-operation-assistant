"""电商运营助手 · 演示后端入口。

与真实后端（api/app/main.py）保持同一套 HTTP 路径与响应结构，但完全不连接数据库：
所有接口都从代码内的固定演示数据读取，写操作只修改进程内状态，重启即恢复。
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.domains import agent, catalog, copilot, creative, misc

API_DIR = Path(__file__).resolve().parents[1]
UPLOADS_DIR = API_DIR / "assets" / "uploads"

app = FastAPI(
    title="电商运营助手 · 固定数据演示后端",
    version="demo-1.0.0",
    description="不连接 MySQL / Redis / PostgreSQL，所有接口返回固定的可演示数据。",
)


@app.exception_handler(HTTPException)
async def handle_http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
    """与真实后端一致：HTTPException 仅在携带 code 时附加机器可读错误码。"""
    content: dict[str, object] = {"detail": exc.detail}
    code = getattr(exc, "code", None)
    if code:
        content["code"] = code
    return JSONResponse(status_code=exc.status_code, content=content, headers=exc.headers)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(misc.public_router)
for module in (agent, catalog, copilot, creative, misc):
    app.include_router(module.router, prefix="/api/v1")

UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=UPLOADS_DIR), name="uploads")
