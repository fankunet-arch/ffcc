"""rc5：Cloudflare 新版验证页识别为访问受限（不绕过）；新增来源 PPVDataBank；旧配置自动加入新来源；自检受限警告。

页面全部为合成 HTML（结构与真实页面一致，内容为中性占位文字）。"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from fc2_metadata_core.http.httpx_client import HttpxTransport
from fc2_metadata_core.models.source_result import SourceStatus
from fc2_metadata_core.sources.adapters.fc2db_net import Fc2dbNetAdapter
from fc2_organizer_app import engines, selfcheck
from fc2_organizer_app.challenge import ChallengeAwareTransport
from fc2_organizer_app.settings import AppSettings, SourceSetting, load_settings, title_priority
from fc2_organizer_app.source_ppvdatabank import PpvDataBankAdapter, parse_ppvdatabank_article
from fc2_organizer_app.sources import build_registry

CHALLENGE = ("<!DOCTYPE html><html lang=\"en-US\"><head><title>One moment, please...</title>"
             "<meta name=\"robots\" content=\"noindex,nofollow\"></head><body><div id=\"challenge-stage\"></div>"
             "<script src=\"/cdn-cgi/challenge-platform/h/g/orchestrate/chl_page/v1?ray=1\"></script></body></html>")
FC2DB_REAL = ("<html><head><title>[FC2-PPV-1700401] テスト作品 | FC2DB</title>"
              "<script src=\"https://challenges.cloudflare.com/turnstile/v0/api.js\"></script></head><body>"
              "<div class=\"age-gate\">年齢確認</div><h1>[FC2-PPV-1700401] テスト作品タイトル</h1></body></html>")


def _ppv_page(digits: str, *, aid: str | None = None) -> str:
    aid = aid or digits
    return (f"<html><head><title>テスト作品タイトル</title></head><body><div id=\"main\">"
            f"<div class=\"article_top\"><div class=\"thumb\"><img src=\"https://ppvdatabank.com/article/{digits}/img/thumb.webp\""
            f" alt=\"x\"></div><ul class=\"meta\"><div class=\"article_title sp_none\">"
            f"<a href=\"https://contents.fc2.com/aff.php?aid={aid}&affuid=X\" target=\"_blank\">テスト作品タイトル！</a></div>"
            "<li>発売日 : 2026/6/12</li> <li>再生時間 : 01:07:40</li> <li>発売価格 : 1000pt</li>"
            "<li>販売者 : <a href=\"https://ppvdatabank.com/channel/test\">☆テスト販売者☆</a></li></ul></div></div></body></html>")


def _transport(routes: dict[str, tuple[int, str]]):
    def handler(request: httpx.Request) -> httpx.Response:
        status, body = routes.get(str(request.url), (404, "<html><title>404 File Not Found</title></html>"))
        return httpx.Response(status, text=body, headers={"content-type": "text/html; charset=utf-8",
                                                          "server": "cloudflare"})
    return ChallengeAwareTransport(HttpxTransport(transport=httpx.MockTransport(handler)))


def _fetch(adapter, number, routes):
    async def go():
        transport = _transport(routes)
        try:
            return await adapter.fetch(number, transport)
        finally:
            await transport.aclose()
    return asyncio.run(go())


# ---------------------------------------------------------------- 验证页 → 访问受限

def test_cloudflare_one_moment_page_is_blocked_not_a_parse_error():
    result = _fetch(Fc2dbNetAdapter(), "FC2-1700401", {"https://fc2db.net/work/1700401/": (200, CHALLENGE)})
    assert result.status is SourceStatus.BLOCKED and "not bypassed" in result.error_detail


def test_a_real_page_with_age_gate_and_turnstile_script_is_still_parsed():
    result = _fetch(Fc2dbNetAdapter(), "FC2-1700401", {"https://fc2db.net/work/1700401/": (200, FC2DB_REAL)})
    assert result.status is SourceStatus.SUCCESS and result.metadata.title == "テスト作品タイトル"


def test_without_the_wrapper_the_same_page_would_be_misreported():
    """红孪生：Core 不认识 “One moment, please...” —— 不经过 rc5 的包装就会报成解析失败（Owner 实际看到的现象）。"""
    def handler(request):
        return httpx.Response(200, text=CHALLENGE, headers={"server": "cloudflare"})

    async def go():
        transport = HttpxTransport(transport=httpx.MockTransport(handler))
        try:
            return await Fc2dbNetAdapter().fetch("FC2-1700401", transport)
        finally:
            await transport.aclose()
    assert asyncio.run(go()).status is SourceStatus.PARSE_ERROR


# ---------------------------------------------------------------- PPVDataBank

def test_ppvdatabank_page_is_parsed():
    metadata, error = parse_ppvdatabank_article(_ppv_page("1700402"), "FC2-1700402", "https://ppvdatabank.com/article/1700402/")
    assert error is None
    assert metadata.title == "テスト作品タイトル！" and metadata.release == "2026-06-12"
    assert metadata.runtime == 67 and metadata.publisher == "☆テスト販売者☆"
    assert metadata.thumb_urls == ("https://ppvdatabank.com/article/1700402/img/thumb.webp",)


def test_ppvdatabank_page_for_another_work_is_rejected():
    _metadata, error = parse_ppvdatabank_article(_ppv_page("1700402", aid="1700999"), "FC2-1700402", "u")
    assert error[0] is SourceStatus.INVALID_RESPONSE


@pytest.mark.parametrize("status,body,expected", [
    (200, None, SourceStatus.SUCCESS),
    (404, "<html><title>404 File Not Found</title></html>", SourceStatus.NOT_FOUND),
    (200, CHALLENGE, SourceStatus.BLOCKED),
])
def test_ppvdatabank_adapter_statuses(status, body, expected):
    url = "https://ppvdatabank.com/article/1700403/"
    result = _fetch(PpvDataBankAdapter(), "FC2-1700403", {url: (status, body or _ppv_page("1700403"))})
    assert result.status is expected


def test_registry_contains_the_new_source():
    assert set(build_registry().source_ids()) == {"fc2db_net", "javdb", "av123", "ppvdatabank", "javarchive"}


# ---------------------------------------------------------------- 配置

def test_an_old_config_gains_the_new_source_without_changing_anything_else(tmp_path):
    saved = {"sources": [{"source_id": "av123", "enabled": False, "base_url": None},
                         {"source_id": "fc2db_net", "enabled": True, "base_url": None},
                         {"source_id": "javdb", "enabled": True, "base_url": None}], "schema_version": 1}
    (tmp_path / "settings.json").write_text(json.dumps(saved), encoding="utf-8")
    raw = (tmp_path / "settings.json").read_bytes()
    settings = load_settings(tmp_path)
    assert [(s.source_id, s.enabled) for s in settings.sources] == [
        ("av123", False), ("fc2db_net", True), ("javdb", True), ("ppvdatabank", True), ("javarchive", True)]
    assert (tmp_path / "settings.json").read_bytes() == raw


def test_original_japanese_titles_come_first():
    assert title_priority(("av123", "javdb", "ppvdatabank", "fc2db_net")) == ("fc2db_net", "ppvdatabank", "javdb", "av123")
    assert AppSettings().validated().sources[1].source_id == "ppvdatabank"


# ---------------------------------------------------------------- 自检警告

def test_selfcheck_warns_when_a_source_is_restricted(tmp_path, monkeypatch):
    class _Reply:
        status_code, elapsed_ms = 200, 1.0

    class _Transport:
        def __init__(self, **_kw):
            pass

        async def get(self, url, **_kw):
            return _Reply()

        async def aclose(self):
            pass

    async def fake_test(settings, source_id, **_kw):
        verdict = {"fc2db_net": "restricted", "ppvdatabank": "ok"}.get(source_id, "not_found")
        return engines.SourceTestResult(source_id, verdict, "blocked/blocked", 0.0, 1.0)

    monkeypatch.setattr("fc2_metadata_core.http.httpx_client.HttpxTransport", _Transport)
    monkeypatch.setattr(engines, "run_source_test", fake_test)
    result = selfcheck.check_network(tmp_path)
    assert result.ok is True and result.verdict == "WARN"
    assert "fc2db_net" in result.warning and "不绕过" in result.warning
