
from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

import httpx
from sqlalchemy.exc import IntegrityError

from app import collector


def test_parse_date_converts_timezone_to_utc():
    result = collector.parse_date("2026-11-19T10:00:00+07:00")

    assert result == datetime(2026, 11, 19, 3, 0)


def test_parse_date_assumes_wib_for_naive_datetime():
    result = collector.parse_date("2026-11-19T10:00:00")

    assert result == datetime(2026, 11, 19, 3, 0)


def test_parse_date_returns_none_for_invalid_value():
    result = collector.parse_date("tanggal tidak valid")

    assert result is None


def test_normalize_url_lowercases_scheme_and_hostname():
    result = collector.normalize_url(
        "HTTPS://WWW.Example.COM/berita/"
    )

    assert result == "https://www.example.com/berita"


def test_normalize_url_removes_fragment_and_trailing_slash():
    result = collector.normalize_url(
        "https://example.com/berita/#komentar"
    )

    assert result == "https://example.com/berita"


def test_normalize_url_removes_tracking_parameters():
    result = collector.normalize_url(
        "https://example.com/berita/"
        "?id=123&utm_source=facebook&fbclid=abc"
    )

    assert result == "https://example.com/berita?id=123"


def test_normalize_url_preserves_meaningful_query_parameters():
    result = collector.normalize_url(
        "https://example.com/berita?id=123&page=2"
    )

    assert result == "https://example.com/berita?id=123&page=2"


def test_normalize_url_preserves_repeated_and_empty_parameters():
    result = collector.normalize_url(
        "https://example.com/berita?id=1&id=2&flag="
    )

    assert result == "https://example.com/berita?id=1&id=2&flag="


def test_normalize_url_preserves_path_case_and_path_parameters():
    result = collector.normalize_url(
        "https://example.com/Berita/Artikel;format=amp/"
    )

    assert result == "https://example.com/Berita/Artikel;format=amp"


def test_kanalnews_category_urls_are_excluded():
    config = {
        "excluded_paths": [
            "/peristiwa",
            "/kesehatan",
            "/politik",
            "/opini",
            "/tni-polri",
            "/uncategorized",
        ],
        "excluded_path_prefixes": ["/regional"],
    }

    category_urls = [
        "https://www.kanalnews.id/peristiwa/",
        "https://www.kanalnews.id/kesehatan/",
        "https://www.kanalnews.id/politik/",
        "https://www.kanalnews.id/opini/",
        "https://www.kanalnews.id/tni-polri/",
        "https://www.kanalnews.id/regional/",
        "https://www.kanalnews.id/regional/sumenep/",
        "https://www.kanalnews.id/uncategorized/",
    ]

    for url in category_urls:
        assert collector.is_non_article_url(url, config) is True


def test_kanalnews_article_url_is_not_excluded():
    config = {
        "excluded_paths": [
            "/peristiwa",
            "/kesehatan",
            "/politik",
            "/opini",
            "/tni-polri",
            "/uncategorized",
        ],
        "excluded_path_prefixes": ["/regional"],
    }

    article_url = (
        "https://www.kanalnews.id/"
        "diduga-ada-intimidasi-video-cekcok-perawat-rs-bhc-sumenep-dihapus-pemilik-akun-minta-takedown-berita/"
    )

    assert collector.is_non_article_url(article_url, config) is False


def test_memo_category_urls_are_excluded():
    config = {
        "article_path_prefixes": ["/berita/"],
    }

    category_urls = [
        "https://www.memoonline.co.id/kategori/",
        "https://www.memoonline.co.id/kategori/pemerintahan/",
        "https://www.memoonline.co.id/kategori/hukum-kriminal/",
        "https://www.memoonline.co.id/kategori/sosial/",
        "https://www.memoonline.co.id/kategori/peristiwa-daerah/",
    ]

    for url in category_urls:
        assert collector.is_non_article_url(url, config) is True


def test_memo_article_url_is_not_excluded():
    config = {
        "article_path_prefixes": ["/berita/"],
    }

    article_url = (
        "https://www.memoonline.co.id/berita/"
        "umk-lumajang-2027-naik-654-persen"
    )

    assert collector.is_non_article_url(article_url, config) is False


def test_memo_category_path_on_other_domain_is_not_excluded():
    url = "https://media-lain.test/kategori/pemerintahan/"

    assert collector.is_non_article_url(url) is False


def test_category_path_on_other_domain_is_not_excluded():
    url = "https://media-lain.test/peristiwa/"

    assert collector.is_non_article_url(url) is False


def test_extract_published_date_from_article_meta():
    html = """
    <html>
        <head>
            <meta property="article:published_time"
                  content="2026-11-19T10:00:00+07:00">
            <meta property="article:modified_time"
                  content="2026-11-20T10:00:00+07:00">
        </head>
    </html>
    """

    result = collector.extract_published_date(html)

    assert result == datetime(2026, 11, 19, 3, 0)


def test_extract_published_date_from_json_ld():
    html = """
    <html>
        <head>
            <script type="application/ld+json">
            {
                "@type": "NewsArticle",
                "datePublished": "2026-11-19T10:00:00+07:00",
                "dateModified": "2026-11-20T10:00:00+07:00"
            }
            </script>
        </head>
    </html>
    """

    result = collector.extract_published_date(html)

    assert result == datetime(2026, 11, 19, 3, 0)

def test_extract_published_date_does_not_use_modified_date():
    html = """
    <html>
        <head>
            <meta property="article:modified_time"
                  content="2026-11-20T10:00:00+07:00">
        </head>
    </html>
    """

    result = collector.extract_published_date(html)

    assert result is None

def test_extract_canonical_url_absolute():
    html = """
    <html>
        <head>
            <link rel="canonical"
                  href="https://contoh.test/berita/artikel-utama">
        </head>
    </html>
    """

    result = collector.extract_canonical_url(
        html,
        "https://contoh.test/berita/artikel-lain",
    )

    assert result == "https://contoh.test/berita/artikel-utama"


