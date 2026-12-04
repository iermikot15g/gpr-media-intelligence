
"""Safely migrate article content hashes and add per-source unique index.

Run from the project root:
    python scripts/migrate_content_hash_uniqueness.py --database data/news_archive_migration_test_retry.db

The database path is mandatory. This script never selects the production
database automatically.
"""

import argparse
from collections import defaultdict
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.collector import generate_content_hash


INDEX_NAME = "ix_news_articles_source_content_hash"
EXPECTED_COLUMNS = ["source_id", "content_hash"]


def parse_args():
    parser = argparse.ArgumentParser(
        description="Migrasi content_hash dan unique index per sumber."
    )
    parser.add_argument(
        "--database",
        required=True,
        help="Path database SQLite yang akan dimigrasikan.",
    )
    return parser.parse_args()


def migrate(database_path):
    database_path = Path(database_path).resolve()

    if not database_path.is_file():
        raise FileNotFoundError(
            f"Database tidak ditemukan: {database_path}"
        )

    database_url = f"sqlite:///{database_path.as_posix()}"
    engine = create_engine(database_url)

    try:
        with engine.begin() as connection:
            inspector = inspect(connection)

            if "news_articles" not in inspector.get_table_names():
                raise RuntimeError(
                    "Migrasi dibatalkan: tabel news_articles tidak ditemukan."
                )

            columns = {
                item["name"]
                for item in inspector.get_columns("news_articles")
            }

            required_columns = {
                "id",
                "source_id",
                "content",
                "content_hash",
            }

            missing_columns = required_columns - columns

            if missing_columns:
                raise RuntimeError(
                    "Migrasi dibatalkan. Kolom tidak tersedia: "
                    + ", ".join(sorted(missing_columns))
                )

            indexes = {
                item["name"]: item
                for item in inspector.get_indexes("news_articles")
            }

            existing_index = indexes.get(INDEX_NAME)

            if existing_index:
                if (
                    not existing_index.get("unique")
                    or existing_index.get("column_names") != EXPECTED_COLUMNS
                ):
                    raise RuntimeError(
                        f"Migrasi dibatalkan: definisi indeks "
                        f"{INDEX_NAME} tidak sesuai."
                    )

            rows = connection.execute(text("""
                SELECT id, source_id, content, content_hash
                FROM news_articles
                ORDER BY id
            """)).mappings().all()

            recalculated = []
            hash_groups = defaultdict(list)
            unchanged = 0

            for row in rows:
                content = row["content"]

                if content is None or not isinstance(content, str):
                    raise RuntimeError(
                        "Migrasi dibatalkan: konten artikel tidak valid "
                        f"(article_id={row['id']})."
                    )

                new_hash = generate_content_hash(content)

                recalculated.append({
                    "id": row["id"],
                    "content_hash": new_hash,
                })

                hash_groups[(row["source_id"], new_hash)].append(
                    row["id"]
                )

                if row["content_hash"] == new_hash:
                    unchanged += 1

            duplicates = {
                key: article_ids
                for key, article_ids in hash_groups.items()
                if len(article_ids) > 1
            }

            if duplicates:
                details = "\n".join(
                    f"source_id={source_id}, hash={content_hash}, "
                    f"article_ids={article_ids}"
                    for (source_id, content_hash), article_ids
                    in list(duplicates.items())[:20]
                )

                raise RuntimeError(
                    "Migrasi dibatalkan: ditemukan konten identik "
                    "dalam sumber yang sama.\n"
                    + details
                )

            if existing_index:
                mismatched = len(rows) - unchanged

                if mismatched:
                    raise RuntimeError(
                        "Migrasi dibatalkan: indeks sudah ada, tetapi "
                        f"{mismatched} hash belum sesuai algoritma baru. "
                        "Perlu audit manual sebelum perubahan."
                    )

                print("Migrasi sudah diterapkan sebelumnya.")
                print(f"Total artikel: {len(rows)}")
                print(f"Indeks terverifikasi: {INDEX_NAME}")
                return

            if recalculated:
                connection.execute(
                    text("""
                        UPDATE news_articles
                        SET content_hash = :content_hash
                        WHERE id = :id
                    """),
                    recalculated,
                )

            connection.execute(text(
                f'CREATE UNIQUE INDEX "{INDEX_NAME}" '
                'ON news_articles (source_id, content_hash)'
            ))

        print("Migrasi berhasil dalam transaksi.")
        print(f"Total artikel       : {len(rows)}")
        print(f"Hash diperbarui     : {len(rows) - unchanged}")
        print(f"Hash tidak berubah  : {unchanged}")
        print(f"Grup duplikasi      : {len(duplicates)}")
        print(f"Unique index        : {INDEX_NAME}")

    finally:
        engine.dispose()


def main():
    args = parse_args()
    migrate(args.database)


if __name__ == "__main__":
    main()
