
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app import collector


BASE_URL = "https://media-uji.test/"
FIRST_FEED = "https://media-uji.test/feed"


def _response(content):
    response = MagicMock()
    response.content = content.encode("utf-8")
    response.raise_for_status.return_value = None
    return response


def _feed(entries=None, next_url=None):
    links = []

    if next_url:
        links.append({
            "rel": "next",
            "href": next_url,
        })

    return SimpleNamespace(
        entries=entries or [],
        feed=SimpleNamespace(links=links),
    )


def _entry(url, published=None, updated=None):
    return {
        "link": url,
        "title": f"Judul {url.rsplit('/', 1)[-1]}",
        "published": published,
        "updated": updated,
    }


def _robots(allowed=True):
    robots = MagicMock()
    robots.can_fetch.return_value = allowed
    return robots


def test_collect_rss_urls_follows_next_page():
    first_url = FIRST_FEED
    second_url = "https://media-uji.test/feed?page=2"

    responses = {
        first_url: _response("first"),
        second_url: _response("second"),
    }

    feeds = {
        "first": _feed(
            entries=[
                _entry(
                    "https://media-uji.test/berita/satu",
                    published="Wed, 02 Dec 2026 10:00:00 GMT",
                )
            ],
            next_url=second_url,
        ),
        "second": _feed(
            entries=[
                _entry(
                    "https://media-uji.test/berita/dua",
                    published="Thu, 03 Dec 2026 10:00:00 GMT",
                )
            ]
        ),
    }

    def fake_safe_get(client, url, host, **kwargs):
        return responses[url]

    with (
        patch.object(
            collector,
            "validation_safe_get",
            side_effect=fake_safe_get,
        ),
        patch.object(
            collector.feedparser,
            "parse",
            side_effect=lambda content: feeds[content.decode()],
        ),
    ):
        results = collector.collect_rss_urls(
            MagicMock(),
            [first_url],
            BASE_URL,
            _robots(),
        )

    assert len(results) == 2
    assert results[0]["url"].endswith("/satu")
    assert results[1]["url"].endswith("/dua")
    assert results[0]["date_source"] == "rss_published"


def test_collect_rss_urls_prevents_pagination_loop():
    first_url = FIRST_FEED
    second_url = "https://media-uji.test/feed?page=2"

    responses = {
        first_url: _response("first"),
        second_url: _response("second"),
    }

    feeds = {
        "first": _feed(
            entries=[
                _entry("https://media-uji.test/berita/satu")
            ],
            next_url=second_url,
        ),
        "second": _feed(
            entries=[
                _entry("https://media-uji.test/berita/dua")
            ],
            next_url=first_url,
        ),
    }

    def fake_safe_get(client, url, host, **kwargs):
        return responses[url]

    with (
        patch.object(
            collector,
            "validation_safe_get",
            side_effect=fake_safe_get,
        ),
        patch.object(
            collector.feedparser,
            "parse",
            side_effect=lambda content: feeds[content.decode()],
        ),
    ):
        results = collector.collect_rss_urls(
            MagicMock(),
            [first_url],
            BASE_URL,
            _robots(),
        )

    assert len(results) == 2


def test_collect_rss_urls_rejects_external_next_page():
    external_url = "https://external.test/feed?page=2"

    with (
        patch.object(
            collector,
            "validation_safe_get",
            return_value=_response("first"),
        ),
        patch.object(
            collector.feedparser,
            "parse",
            return_value=_feed(
                entries=[
                    _entry("https://media-uji.test/berita/satu")
                ],
                next_url=external_url,
            ),
        ),
    ):
        results = collector.collect_rss_urls(
            MagicMock(),
            [FIRST_FEED],
            BASE_URL,
            _robots(),
        )

    assert len(results) == 1


def test_collect_rss_urls_respects_page_limit():
    first_url = FIRST_FEED
    second_url = "https://media-uji.test/feed?page=2"

    responses = {
        first_url: _response("first"),
        second_url: _response("second"),
    }

    feeds = {
        "first": _feed(
            entries=[
                _entry("https://media-uji.test/berita/satu")
            ],
            next_url=second_url,
        ),
        "second": _feed(
            entries=[
                _entry("https://media-uji.test/berita/dua")
            ]
        ),
    }

    def fake_safe_get(client, url, host, **kwargs):
        return responses[url]

    with (
        patch.object(
            collector,
            "validation_safe_get",
            side_effect=fake_safe_get,
        ),
        patch.object(
            collector.feedparser,
            "parse",
            side_effect=lambda content: feeds[content.decode()],
        ),
    ):
        results = collector.collect_rss_urls(
            MagicMock(),
            [first_url],
            BASE_URL,
            _robots(),
            max_pages=1,
        )

    assert len(results) == 1
    assert results[0]["url"].endswith("/satu")


