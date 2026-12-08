from datetime import datetime
from unittest.mock import MagicMock, patch

from app import collector


BASE_URL = "https://media-uji.test/"
ROOT_SITEMAP = "https://media-uji.test/sitemap.xml"


def _xml_response(content):
    response = MagicMock()
    response.content = content.encode("utf-8")
    response.raise_for_status.return_value = None
    return response


def _robots(allowed=True):
    robots = MagicMock()
    robots.can_fetch.return_value = allowed
    return robots


def test_collect_sitemap_urls_reads_regular_sitemap():
    xml = """
    <urlset>
      <url>
        <loc>https://media-uji.test/berita/artikel-satu</loc>
        <lastmod>2026-11-19T10:00:00</lastmod>
      </url>
      <url>
        <loc>https://media-uji.test/berita/artikel-dua</loc>
      </url>
    </urlset>
    """

    with patch.object(
        collector,
        "validation_safe_get",
        return_value=_xml_response(xml),
    ):
        results = collector.collect_sitemap_urls(
            MagicMock(),
            ROOT_SITEMAP,
            BASE_URL,
            _robots(),
        )

    assert len(results) == 2
    assert results[0]["url"] == (
        "https://media-uji.test/berita/artikel-satu"
    )
    assert results[0]["date"] == datetime(2026, 11, 19, 3, 0)
    assert results[0]["date_source"] == "sitemap_lastmod"
    assert results[1]["date"] is None


def test_collect_sitemap_urls_traverses_sitemap_index():
    root_xml = """
    <sitemapindex>
      <sitemap>
        <loc>https://media-uji.test/sitemap-articles.xml</loc>
      </sitemap>
    </sitemapindex>
    """

    child_xml = """
    <urlset>
      <url>
        <loc>https://media-uji.test/berita/artikel-satu</loc>
      </url>
    </urlset>
    """

    responses = {
        ROOT_SITEMAP: _xml_response(root_xml),
        "https://media-uji.test/sitemap-articles.xml": (
            _xml_response(child_xml)
        ),
    }

    def fake_get(client, url, host):
        return responses[url]

    with patch.object(
        collector,
        "validation_safe_get",
        side_effect=fake_get,
    ):
        results = collector.collect_sitemap_urls(
            MagicMock(),
            ROOT_SITEMAP,
            BASE_URL,
            _robots(),
        )

    assert len(results) == 1
    assert results[0]["url"] == (
        "https://media-uji.test/berita/artikel-satu"
    )


def test_collect_sitemap_urls_respects_max_urls():
    xml = """
    <urlset>
      <url><loc>https://media-uji.test/berita/artikel-satu</loc></url>
      <url><loc>https://media-uji.test/berita/artikel-dua</loc></url>
    </urlset>
    """

    with patch.object(
        collector,
        "validation_safe_get",
        return_value=_xml_response(xml),
    ):
        results = collector.collect_sitemap_urls(
            MagicMock(),
            ROOT_SITEMAP,
            BASE_URL,
            _robots(),
            max_urls=1,
        )

    assert len(results) == 1
    assert results[0]["url"].endswith("artikel-satu")


def test_collect_sitemap_urls_rejects_external_domain():
    xml = """
    <urlset>
      <url>
        <loc>https://media-uji.test/berita/artikel-satu</loc>
      </url>
      <url>
        <loc>https://domain-lain.test/berita/artikel-dua</loc>
      </url>
    </urlset>
    """

    with patch.object(
        collector,
        "validation_safe_get",
        return_value=_xml_response(xml),
    ):
        results = collector.collect_sitemap_urls(
            MagicMock(),
            ROOT_SITEMAP,
            BASE_URL,
            _robots(),
        )

    assert len(results) == 1
    assert results[0]["url"] == (
        "https://media-uji.test/berita/artikel-satu"
    )


def test_collect_sitemap_urls_applies_operational_config():
    xml = """
    <urlset>
      <url>
        <loc>https://media-uji.test/regional/sumenep</loc>
      </url>
      <url>
        <loc>https://media-uji.test/berita/artikel-satu</loc>
      </url>
    </urlset>
    """

    config = {
        "excluded_path_prefixes": ["/regional"],
    }

    with patch.object(
        collector,
        "validation_safe_get",
        return_value=_xml_response(xml),
    ):
        results = collector.collect_sitemap_urls(
            MagicMock(),
            ROOT_SITEMAP,
            BASE_URL,
            _robots(),
            operational_config=config,
        )

    assert len(results) == 1
    assert results[0]["url"].endswith("artikel-satu")


def test_collect_sitemap_urls_respects_robots_denial():
    robots = _robots(allowed=False)

    with patch.object(
        collector,
        "validation_safe_get",
    ) as safe_get_mock:
        results = collector.collect_sitemap_urls(
            MagicMock(),
            ROOT_SITEMAP,
            BASE_URL,
            robots,
        )

    assert results == []
    safe_get_mock.assert_not_called()


