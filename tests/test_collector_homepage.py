from unittest.mock import MagicMock, patch

from app.source_validation import (
    _extract_homepage_article_urls,
    _extract_homepage_discovery_links,
)
from app import collector


def test_source_validation_config_parses_json():
    source = MagicMock()
    source.validation_config = '{"homepage_discovery": true, "discovery_methods": ["homepage"]}'

    config = collector._source_validation_config(source)

    assert config["homepage_discovery"] is True
    assert config["discovery_methods"] == ["homepage"]


def test_source_validation_config_handles_invalid_json():
    source = MagicMock()
    source.validation_config = "bukan-json"

    assert collector._source_validation_config(source) == {}

def test_source_operational_config_parses_json():
    source = MagicMock()
    source.operational_config = (
        '{"article_path_prefixes": ["/berita/"], "rss_enabled": false}'
    )

    config = collector._source_operational_config(source)

    assert config["article_path_prefixes"] == ["/berita/"]
    assert config["rss_enabled"] is False


def test_source_operational_config_handles_invalid_json():
    source = MagicMock()
    source.operational_config = "bukan-json"

    assert collector._source_operational_config(source) == {}


def test_source_operational_config_rejects_non_dict_json():
    source = MagicMock()
    source.operational_config = '["/berita/"]'

    assert collector._source_operational_config(source) == {}

def test_homepage_discovery_returns_only_allowed_article_urls():
    client = MagicMock()
    response = MagicMock()
    response.text = "<html>homepage</html>"
    response.raise_for_status.return_value = None
    robots = MagicMock()
    robots.can_fetch.side_effect = lambda agent, url: "/artikel-dilarang" not in url

    discovered = [
        "https://www.memoonline.co.id/berita/artikel-satu",
        "https://www.memoonline.co.id/berita/artikel-dilarang",
    ]

    with patch.object(collector, "validation_safe_get", return_value=response):
        with patch.object(
            collector,
            "_extract_homepage_article_urls",
            return_value=discovered,
        ):
            with patch.object(collector, "validate_public_url") as validate:
                result = collector.collect_homepage_urls(
                    client,
                    "https://www.memoonline.co.id/",
                    robots,
                    max_urls=10,
                )

    assert [item["url"] for item in result] == [discovered[0]]
    assert result[0]["date_source"] == "homepage"
    assert validate.call_count == 2


def test_homepage_discovery_fails_closed_when_homepage_request_fails():
    robots = MagicMock()

    with patch.object(
        collector,
        "validation_safe_get",
        side_effect=RuntimeError("domain tidak aman"),
    ):
        result = collector.collect_homepage_urls(
            MagicMock(),
            "https://www.memoonline.co.id/",
            robots,
        )

    assert result == []
    robots.can_fetch.assert_not_called()


def test_homepage_parser_accepts_explicit_article_routes():
    html = """
    <html><body>
        <a href="/berita/judul-berita-satu/">Berita</a>
        <a href="/news/judul-news-dua/">News</a>
        <a href="/artikel/judul-artikel-tiga/">Artikel</a>
    </body></html>
    """

    result = _extract_homepage_article_urls(
        html,
        "https://media-uji.test/",
        "media-uji.test",
    )

    assert result == [
        "https://media-uji.test/berita/judul-berita-satu",
        "https://media-uji.test/news/judul-news-dua",
        "https://media-uji.test/artikel/judul-artikel-tiga",
    ]


def test_homepage_parser_accepts_plausible_article_slug():
    html = """
    <html><body>
        <a href="/pembangunan-jembatan-baru-di-kabupaten/">Artikel</a>
    </body></html>
    """

    result = _extract_homepage_article_urls(
        html,
        "https://media-uji.test/",
        "media-uji.test",
    )

    assert result == [
        "https://media-uji.test/pembangunan-jembatan-baru-di-kabupaten"
    ]


