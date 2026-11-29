@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem ===========================================================================
rem 电商运营助手 · 现场演示一键停止
rem 只移除演示栈容器与网络，不删除镜像。
rem ===========================================================================

echo [信息] 正在停止并移除演示栈...
docker compose --env-file .env.demo -f docker-compose.demo.yml down
if errorlevel 1 (
    echo [错误] 停止失败，请检查 Docker Desktop 是否运行。
    pause
    exit /b 1
)

echo [完成] 演示栈已停止。
endlocal
