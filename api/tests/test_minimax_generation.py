from types import SimpleNamespace

import httpx
import pytest

from app.services import minimax_generation as minimax


def _settings(**overrides):
    defaults = {
        "image_provider": "minimax",
        "image_base_url": "https://api.minimaxi.com",
        "image_api_key": "test-image-key",
        "image_model": "image-01",
        "image_size": "1024*1024",
        "image_workspace_id": "group-123",
        "video_provider": "minimax",
        "video_base_url": "https://api.minimaxi.com",
        "video_api_key": "test-video-key",
        "video_model": "MiniMax-H3",
        "video_size": "1280*720",
        "video_duration": 6,
        "video_workspace_id": "group-123",
        "video_poll_interval_seconds": 1,
        "video_poll_max_attempts": 2,
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def test_image_request_body_and_response_parsing(monkeypatch):
    captured = {}

    def fake_request(settings, **kwargs):
        captured.update(kwargs)
        return {
            "id": "request-1",
            "data": {"image_urls": ["https://example.com/image.png"]},
            "base_resp": {"status_code": 0, "status_msg": "success"},
        }

    monkeypatch.setattr(minimax, "_request", fake_request)

    request_id, image_url = minimax.generate_image("低糖燕麦饼干特写", _settings())

    assert request_id == "request-1"
    assert image_url == "https://example.com/image.png"
    assert captured["method"] == "POST"
    assert captured["path"] == "/v1/image_generation"
    assert captured["payload"] == {
        "model": "image-01",
        "prompt": "低糖燕麦饼干特写",
        "aspect_ratio": "1:1",
        "response_format": "url",
        "n": 1,
        "prompt_optimizer": False,
    }


def test_v2_video_submit_uses_content_array(monkeypatch):
    """H3 必须走 V2：content 数组 + resolution 768P/2K + duration 4–15。"""
    captured = {}

    def fake_request(settings, **kwargs):
        captured.update(kwargs)
        return {"task_id": "task-h3", "task": {"id": "task-h3"}}

    monkeypatch.setattr(minimax, "_request", fake_request)

    assert minimax.create_video_task("低糖燕麦饼干特写", _settings()) == "task-h3"
    assert captured["path"] == "/v2/video_generation"
    assert captured["payload"] == {
        "model": "MiniMax-H3",
        "content": [{"type": "text", "text": "低糖燕麦饼干特写"}],
        "resolution": "768P",
        "duration": 6,
        "ratio": "16:9",
        "aigc_watermark": False,
    }


def test_v1_video_submit_still_supports_legacy_models(monkeypatch):
    captured = {}

    def fake_request(settings, **kwargs):
        captured.update(kwargs)
        return {"task_id": "task-1", "base_resp": {"status_code": 0}}

    monkeypatch.setattr(minimax, "_request", fake_request)

    settings = _settings(video_model="MiniMax-Hailuo-02")
    assert minimax.create_video_task("低糖燕麦饼干特写", settings) == "task-1"
    assert captured["path"] == "/v1/video_generation"
    assert captured["payload"] == {
        "model": "MiniMax-Hailuo-02",
        "prompt": "低糖燕麦饼干特写",
        "duration": 6,
        "resolution": "720P",
    }


def test_v2_poll_reads_task_content_url(monkeypatch):
    calls = []

    def fake_request(settings, **kwargs):
        calls.append(kwargs)
        return {
            "task": {
                "status": "succeeded",
                "content": {"url": "https://example.com/h3.mp4"},
            }
        }

    monkeypatch.setattr(minimax, "_request", fake_request)

    url = minimax.poll_video_task("task-h3", _settings())

    assert url == "https://example.com/h3.mp4"
    assert calls[0]["path"] == "/v2/query/video_generation/task-h3"


def test_v1_poll_retrieves_file_url(monkeypatch):
    calls = []

    def fake_request(settings, **kwargs):
        calls.append(kwargs)
        if kwargs["path"] == "/v1/query/video_generation":
            return {"status": "Success", "file_id": "file-1", "base_resp": {"status_code": 0}}
        if kwargs["path"] == "/v1/files/retrieve":
            return {"file": {"download_url": "https://example.com/video.mp4"}}
        raise AssertionError(f"unexpected path: {kwargs['path']}")

    monkeypatch.setattr(minimax, "_request", fake_request)

    settings = _settings(video_model="MiniMax-Hailuo-02")
    assert minimax.poll_video_task("task-1", settings) == "https://example.com/video.mp4"
    assert calls[0]["params"] == {"task_id": "task-1"}
    assert calls[1]["params"] == {"file_id": "file-1"}


@pytest.mark.parametrize("status", ["failed", "expired", "cancelled"])
def test_video_poll_failure_raises(monkeypatch, status):
    monkeypatch.setattr(
        minimax,
        "_request",
        lambda settings, **kwargs: {"task": {"status": status, "content": {}}},
    )

    with pytest.raises(minimax.MinimaxError, match="status"):
        minimax.poll_video_task("task-1", _settings())


@pytest.mark.parametrize("call", ["image", "video"])
def test_v1_base_resp_error_raises(monkeypatch, call):
    monkeypatch.setattr(
        minimax,
        "_request",
        lambda settings, **kwargs: {"base_resp": {"status_code": 1004, "status_msg": "invalid params"}},
    )

    with pytest.raises(minimax.MinimaxError, match="1004"):
        if call == "image":
            minimax.generate_image("商品", _settings())
        else:
            minimax.create_video_task("商品", _settings(video_model="MiniMax-Hailuo-02"))


def test_v2_error_envelope_raises(monkeypatch):
    """V2 用 error 对象表达失败，即使 HTTP 200 也不能当成功。"""
    monkeypatch.setattr(
        minimax,
        "_request",
        lambda settings, **kwargs: {"error": {"message": "invalid model", "type": "invalid_request_error"}},
    )

    with pytest.raises(minimax.MinimaxError, match="invalid model"):
        minimax.create_video_task("商品", _settings())


@pytest.mark.parametrize(
    "size,ratio",
    [
        ("1024*1024", "1:1"),
        ("1280*720", "16:9"),
        ("1920*1080", "16:9"),
        ("1080*1920", "9:16"),
        ("2560*1080", "21:9"),
        ("not-a-size", "1:1"),
    ],
)
def test_image_ratio_mapping(size, ratio):
    assert minimax._closest_image_ratio(size) == ratio


@pytest.mark.parametrize("configured,expected", [(1, 4), (4, 4), (6, 6), (15, 15), (30, 15), (None, 6)])
def test_v2_duration_clamped(configured, expected):
    assert minimax._v2_duration(configured) == expected


@pytest.mark.parametrize("configured,expected", [(4, 5), (5, 5), (15, 15), (30, 15)])
def test_v2_duration_max_variant_starts_at_five(configured, expected):
    """H3-Max 的下限是 5 秒，传 4 会被上游拒绝。"""
    assert minimax._v2_duration(configured, "MiniMax-H3-Max") == expected


@pytest.mark.parametrize("configured,expected", [(2, 6), (6, 6), (12, 10), (0, 6), (None, 6)])
def test_v1_duration_mapping(configured, expected):
    assert minimax._closest_v1_duration(configured) == expected


@pytest.mark.parametrize(
    "size,resolution",
    [("1280*720", "768P"), ("1280*768", "768P"), ("1920*1080", "2K"), ("not-a-size", "768P")],
)
def test_v2_resolution_mapping(size, resolution):
    assert minimax._v2_resolution(size) == resolution


@pytest.mark.parametrize(
    "size,resolution",
    [("1280*720", "720P"), ("1280*768", "768P"), ("1920*1080", "1080P"), ("not-a-size", "720P")],
)
def test_v1_resolution_mapping(size, resolution):
    assert minimax._v1_resolution(size) == resolution


def test_request_adds_bearer_token_and_group_id(monkeypatch):
    seen = {}

    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def request(self, method, url, **kwargs):
            seen.update({"method": method, "url": url, **kwargs})
            return httpx.Response(200, json={"ok": True}, request=httpx.Request(method, url))

    monkeypatch.setattr(minimax.httpx, "Client", Client)

    data = minimax._request(
        _settings(),
        target="video",
        method="GET",
        path="/v2/query/video_generation/task-1",
        timeout=1,
    )

    assert data == {"ok": True}
    assert seen["url"] == "https://api.minimaxi.com/v2/query/video_generation/task-1"
    assert seen["headers"]["Authorization"] == "Bearer test-video-key"
    assert seen["params"] == {"GroupId": "group-123"}


def test_request_rejects_credentials_with_401(monkeypatch):
    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def request(self, method, url, **kwargs):
            return httpx.Response(401, json={"error": {"message": "login fail"}}, request=httpx.Request(method, url))

    monkeypatch.setattr(minimax.httpx, "Client", Client)

    with pytest.raises(minimax.MinimaxNotConfiguredError, match="401"):
        minimax.generate_image("商品", _settings())
