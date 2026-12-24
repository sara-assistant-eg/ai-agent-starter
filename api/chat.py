"""Serverless web endpoint: POST /api/chat

The web page is a thin shell around the same agent the CLI runs. Nothing in
the loop changes: `build_agent` wires settings -> client -> Agent, and the
Agent does model -> tool -> model. This file only adds:

  * a shared access code, so a public URL cannot be used to spend the key
  * a small per-IP rate limit
  * a JSON envelope the browser can render (answer + the tools that ran)

The provider key lives in an environment variable and never leaves the server.
"""

from __future__ import annotations

import hmac
import json
import os
import queue
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler

from agent_starter.agent import DEFAULT_SYSTEM_PROMPT

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

WEB_SYSTEM_PROMPT = (
    DEFAULT_SYSTEM_PROMPT
    + "\nExtra rules for this web chat:\n"
    "- Reply in 1-3 short lines. No preamble, no repeating the question.\n"
    "- When the question is about a company, a product, a person or anything that has a website, "
    "call fetch_url on the most likely page (or wikipedia_summary) and answer from what the page says. "
    "Never guess and never answer from memory alone.\n"
    "- If wikipedia_summary reports that no article was found, say exactly that: "
    "«ويكيبيديا مافهاش صفحة عن …». Do not turn it into \"I have no information\".\n"
    "- If a capability is genuinely missing, say it in ONE short line and stop. No apology paragraph.\n"
)

MAX_BODY_BYTES = 20_000
MAX_MESSAGE_CHARS = 1_500
WINDOW_SECONDS = 600
MAX_REQUESTS_PER_WINDOW = 30

_HITS: dict[str, list[float]] = {}


def _access_code() -> str:
    return (os.environ.get("ACCESS_CODE") or "").strip()


def _memory_path() -> str:
    # Vercel's filesystem is read-only except /tmp.
    return os.environ.get("MEMORY_PATH") or "/tmp/agent_memory.sqlite3"


def _rate_ok(ip: str) -> bool:
    now = time.time()
    hits = [t for t in _HITS.get(ip, []) if now - t < WINDOW_SECONDS]
    if len(hits) >= MAX_REQUESTS_PER_WINDOW:
        _HITS[ip] = hits
        return False
    hits.append(now)
    _HITS[ip] = hits
    return True


def _same(a: str, b: str) -> bool:
    if not a or not b:
        return False
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


class StreamingTools:
    """Wrap the tool registry so every call is announced as it happens."""

    def __init__(self, inner, emit):
        self._inner = inner
        self._emit = emit

    def schemas(self):
        return self._inner.schemas()

    def names(self):
        return self._inner.names()

    def __contains__(self, name):
        return name in self._inner

    def run(self, name, arguments):
        self._emit({"type": "tool", "name": name, "arguments": arguments})
        output = self._inner.run(name, arguments)
        self._emit({"type": "tool_result", "name": name, "result": str(output)[:300]})
        return output


