"""批量重刮 / 资料补全（rc3 工作包 C；规格书“扫描、刮削、重刮 … 都必须支持批量”）。

对象：已经按 FFCC 默认布局整理好的媒体库（``<库>/<番号>/<番号>.<ext>``，附属文件 ``<番号>.nfo``、``poster.jpg``、``fanart.jpg``、
``thumb.jpg``、``extrafanart/``）。

* ``scan_library()`` **只读**：识别已入库影片、现有 NFO / 图片、缺失的附属文件、无法识别番号的影片、不在整理布局中的视频、
  同号等异常条目。不联网、不写任何文件。
* ``rescrape()`` 复用现有链路（Phase 3 ``BatchScheduler`` + P4 规划 / 发布 / NFO / 图片获取 / 产物清单），**不建第二套刮削系统**；
  写入只用 P4-C6 的 ``materialize_artifact``（O_EXCL 临时文件 + 不可替换的发布）：**只创建不存在的文件，绝不覆盖**。
* 不移动、不改名视频；不改变目录结构；不删除任何文件；已完整的条目不联网直接跳过。
* “重新获取元数据”模式不覆盖已有 NFO：只在影片旁生成 ``<番号>.nfo.ffcc-candidate[-N]`` 更新候选稿（扩展名不是 ``.nfo``，
  媒体服务器不会读取），并给出标题等字段的变化摘要；是否替换由用户手工决定。覆盖既有附属文件属于独立安全边界，本版本不提供。
* 写入期间持有媒体库目录锁（与整理互斥）；停止请求在当前小批（默认 20 个条目）完成后生效。
"""

from __future__ import annotations

import asyncio
import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from fc2_metadata_core.batch import BatchConfig, BatchScheduler
from fc2_metadata_core.normalize import normalize_fc2_number
from fc2_organizer.orchestration.recognition import fc2_recognition_text
from fc2_organizer.discovery import DiscoveredMediaItem, discover_media
from fc2_organizer.images import ImageAcquisitionPolicy, ImageAcquisitionResult
from fc2_organizer.images.acquisition import acquire_images
from fc2_organizer.materialization import ArtifactKind, TargetExistsError, materialize_artifact
from fc2_organizer.materialization.models import ArtifactWriteRequest
from fc2_organizer.orchestration.models import ItemIssue
from fc2_organizer.orchestration.stages import (
    manifest_stage,
    metadata_outcome,
    nfo_stage,
    plan_stage,
    publication_stage,
)
from fc2_organizer.planning import OutputPolicy

from fc2_organizer_app.covers import poster_from_thumb
from fc2_organizer_app.imaging import ensure_converting, role_failure_text
from fc2_organizer_app.locks import BusyError, directory_lock

__all__ = ["MODES", "MODE_TEXT", "LibraryEntry", "LibraryScan", "RescrapeOutcome", "RescrapeError",
           "scan_library", "rescrape", "needs_work", "CANDIDATE_SUFFIX"]

MODES = ("missing", "nfo", "images", "refresh")
MODE_TEXT = {"missing": "仅补缺失（NFO 与图片，默认）", "nfo": "仅处理 NFO（只补缺失的 NFO）",
             "images": "仅补充图片（只补缺失的图片）",
             "refresh": "重新获取元数据（生成 NFO 更新候选稿，不覆盖现有 NFO）"}
ROLES = ("nfo", "poster", "fanart", "thumb", "extrafanart")
_MODE_ROLES = {"missing": set(ROLES), "nfo": {"nfo"}, "images": {"poster", "fanart", "thumb", "extrafanart"},
               "refresh": {"nfo"}}
_KIND_ROLE = {ArtifactKind.NFO: "nfo", ArtifactKind.POSTER: "poster", ArtifactKind.FANART: "fanart",
              ArtifactKind.THUMB: "thumb", ArtifactKind.EXTRAFANART: "extrafanart"}
CANDIDATE_SUFFIX = ".ffcc-candidate"
CHUNK = 20


class RescrapeError(RuntimeError):
    """用户可读的重刮流程错误（中文）。"""


