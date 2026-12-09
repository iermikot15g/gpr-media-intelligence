import pytest
import socket
from unittest.mock import Mock
import httpx
import gzip

from app.pinned_transport import PinnedHTTPTransport
from contextlib import nullcontext

from app.source_validation import (
    MAX_REDIRECTS,
    MAX_RESPONSE_BYTES,
    UnsafeTarget,
    _extract_homepage_article_urls,
    _extract_metadata,
    normalize_base_url,
    safe_get,
    validate_public_url,
)


def test_normalize_base_url_adds_https_and_removes_trailing_slash():
    assert normalize_base_url("contoh.id/") == "https://contoh.id"


@pytest.mark.parametrize("value", [
    "file:///etc/passwd", "ftp://contoh.id", "https://user:pass@contoh.id",
    "https://contoh.id:8080",
])
def test_normalize_base_url_rejects_unsafe_values(value):
    with pytest.raises(ValueError):
        normalize_base_url(value)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1", "http://10.0.0.1",
    "http://169.254.169.254/latest/meta-data", "http://[::1]/",
])
def test_validate_public_url_rejects_non_public_ip(url):
    with pytest.raises(UnsafeTarget):
        validate_public_url(url)


def test_validate_public_url_rejects_different_host():
    with pytest.raises(UnsafeTarget):
        validate_public_url("https://example.net/article", allowed_host="example.com")


def test_extract_metadata_reads_title_author_date_and_content():
    html = """<html><head><title>Judul Uji</title>
    <meta name="author" content="Redaksi">
    <meta property="article:published_time" content="2026-11-20T10:00:00+07:00">
    </head><body><article><h1>Judul</h1><p>Isi berita ini cukup panjang untuk menjadi contoh
    pengujian ekstraksi metadata dari halaman artikel yang sedang diperiksa.</p></article></body></html>"""
    result = _extract_metadata(html)
    assert result["title"] == "Judul Uji"
    assert result["author"] == "Redaksi"
    assert result["published_at"].startswith("2026-11-20")
    assert result["content_chars"] > 50


def test_homepage_discovery_finds_memo_style_article_links():
    html = """<html><body>
    <a href="/berita/umk-lumajang-2027-naik-654-persen-kadin-lumajang">Berita terbaru</a>
    <a href="/berita/pemerintah-daerah-siap-meningkatkan-pelayanan-publik">Berita lain</a>
    <a href="/tentang-kami">Tentang kami</a>
    <a href="https://example.net/berita/berita-eksternal">Eksternal</a>
    <a href="/category/politik">Kategori</a>
    </body></html>"""
    urls = _extract_homepage_article_urls(
        html, "https://www.memoonline.co.id/", "www.memoonline.co.id"
    )
    assert urls == [
        "https://www.memoonline.co.id/berita/umk-lumajang-2027-naik-654-persen-kadin-lumajang",
        "https://www.memoonline.co.id/berita/pemerintah-daerah-siap-meningkatkan-pelayanan-publik",
    ]


def test_homepage_discovery_deduplicates_links_and_ignores_non_article_links():
    html = """<html><body>
    <a href="/berita/judul-berita-yang-cukup-panjang">Satu</a>
    <a href="/berita/judul-berita-yang-cukup-panjang/">Duplikat</a>
    <a href="/tentang-kami">Tentang</a>
    <a href="/privacy-policy">Privasi</a>
    </body></html>"""
    urls = _extract_homepage_article_urls(
        html, "https://www.memoonline.co.id/", "www.memoonline.co.id"
    )
    assert urls == ["https://www.memoonline.co.id/berita/judul-berita-yang-cukup-panjang"]

def test_safe_get_rejects_redirect_to_private_ip():
    client = Mock()

    response = Mock()
    response.status_code = 302
    response.headers = {
        "location": "http://127.0.0.1/admin"
    }
    response.url = "https://example.com/start"

    client.get.return_value = response

    with pytest.raises(UnsafeTarget):
        safe_get(
            client,
            "https://example.com/start",
            allowed_host="example.com",
        )

    # Tidak boleh ada permintaan HTTP kedua ke alamat tujuan redirect.
    assert client.get.call_count == 1

