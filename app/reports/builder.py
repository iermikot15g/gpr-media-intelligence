from datetime import date, datetime, timezone

from app.analysis.media import analyze_media
from app.analysis.priority import analyze_priority
from app.analysis.topics import analyze_topics
from app.analysis.volume import analyze_volume
from app.reports.filters import validate_report_filters
from app.reports.insights import generate_insights
from app.reports.executive_summary import generate_executive_summary


def build_report(
    db,
    topics,
    match_function,
    report_type,
    date_from,
    date_to,
    source_id=None,
    topic_id=None,
):
    """
    Bangun struktur data laporan terpadu.
    Seluruh analisis hanya membaca arsip.
    """

    filters = validate_report_filters(
        report_type=report_type,
        date_from=date_from,
        date_to=date_to,
        source_id=source_id,
        topic_id=topic_id,
    )

    active_topics = [
        topic for topic in topics
        if topic.is_active
    ]

    selected_topic = None

    if filters.report_type == "topic":
        selected_topic = next(
            (
                topic for topic in active_topics
                if topic.id == filters.topic_id
            ),
            None,
        )

        if selected_topic is None:
            raise ValueError(
                "Topik tidak ditemukan atau tidak aktif."
            )

        report_topics = [selected_topic]
    else:
        report_topics = active_topics

    volume_result = analyze_volume(
        db=db,
        date_from=filters.date_from,
        date_to=filters.date_to,
        source_id=filters.source_id,
    )

    media_result = analyze_media(
        db=db,
        date_from=filters.date_from,
        date_to=filters.date_to,
        source_id=filters.source_id,
    )

    topic_result = analyze_topics(
        topics=report_topics,
        match_function=match_function,
        date_from=filters.date_from,
        date_to=filters.date_to,
        source_id=filters.source_id,
    )

    priority_result = analyze_priority(
        topics=report_topics,
        match_function=match_function,
        date_from=filters.date_from,
        date_to=filters.date_to,
        source_id=filters.source_id,
    )

    report_title = (
        f"Laporan Pemberitaan: {selected_topic.name}"
        if selected_topic
        else "Laporan Periodik Pemberitaan"
    )

    report = {
        "metadata": {
            "report_type": filters.report_type,
            "title": report_title,
            "date_from": filters.date_from.isoformat(),
            "date_to": filters.date_to.isoformat(),
            "source_id": filters.source_id,
            "topic_id": filters.topic_id,
            "topic_name": (
                selected_topic.name
                if selected_topic
                else None
            ),
            "generated_at": datetime.now(
                timezone.utc
            ).isoformat(),
        },
        "volume": volume_result,
        "media": media_result,
        "topics": topic_result,
        "priority": priority_result,
    }

    report["executive_summary"] = generate_executive_summary(report)
    report["insights"] = generate_insights(report)

    return report
