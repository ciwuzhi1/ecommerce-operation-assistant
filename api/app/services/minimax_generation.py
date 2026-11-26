"""MiniMax（海螺 / H3）图片与视频生成适配。

按 MiniMax 开放平台当前文档实现两条不同的链路：

- 图片：`POST /v1/image_generation`，模型只有 `image-01`，同步返回临时 URL。
- 视频：按模型分两代
  - `MiniMax-H3*` 走 V2：`POST /v2/video_generation`，请求体是 `content` 多模态数组，
    `resolution` 仅 768P / 2K，`duration` 4–15 秒；查询用
    `GET /v2/query/video_generation/{task_id}`，完成后从 `task.content.url` 取视频。
  - 旧模型（`MiniMax-Hailuo-*`、`T2V-01` 等）走 V1：`POST /v1/video_generation` +
    `GET /v1/query/video_generation?task_id=`，再 `GET /v1/files/retrieve?file_id=`。

两代的错误结构也不同：V1 用 `base_resp.status_code`，V2 用 HTTP 状态码 + `error.message`，
所以这里统一做了归一化，避免「HTTP 200 但业务失败」被当成成功。

端点、模型 ID、GroupId 全部来自配置，供应商调整版本时只改 .env。
MiniMax 的 GroupId 复用已有的 IMAGE_WORKSPACE_ID / VIDEO_WORKSPACE_ID（新接口不强制携带）。
"""
from __future__ import annotations

import time
from typing import Any
from urllib.parse import urljoin

import httpx

from app.core.config import Settings

# 国内站与海外站都可用，区别只在账号归属；换站点改 IMAGE_BASE_URL / VIDEO_BASE_URL 即可。
DEFAULT_BASE_URL = "https://api.minimaxi.com"
SUBMIT_TIMEOUT_SECONDS = 120
QUERY_TIMEOUT_SECONDS = 30
DOWNLOAD_URL_TIMEOUT_SECONDS = 30
ERROR_DETAIL_MAX_LENGTH = 500

# H3 系列走 V2 接口；其余模型仍按 V1 协议调用。
V2_VIDEO_MODEL_PREFIX = "MiniMax-H3"

# MiniMax 图片接口只接受这几档比例，超出范围会被供应商拒绝。
SUPPORTED_IMAGE_RATIOS: tuple[tuple[int, int, str], ...] = (
    (1, 1, "1:1"),
    (16, 9, "16:9"),
    (4, 3, "4:3"),
    (3, 2, "3:2"),
    (2, 3, "2:3"),
    (3, 4, "3:4"),
    (9, 16, "9:16"),
    (21, 9, "21:9"),
)

# H3 支持 768P / 2K；旧模型按自身档位（720P/768P/1080P）传。
V2_RESOLUTIONS = ("768P", "2K")

PROBE_FILE_ID = "connectivity-probe"


class MinimaxNotConfiguredError(RuntimeError):
    """MiniMax 配置缺失或不完整（映射 400）。"""


class MinimaxError(RuntimeError):
    """MiniMax 上游异常或返回结构不符合预期（映射 502）。"""


def is_minimax_configured(settings: Settings, *, target: str) -> bool:
    """判断目标（image/video）的三要素是否齐备，与供应商无关的通用检查保持一致。"""
    return bool(
        getattr(settings, f"{target}_provider") == "minimax"
        and getattr(settings, f"{target}_base_url")
        and getattr(settings, f"{target}_api_key")
        and getattr(settings, f"{target}_model")
    )


def generate_image(prompt: str, settings: Settings) -> tuple[str, str]:
    """生成图片并返回 (request_id, 临时图片 URL)，不负责下载与落盘。"""
    payload = {
        "model": settings.image_model,
        "prompt": prompt,
        "aspect_ratio": _closest_image_ratio(settings.image_size),
        "response_format": "url",
        "n": 1,
        # 官方默认 false；商品图需要稳定复现，不交给供应商改写提示词。
        "prompt_optimizer": False,
    }
    data = _request(
        settings,
        target="image",
        method="POST",
        path="/v1/image_generation",
        payload=payload,
        timeout=SUBMIT_TIMEOUT_SECONDS,
    )
    _raise_for_provider_error(data)

    container = data.get("data") if isinstance(data.get("data"), dict) else {}
    urls = container.get("image_urls") if isinstance(container, dict) else None
    if not isinstance(urls, list) or not urls or not isinstance(urls[0], str):
        raise MinimaxError("MiniMax image response did not contain image_urls.")
    return str(data.get("id") or ""), urls[0]