@dataclass(frozen=True)
class LibraryEntry:
    index: int
    media_path: str
    directory: str
    number: str | None
    state: str                     # organized / unrecognized / not_organized / duplicate
    existing: dict = field(default_factory=dict)   # role -> bool
    note: str = ""

    @property
    def missing(self) -> tuple[str, ...]:
        return tuple(role for role in ROLES if not self.existing.get(role, False)) if self.state == "organized" else ()

    @property
    def complete(self) -> bool:
        return self.state == "organized" and not self.missing


@dataclass(frozen=True)
class LibraryScan:
    root: str
    entries: tuple[LibraryEntry, ...]
    issues: int


@dataclass
class RescrapeOutcome:
    entry: LibraryEntry
    status_code: str               # SUCCESS / PARTIAL / FAILED / CANCELLED / BLOCKED / NOT_STARTED
    written: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)       # 已存在未覆盖
    gaps: list[str] = field(default_factory=list)       # 来源未提供 / 下载失败
    reason: str = ""
    candidate: str | None = None
    changes: list[str] = field(default_factory=list)    # refresh：字段变化摘要


STATE_TEXT = {"organized": "已入库", "unrecognized": "无法识别番号", "not_organized": "不在整理布局中",
              "duplicate": "同号 / 重复"}


def _exists(path: str) -> bool:
    try:
        os.lstat(path)
        return True
    except OSError:
        return False


def _nonempty_dir(path: str) -> bool:
    try:
        return os.path.isdir(path) and not os.path.islink(path) and any(True for _ in os.scandir(path))
    except OSError:
        return False


def _artifact_paths(directory: str, number: str, policy: OutputPolicy) -> dict[str, str]:
    # rc6：NFO 与作品目录同名（目录是 ``<番号>`` 或 ``<番号> <标题>``；旧布局中二者相同，行为不变）
    return {"nfo": os.path.join(directory, os.path.basename(directory) + policy.nfo_extension),
            "poster": os.path.join(directory, policy.poster_filename),
            "fanart": os.path.join(directory, policy.fanart_filename),
            "thumb": os.path.join(directory, policy.thumb_filename),
            "extrafanart": os.path.join(directory, policy.extrafanart_dirname)}


_IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")


def _has_role_image(directory: str, role: str) -> bool:
    """作品目录里有没有 ``<任何名>-<role>.<图片扩展名>``（例如 ``FC2-1234567 标题-poster.jpg``）。"""
    try:
        for entry in os.scandir(directory):
            low = entry.name.casefold()
            if entry.is_file(follow_symlinks=False) and low.endswith(_IMAGE_SUFFIXES) \
                    and os.path.splitext(low)[0].endswith("-" + role):
                return True
    except OSError:
        return False
    return False


def is_work_directory(dirname: str, number: str) -> bool:
    """rc6：作品目录名是 ``<番号>``（rc1–rc5 的布局）或 ``<番号> <标题>``（rc6 起的默认布局）。"""
    low, wanted = os.path.normcase(dirname), os.path.normcase(number)
    return low == wanted or (low.startswith(wanted + " ") and len(low) > len(wanted) + 1)


_PART_STEM = re.compile(r"\A(?P<base>.+?)-(?:cd)?(?P<k>[0-9]{1,2})\Z", re.IGNORECASE | re.DOTALL)