def test_extract_canonical_url_relative():
    html = """
    <html>
        <head>
            <link rel="canonical" href="/berita/artikel-utama">
        </head>
    </html>
    """

    result = collector.extract_canonical_url(
        html,
        "https://contoh.test/berita/artikel-lain",
    )

    assert result == "https://contoh.test/berita/artikel-utama"


def test_extract_canonical_url_removes_tracking_parameters():
    html = """
    <html>
        <head>
            <link rel="canonical"
                  href="https://contoh.test/artikel?id=10&utm_source=facebook">
        </head>
    </html>
    """

    result = collector.extract_canonical_url(
        html,
        "https://contoh.test/artikel",
    )

    assert result == "https://contoh.test/artikel?id=10"


def test_extract_canonical_url_missing():
    html = "<html><head></head><body>Artikel</body></html>"

    result = collector.extract_canonical_url(
        html,
        "https://contoh.test/artikel",
    )

    assert result is None


def test_extract_canonical_url_rejects_different_host():
    html = """
    <html>
        <head>
            <link rel="canonical"
                  href="https://domain-lain.test/artikel">
        </head>
    </html>
    """

    result = collector.extract_canonical_url(
        html,
        "https://contoh.test/artikel",
    )

    assert result is None


def test_extract_canonical_url_rejects_unsafe_scheme():
    html = """
    <html>
        <head>
            <link rel="canonical" href="javascript:alert(1)">
        </head>
    </html>
    """

    result = collector.extract_canonical_url(
        html,
        "https://contoh.test/artikel",
    )

    assert result is None


def test_extract_canonical_url_rejects_unsupported_port():
    html = """
    <html>
        <head>
            <link rel="canonical"
                  href="https://contoh.test:444/artikel">
        </head>
    </html>
    """

    result = collector.extract_canonical_url(
        html,
        "https://contoh.test/artikel",
    )

    assert result is None


def test_extract_canonical_url_rejects_credentials():
    html = """
    <html>
        <head>
            <link rel="canonical"
                  href="https://user:password@contoh.test/artikel">
        </head>
    </html>
    """

    result = collector.extract_canonical_url(
        html,
        "https://contoh.test/artikel",
    )

    assert result is None

def make_mock_run():
    run = MagicMock()
    run.id = 123
    run.status = "running"
    run.sources_checked = 0
    run.articles_found = 0
    run.articles_saved = 0
    run.duplicates_skipped = 0
    run.articles_failed = 0
    run.error_message = None
    return run


@patch("app.collector.SessionLocal")
def test_collection_without_active_sources(mock_session_local):
    db = MagicMock()
    run = make_mock_run()

    mock_session_local.return_value = db
    db.query.return_value.filter.return_value.all.return_value = []

    with patch.object(collector, "CollectionRun", return_value=run):
        result = collector.collect_articles(
            date(2026, 11, 18),
            date(2026, 11, 19),
        )

    assert result["status"] == "completed"
    assert result["run_id"] == 123
    assert result["sources_checked"] == 0
    assert result["articles_saved"] == 0

    db.close.assert_called_once()


@patch("app.collector.SessionLocal")
def test_collection_run_creation_failure(mock_session_local):
    db = MagicMock()
    mock_session_local.return_value = db

    db.commit.side_effect = RuntimeError("Simulasi database gagal")

    result = collector.collect_articles(
        date(2026, 11, 18),
        date(2026, 11, 19),
    )

    assert result["status"] == "failed"
    assert result["run_id"] is None
    assert "Gagal membuat CollectionRun" in result["error_message"]

    db.rollback.assert_called_once()
    db.close.assert_called_once()


@patch("app.collector.SessionLocal")
def test_collection_final_commit_failure(mock_session_local):
    db = MagicMock()
    run = make_mock_run()

    mock_session_local.return_value = db
    db.query.return_value.filter.return_value.all.return_value = []

    # Commit pertama berhasil, commit akhir gagal.
    db.commit.side_effect = [None, RuntimeError("Commit akhir gagal")]

    with patch.object(collector, "CollectionRun", return_value=run):
        result = collector.collect_articles(
            date(2026, 11, 18),
            date(2026, 11, 19),
        )

    assert result["status"] == "failed"
    assert result["run_id"] == 123
    assert "Commit akhir gagal" in result["error_message"]

    db.rollback.assert_called_once()
    db.close.assert_called_once()


@patch("app.collector.SessionLocal")
def test_collection_final_commit_failure_recovers_with_separate_session(
    mock_session_local,
):
    primary_db = MagicMock()
    recovery_db = MagicMock()
    run = make_mock_run()

    mock_session_local.side_effect = [
        primary_db,
        recovery_db,
    ]

    primary_db.query.return_value.filter.return_value.all.return_value = []

    # Commit pertama berhasil, commit akhir gagal.
    primary_db.commit.side_effect = [
        None,
        RuntimeError("Commit akhir gagal"),
    ]

    with patch.object(collector, "CollectionRun", return_value=run):
        result = collector.collect_articles(
            date(2026, 11, 18),
            date(2026, 11, 19),
        )

    assert result["status"] == "failed"
    assert result["run_id"] == 123
    assert result["recovery_attempted"] is True
    assert result["recovery_succeeded"] is True

    assert "Commit akhir gagal" in result["error_message"]

    recovery_db.query.return_value.filter.return_value.update.assert_called_once()

    update_values = (
        recovery_db.query.return_value
        .filter.return_value
        .update.call_args.args[0]
    )

    assert update_values["status"] == "failed"
    assert "observability_data" in update_values

    import json

    observability = json.loads(update_values["observability_data"])
    assert observability["schema_version"] == 1
    assert "summary" in observability
    assert "source_stats" in observability
    assert "outcomes" in observability

    recovery_db.commit.assert_called_once()
    recovery_db.rollback.assert_not_called()
    recovery_db.close.assert_called_once()

    primary_db.rollback.assert_called_once()
    primary_db.close.assert_called_once()


