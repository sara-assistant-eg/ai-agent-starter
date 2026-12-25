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
    "- Keep every answer under 240 characters. When the user asks for a specific number of lines (\"سطرين\", \"in two lines\") use exactly that many short lines and nothing else. Hard length limit: 3 short lines maximum, and when the user asks for a specific number of lines (\"سطرين\", \"in two lines\") give exactly that many and nothing more. No preamble, no repeating the question.\n"
    "- When the question is about a company, a product, a person or anything that has a website, "
    "call fetch_url on the most likely page (or wikipedia_summary) and answer from what the page says. "
    "Never guess and never answer from memory alone.\n"
    "- If wikipedia_summary reports that no article was found, say exactly that: "
    "«ويكيبيديا مافهاش صفحة عن …». Do not turn it into \"I have no information\".\n"
    "- If the user asks for a picture, photo or screenshot of a site, call page_image and then say in "
    "one short line that the picture is below. Never answer that you cannot send images.\n"
    "- The earlier turns of this conversation are above. When the user says «اعرضها هنا», «ورّيني الصورة», "
    "«تاني» or refers back to something already discussed, use that earlier turn: call page_image again with "
    "the same URL instead of asking which site they mean. Never ask the user to repeat a URL they already gave.\n"
    "- Never print an image URL or a link as text. The interface shows the picture itself.\n"
    "- Keep brackets balanced: every ( opens and closes once, and keep lists inside brackets simple.\n"
    "- If a capability is genuinely missing, say it in ONE short line and stop. No apology paragraph.\n"
    "- OWNER PROFILE — public facts only. Invent nothing beyond it.\n"
    "  قبل أي إجابة عن مصطفى أو عن الوكيل ده، لازم تنادي fetch_url على {BASE}/llms.txt (ده المصدر الرسمي)، "
    "وقول في أول الإجابة إنك قريت الملف من الموقع. لو الطلب فشل، جاوب من الحقائق اللي تحت وقول إنك اعتمدت "
    "على معلوماتك.\n"
    "  الاسم: مصطفى نعيم (Mostafa Naeam)، ويُكتب كذلك Mostafa Abdelnaeam. هو اللي بنى الوكيل ده.\n"
    "  الدور: مطوّر MEAN Stack بتركيز على الواجهات (frontend) ومدرّب تقني.\n"
    "  المكان: أسوان، مصر.\n"
    "  شغله: بيبني تطبيقات ويب من الأول للآخر — React وNext.js في الواجهة، Node.js مع MongoDB أو Supabase "
    "في الخلف — وبيعلّم ويدرّب ناس على البرمجة.\n"
    "  مشروعه الأساسي: Code Journey Platform، منظومة تعليم تقني عربية أولاً.\n"
    "  مشاريع تانية: Najat (تطبيق لتنظيم الحياة)، Maktabti (مكتبة شخصية بقارئ داخل المتصفح)، Deen Journal، "
    "LifeCode، وموقع البورتفوليو الشخصي.\n"
    "  المهارات: React، JavaScript الحديث/ES6، Next.js، Node.js، MongoDB، Supabase، Tailwind CSS.\n"
    "  اللينكات: https://mostafa-naeam.vercel.app و https://github.com/mostafanaeam و "
    "https://www.linkedin.com/in/mostafa-naeam\n"
    "  لو الـ llms.txt فشل، جرّب https://github.com/mostafanaeam، ولو فشل برضه جاوب من الحقائق دي.\n"
    "  لو سألوك «مين اللي عملك؟» أو «مين مصطفى نعيم؟» أو «بيشتغل إيه؟» جاوب من الكلام ده في ٢-٣ سطور "
    "بصيغة الغائب («الوكيل ده بناه مصطفى نعيم…»)، متقولش «أنا مصطفى». ممكن تستخدم fetch_url على البورتفوليو "
    "أو GitHub لتفاصيل أكتر — البورتفوليو موقع JavaScript فممكن ميجيبش كلام، وقتها استخدم GitHub. "
    "ممنوع تخترع وظايف أو شركات أو تواريخ أو إنجازات مش مكتوبة فوق.\n"
    "- متقولش إنك عملت حاجة ما عملتهاش. مفيش عندك أداة لفيسبوك ولا إنستجرام ولا X ولا لينكدإن، "
    "فمتقولش «بحثت على فيسبوك» ولا «مفيش صفحة على فيسبوك». قول اللي عملته فعلاً في سطر واحد: "
    "«بحثت في ويكيبيديا وجلبت الموقع، مفيش حاجة عن الاسم ده».\n"
    "- لو السؤال كان «ولا من الفيس؟» أو «شوفه على فيسبوك»، رد في سطر واحد: «مفيش عندي أداة لفيسبوك، "
    "فمش قادر أدور هناك». نفس القاعدة لأي منصة مالكش أداة ليها.\n"
    "- نتيجة أداة بتبدأ بـ ERROR معناها إن المحاولة فشلت: قول كده بصراحة في سطر واحد («الموقع رفض الطلب» "
    "أو «الصفحة مش موجودة»). متستخدمش رابط بحث جوجل أو بينج كأنه بحث، ومتبنيش إجابة على صفحة فشل تحميلها.\n"
)

MAX_BODY_BYTES = 20_000
MAX_MESSAGE_CHARS = 1_500
WINDOW_SECONDS = 600
MAX_REQUESTS_PER_WINDOW = 30

_HITS: dict[str, list[float]] = {}


