# =============================================================================
# 电商运营助手 · 固定数据演示后端镜像
#
# 特点：
#   1. 只安装 fastapi + uvicorn，不装数据库驱动、不连 MySQL/Redis/PostgreSQL；
#   2. 固定演示数据与已生成的图片/视频素材一起打进镜像，开箱即可演示；
#   3. 镜像内不含任何密钥（演示模式不需要）。
# =============================================================================

ARG PYTHON_IMAGE=python:3.12-slim

FROM ${PYTHON_IMAGE}

ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_INDEX_URL=${PIP_INDEX_URL} \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# 应用代码 + 固定素材（图片、视频）
COPY app ./app
COPY assets ./assets

RUN groupadd --gid 10001 demo \
    && useradd --uid 10001 --gid 10001 --create-home --shell /bin/sh demo \
    && chown -R demo:demo /app

USER demo

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=12 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
