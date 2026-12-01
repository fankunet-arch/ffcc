"""rc5：JavArchive（javarchive.com）**最后兜底**来源（应用层；Core 零改动）。

依据：rc3 来源专项评估 §3.2（无登录、无验证页、robots 对 ``*`` 不限制；7/7 有效番号命中，含现有来源都没有的作品）与
rc5 复核（2026-12-01：FC2-4824605 在 fc2db 之外只有本站收录）。Owner 2026-12-01 指示“必须让刮削器可以执行任务”。

性质与限制（如实说明）：这是转载博客，同一作品可能有多条转载，标题由转载者填写（通常是卖家原文，可能被删减），日期不可靠；
页面含有下载链接与广告——本适配器**只读取番号与标题**，不读取、不跟随任何其它链接，不取图片（转载图床常 404）。
因此它只作“所有其它来源都没有结果时”的兜底（见 ``engines.FallbackEngine``），用户可在设置中停用。

查询（2 个请求）：``GET /search?q=FC2-PPV-<digits>`` → 取第一个路径为 ``/<id>-FC2-PPV-<digits>-….html`` 或
``/<id>-FC2PPV-<digits>-….html`` 的文章（番号必须完全相同，搜索本身是模糊匹配）→ ``GET`` 文章页 → ``<h1>`` 中
``FC2-PPV-<digits> <标题>``。
"""

from __future__ import annotations

import html
import re
from urllib.parse import quote

from fc2_metadata_core.http.client import HttpTransportError, SourceHttpClient
from fc2_metadata_core.models.source_result import SourceResult, SourceStatus
from fc2_metadata_core.sources.adapters._common import classify_page_response, clean_text, digits_of, failure_result, \
    with_field_sources
from fc2_metadata_core.sources.base import SourceAdapter, require_canonical_number, transport_failure_result

__all__ = ["JavArchiveAdapter", "article_path", "parse_javarchive_article"]

_MAX_PAGE_CHARS = 3_000_000


def article_path(search_html: str, digits: str) -> str | None:
    pattern = re.compile(r'href="(/[0-9]{1,12}-FC2-?PPV-' + re.escape(digits) + r'-[^"]{0,600}\.html)"', re.IGNORECASE)
    match = pattern.search(search_html[:_MAX_PAGE_CHARS])
    return html.unescape(match.group(1)) if match else None


def parse_javarchive_article(html_text: str, number: str, page_url: str, source_id: str = "javarchive"):
    digits = digits_of(number)
    head = re.search(r"<h1[^>]*>([\s\S]{0,3000}?)</h1>", html_text[:_MAX_PAGE_CHARS])
    candidates = []
    if head is not None:
        attr = re.search(r'title="([^"]{1,1000})"', head.group(1))
        if attr:
            candidates.append(html.unescape(attr.group(1)))
        candidates.append(clean_text(head.group(1)))
    title_tag = re.search(r"<title>([^<]{1,1000})</title>", html_text[:20000])
    if title_tag:
        candidates.append(re.sub(r"\s*-\s*JavArchive\s*$", "", html.unescape(title_tag.group(1))))
    for text in candidates:
        match = re.match(r"\s*FC2[- ]?PPV[- ]?([0-9]{5,8})\s+(.+)", text)
        if match is None:
            continue
        if match.group(1) != digits:
            return None, (SourceStatus.INVALID_RESPONSE, f"{source_id}: page is for FC2-{match.group(1)}, requested {number}")
        title = clean_text(match.group(2))
        if title:
            return with_field_sources(source_id, number=number, title=title, source_urls=(page_url,)), None
    return None, (SourceStatus.PARSE_ERROR, f"{source_id}: no 'FC2-PPV-N title' heading found")


class JavArchiveAdapter(SourceAdapter):
    source_id = "javarchive"
    display_name = "JavArchive（javarchive.com，最后兜底）"
    default_base_url = "https://javarchive.com"

    async def fetch(self, number: str, client: SourceHttpClient) -> SourceResult:
        require_canonical_number(number)
        digits = digits_of(number)
        base = self.base_url.rstrip("/")
        search_url = f"{base}/search?q=FC2-PPV-{digits}"
        try:
            response = await client.get(search_url)
        except HttpTransportError as exc:
            return transport_failure_result(self.source_id, exc)
        failure = classify_page_response(self.source_id, number, response)
        if failure is not None:
            return failure
        path = article_path(response.text, digits)
        if path is None:
            return failure_result(self.source_id, SourceStatus.NOT_FOUND, f"{self.source_id}: no article for {number}",
                                  elapsed_ms=response.elapsed_ms)
        article_url = base + quote(path, safe="/-._~%")
        try:
            article = await client.get(article_url)
        except HttpTransportError as exc:
            return transport_failure_result(self.source_id, exc)
        failure = classify_page_response(self.source_id, number, article)
        if failure is not None:
            return failure
        metadata, error = parse_javarchive_article(article.text, number, article_url, self.source_id)
        elapsed = response.elapsed_ms + article.elapsed_ms
        if metadata is None:
            status, detail = error
            return failure_result(self.source_id, status, detail, elapsed_ms=elapsed)
        return SourceResult(source_id=self.source_id, status=SourceStatus.SUCCESS, metadata=metadata, elapsed_ms=elapsed)
