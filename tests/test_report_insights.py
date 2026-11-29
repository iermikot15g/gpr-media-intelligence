from app.reports.insights import generate_insights


def create_report():
    return {
        "volume": {
            "summary": {
                "total_articles": 100,
                "undated_articles": 2,
                "previous_period_articles": 80,
                "change_percentage": 25.0,
            },
            "daily_trend": [
                {"date": "2026-11-27", "count": 20},
                {"date": "2026-11-28", "count": 30},
                {"date": "2026-11-29", "count": 50},
            ],
        },
        "media": {
            "summary": {"total_media": 2},
            "ranking": [
                {
                    "source_name": "Media A",
                    "article_count": 60,
                    "percentage": 60.0,
                },
                {
                    "source_name": "Media B",
                    "article_count": 40,
                    "percentage": 40.0,
                },
            ],
        },
        "topics": {
            "summary": {
                "total_topics": 2,
                "total_matches": 120,
                "unique_articles": 100,
            },
            "ranking": [
                {
                    "topic_name": "Ekonomi",
                    "article_count": 70,
                    "percentage": 58.33,
                },
                {
                    "topic_name": "Pendidikan",
                    "article_count": 50,
                    "percentage": 41.67,
                },
            ],
        },
        "priority": {
            "summary": {
                "total_articles": 100,
                "high": 60,
                "medium": 20,
                "review": 20,
            },
            "priority_distribution": [
                {"level": "high", "count": 60},
                {"level": "medium", "count": 20},
                {"level": "review", "count": 20},
            ],
        },
    }


def test_generate_insights_returns_expected_categories():
    insights = generate_insights(create_report())

    categories = [
        item["category"]
        for item in insights
    ]

    assert "volume" in categories
    assert "trend" in categories
    assert "media" in categories
    assert "topic" in categories
    assert "priority" in categories
    assert "recommendation" in categories


def test_volume_insight_reports_period_change():
    insights = generate_insights(create_report())

    volume = next(
        item for item in insights
        if item["category"] == "volume"
    )

    assert "100 artikel" in volume["description"]
    assert "25.00%" in volume["description"]


def test_trend_insight_identifies_peak_day():
    insights = generate_insights(create_report())

    trend = next(
        item for item in insights
        if item["category"] == "trend"
    )

    assert "2026-11-29" in trend["description"]
    assert "50 artikel" in trend["description"]


def test_media_insight_identifies_top_media():
    insights = generate_insights(create_report())

    media = next(
        item for item in insights
        if item["category"] == "media"
    )

    assert "Media A" in media["description"]
    assert "60 artikel" in media["description"]


def test_topic_insight_identifies_dominant_topic():
    insights = generate_insights(create_report())

    topic = next(
        item for item in insights
        if item["category"] == "topic"
    )

    assert "Ekonomi" in topic["description"]
    assert "70" in topic["description"]


def test_priority_insight_reports_distribution():
    insights = generate_insights(create_report())

    priority = next(
        item for item in insights
        if item["category"] == "priority"
    )

    assert "60 artikel" in priority["description"]
    assert "20 artikel" in priority["description"]


def test_empty_report_generates_safe_insights():
    report = {
        "volume": {
            "summary": {
                "total_articles": 0,
                "undated_articles": 0,
                "previous_period_articles": 0,
                "change_percentage": None,
            },
            "daily_trend": [],
        },
        "media": {
            "summary": {},
            "ranking": [],
        },
        "topics": {
            "summary": {},
            "ranking": [],
        },
        "priority": {
            "summary": {
                "total_articles": 0,
                "high": 0,
                "medium": 0,
                "review": 0,
            },
            "priority_distribution": [],
        },
    }

    insights = generate_insights(report)

    assert len(insights) >= 5
    assert all(
        isinstance(item["description"], str)
        for item in insights
    )


def test_insight_structure_is_consistent():
    insights = generate_insights(create_report())

    for item in insights:
        assert "category" in item
        assert "title" in item
        assert "description" in item
        assert "recommendation" in item
