from types import SimpleNamespace

import pytest

from app.services import minimax_generation as minimax
from app.services import video_generation as video
from app.services.creative_plans import (
    _build_video_script_messages,
    _rescale_script_duration,
    generate_rule_based_video_script_plans,
)


def _product(**overrides):
    defaults = {
        "name": "低糖燕麦饼干",
        "platform": "douyin",
        "category": "食品",
        "price": 29.90,
        "cost": 12.50,
        "target_audience": "控糖上班族",
        "selling_points": ["低糖", "独立包装", "饱腹"],
        "product_url": None,
        "images": [],
        "competitors": [],
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def test_prompt_carries_requested_duration_and_scene_count():
    """时长要写进提示词，否则模型还是按 25–45 秒写分镜。"""
    messages = _build_video_script_messages(_product(), None, 6)
    prompt = messages[-1]["content"]
    assert "总时长严格为 6 秒" in prompt
    assert "拆成 3 段" in prompt
    assert "25 到 45 秒" not in prompt


@pytest.mark.parametrize("duration,scenes", [(4, 3), (6, 3), (10, 4), (12, 4), (15, 5)])
def test_scene_count_follows_duration(duration, scenes):
    prompt = _build_video_script_messages(_product(), None, duration)[-1]["content"]
    assert f"拆成 {scenes} 段" in prompt


def test_rule_fallback_rescales_shots_to_requested_duration():
    scripts = generate_rule_based_video_script_plans(_product(), None, 10)
    assert scripts, "兜底脚本不应为空"
    for script in scripts:
        assert script["duration_seconds"] == 10
        shots = [scene["shot"] for scene in script["scenes"]]
        # 最后一段必须收在目标时长，页面展示才不会和成片冲突。
        assert shots[-1].endswith("-10s")


def test_rescale_keeps_every_segment_non_empty():
    script = {"duration_seconds": 30, "scenes": [{"shot": "0-1s"}, {"shot": "1-2s"}, {"shot": "2-3s"}]}
    _rescale_script_duration(script, 4)
    assert script["duration_seconds"] == 4
    assert [scene["shot"] for scene in script["scenes"]] == ["0-1s", "1-3s", "3-4s"]


@pytest.mark.parametrize(
    "content,expected",
    [
        ({"duration_seconds": 10}, 10),
        ({"duration_seconds": "8"}, 8),
        ({"duration_seconds": 30}, None),
        ({"duration_seconds": 1}, None),
        ({}, None),
        ({"duration_seconds": "abc"}, None),
    ],
)
def test_plan_duration_rejects_out_of_range(content, expected):
    plan = SimpleNamespace(content=content)
    assert video._plan_duration(plan) == expected


def test_minimax_uses_plan_duration_over_settings(monkeypatch):
    captured = {}

    def fake_request(settings, **kwargs):
        captured.update(kwargs)
        return {"task_id": "t-1"}

    monkeypatch.setattr(minimax, "_request", fake_request)
    settings = SimpleNamespace(
        video_provider="minimax",
        video_base_url="https://api.minimaxi.com",
        video_api_key="k",
        video_model="MiniMax-H3",
        video_size="1280*720",
        video_duration=6,
        video_workspace_id="",
        video_poll_interval_seconds=1,
        video_poll_max_attempts=1,
    )

    minimax.create_video_task("商品", settings, duration=10)
    assert captured["payload"]["duration"] == 10


def test_jimeng_duration_snaps_to_supported_values():
    assert video._closest_jimeng_duration(4) == 5
    assert video._closest_jimeng_duration(5) == 5
    assert video._closest_jimeng_duration(8) == 10
    assert video._closest_jimeng_duration(15) == 10