def test_collect_rss_urls_checks_robots_for_next_page():
    first_url = FIRST_FEED
    second_url = "https://media-uji.test/feed?page=2"

    robots = MagicMock()
    robots.can_fetch.side_effect = lambda agent, url: url == first_url

    with (
        patch.object(
            collector,
            "validation_safe_get",
            return_value=_response("first"),
        ) as safe_get,
        patch.object(
            collector.feedparser,
            "parse",
            return_value=_feed(
                entries=[
                    _entry("https://media-uji.test/berita/satu")
                ],
                next_url=second_url,
            ),
        ),
    ):
        results = collector.collect_rss_urls(
            MagicMock(),
            [first_url],
            BASE_URL,
            robots,
        )

    assert len(results) == 1
    assert safe_get.call_count == 1
    assert robots.can_fetch.call_count == 2


def test_collect_rss_urls_respects_candidate_limit():
    second_url = "https://media-uji.test/feed?page=2"

    with (
        patch.object(
            collector,
            "validation_safe_get",
            return_value=_response("first"),
        ),
        patch.object(
            collector.feedparser,
            "parse",
            return_value=_feed(
                entries=[
                    _entry("https://media-uji.test/berita/satu"),
                    _entry("https://media-uji.test/berita/dua"),
                    _entry("https://media-uji.test/berita/tiga"),
                ],
                next_url=second_url,
            ),
        ),
    ):
        results = collector.collect_rss_urls(
            MagicMock(),
            [FIRST_FEED],
            BASE_URL,
            _robots(),
            max_candidates=2,
        )

    assert len(results) == 2

def test_discover_rss_urls_uses_provided_homepage_html(monkeypatch):
    homepage_html = """
    <html>
        <head>
            <link
                rel="alternate"
                type="application/rss+xml"
                href="/custom-feed.xml"
            >
        </head>
    </html>
    """

    def unexpected_request(*args, **kwargs):
        raise AssertionError(
            "Homepage tidak boleh diminta ulang"
        )

    monkeypatch.setattr(
        collector,
        "validation_safe_get",
        unexpected_request,
    )

    result = collector.discover_rss_urls(
        client=None,
        base_url="https://example.com/",
        homepage_html=homepage_html,
    )

    assert "https://example.com/custom-feed.xml" in result
    assert "https://example.com/feed" in result


def test_collect_rss_urls_applies_page_limit_globally_across_feeds():
    first_feed = FIRST_FEED
    second_feed = "https://media-uji.test/another-feed"
    second_feed_next = "https://media-uji.test/another-feed?page=2"

    responses = {
        first_feed: _response("first"),
        second_feed: _response("second"),
        second_feed_next: _response("second-next"),
    }

    feeds = {
        "first": _feed(
            entries=[
                _entry("https://media-uji.test/berita/satu")
            ]
        ),
        "second": _feed(
            entries=[
                _entry("https://media-uji.test/berita/dua")
            ],
            next_url=second_feed_next,
        ),
        "second-next": _feed(
            entries=[
                _entry("https://media-uji.test/berita/tiga")
            ]
        ),
    }

    def fake_safe_get(client, url, host, **kwargs):
        return responses[url]

    with (
        patch.object(
            collector,
            "validation_safe_get",
            side_effect=fake_safe_get,
        ) as safe_get,
        patch.object(
            collector.feedparser,
            "parse",
            side_effect=lambda content: feeds[content.decode()],
        ),
    ):
        results = collector.collect_rss_urls(
            MagicMock(),
            [first_feed, second_feed],
            BASE_URL,
            _robots(),
            max_pages=2,
        )

    requested_urls = [
        call.args[1]
        for call in safe_get.call_args_list
    ]

    assert requested_urls == [
        first_feed,
        second_feed,
    ]

    assert len(results) == 2
    assert results[0]["url"].endswith("/satu")
    assert results[1]["url"].endswith("/dua")
