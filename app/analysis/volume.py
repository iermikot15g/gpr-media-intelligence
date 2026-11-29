from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.analysis.data_access import (
    count_period_articles,
    count_undated_articles,
    get_daily_article_counts,
    get_previous_period_filters,
    get_source_article_counts,
)
from app.analysis.filters import (
    VolumeFilters,
    validate_volume_filters,
)


def analyze_volume(
    db: Session,
    date_from: date,
    date_to: date,
    source_id: int | None = None,
) -> dict:
    """
    Analisis volume dan tren pemberitaan.

    Seluruh operasi hanya membaca arsip.
    Tanggal publikasi menjadi dasar periode.
    Artikel tanpa tanggal publikasi dilaporkan terpisah.
    """

    filters = validate_volume_filters(
        date_from=date_from,
        date_to=date_to,
        source_id=source_id,
    )

    total_articles = count_period_articles(db, filters)
    undated_articles = count_undated_articles(db, filters)

    previous_filters = get_previous_period_filters(filters)
    previous_total = count_period_articles(db, previous_filters)

    daily_rows = get_daily_article_counts(db, filters)
    daily_lookup = {
        day: count
        for day, count in daily_rows
    }

    daily_trend = []
    current_day = filters.date_from

    while current_day <= filters.date_to:
        day_key = current_day.isoformat()

        daily_trend.append({
            "date": day_key,
            "count": daily_lookup.get(day_key, 0),
        })

        current_day += timedelta(days=1)

    source_distribution = get_source_article_counts(db, filters)

    for item in source_distribution:
        item["percentage"] = (
            round(item["article_count"] / total_articles * 100, 2)
            if total_articles
            else 0.0
        )

    if previous_total:
        change_percentage = round(
            (total_articles - previous_total) / previous_total * 100,
            2,
        )
    else:
        change_percentage = None

    return {
        "filters": {
            "date_from": filters.date_from.isoformat(),
            "date_to": filters.date_to.isoformat(),
            "source_id": filters.source_id,
        },
        "summary": {
            "total_articles": total_articles,
            "undated_articles": undated_articles,
            "previous_period_articles": previous_total,
            "change_percentage": change_percentage,
        },
        "previous_period": {
            "date_from": previous_filters.date_from.isoformat(),
            "date_to": previous_filters.date_to.isoformat(),
        },
        "daily_trend": daily_trend,
        "source_distribution": source_distribution,
    }