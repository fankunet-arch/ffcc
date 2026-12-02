"""V1.0 应用层测试的共用夹具：真实 P4 链路（真实 Core 引擎 + 脚本化来源、真实 HttpxImageClient + MockTransport、真实执行器），
全部只作用于 ``tmp_path`` 中的合成文件。复用 CLOSED 的 P4-C10 验收语料（只读）。"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import httpx

from fc2_organizer.images.transport import HttpxImageClient
from fc2_organizer_app.engines import EngineBundle, ProgressEngine
from fc2_organizer_app.settings import AppSettings
from fc2_organizer_app.workflow import OrganizerSession
from phase4_acceptance._corpus import Film, fail_outcome, success_film, with_outcomes
from phase4_acceptance._harness import ImageRoutes, ScriptedSources

__all__ = ["Lab", "Film", "success_film", "fail_outcome", "with_outcomes"]


class Lab:
    """一个合成整理现场：``src/``（脏目录）、``library/``（目标库）、``home/``（应用配置 / 日志）。"""

    name_with_title = False     # rc6：默认用旧的 <番号> 布局（既有用例）；带标题布局的用例设为 True

    def __init__(self, tmp_path: Path, films: list[Film], *, library: Path | None = None) -> None:
        self.root = tmp_path
        self.src = tmp_path / "src"
        self.library = library or (tmp_path / "library")
        self.home = tmp_path / "home"
        for path in (self.src, self.library, self.home):
            path.mkdir(parents=True, exist_ok=True)
        self.films = films
        for film in films:
            target = self.src / film.relative_source
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(film.content)
        self.sources = ScriptedSources(films)
        self.routes = ImageRoutes()

    def write(self, relative: str, content: bytes = b"1\n00:00:01,000 --> 00:00:02,000\nsub\n") -> Path:
        path = self.src / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def session(self) -> OrganizerSession:
        bundle = EngineBundle(engine=ProgressEngine(self.sources.engine()), mode="builtin", _closers=())
        client = HttpxImageClient(transport=httpx.MockTransport(self.routes.handler))
        return OrganizerSession(AppSettings(name_with_title=self.name_with_title), str(self.library), home=self.home,
                                engine_bundle=bundle, image_client=client)

    def run(self, coroutine):
        return asyncio.run(coroutine)

    def tree(self, base: Path) -> list[str]:
        out = []
        for dirpath, _dirs, files in os.walk(base):
            for name in files:
                out.append(os.path.relpath(os.path.join(dirpath, name), base).replace(os.sep, "/"))
        return sorted(out)
