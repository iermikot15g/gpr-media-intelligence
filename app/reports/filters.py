from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class ReportFilters:
    report_type: str
    date_from: date
    date_to: date
    source_id: int | None = None
    topic_id: int | None = None


def validate_report_filters(
    report_type: str,
    date_from: date,
    date_to: date,
    source_id: int | None = None,
    topic_id: int | None = None,
) -> ReportFilters:

    if report_type not in {"periodic", "topic"}:
        raise ValueError("Jenis laporan tidak valid.")

    if not isinstance(date_from, date) or not isinstance(date_to, date):
        raise ValueError("Tanggal laporan harus valid.")

    if date_from > date_to:
        raise ValueError("Tanggal awal tidak boleh melebihi tanggal akhir.")

    if source_id is not None and source_id <= 0:
        raise ValueError("ID media harus berupa bilangan positif.")

    if topic_id is not None and topic_id <= 0:
        raise ValueError("ID topik harus berupa bilangan positif.")

    if report_type == "topic" and topic_id is None:
        raise ValueError("Laporan berbasis topik harus memiliki topik.")

    if report_type == "periodic" and topic_id is not None:
        raise ValueError("Laporan periodik tidak menggunakan filter topik.")

    return ReportFilters(
        report_type=report_type,
        date_from=date_from,
        date_to=date_to,
        source_id=source_id,
        topic_id=topic_id,
    )