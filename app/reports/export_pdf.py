from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    KeepTogether,
)


def _safe(value):
    if value is None:
        return "-"
    return escape(str(value))


def _priority_label(level):
    labels = {
        "high": "Tinggi",
        "medium": "Sedang",
        "review": "Perlu Ditinjau",
    }
    return labels.get(level, str(level or "-"))


def _table(data, widths=None):
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#172554")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("LEADING", (0, 0), (-1, -1), 9),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [
            colors.white, colors.HexColor("#F1F5F9")
        ]),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return table


def generate_pdf(report):
    output = BytesIO()

    doc = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title=report["metadata"]["title"],
        author="GPR Media Intelligence",
    )

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=18,
        leading=22,
        alignment=TA_LEFT,
        textColor=colors.HexColor("#172554"),
        spaceAfter=8,
    )

    heading_style = ParagraphStyle(
        "ReportHeading",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=15,
        textColor=colors.HexColor("#172554"),
        spaceBefore=8,
        spaceAfter=4,
    )

    insight_title_style = ParagraphStyle(
        "ReportInsightTitle",
        parent=styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=9.5,
        leading=12,
        textColor=colors.HexColor("#172554"),
        spaceAfter=3,
    )

    body_style = ParagraphStyle(
        "ReportBody",
        parent=styles["BodyText"],
        fontSize=9,
        leading=12,
    )

    insight_body_style = ParagraphStyle(
        "ReportInsightBody",
        parent=body_style,
        fontSize=8.5,
        leading=11,
        spaceAfter=4,
    )

    recommendation_style = ParagraphStyle(
        "ReportRecommendation",
        parent=body_style,
        fontSize=8,
        leading=10.5,
        leftIndent=8,
        spaceAfter=5,
    )

    small_style = ParagraphStyle(
        "ReportSmall",
        parent=body_style,
        fontSize=7,
        leading=9,
    )

    executive_headline_style = ParagraphStyle(
        "ExecutiveHeadline",
        parent=heading_style,
        fontSize=11,
        leading=14,
        spaceBefore=5,
        spaceAfter=5,
    )

    executive_body_style = ParagraphStyle(
        "ExecutiveBody",
        parent=body_style,
        fontSize=8.5,
        leading=12,
        spaceAfter=6,
    )

    executive_label_style = ParagraphStyle(
        "ExecutiveLabel",
        parent=body_style,
        fontName="Helvetica-Bold",
        fontSize=8.5,
        leading=11,
        spaceBefore=5,
        spaceAfter=3,
    )

    executive_small_style = ParagraphStyle(
        "ExecutiveSmall",
        parent=body_style,
        fontSize=7.5,
        leading=10,
        textColor=colors.HexColor("#475569"),
        spaceBefore=5,
    )

    story = []
    metadata = report["metadata"]
    volume = report["volume"]["summary"]
    media = report["media"]
    topics = report["topics"]
    priority = report["priority"]

    story.append(Paragraph(_safe(metadata["title"]), title_style))
    story.append(Paragraph(
        "Periode: %s sampai %s" % (
            _safe(metadata["date_from"]),
            _safe(metadata["date_to"]),
        ),
        body_style,
    ))
    story.append(Paragraph(
        "Dibuat: %s" % _safe(metadata.get("generated_at")),
        body_style,
    ))
    story.append(Spacer(1, 8))

    story.append(Paragraph("Ringkasan Eksekutif", heading_style))

    summary_data = [
        ["Indikator", "Nilai"],
        ["Total artikel", str(volume.get("total_articles", 0))],
        ["Artikel tanpa tanggal", str(volume.get("undated_articles", 0))],
        ["Media terpantau", str(media["summary"].get("total_media", 0))],
        ["Artikel prioritas unik", str(priority["summary"].get("total_articles", 0))],
        ["Prioritas tinggi", str(priority["summary"].get("high", 0))],
        ["Prioritas sedang", str(priority["summary"].get("medium", 0))],
        ["Perlu ditinjau", str(priority["summary"].get("review", 0))],
    ]
    story.append(_table(summary_data, [65 * mm, 40 * mm]))

    # Narasi Executive Summary
    executive = report.get("executive_summary") or {}

    if executive:
        headline = executive.get("headline")
        if headline:
            story.append(Paragraph(
                _safe(headline),
                executive_headline_style,
            ))

        overview = executive.get("overview")
        if overview:
            story.append(Paragraph(
                _safe(overview),
                executive_body_style,
            ))

        volume_assessment = executive.get("volume_assessment")
        if volume_assessment:
            story.append(Paragraph(
                "Penilaian Dinamika Pemberitaan",
                executive_label_style,
            ))
            story.append(Paragraph(
                _safe(volume_assessment),
                executive_body_style,
            ))

        findings = executive.get("key_findings") or []
        if findings:
            story.append(Paragraph(
                "Temuan Utama",
                executive_label_style,
            ))

            for index, finding in enumerate(findings, start=1):
                category = _safe(finding.get("category", ""))
                title = _safe(finding.get("title"))
                description = _safe(finding.get("description"))

                story.append(Paragraph(
                    "<b>%s. %s</b> <font color='#64748B'>(%s)</font><br/>%s"
                    % (index, title, category, description),
                    executive_body_style,
                ))

        attention_items = executive.get("strategic_attention") or []
        if attention_items:
            story.append(Paragraph(
                "Area Perhatian Strategis",
                executive_label_style,
            ))

            for index, item in enumerate(attention_items, start=1):
                story.append(Paragraph(
                    "%s. %s" % (index, _safe(item)),
                    executive_body_style,
                ))

        overall_assessment = executive.get("overall_assessment")
        if overall_assessment:
            story.append(Paragraph(
                "Kesimpulan Eksekutif",
                executive_label_style,
            ))
            story.append(Paragraph(
                _safe(overall_assessment),
                executive_body_style,
            ))

        scope_note = executive.get("scope_note")
        if scope_note:
            story.append(Paragraph(
                _safe(scope_note),
                executive_small_style,
            ))

    # Insight dan rekomendasi otomatis
    insights = report.get("insights", [])

    story.append(Paragraph(
        "Insight dan Rekomendasi Otomatis",
        heading_style,
    ))

    if insights:
        for insight in insights:
            insight_content = [
                Paragraph(
                    _safe(insight.get("title")),
                    insight_title_style,
                ),
                Paragraph(
                    _safe(insight.get("description")),
                    insight_body_style,
                ),
            ]

            recommendation = insight.get("recommendation")
            if recommendation:
                insight_content.append(
                    Paragraph(
                        "<b>Rekomendasi:</b> %s" % _safe(recommendation),
                        recommendation_style,
                    )
                )

            story.append(KeepTogether(insight_content))
            story.append(Spacer(1, 3))
    else:
        story.append(Paragraph(
            "Tidak tersedia insight otomatis untuk laporan ini.",
            body_style,
        ))

    story.append(Paragraph("Volume Pemberitaan", heading_style))
    volume_data = [
        ["Indikator", "Nilai"],
        ["Total artikel", str(volume.get("total_articles", 0))],
        ["Periode sebelumnya", str(volume.get("previous_period_articles", 0))],
        [
            "Perubahan",
            (
                str(volume["change_percentage"]) + "%"
                if volume.get("change_percentage") is not None
                else "-"
            ),
        ],
    ]
    story.append(_table(volume_data, [65 * mm, 40 * mm]))

    story.append(Paragraph("Tren Harian", heading_style))
    daily = report["volume"].get("daily_trend", [])
    daily_data = [["Tanggal", "Jumlah"]]
    daily_data.extend([
        [_safe(item.get("date")), str(item.get("count", 0))]
        for item in daily
    ])
    story.append(_table(daily_data, [45 * mm, 30 * mm]))

    story.append(Paragraph("Distribusi dan Produktivitas Media", heading_style))
    media_data = [["Peringkat", "Media", "Artikel", "Kontribusi", "Perubahan"]]
    for item in media.get("ranking", []):
        change = item.get("change_percentage")
        media_data.append([
            str(item.get("rank", "-")),
            _safe(item.get("source_name")),
            str(item.get("article_count", 0)),
            str(item.get("percentage", 0)) + "%",
            str(change) + "%" if change is not None else "-",
        ])
    story.append(_table(media_data))

    story.append(Paragraph("Analisis Topik", heading_style))
    topic_data = [["Peringkat", "Topik", "Kecocokan", "Kontribusi", "Perubahan"]]
    for item in topics.get("ranking", []):
        change = item.get("change_percentage")
        topic_data.append([
            str(item.get("rank", "-")),
            _safe(item.get("topic_name")),
            str(item.get("article_count", 0)),
            str(item.get("percentage", 0)) + "%",
            str(change) + "%" if change is not None else "-",
        ])
    story.append(_table(topic_data))

    priority_data = [["Prioritas", "Jumlah", "Kontribusi", "Perubahan"]]
    for item in priority.get("priority_distribution", []):
        change = item.get("change_percentage")
        priority_data.append([
            _priority_label(item.get("level")),
            str(item.get("count", 0)),
            str(item.get("percentage", 0)) + "%",
            str(change) + "%" if change is not None else "-",
        ])
    story.append(KeepTogether([
        Paragraph("Distribusi Prioritas", heading_style),
        _table(priority_data),
    ]))

    story.append(KeepTogether([
        Paragraph("Daftar Artikel Prioritas", heading_style),
        Spacer(1, 2),
    ]))

    article_data = [[
        "No.", "Judul Artikel", "Media", "Tanggal",
        "Prioritas", "Skor", "Topik",
    ]]

    for index, item in enumerate(priority.get("articles", []), start=1):
        article = item.get("article")
        source = item.get("source") or getattr(article, "source", None)

        title = getattr(article, "title", "-")
        url = getattr(article, "url", None)
        if url:
            title = '<link href="%s">%s</link>' % (
                _safe(url), _safe(title)
            )
        else:
            title = _safe(title)

        published = getattr(article, "published_at", None)
        published_text = published.strftime("%d-%m-%Y") if published else "-"

        article_data.append([
            str(index),
            Paragraph(title, small_style),
            _safe(getattr(source, "name", "-")),
            published_text,
            _priority_label(item.get("relevance_level")),
            str(item.get("relevance_score", 0)),
            Paragraph(
                _safe(", ".join(item.get("topic_names") or [])),
                small_style,
            ),
        ])

    story.append(_table(
        article_data,
        [10 * mm, 95 * mm, 35 * mm, 25 * mm, 30 * mm, 15 * mm, 45 * mm],
    ))

    story.append(Spacer(1, 10))
    story.append(Paragraph(
        "Dokumen ini dihasilkan secara otomatis oleh "
        "GPR Media Intelligence berdasarkan data arsip "
        "dan hasil analisis pada periode yang dipilih.",
        body_style,
    ))

    doc.build(story)
    return output.getvalue()
