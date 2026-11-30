"""图形界面（Tkinter，标准库）：与命令行共用同一个 ``OrganizerSession`` 业务闭环。

线程模型：Tk 只在主线程；一个后台线程运行 asyncio 事件循环，所有网络 / 文件操作以协程提交到该循环，结果经队列回到主线程。
整理（execute）只有在用户看过预览并在确认对话框中同意后才会执行；失败项重试同样需要确认。
"""

from __future__ import annotations

import asyncio
import os
import queue
import threading
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from fc2_organizer_app import __version__
from fc2_organizer_app.engines import EngineError
from fc2_organizer_app.journal import (
    EntryState,
    clean_incomplete,
    finish_companions,
    mark_reviewed,
    pending_runs,
    verify_run,
)
from fc2_organizer_app.report import export_report, preview_rows, result_rows
from fc2_organizer_app.settings import (
    METADATA_MODES,
    SettingsError,
    SourceSetting,
    load_settings,
    read_token,
    save_settings,
    write_token,
)
from fc2_organizer_app.workflow import (
    OrganizerSession,
    WorkflowError,
    check_paths,
    executable_count,
    retryable_companions,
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
                  "未就绪": "#A33B2B", "失败": "#A33B2B", "未完成": "#9A5B13", "未选择": MUTED, "已取消": MUTED}


def _status_tag(status: str) -> str:
    """状态文本可能带说明（例如“部分成功（影片已入库…）”）：按前缀取颜色标签。"""
    return next((key for key in sorted(STATUS_COLOURS, key=len, reverse=True) if status.startswith(key)), "")


