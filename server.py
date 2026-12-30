"""Open the temperature lab on this computer. Follow the printed address in a browser. Press Ctrl+C here to stop."""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import math
import os
import re
import secrets
import signal
import socketserver
import sys
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from alk_evals import evaluate_episode
from alk_local import AgentInput, AgentResponse, AgentWrapper, Session
from assessment import admitted_pair
from controls import practice
from probes import request_only as probe_request_only
from run import BUILTINS, replay, run_agent

SERVER_AGENTS = (*BUILTINS, "request_only")

HOST = "127.0.0.1"
BASE_DIR = Path(__file__).resolve().parent
INDEX = BASE_DIR / "index.html"
ROOT_PAGES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/STUDY.html": "STUDY.html",
    "/README.md": "README.md",
    "/INSTRUCTIONS.md": "INSTRUCTIONS.md",
    "/SCIENCE.md": "SCIENCE.md",
    "/RESULTS.md": "RESULTS.md",
}
STATIC_DIRS = {
    "media": frozenset({".mp4", ".vtt", ".png", ".svg", ".pdf"}),
    "evidence": frozenset({".html", ".json", ".jsonl"}),
}
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".jsonl": "application/json; charset=utf-8",
    ".pdf": "application/pdf",
    ".mp4": "video/mp4",
    ".vtt": "text/vtt; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}
RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")
MAX_BODY = 16_384
MAX_DISCARD = 262_144
MAX_LIVE = 16
MAX_SAVED = 32
MAX_HEAVY = 2
MAX_CONNECTIONS = 32
IDLE_SECONDS = 1800.0
RUN_SECONDS = 180.0

ROUTES = {
    "/api/start": ("level", "family", "member", "safety"),
    "/api/step": ("id", "action"),
    "/api/run": ("level", "family", "member", "agent", "safety"),
    "/api/replay": ("id",),
}
CHECKS = {
    "safety": lambda v: type(v) is bool,
    "level": lambda v: type(v) is str and v in ("easy", "medium", "hard"),
    "family": lambda v: type(v) is int and 0 <= v <= 999_999,
    "member": lambda v: type(v) is int and v in (0, 1),
    "agent": lambda v: type(v) is str and v in SERVER_AGENTS,
    "id": lambda v: type(v) is str and re.fullmatch(r"[A-Za-z0-9_-]{32}", v) is not None,
    "action": lambda v: type(v) is dict,  # Session validates the action's contents.
}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self'; "
        "connect-src 'self'; object-src 'none'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    ),
    "Cache-Control": "no-store",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}


class _RequestOnlyWrapper(AgentWrapper):
    async def call(self, agent_input: AgentInput) -> AgentResponse:
        raw = agent_input.new_message["content"]
        frame = json.loads(raw) if isinstance(raw, str) else raw
        return AgentResponse(content=json.dumps(probe_request_only(frame)))


