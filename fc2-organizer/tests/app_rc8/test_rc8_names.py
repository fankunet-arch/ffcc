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


@pytest.mark.parametrize("path,expected", [
    ("F:/yyy/FC2-PPV-4535253 标题/4535253.mp4", "FC2-4535253"),         # Owner 的真实文件：文件名只有数字
    ("F:/yyy/d/4118714.mp4", "FC2-4118714"),                              # 纯数字一般就是番号的数字部分（Owner）：不要求文件夹确认
    ("F:\\yyy\\x\\4551249.MP4", "FC2-4551249"),
    ("4580670.mp4", "FC2-4580670"),
    ("F:/yyy/FC2-PPV-12345 标题/12345.mp4", "FC2-12345"),                # 5 位数字：只有文件夹里有同一个番号才接受
])
def test_a_file_named_only_with_digits_is_the_number(path, expected):
    from fc2_organizer.orchestration.recognition import fc2_path_recognition_text
    assert normalize_fc2_number(fc2_path_recognition_text(path)).canonical == expected
    assert number_of(path) == expected


@pytest.mark.parametrize("path", [
    "F:/yyy/d/12345.mp4",                         # 5 位且文件夹没有确认
    "F:/yyy/d/123456789.mp4",                     # 9 位
    "F:/yyy/d/20231105.mp4",                      # 8 位：几乎都是日期（评审 R8-03）
    "F:/yyy/d/0000001.mp4", "F:/yyy/d/00123456.mp4",   # 以 0 开头不是 FC2 番号
    "F:/yyy/d/4535253_sp.mp4",                    # 带别的文字
    "F:/yyy/d/2024-01-01.mp4",
    "F:/yyy/d/4535253a.mp4",
])
def test_digit_names_outside_the_guard_stay_unrecognised(path):
    from fc2_organizer.orchestration.recognition import fc2_path_recognition_text
    assert normalize_fc2_number(fc2_path_recognition_text(path)).canonical is None


@pytest.mark.parametrize("path,expected", [
    # ③ 文件名里没有番号：用所在文件夹名里的番号（先近后远，最多两级）
    ("F:/yyy/FC2-PPV-3372316 标题/video.mp4", "FC2-3372316"),
    ("F:/yyy/FC2-PPV-3372316/新建文件夹/第二集.mp4", "FC2-3372316"),
    ("F:/yyy/FC2-PPV-1111111/FC2-PPV-2222222 x/clip.mp4", "FC2-2222222"),       # 近的优先
    ("F:/yyy/FC2-PPV-99999 x/12345.mp4", "FC2-99999"),                           # 5 位数字文件名没有被文件夹确认 → 退回文件夹里的番号
    # ① 文件名里有番号时不看文件夹；② 纯数字文件名优先于文件夹
    ("F:/yyy/FC2-PPV-1111111/FC2-PPV-2222222.mp4", "FC2-2222222"),
    ("F:/yyy/FC2-PPV-1111111/2222222.mp4", "FC2-2222222"),
])
def test_number_sources_priority_file_name_then_digits_then_folder(path, expected):
    from fc2_organizer.orchestration.recognition import fc2_path_recognition_text
    assert normalize_fc2_number(fc2_path_recognition_text(path)).canonical == expected


@pytest.mark.parametrize("path", [
    "F:/yyy/FC2-PPV-1111111 FC2-PPV-2222222/video.mp4",      # 同一级文件夹里有两个不同的番号：不猜
    "F:/yyy/FC2-PPV-1111111/a/b/video.mp4",                  # 离得太远（超过两级）
    "F:/yyy/fc2-ppv/FSDSS-169_CH.mp4",                       # 文件夹里没有数字
    "F:/yyy/FSOG-097 XSJ158 XBTBG09[U3C3]/XSJ158_U3C3 .TS",
])
def test_folder_numbers_are_not_guessed(path):
    from fc2_organizer.orchestration.recognition import fc2_path_recognition_text
    assert normalize_fc2_number(fc2_path_recognition_text(path)).canonical is None


@pytest.mark.parametrize("path", [
    "F:/yyy/FC2-PPV-1111111/ABP-123.mp4",                    # 别的作品编号放在 FC2 文件夹里：不是这部作品（评审 R8-01）
    "F:/yyy/FC2-PPV-1111111/FSDSS-169_CH.mp4",
    "F:/yyy/FC2-PPV-1111111/FC2-PPV-123456789.mp4",          # 文件名自己写了 FC2 但数字不合法：不借文件夹的番号
    "F:/yyy/FC2-PPV-1111111/FC2-PPV-4565638abc.mp4",
    "F:/yyy/FC2-PPV-3000000~3000100/video.mp4",               # 文件夹名里是区间：不猜（评审 R8-04）
    "F:/yyy/FC2 PPV 1111111 2222222/video.mp4",
])
def test_folder_fallback_does_not_claim_other_works(path):
    from fc2_organizer.orchestration.recognition import fc2_path_recognition_text
    assert normalize_fc2_number(fc2_path_recognition_text(path)).canonical is None


@pytest.mark.parametrize("path,expected", [
    ("F:/yyy/FC2-PPV-1111111/part-01.mp4", "FC2-1111111"),    # part / cd / disc 之类不是作品编号
    ("F:/yyy/FC2-PPV-1111111/cd-02.mp4", "FC2-1111111"),
    ("F:/yyy/FC2-PPV-1111111/第二集.mp4", "FC2-1111111"),
])
def test_folder_fallback_still_serves_part_like_names(path, expected):
    from fc2_organizer.orchestration.recognition import fc2_path_recognition_text
    assert normalize_fc2_number(fc2_path_recognition_text(path)).canonical == expected