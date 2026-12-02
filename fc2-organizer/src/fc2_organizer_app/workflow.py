"""完整业务闭环（Owner 合同 C1 / D1）：扫描 → 预览 → 确认 → 执行 → 关联文件 → 核验 → 失败重试 → 报告。

全部调度、并发、规划、NFO、图片、预检、执行与重试都由 CLOSED 的 P4 ``BatchOrchestrator`` 完成（``preview`` /
``execute`` / ``preview_retry`` / ``merge_retry``）；本模块只负责组装、关联文件、执行日志与把结果交给界面。
"""

from __future__ import annotations

import asyncio
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from fc2_organizer.discovery import DiscoveryPolicy, DiscoveryResult, discover_media
from fc2_organizer.images.transport import HttpxImageClient  # 文档化的生产入口（images/__init__.py 第 21 行）
from fc2_organizer.orchestration import (
    OrchestrationConsumedError,
    OrchestrationInputError,
    OrchestrationResourceLimitError,
    BatchExecutionResult,
    BatchOrchestrator,
    BatchPreview,
    CancellationToken,
    ExecutionDisposition,
    OrchestrationConfig,
    PreviewState,
    merge_retry,
)
from fc2_metadata_core.batch import BatchConfig
from fc2_organizer.execution import ExecutionStatus
from fc2_organizer.orchestration.recognition import fc2_recognition_text
from fc2_organizer.planning import OutputPolicy

from fc2_organizer_app.companions import (
    CompanionOutcome,
    CompanionPlan,
    CompanionStatus,
    move_companion,
    plan_companions,
    plan_transfer,
    scan_companions,
)
from fc2_organizer_app.covers import poster_from_thumb
from fc2_organizer_app.archiving import archive_after_run, filter_discovery
from fc2_organizer_app.multipart import PartSet, analyse, part_target_name
from fc2_organizer_app.sidecar_images import find_images, plan_images
from fc2_organizer_app.sidecar_trickplay import KIND as TRICKPLAY_KIND, plan_trickplay
from fc2_organizer_app.engines import EngineBundle, build_engine
from fc2_organizer_app.imaging import ensure_converting
from fc2_organizer_app.journal import RunJournal, file_identity, release_active
from fc2_organizer_app.locks import BusyError, directory_lock
from fc2_organizer_app.settings import AppSettings, app_home

__all__ = ["WorkflowError", "PreviewRound", "RunResult", "OrganizerSession", "check_paths", "executable_count",
           "retryable_companions", "film_in_library", "settings_key", "same_path", "retryable_in_preview",
           "next_window", "excluded_indices", "segment_suffix", "archivable_count", "archive_source_text"]


class WorkflowError(RuntimeError):
    """用户可读的流程错误（中文、固定文本）。"""


WINDOWS_MAX_PATH = 260
EXTRAFANART_NAME_ALLOWANCE = 16  # "fanart9999.jpg" 一类文件名的长度余量
P4_TEMP_NAME_LENGTH = len(".fc2tmp-" + "0" * 32 + ".part")  # P4 执行器在目标目录内建立的临时文件名（45 字符）


ARCHIVE_SOURCE_TEXT = ("待整理目录位于 _FFCC 归档目录之内（{source}）：_FFCC 里是已经归档的重复 / 待确认文件，不会再被整理，"
                       "扫描结果会是空的。要重新整理其中的文件，请先用 undo-archive 还原（或把文件拖回源目录），"
                       "再选择源目录本身（_FFCC 的上一级）")


def archive_source_text(source: str) -> str:
    """rc13 G8：扫描起点在 ``_FFCC`` 之内时给出的明确说明（不在之内返回空串）。"""
    from fc2_organizer_app.archive import in_archive_dir
    return ARCHIVE_SOURCE_TEXT.format(source=source) if source and in_archive_dir(source) else ""


def check_paths(source: str, library: str) -> tuple[str, str]:
    """图形界面与命令行共用的目录检查（G2-11 / G3-13）：都必须存在；媒体库不能位于待整理目录之内，反之亦然；
    rc13 G8：待整理目录不能在 _FFCC 归档目录之内。"""
    if not source or not os.path.isdir(source):
        raise WorkflowError("请选择存在的待整理目录")
    if archive_source_text(source):
        raise WorkflowError(archive_source_text(os.path.abspath(source)))
    if not library or not os.path.isdir(library):
        raise WorkflowError("请选择存在的目标媒体库目录")
    src = os.path.normcase(os.path.abspath(source))
    lib = os.path.normcase(os.path.abspath(library))
    if lib == src or lib.startswith(src.rstrip(os.sep) + os.sep):
        raise WorkflowError("目标媒体库不能位于待整理目录之内（否则已整理的影片会被再次扫描）")
    if src.startswith(lib.rstrip(os.sep) + os.sep):
        raise WorkflowError("待整理目录不能位于目标媒体库之内")
    return os.path.abspath(source), os.path.abspath(library)


CONSUMED_TEXT = "这一轮预览已经执行过或已用于重试，不能再次执行：请重新获取元数据并预览（没有改动任何文件）"

INPUT_REFUSED_TEXT = ("执行器拒绝了这一轮预览（预览与当前执行器配置不一致或已损坏），没有改动任何文件："
                      "请重新获取元数据并预览")


def _refusal_text(exc: BaseException) -> str:
    """R3D-05：执行器在开始任何文件操作之前拒绝时，按原因给出可读说明。"""
    return CONSUMED_TEXT if isinstance(exc, OrchestrationConsumedError) else INPUT_REFUSED_TEXT


RESOURCE_LIMIT_TEXT = ("本轮条目过多或图片数据超过内存上限（P4 单批最多 2000 条、图片暂存最多 2 GiB），预览未完成、"
                       "没有改动任何文件。请在“设置”中把“每轮预览条目数”调小后重试")


def next_window(items, previewed: set[str], size: int):
    """rc3 G02：大目录分轮处理。返回 (本轮条目, 本轮之后仍未预览的条目数)。已在本任务中预览过的源文件不再进入后续轮次。"""
    fresh = [item for item in items if os.path.normcase(item.source_path) not in previewed]
    window = fresh[:size]
    # rc5：同一番号的文件（多分段作品的各段）必须进入同一轮，否则完整的分段组会被拆成“不完整”而阻塞
    from fc2_organizer_app.multipart import number_of
    numbers = {n for n in (number_of(item.source_path) for item in window) if n is not None}
    window += [item for item in fresh[size:] if number_of(item.source_path) in numbers]
    return tuple(window), max(0, len(fresh) - len(window))


