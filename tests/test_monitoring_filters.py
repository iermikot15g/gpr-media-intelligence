from datetime import datetime
from types import SimpleNamespace

from app.main import filter_monitoring_matches


def make_match(
    title,
    source_id,
    priority="high",
    published_at=datetime(2026, 11, 20, 10, 0),
    summary="",
    content="",
    keywords=None,
):
    article = SimpleNamespace(
        title=title,
        summary=summary,
        content=content,
        source_id=source_id,
        published_at=published_at,
    )
    return {
        "article": article,
        "source": SimpleNamespace(name=f"Media {source_id}"),
        "relevance_level": priority,
        "matched_keywords": keywords or [],
    }


def sample_matches():
    return [
        make_match("Pembangunan Jalan", 1, "high", keywords=["pembangunan jalan"]),
        make_match("Jembatan Daerah", 2, "medium", datetime(2026, 11, 18), content="Infrastruktur", keywords=["jembatan"]),
        make_match("Berita Infrastruktur", 1, "review", None, summary="Infrastruktur daerah", keywords=["infrastruktur"]),
    ]


def test_filter_by_priority():
    result = filter_monitoring_matches(sample_matches(), priority="high")
    assert len(result) == 1
    assert result[0]["relevance_level"] == "high"


def test_filter_by_source():
    result = filter_monitoring_matches(sample_matches(), source_id=2)
    assert len(result) == 1
    assert result[0]["article"].source_id == 2


def test_filter_by_publication_date_inclusive():
    result = filter_monitoring_matches(
        sample_matches(),
        date_from=datetime(2026, 11, 18).date(),
        date_to=datetime(2026, 11, 20).date(),
    )
    assert len(result) == 2


def test_date_filter_excludes_articles_without_publication_date():
    result = filter_monitoring_matches(
        sample_matches(),
        date_from=datetime(2026, 11, 1).date(),
    )
    assert all(item["article"].published_at is not None for item in result)


def test_search_matches_title_summary_content_and_keywords_case_insensitively():
    assert len(filter_monitoring_matches(sample_matches(), search_term="JALAN")) == 1
    assert len(filter_monitoring_matches(sample_matches(), search_term="daerah")) == 2
    assert len(filter_monitoring_matches(sample_matches(), search_term="infrastruktur")) == 2


def test_combined_filters_are_applied_together():
    result = filter_monitoring_matches(
        sample_matches(),
        priority="high",
        source_id=1,
        date_from=datetime(2026, 11, 20).date(),
        date_to=datetime(2026, 11, 20).date(),
        search_term="pembangunan",
    )
    assert len(result) == 1
    assert result[0]["article"].title == "Pembangunan Jalan"


def test_filter_does_not_mutate_original_matches():
    matches = sample_matches()
    original_count = len(matches)
    filter_monitoring_matches(matches, priority="high")
    assert len(matches) == original_count
