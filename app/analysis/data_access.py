from datetime import datetime, time, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import MediaSource, NewsArticle
from app.analysis.filters import VolumeFilters


def _period_bounds(filters: VolumeFilters) -> tuple[datetime, datetime]:
    """Menghasilkan batas waktu awal inklusif dan akhir eksklusif."""

    start = datetime.combine(filters.date_from, time.min)
    end_exclusive = datetime.combine(
        filters.date_to + timedelta(days=1),
        time.min,
    )

    return start, end_exclusive


def _apply_source_filter(query, filters: VolumeFilters):
    if filters.source_id is not None:
        query = query.filter(
            NewsArticle.source_id == filters.source_id
        )

    return query


def count_period_articles(
    db: Session,
    filters: VolumeFilters,
) -> int:
    start, end_exclusive = _period_bounds(filters)

    query = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.published_at >= start,
        NewsArticle.published_at < end_exclusive,
    )

    query = _apply_source_filter(query, filters)

    return query.scalar() or 0


def count_undated_articles(
    db: Session,
    filters: VolumeFilters,
) -> int:
    """Menghitung artikel tanpa tanggal publikasi dalam cakupan media."""

    query = db.query(func.count(NewsArticle.id)).filter(
        NewsArticle.published_at.is_(None)
    )

    query = _apply_source_filter(query, filters)

    return query.scalar() or 0


def get_daily_article_counts(
    db: Session,
    filters: VolumeFilters,
) -> list[tuple[str, int]]:
    start, end_exclusive = _period_bounds(filters)

    query = (
        db.query(
            func.date(NewsArticle.published_at),
            func.count(NewsArticle.id),
        )
        .filter(
            NewsArticle.published_at >= start,
            NewsArticle.published_at < end_exclusive,
        )
    )

    query = _apply_source_filter(query, filters)

    return [
        (str(day), count)
        for day, count in query
        .group_by(func.date(NewsArticle.published_at))
        .order_by(func.date(NewsArticle.published_at).asc())
        .all()
        if day is not None
    ]


def get_source_article_counts(
    db: Session,
    filters: VolumeFilters,
) -> list[dict]:
    start, end_exclusive = _period_bounds(filters)

    query = (
        db.query(
            MediaSource.id,
            MediaSource.name,
            func.count(NewsArticle.id).label("article_count"),
        )
        .join(
            NewsArticle,
            NewsArticle.source_id == MediaSource.id,
        )
        .filter(
            NewsArticle.published_at >= start,
            NewsArticle.published_at < end_exclusive,
        )
    )

    query = _apply_source_filter(query, filters)

    rows = (
        query
        .group_by(MediaSource.id, MediaSource.name)
        .order_by(
            func.count(NewsArticle.id).desc(),
            MediaSource.name.asc(),
        )
        .all()
    )

    return [
        {
            "source_id": source_id,
            "source_name": source_name,
            "article_count": article_count,
        }
        for source_id, source_name, article_count in rows
    ]


def get_previous_period_filters(
    filters: VolumeFilters,
) -> VolumeFilters:
    """Membentuk periode pembanding dengan durasi yang sama."""

    duration = (filters.date_to - filters.date_from).days + 1

    previous_to = filters.date_from - timedelta(days=1)
    previous_from = previous_to - timedelta(days=duration - 1)

    return VolumeFilters(
        date_from=previous_from,
        date_to=previous_to,
        source_id=filters.source_id,
    )

def get_source_counts_for_period(
    db: Session,
    filters: VolumeFilters,
) -> list[dict]:
    """Menghitung artikel per media untuk periode tertentu."""

    return get_source_article_counts(db, filters)


def get_daily_source_article_counts(
    db: Session,
    filters: VolumeFilters,
) -> list[dict]:
    """Menghitung artikel harian yang dikelompokkan berdasarkan media."""

    start, end_exclusive = _period_bounds(filters)

    query = (
        db.query(
            func.date(NewsArticle.published_at).label("article_date"),
            MediaSource.id,
            MediaSource.name,
            func.count(NewsArticle.id).label("article_count"),
        )
        .join(
            MediaSource,
            MediaSource.id == NewsArticle.source_id,
        )
        .filter(
            NewsArticle.published_at >= start,
            NewsArticle.published_at < end_exclusive,
        )
    )

    query = _apply_source_filter(query, filters)

    rows = (
        query
        .group_by(
            func.date(NewsArticle.published_at),
            MediaSource.id,
            MediaSource.name,
        )
        .order_by(
            func.date(NewsArticle.published_at).asc(),
            MediaSource.name.asc(),
        )
        .all()
    )

    return [
        {
            "date": str(article_date),
            "source_id": source_id,
            "source_name": source_name,
            "article_count": article_count,
        }
        for article_date, source_id, source_name, article_count in rows
        if article_date is not None
    ]