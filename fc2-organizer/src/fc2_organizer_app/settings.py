"""用户配置：读取、校验、保存（JSON）。凭据（Amane token）单独存放，永不写入配置文件、日志或报告。

rc3 F04：Windows 上 token 文件用 DPAPI（CurrentUser 范围 + 本软件专用熵）加密保存，内容为 ``ffcc-dpapi-v1:<base64>``；
只有同一 Windows 账户能解密。旧版本的明文 token 文件仍可读取，并在第一次读取时自动改写为加密形式（迁移失败不影响使用）。
这只保护**磁盘上的凭据**；运行时进程内存 / traceback 中的凭据窗口（OD-1 / OD-10）不因此改变。

配置目录：``FFCC_HOME`` 环境变量（便携安装）或 ``%APPDATA%\\FFCC``（Windows）/ ``~/.config/ffcc``。
文件：``settings.json``（普通配置）、``amane_token``（仅 token 一行，可缺省）、``journal/``（执行日志）、``reports/``。
"""

from __future__ import annotations

import base64
import json
import math
import os
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from fc2_metadata_core.aggregation import (
    DEFAULT_SOURCE_DEADLINE_SECONDS,
    AggregationConfigError,
    SourceConfig,
    validate_base_url,
)

from fc2_organizer_app.sources import APP_SOURCE_ORDER as DEFAULT_SOURCE_ORDER
from fc2_organizer_app.sources import build_registry as build_default_registry

__all__ = [
    "METADATA_MODES",
    "SettingsError",
    "SourceSetting",
    "AppSettings",
    "app_home",
    "load_settings",
    "save_settings",
    "read_token",
    "write_token",
    "clear_token",
]

SETTINGS_FILE = "settings.json"
TOKEN_FILE = "amane_token"
SCHEMA_VERSION = 1
METADATA_MODES = ("builtin", "amane")
MAX_IN_FLIGHT_ITEMS = 64
MAX_PREVIEW_BATCH = 2000          # = P4 MAX_BATCH_ITEMS（单批上限，超过则 P4 拒绝整批）
DEFAULT_PREVIEW_BATCH = 1000
MAX_TOKEN_LENGTH = 512


class SettingsError(ValueError):
    """配置非法；消息只含字段名与允许范围，不回显配置值。"""


@dataclass(frozen=True, slots=True)
class SourceSetting:
    source_id: str
    enabled: bool = True
    base_url: str | None = None


# rc4 §6（来源管理裁决）：javdb 默认关闭（按出口 IP 配额 403，EL-060）；适配器、限流、熔断与人工启用能力保留。
# 只影响“没有保存过来源配置”的情况：已保存的 settings.json 中的 sources（含 javdb 的 enabled 值）原样读取，不被覆盖。
DEFAULT_DISABLED_SOURCES = frozenset({"javdb"})
# rc4 §6：av123 的标题来自其英文页面，只作为缺失时的回退——无论来源顺序如何，标题字段的优先级中 av123 永远排在最后。
FALLBACK_ONLY_TITLE_SOURCES = ("av123", "javarchive")
# rc5：PPVDataBank 与 fc2db_net 同源（卖家日文原文）——标题优先级紧随 fc2db_net，排在 javdb 之前
ORIGINAL_TITLE_SOURCES = ("fc2db_net", "ppvdatabank")


def _default_sources() -> tuple[SourceSetting, ...]:
    return tuple(SourceSetting(source_id, enabled=source_id not in DEFAULT_DISABLED_SOURCES)
                 for source_id in DEFAULT_SOURCE_ORDER)


def title_priority(source_ids) -> tuple[str, ...]:
    """标题字段的来源优先级：保持配置顺序，只把“仅作回退”的来源（av123 英文标题）移到最后。其它字段不受影响。"""
    ids = tuple(source_ids)
    original = tuple(s for s in ORIGINAL_TITLE_SOURCES if s in ids)
    middle = tuple(s for s in ids if s not in FALLBACK_ONLY_TITLE_SOURCES and s not in ORIGINAL_TITLE_SOURCES)
    return original + middle + tuple(s for s in ids if s in FALLBACK_ONLY_TITLE_SOURCES)