class _LoopThread:
    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="ffcc-async", daemon=True)
        self.thread.start()

    def submit(self, coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop)

    def stop(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)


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
        self.busy = False
        self.rows = []
        self._build()
        self.root.after(100, self._drain)
        self.root.after(400, self._check_pending)

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        root = self.root
        root.title(f"FC2 Organizer {__version__}")
        root.geometry("1280x760")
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
                                   ("stop", "停止（当前条目完成后）", self.on_stop),
                                   ("retry", "重试失败项", self.on_retry), ("export", "导出结果", self.on_export),
                                   ("verify", "核验中断的整理", self.on_verify), ("settings", "设置", self.on_settings)):
            button = ttk.Button(side, text=text, style="Side.TButton", command=command)
            button.pack(fill="x", padx=12, pady=4)
            self.buttons[key] = button

        main = ttk.Frame(root, padding=14)
        main.pack(side="left", fill="both", expand=True)
        paths = ttk.Frame(main, style="Card.TFrame", padding=12)
        paths.pack(fill="x")
        self.source_var = tk.StringVar(value=self.settings.last_source_dir)
        self.library_var = tk.StringVar(value=self.settings.library_root)
        for row, (label, var) in enumerate((("待整理目录（源）", self.source_var), ("目标媒体库", self.library_var))):
            ttk.Label(paths, text=label, style="Card.TLabel").grid(row=row, column=0, sticky="w", padx=(0, 8), pady=3)
            ttk.Entry(paths, textvariable=var, width=90).grid(row=row, column=1, sticky="we", pady=3)
            ttk.Button(paths, text="选择…", command=lambda v=var: self._browse(v)).grid(row=row, column=2, padx=6)
        paths.columnconfigure(1, weight=1)
        self.mode_label = ttk.Label(paths, style="Card.TLabel")
        self.mode_label.grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self._refresh_mode()

        table_frame = ttk.Frame(main, style="Card.TFrame", padding=4)
        table_frame.pack(fill="both", expand=True, pady=10)
        columns = ("index", "status", "number", "source", "target", "reason", "subs")
        headings = ("#", "状态", "番号", "源文件", "目标", "原因", "字幕")
        widths = (44, 70, 110, 260, 300, 230, 160)
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        for column, heading, width in zip(columns, headings, widths):
            self.table.heading(column, text=heading)
            self.table.column(column, width=width, anchor="w", stretch=column in ("source", "target", "reason"))
        for status, colour in STATUS_COLOURS.items():
            self.table.tag_configure(status, foreground=colour)
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.table.bind("<<TreeviewSelect>>", self._on_select)

        self.detail = tk.Text(main, height=6, bg=CARD, fg=INK, relief="flat", wrap="word",
                              font=("Microsoft YaHei UI", 9))
        self.detail.pack(fill="x")
        bottom = ttk.Frame(main)
        bottom.pack(fill="x", pady=(8, 0))
        self.progress = ttk.Progressbar(bottom, mode="determinate", length=320)
        self.progress.pack(side="left")
        self.status_var = tk.StringVar(value="就绪。先选择源目录与目标媒体库，然后点击“扫描”。")
        ttk.Label(bottom, textvariable=self.status_var).pack(side="left", padx=12)
        self._update_buttons()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _refresh_mode(self) -> None:
        s = self.settings
        if s.metadata_mode == "amane":
            try:   # G3D-02：token 文件损坏只影响 token，不影响配置与启动
                token_text = "已配置" if read_token(self.home) else "未配置"
            except SettingsError:
                token_text = "文件格式非法，请在“设置”中重新保存"
            text = f"元数据：经 Amane 宿主 {s.amane_base_url}（token {token_text}）"
        else:
            text = "元数据：内置多来源引擎（来源：" + "、".join(x.source_id for x in s.sources if x.enabled) + "）"
        self.mode_label.configure(text=text)

    def _browse(self, var: tk.StringVar) -> None:
        chosen = filedialog.askdirectory(initialdir=var.get() or None)
        if chosen:
            var.set(os.path.normpath(chosen))

    def _update_buttons(self) -> None:
        has_preview = self.round is not None and executable_count(self.round) > 0 and self.run is None
        retryable = self.run is not None and (self.run.result.summary.retryable > 0 or retryable_companions(self.run) > 0)
        state = {"scan": True, "preview": True, "organize": has_preview, "retry": retryable,
                 "export": bool(self.rows), "verify": True, "settings": True}
        for key, button in self.buttons.items():
            if key == "stop":   # 只在整理进行中可用
                executing = self.busy and self.session is not None and self.session.executing
                button.state(["!disabled"] if executing else ["disabled"])
                continue
            button.state(["!disabled"] if state[key] and not self.busy else ["disabled"])

    # ------------------------------------------------------------------ async plumbing
    def _start(self, label: str, coroutine, on_done, *, phase: str = "metadata", total: int = 0) -> None:
        self.busy = True
        self.phase = phase
        self.phase_label = label
        self.pending_total = total
        # G3-06：进度以本阶段开始时的计数为基线（引擎计数在会话内累计）
        self.progress_base = self.session.engine_progress if self.session is not None else (0, 0)
        self._update_buttons()
        self.status_var.set(label)
        if phase == "organize":
            self.progress.configure(mode="indeterminate")
            self.progress.start(12)
        self.future = self.worker.submit(coroutine)
        self.future.add_done_callback(lambda f: self.events.put((on_done, f)))
        self.root.after(250, self._poll_progress)

    phase = ""
    phase_label = ""
    progress_base = (0, 0)
    future = None
    closing = False

    def _drain(self) -> None:
        try:
            while True:
                on_done, future = self.events.get_nowait()
                self.busy = False
                self.progress.stop()
                self.progress.configure(mode="determinate")
                if self.closing:
                    self._finish_close()
                    return
                if future.cancelled():
                    self.status_var.set("已停止获取元数据（没有改动任何文件）。")
                    self._update_buttons()
                    continue
                try:
                    on_done(future.result())
                except (SettingsError, EngineError, WorkflowError) as exc:
                    self.status_var.set(f"错误：{exc}")
                    messagebox.showerror("FC2 Organizer", str(exc))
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
        if self.phase == "metadata" and self.session is not None and self.pending_total:
            started, finished = self.session.engine_progress
            done = finished - self.progress_base[1]
            running = (started - self.progress_base[0]) - done
            self.progress["maximum"] = self.pending_total
            self.progress["value"] = done
            self.status_var.set(f"{self.phase_label}已获取 {done} / {self.pending_total}（进行中 {running}）")
        self._update_buttons()
        self.root.after(250, self._poll_progress)

    pending_total = 0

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
        from fc2_metadata_core.normalize import normalize_fc2_number
        result = OrganizerSession.scan(source)
        self.table.delete(*self.table.get_children())
        recognized = 0
        for item in result.items:
            number = normalize_fc2_number(Path(item.source_path).name).canonical
            recognized += number is not None
            self.table.insert("", "end", values=(item.index, "已扫描" if number else "未识别", number or "",
                                                 item.relative_path, "", "" if number else "文件名中未识别到 FC2 番号", ""))
        self.round = self.run = None
        self.rows = []
        self.status_var.set(f"扫描完成：{len(result.items)} 个媒体文件，识别番号 {recognized} 个，扫描问题 {len(result.issues)} 个。")
        self._update_buttons()

    def on_preview(self) -> None:
        try:
            source, library = self._paths()
            self._remember_paths(source, library)
        except (WorkflowError, SettingsError) as exc:
            messagebox.showwarning("FC2 Organizer", str(exc))
            return
        if not self._discard_ok():
            return

        async def work():
            if self.session is not None:
                await self.session.aclose()
            self.session = OrganizerSession(self.settings, library, home=self.home)
            await self.session.open()
            discovery = self.session.scan(source)
            self.pending_total = len(discovery.items)
            self.progress_base = self.session.engine_progress
            return await self.session.preview(discovery.items, discovery=discovery)

        self.run = None
        self._start("正在扫描并获取元数据（可点击窗口关闭按钮停止，不会改动文件）：", work(), self._show_preview)

    def _show_preview(self, round_) -> None:
        self.round = round_
        self.rows = preview_rows(round_)
        self._fill(self.rows)
        s = round_.preview.summary
        note = f"；{len(round_.ambiguous_companions)} 个字幕可能属于多个视频，不会自动移动" if round_.ambiguous_companions else ""
        self.status_var.set(f"预览：共 {s.total}；可整理 {s.ready}；阻塞 {s.blocked}；未就绪 {s.unprepared}；带警告 {s.warned}{note}")
        self._fatal_warning()

    def on_organize(self) -> None:
        count = executable_count(self.round)
        if not messagebox.askyesno("确认整理", f"将把 {count} 个“可整理”的影片移动到：\n{self.session.library_root}\n\n"
                                            "· 只移动预览中“可整理”的条目；\n· 不会覆盖任何已存在的文件或目录；\n"
                                            "· 跨盘移动在校验目标完整后才删除源文件；\n"
                                            "· 可随时点击“停止”，在当前条目完成后停止。\n\n确认开始？"):
            return
        self._start("正在整理（可点击“停止”在当前条目完成后停止）……", self.session.execute(self.round), self._show_result,
                    phase="organize")

    def on_stop(self) -> None:
        if self.session is not None and self.session.request_cancel():
            self.status_var.set("正在停止：当前条目完成后停止，请稍候……")

    def _show_result(self, run) -> None:
        self.run = run
        self.rows = result_rows(run)
        self._fill(self.rows)
        es = run.result.summary
        self.status_var.set(f"结果：{run.result.outcome.value}；成功 {es.success}；部分成功 {es.partial}；失败 {es.failed}；"
                            f"未就绪 {es.unprepared}；可重试 {es.retryable}")
        export_report(self.rows, self.home / "reports", label="result", summary={"outcome": run.result.outcome.value})
        self._fatal_warning()

    def on_retry(self) -> None:
        failed_subs = retryable_companions(self.run)
        if failed_subs and messagebox.askyesno("FC2 Organizer", f"有 {failed_subs} 个字幕未完成（影片已入库），现在重试字幕吗？"):
            async def subs():   # G2-09 / G3-07：字幕单独重试（不覆盖；在工作线程执行）
                await asyncio.to_thread(self.session.retry_companions, self.run)
                return self.run
            self._start("正在重试字幕……", subs(), self._show_result, phase="organize")
            return
        if self.run.result.summary.retryable == 0:
            return

        async def work():
            return await self.session.preview_retry(self.run)

        self._start("正在重新获取 / 重新检查失败项：", work(), self._show_retry_preview,
                    total=self.run.result.summary.retryable)

    def _show_retry_preview(self, retry_round) -> None:
        rows = preview_rows(retry_round)
        self._fill(rows)
        ready = executable_count(retry_round)
        if ready == 0 or not messagebox.askyesno("确认重试", f"重试轮中有 {ready} 个条目可以整理，是否执行？"):
            self._fill(self.rows)
            self.status_var.set("未执行重试。")
            return

        async def work():
            retry_run = await self.session.execute(retry_round)
            return self.session.merge(self.run, retry_run)

        self._start("正在整理重试条目（可点击“停止”）……", work(), self._show_result, phase="organize")

    def on_export(self) -> None:
        directory = filedialog.askdirectory(title="选择导出目录")
        if directory:
            json_path, csv_path = export_report(self.rows, Path(directory), label="ffcc-report")
            messagebox.showinfo("FC2 Organizer", f"已导出：\n{csv_path}\n{json_path}")

    def on_verify(self) -> None:
        pending = pending_runs(self.home)
        if not pending:
            messagebox.showinfo("FC2 Organizer", "没有未正常结束的整理记录。")
            return
        lines = []
        gaps = incomplete = 0
        for path in pending:
            lines.append(f"记录：{path.name}")
            try:
                entries = verify_run(path)
            except (OSError, ValueError):
                lines.append("  无法读取（文件损坏）；标记为已核验后将改名保留。")
                continue
            for entry in entries:
                lines.append(f"[{entry.state.value}] {entry.source_path}\n    {entry.guidance}")
                lines.extend(f"    未生成：{p}" for p in entry.missing_artifacts)
                lines.extend(f"    字幕仍在原处：{p}" for p in entry.pending_companions)
                lines.extend(f"    残留临时文件：{p}" for p in entry.leftover_temporaries)
                gaps += len(entry.pending_companions)
                incomplete += entry.state is EntryState.DIRECTORY_ONLY
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", "\n".join(lines))
        if gaps and messagebox.askyesno("FC2 Organizer", f"有 {gaps} 个字幕仍在原处而影片已入库。现在把它们移动到影片旁吗？（不覆盖）"):
            results = [r for path in pending for r in finish_companions(path)]
            self.detail.insert("end", "\n\n补完字幕：\n" + "\n".join(f"{s} → {o}" for s, o in results))
        if incomplete and messagebox.askyesno("FC2 Organizer", f"有 {incomplete} 个条目只建立了目标目录（源文件完好）。"
                                                             "现在删除本软件留下的临时文件与空目录，以便重新整理吗？"):
            results = [r for path in pending for r in clean_incomplete(path)]
            self.detail.insert("end", "\n\n清理：\n" + "\n".join(f"{d} → {o}" for d, o in results))
        if messagebox.askyesno("FC2 Organizer", "核验结果已显示在下方。处理完毕后是否把这些记录标记为已核验（不再提示）？"):
            for path in pending:
                mark_reviewed(path)

    def on_settings(self) -> None:
        SettingsDialog(self)

    def on_close(self) -> None:
        """G2-02：整理进行中关闭窗口 = 请求在当前条目完成后停止，停止后才退出；不会在没有窗口的情况下继续移动文件。"""
        if self.closing:
            return
        if self.busy and self.phase == "organize":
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
            # 获取元数据 / 预览阶段：不改动文件，直接取消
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
        for row in rows:
            self.table.insert("", "end", iid=str(row.index), tags=(_status_tag(row.status),),
                              values=(row.index, row.status, row.number, Path(row.source_path).name,
                                      row.target_media_path, row.reason, row.subtitles))

    def _on_select(self, _event) -> None:
        selected = self.table.selection()
        if not selected or not self.rows:
            return
        row = next((r for r in self.rows if str(r.index) == selected[0]), None)
        if row is None:
            return
        text = (f"源文件：{row.source_path}\n目标：{row.target_media_path or '—'}\n标题：{row.title or '—'}\n"
                f"原因：{row.reason or '—'}\n字段来源：{row.field_sources or '—'}\n字幕：{row.subtitles or '—'}\n"
                f"警告：{row.warnings or '—'}" + (f"\n可重试：{row.retryable}" if row.retryable else ""))
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)

    def _fatal_warning(self) -> None:
        snapshot = self.session.audit_snapshot() if self.session is not None else None
        if snapshot is not None and getattr(snapshot, "fatal_observed", False):
            messagebox.showwarning("FC2 Organizer", "Amane 宿主上可能仍有任务在写入元数据（不确定）。请在 Amane 中检查任务列表。")

    def _check_pending(self) -> None:
        if pending_runs(self.home):
            messagebox.showwarning("FC2 Organizer", "发现未正常结束或留有未完成条目的整理记录。请点击“核验中断的整理”查看实际状态与处理指引。")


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
        ttk.Label(frame, text="（留空 = 不修改已保存的 token）", style="Muted.TLabel").grid(row=3, column=2, sticky="w")
        ttk.Checkbutton(frame, text="我知道：经 Amane 刮削会把结果写入 Amane 的元数据库", variable=self.ack).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(4, 10))
        ttk.Label(frame, text="来源（内置模式）").grid(row=5, column=0, sticky="nw")
        self.source_vars = {}
        box = ttk.Frame(frame)
        box.grid(row=5, column=1, columnspan=2, sticky="w")
        for index, source in enumerate(s.sources):
            var = tk.BooleanVar(value=source.enabled)
            self.source_vars[source.source_id] = (var, source)
            ttk.Checkbutton(box, text=source.source_id, variable=var).grid(row=0, column=index, padx=(0, 12))
        ttk.Label(frame, text="并发条目数").grid(row=6, column=0, sticky="w", pady=(10, 0))
        ttk.Spinbox(frame, from_=1, to=16, textvariable=self.concurrency, width=6).grid(row=6, column=1, sticky="w", pady=(10, 0))
        ttk.Label(frame, text="单来源超时（秒）").grid(row=7, column=0, sticky="w")
        ttk.Spinbox(frame, from_=5, to=120, increment=5, textvariable=self.deadline, width=6).grid(row=7, column=1, sticky="w")
        buttons = ttk.Frame(frame)
        buttons.grid(row=8, column=0, columnspan=3, sticky="e", pady=(16, 0))
        ttk.Button(buttons, text="取消", command=top.destroy).pack(side="right", padx=6)
        ttk.Button(buttons, text="保存", style="Accent.TButton", command=self.save).pack(side="right")

    def save(self) -> None:
        app = self.app
        try:
            sources = tuple(SourceSetting(source.source_id, var.get(), source.base_url)
                            for var, source in self.source_vars.values())
            settings = replace(app.settings, metadata_mode=self.mode.get(), amane_base_url=self.url.get().strip(),
                               amane_acknowledge_metadata_writes=self.ack.get(), sources=sources,
                               max_in_flight_items=int(self.concurrency.get()),
                               source_deadline_seconds=float(self.deadline.get())).validated()
            token = self.token.get().strip()
            if token:
                write_token(token, app.home)
            self.token.set("")
            save_settings(settings, app.home)
        except (SettingsError, tk.TclError, ValueError) as exc:
            messagebox.showerror("设置", str(exc) if isinstance(exc, SettingsError) else "数值格式非法", parent=self.top)
            return
        app.settings = settings
        app._refresh_mode()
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
        import time as _time
        backup = broken.with_name(f"settings.json.broken-{_time.strftime('%Y%m%d-%H%M%S')}")   # 不覆盖旧备份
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
