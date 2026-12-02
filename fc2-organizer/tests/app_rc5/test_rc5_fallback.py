"""rc5：JavArchive 最后兜底来源——只在常规来源都没有结果时查询；番号必须完全一致；只取番号与标题。页面为合成 HTML。"""

from __future__ import annotations

import asyncio

import httpx

from fc2_metadata_core.http.httpx_client import HttpxTransport
from fc2_metadata_core.models.source_result import SourceStatus
from fc2_organizer_app import engines
from fc2_organizer_app.challenge import ChallengeAwareTransport
from fc2_organizer_app.settings import AppSettings, SourceSetting
from fc2_organizer_app.source_javarchive import JavArchiveAdapter, article_path, parse_javarchive_article

SEARCH = ('<html><body><a href="/1106326-FC2PPV-1700505-別作品-pn.html">x</a>'
          '<a href="/1107390-FC2-PPV-1700501-テスト作品タイトル-pn.html" title="FC2-PPV-1700501 テスト作品タイトル">y</a>'
          '<a href="https://example.invalid/download/1700501">dl</a></body></html>')
ARTICLE = ('<html><head><title>FC2-PPV-1700501 テスト作品タイトル - JavArchive</title></head><body>'
           '<h1><a href="/1107390-FC2-PPV-1700501-x-pn.html" title="FC2-PPV-1700501 テスト作品タイトル">'
           'FC2-PPV-1700501 テスト作品タイトル</a></h1><a href="https://example.invalid/download">download</a></body></html>')


def test_only_an_exact_number_match_is_used():
    assert article_path(SEARCH, "1700501") == "/1107390-FC2-PPV-1700501-テスト作品タイトル-pn.html"
    assert article_path(SEARCH, "170050") is None              # 搜索是模糊匹配：前缀相同的番号不算
    assert article_path(SEARCH, "1700502") is None


def test_article_yields_number_and_title_only():
    metadata, error = parse_javarchive_article(ARTICLE, "FC2-1700501", "https://javarchive.com/a.html")
    assert error is None and metadata.title == "テスト作品タイトル"
    assert not metadata.thumb_urls and not metadata.poster_urls and metadata.source_urls == ("https://javarchive.com/a.html",)
    _m, error = parse_javarchive_article(ARTICLE, "FC2-1700999", "u")
    assert error[0] is SourceStatus.INVALID_RESPONSE


def test_adapter_end_to_end_with_two_requests():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        body = SEARCH if request.url.path == "/search" else ARTICLE
        return httpx.Response(200, text=body, headers={"content-type": "text/html; charset=utf-8"})

    async def go():
        transport = ChallengeAwareTransport(HttpxTransport(transport=httpx.MockTransport(handler)))
        try:
            return await JavArchiveAdapter().fetch("FC2-1700501", transport)
        finally:
            await transport.aclose()
    result = asyncio.run(go())
    assert result.status is SourceStatus.SUCCESS and result.metadata.title == "テスト作品タイトル"
    assert len(requests) == 2 and "download" not in "".join(requests)   # 从不跟随下载链接


class _Engine:
    def __init__(self, metadata):
        self.metadata, self.calls = metadata, 0

    async def aggregate(self, number):
        self.calls += 1
        return type("R", (), {"metadata": self.metadata})()


def test_fallback_is_used_only_when_regular_sources_have_nothing_or_no_japanese_title():
    japanese = type("M", (), {"title": "日本語のタイトル"})()
    main, rescue = _Engine(japanese), _Engine(object())
    asyncio.run(engines.FallbackEngine(main, rescue).aggregate("FC2-1700501"))
    assert rescue.calls == 0                                    # 常规来源已有日文标题：从不访问兜底来源（rc11 起的条件）
    main, rescue = _Engine(None), _Engine("found")
    result = asyncio.run(engines.FallbackEngine(main, rescue).aggregate("FC2-1700501"))
    assert rescue.calls == 1 and result.metadata == "found"
    main, rescue = _Engine(None), _Engine(None)
    result = asyncio.run(engines.FallbackEngine(main, rescue).aggregate("FC2-1700501"))
    assert result is not None and result.metadata is None                # 兜底也没有：返回常规结果（原因不变）


def test_builtin_engine_builds_the_fallback_only_when_enabled(monkeypatch):
    built = []

    class Engine:
        def __init__(self, config, *a, **k):
            built.append({s.source_id for s in config.enabled_sources})

    monkeypatch.setattr(engines, "MultiSourceEngine", Engine)
    engines.build_engine(AppSettings())
    assert built == [{"fc2db_net", "ppvdatabank", "av123"}, {"javarchive"}]
    built.clear()
    sources = tuple(SourceSetting(s.source_id, s.enabled and s.source_id != "javarchive") for s in AppSettings().sources)
    engines.build_engine(AppSettings(sources=sources))
    assert built == [{"fc2db_net", "ppvdatabank", "av123"}]
