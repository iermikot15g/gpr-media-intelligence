
from datetime import date
from types import SimpleNamespace

import pytest

import app.reports.builder as builder


DATE_FROM = date(2026, 11, 1)
DATE_TO = date(2026, 11, 29)


def make_topic(topic_id, name, is_active=True):
    return SimpleNamespace(
        id=topic_id,
        name=name,
        is_active=is_active,
    )


@pytest.fixture
def mocked_analysis(monkeypatch):
    calls = {}

    def fake_volume(**kwargs):
        calls["volume"] = kwargs
        return {"summary": {"total_articles": 10}}

    def fake_media(**kwargs):
        calls["media"] = kwargs
        return {"ranking": []}

    def fake_topics(**kwargs):
        calls["topics"] = kwargs
        return {"ranking": []}

    def fake_priority(**kwargs):
        calls["priority"] = kwargs
        return {"articles": []}

    monkeypatch.setattr(builder, "analyze_volume", fake_volume)
    monkeypatch.setattr(builder, "analyze_media", fake_media)
    monkeypatch.setattr(builder, "analyze_topics", fake_topics)
    monkeypatch.setattr(builder, "analyze_priority", fake_priority)

    return calls


def test_build_periodic_report(mocked_analysis):
    topics = [
        make_topic(1, "Topik A"),
        make_topic(2, "Topik B"),
        make_topic(3, "Topik Nonaktif", False),
    ]

    result = builder.build_report(
        db=object(),
        topics=topics,
        match_function=lambda topic: [],
        report_type="periodic",
        date_from=DATE_FROM,
        date_to=DATE_TO,
    )

    assert result["metadata"]["report_type"] == "periodic"
    assert result["metadata"]["title"] == "Laporan Periodik Pemberitaan"

    assert [
        topic.id for topic in mocked_analysis["topics"]["topics"]
    ] == [1, 2]

    assert [
        topic.id for topic in mocked_analysis["priority"]["topics"]
    ] == [1, 2]


def test_build_topic_report_uses_selected_topic(mocked_analysis):
    topics = [
        make_topic(1, "Topik A"),
        make_topic(2, "Topik B"),
    ]

    result = builder.build_report(
        db=object(),
        topics=topics,
        match_function=lambda topic: [],
        report_type="topic",
        date_from=DATE_FROM,
        date_to=DATE_TO,
        topic_id=2,
    )

    assert result["metadata"]["topic_id"] == 2
    assert result["metadata"]["topic_name"] == "Topik B"
    assert result["metadata"]["title"] == "Laporan Pemberitaan: Topik B"

    assert [
        topic.id for topic in mocked_analysis["topics"]["topics"]
    ] == [2]

    assert [
        topic.id for topic in mocked_analysis["priority"]["topics"]
    ] == [2]


def test_build_topic_report_rejects_inactive_topic(mocked_analysis):
    topics = [
        make_topic(1, "Topik Nonaktif", False),
    ]

    with pytest.raises(ValueError, match="Topik tidak ditemukan"):
        builder.build_report(
            db=object(),
            topics=topics,
            match_function=lambda topic: [],
            report_type="topic",
            date_from=DATE_FROM,
            date_to=DATE_TO,
            topic_id=1,
        )

    assert "volume" not in mocked_analysis
    assert "media" not in mocked_analysis


def test_build_report_passes_source_filter(mocked_analysis):
    topics = [
        make_topic(1, "Topik A"),
    ]

    result = builder.build_report(
        db=object(),
        topics=topics,
        match_function=lambda topic: [],
        report_type="periodic",
        date_from=DATE_FROM,
        date_to=DATE_TO,
        source_id=5,
    )

    assert result["metadata"]["source_id"] == 5
    assert mocked_analysis["volume"]["source_id"] == 5
    assert mocked_analysis["media"]["source_id"] == 5
    assert mocked_analysis["topics"]["source_id"] == 5
    assert mocked_analysis["priority"]["source_id"] == 5