@patch("app.collector.SessionLocal")
def test_collection_recovery_failure_closes_separate_session(
    mock_session_local,
):
    primary_db = MagicMock()
    recovery_db = MagicMock()
    run = make_mock_run()

    mock_session_local.side_effect = [
        primary_db,
        recovery_db,
    ]

    primary_db.query.return_value.filter.return_value.all.return_value = []

    primary_db.commit.side_effect = [
        None,
        RuntimeError("Commit akhir gagal"),
    ]

    recovery_db.commit.side_effect = RuntimeError(
        "Commit pemulihan gagal"
    )

    with patch.object(collector, "CollectionRun", return_value=run):
        result = collector.collect_articles(
            date(2026, 11, 18),
            date(2026, 11, 19),
        )

    assert result["status"] == "failed"
    assert result["run_id"] == 123
    assert result["recovery_attempted"] is True
    assert result["recovery_succeeded"] is False

    recovery_db.commit.assert_called_once()
    recovery_db.rollback.assert_called_once()
    recovery_db.close.assert_called_once()

    primary_db.rollback.assert_called_once()
    primary_db.close.assert_called_once()


def test_extract_article_succeeds_after_retry():
    mock_client = MagicMock()

    mock_response = MagicMock()
    mock_response.text = "<html><body>Artikel berhasil</body></html>"
    mock_response.raise_for_status.return_value = None

    mock_client.get.side_effect = [
        httpx.ConnectError("Koneksi terputus"),
        mock_response,
    ]

    with patch.object(collector.time, "sleep") as mock_sleep:
        with patch.object(
            collector.trafilatura,
            "extract",
            return_value="Isi artikel yang berhasil",
        ):
            with patch.object(
                collector.trafilatura,
                "extract_metadata",
                return_value=None,
            ):
                result = collector.extract_article(mock_client, "https://contoh.test/artikel")

    assert result is not None
    assert result["content"] == "Isi artikel yang berhasil"
    assert mock_client.get.call_count == 2
    mock_sleep.assert_called_once_with(2)


def test_extract_article_fails_after_max_attempts():
    mock_client = MagicMock()
    mock_client.get.side_effect = httpx.ConnectError("Koneksi terputus")

    with patch.object(collector.time, "sleep") as mock_sleep:
        try:
            collector.extract_article(
                mock_client,
                "https://contoh.test/artikel",
                max_attempts=3,
            )
            assert False, "Seharusnya terjadi kegagalan koneksi"
        except httpx.TransportError:
            pass

    assert mock_client.get.call_count == 3
    assert mock_sleep.call_count == 2


def test_extract_article_single_attempt():
    mock_client = MagicMock()
    mock_client.get.side_effect = httpx.ConnectError("Koneksi terputus")

    with patch.object(collector.time, "sleep") as mock_sleep:
        try:
            collector.extract_article(
                mock_client,
                "https://contoh.test/artikel",
                max_attempts=1,
            )
            assert False, "Seharusnya terjadi kegagalan koneksi"
        except httpx.TransportError:
            pass

    assert mock_client.get.call_count == 1
    mock_sleep.assert_not_called()

def test_extract_article_returns_none_when_content_is_empty():
    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.text = "<html><body>Menu Berita</body></html>"
    mock_response.raise_for_status.return_value = None
    mock_client.get.return_value = mock_response

    with patch.object(
        collector.trafilatura,
        "extract",
        return_value=None,
    ):
        with patch.object(
            collector.trafilatura,
            "extract_metadata",
            return_value=None,
        ):
            result = collector.extract_article(
                mock_client,
                "https://contoh.test/artikel",
            )

    assert result is None


def test_extract_article_accepts_short_breaking_news():
    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.text = "<html><body>Polisi menangkap pelaku.</body></html>"
    mock_response.raise_for_status.return_value = None
    mock_client.get.return_value = mock_response

    with patch.object(
        collector.trafilatura,
        "extract",
        return_value="Polisi menangkap pelaku.",
    ):
        with patch.object(
            collector.trafilatura,
            "extract_metadata",
            return_value=None,
        ):
            result = collector.extract_article(
                mock_client,
                "https://contoh.test/berita-singkat",
            )

    assert result is not None
    assert result["content"] == "Polisi menangkap pelaku."


def test_extract_article_returns_none_when_content_extraction_raises():
    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.text = "<html><body>Artikel berita</body></html>"
    mock_response.raise_for_status.return_value = None
    mock_client.get.return_value = mock_response

    with patch.object(
        collector.trafilatura,
        "extract",
        side_effect=ValueError("Ekstraksi gagal"),
    ):
        result = collector.extract_article(
            mock_client,
            "https://contoh.test/artikel",
        )

    assert result is None


def test_extract_article_keeps_content_when_metadata_extraction_raises():
    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.text = "<html><body>Isi berita lengkap</body></html>"
    mock_response.raise_for_status.return_value = None
    mock_client.get.return_value = mock_response

    with patch.object(
        collector.trafilatura,
        "extract",
        return_value="Isi berita lengkap mengenai peristiwa daerah.",
    ):
        with patch.object(
            collector.trafilatura,
            "extract_metadata",
            side_effect=ValueError("Metadata gagal"),
        ):
            result = collector.extract_article(
                mock_client,
                "https://contoh.test/artikel",
            )

    assert result is not None
    assert result["content"] == (
        "Isi berita lengkap mengenai peristiwa daerah."
    )
    assert result["title"] is None
    assert result["author"] is None
    assert result["description"] is None


def test_extract_article_allows_missing_title_metadata():
    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.text = "<html><body>Isi berita lengkap</body></html>"
    mock_response.raise_for_status.return_value = None
    mock_client.get.return_value = mock_response

    with patch.object(
        collector.trafilatura,
        "extract",
        return_value="Isi berita lengkap mengenai peristiwa daerah.",
    ):
        with patch.object(
            collector.trafilatura,
            "extract_metadata",
            return_value=None,
        ):
            result = collector.extract_article(
                mock_client,
                "https://contoh.test/artikel",
            )

    assert result is not None
    assert result["content"] == (
        "Isi berita lengkap mengenai peristiwa daerah."
    )
    assert result["title"] is None
    assert result["author"] is None
    assert result["description"] is None

