from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo


def _priority_label(level):
    labels = {
        "high": "Tinggi",
        "medium": "Sedang",
        "review": "Perlu Ditinjau",
    }
    return labels.get(level, str(level or "-"))


def _safe(value):
    if value is None:
        return "-"
    return value


def generate_excel(report):
    wb = Workbook()
    ws_summary = wb.active
    ws_summary.title = "Ringkasan"

    sheets = {
        "Ringkasan": ws_summary,
        "Volume": wb.create_sheet("Volume"),
        "Media": wb.create_sheet("Media"),
        "Topik": wb.create_sheet("Topik"),
        "Prioritas": wb.create_sheet("Prioritas"),
        "Artikel": wb.create_sheet("Artikel"),
        "Insight": wb.create_sheet("Insight"),
        "Eksekutif": wb.create_sheet("Eksekutif"),
    }

    metadata = report["metadata"]
    volume = report["volume"]
    media = report["media"]
    topics = report["topics"]
    priority = report["priority"]

    ws = sheets["Ringkasan"]
    ws.append(["LAPORAN GPR MEDIA INTELLIGENCE"])
    ws.append(["Judul", metadata.get("title")])
    ws.append(["Tanggal awal", metadata.get("date_from")])
    ws.append(["Tanggal akhir", metadata.get("date_to")])
    ws.append(["Dibuat", metadata.get("generated_at")])
    ws.append([])
    ws.append(["Indikator", "Nilai"])
    ws.append(["Total artikel", volume["summary"].get("total_articles", 0)])
    ws.append(["Artikel tanpa tanggal", volume["summary"].get("undated_articles", 0)])
    ws.append(["Media terpantau", media["summary"].get("total_media", 0)])
    ws.append(["Artikel prioritas unik", priority["summary"].get("total_articles", 0)])
    ws.append(["Prioritas tinggi", priority["summary"].get("high", 0)])
    ws.append(["Prioritas sedang", priority["summary"].get("medium", 0)])
    ws.append(["Perlu ditinjau", priority["summary"].get("review", 0)])
    ws.append(["Periode sebelumnya", volume["summary"].get("previous_period_articles", 0)])
    ws.append(["Perubahan volume (%)", volume["summary"].get("change_percentage")])

    # Executive Summary pada sheet Ringkasan
    executive = report.get("executive_summary") or {}
    executive_start_row = ws.max_row + 2

    ws.append([])
    ws.append(["RINGKASAN EKSEKUTIF"])

    if executive:
        ws.append(["Headline", _safe(executive.get("headline"))])
        ws.append(["Ikhtisar", _safe(executive.get("overview"))])
        ws.append([
            "Tren Volume",
            _safe(executive.get("volume_trend_label")),
        ])
        ws.append([
            "Penilaian Volume",
            _safe(executive.get("volume_assessment")),
        ])

        ws.append(["TEMUAN UTAMA"])

        for finding in executive.get("key_findings", []):
            category = finding.get("category") or "-"
            title = finding.get("title") or "-"
            description = finding.get("description") or "-"

            ws.append([
                "%s - %s" % (category, title),
                description,
            ])

        attention = executive.get("strategic_attention") or []
        if attention:
            ws.append(["AREA PERHATIAN STRATEGIS"])
            for item in attention:
                ws.append(["Perhatian", item])

        ws.append([
            "Kesimpulan Eksekutif",
            _safe(executive.get("overall_assessment")),
        ])
        ws.append([
            "Catatan Ruang Lingkup",
            _safe(executive.get("scope_note")),
        ])
    else:
        ws.append([
            "Keterangan",
            "Ringkasan eksekutif tidak tersedia.",
        ])

    ws = sheets["Volume"]
    ws.append(["Tanggal", "Jumlah Artikel"])
    for item in volume.get("daily_trend", []):
        ws.append([item.get("date"), item.get("count", 0)])

    ws.append([])
    ws.append(["Distribusi Media", "Jumlah Artikel", "Kontribusi (%)"])
    for item in volume.get("source_distribution", []):
        ws.append([
            item.get("source_name"),
            item.get("article_count", 0),
            item.get("percentage", 0),
        ])

    ws = sheets["Media"]
    ws.append([
        "Peringkat", "Media", "Jumlah Artikel", "Kontribusi (%)",
        "Artikel Sebelumnya", "Perubahan (%)",
    ])
    for item in media.get("ranking", []):
        ws.append([
            item.get("rank"),
            item.get("source_name"),
            item.get("article_count", 0),
            item.get("percentage", 0),
            item.get("previous_period_articles", 0),
            item.get("change_percentage"),
        ])

    ws = sheets["Topik"]
    ws.append([
        "Peringkat", "Topik", "Jumlah Kecocokan", "Kontribusi (%)",
        "Kecocokan Sebelumnya", "Perubahan (%)",
    ])
    for item in topics.get("ranking", []):
        ws.append([
            item.get("rank"),
            item.get("topic_name"),
            item.get("article_count", 0),
            item.get("percentage", 0),
            item.get("previous_period_articles", 0),
            item.get("change_percentage"),
        ])

    ws = sheets["Prioritas"]
    ws.append([
        "Prioritas", "Jumlah Artikel", "Kontribusi (%)",
        "Artikel Sebelumnya", "Perubahan (%)",
    ])
    for item in priority.get("priority_distribution", []):
        ws.append([
            _priority_label(item.get("level")),
            item.get("count", 0),
            item.get("percentage", 0),
            item.get("previous_period_articles", 0),
            item.get("change_percentage"),
        ])

    ws = sheets["Artikel"]
    ws.append([
        "No.", "Judul", "URL", "Media", "Tanggal Publikasi",
        "Prioritas", "Skor", "Topik", "Kata Kunci", "Alasan",
    ])

    for index, item in enumerate(priority.get("articles", []), start=1):
        article = item.get("article")
        source = item.get("source") or getattr(article, "source", None)

        published = getattr(article, "published_at", None)
        published_text = published.strftime("%Y-%m-%d") if published else None

        ws.append([
            index,
            _safe(getattr(article, "title", None)),
            _safe(getattr(article, "url", None)),
            _safe(getattr(source, "name", None)),
            published_text,
            _priority_label(item.get("relevance_level")),
            item.get("relevance_score", 0),
            ", ".join(item.get("topic_names") or []),
            ", ".join(item.get("matched_keywords") or []),
            ", ".join(item.get("relevance_reasons") or []),
        ])

    # Sheet insight dan rekomendasi
    ws = sheets["Insight"]
    ws.append([
        "No.",
        "Kategori",
        "Judul Insight",
        "Analisis",
        "Rekomendasi",
    ])

    for index, insight in enumerate(report.get("insights", []), start=1):
        ws.append([
            index,
            _safe(insight.get("category")),
            _safe(insight.get("title")),
            _safe(insight.get("description")),
            _safe(insight.get("recommendation")),
        ])
    
    # Sheet ringkasan eksekutif
    ws = sheets["Eksekutif"]
    executive = report.get("executive_summary") or {}

    ws.append(["RINGKASAN EKSEKUTIF"])
    ws.append(["Komponen", "Uraian"])

    ws.append([
        "Headline",
        _safe(executive.get("headline")),
    ])
    ws.append([
        "Gambaran Umum",
        _safe(executive.get("overview")),
    ])
    ws.append([
        "Tren Volume",
        _safe(executive.get("volume_trend_label")),
    ])
    ws.append([
        "Penilaian Dinamika Pemberitaan",
        _safe(executive.get("volume_assessment")),
    ])

    for index, finding in enumerate(
        executive.get("key_findings") or [],
        start=1,
    ):
        ws.append([
            "Temuan Utama %s - %s" % (
                index,
                finding.get("title", "-"),
            ),
            _safe(finding.get("description")),
        ])

    for index, item in enumerate(
        executive.get("strategic_attention") or [],
        start=1,
    ):
        ws.append([
            "Perhatian Strategis %s" % index,
            _safe(item),
        ])

    ws.append([
        "Kesimpulan Eksekutif",
        _safe(executive.get("overall_assessment")),
    ])
    ws.append([
        "Catatan Ruang Lingkup",
        _safe(executive.get("scope_note")),
    ])

    # Format seluruh worksheet
    header_fill = PatternFill(
        fill_type="solid",
        fgColor="172554",
    )
    header_font = Font(
        bold=True,
        color="FFFFFF",
    )
    thin_border = Border(
        bottom=Side(style="thin", color="CBD5E1")
    )

    for sheet in wb.worksheets:
        sheet.freeze_panes = "A2"
        sheet.sheet_view.showGridLines = False

        for row in sheet.iter_rows():
            for cell in row:
                cell.alignment = Alignment(
                    vertical="top",
                    wrap_text=True,
                )

                if cell.value is not None:
                    cell.border = thin_border

        # Header tabel utama pada sheet
        header_row = 1
        if sheet.title == "Ringkasan":
            header_row = 7
        elif sheet.title == "Volume":
            header_row = 1

        if sheet.max_row >= header_row:
            for cell in sheet[header_row]:
                if cell.value is not None:
                    cell.fill = header_fill
                    cell.font = header_font

        # Header bagian distribusi volume
        if sheet.title == "Volume":
            for cell in sheet[4]:
                if cell.value is not None:
                    cell.fill = header_fill
                    cell.font = header_font

        # Lebar kolom otomatis dengan batas
        for column_cells in sheet.columns:
            column_letter = get_column_letter(column_cells[0].column)
            max_length = 0

            for cell in column_cells:
                if cell.value is not None:
                    max_length = max(
                        max_length,
                        len(str(cell.value)),
                    )

            sheet.column_dimensions[column_letter].width = min(
                max(max_length + 2, 12),
                55,
            )

    # Format tambahan untuk bagian Executive Summary
    summary_sheet = sheets["Ringkasan"]
    summary_sheet.column_dimensions["A"].width = 30
    summary_sheet.column_dimensions["B"].width = 90

    section_fill = PatternFill(
        fill_type="solid",
        fgColor="DBEAFE",
    )
    section_font = Font(
        bold=True,
        color="172554",
    )

    for row_number in range(executive_start_row, summary_sheet.max_row + 1):
        first_value = summary_sheet.cell(row_number, 1).value

        if first_value in [
            "RINGKASAN EKSEKUTIF",
            "TEMUAN UTAMA",
            "AREA PERHATIAN STRATEGIS",
        ]:
            for cell in summary_sheet[row_number][:2]:
                cell.fill = section_fill
                cell.font = section_font

        summary_sheet.row_dimensions[row_number].height = 36

        for column_number in (1, 2):
            cell = summary_sheet.cell(row_number, column_number)
            cell.alignment = Alignment(
                vertical="top",
                wrap_text=True,
            )

    # Lebar kolom khusus sheet insight
    insight_sheet = sheets["Insight"]
    insight_sheet.column_dimensions["A"].width = 8
    insight_sheet.column_dimensions["B"].width = 18
    insight_sheet.column_dimensions["C"].width = 30
    insight_sheet.column_dimensions["D"].width = 65
    insight_sheet.column_dimensions["E"].width = 65

    # Format khusus sheet eksekutif
    executive_sheet = sheets["Eksekutif"]
    executive_sheet.column_dimensions["A"].width = 36
    executive_sheet.column_dimensions["B"].width = 100
    executive_sheet.freeze_panes = "A3"

    executive_sheet.merge_cells("A1:B1")
    executive_sheet["A1"].font = Font(
        bold=True,
        size=14,
        color="FFFFFF",
    )
    executive_sheet["A1"].fill = header_fill
    executive_sheet["A1"].alignment = Alignment(
        vertical="center",
        horizontal="left",
    )
    executive_sheet.row_dimensions[1].height = 25

    for cell in executive_sheet[2]:
        cell.fill = header_fill
        cell.font = header_font

    # Tambahkan filter pada tabel data
    for sheet_name in ["Media", "Topik", "Prioritas", "Artikel", "Insight"]:
        sheet = sheets[sheet_name]
        if sheet.max_row >= 2:
            sheet.auto_filter.ref = sheet.dimensions

    for sheet_name in ["Volume"]:
        sheet = sheets[sheet_name]
        sheet.auto_filter.ref = "A1:B%d" % sheet.max_row

    output = BytesIO()
    wb.save(output)
    return output.getvalue()