def test_homepage_parser_rejects_non_article_and_external_urls():
    html = """
    <html><body>
        <a href="/kategori/pemerintahan/">Kategori</a>
        <a href="/page/2/">Pagination</a>
        <a href="/berita/page/2/">Pagination berita</a>
        <a href="/tentang-kami/">Tentang</a>
        <a href="/gambar.jpg">Gambar</a>
        <a href="/dokumen.pdf">PDF</a>
        <a href="https://domain-lain.test/berita/judul-artikel/">Eksternal</a>
    </body></html>
    """

    result = _extract_homepage_article_urls(
        html,
        "https://media-uji.test/",
        "media-uji.test",
    )

    assert result == []


def test_homepage_parser_removes_duplicate_urls():
    html = """
    <html><body>
        <a href="/berita/judul-berita/">Berita satu</a>
        <a href="/berita/judul-berita/">Berita dua</a>
        <a href="/berita/judul-berita/#komentar">Berita tiga</a>
    </body></html>
    """

    result = _extract_homepage_article_urls(
        html,
        "https://media-uji.test/",
        "media-uji.test",
    )

    assert result == [
        "https://media-uji.test/berita/judul-berita"
    ]


def test_homepage_parser_respects_candidate_limit():
    html = """
    <html><body>
        <a href="/berita/judul-berita-satu/">Satu</a>
        <a href="/berita/judul-berita-dua/">Dua</a>
        <a href="/berita/judul-berita-tiga/">Tiga</a>
    </body></html>
    """

    result = _extract_homepage_article_urls(
        html,
        "https://media-uji.test/",
        "media-uji.test",
        limit=2,
    )

    assert len(result) == 2


def test_homepage_parser_returns_empty_for_zero_limit():
    html = """
    <html><body>
        <a href="/berita/judul-berita/">Berita</a>
    </body></html>
    """

    result = _extract_homepage_article_urls(
        html,
        "https://media-uji.test/",
        "media-uji.test",
        limit=0,
    )

    assert result == []

def test_homepage_parser_returns_empty_for_negative_limit():
    html = """
    <html><body>
        <a href="/berita/judul-berita/">Berita</a>
    </body></html>
    """

    result = _extract_homepage_article_urls(
        html,
        "https://media-uji.test/",
        "media-uji.test",
        limit=-1,
    )

    assert result == []


def test_homepage_discovery_parser_accepts_category_links():
    html = """
    <html><body>
        <a href="/nasional/">Nasional</a>
        <a href="/daerah/">Daerah</a>
        <a href="/politik/">Politik</a>
    </body></html>
    """

    result = _extract_homepage_discovery_links(
        html,
        "https://media-uji.test/",
        "media-uji.test",
    )

    assert result == [
        "https://media-uji.test/nasional",
        "https://media-uji.test/daerah",
        "https://media-uji.test/politik",
    ]


def test_homepage_discovery_parser_accepts_archive_links():
    html = """
    <html><body>
        <a href="/2026/12/">Desember 2026</a>
        <a href="/2026/11/">November 2026</a>
        <a href="/arsip/">Arsip berita</a>
    </body></html>
    """

    result = _extract_homepage_discovery_links(
        html,
        "https://media-uji.test/",
        "media-uji.test",
    )

    assert result == [
        "https://media-uji.test/2026/12",
        "https://media-uji.test/2026/11",
        "https://media-uji.test/arsip",
    ]


def test_homepage_discovery_parser_accepts_pagination_links():
    html = """
    <html><body>
        <a href="/page/2/">Halaman 2</a>
        <a href="/nasional/page/2/">Nasional halaman 2</a>
    </body></html>
    """

    result = _extract_homepage_discovery_links(
        html,
        "https://media-uji.test/",
        "media-uji.test",
    )

    assert result == [
        "https://media-uji.test/page/2",
        "https://media-uji.test/nasional/page/2",
    ]