def test_extract_article_allows_missing_optional_metadata():
    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.text = "<html><body>Isi berita</body></html>"
    mock_response.raise_for_status.return_value = None
    mock_client.get.return_value = mock_response

    metadata = MagicMock()
    metadata.title = "Judul Berita"
    metadata.author = None
    metadata.description = None

    with patch.object(
        collector.trafilatura,
        "extract",
        return_value="Isi berita yang berhasil diekstrak.",
    ):
        with patch.object(
            collector.trafilatura,
            "extract_metadata",
            return_value=metadata,
        ):
            result = collector.extract_article(
                mock_client,
                "https://contoh.test/artikel",
            )

    assert result is not None
    assert result["title"] == "Judul Berita"
    assert result["author"] is None
    assert result["description"] is None

def _run_collection_retry_test(
    extract_side_effect,
    article_query_results,
    candidate_date=None,
    candidate_date_source=None,
    article_published_at="default",
    sitemap_candidates=None,
    sitemap_roots=None,
    rss_candidates=None,
    source_name="Media Uji",
    source_base_url="https://media-uji.test",
    source_operational_config=None,
    return_sitemap_mock=False,
    return_rss_mocks=False,
    content_query_result=None,
    commit_side_effect=None,
    retry_client_error=None,
):
    from contextlib import ExitStack
    from datetime import datetime, time as datetime_time

    source = MagicMock()
    source.id = 7
    source.name = source_name
    source.base_url = source_base_url
    source.operational_config = source_operational_config

    run = MagicMock()
    run.id = 123
    run.status = "running"
    run.date_from = datetime(2026, 11, 18, 17, 0)
    run.date_to = datetime(2026, 11, 19, 17, 0)

    run.sources_checked = 0
    run.articles_found = 0
    run.articles_saved = 0
    run.duplicates_skipped = 0
    run.articles_failed = 0
    run.error_message = None

    db = MagicMock()
    if commit_side_effect is not None:
        db.commit.side_effect = commit_side_effect

    source_query = MagicMock()
    source_query.filter.return_value = source_query
    source_query.all.return_value = [source]
    source_query.first.return_value = source

    article_query = MagicMock()
    article_query.filter.return_value = article_query

    article_query_result_iter = iter(article_query_results)

    def next_article_query_result():
        try:
            return next(article_query_result_iter)
        except StopIteration:
            return None

    article_query.first.side_effect = next_article_query_result

    def query_side_effect(model):
        if model is collector.MediaSource:
            return source_query
        return article_query

    db.query.side_effect = query_side_effect

    # Client utama dan retry harus merupakan dua objek berbeda.
    main_client = MagicMock()
    main_context = MagicMock()
    main_context.__enter__.return_value = main_client

    retry_client = MagicMock()
    retry_context = MagicMock()
    retry_context.__enter__.return_value = retry_client

    robots = MagicMock()
    robots.can_fetch.return_value = True

    candidate = {
        "url": "https://media-uji.test/artikel/contoh",
        "title": "Judul Kandidat",
        "date": candidate_date,
        "date_source": candidate_date_source,
    }

    if rss_candidates is None:
        rss_candidates = [candidate]

    if sitemap_candidates is None:
        sitemap_candidates = []

    if article_published_at == "default":
        article_published_at = datetime(2026, 11, 19, 10, 0)

    article = {
        "title": "Judul Artikel Uji",
        "published_at": article_published_at,
        "content": "Isi artikel untuk pengujian retry.",
        "description": "Ringkasan artikel uji.",
        "author": "Redaksi",
    }

    sitemap_urls = (
        sitemap_roots
        if sitemap_roots is not None
        else (
            ["https://media-uji.test/sitemap.xml"]
            if sitemap_candidates or return_sitemap_mock
            else []
        )
    )
    with ExitStack() as stack:
        stack.enter_context(
            patch("app.collector.SessionLocal", return_value=db)
        )
        stack.enter_context(
            patch("app.collector.CollectionRun", return_value=run)
        )
        stack.enter_context(
            patch(
                "app.collector.httpx.Client",
                side_effect=[
                    main_context,
                    (
                        retry_client_error
                        if retry_client_error is not None
                        else retry_context
                    ),
                ],
            )
        )
        stack.enter_context(
            patch("app.collector.get_robots_parser", return_value=robots)
        )
        stack.enter_context(
            patch(
                "app.collector.discover_sitemaps",
                return_value=sitemap_urls,
            )
        )
        discover_rss_mock = stack.enter_context(
            patch(
                "app.collector.discover_rss_urls",
                return_value=[],
            )
        )
        sitemap_mock = stack.enter_context(
            patch(
                "app.collector.collect_sitemap_urls",
                return_value=sitemap_candidates,
            )
        )
        collect_rss_mock = stack.enter_context(
            patch(
                "app.collector.collect_rss_urls",
                return_value=rss_candidates,
            )
        )
        stack.enter_context(
            patch("app.collector.is_non_article_url", return_value=False)
        )
        stack.enter_context(
            patch("app.collector.time.sleep")
        )
        extract_mock = stack.enter_context(
            patch(
                "app.collector.extract_article",
                side_effect=extract_side_effect,
            )
        )
        stack.enter_context(
            patch(
                "app.collector.find_existing_content",
                return_value=content_query_result,
            )
        )
        result = collector.collect_articles(
            date(2026, 11, 19),
            date(2026, 11, 19),
        )
    if return_rss_mocks:
        return (
            result,
            db,
            extract_mock,
            discover_rss_mock,
            collect_rss_mock,
        )

    if return_sitemap_mock:
        return result, db, extract_mock, sitemap_mock

    return result, db, extract_mock

