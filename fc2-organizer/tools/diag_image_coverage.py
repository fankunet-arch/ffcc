#!/usr/bin/env python3
"""V1.0 诊断：冻结 50-ID 集上，内置 Core 引擎取得的图片 URL 覆盖（F12 风险评估；诊断用，不替代 primary 门）。

与 ``run_50id_coverage_gate.py`` 相同的节奏（顺序、每个 ID 之间 ≥ 3 s、一个共享 ``HttpxTransport``、C2 冻结缺省配置）；
证据只含 ID、各图片角色的 URL 数量与提供该字段的来源 id，不含 URL、标题或响应内容。

    python tools/diag_image_coverage.py --set docs/acceptance/PHASE3_50_ID_SET.json --out <file.json>
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fc2_metadata_core.aggregation import MultiSourceEngine, default_aggregation_config  # noqa: E402
from fc2_metadata_core.http.httpx_client import HttpxTransport  # noqa: E402
from fc2_metadata_core.sources.adapters import build_default_registry  # noqa: E402

ROLES = ("poster_urls", "thumb_urls", "fanart_urls", "extrafanart")


async def run(numbers: list[str], delay: float) -> list[dict]:
    rows = []
    async with HttpxTransport() as transport:
        engine = MultiSourceEngine(default_aggregation_config(), build_default_registry(), transport)
        for index, number in enumerate(numbers):
            if index:
                await asyncio.sleep(delay)
            result = await engine.aggregate(number)
            meta = result.metadata
            row = {"number": number, "status": result.status.value}
            for role in ROLES:
                values = getattr(meta, role, ()) if meta is not None else ()
                row[role] = len(values)
                row[role + "_sources"] = list(meta.field_sources.get(role, ())) if meta is not None else []
            rows.append(row)
            print(f"{index + 1:>2}/{len(numbers)} {number} {row['status']} poster={row['poster_urls']} "
                  f"thumb={row['thumb_urls']} fanart={row['fanart_urls']} extra={row['extrafanart']}", flush=True)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--delay-seconds", type=float, default=4.0)
    args = parser.parse_args()
    if args.delay_seconds < 3.0:
        parser.error("--delay-seconds must be >= 3")
    data = json.loads(Path(args.set).read_text(encoding="utf-8"))
    numbers = [entry["number"] if isinstance(entry, dict) else entry for entry in data.get("ids", data.get("numbers", []))]
    started = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    rows = asyncio.run(run(numbers, args.delay_seconds))
    summary = {role: sum(1 for r in rows if r[role] > 0) for role in ROLES}
    summary["any_image"] = sum(1 for r in rows if any(r[role] > 0 for role in ROLES))
    summary["total"] = len(rows)
    document = {"kind": "diagnostic-image-coverage", "started_utc": started, "summary": summary, "rows": rows}
    Path(args.out).write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
