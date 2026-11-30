def _number(value, default=0):
    try:
        return float(value) if value is not None else default
    except (TypeError, ValueError):
        return default


def _count(value):
    return int(_number(value, 0))


def _percentage(value):
    if value is None:
        return None
    return _number(value, None)


def _format_count(value):
    return f"{_count(value):,}".replace(",", ".")


def _format_percentage(value):
    if value is None:
        return "-"
    number = _number(value, 0)
    formatted = f"{number:.1f}".rstrip("0").rstrip(".")
    return f"{formatted.replace('.', ',')}%"


def _classify_volume_change(change_percentage):
    if change_percentage is None:
        return "unavailable", "Belum dapat dibandingkan"

    change = _number(change_percentage)

    if change > 5:
        return "increasing", "Meningkat"
    if change < -5:
        return "decreasing", "Menurun"
    return "stable", "Relatif stabil"


def generate_executive_summary(report):
    """
    Membuat ringkasan eksekutif dari hasil analisis laporan.

    Fungsi ini tidak mengakses database dan tidak mengubah hasil analisis.
    """
    metadata = report.get("metadata") or {}
    volume = report.get("volume") or {}
    media = report.get("media") or {}
    topics = report.get("topics") or {}
    priority = report.get("priority") or {}

    volume_summary = volume.get("summary") or {}
    media_summary = media.get("summary") or {}
    topic_summary = topics.get("summary") or {}
    priority_summary = priority.get("summary") or {}

    report_type = metadata.get("report_type", "periodic")
    is_topic_report = report_type == "topic"

    total_articles = _count(volume_summary.get("total_articles"))
    undated_articles = _count(volume_summary.get("undated_articles"))
    previous_articles = volume_summary.get("previous_period_articles")
    change_percentage = _percentage(
        volume_summary.get("change_percentage")
    )

    volume_status, volume_status_label = _classify_volume_change(
        change_percentage
    )

    total_priority_articles = _count(
        priority_summary.get("total_articles")
    )
    high_priority = _count(priority_summary.get("high"))
    medium_priority = _count(priority_summary.get("medium"))
    review_priority = _count(priority_summary.get("review"))

    high_percentage = (
        high_priority / total_priority_articles * 100
        if total_priority_articles > 0
        else 0
    )
    review_percentage = (
        review_priority / total_priority_articles * 100
        if total_priority_articles > 0
        else 0
    )

    media_ranking = media.get("ranking") or []
    topic_ranking = topics.get("ranking") or []

    top_media = media_ranking[0] if media_ranking else None
    top_topic = topic_ranking[0] if topic_ranking else None

    title = metadata.get("title") or "Laporan Monitoring Pemberitaan"
    topic_name = metadata.get("topic_name")

    key_findings = []
    strategic_attention = []

    # Temuan volume pemberitaan
    if change_percentage is None:
        volume_description = (
            f"Terdapat {_format_count(total_articles)} artikel pada periode "
            "laporan. Perubahan belum dapat dibandingkan karena data "
            "pembanding tidak tersedia."
        )
    else:
        direction = volume_status_label.lower()
        volume_description = (
            f"Terdapat {_format_count(total_articles)} artikel pada periode "
            f"laporan. Volume pemberitaan {direction} "
            f"{_format_percentage(abs(change_percentage))} dibandingkan "
            f"periode sebelumnya yang mencatat "
            f"{_format_count(previous_articles)} artikel."
        )

    key_findings.append({
        "category": "volume",
        "title": "Dinamika Volume Pemberitaan",
        "description": volume_description,
    })

    # Temuan media
    if top_media:
        media_name = top_media.get("source_name") or "Media tidak diketahui"
        media_count = _count(top_media.get("article_count"))
        media_share = _percentage(top_media.get("percentage"))

        media_description = (
            f"{media_name} menjadi media dengan jumlah pemberitaan tertinggi, "
            f"dengan {_format_count(media_count)} artikel"
        )
        if media_share is not None:
            media_description += (
                f" atau {_format_percentage(media_share)} dari distribusi "
                "media yang tercatat"
            )
        media_description += "."

        key_findings.append({
            "category": "media",
            "title": "Media dengan Kontribusi Terbesar",
            "description": media_description,
        })

        if media_share is not None and media_share >= 60:
            strategic_attention.append(
                f"Kontribusi pemberitaan terkonsentrasi pada {media_name}. "
                "Pantau perkembangan dari media lain agar gambaran "
                "pemberitaan tidak hanya bertumpu pada satu sumber."
            )

    # Temuan topik
    if top_topic:
        topic_label = top_topic.get("topic_name") or "Topik tidak diketahui"
        topic_count = _count(top_topic.get("article_count"))
        topic_share = _percentage(top_topic.get("percentage"))

        topic_description = (
            f"{topic_label} mencatat kecocokan terbanyak, yaitu "
            f"{_format_count(topic_count)}"
        )
        if topic_share is not None:
            topic_description += (
                f" atau {_format_percentage(topic_share)} dari seluruh "
                "kecocokan topik"
            )
        topic_description += "."

        key_findings.append({
            "category": "topic",
            "title": "Topik dengan Kecocokan Terbesar",
            "description": topic_description,
        })

        if topic_share is not None and topic_share >= 60:
            strategic_attention.append(
                f"Kecocokan monitoring terkonsentrasi pada topik "
                f"{topic_label}. Periksa apakah distribusi tersebut "
                "mencerminkan fokus pemberitaan pada periode laporan."
            )

    # Temuan prioritas
    if total_priority_articles > 0:
        priority_description = (
            f"Dari {_format_count(total_priority_articles)} artikel unik "
            f"hasil monitoring, terdapat {_format_count(high_priority)} "
            f"artikel prioritas tinggi, {_format_count(medium_priority)} "
            f"prioritas sedang, dan {_format_count(review_priority)} "
            "artikel yang perlu ditinjau."
        )

        key_findings.append({
            "category": "priority",
            "title": "Komposisi Prioritas Monitoring",
            "description": priority_description,
        })

    # Perhatian strategis berdasarkan indikator
    if high_percentage >= 50 and total_priority_articles > 0:
        strategic_attention.append(
            f"{_format_percentage(high_percentage)} artikel hasil monitoring "
            "berada pada prioritas tinggi. Pastikan artikel tersebut "
            "ditelaah dan ditindaklanjuti sesuai konteks pemberitaannya."
        )

    if review_percentage > 20:
        strategic_attention.append(
            f"{_format_percentage(review_percentage)} artikel berada pada "
            "kategori perlu ditinjau. Lakukan pemeriksaan lebih lanjut "
            "sebelum menetapkan tindak lanjut."
        )

    if change_percentage is not None and change_percentage > 25:
        strategic_attention.append(
            "Volume pemberitaan meningkat lebih dari 25%. Periksa artikel "
            "yang mendorong kenaikan tersebut untuk memahami isu dan "
            "peristiwa yang sedang berkembang."
        )

    if undated_articles > 0:
        strategic_attention.append(
            f"Terdapat {_format_count(undated_articles)} artikel tanpa "
            "tanggal publikasi. Perhatikan keterbatasan ini saat membaca "
            "tren berdasarkan tanggal."
        )

    # Penjelasan ruang lingkup
    if is_topic_report:
        scope_note = (
            "Catatan ruang lingkup: indikator volume dan distribusi media "
            "mengacu pada seluruh artikel sesuai filter periode dan media. "
            "Analisis topik dan prioritas mengacu pada topik monitoring "
            f"yang dipilih{f' ({topic_name})' if topic_name else ''}."
        )
        headline = (
            f"Ringkasan monitoring topik: {topic_name}"
            if topic_name
            else "Ringkasan laporan berbasis topik"
        )
    else:
        scope_note = (
            "Analisis mencakup artikel sesuai periode dan filter media "
            "yang dipilih."
        )
        headline = (
            f"Volume pemberitaan {volume_status_label.lower()} "
            f"({_format_percentage(abs(change_percentage))})"
            if change_percentage is not None
            else "Gambaran pemberitaan periode laporan"
        )

    overview = (
        f"{title}. Periode laporan mencatat "
        f"{_format_count(total_articles)} artikel dan "
        f"{_format_count(media_summary.get('total_media'))} media terpantau. "
        f"Analisis prioritas mencakup "
        f"{_format_count(total_priority_articles)} artikel unik. "
        f"{scope_note}"
    )

    if total_articles == 0 and total_priority_articles == 0:
        overall_assessment = (
            "Belum terdapat artikel yang dapat dianalisis pada periode "
            "dan filter laporan ini. Kesimpulan substantif belum dapat "
            "ditarik."
        )
    elif volume_status == "increasing":
        overall_assessment = (
            "Volume pemberitaan menunjukkan peningkatan dibandingkan "
            "periode sebelumnya. Perubahan ini perlu dibaca bersama "
            "distribusi media, topik, dan tingkat prioritas; peningkatan "
            "volume tidak dengan sendirinya menunjukkan sentimen positif "
            "atau negatif."
        )
    elif volume_status == "decreasing":
        overall_assessment = (
            "Volume pemberitaan menunjukkan penurunan dibandingkan "
            "periode sebelumnya. Penurunan volume tidak dengan sendirinya "
            "menunjukkan membaik atau memburuknya sentimen pemberitaan."
        )
    elif volume_status == "stable":
        overall_assessment = (
            "Volume pemberitaan relatif stabil dibandingkan periode "
            "sebelumnya. Perhatian dapat diarahkan pada komposisi topik, "
            "media, dan artikel prioritas."
        )
    else:
        overall_assessment = (
            "Data pembanding belum tersedia sehingga arah perubahan volume "
            "belum dapat dinilai. Temuan periode ini dapat digunakan sebagai "
            "baseline pemantauan berikutnya."
        )

    if is_topic_report:
        overall_assessment += (
            " Penilaian volume dan media tetap mengikuti ruang lingkup "
            "filter periode dan media, sedangkan temuan topik dan prioritas "
            "mengikuti topik yang dipilih."
        )

    return {
        "headline": headline,
        "overview": overview,
        "volume_trend": volume_status,
        "volume_trend_label": volume_status_label,
        "volume_assessment": volume_description,
        "key_findings": key_findings,
        "strategic_attention": strategic_attention,
        "overall_assessment": overall_assessment,
        "scope_note": scope_note,
    }
