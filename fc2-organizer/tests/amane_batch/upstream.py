"""P6 自有的确定性上游 fixture（原合同 §22.4）：只读复用 P5-C2 的 VERIFIED 夹具页，以确定性的数字替换派生 ≥ 10 个号。

行为类别：``ALL_OK``（派生自 4979299 的三来源命中页）、``DEGRADED``（fc2db 404，其余派生自 4825061）、``TOTAL_FAILURE``
（全部 404）、``HOLD``（响应被扣留直到测试释放）。请求账本只记录（来源、digits、行为）。只导入标准库。
"""

from __future__ import annotations

import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sources"
ALL_OK = tuple(str(8000001 + i) for i in range(12))
DEGRADED = ("8100001", "8100002")
TOTAL_FAILURE = ("8200001", "8200002")
HOLD = ("8300001", "8300002", "8300003")
_PATTERNS = (
    ("fc2db_net", re.compile(r"^/fc2db/work/(\d{5,8})/?$")),
    ("javdb", re.compile(r"^/javdb/search$")),
    ("av123", re.compile(r"^/av123/en/v/fc2-ppv-(\d{5,8})$")),
)
_TEMPLATES = {
    "ok": {"fc2db_net": ("4979299", "fc2db_net/work_4979299.html"), "javdb": ("4979299", "javdb/search_hit_4979299.html"),
           "av123": ("4979299", "av123/detail_4979299.html")},
    "degraded": {"fc2db_net": None, "javdb": ("4825061", "javdb/search_hit_4825061.html"),
                 "av123": ("4825061", "av123/detail_4825061.html")},
}


def page(kind: str, source: str, digits: str) -> bytes | None:
    template = _TEMPLATES[kind].get(source)
    if template is None:
        return None
    original, relative = template
    return (FIXTURES / relative).read_bytes().replace(original.encode(), digits.encode())


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


class Upstream:
    def __init__(self) -> None:
        self.behaviour: dict[str, str] = {}
        for digits in ALL_OK:
            self.behaviour[digits] = "ok"
        for digits in DEGRADED:
            self.behaviour[digits] = "degraded"
        for digits in TOTAL_FAILURE:
            self.behaviour[digits] = "fail"
        for digits in HOLD:
            self.behaviour[digits] = "hold"
        self.release = threading.Event()
        self.log: list[tuple[str, str, str]] = []
        self._lock = threading.Lock()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                owner._handle(self)

            def log_message(self, *args):
                pass

        self._server = _Server(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def start(self) -> "Upstream":
        self._thread.start()
        return self

    def stop(self) -> None:
        self.release.set()
        self._server.shutdown()
        self._server.server_close()

    @property
    def port(self) -> int:
        return self._server.server_address[1]

    def base_urls(self) -> dict[str, str]:
        return {"fc2db_net": f"http://127.0.0.1:{self.port}/fc2db", "javdb": f"http://127.0.0.1:{self.port}/javdb",
                "av123": f"http://127.0.0.1:{self.port}/av123"}

    def _reply(self, handler, status: int, body: bytes) -> None:
        handler.send_response(status)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Connection", "close")
        handler.end_headers()
        try:
            handler.wfile.write(body)
        except OSError:
            pass

    def _handle(self, handler) -> None:
        parts = urlsplit(handler.path)
        identified = None
        for source, pattern in _PATTERNS:
            match = pattern.match(parts.path)
            if match is None:
                continue
            if source == "javdb":
                tail = re.fullmatch(r"FC2-PPV-(\d{5,8})", parse_qs(parts.query).get("q", [""])[0])
                identified = (source, tail.group(1)) if tail else None
            else:
                identified = (source, match.group(1))
            break
        if identified is None:
            self._reply(handler, 404, b"not found")
            return
        source, digits = identified
        kind = self.behaviour.get(digits, "fail")
        with self._lock:
            self.log.append((source, digits, kind))
        if kind == "hold":
            self.release.wait(120)
            kind = "fail"
        body = page(kind, source, digits) if kind in _TEMPLATES else None
        if body is None:
            self._reply(handler, 404, b"<html><body>404</body></html>")
        else:
            self._reply(handler, 200, body)
