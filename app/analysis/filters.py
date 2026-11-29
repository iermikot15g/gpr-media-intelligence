from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class VolumeFilters:
    date_from: date
    date_to: date
    source_id: int | None = None


def validate_volume_filters(
    date_from: date,
    date_to: date,
    source_id: int | None = None,
) -> VolumeFilters:
    """Validasi filter analisis volume tanpa mengakses atau mengubah arsip."""

    if not isinstance(date_from, date) or not isinstance(date_to, date):
        raise ValueError("Tanggal awal dan akhir harus berupa tanggal yang valid.")

    if date_from > date_to:
        raise ValueError("Tanggal awal tidak boleh melebihi tanggal akhir.")

    if source_id is not None and source_id <= 0:
        raise ValueError("ID media harus berupa bilangan positif.")

    return VolumeFilters(
        date_from=date_from,
        date_to=date_to,
        source_id=source_id,
    )