def create_video_task(
    prompt: str,
    settings: Settings,
    *,
    duration: int | None = None,
) -> str:
    """提交文生视频任务，返回 task_id；H3 走 V2，旧模型走 V1。

    duration 为空时回落到全局配置；脚本自带时长时以脚本为准，保证文案与成片一致。
    """
    requested_duration = duration or settings.video_duration
    if is_v2_video_model(settings.video_model):
        payload: dict[str, Any] = {
            "model": settings.video_model,
            "content": [{"type": "text", "text": prompt}],
            "resolution": _v2_resolution(settings.video_size),
            "duration": _v2_duration(requested_duration, settings.video_model),
            "ratio": _closest_image_ratio(settings.video_size),
            "aigc_watermark": False,
        }
        data = _request(
            settings,
            target="video",
            method="POST",
            path="/v2/video_generation",
            payload=payload,
            timeout=SUBMIT_TIMEOUT_SECONDS,
        )
    else:
        payload = {
            "model": settings.video_model,
            "prompt": prompt,
            "duration": _closest_v1_duration(requested_duration),
            "resolution": _v1_resolution(settings.video_size),
        }
        data = _request(
            settings,
            target="video",
            method="POST",
            path="/v1/video_generation",
            payload=payload,
            timeout=SUBMIT_TIMEOUT_SECONDS,
        )

    _raise_for_provider_error(data)
    task_id = data.get("task_id") or (data.get("task") or {}).get("task_id")
    if not isinstance(task_id, str) or not task_id:
        raise MinimaxError("MiniMax video response did not contain task_id.")
    return task_id


def poll_video_task(task_id: str, settings: Settings) -> str:
    """轮询视频任务直到完成，返回可下载的视频地址。"""
    max_attempts = max(settings.video_poll_max_attempts, 1)
    interval = max(settings.video_poll_interval_seconds, 1)
    v2 = is_v2_video_model(settings.video_model)

    for _attempt in range(max_attempts):
        if v2:
            data = _request(
                settings,
                target="video",
                method="GET",
                path=f"/v2/query/video_generation/{task_id}",
                timeout=QUERY_TIMEOUT_SECONDS,
            )
            status, url, file_id = _read_v2_task(data)
        else:
            data = _request(
                settings,
                target="video",
                method="GET",
                path="/v1/query/video_generation",
                params={"task_id": task_id},
                timeout=QUERY_TIMEOUT_SECONDS,
            )
            status = str(data.get("status") or "").lower()
            url = ""
            file_id = data.get("file_id") if isinstance(data.get("file_id"), str) else ""

        if status in {"succeeded", "success", "completed"}:
            if url:
                return url
            if file_id:
                return _retrieve_file_url(file_id, settings)
            raise MinimaxError("MiniMax video task succeeded without a downloadable url.")
        if status in {"failed", "fail", "expired", "cancelled", "canceled"}:
            raise MinimaxError(f"MiniMax video task ended with status: {status}")
        time.sleep(interval)

    raise MinimaxError("MiniMax video task timed out.")


def check_connectivity(settings: Settings, *, target: str) -> str:
    """低成本连通性探测：查询一个必然不存在的任务/文件。

    传输层通过即说明地址与凭证被接受，供应商返回「不存在」属于业务层拒绝，
    不影响连通性结论；不创建生成任务，也不消耗额度。
    """
    if target == "video" and is_v2_video_model(settings.video_model):
        path = f"/v2/query/video_generation/{PROBE_FILE_ID}"
        params = None
    elif target == "video":
        path = "/v1/query/video_generation"
        params = {"task_id": PROBE_FILE_ID}
    else:
        path = "/v1/files/retrieve"
        params = {"file_id": PROBE_FILE_ID}

    _request(
        settings,
        target=target,
        method="GET",
        path=path,
        params=params,
        timeout=QUERY_TIMEOUT_SECONDS,
        allow_provider_error=True,
    )
    return f"MiniMax {target} provider is reachable. model={getattr(settings, f'{target}_model')}"


def is_v2_video_model(model: str | None) -> bool:
    """H3 系列走 V2 接口，其余模型仍按 V1 协议处理。"""
    return bool(model) and str(model).startswith(V2_VIDEO_MODEL_PREFIX)


def _read_v2_task(data: dict[str, Any]) -> tuple[str, str, str]:
    """从 V2 查询响应里取 (status, url, file_id)，兼容 task 包一层与平铺两种结构。"""
    task = data.get("task") if isinstance(data.get("task"), dict) else data
    status = str(task.get("status") or "").lower()
    content = task.get("content")
    url = ""
    if isinstance(content, dict):
        value = content.get("url")
        url = value if isinstance(value, str) else ""
    elif isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("url"), str):
                url = item["url"]
                break
    file_id = task.get("file_id") if isinstance(task.get("file_id"), str) else ""
    return status, url, file_id


def _retrieve_file_url(file_id: str, settings: Settings) -> str:
    """V1 专用：用 file_id 换取下载地址。"""
    data = _request(
        settings,
        target="video",
        method="GET",
        path="/v1/files/retrieve",
        params={"file_id": file_id},
        timeout=DOWNLOAD_URL_TIMEOUT_SECONDS,
    )
    container = data.get("file") if isinstance(data.get("file"), dict) else {}
    url = container.get("download_url") if isinstance(container, dict) else None
    if not isinstance(url, str) or not url:
        raise MinimaxError("MiniMax file retrieve response did not contain download_url.")
    return url


