"""rc4 §5（EL-059）：图片格式兼容——JPEG / PNG / WebP。

来源（fc2db.net）的封面已改为 WebP / PNG；P4 图片阶段（CLOSED，冻结为 JPEG-only 输出）会以 ``content_type_mismatch``
拒收，导致整理“部分成功”。本模块在**应用层**包装图片 HTTP 客户端，在交给 P4 校验之前处理响应：

* 只根据实际字节（文件头）识别格式，不看扩展名、不信任声明的 Content-Type：
  JPEG ``FF D8 FF``；PNG ``89 50 4E 47 0D 0A 1A 0A``；WebP ``RIFF....WEBP``。
* JPEG：字节原样交给 P4（P4 照旧做结构校验与尺寸上限）。声明为其它图片类型但实际是 JPEG 时，只更正声明。
* PNG / WebP：用本地图像库 Pillow（MIT-CMU 许可，随安装包分发）完整解码，再编码为 JPEG（不带 EXIF / ICC；
  透明部分合成到白色背景；动画只取第一帧），交给 P4 按 JPEG 校验。媒体库文件名保持不变（``thumb.jpg`` 等）。
* 资源上限：单张响应字节数仍受 P4 的 16 MiB 上限；解码前先读图片头，宽或高超过 20000、或像素数超过
  ``MAX_CONVERT_PIXELS`` 时不解码；解码与编码在工作线程中进行，不阻塞事件循环。
* 失败不伪装成功：损坏、超限或无法转换的图片原样交给 P4（P4 必然拒收：``invalid_jpeg`` / ``content_type_mismatch``），
  同时在 :func:`failure_note` 中记录用户可读的确切原因（报告“缺口”栏显示）。声明为非图片类型（如 ``text/html``）的响应
  不做任何转换。
* 不改变图片角色替代规则：每个角色仍只使用自己的候选地址（P4 规则），本模块只处理单个响应。

本模块不写文件、不联网（网络请求仍由被包装的客户端完成）；记录的原因只在内存中、按地址保存（有上限），不写入日志或报告。
"""

from __future__ import annotations

import asyncio
import io
import threading
from collections import OrderedDict

from fc2_organizer.images.transport import ImageHttpResponse

__all__ = ["JPEG", "PNG", "WEBP", "MAX_CONVERT_PIXELS", "MAX_CONVERT_SIDE", "JPEG_QUALITY", "ImageConversionError",
           "sniff_format", "convert_to_jpeg", "ConvertingImageClient", "ensure_converting", "failure_note",
           "conversion_stats", "reset_conversion_records", "failure_text", "role_failure_text", "pillow_version"]

JPEG, PNG, WEBP = "jpeg", "png", "webp"
FORMAT_LABEL = {JPEG: "JPEG", PNG: "PNG", WEBP: "WebP", "gif": "GIF", "avif": "AVIF", "bmp": "BMP", "html": "HTML",
                "unknown": "未知格式"}
MAX_CONVERT_SIDE = 20_000            # 与 P4 的 JPEG 宽高上限一致
# R4-07：转换时的解码像素上限 1600 万（约 4000×4000；RGBA 约 64 MB，含中间副本的峰值约 200 MB）；封面通常不到 100 万像素。
# 同一进程内同时只做一个转换（_CONVERT_SLOT），并发条目数再高，转换内存也不叠加。
MAX_CONVERT_PIXELS = 16_000_000
JPEG_QUALITY = 90
_IMAGE_DECLARED = frozenset({"", "application/octet-stream", "image/jpeg", "image/jpg", "image/pjpeg", "image/png",
                             "image/x-png", "image/apng", "image/webp"})
_MAX_NOTES = 4096


def sniff_format(content: bytes) -> str:
    """按文件头判断格式：``jpeg`` / ``png`` / ``webp``，其它返回 ``gif`` / ``avif`` / ``bmp`` / ``html`` / ``unknown``。"""
    head = content[:32]
    if head[:3] == b"\xff\xd8\xff":
        return JPEG
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return PNG
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return WEBP
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[4:8] == b"ftyp" and head[8:12] in (b"avif", b"avis"):
        return "avif"
    if head[:2] == b"BM":
        return "bmp"
    if head.lstrip()[:1] == b"<":
        return "html"
    return "unknown"


class ImageConversionError(Exception):
    """转换失败。``reason``：``corrupt`` 损坏 / 无法解码；``too_large`` 超过像素上限；``decoder_missing`` 缺少 Pillow；
    ``encode_failed`` 无法编码为 JPEG。消息固定，不含图片内容。"""

    def __init__(self, reason: str) -> None:
        super().__init__(f"image conversion failed: {reason}")
        self.reason = reason


