from datetime import date, datetime
from types import SimpleNamespace

import pytest

from app.analysis.priority import analyze_priority


def make_article(article_id, source_id, published_at):
    return SimpleNamespace(
        id=article_id,
        source_id=source_id,
        published_at=published_at,
        collected_at=published_at,
        title=f"Artikel {article_id}",
        summary="",
        content="",
        source=None,
    )


def make_match(article, level, score, topic_name):
    labels = {
        "high": "Prioritas tinggi",
        "medium": "Prioritas sedang",
        "review": "Perlu ditinjau",
    }

    return {
        "article": article,
        "source": None,
        "relevance_level": level,
        "relevance_score": score,
        "relevance_label": labels[level],
        "relevance_reasons": [],
        "matched_keywords": [topic_name],
    }


@pytest.fixture
def priority_data():
    topics = [
        SimpleNamespace(id=1, name="Infrastruktur", is_active=True),
        SimpleNamespace(id=2, name="Pendidikan", is_active=True),
        SimpleNamespace(id=3, name="Nonaktif", is_active=False),
    ]

    shared_article = make_article(
        1, 1, datetime(2026, 11, 20, 10)
    )

    article_high = make_article(
        2, 1, datetime(2026, 11, 21, 10)
    )

    article_medium = make_article(
        3, 2, datetime(2026, 11, 22, 10)
    )

    article_review = make_article(
        4, 2, datetime(2026, 11, 20, 12)
    )

    article_previous = make_article(
        5, 1, datetime(2026, 11, 19, 10)
    )

    match_map = {
        1: [
            make_match(shared_article, "medium", 5, "Infrastruktur"),
            make_match(article_high, "high", 9, "Infrastruktur"),
            make_match(article_previous, "high", 8, "Infrastruktur"),
        ],
        2: [
            make_match(shared_article, "high", 8, "Pendidikan"),
            make_match(article_medium, "medium", 4, "Pendidikan"),
            make_match(article_review, "review", 2, "Pendidikan"),
        ],
        3: [],
    }

    def match_function(topic):
        return match_map[topic.id]

    return topics, match_function


def test_priority_counts_unique_articles(priority_data):
    topics, match_function = priority_data

    result = analyze_priority(
        topics,
        match_function,
        date(2026, 11, 20),
        date(2026, 11, 22),
    )

    assert result["summary"]["total_articles"] == 4
    assert result["summary"]["high"] == 2
    assert result["summary"]["medium"] == 1
    assert result["summary"]["review"] == 1


def test_shared_article_uses_highest_priority(priority_data):
    topics, match_function = priority_data

    result = analyze_priority(
        topics,
        match_function,
        date(2026, 11, 20),
        date(2026, 11, 22),
    )

    shared = next(
        item for item in result["articles"]
        if item["article"].id == 1
    )

    assert shared["relevance_level"] == "high"
    assert shared["relevance_score"] == 8
    assert "Infrastruktur" in shared["topic_names"]
    assert "Pendidikan" in shared["topic_names"]


def test_priority_articles_are_sorted(priority_data):
    topics, match_function = priority_data

    result = analyze_priority(
        topics,
        match_function,
        date(2026, 11, 20),
        date(2026, 11, 22),
    )

    levels = [
        item["relevance_level"]
        for item in result["articles"]
    ]

    assert levels == ["high", "high", "medium", "review"]


def test_previous_period_priority_counts(priority_data):
    topics, match_function = priority_data

    result = analyze_priority(
        topics,
        match_function,
        date(2026, 11, 20),
        date(2026, 11, 22),
    )

    high = next(
        item for item in result["priority_distribution"]
        if item["level"] == "high"
    )

    assert high["previous_period_articles"] == 1
    assert high["change_percentage"] == 100.0


def test_daily_trend_includes_zero_days(priority_data):
    topics, match_function = priority_data

    result = analyze_priority(
        topics,
        match_function,
        date(2026, 11, 20),
        date(2026, 11, 22),
    )

    assert len(result["daily_trend"]) == 3
    assert result["daily_trend"][0]["high"] == 1
    assert result["daily_trend"][0]["review"] == 1
    assert result["daily_trend"][1]["high"] == 1
    assert result["daily_trend"][2]["medium"] == 1


def test_filter_by_source(priority_data):
    topics, match_function = priority_data

    result = analyze_priority(
        topics,
        match_function,
        date(2026, 11, 20),
        date(2026, 11, 22),
        source_id=1,
    )

    assert result["summary"]["total_articles"] == 2
    assert result["summary"]["high"] == 2
    assert result["summary"]["medium"] == 0
    assert result["summary"]["review"] == 0


def test_inactive_topics_are_excluded(priority_data):
    topics, match_function = priority_data

    result = analyze_priority(
        topics,
        match_function,
        date(2026, 11, 20),
        date(2026, 11, 22),
    )

    assert all(
        "Nonaktif" not in item["topic_names"]
        for item in result["articles"]
    )


def test_invalid_date_range(priority_data):
    topics, match_function = priority_data

    with pytest.raises(ValueError):
        analyze_priority(
            topics,
            match_function,
            date(2026, 11, 22),
            date(2026, 11, 20),
        )


def test_invalid_source_id(priority_data):
    topics, match_function = priority_data

    with pytest.raises(ValueError):
        analyze_priority(
            topics,
            match_function,
            date(2026, 11, 20),
            date(2026, 11, 22),
            source_id=0,
        )