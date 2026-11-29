from types import SimpleNamespace

from app.main import score_article_relevance


def article(title="", summary="", content=""):
    return SimpleNamespace(title=title, summary=summary, content=content)


def test_single_generic_keyword_in_body_is_marked_for_review():
    result = score_article_relevance(
        article(title="Wacana E-Voting Pilkades", content="Infrastruktur disebut sekilas."),
        ["infrastruktur"],
    )
    assert result["matched_keywords"] == ["infrastruktur"]
    assert result["relevance_level"] == "review"
    assert "isi" in result["match_locations"]["infrastruktur"]


def test_single_word_in_title_is_not_automatically_high():
    result = score_article_relevance(
        article(title="Jembatan Kerinduan dalam Pameran Lukisan"),
        ["jembatan"],
    )
    assert result["relevance_level"] == "medium"
    assert result["relevance_label"] == "Prioritas sedang"


def test_specific_phrase_in_title_gets_high_priority():
    result = score_article_relevance(
        article(title="Pembangunan Jalan Kabupaten Mulai Dikerjakan"),
        ["pembangunan jalan"],
    )
    assert result["relevance_level"] == "high"
    assert "judul" in result["match_locations"]["pembangunan jalan"]


def test_multiple_keywords_add_corroborating_evidence():
    result = score_article_relevance(
        article(
            title="Pembangunan Jalan dan Jembatan Daerah",
            summary="Proyek infrastruktur mulai dikerjakan.",
        ),
        ["pembangunan jalan", "jembatan", "infrastruktur"],
    )
    assert len(result["matched_keywords"]) == 3
    assert result["relevance_level"] == "high"


def test_keyword_does_not_match_inside_another_word():
    result = score_article_relevance(
        article(title="Menjembatani Aspirasi Warga"),
        ["jembatan"],
    )
    assert result["matched_keywords"] == []


def test_case_insensitive_matching():
    result = score_article_relevance(
        article(title="INFRASTRUKTUR DAERAH"),
        ["infrastruktur"],
    )
    assert result["matched_keywords"] == ["infrastruktur"]
    assert result["relevance_level"] == "medium"
