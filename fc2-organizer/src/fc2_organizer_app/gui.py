"""图形界面（Tkinter，标准库）：与命令行共用同一个 ``OrganizerSession`` 业务闭环。

线程模型：Tk 只在主线程；一个后台线程运行 asyncio 事件循环，所有网络 / 文件操作（包括扫描）以协程提交到该循环，结果经队列
回到主线程。整理（execute）只有在用户看过预览并在确认对话框中同意后才会执行；失败项重试同样先生成预览再确认。

rc3：
* B01 预览绑定：一轮预览只对生成它时的 源目录 / 媒体库 / 影响结果的配置 有效；任何一项在界面上改变，预览立即失效、“整理”禁用；
  新一轮预览开始前旧预览即被丢弃，因此新预览失败 / 取消后不可能执行旧预览；任务进行中目录输入框与“选择…”被锁定。
* E01 扫描在后台线程执行，可停止（停止后不显示不完整的结果）。
* E03 “停止”按钮覆盖所有阶段：扫描 / 获取元数据 / 生成预览 = 立即停止（不改动文件）；整理 / 重试整理 = 当前条目完成后停止；
  批量重刮 = 当前小批完成后停止。关闭窗口同理，绝不在没有窗口的情况下继续移动文件。
* B05 第一轮没有可整理条目（例如全部未取得元数据）时也可“重试失败项”；重试轮作为新的预览显示，确认后执行并与之前的结果合并。
"""

from __future__ import annotations

import asyncio
import os
import queue
import threading
import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from fc2_organizer_app import __version__
from fc2_organizer_app.engines import (
    SOURCE_TEST_MIN_INTERVAL,
    EngineError,
    build_engine,
    default_source_url,
    load_source_tests,
    record_source_test,
    run_source_test,
    seconds_until_retest,
)
from fc2_organizer_app.journal import (
    EntryState,
    clean_incomplete,
    finish_companions,
    mark_reviewed,
    refused_busy,
    pending_runs,
    verify_run,
)
from fc2_organizer_app.report import (
    STATUS_CODE_TEXT,
    export_report,
    preview_rows,
    result_rows,
    status_summary_text,
)
from fc2_organizer_app.settings import (
    METADATA_MODES,
    SettingsError,
    SourceSetting,
    clear_token,
    load_settings,
    read_token,
    save_settings,
    write_token,
)
from fc2_organizer_app.workflow import (
    OrganizerSession,
    WorkflowError,
    archivable_count,
    check_paths,
    excluded_indices,
    executable_count,
    next_window,
    retryable_companions,
    retryable_in_preview,
    same_path,
    settings_key,
)

__all__ = ["run_gui", "OrganizerApp"]

NAVY = "#1F2A44"
NAVY_LIGHT = "#2E3B5C"
CREAM = "#F6F1E7"
CARD = "#FBF8F2"
INK = "#2B2B2B"
PERSIMMON = "#E0703A"
MUTED = "#7A7468"
STATUS_COLOURS = {"可整理": "#2F6F4E", "成功": "#2F6F4E", "阻塞": "#9A5B13", "部分成功": "#9A5B13",
                  "未就绪": "#A33B2B", "失败": "#A33B2B", "未完成": "#9A5B13", "未选择": MUTED, "已取消": MUTED,
                  "已扫描": INK, "未识别": "#A33B2B"}

STOP_TEXT = {"scan": "已停止扫描（结果未完成，未显示；没有改动任何文件）。",
             "metadata": "已停止获取元数据 / 生成预览（没有改动任何文件）。"}


def _status_tag(status: str) -> str:
    """状态文本可能带说明（例如“部分成功（影片已入库…）”）：按前缀取颜色标签。"""
    return next((key for key in sorted(STATUS_COLOURS, key=len, reverse=True) if status.startswith(key)), "")


def attach_scrollbars(container, tree) -> None:
    """rc7：给表格加纵向 + 横向滚动条。用 grid 布局：滚动条的位置固定、永远占得到空间——
    表格列总宽超过窗口时（高分辨率缩放、窗口较小），不会再把滚动条挤到窗口外面（Owner：“没有下拉框，无法下拉”）。
    鼠标滚轮由 Treeview 自带的绑定处理。"""
    vertical = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
    horizontal = ttk.Scrollbar(container, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    tree.grid(row=0, column=0, sticky="nsew")
    vertical.grid(row=0, column=1, sticky="ns")
    horizontal.grid(row=1, column=0, sticky="we")
    container.rowconfigure(0, weight=1)
    container.columnconfigure(0, weight=1)


class _LoopThread:
    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="ffcc-async", daemon=True)
        self.thread.start()

    def submit(self, coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop)

    def stop(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)


class _RemovalSampler(threading.Thread):
    """整理进度（E02）：每秒统计已移出源位置的源文件数。只读 lstat，不做任何改动；数字来自磁盘实际状态。"""

    def __init__(self, sources: list[str]) -> None:
        super().__init__(name="ffcc-progress", daemon=True)
        self.sources = sources
        self.done = 0
        self.halt = threading.Event()

    def run(self) -> None:
        while not self.halt.wait(1.0):
            self.done = sum(1 for path in self.sources if not os.path.lexists(path))


