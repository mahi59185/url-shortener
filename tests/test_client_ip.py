from starlette.requests import Request

from app.services.client_ip import get_client_ip


def _request(peer_ip: str | None, forwarded_for: str | None = None) -> Request:
    headers = []
    if forwarded_for is not None:
        headers.append((b"x-forwarded-for", forwarded_for.encode("ascii")))
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": headers,
        "client": (peer_ip, 12345) if peer_ip is not None else None,
        "server": ("testserver", 80),
        "scheme": "http",
        "query_string": b"",
    }
    return Request(scope)


def test_untrusted_peer_cannot_spoof_forwarded_for(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IP", "172.30.0.2")

    client_ip = get_client_ip(_request("198.51.100.10", "203.0.113.99"))

    assert client_ip == "198.51.100.10"


def test_trusted_proxy_forwarded_for_is_used(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IP", "172.30.0.2")

    client_ip = get_client_ip(_request("172.30.0.2", "203.0.113.24"))

    assert client_ip == "203.0.113.24"


def test_malformed_forwarded_for_falls_back_to_trusted_proxy_peer(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IP", "172.30.0.2")

    client_ip = get_client_ip(_request("172.30.0.2", "203.0.113.24, 198.51.100.10"))

    assert client_ip == "172.30.0.2"


def test_unconfigured_proxy_ignores_forwarded_for(monkeypatch) -> None:
    monkeypatch.delenv("TRUSTED_PROXY_IP", raising=False)

    client_ip = get_client_ip(_request("198.51.100.10", "203.0.113.99"))

    assert client_ip == "198.51.100.10"
