"""rc7（Owner 2026-12-02 的真实文件）：``FC2PPV 4565638.mp4``（番号前缀与数字之间是空格）原来“未识别到 FC2 番号”，
而同一目录下的 ``FC2PPV-4566647.mp4``（连字符）能识别。识别语法（Phase 1，Amane 插件固定）不变，只把“空格分隔的前缀”折叠成连字符形式。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fc2_metadata_core.normalize import normalize_fc2_number

from fc2_organizer.orchestration.recognition import fc2_recognition_text
from fc2_organizer_app.gui import attach_scrollbars
from fc2_organizer_app.multipart import number_of, segment_info
from fc2_organizer_app.report import result_rows
from fc2_organizer_app.workflow import distinct_numbers, segment_suffix

from app_v1._support import Lab, success_film


def _number(name: str) -> str | None:
    return normalize_fc2_number(fc2_recognition_text(name)).canonical


@pytest.mark.parametrize("name,expected", [
    ("FC2PPV 4565638.mp4", "FC2-4565638"),                     # Owner 的真实文件名
    ("FC2PPV-4566647.mp4", "FC2-4566647"),                     # 原本就识别
    ("FC2-PPV-4568698-1.mp4", "FC2-4568698"),
    ("FC2 PPV 4565638.mp4", "FC2-4565638"),
    ("fc2 ppv 4565638.mp4", "FC2-4565638"),
    ("FC2-PPV 4565638.mp4", "FC2-4565638"),
    ("FC2PPV  4565638.mp4", "FC2-4565638"),
    ("FC2 4565638.mp4", "FC2-4565638"),                        # 无 PPV 的空格形式：6 位以上数字才算
    ("【站点】FC2PPV 4565638 标题.mp4", "FC2-4565638"),
    ("FC2PPV　4565638.mp4", "FC2-4565638"),                # 全角空格
    ("FC2 PPV 4565638.mp4", "FC2-4565638"),            # 不换行空格（独立评审 R7-06）
    ("FC2PPV 20231105.mp4", "FC2-20231105"),                   # 有 PPV 时 8 位数字也可以
    ("FC2PPV4565638.mp4", "FC2-4565638"),
    ("FC2_PPV_4565638.mp4", "FC2-4565638"),
])
def test_names_with_a_separator_between_prefix_and_digits_are_recognised(name, expected):
    assert _number(name) == expected
    assert number_of(name) == expected                               # 应用层各处用同一个函数


@pytest.mark.parametrize("name,expected", [
    ("FC2-PPV-2385025A.mp4", "FC2-2385025"),                   # Owner 的第二批真实文件：数字后紧跟一个字母（A / B 分段）
    ("FC2-PPV-2389900A.mp4", "FC2-2389900"),
    ("FC2-PPV-2385025B.mp4", "FC2-2385025"),
    ("FC2PPV-2385025a.mp4", "FC2-2385025"),
    ("FC2-PPV-2385025A 标题.mp4", "FC2-2385025"),
    ("【站点】FC2PPV 2385025A.mp4", "FC2-2385025"),             # 空格 + 字母同时出现
    ("FC2-PPV-2385025C", "FC2-2385025"),
    ("FC2-PPV-2385025A中文标题.mp4", "FC2-2385025"),             # 字母后紧跟中日韩文字（R7-06）
])
def test_a_single_part_letter_glued_to_the_digits_is_recognised(name, expected):
    assert _number(name) == expected and number_of(name) == expected


@pytest.mark.parametrize("name", [
    "FC2-PPV-2385025AB.mp4",           # 两个字母：不是分段标记
    "FC2-PPV-2385025A1.mp4",           # 字母后还有数字
    "FC2-PPV-2385025Aé.mp4",           # 字母后紧跟别的字母
    "FC2-PPV-1234A.mp4",               # 数字不足 5 位
    "FC2-PPV-123456789A.mp4",          # 数字超过 8 位
    "XFC2-PPV-2385025A.mp4",
])
def test_letter_forms_outside_the_guard_stay_unrecognised(name):
    assert _number(name) is None


def test_a_and_b_files_of_one_work_are_numbered_and_a_lone_a_file_is_organised(tmp_path):
    """同号的 A / B 两个文件（内容不同）→ 同一作品 ``-1`` / ``-2``；只有一个 A 文件 → 普通单文件整理。"""
    films = [success_film("a", "d/FC2-PPV-2385025A.mp4", "FC2-2385025"),
             success_film("c", "d/FC2-PPV-2389900A.mp4", "FC2-2389900")]
    lab = Lab(tmp_path, films)
    lab.write("d/FC2-PPV-2385025B.mp4", b"another part, different bytes")

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            run = await session.execute(round_)
            session.abandon()
            return run

    run = lab.run(scenario())
    rows = result_rows(run)
    assert all(r.status_code == "SUCCESS" for r in rows), [(r.status_code, r.reason) for r in rows]
    assert sorted(p.name for p in lab.library.iterdir()) == ["FC2-2385025", "FC2-2389900"]
    assert sorted(p.name for p in (lab.library / "FC2-2385025").glob("*.mp4")) == ["FC2-2385025-1.mp4", "FC2-2385025-2.mp4"]
    assert (lab.library / "FC2-2389900" / "FC2-2389900.mp4").is_file()
    assert not list(lab.src.rglob("*.mp4"))


@pytest.mark.parametrize("name", [
    "FC2 12345 notes.mp4",
    "FC2 20231105 holiday.mp4",        # 无 PPV 的空格形式只接受 6 / 7 位数字（8 位像日期，R7-05）             # 无 PPV 的空格形式只有 5 位：不当作番号（避免把标题里的数字误认）
    "FC2PPV 1234.mp4",                 # 数字不足 5 位
    "FC2PPV 123456789.mp4",            # 超过 8 位
    "FC2PPV 4565638ab.mp4",            # 数字后紧跟两个字母（单个字母才是分段标记）
    "XFC2PPV 4565638.mp4",             # 前缀粘在别的字母上
    "FC2 PPV.mp4", "video 4565638.mp4", "PPV 4565638.mp4", "2024 FC2.mp4",
])
def test_names_that_are_not_fc2_numbers_stay_unrecognised(name):
    assert _number(name) is None


def test_the_fold_never_changes_names_the_grammar_already_recognised():
    for name in ("FC2-PPV-1234567.mp4", "FC2PPV1234567.mp4", "FC2-1234567.mp4", "[a]fc2_ppv_1234567-1.mkv",
                 "FC2PPV-4566647 美女.mp4"):
        assert fc2_recognition_text(name) == name or _number(name) == normalize_fc2_number(name).canonical


def test_fold_is_idempotent_and_never_loses_a_number_the_grammar_already_found():
    import random
    from fc2_metadata_core.normalize.fc2_number import _FC2_TOKEN_RE
    rng = random.Random(20261202)
    pieces = ["FC2", "fc2", "PPV", "ppv", " ", "  ", "-", "_", "　", "4565638", "123456", "12345", "123456789",
              "a", "Z", "9", ".mp4", "-1", " (2)", "标题", "[x]", "FC2PPV", "FC2-PPV-", "FC2 PPV "]
    for _ in range(4000):
        name = "".join(rng.choice(pieces) for _ in range(rng.randint(1, 9)))
        folded = fc2_recognition_text(name)
        assert fc2_recognition_text(folded) == folded, name                      # 幂等
        before = {m.group(1) for m in _FC2_TOKEN_RE.finditer(name)}
        after = {m.group(1) for m in _FC2_TOKEN_RE.finditer(folded)}
        assert before <= after, (name, folded, before, after)                    # 原来找到的番号不丢


def test_segment_and_multi_number_logic_uses_the_same_view_of_the_name():
    assert segment_info("FC2PPV 4565638-2.mp4") == ("", 2)
    assert segment_suffix("FC2PPV 4565638-2.mp4") == "-2"
    assert segment_suffix("FC2PPV 4565638.mp4") is None
    assert distinct_numbers("FC2PPV 4565638 and FC2PPV-4566647.mp4") == ["FC2-4565638", "FC2-4566647"]
    assert distinct_numbers("FC2PPV 4565638.mp4") == ["FC2-4565638"]


def test_owner_layout_both_files_are_recognised_and_organised(tmp_path):
    """Owner 的目录：作品目录名含番号，文件名一个用连字符、一个用空格——两个都要整理。"""
    films = [success_film("a", "d/FC2-PPV-4565638 关西/FC2PPV 4565638.mp4", "FC2-4565638"),
             success_film("b", "d/FC2-PPV-4566647 福利/FC2PPV-4566647.mp4", "FC2-4566647")]
    lab = Lab(tmp_path, films)

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            run = await session.execute(round_)
            session.abandon()
            return run

    run = lab.run(scenario())
    rows = result_rows(run)
    assert [r.status_code for r in rows] == ["SUCCESS", "SUCCESS"], [(r.status_code, r.reason) for r in rows]
    assert sorted(p.name for p in lab.library.iterdir()) == ["FC2-4565638", "FC2-4566647"]
    for number in ("FC2-4565638", "FC2-4566647"):
        assert (lab.library / number / f"{number}.mp4").is_file()
    assert not list(lab.src.rglob("*.mp4"))


def test_scrollbars_are_laid_out_with_grid_so_they_cannot_be_pushed_out():
    tk = pytest.importorskip("tkinter")
    from tkinter import ttk
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    try:
        frame = ttk.Frame(root)
        frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(frame, columns=("a", "b"), show="headings")
        attach_scrollbars(frame, tree)
        kinds = {w.winfo_class(): w.grid_info() for w in frame.winfo_children()}
        scrolls = [w for w in frame.winfo_children() if isinstance(w, ttk.Scrollbar)]
        assert sorted(str(w.cget("orient")) for w in scrolls) == ["horizontal", "vertical"]
        assert all(w.winfo_manager() == "grid" for w in scrolls) and tree.winfo_manager() == "grid"
        assert tree.cget("yscrollcommand") and tree.cget("xscrollcommand")
        assert kinds
    finally:
        root.destroy()
