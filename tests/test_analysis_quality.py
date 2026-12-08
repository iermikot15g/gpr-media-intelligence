
from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import MediaSource, NewsArticle
from app.analysis.quality import analyze_quality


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
            url="https://media-a.example/1",
            title="Artikel sangat pendek",
            content="A" * 99,
            summary="Ringkasan",
            author="Penulis",
            published_at=datetime(2026, 11, 1, 9, 0),
        ),
        NewsArticle(
            source_id=source_a.id,
            url="https://media-a.example/2",
            title="Artikel pendek",
            content="B" * 499,
            summary="Ringkasan",
            author="Penulis",
            published_at=datetime(2026, 11, 1, 10, 0),
        ),
        NewsArticle(
            source_id=source_a.id,
            url="https://media-a.example/3",
            title="Artikel menengah",
            content="C" * 500,
            summary="Ringkasan",
            author="Penulis",
            published_at=datetime(2026, 11, 2, 9, 0),
        ),
        NewsArticle(
            source_id=source_b.id,
            url="https://media-b.example/1",
            title="Artikel panjang",
            content="D" * 1000,
            summary="Ringkasan",
            author="Penulis",
            published_at=datetime(2026, 11, 2, 10, 0),
        ),
        NewsArticle(
            source_id=source_b.id,
            url="https://media-b.example/2",
            title="Artikel tidak lengkap",
            content="",
            summary=None,
            author=" ",
            published_at=datetime(2026, 11, 2, 11, 0),
        ),
        NewsArticle(
            source_id=source_b.id,
            url="https://media-b.example/3",
            title="Artikel tanpa tanggal",
            content="E" * 600,
            summary="Ringkasan",
            author="Penulis",
            published_at=None,
        ),
    ]

    db_session.add_all(articles)
    db_session.commit()

    return {
        "source_a": source_a,
        "source_b": source_b,
    }


def test_quality_counts_completeness_and_content_length(
    db_session,
    sample_data,
):
    result = analyze_quality(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 2),
    )

    summary = result["summary"]

    assert summary["total_articles"] == 5
    assert summary["title_complete"] == 5
    assert summary["content_complete"] == 4
    assert summary["summary_complete"] == 4
    assert summary["author_complete"] == 4
    assert summary["incomplete_articles"] == 1

    assert result["content_length"] == {
        "very_short": 1,
        "short": 1,
        "medium": 1,
        "long": 1,
    }


def test_quality_calculates_short_content_percentage(
    db_session,
    sample_data,
):
    result = analyze_quality(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 2),
    )

    assert result["summary"]["short_content_percentage"] == 50.0


def test_quality_filters_by_source(
    db_session,
    sample_data,
):
    result = analyze_quality(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 2),
        source_id=sample_data["source_a"].id,
    )

    assert result["summary"]["total_articles"] == 3
    assert result["summary"]["content_complete"] == 3
    assert result["summary"]["incomplete_articles"] == 0


def test_quality_counts_undated_articles_separately(
    db_session,
    sample_data,
):
    result = analyze_quality(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 2),
    )

    assert result["summary"]["undated_articles"] == 1


def test_quality_uses_wib_date_boundaries(db_session, sample_data):
    source = sample_data["source_a"]

    articles = [
        ("before", datetime(2026, 10, 31, 16, 59, 59)),
        ("start", datetime(2026, 10, 31, 17, 0)),
        ("last", datetime(2026, 11, 2, 16, 59, 59)),
        ("end", datetime(2026, 11, 2, 17, 0)),
    ]

    for label, published_at in articles:
        db_session.add(
            NewsArticle(
                source_id=source.id,
                url=f"https://media-a.example/boundary-{label}",
                title=f"Artikel {label}",
                content="Isi berita " * 50,
                summary="Ringkasan",
                author="Penulis",
                published_at=published_at,
            )
        )

    db_session.commit()

    result = analyze_quality(
        db_session,
        date(2026, 11, 1),
        date(2026, 11, 2),
        source_id=source.id,
    )

    # Tiga artikel fixture + dua artikel batas yang masuk periode.
    assert result["summary"]["total_articles"] == 5


def test_quality_handles_empty_period(db_session, sample_data):
    result = analyze_quality(
        db_session,
        date(2026, 12, 1),
        date(2026, 12, 2),
    )

    assert result["summary"]["total_articles"] == 0
    assert result["summary"]["content_complete"] == 0
    assert result["summary"]["short_content_percentage"] == 0.0
    assert result["content_length"] == {
        "very_short": 0,
        "short": 0,
        "medium": 0,
        "long": 0,
    }


def test_quality_rejects_invalid_date_range(db_session):
    with pytest.raises(ValueError):
        analyze_quality(
            db_session,
            date(2026, 11, 10),
            date(2026, 11, 1),
        )


def test_quality_rejects_invalid_source_id(db_session):
    with pytest.raises(ValueError):
        analyze_quality(
            db_session,
            date(2026, 11, 1),
            date(2026, 11, 2),
            source_id=0,
        )