def test_homepage_discovery_parser_rejects_article_and_invalid_links():
    html = """
    <html><body>
        <a href="/berita/judul-berita-terbaru/">Artikel</a>
        <a href="/pembangunan-jembatan-baru-di-kabupaten/">Artikel slug</a>
        <a href="/tentang-kami/">Tentang</a>
        <a href="/login/">Login</a>
        <a href="/gambar.jpg">Gambar</a>
        <a href="https://domain-lain.test/nasional/">Eksternal</a>
        <a href="javascript:void(0)">Javascript</a>
    </body></html>
    """

    result = _extract_homepage_discovery_links(
        html,
        "https://media-uji.test/",
        "media-uji.test",
    )

    assert result == []


def test_homepage_discovery_parser_removes_duplicate_urls():
    html = """
    <html><body>
        <a href="/nasional/">Nasional</a>
        <a href="/nasional/">Nasional ulang</a>
        <a href="/nasional/#terbaru">Nasional fragment</a>
    </body></html>
    """

    result = _extract_homepage_discovery_links(
        html,
        "https://media-uji.test/",
        "media-uji.test",
    )

    assert result == [
        "https://media-uji.test/nasional",
    ]


def test_homepage_discovery_parser_respects_candidate_limit():
    html = """
    <html><body>
        <a href="/nasional/">Nasional</a>
        <a href="/daerah/">Daerah</a>
        <a href="/politik/">Politik</a>
    </body></html>
    """

    result = _extract_homepage_discovery_links(
        html,
        "https://media-uji.test/",
        "media-uji.test",
        limit=2,
    )

    assert len(result) == 2


def test_homepage_discovery_parser_returns_empty_for_zero_limit():
    html = '<html><body><a href="/nasional/">Nasional</a></body></html>'

    result = _extract_homepage_discovery_links(
        html,
        "https://media-uji.test/",
        "media-uji.test",
        limit=0,
    )

    assert result == []


def test_homepage_discovery_parser_returns_empty_for_negative_limit():
    html = '<html><body><a href="/nasional/">Nasional</a></body></html>'

    result = _extract_homepage_discovery_links(
        html,
        "https://media-uji.test/",
        "media-uji.test",
        limit=-1,
    )

    assert result == []


def test_homepage_discovery_follows_category_page_for_articles(monkeypatch):
    from unittest.mock import Mock

    import app.collector as collector

    homepage = """
    <html><body>
        <a href="/nasional/">Nasional</a>
    </body></html>
    """

    category = """
    <html><body>
        <a href="/berita/contoh-artikel-panjang/">Artikel</a>
    </body></html>
    """

    responses = {
        "https://example.com/": homepage,
        "https://example.com/nasional": category,
    }

    requested = []

    def fake_safe_get(client, url, host):
        requested.append(url)
        response = Mock()
        response.text = responses[url]
        response.raise_for_status.return_value = None
        return response

    monkeypatch.setattr(
        collector,
        "validation_safe_get",
        fake_safe_get,
    )
    monkeypatch.setattr(
        collector,
        "validate_public_url",
        lambda *args, **kwargs: None,
    )

    robots = Mock()
    robots.can_fetch.return_value = True

    results = collector.collect_homepage_urls(
        client=Mock(),
        base_url="https://example.com/",
        robots=robots,
        max_urls=10,
    )

    assert requested == [
        "https://example.com/",
        "https://example.com/nasional",
    ]
    assert len(results) == 1
    assert results[0]["url"] == (
        "https://example.com/berita/contoh-artikel-panjang"
    )