class OrganizerApp:
    def __init__(self, root: tk.Tk, home: Path) -> None:
        self.root = root
        self.home = home
        self.settings = load_settings(home)
        self.events: queue.Queue = queue.Queue()
        self.worker = _LoopThread()
        self.session: OrganizerSession | None = None
        self.round = None
        self.run = None
        self.base_run = None          # 重试轮的基准结果（执行后与重试轮合并）
        self.busy = False
        self.rows = []
        self.sampler: _RemovalSampler | None = None
        self.started_at = 0.0
        self.source_testing: set[str] = set()   # R3D-03：正在进行的来源测试（跨“设置”对话框实例）
        self.settings_dialog = None              # R3D2-02：最近打开的“设置”对话框（测试结果显示在这里）
        self.job = None               # rc3 G02：大目录分轮处理的任务状态（源 / 媒体库 / 已预览的源文件 / 剩余数）
        self._build()
        self.root.after(100, self._drain)
        self.root.after(400, self._check_pending)

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        root = self.root
        root.title(f"FC2 Organizer {__version__}")
        root.geometry("1280x780")
        root.configure(bg=CREAM)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TFrame", background=CREAM)
        style.configure("Card.TFrame", background=CARD)
        style.configure("TLabel", background=CREAM, foreground=INK, font=("Microsoft YaHei UI", 10))
        style.configure("Card.TLabel", background=CARD, foreground=INK)
        style.configure("Muted.TLabel", background=CREAM, foreground=MUTED)
        style.configure("Side.TFrame", background=NAVY)
        style.configure("Side.TLabel", background=NAVY, foreground=CREAM, font=("Microsoft YaHei UI", 13, "bold"))
        style.configure("Side.TButton", background=NAVY_LIGHT, foreground=CREAM, borderwidth=0, padding=(12, 9),
                        font=("Microsoft YaHei UI", 10))
        style.map("Side.TButton", background=[("active", PERSIMMON), ("disabled", NAVY)],
                  foreground=[("disabled", MUTED)])
        style.configure("Accent.TButton", background=PERSIMMON, foreground="#FFFDF8", borderwidth=0, padding=(14, 8),
                        font=("Microsoft YaHei UI", 10, "bold"))
        style.map("Accent.TButton", background=[("active", "#C85D2A"), ("disabled", "#E8B79E")])
        style.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=INK, rowheight=26,
                        font=("Microsoft YaHei UI", 9))
        style.configure("Treeview.Heading", background=CREAM, foreground=NAVY, font=("Microsoft YaHei UI", 9, "bold"))
        style.configure("Horizontal.TProgressbar", troughcolor=CARD, background=PERSIMMON)

        side = ttk.Frame(root, style="Side.TFrame", width=200)
        side.pack(side="left", fill="y")
        ttk.Label(side, text="FC2 Organizer", style="Side.TLabel").pack(padx=16, pady=(20, 18), anchor="w")
        self.buttons = {}
        for key, text, command in (("scan", "① 扫描", self.on_scan), ("preview", "② 获取元数据并预览", self.on_preview),
                                   ("organize", "③ 确认并整理", self.on_organize),
                                   ("stop", "停止", self.on_stop),
                                   ("retry", "重试失败项", self.on_retry), ("export", "导出结果", self.on_export),
                                   ("verify", "核验中断的整理", self.on_verify),
                                   ("rescrape", "批量重刮（媒体库）", self.on_rescrape),
                                   ("settings", "设置", self.on_settings)):
            button = ttk.Button(side, text=text, style="Side.TButton", command=command)
            button.pack(fill="x", padx=12, pady=4)
            self.buttons[key] = button

        main = ttk.Frame(root, padding=14)
        main.pack(side="left", fill="both", expand=True)
        paths = ttk.Frame(main, style="Card.TFrame", padding=12)
        paths.pack(fill="x")
        self.source_var = tk.StringVar(value=self.settings.last_source_dir)
        self.library_var = tk.StringVar(value=self.settings.library_root)
        self.path_widgets = []
        for row, (label, var) in enumerate((("待整理目录（源）", self.source_var), ("目标媒体库", self.library_var))):
            ttk.Label(paths, text=label, style="Card.TLabel").grid(row=row, column=0, sticky="w", padx=(0, 8), pady=3)
            entry = ttk.Entry(paths, textvariable=var, width=90)
            entry.grid(row=row, column=1, sticky="we", pady=3)
            browse = ttk.Button(paths, text="选择…", command=lambda v=var: self._browse(v))
            browse.grid(row=row, column=2, padx=6)
            self.path_widgets += [entry, browse]
        paths.columnconfigure(1, weight=1)
        self.mode_label = ttk.Label(paths, style="Card.TLabel")
        self.mode_label.grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self._refresh_mode()
        self.source_var.trace_add("write", lambda *_: self._on_paths_changed())
        self.library_var.trace_add("write", lambda *_: self._on_paths_changed())

        table_frame = ttk.Frame(main, style="Card.TFrame", padding=4)
        table_frame.pack(fill="both", expand=True, pady=10)
        columns = ("index", "status", "number", "source", "dest", "target", "reason", "gaps", "subs")
        headings = ("#", "状态", "番号", "源文件", "去向", "目标", "原因", "资料缺口", "字幕")
        widths = (44, 96, 118, 220, 230, 250, 210, 170, 150)
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        for column, heading, width in zip(columns, headings, widths):
            self.table.heading(column, text=heading)
            self.table.column(column, width=width, anchor="w", stretch=column in ("source", "target", "reason"))
        for status, colour in STATUS_COLOURS.items():
            self.table.tag_configure(status, foreground=colour)
        attach_scrollbars(table_frame, self.table)
        self.table.bind("<<TreeviewSelect>>", self._on_select)

        self.detail = tk.Text(main, height=6, bg=CARD, fg=INK, relief="flat", wrap="word",
                              font=("Microsoft YaHei UI", 9))
        self.detail.pack(fill="x")
        bottom = ttk.Frame(main)
        bottom.pack(fill="x", pady=(8, 0))
        self.progress = ttk.Progressbar(bottom, mode="determinate", length=320)
        self.progress.pack(side="left")
        self.status_var = tk.StringVar(value="就绪。先选择源目录与目标媒体库，然后点击“扫描”或“获取元数据并预览”。")
        ttk.Label(bottom, textvariable=self.status_var, wraplength=880, justify="left").pack(
            side="left", padx=12, fill="x", expand=True)
        self._update_buttons()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _refresh_mode(self) -> None:
        s = self.settings
        if s.metadata_mode == "amane":
            try:   # G3D-02：token 文件损坏只影响 token，不影响配置与启动
                token_text = "已配置" if read_token(self.home) else "未配置"
            except SettingsError:
                token_text = "无法读取，请在“设置”中重新保存"
            text = f"元数据：经 Amane 宿主 {s.amane_base_url}（token {token_text}）"
        else:
            text = "元数据：内置多来源引擎（来源：" + "、".join(x.source_id for x in s.sources if x.enabled) + "）"
        self.mode_label.configure(text=text)

    def _browse(self, var: tk.StringVar) -> None:
        if self.busy:
            return
        chosen = filedialog.askdirectory(initialdir=var.get() or None)
        if chosen:
            var.set(os.path.normpath(chosen))

    # ------------------------------------------------------------------ state
    def preview_valid(self) -> bool:
        """B01：当前预览是否仍然对应界面上的源目录、媒体库与配置（且尚未执行）。"""
        r = self.round
        if r is None or self.run is not None or self.session is None or r.consumed:
            return False
        return (same_path(r.source_dir, self.source_var.get().strip())
                and same_path(r.library_root, self.library_var.get().strip())
                and same_path(self.session.library_root, r.library_root)
                and r.settings_key == settings_key(self.settings))

    def _session_matches_fields(self) -> bool:
        if self.session is None or self.run is None:
            return False
        return (same_path(self.session.library_root, self.library_var.get().strip())
                and same_path(self.run.source_dir, self.source_var.get().strip()))

    def _update_buttons(self) -> None:
        valid = self.preview_valid()
        has_preview = valid and (executable_count(self.round) > 0 or archivable_count(self.round) > 0)   # rc12 F6
        if self.run is not None:
            retryable = self._session_matches_fields() and (
                self.run.result.summary.retryable > 0 or retryable_companions(self.run) > 0)
        else:
            retryable = valid and retryable_in_preview(self.round) > 0
        state = {"scan": True, "preview": True, "organize": has_preview, "retry": retryable,
                 "export": bool(self.rows), "verify": True, "rescrape": True, "settings": True}
        for key, button in self.buttons.items():
            if key == "stop":
                stoppable = self.busy and self.phase in ("scan", "metadata", "retry", "organize")
                button.state(["!disabled"] if stoppable else ["disabled"])
                continue
            button.state(["!disabled"] if state[key] and not self.busy else ["disabled"])
        for widget in self.path_widgets:   # B01 / E04：任务进行中不得修改目录
            widget.state(["disabled"] if self.busy else ["!disabled"])

    def _on_paths_changed(self) -> None:
        if self.round is not None and self.run is None and not self.busy and not self.preview_valid():
            self.round = None
            if self.base_run is not None:
                # R3-09：重试预览失效时回到之前的结果（不丢弃已执行的结果与续传信息）
                self._restore_result(self.base_run, "目录或配置已改变：重试预览已失效，已回到之前的结果。")
            else:
                self.status_var.set("目录或配置已改变：之前的预览已失效，不能用于整理。请重新“获取元数据并预览”。")
        self._update_buttons()

    def _restore_result(self, run, message: str) -> None:
        self.run = run
        self.round = None
        self.base_run = None
        self.rows = result_rows(run)
        self._fill(self.rows)
        self.status_var.set(message)

    # ------------------------------------------------------------------ async plumbing
    phase = ""
    phase_label = ""
    _retry_previous = None
    progress_base = (0, 0)
    future = None
    closing = False
    pending_total = 0

    def _start(self, label: str, coroutine, on_done, *, phase: str = "metadata", total: int = 0) -> None:
        self.busy = True
        self.phase = phase
        self.phase_label = label
        self.pending_total = total
        self.started_at = time.monotonic()
        # G3-06：进度以本阶段开始时的计数为基线（引擎计数在会话内累计）
        self.progress_base = self.session.engine_progress if self.session is not None else (0, 0)
        self._update_buttons()
        self.status_var.set(label)
        if phase in ("organize", "scan"):
            self.progress.configure(mode="indeterminate")
            self.progress.start(12)
        self.future = self.worker.submit(coroutine)
        self.future.add_done_callback(lambda f: self.events.put((on_done, f)))
        self.root.after(250, self._poll_progress)

    def _drain(self) -> None:
        try:
            while True:
                on_done, future = self.events.get_nowait()
                phase = self.phase
                self.busy = False
                self.phase = ""
                self.progress.stop()
                self.progress.configure(mode="determinate")
                if self.sampler is not None:
                    self.sampler.halt.set()
                    self.sampler = None
                if self.closing:
                    self._finish_close()
                    return
                previous = self._retry_previous
                self._retry_previous = None
                if future.cancelled():
                    self.status_var.set(STOP_TEXT.get(phase, "已停止（没有改动任何文件）。"))
                    if phase == "retry" and previous is not None and self.run is None:
                        self._restore_result(previous, "已停止重试（没有改动任何文件）：显示之前的结果，可再次“重试失败项”。")
                    self._update_buttons()
                    continue
                if phase == "retry" and previous is not None and self.run is None and future.exception() is not None:
                    # R3-01：空选择执行之后、重试预览完成之前失败：旧预览已被消费，回到它的结果，而不是留下不可执行的预览
                    self._restore_result(previous, "重试未完成（没有改动任何文件）：显示之前的结果，可再次“重试失败项”。")
                try:
                    on_done(future.result())
                except (SettingsError, EngineError, WorkflowError) as exc:
                    self.status_var.set(f"错误：{exc}")
                    messagebox.showerror("FC2 Organizer", str(exc))
                except OSError as exc:
                    self.status_var.set(f"文件操作失败：{exc.strerror or type(exc).__name__}")
                    messagebox.showerror("FC2 Organizer", f"文件操作失败（{exc.strerror or type(exc).__name__}）："
                                                          f"{exc.filename or ''}")
                except Exception as exc:  # 未预期错误：只显示类型，不显示可能含路径以外数据的文本
                    self.status_var.set(f"发生未预期错误（{type(exc).__name__}）")
                    messagebox.showerror("FC2 Organizer", f"发生未预期错误：{type(exc).__name__}。源文件不会因此被删除；"
                                                          "若错误发生在整理过程中，请使用“核验中断的整理”。")
                self._update_buttons()
        except queue.Empty:
            pass
        self.root.after(100, self._drain)

    def _poll_progress(self) -> None:
        if not self.busy:
            self.progress["value"] = 0
            return
        elapsed = int(time.monotonic() - self.started_at)
        if self.phase in ("metadata", "retry") and self.session is not None and self.pending_total:
            started, finished = self.session.engine_progress
            done = finished - self.progress_base[1]
            running = (started - self.progress_base[0]) - done
            self.progress["maximum"] = self.pending_total
            self.progress["value"] = done
            self.status_var.set(f"{self.phase_label}已获取 {done} / {self.pending_total}（进行中 {running}；"
                                f"已用 {elapsed} 秒；可点“停止”）")
        elif self.phase == "scan":
            self.status_var.set(f"{self.phase_label}（已用 {elapsed} 秒；可点“停止”）")
        elif self.phase == "organize" and self.sampler is not None and self.pending_total:
            done = self.sampler.done
            if self.progress["mode"] != "determinate":
                self.progress.stop()
                self.progress.configure(mode="determinate")
            self.progress["maximum"] = self.pending_total
            self.progress["value"] = done
            self.status_var.set(f"{self.phase_label}已移出源位置 {done} / {self.pending_total}（已用 {elapsed} 秒）")
        self._update_buttons()
        self.root.after(250, self._poll_progress)

    # ------------------------------------------------------------------ actions
    def _paths(self) -> tuple[str, str]:
        return check_paths(self.source_var.get().strip(), self.library_var.get().strip())

    def _discard_ok(self) -> bool:
        """G2-06：当前结果中还有可续传 / 可重试条目时，重新扫描 / 预览会丢弃会话内的续传信息，先确认。"""
        if self.run is None:
            return True
        pending = self.run.result.summary.retryable + retryable_companions(self.run)
        if pending == 0:
            return True
        return messagebox.askyesno("FC2 Organizer", f"当前结果中还有 {pending} 个可重试 / 可续传的条目。重新扫描或预览后，"
                                                    "这些条目将不能再自动续传：它们会出现在“核验中断的整理”中，按其中的"
                                                    "指引处理（例如清理只建立了目录的条目后重新整理）。确定继续？")

    def _discard(self) -> None:
        """丢弃当前预览 / 结果（B01：在新一轮开始之前，保证失败或取消后不可能执行旧预览）。"""
        if self.session is not None:
            self.session.abandon()
        self.round = self.run = self.base_run = None
        self.rows = []
        self.table.delete(*self.table.get_children())

    def _remember_paths(self, source: str, library: str) -> None:
        self.settings = replace(self.settings, last_source_dir=source, library_root=library)
        save_settings(self.settings, self.home)

    def on_scan(self) -> None:
        try:
            source, _library = self._paths()
        except WorkflowError as exc:
            messagebox.showwarning("FC2 Organizer", str(exc))
            return
        if not self._discard_ok():
            return
        self._discard()

        def scan():
            from fc2_metadata_core.normalize import normalize_fc2_number
            from fc2_organizer.orchestration.recognition import fc2_path_recognition_text
            result = OrganizerSession.scan(source)
            numbers = [normalize_fc2_number(fc2_path_recognition_text(item.source_path)).canonical
                       for item in result.items]
            return result, numbers

        async def work():
            return await asyncio.to_thread(scan)

        self._start("正在扫描（只读，不联网）", work(), self._show_scan, phase="scan")

    def _show_scan(self, payload) -> None:
        result, numbers = payload
        self.table.delete(*self.table.get_children())
        for item, number in zip(result.items, numbers):
            self.table.insert("", "end", values=(item.index, "已扫描" if number else "未识别", number or "",
                                                 item.relative_path, "", "" if number else "文件名中未识别到 FC2 番号",
                                                 "", ""), tags=("已扫描" if number else "未识别",))
        recognized = sum(1 for n in numbers if n)
        self.status_var.set(f"扫描完成：{len(result.items)} 个媒体文件；识别番号 {recognized} 个；未识别 "
                            f"{len(result.items) - recognized} 个；扫描问题 {len(result.issues)} 个。下一步：获取元数据并预览。")

    def on_preview(self) -> None:
        try:
            source, library = self._paths()
            self._remember_paths(source, library)
        except (WorkflowError, SettingsError) as exc:
            messagebox.showwarning("FC2 Organizer", str(exc))
            return
        except OSError as exc:
            messagebox.showwarning("FC2 Organizer", f"无法保存配置（{exc.strerror or type(exc).__name__}）")
            return
        if not self._discard_ok():
            return
        settings = self.settings
        size = settings.preview_batch_size
        job = self.job if (self.job is not None and same_path(self.job["source"], source)
                           and same_path(self.job["library"], library)) else None
        previewed: set[str] = set()
        if job is not None and job["remaining"] > 0:
            if messagebox.askyesno("FC2 Organizer", f"本任务还有 {job['remaining']} 个媒体文件尚未预览（每轮最多 {size} 个）。\n\n"
                                                    "“是” = 预览下一批；“否” = 从头重新预览全部。"):
                previewed = set(job["previewed"])
        self._discard()

        async def work():
            if self.session is not None:
                await self.session.aclose()
                self.session = None
            session = OrganizerSession(settings, library, home=self.home)
            await session.open()
            self.session = session
            discovery = await asyncio.to_thread(session.scan, source)
            window, remaining = next_window(discovery.items, previewed, size)
            self.pending_total = len(window)
            self.progress_base = session.engine_progress
            round_ = await session.preview(window, discovery=discovery, source_dir=source)
            return round_, window, remaining, len(discovery.items)

        def done(payload):
            round_, window, remaining, total = payload
            self.job = {"source": source, "library": library, "remaining": remaining, "total": total,
                        "previewed": previewed | {os.path.normcase(item.source_path) for item in window}}
            self._show_preview(round_)
            if remaining or previewed:
                self.status_var.set(self.status_var.get() + f"。【分批】源目录共 {total} 个媒体文件，本轮 {len(window)} 个，"
                                    f"之后还有 {remaining} 个" + ("：整理完成后再次点击“获取元数据并预览”继续下一批"
                                                            if remaining else "（这是最后一批）"))

        self._start("正在扫描并获取元数据（可点“停止”，不会改动文件）：", work(), done)

    def _show_preview(self, round_) -> None:
        self.round = round_
        self.rows = preview_rows(round_)
        self._fill(self.rows)
        s = round_.preview.summary
        notes = []
        if round_.ambiguous_companions:
            notes.append(f"{len(round_.ambiguous_companions)} 个字幕可能属于多个视频，不会自动移动")
        if round_.unattributed_companions:
            notes.append(f"{len(round_.unattributed_companions)} 个字幕无法确定归属，保留原处（详见“导出结果”或选中条目）")
        retry = retryable_in_preview(round_)
        if retry:
            notes.append(f"{retry} 个条目可“重试失败项”重新获取 / 重新检查")
        prefix = "重试预览" if self.base_run is not None else "预览"
        self.status_var.set(f"{prefix}：共 {s.total}；可整理 {executable_count(round_)}；阻塞 {s.blocked}；"
                            f"未就绪 {s.unprepared}；带警告 {s.warned}" + ("；" + "；".join(notes) if notes else ""))
        self._fatal_warning()

    def on_organize(self) -> None:
        if not self.preview_valid():
            messagebox.showwarning("FC2 Organizer", "预览已失效（目录或配置已改变）。请重新获取元数据并预览后再整理。")
            self._update_buttons()
            return
        round_ = self.round
        count = executable_count(round_)
        held = archivable_count(round_)          # rc12 F6：只有“待确认”条目时也可以执行（只归档）
        held_text = (f"· {held} 个“待确认”的文件（疑似广告 / 样片）移进源目录下的 _FFCC\\待确认（可用 undo-archive 还原）；\n"
                     if held else "")
        if not messagebox.askyesno("确认整理", f"将把 {count} 个“可整理”的影片\n从：{round_.source_dir}\n"
                                            f"移动到：{self.session.library_root}\n\n" + held_text +
                                            "· 只移动预览中“可整理”的条目；\n· 不会覆盖任何已存在的文件或目录；\n"
                                            "· 跨盘移动在校验目标完整后才删除源文件；\n"
                                            "· 可随时点击“停止”，在当前条目完成后停止。\n\n确认开始？"):
            return
        if not self.preview_valid():   # 对话框打开期间不可能改变（任务未开始前输入框可用）：再核对一次
            return
        session, base = self.session, self.base_run
        excluded = excluded_indices(round_)
        sources = [item.source_path for item in round_.preview.items
                   if item.executable and item.index not in excluded]

        async def work():
            run = await session.execute(round_)
            return session.merge(base, run) if base is not None else run

        self.sampler = _RemovalSampler(sources)
        self.sampler.start()
        self._start("正在整理（可点“停止”在当前条目完成后停止）：", work(), self._show_result, phase="organize",
                    total=len(sources))

    def on_stop(self) -> None:
        if not self.busy:
            return
        if self.phase == "organize":
            if self.session is not None and self.session.request_cancel():
                self.status_var.set("正在停止：当前条目完成后停止，请稍候……")
        elif self.future is not None:   # 扫描 / 获取元数据 / 预览：不改动文件，立即停止
            self.future.cancel()

    def _show_result(self, run) -> None:
        self.run = run
        self.round = None
        self.base_run = None
        self.rows = result_rows(run)
        self._fill(self.rows)
        es = run.result.summary
        summary = status_summary_text(self.rows)
        text = f"结果：{summary}；可重试 {es.retryable + retryable_companions(run)}"
        try:
            json_path, _csv = export_report(self.rows, self.home / "reports", label="result",
                                            summary={"outcome": run.result.outcome.value})
            self.status_var.set(text + f"（报告：{json_path.name}）")
        except OSError as exc:   # E04：报告保存失败必须明确显示（结果本身仍显示在表格中）
            self.status_var.set(text + "（结果报告保存失败）")
            messagebox.showwarning("FC2 Organizer", f"整理已结束，但结果报告保存失败（{exc.strerror or type(exc).__name__}）："
                                                    f"{self.home / 'reports'}\n请用“导出结果”另存到其它位置。")
        if run.archive_error:        # rc12 F7：归档记录写不进去，归档已停止
            messagebox.showerror("FC2 Organizer", run.archive_error)
        self._fatal_warning()

    def on_retry(self) -> None:
        if self.run is not None and not self._session_matches_fields():
            messagebox.showwarning("FC2 Organizer", "目录已改变：重试只能针对原来的源目录与媒体库。请把目录改回或重新预览。")
            return
        if self.run is not None:      # R3D-04：字幕重试不联网、与来源设置无关，先于设置检查
            failed_subs = retryable_companions(self.run)
            if failed_subs and messagebox.askyesno("FC2 Organizer", f"有 {failed_subs} 个字幕未完成（影片已入库），现在重试字幕吗？"):
                session, run = self.session, self.run

                async def subs():   # G2-09 / G3-07：字幕单独重试（不覆盖；在工作线程执行）
                    await asyncio.to_thread(session.retry_companions, run)
                    return run
                self._start("正在重试字幕……", subs(), self._show_result, phase="subtitles")
                return
        if self.session is not None and settings_key(self.session.settings) != settings_key(self.settings):
            messagebox.showwarning("FC2 Organizer", "来源 / 元数据设置已改变：重试仍会使用原来的设置。请重新获取元数据并预览，"
                                                    "以使用新的设置。")
            return
        if self.run is not None:
            if self.run.result.summary.retryable == 0:
                return
        elif not self.preview_valid() or retryable_in_preview(self.round) == 0:
            return
        session, run, round_, base = self.session, self.run, self.round, self.base_run

        async def work():
            if run is not None:
                previous = run
            else:   # B05：预览中没有执行任何条目也能重试（空选择，不改动文件）
                skipped = await session.skip_execution(round_)
                previous = session.merge(base, skipped) if base is not None else skipped
                self._retry_previous = previous     # R3-01：之后失败 / 停止时回到这个结果
            retry_round = await session.preview_retry(previous)
            return previous, retry_round

        total = (run.result.summary.retryable if run is not None else retryable_in_preview(round_))
        self._retry_previous = None
        self._start("正在重新获取 / 重新检查失败项：", work(), self._show_retry_preview, phase="retry", total=total)

    def _show_retry_preview(self, payload) -> None:
        previous, retry_round = payload
        self.base_run = previous
        self.run = None
        self._show_preview(retry_round)
        if executable_count(retry_round):
            self.status_var.set(self.status_var.get() + "。确认无误后点击“③ 确认并整理”执行重试轮。")

    def on_export(self) -> None:
        directory = filedialog.askdirectory(title="选择导出目录")
        if not directory:
            return
        try:
            json_path, csv_path = export_report(self.rows, Path(directory), label="ffcc-report")
        except OSError as exc:
            messagebox.showerror("FC2 Organizer", f"导出失败（{exc.strerror or type(exc).__name__}）：{directory}")
            return
        messagebox.showinfo("FC2 Organizer", f"已导出：\n{csv_path}\n{json_path}")

    def on_verify(self) -> None:
        pending = pending_runs(self.home)
        if not pending:
            messagebox.showinfo("FC2 Organizer", "没有未正常结束的整理记录。")
            return
        lines = []
        gaps = incomplete = 0
        readable = []
        for path in pending:
            lines.append(f"记录：{path.name}")
            try:
                entries = verify_run(path)
            except (OSError, ValueError):
                lines.append("  无法读取（文件损坏或格式非法）；标记为已核验后将改名保留。")
                continue
            readable.append(path)
            for entry in entries:
                lines.append(f"[{entry.state.value}] {entry.source_path}\n    {entry.guidance}")
                lines.extend(f"    未生成：{p}" for p in entry.missing_artifacts)
                lines.extend(f"    字幕仍在原处：{p}" for p in entry.pending_companions)
                lines.extend(f"    残留临时文件：{p}" for p in entry.leftover_temporaries)
                gaps += len(entry.pending_companions)
                incomplete += entry.state is EntryState.DIRECTORY_ONLY
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", "\n".join(lines))
        failed: set = set()

        def each(action, title):   # R3-05：逐个记录处理，一个记录出错不影响其它记录
            lines_out = []
            for path in readable:      # 损坏的记录不参与恢复动作，也不会中止其它记录的处理
                try:
                    results = action(path)
                    if refused_busy(results):    # R3D-01：被另一个写入者拒绝 → 未处理，不标记已核验
                        failed.add(path)
                    lines_out += [f"{a} → {b}" for a, b in results]
                except (OSError, ValueError) as exc:
                    failed.add(path)
                    lines_out.append(f"{path.name} → 未处理（{type(exc).__name__}）；没有覆盖或删除其它文件")
            self.detail.insert("end", f"\n\n{title}：\n" + "\n".join(lines_out))

        if gaps and messagebox.askyesno("FC2 Organizer", f"有 {gaps} 个字幕仍在原处而影片已入库。现在把它们移动到影片旁吗？（不覆盖）"):
            each(finish_companions, "补完字幕")
        if incomplete and messagebox.askyesno("FC2 Organizer", f"有 {incomplete} 个条目只建立了目标目录（源文件完好）。"
                                                             "现在删除本软件留下的临时文件与空目录，以便重新整理吗？"):
            each(clean_incomplete, "清理")
        if messagebox.askyesno("FC2 Organizer", "核验结果已显示在下方。处理完毕后是否把这些记录标记为已核验（不再提示）？"):
            kept = [path.name for path in pending if path in failed or not mark_reviewed(path)]
            if kept:
                messagebox.showinfo("FC2 Organizer", "以下记录未标记（仍可在某个运行中的窗口续传，或恢复动作未完成）：\n"
                                    + "\n".join(kept))

    def on_rescrape(self) -> None:
        self.rescrape_window = RescrapeWindow(self)

    def on_settings(self) -> None:
        SettingsDialog(self)

    def on_close(self) -> None:
        """G2-02：整理进行中关闭窗口 = 请求在当前条目完成后停止，停止后才退出；不会在没有窗口的情况下继续移动文件。"""
        if self.closing:
            return
        window = getattr(self, "rescrape_window", None)
        if window is not None and window._running():
            messagebox.showwarning("FC2 Organizer", "批量重刮正在写入文件。请先在“批量重刮”窗口中停止并等待其结束，再关闭程序。")
            return
        if self.busy and self.phase in ("organize", "subtitles"):
            # G2D-03：整理的任何阶段（含刚开始、字幕移动、重试字幕）都等待工作结束后才退出，绝不取消正在移动文件的工作
            if not messagebox.askyesno("FC2 Organizer", "正在整理。是否在当前条目完成后停止并退出？\n"
                                                        "（选“否”继续整理）"):
                return
            self.closing = True
            if self.session is not None:
                self.session.request_cancel()
            self.status_var.set("正在停止：当前条目完成后退出，请稍候……")
            return
        if self.busy and self.future is not None:
            # 扫描 / 获取元数据 / 预览阶段：不改动文件，直接取消
            self.closing = True
            self.future.cancel()
            return
        self._finish_close()

    def _finish_close(self) -> None:
        if self.session is not None:
            try:
                self.worker.submit(self.session.aclose()).result(timeout=10)
            except Exception:
                pass
        self.worker.stop()
        self.root.destroy()

    # ------------------------------------------------------------------ helpers
    def _fill(self, rows) -> None:
        self.table.delete(*self.table.get_children())
        self.detail.delete("1.0", "end")      # 不让上一张表（例如预览）的选中详情留在结果表下面
        for position, row in enumerate(rows):
            # rc12（F9）：重复副本 / 待确认文件有自己的行（与保留的条目同一个序号），所以按行号区分
            self.table.insert("", "end", iid=f"r{position}", tags=(_status_tag(row.status),),
                              values=(row.index, row.status, row.number, Path(row.source_path).name,
                                      row.destination, row.target_media_path, row.reason, row.gaps, row.subtitles))

    def _on_select(self, _event) -> None:
        selected = self.table.selection()
        if not selected or not self.rows:
            return
        try:
            row = self.rows[int(selected[0][1:])]
        except (ValueError, IndexError):
            return
        code = STATUS_CODE_TEXT.get(row.status_code, row.status_code)
        text = (f"源文件：{row.source_path}\n去向：{row.destination or '—'}\n目标：{row.target_media_path or '—'}\n标题：{row.title or '—'}\n"
                f"状态：{row.status}（{row.status_code} {code}）\n原因：{row.reason or '—'}\n"
                f"资料缺口：{row.gaps or '—'}\n字段来源：{row.field_sources or '—'}\n字幕：{row.subtitles or '—'}"
                + (f"\n可重试：{row.retryable}" if row.retryable else ""))
        if self.round is not None and self.run is None:
            notes = [f"{Path(p).name}：{why}" for p, why in self.round.unattributed_companions
                     if os.path.dirname(p) == os.path.dirname(row.source_path)]
            if notes:
                text += "\n未归属的字幕：" + "；".join(notes)
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)

    def _fatal_warning(self) -> None:
        snapshot = self.session.audit_snapshot() if self.session is not None else None
        if snapshot is not None and getattr(snapshot, "fatal_observed", False):
            messagebox.showwarning("FC2 Organizer", "Amane 宿主上可能仍有任务在写入元数据（不确定）。请在 Amane 中检查任务列表。")

    def _check_pending(self) -> None:
        try:
            pending = pending_runs(self.home)
        except OSError:
            return
        if pending:
            messagebox.showwarning("FC2 Organizer", "发现未正常结束或留有未完成条目的整理记录。请点击“核验中断的整理”查看实际状态与处理指引。")