@dataclass(frozen=True, slots=True)
class AppSettings:
    """全部用户可调项。``metadata_mode``：``builtin`` = 进程内 Core 多来源引擎；``amane`` = 经 Amane 宿主（P6）。"""

    metadata_mode: str = "builtin"
    amane_base_url: str = "http://127.0.0.1:8000"
    amane_acknowledge_metadata_writes: bool = False
    sources: tuple[SourceSetting, ...] = field(default_factory=_default_sources)
    source_deadline_seconds: float = DEFAULT_SOURCE_DEADLINE_SECONDS
    max_in_flight_items: int = 4
    library_root: str = ""
    last_source_dir: str = ""
    preview_batch_size: int = DEFAULT_PREVIEW_BATCH   # rc3 G02：每轮预览 / 整理的最多条目数（大目录分轮处理）
    # rc6（Owner 2026-12-02）：目录名 / 影片名 / NFO 名用 “<番号> <标题>”（标题过长会省略）；False = 只用番号（rc1–rc5 的布局）
    name_with_title: bool = True

    def validated(self) -> "AppSettings":
        if self.metadata_mode not in METADATA_MODES:
            raise SettingsError("metadata_mode 必须是 builtin 或 amane")
        if type(self.name_with_title) is not bool:
            raise SettingsError("name_with_title 必须是布尔值")
        if type(self.amane_base_url) is not str or not self.amane_base_url:
            raise SettingsError("amane_base_url 必须是非空字符串")
        if type(self.amane_acknowledge_metadata_writes) is not bool:
            raise SettingsError("amane_acknowledge_metadata_writes 必须是布尔值")
        registered = set(build_default_registry().source_ids())
        seen: set[str] = set()
        if not self.sources:
            raise SettingsError("sources 不能为空")
        for index, source in enumerate(self.sources):
            if type(source) is not SourceSetting:
                raise SettingsError(f"sources[{index}] 格式非法")
            if source.source_id not in registered:
                raise SettingsError(f"sources[{index}].source_id 必须是已注册来源：{', '.join(sorted(registered))}")
            if source.source_id in seen:
                raise SettingsError("sources 不能重复")
            seen.add(source.source_id)
            if type(source.enabled) is not bool:
                raise SettingsError(f"sources[{index}].enabled 必须是布尔值")
            if source.base_url is not None:
                try:
                    validate_base_url(source.base_url)
                except AggregationConfigError:
                    raise SettingsError(f"sources[{index}].base_url 必须是安全的绝对 http(s) 地址") from None
        if not any(source.enabled for source in self.sources):
            raise SettingsError("至少需要启用一个来源")
        deadline = self.source_deadline_seconds
        deadline_ok = not isinstance(deadline, bool) and isinstance(deadline, (int, float)) \
            and math.isfinite(deadline) and deadline > 0
        if deadline_ok:
            try:  # 上界由 Core 的 SourceConfig 校验强制（与 P5 插件相同做法；不复制上界常量）
                SourceConfig(source_id=self.sources[0].source_id, deadline_seconds=float(deadline))
            except AggregationConfigError:
                deadline_ok = False
        if not deadline_ok:
            raise SettingsError("source_deadline_seconds 必须是大于 0 且不超过 Core 上限的有限数")
        if type(self.max_in_flight_items) is not int or not 1 <= self.max_in_flight_items <= MAX_IN_FLIGHT_ITEMS:
            raise SettingsError(f"max_in_flight_items 必须是 1..{MAX_IN_FLIGHT_ITEMS} 的整数")
        if type(self.preview_batch_size) is not int or not 1 <= self.preview_batch_size <= MAX_PREVIEW_BATCH:
            raise SettingsError(f"preview_batch_size 必须是 1..{MAX_PREVIEW_BATCH} 的整数")
        for name in ("library_root", "last_source_dir"):
            if type(getattr(self, name)) is not str:
                raise SettingsError(f"{name} 必须是字符串")
        return self

    def to_json(self) -> dict:
        data = asdict(self)
        data["sources"] = [asdict(s) for s in self.sources]
        data["schema_version"] = SCHEMA_VERSION
        return data

    @classmethod
    def from_json(cls, data: object) -> "AppSettings":
        if not isinstance(data, dict):
            raise SettingsError("配置文件必须是 JSON 对象")
        known = {f for f in cls.__dataclass_fields__}
        values = {k: v for k, v in data.items() if k in known}
        if "sources" in values:
            raw = values["sources"]
            if not isinstance(raw, list):
                raise SettingsError("sources 必须是列表")
            parsed = []
            for index, entry in enumerate(raw):
                if not isinstance(entry, dict) or "source_id" not in entry:
                    raise SettingsError(f"sources[{index}] 格式非法")
                parsed.append(SourceSetting(entry["source_id"], entry.get("enabled", True), entry.get("base_url")))
            # rc5：以后版本新增的来源（例如 ppvdatabank）追加到已保存列表末尾、按默认启用状态；
            # 已保存的来源及其启用状态、地址、顺序都不改变（不静默覆盖用户配置）。
            saved = {entry.source_id for entry in parsed}
            parsed += [s for s in _default_sources() if s.source_id not in saved]
            values["sources"] = tuple(parsed)
        if isinstance(values.get("source_deadline_seconds"), int) and not isinstance(values["source_deadline_seconds"], bool):
            values["source_deadline_seconds"] = float(values["source_deadline_seconds"])
        return replace(cls(), **values).validated()