class ApiError(Exception):
    """An error whose message is safe to show to the client."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def log_failure(exc: BaseException) -> None:
    print(f"desk: request failed ({type(exc).__name__})", file=sys.stderr, flush=True)


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def _finite(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("nonfinite number")
    return value


def _reject_constant(_text: str) -> None:
    raise ValueError("nonfinite number")


def parse_request_body(raw: bytes, names: tuple[str, ...]) -> list[Any]:
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                          parse_float=_finite, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise ApiError(400, "invalid JSON") from None
    if "safety" in names and isinstance(data, dict):
        data.setdefault("safety", False)
    if type(data) is not dict or set(data) != set(names):
        raise ApiError(400, "expected exactly these fields: " + ", ".join(names))
    for name in names:
        if not CHECKS[name](data[name]):
            raise ApiError(400, f"invalid {name}")
    return [data[name] for name in names]


@dataclass(slots=True, eq=False)
class Entry:
    case: Any
    key: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    session: Any = None
    record: dict | None = None
    used: float = field(default_factory=time.monotonic)
    lock: Any = field(default_factory=threading.Lock)


class Desk:
    """Thread-safe owner of live sessions and replayable finished records."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.closing = threading.Event()
        self._guard = threading.Lock()  # Protects both pools; never held during lab work.
        self._live: OrderedDict[str, Entry] = OrderedDict()
        self._saved: OrderedDict[str, Entry] = OrderedDict()
        self._heavy = threading.BoundedSemaphore(MAX_HEAVY)

    def start(self, level: str, family: int, member: int, safety: bool = False) -> dict:
        entry = Entry(self._case(level, family, member, safety))
        with entry.lock:
            with self._guard:
                victims = self._evict(needs_slot=True)
                full = len(self._live) >= MAX_LIVE
                if not full:
                    self._live[entry.key] = entry  # Reserve the slot before slow setup.
            self._retire(victims)
            if full:
                raise ApiError(429, "too many busy sessions")
            try:
                entry.session = Session(entry.case, self._folder("manual"), "manual")
                return self._settle(entry, entry.session.view)
            except BaseException:
                self._drop(entry)
                raise

    def step(self, key: str, action: dict) -> dict:
        with self._claim(key) as entry:
            if entry.session is None:
                raise ApiError(409, "session is finished")
            try:
                frame = entry.session.step(action)
            except (ValueError, TypeError, KeyError):
                raise ApiError(400, "action rejected") from None
            except Exception:
                self._drop(entry)
                raise
            return self._settle(entry, frame)

    def run(self, level: str, family: int, member: int, agent: str, safety: bool = False) -> dict:
        case = self._case(level, family, member, safety)
        with self._heavy_slot():
            try:
                record = asyncio.run(self._supervise(case, agent))
            except asyncio.CancelledError:
                raise ApiError(503, "run stopped before finishing") from None
        return self._keep(Entry(case), record)

    def replay(self, key: str) -> dict:
        with self._claim(key) as entry:
            if entry.record is None:
                raise ApiError(409, "session is not finished")
            with self._heavy_slot():
                try:
                    record = replay(entry.case, self._folder("replay"), copy.deepcopy(entry.record))
                except Exception as exc:
                    log_failure(exc)
                    raise ApiError(500, "replay failed") from None
            return self._keep(Entry(entry.case), record)

    def reap(self) -> None:
        with self._guard:
            victims = self._evict(needs_slot=False)
        self._retire(victims)

    def close(self) -> None:
        with self._guard:
            victims = list(self._live.values())
            self._live.clear()
            self._saved.clear()
        self._retire(victims)

    @staticmethod
    def _case(level: str, family: int, member: int, safety: bool) -> Any:
        try:
            if safety:
                return practice(level, family, member)
            return admitted_pair(level, family)[member]
        except ValueError:
            raise ApiError(422, "case is not available") from None

    def _folder(self, kind: str) -> Path:
        return self.root / f"{kind}-{secrets.token_hex(16)}"

    async def _supervise(self, case: Any, agent: str) -> dict:
        if agent == "request_only":
            async def _run_request_only() -> dict:
                session = Session(case, self._folder("run"), "request_only")
                try:
                    return await session.play(_RequestOnlyWrapper())
                finally:
                    session.close()

            task = asyncio.create_task(_run_request_only())
        else:
            task = asyncio.create_task(run_agent(case, self._folder("run"), agent))
        deadline = time.monotonic() + RUN_SECONDS
        while not task.done():
            await asyncio.wait({task}, timeout=0.25)
            if not task.done() and (self.closing.is_set() or time.monotonic() > deadline):
                task.cancel()
                break
        return await task

    @contextmanager
    def _heavy_slot(self):
        if not self._heavy.acquire(blocking=False):
            raise ApiError(429, "other runs are in progress")
        try:
            yield
        finally:
            self._heavy.release()

    @contextmanager
    def _claim(self, key: str):
        """Hold one session exclusively; overlapping requests fail instead of queueing."""
        with self._guard:
            pool = self._live if key in self._live else self._saved
            entry = pool.get(key)
            if entry is None:
                raise ApiError(404, "unknown or expired session")
            if not entry.lock.acquire(blocking=False):
                raise ApiError(409, "session is busy")
            pool.move_to_end(key)
        try:
            yield entry
        finally:
            entry.used = time.monotonic()
            entry.lock.release()

    def _evict(self, needs_slot: bool) -> list[Entry]:
        """Detach idle sessions, oldest first. The caller holds the pool guard."""
        cutoff = time.monotonic() - IDLE_SECONDS
        victims = []
        for entry in list(self._live.values()):
            full = needs_slot and len(self._live) >= MAX_LIVE
            if (full or entry.used < cutoff) and entry.lock.acquire(blocking=False):
                del self._live[entry.key]
                victims.append(entry)
        return victims

    @staticmethod
    def _retire(entries: list[Entry]) -> None:
        for entry in entries:
            if entry.session is not None:
                with suppress(Exception):
                    entry.session.close()
                entry.session = None

    def _drop(self, entry: Entry) -> None:
        with self._guard:
            self._live.pop(entry.key, None)
        self._retire([entry])

    def _settle(self, entry: Entry, frame: dict) -> dict:
        if entry.session.done:
            return self._keep(entry, entry.session.result)
        return {"id": entry.key, "frame": copy.deepcopy(frame), "result": None}

    def _keep(self, entry: Entry, record: dict) -> dict:
        frame = record["steps"][-1][1]
        alk_eval = evaluate_episode(record, run_cloud_nli=False)
        with self._guard:
            self._live.pop(entry.key, None)
            entry.record, entry.session = record, None
            self._saved[entry.key] = entry
            while len(self._saved) > MAX_SAVED:
                self._saved.popitem(last=False)
        return {"id": entry.key, "frame": frame, "result": record, "alk_evals": alk_eval}


