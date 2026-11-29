
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import MediaSource, MonitoringTopic


def setup_test_database():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()

    source = MediaSource(
        name="Media Uji Reports",
        base_url="https://reports-test.example",
        is_active=True,
    )

    topic = MonitoringTopic(
        name="Topik Uji Reports",
        keywords='["infrastruktur"]',
        is_active=True,
        sources=[source],
    )

    db.add_all([source, topic])
    db.commit()
    db.close()

    def override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db

    return engine, TestingSessionLocal


def teardown_test_database(engine):
    app.dependency_overrides.pop(get_db, None)
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_reports_page_renders_configuration():
    engine, _ = setup_test_database()

    try:
        with TestClient(app) as client:
            response = client.get("/reports")

        assert response.status_code == 200
        assert "Report Builder" in response.text
        assert "Konfigurasi Laporan" in response.text
        assert "Media Uji Reports" in response.text
        assert "Topik Uji Reports" in response.text
        assert "Buat Preview Laporan" in response.text
    finally:
        teardown_test_database(engine)


def test_reports_page_generates_preview(monkeypatch):
    engine, _ = setup_test_database()

    fake_report = {
        "metadata": {
            "report_type": "periodic",
            "title": "Laporan Periodik Pemberitaan",
            "date_from": "2026-11-01",
            "date_to": "2026-11-29",
            "source_id": None,
            "topic_id": None,
            "topic_name": None,
            "generated_at": "2026-11-29T00:00:00+00:00",
        },
        "volume": {
            "summary": {
                "total_articles": 10,
                "undated_articles": 1,
                "previous_period_articles": 8,
                "change_percentage": 25.0,
            },
        },
        "media": {
            "summary": {"total_sources": 1},
            "ranking": [],
        },
        "topics": {
            "ranking": [],
        },
        "priority": {
            "summary": {"total_articles": 2},
            "priority_distribution": [],
            "articles": [],
        },
    }

    def fake_build_report(**kwargs):
        assert kwargs["report_type"] == "periodic"
        assert kwargs["date_from"] == date(2026, 11, 1)
        assert kwargs["date_to"] == date(2026, 11, 29)
        return fake_report

    monkeypatch.setattr(
        "app.main.build_report",
        fake_build_report,
    )

    try:
        with TestClient(app) as client:
            response = client.get(
                "/reports",
                params={
                    "generate": 1,
                    "report_type": "periodic",
                    "date_from": "2026-11-01",
                    "date_to": "2026-11-29",
                },
            )

        assert response.status_code == 200
        assert "Laporan Periodik Pemberitaan" in response.text
        assert "Ringkasan Volume Pemberitaan" in response.text
        assert "10" in response.text
        assert "Distribusi Prioritas" in response.text
    finally:
        teardown_test_database(engine)


def test_reports_page_handles_invalid_filter(monkeypatch):
    engine, _ = setup_test_database()

    def unexpected_build_report(**kwargs):
        raise AssertionError(
            "build_report tidak boleh dipanggil untuk filter invalid."
        )

    monkeypatch.setattr(
        "app.main.build_report",
        unexpected_build_report,
    )

    try:
        with TestClient(app) as client:
            response = client.get(
                "/reports",
                params={
                    "generate": 1,
                    "report_type": "periodic",
                    "date_from": "2026-11-29",
                    "date_to": "2026-11-01",
                },
            )

        assert response.status_code == 200
        assert "Filter laporan tidak valid" in response.text
    finally:
        teardown_test_database(engine)
