"""FFCC 媒体库“同一部片放两份”检测（rc13 任务卡 TC-01）。

用法：python -X utf8 -I libscan.py --install <FFCC 安装目录 install\\current> --library <媒体库根目录>
只读：不修改任何文件。时长 / 分辨率用被测 FFCC 自带的 fc2_organizer_app.mediainfo 读取。

A：同一作品目录里有两个视频分辨率不同（含横竖屏）、各 ≥ 600 秒、时长比 ≥ 0.95 → 很可能是同一部片的两个版本。
B：最长的视频 + 另一种分辨率的两个以上视频，后者时长之和是前者的 95–100% → 很可能是完整版 + 另一份分段。
任何一项不为 0，退出码为 1。
"""
import argparse
import os
import sys

VID = ('.mp4', '.mkv', '.ts', '.avi', '.wmv', '.mov', '.m4v')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--install', required=True)
    ap.add_argument('--library', required=True)
    args = ap.parse_args()
    for sub in ('app', 'vendor'):
        sys.path.insert(0, os.path.join(args.install, sub))
    from fc2_organizer_app.mediainfo import read_media_info  # noqa: E402

    lib = args.library if args.library.startswith('\\\\?\\') else '\\\\?\\' + os.path.abspath(args.library)
    works = []
    for d in sorted(os.listdir(lib)):
        p = os.path.join(lib, d)
        if not os.path.isdir(p):
            continue
        fs = []
        for f in os.listdir(p):
            if f.lower().endswith(VID):
                mi = read_media_info(os.path.join(p, f))
                if mi and mi.duration_seconds:
                    fs.append((mi.duration_seconds, (mi.width, mi.height)))
        if len(fs) >= 2:
            works.append((d.split(' ')[0], fs))
    a_hits, b_hits = [], []
    for name, fs in works:
        fs.sort(reverse=True)
        if any(fs[j][0] > 600 and fs[j][0] / fs[i][0] >= 0.95 and fs[i][1] != fs[j][1]
               for i in range(len(fs)) for j in range(i + 1, len(fs))):
            a_hits.append(name)
        top = fs[0]
        others = [f for f in fs[1:] if f[1] != top[1]]
        if (len(others) >= 2 and 0.95 <= sum(f[0] for f in others) / top[0] <= 1.0
                and all(f[1] == others[0][1] for f in others)):
            b_hits.append(name)
    print('多文件作品', len(works))
    print('A 两个版本被编成分段：%d' % len(a_hits))
    print('   ', ' '.join(a_hits))
    print('B 完整版和分段编在一起：%d' % len(b_hits))
    print('   ', ' '.join(b_hits))
    print('A 或 B 合计：%d' % len(set(a_hits) | set(b_hits)))
    return 1 if a_hits or b_hits else 0


if __name__ == '__main__':
    sys.exit(main())
