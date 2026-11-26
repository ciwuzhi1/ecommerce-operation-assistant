from decimal import Decimal
from ipaddress import ip_address
from types import SimpleNamespace

import pytest

from app.services import link_extraction as lx
from app.services.link_extraction import _is_blocked_address, extract_competitor_profile

MARKDOWN_FULL = """# 低糖燕麦饼干

到手价：¥29.90

月销 1.2万

![主图](https://cdn.example.com/a.png)

低糖 便携 买一送一
"""


def _stub_profile(name: str = "回落商品") -> lx.LinkProfile:
    return lx.LinkProfile(
        name=name,
        title=name,
        price=Decimal("19.90"),
        sales_hint="月销100",
        main_image=None,
        selling_points=["便携"],
    )


def _deepseek_settings() -> SimpleNamespace:
    return SimpleNamespace(
        link_fetch_provider="deepseek",
        llm_base_url="https://api.example.com",
        llm_api_key="test-key",
    )


def test_extract_competitor_profile_from_meta_and_text() -> None:
    """验证“提取竞品资料frommetaand文本”场景，确保重构后仍满足预期业务与安全边界。"""
    # 按 Arrange、Act、Assert 组织场景，重点检查可观察状态和副作用。
    html = """
    <html>
      <head>
        <title>轻薄控油气垫 - 官方旗舰店</title>
        <meta property="og:title" content="轻薄控油气垫 便携不卡粉">
        <meta name="description" content="月销1万+，主打控油、便携、不脱妆">
        <meta property="og:image" content="/cover.jpg">
      </head>
      <body>到手价 ¥39.90 已售2万+ 清爽持妆</body>
    </html>
    """

    profile = extract_competitor_profile(html, "https://example.com/item/1")

    assert profile.name == "轻薄控油气垫 便携不卡粉"
    assert profile.title == "轻薄控油气垫 便携不卡粉"
    assert profile.price == Decimal("39.90")
    assert profile.sales_hint == "月销1万+"
    assert profile.main_image == "https://example.com/cover.jpg"
    assert "控油" in profile.selling_points
    assert "便携" in profile.selling_points
    assert "不卡粉" in profile.selling_points


def test_link_extraction_blocks_risky_local_addresses() -> None:
    """验证“链接extractionblocksriskylocaladdresses”场景，确保重构后仍满足预期业务与安全边界。"""
    assert _is_blocked_address(ip_address("127.0.0.1"))
    assert _is_blocked_address(ip_address("10.1.2.3"))
    assert _is_blocked_address(ip_address("172.16.1.2"))
    assert _is_blocked_address(ip_address("192.168.1.2"))
    assert _is_blocked_address(ip_address("::1"))


def test_link_extraction_allows_development_proxy_address() -> None:
    """验证“链接extractionallowsdevelopmentproxy地址”场景，确保重构后仍满足预期业务与安全边界。"""
    assert not _is_blocked_address(ip_address("198.18.0.24"))


def test_platform_adapter_cleans_taobao_title() -> None:
    """验证“平台adaptercleanstaobaotitle”场景，确保重构后仍满足预期业务与安全边界。"""
    # 按 Arrange、Act、Assert 组织场景，重点检查可观察状态和副作用。
    html = """
    <html>
      <head>
        <title>Lightweight foundation-Taobao</title>
        <meta property="og:title" content="Lightweight foundation-淘宝网">
        <meta property="og:image" content="https://img.example.com/cover.jpg">
      </head>
      <body>price: 59.90</body>
    </html>
    """

    profile = extract_competitor_profile(html, "https://item.taobao.com/item.htm?id=1")

    assert profile.title == "Lightweight foundation"
    assert profile.name == "Lightweight foundation"
    assert profile.main_image == "https://img.example.com/cover.jpg"


def test_extract_profile_from_markdown_full_fields() -> None:
    """Markdown 路径应提取标题、价格、销量、主图与卖点。"""
    profile = lx.extract_profile_from_markdown(MARKDOWN_FULL, "https://example.com/item/1")

    assert profile.name == "低糖燕麦饼干"
    assert profile.title == "低糖燕麦饼干"
    assert profile.price == Decimal("29.90")
    assert profile.sales_hint == "月销 1.2万"
    assert profile.main_image == "https://cdn.example.com/a.png"
    assert profile.selling_points == ["便携", "买一送一", "低糖"]


