"""rc4 §5（EL-059）：JPEG / PNG / WebP 图片格式兼容。全部图片由 Pillow 现场生成（普通合成图片）。

覆盖：按实际字节识别格式；PNG / WebP 完整解码后转为 JPEG（P4 结构校验通过、尺寸不变）；JPEG 原样通过；损坏 / 超限 /
不支持的格式明确失败且不生成文件；真实 P4 整理链路与批量重刮链路中 WebP / PNG 封面写成 ``*.jpg``；报告写明真实原因。
"""

from __future__ import annotations

import asyncio
import io
import os
from pathlib import Path

import httpx
import pytest
from PIL import Image

from fc2_organizer.images.errors import ImageJpegError
from fc2_organizer.images.jpeg import validate_acquired_image
from fc2_organizer.images.transport import HttpxImageClient, ImageHttpResponse
from fc2_organizer_app import imaging
from fc2_organizer_app.engines import EngineBundle, ProgressEngine
from fc2_organizer_app.imaging import (
    ConvertingImageClient,
    ImageConversionError,
    convert_to_jpeg,
    ensure_converting,
    sniff_format,
)
from fc2_organizer_app.report import result_rows
from fc2_organizer_app.rescrape import rescrape, scan_library
from fc2_organizer_app.settings import AppSettings
from fc2_organizer_app.workflow import OrganizerSession

from app_rc4 import _images as img
from app_v1._support import Lab, success_film
from phase4_acceptance._corpus import IMAGE_HOST


@pytest.fixture(autouse=True)
def _fresh_records():
    imaging.reset_conversion_records()
    yield
    imaging.reset_conversion_records()


# ---------------------------------------------------------------- 识别与转换（纯函数）

def test_sniff_uses_bytes_not_names():
    assert sniff_format(img.jpeg()) == "jpeg"
    assert sniff_format(img.png()) == "png"
    assert sniff_format(img.webp()) == "webp"
    assert sniff_format(img.make("GIF", mode="P")) == "gif"
    assert sniff_format(b"<!doctype html><html>") == "html"
    assert sniff_format(b"\x00\x01garbage") == "unknown"


@pytest.mark.parametrize("source", [
    pytest.param(lambda: img.png(), id="png-rgb"),
    pytest.param(lambda: img.png(mode="RGBA"), id="png-rgba"),
    pytest.param(lambda: img.png(mode="P"), id="png-palette-transparent"),
    pytest.param(lambda: img.png(mode="L"), id="png-gray"),
    pytest.param(lambda: img.webp(), id="webp-lossy"),
    pytest.param(lambda: img.webp(lossless=True), id="webp-lossless"),
    pytest.param(lambda: img.webp(mode="RGBA"), id="webp-alpha"),
])
def test_png_and_webp_convert_to_a_real_jpeg_that_p4_accepts(source):
    data = source()
    fmt = sniff_format(data)
    out = convert_to_jpeg(data, fmt)
    assert out[:3] == b"\xff\xd8\xff" and out != data
    info = validate_acquired_image(out, "image/jpeg")          # P4 冻结的 JPEG 结构校验
    assert (info.width, info.height) == (64, 48)
    assert img.decode_size(out) == ("JPEG", (64, 48))           # 完整可解码，不是只换了扩展名


def test_transparent_pixels_become_white_not_black():
    out = convert_to_jpeg(img.png(mode="RGBA"), "png")
    with Image.open(io.BytesIO(out)) as image:
        r, g, b = image.convert("RGB").getpixel((5, 5))
    assert min(r, g, b) > 240


