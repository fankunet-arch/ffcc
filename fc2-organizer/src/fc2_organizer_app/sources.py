"""应用层来源注册表（rc5）：Core 的三个来源 + 应用层新增来源。设置校验、元数据引擎、来源测试共用同一份注册表。

默认来源顺序（= 默认字段优先级，标题另有规则见 ``settings.title_priority``）：
``fc2db_net``（主要）→ ``ppvdatabank``（与 fc2db 同源的日文原文；fc2db 被验证页拦截时补上）→ ``javdb`` → ``av123``（补充）。
"""

from __future__ import annotations

from fc2_metadata_core.aggregation import DEFAULT_SOURCE_ORDER
from fc2_metadata_core.sources.adapters import build_default_registry

from fc2_organizer_app.source_javarchive import JavArchiveAdapter
from fc2_organizer_app.source_ppvdatabank import PpvDataBankAdapter

__all__ = ["APP_SOURCE_ORDER", "FALLBACK_ONLY_SOURCES", "build_registry"]

APP_SOURCE_ORDER: tuple[str, ...] = ("fc2db_net", "ppvdatabank", "javdb", "av123", "javarchive")
# 只在其它全部已启用来源都没有结果时才查询的“最后兜底”来源（不参加常规聚合，见 engines.FallbackEngine）
FALLBACK_ONLY_SOURCES: tuple[str, ...] = ("javarchive",)
assert set(DEFAULT_SOURCE_ORDER) <= set(APP_SOURCE_ORDER)


def build_registry():
    registry = build_default_registry()
    registry.register("ppvdatabank", PpvDataBankAdapter)
    registry.register("javarchive", JavArchiveAdapter)
    return registry