@pytest.mark.parametrize(
    "title_hint, expected",
    [("自定义标题", "自定义标题"), ("", "Markdown 标题")],
)
def test_markdown_title_priority(title_hint: str, expected: str) -> None:
    """title_hint 非空时优先，为空时回落到 Markdown 的 # 标题。"""
    markdown = "# Markdown 标题\n\n正文"

    profile = lx.extract_profile_from_markdown(markdown, "https://example.com/item/1", title_hint)

    assert profile.title == expected


def test_douyin_adapter_strips_platform_suffix() -> None:
    """抖音链接应按平台适配器切掉“ - 抖音”后缀。"""
    profile = lx.extract_profile_from_markdown(
        "# 商品\n\n正文",
        "https://www.douyin.com/video/1",
        "商品名 - 抖音",
    )

    assert profile.name == "商品名"


def test_markdown_ignores_data_uri_image() -> None:
    """data: 内联图片不能作为主图保存。"""
    markdown = "# 商品\n\n![](data:image/png;base64,xxx)"

    profile = lx.extract_profile_from_markdown(markdown, "https://example.com/item/1")

    assert profile.main_image is None


def test_deepseek_success_uses_markdown_extraction(monkeypatch) -> None:
    """provider=deepseek 成功时应走 Markdown 提取且不触发直连抓取。"""
    calls = {"deepseek": 0, "http": 0}

    def fake_deepseek(url, settings):
        calls["deepseek"] += 1
        return (
            "DeepSeek 标题",
            "# 商品名\n\n到手价：¥9.90\n\n![主图](https://cdn.example.com/b.png)",
        )

    def fake_http(url):
        calls["http"] += 1
        raise AssertionError("provider=deepseek 成功时不应调用 _fetch_via_http")

    monkeypatch.setattr(lx, "_validate_public_url", lambda url: None)
    monkeypatch.setattr(lx, "_fetch_via_deepseek", fake_deepseek)
    monkeypatch.setattr(lx, "_fetch_via_http", fake_http)

    profile = lx.fetch_competitor_profile("https://example.com/item/1", _deepseek_settings())

    assert calls == {"deepseek": 1, "http": 0}
    assert profile.title == "DeepSeek 标题"
    assert profile.price == Decimal("9.90")
    assert profile.main_image == "https://cdn.example.com/b.png"


def test_deepseek_failure_falls_back_to_http(monkeypatch) -> None:
    """deepseek 抛 LinkExtractionError 时应回落直连抓取并返回其结果。"""
    fallback = _stub_profile()
    calls = {"deepseek": 0, "http": 0}

    def failing_deepseek(url, settings):
        calls["deepseek"] += 1
        raise lx.LinkExtractionError("抓取服务不可用")

    def fake_http(url):
        calls["http"] += 1
        return fallback

    monkeypatch.setattr(lx, "_validate_public_url", lambda url: None)
    monkeypatch.setattr(lx, "_fetch_via_deepseek", failing_deepseek)
    monkeypatch.setattr(lx, "_fetch_via_http", fake_http)

    result = lx.fetch_competitor_profile("https://example.com/item/1", _deepseek_settings())

    assert result is fallback
    assert calls == {"deepseek": 1, "http": 1}


@pytest.mark.parametrize("provider", [None, "http"])
def test_default_provider_uses_http(monkeypatch, provider) -> None:
    """provider 缺失或为 http 时不应调用 deepseek。"""
    settings = SimpleNamespace() if provider is None else SimpleNamespace(
        link_fetch_provider=provider
    )
    fallback = _stub_profile()
    calls = {"deepseek": 0, "http": 0}

    def fake_deepseek(url, settings):
        calls["deepseek"] += 1
        raise AssertionError("provider 非 deepseek 时不应调用 _fetch_via_deepseek")

    def fake_http(url):
        calls["http"] += 1
        return fallback

    monkeypatch.setattr(lx, "_validate_public_url", lambda url: None)
    monkeypatch.setattr(lx, "_fetch_via_deepseek", fake_deepseek)
    monkeypatch.setattr(lx, "_fetch_via_http", fake_http)

    assert lx.fetch_competitor_profile("https://example.com/item/1", settings) is fallback
    assert calls == {"deepseek": 0, "http": 1}


@pytest.mark.parametrize("url", ["http://127.0.0.1/x", "http://localhost/x"])
def test_ssrf_blocks_local_addresses(url: str) -> None:
    """SSRF 校验在抓取前拦截本机地址，且不发起网络请求。"""
    with pytest.raises(lx.LinkExtractionError):
        lx.fetch_competitor_profile(url, SimpleNamespace(link_fetch_provider="http"))