@pytest.mark.parametrize("fmt,data", [
    ("png", img.truncated(img.png((300, 200)))),
    ("webp", img.truncated(img.webp((300, 200)))),
    ("webp", b"RIFF\x10\x00\x00\x00WEBPVP8 garbage-garbage"),
    ("png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 40),
])
def test_corrupt_images_fail_explicitly(fmt, data):
    with pytest.raises(ImageConversionError) as caught:
        convert_to_jpeg(data, fmt)
    assert caught.value.reason == "corrupt"


def test_declared_size_is_checked_before_decoding():
    with pytest.raises(ImageConversionError) as caught:
        convert_to_jpeg(img.png_with_header_size(30000, 10), "png")
    assert caught.value.reason == "too_large"


def test_pixel_cap_applies(monkeypatch):
    monkeypatch.setattr(imaging, "MAX_CONVERT_PIXELS", 1000)
    with pytest.raises(ImageConversionError) as caught:
        convert_to_jpeg(img.webp((64, 48)), "webp")
    assert caught.value.reason == "too_large"


def test_missing_decoder_is_reported_not_hidden(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def no_pil(name, *args, **kwargs):
        if name == "PIL" or name.startswith("PIL."):
            raise ImportError("blocked for test")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_pil)
    with pytest.raises(ImageConversionError) as caught:
        convert_to_jpeg(img.png(), "png")
    assert caught.value.reason == "decoder_missing"


# ---------------------------------------------------------------- 客户端包装（单个响应）

class _Inner:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []
        self.closed = False

    async def get(self, url, *, deadline_seconds, max_redirects, max_bytes):
        self.calls.append(url)
        return self.responses[url]

    async def aclose(self):
        self.closed = True


def _get(client, url, max_bytes=16 * 1024 * 1024):
    return asyncio.run(client.get(url, deadline_seconds=5.0, max_redirects=2, max_bytes=max_bytes))


def _ok(ct, body):
    return ImageHttpResponse(status_code=200, content_type=ct, content=body)


def test_wrapper_converts_and_relabels_by_content():
    jpg, png, webp = img.jpeg(), img.png(), img.webp()
    inner = _Inner({"u/jpg": _ok("image/jpeg", jpg), "u/png": _ok("image/png", png), "u/webp": _ok("image/webp", webp),
                    "u/webp-undeclared": _ok(None, webp), "u/jpeg-labelled-webp": _ok("image/webp", jpg),
                    "u/octet": _ok("application/octet-stream", png)})
    client = ConvertingImageClient(inner)
    assert _get(client, "u/jpg").content == jpg                              # JPEG 原样，不重新编码
    same = _get(client, "u/jpeg-labelled-webp")
    assert same.content == jpg and same.content_type == "image/jpeg"         # 只更正声明
    for url in ("u/png", "u/webp", "u/webp-undeclared", "u/octet"):
        response = _get(client, url)
        assert response.content_type == "image/jpeg" and response.content[:3] == b"\xff\xd8\xff", url
        validate_acquired_image(response.content, response.content_type)
    stats = imaging.conversion_stats()
    assert stats["png_converted"] == 2 and stats["webp_converted"] == 2 and stats["jpeg_passthrough"] == 2


def test_wrapper_never_turns_a_broken_or_foreign_body_into_a_jpeg():
    bad_webp = img.truncated(img.webp((300, 200)))
    inner = _Inner({"u/bad": _ok("image/webp", bad_webp), "u/gif": _ok("image/gif", img.make("GIF", mode="P")),
                    "u/html-png": _ok("text/html", img.png()), "u/404": ImageHttpResponse(404, "text/html", b"")})
    client = ConvertingImageClient(inner)
    bad = _get(client, "u/bad")
    assert bad.content == bad_webp and bad.content_type is None
    with pytest.raises(ImageJpegError):
        validate_acquired_image(bad.content, bad.content_type)               # P4 必然拒收
    assert imaging.failure_note("u/bad") == ("corrupt", "webp")
    assert _get(client, "u/gif").content_type == "image/gif"                 # 不支持：原样交给 P4 拒收
    assert imaging.failure_note("u/gif") == ("unsupported", "gif")
    html = _get(client, "u/html-png")
    assert html.content_type == "text/html" and imaging.failure_note("u/html-png") is None   # 非图片声明：不转换
    assert _get(client, "u/404").status_code == 404


def test_converted_output_obeys_the_per_image_byte_cap():
    inner = _Inner({"u/png": _ok("image/png", img.png((400, 300)))})
    response = _get(ConvertingImageClient(inner), "u/png", max_bytes=200)
    assert response.content_type is None and imaging.failure_note("u/png") == ("too_large", "png")


def test_r4_06_a_later_outcome_replaces_an_old_failure_reason():
    inner = _Inner({"u/x": _ok("image/webp", img.truncated(img.webp((300, 200))))})
    client = ConvertingImageClient(inner)
    _get(client, "u/x")
    assert imaging.failure_note("u/x") == ("corrupt", "webp")
    inner.responses["u/x"] = ImageHttpResponse(404, "text/html", b"")
    _get(client, "u/x")
    assert imaging.failure_note("u/x") is None                               # 报告按 P4 的 http_status 说明


def test_r4_08_sixteen_bit_grayscale_is_scaled_not_clipped():
    image = Image.frombytes("I;16", (32, 32), (30000).to_bytes(2, "little") * (32 * 32))
    assert image.getextrema() == (30000, 30000)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    out = convert_to_jpeg(buffer.getvalue(), "png")
    with Image.open(io.BytesIO(out)) as converted:
        r, g, b = converted.convert("RGB").getpixel((10, 10))
    assert 100 < r < 140 and r == g == b                                     # 30000 / 65535 ≈ 0.46 → 约 117


def test_wrapping_is_idempotent_and_close_is_delegated():
    inner = _Inner({})
    client = ensure_converting(inner)
    assert ensure_converting(client) is client and ensure_converting(None) is None
    asyncio.run(client.aclose())
    assert inner.closed


# ---------------------------------------------------------------- 真实 P4 整理链路 / 批量重刮链路

def _routes(lab: Lab, payloads: dict[str, tuple[str, bytes]]):
    async def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url in payloads:
            content_type, body = payloads[url]
            return httpx.Response(200, headers={"content-type": content_type}, content=body)
        return await lab.routes.handler(request)
    return handler


def _session(lab: Lab, handler) -> OrganizerSession:
    bundle = EngineBundle(engine=ProgressEngine(lab.sources.engine()), mode="builtin", _closers=())
    client = HttpxImageClient(transport=httpx.MockTransport(handler))
    return OrganizerSession(AppSettings(name_with_title=False), str(lab.library), home=lab.home, engine_bundle=bundle, image_client=client)


def _organize(lab: Lab, handler):
    async def scenario():
        async with _session(lab, handler) as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            return await session.execute(round_)
    return lab.run(scenario())


def _url(key, role, ext):
    return f"{IMAGE_HOST}/{key}/{role}0-real.{ext}"


def test_the_twelve_partial_class_is_fixed_webp_and_png_covers_complete_the_organize(tmp_path):
    """EL-059 复现条件：来源只提供 WebP / PNG 的 thumb。rc3：部分成功（content_type_mismatch）；rc4：成功，thumb.jpg 为真实 JPEG。"""
    films = [success_film("w", "FC2-PPV-1700001.mp4", "FC2-1700001",
                          images=dict(poster=(), fanart=(), thumb=(_url("w", "thumb", "webp"),), extra=())),
             success_film("p", "FC2-PPV-1700002.mp4", "FC2-1700002",
                          images=dict(poster=(_url("p", "poster", "png"),), fanart=(), thumb=(_url("p", "thumb", "webp"),),
                                      extra=())),
             success_film("j", "FC2-PPV-1700003.mp4", "FC2-1700003",
                          images=dict(poster=(), fanart=(), thumb=(_url("j", "thumb", "jpg"),), extra=()))]
    lab = Lab(tmp_path, films)
    payloads = {_url("w", "thumb", "webp"): ("image/webp", img.webp((120, 90))),
                _url("p", "poster", "png"): ("image/png", img.png((80, 120), mode="RGBA")),
                _url("p", "thumb", "webp"): ("image/webp", img.webp((120, 90), lossless=True)),
                _url("j", "thumb", "jpg"): ("image/jpeg", img.jpeg((120, 90)))}
    run = _organize(lab, _routes(lab, payloads))
    rows = {Path(r.source_path).name: r for r in result_rows(run)}
    assert {name: r.status_code for name, r in rows.items()} == {
        "FC2-PPV-1700001.mp4": "SUCCESS", "FC2-PPV-1700002.mp4": "SUCCESS", "FC2-PPV-1700003.mp4": "SUCCESS"}
    tree = lab.tree(lab.library)
    for number, role, size in (("FC2-1700001", "thumb", (120, 90)), ("FC2-1700002", "poster", (80, 120)),
                               ("FC2-1700002", "thumb", (120, 90)), ("FC2-1700003", "thumb", (120, 90))):
        names = [n for n in tree if n.startswith(number + "/") and n.endswith(f"{role}.jpg")]
        assert len(names) == 1, (number, role, tree)                       # 文件名保持 *.jpg（媒体库兼容）
        assert img.decode_size((lab.library / names[0]).read_bytes()) == ("JPEG", size)
    jpeg_file = next(n for n in tree if n.startswith("FC2-1700003/") and n.endswith("thumb.jpg"))
    assert (lab.library / jpeg_file).read_bytes() == payloads[_url("j", "thumb", "jpg")][1]   # JPEG 原样保存


def test_a_corrupt_webp_cover_is_reported_and_never_written(tmp_path):
    films = [success_film("c", "FC2-PPV-1700011.mp4", "FC2-1700011",
                          images=dict(poster=(), fanart=(), thumb=(_url("c", "thumb", "webp"),), extra=()))]
    lab = Lab(tmp_path, films)
    payloads = {_url("c", "thumb", "webp"): ("image/webp", img.truncated(img.webp((300, 200))))}
    run = _organize(lab, _routes(lab, payloads))
    row = result_rows(run)[0]
    assert row.status_code == "PARTIAL"                                      # 不伪装成功
    assert "thumb 未取得（WebP 图片已损坏或无法解码，未生成文件）" in row.gaps
    assert not [n for n in lab.tree(lab.library) if n.endswith("thumb.jpg")]
    assert [n for n in lab.tree(lab.library) if n.endswith(".mp4")]         # 影片照常入库


def test_rescrape_fills_a_missing_webp_thumb_as_jpeg(tmp_path):
    films = [success_film("r", "FC2-PPV-1700021.mp4", "FC2-1700021",
                          images=dict(poster=(), fanart=(), thumb=(_url("r", "thumb", "webp"),), extra=()))]
    lab = Lab(tmp_path, films)
    handler = _routes(lab, {_url("r", "thumb", "webp"): ("image/webp", img.webp((64, 64)))})
    _organize(lab, handler)
    thumb = next(lab.library / n for n in lab.tree(lab.library) if n.endswith("thumb.jpg"))
    thumb.unlink()
    client = HttpxImageClient(transport=httpx.MockTransport(handler))

    async def go():
        try:
            return await rescrape(scan_library(str(lab.library)).entries, engine=ProgressEngine(lab.sources.engine()),
                                  image_client=client, mode="images")
        finally:
            await client.aclose()
    outcomes = asyncio.run(go())
    # 来源从不提供 poster / fanart（EL-061 既有行为），所以整体为 PARTIAL；关键是 thumb 已补写为真实 JPEG、没有 thumb 缺口
    assert [o.status_code for o in outcomes] in (["SUCCESS"], ["PARTIAL"])
    assert img.decode_size(thumb.read_bytes()) == ("JPEG", (64, 64))
    # rc6：整理时已经由缩略图复制出 poster.jpg，所以只缺被删除的缩略图；来源仍不提供 fanart
    assert (thumb.parent / "poster.jpg").is_file()
    assert [os.path.basename(p) for p in outcomes[0].written] == [thumb.name]
    assert not [g for g in outcomes[0].gaps if g.startswith("thumb")]
    assert set(outcomes[0].gaps) == {"来源未提供 fanart"}
