"""rc8（Owner 2026-12-02 第三批真实文件）：同一番号的文件有的带分段后缀、有的没有，原来整组阻塞（“其中 N 个文件没有分段后缀”）：

* ``FC2-PPV-2915993.mp4`` + ``FC2PPV-2915993-2.mp4``（无后缀 + ``-2``）→ 无后缀的是第 1 段，整理为 ``-cd1`` / ``-cd2``；
* ``fc3376374_1`` / ``_2 (2)`` / ``_sp1`` / ``_sp2``、``fc3372316`` + ``fc3372316_sp`` → 按 rc6 的“同号不同文件”规则编号 ``-1`` … ``-N``。
只有“大小相同且内容逐字节相同”才算重复（重复下载，仍然阻塞；文件名不参与判断），括号序号内容不同就编号整理；多个番号、超过上限仍然阻塞；缺号（只有 -1 / -3）与单独一个分段文件的规则不变。"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from fc2_organizer_app.multipart import analyse
from fc2_organizer_app.report import result_rows

from app_v1._support import Lab, success_film


class _Item:
    def __init__(self, path):
        self.source_path = path


def _analyse(tmp_path, names, contents=None):
    paths = []
    for i, name in enumerate(names):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((contents or {}).get(name, f"content {i} {name}".encode()))
        paths.append(str(path))
    return analyse([_Item(p) for p in paths])


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_one_unsuffixed_plus_consecutive_numbers_is_a_complete_set_with_the_unsuffixed_first(tmp_path):
    analysis = _analyse(tmp_path, ["FC2-PPV-2915993.mp4", "FC2PPV-2915993-2.mp4"])
    (part_set,) = analysis.sets.values()
    assert [os.path.basename(p) for p in part_set.members] == ["FC2-PPV-2915993.mp4", "FC2PPV-2915993-2.mp4"]
    assert not part_set.plain and part_set.style == "" and not analysis.notes
    analysis = _analyse(tmp_path / "u", ["FC2-PPV-3623053.mp4", "FC2-PPV-3623053_2.mp4", "FC2-PPV-3623053_3.mp4"])
    (part_set,) = analysis.sets.values()
    assert [os.path.basename(p) for p in part_set.members] == ["FC2-PPV-3623053.mp4", "FC2-PPV-3623053_2.mp4", "FC2-PPV-3623053_3.mp4"]
    assert not part_set.plain
    analysis = _analyse(tmp_path / "t", ["FC2-PPV-2916903 ☆首发☆ 完整版.mp4", "FC2-PPV-2916903_2.mp4"])    # 带标题的第 1 段
    (part_set,) = analysis.sets.values()
    assert os.path.basename(part_set.members[0]).startswith("FC2-PPV-2916903 ☆") and not part_set.plain


def test_owner_special_files_are_numbered_in_a_stable_order(tmp_path):
    analysis = _analyse(tmp_path, ["fc3376374_sp2.mp4", "fc3376374_2 (2).mp4", "fc3376374_1.mp4", "fc3376374_sp1.mp4"])
    (part_set,) = analysis.sets.values()
    assert part_set.plain
    assert [os.path.basename(p) for p in part_set.members] == ["fc3376374_1.mp4", "fc3376374_2 (2).mp4", "fc3376374_sp1.mp4", "fc3376374_sp2.mp4"]
    analysis = _analyse(tmp_path / "b", ["fc3372316_sp.mp4", "fc3372316.mp4"])
    (part_set,) = analysis.sets.values()
    assert part_set.plain and [os.path.basename(p) for p in part_set.members] == ["fc3372316.mp4", "fc3372316_sp.mp4"]


def test_complete_version_next_to_its_parts_is_numbered_not_blocked(tmp_path):
    analysis = _analyse(tmp_path, ["FC2-1700001.mp4", "FC2-1700001-1.mp4", "FC2-1700001-2.mp4"])
    (part_set,) = analysis.sets.values()
    assert part_set.plain and [os.path.basename(p) for p in part_set.members] == ["FC2-1700001.mp4", "FC2-1700001-1.mp4", "FC2-1700001-2.mp4"]


@pytest.mark.parametrize("names,reason", [
    (["FC2-1700001.mp4", "FC2-1700001-1.mp4 FC2-1700002.mp4"], "多个不同的 FC2 番号"),
])
def test_still_blocked(tmp_path, names, reason):
    analysis = _analyse(tmp_path, names)
    assert not analysis.sets and analysis.notes and all(reason in note for note in analysis.notes.values())


@pytest.mark.parametrize("names", [
    ["FC2-1700001.mp4", "FC2-1700001 (1).mp4"],                    # 浏览器给的括号序号：内容不同就是不同的文件
    ["FC2-1700001 (1).mp4", "FC2-1700001 (2).mp4", "FC2-1700001 (3).mp4"],
])
def test_bracket_serials_with_different_content_are_organised_plainly(tmp_path, names):
    analysis = _analyse(tmp_path, names)
    (part_set,) = analysis.sets.values()
    assert part_set.plain and part_set.count == len(names) and not analysis.notes


def test_duplicate_is_decided_by_content_only_never_by_name(tmp_path):
    """同大小、不同内容 → 不是重复；内容相同、名字完全不同 → 是重复（括号序号、不同文件夹、不同写法都一样）。"""
    same_size = {"FC2-1700001-1.mp4": b"A" * 100, "FC2-1700001-2.mp4": b"B" * 100}          # 大小相同、内容不同
    analysis = _analyse(tmp_path / "s", list(same_size), same_size)
    (part_set,) = analysis.sets.values()
    assert not part_set.plain and not analysis.notes
    for k, names in enumerate((["FC2-1700001.mp4", "FC2-1700001 (1).mp4"],                    # 括号序号 + 内容相同
                               ["a/FC2PPV-1700001.mp4", "b/【站点】FC2-PPV-1700001 副本.mp4"],     # 名字、文件夹完全不同 + 内容相同
                               ["FC2-1700001-1.mp4", "FC2-1700001-cd2.mp4"])):                  # 写法不同 + 内容相同
        analysis = _analyse(tmp_path / f"d{k}", names, {n: b"same bytes" for n in names})
        assert not analysis.sets and all("逐字节相同" in note for note in analysis.notes.values()), names


def test_byte_identical_files_are_still_blocked_in_a_mixed_group(tmp_path):
    names = ["FC2-1700001.mp4", "FC2-1700001-2.mp4"]
    analysis = _analyse(tmp_path, names, {n: b"same bytes" for n in names})
    assert not analysis.sets and all("逐字节相同" in note for note in analysis.notes.values())


def test_too_many_files_are_still_blocked(tmp_path):
    names = ["FC2-1700001.mp4"] + [f"FC2-1700001-{k}.mp4" for k in range(2, 23)]
    analysis = _analyse(tmp_path, names)
    assert not analysis.sets and all("超过" in note for note in analysis.notes.values())


def _organize(lab):
    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            run = await session.execute(round_)
            session.abandon()
            return run
    return lab.run(scenario())


def test_owner_batch_end_to_end(tmp_path):
    """第三批真实文件的形状：无后缀 + -2 → -cd1/-cd2；fc3372316 + _sp → -1/-2；fc3376374 的 4 个文件 → -1 … -4。"""
    films = [success_film("a", "FC2-PPV-2915993/FC2-PPV-2915993.mp4", "FC2-2915993"),
             success_film("b", "FC2-PPV-2915993/FC2PPV-2915993-2.mp4", "FC2-2915993"),
             success_film("c", "FC2-PPV-3372316/fc3372316.mp4", "FC2-3372316"),
             success_film("d", "FC2-PPV-3372316/fc3372316_sp.mp4", "FC2-3372316"),
             success_film("e", "FC2-PPV-3376374/fc3376374_1.mp4", "FC2-3376374"),
             success_film("f", "FC2-PPV-3376374/fc3376374_2 (2).mp4", "FC2-3376374"),
             success_film("g", "FC2-PPV-3376374/fc3376374_sp1.mp4", "FC2-3376374"),
             success_film("h", "FC2-PPV-3376374/fc3376374_sp2.mp4", "FC2-3376374")]
    lab = Lab(tmp_path, films)
    expected = {
        "FC2-2915993": ["FC2-PPV-2915993/FC2-PPV-2915993.mp4", "FC2-PPV-2915993/FC2PPV-2915993-2.mp4"],
        "FC2-3372316": ["FC2-PPV-3372316/fc3372316.mp4", "FC2-PPV-3372316/fc3372316_sp.mp4"],
        "FC2-3376374": ["FC2-PPV-3376374/fc3376374_1.mp4", "FC2-PPV-3376374/fc3376374_2 (2).mp4",
                        "FC2-PPV-3376374/fc3376374_sp1.mp4", "FC2-PPV-3376374/fc3376374_sp2.mp4"],
    }
    before = {rel: _sha(lab.src / rel) for rels in expected.values() for rel in rels}
    run = _organize(lab)
    rows = result_rows(run)
    assert [r.status_code for r in rows] == ["SUCCESS"] * 3, [(r.status_code, r.reason) for r in rows]
    for number, rels in expected.items():
        for k, rel in enumerate(rels, 1):
            suffix = f"-cd{k}" if number == "FC2-2915993" else f"-{k}"
            target = lab.library / number / f"{number}{suffix}.mp4"
            assert target.is_file() and _sha(target) == before[rel] and not (lab.src / rel).exists(), (number, rel)
        assert not (lab.library / number / f"{number}.mp4").exists()


def test_parts_in_different_folders_are_a_complete_cd_set(tmp_path):
    """Owner 的真实文件：每个分段各下载在自己的文件夹（``FC2-PPV-4569422-1 …\\…-1.mp4``、``FC2-PPV-4569422-2 …\\…-2.mp4``）。"""
    names = [f"FC2-PPV-4570572-{k} 标题\\kfa55.com@FC2PPV-4570572-{k}.mp4" for k in range(1, 8)]
    analysis = _analyse(tmp_path, [n.replace("\\", "/") for n in names])
    (part_set,) = analysis.sets.values()
    assert not part_set.plain and part_set.count == 7 and not analysis.notes


@pytest.mark.parametrize("names", [
    ["FC2PPV-4592316-0.mp4", "FC2PPV-4592316-1.mp4", "FC2PPV-4592316-2.mp4", "FC2PPV-4592316-3.mp4"],      # 从 0 开始
    ["FC2PPV-4604501-1.mp4", "FC2PPV-4604501-3.mp4", "FC2PPV-4604501-4.mp4"],                              # 缺第 2 段
    ["FC2-1700001-1.mp4", "FC2-1700001-cd2.mp4"],                                                         # 写法不一致
    ["FC2-1700001-1.mp4", "FC2-1700001-2.mkv"],                                                           # 扩展名不同
    ["a/FC2-1700001-1.mp4", "b/FC2-1700001-1.mp4"],                                                       # 序号重复（内容不同）
    ["FC2PPV-4592312-.mp4", "FC2-PPV-4592312.mp4", "FC2PPV-4592312-3.mp4", "FC2PPV-4592312-4.mp4"],        # 两个无后缀 + 3、4
])
def test_irregular_numbering_is_numbered_plainly(tmp_path, names):
    analysis = _analyse(tmp_path, names)
    (part_set,) = analysis.sets.values()
    assert part_set.plain and part_set.count == len(names) and not analysis.notes
    numbered = [p for p in part_set.members if "-" in os.path.basename(p)[-8:] and os.path.basename(p).rsplit("-", 1)[-1][:1].isdigit()]
    ranks = [int(os.path.basename(p).rsplit("-", 1)[-1].split(".")[0]) for p in numbered if os.path.basename(p).rsplit("-", 1)[-1].split(".")[0].isdigit()]
    assert ranks == sorted(ranks)                                          # 有数字后缀的按序号排列


def test_three_copies_of_the_same_two_parts_keep_one_set_and_the_copies_become_side_files(tmp_path):
    """Owner FC2-4591393: -1 / -2 exist in folders a and b with identical content. rc8 blocked the whole group; rc11 (audit B2) keeps
    one set of parts and the other set becomes duplicate side files (not given to P4; archived after success)."""
    names = ["a/FC2PPV-4591393-1.mp4", "a/FC2PPV-4591393-2.mp4", "b/FC2PPV-4591393-1.mp4", "b/FC2PPV-4591393-2.mp4"]
    contents = {"a/FC2PPV-4591393-1.mp4": b"one", "b/FC2PPV-4591393-1.mp4": b"one",
                "a/FC2PPV-4591393-2.mp4": b"two", "b/FC2PPV-4591393-2.mp4": b"two"}
    analysis = _analyse(tmp_path, names, contents)
    (part_set,) = analysis.sets.values()
    assert not analysis.notes and len(part_set.members) == 2 and not part_set.plain
    (copies,) = analysis.sides.values()
    assert len(copies) == 2 and all(c.category == "duplicate" and "逐字节相同" in c.reason for c in copies)
    assert {Path(c.path).name for c in copies} == {"FC2PPV-4591393-1.mp4", "FC2PPV-4591393-2.mp4"}
    assert len({Path(c.path).parent for c in copies}) == 1            # the two copies come from the same folder (one whole set)


def test_bare_digit_file_names_group_with_their_numbered_siblings(tmp_path):
    """文件名只有数字的文件（``4535253.mp4``）按番号识别，与同号的 ``-1`` / ``-2`` 一起编号。"""
    analysis = _analyse(tmp_path, ["FC2-PPV-4535253 标题/4535253.mp4", "FC2-PPV-4535253 标题/FC2PPV-4535253-2.mp4"])
    (part_set,) = analysis.sets.values()
    assert not part_set.plain and os.path.basename(part_set.members[0]) == "4535253.mp4"


def test_unordered_names_are_numbered_in_natural_order(tmp_path):
    """评审 R8-02：``part2`` 排在 ``part10`` 前，不按字典序。"""
    names = [f"FC2-1700001 part{k}.mp4" for k in (10, 2, 1, 3)]
    analysis = _analyse(tmp_path, names)
    (part_set,) = analysis.sets.values()
    assert [os.path.basename(p) for p in part_set.members] == [f"FC2-1700001 part{k}.mp4" for k in (1, 2, 3, 10)]