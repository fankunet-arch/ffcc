"""命令行入口：``ffcc <命令>``（或 ``python -m fc2_organizer_app``）。

命令：config / doctor / scan / preview / organize / verify / rescrape / sources / gui。``organize`` 总是先展示完整预览并要求确认（``--yes``
仅用于脚本化场景，由用户显式给出）；失败项重试只在用户确认后进行，没有自动重试循环。
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import os
import sys
from dataclasses import replace
from pathlib import Path

from fc2_organizer_app import __version__
from fc2_organizer_app.engines import EngineError
from fc2_organizer_app.journal import (
    clean_incomplete,
    finish_companions,
    mark_reviewed,
    pending_runs,
    refused_busy,
    verify_run,
)
from fc2_organizer_app.report import export_report, preview_rows, result_rows, status_summary_text
from fc2_organizer_app.settings import (
    AppSettings,
    SettingsError,
    SourceSetting,
    app_home,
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
    executable_count,
    retryable_companions,
    retryable_in_preview,
)

__all__ = ["main"]


def _print_rows(rows, *, limit: int | None = None) -> None:
    for row in rows[:limit] if limit else rows:
        code = f" {row.status_code}" if getattr(row, "status_code", "") else ""
        line = f"[{row.index:>4}] {row.status:<4}{code} {row.number or '-':<12} {Path(row.source_path).name}"
        if getattr(row, "destination", ""):
            line += f"\n        去向：{row.destination}"
        if row.target_media_path:
            line += f"\n        → {row.target_media_path}"
        if row.title:
            line += f"\n        标题：{row.title}"
        if row.reason:
            line += f"\n        原因：{row.reason}"
        if getattr(row, "gaps", ""):
            line += f"\n        资料缺口：{row.gaps}"
        if row.subtitles:
            line += f"\n        字幕：{row.subtitles}"
        if row.field_sources:
            line += f"\n        字段来源：{row.field_sources}"
        if getattr(row, "retryable", ""):
            line += f"\n        可重试：{row.retryable}"
        print(line)


def _confirm(prompt: str) -> bool:
    try:
        return input(f"{prompt} [y/N] ").strip().lower() in ("y", "yes", "是")
    except EOFError:
        return False


def _library(args, settings: AppSettings) -> str:
    library = args.library or settings.library_root
    if not library:
        raise WorkflowError("请用 --library 指定目标媒体库目录，或先执行：ffcc config --library <目录>")
    return os.path.abspath(library)


# ---------------------------------------------------------------- commands

def _check_amane_url(url: str) -> None:
    """G3-13：保存时就按 P6 的地址策略校验（非本机必须 https、无路径 / 账号 / 查询），而不是到使用时才失败。"""
    from fc2_amane_batch import AmaneBatchConfigError, AmaneHostConfig
    try:
        AmaneHostConfig(url, None, acknowledge_host_metadata_writes=True)
    except AmaneBatchConfigError:
        raise SettingsError("Amane 地址不符合要求：本机可用 http://127.0.0.1:端口，其他机器必须是 https://主机[:端口]"
                            "（不含路径、账号或查询参数）") from None


def cmd_config(args, home: Path) -> int:
    settings = load_settings(home)
    changes = {}
    if args.library is not None:
        changes["library_root"] = os.path.abspath(args.library) if args.library else ""
    if args.mode is not None:
        changes["metadata_mode"] = args.mode
    if args.amane_url is not None:
        _check_amane_url(args.amane_url)
        changes["amane_base_url"] = args.amane_url
    if args.ack_metadata_writes is not None:
        changes["amane_acknowledge_metadata_writes"] = args.ack_metadata_writes == "yes"
    if args.concurrency is not None:
        changes["max_in_flight_items"] = args.concurrency
    if getattr(args, "batch_size", None) is not None:
        changes["preview_batch_size"] = args.batch_size
    if getattr(args, "name_with_title", None) is not None:
        changes["name_with_title"] = args.name_with_title == "yes"
    if args.source_deadline is not None:
        changes["source_deadline_seconds"] = args.source_deadline
    sources = {s.source_id: s for s in settings.sources}
    for source_id in args.enable or ():
        sources[source_id] = replace(sources.get(source_id, SourceSetting(source_id)), enabled=True)
    for source_id in args.disable or ():
        sources[source_id] = replace(sources.get(source_id, SourceSetting(source_id)), enabled=False)
    for spec in args.source_url or ():
        source_id, _, url = spec.partition("=")
        sources[source_id] = replace(sources.get(source_id, SourceSetting(source_id)), base_url=url or None)
    if args.enable or args.disable or args.source_url:
        changes["sources"] = tuple(sources.values())
    if changes:
        settings = replace(settings, **changes).validated()
        path = save_settings(settings, home)
        print(f"已保存：{path}")
    if args.token_stdin:
        token = sys.stdin.readline().strip() if not sys.stdin.isatty() else getpass.getpass("Amane token（不回显）：").strip()
        write_token(token, home)
        token = None
        print("已保存 Amane token（不会显示或写入日志）。")
    if args.clear_token:
        clear_token(home)
        print("已删除 Amane token。")
    has_token = read_token(home) is not None
    print(f"配置目录：{home}")
    print(f"元数据模式：{settings.metadata_mode}（builtin = 内置多来源引擎；amane = 经 Amane 宿主）")
    print(f"目标媒体库：{settings.library_root or '（未设置）'}")
    print(f"Amane 地址：{settings.amane_base_url}；token：{'已配置' if has_token else '未配置'}；"
          f"已同意写入 Amane 元数据库：{'是' if settings.amane_acknowledge_metadata_writes else '否'}")
    print(f"并发条目数：{settings.max_in_flight_items}；单来源超时：{settings.source_deadline_seconds} 秒；"
          f"每轮预览条目数：{settings.preview_batch_size}")
    print("目录 / 文件名：" + ("<番号> <标题>（标题过长会省略）" if settings.name_with_title else "只用番号"))
    for s in settings.sources:
        print(f"  来源 {s.source_id:<10} {'启用' if s.enabled else '停用'}  {s.base_url or '（默认地址）'}")
    return 0


async def _doctor(args, home: Path) -> int:
    settings = load_settings(home)
    ok = True
    print(f"FC2 Organizer {__version__}；Python {sys.version.split()[0]}；配置目录 {home}")
    library = settings.library_root
    if not library:
        print("× 未设置目标媒体库（ffcc config --library <目录>）")
        ok = False
    elif not os.path.isdir(library):
        print(f"× 目标媒体库不存在：{library}")
        ok = False
    else:
        print(f"✓ 目标媒体库可访问：{library}")
    for path in pending_runs(home):
        print(f"! 发现未正常结束的执行记录：{path.name}（请运行 ffcc verify）")
    if settings.metadata_mode == "amane":
        try:
            async with OrganizerSession(settings, library or str(home), home=home) as session:
                await session._bundle.preflight()  # noqa: SLF001 - doctor 直接调用宿主前置检查
            print(f"✓ Amane 宿主可用：{settings.amane_base_url}")
        except (EngineError, SettingsError) as exc:
            print(f"× {exc}")
            ok = False
    else:
        enabled = [s.source_id for s in settings.sources if s.enabled]
        print(f"✓ 内置引擎；启用来源：{', '.join(enabled)}")
    return 0 if ok else 1


def cmd_scan(args, home: Path) -> int:
    from fc2_organizer_app.workflow import archive_source_text
    message = archive_source_text(os.path.abspath(args.source))
    if message:                     # rc13 G8：起点在 _FFCC 里，说明为什么是空的
        print(message, file=sys.stderr)
        return 2
    result = OrganizerSession.scan(os.path.abspath(args.source))
    from fc2_metadata_core.normalize import normalize_fc2_number
    from fc2_organizer.orchestration.recognition import fc2_path_recognition_text
    recognized = 0
    for item in result.items:
        verdict = normalize_fc2_number(fc2_path_recognition_text(item.source_path))
        number = verdict.canonical or "（未识别番号）"
        recognized += verdict.canonical is not None
        print(f"[{item.index:>4}] {number:<14} {item.relative_path}")
    for issue in result.issues:
        print(f"! 扫描问题：{issue.kind.value} {issue.path}")
    print(f"共 {len(result.items)} 个媒体文件；识别番号 {recognized} 个；扫描问题 {len(result.issues)} 个。")
    return 0


async def _with_progress(session, total: int, coroutine):
    """获取元数据期间每 2 秒打印一次进度（G3-06）。"""
    base_started, base_finished = session.engine_progress

    async def report():
        while True:
            await asyncio.sleep(2)
            started, finished = session.engine_progress
            print(f"  已获取元数据 {finished - base_finished} / {total}（进行中 {started - finished}）", flush=True)

    reporter = asyncio.ensure_future(report())
    try:
        return await coroutine
    finally:
        reporter.cancel()


async def _execute_with_stop(session, round_):
    """整理期间第一次 Ctrl+C = 请求在当前条目完成后停止（G2-02）；第二次 Ctrl+C 才强制中断。"""
    import signal

    pressed = {"n": 0}

    def on_sigint(_signum, _frame):
        pressed["n"] += 1
        if pressed["n"] == 1 and session.request_cancel():
            print("\n收到停止请求：当前条目完成后停止（再按一次 Ctrl+C 强制中断，之后请运行 ffcc verify）。", flush=True)
            return
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGINT, on_sigint)
    try:
        print("正在整理……（按 Ctrl+C 可在当前条目完成后停止）", flush=True)
        return await session.execute(round_)
    finally:
        signal.signal(signal.SIGINT, previous)


def _print_archive(run) -> None:
    """rc11 / rc12：本轮移进 _FFCC 的文件数与记录文件；记录写不进去（F7）时明确报错。"""
    moved = sum(1 for r in run.archive_records if r.status == "moved")
    if moved:
        print(f"已移进 _FFCC：{moved} 项；归档记录：{run.archive_log}（可用 undo-archive 还原）")
    if run.archive_error:
        print(f"错误：{run.archive_error}", file=sys.stderr)


async def _preview_or_organize(args, home: Path, *, execute: bool) -> int:
    """大目录分轮处理（rc3 G02）：每轮最多 ``preview_batch_size`` 个条目；每轮都先预览再确认（--yes 除外）。"""
    from fc2_organizer_app.workflow import next_window
    settings = load_settings(home)
    library = _library(args, settings)
    source, library = check_paths(os.path.abspath(args.source), library)
    size = settings.preview_batch_size
    previewed: set[str] = set()
    codes: list[int] = []
    async with OrganizerSession(settings, library, home=home) as session:
        window_no = 0
        while True:
            discovery = session.scan(source)
            if not discovery.items and window_no == 0:
                print("源目录中没有可整理的媒体文件。")
                return 0
            window, remaining = next_window(discovery.items, previewed, size)
            if not window:
                break
            window_no += 1
            previewed |= {os.path.normcase(item.source_path) for item in window}
            if remaining or window_no > 1:
                print(f"\n==== 第 {window_no} 批：本批 {len(window)} 个；之后还有 {remaining} 个（每批最多 {size} 个）====")
            code = await _one_window(args, home, session, discovery, window, source, library, execute=execute)
            if code is None:      # 用户取消：不再处理后续批次（R3-13：保留之前批次的失败码）
                return 2 if 2 in codes else 0
            codes.append(code)
            if not remaining:
                break
    if 2 in codes:
        return 2                      # 某一批有失败 / 未完成的条目
    if codes and all(code == 1 for code in codes):
        return 1                      # 每一批都没有可整理的条目
    return 0


async def _one_window(args, home: Path, session, discovery, window, source: str, library: str, *,
                      execute: bool) -> int | None:
    reports = home / "reports"
    print(f"扫描到 {len(discovery.items)} 个媒体文件，本批 {len(window)} 个，正在获取元数据并生成预览（模式：{session.mode}）……")
    round_ = await _with_progress(session, len(window), session.preview(window, discovery=discovery, source_dir=source))
    base = None        # 重试轮的基准结果（rc3 B05：预览阶段的失败项也可重试）
    first = True
    while True:
        rows = preview_rows(round_)
        _print_rows(rows)
        s = round_.preview.summary
        print(f"\n{'预览' if first else '重试预览'}汇总：共 {s.total}；可整理 {executable_count(round_)}；阻塞 {s.blocked}；"
              f"未就绪 {s.unprepared}；带警告 {s.warned}")
        for path in round_.ambiguous_companions:
            print(f"  字幕可能属于多个视频，不会自动移动：{path}")
        for path, why in round_.unattributed_companions:
            print(f"  字幕未归属（{why}）：{path}")
        json_path, csv_path = export_report(rows, reports, label="preview" if first else "retry-preview",
                                            summary={"ready": s.ready, "total": s.total})
        print(f"预览已导出：{csv_path}")
        first = False
        if not execute:
            return 0
        runnable = executable_count(round_)   # G2-10：不含被长路径排除的条目
        held = archivable_count(round_)        # rc12（F6）：疑似广告 / 样片等“待确认”条目，执行时移进 _FFCC\待确认
        if runnable == 0 and held:
            if not args.yes and not _confirm(f"没有可整理的条目；有 {held} 个“待确认”的文件（疑似广告 / 样片）会被移进 "
                                             f"{os.path.join(source, '_FFCC', '待确认')}（只移动，可用 undo-archive 还原），现在执行吗？"):
                print("已取消，未做任何改动。")
                return None
            run = await _execute_with_stop(session, round_)
            if base is not None:
                run = session.merge(base, run)
            rows = result_rows(run)
            _print_rows(rows)
            _print_archive(run)
            export_report(rows, reports, label="result", summary={"outcome": run.result.outcome.value})
            return 2 if run.archive_error else 1
        if runnable == 0:
            again = retryable_in_preview(round_)
            if again and not args.yes and _confirm(f"没有可整理的条目；有 {again} 个条目可以重新获取 / 重新检查，现在重试吗？"):
                skipped = await session.skip_execution(round_)
                base = session.merge(base, skipped) if base is not None else skipped
                round_ = await _with_progress(session, again, session.preview_retry(base))
                continue
            print("没有可整理的条目。")
            return 1
        if not args.yes and not _confirm(f"确认把 {runnable} 个影片整理到 {library}？（只移动“可整理”的条目；不会覆盖任何已有文件）"):
            print("已取消，未做任何改动。")
            return None
        run = await _execute_with_stop(session, round_)
        if base is not None:
            run = session.merge(base, run)
            base = None
        while True:
            rows = result_rows(run)
            _print_rows(rows)
            es = run.result.summary
            print(f"\n结果：{status_summary_text(rows)}；可重试 {es.retryable}")
            json_path, csv_path = export_report(rows, reports, label="result",
                                                summary={"outcome": run.result.outcome.value})
            print(f"结果已导出：{csv_path}；执行记录：{run.journal_path}")
            _print_archive(run)
            failed_subs = retryable_companions(run)
            if failed_subs and not args.yes and _confirm(f"有 {failed_subs} 个字幕未完成，现在重试字幕吗？"):
                session.retry_companions(run)
                continue
            break
        if es.retryable == 0 or args.yes or not _confirm(f"有 {es.retryable} 个条目可以重试，现在重新获取 / 重新检查并重试吗？"):
            return 0 if run.result.outcome.value == "success" and not run.archive_error else 2   # rc12 F7：归档记录写不进去 → 2
        base = run
        round_ = await _with_progress(session, es.retryable, session.preview_retry(run))


async def _rescrape(args, home: Path) -> int:
    """rc3 工作包 C：已入库作品批量重刮 / 资料补全（默认只补缺失；不移动视频、不覆盖已有文件）。"""
    import threading

    from fc2_organizer.images.transport import HttpxImageClient
    from fc2_organizer_app.engines import build_engine
    from fc2_organizer_app.rescrape import MODE_TEXT, STATE_TEXT, needs_work, rescrape, scan_library, summarize

    settings = load_settings(home)
    root = os.path.abspath(args.directory)
    scan = scan_library(root)
    wanted = {n.strip().upper() for n in (args.only or "").split(",") if n.strip()}
    selected = {e.index for e in scan.entries if e.number and e.number.upper() in wanted} if wanted else None
    for entry in scan.entries:
        if selected is not None and entry.index not in selected:
            continue
        missing = ("缺：" + "、".join(entry.missing)) if entry.missing else ("完整" if entry.state == "organized" else "")
        print(f"[{entry.index:>4}] {STATE_TEXT[entry.state]:<8} {entry.number or '-':<12} {missing} {entry.note}")
    targets = [e for e in scan.entries if (selected is None or e.index in selected) and needs_work(e, args.mode)]
    print(f"\n模式：{MODE_TEXT[args.mode]}；共 {len(scan.entries)} 个视频；需要处理 {len(targets)} 个。")
    if args.scan_only or not targets:
        return 0
    if not args.yes and not _confirm(f"为 {len(targets)} 个条目执行“{MODE_TEXT[args.mode]}”？（不移动视频，不覆盖已有文件）"):
        print("已取消，未做任何改动。")
        return 0
    bundle = build_engine(settings, home)
    client = HttpxImageClient()
    stop = threading.Event()

    def progress(done, total):
        print(f"  已处理 {done} / {total}", flush=True)

    try:
        if bundle.preflight is not None:
            await bundle.preflight()
        lock_root = root
        library = settings.library_root
        if library and os.path.isdir(library):
            lib_key = os.path.normcase(os.path.realpath(library))
            root_key = os.path.normcase(os.path.realpath(root))
            if root_key == lib_key or root_key.startswith(lib_key.rstrip(os.sep) + os.sep):
                lock_root = library     # R3-03：处理媒体库中的子目录时锁整个媒体库（与整理互斥）
        outcomes = await rescrape(scan.entries, engine=bundle.engine, image_client=client, mode=args.mode,
                                  selected=selected, max_in_flight=settings.max_in_flight_items, stop=stop,
                                  progress=progress, library_root=lock_root)
    finally:
        await bundle.aclose()
        await client.aclose()
    for outcome in outcomes:
        if outcome.status_code == "NOT_STARTED" and outcome.reason.startswith("已完整"):
            continue
        written = "、".join(Path(p).name for p in outcome.written)
        print(f"  {outcome.status_code:<11} {outcome.entry.number or '-':<12} {outcome.reason} "
              f"{('写入：' + written) if written else ''} {'；'.join(outcome.gaps)} {'；'.join(outcome.changes)}".rstrip())
    print("汇总：" + "；".join(f"{k} {v}" for k, v in sorted(summarize(outcomes).items())))
    return 0 if all(o.status_code in ("SUCCESS", "NOT_STARTED") for o in outcomes) else 2


async def _sources(args, home: Path) -> int:
    """rc3 D01：来源列表与低频可用性测试（与图形界面共用同一实现与最短间隔）。"""
    from fc2_organizer_app.engines import (SOURCE_TEST_MIN_INTERVAL, default_source_url, load_source_tests,
                                           record_source_test, run_source_test, seconds_until_retest)
    settings = load_settings(home)
    tests = load_source_tests(home)
    if args.test is not None:
        ids = args.test or [s.source_id for s in settings.sources if s.enabled]
        for source_id in ids:
            if source_id not in {s.source_id for s in settings.sources}:
                print(f"× 未知来源：{source_id}")
                continue
            wait = seconds_until_retest(home, source_id)
            if wait > 0:
                print(f"- {source_id}：距上次测试不足 {int(SOURCE_TEST_MIN_INTERVAL)} 秒，跳过（{int(wait) + 1} 秒后可再测）")
                continue
            result = await run_source_test(settings, source_id)
            record_source_test(home, result)
            tests[source_id] = result
    for s in settings.sources:
        last = tests.get(s.source_id)
        state = "启用" if s.enabled else "停用"
        url = s.base_url or f"默认 {default_source_url(s.source_id)}"
        latest = f"{last.text}（{last.detail}）" if last else "尚未测试"
        print(f"  {s.source_id:<10} {state}  {url}  最近测试：{latest}")
    return 0


def cmd_verify(args, home: Path) -> int:
    pending = pending_runs(home)
    if not pending:
        print("没有未正常结束的执行记录。")
        return 0
    for path in pending:
        print(f"执行记录：{path}")
        try:
            entries = verify_run(path)
        except (OSError, ValueError):
            print("  无法读取该记录（文件损坏）。使用 --mark-reviewed 可将其改名保留并不再提示。")
            entries = []
        for entry in entries:
            print(f"  [{entry.state.value}] {entry.source_path}\n      → {entry.target_media_path}\n      {entry.guidance}")
            for missing in entry.missing_artifacts:
                print(f"      未生成：{missing}")
            for pending_sub in entry.pending_companions:
                print(f"      字幕仍在原处：{pending_sub}")
            for leftover in entry.leftover_temporaries:
                print(f"      残留临时文件：{leftover}")
        busy = False
        if args.finish_companions and entries:
            results = finish_companions(path)
            busy |= refused_busy(results)
            for source, outcome in results:
                print(f"  补完字幕：{source} → {outcome}")
        if args.clean_incomplete and entries:
            results = clean_incomplete(path)
            busy |= refused_busy(results)
            for directory, outcome in results:
                print(f"  清理：{directory} → {outcome}")
        if args.mark_reviewed:
            if busy:                         # R3D-01：恢复动作被另一个写入者拒绝 → 不标记，以后仍会提示
                print("  未标记：恢复动作没有执行（另一个窗口 / 命令正在写入该媒体库），请稍后重新核验。")
            elif mark_reviewed(path):
                print("  已标记为已核验。")
            else:
                print("  未标记：该记录仍可在某个运行中的窗口 / 命令中续传。")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ffcc", description="FC2 Organizer：批量识别、刮削并安全整理 FC2 媒体。")
    parser.add_argument("--version", action="version", version=f"FC2 Organizer {__version__}")
    parser.add_argument("--home", help="配置目录（默认 %%APPDATA%%\\FFCC 或环境变量 FFCC_HOME）")
    parser.add_argument("--utf8-output", action="store_true",
                        help="标准输出 / 错误输出一律用 UTF-8（输出被重定向到文件或管道、控制台代码页不是 UTF-8 时使用）")
    parser.add_argument("--log-file", metavar="PATH",
                        help="把全部输出同时写入这个文件（UTF-8，追加；中文 / 日文标题不会变成乱码或转义）")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("config", help="查看或修改配置")
    p.add_argument("--library", help="目标媒体库目录（空字符串表示清除）")
    p.add_argument("--mode", choices=("builtin", "amane"))
    p.add_argument("--amane-url")
    p.add_argument("--ack-metadata-writes", choices=("yes", "no"), help="同意 Amane 刮削会写入其元数据库")
    p.add_argument("--token-stdin", action="store_true", help="从标准输入读取 Amane token（不回显）")
    p.add_argument("--clear-token", action="store_true")
    p.add_argument("--concurrency", type=int)
    p.add_argument("--batch-size", type=int, help="每轮预览 / 整理的最多条目数（1..2000；大目录分批处理）")
    p.add_argument("--name-with-title", choices=("yes", "no"),
                   help="目录 / 影片 / NFO 名是否带标题（yes = “<番号> <标题>”，默认；no = 只用番号）")
    p.add_argument("--source-deadline", type=float)
    p.add_argument("--enable", action="append", metavar="SOURCE")
    p.add_argument("--disable", action="append", metavar="SOURCE")
    p.add_argument("--source-url", action="append", metavar="SOURCE=URL", help="覆盖来源地址（URL 为空则恢复默认）")

    sub.add_parser("doctor", help="检查配置、媒体库与元数据宿主")
    p = sub.add_parser("scan", help="只扫描并识别番号（不联网、不改动文件）")
    p.add_argument("source")
    for name, text in (("preview", "扫描 + 获取元数据 + 生成整理预览（不改动文件）"),
                       ("organize", "预览 → 确认 → 整理 → 结果 → 可选重试")):
        p = sub.add_parser(name, help=text)
        p.add_argument("source")
        p.add_argument("--library")
        if name == "organize":
            p.add_argument("--yes", action="store_true", help="跳过确认（仅用于脚本；不会自动重试）")
    p = sub.add_parser("verify", help="核验异常退出时未完成的执行（默认只读）")
    p.add_argument("--mark-reviewed", action="store_true", help="核验完毕，不再提示这些记录")
    p.add_argument("--finish-companions", action="store_true",
                   help="影片已入库而字幕仍在原处时，把字幕移动到影片旁（不覆盖）")
    p.add_argument("--clean-incomplete", action="store_true",
                   help="只建立了目标目录的条目：删除本软件留下的临时文件与空目录，以便重新整理")
    p = sub.add_parser("undo-archive", help="按 _FFCC 里的 记录-<时间>.csv 把归档的文件还原到原位置（不覆盖已有文件）")
    p.add_argument("csv", help="源目录 _FFCC 下的 记录-<时间>.csv")
    p = sub.add_parser("rescrape", help="已整理媒体库的批量重刮 / 资料补全（默认只补缺失；不移动视频、不覆盖）")
    p.add_argument("directory", help="媒体库或其中的目录")
    p.add_argument("--mode", choices=("missing", "nfo", "images", "refresh"), default="missing",
                   help="missing=补缺失（默认）；nfo=只补 NFO；images=只补图片；refresh=生成 NFO 更新候选稿")
    p.add_argument("--only", help="只处理这些番号（逗号分隔，例如 FC2-1234567,FC2-7654321）")
    p.add_argument("--scan-only", action="store_true", help="只扫描并列出缺失情况（只读）")
    p.add_argument("--yes", action="store_true", help="跳过确认（仅用于脚本）")
    p = sub.add_parser("sources", help="列出来源及最近测试结果；--test 进行低频可用性测试")
    p.add_argument("--test", nargs="*", metavar="SOURCE", help="测试指定来源（不写则测试全部已启用来源）")
    sub.add_parser("gui", help="打开图形界面")
    p = sub.add_parser("selfcheck", help="安装自检：依赖完整性、受控 HTTP 功能测试、图片格式处理；--network 另做真实联网测试")
    p.add_argument("--network", action="store_true", help="同时进行真实联网测试（连接来源网站并做一次来源测试）")
    p.add_argument("--json", metavar="PATH", help="把自检结果写入 JSON 文件")
    return parser


def cmd_selfcheck(args, home: Path) -> int:
    """rc4 §4（EL-058）：逐项输出 PASS / FAIL / SKIP；任何一项 FAIL 退出码为 1。"""
    from fc2_organizer_app.selfcheck import results_json, run_selfcheck
    results = run_selfcheck(network=args.network, home=home)
    for result in results:
        print(f"[{result.verdict}] {result.name}: {result.summary}（{result.elapsed_ms:.0f} ms）")
        for line in result.details:
            print(f"        {line}")
    report = results_json(results)
    if args.json:
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("自检结论：" + ("通过" if report["ok"] else "未通过"))
    return 0 if report["ok"] else 1


def _safe_console() -> None:
    """G3-04：输出被重定向 / 管道到 GBK 代码页时，无法编码的字符（♡、✓ 等）以转义形式输出，不让整个命令崩溃。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass


