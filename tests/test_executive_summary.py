from app.reports.executive_summary import (
    generate_executive_summary,
)


def create_report():
    return {
        "metadata": {
            "title": "Laporan Periodik",
            "report_type": "periodic",
            "topic_name": None,
        },
        "volume": {
            "summary": {
                "total_articles": 100,
                "undated_articles": 5,
                "previous_period_articles": 80,
                "change_percentage": 26.0,
            },
        },
        "media": {
            "summary": {
                "total_media": 4,
            },
            "ranking": [
                {
                    "source_name": "Media A",
                    "article_count": 60,
                    "percentage": 60.0,
                },
            ],
        },
        "topics": {
            "summary": {
                "total_topics": 2,
                "total_matches": 100,
                "unique_articles": 90,
            },
            "ranking": [
                {
                    "topic_name": "Pemerintahan",
                    "article_count": 70,
                    "percentage": 70.0,
                },
            ],
        },
        "priority": {
            "summary": {
                "total_articles": 100,
                "high": 60,
                "medium": 15,
                "review": 25,
            },
        },
    }


def test_executive_summary_has_expected_structure():
    result = generate_executive_summary(create_report())

    assert result["headline"]
    assert result["overview"]
    assert result["volume_trend"] == "increasing"
    assert result["volume_trend_label"] == "Meningkat"
    assert result["volume_assessment"]
    assert result["key_findings"]
    assert result["strategic_attention"]
    assert result["overall_assessment"]
    assert result["scope_note"]


def test_volume_increase_is_classified_correctly():
    report = create_report()

    result = generate_executive_summary(report)

    assert result["volume_trend"] == "increasing"
    assert "26%" in result["volume_assessment"]


def test_volume_decrease_is_classified_correctly():
    report = create_report()
    report["volume"]["summary"]["change_percentage"] = -12.5

    result = generate_executive_summary(report)

    assert result["volume_trend"] == "decreasing"
    assert result["volume_trend_label"] == "Menurun"
    assert "penurunan" in result["overall_assessment"]


def test_volume_within_five_percent_is_stable():
    report = create_report()
    report["volume"]["summary"]["change_percentage"] = 3.5

    result = generate_executive_summary(report)

    assert result["volume_trend"] == "stable"
    assert result["volume_trend_label"] == "Relatif stabil"


def test_volume_without_comparison_is_unavailable():
    report = create_report()
    report["volume"]["summary"]["change_percentage"] = None

    result = generate_executive_summary(report)

    assert result["volume_trend"] == "unavailable"
    assert result["volume_trend_label"] == "Belum dapat dibandingkan"
    assert "belum dapat dibandingkan" in result["volume_assessment"]


def test_topic_report_explains_analysis_scope():
    report = create_report()
    report["metadata"]["report_type"] = "topic"
    report["metadata"]["topic_name"] = "Pemerintahan"

    result = generate_executive_summary(report)

    assert "Pemerintahan" in result["headline"]
    assert "seluruh artikel" in result["scope_note"]
    assert "topik monitoring" in result["scope_note"]
    assert "ruang lingkup" in result["overall_assessment"]


def test_strategic_attention_uses_available_indicators():
    result = generate_executive_summary(create_report())

    attention_text = " ".join(result["strategic_attention"])

    assert "prioritas tinggi" in attention_text
    assert "perlu ditinjau" in attention_text
    assert "meningkat lebih dari 25%" in attention_text
    assert "tanpa tanggal publikasi" in attention_text


def test_empty_report_is_handled_safely():
    report = {
        "metadata": {
            "title": "Laporan Kosong",
            "report_type": "periodic",
        },
        "volume": {
            "summary": {
                "total_articles": 0,
                "undated_articles": 0,
                "previous_period_articles": 0,
                "change_percentage": None,
            },
        },
        "media": {
            "summary": {"total_media": 0},
            "ranking": [],
        },
        "topics": {
            "summary": {
                "total_topics": 0,
                "total_matches": 0,
                "unique_articles": 0,
            },
            "ranking": [],
        },
        "priority": {
            "summary": {
                "total_articles": 0,
                "high": 0,
                "medium": 0,
                "review": 0,
            },
        },
    }

    result = generate_executive_summary(report)

    assert result["volume_trend"] == "unavailable"
    assert result["key_findings"]
    assert result["strategic_attention"] == []
    assert "Belum terdapat artikel" in result["overall_assessment"]


def test_partial_report_data_is_handled_safely():
    result = generate_executive_summary({
        "metadata": {},
        "volume": {},
        "media": {},
        "topics": {},
        "priority": {},
    })

    assert result["headline"]
    assert result["overview"]
    assert result["key_findings"]
    assert result["overall_assessment"]


def test_volume_change_threshold_boundaries():
    report = create_report()

    report["volume"]["summary"]["change_percentage"] = 5.0
    assert (
        generate_executive_summary(report)["volume_trend"]
        == "stable"
    )

    report["volume"]["summary"]["change_percentage"] = -5.0
    assert (
        generate_executive_summary(report)["volume_trend"]
        == "stable"
    )

    report["volume"]["summary"]["change_percentage"] = 5.1
    assert (
        generate_executive_summary(report)["volume_trend"]
        == "increasing"
    )

    report["volume"]["summary"]["change_percentage"] = -5.1
    assert (
        generate_executive_summary(report)["volume_trend"]
        == "decreasing"
    )