def test_homepage_discovery_prevents_category_page_loop(monkeypatch):
    from unittest.mock import Mock

    import app.collector as collector

    homepage = """
    <a href="/nasional/">Nasional</a>
    """

    category = """
    <a href="/">Beranda</a>
    <a href="/nasional/">Nasional</a>
    """

    requested = []

    def fake_safe_get(client, url, host):
        requested.append(url)
        response = Mock()
        response.text = (
            homepage
            if url == "https://example.com/"
            else category
        )
        response.raise_for_status.return_value = None
        return response

    monkeypatch.setattr(
        collector,
        "validation_safe_get",
        fake_safe_get,
    )
    monkeypatch.setattr(
        collector,
        "validate_public_url",
        lambda *args, **kwargs: None,
    )

    robots = Mock()
    robots.can_fetch.return_value = True

    collector.collect_homepage_urls(
        client=Mock(),
        base_url="https://example.com/",
        robots=robots,
        max_urls=10,
    )

    assert requested.count("https://example.com/nasional") == 1
    assert len(requested) == 2


def test_homepage_discovery_respects_robots_for_category_page(monkeypatch):
    from unittest.mock import Mock

    import app.collector as collector

    homepage = """
    <a href="/nasional/">Nasional</a>
    """

    requested = []

    def fake_safe_get(client, url, host):
        requested.append(url)
        response = Mock()
        response.text = homepage
        response.raise_for_status.return_value = None
        return response

    monkeypatch.setattr(
        collector,
        "validation_safe_get",
        fake_safe_get,
    )
    monkeypatch.setattr(
        collector,
        "validate_public_url",
        lambda *args, **kwargs: None,
    )

    robots = Mock()
    robots.can_fetch.side_effect = (
        lambda agent, url: url == "https://example.com/"
    )

    collector.collect_homepage_urls(
        client=Mock(),
        base_url="https://example.com/",
        robots=robots,
        max_urls=10,
    )

    assert requested == ["https://example.com/"]

def test_homepage_discovery_accepts_nested_category_routes():
    html = """
    <html><body>
        <a href="/kategori/pemerintahan/">Pemerintahan</a>
        <a href="/category/politik/">Politik</a>
    </body></html>
    """

    results = _extract_homepage_discovery_links(
        html,
        "https://example.com/",
        "example.com",
    )

    assert results == [
        "https://example.com/kategori/pemerintahan",
        "https://example.com/category/politik",
    ]


def test_homepage_discovery_rejects_nested_tag_and_author_routes():
    html = """
    <html><body>
        <a href="/tag/pemerintahan/">Tag</a>
        <a href="/author/redaksi/">Author</a>
        <a href="/search/berita/">Search</a>
        <a href="/kategori/pemerintahan/">Kategori</a>
    </body></html>
    """

    results = _extract_homepage_discovery_links(
        html,
        "https://example.com/",
        "example.com",
    )

    assert results == [
        "https://example.com/kategori/pemerintahan",
    ]


def test_homepage_discovery_respects_max_depth(monkeypatch):
    from unittest.mock import Mock

    import app.collector as collector

    homepage = """
    <a href="/nasional/">Nasional</a>
    """

    category = """
    <a href="/nasional/page/2/">Halaman 2</a>
    """

    page_2 = """
    <a href="/nasional/page/2/page/2/">Halaman 3</a>
    """

    responses = {
        "https://example.com/": homepage,
        "https://example.com/nasional": category,
        "https://example.com/nasional/page/2": page_2,
    }

    requested = []

    def fake_safe_get(client, url, host):
        requested.append(url)

        response = Mock()
        response.text = responses[url]
        response.raise_for_status.return_value = None
        return response

    monkeypatch.setattr(
        collector,
        "validation_safe_get",
        fake_safe_get,
    )
    monkeypatch.setattr(
        collector,
        "validate_public_url",
        lambda *args, **kwargs: None,
    )

    robots = Mock()
    robots.can_fetch.return_value = True

    collector.collect_homepage_urls(
        client=Mock(),
        base_url="https://example.com/",
        robots=robots,
        max_urls=10,
    )

    assert requested == [
        "https://example.com/",
        "https://example.com/nasional",
        "https://example.com/nasional/page/2",
    ]

    assert (
        "https://example.com/nasional/page/2/page/2"
        not in requested
    )


