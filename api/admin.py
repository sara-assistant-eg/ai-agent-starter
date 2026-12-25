"""GET /admin — the operator view of stored conversations.

Protected by its own code, ADMIN_CODE, which is a different environment
variable from the visitor code. The page is not linked from the public chat,
and the visitor code cannot open it. Sessions stay anonymous: the only id is
the random string the browser generated.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import os
import sys
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, quote, urlsplit
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
API = os.path.dirname(os.path.abspath(__file__))
if API not in sys.path:
    sys.path.insert(0, API)

COOKIE = "agent_admin"
CAIRO = ZoneInfo("Africa/Cairo")


def _cairo(value) -> str:
    """Timestamps in the visitor's timezone, not the server's."""
    if value is None:
        return ""
    try:
        if value.tzinfo is None:
            value = value.replace(tzinfo=ZoneInfo("UTC"))
        return value.astimezone(CAIRO).strftime("%Y-%m-%d %H:%M")
    except Exception:  # noqa: BLE001
        return str(value)[:16]


def _cairo_seconds(value) -> str:
    if value is None:
        return ""
    try:
        if value.tzinfo is None:
            value = value.replace(tzinfo=ZoneInfo("UTC"))
        return value.astimezone(CAIRO).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:  # noqa: BLE001
        return str(value)[:19]


def _admin_code() -> str:
    return (os.environ.get("ADMIN_CODE") or "").strip()


def _token(code: str) -> str:
    return hashlib.sha256(("agent-admin-v1|" + code).encode("utf-8")).hexdigest()


def _same(a: str, b: str) -> bool:
    if not a or not b:
        return False
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


STYLE = """
:root{--bg:#0a1622;--card:#102435;--line:#1d4058;--ink:#e8f3f8;--muted:#8fb0c4;--teal:#22c3ae}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 ui-sans-serif,system-ui,"Segoe UI",Tahoma,sans-serif}
header{padding:18px 22px;border-bottom:1px solid var(--line);display:flex;gap:14px;align-items:baseline}
header h1{font-size:17px;margin:0}
header .sub{color:var(--muted);font-size:12.5px}
main{max-width:1000px;margin:0 auto;padding:20px 16px 60px}
table{width:100%;border-collapse:collapse;font-size:13.5px}
th,td{text-align:start;padding:9px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
tr:hover td{background:rgba(34,195,174,.05)}
a{color:var(--teal);text-decoration:none}
a:hover{text-decoration:underline}
.mono{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px;direction:ltr;unicode-bidi:isolate}
.pill{display:inline-block;background:rgba(34,195,174,.12);border:1px solid rgba(34,195,174,.3);
      border-radius:999px;padding:1px 8px;font-size:11.5px;color:#9ff5e8}
.turn{border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin:10px 0;background:var(--card)}
.turn.user{border-color:#2b6f8c}
.turn.assistant{border-color:#1d4058}
.turn .who{font-size:11.5px;color:var(--muted);display:flex;gap:10px;margin-bottom:6px}
.turn .body{white-space:pre-wrap;overflow-wrap:anywhere}
form{display:flex;gap:10px;margin:26px 0}
input[type=password]{flex:1;background:#0d2032;border:1px solid var(--line);color:var(--ink);
      border-radius:10px;padding:11px 13px;font-size:15px;font-family:inherit}
button{background:linear-gradient(140deg,var(--teal),#159d8c);color:#04212a;border:0;border-radius:10px;
      padding:0 18px;font-weight:700;font-family:inherit;font-size:14px;cursor:pointer}
.err{color:#ffd0d0;background:rgba(255,107,107,.12);border:1px solid rgba(255,107,107,.45);
     border-radius:10px;padding:10px 13px;margin:12px 0;font-size:13.5px}
.empty{color:var(--muted);padding:24px 0}
"""


class handler(BaseHTTPRequestHandler):
    server_version = "agent-starter-admin/0.1"

    def log_message(self, fmt: str, *args) -> None:
        return

    # -- helpers ------------------------------------------------------
    def _send_html(self, status: int, body: str, cookie: str | None = None, location: str | None = None) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        if location:
            self.send_header("Location", location)
        self.end_headers()
        self.wfile.write(data)

    def _page(self, title: str, inner: str) -> str:
        return (
            "<!doctype html><html lang=\"ar\" dir=\"rtl\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>{html.escape(title)}</title><style>{STYLE}</style></head><body>"
            f"<header><h1>{html.escape(title)}</h1><span class=\"sub\">محادثات الوكيل المخزّنة</span></header>"
            f"<main>{inner}</main></body></html>"
        )

    def _authed(self) -> bool:
        code = _admin_code()
        if not code:
            return False
        for part in (self.headers.get("cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE and _same(value.strip(), _token(code)):
                return True
        return False

    # -- routes -------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        if not _admin_code():
            self._send_html(404, self._page("admin", "<p class=\"empty\">ADMIN_CODE is not set.</p>"))
            return
        if not self._authed():
            self._send_html(
                401,
                self._page(
                    "admin",
                    "<p class=\"empty\">الدخول بكود الأدمن.</p>"
                    "<form method=\"post\" action=\"/admin\">"
                    "<input type=\"password\" name=\"code\" placeholder=\"كود الأدمن\" autofocus>"
                    "<button type=\"submit\">دخول</button></form>",
                ),
            )
            return

        if urlsplit(self.path).path.rstrip("/").endswith("/export"):
            self._export()
            return

        query = parse_qs(urlsplit(self.path).query)
        session_id = (query.get("session") or [""])[0].strip()
        if session_id:
            self._render_transcript(session_id)
        else:
            self._render_list()

    def do_POST(self) -> None:  # noqa: N802
        try:
            length = int(self.headers.get("content-length") or 0)
        except ValueError:
            length = 0
        body = self.rfile.read(min(length, 4000)).decode("utf-8", "replace") if length else ""
        given = (parse_qs(body).get("code") or [""])[0].strip()
        code = _admin_code()
        if not code or not _same(given, code):
            self._send_html(
                401,
                self._page(
                    "admin",
                    "<div class=\"err\">الكود غلط.</div>"
                    "<form method=\"post\" action=\"/admin\">"
                    "<input type=\"password\" name=\"code\" placeholder=\"كود الأدمن\" autofocus>"
                    "<button type=\"submit\">دخول</button></form>",
                ),
            )
            return
        cookie = f"{COOKIE}={_token(code)}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=43200"
        self._send_html(
            303,
            self._page("admin", "<p class=\"empty\">تم الدخول.</p><p><a href=\"/admin\">المحادثات</a></p>"),
            cookie=cookie,
            location="/admin",
        )

    def _export(self) -> None:
        """Temporary: one page of one table as JSON, for the D1 migration. Read-only."""
        import json

        try:
            import db
        except Exception:  # noqa: BLE001
            self._send_json(500, {"error": "storage module missing"})
            return
        query = parse_qs(urlsplit(self.path).query)
        table = (query.get("table") or [""])[0].strip()
        try:
            limit = int((query.get("limit") or ["500"])[0])
            offset = int((query.get("offset") or ["0"])[0])
        except ValueError:
            self._send_json(400, {"error": "bad limit/offset"})
            return
        page = db.export_page(table, limit, offset)
        if page is None:
            self._send_json(404, {"error": "unknown table or query failed"})
            return
        self._send_json(200, page)

    def _send_json(self, status: int, payload: dict) -> None:
        import json

        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    # -- views --------------------------------------------------------
    def _render_list(self) -> None:
        try:
            import db
        except Exception:  # noqa: BLE001
            self._send_html(500, self._page("admin", "<p class=\"empty\">storage module missing.</p>"))
            return
        if not db.enabled():
            self._send_html(500, self._page("admin", "<p class=\"empty\">DATABASE_URL is not set.</p>"))
            return
        summary = ""
        try:
            stats = db.feedback_summary(8)
        except Exception:  # noqa: BLE001
            stats = {"up": 0, "down": 0, "total": 0, "worst": []}
        if stats["total"]:
            rows = []
            for created, item in stats["worst"]:
                rows.append(
                    "<tr>"
                    f"<td class=\"mono\">{_cairo(created)}</td>"
                    "<td>" + html.escape((item.get('question') or '')[:80]) + "</td>"
                    "<td>" + (html.escape((item.get('comment') or '')[:120]) or '<span class="empty">—</span>') + "</td>"
                    f"<td class=\"mono\">{html.escape(item.get('model') or '')}</td>"
                    f"<td class=\"mono\">{item.get('latency') or 0}s</td>"
                    "</tr>"
                )
            summary = (
                "<h2>التقييم</h2>"
                f"<p><span class=\"pill\">👍 {stats['up']}</span> "
                f"<span class=\"pill\">👎 {stats['down']}</span> "
                f"<span class=\"pill\">المجموع {stats['total']}</span></p>"
                + (
                    "<table><thead><tr><th>الوقت</th><th>السؤال</th><th>التعليق</th>"
                    "<th>الموديل</th><th>الزمن</th></tr></thead><tbody>"
                    + "".join(rows)
                    + "</tbody></table>"
                    if rows
                    else ""
                )
            )
        sessions = db.list_sessions(200)
        if not sessions:
            self._send_html(200, self._page("admin", "<p class=\"empty\">مفيش محادثات لسه.</p>"))
            return
        rows = []
        for item in sessions:
            first = html.escape((item["first_message"] or "").strip().split("\n")[0][:90])
            first_html = first if first else '<span class="empty">—</span>'
            rows.append(
                "<tr>"
                f"<td class=\"mono\"><a href=\"/admin?session={quote(item['id'])}\">{item['id'][:8]}</a></td>"
                f"<td class=\"mono\">{_cairo(item['created_at'])}</td>"
                f"<td class=\"mono\">{_cairo(item['last_seen'])}</td>"
                f"<td><span class=\"pill\">{item['messages']}</span></td>"
                f"<td>{first_html}</td>"
                "</tr>"
            )
        table = (
            "<table><thead><tr><th>session</th><th>أول ظهور</th><th>آخر ظهور</th>"
            "<th>رسائل</th><th>أول سطر</th></tr></thead><tbody>"
            + "".join(rows)
            + "</tbody></table>"
        )
        self._send_html(200, self._page("المحادثات", table))

    def _render_transcript(self, session_id: str) -> None:
        try:
            import db
        except Exception:  # noqa: BLE001
            self._send_html(500, self._page("admin", "<p class=\"empty\">storage module missing.</p>"))
            return
        turns = db.transcript(session_id)
        if not turns:
            self._send_html(200, self._page("محادثة", "<p class=\"empty\">مفيش رسائل للجلسة دي.</p>"))
            return
        blocks = []
        for turn in turns:
            role = turn["role"]
            label = {"user": "الزائر", "assistant": "الوكيل"}.get(role, role)
            meta = turn.get("meta") or {}
            extra = ""
            if meta.get("model"):
                extra = f"<span>{html.escape(str(meta.get('model')))}</span>"
            if meta.get("steps"):
                extra += f"<span>steps {html.escape(str(meta.get('steps')))}</span>"
            blocks.append(
                f"<div class=\"turn {html.escape(role)}\">"
                f"<div class=\"who\"><span>{html.escape(label)}</span>"
                f"<span>{_cairo_seconds(turn['created_at'])}</span>{extra}</div>"
                f"<div class=\"body\">{html.escape(turn['content'])}</div></div>"
            )
        inner = (
            f"<p><a href=\"/admin\">← كل المحادثات</a> <span class=\"mono\">{html.escape(session_id)}</span></p>"
            + "".join(blocks)
        )
        self._send_html(200, self._page("محادثة", inner))