def pillow_version() -> str | None:
    try:
        import PIL
    except ImportError:
        return None
    return str(getattr(PIL, "__version__", "?"))


def convert_to_jpeg(content: bytes, fmt: str) -> bytes:
    """把 PNG / WebP 字节完整解码并编码为 JPEG。只允许 Pillow 使用对应的一个解码器（``formats=``）。"""
    if fmt not in (PNG, WEBP):
        raise ImageConversionError("unsupported")
    try:
        from PIL import Image
    except ImportError:
        raise ImageConversionError("decoder_missing") from None
    with _CONVERT_SLOT:
        return _convert_locked(Image, content, fmt)


_CONVERT_SLOT = threading.Lock()


def _convert_locked(Image, content: bytes, fmt: str) -> bytes:
    try:
        with Image.open(io.BytesIO(content), formats=[fmt.upper()]) as image:
            width, height = image.size
            if width <= 0 or height <= 0:
                raise ImageConversionError("corrupt")
            if width > MAX_CONVERT_SIDE or height > MAX_CONVERT_SIDE or width * height > MAX_CONVERT_PIXELS:
                raise ImageConversionError("too_large")
            image.load()                       # 完整解码：截断 / 损坏在这里失败，不生成半张图片
            rgb = _flatten(image)
    except ImageConversionError:
        raise
    except MemoryError:
        raise ImageConversionError("too_large") from None
    except Exception:  # noqa: BLE001 - Pillow 的各种解码错误（UnidentifiedImageError、OSError、SyntaxError ...）
        raise ImageConversionError("corrupt") from None
    try:
        buffer = io.BytesIO()
        rgb.save(buffer, "JPEG", quality=JPEG_QUALITY)
    except Exception:  # noqa: BLE001
        raise ImageConversionError("encode_failed") from None
    return buffer.getvalue()


_SIXTEEN_BIT = ("I;16", "I;16B", "I;16L", "I;16N")


def _flatten(image):
    """转为 RGB：带透明度的图片合成到白色背景（JPEG 不支持透明）；16 位灰度按比例缩到 8 位（R4-08：不能截断成纯白）。"""
    from PIL import Image
    if image.mode in _SIXTEEN_BIT or image.mode == "I":
        low, high = image.getextrema()
        if low < 0 or high > 65535:
            raise ImageConversionError("corrupt")
        scale = 1 / 257 if (image.mode in _SIXTEEN_BIT or high > 255) else 1
        return image.convert("I").point(lambda value: value * scale).convert("L").convert("RGB")
    if image.mode == "F":
        raise ImageConversionError("unsupported")
    has_alpha = image.mode in ("RGBA", "LA", "PA", "RGBa", "La") or (
        image.mode == "P" and "transparency" in image.info)
    if has_alpha:
        rgba = image.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


# ---------------------------------------------------------------- 记录（只在内存中；供报告说明原因与验收统计）

_lock = threading.Lock()
_notes: "OrderedDict[str, tuple[str, str]]" = OrderedDict()     # 地址 → (原因, 实际格式)
_stats: dict[str, int] = {}


def _record(url: str, reason: str | None, fmt: str, stat: str) -> None:
    with _lock:
        _stats[stat] = _stats.get(stat, 0) + 1
        if reason is None:
            _notes.pop(url, None)
            return
        _notes[url] = (reason, fmt)
        _notes.move_to_end(url)
        while len(_notes) > _MAX_NOTES:
            _notes.popitem(last=False)


def _forget(url: str) -> None:
    with _lock:
        _notes.pop(url, None)


def failure_note(url: str) -> tuple[str, str] | None:
    """该地址最近一次的格式处理失败原因 ``(reason, format)``；没有失败记录返回 ``None``。"""
    with _lock:
        return _notes.get(url)


def conversion_stats() -> dict[str, int]:
    """本进程内的格式处理计数（例：``jpeg_passthrough``、``webp_converted``、``webp_failed_corrupt``）。"""
    with _lock:
        return dict(_stats)


def reset_conversion_records() -> None:
    with _lock:
        _notes.clear()
        _stats.clear()


_REASON_TEXT = {
    "corrupt": "{fmt} 图片已损坏或无法解码，未生成文件",
    "too_large": "{fmt} 图片尺寸超过转换上限（宽高各 ≤ 20000、总像素 ≤ 1600 万），未转换",
    "decoder_missing": "缺少图片解码组件 Pillow（安装包不完整，请重新安装），{fmt} 图片未转换",
    "encode_failed": "{fmt} 图片无法编码为 JPEG，未生成文件",
    "unsupported": "图片格式不受支持（{fmt}；只支持 JPEG / PNG / WebP）",
}

