"""rc5（Owner 裁决 A，2026-12-01）：完整的多分段作品整理为 <番号>\\<番号>-cd1..cdN；不完整的同号文件照旧阻塞并说明原因。

样本文件名取自 Owner 2026-12-01 18:46 的真实批次（内容为合成字节）。"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from fc2_organizer_app import workflow
from fc2_organizer_app.journal import EntryState, finish_companions, verify_run
from fc2_organizer_app.multipart import analyse, segment_info
from fc2_organizer_app.report import preview_rows, result_rows
from fc2_organizer_app.rescrape import scan_library
from fc2_organizer_app.workflow import executable_count, next_window

from app_v1._support import Lab, success_film


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class _Item:
    def __init__(self, path):
        self.source_path = path


# ---------------------------------------------------------------- 识别

def _items(tmp_path, names):
    items = []
    for i, name in enumerate(names):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"part {i} {name}".encode())          # rc8：同号文件要比较内容（重复下载），所以文件要真实存在
        items.append(_Item(str(path)))
    return items


@pytest.mark.parametrize("names", [
    ["489155.com@FC2PPV-4916111-1.mp4", "489155.com@FC2PPV-4916111-2.mp4"],
    ["FC2-4917715-cd1.mp4", "FC2-4917715-cd2.mp4"],
    ["a@FC2PPV-4918854-3.mp4", "a@FC2PPV-4918854-1.mp4", "a@FC2PPV-4918854-2.mp4"],
])
def test_complete_sets_are_recognised_as_cd_sets(tmp_path, names):
    analysis = analyse(_items(tmp_path, names))
    (part_set,) = analysis.sets.values()
    assert not part_set.plain
    assert [segment_info(os.path.basename(p))[1] for p in part_set.members] == list(range(1, len(names) + 1))
    assert len(analysis.items) == 1 and not analysis.notes


@pytest.mark.parametrize("names", [
    ["x@FC2PPV-4699133-1.mp4", "x@FC2PPV-4699133-3.mp4"],                       # 缺第 2 段
    ["FC2-4825061.mp4", "【U5A5.COM】-國產資源必看點-FC2PPV-_4825061.mp4"],         # 都没有分段后缀
    ["FC2-1700001-1.mp4", "FC2-1700001-cd2.mp4"],                              # 写法不一致
    ["FC2-1700001-1.mp4", "FC2-1700001-2.mkv"],                                # 扩展名不同
    ["FC2-1700001-2.mp4", "FC2-1700001-3.mp4"],                                # 缺第 1 段
])
def test_irregular_groups_are_numbered_plainly_since_rc8(tmp_path, names):
    """rc5 把这些整组阻塞；rc8（Owner 的真实文件）起不能确定顺序但内容不同的文件按 ``-1 … -N`` 编号整理（不再阻塞）。"""
    analysis = analyse(_items(tmp_path, names))
    (part_set,) = analysis.sets.values()
    assert part_set.plain and part_set.count == len(names) and not analysis.notes


def test_parts_in_different_directories_are_a_cd_set_since_rc8(tmp_path):
    items = _items(tmp_path, ["a/FC2-1700001-1.mp4", "b/FC2-1700001-2.mp4"])
    analysis = analyse(items)
    (part_set,) = analysis.sets.values()
    assert not part_set.plain and part_set.count == 2 and not analysis.notes

def test_a_window_never_splits_a_set(tmp_path):
    items = _items(tmp_path, ["FC2-1700001-1.mp4", "FC2-1700002.mp4", "FC2-1700001-2.mp4"])
    window, remaining = next_window(items, set(), 1)
    assert [os.path.basename(i.source_path) for i in window] == ["FC2-1700001-1.mp4", "FC2-1700001-2.mp4"]
    assert remaining == 1

# ---------------------------------------------------------------- 真实 P4 链路（Owner 的批次命名）

OWNER_BATCH = [
    ("a", "FC2 4825061 ハーフ美人妻/FC2-4825061.mp4", "FC2-4825061"),
    ("b", "FC2 4825061 ハーフ美人妻/【U5A5.COM】-國產資源必看點-FC2PPV-_4825061.mp4", "FC2-4825061"),
    ("c", "FC2-PPV-4916111 海で/489155.com@FC2PPV-4916111-1.mp4", "FC2-4916111"),
    ("d", "FC2-PPV-4916111 海で/489155.com@FC2PPV-4916111-2.mp4", "FC2-4916111"),
    ("e", "FC2-PPV-4917715 露出デート/FC2-4917715-cd1.mp4", "FC2-4917715"),
    ("f", "FC2-PPV-4917715 露出デート/FC2-4917715-cd2.mp4", "FC2-4917715"),
    ("g", "FC2-PPV-4918854 廃版/489155.com@FC2PPV-4918854-1.mp4", "FC2-4918854"),
    ("h", "FC2-PPV-4918854 廃版/489155.com@FC2PPV-4918854-2.mp4", "FC2-4918854"),
    ("i", "FC2-PPV-4918854 廃版/489155.com@FC2PPV-4918854-3.mp4", "FC2-4918854"),
]


def _owner_lab(tmp_path) -> Lab:
    lab = Lab(tmp_path, [success_film(k, rel, n) for k, rel, n in OWNER_BATCH])
    lab.write("FC2-PPV-4918854 廃版/489155.com@FC2PPV-4918854-2.srt")        # 第 2 段的字幕跟随第 2 段
    lab.write("FC2-PPV-4918854 廃版/489155.com@FC2PPV-4918854-1.zh.srt")     # 第 1 段的字幕跟随第 1 段
    return lab


def _organize(lab: Lab):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            return round_, await session.execute(round_)
    return lab.run(scenario())


def test_owner_batch_complete_sets_are_organised_as_cd_parts(tmp_path):
    lab = _owner_lab(tmp_path)
    before = {rel: _sha(lab.src / rel) for _k, rel, _n in OWNER_BATCH}
    round_, run = _organize(lab)
    assert executable_count(round_) == 4          # 三部分段作品 + rc6：FC2-4825061 的两个内容不同的文件编号整理
    preview = {Path(r.source_path).name: r for r in preview_rows(round_)}
    assert preview["489155.com@FC2PPV-4918854-1.mp4"].target_media_path.endswith("FC2-4918854-cd1.mp4")
    assert "共 3 段" in preview["489155.com@FC2PPV-4918854-1.mp4"].gaps
    rows = {r.number: r for r in result_rows(run)}
    # rc6（Owner 2026-12-02）：FC2-4825061 的两个文件内容不同 → 按文件名顺序整理为 -1 / -2（FC2-… 排在【U5A5.COM】… 之前）
    pair = rows["FC2-4825061"]
    assert pair.status_code == "SUCCESS" and "2 / 2 段已入库" in pair.gaps
    pair_dir = lab.library / "FC2-4825061"
    assert _sha(pair_dir / "FC2-4825061-1.mp4") == before[OWNER_BATCH[0][1]]
    assert _sha(pair_dir / "FC2-4825061-2.mp4") == before[OWNER_BATCH[1][1]]
    assert not (pair_dir / "FC2-4825061.mp4").exists() and (pair_dir / "FC2-4825061.nfo").is_file()
    for _k, rel, _n in OWNER_BATCH[:2]:
        assert not (lab.src / rel).exists()
    for number, count in (("FC2-4916111", 2), ("FC2-4917715", 2), ("FC2-4918854", 3)):
        row = rows[number]
        assert row.status_code == "SUCCESS", (number, row.gaps)
        assert f"{count} / {count} 段已入库" in row.gaps
        folder = lab.library / number
        assert not (folder / f"{number}.mp4").exists()
        for k in range(1, count + 1):
            assert (folder / f"{number}-cd{k}.mp4").is_file()
        assert (folder / f"{number}.nfo").is_file()
    # 字节原样、源文件已移出
    for _k, rel, number in OWNER_BATCH[2:]:
        k = segment_info(os.path.basename(rel))[1]
        assert _sha(lab.library / number / f"{number}-cd{k}.mp4") == before[rel]
        assert not (lab.src / rel).exists()
    assert (lab.library / "FC2-4918854" / "FC2-4918854-cd2.srt").is_file()
    assert (lab.library / "FC2-4918854" / "FC2-4918854-cd1.zh.srt").is_file()


def test_identical_unsuffixed_copies_keep_one_and_archive_the_duplicate(tmp_path):
    """rc6：逐字节相同的同号文件是重复下载，不能整理成两段（rc6 整组阻塞）。rc11（审核报告 B2）：留一份整理入库，
    另一份移进 ``<源目录>/_FFCC/重复/<番号>``（只移动，写入记录），原因写明。"""
    lab = Lab(tmp_path, [success_film("a", "dl/FC2-PPV-4825061.mp4", "FC2-4825061"),
                         success_film("b", "dl/【站点】FC2PPV-4825061.mp4", "FC2-4825061")])
    (lab.src / "dl" / "【站点】FC2PPV-4825061.mp4").write_bytes((lab.src / "dl" / "FC2-PPV-4825061.mp4").read_bytes())
    round_, run = _organize(lab)
    assert executable_count(round_) == 1
    rows = result_rows(run)
    assert [r.status_code for r in rows] == ["SUCCESS", "DUPLICATE"]          # rc12（F9）：副本自己一行
    archived = [r for r in lab.tree(lab.src) if r.endswith(".mp4")]
    assert len(archived) == 1 and archived[0].startswith("_FFCC/重复/FC2-4825061/")
    assert any(r.endswith("原因.txt") for r in lab.tree(lab.src)) and any("/记录-" in "/" + r for r in lab.tree(lab.src))
    assert sum(1 for r in lab.tree(lab.library) if r.endswith(".mp4")) == 1


def test_unsuffixed_files_with_different_content_are_numbered_in_file_name_order(tmp_path):
    lab = Lab(tmp_path, [success_film("a", "dl/b-FC2-PPV-1701101.mp4", "FC2-1701101"),
                         success_film("b", "dl/a-FC2-PPV-1701101.mp4", "FC2-1701101"),
                         success_film("c", "dl/c-FC2-PPV-1701101.mkv", "FC2-1701101")])
    names = {"dl/a-FC2-PPV-1701101.mp4": "-1.mp4", "dl/b-FC2-PPV-1701101.mp4": "-2.mp4", "dl/c-FC2-PPV-1701101.mkv": "-3.mkv"}
    before = {rel: _sha(lab.src / rel) for rel in names}
    _round, run = _organize(lab)
    assert [r.status_code for r in result_rows(run)] == ["SUCCESS"]
    for rel, suffix in names.items():
        target = lab.library / "FC2-1701101" / f"FC2-1701101{suffix}"
        assert target.is_file() and _sha(target) == before[rel] and not (lab.src / rel).exists()


# rc8：无后缀 + 带分段后缀的混合（原来整组阻塞）见 tests/app_rc8/test_rc8_mixed_parts.py


def test_rename_failure_keeps_parts_in_place_and_retry_completes(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("p", "FC2-1700101-1.mp4", "FC2-1700101"),
                         success_film("q", "FC2-1700101-2.mp4", "FC2-1700101")])
    real = workflow.rename_part_one
    monkeypatch.setattr(workflow, "rename_part_one", lambda published, target: "模拟：改名失败")
    round_, run = _organize(lab)
    row = result_rows(run)[0]
    assert row.status_code == "PARTIAL" and "未入库" in row.gaps
    assert (lab.src / "FC2-1700101-2.mp4").exists()                         # 第 2 段保留在原处
    assert (lab.library / "FC2-1700101" / "FC2-1700101.mp4").exists()       # 第 1 段如实停留在 P4 发布的位置
    monkeypatch.setattr(workflow, "rename_part_one", real)

    async def retry():
        async with lab.session() as session:
            return session.retry_companions(run)
    outcomes = lab.run(retry())
    assert all(o.status.value == "moved" for o in outcomes)
    assert (lab.library / "FC2-1700101" / "FC2-1700101-cd1.mp4").is_file()
    assert (lab.library / "FC2-1700101" / "FC2-1700101-cd2.mp4").is_file()
    assert not (lab.library / "FC2-1700101" / "FC2-1700101.mp4").exists()


def test_an_interrupted_multipart_organize_is_verified_and_finished(tmp_path, monkeypatch):
    lab = Lab(tmp_path, [success_film("p", "FC2-1700201-1.mp4", "FC2-1700201"),
                         success_film("q", "FC2-1700201-2.mp4", "FC2-1700201")])
    monkeypatch.setattr(workflow, "rename_part_one", lambda published, target: "模拟：程序在改名前被中断")

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            run = await session.execute(round_)
            session.abandon()                      # 会话结束：记录可由“核验中断的整理”处理
            return run
    run = lab.run(scenario())
    monkeypatch.undo()
    (entry,) = verify_run(Path(run.journal_path))
    assert entry.state is EntryState.COMPLETED_WITH_GAPS
    assert any("尚未改名" in m for m in entry.missing_artifacts)
    assert entry.pending_companions == (str(lab.src / "FC2-1700201-2.mp4"),)
    results = finish_companions(Path(run.journal_path))
    assert ("moved" in {r for _s, r in results})
    (entry,) = verify_run(Path(run.journal_path))
    assert entry.state is EntryState.COMPLETED
    assert sorted(os.listdir(lab.library / "FC2-1700201"))[:2] == ["FC2-1700201-cd1.mp4", "FC2-1700201-cd2.mp4"]


def test_rescrape_treats_a_cd_folder_as_one_organised_work(tmp_path):
    lab = Lab(tmp_path, [success_film("p", "FC2-1700301-1.mp4", "FC2-1700301"),
                         success_film("q", "FC2-1700301-2.mp4", "FC2-1700301")])
    _organize(lab)
    scan = scan_library(str(lab.library))
    entries = [e for e in scan.entries if e.number == "FC2-1700301"]
    assert len(entries) == 1 and entries[0].state == "organized"
    assert entries[0].media_path.endswith("FC2-1700301-cd1.mp4")
    assert not entries[0].missing                                          # NFO 与图片都在：完整
