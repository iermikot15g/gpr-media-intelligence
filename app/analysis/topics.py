
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Callable

from app.analysis.data_access import (
    get_previous_period_filters,
    published_at_wib_date,
)
from app.analysis.filters import validate_volume_filters


def _filter_topic_matches(matches, date_from, date_to, source_id=None):
    """Filter hasil pencocokan berdasarkan tanggal publikasi dan media."""
    filtered = []

    for item in matches:
        article = item["article"]
        published_at = article.published_at

        if published_at is None:
            continue

        published_date = published_at_wib_date(published_at)

        if published_date < date_from or published_date > date_to:
            continue

        if source_id is not None and article.source_id != source_id:
            continue

        filtered.append(item)

    return filtered


def _unique_article_key(article):
    """Gunakan ID arsip untuk menghitung artikel unik lintas topik."""
    return article.id if article.id is not None else id(article)


def analyze_topics(
    topics,
    match_function: Callable,
    date_from: date,
    date_to: date,
    source_id: int | None = None,
) -> dict:
    """
    Analisis produktivitas, kontribusi, perbandingan,
    dan tren harian topik monitoring.

    Hasil pencocokan menggunakan fungsi monitoring yang sudah ada.
    Seluruh operasi hanya membaca arsip.
    Tanggal publikasi menjadi dasar periode.
    """

    filters = validate_volume_filters(
        date_from=date_from,
        date_to=date_to,
        source_id=source_id,
    )

    previous_filters = get_previous_period_filters(filters)

    active_topics = [
        topic for topic in topics
        if topic.is_active
    ]

    topic_results = []

    for topic in active_topics:
        all_matches = match_function(topic)

        current_matches = _filter_topic_matches(
            all_matches,
            filters.date_from,
            filters.date_to,
            filters.source_id,
        )

        previous_matches = _filter_topic_matches(
            all_matches,
            previous_filters.date_from,
            previous_filters.date_to,
            filters.source_id,
        )

        topic_results.append({
            "topic_id": topic.id,
            "topic_name": topic.name,
            "article_count": len(current_matches),
            "previous_period_articles": len(previous_matches),
            "articles": current_matches,
        })

    total_matches = sum(
        item["article_count"]
        for item in topic_results
    )

    unique_articles = {
        _unique_article_key(match["article"])
        for item in topic_results
        for match in item["articles"]
    }

    ranking = []

    for item in topic_results:
        current_count = item["article_count"]
        previous_count = item["previous_period_articles"]

        if previous_count:
            change_percentage = round(
                (current_count - previous_count)
                / previous_count
                * 100,
                2,
            )
        else:
            change_percentage = None

        ranking.append({
            "topic_id": item["topic_id"],
            "topic_name": item["topic_name"],
            "article_count": current_count,
            "percentage": (
                round(current_count / total_matches * 100, 2)
                if total_matches
                else 0.0
            ),
            "previous_period_articles": previous_count,
            "change_percentage": change_percentage,
        })

    ranking.sort(
        key=lambda item: (
            -item["article_count"],
            item["topic_name"].casefold(),
        )
    )

    for rank, item in enumerate(ranking, start=1):
        item["rank"] = rank

    # Tren harian per topik, termasuk tanggal tanpa artikel.
    daily_counts = defaultdict(int)

    for item in topic_results:
        for match in item["articles"]:
            published_date = published_at_wib_date(
                match["article"].published_at
            )
            key = (published_date.isoformat(), item["topic_id"])
            daily_counts[key] += 1

    daily_trend = []
    current_day = filters.date_from

    while current_day <= filters.date_to:
        day_key = current_day.isoformat()

        daily_trend.append({
            "date": day_key,
            "topics": [
                {
                    "topic_id": topic["topic_id"],
                    "topic_name": topic["topic_name"],
                    "count": daily_counts.get(
                        (day_key, topic["topic_id"]),
                        0,
                    ),
                }
                for topic in ranking
            ],
        })

        current_day += timedelta(days=1)

    highest_topic = ranking[0] if ranking else None
    lowest_topic = ranking[-1] if ranking else None

    return {
        "filters": {
            "date_from": filters.date_from.isoformat(),
            "date_to": filters.date_to.isoformat(),
            "source_id": filters.source_id,
        },
        "summary": {
            "total_topics": len(active_topics),
            "total_matches": total_matches,
            "unique_articles": len(unique_articles),
            "highest_topic": highest_topic,
            "lowest_topic": lowest_topic,
        },
        "previous_period": {
            "date_from": previous_filters.date_from.isoformat(),
            "date_to": previous_filters.date_to.isoformat(),
        },
        "ranking": ranking,
        "daily_trend": daily_trend,
    }
