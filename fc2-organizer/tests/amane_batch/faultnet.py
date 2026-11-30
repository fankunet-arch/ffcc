"""回环故障网络：遵循真实 Amane schema 的测试宿主 + 故障注入 + 独立请求账本（原合同 §22.5；M6-49）。

只导入标准库；不引用被测包（``fc2_amane_batch``）的任何状态机、谓词或类型；判定规则写在测试里，不在这里。

真实 schema 要点（v0.15.0 / v0.18.0 源码一致）：``POST /api/tasks`` → ``202`` + ``TaskResponse``；取消响应
``{affected, skipped, missing, submitted: 0, task_ids: []}``（不回显 id）；任务 id 与 metadata id 是两个独立序列；
认证成功后下发 ``Set-Cookie: amane_token``；``Authorization: Bearer <token>`` 不符 ⇒ ``401``。
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time

PLUGIN = "ffcc.fc2-metadata"


def plugin_raw(number: str, *, title: str = "Plugin Title", poster: tuple = ("https://img.example/poster.jpg",),
               thumb: tuple = ("https://img.example/thumb.jpg",)) -> dict:
    return {"number": number, "title": title, "studio": "Studio", "publisher": None, "release": "2024-01-02",
            "plot": None, "runtime": 61, "tags": ["tag-a"], "poster_urls": list(poster), "thumb_urls": list(thumb),
            "extrafanart": [], "actors": [{"name": "Actor A", "gender": None}], "source_url": "https://x.example/1",
            "external_id": "x1"}


class Behaviour:
    """每个番号的宿主行为。``polls`` = 第几次 GET 之后进入终态；``final`` ∈ done / failed / hold / vanish。"""

    def __init__(self, *, polls: int = 1, final: str = "done", raw: dict | None = None, field_sources: dict | None = None,
                 result: dict | None = None, display_title: str | None = None, metadata_files: list | None = None,
                 updated_at: str = "2026-11-30T10:00:01", finished_at: str = "2026-11-30T10:00:00",
                 echo_number: str | None = None) -> None:
        self.polls = polls
        self.final = final
        self.raw = raw
        self.field_sources = field_sources
        self.result = result
        self.display_title = display_title
        self.metadata_files = metadata_files if metadata_files is not None else ["C:/canary-host-path/secret.mp4"]
        self.updated_at = updated_at
        self.finished_at = finished_at
        self.echo_number = echo_number


class Fault:
    """一个故障：匹配第 ``nth`` 个（从 1 起）满足 ``method`` / ``path_re`` 的请求，执行 ``action``。"""

    def __init__(self, method: str, path_re: str, action: str, *, nth: int = 1, arg=None) -> None:
        self.method, self.path_re, self.action, self.nth, self.arg = method, re.compile(path_re), action, nth, arg
        self.seen = 0
        self.fired = False


class FakeAmane:
    def __init__(self, token: str | None = "canary-token-0123456789") -> None:
        self.token = token
        self.tasks: dict[int, dict] = {}
        self.metadata: dict[int, dict] = {}
        self.behaviours: dict[str, Behaviour] = {}
        self.default = Behaviour()
        self.faults: list[Fault] = []
        self.ledger: list[dict] = []
        self.paused = False
        self._next_task = 1
        self._next_metadata = 101
        self._server = None
        self.port = 0
        self.release = asyncio.Event() if False else None
        self.redirect_paths: set[str] = set()

    # ---------------------------------------------------------------- lifecycle (runs in the test's event loop)
    async def start(self) -> "FakeAmane":
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            try:
                await asyncio.wait_for(self._server.wait_closed(), 2)
            except Exception:
                pass

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    # ---------------------------------------------------------------- helpers for tests
    def create_bystander(self, number: str = "FC2-999999") -> int:
        return self._create_task(number, Behaviour(final="hold"))["id"]

    def requests(self, method: str | None = None, prefix: str | None = None) -> list[dict]:
        return [r for r in self.ledger if (method is None or r["method"] == method)
                and (prefix is None or r["path"].startswith(prefix))]

    # ---------------------------------------------------------------- model
    def _create_task(self, number: str, behaviour: Behaviour) -> dict:
        task_id = self._next_task
        self._next_task += 1
        task = {"id": task_id, "type": "scrape", "status": "queued",
                "payload": {"number": behaviour.echo_number or number, "content_type": "fc2", "use_cache": []},
                "result": None, "error": None, "log_file": None, "retries": 0, "priority": 0, "root_task_id": None,
                "child_count": 0, "created_at": "2026-11-30T10:00:00", "started_at": None, "finished_at": None,
                "_number": number, "_behaviour": behaviour, "_gets": 0}
        self.tasks[task_id] = task
        return task

    def _public(self, task: dict) -> dict:
        return {k: v for k, v in task.items() if not k.startswith("_")}

    def _advance(self, task: dict) -> None:
        behaviour = task["_behaviour"]
        if task["status"] in ("done", "failed"):
            return
        task["_gets"] += 1
        if behaviour.final == "hold":
            task["status"] = "running"
            return
        if task["_gets"] < behaviour.polls:
            task["status"] = "running"
            return
        if behaviour.final == "failed":
            task["status"] = "failed"
            task["error"] = "No metadata found"
            task["finished_at"] = behaviour.finished_at
            return
        if behaviour.final == "done":
            metadata_id = self._next_metadata
            self._next_metadata += 1
            number = task["_number"]
            raw = behaviour.raw if behaviour.raw is not None else {PLUGIN: plugin_raw(number)}
            plugin = raw.get(PLUGIN) if isinstance(raw.get(PLUGIN), dict) else {}
            self.metadata[metadata_id] = {
                "id": metadata_id, "number": number,
                "title": behaviour.display_title if behaviour.display_title is not None else plugin.get("title"),
                "actors": [], "tags": [], "poster_urls": ["/api/resources/abc"], "field_sources": {"title": PLUGIN},
                "raw": raw, "updated_at": behaviour.updated_at, "locked_fields": [], "source_urls": [],
                "external_ids": {}}
            task["status"] = "done"
            task["finished_at"] = behaviour.finished_at
            task["result"] = behaviour.result if behaviour.result is not None else {
                "metadata_id": metadata_id,
                "field_sources": behaviour.field_sources if behaviour.field_sources is not None else {"title": PLUGIN,
                                                                                                    "poster_urls": PLUGIN},
                "failed_sites": []}

    # ---------------------------------------------------------------- HTTP
    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                request_line = await reader.readline()
                if not request_line:
                    break
                method, path, _version = request_line.decode("latin-1").strip().split(" ", 2)
                headers: dict[str, str] = {}
                raw_headers: list[str] = []
                while True:
                    line = await reader.readline()
                    if line in (b"\r\n", b"\n", b""):
                        break
                    name, _, value = line.decode("latin-1").partition(":")
                    headers[name.strip().lower()] = value.strip()
                    raw_headers.append(name.strip().lower())
                length = int(headers.get("content-length", "0") or 0)
                body = await reader.readexactly(length) if length else b""
                entry = {"method": method, "path": path, "attempt": headers.get("x-ffcc-attempt"),
                         "header_names": sorted(raw_headers), "cookie": headers.get("cookie"),
                         "authorization": headers.get("authorization"), "body": None, "status": None,
                         "delivered": False, "t": time.monotonic()}
                if body:
                    try:
                        entry["body"] = json.loads(body)
                    except ValueError:
                        entry["body"] = "<non-json>"
                self.ledger.append(entry)
                keep_open = await self._respond(method, path, headers, entry, writer)
                if not keep_open:
                    break
        except (ConnectionError, asyncio.IncompleteReadError, asyncio.CancelledError):
            pass
        finally:
            try:
                writer.close()
            except Exception:
                pass

    def _fault_for(self, method: str, path: str) -> Fault | None:
        """每个匹配的故障都推进自己的计数；返回第一个在本次请求上触发的故障。"""
        chosen = None
        for fault in self.faults:
            if fault.method == method and fault.path_re.fullmatch(path):
                fault.seen += 1
                if fault.seen == fault.nth and chosen is None:
                    fault.fired = True
                    chosen = fault
        return chosen

    async def _write(self, writer, status: int, payload, entry, *, extra_headers=(), raw: bytes | None = None,
                     content_type: str = "application/json") -> None:
        data = raw if raw is not None else json.dumps(payload).encode("utf-8")
        head = [f"HTTP/1.1 {status} X", f"content-type: {content_type}", f"content-length: {len(data)}", *extra_headers]
        writer.write(("\r\n".join(head) + "\r\n\r\n").encode("latin-1") + data)
        await writer.drain()
        entry["status"] = status
        entry["delivered"] = True

    async def _respond(self, method, path, headers, entry, writer) -> bool:
        fault = self._fault_for(method, path)
        if fault is not None:
            action = fault.action
            if action == "stall":
                await asyncio.sleep(fault.arg or 3600)
                return False
            if action == "reset":
                transport = writer.transport
                transport.abort()
                return False
            if action == "close":
                return False
            if action.startswith("status:"):
                await self._write(writer, int(action[7:]), {"detail": "CANARY-HOST-TEXT"}, entry)
                return True
            if action == "badjson":
                await self._write(writer, int(fault.arg or 200), None, entry, raw=b"{not json CANARY-BODY")
                return True
            if action == "toolarge":
                await self._write(writer, 200, None, entry, raw=b'{"x":"' + b"a" * (9 * 1024 * 1024) + b'"}')
                return True
            if action == "deep":
                await self._write(writer, 200, None, entry, raw=b"[" * 40 + b"]" * 40)
                return True
            if action == "redirect":
                await self._write(writer, 302, {}, entry, extra_headers=("location: http://127.0.0.1:1/x",))
                return True
            if action == "dribble":
                data = json.dumps({"paused": False}).encode()
                head = f"HTTP/1.1 200 X\r\ncontent-type: application/json\r\ncontent-length: {len(data)}\r\n"
                for byte in head.encode():
                    writer.write(bytes([byte]))
                    await writer.drain()
                    await asyncio.sleep(fault.arg or 0.2)
                return False
            if action == "body":  # 用指定 JSON 替换真实响应
                await self._write(writer, int(fault.arg[0]), fault.arg[1], entry)
                return True
            if action == "drop_response":  # 宿主处理了请求（例如创建了任务），但响应丢失
                await self._dispatch(method, path, headers, entry)
                return False
            if action == "delay":
                await asyncio.sleep(fault.arg)
        status, payload, extra = await self._dispatch(method, path, headers, entry)
        await self._write(writer, status, payload, entry, extra_headers=extra)
        return True

    async def _dispatch(self, method, path, headers, entry):
        if self.token is not None and headers.get("authorization") != f"Bearer {self.token}":
            return 401, {"detail": "Unauthorized"}, ()
        cookie = (f"set-cookie: amane_token={self.token}; HttpOnly; Path=/",) if self.token else ()
        body = entry["body"]
        if method == "POST" and path == "/api/tasks":
            number = body["number"]
            task = self._create_task(number, self.behaviours.get(number, self.default))
            return 202, self._public(task), cookie
        match = re.fullmatch(r"/api/tasks/(\d+)", path)
        if method == "GET" and match:
            task = self.tasks.get(int(match.group(1)))
            if task is None or task["_behaviour"].final == "vanish":
                return 404, {"detail": "Task not found"}, cookie
            self._advance(task)
            return 200, self._public(task), cookie
        if method == "GET" and path == "/api/tasks/worker":
            return 200, {"paused": self.paused}, cookie
        if method == "POST" and path == "/api/tasks/batch":
            affected = skipped = missing = 0
            for task_id in body.get("task_ids", []):
                task = self.tasks.get(task_id)
                if task is None:
                    missing += 1
                elif task["status"] in ("queued", "running"):
                    task["status"] = "failed"
                    task["error"] = "Cancelled by user"
                    affected += 1
                else:
                    skipped += 1
            return 200, {"affected": affected, "skipped": skipped, "missing": missing, "submitted": 0, "task_ids": []}, cookie
        match = re.fullmatch(r"/api/metadata/(\d+)", path)
        if method == "GET" and match:
            md = self.metadata.get(int(match.group(1)))
            if md is None:
                return 404, {"detail": "Metadata not found"}, cookie
            return 200, {"metadata": md, "files": [{"path": p} for p in self.behaviours.get(md["number"], self.default).metadata_files]}, cookie
        return 404, {"detail": "Not Found"}, cookie
