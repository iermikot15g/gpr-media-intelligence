def _format_percentage(value):
    if value is None:
        return None
    return f"{value:+.2f}%"


def _format_count(value):
    return f"{value:,}".replace(",", ".")


def generate_insights(report):
    """
    Menghasilkan narasi insight deterministik berdasarkan
    struktur data build_report().

    Tidak melakukan query database dan tidak mengubah
    hasil analisis maupun scoring.
    """

    insights = []

    volume = report.get("volume", {})
    volume_summary = volume.get("summary", {})
    daily_trend = volume.get("daily_trend", [])

    media = report.get("media", {})
    media_summary = media.get("summary", {})
    media_ranking = media.get("ranking", [])

    topics = report.get("topics", {})
    topic_summary = topics.get("summary", {})
    topic_ranking = topics.get("ranking", [])

    priority = report.get("priority", {})
    priority_summary = priority.get("summary", {})
    priority_distribution = priority.get(
        "priority_distribution", []
    )

    total_volume = volume_summary.get("total_articles", 0)
    previous_volume = volume_summary.get(
        "previous_period_articles", 0
    )
    volume_change = volume_summary.get("change_percentage")

    # 1. Volume pemberitaan
    if total_volume:
        description = (
            f"Terdapat {_format_count(total_volume)} artikel "
            "dalam periode laporan."
        )

        if volume_change is not None:
            description += (
                f" Dibandingkan periode sebelumnya, volume "
                f"{'meningkat' if volume_change > 0 else 'menurun' if volume_change < 0 else 'tetap'} "
                f"{abs(volume_change):.2f}%."
            )
        elif previous_volume == 0:
            description += (
                " Tidak tersedia basis volume periode sebelumnya "
                "yang dapat digunakan untuk menghitung persentase "
                "perubahan."
            )

        insights.append({
            "category": "volume",
            "title": "Volume Pemberitaan",
            "description": description,
            "recommendation": None,
        })
    else:
        insights.append({
            "category": "volume",
            "title": "Volume Pemberitaan",
            "description": (
                "Tidak ditemukan artikel bertanggal publikasi "
                "dalam periode laporan."
            ),
            "recommendation": (
                "Periksa cakupan periode, sumber media, dan "
                "ketersediaan tanggal publikasi pada arsip."
            ),
        })

    # 2. Tren harian
    valid_days = [
        item for item in daily_trend
        if item.get("count", 0) > 0
    ]

    if valid_days:
        peak_day = max(
            valid_days,
            key=lambda item: item.get("count", 0),
        )

        peak_count = peak_day["count"]

        insights.append({
            "category": "trend",
            "title": "Tren Harian",
            "description": (
                f"Volume tertinggi tercatat pada "
                f"{peak_day['date']} dengan "
                f"{_format_count(peak_count)} artikel."
            ),
            "recommendation": (
                "Periksa artikel pada hari dengan volume tertinggi "
                "untuk mengidentifikasi isu yang perlu dipantau."
            ),
        })
    else:
        insights.append({
            "category": "trend",
            "title": "Tren Harian",
            "description": (
                "Tidak terdapat aktivitas pemberitaan bertanggal "
                "yang dapat dianalisis pada periode ini."
            ),
            "recommendation": None,
        })

    # 3. Produktivitas media
    if media_ranking:
        top_media = media_ranking[0]

        insights.append({
            "category": "media",
            "title": "Media Terproduktif",
            "description": (
                f"{top_media['source_name']} merupakan media "
                f"dengan jumlah pemberitaan tertinggi, yaitu "
                f"{_format_count(top_media['article_count'])} "
                f"artikel ({top_media.get('percentage', 0):.2f}% "
                "dari distribusi artikel media pada hasil analisis)."
            ),
            "recommendation": (
                "Gunakan kontribusi media sebagai indikator "
                "cakupan pemantauan, bukan ukuran kualitas atau "
                "pengaruh pemberitaan."
            ),
        })
    else:
        insights.append({
            "category": "media",
            "title": "Produktivitas Media",
            "description": (
                "Tidak tersedia data produktivitas media "
                "pada periode laporan."
            ),
            "recommendation": None,
        })

    # 4. Topik dominan
    if topic_ranking:
        top_topic = topic_ranking[0]

        insights.append({
            "category": "topic",
            "title": "Topik Dominan",
            "description": (
                f"Topik {top_topic['topic_name']} memiliki "
                f"{_format_count(top_topic['article_count'])} "
                f"kecocokan artikel dan menempati peringkat "
                "teratas dalam hasil analisis topik."
            ),
            "recommendation": (
                "Tinjau artikel pada topik dominan untuk "
                "memahami isu dan konteks pemberitaan."
            ),
        })
    else:
        insights.append({
            "category": "topic",
            "title": "Topik Pemberitaan",
            "description": (
                "Tidak tersedia hasil pencocokan topik "
                "pada periode laporan."
            ),
            "recommendation": None,
        })

    # 5. Distribusi prioritas
    total_priority = priority_summary.get("total_articles", 0)

    priority_lookup = {
        item.get("level"): item
        for item in priority_distribution
    }

    high_count = priority_summary.get("high", 0)
    medium_count = priority_summary.get("medium", 0)
    review_count = priority_summary.get("review", 0)

    if total_priority:
        high_percentage = round(
            high_count / total_priority * 100, 2
        )
        review_percentage = round(
            review_count / total_priority * 100, 2
        )

        insights.append({
            "category": "priority",
            "title": "Distribusi Prioritas",
            "description": (
                f"Dari {_format_count(total_priority)} artikel "
                f"unik yang dianalisis, {high_count} artikel "
                f"({high_percentage:.2f}%) berprioritas tinggi, "
                f"{medium_count} artikel berprioritas sedang, "
                f"dan {review_count} artikel memerlukan tinjauan."
            ),
            "recommendation": (
                "Dahulukan peninjauan artikel berprioritas tinggi "
                "sesuai kebutuhan komunikasi, kemudian validasi "
                "artikel yang memerlukan tinjauan."
            ),
        })

        # 6. Rekomendasi berbasis indikator
        if high_percentage >= 50:
            insights.append({
                "category": "recommendation",
                "title": "Konsentrasi Prioritas Tinggi",
                "description": (
                    f"{high_percentage:.2f}% artikel hasil "
                    "analisis berada pada kategori prioritas tinggi."
                ),
                "recommendation": (
                    "Pertimbangkan pemantauan lebih intensif dan "
                    "validasi konteks artikel prioritas tinggi "
                    "sebelum menentukan respons komunikasi."
                ),
            })

        if review_percentage > 20:
            insights.append({
                "category": "recommendation",
                "title": "Artikel Memerlukan Validasi",
                "description": (
                    f"{review_percentage:.2f}% artikel berada "
                    "pada kategori perlu ditinjau."
                ),
                "recommendation": (
                    "Lakukan pemeriksaan manual terhadap artikel "
                    "yang memerlukan tinjauan sebelum menetapkan "
                    "tindak lanjut."
                ),
            })

    else:
        insights.append({
            "category": "priority",
            "title": "Distribusi Prioritas",
            "description": (
                "Tidak tersedia artikel unik yang dapat "
                "diklasifikasikan dalam periode laporan."
            ),
            "recommendation": None,
        })

    # 7. Lonjakan volume
    if volume_change is not None and volume_change >= 25:
        insights.append({
            "category": "recommendation",
            "title": "Peningkatan Volume Pemberitaan",
            "description": (
                f"Volume pemberitaan meningkat "
                f"{volume_change:.2f}% dibandingkan periode "
                "sebelumnya."
            ),
            "recommendation": (
                "Tinjau distribusi topik, media, dan artikel "
                "pada periode ini untuk mengetahui konteks "
                "peningkatan volume."
            ),
        })

    return insights
