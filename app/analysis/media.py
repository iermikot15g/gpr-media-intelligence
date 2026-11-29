from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.analysis.data_access import (
    get_daily_source_article_counts,
    get_previous_period_filters,
    get_source_counts_for_period,
)
from app.analysis.filters import validate_volume_filters


def analyze_media(
    db: Session,
    date_from: date,
    date_to: date,
    source_id: int | None = None,
) -> dict:
    """
    Analisis produktivitas, kontribusi, perbandingan,
    dan tren pemberitaan setiap media.

    Seluruh operasi hanya membaca arsip.
    Tanggal publikasi menjadi dasar periode.
    """

    filters = validate_volume_filters(
        date_from=date_from,
        date_to=date_to,
        source_id=source_id,
    )

    previous_filters = get_previous_period_filters(filters)

    current_rows = get_source_counts_for_period(
        db,
        filters,
    )

    previous_rows = get_source_counts_for_period(
        db,
        previous_filters,
    )

    total_articles = sum(
        item["article_count"]
        for item in current_rows
    )

    previous_lookup = {
        item["source_id"]: item
        for item in previous_rows
    }

    current_lookup = {
        item["source_id"]: item
        for item in current_rows
    }

    # Peringkat produktivitas dan kontribusi media.
    ranking = []

    for rank, item in enumerate(current_rows, start=1):
        article_count = item["article_count"]
        previous_item = previous_lookup.get(item["source_id"])
        previous_count = (
            previous_item["article_count"]
            if previous_item
            else 0
        )

        if previous_count:
            change_percentage = round(
                (article_count - previous_count)
                / previous_count
                * 100,
                2,
            )
        else:
            change_percentage = None

        ranking.append({
            "rank": rank,
            "source_id": item["source_id"],
            "source_name": item["source_name"],
            "article_count": article_count,
            "percentage": (
                round(article_count / total_articles * 100, 2)
                if total_articles
                else 0.0
            ),
            "previous_period_articles": previous_count,
            "change_percentage": change_percentage,
        })

    # Tren harian per media.
    daily_rows = get_daily_source_article_counts(
        db,
        filters,
    )

    daily_lookup = {
        (item["date"], item["source_id"]): item["article_count"]
        for item in daily_rows
    }

    daily_trend = []
    current_day = filters.date_from

    while current_day <= filters.date_to:
        day_key = current_day.isoformat()

        daily_item = {
            "date": day_key,
            "sources": [],
        }

        for source in ranking:
            daily_item["sources"].append({
                "source_id": source["source_id"],
                "source_name": source["source_name"],
                "count": daily_lookup.get(
                    (day_key, source["source_id"]),
                    0,
                ),
            })

        daily_trend.append(daily_item)
        current_day += timedelta(days=1)

    # Media tertinggi dan terendah berdasarkan periode saat ini.
    highest_media = ranking[0] if ranking else None
    lowest_media = ranking[-1] if ranking else None

    return {
        "filters": {
            "date_from": filters.date_from.isoformat(),
            "date_to": filters.date_to.isoformat(),
            "source_id": filters.source_id,
        },
        "summary": {
            "total_media": len(ranking),
            "total_articles": total_articles,
            "highest_media": highest_media,
            "lowest_media": lowest_media,
        },
        "previous_period": {
            "date_from": previous_filters.date_from.isoformat(),
            "date_to": previous_filters.date_to.isoformat(),
        },
        "ranking": ranking,
        "daily_trend": daily_trend,
    }