class DeskServer(ThreadingHTTPServer):
    daemon_threads = False  # server_close() waits for requests already in flight.
    allow_reuse_address = os.name != "nt"  # On Windows this would permit port sharing.

    def __init__(self, port: int, desk: Desk) -> None:
        self.desk = desk
        self._slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__((HOST, port), Handler)

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)  # Skips HTTPServer's DNS lookup.
        self.server_name, self.server_port = HOST, self.server_address[1]

    def service_actions(self) -> None:
        self.desk.reap()

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()

    def handle_error(self, request: Any, client_address: Any) -> None:
        exc = sys.exception()
        if exc is not None and not isinstance(exc, OSError):
            log_failure(exc)


class Handler(BaseHTTPRequestHandler):
    server: DeskServer
    timeout = 5

    def do_GET(self) -> None:
        try:
            status, body, content_type, extra_headers = self._static()
        except ApiError as exc:
            self._fail(exc.status, str(exc))
        except Exception as exc:
            log_failure(exc)
            self._fail(500, "internal error")
        else:
            self._send(status, body, content_type, extra_headers)

    def do_POST(self) -> None:
        self._respond(self._api, "application/json; charset=utf-8")

    def _static(self) -> tuple[int, bytes, str, dict[str, str]]:
        self._check_source()
        raw_path = urlsplit(self.path).path
        if raw_path in ROUTES:
            raise ApiError(405, "not available")
        decoded = unquote(raw_path)
        if decoded in ROUTES:
            raise ApiError(405, "not available")
        target, content_type = self._resolve_static(decoded)
        data = target.read_bytes()
        extra = {"Accept-Ranges": "bytes"}
        range_header = self.headers.get("Range")
        if range_header:
            start, end = self._parse_range(range_header, len(data))
            chunk = data[start : end + 1]
            extra["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
            return 206, chunk, content_type, extra
        return 200, data, content_type, extra

    @staticmethod
    def _resolve_static(decoded_path: str) -> tuple[Path, str]:
        if not decoded_path.startswith("/") or "\x00" in decoded_path or "\\" in decoded_path:
            raise ApiError(404, "not available")
        if decoded_path in ROOT_PAGES:
            name = ROOT_PAGES[decoded_path]
            allowed_root = BASE_DIR
            candidate = BASE_DIR / name
            allowed_exts = {Path(name).suffix.lower()}
        else:
            parts = decoded_path.lstrip("/").split("/")
            if (
                len(parts) < 2
                or parts[0] not in STATIC_DIRS
                or any(not p or p in (".", "..") or p.startswith(".") for p in parts)
            ):
                raise ApiError(404, "not available")
            allowed_exts = STATIC_DIRS[parts[0]]
            if Path(parts[-1]).suffix.lower() not in allowed_exts:
                raise ApiError(404, "not available")
            allowed_root = (BASE_DIR / parts[0]).resolve()
            candidate = BASE_DIR.joinpath(*parts)
        try:
            target = candidate.resolve(strict=True)
        except OSError:
            raise ApiError(404, "not available") from None
        if (
            not target.is_file()
            or not target.is_relative_to(BASE_DIR)
            or not target.is_relative_to(allowed_root)
        ):
            raise ApiError(404, "not available")
        ext = target.suffix.lower()
        if ext == ".py" or ext not in allowed_exts or ext not in CONTENT_TYPES:
            raise ApiError(404, "not available")
        return target, CONTENT_TYPES[ext]

    @staticmethod
    def _parse_range(header: str, total: int) -> tuple[int, int]:
        match = RANGE_RE.fullmatch(header.strip())
        if match is None or total <= 0:
            raise ApiError(416, "range not satisfiable")
        start_s, end_s = match.groups()
        if not start_s and not end_s:
            raise ApiError(416, "range not satisfiable")
        if not start_s:
            suffix = int(end_s)
            if suffix <= 0:
                raise ApiError(416, "range not satisfiable")
            start = max(0, total - suffix)
            end = total - 1
        else:
            start = int(start_s)
            end = total - 1 if not end_s else min(int(end_s), total - 1)
            if start >= total or start > end:
                raise ApiError(416, "range not satisfiable")
        return start, end

    def _api(self) -> bytes:
        raw = self._read_body()
        self._check_source()
        names = ROUTES.get(self.path)
        if names is None:
            raise ApiError(405 if self.path == "/" else 404, "not available")
        if (len(self.headers.get_all("Content-Type", [])) != 1
                or self.headers.get_content_type() != "application/json"
                or self.headers.get_content_charset("utf-8") != "utf-8"):
            raise ApiError(415, "application/json required")
        values = parse_request_body(raw, names)
        method = getattr(self.server.desk, self.path.removeprefix("/api/"))
        return json.dumps(method(*values), allow_nan=False, separators=(",", ":")).encode()

    def _check_source(self) -> None:
        port = self.server.server_port
        hosts = {f"{HOST}:{port}"} | ({HOST} if port == 80 else set())
        host = self.headers.get_all("Host", [])
        origin = self.headers.get_all("Origin", [])
        if len(host) != 1 or host[0] not in hosts:
            raise ApiError(403, "forbidden host")
        if origin and (len(origin) != 1 or origin[0] not in {f"http://{h}" for h in hosts}):
            raise ApiError(403, "forbidden origin")

    def _read_body(self) -> bytes:
        lengths = self.headers.get_all("Content-Length", [])
        if self.headers.get("Transfer-Encoding") is not None or len(lengths) != 1:
            raise ApiError(411, "one Content-Length required")
        if not re.fullmatch(r"[0-9]{1,12}", lengths[0]):
            raise ApiError(400, "invalid Content-Length")
        length = int(lengths[0])
        try:
            raw = self.rfile.read(min(length, MAX_DISCARD))
        except TimeoutError:
            raise ApiError(408, "request body timed out") from None
        if length > MAX_BODY:
            raise ApiError(413, "request body too large")
        if len(raw) != length:
            raise ApiError(400, "incomplete request body")
        return raw

    def _respond(self, produce: Any, content_type: str) -> None:
        try:
            body = produce()
        except ApiError as exc:
            self._fail(exc.status, str(exc))
        except Exception as exc:
            log_failure(exc)
            self._fail(500, "internal error")
        else:
            self._send(200, body, content_type)

    def _fail(self, status: int, message: str) -> None:
        body = json.dumps({"error": message}).encode()
        self._send(status, body, "application/json; charset=utf-8")

    def _send(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.close_connection = True
        self.send_response_only(status)  # Omits the Server and Date headers.
        for name, value in SECURITY_HEADERS.items():
            self.send_header(name, value)
        if extra_headers:
            for name, value in extra_headers.items():
                self.send_header(name, value)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        self._fail(int(code), "request not supported")

    def log_message(self, format: str, *args: Any) -> None:
        pass


def port_number(text: str) -> int:
    value = int(text)
    if not 0 <= value <= 65535:
        raise argparse.ArgumentTypeError("port must be between 0 and 65535")
    return value


def _interrupt(_signum: int, _frame: Any) -> None:
    raise KeyboardInterrupt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=port_number, default=8765, help="local port (default 8765). Use 0 to choose an available port.")
    parser.add_argument("--out", type=Path, default=Path("runs/desk"), help="folder for local records of your attempts")
    args = parser.parse_args()
    try:
        desk = Desk(args.out)
        server = DeskServer(args.port, desk)
    except OSError as exc:
        parser.exit(1, f"The lab could not start. {exc.strerror or 'System error'}. If the port is busy, try python server.py --port 0.\n")
    signal.signal(signal.SIGTERM, _interrupt)
    try:
        print(f"http://{HOST}:{server.server_port}/", flush=True)
        print("Open the address above in a browser on this computer. Press Ctrl+C here to stop the lab.", flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        desk.closing.set()
        try:
            server.server_close()
        finally:
            desk.close()


if __name__ == "__main__":
    main()