def test_retry_client_failure_preserves_observability_data():
    result, db, _ = _run_collection_retry_test(
        extract_side_effect=collector.httpx.TransportError(
            "Koneksi artikel terputus"
        ),
        article_query_results=[None],
        retry_client_error=RuntimeError(
            "Simulasi kegagalan client retry"
        ),
    )

    import json

    assert result["status"] == "failed"
    assert result["run_id"] == 123
    assert "Simulasi kegagalan client retry" in (
        result["error_message"]
    )

    assert result["observability_data"]

    observability = json.loads(
        result["observability_data"]
    )

    assert observability["schema_version"] == 1

    assert observability["summary"]["sources_checked"] == 1

    assert len(observability["source_stats"]) == 1

    source_stats = observability["source_stats"][0]

    assert source_stats["source_id"] == 7
    assert source_stats["source"] == "Media Uji"

    assert observability["outcomes"]["queued_for_retry"] == 1

    assert result["outcomes"]["queued_for_retry"] == 1

    assert db.rollback.call_count == 2
    db.close.assert_called_once()

def test_sitemap_scan_state_is_shared_across_root_sitemaps():
    roots = [
        "https://media-uji.test/sitemap-1.xml",
        "https://media-uji.test/sitemap-2.xml",
    ]

    candidate = {
        "url": "https://media-uji.test/artikel/contoh",
        "title": "Judul Kandidat",
        "date": datetime(2026, 11, 19, 10, 0),
        "date_source": "sitemap_lastmod",
    }

    with patch.object(
        collector,
        "MAX_CONFIGURED_CANDIDATES_PER_SOURCE",
        3,
    ):
        (
            result,
            db,
            extract_mock,
            sitemap_mock,
        ) = _run_collection_retry_test(
            extract_side_effect=[],
            article_query_results=[],
            sitemap_candidates=[candidate],
            rss_candidates=[],
            sitemap_roots=roots,
            return_sitemap_mock=True,
        )

    assert result["status"] == "completed"
    assert sitemap_mock.call_count == 2

    first_state = sitemap_mock.call_args_list[0].kwargs.get(
        "_scan_state"
    )
    second_state = sitemap_mock.call_args_list[1].kwargs.get(
        "_scan_state"
    )

    assert first_state is not None
    assert second_state is first_state
    assert first_state == {"count": 0}


def test_memo_online_skips_rss_discovery():
    (
        result,
        db,
        extract_mock,
        discover_rss_mock,
        collect_rss_mock,
    ) = _run_collection_retry_test(
        extract_side_effect=[],
        article_query_results=[],
        sitemap_candidates=[],
        rss_candidates=[],
        source_name="MEMO Online",
        source_base_url="https://www.memoonline.co.id",
        source_operational_config={
            "rss_enabled": False,
        },
        return_rss_mocks=True,
    )

    assert result["status"] == "completed"
    discover_rss_mock.assert_not_called()
    collect_rss_mock.assert_not_called()

def test_other_sources_still_use_rss_discovery():
    (
        result,
        db,
        extract_mock,
        discover_rss_mock,
        collect_rss_mock,
    ) = _run_collection_retry_test(
        extract_side_effect=[],
        article_query_results=[],
        sitemap_candidates=[],
        rss_candidates=[],
        source_name="Media Uji",
        source_base_url="https://media-uji.test",
        return_rss_mocks=True,
    )

    assert result["status"] == "completed"
    discover_rss_mock.assert_called_once()
    collect_rss_mock.assert_called_once()

def test_retry_queue_saves_article_successfully():
    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            httpx.ConnectError("Koneksi awal gagal"),
            {
                "title": "Judul Artikel Uji",
                "published_at": __import__("datetime").datetime(
                    2026, 11, 19, 10, 0
                ),
                "content": "Isi artikel untuk pengujian retry.",
                "description": "Ringkasan artikel uji.",
                "author": "Redaksi",
            },
        ],
        article_query_results=[None, None],
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 1
    assert result["articles_failed"] == 0
    assert db.add.call_count == 2
    assert extract_mock.call_count == 2
    assert extract_mock.call_args_list[1].kwargs["max_attempts"] == 1


def test_normal_collection_persists_extraction_method():
    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            {
                "title": "Artikel Normal",
                "published_at": datetime(2026, 11, 19, 10, 0),
                "content": "Isi artikel normal untuk pengujian.",
                "description": "Ringkasan",
                "author": "Redaksi",
                "extraction_method": "trafilatura",
            },
        ],
        article_query_results=[None, None],
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 1

    saved_article = next(
        call.args[0]
        for call in db.add.call_args_list
        if isinstance(call.args[0], collector.NewsArticle)
    )

    metadata = __import__("json").loads(
        saved_article.extra_metadata
    )
    assert metadata["extraction_method"] == "trafilatura"


def test_retry_collection_persists_extraction_method():
    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            httpx.ConnectError("Koneksi awal gagal"),
            {
                "title": "Artikel Retry",
                "published_at": datetime(2026, 11, 19, 10, 0),
                "content": "Isi artikel retry untuk pengujian.",
                "description": "Ringkasan",
                "author": "Redaksi",
                "extraction_method": "semantic_fallback",
            },
        ],
        article_query_results=[None, None],
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 1

    saved_article = next(
        call.args[0]
        for call in db.add.call_args_list
        if isinstance(call.args[0], collector.NewsArticle)
    )

    metadata = __import__("json").loads(
        saved_article.extra_metadata
    )
    assert metadata["extraction_method"] == "semantic_fallback"


def test_retry_queue_counts_failed_retry():
    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            httpx.ConnectError("Koneksi awal gagal"),
            httpx.ConnectError("Retry tetap gagal"),
        ],
        article_query_results=[None, None],
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 0
    assert result["articles_failed"] == 1
    assert db.add.call_count == 1
    assert extract_mock.call_count == 2


def test_retry_queue_skips_existing_canonical_url():
    existing_article = MagicMock()

    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            httpx.ConnectError("Koneksi awal gagal"),
        ],
        article_query_results=[None, existing_article],
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 0
    assert result["duplicates_skipped"] == 1
    assert db.add.call_count == 1
    assert extract_mock.call_count == 1