def _multipart_layout(items) -> dict[str, int]:
    """识别本软件整理出的多分段布局——作品目录里恰好是 ``<目录名>-cd1 .. -cdN``（rc5 的有分段后缀作品）或 ``<目录名>-1 .. -N``
    （rc6 的无后缀、内容不同的同号文件），N ≥ 2，序号连续，且没有 ``<目录名>.<ext>``。返回 {源路径（normcase）: 分段序号}；
    其它情况不在此列（照旧按单文件规则判断）。"""
    groups: dict[tuple[str, str], list[tuple[int, str]]] = {}
    single: set[tuple[str, str]] = set()
    for item in items:
        directory = os.path.dirname(item.source_path)
        dirname = os.path.basename(directory)
        stem = os.path.splitext(os.path.basename(item.source_path))[0]
        number = normalize_fc2_number(dirname).canonical
        if number is None or not is_work_directory(dirname, number):
            continue
        key = (os.path.normcase(directory), os.path.normcase(dirname))
        if os.path.normcase(stem) == os.path.normcase(dirname):
            single.add(key)
            continue
        match = _PART_STEM.match(stem)
        if match is not None and os.path.normcase(match.group("base")) == os.path.normcase(dirname):
            groups.setdefault(key, []).append((int(match.group("k")), item.source_path))
    roles: dict[str, int] = {}
    for key, members in groups.items():
        numbers = sorted(k for k, _p in members)
        if key in single or len(members) < 2 or numbers != list(range(1, len(members) + 1)):
            continue
        for k, path in members:
            roles[os.path.normcase(path)] = k
    return roles


def scan_library(root: str, *, policy: OutputPolicy | None = None,
                 cancelled: Callable[[], bool] | None = None) -> LibraryScan:
    """只读扫描（递归）。``cancelled()`` 为真时提前结束，结果中注明未完成（由调用方显示）。"""
    policy = policy or OutputPolicy()
    if not root or not os.path.isdir(root):
        raise RescrapeError("请选择存在的媒体库目录")
    from fc2_organizer_app.archiving import filter_discovery
    discovery = filter_discovery(discover_media(os.path.abspath(root)))     # rc12 F3：_FFCC（任意一级）不重刮
    parts_of = _multipart_layout(discovery.items)
    raw = []
    for item in discovery.items:
        if cancelled is not None and cancelled():
            break
        name = os.path.basename(item.source_path)
        directory = os.path.dirname(item.source_path)
        number = normalize_fc2_number(fc2_recognition_text(name)).canonical
        if number is None:
            raw.append([item, directory, None, "unrecognized", "文件名中未识别到 FC2 番号"])
            continue
        role = parts_of.get(os.path.normcase(item.source_path))
        if role is not None:       # rc5：完整的多分段布局 <番号>\<番号>-cd1..cdN：第 1 段代表整部作品，其余分段不单独列出
            if role == 1:
                raw.append([item, directory, number, "organized", ""])
            continue
        stem = os.path.splitext(name)[0]
        dirname = os.path.basename(directory)
        if os.path.normcase(stem) != os.path.normcase(dirname) or not is_work_directory(dirname, number):
            raw.append([item, directory, number, "not_organized",
                        f"不在整理布局中（应为 {number}\\{number}{os.path.splitext(name)[1]} 或 "
                        f"{number} <标题>\\{number} <标题>{os.path.splitext(name)[1]}），重刮不处理"])
            continue
        raw.append([item, directory, number, "organized", ""])
    by_number: dict[str, list] = {}
    for record in raw:
        if record[2] is not None and record[3] == "organized":
            by_number.setdefault(record[2], []).append(record)
    for number, records in by_number.items():
        if len(records) > 1:
            for record in records:
                record[3] = "duplicate"
                record[4] = f"媒体库中 {number} 出现 {len(records)} 次（同号或多个视频），为避免写错位置不处理"
    entries = []
    for index, (item, directory, number, state, note) in enumerate(raw):
        existing = {}
        if state == "organized":
            paths = _artifact_paths(directory, number, policy)
            existing = {role: _exists(path) for role, path in paths.items() if role != "extrafanart"}
            # R3-02：P4 整理时即使没有 extrafanart 也会建立空的 extrafanart 目录；本功能从不往已有目录写入，
            # 因此“目录存在（即使为空）”视为已有，不算缺失（否则这类影片永远不算完整、每次都联网却写不了文件）
            existing["extrafanart"] = _exists(paths["extrafanart"])
            # rc11（审核报告 C4）：整理时随影片搬来的图片叫 <名>-poster.jpg / <名>-fanart.jpg（rc7），也算已有——不再另写一份 poster.jpg
            for role in ("poster", "fanart", "thumb"):
                if not existing.get(role):
                    existing[role] = _has_role_image(directory, role)
        entries.append(LibraryEntry(index, item.source_path, directory, number, state, existing, note))
    return LibraryScan(os.path.abspath(root), tuple(entries), len(discovery.issues))


