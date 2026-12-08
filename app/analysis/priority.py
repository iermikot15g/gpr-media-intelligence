from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Callable

from app.analysis.data_access import (
    get_previous_period_filters,
    published_at_wib_date,
)
from app.analysis.filters import validate_volume_filters


_PRIORITY_ORDER = {
    "high": 3,
    "medium": 2,
    "review": 1,
}


def _article_key(article):
    return article.id if article.id is not None else id(article)


def _filter_matches(matches, date_from, date_to, source_id=None):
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


def _merge_article_matches(matches):
    """Gabungkan kecocokan artikel lintas topik tanpa duplikasi."""

    merged = {}

    for item in matches:
        article = item["article"]
        key = _article_key(article)

        if key not in merged:
            merged[key] = {
                "article": article,
                "source": item.get("source", getattr(article, "source", None)),
                "relevance_score": item.get("relevance_score", 0),
                "relevance_level": item.get("relevance_level", "review"),
                "relevance_label": item.get(
                    "relevance_label", "Perlu ditinjau"
                ),
                "relevance_reasons": list(
                    item.get("relevance_reasons", [])
                ),
                "matched_keywords": list(
                    item.get("matched_keywords", [])
                ),
                "topic_names": [],
            }

        result = merged[key]

        topic_name = item.get("topic_name")
        if topic_name and topic_name not in result["topic_names"]:
            result["topic_names"].append(topic_name)

        # Penilaian tertinggi digunakan sebagai penilaian artikel.
        incoming_level = item.get("relevance_level", "review")
        current_level = result["relevance_level"]

        incoming_rank = _PRIORITY_ORDER.get(incoming_level, 0)
        current_rank = _PRIORITY_ORDER.get(current_level, 0)

        incoming_score = item.get("relevance_score", 0)
        current_score = result["relevance_score"]

        if (incoming_rank, incoming_score) > (
            current_rank, current_score
        ):
            result["relevance_level"] = incoming_level
            result["relevance_label"] = item.get(
                "relevance_label", "Perlu ditinjau"
            )
            result["relevance_score"] = incoming_score
            result["relevance_reasons"] = list(
                item.get("relevance_reasons", [])
            )

        for keyword in item.get("matched_keywords", []):
            if keyword not in result["matched_keywords"]:
                result["matched_keywords"].append(keyword)

    return list(merged.values())


def _sort_priority_articles(articles):
    articles.sort(
        key=lambda item: (
            _PRIORITY_ORDER.get(item["relevance_level"], 0),
            item["relevance_score"],
            item["article"].published_at is not None,
            item["article"].published_at or datetime.min,
            item["article"].collected_at or datetime.min,
        ),
        reverse=True,
    )
    return articles


def analyze_priority(
    topics,
    match_function: Callable,
    date_from: date,
    date_to: date,
    source_id: int | None = None,
) -> dict:
    """Analisis prioritas berbasis artikel unik dan hasil matching."""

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

    all_matches = []

    # Matching setiap topik dilakukan sekali.
    for topic in active_topics:
        topic_matches = match_function(topic)

        for item in topic_matches:
            enriched = dict(item)
            enriched["topic_name"] = topic.name
            all_matches.append(enriched)

    current_matches = _filter_matches(
        all_matches,
        filters.date_from,
        filters.date_to,
        filters.source_id,
    )

    previous_matches = _filter_matches(
        all_matches,
        previous_filters.date_from,
        previous_filters.date_to,
        filters.source_id,
    )

    current_articles = _merge_article_matches(current_matches)
    previous_articles = _merge_article_matches(previous_matches)

    _sort_priority_articles(current_articles)
    _sort_priority_articles(previous_articles)

    levels = ("high", "medium", "review")

    priority_counts = {
        level: sum(
            1 for item in current_articles
            if item["relevance_level"] == level
        )
        for level in levels
    }

    previous_priority_counts = {
        level: sum(
            1 for item in previous_articles
            if item["relevance_level"] == level
        )
        for level in levels
    }

    total_articles = len(current_articles)

    priority_distribution = []

    for level in levels:
        count = priority_counts[level]
        previous_count = previous_priority_counts[level]

        change_percentage = (
            round((count - previous_count) / previous_count * 100, 2)
            if previous_count
            else None
        )

        priority_distribution.append({
            "level": level,
            "count": count,
            "percentage": round(
                count / total_articles * 100, 2
            ) if total_articles else 0.0,
            "previous_period_articles": previous_count,
            "change_percentage": change_percentage,
        })

    daily_counts = defaultdict(
        lambda: {"high": 0, "medium": 0, "review": 0}
    )

    for item in current_articles:
        day_key = published_at_wib_date(
            item["article"].published_at
        ).isoformat()
        daily_counts[day_key][item["relevance_level"]] += 1

    daily_trend = []
    current_day = filters.date_from

    while current_day <= filters.date_to:
        day_key = current_day.isoformat()

        daily_trend.append({
            "date": day_key,
            "high": daily_counts[day_key]["high"],
            "medium": daily_counts[day_key]["medium"],
            "review": daily_counts[day_key]["review"],
            "total": sum(daily_counts[day_key].values()),
        })

        current_day += timedelta(days=1)

    return {
        "filters": {
            "date_from": filters.date_from.isoformat(),
            "date_to": filters.date_to.isoformat(),
            "source_id": filters.source_id,
        },
        "summary": {
            "total_articles": total_articles,
            "high": priority_counts["high"],
            "medium": priority_counts["medium"],
            "review": priority_counts["review"],
        },
        "previous_period": {
            "date_from": previous_filters.date_from.isoformat(),
            "date_to": previous_filters.date_to.isoformat(),
        },
        "priority_distribution": priority_distribution,
        "daily_trend": daily_trend,
        "articles": current_articles,
    }