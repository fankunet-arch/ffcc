"""rc8（Owner 2026-12-02 第三批真实文件）：同一番号的文件有的带分段后缀、有的没有，原来整组阻塞（“其中 N 个文件没有分段后缀”）：

* ``FC2-PPV-2915993.mp4`` + ``FC2PPV-2915993-2.mp4``（无后缀 + ``-2``）→ 无后缀的是第 1 段，整理为 ``-cd1`` / ``-cd2``；
* ``fc3376374_1`` / ``_2 (2)`` / ``_sp1`` / ``_sp2``、``fc3372316`` + ``fc3372316_sp`` → 按 rc6 的“同号不同文件”规则编号 ``-1`` … ``-N``。
逐字节相同（重复下载）、括号序号、写法混用、分段序号重复、多个番号、超过上限仍然阻塞；缺号（只有 -1 / -3）与单独一个分段文件的规则不变。"""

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
    assert part_set.plain and [os.path.basename(p) for p in part_set.members] == ["FC2-1700001-1.mp4", "FC2-1700001-2.mp4", "FC2-1700001.mp4"]


@pytest.mark.parametrize("names,reason", [
    (["FC2-1700001.mp4", "FC2-1700001 (1).mp4"], "括号"),                         # 浏览器重复下载的编号
    (["FC2-1700001.mp4", "FC2-1700001-1.mp4", "FC2-1700001-cd2.mp4"], "写法不一致"),
    (["FC2-1700001.mp4", "FC2-1700001-2.mp4", "FC2-1700001_2.mp4"], "序号重复"),
    (["FC2-1700001-1.mp4", "FC2-1700001-3.mp4"], "缺第 2 段"),                     # 没有无后缀文件：规则不变
    (["FC2-1700001.mp4", "FC2-1700001-1.mp4 FC2-1700002.mp4"], "多个不同的 FC2 番号"),
])
def test_still_blocked(tmp_path, names, reason):
    analysis = _analyse(tmp_path, names)
    assert not analysis.sets and analysis.notes and all(reason in note for note in analysis.notes.values())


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
