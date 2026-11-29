
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from app.analysis.topics import analyze_topics


def make_article(article_id, source_id, published_at):
    return SimpleNamespace(
        id=article_id,
        source_id=source_id,
        published_at=published_at,
    )


@pytest.fixture
def topic_data():
    topics = [
        SimpleNamespace(id=1, name="Infrastruktur", is_active=True),
        SimpleNamespace(id=2, name="Pendidikan", is_active=True),
        SimpleNamespace(id=3, name="Topik Nonaktif", is_active=False),
    ]

    shared_article = make_article(
        1, 1, datetime(2026, 11, 20, 10, 0)
    )

    infrastructure_matches = [
        {"article": shared_article},
        {"article": make_article(
            2, 1, datetime(2026, 11, 21, 10, 0)
        )},
        {"article": make_article(
            3, 2, datetime(2026, 11, 19, 10, 0)
        )},
    ]

    education_matches = [
        {"article": shared_article},
        {"article": make_article(
            4, 2, datetime(2026, 11, 22, 10, 0)
        )},
        {"article": make_article(
            5, 1, datetime(2026, 11, 18, 10, 0)
        )},
    ]

    match_map = {
        1: infrastructure_matches,
        2: education_matches,
        3: [],
    }

    def match_function(topic):
        return match_map[topic.id]

    return topics, match_function


def test_topic_ranking_and_contribution(topic_data):
    topics, match_function = topic_data

    result = analyze_topics(
        topics,
        match_function,
        date(2026, 11, 20),
        date(2026, 11, 22),
    )

    assert result["ranking"][0]["topic_name"] == "Infrastruktur"
    assert result["ranking"][0]["article_count"] == 2
    assert result["ranking"][1]["topic_name"] == "Pendidikan"
    assert result["ranking"][1]["article_count"] == 2
    assert sum(item["percentage"] for item in result["ranking"]) == 100


def test_unique_articles_are_not_double_counted(topic_data):
    topics, match_function = topic_data

    result = analyze_topics(
        topics,
        match_function,
        date(2026, 11, 20),
        date(2026, 11, 22),
    )

    assert result["summary"]["total_matches"] == 4
    assert result["summary"]["unique_articles"] == 3


def test_inactive_topics_are_excluded(topic_data):
    topics, match_function = topic_data

    result = analyze_topics(
        topics,
        match_function,
        date(2026, 11, 20),
        date(2026, 11, 22),
    )

    assert result["summary"]["total_topics"] == 2
    assert all(
        item["topic_name"] != "Topik Nonaktif"
        for item in result["ranking"]
    )


def test_previous_period_comparison(topic_data):
    topics, match_function = topic_data

    result = analyze_topics(
        topics,
        match_function,
        date(2026, 11, 20),
        date(2026, 11, 22),
    )

    infrastructure = next(
        item for item in result["ranking"]
        if item["topic_id"] == 1
    )

    assert infrastructure["previous_period_articles"] == 1
    assert infrastructure["change_percentage"] == 100.0


def test_daily_trend_includes_zero_days(topic_data):
    topics, match_function = topic_data

    result = analyze_topics(
        topics,
        match_function,
        date(2026, 11, 20),
        date(2026, 11, 22),
    )

    assert len(result["daily_trend"]) == 3
    assert result["daily_trend"][0]["date"] == "2026-11-20"
    assert result["daily_trend"][2]["date"] == "2026-11-22"


def test_filter_by_source(topic_data):
    topics, match_function = topic_data

    result = analyze_topics(
        topics,
        match_function,
        date(2026, 11, 20),
        date(2026, 11, 22),
        source_id=1,
    )

    assert result["summary"]["total_matches"] == 3
    assert result["summary"]["unique_articles"] == 2


def test_invalid_date_range_is_rejected(topic_data):
    topics, match_function = topic_data

    with pytest.raises(ValueError):
        analyze_topics(
            topics,
            match_function,
            date(2026, 11, 22),
            date(2026, 11, 20),
        )


def test_invalid_source_id_is_rejected(topic_data):
    topics, match_function = topic_data

    with pytest.raises(ValueError):
        analyze_topics(
            topics,
            match_function,
            date(2026, 11, 20),
            date(2026, 11, 22),
            source_id=0,
        )