def _request(
    settings: Settings,
    *,
    target: str,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    timeout: int,
    allow_provider_error: bool = False,
) -> dict[str, Any]:
    """统一的 HTTP 出口：拼地址、带鉴权、分类错误，不把上游原文直接透传。"""
    api_key = getattr(settings, f"{target}_api_key")
    if not api_key:
        raise MinimaxNotConfiguredError(f"MiniMax {target} API key is not configured.")

    base_url = (getattr(settings, f"{target}_base_url") or DEFAULT_BASE_URL).rstrip("/") + "/"
    url = urljoin(base_url, path.lstrip("/"))

    query = dict(params or {})
    group_id = getattr(settings, f"{target}_workspace_id")
    if group_id:
        query.setdefault("GroupId", group_id)

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.request(method, url, params=query or None, json=payload, headers=headers)
            if response.status_code in {401, 403}:
                raise MinimaxNotConfiguredError(
                    f"MiniMax {target} credentials rejected (HTTP {response.status_code})."
                )
            if response.status_code >= 500:
                raise MinimaxError(_error_detail(response))
            if response.status_code >= 400 and not allow_provider_error:
                raise MinimaxError(_error_detail(response))
            try:
                data = response.json()
            except ValueError as exc:
                raise MinimaxError(f"MiniMax {target} response was not JSON.") from exc
    except httpx.HTTPError as exc:
        raise MinimaxError(f"MiniMax {target} request failed: {type(exc).__name__}: {exc}") from exc

    if not isinstance(data, dict):
        raise MinimaxError(f"MiniMax {target} response was not a JSON object.")
    return data


def _raise_for_provider_error(data: dict[str, Any]) -> None:
    """归一化两代错误结构：V1 看 base_resp.status_code，V2 看 error 对象。"""
    base = data.get("base_resp")
    if isinstance(base, dict):
        code = base.get("status_code")
        if code not in (0, None):
            message = base.get("status_msg") or ""
            raise MinimaxError(f"MiniMax error {code}: {message}")

    error = data.get("error")
    if isinstance(error, dict):
        message = error.get("message") or error.get("type") or ""
        raise MinimaxError(f"MiniMax error: {message}")
    if str(data.get("type") or "").lower() == "error":
        raise MinimaxError(f"MiniMax error: {data.get('message') or 'unknown'}")


def _error_detail(response: httpx.Response) -> str:
    """截断上游正文，避免把整段响应塞进任务事件。"""
    try:
        data = response.json()
    except ValueError:
        return response.text[:ERROR_DETAIL_MAX_LENGTH]
    return str(data)[:ERROR_DETAIL_MAX_LENGTH]


def _closest_image_ratio(size: str | None) -> str:
    """把配置里的宽高换算成 MiniMax 接受的比例档位。"""
    width, height = _parse_size(size)
    if not width or not height:
        return "1:1"
    target = width / height
    return min(SUPPORTED_IMAGE_RATIOS, key=lambda item: abs(item[0] / item[1] - target))[2]


def _v2_resolution(size: str | None) -> str:
    """H3 只支持 768P 与 2K：1080p 及以上按 2K，其余 768P。"""
    _width, height = _parse_size(size)
    return "2K" if height >= 1080 else "768P"


def _v1_resolution(size: str | None) -> str:
    """旧模型档位：1080P / 768P / 720P。"""
    _width, height = _parse_size(size)
    if height >= 1080:
        return "1080P"
    if height >= 768:
        return "768P"
    return "720P"


def _v2_duration(duration: int | None, model: str | None = None) -> int:
    """H3 只接受 4–15 的整数秒；未配置时用 6 秒，超界按边界收敛。

    H3-Max 的下限是 5 秒，按 4 传会被上游拒，所以按模型区分下限。
    """
    try:
        value = int(duration or 0)
    except (TypeError, ValueError):
        return 6
    if value <= 0:
        return 6
    lower_bound = 5 if str(model or "").endswith("-Max") else 4
    return max(lower_bound, min(value, 15))


def _closest_v1_duration(duration: int | None) -> int:
    """旧模型只支持 6 秒与 10 秒，取最近档。"""
    try:
        value = int(duration or 0)
    except (TypeError, ValueError):
        return 6
    return 6 if value <= 6 else 10


def _parse_size(size: str | None) -> tuple[int, int]:
    """解析 "1280*720" / "1280x720" 形式的尺寸，异常时返回 (0, 0)。"""
    if not size:
        return 0, 0
    parts = str(size).replace("*", "x").lower().split("x", 1)
    if len(parts) != 2:
        return 0, 0
    try:
        return max(int(parts[0]), 0), max(int(parts[1]), 0)
    except ValueError:
        return 0, 0
