@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem ===========================================================================
rem 电商运营助手 · 现场演示一键启动
rem 演示栈使用 Web 3010 / API 8021，与主开发服务器 3000 完全隔离。
rem ===========================================================================

where docker >nul 2>nul
if errorlevel 1 (
    echo [错误] 未找到 docker 命令，请先启动 Docker Desktop。
    pause
    exit /b 1
)

if not exist ".env.demo" (
    copy /Y ".env.demo.example" ".env.demo" >nul
    if errorlevel 1 (
        echo [错误] 未找到 .env.demo，且无法从 .env.demo.example 复制。
        pause
        exit /b 1
    )
    echo [提示] 未找到 .env.demo，已从 .env.demo.example 复制默认配置。
    echo        如需改端口，请编辑 .env.demo 后再运行本脚本。
)

set "WEB_PORT=3010"
set "API_PORT=8021"
for /f "usebackq tokens=1,2 delims==" %%A in (".env.demo") do (
    if /i "%%A"=="DEMO_WEB_PORT" set "WEB_PORT=%%B"
    if /i "%%A"=="DEMO_API_PORT" set "API_PORT=%%B"
)

echo [信息] 正在构建并启动演示栈，首次构建可能需要几分钟...
docker compose --env-file .env.demo -f docker-compose.demo.yml up -d --build
if errorlevel 1 (
    echo [错误] 演示栈启动失败，请检查 Docker Desktop 与上方日志。
    pause
    exit /b 1
)

echo.
echo [完成] 演示栈已启动：
echo         工作台        http://127.0.0.1:%WEB_PORT%
echo         运营指挥中心  http://127.0.0.1:%WEB_PORT%/copilot
echo         API 健康检查  http://127.0.0.1:%API_PORT%/health
echo.
echo         停止演示栈请运行 stop-demo.cmd
endlocal
