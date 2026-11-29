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
        name="Media Uji Export",
        base_url="https://export-test.example",
        is_active=True,
    )
    topic = MonitoringTopic(
        name="Topik Uji Export",
        keywords='["ekonomi"]',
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
    return engine


def teardown_test_database(engine):
    app.dependency_overrides.pop(get_db, None)
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_pdf_export_route(monkeypatch):
    engine = setup_test_database()
    captured = {}

    def fake_build_report(**kwargs):
        captured.update(kwargs)
        return {"metadata": {"title": "Test"}}

    def fake_generate_pdf(report):
        assert report == {"metadata": {"title": "Test"}}
        return b"%PDF-test-content"

    monkeypatch.setattr("app.main.build_report", fake_build_report)
    monkeypatch.setattr("app.main.generate_pdf", fake_generate_pdf)

    try:
        with TestClient(app) as client:
            response = client.get(
                "/reports/export/pdf",
                params={
                    "report_type": "periodic",
                    "date_from": "2026-11-01",
                    "date_to": "2026-11-29",
                    "source_id": "1",
                },
            )

        assert response.status_code == 200
        assert response.content == b"%PDF-test-content"
        assert response.headers["content-type"] == "application/pdf"
        assert "attachment" in response.headers["content-disposition"]
        assert "2026-11-01" in response.headers["content-disposition"]
        assert captured["report_type"] == "periodic"
        assert captured["date_from"] == date(2026, 11, 1)
        assert captured["date_to"] == date(2026, 11, 29)
        assert captured["source_id"] == 1
    finally:
        teardown_test_database(engine)


def test_excel_export_route(monkeypatch):
    engine = setup_test_database()
    captured = {}

    def fake_build_report(**kwargs):
        captured.update(kwargs)
        return {"metadata": {"title": "Test"}}

    def fake_generate_excel(report):
        assert report == {"metadata": {"title": "Test"}}
        return b"PK-test-content"

    monkeypatch.setattr("app.main.build_report", fake_build_report)
    monkeypatch.setattr("app.main.generate_excel", fake_generate_excel)

    try:
        with TestClient(app) as client:
            response = client.get(
                "/reports/export/excel",
                params={
                    "report_type": "topic",
                    "date_from": "2026-11-01",
                    "date_to": "2026-11-29",
                    "topic_id": "1",
                },
            )

        assert response.status_code == 200
        assert response.content == b"PK-test-content"
        assert "spreadsheetml" in response.headers["content-type"]
        assert "attachment" in response.headers["content-disposition"]
        assert captured["report_type"] == "topic"
        assert captured["date_from"] == date(2026, 11, 1)
        assert captured["date_to"] == date(2026, 11, 29)
        assert captured["topic_id"] == 1
    finally:
        teardown_test_database(engine)


def test_export_route_rejects_invalid_date_range():
    engine = setup_test_database()

    try:
        with TestClient(app) as client:
            response = client.get(
                "/reports/export/pdf",
                params={
                    "date_from": "2026-11-29",
                    "date_to": "2026-11-01",
                },
            )

        assert response.status_code == 400
    finally:
        teardown_test_database(engine)