def test_retry_queue_accepts_same_content_with_different_url():
    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            httpx.ConnectError("Koneksi awal gagal"),
            {
                "title": "Judul Artikel Uji",
                "published_at": datetime(2026, 11, 19, 10, 0),
                "content": "Isi artikel untuk pengujian retry.",
                "description": "Ringkasan artikel uji.",
                "author": "Redaksi",
            },
        ],
        article_query_results=[None, None],
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 1
    assert result["duplicates_skipped"] == 0
    assert db.add.call_count == 2
    assert extract_mock.call_count == 2



def test_merge_candidates_preserves_first_rss_published_date():
    first_rss = {
        "url": "https://media-uji.test/artikel/contoh",
        "title": "Judul RSS Pertama",
        "date": datetime(2026, 11, 19, 10, 0),
        "date_source": "rss_published",
    }

    second_rss = {
        "url": "https://media-uji.test/artikel/contoh?utm_source=feed",
        "title": "Judul RSS Kedua",
        "date": datetime(2026, 11, 20, 10, 0),
        "date_source": "rss_published",
    }

    result = collector._merge_candidates([
        first_rss,
        second_rss,
    ])

    assert len(result) == 1
    assert result[0]["date"] == first_rss["date"]
    assert result[0]["date_source"] == "rss_published"


def test_merge_candidates_rss_published_overrides_sitemap_lastmod():
    sitemap_candidate = {
        "url": "https://media-uji.test/artikel/contoh",
        "title": "Judul Sitemap",
        "date": datetime(2026, 11, 18, 10, 0),
        "date_source": "sitemap_lastmod",
    }

    rss_candidate = {
        "url": "https://media-uji.test/artikel/contoh",
        "title": "Judul RSS",
        "date": datetime(2026, 11, 19, 10, 0),
        "date_source": "rss_published",
    }

    result = collector._merge_candidates([
        rss_candidate,
        sitemap_candidate,
    ])

    assert len(result) == 1
    assert result[0]["date"] == rss_candidate["date"]
    assert result[0]["date_source"] == "rss_published"


def test_rss_published_takes_priority_over_sitemap_lastmod():
    sitemap_candidate = {
        "url": "https://media-uji.test/artikel/contoh",
        "title": "Judul dari Sitemap",
        "date": datetime(2026, 11, 18, 10, 0),
        "date_source": "sitemap_lastmod",
    }

    rss_candidate = {
        "url": "https://media-uji.test/artikel/contoh",
        "title": "Judul dari RSS",
        "date": datetime(2026, 11, 19, 10, 0),
        "date_source": "rss_published",
    }

    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            {
                "title": "Judul Artikel Uji",
                "published_at": None,
                "content": "Konten artikel RSS.",
                "description": "Ringkasan",
                "author": "Redaksi",
            }
        ],
        article_query_results=[None, None],
        sitemap_candidates=[sitemap_candidate],
        rss_candidates=[rss_candidate],
    )

    assert result["status"] == "completed"
    assert result["articles_found"] == 1
    assert result["articles_saved"] == 1
    assert result["articles_failed"] == 0
    assert db.add.call_count == 2


def test_page_publication_date_takes_priority_over_rss_date():
    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            {
                "title": "Judul Artikel Uji",
                "published_at": datetime(2026, 11, 18, 10, 0),
                "content": "Konten artikel dengan tanggal lama.",
                "description": "Ringkasan",
                "author": "Redaksi",
            }
        ],
        article_query_results=[None],
        candidate_date=datetime(2026, 11, 19, 10, 0),
        candidate_date_source="rss_published",
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 0
    assert result["articles_failed"] == 0
    assert db.add.call_count == 1


def test_sitemap_lastmod_is_not_used_as_publication_date():
    sitemap_candidate = {
        "url": "https://media-uji.test/artikel/contoh",
        "title": "Judul dari Sitemap",
        "date": datetime(2026, 11, 19, 10, 0),
        "date_source": "sitemap_lastmod",
    }

    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            {
                "title": "Judul Artikel Uji",
                "published_at": None,
                "content": "Konten tanpa tanggal publikasi.",
                "description": "Ringkasan",
                "author": "Redaksi",
            }
        ],
        article_query_results=[None],
        sitemap_candidates=[sitemap_candidate],
        rss_candidates=[],
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 0
    assert result["articles_failed"] == 1
    assert db.add.call_count == 1


def test_retry_uses_separate_http_client():
    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            httpx.ConnectError("Koneksi awal gagal"),
            {
                "title": "Judul Artikel Uji",
                "published_at": datetime(2026, 11, 19, 10, 0),
                "content": "Isi artikel untuk pengujian retry.",
                "description": "Ringkasan",
                "author": "Redaksi",
            },
        ],
        article_query_results=[None, None, None],
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 1
    assert extract_mock.call_count == 2

    main_client = extract_mock.call_args_list[0].args[0]
    retry_client = extract_mock.call_args_list[1].args[0]

    assert main_client is not retry_client

def test_collection_respects_max_articles_per_source():
    candidates = [
        {
            "url": f"https://media-uji.test/artikel/{i}",
            "title": f"Judul Kandidat {i}",
            "date": datetime(2026, 11, 19, 10, 0),
            "date_source": "rss_published",
        }
        for i in range(7)
    ]

    articles = [
        {
            "title": f"Judul Artikel {i}",
            "published_at": datetime(2026, 11, 19, 10, 0),
            "content": f"Konten unik artikel nomor {i}.",
            "description": "Ringkasan",
            "author": "Redaksi",
        }
        for i in range(7)
    ]

    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=articles,
        article_query_results=[None] * 14,
        rss_candidates=candidates,
    )

    assert result["status"] == "completed"
    assert result["articles_found"] == 7
    assert result["articles_saved"] == 5
    assert result["articles_failed"] == 0
    assert extract_mock.call_count == 5

    # Satu pemanggilan untuk CollectionRun dan lima artikel.
    assert db.add.call_count == 6