def test_safe_get_rejects_redirect_to_different_host():
    client = Mock()

    response = Mock()
    response.status_code = 302
    response.headers = {
        "location": "https://attacker.example/redirect"
    }
    response.url = "https://example.com/start"

    client.get.return_value = response

    with pytest.raises(UnsafeTarget):
        safe_get(
            client,
            "https://example.com/start",
            allowed_host="example.com",
        )

    assert client.get.call_count == 1

def test_safe_get_rejects_too_many_redirects():
    client = Mock()

    response = Mock()
    response.status_code = 302
    response.headers = {
        "location": "/next"
    }
    response.url = "https://example.com/start"

    client.get.return_value = response

    with pytest.raises(ValueError, match="Terlalu banyak pengalihan"):
        safe_get(
            client,
            "https://example.com/start",
            allowed_host="example.com",
        )

    assert client.get.call_count == MAX_REDIRECTS + 1

def test_validate_public_url_rejects_dns_resolution_failure(monkeypatch):
    def fake_getaddrinfo(*args, **kwargs):
        raise socket.gaierror("DNS resolution failed")

    monkeypatch.setattr(
        "app.source_validation.socket.getaddrinfo",
        fake_getaddrinfo,
    )

    with pytest.raises(UnsafeTarget):
        validate_public_url(
            "https://example.com/article",
            allowed_host="example.com",
        )

def test_validate_public_url_rejects_dns_resolving_to_private_ip(monkeypatch):
    def fake_getaddrinfo(*args, **kwargs):
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                6,
                "",
                ("192.168.1.10", 443),
            )
        ]

    monkeypatch.setattr(
        "app.source_validation.socket.getaddrinfo",
        fake_getaddrinfo,
    )

    with pytest.raises(UnsafeTarget):
        validate_public_url(
            "https://example.com/article",
            allowed_host="example.com",
        )

def test_safe_get_handles_connection_timeout():
    client = Mock()
    client.get.side_effect = __import__("httpx").TimeoutException(
        "Connection timed out"
    )

    with pytest.raises(__import__("httpx").TimeoutException):
        safe_get(
            client,
            "https://example.com/start",
            allowed_host="example.com",
        )

    assert client.get.call_count == 1

def test_safe_get_rejects_response_larger_than_max_bytes():
    client = Mock()

    response = Mock()
    response.status_code = 200
    response.headers = {}
    response.content = b"x" * (MAX_RESPONSE_BYTES + 1)
    response.text = "x" * (MAX_RESPONSE_BYTES + 1)
    response.url = "https://example.com/article"

    client.get.return_value = response

    with pytest.raises(
        ValueError,
        match="Respons website melebihi batas ukuran validasi",
    ):
        safe_get(
            client,
            "https://example.com/article",
            allowed_host="example.com",
        )

    assert client.get.call_count == 1



def test_safe_get_stops_streaming_when_decoded_body_exceeds_limit():
    chunks_read = []
    response_closed = []

    def body_chunks():
        chunks = [
            b"x" * MAX_RESPONSE_BYTES,
            b"y",
        ]
        for chunk in chunks:
            chunks_read.append(len(chunk))
            yield chunk

    class TrackingStream(httpx.SyncByteStream):
        def __iter__(self):
            yield from body_chunks()

        def close(self):
            response_closed.append(True)

    def handler(request):
        return httpx.Response(
            200,
            headers={},
            stream=TrackingStream(),
            request=request,
        )

    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        trust_env=False,
    )

    try:
        with pytest.raises(
            ValueError,
            match="Respons website melebihi batas ukuran validasi",
        ):
            safe_get(
                client,
                "https://example.com/article",
                allowed_host="example.com",
            )

        assert chunks_read == [
            MAX_RESPONSE_BYTES,
            1,
        ]
        assert response_closed == [True]
    finally:
        client.close()