class handler(BaseHTTPRequestHandler):
    server_version = "agent-starter/0.1"

    # -- plumbing -------------------------------------------------------
    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args) -> None:  # keep the platform log quiet
        return

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Allow", "GET, POST, OPTIONS")
        self.end_headers()

    def _stream(self, message: str, session: str, started: float) -> None:
        """Server-sent events: one message per tool call, then the answer."""
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
        except Exception:
            return

        events: queue.Queue = queue.Queue()

        def emit(event: dict) -> None:
            events.put(event)

        def work() -> None:
            try:
                from agent_starter.agent import AgentError, build_agent
                from agent_starter.config import ConfigError, Settings
                from agent_starter.memory import SQLiteMemory
                from agent_starter.tools import default_registry

                settings = Settings.from_env()
                settings.memory_path = _memory_path()
                registry = StreamingTools(default_registry(), emit)
                agent = build_agent(settings, tools=registry, memory=SQLiteMemory(settings.memory_path))
                agent.system_prompt = WEB_SYSTEM_PROMPT
                result = agent.run(message, session_id=session)
                emit(
                    {
                        "type": "answer",
                        "answer": result.text,
                        "steps": result.steps,
                        "stopped": result.stopped_reason,
                        "model": settings.model,
                        "provider": settings.provider,
                        "seconds": round(time.time() - started, 2),
                    }
                )
            except ConfigError as exc:
                emit({"type": "error", "error": f"إعداد المزوّد ناقص: {exc}"})
            except AgentError as exc:
                emit({"type": "error", "error": f"المزوّد رفض الطلب: {exc}"})
            except Exception as exc:  # noqa: BLE001
                emit({"type": "error", "error": f"{type(exc).__name__}: {exc}"})
            finally:
                events.put(None)

        threading.Thread(target=work, daemon=True).start()

        emit({"type": "start"})
        while True:
            try:
                event = events.get(timeout=45)
            except queue.Empty:
                event = {"type": "error", "error": "السيرفر استنى كتير وماوصلوش رد."}
            if event is None:
                break
            try:
                self.wfile.write(("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8"))
                self.wfile.flush()
            except Exception:
                return
            if event.get("type") == "error":
                break
        try:
            self.wfile.write(b"data: {\"type\": \"end\"}\n\n")
            self.wfile.flush()
        except Exception:
            pass

    def do_GET(self) -> None:  # noqa: N802
        self._send(200, {"ok": True, "service": "ai-agent-starter web"})

    def do_POST(self) -> None:  # noqa: N802
        started = time.time()
        ip = (self.headers.get("x-forwarded-for") or "local").split(",")[0].strip()
        if not _rate_ok(ip):
            self._send(429, {"error": "عدد الرسائل كبير. استنى شوية وجرب تاني."})
            return

        try:
            length = int(self.headers.get("content-length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY_BYTES:
            self._send(400, {"error": "طلب غير صالح."})
            return

        try:
            data = json.loads(self.rfile.read(length).decode("utf-8", "replace"))
        except json.JSONDecodeError:
            self._send(400, {"error": "الطلب مش JSON صالح."})
            return

        code = str(data.get("code") or "").strip()
        message = str(data.get("message") or "").strip()
        session = "".join(c for c in str(data.get("session") or "web") if c.isalnum() or c in "-_")[:40] or "web"

        expected = _access_code()
        if expected and not _same(code, expected):
            self._send(401, {"error": "كود الدخول غلط."})
            return
        if not message:
            self._send(400, {"error": "اكتب سؤال الأول."})
            return
        if len(message) > MAX_MESSAGE_CHARS:
            message = message[:MAX_MESSAGE_CHARS]

        try:
            from agent_starter.agent import AgentError, build_agent
            from agent_starter.config import ConfigError, Settings
            from agent_starter.memory import SQLiteMemory
        except Exception as exc:  # noqa: BLE001
            self._send(500, {"error": f"مشكلة في تحميل كود الوكيل: {type(exc).__name__}: {exc}"})
            return

        if data.get("stream"):
            self._stream(message, session, started)
            return

        try:
            settings = Settings.from_env()
            settings.memory_path = _memory_path()
            agent = build_agent(settings, memory=SQLiteMemory(settings.memory_path))
            agent.system_prompt = WEB_SYSTEM_PROMPT
            result = agent.run(message, session_id=session)
        except ConfigError as exc:
            self._send(500, {"error": f"إعداد المزوّد ناقص على السيرفر: {exc}"})
            return
        except AgentError as exc:
            self._send(502, {"error": f"المزوّد رفض الطلب: {exc}"})
            return
        except Exception as exc:  # noqa: BLE001
            self._send(500, {"error": f"حصل خطأ: {type(exc).__name__}: {exc}"})
            return

        self._send(
            200,
            {
                "answer": result.text,
                "tools": result.tool_calls,
                "steps": result.steps,
                "stopped": result.stopped_reason,
                "provider": settings.provider,
                "model": settings.model,
                "seconds": round(time.time() - started, 2),
            },
        )
