"""The image proxy in api/img.py: only public https images, nothing else."""

import ipaddress

from agent_starter import tools as tools_mod
from api.img import refuse_reason


def resolve_to(address):
    def fake_getaddrinfo(host, port, **kwargs):
        try:
            ipaddress.ip_address(host)
            resolved = host
        except ValueError:
            resolved = address
        return [(2, 1, 6, "", (resolved, port))]

    return fake_getaddrinfo


def test_https_image_on_a_public_host_is_allowed(monkeypatch):
    monkeypatch.setattr(tools_mod.socket, "getaddrinfo", resolve_to("93.184.216.34"))
    assert refuse_reason("https://eybtech.com/img/og-image.png?v=1.6.9") is None


def test_plain_http_is_refused():
    assert refuse_reason("http://eybtech.com/img/x.png") == "only https images are proxied"


def test_empty_url_is_refused():
    assert refuse_reason("") == "no url"


def test_localhost_and_private_addresses_are_refused(monkeypatch):
    monkeypatch.setattr(tools_mod.socket, "getaddrinfo", resolve_to("127.0.0.1"))
    assert "local host name" in (refuse_reason("https://localhost/x.png") or "")
    assert refuse_reason("https://127.0.0.1/x.png")
    monkeypatch.setattr(tools_mod.socket, "getaddrinfo", resolve_to("10.0.0.5"))
    assert "private or reserved" in (refuse_reason("https://internal.example/x.png") or "")


def test_file_and_data_schemes_are_refused():
    assert refuse_reason("file:///etc/passwd")
    assert refuse_reason("data:image/png;base64,AAAA")