def _inside(child: str, parent: str) -> bool:
    child_key = os.path.normcase(os.path.realpath(child))
    parent_key = os.path.normcase(os.path.realpath(parent))
    return child_key == parent_key or child_key.startswith(parent_key.rstrip(os.sep) + os.sep)


class RescrapeWindow:
    """批量重刮 / 资料补全（模态窗口；rc3 工作包 C）。扫描只读；写入只创建缺失文件，不覆盖、不移动视频。"""

    def __init__(self, app: OrganizerApp) -> None:
        from fc2_organizer_app.rescrape import MODE_TEXT, MODES
        self.app = app
        self.modes = MODES
        self.scan = None
        self.outcomes = None
        self.future = None
        self.stop = threading.Event()
        self.progress = (0, 0)
        top = self.top = tk.Toplevel(app.root)
        top.title("批量重刮 / 资料补全（已整理的媒体库）")
        top.configure(bg=CREAM)
        top.geometry("1100x640")
        top.transient(app.root)
        top.protocol("WM_DELETE_WINDOW", self.close)
        frame = ttk.Frame(top, padding=12)
        frame.pack(fill="both", expand=True)
        head = ttk.Frame(frame, style="Card.TFrame", padding=10)
        head.pack(fill="x")
        ttk.Label(head, text="媒体库或其中的目录", style="Card.TLabel").grid(row=0, column=0, sticky="w")
        self.dir_var = tk.StringVar(value=app.library_var.get())
        ttk.Entry(head, textvariable=self.dir_var, width=80).grid(row=0, column=1, sticky="we", padx=6)
        ttk.Button(head, text="选择…", command=self._browse).grid(row=0, column=2)
        ttk.Label(head, text="模式", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.mode_var = tk.StringVar(value=MODE_TEXT["missing"])
        self.mode_text = MODE_TEXT
        ttk.Combobox(head, textvariable=self.mode_var, values=[MODE_TEXT[m] for m in MODES], state="readonly",
                     width=50).grid(row=1, column=1, sticky="w", padx=6, pady=(6, 0))
        head.columnconfigure(1, weight=1)
        ttk.Label(frame, text="只读扫描后列出每部影片的现有附属文件；处理时只创建缺失的文件，绝不覆盖、删除已有文件，不移动或改名视频。"
                              "“重新获取元数据”只在影片旁生成 .nfo.ffcc-candidate 更新候选稿，不替换现有 NFO。",
                  style="Muted.TLabel", wraplength=1050).pack(fill="x", pady=6)
        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        self.buttons = {}
        for key, text, command in (("scan", "扫描媒体库（只读）", self.on_scan),
                                   ("all", "处理全部需要的条目", lambda: self.on_run(False)),
                                   ("selected", "只处理所选条目", lambda: self.on_run(True)),
                                   ("stop", "停止（当前小批完成后）", self.on_stop),
                                   ("export", "导出结果", self.on_export), ("close", "关闭", self.close)):
            button = ttk.Button(buttons, text=text, command=command)
            button.pack(side="left", padx=(0, 6))
            self.buttons[key] = button
        columns = ("index", "state", "number", "missing", "result", "detail")
        holder = ttk.Frame(frame)
        holder.pack(fill="both", expand=True, pady=8)
        self.table = ttk.Treeview(holder, columns=columns, show="headings", selectmode="extended")
        for column, heading, width in zip(columns, ("#", "状态", "番号", "缺失的附属文件", "结果", "说明 / 写入"),
                                          (50, 110, 120, 220, 110, 520)):
            self.table.heading(column, text=heading)
            self.table.column(column, width=width, anchor="w", stretch=column == "detail")
        attach_scrollbars(holder, self.table)       # rc7：批量重刮窗口的表格原来没有滚动条
        self.status_var = tk.StringVar(value="选择目录后点击“扫描媒体库（只读）”。")
        ttk.Label(frame, textvariable=self.status_var).pack(fill="x")
        self._update()
        top.grab_set()

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(parent=self.top, initialdir=self.dir_var.get() or None)
        if chosen:
            self.dir_var.set(os.path.normpath(chosen))

    def _mode(self) -> str:
        return next(m for m in self.modes if self.mode_text[m] == self.mode_var.get())

    def _running(self) -> bool:
        return self.future is not None and not self.future.done()

    def _update(self) -> None:
        running = self._running()
        has_scan = self.scan is not None
        for key, button in self.buttons.items():
            enabled = {"scan": not running, "all": has_scan and not running, "selected": has_scan and not running,
                       "stop": running, "export": self.outcomes is not None and not running,
                       "close": not running}[key]
            button.state(["!disabled"] if enabled else ["disabled"])

    def _submit(self, coroutine, done, label) -> None:
        self.status_var.set(label)
        self.future = self.app.worker.submit(coroutine)
        self._update()
        self._poll(done)

    def _poll(self, done) -> None:
        if self.future is None:
            return
        if not self.future.done():
            if self.progress[1]:
                self.status_var.set(f"正在处理：已完成 {self.progress[0]} / {self.progress[1]}（停止请求在当前小批完成后生效）")
            self.top.after(200, lambda: self._poll(done))
            return
        future, self.future = self.future, None
        self._update()
        try:
            done(future.result())
        except Exception as exc:   # noqa: BLE001 - 显示原因，不退出
            from fc2_organizer_app.rescrape import RescrapeError
            text = str(exc) if isinstance(exc, (RescrapeError, EngineError, SettingsError, WorkflowError)) \
                else f"发生未预期错误：{type(exc).__name__}（没有覆盖或删除任何文件）"
            self.status_var.set(text)
            messagebox.showerror("批量重刮", text, parent=self.top)
        self._update()

    def on_scan(self) -> None:
        from fc2_organizer_app.rescrape import scan_library
        directory = self.dir_var.get().strip()

        async def work():
            return await asyncio.to_thread(scan_library, directory)

        self.outcomes = None
        self._submit(work(), self._show_scan, "正在只读扫描媒体库……")

    def _show_scan(self, scan) -> None:
        from fc2_organizer_app.rescrape import STATE_TEXT
        self.scan = scan
        self.table.delete(*self.table.get_children())
        for entry in scan.entries:
            missing = "、".join(entry.missing) if entry.state == "organized" else ""
            self.table.insert("", "end", iid=str(entry.index), values=(
                entry.index, STATE_TEXT[entry.state] + ("（完整）" if entry.complete else ""), entry.number or "",
                missing or ("—" if entry.state == "organized" else ""), "", entry.note or entry.media_path))
        counts = {}
        for entry in scan.entries:
            key = "complete" if entry.complete else entry.state
            counts[key] = counts.get(key, 0) + 1
        self.status_var.set(f"扫描完成：{len(scan.entries)} 个视频；已完整 {counts.get('complete', 0)}；缺附属文件 "
                            f"{counts.get('organized', 0)}；无法识别番号 {counts.get('unrecognized', 0)}；不在整理布局 "
                            f"{counts.get('not_organized', 0)}；同号 / 重复 {counts.get('duplicate', 0)}。")

    def on_run(self, only_selected: bool) -> None:
        from fc2_organizer_app.rescrape import needs_work, rescrape
        if self.scan is None:
            return
        if os.path.normcase(os.path.abspath(self.dir_var.get().strip() or ".")) != os.path.normcase(self.scan.root):
            messagebox.showwarning("批量重刮", "目录已改变：请先重新“扫描媒体库（只读）”。", parent=self.top)
            return
        mode = self._mode()
        selected = None
        if only_selected:
            selected = {int(iid) for iid in self.table.selection()}
            if not selected:
                messagebox.showinfo("批量重刮", "请先在表格中选择条目。", parent=self.top)
                return
        targets = [e for e in self.scan.entries if (selected is None or e.index in selected) and needs_work(e, mode)]
        if not targets:
            messagebox.showinfo("批量重刮", "所选范围内没有需要处理的条目（已完整的条目会被跳过）。", parent=self.top)
            return
        what = ("在影片旁生成 NFO 更新候选稿（.nfo.ffcc-candidate），不替换现有 NFO" if mode == "refresh"
                else "只创建缺失的附属文件")
        if not messagebox.askyesno("批量重刮", f"目录：{self.scan.root}\n将为 {len(targets)} 个条目{what}。\n\n· 不移动、不改名视频；\n· 不覆盖、不删除任何已有文件；\n"
                                            "· 会联网获取元数据与图片。\n\n确认开始？", parent=self.top):
            return
        app = self.app
        settings, home, entries = app.settings, app.home, self.scan.entries
        root_dir = self.scan.root
        library = app.library_var.get().strip()
        if library and os.path.isdir(library) and _inside(root_dir, library):
            root_dir = library          # R3-03：扫描的是媒体库中的子目录时，锁整个媒体库（与整理互斥）
        self.stop.clear()

        def progress(done, total):
            self.progress = (done, total)

        async def work():
            from fc2_organizer.images.transport import HttpxImageClient
            bundle = build_engine(settings, home)
            client = HttpxImageClient()
            try:
                if bundle.preflight is not None:
                    await bundle.preflight()
                return await rescrape(entries, engine=bundle.engine, image_client=client, mode=mode,
                                      selected=selected, max_in_flight=settings.max_in_flight_items,
                                      stop=self.stop, progress=progress, library_root=root_dir)
            finally:
                await bundle.aclose()
                await client.aclose()

        self.progress = (0, len(targets))
        self._submit(work(), self._show_outcomes, f"正在处理 {len(targets)} 个条目……")

    def _show_outcomes(self, outcomes) -> None:
        self.outcomes = outcomes
        for outcome in outcomes:
            iid = str(outcome.entry.index)
            written = "、".join(os.path.basename(p) for p in outcome.written)
            detail = "；".join(x for x in (outcome.reason, ("写入：" + written) if written else "",
                                           "；".join(outcome.gaps), "；".join(outcome.changes)) if x)
            if self.table.exists(iid):
                self.table.set(iid, "result", STATUS_CODE_TEXT.get(outcome.status_code, outcome.status_code))
                self.table.set(iid, "detail", detail)
        counts = {}
        for outcome in outcomes:
            counts[outcome.status_code] = counts.get(outcome.status_code, 0) + 1
        self.status_var.set("处理结束：" + "；".join(f"{STATUS_CODE_TEXT.get(k, k)} {v}" for k, v in sorted(counts.items()))
                            + "。建议重新扫描查看最新状态。")
        if self.app.home is not None:
            try:
                self._export(self.app.home / "reports", "rescrape")
            except OSError as exc:
                messagebox.showwarning("批量重刮", f"结果报告保存失败（{exc.strerror or type(exc).__name__}），"
                                                "请用“导出结果”另存。", parent=self.top)

    def _export(self, directory: Path, label: str):
        from fc2_organizer_app.report import ReportRow
        rows = [ReportRow(index=o.entry.index, source_path=o.entry.media_path, number=o.entry.number or "",
                          status=STATUS_CODE_TEXT.get(o.status_code, o.status_code), reason=o.reason,
                          target_media_path=o.entry.directory, title="", field_sources="",
                          subtitles="", warnings="；".join(o.changes), retryable="",
                          status_code=o.status_code,
                          gaps="；".join(o.gaps + [f"写入 {os.path.basename(p)}" for p in o.written]))
                for o in self.outcomes]
        return export_report(rows, directory, label=label, summary={"mode": self._mode()})

    def on_export(self) -> None:
        directory = filedialog.askdirectory(parent=self.top, title="选择导出目录")
        if not directory:
            return
        try:
            json_path, csv_path = self._export(Path(directory), "ffcc-rescrape")
        except OSError as exc:
            messagebox.showerror("批量重刮", f"导出失败（{exc.strerror or type(exc).__name__}）", parent=self.top)
            return
        messagebox.showinfo("批量重刮", f"已导出：\n{csv_path}\n{json_path}", parent=self.top)

    def on_stop(self) -> None:
        self.stop.set()
        self.status_var.set("正在停止：当前小批完成后停止……")

    def close(self) -> None:
        if self._running():
            if not messagebox.askyesno("批量重刮", "正在处理。是否在当前小批完成后停止？（窗口在停止后关闭）", parent=self.top):
                return
            self.stop.set()
            self.top.after(300, self.close_when_done)
            return
        self.top.grab_release()
        self.top.destroy()

    def close_when_done(self) -> None:
        if self._running():
            self.top.after(300, self.close_when_done)
            return
        self.top.grab_release()
        self.top.destroy()


class SettingsDialog:
    def __init__(self, app: OrganizerApp) -> None:
        self.app = app
        s = app.settings
        top = self.top = tk.Toplevel(app.root)
        top.title("设置")
        top.configure(bg=CREAM)
        top.transient(app.root)
        frame = ttk.Frame(top, padding=16)
        frame.pack(fill="both", expand=True)
        self.mode = tk.StringVar(value=s.metadata_mode)
        self.url = tk.StringVar(value=s.amane_base_url)
        self.token = tk.StringVar()
        self.ack = tk.BooleanVar(value=s.amane_acknowledge_metadata_writes)
        self.concurrency = tk.IntVar(value=s.max_in_flight_items)
        self.deadline = tk.DoubleVar(value=s.source_deadline_seconds)
        ttk.Label(frame, text="元数据模式").grid(row=0, column=0, sticky="w")
        ttk.Combobox(frame, textvariable=self.mode, values=METADATA_MODES, state="readonly", width=12).grid(row=0, column=1, sticky="w")
        ttk.Label(frame, text="builtin = 内置多来源引擎；amane = 经 Amane 宿主（需安装 ffcc.fc2-metadata 插件）",
                  style="Muted.TLabel").grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, 10))
        ttk.Label(frame, text="Amane 地址").grid(row=2, column=0, sticky="w")
        ttk.Entry(frame, textvariable=self.url, width=40).grid(row=2, column=1, sticky="w")
        ttk.Label(frame, text="Amane token").grid(row=3, column=0, sticky="w")
        ttk.Entry(frame, textvariable=self.token, show="•", width=40).grid(row=3, column=1, sticky="w")
        token_box = ttk.Frame(frame)
        token_box.grid(row=3, column=2, sticky="w")
        ttk.Label(token_box, text="（留空 = 不修改已保存的 token）", style="Muted.TLabel").pack(side="left")
        ttk.Button(token_box, text="清除已保存的 token", command=self.clear_token).pack(side="left", padx=6)
        ttk.Checkbutton(frame, text="我知道：经 Amane 刮削会把结果写入 Amane 的元数据库", variable=self.ack).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(4, 10))

        ttk.Label(frame, text="来源（内置模式）").grid(row=5, column=0, sticky="nw")
        box = ttk.Frame(frame)
        box.grid(row=5, column=1, columnspan=2, sticky="w")
        tests = load_source_tests(app.home)
        self.testing: set[str] = app.source_testing   # R3D-03：属于应用；关闭再打开对话框也不重复发请求
        self.source_rows = {}
        for index, source in enumerate(s.sources):
            enabled = tk.BooleanVar(value=source.enabled)
            url = tk.StringVar(value=source.base_url or "")
            result = tk.StringVar(value="测试中……" if source.source_id in app.source_testing      # R3D2-02
                                  else self._result_text(tests.get(source.source_id)))
            ttk.Checkbutton(box, text=source.source_id, variable=enabled, width=11).grid(row=index, column=0, sticky="w")
            ttk.Entry(box, textvariable=url, width=34).grid(row=index, column=1, sticky="w", padx=4)
            ttk.Button(box, text="恢复默认", command=lambda v=url: v.set("")).grid(row=index, column=2, padx=2)
            ttk.Button(box, text="测试", command=lambda i=source.source_id: self.test([i])).grid(row=index, column=3, padx=2)
            ttk.Label(box, textvariable=result, style="Muted.TLabel", width=46).grid(row=index, column=4, sticky="w")
            self.source_rows[source.source_id] = (enabled, url, result)
        app.settings_dialog = self
        ttk.Label(box, text="地址留空 = 默认地址（" + "、".join(f"{k} {default_source_url(k)}" for k in self.source_rows)
                            + "）", style="Muted.TLabel").grid(row=len(s.sources), column=0, columnspan=5, sticky="w")
        ttk.Button(box, text="测试全部已启用来源", command=self.test_enabled).grid(row=len(s.sources) + 1, column=0,
                                                                         columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(frame, text="并发条目数").grid(row=6, column=0, sticky="w", pady=(10, 0))
        ttk.Spinbox(frame, from_=1, to=16, textvariable=self.concurrency, width=6).grid(row=6, column=1, sticky="w", pady=(10, 0))
        ttk.Label(frame, text="单来源超时（秒）").grid(row=7, column=0, sticky="w")
        ttk.Spinbox(frame, from_=5, to=120, increment=5, textvariable=self.deadline, width=6).grid(row=7, column=1, sticky="w")
        self.batch = tk.IntVar(value=s.preview_batch_size)
        ttk.Label(frame, text="每轮预览条目数").grid(row=8, column=0, sticky="w")
        ttk.Spinbox(frame, from_=50, to=2000, increment=50, textvariable=self.batch, width=6).grid(row=8, column=1, sticky="w")
        ttk.Label(frame, text="（大目录分批处理；单批最多 2000）", style="Muted.TLabel").grid(row=8, column=2, sticky="w")
        buttons = ttk.Frame(frame)
        buttons.grid(row=9, column=0, columnspan=3, sticky="e", pady=(16, 0))
        ttk.Button(buttons, text="取消", command=top.destroy).pack(side="right", padx=6)
        ttk.Button(buttons, text="保存", style="Accent.TButton", command=self.save).pack(side="right")

    @staticmethod
    def _result_text(result) -> str:
        if result is None:
            return "尚未测试"
        when = time.strftime("%m-%d %H:%M", time.localtime(result.tested_at))
        return f"{when} {result.text}（{result.detail}，{result.elapsed_ms / 1000:.1f} 秒）"

    def _settings(self):
        sources = tuple(SourceSetting(source_id, enabled.get(), url.get().strip() or None)
                        for source_id, (enabled, url, _r) in self.source_rows.items())
        return replace(self.app.settings, metadata_mode=self.mode.get(), amane_base_url=self.url.get().strip(),
                       amane_acknowledge_metadata_writes=self.ack.get(), sources=sources,
                       max_in_flight_items=int(self.concurrency.get()),
                       source_deadline_seconds=float(self.deadline.get()),
                       preview_batch_size=int(self.batch.get())).validated()

    def clear_token(self) -> None:
        """F04：与命令行 ``ffcc config --clear-token`` 相同：删除本机保存的 Amane token（加密或旧版明文）。"""
        if not messagebox.askyesno("设置", "删除本机保存的 Amane token？", parent=self.top):
            return
        try:
            clear_token(self.app.home)
        except OSError as exc:
            messagebox.showerror("设置", f"无法删除（{exc.strerror or type(exc).__name__}）", parent=self.top)
            return
        self.token.set("")
        self.app._refresh_mode()
        messagebox.showinfo("设置", "已删除保存的 Amane token。", parent=self.top)

    def test_enabled(self) -> None:
        self.test([sid for sid, (enabled, _u, _r) in self.source_rows.items() if enabled.get()])

    def test(self, source_ids) -> None:
        """D01：单来源 / 全部已启用来源的低频测试；地址先经原有安全校验（未保存的修改也一样）。"""
        try:
            settings = replace(self._settings(), sources=tuple(
                replace(s, enabled=True) if s.source_id in source_ids else s for s in self._settings().sources))
        except (SettingsError, tk.TclError, ValueError) as exc:
            messagebox.showerror("设置", str(exc) if isinstance(exc, SettingsError) else "数值格式非法", parent=self.top)
            return
        home = self.app.home
        for source_id in source_ids:
            wait = seconds_until_retest(home, source_id)
            result_var = self.source_rows[source_id][2]
            if source_id in self.testing:     # R3-06：测试进行中不重复发请求
                continue
            if wait > 0:
                result_var.set(f"距上次测试不足 {int(SOURCE_TEST_MIN_INTERVAL)} 秒，请 {int(wait) + 1} 秒后再试")
                continue
            result_var.set("测试中……")

            async def work(sid=source_id):
                return await run_source_test(settings, sid)

            self.testing.add(source_id)
            future = self.app.worker.submit(work())
            self._wait(future, source_id)

    def _wait(self, future, source_id) -> None:
        if not future.done():
            self.app.root.after(200, lambda: self._wait(future, source_id))   # 对话框关闭后仍记录结果（R3-06）
            return
        self.testing.discard(source_id)
        try:
            result = future.result()
            record_source_test(self.app.home, result)
            text = self._result_text(result)
        except Exception as exc:   # noqa: BLE001
            text = f"测试未能完成（{type(exc).__name__}）"
        try:   # R3D2-02：显示在最近打开的对话框里（测试进行中关闭再打开时也有反馈）
            dialog = getattr(self.app, "settings_dialog", None) or self
            dialog.source_rows[source_id][2].set(text)
        except (tk.TclError, KeyError):
            pass   # 对话框已关闭

    def save(self) -> None:
        app = self.app
        try:
            settings = self._settings()
            if settings.metadata_mode == "amane":
                from fc2_organizer_app.cli import _check_amane_url
                _check_amane_url(settings.amane_base_url)
            token = self.token.get().strip()
            if token:
                write_token(token, app.home)
            self.token.set("")
            save_settings(settings, app.home)
        except (SettingsError, tk.TclError, ValueError) as exc:
            messagebox.showerror("设置", str(exc) if isinstance(exc, SettingsError) else "数值格式非法", parent=self.top)
            return
        except OSError as exc:
            messagebox.showerror("设置", f"无法保存（{exc.strerror or type(exc).__name__}）", parent=self.top)
            return
        changed = settings_key(settings) != settings_key(app.settings)
        app.settings = settings
        app._refresh_mode()
        if changed:
            app._on_paths_changed()   # B01：影响结果的配置改变 ⇒ 旧预览失效
        self.top.destroy()


def run_gui(home: Path, problems: list[str] | None = None) -> int:
    root = tk.Tk()
    if problems:   # pythonw 没有控制台：运行时 / 依赖不符必须用对话框告诉用户
        root.withdraw()
        messagebox.showerror("FC2 Organizer 无法启动", "\n".join(problems))
        root.destroy()
        return 3
    try:
        OrganizerApp(root, home)
    except SettingsError as exc:
        # G3-05：pythonw 没有控制台——配置损坏必须用对话框说明，并提供“改名保留后以默认配置启动”
        broken = home / "settings.json"
        root.withdraw()
        try:
            load_settings(home)
            settings_broken = False
        except SettingsError:
            settings_broken = True
        if not settings_broken or not broken.exists():
            messagebox.showerror("FC2 Organizer", f"无法启动：{exc}")
            root.destroy()
            return 1
        backup = broken.with_name(f"settings.json.broken-{time.strftime('%Y%m%d-%H%M%S')}")   # 不覆盖旧备份
        if not messagebox.askyesno("FC2 Organizer", f"配置文件无法使用：{exc}\n\n{broken}\n\n"
                                                    f"是否把它改名为 {backup.name}（保留，不删除）并以默认配置启动？"):
            root.destroy()
            return 1
        os.replace(broken, backup)
        root.deiconify()
        OrganizerApp(root, home)
    smoke = os.environ.get("FFCC_GUI_SMOKE_EXIT_MS")   # 安装验证用：窗口建立后按时自行正常关闭
    if smoke and smoke.isdigit():
        root.after(int(smoke), root.destroy)
    root.mainloop()
    return 0
