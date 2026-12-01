"""rc5（Owner 2026-12-01 真实反馈）：识别 Cloudflare 新版验证页“One moment, please...”，按“访问受限”处理。

背景：fc2db.net 对部分网络（按来访网络与客户端特征）先返回 Cloudflare 的人机验证页（标题 ``One moment, please...``，约 13 KB，
需要浏览器执行脚本）。Core（CLOSED）只认识 ``Just a moment...`` / ``Attention required`` 两种标题，于是这一页落到解析阶段，
被报成“解析失败（网站结构可能已变化）”——原因错误、会误导用户，熔断也不会生效。

本模块在应用层包装元数据传输：若响应**开头**的 ``<title>`` 是已知的 Cloudflare 验证页标题，并且页面带有 Cloudflare
验证脚本的标记，就给响应补上 Cloudflare 自己的 ``cf-mitigated: challenge`` 响应头，交回 Core 的既有规则判定为
``BLOCKED``（“anti-bot challenge … not bypassed”，不重试，计入熔断）。

不做任何绕过：不执行脚本、不伪装浏览器、不读取浏览器 Cookie、不重试验证页。真实作品页即使含有年龄确认浮层与 Turnstile
脚本（fc2db 的正常页面就是这样），只要标题不是验证页标题，就原样交给 Core 解析。
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Mapping

from fc2_metadata_core.http.client import HttpResponse

__all__ = ["CHALLENGE_TITLES", "is_challenge_page", "ChallengeAwareTransport"]

CHALLENGE_TITLES = ("one moment, please", "just a moment", "attention required", "please wait")
_SCAN_CHARS = 4000
_TITLE_RE = re.compile(r"<title[^>]*+>\s*+([^<]{0,80})", re.IGNORECASE)
_CLOUDFLARE_MARKERS = ("challenge-platform", "cdn-cgi/challenge", "__cf_chl", "cf_chl_", "cf-turnstile",
                       "challenges.cloudflare.com")


def is_challenge_page(response: HttpResponse) -> bool:
    head = (response.text or "")[:_SCAN_CHARS]
    title = _TITLE_RE.search(head)
    if title is None or not title.group(1).strip().lower().startswith(CHALLENGE_TITLES):
        return False
    lowered = (response.text or "").lower()
    server = {k.lower(): v for k, v in response.headers.items()}.get("server", "").lower()
    return "cloudflare" in server or any(marker in lowered for marker in _CLOUDFLARE_MARKERS)


class ChallengeAwareTransport:
    """包装 ``SourceHttpClient``（生产为 ``HttpxTransport``）；只改变验证页的分类，不改变其它任何响应。"""

    def __init__(self, inner) -> None:
        self._inner = inner

    async def get(self, url: str, *, headers: Mapping[str, str] | None = None, timeout: float | None = None):
        response = await self._inner.get(url, headers=headers, timeout=timeout)
        if isinstance(response, HttpResponse) and is_challenge_page(response):
            marked = dict(response.headers)
            marked["cf-mitigated"] = "challenge"
            return replace(response, headers=marked)
        return response

    async def aclose(self) -> None:
        await self._inner.aclose()

    async def __aenter__(self) -> "ChallengeAwareTransport":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()
