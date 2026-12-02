# -*- coding: utf-8 -*-
"""rc11 live batch (real FC2 numbers, real network metadata; videos are synthetic MP4 headers + deterministic bytes, trickplay sheets are
synthetic seeded patterns). Expectations recorded BEFORE any run. Folder: work\\rc11\\{source,library}.

G1 FC2-4917715  a\\<n> 長いタイトル\\<n> 長いタイトル-cd1.mp4 / -cd2.mp4 (already-organised names)   -> cd1 / cd2 (NOT -1 / -2)           [A2]
G2 FC2-4825061  b\\<n> hd.mp4 (1920x1080, sheets seed 11) + c\\<n> sd.mp4 (1280x720, same film re-encoded)
                                                                                      -> hd in library with its trickplay; sd + trickplay in _FFCC\\重复\\<number>  [A1]
G3 FC2-4918854  d\\<n> first.mp4 (seed 21) + e\\<n> second.mp4 (seed 22, a different film)  -> two real parts, plain -1 / -2, both in library [A1 negative]
G4 FC2-4591393  f\\FC2-PPV-4591393\\FC2-PPV-4591393.mp4 (30 min) + promo.mp4 (50 s)            -> film in library; promo -> _FFCC\\待确认\\<number>   [A3]
G5 FC2-3177923  g\\FC2-PPV-3177923 t\\<n>.mp4 + .nfo + readme.txt                              -> folder moved to _FFCC\\已处理残留\\<number>            [B2]
G6 FC2-2409461  h\\FC2-PPV-3078940 mismatch\\FC2-PPV-2409461.mp4                               -> organised; preview warns about folder number; title Japanese if JavArchive answers [B6 / B3]
G7 FC2-4699133  i\\FC2-PPV-4699133 ad\\ad.mp4 (45 s, number only from the folder)               -> held; _FFCC\\待确认\\<number>; not in library     [A3]
"""
import hashlib
import io
import json
import random
import struct
import sys
from pathlib import Path

from PIL import Image

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r"C:\Claude\Projects\UserProjects\ffcc-live-test-rc11-20261202")
RUN = sys.argv[1] if len(sys.argv) > 1 else "rc11"
SRC, LIB = (ROOT / "work" / RUN / d for d in ("source", "library"))
assert not SRC.exists(), "samples exist already"
for d in (SRC, LIB):
    d.mkdir(parents=True)


def box(kind, payload):
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def mp4(seconds, width, height, salt):
    mvhd = bytes(4) + struct.pack(">IIII", 0, 0, 1000, int(seconds * 1000)) + bytes(80)
    tkhd = bytes(76) + struct.pack(">II", width << 16, height << 16)
    hdlr = bytes(8) + b"vide" + bytes(12)
    trak = box(b"trak", box(b"tkhd", tkhd) + box(b"mdia", box(b"hdlr", hdlr)))
    rng = random.Random(salt)
    pad = bytes(rng.randrange(256) for _ in range(30000 + salt % 7000))
    return box(b"ftyp", b"isom" + bytes(8)) + box(b"moov", box(b"mvhd", mvhd) + trak) + box(b"mdat", pad)


def tile(seed, index):
    rng = random.Random(f"{seed}-{index}")
    grid = Image.new("L", (8, 8))
    grid.putdata([rng.randrange(256) for _ in range(64)])
    return grid.resize((320, 180), Image.Resampling.BICUBIC).convert("RGB")


def sheets(video, seed, frames=120, scale=1.0, quality=80):
    folder = video.parent / f"{video.stem}.trickplay" / "320 - 10x10"
    folder.mkdir(parents=True, exist_ok=True)
    for sheet in range((frames + 99) // 100):
        canvas = Image.new("RGB", (3200, 1800))
        for slot in range(100):
            index = sheet * 100 + slot
            if index < frames:
                canvas.paste(tile(seed, index), ((slot % 10) * 320, (slot // 10) * 180))
        if scale != 1.0:
            canvas = canvas.resize((int(3200 * scale), int(1800 * scale)))
        buffer = io.BytesIO()
        canvas.save(buffer, "JPEG", quality=quality)
        (folder / f"{sheet}.jpg").write_bytes(buffer.getvalue())


def put(rel, data):
    path = SRC / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


put("a/FC2-PPV-4917715 長いタイトル/FC2-PPV-4917715 長いタイトル-cd1.mp4", mp4(1800, 1280, 720, 1))
put("a/FC2-PPV-4917715 長いタイトル/FC2-PPV-4917715 長いタイトル-cd2.mp4", mp4(1700, 1280, 720, 2))
hd = put("b/FC2-PPV-4825061 hd.mp4", mp4(1800, 1920, 1080, 3))
sd = put("c/FC2-PPV-4825061 sd.mp4", mp4(1795, 1280, 720, 4))
sheets(hd, 11)
sheets(sd, 11, scale=0.8, quality=45)
first = put("d/FC2-PPV-4918854 first.mp4", mp4(1500, 1280, 720, 5))
second = put("e/FC2-PPV-4918854 second.mp4", mp4(1400, 1280, 720, 6))
sheets(first, 21)
sheets(second, 22)
put("f/FC2-PPV-4591393/FC2-PPV-4591393.mp4", mp4(1800, 1280, 720, 7))
put("f/FC2-PPV-4591393/promo.mp4", mp4(50, 1280, 720, 8))
put("g/FC2-PPV-3177923 t/FC2-PPV-3177923.mp4", mp4(1800, 1280, 720, 9))
put("g/FC2-PPV-3177923 t/FC2-PPV-3177923.nfo", b"<movie><title>old</title></movie>")
put("g/FC2-PPV-3177923 t/readme.txt", b"downloaded from a site")
put("h/FC2-PPV-3078940 mismatch/FC2-PPV-2409461.mp4", mp4(1800, 1280, 720, 10))
put("i/FC2-PPV-4699133 ad/ad.mp4", mp4(45, 1280, 720, 11))

before = [{"path": str(p.relative_to(SRC)).replace("\\", "/"), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
          for p in sorted(SRC.rglob("*")) if p.is_file()]
(ROOT / "evidence" / "64_rc11_batch_expected.json").write_text(json.dumps({"before": before}, ensure_ascii=False, indent=1), encoding="utf-8")
print(len(before), "files")
