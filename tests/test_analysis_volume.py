from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import MediaSource, NewsArticle
from app.analysis.volume import analyze_volume
from app.analysis.filters import validate_volume_filters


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
        NewsArticle(
            source_id=source_a.id,
            url="https://media-a.example/artikel-1",
            canonical_url="https://media-a.example/artikel-1",
            title="Artikel pertama",
            published_at=datetime(2026, 11, 1, 9, 0),
        ),
        NewsArticle(
            source_id=source_a.id,
            url="https://media-a.example/artikel-2",
            canonical_url="https://media-a.example/artikel-2",
            title="Artikel kedua",
            published_at=datetime(2026, 11, 2, 10, 0),
        ),
        NewsArticle(
            source_id=source_b.id,
            url="https://media-b.example/artikel-1",
            canonical_url="https://media-b.example/artikel-1",
            title="Artikel ketiga",
            published_at=datetime(2026, 11, 2, 11, 0),
        ),
        NewsArticle(
            source_id=source_b.id,
            url="https://media-b.example/artikel-2",
            canonical_url="https://media-b.example/artikel-2",
            title="Artikel tanpa tanggal",
            published_at=None,
        ),
    ]

    db_session.add_all(articles)
    db_session.commit()

    return {
        "source_a": source_a,
        "source_b": source_b,
    }


def test_volume_counts_articles_and_undated_separately(
    db_session,
    sample_data,
):
    result = analyze_volume(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 2),
    )

    assert result["summary"]["total_articles"] == 3
    assert result["summary"]["undated_articles"] == 1


def test_volume_daily_trend_includes_days_without_articles(
    db_session,
    sample_data,
):
    result = analyze_volume(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 3),
    )

    assert result["daily_trend"] == [
        {"date": "2026-11-01", "count": 1},
        {"date": "2026-11-02", "count": 2},
        {"date": "2026-11-03", "count": 0},
    ]


def test_volume_filters_by_source(
    db_session,
    sample_data,
):
    result = analyze_volume(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 2),
        source_id=sample_data["source_a"].id,
    )

    assert result["summary"]["total_articles"] == 2
    assert result["summary"]["undated_articles"] == 0
    assert len(result["source_distribution"]) == 1
    assert result["source_distribution"][0]["source_name"] == "Media A"


def test_volume_compares_with_previous_period(
    db_session,
    sample_data,
):
    result = analyze_volume(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 2),
    )

    assert result["summary"]["previous_period_articles"] == 0
    assert result["summary"]["change_percentage"] is None


def test_volume_rejects_invalid_date_range():
    with pytest.raises(ValueError):
        validate_volume_filters(
            date(2026, 11, 10),
            date(2026, 11, 1),
        )


def test_volume_rejects_invalid_source_id():
    with pytest.raises(ValueError):
        validate_volume_filters(
            date(2026, 11, 1),
            date(2026, 11, 2),
            source_id=0,
        )