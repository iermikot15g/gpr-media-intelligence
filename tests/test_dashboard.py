import json
from datetime import datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import MediaSource, MonitoringTopic, NewsArticle


def test_dashboard_renders_live_archive_and_monitoring_summary():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    source = MediaSource(
        name="Media Uji Dashboard",
        base_url="https://dashboard-test.example",
        is_active=True,
    )
    db.add(source)
    db.flush()

    article = NewsArticle(
        source_id=source.id,
        url="https://dashboard-test.example/berita/infrastruktur",
        canonical_url="https://dashboard-test.example/berita/infrastruktur",
        title="Pembangunan Jalan Infrastruktur Daerah",
        summary="Pembangunan jalan mulai dilakukan.",
        content="Informasi pembangunan jalan daerah.",
        published_at=datetime.utcnow() - timedelta(days=1),
        collected_at=datetime.utcnow(),
    )
    topic = MonitoringTopic(
        name="Infrastruktur Daerah Uji",
        keywords=json.dumps(["pembangunan jalan", "infrastruktur"]),
        is_active=True,
        sources=[source],
    )
    db.add_all([article, topic])
    db.commit()
    db.close()

    def override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            response = client.get("/?period=7")
        assert response.status_code == 200
        assert "Dashboard" in response.text
        assert "Total artikel arsip" in response.text
        assert "Media Uji Dashboard" in response.text
        assert "Infrastruktur Daerah Uji" in response.text
        assert "Prioritas tinggi" in response.text or "Prioritas sedang" in response.text
    finally:
        app.dependency_overrides.pop(get_db, None)
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