def app_home() -> Path:
    override = os.environ.get("FFCC_HOME")
    if override:
        return Path(override)
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "FFCC"
    return Path.home() / ".config" / "ffcc"


def load_settings(home: Path | None = None) -> AppSettings:
    path = (home or app_home()) / SETTINGS_FILE
    if not path.exists():
        return AppSettings().validated()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise SettingsError(f"无法读取配置文件 {SETTINGS_FILE}（JSON 非法或无法访问）") from None
    return AppSettings.from_json(data)


def save_settings(settings: AppSettings, home: Path | None = None) -> Path:
    settings.validated()
    home = home or app_home()
    home.mkdir(parents=True, exist_ok=True)
    path = home / SETTINGS_FILE
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(settings.to_json(), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)
    return path


DPAPI_PREFIX = "ffcc-dpapi-v1:"
_DPAPI_ENTROPY = b"FFCC-Amane-Token-v1"


def _dpapi(data: bytes, *, protect: bool) -> bytes:
    """Windows CryptProtectData / CryptUnprotectData（CurrentUser，禁止 UI）。失败 → ``OSError``。"""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    source = ctypes.create_string_buffer(data, len(data))
    entropy_buffer = ctypes.create_string_buffer(_DPAPI_ENTROPY, len(_DPAPI_ENTROPY))
    blob_in = Blob(len(data), ctypes.cast(source, ctypes.POINTER(ctypes.c_char)))
    entropy = Blob(len(_DPAPI_ENTROPY), ctypes.cast(entropy_buffer, ctypes.POINTER(ctypes.c_char)))
    blob_out = Blob()
    function = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if protect:
        ok = function(ctypes.byref(blob_in), "FFCC Amane token", ctypes.byref(entropy), None, None, 0x1,
                      ctypes.byref(blob_out))
    else:
        ok = function(ctypes.byref(blob_in), None, ctypes.byref(entropy), None, None, 0x1, ctypes.byref(blob_out))
    if not ok:
        raise OSError(ctypes.get_last_error(), "DPAPI failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _protected_text(token: str) -> str:
    if os.name != "nt":
        return token
    return DPAPI_PREFIX + base64.b64encode(_dpapi(token.encode("ascii"), protect=True)).decode("ascii")


def _token_ok(token: str) -> bool:
    return 0 < len(token) <= MAX_TOKEN_LENGTH and all(0x21 <= ord(c) <= 0x7E for c in token)


def read_token(home: Path | None = None) -> str | None:
    """返回 token 或 ``None``（未配置 / 宿主关闭认证）。格式非法时抛 ``SettingsError``（不回显 token）。"""
    path = (home or app_home()) / TOKEN_FILE
    try:
        stored = path.read_text(encoding="ascii").strip()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError):
        raise SettingsError("无法读取 Amane token 文件（应为单行可打印 ASCII）") from None
    if not stored:
        return None
    if stored.startswith(DPAPI_PREFIX):
        decrypted = None
        try:
            decrypted = _dpapi(base64.b64decode(stored[len(DPAPI_PREFIX):], validate=True), protect=False)
        except (OSError, ValueError):
            pass
        if decrypted is None:
            raise SettingsError("Amane token 无法解密（可能来自其它 Windows 账户或电脑），请在设置中重新保存 token")
        try:
            token = decrypted.decode("ascii")
        except UnicodeError:
            raise SettingsError("Amane token 格式非法（应为 1..512 个可打印 ASCII 字符，无空白）") from None
        if not _token_ok(token):
            raise SettingsError("Amane token 格式非法（应为 1..512 个可打印 ASCII 字符，无空白）")
        return token
    if not _token_ok(stored):
        raise SettingsError("Amane token 格式非法（应为 1..512 个可打印 ASCII 字符，无空白）")
    if os.name == "nt":   # rc3 F04：旧版明文 token → 迁移为 DPAPI 加密（失败时保留原文件，照常使用）
        try:
            _write_token_text(_protected_text(stored), path)
        except OSError:
            pass
    return stored


def _write_token_text(text: str, path: Path) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="ascii")
    os.replace(temporary, path)


def write_token(token: str, home: Path | None = None) -> None:
    if type(token) is not str or not _token_ok(token):
        raise SettingsError("Amane token 格式非法（应为 1..512 个可打印 ASCII 字符，无空白）")
    home = home or app_home()
    home.mkdir(parents=True, exist_ok=True)
    try:
        text = _protected_text(token)
    except OSError:
        raise SettingsError("无法用 Windows 数据保护（DPAPI）加密 token，未保存") from None
    _write_token_text(text, home / TOKEN_FILE)


def clear_token(home: Path | None = None) -> None:
    try:
        ((home or app_home()) / TOKEN_FILE).unlink()
    except FileNotFoundError:
        pass