def test_safe_get_accepts_response_exactly_at_max_bytes():
    class ExactSizeStream(httpx.SyncByteStream):
        def __iter__(self):
            yield b"x" * MAX_RESPONSE_BYTES

        def close(self):
            pass

    def handler(request):
        return httpx.Response(
            200,
            stream=ExactSizeStream(),
            request=request,
        )

    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        trust_env=False,
    )

    try:
        response = safe_get(
            client,
            "https://example.com/article",
            allowed_host="example.com",
        )

        assert response.status_code == 200
        assert len(response.content) == MAX_RESPONSE_BYTES
    finally:
        client.close()


def test_safe_get_uses_pinned_transport_for_every_redirect_hop(monkeypatch):
    client = httpx.Client(
        transport=PinnedHTTPTransport(trust_env=False),
        trust_env=False,
    )

    first_response = Mock()
    first_response.status_code = 302
    first_response.headers = {"location": "/next"}
    first_response.url = "https://example.com/start"

    final_response = Mock()
    final_response.status_code = 200
    final_response.headers = {}
    final_response.url = "https://example.com/next"
    final_response.request = httpx.Request(
        "GET",
        "https://example.com/next",
    )
    final_response.iter_raw = Mock(
        return_value=iter([b"ok"])
    )
    final_response.is_stream_consumed = False
    final_response.headers = {}

    client.stream = Mock(
        side_effect=[
            nullcontext(first_response),
            nullcontext(final_response),
        ]
    )

    validated_urls = []
    original_validate = validate_public_url

    def track_validation(url, allowed_host=None, *, resolve_dns=True):
        validated_urls.append((url, resolve_dns))
        return original_validate(
            url,
            allowed_host=allowed_host,
            resolve_dns=resolve_dns,
        )

    monkeypatch.setattr(
        "app.source_validation.validate_public_url",
        track_validation,
    )

    def unexpected_dns_lookup(*args, **kwargs):
        raise AssertionError(
            "safe_get tidak boleh melakukan DNS preflight "
            "ketika pinned transport digunakan."
        )

    monkeypatch.setattr(
        "app.source_validation.socket.getaddrinfo",
        unexpected_dns_lookup,
    )

    try:
        response = safe_get(
            client,
            "https://example.com/start",
            allowed_host="example.com",
        )

        assert response.status_code == 200
        assert response.content == b"ok"
        assert client.stream.call_count == 2

        assert validated_urls == [
            ("https://example.com/start", False),
            ("https://example.com/next", False),
        ]

        assert getattr(
            client._transport,
            "dns_pinning_enabled",
            False,
        ) is True

    finally:
        client.close()


def test_safe_get_limits_decompressed_response_size():
    compressed_body = gzip.compress(
        b"x" * (MAX_RESPONSE_BYTES + 1)
    )

    assert len(compressed_body) < MAX_RESPONSE_BYTES

    def handler(request):
        return httpx.Response(
            200,
            headers={
                "content-encoding": "gzip",
                "content-length": str(len(compressed_body)),
            },
            stream=httpx.ByteStream(compressed_body),
            request=request,
        )

    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        trust_env=False,
    )

    try:
        with pytest.raises(
            ValueError,
            match="Respons website melebihi batas ukuran validasi",
        ):
            safe_get(
                client,
                "https://example.com/article",
                allowed_host="example.com",
            )
    finally:
        client.close()


def test_safe_get_propagates_timeout_during_streaming():
    stream_closed = []

    def handler(request):
        class TimeoutStream(httpx.SyncByteStream):
            def __iter__(self):
                yield b"partial response"
                raise httpx.ReadTimeout(
                    "Timeout saat membaca response",
                    request=request,
                )

            def close(self):
                stream_closed.append(True)

        return httpx.Response(
            200,
            stream=TimeoutStream(),
            request=request,
        )

    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        trust_env=False,
    )

    try:
        with pytest.raises(httpx.ReadTimeout):
            safe_get(
                client,
                "https://example.com/article",
                allowed_host="example.com",
            )

        assert stream_closed == [True]
    finally:
        client.close()
