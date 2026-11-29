from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import MediaSource, NewsArticle
from app.analysis.media import analyze_media


@pytest.fixture
def db_session():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=test_engine)

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=test_engine,
    )

    db = TestingSessionLocal()

    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


@pytest.fixture
def sample_data(db_session):
    source_a = MediaSource(
        name="Media A",
        base_url="https://media-a.example",
        is_active=True,
    )

    source_b = MediaSource(
        name="Media B",
        base_url="https://media-b.example",
        is_active=True,
    )

    db_session.add_all([source_a, source_b])
    db_session.flush()

    articles = [
        # Periode sebelumnya: 30–31 Oktober
        NewsArticle(
            source_id=source_a.id,
            url="https://media-a.example/previous-1",
            canonical_url="https://media-a.example/previous-1",
            title="Artikel Media A periode sebelumnya",
            published_at=datetime(2026, 10, 31, 9, 0),
        ),
        NewsArticle(
            source_id=source_b.id,
            url="https://media-b.example/previous-1",
            canonical_url="https://media-b.example/previous-1",
            title="Artikel Media B sebelumnya satu",
            published_at=datetime(2026, 10, 30, 9, 0),
        ),
        NewsArticle(
            source_id=source_b.id,
            url="https://media-b.example/previous-2",
            canonical_url="https://media-b.example/previous-2",
            title="Artikel Media B sebelumnya dua",
            published_at=datetime(2026, 10, 31, 10, 0),
        ),

        # Periode saat ini: 1–2 November
        NewsArticle(
            source_id=source_a.id,
            url="https://media-a.example/current-1",
            canonical_url="https://media-a.example/current-1",
            title="Artikel Media A pertama",
            published_at=datetime(2026, 11, 1, 9, 0),
        ),
        NewsArticle(
            source_id=source_a.id,
            url="https://media-a.example/current-2",
            canonical_url="https://media-a.example/current-2",
            title="Artikel Media A kedua",
            published_at=datetime(2026, 11, 2, 10, 0),
        ),
        NewsArticle(
            source_id=source_b.id,
            url="https://media-b.example/current-1",
            canonical_url="https://media-b.example/current-1",
            title="Artikel Media B pertama",
            published_at=datetime(2026, 11, 2, 11, 0),
        ),

        # Tidak boleh masuk perhitungan produktivitas.
        NewsArticle(
            source_id=source_b.id,
            url="https://media-b.example/undated",
            canonical_url="https://media-b.example/undated",
            title="Artikel tanpa tanggal publikasi",
            published_at=None,
        ),
    ]

    db_session.add_all(articles)
    db_session.commit()

    return {
        "source_a": source_a,
        "source_b": source_b,
    }


def test_media_ranking_and_contribution(
    db_session,
    sample_data,
):
    result = analyze_media(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 2),
    )

    assert result["summary"]["total_media"] == 2
    assert result["summary"]["total_articles"] == 3

    assert result["ranking"][0]["source_name"] == "Media A"
    assert result["ranking"][0]["rank"] == 1
    assert result["ranking"][0]["article_count"] == 2
    assert result["ranking"][0]["percentage"] == 66.67

    assert result["ranking"][1]["source_name"] == "Media B"
    assert result["ranking"][1]["rank"] == 2
    assert result["ranking"][1]["article_count"] == 1
    assert result["ranking"][1]["percentage"] == 33.33


def test_media_highest_and_lowest(
    db_session,
    sample_data,
):
    result = analyze_media(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 2),
    )

    assert result["summary"]["highest_media"]["source_name"] == "Media A"
    assert result["summary"]["lowest_media"]["source_name"] == "Media B"


def test_media_compares_with_previous_period(
    db_session,
    sample_data,
):
    result = analyze_media(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 2),
    )

    media_a = result["ranking"][0]
    media_b = result["ranking"][1]

    assert media_a["previous_period_articles"] == 1
    assert media_a["change_percentage"] == 100.0

    assert media_b["previous_period_articles"] == 2
    assert media_b["change_percentage"] == -50.0


def test_media_daily_trend_includes_zero_days(
    db_session,
    sample_data,
):
    result = analyze_media(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 3),
    )

    assert len(result["daily_trend"]) == 3

    assert result["daily_trend"][0]["date"] == "2026-11-01"
    assert result["daily_trend"][0]["sources"][0]["count"] == 1
    assert result["daily_trend"][0]["sources"][1]["count"] == 0

    assert result["daily_trend"][1]["date"] == "2026-11-02"
    assert result["daily_trend"][1]["sources"][0]["count"] == 1
    assert result["daily_trend"][1]["sources"][1]["count"] == 1

    assert result["daily_trend"][2]["date"] == "2026-11-03"
    assert all(
        source["count"] == 0
        for source in result["daily_trend"][2]["sources"]
    )


def test_media_filter_by_source(
    db_session,
    sample_data,
):
    result = analyze_media(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 2),
        source_id=sample_data["source_a"].id,
    )

    assert result["summary"]["total_media"] == 1
    assert result["summary"]["total_articles"] == 2
    assert len(result["ranking"]) == 1
    assert result["ranking"][0]["source_name"] == "Media A"


def test_media_rejects_invalid_date_range():
    with pytest.raises(ValueError):
        analyze_media(
            db=None,
            date_from=date(2026, 11, 10),
            date_to=date(2026, 11, 1),
        )


def test_media_rejects_invalid_source_id():
    with pytest.raises(ValueError):
        analyze_media(
            db=None,
            date_from=date(2026, 11, 1),
            date_to=date(2026, 11, 2),
            source_id=0,
        )