def same_path(a: str | None, b: str | None) -> bool:
    """两个目录是否是同一路径（规范化 + Windows 不区分大小写）；任一为空则不同。"""
    if not a or not b:
        return False
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def settings_key(settings: AppSettings) -> tuple:
    """影响预览结果的配置（rc3 B01）：元数据模式、来源及其地址、Amane 地址。配置变化 ⇒ 旧预览失效。"""
    return (settings.metadata_mode, settings.amane_base_url,
            tuple((s.source_id, s.enabled, s.base_url) for s in settings.sources), settings.name_with_title)


# rc11（审核报告 B7）：库里已有的作品目录除了 ``FC2-1234567 标题`` 还有 ``FC2-PPV-1234567 标题`` / ``FC2PPV-1234567 …`` / ``FC2 PPV 1234567 …``
_WORK_DIR_RE = re.compile(r"\AFC2[\s_-]*(?:PPV)?[\s_-]*([0-9]{5,8})(?:\s.*)?\Z", re.IGNORECASE | re.DOTALL)


def library_work_directories(library_root: str) -> dict[str, list[str]]:
    """rc6：媒体库根目录下已有的作品目录（名字是 ``<番号>`` 或 ``<番号> <标题>``）：``{规范番号: [目录名]}``。只列目录，不读文件。"""
    found: dict[str, list[str]] = {}
    try:
        with os.scandir(library_root) as entries:
            for entry in entries:
                match = _WORK_DIR_RE.match(entry.name)
                if match is not None and entry.is_dir(follow_symlinks=False):
                    found.setdefault("FC2-" + match.group(1), []).append(entry.name)
    except OSError:
        return {}
    return found


# rc6：目录名 / 影片名 / NFO 带标题后路径更长。Windows 260 字符限制下，按媒体库路径长度给标题留出预算：
# 最长路径 ≈ 库根 + \<名>\<名>-cd10<字幕后缀>（名 = 番号 + 空格 + 标题），再留 27 字符给后缀 / 分隔符
_TITLE_MIN, _TITLE_MAX = 8, 60
_NUMBER_NAME_LEN = len("FC2-12345678") + 1