def needs_work(entry: LibraryEntry, mode: str) -> bool:
    if entry.state != "organized":
        return False
    if mode == "refresh":
        return True
    return bool(set(entry.missing) & _MODE_ROLES[mode])


_TITLE = re.compile(r"<title>(.*?)</title>", re.S)


def _field_changes(old_nfo: str | None, new_nfo: str) -> list[str]:
    if old_nfo is None:
        return ["现有 NFO 不存在"]
    changes = []
    for tag in ("title", "studio", "premiered", "plot"):
        pattern = re.compile(rf"<{tag}>(.*?)</{tag}>", re.S)
        old = pattern.search(old_nfo)
        new = pattern.search(new_nfo)
        old_value = old.group(1).strip() if old else ""
        new_value = new.group(1).strip() if new else ""
        if old_value != new_value:
            changes.append(f"{tag}：{old_value[:40] or '（空）'} → {new_value[:40] or '（空）'}")
    return changes or ["与现有 NFO 的标题 / 片商 / 日期 / 简介相同"]


def _read_text(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read(1_000_000)
    except OSError:
        return None


def _write_candidate(path: str, content: bytes) -> str:
    """在 ``<番号>.nfo.ffcc-candidate`` 处写候选稿；已存在则依次尝试 ``-2`` ``-3`` …（从不覆盖）。"""
    for attempt in range(1, 100):
        target = path + CANDIDATE_SUFFIX + ("" if attempt == 1 else f"-{attempt}")
        try:
            materialize_artifact(ArtifactWriteRequest(ArtifactKind.NFO, target, content))
            return target
        except TargetExistsError:
            continue
    raise RescrapeError("更新候选稿文件名已用尽")


def _media_item(entry: LibraryEntry) -> DiscoveredMediaItem:
    name = os.path.basename(entry.media_path)
    try:
        size = os.path.getsize(entry.media_path)
    except OSError:
        size = 0
    return DiscoveredMediaItem(index=entry.index, source_path=entry.media_path, relative_path=name,
                               extension=os.path.splitext(name)[1].lower(), size=size)


def _retarget(requests, plan_directory: str, directory: str, number: str, policy: OutputPolicy):
    """rc6：把规划（只含番号的布局）产出的各产物路径改到现有作品目录下；NFO 与该目录同名。目录相同（旧布局）时原样返回。"""
    if os.path.normcase(plan_directory) == os.path.normcase(directory):
        return requests
    bare_nfo = number + policy.nfo_extension
    out = []
    for request in requests:
        relative = os.path.relpath(request.target_path, plan_directory)
        if relative == bare_nfo:
            relative = os.path.basename(directory) + policy.nfo_extension
        out.append(ArtifactWriteRequest(request.kind, os.path.join(directory, relative), request.content, request.ordinal))
    return tuple(out)


def _apply(entry: LibraryEntry, aggregation, mode: str, images: ImageAcquisitionResult | None,
           policy: OutputPolicy, image_error: bool = False) -> RescrapeOutcome:
    """规划 → 发布 → NFO → 产物清单 → 只写缺失文件（同步，工作线程中执行）。"""
    outcome = RescrapeOutcome(entry, "SUCCESS")
    plan = plan_stage(_media_item(entry), entry.number, aggregation,
                      os.path.dirname(entry.directory), policy)
    if type(plan) is ItemIssue:
        outcome.status_code, outcome.reason = "FAILED", "无法生成计划（元数据不满足要求）"
        return outcome
    # rc6：重刮按**现有目录名**写入（``<番号>`` 或 ``<番号> <标题>``）。规划仍用只含番号的布局，只是把目标目录与 NFO 名换成现有的
    plan_directory = plan.target_directory.absolute_path
    if os.path.normcase(os.path.dirname(plan_directory)) != os.path.normcase(os.path.dirname(entry.directory)) \
            or not is_work_directory(os.path.basename(entry.directory), entry.number):
        outcome.status_code, outcome.reason = "BLOCKED", "计划目录与现有目录不一致，未写入"
        return outcome
    record = publication_stage(plan, aggregation)
    if type(record) is ItemIssue:
        outcome.status_code, outcome.reason = "FAILED", "元数据不满足发布要求（可能是番号不符的错误作品数据）"
        return outcome
    nfo_text = nfo_stage(record)
    if type(nfo_text) is ItemIssue:
        outcome.status_code, outcome.reason = "FAILED", "NFO 生成失败"
        return outcome
    requests = manifest_stage(plan, nfo_text, images if images is not None else ImageAcquisitionResult())
    if type(requests) is ItemIssue:
        outcome.status_code, outcome.reason = "FAILED", "产物清单校验失败"
        return outcome
    requests = _retarget(requests, plan_directory, entry.directory, entry.number, policy)
    wanted = set(entry.missing) & _MODE_ROLES[mode]
    offered = {_KIND_ROLE[r.kind] for r in requests}
    nfo_request = next(r for r in requests if r.kind is ArtifactKind.NFO)
    if mode == "refresh":
        if entry.existing.get("nfo"):
            old = _read_text(nfo_request.target_path)
            outcome.changes = _field_changes(old, nfo_text)
            outcome.candidate = _write_candidate(nfo_request.target_path, nfo_request.content)
            outcome.written.append(outcome.candidate)
            return outcome
        wanted = {"nfo"}
    extrafanart_dir = os.path.join(entry.directory, policy.extrafanart_dirname)
    if "extrafanart" in wanted and "extrafanart" in offered and not _exists(extrafanart_dir):
        try:
            os.mkdir(extrafanart_dir)
        except FileExistsError:
            wanted.discard("extrafanart")
            outcome.kept.append(extrafanart_dir)
        except OSError as exc:
            wanted.discard("extrafanart")
            outcome.gaps.append(f"extrafanart 目录无法创建（{exc.strerror or type(exc).__name__}）")
    elif "extrafanart" in wanted and _exists(extrafanart_dir):
        wanted.discard("extrafanart")      # 已有（空）目录：不往用户的目录里混入文件
        outcome.kept.append(extrafanart_dir)
    failures = 0
    for request in requests:
        role = _KIND_ROLE[request.kind]
        if role not in wanted:
            continue
        try:
            materialize_artifact(request)
            outcome.written.append(request.target_path)
        except TargetExistsError:
            outcome.kept.append(request.target_path)      # 在扫描之后出现：保留，不覆盖
        except Exception as exc:  # noqa: BLE001 - 单个文件失败不影响其它文件 / 条目
            failures += 1
            outcome.gaps.append(f"{os.path.basename(request.target_path)} 写入失败（{type(exc).__name__}）")
    if "poster" in wanted and "poster" not in offered:       # rc6：有缩略图而没有封面文件时复制为 poster.jpg（不下载）
        copied = poster_from_thumb(entry.directory, thumb_name=policy.thumb_filename, poster_name=policy.poster_filename)
        if copied is not None:
            outcome.written.append(copied)
            offered.add("poster")
    failed_roles = {f.role.value for f in (images.failures if images is not None else ())}
    not_offered = wanted - offered
    download_failed = {role for role in not_offered if role in failed_roles or (image_error and role != "nfo")}
    meta = getattr(record, "metadata", None)      # 发布记录中的元数据：候选图片地址的来源
    for role in sorted(not_offered):
        if role in failed_roles:      # rc4 §5：写明真实原因（格式转换失败 / HTTP 状态 / 超时 ...）
            outcome.gaps.append(f"{role} 未取得（{role_failure_text(images.failures, role, meta)}）")
        elif role in download_failed:
            outcome.gaps.append(f"{role} 下载失败")
        else:
            outcome.gaps.append(f"来源未提供 {role}")
    if outcome.written:
        outcome.status_code = "PARTIAL" if failures or not_offered else "SUCCESS"
    elif failures or download_failed:
        outcome.status_code, outcome.reason = "FAILED", "没有写入任何文件（写入或下载失败）"
    elif not_offered:
        outcome.status_code, outcome.reason = "NOT_STARTED", "来源没有提供所缺的资料，没有可补的文件"
    elif outcome.kept:
        outcome.status_code, outcome.reason = "NOT_STARTED", "需要补的文件在扫描之后已经出现，未覆盖"
    else:
        outcome.status_code, outcome.reason = "NOT_STARTED", "无需处理"
    return outcome


async def rescrape(scan_entries, *, engine, image_client, mode: str = "missing",
                   selected: set[int] | None = None, max_in_flight: int = 4,
                   stop: threading.Event | None = None,
                   progress: Callable[[int, int], None] | None = None,
                   policy: OutputPolicy | None = None, library_root: str | None = None) -> list[RescrapeOutcome]:
    """按 ``mode`` 处理条目（``selected`` = 只处理这些 ``LibraryEntry.index``）。返回每个条目的结果（同输入顺序）。"""
    if mode not in MODES:
        raise RescrapeError("未知的重刮模式")
    policy = policy or OutputPolicy()
    stop = stop or threading.Event()
    image_client = ensure_converting(image_client)     # rc4 §5（EL-059）：PNG / WebP → JPEG
    entries = [e for e in scan_entries if selected is None or e.index in selected]
    results: dict[int, RescrapeOutcome] = {}
    work: list[LibraryEntry] = []
    for entry in entries:
        if entry.state != "organized":
            results[entry.index] = RescrapeOutcome(entry, "BLOCKED", reason=entry.note)
        elif not needs_work(entry, mode):
            results[entry.index] = RescrapeOutcome(entry, "NOT_STARTED", reason="已完整，无需处理（未联网）")
        else:
            work.append(entry)
    root = library_root or (os.path.commonpath([e.directory for e in work]) if work else None)
    if work:
        try:
            lock = directory_lock(root, purpose="写入")
            lock.__enter__()
        except BusyError as exc:
            raise RescrapeError(str(exc)) from None
        try:
            scheduler = BatchScheduler(engine, BatchConfig(max_in_flight_items=max_in_flight))
            image_policy = ImageAcquisitionPolicy()
            done = 0
            for start in range(0, len(work), CHUNK):
                chunk = work[start:start + CHUNK]
                if stop.is_set():
                    for entry in work[start:]:
                        results[entry.index] = RescrapeOutcome(entry, "CANCELLED", reason="用户停止（未处理）")
                    break
                batch = await scheduler.run(tuple(e.number for e in chunk))
                for entry, metadata in zip(chunk, batch.items):
                    aggregation = metadata_outcome(metadata)
                    if type(aggregation) is ItemIssue:
                        results[entry.index] = RescrapeOutcome(entry, "FAILED", reason="所有来源都未取得元数据（可稍后重试）")
                        continue
                    images = None
                    image_error = False
                    needs_images = mode in ("missing", "images") and bool(
                        set(entry.missing) & {"poster", "fanart", "thumb", "extrafanart"})
                    if needs_images:
                        plan = plan_stage(_media_item(entry), entry.number, aggregation,
                                          os.path.dirname(entry.directory), policy)
                        record = publication_stage(plan, aggregation) if type(plan) is not ItemIssue else plan
                        if type(record) is not ItemIssue:
                            try:
                                images = await acquire_images(record, image_client, policy=image_policy)
                            except Exception:  # noqa: BLE001 - 图片失败只影响本条的图片（_apply 中报告缺口）
                                images, image_error = None, True
                    results[entry.index] = await asyncio.to_thread(_apply, entry, aggregation, mode, images, policy,
                                                                    image_error)
                done += len(chunk)
                if progress is not None:
                    progress(done, len(work))
        finally:
            lock.__exit__(None, None, None)
    return [results[e.index] for e in entries]


def summarize(outcomes: list[RescrapeOutcome]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for outcome in outcomes:
        counts[outcome.status_code] = counts.get(outcome.status_code, 0) + 1
    return counts


def stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")