class _Tee:
    """rc11（审核报告 C5）：输出同时写到原来的流和一个 UTF-8 日志文件。"""

    def __init__(self, stream, log) -> None:
        self._stream, self._log = stream, log

    def write(self, text):
        try:
            self._log.write(text)
            self._log.flush()
        except (OSError, ValueError):
            pass
        return self._stream.write(text)

    def flush(self):
        try:
            self._log.flush()
        except (OSError, ValueError):
            pass
        return self._stream.flush()

    def __getattr__(self, name):
        return getattr(self._stream, name)


def _apply_output_options(args) -> object | None:
    """``--utf8-output`` / ``--log-file``。返回需要在结束时关闭的日志文件（没有则 ``None``）。"""
    if args.utf8_output:
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
            except (AttributeError, ValueError):
                pass
    if not args.log_file:
        return None
    try:
        log = open(args.log_file, "a", encoding="utf-8", newline="")
    except OSError as exc:
        print(f"警告：无法写入日志文件 {args.log_file}（{exc.strerror or type(exc).__name__}），输出只显示在屏幕上", file=sys.stderr)
        return None
    sys.stdout, sys.stderr = _Tee(sys.stdout, log), _Tee(sys.stderr, log)
    return log


def main(argv: list[str] | None = None) -> int:
    _safe_console()
    args = build_parser().parse_args(argv)
    log = _apply_output_options(args)
    original = sys.stdout, sys.stderr
    try:
        return _main(args)
    finally:
        if log is not None:
            sys.stdout, sys.stderr = original
            log.close()


