"""rc4 §4（EL-057 / EL-058）：安装版自检——依赖完整性 + 受控 HTTP 功能测试 + 图片编解码 +（可选）真实联网。

``ffcc-cli.cmd selfcheck`` 用**安装包自带的运行时**执行（安装包的 ``python314._pth`` 只加载随附的标准库、``vendor`` 与 ``app``，
不读取开发环境的软件包）。各项检查分开判定、分开报告：

1. ``runtime``：解释器版本与传输依赖矩阵（``runtime_problems``，与启动检查相同）。
2. ``dependencies``：构建时生成的依赖清单 ``vendor/FFCC_DEPENDENCIES.json``（按 ``Requires-Dist`` 与环境标记计算的完整依赖闭包）
   中的每个分发包都已安装、版本一致、每个文件存在且 SHA-256 一致；闭包内每个必需依赖都在清单中。
3. ``imports``：逐个导入随附依赖的**全部**子模块（不只导入入口模块）。只有声明为可选（``extra ==``）的依赖缺失才允许；
   任何其它导入失败都是错误——EL-057 的 ``typing_extensions`` 就是在 anyio 的子模块里延迟导入的。
4. ``local_http``：在本机 127.0.0.1 启动一个临时 HTTP 服务，用**生产元数据传输** ``HttpxTransport`` 发起真实的套接字请求并解析返回
   的页面；再取回 PNG / WebP 图片经生产格式处理（``ConvertingImageClient``）转为 JPEG，并用 P4 的 JPEG 校验确认。不访问互联网。
5. ``network``（``--network``）：真实联网。先判断能否与来源网站建立 HTTPS 连接，再对每个已启用来源做一次低频来源测试。
   “程序自身不能联网”（第 4 项失败）与“外部来源失效 / 网络不可达”（第 4 项通过、第 5 项失败）分别判定。

本模块只读：不写配置、不改动任何用户文件（``--network`` 的来源测试结果按原有规则记录到配置目录的 ``source_tests.json``）。
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib
import io
import json
import pkgutil
import re
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import metadata
from pathlib import Path

__all__ = ["MANIFEST_NAME", "CheckResult", "find_manifest", "check_runtime", "check_dependencies", "check_imports",
           "check_local_http", "check_network", "run_selfcheck", "normalize_name"]

MANIFEST_NAME = "FFCC_DEPENDENCIES.json"
# 导入扫描跳过的模块：``__main__`` 会执行命令行程序；pytest 插件 / 测试辅助模块只在测试框架中使用
_SKIP_MODULE = re.compile(r"(^|\.)(__main__|pytest_plugin|_pytest_plugin|testing|_?tests?)(\.|$)")


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


@dataclass
class CheckResult:
    name: str
    ok: bool | None          # None = 跳过（不适用）
    summary: str
    details: list[str] = field(default_factory=list)
    elapsed_ms: float = 0.0
    warning: str = ""        # rc5：通过但有需要用户知道的问题（例如某个来源要求浏览器验证、访问受限）

    @property
    def verdict(self) -> str:
        if self.ok is None:
            return "SKIP"
        if not self.ok:
            return "FAIL"
        return "WARN" if self.warning else "PASS"


def _timed(name: str, function, *args) -> CheckResult:
    started = time.monotonic()
    try:
        result = function(*args)
    except Exception as exc:  # noqa: BLE001 - 自检本身的意外错误也是一个明确的 FAIL
        result = CheckResult(name, False, f"检查未能完成：{type(exc).__name__}: {exc}")
    result.elapsed_ms = round((time.monotonic() - started) * 1000, 1)
    return result


def find_manifest() -> Path | None:
    for entry in sys.path:
        candidate = Path(entry) / MANIFEST_NAME
        if candidate.is_file():
            return candidate
    return None


def _load_manifest() -> tuple[Path | None, dict | None]:
    path = find_manifest()
    if path is None:
        return None, None
    return path, json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 1. 运行时

def check_runtime() -> CheckResult:
    from fc2_organizer_app.runtime_check import runtime_problems
    problems = runtime_problems()
    return CheckResult("runtime", not problems, f"Python {sys.version.split()[0]}；{sys.executable}", problems)


# ---------------------------------------------------------------- 2. 依赖清单

def check_dependencies() -> CheckResult:
    path, manifest = _load_manifest()
    if manifest is None:
        return _missing_manifest("dependencies")
    vendor = path.parent
    problems: list[str] = []
    dists = manifest["distributions"]
    names = {normalize_name(n) for n in dists}
    file_count = 0
    for name, entry in sorted(dists.items()):
        try:
            found = metadata.version(name)
        except metadata.PackageNotFoundError:
            problems.append(f"缺少依赖 {name}（应为 {entry['version']}）")
            continue
        if found != entry["version"]:
            problems.append(f"依赖 {name} 版本为 {found}，清单为 {entry['version']}")
        for dependency in entry.get("requires", []):
            if normalize_name(dependency) not in names:
                problems.append(f"{name} 需要的 {dependency} 不在依赖清单中")
        for relative, digest in entry.get("files", {}).items():
            file_count += 1
            target = vendor / relative
            if not target.is_file():
                problems.append(f"{name} 的文件缺失：{relative}")
            elif hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                problems.append(f"{name} 的文件与清单不一致：{relative}")
    for root in manifest.get("roots", []):
        if normalize_name(root) not in names:
            problems.append(f"根依赖 {root} 不在清单中")
    summary = f"{len(dists)} 个分发包、{file_count} 个文件（根依赖：{', '.join(manifest.get('roots', []))}）"
    return CheckResult("dependencies", not problems, summary, problems)


# ---------------------------------------------------------------- 3. 全部子模块导入

def _optional_names(manifest: dict | None) -> set[str]:
    """只在某个分发包中声明为可选、且**没有任何**分发包把它列为必需依赖的名字（R4-04：anyio 对 httpcore 可选、对 httpx 必需）。"""
    optional: set[str] = set()
    required: set[str] = set()
    for entry in (manifest or {}).get("distributions", {}).values():
        optional.update(normalize_name(n) for n in entry.get("optional", []))
        required.update(normalize_name(n) for n in entry.get("requires", []))
    required.update(normalize_name(r) for r in (manifest or {}).get("roots", []))
    return optional - required


def packaged_vendor() -> Path | None:
    """安装包布局（``<应用>\\runtime\\python.exe`` 旁有 ``vendor\\``）时返回 vendor 目录；开发环境返回 ``None``。"""
    vendor = Path(sys.executable).resolve().parent.parent / "vendor"
    if Path(sys.executable).resolve().parent.name.lower() == "runtime" and vendor.is_dir():
        return vendor
    return None


def _missing_manifest(name: str) -> CheckResult:
    """R4-05：安装包中缺少依赖清单是缺陷（FAIL），只有开发环境运行才跳过。"""
    vendor = packaged_vendor()
    if vendor is not None:
        return CheckResult(name, False, f"安装包中缺少依赖清单 {MANIFEST_NAME}（{vendor}）：安装包不完整，请重新安装")
    return CheckResult(name, None, "没有依赖清单（开发环境运行，不是安装包）：跳过")


def check_imports() -> CheckResult:
    path, manifest = _load_manifest()
    if manifest is None:
        return _missing_manifest("imports")
    optional = _optional_names(manifest)
    modules: list[str] = []
    for entry in manifest["distributions"].values():
        modules.extend(entry.get("top_level", []))
    with contextlib.redirect_stdout(io.StringIO()):     # 例：PIL.report 在导入时打印环境报告
        return _sweep(sorted(set(modules)), optional)


def _sweep(modules: list[str], optional: set[str]) -> CheckResult:
    imported, tolerated, problems = 0, [], []
    for top in modules:
        try:
            package = importlib.import_module(top)
            imported += 1
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{top}: {type(exc).__name__}: {exc}")
            continue
        search = getattr(package, "__path__", None)
        if search is None:
            continue
        for info in pkgutil.walk_packages(search, prefix=top + ".", onerror=lambda _name: None):
            if _SKIP_MODULE.search(info.name):
                continue
            try:
                importlib.import_module(info.name)
                imported += 1
            except ModuleNotFoundError as exc:
                missing = normalize_name((exc.name or "").split(".")[0])
                if missing in optional:
                    tolerated.append(f"{info.name}（可选依赖 {exc.name} 未随附）")
                else:
                    problems.append(f"{info.name}: ModuleNotFoundError: {exc.name}")
            except Exception as exc:  # noqa: BLE001 - 其它导入错误同样是缺陷
                problems.append(f"{info.name}: {type(exc).__name__}: {exc}")
    return CheckResult("imports", not problems, f"导入 {imported} 个模块；可选依赖缺失（允许）{len(tolerated)} 个",
                       problems + [f"允许：{t}" for t in tolerated])


# ---------------------------------------------------------------- 4. 受控 HTTP（本机，不访问互联网）

_PAGE = ("<html><head><title>FFCC selfcheck</title></head><body><h1 id='t'>FC2-1234567 自检页面</h1></body></html>")


def _sample_images() -> dict[str, tuple[str, bytes]]:
    from PIL import Image
    out = {}
    for fmt, mime, kwargs in (("PNG", "image/png", {}), ("WEBP", "image/webp", {"quality": 80})):
        image = Image.new("RGB", (96, 64), (30, 120, 200))
        buffer = io.BytesIO()
        image.save(buffer, fmt, **kwargs)
        out[f"/cover.{fmt.lower()}"] = (mime, buffer.getvalue())
    return out


class _Handler(BaseHTTPRequestHandler):
    routes: dict[str, tuple[str, bytes]] = {}

    def do_GET(self):  # noqa: N802 - http.server 约定
        route = self.routes.get(self.path)
        if route is None:
            self.send_response(404)
            self.end_headers()
            return
        content_type, body = route
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # 不向控制台输出访问日志
        pass


def check_local_http() -> CheckResult:
    routes = {"/page.html": ("text/html; charset=utf-8", _PAGE.encode("utf-8")), **_sample_images()}
    handler = type("SelfcheckHandler", (_Handler,), {"routes": routes})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        details = asyncio.run(_local_roundtrip(base, routes))
    finally:
        server.shutdown()
        server.server_close()
    problems = [d for d in details if d.startswith("失败")]
    return CheckResult("local_http", not problems, "本机临时 HTTP 服务：元数据页面 + PNG / WebP 图片", details)


async def _local_roundtrip(base: str, routes) -> list[str]:
    import anyio._backends._asyncio  # noqa: F401 - EL-057：anyio 的事件循环后端（延迟导入 typing_extensions）
    import httpx
    from fc2_metadata_core.http.httpx_client import HttpxTransport
    from fc2_organizer.images.jpeg import validate_acquired_image
    from fc2_organizer.images.transport import ImageHttpResponse
    from fc2_organizer_app.imaging import ConvertingImageClient

    details = []
    # R4-02：本机往返必须直连。显式传入 transport 时 httpx 不读取代理环境变量 / Windows 系统代理（allow_env_proxies=False），
    # 否则用户配置的代理会把 127.0.0.1 的请求转出去，把“代理设置”误判成“安装包不完整”。生产代码路径（HttpxTransport）不变。
    transport = HttpxTransport(timeout_seconds=10.0, transport=httpx.AsyncHTTPTransport())
    try:
        response = await transport.get(base + "/page.html")
        title = re.search(r"<h1 id='t'>(.*?)</h1>", response.text)
        if response.status_code == 200 and title and title.group(1) == "FC2-1234567 自检页面":
            details.append(f"通过：生产元数据传输取得并解析页面（{response.elapsed_ms:.0f} ms）")
        else:
            details.append(f"失败：页面内容不符（HTTP {response.status_code}）")
    finally:
        await transport.aclose()

    class _LocalImages:   # 图片地址校验拒绝本机地址（安全规则），所以这里直接用 httpx 取字节，再交给生产格式处理
        def __init__(self):
            self.client = httpx.AsyncClient(trust_env=False)

        async def get(self, url, *, deadline_seconds, max_redirects, max_bytes):
            reply = await self.client.get(url, timeout=deadline_seconds)
            return ImageHttpResponse(status_code=reply.status_code,
                                     content_type=reply.headers.get("content-type"), content=reply.content)

        async def aclose(self):
            await self.client.aclose()

    images = ConvertingImageClient(_LocalImages())
    try:
        for path in ("/cover.png", "/cover.webp"):
            reply = await images.get(base + path, deadline_seconds=10.0, max_redirects=0, max_bytes=16 * 1024 * 1024)
            try:
                info = validate_acquired_image(reply.content, reply.content_type)
                details.append(f"通过：{path} → JPEG {info.width}×{info.height}（{len(reply.content)} 字节）")
            except Exception as exc:  # noqa: BLE001
                details.append(f"失败：{path} 未能转为有效 JPEG（{type(exc).__name__}）")
    finally:
        await images.aclose()
    return details


# ---------------------------------------------------------------- 5. 真实联网（可选）

def check_network(home: Path | None) -> CheckResult:
    return asyncio.run(_network(home))


async def _network(home: Path | None) -> CheckResult:
    from fc2_metadata_core.http.httpx_client import HttpxTransport
    from fc2_organizer_app.engines import default_source_url, record_source_test, run_source_test
    from fc2_organizer_app.settings import app_home, load_settings

    home = home or app_home()
    settings = load_settings(home)
    details: list[str] = []
    reachable = 0
    transport = HttpxTransport(timeout_seconds=20.0)
    try:
        for source in settings.sources:
            if not source.enabled:
                continue
            url = source.base_url or default_source_url(source.source_id)
            try:
                reply = await transport.get(url)
                reachable += 1
                details.append(f"连接 {source.source_id}：HTTPS 连接成功（HTTP {reply.status_code}，{reply.elapsed_ms:.0f} ms）")
            except Exception as exc:  # noqa: BLE001
                details.append(f"连接 {source.source_id}：无法建立连接（{type(exc).__name__}）")
    finally:
        await transport.aclose()
    verdicts = {}
    for source in settings.sources:
        if not source.enabled:
            continue
        result = await run_source_test(settings, source.source_id)
        record_source_test(home, result)
        verdicts[source.source_id] = result.verdict
        details.append(f"来源 {source.source_id}：{result.text}（{result.detail}，{result.elapsed_ms:.0f} ms）")
    working = [s for s, v in verdicts.items() if v == "ok"]
    restricted = [s for s, v in verdicts.items() if v == "restricted"]
    if working:
        summary = f"真实联网正常：可用来源 {', '.join(working)}"
    elif reachable:
        summary = "程序可以联网，但没有来源返回可用数据（来源侧问题，不是程序缺陷）"
    else:
        summary = "无法连接任何来源网站（本机网络 / 防火墙 / 来源不可达；本机 HTTP 自检结果见 local_http）"
    warning = ""
    if restricted:   # rc5：不能把“主要来源被拦”藏在“通过”里
        warning = (f"来源 {', '.join(restricted)} 访问受限：网站对本网络要求浏览器验证（如 Cloudflare）或拒绝访问，"
                   "FFCC 不绕过。只在这些来源收录的作品会取不到资料；可换一个网络或稍后重试，其它来源照常使用")
        details.append("警告：" + warning)
    return CheckResult("network", bool(working), summary, details, warning=warning)


# ---------------------------------------------------------------- 汇总

def run_selfcheck(*, network: bool = False, home: Path | None = None) -> list[CheckResult]:
    results = [_timed("runtime", check_runtime), _timed("dependencies", check_dependencies),
               _timed("imports", check_imports), _timed("local_http", check_local_http)]
    if network:
        results.append(_timed("network", check_network, home))
    return results


def results_json(results: list[CheckResult]) -> dict:
    from fc2_organizer_app import __version__
    from fc2_organizer_app.imaging import pillow_version
    return {"version": __version__, "python": sys.version.split()[0], "executable": sys.executable,
            "sys_path": list(sys.path), "pillow": pillow_version(),
            "checks": [{**asdict(r), "verdict": r.verdict} for r in results],
            "ok": all(r.ok is not False for r in results)}
