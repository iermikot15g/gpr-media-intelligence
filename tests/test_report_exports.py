from datetime import datetime
from types import SimpleNamespace

from app.reports.export_pdf import generate_pdf
from app.reports.export_excel import generate_excel


def create_report():
    article = SimpleNamespace(
        title="Contoh pemberitaan",
        url="https://example.com/article",
        published_at=datetime(2026, 11, 29),
        source=SimpleNamespace(name="Media Contoh"),
    )

    return {
        "metadata": {
            "title": "Laporan Periodik",
            "date_from": "2026-11-01",
            "date_to": "2026-11-29",
            "generated_at": "2026-11-29T10:00:00+00:00",
            "report_type": "periodic",
        },
        "volume": {
            "summary": {
                "total_articles": 10,
                "undated_articles": 1,
                "previous_period_articles": 8,
                "change_percentage": 25.0,
            },
            "daily_trend": [
                {"date": "2026-11-28", "count": 4},
                {"date": "2026-11-29", "count": 6},
            ],
            "source_distribution": [
                {
                    "source_name": "Media Contoh",
                    "article_count": 10,
                    "percentage": 100.0,
                }
            ],
        },
        "media": {
            "summary": {
                "total_media": 1,
                "total_articles": 10,
            },
            "ranking": [
                {
                    "rank": 1,
                    "source_name": "Media Contoh",
                    "article_count": 10,
                    "percentage": 100.0,
                    "previous_period_articles": 8,
                    "change_percentage": 25.0,
                }
            ],
        },
        "topics": {
            "summary": {
                "total_topics": 1,
                "total_matches": 5,
                "unique_articles": 5,
            },
            "ranking": [
                {
                    "rank": 1,
                    "topic_name": "Pemerintahan",
                    "article_count": 5,
                    "percentage": 100.0,
                    "previous_period_articles": 4,
                    "change_percentage": 25.0,
                }
            ],
        },
        "priority": {
            "summary": {
                "total_articles": 1,
                "high": 1,
                "medium": 0,
                "review": 0,
            },
            "priority_distribution": [
                {
                    "level": "high",
                    "count": 1,
                    "percentage": 100.0,
                    "previous_period_articles": 0,
                    "change_percentage": None,
                },
                {
                    "level": "medium",
                    "count": 0,
                    "percentage": 0.0,
                    "previous_period_articles": 0,
                    "change_percentage": None,
                },
                {
                    "level": "review",
                    "count": 0,
                    "percentage": 0.0,
                    "previous_period_articles": 0,
                    "change_percentage": None,
                },
            ],
            "daily_trend": [
                {
                    "date": "2026-11-29",
                    "high": 1,
                    "medium": 0,
                    "review": 0,
                    "total": 1,
                }
            ],
            "articles": [
                {
                    "article": article,
                    "source": article.source,
                    "relevance_score": 8,
                    "relevance_level": "high",
                    "relevance_label": "Tinggi",
                    "relevance_reasons": ["Kecocokan judul"],
                    "matched_keywords": ["pemerintahan"],
                    "topic_names": ["Pemerintahan"],
                }
            ],
        },
    }


def test_pdf_export_returns_valid_pdf():
    result = generate_pdf(create_report())

    assert isinstance(result, bytes)
    assert result.startswith(b"%PDF")
    assert len(result) > 1000


def test_excel_export_returns_valid_xlsx():
    result = generate_excel(create_report())

    assert isinstance(result, bytes)
    assert result.startswith(b"PK")
    assert len(result) > 1000
