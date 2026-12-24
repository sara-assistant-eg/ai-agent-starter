"""page_image: the picture a page offers, used when someone asks for a photo of a site."""

import requests

from agent_starter import tools as tools_mod
from agent_starter.tools import page_image


class FakePage:
    def __init__(self, body, status_code=200, headers=None):
        self.status_code = status_code
        self.headers = headers if headers is not None else {"content-type": "text/html; charset=utf-8"}
        self._body = body.encode() if isinstance(body, str) else body

    def iter_content(self, size):
        for start in range(0, len(self._body), size):
            yield self._body[start : start + size]

    def close(self):
        pass


class FakeHead:
    def __init__(self, kind="image/png", length="120000"):
        self.headers = {"content-type": kind, "content-length": length}


def public_dns(monkeypatch):
    def fake_getaddrinfo(host, port, **kwargs):
        return [(2, 1, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr(tools_mod.socket, "getaddrinfo", fake_getaddrinfo)


def serve(monkeypatch, html):
    public_dns(monkeypatch)
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakePage(html))
    monkeypatch.setattr(requests, "head", lambda *a, **k: FakeHead())


def test_og_image_wins(monkeypatch):
    serve(monkeypatch, '<html><head><meta property="og:image" content="https://cdn.example.com/hero.png">'
                       '<meta name="twitter:image" content="https://cdn.example.com/tw.png"></head></html>')

    assert page_image("https://example.com") == "IMAGE: https://cdn.example.com/hero.png"


def test_twitter_image_is_the_fallback(monkeypatch):
    serve(monkeypatch, '<html><head><meta name="twitter:image" content="https://cdn.example.com/tw.png">'
                       '</head></html>')

    assert page_image("https://example.com") == "IMAGE: https://cdn.example.com/tw.png"


def test_largest_img_is_used_and_logos_are_skipped(monkeypatch):
    serve(monkeypatch, '<html><body>'
                       '<img src="/img/logo.svg" width="300" height="300">'
                       '<img src="/img/small.png" width="120" height="120">'
                       '<img src="/img/big.jpg" width="1200" height="800">'
                       '</body></html>')

    assert page_image("https://example.com") == "IMAGE: https://example.com/img/big.jpg"


def test_relative_image_is_resolved(monkeypatch):
    serve(monkeypatch, '<meta property="og:image" content="/img/og.png">')

    assert page_image("https://example.com/ar") == "IMAGE: https://example.com/img/og.png"


def test_http_image_is_upgraded_to_https(monkeypatch):
    serve(monkeypatch, '<meta property="og:image" content="http://example.com/img/og.png">')

    assert page_image("https://example.com") == "IMAGE: https://example.com/img/og.png"


def test_page_without_an_image_says_so_in_one_line(monkeypatch):
    serve(monkeypatch, "<html><body><p>just words</p></body></html>")

    out = page_image("https://example.com")

    assert out.startswith("ERROR:")
    assert "no usable image" in out
    assert len(out) < 90


def test_an_image_that_is_not_an_image_is_refused(monkeypatch):
    public_dns(monkeypatch)
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakePage('<meta property="og:image" content="/x.png">'))
    monkeypatch.setattr(requests, "head", lambda *a, **k: FakeHead(kind="text/html"))

    out = page_image("https://example.com")

    assert out.startswith("ERROR:")
    assert "not an image" in out


def test_an_oversized_image_is_refused(monkeypatch):
    public_dns(monkeypatch)
    monkeypatch.setattr(requests, "get", lambda *a, **k: FakePage('<meta property="og:image" content="/x.png">'))
    monkeypatch.setattr(requests, "head", lambda *a, **k: FakeHead(length=str(9_000_000)))

    out = page_image("https://example.com")

    assert out.startswith("ERROR:")
    assert "too large" in out
