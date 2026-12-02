"""Print the F1 calibration table (markdown) from tests/app_rc12/real_prints.json using the rc12 compare()."""
import itertools, sys
sys.path[:0] = ["src", "tests", "adapters/amane"]
from fc2_organizer_app import trickfp
from app_rc12._real import fingerprint, groups

EXPECT = {}
for n in ["4569231", "4595448", "4596895", "4591784", "4592756", "4588964", "4597473", "4601993"]:
    EXPECT[n] = "真版本（审计确认）"
for n in ["4588403", "4569514", "4592316", "4591062", "4586357", "4586837", "4588324", "4590692", "4590972", "4591021",
          "4592312", "4593313", "4593518", "4594742", "4595444", "4595480", "4597160", "4597479", "4598677"]:
    EXPECT[n] = "完整版 + 分段"
for n in ["4570572", "4569407", "4535193", "4568698", "4569422", "4592313", "4596418"]:
    EXPECT[n] = "真分段"
EXPECT["4534438"] = "旧版留下的假分段"
print("| 番号 | 审计结论 | 文件 A | 文件 B | 时长 A / B（秒） | 时长比 | 一致格 / 比较格 | 一致比例 | 十分位 | 短者覆盖 | 判定 |")
print("|---|---|---|---|---|---|---|---|---|---|---|")
for number, g in groups().items():
    files = g["files"]
    for a, b in itertools.combinations(range(len(files)), 2):
        fa, fb = files[a], files[b]
        pa, pb = fingerprint(fa), fingerprint(fb)
        if pa is None or pb is None:
            continue
        r = trickfp.compare(pa, pb, duration_a=fa["duration"], duration_b=fb["duration"])
        kind = (r.kind or "不下结论") + ("（提醒）" if r.suspect else "")
        da = "%d" % fa["duration"] if fa["duration"] else "?"
        db = "%d" % fb["duration"] if fb["duration"] else "?"
        print(f"| {number} | {EXPECT.get(number, g.get('kind', ''))} | {fa['name'][-32:]} | {fb['name'][-32:]} | {da} / {db} | "
              f"{r.duration_ratio:.2f} | {r.hits} / {r.compared} | {r.aligned:.0%} | {r.deciles} | {r.cover_short:.0%} | {kind} |")
