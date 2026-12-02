# -*- coding: utf-8 -*-
"""ffcc_dirty_repair / ffcc_sheet_detect 的测试：  python -m pytest test_ffcc_dirty_repair.py -q -p no:cacheprovider"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import ffcc_dirty_repair as rd  # noqa: E402
import ffcc_sheet_detect as sd  # noqa: E402

PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

TILE_W, TILE_H = 100, 56


def make_sheet(path, sheet_index=0, filled=100):
    """10×10 的拼图：每个小格一种纯色（颜色随拼图序号 / 格号变化，所以每张拼图内容都不同），后面 100-filled 格是黑色。"""
    image = Image.new("RGB", (TILE_W * 10, TILE_H * 10), (0, 0, 0))
    for tile in range(filled):
        row, col = divmod(tile, 10)
        color = (40 + (tile * 7 + sheet_index * 13) % 200, 40 + (tile * 11 + sheet_index * 5) % 200, 60 + (sheet_index * 17) % 190)
        image.paste(color, (col * TILE_W, row * TILE_H, (col + 1) * TILE_W, (row + 1) * TILE_H))
    image.save(path, "JPEG", quality=95)


def make_photo(path):
    """同样尺寸、没有拼接缝的普通图片（平滑渐变）。"""
    image = Image.linear_gradient("L").resize((TILE_W * 10, TILE_H * 10)).convert("RGB")
    image.save(path, "JPEG", quality=95)


def work(lib, name):
    folder = lib / name
    folder.mkdir()
    (folder / f"{name}.mp4").write_bytes(b"v")
    return folder


def old_tool_names(count):
    """旧配对工具给拼图编号 -image<K> 的顺序：相对路径的字符串顺序（0,1,10,11,…,2,…）。返回 {原编号: K 位置(0 起)}。"""
    order = sorted((f"{i}.jpg" for i in range(count)), key=str.casefold)
    return {int(name.split(".")[0]): position for position, name in enumerate(order)}


def rows_by_kind(rows, kind):
    return [r for r in rows if r.kind == kind]


# ---- 名字 / 识别 -------------------------------------------------------------------------------------------------------------------

def test_name_helpers():
    assert sd.is_trickplay_dir_name("320 - 10x10") and sd.is_trickplay_dir_name("640-5X5")
    assert not sd.is_trickplay_dir_name("FC2-1234567") and not sd.is_trickplay_dir_name("320 - 10")
    assert sd.is_sheet_file_name("0.jpg") and sd.is_sheet_file_name("12.JPG")
    assert not sd.is_sheet_file_name("cover.jpg") and not sd.is_sheet_file_name("1234.jpg")


@pytest.mark.parametrize("title,expected", [
    ("Fc2-Ppv 2213597 Weekend Limited 3980", "Weekend Limited 3980"),
    ("FC2-PPV-2213597 标题", "标题"),
    ("【FC2-PPV-2213597】标题", "标题"),
    ("fc2 ppv 2213597: 标题", "标题"),
    ("Fc2-Ppv 2213597", ""),
    ("Fc2-Ppv 2213598 标题", "Fc2-Ppv 2213598 标题"),          # 别的番号
    ("Fc2-Ppv 22135970 标题", "Fc2-Ppv 22135970 标题"),        # 更长的数字
    ("标题 Fc2-Ppv 2213597", "标题 Fc2-Ppv 2213597"),           # 不在开头
    ("2213597 标题", "2213597 标题"),
])
def test_strip_leading_number(title, expected):
    assert sd.strip_leading_number(title, "FC2-2213597") == expected


def test_sheet_is_recognised_and_photo_is_not(tmp_path):
    sheet, photo, partial = tmp_path / "s.jpg", tmp_path / "p.jpg", tmp_path / "t.jpg"
    make_sheet(sheet)
    make_photo(photo)
    make_sheet(partial, filled=37)
    info, _ = sd.analyze_sheet(str(sheet))
    assert info is not None and info.tile_width == TILE_W and info.folder_name == "100 - 10x10" and info.empty_tiles == 0
    assert sd.analyze_sheet(str(photo))[0] is None
    part, _ = sd.analyze_sheet(str(partial))
    assert part.empty_tiles == 63 and part.trailing_empty == 63
    (tmp_path / "bad.jpg").write_bytes(b"not an image")
    assert sd.analyze_sheet(str(tmp_path / "bad.jpg"))[0] is None


# ---- 缩略图拼图 --------------------------------------------------------------------------------------------------------------------

def test_sheets_restored_in_order_with_five_sheets(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    folder = work(lib, "FC2-1819563 Weekend Only")
    for k, index in ((2, 0), (3, 1), (4, 2), (5, 3), (6, 4)):             # -image1 是别的图片，拼图从 -image2 开始
        make_sheet(folder / f"FC2-1819563 Weekend Only-image{k}.jpg", index, filled=100 if index < 4 else 40)
    rows, warnings = rd.scan(str(lib))
    sheets = rows_by_kind(rows, "sheet")
    assert not warnings and len(sheets) == 5 and all(r.movable and r.selected for r in sheets)
    assert [os.path.relpath(r.new, folder) for r in sheets] == [f"100 - 10x10\\{i}.jpg" for i in range(5)]
    outcome = rd.execute([r for r in rows if r.movable], str(tmp_path / "logs"))
    assert outcome["failed"] == 0
    assert sorted(os.listdir(folder / "100 - 10x10")) == [f"{i}.jpg" for i in range(5)]
    assert not any("-image" in n for n in os.listdir(folder))
    assert rd.scan(str(lib))[0] == []                                      # 修复后没有东西再需要修


def test_more_than_ten_sheets_restore_the_original_numbering(tmp_path):
    """12 张拼图：旧工具按字符串顺序编号，所以 -image1 是 0.jpg，-image3 是 10.jpg，-image5 是 2.jpg …；本工具按原样还原。"""
    lib = tmp_path / "lib"
    lib.mkdir()
    folder = work(lib, "FC2-1111111 title")
    positions = old_tool_names(12)
    for original, position in positions.items():
        make_sheet(folder / f"FC2-1111111 title-image{position + 1}.jpg", original, filled=100 if original < 11 else 12)
    rows, _ = rd.scan(str(lib))
    sheets = rows_by_kind(rows, "sheet")
    assert len(sheets) == 12 and all(r.movable for r in sheets)
    expected = {}
    for original, position in positions.items():
        expected[f"FC2-1111111 title-image{position + 1}.jpg"] = f"{original}.jpg"
    for row in sheets:
        assert os.path.basename(row.new) == expected[os.path.basename(row.old)]
    # 内容核对：还原后第 11 张是那张只有 12 格有图的最后一张
    rd.execute([r for r in rows if r.movable], str(tmp_path / "logs"))
    last, _ = sd.analyze_sheet(str(folder / "100 - 10x10" / "11.jpg"))
    assert last.empty_tiles == 88
    first, _ = sd.analyze_sheet(str(folder / "100 - 10x10" / "0.jpg"))
    assert first.empty_tiles == 0


def test_wrong_order_is_refused_not_guessed(tmp_path):
    """如果空格出现在“不该是最后一张”的位置（例如按自然顺序而不是字符串顺序编号），宁可不处理。"""
    lib = tmp_path / "lib"
    lib.mkdir()
    folder = work(lib, "FC2-1111111 title")
    for position in range(12):
        make_sheet(folder / f"FC2-1111111 title-image{position + 1}.jpg", position, filled=100 if position < 11 else 12)
    rows, _ = rd.scan(str(lib))
    sheets = rows_by_kind(rows, "sheet")
    assert len(sheets) == 12 and not any(r.movable for r in sheets)
    assert "先后顺序对不上" in sheets[0].note
    assert not os.path.lexists(folder / "100 - 10x10")


def test_photo_named_like_leftover_is_left_alone(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    folder = work(lib, "FC2-1111111 title")
    make_photo(folder / "FC2-1111111 title-image1.jpg")
    (folder / "FC2-1111111 title-image2.jpg").write_bytes(b"x")
    assert rd.scan(str(lib))[0] == []


def test_existing_sheet_folder_blocks_the_group(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    folder = work(lib, "FC2-1111111 title")
    (folder / "100 - 10x10").mkdir()
    make_sheet(folder / "FC2-1111111 title-image1.jpg")
    rows, _ = rd.scan(str(lib))
    assert [r.status for r in rows] == ["不处理"] and "已经有" in rows[0].note


def test_without_pillow_sheets_are_not_guessed(tmp_path, monkeypatch):
    lib = tmp_path / "lib"
    lib.mkdir()
    folder = work(lib, "FC2-1111111 title")
    make_sheet(folder / "FC2-1111111 title-image1.jpg")
    monkeypatch.setattr(rd, "have_pillow", lambda: False)
    rows, warnings = rd.scan(str(lib))
    assert rows == [] and warnings and "Pillow" in warnings[0]


# ---- 目录名重复番号 ----------------------------------------------------------------------------------------------------------------

def test_duplicate_number_in_directory_name_is_fixed_with_companions(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    old = "FC2-2213597 Fc2-Ppv 2213597 Weekend Limited"
    folder = work(lib, old)
    for suffix in (".nfo", "-poster.jpg", "-cd1.mp4", ".zh.srt", "-image1.jpg"):
        (folder / f"{old}{suffix}").write_bytes(b"x")
    (folder / "poster.jpg").write_bytes(b"p")
    (folder / "unrelated.txt").write_bytes(b"u")
    (lib / "FC2-2213598 normal title").mkdir()
    rows, _ = rd.scan(str(lib))
    assert len(rows) == 1 and rows[0].kind == "rename" and rows[0].movable
    outcome = rd.execute(rows, str(tmp_path / "logs"))
    assert outcome["failed"] == 0
    new = "FC2-2213597 Weekend Limited"
    target = lib / new
    assert target.is_dir() and not (lib / old).exists()
    assert sorted(os.listdir(target)) == sorted([f"{new}.mp4", f"{new}.nfo", f"{new}-poster.jpg", f"{new}-cd1.mp4",
                                                 f"{new}.zh.srt", f"{new}-image1.jpg", "poster.jpg", "unrelated.txt"])
    assert rd.scan(str(lib))[0] == []


def test_title_that_is_only_the_number_gives_the_bare_number(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    work(lib, "FC2-2213597 FC2-PPV-2213597")
    rows, _ = rd.scan(str(lib))
    assert os.path.basename(rows[0].new) == "FC2-2213597"
    rd.execute(rows, str(tmp_path / "logs"))
    assert sorted(os.listdir(lib / "FC2-2213597")) == ["FC2-2213597.mp4"]


def test_existing_target_directory_is_never_merged(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    work(lib, "FC2-2213597 Fc2-Ppv 2213597 Same Title")
    (lib / "FC2-2213597 Same Title").mkdir()
    rows, _ = rd.scan(str(lib))
    assert rows[0].status == "不处理" and "已经存在" in rows[0].note


def test_file_conflict_stops_before_the_directory_is_renamed(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    old = "FC2-2213597 Fc2-Ppv 2213597 T"
    folder = work(lib, old)
    (folder / "FC2-2213597 T.mp4").write_bytes(b"already there")           # 新名字已被占用
    rows, _ = rd.scan(str(lib))
    outcome = rd.execute(rows, str(tmp_path / "logs"))
    assert outcome["failed"] == 1 and (lib / old).is_dir() and not (lib / "FC2-2213597 T").exists()
    assert (folder / f"{old}.mp4").read_bytes() == b"v"                      # 没有任何文件被覆盖 / 丢失


def _walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from _walk(child)


def test_gui_scans_and_fixes_the_selected_rows(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("no display")
    from tkinter import messagebox, ttk
    lib = tmp_path / "lib"
    lib.mkdir()
    old = "FC2-2213597 Fc2-Ppv 2213597 Weekend"
    folder = work(lib, old)
    make_sheet(folder / f"{old}-image1.jpg", 0, 100)
    monkeypatch.setattr(rd, "SETTINGS", tmp_path / "settings.json")
    monkeypatch.setattr(rd, "LOG_DIR", tmp_path / "logs")                    # 日志不写进仓库
    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: None)
    seen = {}

    def fake_mainloop(self, n=0):
        buttons = {w["text"]: w for w in _walk(self) if isinstance(w, ttk.Button)}
        entry = next(w for w in _walk(self) if isinstance(w, ttk.Entry))
        entry.delete(0, "end")
        entry.insert(0, str(lib))
        buttons["① 扫描"].invoke()
        table = next(w for w in _walk(self) if isinstance(w, ttk.Treeview))
        kinds = sorted(table.item(i, "values")[1] for i in table.get_children())
        scrolls = [w for w in _walk(self) if isinstance(w, ttk.Scrollbar)]
        seen["kinds"] = kinds
        seen["scrolls"] = sorted(str(w.cget("orient")) for w in scrolls)
        buttons["② 修复选中的"].invoke()
        seen["after"] = sorted(table.item(i, "values")[2] for i in table.get_children())
        self.destroy()

    monkeypatch.setattr(tk.Tk, "mainloop", fake_mainloop)
    rd.run_gui()
    assert seen["kinds"] == ["目录重名", "缩略图拼图"] and seen["scrolls"] == ["horizontal", "vertical"]
    assert seen["after"] == ["已修复", "已修复"]
    assert (lib / "FC2-2213597 Weekend" / "100 - 10x10" / "0.jpg").is_file()
    assert list((tmp_path / "logs").glob("dirty_repair_*.csv"))


def test_sheet_fix_and_rename_work_together_and_can_be_undone(tmp_path):
    lib = tmp_path / "lib"
    lib.mkdir()
    old = "FC2-2213597 Fc2-Ppv 2213597 Weekend"
    folder = work(lib, old)
    make_sheet(folder / f"{old}-image1.jpg", 0, 100)
    make_sheet(folder / f"{old}-image2.jpg", 1, 30)
    before = sorted(str(p.relative_to(lib)) for p in lib.rglob("*"))
    rows, _ = rd.scan(str(lib))
    assert len(rows) == 3
    outcome = rd.execute([r for r in rows if r.movable], str(tmp_path / "logs"))
    assert outcome["failed"] == 0
    new_folder = lib / "FC2-2213597 Weekend"
    assert sorted(os.listdir(new_folder)) == ["100 - 10x10", "FC2-2213597 Weekend.mp4"]
    assert sorted(os.listdir(new_folder / "100 - 10x10")) == ["0.jpg", "1.jpg"]
    undone = rd.undo(outcome["log"])
    assert not undone["skipped"]
    assert sorted(str(p.relative_to(lib)) for p in lib.rglob("*")) == before


def test_launchers_are_ascii_with_crlf_line_endings():
    """cmd.exe mis-parses LF-only batch files that also change the code page (the 'flash and close' of the first rc9 launcher)."""
    for name in ("start_dirty_repair.cmd", "start_image_pairing.cmd"):
        data = (Path(__file__).parent / name).read_bytes()
        assert data.isascii(), name
        assert b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b""), name
        assert b"chcp" not in data.lower(), name
        script = "ffcc_dirty_repair.py" if "repair" in name else "ffcc_image_pairing.py"
        assert script.encode() in data, name


def test_gui_crash_is_logged_and_shown_instead_of_vanishing(tmp_path, monkeypatch):
    import tkinter
    from tkinter import messagebox

    shown = []
    monkeypatch.setattr(rd, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(rd, "run_gui", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(tkinter, "Tk", lambda: type("FakeRoot", (), {"withdraw": lambda self: None})())
    monkeypatch.setattr(messagebox, "showerror", lambda title, text: shown.append((title, text)))
    with pytest.raises(SystemExit):
        rd._run_gui_safely("title")
    assert "boom" in (tmp_path / "logs" / "crash.txt").read_text(encoding="utf-8")
    assert shown and "boom" in shown[0][1]

