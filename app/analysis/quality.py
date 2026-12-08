
from datetime import date

from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from app.analysis.data_access import (
    _apply_source_filter,
    _period_bounds,
    count_undated_articles,
)
from app.analysis.filters import validate_volume_filters
from app.models import NewsArticle


def analyze_quality(
    db: Session,
    date_from: date,
    date_to: date,
    source_id: int | None = None,
) -> dict:
    """
    Analisis kelengkapan metadata dan panjang isi arsip berita.

    Operasi hanya membaca arsip.
    Periode menggunakan tanggal publikasi kalender WIB.
    """

    filters = validate_volume_filters(
        date_from=date_from,
        date_to=date_to,
        source_id=source_id,
    )

    start, end_exclusive = _period_bounds(filters)

    title_length = func.length(
        func.trim(func.coalesce(NewsArticle.title, ""))
    )
    content_length = func.length(
        func.trim(func.coalesce(NewsArticle.content, ""))
    )
    summary_length = func.length(
        func.trim(func.coalesce(NewsArticle.summary, ""))
    )
    author_length = func.length(
        func.trim(func.coalesce(NewsArticle.author, ""))
    )

    title_present = title_length > 0
    content_present = content_length > 0
    summary_present = summary_length > 0
    author_present = author_length > 0

    incomplete = or_(
        ~title_present,
        ~content_present,
        ~summary_present,
        ~author_present,
    )

    query = db.query(
        func.count(NewsArticle.id).label("total_articles"),
        func.sum(
            case((title_present, 1), else_=0)
        ).label("title_complete"),
        func.sum(
            case((content_present, 1), else_=0)
        ).label("content_complete"),
        func.sum(
            case((summary_present, 1), else_=0)
        ).label("summary_complete"),
        func.sum(
            case((author_present, 1), else_=0)
        ).label("author_complete"),
        func.sum(
            case((incomplete, 1), else_=0)
        ).label("incomplete_articles"),
        func.sum(
            case(
                ((content_present) & (content_length < 100), 1),
                else_=0,
            )
        ).label("very_short"),
        func.sum(
            case(
                (
                    (content_length >= 100)
                    & (content_length < 500),
                    1,
                ),
                else_=0,
            )
        ).label("short"),
        func.sum(
            case(
                (
                    (content_length >= 500)
                    & (content_length < 1000),
                    1,
                ),
                else_=0,
            )
        ).label("medium"),
        func.sum(
            case(
                (content_length >= 1000, 1),
                else_=0,
            )
        ).label("long"),
    ).filter(
        NewsArticle.published_at >= start,
        NewsArticle.published_at < end_exclusive,
    )

    query = _apply_source_filter(query, filters)
    row = query.one()

    def as_count(value):
        return int(value or 0)

    total = as_count(row.total_articles)
    content_complete = as_count(row.content_complete)

    very_short = as_count(row.very_short)
    short = as_count(row.short)
    medium = as_count(row.medium)
    long = as_count(row.long)

    short_content_percentage = (
        round((very_short + short) / content_complete * 100, 2)
        if content_complete
        else 0.0
    )

    return {
        "filters": {
            "date_from": filters.date_from.isoformat(),
            "date_to": filters.date_to.isoformat(),
            "source_id": filters.source_id,
        },
        "summary": {
            "total_articles": total,
            "undated_articles": count_undated_articles(
                db,
                filters,
            ),
            "title_complete": as_count(row.title_complete),
            "content_complete": content_complete,
            "summary_complete": as_count(row.summary_complete),
            "author_complete": as_count(row.author_complete),
            "incomplete_articles": as_count(
                row.incomplete_articles
            ),
            "short_content_percentage": short_content_percentage,
        },
        "content_length": {
            "very_short": very_short,
            "short": short,
            "medium": medium,
            "long": long,
        },
    }