def test_collect_sitemap_urls_does_not_fetch_cyclic_sitemap_repeatedly():
    child_sitemap = "https://media-uji.test/child-sitemap.xml"

    root_xml = f"""
    <sitemapindex>
        <sitemap><loc>{child_sitemap}</loc></sitemap>
    </sitemapindex>
    """

    child_xml = f"""
    <urlset>
        <sitemap><loc>{ROOT_SITEMAP}</loc></sitemap>
        <url>
            <loc>https://media-uji.test/berita/artikel-uji-2026</loc>
        </url>
    </urlset>
    """

    responses = {
        ROOT_SITEMAP: _xml_response(root_xml),
        child_sitemap: _xml_response(child_xml),
    }

    def fake_safe_get(client, url, host, **kwargs):
        return responses[url]

    with patch(
        "app.collector.validation_safe_get",
        side_effect=fake_safe_get,
    ) as mocked_get:
        result = collector.collect_sitemap_urls(
            client=MagicMock(),
            sitemap_url=ROOT_SITEMAP,
            base_url=BASE_URL,
            robots=_robots(),
        )

    requested_urls = [
        call.args[1] for call in mocked_get.call_args_list
    ]

    assert len(result) == 1
    assert result[0]["url"] == (
        "https://media-uji.test/berita/artikel-uji-2026"
    )
    assert requested_urls.count(ROOT_SITEMAP) == 1
    assert requested_urls.count(child_sitemap) == 1
    assert len(requested_urls) == 2


def test_collect_sitemap_urls_deduplicates_referenced_sitemaps():
    shared_sitemap = "https://media-uji.test/shared-sitemap.xml"

    root_xml = f"""
    <sitemapindex>
        <sitemap><loc>{shared_sitemap}</loc></sitemap>
        <sitemap><loc>{shared_sitemap}</loc></sitemap>
    </sitemapindex>
    """

    shared_xml = """
    <urlset>
        <url>
            <loc>https://media-uji.test/berita/artikel-uji-2026</loc>
        </url>
    </urlset>
    """

    responses = {
        ROOT_SITEMAP: _xml_response(root_xml),
        shared_sitemap: _xml_response(shared_xml),
    }

    def fake_safe_get(client, url, host, **kwargs):
        return responses[url]

    with patch(
        "app.collector.validation_safe_get",
        side_effect=fake_safe_get,
    ) as mocked_get:
        result = collector.collect_sitemap_urls(
            client=MagicMock(),
            sitemap_url=ROOT_SITEMAP,
            base_url=BASE_URL,
            robots=_robots(),
        )

    requested_urls = [
        call.args[1] for call in mocked_get.call_args_list
    ]

    assert requested_urls.count(shared_sitemap) == 1
    assert len(result) == 1

def test_collect_sitemap_urls_traverses_three_nested_levels():
    level_1 = "https://media-uji.test/sitemap-level-1.xml"
    level_2 = "https://media-uji.test/sitemap-level-2.xml"
    level_3 = "https://media-uji.test/sitemap-level-3.xml"

    root_xml = f"""
    <sitemapindex>
        <sitemap><loc>{level_1}</loc></sitemap>
    </sitemapindex>
    """

    level_1_xml = f"""
    <sitemapindex>
        <sitemap><loc>{level_2}</loc></sitemap>
    </sitemapindex>
    """

    level_2_xml = f"""
    <sitemapindex>
        <sitemap><loc>{level_3}</loc></sitemap>
    </sitemapindex>
    """

    level_3_xml = """
    <urlset>
        <url>
            <loc>https://media-uji.test/berita/artikel-uji-2026</loc>
            <lastmod>2026-12-01T10:00:00+07:00</lastmod>
        </url>
    </urlset>
    """

    responses = {
        ROOT_SITEMAP: _xml_response(root_xml),
        level_1: _xml_response(level_1_xml),
        level_2: _xml_response(level_2_xml),
        level_3: _xml_response(level_3_xml),
    }

    def fake_safe_get(client, url, host, **kwargs):
        return responses[url]

    with patch(
        "app.collector.validation_safe_get",
        side_effect=fake_safe_get,
    ):
        result = collector.collect_sitemap_urls(
            client=MagicMock(),
            sitemap_url=ROOT_SITEMAP,
            base_url=BASE_URL,
            robots=_robots(),
        )

    assert len(result) == 1
    assert result[0]["url"] == (
        "https://media-uji.test/berita/artikel-uji-2026"
    )

