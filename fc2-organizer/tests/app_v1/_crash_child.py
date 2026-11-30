"""Phase 7 崩溃测试的子进程：在给定现场执行一次整理（大文件跨卷复制），由父进程在复制途中强制终止。"""

import asyncio
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "src"), str(Path(__file__).resolve().parents[1])]

from app_v1._support import Lab, success_film  # noqa: E402


def main() -> None:
    tmp, library, size = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
    lab = Lab(tmp, [success_film("big", "FC2-PPV-1000901.mp4", "FC2-1000901", size=size)], library=library)

    async def go():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items)
            print("PREVIEW-READY", flush=True)
            await session.execute(round_)
            print("EXECUTED", flush=True)

    asyncio.run(go())


if __name__ == "__main__":
    main()
