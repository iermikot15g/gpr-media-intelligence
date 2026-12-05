
import sqlite3

import pytest

from scripts.migrate_source_operational_config import migrate


def create_test_database(path, include_media_sources=True):
    connection = sqlite3.connect(path)

    if include_media_sources:
        connection.execute("""
            CREATE TABLE media_sources (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                base_url TEXT NOT NULL,
                validation_status TEXT
            )
        """)
        connection.execute("""
            INSERT INTO media_sources
            (id, name, base_url, validation_status)
            VALUES (1, 'MEMO Online', 'https://www.memoonline.co.id', 'passed')
        """)

        connection.execute("""
            CREATE TABLE news_articles (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL
            )
        """)
        connection.execute("""
            INSERT INTO news_articles (id, title)
            VALUES (1, 'Artikel pengujian')
        """)

    connection.commit()
    connection.close()


def test_migration_adds_operational_config_column(tmp_path):
    database = tmp_path / "test.db"
    create_test_database(database)

    migrate(database)

    connection = sqlite3.connect(database)
    columns = {
        row[1]
        for row in connection.execute("PRAGMA table_info(media_sources)")
    }
    connection.close()

    assert "operational_config" in columns


def test_migration_is_idempotent(tmp_path):
    database = tmp_path / "test.db"
    create_test_database(database)

    migrate(database)
    migrate(database)

    connection = sqlite3.connect(database)
    columns = [
        row[1]
        for row in connection.execute("PRAGMA table_info(media_sources)")
    ]
    connection.close()

    assert columns.count("operational_config") == 1


def test_migration_preserves_existing_data(tmp_path):
    database = tmp_path / "test.db"
    create_test_database(database)

    migrate(database)

    connection = sqlite3.connect(database)

    source = connection.execute(
        "SELECT name, base_url, validation_status, operational_config "
        "FROM media_sources WHERE id = 1"
    ).fetchone()

    article = connection.execute(
        "SELECT title FROM news_articles WHERE id = 1"
    ).fetchone()

    connection.close()

    assert source == (
        "MEMO Online",
        "https://www.memoonline.co.id",
        "passed",
        None,
    )
    assert article == ("Artikel pengujian",)


def test_migration_fails_when_media_sources_table_missing(tmp_path):
    database = tmp_path / "test.db"
    create_test_database(database, include_media_sources=False)

    with pytest.raises(RuntimeError, match="media_sources"):
        migrate(database)

def test_migration_fails_when_integrity_check_fails(
    tmp_path,
    monkeypatch,
):
    from sqlalchemy.engine import Connection

    database = tmp_path / "test.db"
    create_test_database(database)

    original_execute = Connection.execute

    def mocked_execute(self, statement, *args, **kwargs):
        if "PRAGMA integrity_check" in str(statement):
            return self.exec_driver_sql(
                "SELECT 'simulated integrity failure'"
            )

        return original_execute(self, statement, *args, **kwargs)

    monkeypatch.setattr(Connection, "execute", mocked_execute)

    with pytest.raises(RuntimeError, match="Integritas database gagal"):
        migrate(database)