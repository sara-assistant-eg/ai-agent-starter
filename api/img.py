"""GET /api/img?u=<url> — the picture, served from our own origin.

Sites often refuse an image request that carries another site's referer, so the
browser shows a broken box even though the URL is valid. page_image hands the
browser this endpoint instead, and the bytes are fetched here behind the same
SSRF guard the tools use.
"""

from __future__ import annotations

import os
import sys
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urljoin, urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

MAX_IMAGE_BYTES = 3_000_000
TIMEOUT = 10
MAX_HOPS = 4
REDIRECTS = {301, 302, 303, 307, 308}


def refuse_reason(url: str) -> str | None:
    """None when this URL may be proxied, otherwise a short reason."""
    if not url:
        return "no url"
    parts = urlsplit(url)
    if parts.scheme != "https":
        return "only https images are proxied"
    from agent_starter.tools import blocked_url_reason

    return blocked_url_reason(url)


class handler(BaseHTTPRequestHandler):
    server_version = "agent-starter-img/0.1"

    def log_message(self, fmt: str, *args) -> None:  # keep the platform log quiet
        return

    def _fail(self, status: int, message: str) -> None:
        body = message.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        raw = (parse_qs(urlsplit(self.path).query).get("u") or [""])[0].strip()
        if not raw:
            self._fail(400, "missing u")
            return
        try:
            import requests

            from agent_starter.tools import FETCH_USER_AGENT
        except Exception:  # noqa: BLE001
            self._fail(500, "not configured")
            return

        current = raw
        ctype = ""
        body = b""
        for _hop in range(MAX_HOPS + 1):
            reason = refuse_reason(current)
            if reason:
                self._fail(403, reason)
                return
            try:
                response = requests.get(
                    current,
                    headers={"User-Agent": FETCH_USER_AGENT, "Accept": "image/*,*/*;q=0.8"},
                    timeout=TIMEOUT,
                    allow_redirects=False,
                    stream=True,
                )
            except Exception:  # noqa: BLE001
                self._fail(502, "upstream error")
                return
            with response:
                status = response.status_code
                location = response.headers.get("location") or ""
                if status in REDIRECTS and location:
                    current = urljoin(current, location)
                    continue
                if status != 200:
                    self._fail(404, "not available")
                    return
                ctype = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
                if not ctype.startswith("image/"):
                    self._fail(415, "not an image")
                    return
                data = bytearray()
                try:
                    for chunk in response.iter_content(16384):
                        data.extend(chunk)
                        if len(data) > MAX_IMAGE_BYTES:
                            self._fail(413, "too large")
                            return
                except Exception:  # noqa: BLE001
                    self._fail(502, "upstream error")
                    return
                body = bytes(data)
                break
        else:
            self._fail(502, "too many redirects")
            return

        if not body:
            self._fail(404, "empty")
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=3600")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)
