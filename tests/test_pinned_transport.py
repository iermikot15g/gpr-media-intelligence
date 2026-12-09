
import socket

import httpcore
import pytest

from app.pinned_transport import (
    PinnedNetworkBackend,
    UnsafeResolvedAddress,
)


def dns_record(family, address):
    return (
        family,
        socket.SOCK_STREAM,
        socket.IPPROTO_TCP,
        "",
        (address, 443 if family == socket.AF_INET6 else 80),
    )


def test_public_ipv4_is_used_as_tcp_target(monkeypatch):
    backend = PinnedNetworkBackend()
    calls = []

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            dns_record(socket.AF_INET, "93.184.216.34")
        ],
    )
    monkeypatch.setattr(
        backend._backend,
        "connect_tcp",
        lambda **kwargs: calls.append(kwargs) or "CONNECTED",
    )

    result = backend.connect_tcp("example.com", 80)

    assert result == "CONNECTED"
    assert len(calls) == 1
    assert calls[0]["host"] == "93.184.216.34"


def test_private_ip_is_blocked_before_tcp(monkeypatch):
    backend = PinnedNetworkBackend()
    calls = []

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            dns_record(socket.AF_INET, "127.0.0.1")
        ],
    )
    monkeypatch.setattr(
        backend._backend,
        "connect_tcp",
        lambda **kwargs: calls.append(kwargs) or "CONNECTED",
    )

    with pytest.raises(UnsafeResolvedAddress):
        backend.connect_tcp("example.com", 80)

    assert calls == []


def test_mixed_public_and_private_dns_is_blocked(monkeypatch):
    backend = PinnedNetworkBackend()
    calls = []

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            dns_record(socket.AF_INET, "93.184.216.34"),
            dns_record(socket.AF_INET, "10.0.0.1"),
        ],
    )
    monkeypatch.setattr(
        backend._backend,
        "connect_tcp",
        lambda **kwargs: calls.append(kwargs) or "CONNECTED",
    )

    with pytest.raises(UnsafeResolvedAddress):
        backend.connect_tcp("example.com", 80)

    assert calls == []


@pytest.mark.parametrize(
    ("hostname", "family", "address"),
    [
        ("ipv4.example", socket.AF_INET, "93.184.216.34"),
        ("ipv6.example", socket.AF_INET6, "2001:4860:4860::8888"),
    ],
)
def test_public_ipv4_and_ipv6_are_pinned(
    monkeypatch,
    hostname,
    family,
    address,
):
    backend = PinnedNetworkBackend()
    calls = []

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            dns_record(family, address)
        ],
    )
    monkeypatch.setattr(
        backend._backend,
        "connect_tcp",
        lambda **kwargs: calls.append(kwargs) or "CONNECTED",
    )

    backend.connect_tcp(hostname, 80)

    assert len(calls) == 1
    assert calls[0]["host"] == address


def test_tls_uses_original_hostname_after_ip_pinning(monkeypatch):
    backend = PinnedNetworkBackend()
    tcp_calls = []
    tls_calls = []

    class FakeStream:
        def start_tls(self, **kwargs):
            tls_calls.append(kwargs)
            return self

    stream = FakeStream()

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            dns_record(socket.AF_INET, "93.184.216.34")
        ],
    )
    monkeypatch.setattr(
        backend._backend,
        "connect_tcp",
        lambda **kwargs: tcp_calls.append(kwargs) or stream,
    )

    connection = httpcore._sync.connection.HTTPConnection(
        origin=httpcore.Origin(
            scheme=b"https",
            host=b"example.com",
            port=443,
        ),
        network_backend=backend,
    )
    request = httpcore.Request(
        method="GET",
        url="https://example.com/",
    )

    connection._connect(request)

    assert tcp_calls[0]["host"] == "93.184.216.34"
    assert tls_calls[0]["server_hostname"] == "example.com"

def test_httpx_transport_request_response(monkeypatch):
    import httpx

    from app.pinned_transport import PinnedHTTPTransport

    transport = PinnedHTTPTransport()
    client = httpx.Client(
        transport=transport,
        trust_env=False,
    )

    def fake_handle_request(request):
        assert request.method == "GET"
        assert str(request.url) == "https://example.com/test"

        return httpx.Response(
            status_code=200,
            headers={"content-type": "text/plain"},
            content=b"transport-ok",
            request=request,
        )

    monkeypatch.setattr(transport, "handle_request", fake_handle_request)

    response = client.get("https://example.com/test")

    assert response.status_code == 200
    assert response.text == "transport-ok"

    client.close()