def test_collect_sitemap_urls_prioritizes_latest_lastmod_before_limit():
    sitemap_xml = """
    <urlset>
        <url>
            <loc>https://media-uji.test/berita/artikel-lama-1</loc>
            <lastmod>2026-10-01T10:00:00+07:00</lastmod>
        </url>
        <url>
            <loc>https://media-uji.test/berita/artikel-lama-2</loc>
            <lastmod>2026-10-05T10:00:00+07:00</lastmod>
        </url>
        <url>
            <loc>https://media-uji.test/berita/artikel-terbaru-1</loc>
            <lastmod>2026-12-04T10:00:00+07:00</lastmod>
        </url>
        <url>
            <loc>https://media-uji.test/berita/artikel-terbaru-2</loc>
            <lastmod>2026-12-03T10:00:00+07:00</lastmod>
        </url>
    </urlset>
    """

    with patch(
        "app.collector.validation_safe_get",
        return_value=_xml_response(sitemap_xml),
    ):
        result = collector.collect_sitemap_urls(
            client=MagicMock(),
            sitemap_url=ROOT_SITEMAP,
            base_url=BASE_URL,
            robots=_robots(),
            max_urls=2,
        )

    result_urls = {item["url"] for item in result}

    assert result_urls == {
        "https://media-uji.test/berita/artikel-terbaru-1",
        "https://media-uji.test/berita/artikel-terbaru-2",
    }


def test_sitemap_index_prioritizes_latest_lastmod_across_children(
    monkeypatch,
):
    from unittest.mock import MagicMock

    import app.collector as collector

    base_url = "https://media-uj i.test".replace(" ", "")
    root_url = f"{base_url}/sitemap_index.xml"
    first_url = f"{base_url}/sitemap-first.xml"
    second_url = f"{base_url}/sitemap-second.xml"

    sitemap_documents = {
        root_url: f"""
            <sitemapindex>
                <sitemap><loc>{first_url}</loc></sitemap>
                <sitemap><loc>{second_url}</loc></sitemap>
            </sitemapindex>
        """,
        first_url: f"""
            <urlset>
                <url>
                    <loc>{base_url}/berita/lama</loc>
                    <lastmod>2026-10-01</lastmod>
                </url>
            </urlset>
        """,
        second_url: f"""
            <urlset>
                <url>
                    <loc>{base_url}/berita/terbaru</loc>
                    <lastmod>2026-12-04</lastmod>
                </url>
            </urlset>
        """,
    }

    def fake_safe_get(client, url, host, **kwargs):
        response = MagicMock()
        response.content = sitemap_documents[url]
        response.raise_for_status.return_value = None
        return response

    monkeypatch.setattr(
        collector,
        "validation_safe_get",
        fake_safe_get,
    )

    robots = MagicMock()
    robots.can_fetch.return_value = True

    results = collector.collect_sitemap_urls(
        MagicMock(),
        root_url,
        base_url,
        robots,
        max_urls=1,
    )

    assert len(results) == 1
    assert results[0]["url"] == f"{base_url}/berita/terbaru"
    assert robots.can_fetch.call_count == 3


def test_collect_sitemap_urls_enforces_global_candidate_cap_across_roots():
    second_root = "https://media-uji.test/second-sitemap.xml"

    first_xml = """
    <urlset>
        <url>
            <loc>https://media-uji.test/berita/artikel-satu</loc>
        </url>
        <url>
            <loc>https://media-uji.test/berita/artikel-dua</loc>
        </url>
    </urlset>
    """

    second_xml = """
    <urlset>
        <url>
            <loc>https://media-uji.test/berita/artikel-tiga</loc>
        </url>
        <url>
            <loc>https://media-uji.test/berita/artikel-empat</loc>
        </url>
        <url>
            <loc>https://media-uji.test/berita/artikel-lima</loc>
        </url>
    </urlset>
    """

    responses = {
        ROOT_SITEMAP: _xml_response(first_xml),
        second_root: _xml_response(second_xml),
    }

    roots = [ROOT_SITEMAP, second_root]
    visited_sitemaps = set()
    scan_state = {"count": 0}
    candidates = []

    def fake_safe_get(client, url, host, **kwargs):
        return responses[url]

    with (
        patch.object(
            collector,
            "MAX_CONFIGURED_CANDIDATES_PER_SOURCE",
            3,
        ),
        patch(
            "app.collector.validation_safe_get",
            side_effect=fake_safe_get,
        ) as mocked_get,
    ):
        for sitemap_url in roots:
            remaining = (
                collector.MAX_CONFIGURED_CANDIDATES_PER_SOURCE
                - len(candidates)
            )

            if remaining <= 0:
                break

            discovered = collector.collect_sitemap_urls(
                client=MagicMock(),
                sitemap_url=sitemap_url,
                base_url=BASE_URL,
                robots=_robots(),
                max_urls=remaining,
                _visited_sitemaps=visited_sitemaps,
                _scan_state=scan_state,
            )

            candidates.extend(discovered)

    assert len(candidates) == 3
    assert scan_state["count"] == 3

    assert {
        item["url"] for item in candidates
    } == {
        "https://media-uji.test/berita/artikel-satu",
        "https://media-uji.test/berita/artikel-dua",
        "https://media-uji.test/berita/artikel-tiga",
    }

    requested_urls = [
        call.args[1] for call in mocked_get.call_args_list
    ]

    assert requested_urls.count(ROOT_SITEMAP) == 1
    assert requested_urls.count(second_root) == 1