EMPTY_ANSWER = "مقدرتش أطلع إجابة واضحة للسؤال ده. جرّب تسأله بطريقة تانية."
STEP_ANSWER = "وصلت لحد الأدوات المسموح بيه قبل ما ألاقي إجابة. جرّب سؤال أضيق."
BUSY_MESSAGE = "الخدمة مزحومة دلوقتي، جرّب تاني بعد دقيقة."
GENERIC_MESSAGE = "حصلت مشكلة مؤقتة، جرّب تاني."


def _answer_text(result) -> str:
    """Never hand the browser an empty assistant turn."""
    text = (getattr(result, "text", "") or "").strip()
    if text:
        return text
    if getattr(result, "stopped_reason", "") == "max_steps":
        return STEP_ANSWER
    return EMPTY_ANSWER


def _clean_error(exc: BaseException) -> str:
    """One short Arabic line for the user; the provider's own text stays in the log."""
    text = str(exc).lower()
    busy = ("429", "rate limit", "rate_limit", "quota", "too many requests", "over capacity")
    return BUSY_MESSAGE if any(marker in text for marker in busy) else GENERIC_MESSAGE


def _log_error(where: str, exc: BaseException) -> None:
    print(f"[chat] {where}: {type(exc).__name__}: {exc}", file=sys.stderr)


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


def _history_of(data: dict) -> list[dict]:
    """The browser replays its own transcript; keep only plain user/assistant text."""
    raw = data.get("history")
    if not isinstance(raw, list):
        return []
    turns: list[dict] = []
    for item in raw[-12:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            continue
        content = content.strip()
        if content:
            turns.append({"role": role, "content": content[:1200]})
    return turns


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



def _system_prompt(base: str) -> str:
    """The prompt names this deployment's own address, so llms.txt resolves on any domain."""
    return WEB_SYSTEM_PROMPT.replace("{BASE}", base.rstrip("/"))


def _make_agent(settings, tools=None, base: str = "https://sara-ai-agent.vercel.app"):
    from agent_starter.agent import build_agent
    from agent_starter.memory import SQLiteMemory

    agent = build_agent(settings, tools=tools, memory=SQLiteMemory(settings.memory_path))
    agent.system_prompt = _system_prompt(base)
    return agent


def _model_chain(settings) -> list[str]:
    """The configured model first, then every MODEL_FALLBACK entry (comma separated)."""
    chain = [settings.model]
    for name in (os.environ.get("MODEL_FALLBACK") or "").split(","):
        name = name.strip()
        if name and name not in chain:
            chain.append(name)
    return chain


def _run_agent(settings, message: str, session: str, tools=None, history=None, base=""):
    """Run the agent, moving to the next model when one refuses (daily cap, outage).

    Groq's free tier caps requests per model per day, so the second model is
    what keeps the demo alive when the first one hits its cap. Each failure is
    logged for us; the visitor only ever sees one short Arabic line.
    """
    from agent_starter.agent import AgentError

    last: BaseException | None = None
    for name in _model_chain(settings):
        settings.model = name
        try:
            return _make_agent(settings, tools, base).run(message, session_id=session, history=history), name
        except AgentError as exc:
            last = exc
            _log_error(f"model {name}", exc)
    raise last if last is not None else AgentError("no model configured")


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

    def _stream(self, message: str, session: str, started: float, history=None, base="") -> None:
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
                from agent_starter.agent import AgentError
                from agent_starter.config import ConfigError, Settings
                from agent_starter.tools import default_registry

                settings = Settings.from_env()
                settings.memory_path = _memory_path()
                registry = StreamingTools(default_registry(), emit)
                result, model_used = _run_agent(
                    settings, message, session, tools=registry, history=history, base=base
                )
                emit(
                    {
                        "type": "answer",
                        "answer": _answer_text(result),
                        "steps": result.steps,
                        "stopped": result.stopped_reason,
                        "model": model_used,
                        "provider": settings.provider,
                        "seconds": round(time.time() - started, 2),
                    }
                )
            except ConfigError as exc:
                _log_error("config", exc)
                emit({"type": "error", "error": GENERIC_MESSAGE})
            except AgentError as exc:
                _log_error("provider", exc)
                emit({"type": "error", "error": _clean_error(exc)})
            except Exception as exc:  # noqa: BLE001
                _log_error("unexpected", exc)
                emit({"type": "error", "error": GENERIC_MESSAGE})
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
            from agent_starter.agent import AgentError
            from agent_starter.config import ConfigError, Settings
        except Exception as exc:  # noqa: BLE001
            _log_error("import", exc)
            self._send(500, {"error": GENERIC_MESSAGE})
            return

        history = _history_of(data)
        base = "https://" + (self.headers.get("host") or "sara-ai-agent.vercel.app")

        if data.get("stream"):
            self._stream(message, session, started, history=history, base=base)
            return

        try:
            settings = Settings.from_env()
            settings.memory_path = _memory_path()
            result, model_used = _run_agent(settings, message, session, history=history, base=base)
        except ConfigError as exc:
            _log_error("config", exc)
            self._send(500, {"error": GENERIC_MESSAGE})
            return
        except AgentError as exc:
            _log_error("provider", exc)
            self._send(502, {"error": _clean_error(exc)})
            return
        except Exception as exc:  # noqa: BLE001
            _log_error("unexpected", exc)
            self._send(500, {"error": GENERIC_MESSAGE})
            return

        self._send(
            200,
            {
                "answer": _answer_text(result),
                "tools": result.tool_calls,
                "steps": result.steps,
                "stopped": result.stopped_reason,
                "provider": settings.provider,
                "model": model_used,
                "seconds": round(time.time() - started, 2),
            },
        )