def test_memo_sitemap_candidate_limit_is_50():
    result, db, extract_mock, sitemap_mock = (
        _run_collection_retry_test(
            extract_side_effect=[],
            article_query_results=[],
            sitemap_candidates=[],
            rss_candidates=[],
            source_name="MEMO Online",
            source_base_url="https://www.memoonline.co.id",
            source_operational_config={
                "sitemap_candidate_limit": 50,
            },
            return_sitemap_mock=True,
        )
    )

    assert result["status"] == "completed"
    sitemap_mock.assert_called_once()

    assert (
        sitemap_mock.call_args.kwargs["max_urls"]
        == collector.MAX_CONFIGURED_CANDIDATES_PER_SOURCE
        == 500
    )

    assert (
        sitemap_mock.call_args.kwargs["operational_config"]["sitemap_candidate_limit"]
        == 50
    )

def test_other_source_sitemap_has_no_special_candidate_limit():
    result, db, extract_mock, sitemap_mock = (
        _run_collection_retry_test(
            extract_side_effect=[],
            article_query_results=[],
            sitemap_candidates=[],
            rss_candidates=[],
            source_name="Media Uji",
            source_base_url="https://media-uji.test",
            return_sitemap_mock=True,
        )
    )

    assert result["status"] == "completed"
    sitemap_mock.assert_called_once()

    assert (
        sitemap_mock.call_args.kwargs["max_urls"]
        == collector.MAX_CONFIGURED_CANDIDATES_PER_SOURCE
        == 500
    )


def test_generate_content_hash_ignores_whitespace_variations():
    content_a = "Berita ini membahas pembangunan jalan."
    content_b = "  Berita ini membahas\n\npembangunan   jalan.  "

    assert (
        collector.generate_content_hash(content_a)
        == collector.generate_content_hash(content_b)
    )


def test_generate_content_hash_detects_different_content():
    content_a = "Berita membahas pembangunan jalan."
    content_b = "Berita membahas pembangunan jembatan."

    assert (
        collector.generate_content_hash(content_a)
        != collector.generate_content_hash(content_b)
    )


def test_generate_content_hash_returns_sha256_hex():
    content = "Berita pembangunan daerah."

    result = collector.generate_content_hash(content)

    assert len(result) == 64
    assert all(char in "0123456789abcdef" for char in result)

def test_retry_skips_identical_content_from_same_source():
    existing_article = MagicMock()

    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            httpx.ConnectError("Koneksi awal gagal"),
            {
                "title": "Judul Artikel Uji",
                "published_at": datetime(2026, 11, 19, 10, 0),
                "content": "Isi artikel untuk pengujian retry.",
            },
        ],
        article_query_results=[None, None],
        content_query_result=existing_article,
    )

    assert result["articles_saved"] == 0
    assert result["duplicates_skipped"] == 1
    assert db.add.call_count == 1


def test_retry_accepts_different_content_from_same_source():
    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            httpx.ConnectError("Koneksi awal gagal"),
            {
                "title": "Judul Artikel Uji",
                "published_at": datetime(2026, 11, 19, 10, 0),
                "content": "Konten artikel yang berbeda.",
            },
        ],
        article_query_results=[None, None],
    )

    assert result["articles_saved"] == 1
    assert result["duplicates_skipped"] == 0
    assert db.add.call_count == 2


def test_content_deduplication_is_scoped_to_source():
    db = MagicMock()
    query = MagicMock()
    db.query.return_value = query
    query.filter.return_value = query

    collector.find_existing_content(db, 7, "hash-uji")

    filters = query.filter.call_args.args

    assert len(filters) == 2
    assert str(filters[0]) == "news_articles.source_id = :source_id_1"
    assert str(filters[1]) == "news_articles.content_hash = :content_hash_1"


def test_is_canonical_url_integrity_error_detects_sqlite_unique_conflict():
    class FakeIntegrityError:
        orig = Exception(
            "UNIQUE constraint failed: "
            "news_articles.source_id, news_articles.canonical_url"
        )

    assert collector.is_canonical_url_integrity_error(
        FakeIntegrityError()
    ) is True


def test_is_canonical_url_integrity_error_rejects_other_constraints():
    class FakeIntegrityError:
        orig = Exception(
            "NOT NULL constraint failed: news_articles.title"
        )

    assert collector.is_canonical_url_integrity_error(
        FakeIntegrityError()
    ) is False


def test_normal_collection_treats_canonical_url_integrity_error_as_duplicate():
    integrity_error = IntegrityError(
        "INSERT",
        {},
        Exception(
            "UNIQUE constraint failed: "
            "news_articles.source_id, news_articles.canonical_url"
        ),
    )

    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            {
                "title": "Judul Artikel",
                "content": "Isi artikel untuk pengujian.",
                "author": "Redaksi",
                "published_at": datetime(2026, 11, 19, 10, 0),
            }
        ],
        article_query_results=[None],
        commit_side_effect=[
            None,              # Commit CollectionRun awal
            integrity_error,   # Commit artikel mengalami konflik URL
            None,              # Commit akhir CollectionRun
        ],
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 0
    assert result["duplicates_skipped"] == 1
    assert result["articles_failed"] == 0

def test_retry_treats_canonical_url_integrity_error_as_duplicate():
    integrity_error = IntegrityError(
        "INSERT",
        {},
        Exception(
            "UNIQUE constraint failed: "
            "news_articles.source_id, news_articles.canonical_url"
        ),
    )

    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            httpx.ConnectError("Simulasi koneksi gagal"),
            {
                "title": "Judul Artikel",
                "content": "Isi artikel untuk pengujian retry.",
                "author": "Redaksi",
                "published_at": datetime(2026, 11, 19, 10, 0),
            },
        ],
        article_query_results=[None, None],
        commit_side_effect=[
            None,              # Commit CollectionRun awal
            integrity_error,   # Commit artikel saat retry
            None,              # Commit akhir CollectionRun
        ],
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 0
    assert result["duplicates_skipped"] == 1
    assert result["articles_failed"] == 0


def test_is_content_hash_integrity_error_detects_sqlite_unique_conflict():
    class FakeIntegrityError:
        orig = Exception(
            "UNIQUE constraint failed: "
            "news_articles.source_id, news_articles.content_hash"
        )

    assert collector.is_content_hash_integrity_error(
        FakeIntegrityError()
    ) is True


