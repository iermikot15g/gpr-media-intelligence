
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


def test_collection_page_renders_archive_quality_dashboard():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        session = testing_session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as client:
            response = client.get("/collection")

        assert response.status_code == 200
        assert "Pengumpulan Artikel" in response.text
        assert "Kualitas Arsip Berita" in response.text
        assert "Ringkasan Kualitas" in response.text
        assert "Distribusi Panjang Konten" in response.text
        assert "Konten pendek merupakan indikator" in response.text
        assert "Total Artikel" in response.text
        assert "Riwayat Pengumpulan" in response.text

    finally:
        app.dependency_overrides.pop(get_db, None)
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