def title_budget(library_root: str) -> int:
    """标题部分最多多少个 UTF-16 码元（小于最小值时返回 0 = 不带标题，只用番号）。"""
    root_len = _wlen(os.path.abspath(library_root))
    # 两条最长路径：媒体行 库根\<名>\<名>-cd10<字幕后缀>（名出现两次），和目录内 extrafanart 的临时文件
    # 库根\<名>\extrafanart\.fc2tmp-<32hex>.part（名只出现一次，固定部分约 59 字符；独立评审 R6-01）
    base = min((259 - root_len - 27) // 2, 259 - root_len - 60)
    chars = base - _NUMBER_NAME_LEN
    return 0 if chars < _TITLE_MIN else min(chars, _TITLE_MAX)


def output_policy_for(settings: AppSettings, library_root: str) -> OutputPolicy:
    """应用层的整理布局：默认 ``<番号> <标题>``；``name_with_title`` 关闭或媒体库路径太长时回到只用番号。"""
    budget = title_budget(library_root) if settings.name_with_title else 0
    return OutputPolicy(title_in_names=True, title_max_chars=budget) if budget else OutputPolicy()


def distinct_numbers(name: str) -> list[str]:
    """文件名中出现的全部不同 FC2 番号（按 Core 冻结语法逐个匹配；rc3 F03 只用于识别“多个番号、无法确定”的文件）。"""
    from fc2_metadata_core.normalize.fc2_number import _FC2_TOKEN_RE
    seen: list[str] = []
    for match in _FC2_TOKEN_RE.finditer(fc2_recognition_text(name)):
        number = f"FC2-{match.group(1)}"
        if number not in seen:
            seen.append(number)
    return seen


# rc4 §7（EL-065）：番号之后紧跟的分段 / 序号后缀。例：``FC2PPV-1234567-1``、``FC2-1234567_2``、``FC2-1234567-cd1``、
# ``FC2-1234567 part2``、``FC2-1234567 (1)``。只匹配 1–2 位数字，且其后不再紧跟任何文字字符（含中日韩文字，R4-03：
# ``18歳``、``2人目``、``1日目``、``10代``）或小数部分（``2.5次元``、``1.5h``），所以 ``-1080p``、``(720p)``、``[1920x1080]``、
# ``-HD``、``-C``、``.uncensored``、年份、以数字开头的标题等常见附加信息不受影响。
_SEGMENT_AFTER_NUMBER_RE = re.compile(
    r"\A(?:[\s._-]*(?:cd|dvd|disc|disk|part|pt|vol)[\s._-]*|[\s._-]+)[(\[]?([0-9]{1,2})[)\]]?(?!\w)(?![.,][0-9])",
    re.IGNORECASE)


def segment_suffix(name: str) -> str | None:
    """rc4 §7：文件名在（第一个）番号之后是否带有分段 / 序号后缀；返回原样的后缀文字，没有则 ``None``。

    这样的文件可能只是多分段作品中的一段，也可能是重复副本，软件无法判断它是否是完整作品；现有架构不支持把多个分段
    整理到同一作品（不建设多分段管理），因此这类条目一律不整理、源文件保留、提示人工处理。"""
    from fc2_metadata_core.normalize.fc2_number import _FC2_TOKEN_RE
    stem = fc2_recognition_text(os.path.splitext(name)[0])
    match = _FC2_TOKEN_RE.search(stem)
    if match is None:
        return None
    suffix = _SEGMENT_AFTER_NUMBER_RE.match(stem[match.end():])
    return suffix.group(0).strip() if suffix is not None else None


def _wlen(path: str) -> int:
    return len(path.encode("utf-16-le", "surrogatepass")) // 2


def long_paths_enabled() -> bool:
    """Windows 是否启用了长路径（``LongPathsEnabled = 1``；CPython 本身声明 longPathAware）。非 Windows 视为启用。"""
    if os.name != "nt":
        return True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as key:
            return winreg.QueryValueEx(key, "LongPathsEnabled")[0] == 1
    except OSError:
        return False


@dataclass
class PreviewRound:
    preview: BatchPreview
    companions: dict[int, list[CompanionPlan]] = field(default_factory=dict)
    ambiguous_companions: list[str] = field(default_factory=list)
    refused_companions: list[str] = field(default_factory=list)
    discovery: DiscoveryResult | None = None
    path_too_long: dict[int, int] = field(default_factory=dict)  # 原始下标 → 最长计划路径长度（EL-011）
    unattributed_companions: list[tuple[str, str]] = field(default_factory=list)  # rc3：(字幕, 不归属原因)
    source_dir: str | None = None        # rc3 B01：这一轮预览所针对的源目录 / 媒体库 / 配置
    library_root: str | None = None
    settings_key: tuple | None = None
    number_conflicts: dict[int, str] = field(default_factory=dict)  # rc3 F03：文件名含多个不同番号 → 不执行
    companion_notes: dict[int, list[str]] = field(default_factory=dict)  # rc3 R3-08：同目录未归属 / 歧义字幕
    consumed: bool = False               # rc3 R3-01：已交给执行器（执行或空选择）后不能再次执行
    segment_suffixes: dict[int, str] = field(default_factory=dict)   # rc4 §7：番号后带分段 / 序号后缀 → 不执行
    # rc5（Owner 裁决 A）：完整多分段作品。键都是 P4 条目下标（第 1 段）
    part_sets: dict[int, PartSet] = field(default_factory=dict)
    part_plans: dict[int, list[CompanionPlan]] = field(default_factory=dict)       # 第 2..N 段的搬运计划
    multipart_targets: dict[int, tuple[str, str]] = field(default_factory=dict)    # (P4 发布路径 <番号>.ext, -cd1 路径)
    multipart_notes: dict[int, str] = field(default_factory=dict)    # 同号但不是完整分段组（P4 已阻塞）的具体原因
    multipart_blocked: dict[int, str] = field(default_factory=dict)  # 完整分段组但无法建立计划 → 不执行
    # rc11：同号的重复副本 / 同一部片的另一个版本（整理成功后归档到 _FFCC\重复）与疑似广告 / 样片（本条不整理，归档到 _FFCC\待确认）
    sides: dict[int, list] = field(default_factory=dict)                  # 留下的条目下标 → [dedup.SideFile]
    held: dict[int, tuple[str, str]] = field(default_factory=dict)        # 条目下标 → (类别, 原因)；原因同时写在 multipart_blocked 里
    metadata_retries: dict[str, bool] = field(default_factory=dict)       # rc12 F10：番号 → 自动重试后是否取得元数据
    wholes: set[int] = field(default_factory=set)       # rc13：带分段后缀、但已确认是完整版的条目（不按“单独的分段”阻塞）
    group_rules: dict[str, str] = field(default_factory=dict)   # rc13：番号 → 命中的同号规则（R1 … R12）


def excluded_indices(round_: "PreviewRound") -> set[int]:
    """不交给执行器的条目：目标路径过长（EL-011）、多个不同番号（rc3 F03）、分段 / 序号后缀（rc4 §7）、
    无法建立计划的多分段作品（rc5）。"""
    return (set(round_.path_too_long) | set(round_.number_conflicts) | set(round_.segment_suffixes)
            | set(round_.multipart_blocked))


def _multipart_fields(holder) -> dict:
    return {"part_sets": dict(holder.part_sets), "multipart_targets": dict(holder.multipart_targets),
            "multipart_notes": dict(holder.multipart_notes), "multipart_blocked": dict(holder.multipart_blocked),
            "sides": dict(holder.sides), "held": dict(holder.held),
            "metadata_retries": dict(getattr(holder, "metadata_retries", {})),
            "wholes": set(getattr(holder, "wholes", set())), "group_rules": dict(getattr(holder, "group_rules", {}))}


@dataclass
class RunResult:
    result: BatchExecutionResult
    companion_outcomes: list[CompanionOutcome] = field(default_factory=list)   # 字幕与多分段的第 2..N 段（plan.kind）
    journal_path: str | None = None
    path_too_long: dict[int, int] = field(default_factory=dict)
    source_dir: str | None = None
    number_conflicts: dict[int, str] = field(default_factory=dict)
    companion_notes: dict[int, list[str]] = field(default_factory=dict)
    segment_suffixes: dict[int, str] = field(default_factory=dict)
    part_sets: dict[int, PartSet] = field(default_factory=dict)
    multipart_targets: dict[int, tuple[str, str]] = field(default_factory=dict)
    multipart_notes: dict[int, str] = field(default_factory=dict)
    multipart_blocked: dict[int, str] = field(default_factory=dict)
    sides: dict[int, list] = field(default_factory=dict)
    held: dict[int, tuple[str, str]] = field(default_factory=dict)
    metadata_retries: dict[str, bool] = field(default_factory=dict)
    wholes: set[int] = field(default_factory=set)
    group_rules: dict[str, str] = field(default_factory=dict)
    archive_records: list = field(default_factory=list)      # rc11：本轮移进 _FFCC 的每一步（archive.ArchiveRecord）
    archive_log: str | None = None                           # 记录-<时间>.csv 的路径
    archive_error: str = ""                                  # rc12 F7：记录写不进去，归档已停止（界面 / 命令行显示）


PART_GAP_TEXT = "前一段未入库，为保持分段连续未移动（保留在原处，可重试）"


def rename_part_one(published: str, target: str) -> str | None:
    """rc5：把 P4 发布的 ``<番号>.<ext>`` 改名为 ``<番号>-cd1.<ext>``（同一目录，永不覆盖）。成功或已完成返回 ``None``，否则返回原因。"""
    if os.path.lexists(target):
        if not os.path.lexists(published):
            return None                                   # 之前已经改名
        return f"{os.path.basename(target)} 已存在，未覆盖；第 1 段保留为 {os.path.basename(published)}"
    if not os.path.isfile(published) or os.path.islink(published):
        return f"第 1 段不在目标位置（{os.path.basename(published)}）"
    try:
        os.rename(published, target)                      # Windows：目标存在时失败，不会覆盖
    except OSError as exc:
        return f"第 1 段未能改名为 {os.path.basename(target)}（{exc.strerror or type(exc).__name__}）"
    return None


class OrganizerSession:
    """一个会话 = 一个元数据引擎 + 一个图片客户端 + 一个 P4 ``BatchOrchestrator``（同一 library_root）。

    用法::

        async with OrganizerSession(settings, library_root) as session:
            discovery = session.scan(source_dir)
            round_ = await session.preview(discovery.items, discovery=discovery)
            run = await session.execute(round_)          # 只执行 READY 条目（P4 规则）
            retry_round = await session.preview_retry(run)

    中断语义（G2D-04）：``execute`` 在工作线程中移动文件。调用方被中断时它会请求停止并等待线程在当前条目完成后结束——
    这要求事件循环仍在运行，因此**必须用** ``asyncio.run`` / ``asyncio.Runner`` 驱动本类（CLI 与 GUI 都如此）。
    直接用 ``loop.run_until_complete`` 驱动、并在 KeyboardInterrupt 后关闭事件循环的库调用方，必须先调用
    ``request_cancel()`` 并在关闭事件循环前让 ``execute`` 结束，否则工作线程可能在调用方收到中断后继续移动当前批次的文件。
    """

    def __init__(self, settings: AppSettings, library_root: str, *, home: Path | None = None,
                 engine_bundle: EngineBundle | None = None, image_client=None) -> None:
        self.settings = settings.validated()
        self.home = home or app_home()
        if type(library_root) is not str or not library_root:
            raise WorkflowError("请先选择目标媒体库目录")
        self.library_root = library_root
        self._bundle = engine_bundle
        # rc4 §5（EL-059）：所有图片响应先经格式处理（PNG / WebP → JPEG），注入的客户端同样包装
        self._image_client = ensure_converting(image_client)
        self._owns_image_client = image_client is None
        self._orchestrator: BatchOrchestrator | None = None
        self._journals: list[str] = []

    # ---- lifecycle
    async def __aenter__(self) -> "OrganizerSession":
        await self.open()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.aclose()

    async def open(self) -> None:
        if self._bundle is None:
            self._bundle = build_engine(self.settings, self.home)
        if self._image_client is None:
            self._image_client = ensure_converting(HttpxImageClient())
        config = OrchestrationConfig(metadata=BatchConfig(max_in_flight_items=self.settings.max_in_flight_items))
        self._orchestrator = BatchOrchestrator(self._bundle.engine, self._image_client, self.library_root,
                                               config=config,
                                               output_policy=output_policy_for(self.settings, self.library_root))

    async def aclose(self) -> None:
        try:
            if self._bundle is not None:
                await self._bundle.aclose()
        finally:
            if self._owns_image_client and self._image_client is not None:
                await self._image_client.aclose()

    @property
    def engine_progress(self) -> tuple[int, int]:
        return (self._bundle.engine.started, self._bundle.engine.finished) if self._bundle else (0, 0)

    @property
    def mode(self) -> str:
        return self._bundle.mode if self._bundle else self.settings.metadata_mode

    def audit_snapshot(self):
        return self._bundle.audit() if self._bundle is not None and self._bundle.audit is not None else None

    # ---- steps
    @staticmethod
    def scan(source_dir: str, policy: DiscoveryPolicy | None = None) -> DiscoveryResult:
        return filter_discovery(discover_media(source_dir, policy))      # rc11：_FFCC 归档目录不再被整理

    async def preview(self, items, *, discovery: DiscoveryResult | None = None,
                      source_dir: str | None = None) -> PreviewRound:
        self._stop_requested = False      # 新的一轮预览：之前未被消费的停止请求不再有效
        if self._bundle is not None and self._bundle.preflight is not None:
            await self._bundle.preflight()
        # rc5：完整的分段组只把第 1 段交给 P4；不完整的同号文件照旧交给 P4（P4 按同号阻塞），并记下具体原因
        analysis = analyse(tuple(items))
        try:
            preview = await self._orchestrator.preview(analysis.items)
        except OrchestrationResourceLimitError:
            raise WorkflowError(RESOURCE_LIMIT_TEXT) from None
        part_sets, notes, sides, held = {}, {}, {}, {}
        wholes: set[int] = set()
        for item in preview.items:
            key = os.path.normcase(item.source_path)
            if key in analysis.wholes:
                wholes.add(item.index)
            if key in analysis.sets:
                part_sets[item.index] = analysis.sets[key]
            if key in analysis.notes:
                notes[item.index] = analysis.notes[key]
            if key in analysis.sides:
                sides[item.index] = list(analysis.sides[key])
            if key in analysis.held:
                held[item.index] = analysis.held[key]
        round_ = self._attach_companions(preview, discovery, part_sets, notes,
                                         source_root=source_dir if source_dir is not None else (discovery.root if discovery is not None else None),
                                         sides=sides, held=held, wholes=wholes)
        round_.group_rules = dict(analysis.rules)
        round_.source_dir = source_dir if source_dir is not None else (
            discovery.root if discovery is not None else None)
        self._attach_retries(round_)
        return round_

    def _attach_retries(self, round_: PreviewRound) -> None:
        """rc12 F10：本轮条目中被自动重试过的番号及结果。"""
        retries = getattr(self._bundle, "retries", None) or {}
        numbers = {item.canonical_number for item in round_.preview.items if item.canonical_number}
        round_.metadata_retries = {n: ok for n, ok in retries.items() if n in numbers}

    async def preview_retry(self, run: RunResult, scope=None) -> PreviewRound:
        self._stop_requested = False
        if self._bundle is not None and self._bundle.preflight is not None:
            await self._bundle.preflight()
        try:
            preview = await self._orchestrator.preview_retry(run.result, scope=scope)
        except OrchestrationResourceLimitError:
            raise WorkflowError(RESOURCE_LIMIT_TEXT) from None
        indices = {item.index for item in preview.items}
        round_ = self._attach_companions(preview, None,
                                         {i: s for i, s in run.part_sets.items() if i in indices},
                                         {i: n for i, n in run.multipart_notes.items() if i in indices},
                                         source_root=run.source_dir,
                                         sides={i: s for i, s in run.sides.items() if i in indices},
                                         held={i: h for i, h in run.held.items() if i in indices},
                                         wholes={i for i in run.wholes if i in indices})
        round_.group_rules = dict(run.group_rules)
        round_.source_dir = run.source_dir
        self._attach_retries(round_)
        return round_

    async def skip_execution(self, round_: PreviewRound) -> RunResult:
        """rc3 B05：不执行任何条目（空选择），只取得一个执行结果，使失败项可以经 ``preview_retry`` 重试。
        不改动任何文件、不写执行日志；可整理的条目在结果中为“未选择”（DEFERRED，保留已准备的材料，不重新获取）。"""
        if round_.consumed:
            raise WorkflowError(CONSUMED_TEXT)
        round_.consumed = True
        try:
            result = await asyncio.to_thread(self._orchestrator.execute, round_.preview, selection=())
        except (OrchestrationConsumedError, OrchestrationInputError) as exc:
            raise WorkflowError(_refusal_text(exc)) from None
        return RunResult(result, [], None, dict(round_.path_too_long), round_.source_dir,
                         dict(round_.number_conflicts), dict(round_.companion_notes), dict(round_.segment_suffixes),
                         **_multipart_fields(round_))

    def abandon(self) -> None:
        """会话放弃之前的执行结果（重新扫描 / 预览）：它们的执行记录从此可在“核验中断的整理”中处理（rc3 EL-032）。"""
        for path in self._journals:
            release_active(path)
        self._journals = []

    def _attach_companions(self, preview: BatchPreview, discovery: DiscoveryResult | None,
                           part_sets: dict | None = None, multipart_notes: dict | None = None,
                           source_root: str | None = None, sides: dict | None = None,
                           held: dict | None = None, wholes: set | None = None) -> PreviewRound:
        part_sets = part_sets or {}
        wholes = set(wholes or ())
        sides = sides or {}
        held = held or {}
        all_sources = [item.media_item.source_path for item in preview.items]
        # rc5：第 2..N 段也参加字幕归属（每段的字幕跟随该段）
        all_sources += [member for part_set in part_sets.values() for member in part_set.members[1:]]
        scan = scan_companions(all_sources)
        found, ambiguous = scan.found, scan.ambiguous
        companions: dict[int, list[CompanionPlan]] = {}
        part_plans: dict[int, list[CompanionPlan]] = {}
        multipart_targets: dict[int, tuple[str, str]] = {}
        multipart_blocked: dict[int, str] = {}
        refused: list[str] = []
        too_long: dict[int, int] = {}
        check_length = not long_paths_enabled()
        library_dirs = library_work_directories(self.library_root)
        seen_images: set[str] = set()
        image_cache: dict = {}
        trick_notes: dict[int, list[str]] = {}      # rc10：没有移动的 .trickplay 文件夹及原因（按条目）
        for item in preview.items:
            if item.index in held:
                multipart_blocked[item.index] = held[item.index][1]        # rc11：疑似广告 / 样片：不整理，原因写在报告里
                continue
            if item.state is not PreviewState.READY or item.final_media_path is None:
                continue
            # rc6：媒体库里已经有这部作品的目录（旧版只用番号命名，或标题 / 命名方式不同）→ 不再建一个新目录
            planned_dir = os.path.basename(item.target_directory)
            others = [d for d in library_dirs.get(item.canonical_number or "", ()) if d.casefold() != planned_dir.casefold()]
            if others:
                multipart_blocked[item.index] = (
                    f"媒体库中已有这部作品的目录“{others[0]}”，与这次计划的目录“{planned_dir}”不同（标题或命名方式不同）："
                    "为避免同一作品出现两个目录，本条未整理。请先处理已有目录（例如把新文件放进去，或改名 / 删除后重新预览）")
            media_target = item.final_media_path
            part_set = part_sets.get(item.index)
            parts: list[CompanionPlan] = []
            extra_plans: list[CompanionPlan] = []
            if part_set is not None:
                directory = os.path.dirname(item.final_media_path)
                stem = os.path.splitext(os.path.basename(item.final_media_path))[0]   # <番号> 或 <番号> <标题>（rc6）
                media_target = os.path.join(directory, part_target_name(
                    stem, 1, os.path.splitext(item.final_media_path)[1], plain=part_set.plain))
                if item.canonical_number != part_set.number:
                    multipart_blocked[item.index] = "多分段作品的番号与识别结果不一致，未整理"
                for k, member in enumerate(part_set.members[1:], start=2):
                    target = os.path.join(directory, part_target_name(
                        stem, k, os.path.splitext(member)[1], plain=part_set.plain))
                    plan = plan_transfer(item.index, member, target)
                    if plan is None:
                        multipart_blocked[item.index] = (f"第 {k} 段（{os.path.basename(member)}）不是常规文件或无法读取，"
                                                         "整组未整理，源文件保留")
                        continue
                    parts.append(plan)
                    subs, rejected = plan_companions(item.index, target, found.get(member, []))
                    extra_plans.extend(subs)
                    refused.extend(rejected)
                    # rc10：每一段影片各带各自的 <影片主名>.trickplay，改成该段的新主名（<番号>-cdK.trickplay）
                    tricks, tricks_refused, tricks_notes = plan_trickplay(item.index, member, target, limit_paths=check_length)
                    extra_plans.extend(tricks)
                    refused.extend(tricks_refused)
                    trick_notes.setdefault(item.index, []).extend(tricks_notes)
                multipart_targets[item.index] = (item.final_media_path, media_target)
                part_plans[item.index] = parts
            plans, rejected = plan_companions(item.index, media_target, found.get(item.source_path, []))
            plans = plans + extra_plans
            if item.index not in multipart_blocked:
                # rc10（Owner 2026-12-02）：影片旁边的 <影片主名>.trickplay 文件夹跟着影片走，名字换成影片的新主名
                tricks, tricks_refused, tricks_notes = plan_trickplay(item.index, item.source_path, media_target,
                                                                      limit_paths=check_length)
                plans = plans + tricks
                refused.extend(tricks_refused)
                trick_notes.setdefault(item.index, []).extend(tricks_notes)
            if item.canonical_number and item.index not in multipart_blocked:
                # rc7：影片旁边的图片（封面 / 截图）随影片移动并改名到作品目录（归属规则见 sidecar_images）
                images = [p for p in find_images(item.source_path, item.canonical_number, source_root, image_cache)
                          if os.path.normcase(p) not in seen_images]
                seen_images.update(os.path.normcase(p) for p in images)
                taken = {os.path.basename(p).casefold() for p in (media_target, item.final_media_path)}
                taken |= {os.path.basename(p.target_path).casefold() for p in plans + parts}
                image_plans, image_refused = plan_images(item.index, item.final_media_path, images, taken)
                plans = plans + image_plans
                refused.extend(image_refused)
            if plans:
                companions[item.index] = plans
            refused.extend(rejected)
            if check_length:
                # Windows 的 260 限制按 UTF-16 码元计（非 BMP 字符占 2 个；G2-08）
                lengths = [_wlen(p) for p in (item.final_media_path, item.nfo_target, item.poster_target,
                                              item.fanart_target, item.thumb_target) if p]
                # 执行器先在目录内写临时文件再发布：临时文件路径往往比最终文件名更长
                lengths.append(_wlen(item.target_directory) + 1 + P4_TEMP_NAME_LENGTH)
                if item.extrafanart_directory:
                    lengths.append(_wlen(item.extrafanart_directory) + 1 + max(EXTRAFANART_NAME_ALLOWANCE,
                                                                               P4_TEMP_NAME_LENGTH))
                lengths.extend(_wlen(plan.target_path) for plan in plans + parts)
                lengths.append(_wlen(media_target))
                if max(lengths) >= WINDOWS_MAX_PATH:
                    too_long[item.index] = max(lengths)
        conflicts = {}
        segments: dict[int, str] = {}
        notes: dict[int, list[str]] = {}
        loose = [(path, why) for path, why in scan.unattributed] + \
                [(path, "可能属于多个视频，未自动移动") for path in ambiguous]
        by_dir: dict[str, list[str]] = {}
        for path, why in loose:
            by_dir.setdefault(os.path.normcase(os.path.dirname(path)), []).append(f"{os.path.basename(path)}（{why}）")
        for item in preview.items:
            if item.state is PreviewState.READY:
                numbers = distinct_numbers(os.path.basename(item.source_path))
                if len(numbers) > 1:
                    conflicts[item.index] = "、".join(numbers)
                elif item.index not in part_sets and item.index not in wholes:    # rc5 / rc13：分段组的第 1 段、已确认的完整版不按“单个分段”阻塞
                    suffix = segment_suffix(os.path.basename(item.source_path))
                    if suffix is not None:
                        segments[item.index] = suffix
            here = by_dir.get(os.path.normcase(os.path.dirname(item.source_path)), [])
            stem = os.path.splitext(os.path.basename(item.source_path))[0].lower()
            mine = [entry for entry in here if entry.lower().startswith(stem + ".")]   # entry = 文件名（原因）
            if mine:
                notes[item.index] = mine
            if trick_notes.get(item.index):
                notes[item.index] = notes.get(item.index, []) + trick_notes[item.index]   # rc10：缩略图文件夹未移动的原因
        return PreviewRound(preview, companions, ambiguous, refused, discovery, too_long, scan.unattributed,
                            None, self.library_root, settings_key(self.settings), conflicts, notes,
                            segment_suffixes=segments, part_sets=dict(part_sets), part_plans=part_plans,
                            multipart_targets=multipart_targets, multipart_notes=dict(multipart_notes or {}),
                            multipart_blocked=multipart_blocked, sides=dict(sides), held=dict(held), wholes=set(wholes))

    async def execute(self, round_: PreviewRound, *, selection=None, cancel: CancellationToken | None = None) -> RunResult:
        """执行（P4 同步执行器放在工作线程里）。调用方必须已经向用户展示预览并取得确认。"""
        if round_.consumed:
            raise WorkflowError(CONSUMED_TEXT)
        preview = round_.preview
        excluded = excluded_indices(round_)
        requested = set(selection) if selection is not None else None
        if excluded:
            # EL-011：目标路径超过 Windows 限制的条目不交给执行器（否则 P4 会以不准确的原因失败），在报告中给出明确原因；
            # rc3 F03：文件名含多个不同番号的条目同样不执行（无法确定是哪部作品）；
            # rc4 §7：番号后带分段 / 序号后缀的条目不执行（无法确定是否完整作品），源文件保留
            allowed = set(selection) if selection is not None else {i.index for i in preview.items if i.executable}
            selection = tuple(sorted(allowed - excluded))
            if not selection and any(i in round_.held and (requested is None or i in requested) for i in round_.held):
                return await self._archive_only(round_, requested)      # rc11：只有“待确认”的条目：不整理，把它们移进 _FFCC\待确认
            if not selection:
                raise WorkflowError("没有可以执行的条目：目标路径超过 Windows 260 字符限制、文件名中含多个不同番号，"
                                    "文件名在番号后带分段 / 序号后缀（不是完整的分段组），或分段文件无法读取。"
                                    "请缩短目标媒体库路径 / 启用长路径支持，或人工确认后改正文件名再重试")
        entries = []
        for item in preview.items:
            if not item.executable or (selection is not None and item.index not in selection):
                continue
            published, final = round_.multipart_targets.get(item.index, (item.final_media_path, item.final_media_path))
            entry = {
                "index": item.index, "source_path": item.source_path, "source_size": item.source_size,
                "source_identity": file_identity(item.source_path),
                "target_real": os.path.realpath(item.target_directory),
                "target_directory": item.target_directory, "target_media_path": final,
                # G2-01：计划生成的附属文件，供中断后核验“影片已入库但附属文件未完成”
                "artifacts": [p for p in (item.nfo_target, item.poster_target, item.fanart_target, item.thumb_target)
                              if p],
                # rc5：多分段作品的第 2..N 段与字幕一样记录（kind = part），核验 / 补完时按记录的目标路径处理
                "companions": [{"source": c.source_path, "target": c.target_path, "size": _size(c.source_path),
                                "identity": file_identity(c.source_path), "kind": c.kind}
                               for c in round_.part_plans.get(item.index, []) + round_.companions.get(item.index, [])],
            }
            if published != final:
                entry["published_media_path"] = published     # P4 发布的 <番号>.<ext>，整理后改名为 -cd1
            entries.append(entry)
        # rc3 EL-035：同一媒体库 / 源目录同时只允许一个进程整理（操作系统锁，崩溃自动释放）
        lock = directory_lock(self.library_root, round_.source_dir or "", purpose="整理")
        try:
            lock.__enter__()
        except BusyError as exc:
            raise WorkflowError(str(exc)) from None
        try:
            journal = RunJournal(self.home, entries, library_root=self.library_root,
                                 label=f"generation-{preview.generation}")
            self._journals.append(str(journal.path))
            # G2-02：总是带取消令牌；界面 / 命令行通过 request_cancel() 让执行器在当前条目完成后停止
            token = cancel if cancel is not None else CancellationToken()
            self._cancel = token
            if self._stop_requested:     # G2D2-03：在令牌建立之前收到的停止请求不丢失
                token.cancel()
            round_.consumed = True
            try:
                try:
                    result = await _shielded(token, self._orchestrator.execute, preview, selection=selection,
                                             cancel=token)
                except (OrchestrationConsumedError, OrchestrationInputError) as exc:
                    # P4 在开始任何文件操作之前拒绝了这一轮预览：日志如实结束（不是“中断”），给出可读原因
                    journal.finish({"aborted_before_start": type(exc).__name__})
                    raise WorkflowError(_refusal_text(exc)) from None
                # 字幕阶段同样受保护（G2D-03）：被中断时等字幕移动结束再交还调用方
                outcomes = await _shielded(token, self._move_companions, result, round_)
                # rc11：重复副本 / 待确认文件 / 已处理残留移进 <源目录>\_FFCC（只移动；记录写进 记录-<时间>.csv）
                archived = await _shielded(token, archive_after_run, round_, result, outcomes, round_.source_dir,
                                           requested=requested)
            finally:
                self._cancel = None
                self._stop_requested = False
            run = RunResult(result, outcomes, str(journal.path), dict(round_.path_too_long), round_.source_dir,
                            dict(round_.number_conflicts), dict(round_.companion_notes), dict(round_.segment_suffixes),
                            **_multipart_fields(round_))
            _apply_archive(run, archived)
            journal.finish(_summary_dict(run), incomplete=_has_residue(run),
                           target_identities=_target_identities(run))
        finally:
            lock.__exit__(None, None, None)
        return run

    async def _archive_only(self, round_: PreviewRound, requested) -> RunResult:
        """本轮没有任何可以整理的条目，但有“待确认”的条目（疑似广告 / 样片）：不执行 P4，只把它们移进 ``_FFCC`` 下的“待确认”。"""
        run = await self.skip_execution(round_)
        archived = await asyncio.to_thread(archive_after_run, round_, run.result, [], round_.source_dir, requested=requested)
        _apply_archive(run, archived)
        return run

    _cancel: CancellationToken | None = None
    _stop_requested = False

    def request_cancel(self) -> bool:
        """请求停止正在进行（或即将开始）的整理（线程安全）。执行器在当前条目完成后停止；已开始的条目不会被打断成
        半成品。在令牌建立之前调用也有效（G2D2-03）：下一次 execute 一开始即停止。"""
        self._stop_requested = True
        token = self._cancel
        if token is not None:
            token.cancel()
        return True

    @property
    def executing(self) -> bool:
        return self._cancel is not None

    @staticmethod
    def _move_companions(result: BatchExecutionResult, round_: PreviewRound) -> list[CompanionOutcome]:
        outcomes: list[CompanionOutcome] = []
        for item in result.items:
            plans = round_.part_plans.get(item.index, []) + round_.companions.get(item.index, [])
            # G2D-02：只在影片完全成功之后移动字幕。PARTIAL 的目标目录由 P4 的续传检查点管理，往其中放入字幕会使续传以
            # UNEXPECTED_ENTRY 被拒绝；字幕留在原处，续传成功的那一轮会把它们移到影片旁。
            done = item.disposition is ExecutionDisposition.EXECUTED and item.execution_status is ExecutionStatus.SUCCESS
            if done and item.final_media_path:
                poster_from_thumb(os.path.dirname(item.final_media_path))   # rc6：有缩略图而没有封面文件时复制为 poster.jpg
            if not plans and item.index not in round_.multipart_targets:
                continue
            # rc5：多分段作品先把 P4 发布的 <番号>.<ext> 改名为 -cd1；改名失败则其余分段与字幕都不移动（保留在原处）
            rename_error = rename_part_one(*round_.multipart_targets[item.index]) \
                if done and item.index in round_.multipart_targets else None
            part_failed = False
            for plan in plans:
                if done and rename_error is not None:
                    outcomes.append(CompanionOutcome(plan, CompanionStatus.FAILED, rename_error))
                elif done and plan.kind == "part" and part_failed:
                    # R5-07：分段按序号依次移动；前一段没有入库时后面的段保留在原处（媒体库中不留有缺口的 cd 序列）
                    outcomes.append(CompanionOutcome(plan, CompanionStatus.FAILED, PART_GAP_TEXT))
                elif done:
                    outcome = move_companion(plan)
                    part_failed = part_failed or (plan.kind == "part" and outcome.status is not CompanionStatus.MOVED)
                    outcomes.append(outcome)
                elif film_in_library(item):
                    what = {"part": "其余分段", "image": "图片", TRICKPLAY_KIND: "缩略图文件"}.get(plan.kind, "字幕")
                    outcomes.append(CompanionOutcome(plan, CompanionStatus.SKIPPED_FILM_NOT_DONE,
                                                     f"影片已入库但附属文件未完成：{what}在续传完成后移动"))
                else:
                    what = {"part": "该分段", "image": "图片", TRICKPLAY_KIND: "缩略图文件"}.get(plan.kind, "字幕")
                    outcomes.append(CompanionOutcome(plan, CompanionStatus.SKIPPED_FILM_NOT_DONE,
                                                     f"影片尚未进入媒体库，{what}保留在原处"))
        return outcomes

    def retry_companions(self, run: RunResult) -> list[CompanionOutcome]:
        """只重试失败 / 冲突 / 变化的关联文件（影片已成功）。重新取身份，因此只会搬运当前仍存在的源文件。"""
        try:
            with directory_lock(self.library_root, run.source_dir or "", purpose="移动字幕到"):
                return self._retry_companions(run)
        except BusyError as exc:
            raise WorkflowError(str(exc)) from None

    def _retry_companions(self, run: RunResult) -> list[CompanionOutcome]:
        retried: list[CompanionOutcome] = []
        rename_errors: dict[int, str | None] = {}
        parts_broken: set[int] = set()          # R5-07：某段重试仍失败后，同一作品后面的段不再移动
        for outcome in run.companion_outcomes:
            if outcome.status not in (CompanionStatus.FAILED, CompanionStatus.CONFLICT, CompanionStatus.SKIPPED_CHANGED):
                retried.append(outcome)
                continue
            index = outcome.plan.item_index
            if outcome.plan.kind == "part" and index in parts_broken:
                retried.append(CompanionOutcome(outcome.plan, CompanionStatus.FAILED, PART_GAP_TEXT))
                continue
            if index in run.multipart_targets:       # rc5：先补完第 1 段的改名（已完成则无操作）
                if index not in rename_errors:
                    rename_errors[index] = rename_part_one(*run.multipart_targets[index])
                if rename_errors[index] is not None:
                    retried.append(CompanionOutcome(outcome.plan, CompanionStatus.FAILED, rename_errors[index]))
                    continue
            if outcome.plan.kind in ("image", TRICKPLAY_KIND):   # rc7：图片按记录的目标路径重新建立计划（不依赖影片主名）；rc10：缩略图文件同
                fresh_image = plan_transfer(index, outcome.plan.source_path, outcome.plan.target_path, kind=outcome.plan.kind)
                retried.append(move_companion(fresh_image) if fresh_image is not None else outcome)
                continue
            if outcome.plan.kind == "part":
                fresh_part = plan_transfer(index, outcome.plan.source_path, outcome.plan.target_path)
                moved = move_companion(fresh_part) if fresh_part is not None else outcome
                if moved.status is not CompanionStatus.MOVED:
                    parts_broken.add(index)
                retried.append(moved)
                continue
            fresh, _rejected = plan_companions(index, outcome.plan.target_media_path,
                                               [(outcome.plan.source_path, outcome.plan.suffix)])
            retried.append(move_companion(fresh[0]) if fresh else outcome)
        run.companion_outcomes = retried
        return retried

    def merge(self, previous: RunResult, retry: RunResult) -> RunResult:
        merged = merge_retry(previous.result, retry.result)
        # G2-05：重试过的条目以重试轮的字幕结果为准（不与第一轮的“影片未完成，字幕保留”叠加）
        retried = {item.index for item in retry.result.items}
        outcomes = [o for o in previous.companion_outcomes if o.plan.item_index not in retried] + retry.companion_outcomes
        return RunResult(merged, outcomes, retry.journal_path, {**previous.path_too_long, **retry.path_too_long},
                         previous.source_dir or retry.source_dir,
                         {**previous.number_conflicts, **retry.number_conflicts},
                         {**previous.companion_notes, **retry.companion_notes},
                         {**previous.segment_suffixes, **retry.segment_suffixes},
                         part_sets={**previous.part_sets, **retry.part_sets},
                         multipart_targets={**previous.multipart_targets, **retry.multipart_targets},
                         multipart_notes={**previous.multipart_notes, **retry.multipart_notes},
                         multipart_blocked={**previous.multipart_blocked, **retry.multipart_blocked},
                         sides={**previous.sides, **retry.sides}, held={**previous.held, **retry.held},
                         metadata_retries={**previous.metadata_retries, **retry.metadata_retries},
                         wholes=previous.wholes | retry.wholes, group_rules={**previous.group_rules, **retry.group_rules},
                         archive_records=previous.archive_records + retry.archive_records,
                         archive_log=retry.archive_log or previous.archive_log,
                         archive_error=retry.archive_error or previous.archive_error)


def _apply_archive(run: RunResult, archived) -> None:
    """rc12：``archive_after_run`` 的结果（``ArchiveOutcome``）写进执行结果。"""
    run.archive_records = list(archived.records)
    run.archive_log = archived.csv_path
    run.archive_error = archived.error


def archivable_count(round_: "PreviewRound") -> int:
    """rc12（F6）：本轮执行时会被移进 ``_FFCC\待确认`` 的条目数（疑似广告 / 样片）。"""
    return len(round_.held)


async def _shielded(token: CancellationToken, function, *args, **kwargs):
    """在工作线程中运行同步的文件操作。调用方被中断（Ctrl+C / 取消 / 关闭）时：请求停止，等待线程在当前条目完成后
    结束，再把中断交还调用方——线程绝不在调用方不知情的情况下继续移动文件（G2-02 / G2D-03）。"""
    work = asyncio.ensure_future(asyncio.to_thread(function, *args, **kwargs))
    try:
        return await asyncio.shield(work)
    except BaseException:
        token.cancel()
        while not work.done():
            try:
                await asyncio.wait({work})
            except asyncio.CancelledError:
                continue     # 有界：执行器在当前条目完成后检查令牌；字幕移动逐个很快
        raise


def _size(path: str):
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def _target_identities(run: RunResult) -> dict:
    """执行后已在媒体库中的目标媒体身份（rc3 EL-031：核验时识别同大小替换）。"""
    identities = {}
    for item in run.result.items:
        if item.disposition is ExecutionDisposition.EXECUTED and item.final_media_path:
            # rc5：多分段作品的目标媒体是改名后的 -cd1（改名未完成时仍是 P4 发布的路径）
            published, final = run.multipart_targets.get(item.index, (item.final_media_path, item.final_media_path))
            identity = file_identity(final) or file_identity(published)
            if identity is not None:
                identities[item.index] = identity
    return identities


def retryable_in_preview(round_: PreviewRound) -> int:
    """rc3 B05：预览中可以重新获取 / 重新检查的条目数（元数据阶段失败，或执行前检查阻塞）。"""
    count = 0
    for item in round_.preview.items:
        issue = item.issue
        if item.state is PreviewState.UNPREPARED and issue is not None and issue.stage.value == "metadata":
            count += 1
        elif item.state is PreviewState.BLOCKED and issue is not None and issue.reason.value == "preflight_blocked":
            count += 1
    return count


def _has_residue(run: RunResult) -> bool:
    """本轮是否留下需要用户关注的未完成状态（G2-06）：已执行但未完全成功的影片，或未完成的字幕。"""
    for item in run.result.items:
        if item.disposition is ExecutionDisposition.EXECUTED and item.execution_status is not ExecutionStatus.SUCCESS:
            return True
    return any(o.status not in (CompanionStatus.MOVED, CompanionStatus.SKIPPED_FILM_NOT_DONE)
               for o in run.companion_outcomes)


def executable_count(round_: PreviewRound) -> int:
    """实际会交给执行器的条目数：可整理且未被长路径排除（确认框与报告使用；G2-10）。"""
    excluded = excluded_indices(round_)
    return sum(1 for item in round_.preview.items if item.executable and item.index not in excluded)


def retryable_companions(run: RunResult) -> int:
    return sum(1 for o in run.companion_outcomes
               if o.status in (CompanionStatus.FAILED, CompanionStatus.CONFLICT, CompanionStatus.SKIPPED_CHANGED))


def film_in_library(item) -> bool:
    """执行结果中的影片是否已经在媒体库：SUCCESS，或 PARTIAL 但目标媒体已发布且源已不在（G2-04）。"""
    if item.disposition is not ExecutionDisposition.EXECUTED:
        return False
    if item.execution_status is ExecutionStatus.SUCCESS:
        return True
    target = item.final_media_path
    return bool(target) and item.execution_status is ExecutionStatus.PARTIAL and os.path.isfile(target) \
        and not os.path.exists(item.source_path)


def _summary_dict(run: RunResult) -> dict:
    summary = run.result.summary
    counts = {name: getattr(summary, name) for name in (
        "total", "ready", "blocked", "unprepared", "executed", "success", "partial", "failed", "not_selected",
        "cancelled", "rejected", "aborted", "retryable", "deferred", "non_retryable")}
    counts["outcome"] = run.result.outcome.value
    from fc2_organizer_app.report import result_rows, status_counts   # rc3 B04：与界面 / 报告同源的业务状态统计
    counts["status_counts"] = status_counts(result_rows(run))
    counts["companions"] = {status.value: sum(1 for o in run.companion_outcomes if o.status is status)
                            for status in CompanionStatus}
    return counts
