"""rc6（Owner 2026-12-02：“目录中最好还可以下载对应的封面图片”）：封面图片。

来源通常只提供缩略图（``thumb.jpg``），不提供 ``poster``；而 Kodi / Jellyfin 等播放器把 ``poster.jpg`` 当作影片封面。
作品目录里有缩略图、没有 ``poster.jpg`` 时，把缩略图**复制**为 ``poster.jpg``（不覆盖、不下载、只复制本软件刚写入的 JPEG 文件）。
这是 Owner 对 OD-3（不跨角色替代）的明确调整——只针对“封面文件是否存在”；P4 的图片获取规则（每个角色只用自己的候选地址）不变。

演员图片：当前所有来源都不提供演员照片（FC2 作品多为素人，来源只有演员姓名，没有照片地址），所以无法下载；
来源提供时再按同样方式处理，本版本不编造。
"""

from __future__ import annotations

import os

from fc2_organizer.materialization import ArtifactKind, materialize_artifact
from fc2_organizer.materialization.models import ArtifactWriteRequest

__all__ = ["MAX_COVER_BYTES", "poster_from_thumb"]

MAX_COVER_BYTES = 16 * 1024 * 1024        # 与图片获取的单张上限一致


def poster_from_thumb(directory: str, *, thumb_name: str = "thumb.jpg", poster_name: str = "poster.jpg") -> str | None:
    """作品目录有 ``thumb.jpg`` 而没有 ``poster.jpg`` 时，复制为 ``poster.jpg`` 并返回新文件路径；否则（或失败）返回 ``None``。
    永不覆盖已有条目（用 P4 的 O_EXCL 写入原语）；缩略图不是常规 JPEG 文件时不复制。"""
    thumb, poster = os.path.join(directory, thumb_name), os.path.join(directory, poster_name)
    try:
        if os.path.lexists(poster) or os.path.islink(thumb) or not os.path.isfile(thumb):
            return None
        if os.path.getsize(thumb) > MAX_COVER_BYTES:
            return None
        with open(thumb, "rb") as handle:
            data = handle.read(MAX_COVER_BYTES + 1)
        if data[:3] != b"\xff\xd8\xff" or len(data) > MAX_COVER_BYTES:
            return None
        materialize_artifact(ArtifactWriteRequest(ArtifactKind.POSTER, poster, data))
    except Exception:        # noqa: BLE001 — 封面是可选附属动作：任何失败（含杀毒占用、磁盘满的 MaterializationError）都不能拖垮整轮（R6-02）
        return None
    return poster