def test_homepage_discovery_respects_max_pages(monkeypatch):
    from unittest.mock import Mock

    import app.collector as collector

    homepage = "".join(
        f'<a href="/cat{i}/">Kategori {i}</a>'
        for i in range(1, 26)
    )

    requested = []

    def fake_safe_get(client, url, host):
        requested.append(url)

        response = Mock()
        response.text = (
            homepage
            if url == "https://example.com/"
            else "<html><body></body></html>"
        )
        response.raise_for_status.return_value = None
        return response

    monkeypatch.setattr(
        collector,
        "validation_safe_get",
        fake_safe_get,
    )
    monkeypatch.setattr(
        collector,
        "validate_public_url",
        lambda *args, **kwargs: None,
    )

    robots = Mock()
    robots.can_fetch.return_value = True

    collector.collect_homepage_urls(
        client=Mock(),
        base_url="https://example.com/",
        robots=robots,
        max_urls=100,
    )

    assert len(requested) == collector.MAX_HOMEPAGE_DISCOVERY_PAGES
    assert len(requested) == 20
    assert requested[0] == "https://example.com/"
    assert len(set(requested)) == len(requested)


def test_homepage_discovery_accepts_category_query_pagination():
    from app.source_validation import (
        _extract_homepage_discovery_links,
    )

    html = """
    <html><body>
        <a href="/nasional/?page=2">Halaman 2</a>
        <a href="/nasional/?page=3">Halaman 3</a>
    </body></html>
    """

    results = _extract_homepage_discovery_links(
        html,
        "https://example.com/",
        "example.com",
    )

    assert results == [
        "https://example.com/nasional/?page=2",
        "https://example.com/nasional/?page=3",
    ]


def test_homepage_discovery_accepts_root_query_pagination():
    from app.source_validation import (
        _extract_homepage_discovery_links,
    )

    html = """
    <html><body>
        <a href="/?paged=2">Halaman 2</a>
        <a href="/?paged=3">Halaman 3</a>
    </body></html>
    """

    results = _extract_homepage_discovery_links(
        html,
        "https://example.com/",
        "example.com",
    )

    assert results == [
        "https://example.com/?paged=2",
        "https://example.com/?paged=3",
    ]


def test_homepage_discovery_rejects_article_query_pagination():
    from app.source_validation import (
        _extract_homepage_discovery_links,
    )

    html = """
    <html><body>
        <a href="/berita/contoh-artikel/?page=2">Artikel</a>
        <a href="/nasional/?page=2">Nasional halaman 2</a>
    </body></html>
    """

    results = _extract_homepage_discovery_links(
        html,
        "https://example.com/",
        "example.com",
    )

    assert results == [
        "https://example.com/nasional/?page=2",
    ]


def test_homepage_discovery_follows_root_query_pagination(monkeypatch):
    from unittest.mock import Mock

    import app.collector as collector

    homepage = """
    <a href="/?paged=2">Halaman 2</a>
    """

    page_2 = """
    <a href="/berita/artikel-halaman-dua/">Artikel halaman 2</a>
    """

    responses = {
        "https://example.com/": homepage,
        "https://example.com/?paged=2": page_2,
    }

    requested = []

    def fake_safe_get(client, url, host):
        requested.append(url)

        response = Mock()
        response.text = responses[url]
        response.raise_for_status.return_value = None
        return response

    monkeypatch.setattr(
        collector,
        "validation_safe_get",
        fake_safe_get,
    )
    monkeypatch.setattr(
        collector,
        "validate_public_url",
        lambda *args, **kwargs: None,
    )

    robots = Mock()
    robots.can_fetch.return_value = True

    results = collector.collect_homepage_urls(
        client=Mock(),
        base_url="https://example.com/",
        robots=robots,
        max_urls=10,
    )

    assert requested == [
        "https://example.com/",
        "https://example.com/?paged=2",
    ]

    assert len(results) == 1
    assert results[0]["url"] == (
        "https://example.com/berita/artikel-halaman-dua"
    )


