from datetime import date

import pytest

from app.reports.filters import validate_report_filters


def test_valid_periodic_report():
    result = validate_report_filters(
        report_type="periodic",
        date_from=date(2026, 11, 1),
        date_to=date(2026, 11, 29),
    )

    assert result.report_type == "periodic"
    assert result.topic_id is None


def test_valid_topic_report():
    result = validate_report_filters(
        report_type="topic",
        date_from=date(2026, 11, 1),
        date_to=date(2026, 11, 29),
        topic_id=1,
    )

    assert result.report_type == "topic"
    assert result.topic_id == 1


def test_invalid_report_type():
    with pytest.raises(ValueError):
        validate_report_filters(
            report_type="invalid",
            date_from=date(2026, 11, 1),
            date_to=date(2026, 11, 29),
        )


def test_invalid_date_range():
    with pytest.raises(ValueError):
        validate_report_filters(
            report_type="periodic",
            date_from=date(2026, 11, 29),
            date_to=date(2026, 11, 1),
        )


def test_topic_report_without_topic_id():
    with pytest.raises(ValueError):
        validate_report_filters(
            report_type="topic",
            date_from=date(2026, 11, 1),
            date_to=date(2026, 11, 29),
        )


def test_periodic_report_with_topic_id():
    with pytest.raises(ValueError):
        validate_report_filters(
            report_type="periodic",
            date_from=date(2026, 11, 1),
            date_to=date(2026, 11, 29),
            topic_id=1,
        )


def test_invalid_source_id():
    with pytest.raises(ValueError):
        validate_report_filters(
            report_type="periodic",
            date_from=date(2026, 11, 1),
            date_to=date(2026, 11, 29),
            source_id=0,
        )


def test_invalid_topic_id():
    with pytest.raises(ValueError):
        validate_report_filters(
            report_type="topic",
            date_from=date(2026, 11, 1),
            date_to=date(2026, 11, 29),
            topic_id=-1,
        )