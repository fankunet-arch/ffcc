# -*- coding: utf-8 -*-
"""rc11 checks (work\\rc11): GUI rows + files on disk. Writes evidence\\65_rc11_batch_check.json (see build_rc11_batch.py for the groups)."""
import hashlib
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r"C:\Claude\Projects\UserProjects\ffcc-live-test-rc11-20261202")
EV = ROOT / "evidence"
RUN = sys.argv[1] if len(sys.argv) > 1 else "rc11"
src, lib = ROOT / "work" / RUN / "source", ROOT / "work" / RUN / "library"
arc = src / "_FFCC"
J = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
before = {b["path"]: b["sha256"] for b in J(EV / "64_rc11_batch_expected.json")["before"]}
g = EV / f"gui_{RUN}_main"
result_rows = J(g / "12_result.json")["rows"] if (g / "12_result.json").exists() else []
preview_rows = J(g / "11_preview.json")["rows"] if (g / "11_preview.json").exists() else []


def wd(number):
    hits = [p for p in lib.iterdir() if p.is_dir() and (p.name == number or p.name.startswith(number + " "))] if lib.exists() else []
    return hits[0] if len(hits) == 1 else None


def rows_for(rows, needle):
    return [r for r in rows if needle.lower() in str(r.get("source_path", "")).replace("/", "\\").lower()]


def same(path, rel):
    return path is not None and Path(path).is_file() and sha(path) == before[rel]


checks = {}

# G1  already-organised -cdN names stay -cdN
d = wd("FC2-4917715")
base = "a/FC2-PPV-4917715 長いタイトル/FC2-PPV-4917715 長いタイトル"
checks["G1_cd_names_kept"] = bool(d and same(d / f"{d.name}-cd1.mp4", base + "-cd1.mp4") and same(d / f"{d.name}-cd2.mp4", base + "-cd2.mp4")
                                  and not list(d.glob("*-1.mp4")) and not list(d.glob("*-2.mp4")))
# G2  same film, two versions
d = wd("FC2-4825061")
dup = arc / "重复" / "FC2-4825061"
checks["G2_best_version_in_library"] = bool(d and same(d / f"{d.name}.mp4", "b/FC2-PPV-4825061 hd.mp4") and (d / f"{d.name}.trickplay").is_dir()
                                            and len(list(lib.rglob("*.mp4"))) >= 1)
checks["G2_other_version_archived_with_its_trickplay"] = bool(
    same(dup / "FC2-PPV-4825061 sd.mp4", "c/FC2-PPV-4825061 sd.mp4") and (dup / "FC2-PPV-4825061 sd.trickplay" / "320 - 10x10" / "0.jpg").is_file()
    and (dup / "原因.txt").is_file())
checks["G2_source_dirs_cleaned"] = not (src / "b").exists() and not (src / "c").exists()
# G3  two different films stay two parts
d = wd("FC2-4918854")
checks["G3_real_parts_numbered"] = bool(d and same(d / f"{d.name}-1.mp4", "d/FC2-PPV-4918854 first.mp4") and same(d / f"{d.name}-2.mp4", "e/FC2-PPV-4918854 second.mp4"))
# the real title is very long: the trickplay folders either follow, or are refused with the rc10 "path too long" reason and stay intact in the source
g3_rows = rows_for(result_rows, "FC2-PPV-4918854 first.mp4")
followed = bool(d and (d / f"{d.name}-1.trickplay").is_dir() and (d / f"{d.name}-2.trickplay").is_dir())
refused = bool(g3_rows and "目标路径太长" in g3_rows[0].get("gaps", "")
               and all(same(src / f, f) for f in before if ".trickplay/" in f and "4918854" in f))
checks["G3_trickplay_follows_or_is_refused_with_reason"] = followed or refused
# G4  ad next to a film
d = wd("FC2-4591393")
checks["G4_film_in_library"] = bool(d and same(d / f"{d.name}.mp4", "f/FC2-PPV-4591393/FC2-PPV-4591393.mp4"))
checks["G4_ad_held_in_archive"] = same(arc / "待确认" / "FC2-4591393" / "promo.mp4", "f/FC2-PPV-4591393/promo.mp4") and not (src / "f").exists()
# G5  residue
d = wd("FC2-3177923")
res = arc / "已处理残留" / "FC2-3177923" / "FC2-PPV-3177923 t"
checks["G5_film_in_library"] = bool(d and same(d / f"{d.name}.mp4", "g/FC2-PPV-3177923 t/FC2-PPV-3177923.mp4"))
checks["G5_residue_archived"] = same(res / "readme.txt", "g/FC2-PPV-3177923 t/readme.txt") and same(res / "FC2-PPV-3177923.nfo", "g/FC2-PPV-3177923 t/FC2-PPV-3177923.nfo") and not (src / "g").exists()
# G6  folder-number warning + Japanese title
d = wd("FC2-2409461")
mismatch_rows = rows_for(preview_rows, "FC2-PPV-2409461.mp4")
checks["G6_film_in_library"] = bool(d and same(d / f"{d.name}.mp4", "h/FC2-PPV-3078940 mismatch/FC2-PPV-2409461.mp4"))
checks["G6_folder_number_warning"] = bool(mismatch_rows and "文件夹名里的番号" in mismatch_rows[0].get("gaps", ""))
title = (rows_for(result_rows, "FC2-PPV-2409461.mp4") or [{}])[0].get("title", "")
japanese = any(0x3040 <= ord(c) <= 0x30FF or 0x3400 <= ord(c) <= 0x9FFF for c in title)
# G7  pure ad
checks["G7_ad_not_in_library"] = wd("FC2-4699133") is None
checks["G7_ad_in_archive"] = same(arc / "待确认" / "FC2-4699133" / "ad.mp4", "i/FC2-PPV-4699133 ad/ad.mp4") and not (src / "i").exists()
ad_rows = rows_for(preview_rows, "ad.mp4")
checks["G7_preview_says_suspected_ad"] = bool(ad_rows and "疑似广告" in ad_rows[0].get("reason", "") and "待确认" in ad_rows[0].get("destination", ""))
# destination column + archive log
checks["destination_column_in_every_result_row"] = bool(result_rows) and all(r.get("destination") for r in result_rows)
logs = sorted(arc.glob("记录-*.csv")) if arc.exists() else []
checks["archive_log_written"] = bool(logs) and logs[-1].read_text(encoding="utf-8-sig").count("\n") >= 6
# nothing lost
everything = {sha(p) for base_dir in (lib, arc) if base_dir.exists() for p in base_dir.rglob("*") if p.is_file()}
lost = [k for k, h in before.items() if not (src / k).exists() and h not in everything]
checks["no_source_file_lost"] = not lost

result = {"checks": checks, "all_ok": all(checks.values()), "lost": lost, "title_FC2_2409461": title, "title_is_japanese": japanese,
          "archive_tree": sorted(str(p.relative_to(src)).replace("\\", "/") for p in arc.rglob("*") if p.is_file()) if arc.exists() else [],
          "library_tree": sorted(str(p.relative_to(lib)).replace("\\", "/") for p in lib.rglob("*") if p.is_file()) if lib.exists() else [],
          "source_left": sorted(str(p.relative_to(src)).replace("\\", "/") for p in src.rglob("*") if p.is_file() and not p.is_relative_to(arc))}
(EV / "65_rc11_batch_check.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
print("all_ok", result["all_ok"])
for k, v in checks.items():
    print(("OK  " if v else "FAIL"), k)
print("title:", title, "| japanese:", japanese)
print("source left:", result["source_left"])
