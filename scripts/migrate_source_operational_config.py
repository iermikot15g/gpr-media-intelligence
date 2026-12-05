
"""Idempotent additive migration for per-source operational configuration."""

import argparse
from pathlib import Path

from sqlalchemy import create_engine, inspect, text


def migrate(database_path):
    database_path = Path(database_path).resolve()

    if not database_path.is_file():
        raise FileNotFoundError(database_path)

    engine = create_engine(
        f"sqlite:///{database_path.as_posix()}"
    )

    try:
        with engine.begin() as connection:
            inspector = inspect(connection)

            if "media_sources" not in inspector.get_table_names():
                raise RuntimeError("Tabel media_sources tidak ditemukan.")

            columns = {
                item["name"]
                for item in inspector.get_columns("media_sources")
            }

            if "operational_config" not in columns:
                connection.execute(text(
                    "ALTER TABLE media_sources "
                    "ADD COLUMN operational_config TEXT"
                ))
                print("Kolom operational_config berhasil ditambahkan.")
            else:
                print("Kolom operational_config sudah tersedia.")

            # Pemeriksaan integritas database
            integrity_result = connection.execute(
                text("PRAGMA integrity_check")
            ).scalar()

            if integrity_result != "ok":
                raise RuntimeError(
                    f"Integritas database gagal: {integrity_result}"
                )

            print("Pemeriksaan integritas database berhasil.")

        print("Migrasi operational_config berhasil.")

    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(
        description="Migrasi konfigurasi operasional sumber media."
    )
    parser.add_argument(
        "--database",
        required=True,
        help="Path database SQLite yang akan dimigrasikan.",
    )
    args = parser.parse_args()

    migrate(args.database)


if __name__ == "__main__":
    main()