def _main(args) -> int:
    home = Path(args.home) if args.home else app_home()
    if args.command == "selfcheck":     # 自检自己报告运行时问题，不因启动检查失败而提前退出
        return cmd_selfcheck(args, home)
    from fc2_organizer_app.runtime_check import runtime_problems
    problems = runtime_problems()
    if problems and args.command == "gui":
        try:
            from fc2_organizer_app.gui import run_gui
            return run_gui(home, problems)
        except ImportError:
            pass
    if problems:
        for problem in problems:
            print(f"错误：{problem}", file=sys.stderr)
        return 3
    try:
        if args.command == "config":
            return cmd_config(args, home)
        if args.command == "doctor":
            return asyncio.run(_doctor(args, home))
        if args.command == "scan":
            return cmd_scan(args, home)
        if args.command == "preview":
            return asyncio.run(_preview_or_organize(args, home, execute=False))
        if args.command == "organize":
            return asyncio.run(_preview_or_organize(args, home, execute=True))
        if args.command == "verify":
            return cmd_verify(args, home)
        if args.command == "undo-archive":
            from fc2_organizer_app.archive import undo_archive
            try:
                results = undo_archive(args.csv)
            except (OSError, UnicodeDecodeError) as exc:
                print(f"错误：无法读取记录文件（{type(exc).__name__}）", file=sys.stderr)
                return 2
            for original, outcome in results:
                print(f"{outcome}：{original}")
            print(f"共 {len(results)} 项，已还原 {sum(1 for _o, r in results if r == '已还原')} 项")
            return 0
        if args.command == "rescrape":
            return asyncio.run(_rescrape(args, home))
        if args.command == "sources":
            return asyncio.run(_sources(args, home))
        if args.command == "gui":
            from fc2_organizer_app.gui import run_gui
            return run_gui(home)
    except (SettingsError, EngineError, WorkflowError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except RuntimeError as exc:
        from fc2_organizer_app.rescrape import RescrapeError
        if not isinstance(exc, RescrapeError):
            raise
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except OSError as exc:   # G2-11：日志 / 报告 / 配置写入失败等：给出可读信息而不是 traceback
        print(f"错误：文件操作失败（{exc.strerror or type(exc).__name__}）：{exc.filename or ''}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("已中断。若中断发生在整理过程中，请运行 ffcc verify 核验实际状态。", file=sys.stderr)
        return 130
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