def test_homepage_discovery_follows_category_query_pagination(monkeypatch):
    from unittest.mock import Mock

    import app.collector as collector

    homepage = """
    <a href="/nasional/">Nasional</a>
    """

    category = """
    <a href="/nasional/?page=2">Halaman 2</a>
    """

    page_2 = """
    <a href="/berita/artikel-halaman-dua/">Artikel</a>
    """

    responses = {
        "https://example.com/": homepage,
        "https://example.com/nasional": category,
        "https://example.com/nasional/?page=2": page_2,
    }

    requested = []

    def fake_safe_get(client, url, host):
        requested.append(url)

        response = Mock()
        response.text = responses[url]
        response.raise_for_status.return_value = None
        return response

    monkeypatch.setattr(
        collector,
        "validation_safe_get",
        fake_safe_get,
    )
    monkeypatch.setattr(
        collector,
        "validate_public_url",
        lambda *args, **kwargs: None,
    )

    robots = Mock()
    robots.can_fetch.return_value = True

    results = collector.collect_homepage_urls(
        client=Mock(),
        base_url="https://example.com/",
        robots=robots,
        max_urls=10,
    )

    assert requested == [
        "https://example.com/",
        "https://example.com/nasional",
        "https://example.com/nasional/?page=2",
    ]

    assert len(results) == 1
    assert results[0]["url"] == (
        "https://example.com/berita/artikel-halaman-dua"
    )


def test_homepage_discovery_prevents_category_query_pagination_loop(
    monkeypatch,
):
    from unittest.mock import Mock

    import app.collector as collector

    homepage = """
    <a href="/nasional/">Nasional</a>
    """

    category = """
    <a href="/nasional/?page=2">Halaman 2</a>
    """

    page_2 = """
    <a href="/nasional/">Nasional</a>
    <a href="/nasional/?page=2">Halaman 2</a>
    """

    responses = {
        "https://example.com/": homepage,
        "https://example.com/nasional": category,
        "https://example.com/nasional/?page=2": page_2,
    }

    requested = []

    def fake_safe_get(client, url, host):
        requested.append(url)

        response = Mock()
        response.text = responses[url]
        response.raise_for_status.return_value = None
        return response

    monkeypatch.setattr(
        collector,
        "validation_safe_get",
        fake_safe_get,
    )
    monkeypatch.setattr(
        collector,
        "validate_public_url",
        lambda *args, **kwargs: None,
    )

    robots = Mock()
    robots.can_fetch.return_value = True

    collector.collect_homepage_urls(
        client=Mock(),
        base_url="https://example.com/",
        robots=robots,
        max_urls=10,
    )

    assert requested.count(
        "https://example.com/nasional"
    ) == 1

    assert requested.count(
        "https://example.com/nasional/?page=2"
    ) == 1

    assert len(requested) == 3

def test_homepage_discovery_uses_provided_homepage_html(monkeypatch):
    homepage_html = """
    <html>
        <body>
            <a href="/berita/artikel-contoh">
                Artikel Contoh
            </a>
        </body>
    </html>
    """

    class FakeRobots:
        def can_fetch(self, user_agent, url):
            return True

    def unexpected_request(*args, **kwargs):
        raise AssertionError(
            "Homepage tidak boleh diminta ulang"
        )

    monkeypatch.setattr(
        collector,
        "validation_safe_get",
        unexpected_request,
    )

    result = collector.collect_homepage_urls(
        client=None,
        base_url="https://example.com/",
        robots=FakeRobots(),
        max_urls=10,
        homepage_html=homepage_html,
    )

    assert any(
        item["url"] == "https://example.com/berita/artikel-contoh"
        for item in result
    )