"""rc8（Owner 2026-12-02 第三批真实文件）：``FC2-PPV-3372316\\fc3372316.mp4`` —— 文件名是 “fc” 直接跟 7 位数字（没有 “2”、没有连字符），
原来“文件名中未识别到 FC2 番号”。识别语法（Phase 1，Amane 插件固定）不变，只在识别前把这种简写折叠成 ``FC2-<数字>``。"""

from __future__ import annotations

import random

import pytest
from fc2_metadata_core.normalize import normalize_fc2_number

from fc2_organizer.orchestration.recognition import fc2_recognition_text
from fc2_organizer_app.multipart import number_of, segment_info
from fc2_organizer_app.workflow import distinct_numbers


def _number(name: str) -> str | None:
    return normalize_fc2_number(fc2_recognition_text(name)).canonical


@pytest.mark.parametrize("name,expected", [
    ("fc3372316.mp4", "FC2-3372316"),                         # Owner 的真实文件名
    ("fc3372316_sp.mp4", "FC2-3372316"),
    ("fc3376374_1.mp4", "FC2-3376374"),
    ("fc3376374_2 (2).mp4", "FC2-3376374"),
    ("fc3376374_sp1.mp4", "FC2-3376374"),
    ("FC3373316.MP4", "FC2-3373316"),
    ("[站点] fc3373316 标题.mp4", "FC2-3373316"),
    ("fc123456.mp4", "FC2-123456"),                           # 6 位
    ("fc12345678.mp4", "FC2-12345678"),                       # 8 位
    ("FC2-PPV-3372316.mp4", "FC2-3372316"),                   # 原来就识别
    ("fc2-3372316.mp4", "FC2-3372316"),
    ("(FC2)(407820)ピチピチ19歳さえ.mp4", "FC2-407820"),       # Owner 的真实文件名：FC2 与数字各在一对括号里
    ("[FC2][1234567] title.mp4", "FC2-1234567"),
    ("【FC2PPV】【1234567】标题.mp4", "FC2-1234567"),
    ("(FC2PPV)(12345) x.mp4", "FC2-12345"),
])
def test_fc_without_the_two_is_recognised(name, expected):
    assert _number(name) == expected and number_of(name) == expected


@pytest.mark.parametrize("name", [
    "fc12345.mp4",                    # 数字不足 6 位
    "fc123456789.mp4",                # 超过 8 位
    "xfc3372316.mp4",                 # 粘在别的字母上
    "1fc3372316.mp4",
    "fc3372316a.mp4",                 # 数字后紧跟字母（这条简写不接受字母分段标记）
    "fc 3372316.mp4",                 # 中间有空格：不是简写
    "fc-3372316.mp4",
    "fc.mp4", "fc22.mp4", "fcdata3372316.mp4",
    "(FC2)(1234).mp4",                # 括号写法也要 5–8 位数字
    "(FC2)(123456789).mp4",
    "(FC2)(407820a).mp4",             # 数字必须是完整的一段
    "x(FC2)(407820).mp4" if False else "FC2)407820.mp4",     # 只有“收尾括号紧跟开头括号”才算
    "(FC2) (407820).mp4",
])
def test_fc_shorthand_outside_the_guard_stays_unrecognised(name):
    assert _number(name) is None


def test_segment_and_number_logic_agree_for_the_shorthand():
    assert number_of("fc3376374_2 (2).mp4") == "FC2-3376374"
    assert segment_info("fc3376374_1.mp4") == ("", 1)
    assert segment_info("fc3376374_2 (2).mp4") == ("", 2)
    assert segment_info("fc3376374_sp1.mp4") is None and segment_info("fc3372316_sp.mp4") is None
    assert distinct_numbers("fc3372316 and FC2-PPV-1234567.mp4") == ["FC2-3372316", "FC2-1234567"]


def test_fold_stays_idempotent_and_never_loses_a_number_the_grammar_already_found():
    from fc2_metadata_core.normalize.fc2_number import _FC2_TOKEN_RE
    rng = random.Random(20261203)
    pieces = ["FC2", "fc", "fc2", "PPV", "ppv", " ", "-", "_", "3372316", "123456", "12345", "123456789", "a", "Z", "9", "2",
              ".mp4", "-1", "_sp", " (2)", "标题", "FC2-PPV-", "FC2PPV "]
    for _ in range(6000):
        name = "".join(rng.choice(pieces) for _ in range(rng.randint(1, 9)))
        folded = fc2_recognition_text(name)
        assert fc2_recognition_text(folded) == folded, name
        before = {m.group(1) for m in _FC2_TOKEN_RE.finditer(name)}
        after = {m.group(1) for m in _FC2_TOKEN_RE.finditer(folded)}
        assert before <= after, (name, folded, before, after)
