"""rc4 §7：本轮只有带分段后缀的条目时，整理被拒绝（没有可执行条目），不改动任何文件。"""

from __future__ import annotations

import pytest

from fc2_organizer_app.workflow import WorkflowError, executable_count

from app_v1._support import Lab, success_film


def test_only_segment_items_means_nothing_is_executed(tmp_path):
    lab = Lab(tmp_path, [success_film("o", "dl@FC2PPV-1700201-2.mp4", "FC2-1700201")])
    before = lab.tree(lab.src)

    async def scenario():
        async with lab.session() as session:
            discovery = session.scan(str(lab.src))
            round_ = await session.preview(discovery.items, discovery=discovery)
            assert executable_count(round_) == 0
            with pytest.raises(WorkflowError, match="分段"):
                await session.execute(round_)
    lab.run(scenario())
    assert lab.tree(lab.src) == before and lab.tree(lab.library) == []
