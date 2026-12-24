"""fetch_url: the web tool the agent uses for company and product questions.

No real network here: requests.get and DNS are replaced, so the tests also
prove that a private host is refused before any request is made.
"""

import ipaddress

import requests

from agent_starter import tools as tools_mod
from agent_starter.tools import blocked_url_reason, fetch_url, html_to_text, is_search_url


class FakeResponse:
    def __init__(self, status_code=200, body=b"", headers=None):
        self.status_code = status_code
        self.headers = headers if headers is not None else {"content-type": "text/html; charset=utf-8"}
        self._body = body
        self.closed = False

    def iter_content(self, size):
        for start in range(0, len(self._body), size):
            yield self._body[start : start + size]

    def close(self):
        self.closed = True


def resolve_to(address):
    """A resolver that answers with `address`, but keeps IP literals as they are."""

    def fake_getaddrinfo(host, port, **kwargs):
        try:
            ipaddress.ip_address(host)
            resolved = host
        except ValueError:
            resolved = address
        return [(2, 1, 6, "", (resolved, port))]

    return fake_getaddrinfo


def public_dns(monkeypatch):
    monkeypatch.setattr(tools_mod.socket, "getaddrinfo", resolve_to("93.184.216.34"))


def test_fetch_returns_readable_text_and_final_url(monkeypatch):
    public_dns(monkeypatch)
    page = b"<html><body><h1>Eybtech</h1><p>We build embedded software.</p></body></html>"
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResponse(body=page))

    out = fetch_url("https://eybtech.com")

    assert "Eybtech" in out
    assert "We build embedded software." in out
    assert "<h1>" not in out
    assert "Final URL: https://eybtech.com" in out


def test_fetch_drops_scripts_and_styles(monkeypatch):
    public_dns(monkeypatch)
    page = b"<html><head><style>.a{color:red}</style></head><body><script>alert(1)</script><p>Real words.</p></body></html>"
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResponse(body=page))

    out = fetch_url("https://example.com")

    assert "Real words." in out
    assert "alert(1)" not in out
    assert "color:red" not in out


def test_fetch_collapses_whitespace(monkeypatch):
    public_dns(monkeypatch)
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResponse(body=b"<p>a\n\n   b\t\tc</p>"))

    out = fetch_url("https://example.com")

    assert "a b c" in out


def test_fetch_reports_non_200(monkeypatch):
    public_dns(monkeypatch)
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResponse(status_code=404))

    out = fetch_url("https://example.com/missing")

    assert out.startswith("ERROR:")
    assert "404" in out


def test_fetch_reports_timeout(monkeypatch):
    public_dns(monkeypatch)

    def boom(*args, **kwargs):
        raise requests.Timeout("slow")

    monkeypatch.setattr(requests, "get", boom)

    out = fetch_url("https://example.com")

    assert out.startswith("ERROR:")
    assert "10 seconds" in out


def test_fetch_refuses_private_host_without_requesting_it(monkeypatch):
    monkeypatch.setattr(tools_mod.socket, "getaddrinfo", resolve_to("192.168.1.5"))
    calls = []
    monkeypatch.setattr(requests, "get", lambda *a, **k: calls.append(a) or FakeResponse())

    out = fetch_url("https://internal.example.com")

    assert out.startswith("ERROR:")
    assert "private or reserved" in out
    assert calls == []


def test_fetch_refuses_loopback_by_name(monkeypatch):
    assert blocked_url_reason("http://localhost:8000/admin") is not None
    assert "local host" in fetch_url("http://localhost:8000/admin")


def test_fetch_refuses_link_local_and_ipv6_loopback():
    assert "private or reserved" in blocked_url_reason("http://169.254.169.254/latest/meta-data")
    assert blocked_url_reason("http://[::1]:8080/") is not None


def test_fetch_rejects_non_http_schemes():
    out = fetch_url("ftp://example.com/file")

    assert out.startswith("ERROR:")
    assert "http and https" in out


def test_fetch_refuses_redirect_into_private_range(monkeypatch):
    public_dns(monkeypatch)
    calls = []

    def fake_get(url, *args, **kwargs):
        calls.append(url)
        if len(calls) == 1:
            return FakeResponse(status_code=302, headers={"location": "http://127.0.0.1/secret"})
        return FakeResponse(body=b"<p>should never happen</p>")

    monkeypatch.setattr(requests, "get", fake_get)

    out = fetch_url("https://example.com")

    assert out.startswith("ERROR:")
    assert "private or reserved" in out
    assert len(calls) == 1


def test_fetch_truncates_long_pages(monkeypatch):
    public_dns(monkeypatch)
    body = ("word " * 2000).encode()
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResponse(body=body))

    out = fetch_url("https://example.com", max_chars=200)

    assert "[truncated]" in out
    assert len(out.split("Final URL:")[0]) < 400


def test_html_to_text_keeps_arabic():
    assert html_to_text("<div><p>شركة إيبتك</p></div>").strip() == "شركة إيبتك"


def test_fetch_skips_navigation_and_prefers_main(monkeypatch):
    public_dns(monkeypatch)
    page = (
        b"<html><body>"
        b"<nav>Home Services About Contact</nav>"
        b"<main><h1>Eybtech</h1><p>We build embedded software for factories and hospitals "
        b"across Egypt and the Gulf region.</p></main>"
        b"<footer>Copyright 2026</footer>"
        b"</body></html>"
    )
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResponse(body=page))

    out = fetch_url("https://eybtech.com")

    assert out.startswith("Eybtech")
    assert "Home Services About" not in out
    assert "Copyright" not in out


def test_fetch_drops_navigation_when_there_is_no_main(monkeypatch):
    public_dns(monkeypatch)
    page = b"<html><body><nav>Menu Home Contact</nav><div><p>Body text that matters here.</p></div></body></html>"
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResponse(body=page))

    out = fetch_url("https://example.com")

    assert "Body text that matters here." in out
    assert "Menu Home Contact" not in out


def test_search_engine_urls_are_refused(monkeypatch):
    public_dns(monkeypatch)
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResponse(body=b"<html>x</html>"))

    out = fetch_url("https://www.google.com/search?q=mostafa+naeam")

    assert out.startswith("ERROR:")
    assert "search-engine URL" in out
    assert is_search_url("https://www.google.com/search?q=x")
    assert not is_search_url("https://www.google.com/maps")


def test_blocked_page_is_reported_as_blocked(monkeypatch):
    public_dns(monkeypatch)
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResponse(status_code=403))

    out = fetch_url("https://example.com/private")

    assert "refused the request" in out
    assert "403" in out


def test_almost_empty_page_is_a_failure(monkeypatch):
    public_dns(monkeypatch)
    monkeypatch.setattr(
        requests, "get", lambda *a, **k: FakeResponse(body=b"<html><body><nav>menu</nav></body></html>")
    )

    out = fetch_url("https://example.com/empty")

    assert out.startswith("ERROR:")
    assert "no readable text" in out


def test_bot_check_page_is_reported_as_a_block(monkeypatch):
    public_dns(monkeypatch)
    page = b"<html><body><h1>Just a moment...</h1><p>Checking your browser before accessing.</p></body></html>"
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakeResponse(body=page))

    out = fetch_url("https://example.com/challenge")

    assert out.startswith("ERROR:")
    assert "bot check or a block page" in out