def test_normal_collection_treats_content_hash_integrity_error_as_duplicate():
    integrity_error = IntegrityError(
        "INSERT",
        {},
        Exception(
            "UNIQUE constraint failed: "
            "news_articles.source_id, news_articles.content_hash"
        ),
    )

    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            {
                "title": "Judul Artikel",
                "content": "Isi artikel untuk pengujian.",
                "author": "Redaksi",
                "published_at": datetime(2026, 11, 19, 10, 0),
            }
        ],
        article_query_results=[None],
        commit_side_effect=[
            None,              # Commit CollectionRun awal
            integrity_error,   # Konflik content_hash
            None,              # Commit akhir CollectionRun
        ],
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 0
    assert result["duplicates_skipped"] == 1
    assert result["articles_failed"] == 0


def test_retry_treats_content_hash_integrity_error_as_duplicate():
    integrity_error = IntegrityError(
        "INSERT",
        {},
        Exception(
            "UNIQUE constraint failed: "
            "news_articles.source_id, news_articles.content_hash"
        ),
    )

    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            httpx.ConnectError("Simulasi koneksi gagal"),
            {
                "title": "Judul Artikel",
                "content": "Isi artikel untuk pengujian retry.",
                "author": "Redaksi",
                "published_at": datetime(2026, 11, 19, 10, 0),
            },
        ],
        article_query_results=[None, None],
        commit_side_effect=[
            None,              # Commit CollectionRun awal
            integrity_error,   # Konflik content_hash saat retry
            None,              # Commit akhir CollectionRun
        ],
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 0
    assert result["duplicates_skipped"] == 1
    assert result["articles_failed"] == 0


def test_normal_collection_counts_other_integrity_error_as_failure():
    integrity_error = IntegrityError(
        "INSERT",
        {},
        Exception("NOT NULL constraint failed: news_articles.title"),
    )

    result, db, extract_mock = _run_collection_retry_test(
        extract_side_effect=[
            {
                "title": "Judul Artikel",
                "content": "Isi artikel untuk pengujian.",
                "author": "Redaksi",
                "published_at": datetime(2026, 11, 19, 10, 0),
            }
        ],
        article_query_results=[None],
        commit_side_effect=[
            None,
            integrity_error,
            None,
        ],
    )

    assert result["status"] == "completed"
    assert result["articles_saved"] == 0
    assert result["duplicates_skipped"] == 0
    assert result["articles_failed"] == 1

def test_parse_date_handles_wib_to_utc_date_boundary():
    result = collector.parse_date(
        "2026-11-19T01:00:00+07:00"
    )

    assert result == datetime(2026, 11, 18, 18, 0)

def test_wib_day_start_converts_to_utc():
    result = collector._wib_day_start_utc(
        date(2026, 12, 7)
    )

    assert result == datetime(2026, 12, 6, 17, 0)


def test_is_date_in_range_uses_inclusive_start():
    start = datetime(2026, 12, 6, 17, 0)
    end = datetime(2026, 12, 7, 17, 0)

    assert collector.is_date_in_range(start, start, end)


def test_is_date_in_range_excludes_end_boundary():
    start = datetime(2026, 12, 6, 17, 0)
    end = datetime(2026, 12, 7, 17, 0)

    assert not collector.is_date_in_range(end, start, end)


def test_extract_semantic_article_content_from_article_element():
    html = """
    <html>
        <body>
            <nav>Menu utama Berita Nasional</nav>
            <article>
                <h1>Judul berita</h1>
                <p>Polisi mengungkap kasus pencurian di wilayah setempat.</p>
                <p>Proses penyelidikan masih berlangsung.</p>
                <div class="related-news">Berita terkait lainnya</div>
            </article>
            <footer>Hak cipta dan informasi situs</footer>
        </body>
    </html>
    """

    result = collector._extract_semantic_article_content(html)

    assert result is not None
    assert "Polisi mengungkap kasus pencurian" in result
    assert "Menu utama" not in result
    assert "Hak cipta" not in result
    assert "Berita terkait" not in result


def test_extract_semantic_article_content_from_main_element():
    html = """
    <html>
        <body>
            <main>
                <h1>Berita daerah</h1>
                <p>Pemerintah daerah mengumumkan kebijakan baru.</p>
            </main>
        </body>
    </html>
    """

    result = collector._extract_semantic_article_content(html)

    assert result is not None
    assert "Pemerintah daerah" in result


def test_extract_semantic_article_content_rejects_generic_body():
    html = """
    <html>
        <body>
            <div class="container">
                Menu berita
                Berita populer
                Informasi situs
            </div>
        </body>
    </html>
    """

    result = collector._extract_semantic_article_content(html)

    assert result is None

def test_extract_semantic_article_content_does_not_duplicate_nested_article():
    html = """
    <html>
        <body>
            <main>
                <h1>Berita Utama</h1>
                <article>
                    <p>Isi berita yang harus muncul satu kali.</p>
                </article>
            </main>
        </body>
    </html>
    """

    content = collector._extract_semantic_article_content(html)

    assert content is not None
    assert content.count("Isi berita yang harus muncul satu kali.") == 1


def test_get_validated_article_content_strips_whitespace():
    article = {"content": "  Isi berita yang valid  "}

    result = collector._get_validated_article_content(article)

    assert result == "Isi berita yang valid"


def test_get_validated_article_content_rejects_empty_content():
    article = {"content": "   "}

    result = collector._get_validated_article_content(article)

    assert result is None


def test_get_validated_article_content_rejects_invalid_content():
    assert collector._get_validated_article_content(None) is None
    assert collector._get_validated_article_content({}) is None
    assert collector._get_validated_article_content(
        {"content": None}
    ) is None
    assert collector._get_validated_article_content(
        {"content": 123}
    ) is None

def test_collector_uses_shared_validation_safe_get():
    from app import collector
    from app import source_validation

    assert collector.validation_safe_get is source_validation.safe_get