_KIND_TEXT = {
    "http_status": "服务器返回 HTTP {status}",
    "timeout": "下载超时",
    "connection_error": "无法连接图片服务器",
    "redirect_limit": "重定向次数过多",
    "transport_error": "下载失败",
    "too_large": "图片超过 16 MiB 上限",
    "total_bytes_limit": "本条图片总量超过上限",
    "content_type_mismatch": "服务器返回的不是图片",
    "invalid_jpeg": "图片已损坏或格式不受支持",
    "invalid_dimensions": "图片尺寸超出限制",
    "invalid_url": "图片地址无效",
    "unsafe_url": "图片地址不安全，未请求",
    "candidate_limit": "候选地址过多，未请求",
}


def failure_text(failure, url: str | None) -> str:
    """一个图片候选失败的用户可读原因：优先用本模块记录的格式处理原因，否则按 P4 的失败类别。"""
    note = failure_note(url) if url else None
    if note is not None:
        reason, fmt = note
        return _REASON_TEXT.get(reason, "图片处理失败").format(fmt=FORMAT_LABEL.get(fmt, fmt))
    kind = getattr(getattr(failure, "kind", None), "value", "")
    return _KIND_TEXT.get(kind, "下载失败").format(status=getattr(failure, "http_status", ""))


_ROLE_FIELD = {"poster": "poster_urls", "fanart": "fanart_urls", "thumb": "thumb_urls", "extrafanart": "extrafanart"}


def role_failure_text(failures, role: str, metadata) -> str | None:
    """某个角色最后一个失败候选的原因（用户可读）；该角色没有失败返回 ``None``。``metadata`` 用于找回候选地址。"""
    mine = [f for f in failures or () if getattr(getattr(f, "role", None), "value", None) == role]
    if not mine:
        return None
    failure = mine[-1]
    urls = getattr(metadata, _ROLE_FIELD.get(role, ""), ()) if metadata is not None else ()
    index = getattr(failure, "candidate_index", -1)
    url = urls[index] if isinstance(urls, tuple) and 0 <= index < len(urls) else None
    return failure_text(failure, url)


# ---------------------------------------------------------------- 客户端包装

class ConvertingImageClient:
    """包装任意 ``ImageHttpClient``（生产为 ``HttpxImageClient``）。``get`` 先由内层完成网络请求，再处理格式。"""

    def __init__(self, inner) -> None:
        self._inner = inner

    @property
    def inner(self):
        return self._inner

    @property
    def closed(self) -> bool:
        return bool(getattr(self._inner, "closed", False))

    async def aclose(self) -> None:
        await self._inner.aclose()

    async def __aenter__(self) -> "ConvertingImageClient":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    async def get(self, url: str, *, deadline_seconds: float, max_redirects: int, max_bytes: int):
        _forget(url)      # R4-06：每次请求先清除该地址以前的格式处理原因，报告只反映本次结果
        response = await self._inner.get(url, deadline_seconds=deadline_seconds, max_redirects=max_redirects,
                                         max_bytes=max_bytes)
        if type(response) is not ImageHttpResponse or response.status_code != 200 or not response.content:
            return response
        declared = (response.content_type or "").split(";", 1)[0].strip().lower()
        if declared not in _IMAGE_DECLARED and not declared.startswith("image/"):
            return response                       # 声明为非图片（HTML / JSON ...）：不转换，由 P4 拒收
        fmt = sniff_format(response.content)
        if fmt == JPEG:
            _record(url, None, fmt, "jpeg_passthrough")
            if declared not in ("image/jpeg", "image/jpg", "image/pjpeg"):
                return ImageHttpResponse(status_code=200, content_type="image/jpeg", content=response.content)
            return response
        if fmt not in (PNG, WEBP):
            _record(url, "unsupported", fmt, f"{fmt}_unsupported")
            return response                       # P4 拒收；原因已记录
        try:
            converted = await asyncio.to_thread(convert_to_jpeg, response.content, fmt)
            if len(converted) > max_bytes:        # 转换结果同样受单张字节上限约束
                raise ImageConversionError("too_large")
        except ImageConversionError as exc:
            _record(url, exc.reason, fmt, f"{fmt}_failed_{exc.reason}")
            # 原字节、声明清空：P4 按字节判断，必然以 invalid_jpeg 拒收——不会生成伪成功的文件
            return ImageHttpResponse(status_code=200, content_type=None, content=response.content)
        _record(url, None, fmt, f"{fmt}_converted")
        return ImageHttpResponse(status_code=200, content_type="image/jpeg", content=converted)


def ensure_converting(client):
    """把图片客户端包装为 :class:`ConvertingImageClient`（已包装的原样返回；``None`` 原样返回）。"""
    if client is None or isinstance(client, ConvertingImageClient):
        return client
    return ConvertingImageClient(client)
