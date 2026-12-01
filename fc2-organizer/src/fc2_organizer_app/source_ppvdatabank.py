"""rc5：PPVDataBank（ppvdatabank.com，「ppvデータ保管庫」）来源适配器（应用层；Core 零改动）。

依据：rc3 来源专项评估（METADATA_SOURCE_ASSESSMENT_20261201 §3.2）与 rc5 复核（2026-12-01）——无需登录、无验证页；
robots.txt 对 ``User-agent: *`` 为 ``Allow: /``，Content-Signal ``search=yes, ai-train=no, use=reference``（本软件为用户本人
整理媒体库查询资料，属于检索 / 参考用途，不用于 AI 训练）。标题为卖家原文（日文），与 fc2db.net 逐字一致；不存在的作品返回
真实的 HTTP 404。fc2db.net 在部分网络要求浏览器验证时，本来源可以补上同一份日文资料。

查询：一次 ``GET {base_url}/article/{digits}/``。页面结构（服务端渲染）::

    <div class="article_title sp_none"><a href="https://contents.fc2.com/aff.php?aid=<digits>&...">标题</a></div>
    <li>発売日 : 2026/6/12</li>  <li>再生時間 : 01:07:40</li>  <li>販売者 : <a href=".../channel/...">卖家</a></li>
    <img src="https://ppvdatabank.com/article/<digits>/img/thumb.webp">

只取：番号（必须与页面中的商品编号一致）、标题、发售日、时长、卖家（片商）、缩略图。不取样图、不取任何下载 / 广告链接。
"""

from __future__ import annotations

import re

from fc2_metadata_core.http.client import HttpTransportError, SourceHttpClient
from fc2_metadata_core.models.source_result import SourceResult, SourceStatus
from fc2_metadata_core.sources.adapters._common import (
    classify_page_response,
    clean_text,
    digits_of,
    duration_to_minutes,
    failure_result,
    with_field_sources,
)
from fc2_metadata_core.sources.base import SourceAdapter, require_canonical_number, transport_failure_result

__all__ = ["PpvDataBankAdapter", "parse_ppvdatabank_article"]

_MAX_PAGE_CHARS = 2_000_000
_TITLE_RE = re.compile(
    r'<div class="article_title[^"]*">\s*<a href="[^"]*?aid=([0-9]{1,12})[^"]*"[^>]*>([^<]{1,1000})</a>', re.IGNORECASE)
_RELEASE_RE = re.compile(r"<li>\s*発売日\s*[:：]\s*([0-9]{4})/([0-9]{1,2})/([0-9]{1,2})\s*</li>")
_DURATION_RE = re.compile(r"<li>\s*再生時間\s*[:：]\s*([0-9:]{4,9})\s*</li>")
_SELLER_RE = re.compile(r"<li>\s*販売者\s*[:：]\s*<a [^>]*>([^<]{1,200})</a>")
_THUMB_RE = re.compile(r'<img src="(https://ppvdatabank\.com/article/([0-9]{1,12})/img/thumb\.(?:webp|jpe?g|png))"',
                       re.IGNORECASE)


def parse_ppvdatabank_article(html_text: str, number: str, page_url: str, source_id: str = "ppvdatabank"):
    """``(metadata, None)`` 或 ``(None, (status, detail))``。页面中的商品编号必须等于请求的番号。"""
    text = html_text[:_MAX_PAGE_CHARS]
    title = _TITLE_RE.search(text)
    if title is None:
        return None, (SourceStatus.PARSE_ERROR, f"{source_id}: no article title found")
    if title.group(1) != digits_of(number):
        return None, (SourceStatus.INVALID_RESPONSE, f"{source_id}: page is for FC2-{title.group(1)}, requested {number}")
    title_text = clean_text(title.group(2))
    if not title_text:
        return None, (SourceStatus.PARSE_ERROR, f"{source_id}: empty title for {number}")
    release = _RELEASE_RE.search(text)
    duration = _DURATION_RE.search(text)
    seller = _SELLER_RE.search(text)
    thumb = _THUMB_RE.search(text)
    metadata = with_field_sources(
        source_id,
        number=number,
        title=title_text,
        publisher=clean_text(seller.group(1)) or None if seller else None,
        release=(f"{int(release.group(1)):04d}-{int(release.group(2)):02d}-{int(release.group(3)):02d}"
                 if release else None),
        runtime=duration_to_minutes(duration.group(1)) if duration else None,
        thumb_urls=(thumb.group(1),) if thumb and thumb.group(2) == digits_of(number) else (),
        source_urls=(page_url,),
    )
    return metadata, None


class PpvDataBankAdapter(SourceAdapter):
    source_id = "ppvdatabank"
    display_name = "PPVデータ保管庫 (ppvdatabank.com)"
    default_base_url = "https://ppvdatabank.com"

    def _lookup_url(self, number: str) -> str:
        return f"{self.base_url.rstrip('/')}/article/{digits_of(number)}/"

    async def fetch(self, number: str, client: SourceHttpClient) -> SourceResult:
        require_canonical_number(number)
        url = self._lookup_url(number)
        try:
            response = await client.get(url)
        except HttpTransportError as exc:
            return transport_failure_result(self.source_id, exc)
        failure = classify_page_response(self.source_id, number, response)
        if failure is not None:
            return failure
        metadata, error = parse_ppvdatabank_article(response.text, number, url, self.source_id)
        if metadata is None:
            status, detail = error
            return failure_result(self.source_id, status, detail, elapsed_ms=response.elapsed_ms)
        return SourceResult(source_id=self.source_id, status=SourceStatus.SUCCESS, metadata=metadata,
                            elapsed_ms=response.elapsed_ms)
