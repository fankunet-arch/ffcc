# -*- coding: utf-8 -*-
"""ffcc_image_pairing 的测试：  python -m pytest test_ffcc_image_pairing.py -q -p no:cacheprovider"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import ffcc_image_pairing as ip  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0" + b"img"


def make(tmp_path):
    old, lib = tmp_path / "old", tmp_path / "lib"
    old.mkdir()
    lib.mkdir()
    return old, lib


def work(lib, name):
    folder = lib / name
    folder.mkdir()
    (folder / f"{name}.mp4").write_bytes(b"v")
    (folder / "poster.jpg").write_bytes(b"web")        # 来源写入的 poster.jpg / thumb.jpg 不应冲突
    (folder / "thumb.jpg").write_bytes(b"web")
    return folder


def by_name(entries):
    return {e.relative.replace("\\", "/"): e for e in entries}


def test_owner_layout_pairs_by_folder_name_and_by_file_name(tmp_path):
    old, lib = make(tmp_path)
    w1 = work(lib, "FC2-4565638 关西标题")
    w2 = work(lib, "FC2-4566647 福利")
    (old / "FC2-PPV-4565638 关西讹里太可爱了").mkdir()
    (old / "FC2-PPV-4565638 关西讹里太可爱了" / "cover.jpg").write_bytes(JPEG)
    (old / "FC2-PPV-4565638 关西讹里太可爱了" / "2.jpg").write_bytes(JPEG)
    (old / "FC2-PPV-4566647 福利").mkdir()
    (old / "FC2-PPV-4566647 福利" / "FC2PPV-4566647.jpg").write_bytes(JPEG)
    entries = by_name(ip.scan(str(old), str(lib)))
    a = entries["FC2-PPV-4565638 关西讹里太可爱了/cover.jpg"]
    assert a.status == ip.OK and a.basis == "目录名" and a.work_dir == str(w1)
    assert os.path.basename(a.target) == "FC2-4565638 关西标题-poster.jpg"
    assert os.path.basename(entries["FC2-PPV-4565638 关西讹里太可爱了/2.jpg"].target) == "FC2-4565638 关西标题-image1.jpg"
    b = entries["FC2-PPV-4566647 福利/FC2PPV-4566647.jpg"]
    assert b.basis == "文件名" and b.work_dir == str(w2) and b.target.endswith("-image1.jpg")


def test_space_and_letter_spellings_are_understood(tmp_path):
    old, lib = make(tmp_path)
    work(lib, "FC2-2385025 标题")
    (old / "FC2PPV 2385025A.jpg").write_bytes(JPEG)
    (old / "FC2-PPV-2385025B cover.png").write_bytes(JPEG)
    entries = ip.scan(str(old), str(lib))
    assert {e.status for e in entries} == {ip.OK}
    assert sorted(os.path.basename(e.target) for e in entries) == ["FC2-2385025 标题-image1.jpg", "FC2-2385025 标题-poster.png"]


def test_unpaired_cases_are_left_alone_with_a_reason(tmp_path):
    old, lib = make(tmp_path)
    work(lib, "FC2-1000001 a")
    (old / "wallpaper.jpg").write_bytes(JPEG)                           # 根部无番号
    (old / "FC2-9999999.jpg").write_bytes(JPEG)                         # 库里没有这个作品
    (old / "FC2-1000001 and FC2-1000002.jpg").write_bytes(JPEG)         # 两个番号
    (old / "mix").mkdir()
    (old / "mix" / "FC2-PPV-1000001 x.jpg").write_bytes(JPEG)           # 文件名里有番号：正常
    (old / "shared FC2-1000001").mkdir()
    (old / "shared FC2-1000001" / "pic.jpg").write_bytes(JPEG)
    (old / "shared FC2-1000001" / "FC2-PPV-1000002.mp4").write_bytes(b"v")      # 老目录里还留着别的作品的影片
    (old / "notes.txt").write_text("x")
    entries = by_name(ip.scan(str(old), str(lib)))
    assert entries["wallpaper.jpg"].status == "无法判断"
    assert entries["FC2-9999999.jpg"].status == "库里没有"
    assert entries["FC2-1000001 and FC2-1000002.jpg"].status == "无法判断"
    assert entries["mix/FC2-PPV-1000001 x.jpg"].movable
    assert entries["shared FC2-1000001/pic.jpg"].status == "无法判断"
    assert "notes.txt" not in entries


def test_ambiguous_work_directories_and_existing_names(tmp_path):
    old, lib = make(tmp_path)
    work(lib, "FC2-1000001 a")
    twin = lib / "FC2-1000001 b"
    twin.mkdir()
    (old / "FC2-1000001.jpg").write_bytes(JPEG)
    assert ip.scan(str(old), str(lib))[0].status == "作品目录不唯一"
    twin.rmdir()
    (lib / "FC2-1000001 a" / "FC2-1000001 a-poster.jpg").write_bytes(b"already")       # 目标名被占用 → 换成 image1，不覆盖
    (old / "cover.jpg").write_bytes(JPEG)
    (old / "FC2-1000001 cover.jpg").write_bytes(JPEG)
    entry = next(e for e in ip.scan(str(old), str(lib)) if e.relative == "FC2-1000001 cover.jpg")
    assert os.path.basename(entry.target) == "FC2-1000001 a-image1.jpg"


def test_numbering_follows_existing_image_files(tmp_path):
    old, lib = make(tmp_path)
    folder = work(lib, "FC2-1000001 a")
    (folder / "FC2-1000001 a-image1.jpg").write_bytes(b"x")
    (old / "FC2-1000001 one.jpg").write_bytes(JPEG)
    assert os.path.basename(ip.scan(str(old), str(lib))[0].target) == "FC2-1000001 a-image2.jpg"


def test_library_inside_source_is_not_scanned_and_bad_directories_are_refused(tmp_path):
    old = tmp_path / "old"
    old.mkdir()
    lib = old / "lib"
    lib.mkdir()
    folder = work(lib, "FC2-1000001 a")
    (folder / "FC2-1000001 a-poster.jpg").write_bytes(b"in library")
    (old / "FC2-1000001.jpg").write_bytes(JPEG)
    entries = ip.scan(str(old), str(lib))
    assert [e.relative for e in entries] == ["FC2-1000001.jpg"]
    with pytest.raises(ValueError):
        ip.scan(str(old), str(old))
    with pytest.raises(ValueError):
        ip.scan(str(lib), str(old))                              # 老目录在媒体库里
    with pytest.raises(ValueError):
        ip.scan(str(tmp_path / "missing"), str(lib))


def test_move_never_overwrites_and_logs(tmp_path):
    old, lib = make(tmp_path)
    folder = work(lib, "FC2-1000001 a")
    (old / "FC2-1000001 cover.jpg").write_bytes(JPEG + b"1")
    (old / "FC2-1000001 2.jpg").write_bytes(JPEG + b"2")
    entries = ip.scan(str(old), str(lib))
    (folder / "FC2-1000001 a-image1.jpg").write_bytes(b"appeared after the scan")     # 扫描后目标被占用
    first = next(e for e in entries if e.target.endswith("-image1.jpg"))
    outcome = ip.execute(entries, str(tmp_path / "logs"))
    assert outcome["moved"] == 1 and outcome["failed"] == 1
    assert (folder / "FC2-1000001 a-image1.jpg").read_bytes() == b"appeared after the scan"
    assert Path(first.image).exists()                                  # 失败的源保留
    assert (folder / "FC2-1000001 a-poster.jpg").read_bytes() == JPEG + b"1"
    log = Path(outcome["log"]).read_text(encoding="utf-8-sig")
    assert "moved" in log and "failed" in log and "FC2-1000001 a-poster.jpg" in log


def test_empty_old_folders_removed_only_when_asked_and_only_if_empty(tmp_path):
    old, lib = make(tmp_path)
    work(lib, "FC2-1000001 a")
    folder = old / "FC2-PPV-1000001 x"
    folder.mkdir()
    (folder / "cover.jpg").write_bytes(JPEG)
    (folder / "readme.txt").write_text("keep")
    entries = ip.scan(str(old), str(lib))
    ip.execute(entries, str(tmp_path / "logs"), remove_empty_dirs=True, source_root=str(old))
    assert folder.exists()                                              # 还有别的文件：不删
    (folder / "readme.txt").unlink()
    (folder / "cover2.jpg").write_bytes(JPEG)
    entries = ip.scan(str(old), str(lib))
    ip.execute(entries, str(tmp_path / "logs"), remove_empty_dirs=False, source_root=str(old))
    assert folder.exists()                                              # 不勾选就不删
    (folder / "x.jpg").write_bytes(JPEG)
    # 再来一轮，勾选删除
    entries = ip.scan(str(old), str(lib))
    ip.execute(entries, str(tmp_path / "logs"), remove_empty_dirs=True, source_root=str(old))
    assert not folder.exists() and old.exists()


def test_too_many_images_for_one_work_are_not_moved(tmp_path):
    old, lib = make(tmp_path)
    work(lib, "FC2-1000001 a")
    for i in range(ip.MAX_IMAGES_PER_WORK + 1):
        (old / f"FC2-1000001 {i:03}.jpg").write_bytes(JPEG)
    assert {e.status for e in ip.scan(str(old), str(lib))} == {"图片太多"}


def test_gui_builds_and_scans(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("no display")
    old, lib = make(tmp_path)
    work(lib, "FC2-1000001 a")
    (old / "FC2-1000001 cover.jpg").write_bytes(JPEG)
    monkeypatch.setattr(ip, "SETTINGS", tmp_path / "settings.json")
    from tkinter import ttk
    roots = []
    real_mainloop = tk.Tk.mainloop

    def fake_mainloop(self, n=0):
        roots.append(self)
        buttons = {w["text"]: w for w in _walk(self) if isinstance(w, ttk.Button)}
        entries = [w for w in _walk(self) if isinstance(w, ttk.Entry)]
        entries[0].delete(0, "end"); entries[0].insert(0, str(old))
        entries[1].delete(0, "end"); entries[1].insert(0, str(lib))
        buttons["① 扫描 / 配对"].invoke()
        table = next(w for w in _walk(self) if isinstance(w, ttk.Treeview))
        assert len(table.get_children()) == 1
        values = table.item(table.get_children()[0], "values")
        assert values[0] == "☑" and values[1] == ip.OK and values[6].endswith("-poster.jpg")
        scrolls = [w for w in _walk(self) if isinstance(w, ttk.Scrollbar)]
        assert sorted(str(w.cget("orient")) for w in scrolls) == ["horizontal", "vertical"] and all(w.winfo_manager() == "grid" for w in scrolls)
        self.destroy()

    monkeypatch.setattr(tk.Tk, "mainloop", fake_mainloop)
    ip.run_gui()
    assert roots


def _walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from _walk(child)


def test_cross_drive_rename_failure_keeps_a_copied_image_and_other_errors_fail_cleanly(tmp_path, monkeypatch):
    """评审 R8-09：只有“不在同一个盘”才走复制；源删除失败不报失败（否则重新扫描会再复制一份）。"""
    import errno
    work = tmp_path / "work"; work.mkdir()
    src = tmp_path / "a.jpg"; src.write_bytes(b"img")
    real_rename = os.rename

    def busy(*_a):
        raise PermissionError(errno.EACCES, "busy")
    monkeypatch.setattr(os, "rename", busy)
    ok, note = ip.move_one(str(src), str(work / "x-poster.jpg"))
    assert not ok and "源保留" in note and src.exists() and not (work / "x-poster.jpg").exists()

    calls = {"n": 0}

    def cross_then_ok(a, b):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError(errno.EXDEV, "cross-device")
        return real_rename(a, b)
    monkeypatch.setattr(os, "rename", cross_then_ok)
    monkeypatch.setattr(os, "unlink", lambda p: (_ for _ in ()).throw(PermissionError("locked")) if str(p) == str(src) else Path(p).unlink())
    ok, note = ip.move_one(str(src), str(work / "x-poster.jpg"))
    assert ok and "手动删除" in note and (work / "x-poster.jpg").read_bytes() == b"img"


def test_links_are_not_entered_and_a_bad_digest_does_not_abort_the_run(tmp_path, monkeypatch):
    lib = tmp_path / "lib"; (lib / "FC2-1234567 t").mkdir(parents=True)
    old = tmp_path / "old"; old.mkdir()
    (old / "FC2-1234567-cover.jpg").write_bytes(b"x")
    (old / "FC2-1234567-b.jpg").write_bytes(b"y")
    monkeypatch.setattr(ip, "_is_link", lambda p: os.path.basename(p) == "linked")
    (old / "linked").mkdir(); (old / "linked" / "FC2-1234567-z.jpg").write_bytes(b"z")
    entries = ip.scan(str(old), str(lib), True)
    assert not any("linked" in e.relative for e in entries)
    monkeypatch.setattr(ip, "_sha256", lambda p: (_ for _ in ()).throw(OSError("denied")))
    result = ip.execute([e for e in entries if e.movable], str(tmp_path / "logs"))
    assert result["moved"] == 2 and result["failed"] == 0