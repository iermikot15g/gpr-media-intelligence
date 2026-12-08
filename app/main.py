from urllib.parse import urlparse
import json
import re

from datetime import date, datetime, time, timedelta
from app.collector import collect_articles

from fastapi import FastAPI, Form, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles

from sqlalchemy import or_, func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.database import Base, engine, get_db
from app.models import MediaSource, NewsArticle, SourceValidationRun, MonitoringTopic
from app.analysis.volume import analyze_volume
from app.analysis.media import analyze_media
from app.analysis.topics import analyze_topics
from app.analysis.quality import analyze_quality
from app.source_validation import normalize_base_url, validate_source
from app.analysis.priority import analyze_priority
from app.reports.builder import build_report

from fastapi.responses import Response
from app.reports.export_pdf import generate_pdf
from app.reports.export_excel import generate_excel

from zoneinfo import ZoneInfo
from app.analysis.data_access import published_at_wib_date

from sqlalchemy import inspect, text
from app.models import (
    MediaSource,
    NewsArticle,
    CollectionRun,
    SourceValidationRun,
    MonitoringTopic,
)

app = FastAPI(
    title="GPR Media Intelligence",
    description="Local Media Monitoring and News Archive",
    version="0.2.0"
)

app.mount(
    "/static",
    StaticFiles(directory="app/static"),
    name="static"
)

templates = Jinja2Templates(directory="app/templates")

WIB = ZoneInfo("Asia/Jakarta")


def today_wib() -> date:
    """Menghasilkan tanggal kalender saat ini berdasarkan WIB."""
    return datetime.now(WIB).date()


# Membuat tabel database jika belum tersedia
Base.metadata.create_all(bind=engine)

def migrate_collection_run_observability():
    """Menambahkan kolom observabilitas tanpa mengubah data lama."""
    inspector = inspect(engine)

    if "collection_runs" not in inspector.get_table_names():
        return

    columns = {
        column["name"]
        for column in inspector.get_columns("collection_runs")
    }

    if "observability_data" not in columns:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE collection_runs "
                    "ADD COLUMN observability_data TEXT"
                )
            )


migrate_collection_run_observability()

def normalize_url(url: str) -> str:
    return normalize_base_url(url)


def seed_default_sources():
    """Memasukkan sumber awal dan konfigurasi operasional tanpa menimpa konfigurasi pengguna."""
    db = next(get_db())

    default_sources = [
        {
            "name": "Bongkar86",
            "base_url": "https://bongkar86.com",
            "description": "Custom Media Source"
        },
        {
            "name": "Ketikan",
            "base_url": "https://ketikan.com",
            "description": "Custom Media Source"
        },
        {
            "name": "Klik Madura",
            "base_url": "https://klikmadura.com",
            "description": "Custom Media Source"
        },
        {
            "name": "MEMO Online",
            "base_url": "https://www.memoonline.co.id",
            "description": "Media Online - Uji Coba Integrasi",
            "is_active": False,
            "operational_config": (
                '{"article_path_prefixes":["/berita/"],'
                '"rss_enabled":false,'
                '"sitemap_candidate_limit":50,'
                '"max_candidates_per_source":50,'
                '"max_articles_per_source":5}'
            ),
        },
    ]

    try:
        for source in default_sources:
            existing = (
                db.query(MediaSource)
                .filter_by(base_url=source["base_url"])
                .first()
            )

            if not existing:
                db.add(MediaSource(**source))
                continue

            # Isi konfigurasi hanya jika konfigurasi lama masih kosong.
            operational_config = source.get("operational_config")

            if (
                operational_config
                and not (existing.operational_config or "").strip()
            ):
                existing.operational_config = operational_config

        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

@app.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    period: int = 30,
    db: Session = Depends(get_db),
):
    """Dashboard ringkasan arsip dan pemantauan; hanya membaca database."""
    if period not in {7, 30, 90}:
        period = 30

    now = datetime.utcnow()
    period_start = now - timedelta(days=period)

    total_articles = db.query(func.count(NewsArticle.id)).scalar() or 0
    total_sources = db.query(func.count(MediaSource.id)).scalar() or 0
    active_sources = (
        db.query(func.count(MediaSource.id))
        .filter(MediaSource.is_active.is_(True)).scalar() or 0
    )
    active_topics = (
        db.query(MonitoringTopic)
        .filter(MonitoringTopic.is_active.is_(True))
        .order_by(MonitoringTopic.name.asc()).all()
    )

    # Tren memakai tanggal publikasi, bukan tanggal koleksi.
    trend_rows = (
        db.query(func.date(NewsArticle.published_at), func.count(NewsArticle.id))
        .filter(NewsArticle.published_at >= period_start)
        .group_by(func.date(NewsArticle.published_at))
        .order_by(func.date(NewsArticle.published_at).asc())
        .all()
    )
    trend = [{"date": str(day), "count": count} for day, count in trend_rows if day]
    trend_max = max((item["count"] for item in trend), default=1)
    for item in trend:
        item["bar_width"] = round(item["count"] / trend_max * 100)

    source_rows = (
        db.query(MediaSource.name, func.count(NewsArticle.id).label("article_count"))
        .outerjoin(NewsArticle, NewsArticle.source_id == MediaSource.id)
        .group_by(MediaSource.id, MediaSource.name)
        .order_by(func.count(NewsArticle.id).desc(), MediaSource.name.asc())
        .limit(8).all()
    )
    source_distribution = [
        {"name": name, "count": count}
        for name, count in source_rows
    ]
    source_max = max((item["count"] for item in source_distribution), default=1)
    for item in source_distribution:
        item["bar_width"] = round(item["count"] / source_max * 100) if source_max else 0

    priority_counts = {"high": 0, "medium": 0, "review": 0}
    topic_summaries = []
    total_topic_matches = 0
    for topic in active_topics:
        topic_matches = match_articles_for_topic(db, topic)
        topic_count = len(topic_matches)
        total_topic_matches += topic_count
        for match in topic_matches:
            level = match.get("relevance_level")
            if level in priority_counts:
                priority_counts[level] += 1
        topic_summaries.append({
            "topic": topic,
            "match_count": topic_count,
        })

    recent_articles = (
        db.query(NewsArticle)
        .order_by(NewsArticle.collected_at.desc())
        .limit(5).all()
    )

    return templates.TemplateResponse(
        request=request,
        name="dashboard.html",
        context={
            "period": period,
            "total_articles": total_articles,
            "total_sources": total_sources,
            "active_sources": active_sources,
            "active_topics_count": len(active_topics),
            "total_topic_matches": total_topic_matches,
            "trend": trend,
            "source_distribution": source_distribution,
            "priority_counts": priority_counts,
            "topic_summaries": topic_summaries,
            "recent_articles": recent_articles,
        },
    )


@app.get("/analysis", response_class=HTMLResponse)
def analysis_page(
    request: Request,
    date_from: date | None = None,
    date_to: date | None = None,
    source_id: str | None = None,
    db: Session = Depends(get_db),
):
    """Halaman analisis volume dan tren artikel; hanya membaca arsip."""

    today = today_wib()

    selected_from = date_from or (today - timedelta(days=29))
    selected_to = date_to or today

    # Pesan kesalahan harus selalu diinisialisasi.
    error_message = None

    # Validasi rentang tanggal.
    if selected_from > selected_to:
        error_message = (
            "Tanggal awal tidak boleh melebihi tanggal akhir. "
            "Analisis sementara menggunakan 30 hari terakhir."
        )
        selected_from = today - timedelta(days=29)
        selected_to = today

    # Baca ID media.
    # String kosong berarti semua media.
    raw_source_id = (source_id or "").strip()
    selected_source_id = None

    if raw_source_id:
        try:
            selected_source_id = int(raw_source_id)
        except ValueError:
            error_message = "ID media tidak valid."
            selected_source_id = None

        if selected_source_id is not None and selected_source_id <= 0:
            error_message = "ID media tidak valid."
            selected_source_id = None

    sources = (
        db.query(MediaSource)
        .order_by(MediaSource.name.asc())
        .all()
    )

    result = analyze_volume(
        db=db,
        date_from=selected_from,
        date_to=selected_to,
        source_id=selected_source_id,
    )

    media_result = analyze_media(
        db=db,
        date_from=selected_from,
        date_to=selected_to,
        source_id=selected_source_id,
    )

    # Analisis topik menggunakan mekanisme pencocokan Monitoring
    # yang sudah ada. Tidak mengubah arsip atau aturan pencocokan.
    active_topics = (
        db.query(MonitoringTopic)
        .filter(MonitoringTopic.is_active.is_(True))
        .order_by(MonitoringTopic.name.asc())
        .all()
    )

    topic_result = analyze_topics(
        topics=active_topics,
        match_function=lambda topic: match_articles_for_topic(db, topic),
        date_from=selected_from,
        date_to=selected_to,
        source_id=selected_source_id,
    )

    # Analisis prioritas artikel dari hasil Monitoring.
    # Artikel dihitung unik lintas topik.
    priority_result = analyze_priority(
        topics=active_topics,
        match_function=lambda topic: match_articles_for_topic(db, topic),
        date_from=selected_from,
        date_to=selected_to,
        source_id=selected_source_id,
    )

    max_priority_daily_count = max(
        (item["total"] for item in priority_result["daily_trend"]),
        default=0,
    )

    max_topic_daily_count = max(
        (
            topic_item["count"]
            for day_item in topic_result["daily_trend"]
            for topic_item in day_item["topics"]
        ),
        default=0,
    )

    max_daily_count = max(
        (item["count"] for item in result["daily_trend"]),
        default=0,
    )

    max_media_daily_count = max(
        (
            source_item["count"]
            for day_item in media_result["daily_trend"]
            for source_item in day_item["sources"]
        ),
        default=0,
    )

    return templates.TemplateResponse(
        request=request,
        name="analysis.html",
        context={
            "request": request,
            "result": result,
            "media_result": media_result,
            "topic_result": topic_result,
            "priority_result": priority_result,
            "priority_previous_period": priority_result["previous_period"],
            "max_priority_daily_count": max_priority_daily_count,
            "topic_previous_period": topic_result["previous_period"],
            "max_topic_daily_count": max_topic_daily_count,
            "max_media_daily_count": max_media_daily_count,
            "media_previous_period": media_result["previous_period"],
            "sources": sources,
            "selected_from": selected_from.isoformat(),
            "selected_to": selected_to.isoformat(),
            "selected_source_id": selected_source_id,
            "max_daily_count": max_daily_count,
            "error_message": error_message,
        },
    )


@app.get("/reports", response_class=HTMLResponse)
def reports_page(
    request: Request,
    report_type: str = "periodic",
    date_from: date | None = None,
    date_to: date | None = None,
    source_id: str | None = None,
    topic_id: str | None = None,
    generate: int = 0,
    db: Session = Depends(get_db),
):
    """Report builder dan preview laporan, hanya membaca arsip."""

    today = today_wib()
    selected_from = date_from or (today - timedelta(days=29))
    selected_to = date_to or today

    error_message = None
    report_result = None
    selected_source_id = None
    selected_topic_id = None

    sources = (
        db.query(MediaSource)
        .order_by(MediaSource.name.asc())
        .all()
    )

    topics = (
        db.query(MonitoringTopic)
        .filter(MonitoringTopic.is_active.is_(True))
        .order_by(MonitoringTopic.name.asc())
        .all()
    )

    if generate:
        try:
            if selected_from > selected_to:
                raise ValueError(
                    "Tanggal awal tidak boleh melebihi tanggal akhir."
                )

            raw_source_id = (source_id or "").strip()
            if raw_source_id:
                selected_source_id = int(raw_source_id)
                if selected_source_id <= 0:
                    raise ValueError("ID media tidak valid.")

            raw_topic_id = (topic_id or "").strip()
            if raw_topic_id:
                selected_topic_id = int(raw_topic_id)
                if selected_topic_id <= 0:
                    raise ValueError("ID topik tidak valid.")

            if report_type not in {"periodic", "topic"}:
                raise ValueError("Jenis laporan tidak valid.")

            report_result = build_report(
                db=db,
                topics=topics,
                match_function=lambda topic: match_articles_for_topic(
                    db, topic
                ),
                report_type=report_type,
                date_from=selected_from,
                date_to=selected_to,
                source_id=selected_source_id,
                topic_id=selected_topic_id,
            )

        except (ValueError, TypeError):
            error_message = (
                "Filter laporan tidak valid. "
                "Periksa tanggal, media, topik, dan jenis laporan."
            )
            report_result = None

    return templates.TemplateResponse(
        request=request,
        name="reports.html",
        context={
            "request": request,
            "sources": sources,
            "topics": topics,
            "report_result": report_result,
            "error_message": error_message,
            "selected_from": selected_from.isoformat(),
            "selected_to": selected_to.isoformat(),
            "selected_source_id": selected_source_id,
            "selected_topic_id": selected_topic_id,
            "selected_report_type": report_type,
            "generate": generate,
        },
    )

@app.get("/reports/export/pdf")
def export_report_pdf(
    report_type: str = "periodic",
    date_from: date | None = None,
    date_to: date | None = None,
    source_id: str | None = None,
    topic_id: str | None = None,
    db: Session = Depends(get_db),
):
    today = today_wib()
    selected_from = date_from or (today - timedelta(days=29))
    selected_to = date_to or today

    if selected_from > selected_to:
        raise HTTPException(
            status_code=400,
            detail="Tanggal awal tidak boleh melebihi tanggal akhir.",
        )

    try:
        selected_source_id = (
            int(source_id) if source_id and source_id.strip() else None
        )
        selected_topic_id = (
            int(topic_id) if topic_id and topic_id.strip() else None
        )

        if selected_source_id is not None and selected_source_id <= 0:
            raise ValueError("ID media tidak valid.")

        if selected_topic_id is not None and selected_topic_id <= 0:
            raise ValueError("ID topik tidak valid.")

        topics = (
            db.query(MonitoringTopic)
            .filter(MonitoringTopic.is_active.is_(True))
            .order_by(MonitoringTopic.name.asc())
            .all()
        )

        report = build_report(
            db=db,
            topics=topics,
            match_function=lambda topic: match_articles_for_topic(
                db, topic
            ),
            report_type=report_type,
            date_from=selected_from,
            date_to=selected_to,
            source_id=selected_source_id,
            topic_id=selected_topic_id,
        )

        content = generate_pdf(report)

    except (ValueError, TypeError):
        raise HTTPException(
            status_code=400,
            detail="Filter laporan tidak valid.",
        )

    filename = "laporan_gpr_%s_%s.pdf" % (
        selected_from.isoformat(),
        selected_to.isoformat(),
    )

    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="%s"' % filename
        },
    )


@app.get("/reports/export/excel")
def export_report_excel(
    report_type: str = "periodic",
    date_from: date | None = None,
    date_to: date | None = None,
    source_id: str | None = None,
    topic_id: str | None = None,
    db: Session = Depends(get_db),
):
    today = today_wib()
    selected_from = date_from or (today - timedelta(days=29))
    selected_to = date_to or today

    if selected_from > selected_to:
        raise HTTPException(
            status_code=400,
            detail="Tanggal awal tidak boleh melebihi tanggal akhir.",
        )

    try:
        selected_source_id = (
            int(source_id) if source_id and source_id.strip() else None
        )
        selected_topic_id = (
            int(topic_id) if topic_id and topic_id.strip() else None
        )

        if selected_source_id is not None and selected_source_id <= 0:
            raise ValueError("ID media tidak valid.")

        if selected_topic_id is not None and selected_topic_id <= 0:
            raise ValueError("ID topik tidak valid.")

        topics = (
            db.query(MonitoringTopic)
            .filter(MonitoringTopic.is_active.is_(True))
            .order_by(MonitoringTopic.name.asc())
            .all()
        )

        report = build_report(
            db=db,
            topics=topics,
            match_function=lambda topic: match_articles_for_topic(
                db, topic
            ),
            report_type=report_type,
            date_from=selected_from,
            date_to=selected_to,
            source_id=selected_source_id,
            topic_id=selected_topic_id,
        )

        content = generate_excel(report)

    except (ValueError, TypeError):
        raise HTTPException(
            status_code=400,
            detail="Filter laporan tidak valid.",
        )

    filename = "laporan_gpr_%s_%s.xlsx" % (
        selected_from.isoformat(),
        selected_to.isoformat(),
    )

    return Response(
        content=content,
        media_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": 'attachment; filename="%s"' % filename
        },
    )

@app.get("/sources", response_class=HTMLResponse)
async def source_list(
    request: Request,
    db: Session = Depends(get_db)
):
    sources = (
        db.query(MediaSource)
        .order_by(MediaSource.name.asc())
        .all()
    )

    total_sources = len(sources)
    active_sources = sum(1 for s in sources if s.is_active)
    inactive_sources = total_sources - active_sources
    validation_summaries = {}
    for item in sources:
        try:
            saved_report = json.loads(item.validation_report or "{}")
            validation_summaries[item.id] = saved_report.get("summary")
        except (TypeError, ValueError):
            validation_summaries[item.id] = None

    return templates.TemplateResponse(
        request=request,
        name="sources.html",
        context={
            "sources": sources,
            "total_sources": total_sources,
            "active_sources": active_sources,
            "inactive_sources": inactive_sources,
            "validation_summaries": validation_summaries,
            "message": request.query_params.get("message"),
            "error": request.query_params.get("error"),
            "edit_source": None
        }
    )


@app.post("/sources/add")
async def add_source(
    name: str = Form(...),
    base_url: str = Form(...),
    description: str = Form(""),
    db: Session = Depends(get_db)
):
    try:
        clean_url = normalize_url(base_url)

        source = MediaSource(
            name=name.strip(),
            base_url=clean_url,
            description=description.strip(),
            is_active=False
        )

        db.add(source)
        db.commit()

        return RedirectResponse(
            url="/sources?message=Sumber berhasil ditambahkan",
            status_code=303
        )

    except ValueError as error:
        db.rollback()
        return RedirectResponse(
            url=f"/sources?error={str(error)}",
            status_code=303
        )

    except IntegrityError:
        db.rollback()
        return RedirectResponse(
            url="/sources?error=Alamat website sudah terdaftar",
            status_code=303
        )


@app.get("/sources/{source_id}/edit", response_class=HTMLResponse)
async def edit_source_page(
    source_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    source = db.query(MediaSource).filter_by(id=source_id).first()

    if not source:
        return RedirectResponse(
            url="/sources?error=Sumber tidak ditemukan",
            status_code=303
        )

    sources = db.query(MediaSource).order_by(MediaSource.name.asc()).all()

    return templates.TemplateResponse(
        request=request,
        name="sources.html",
        context={
            "sources": sources,
            "total_sources": len(sources),
            "active_sources": sum(1 for s in sources if s.is_active),
            "inactive_sources": sum(1 for s in sources if not s.is_active),
            "validation_summaries": {
                item.id: (
                    json.loads(item.validation_report or "{}").get("summary")
                    if item.validation_report else None
                )
                for item in sources
            },
            "message": None,
            "error": None,
            "edit_source": source
        }
    )


@app.post("/sources/{source_id}/edit")
async def update_source(
    source_id: int,
    name: str = Form(...),
    base_url: str = Form(...),
    description: str = Form(""),
    db: Session = Depends(get_db)
):
    source = db.query(MediaSource).filter_by(id=source_id).first()

    if not source:
        return RedirectResponse(
            url="/sources?error=Sumber tidak ditemukan",
            status_code=303
        )

    try:
        new_base_url = normalize_url(base_url)
        changed_url = new_base_url.rstrip("/") != source.base_url.rstrip("/")

        source.name = name.strip()
        source.base_url = new_base_url
        source.description = description.strip()

        if changed_url:
            source.is_active = False
            source.validation_status = "not_tested"
            source.validated_at = None
            source.validation_config = None
            source.validation_report = None
            source.operational_config = None

        db.commit()

        return RedirectResponse(
            url="/sources?message=Sumber berhasil diperbarui",
            status_code=303
        )

    except ValueError as error:
        db.rollback()
        return RedirectResponse(
            url=f"/sources?error={str(error)}",
            status_code=303
        )

    except IntegrityError:
        db.rollback()
        return RedirectResponse(
            url="/sources?error=Alamat website sudah digunakan sumber lain",
            status_code=303
        )


@app.post("/sources/{source_id}/toggle")
async def toggle_source(
    source_id: int,
    db: Session = Depends(get_db)
):
    source = db.query(MediaSource).filter_by(id=source_id).first()

    if not source:
        return RedirectResponse(
            url="/sources?error=Sumber tidak ditemukan",
            status_code=303
        )

    if source.is_active:
        source.is_active = False
        message = "Sumber berhasil dinonaktifkan"
    else:
        if source.validation_status != "passed" or not source.validation_config:
            return RedirectResponse(
                url="/sources?error=Sumber harus lolos validasi teknis sebelum diaktifkan",
                status_code=303
            )
        source.is_active = True
        message = "Sumber berhasil diaktifkan"

    db.commit()

    return RedirectResponse(
        url=f"/sources?message={message}",
        status_code=303
    )


@app.post("/sources/{source_id}/validate")
def validate_source_route(
    source_id: int,
    db: Session = Depends(get_db)
):
    source = db.query(MediaSource).filter_by(id=source_id).first()
    if not source:
        return RedirectResponse(
            url="/sources?error=Sumber tidak ditemukan",
            status_code=303
        )

    # Revalidasi selalu menonaktifkan sumber selama pemeriksaan.
    source.is_active = False
    db.commit()

    report = validate_source(db, source)
    if report.get("overall_status") == "passed":
        return RedirectResponse(
            url="/sources?message=Validasi berhasil. Sumber menunggu persetujuan aktivasi",
            status_code=303
        )
    return RedirectResponse(
        url="/sources?error=Validasi belum berhasil. Periksa hasil pemeriksaan sumber",
        status_code=303
    )


@app.get("/sources/{source_id}/validation-history")
def source_validation_history(
    source_id: int,
    db: Session = Depends(get_db)
):
    source = db.query(MediaSource).filter_by(id=source_id).first()
    if not source:
        raise HTTPException(status_code=404, detail="Sumber tidak ditemukan")
    runs = (
        db.query(SourceValidationRun)
        .filter(SourceValidationRun.source_id == source_id)
        .order_by(SourceValidationRun.started_at.desc())
        .limit(20)
        .all()
    )
    return {
        "source_id": source.id,
        "source_name": source.name,
        "validation_runs": [
            {
                "id": item.id,
                "started_at": item.started_at.isoformat() if item.started_at else None,
                "finished_at": item.finished_at.isoformat() if item.finished_at else None,
                "status": item.status,
                "report": json.loads(item.report) if item.report else None,
                "error_message": item.error_message,
            }
            for item in runs
        ],
    }


def _collection_page_context(db: Session, result=None, error=None,
                              date_from_value="", date_to_value="",
                              selected_source_ids=None):
    active_sources = (
        db.query(MediaSource)
        .filter(MediaSource.is_active.is_(True))
        .order_by(MediaSource.name.asc())
        .all()
    )
    # Default hanya memilih sumber aktif yang telah lolos validasi.
    # Sumber aktif lama tetap dapat dipilih manual tanpa mengubah statusnya.
    if selected_source_ids is None:
        selected_source_ids = [
            source.id for source in active_sources
            if source.validation_status == "passed" and source.validation_config
        ]
    observability = None
    if result and result.get("observability_data"):
        try:
            parsed = json.loads(result["observability_data"])
            if isinstance(parsed, dict):
                observability = parsed
        except (TypeError, ValueError):
            observability = None
    run_history = (
        db.query(CollectionRun)
        .order_by(
            CollectionRun.started_at.desc(),
            CollectionRun.id.desc(),
        )
        .limit(20)
        .all()
    )
    for run in run_history:
        if run.date_from and run.date_to:
            run.display_date_from = (
                run.date_from + timedelta(hours=7)
            ).date()

            run.display_date_to = (
                run.date_to + timedelta(hours=7)
            ).date() - timedelta(days=1)
    quality_date_to = today_wib()
    quality_date_from = quality_date_to - timedelta(days=29)

    quality_result = analyze_quality(
        db=db,
        date_from=quality_date_from,
        date_to=quality_date_to,
    )
    return {
        "active_sources": active_sources,
        "selected_source_ids": selected_source_ids,
        "result": result,
        "error": error,
        "date_from_value": date_from_value,
        "date_to_value": date_to_value,
        "observability": observability,
        "run_history": run_history,
        "quality_result": quality_result,
        "quality_date_from": quality_date_from,
        "quality_date_to": quality_date_to,
    }


@app.get("/collection")
def collection_page(
    request: Request,
    db: Session = Depends(get_db),
):
    context = _collection_page_context(db)
    context["request"] = request
    return templates.TemplateResponse(
        request=request,
        name="collection.html",
        context=context,
    )


@app.post("/collection/run")
def run_collection(
    request: Request,
    date_from: date = Form(...),
    date_to: date = Form(...),
    source_ids: list[int] = Form(default=[]),
    db: Session = Depends(get_db),
):
    selected_source_ids = list(dict.fromkeys(source_ids))
    if not selected_source_ids:
        context = _collection_page_context(
            db,
            error="Pilih minimal satu sumber media untuk menjalankan pengumpulan.",
            date_from_value=date_from.isoformat(),
            date_to_value=date_to.isoformat(),
            selected_source_ids=[],
        )
        context["request"] = request
        return templates.TemplateResponse(
            request=request, name="collection.html", context=context
        )

    if date_from > date_to:
        context = _collection_page_context(
            db,
            error="Tanggal awal tidak boleh melebihi tanggal akhir.",
            date_from_value=date_from.isoformat(),
            date_to_value=date_to.isoformat(),
            selected_source_ids=selected_source_ids,
        )
        context["request"] = request
        return templates.TemplateResponse(
            request=request, name="collection.html", context=context
        )

    # Hanya sumber aktif yang dipilih pengguna yang diproses.
    active_selected_ids = {
        source.id for source in db.query(MediaSource.id).filter(
            MediaSource.is_active.is_(True),
            MediaSource.id.in_(selected_source_ids),
        ).all()
    }
    if active_selected_ids != set(selected_source_ids):
        context = _collection_page_context(
            db,
            error="Pilihan sumber tidak valid atau ada sumber yang sudah tidak aktif. Muat ulang halaman.",
            date_from_value=date_from.isoformat(),
            date_to_value=date_to.isoformat(),
            selected_source_ids=sorted(active_selected_ids),
        )
        context["request"] = request
        return templates.TemplateResponse(
            request=request, name="collection.html", context=context
        )

    result = collect_articles(date_from, date_to, source_ids=selected_source_ids)
    context = _collection_page_context(
        db,
        result=result,
        date_from_value=date_from.isoformat(),
        date_to_value=date_to.isoformat(),
        selected_source_ids=selected_source_ids,
    )
    context["request"] = request
    return templates.TemplateResponse(
        request=request,
        name="collection.html",
        context=context,
    )

@app.get("/articles", response_class=HTMLResponse)
def article_archive(
    request: Request,
    q: str = "",
    source_id: str = "",
    date_from: str = "",
    date_to: str = "",
    sort: str = "newest",
    page: int = 1,
    db: Session = Depends(get_db),
):
    per_page = 20
    page = max(page, 1)
    sort = sort if sort in {"newest", "oldest"} else "newest"

    # Konversi filter media.
    selected_source = None
    if source_id.strip():
        try:
            selected_source = int(source_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="ID media tidak valid")

    # Konversi tanggal publikasi.
    parsed_date_from = None
    parsed_date_to = None
    try:
        if date_from.strip():
            parsed_date_from = date.fromisoformat(date_from)
        if date_to.strip():
            parsed_date_to = date.fromisoformat(date_to)
    except ValueError:
        raise HTTPException(status_code=400, detail="Format tanggal tidak valid")

    if parsed_date_from and parsed_date_to and parsed_date_from > parsed_date_to:
        raise HTTPException(
            status_code=400,
            detail="Tanggal awal tidak boleh melebihi tanggal akhir",
        )

    query = db.query(NewsArticle)

    # Pencarian mencakup judul dan isi artikel.
    if q.strip():
        keyword = f"%{q.strip()}%"
        query = query.filter(
            or_(
                NewsArticle.title.ilike(keyword),
                NewsArticle.content.ilike(keyword),
            )
        )

    if selected_source is not None:
        query = query.filter(NewsArticle.source_id == selected_source)

    if parsed_date_from:
        query = query.filter(
            NewsArticle.published_at >= datetime.combine(parsed_date_from, time.min)
        )
    if parsed_date_to:
        query = query.filter(
            NewsArticle.published_at <= datetime.combine(parsed_date_to, time.max)
        )

    total_articles = query.count()
    total_pages = max(1, (total_articles + per_page - 1) // per_page)
    page = min(page, total_pages)

    # Artikel tanpa tanggal publikasi ditempatkan setelah artikel bertanggal.
    if sort == "oldest":
        ordering = (
            NewsArticle.published_at.is_(None).asc(),
            NewsArticle.published_at.asc(),
            NewsArticle.id.asc(),
        )
    else:
        ordering = (
            NewsArticle.published_at.is_(None).asc(),
            NewsArticle.published_at.desc(),
            NewsArticle.id.desc(),
        )

    articles = (
        query.order_by(*ordering)
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    sources = db.query(MediaSource).order_by(MediaSource.name.asc()).all()
    total_articles_all = db.query(func.count(NewsArticle.id)).scalar() or 0
    total_sources = db.query(func.count(MediaSource.id)).scalar() or 0

    article_counts = (
        db.query(
            MediaSource.name,
            func.count(NewsArticle.id).label("article_count"),
        )
        .outerjoin(NewsArticle, NewsArticle.source_id == MediaSource.id)
        .group_by(MediaSource.id, MediaSource.name)
        .order_by(MediaSource.name.asc())
        .all()
    )

    return templates.TemplateResponse(
        request=request,
        name="articles.html",
        context={
            "articles": articles,
            "sources": sources,
            "q": q,
            "selected_source": selected_source,
            "date_from": parsed_date_from,
            "date_to": parsed_date_to,
            "sort": sort,
            "page": page,
            "total_pages": total_pages,
            "total_articles": total_articles,
            "total_articles_all": total_articles_all,
            "total_sources": total_sources,
            "article_counts": article_counts,
        },
    )


@app.get("/articles/{article_id}", response_class=HTMLResponse)
def article_detail(
    article_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    article = (
        db.query(NewsArticle)
        .filter(NewsArticle.id == article_id)
        .first()
    )

    if article is None:
        raise HTTPException(
            status_code=404,
            detail="Artikel tidak ditemukan",
        )

    return templates.TemplateResponse(
        request=request,
        name="article_detail.html",
        context={
            "article": article,
        },
    )


# =========================================================
# MONITORING TOPICS — STAGE 5.3
# =========================================================

def _parse_topic_keywords(raw_keywords: str) -> list[str]:
    """Membaca kata kunci satu per baris atau dipisahkan koma."""
    items = []
    seen = set()

    for line in (raw_keywords or "").replace(",", "\n").splitlines():
        keyword = line.strip()
        normalized = keyword.casefold()

        if keyword and normalized not in seen:
            items.append(keyword)
            seen.add(normalized)

    return items


def _topic_page_context(db: Session, request: Request, edit_topic=None,
                        message=None, error=None):
    topics = (
        db.query(MonitoringTopic)
        .order_by(MonitoringTopic.updated_at.desc(), MonitoringTopic.id.desc())
        .all()
    )
    sources = db.query(MediaSource).order_by(MediaSource.name.asc()).all()

    topic_keywords = {}
    for topic in topics:
        try:
            parsed = json.loads(topic.keywords or "[]")
            topic_keywords[topic.id] = (
                parsed if isinstance(parsed, list) else []
            )
        except (TypeError, ValueError):
            topic_keywords[topic.id] = []

    edit_keywords = []
    if edit_topic is not None:
        try:
            parsed = json.loads(edit_topic.keywords or "[]")
            edit_keywords = parsed if isinstance(parsed, list) else []
        except (TypeError, ValueError):
            edit_keywords = []

    return {
        "request": request,
        "topics": topics,
        "sources": sources,
        "topic_keywords": topic_keywords,
        "edit_topic": edit_topic,
        "edit_keywords_text": "\n".join(edit_keywords),
        "message": message,
        "error": error,
        "active_topics": sum(1 for topic in topics if topic.is_active),
        "inactive_topics": sum(1 for topic in topics if not topic.is_active),
    }


@app.get("/monitoring/topics", response_class=HTMLResponse)
def monitoring_topics_page(
    request: Request,
    db: Session = Depends(get_db),
):
    context = _topic_page_context(
        db,
        request,
        message=request.query_params.get("message"),
        error=request.query_params.get("error"),
    )
    return templates.TemplateResponse(
        request=request,
        name="monitoring_topics.html",
        context=context,
    )


@app.post("/monitoring/topics/add")
def add_monitoring_topic(
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    keywords: str = Form(...),
    source_ids: list[int] = Form(default=[]),
    db: Session = Depends(get_db),
):
    clean_name = name.strip()
    clean_description = description.strip()
    parsed_keywords = _parse_topic_keywords(keywords)
    selected_ids = list(dict.fromkeys(source_ids))

    if not clean_name:
        context = _topic_page_context(
            db, request, error="Nama topik wajib diisi."
        )
        return templates.TemplateResponse(
            request=request, name="monitoring_topics.html",
            context=context, status_code=400,
        )

    if len(clean_name) > 200:
        context = _topic_page_context(
            db, request, error="Nama topik maksimal 200 karakter."
        )
        return templates.TemplateResponse(
            request=request, name="monitoring_topics.html",
            context=context, status_code=400,
        )

    if not parsed_keywords:
        context = _topic_page_context(
            db, request, error="Masukkan minimal satu kata kunci."
        )
        return templates.TemplateResponse(
            request=request, name="monitoring_topics.html",
            context=context, status_code=400,
        )

    if not selected_ids:
        context = _topic_page_context(
            db, request, error="Pilih minimal satu media pemantauan."
        )
        return templates.TemplateResponse(
            request=request, name="monitoring_topics.html",
            context=context, status_code=400,
        )

    valid_ids = {
        row[0] for row in db.query(MediaSource.id)
        .filter(MediaSource.id.in_(selected_ids)).all()
    } if selected_ids else set()

    if valid_ids != set(selected_ids):
        context = _topic_page_context(
            db, request, error="Pilihan media tidak valid. Muat ulang halaman."
        )
        return templates.TemplateResponse(
            request=request, name="monitoring_topics.html",
            context=context, status_code=400,
        )

    topic = MonitoringTopic(
        name=clean_name,
        description=clean_description,
        keywords=json.dumps(parsed_keywords, ensure_ascii=False),
        is_active=True,
    )
    if selected_ids:
        topic.sources = (
            db.query(MediaSource)
            .filter(MediaSource.id.in_(selected_ids))
            .order_by(MediaSource.name.asc())
            .all()
        )

    try:
        db.add(topic)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return RedirectResponse(
        url="/monitoring/topics?message=Topik berhasil ditambahkan",
        status_code=303,
    )


@app.get("/monitoring/topics/{topic_id}/edit", response_class=HTMLResponse)
def edit_monitoring_topic_page(
    topic_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    topic = db.query(MonitoringTopic).filter_by(id=topic_id).first()
    if topic is None:
        return RedirectResponse(
            url="/monitoring/topics?error=Topik tidak ditemukan",
            status_code=303,
        )

    context = _topic_page_context(db, request, edit_topic=topic)
    return templates.TemplateResponse(
        request=request,
        name="monitoring_topics.html",
        context=context,
    )


@app.post("/monitoring/topics/{topic_id}/edit")
def update_monitoring_topic(
    topic_id: int,
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    keywords: str = Form(...),
    source_ids: list[int] = Form(default=[]),
    db: Session = Depends(get_db),
):
    topic = db.query(MonitoringTopic).filter_by(id=topic_id).first()
    if topic is None:
        return RedirectResponse(
            url="/monitoring/topics?error=Topik tidak ditemukan",
            status_code=303,
        )

    clean_name = name.strip()
    clean_description = description.strip()
    parsed_keywords = _parse_topic_keywords(keywords)
    selected_ids = list(dict.fromkeys(source_ids))

    valid_ids = {
        row[0] for row in db.query(MediaSource.id)
        .filter(MediaSource.id.in_(selected_ids)).all()
    } if selected_ids else set()

    error = None
    if not clean_name:
        error = "Nama topik wajib diisi."
    elif len(clean_name) > 200:
        error = "Nama topik maksimal 200 karakter."
    elif not parsed_keywords:
        error = "Masukkan minimal satu kata kunci."
    elif not selected_ids:
        error = "Pilih minimal satu media pemantauan."
    elif valid_ids != set(selected_ids):
        error = "Pilihan media tidak valid. Muat ulang halaman."

    if error:
        context = _topic_page_context(db, request, edit_topic=topic, error=error)
        context["edit_name_value"] = clean_name
        context["edit_description_value"] = clean_description
        context["edit_keywords_text"] = keywords
        context["edit_selected_source_ids"] = selected_ids
        return templates.TemplateResponse(
            request=request, name="monitoring_topics.html",
            context=context, status_code=400,
        )

    topic.name = clean_name
    topic.description = clean_description
    topic.keywords = json.dumps(parsed_keywords, ensure_ascii=False)
    topic.sources = (
        db.query(MediaSource)
        .filter(MediaSource.id.in_(selected_ids))
        .order_by(MediaSource.name.asc())
        .all()
        if selected_ids else []
    )

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    return RedirectResponse(
        url="/monitoring/topics?message=Topik berhasil diperbarui",
        status_code=303,
    )


@app.post("/monitoring/topics/{topic_id}/toggle")
def toggle_monitoring_topic(
    topic_id: int,
    db: Session = Depends(get_db),
):
    topic = db.query(MonitoringTopic).filter_by(id=topic_id).first()
    if topic is None:
        return RedirectResponse(
            url="/monitoring/topics?error=Topik tidak ditemukan",
            status_code=303,
        )

    topic.is_active = not topic.is_active
    message = (
        "Topik berhasil diaktifkan"
        if topic.is_active else "Topik berhasil dinonaktifkan"
    )
    db.commit()

    return RedirectResponse(
        url=f"/monitoring/topics?message={message}",
        status_code=303,
    )


@app.post("/monitoring/topics/{topic_id}/delete")
def delete_monitoring_topic(
    topic_id: int,
    db: Session = Depends(get_db),
):
    topic = db.query(MonitoringTopic).filter_by(id=topic_id).first()
    if topic is None:
        return RedirectResponse(
            url="/monitoring/topics?error=Topik tidak ditemukan",
            status_code=303,
        )

    # SQLAlchemy hanya menghapus baris relasi dan topik.
    # MediaSource dan NewsArticle tidak ikut dihapus.
    try:
        topic.sources = []
        db.delete(topic)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return RedirectResponse(
        url="/monitoring/topics?message=Topik berhasil dihapus",
        status_code=303,
    )


# =========================================================
# MATCHING ENGINE — STAGE 5.4
# =========================================================

def _keyword_pattern(keyword: str):
    """Pola frasa dengan batas kata; hindari cocok di tengah kata lain."""
    parts = re.split(r"\s+", keyword.strip())
    phrase = r"\s+".join(re.escape(part) for part in parts if part)
    if not phrase:
        return None
    return re.compile(rf"(?<!\w){phrase}(?!\w)", re.IGNORECASE | re.UNICODE)


def score_article_relevance(article: NewsArticle, keywords: list[str]) -> dict:
    """
    Beri skor berdasarkan lokasi kecocokan.
    Ini heuristik transparan, bukan penilaian semantik otomatis.
    """
    fields = {
        "judul": article.title or "",
        "ringkasan": article.summary or "",
        "isi": article.content or "",
    }
    weights = {"judul": 5, "ringkasan": 3, "isi": 1}
    matched_keywords = []
    match_locations = {}
    phrase_matches = []

    for keyword in keywords:
        pattern = _keyword_pattern(keyword)
        if pattern is None:
            continue
        locations = [
            label for label, value in fields.items()
            if pattern.search(value)
        ]
        if locations:
            matched_keywords.append(keyword)
            match_locations[keyword] = locations
            if len(keyword.split()) >= 2:
                phrase_matches.append(keyword)

    if not matched_keywords:
        return {
            "matched_keywords": [],
            "match_locations": {},
            "relevance_score": 0,
            "relevance_level": "review",
            "relevance_label": "Tidak cocok",
            "relevance_reasons": [],
        }

    score = sum(
        weights[location]
        for locations in match_locations.values()
        for location in locations
    )
    score += max(0, len(matched_keywords) - 1) * 2
    score += len(phrase_matches) * 2

    # Tinggi memerlukan dukungan beberapa kata kunci atau frasa spesifik,
    # selain skor yang kuat. Satu kata umum tidak otomatis dianggap tinggi.
    corroborated = len(matched_keywords) >= 2 or bool(phrase_matches)
    if score >= 7 and corroborated:
        level, label = "high", "Prioritas tinggi"
    elif score >= 4:
        level, label = "medium", "Prioritas sedang"
    else:
        level, label = "review", "Perlu ditinjau"

    reasons = []
    for location in ("judul", "ringkasan", "isi"):
        count = sum(location in locations for locations in match_locations.values())
        if count:
            reasons.append(f"{count} kata kunci ditemukan pada {location}")
    if len(matched_keywords) == 1 and not phrase_matches:
        reasons.append("Hanya satu kata kunci tunggal yang cocok; konteks perlu diperiksa")

    return {
        "matched_keywords": matched_keywords,
        "match_locations": match_locations,
        "relevance_score": score,
        "relevance_level": level,
        "relevance_label": label,
        "relevance_reasons": reasons,
    }


def match_articles_for_topic(db: Session, topic: MonitoringTopic) -> list[dict]:
    """Cocokkan arsip berdasarkan kata kunci dan media tanpa mengubah arsip."""
    if not topic.is_active:
        return []

    try:
        keywords = json.loads(topic.keywords or "[]")
    except (TypeError, ValueError):
        keywords = []

    if not isinstance(keywords, list):
        return []

    clean_keywords = []
    seen = set()
    for item in keywords:
        if not isinstance(item, str):
            continue
        keyword = item.strip()
        normalized = keyword.casefold()
        if keyword and normalized not in seen:
            clean_keywords.append(keyword)
            seen.add(normalized)

    source_ids = [source.id for source in topic.sources]
    if not clean_keywords or not source_ids:
        return []

    articles = (
        db.query(NewsArticle)
        .filter(NewsArticle.source_id.in_(source_ids))
        .all()
    )

    matches = []
    for article in articles:
        assessment = score_article_relevance(article, clean_keywords)
        if assessment["matched_keywords"]:
            matches.append({
                "article": article,
                "source": article.source,
                **assessment,
            })

    # Prioritaskan relevansi; di dalam tingkat yang sama, artikel terbaru lebih dulu.
    matches.sort(
        key=lambda item: (
            {"high": 2, "medium": 1, "review": 0}[item["relevance_level"]],
            item["relevance_score"],
            item["article"].published_at is not None,
            item["article"].published_at or datetime.min,
            item["article"].collected_at or datetime.min,
        ),
        reverse=True,
    )
    return matches


def filter_monitoring_matches(
    matches: list[dict],
    priority: str = "",
    source_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    search_term: str = "",
) -> list[dict]:
    """Terapkan filter tampilan tanpa mengubah data arsip atau hasil pencocokan."""
    filtered = []
    search_term = search_term.strip().casefold()

    for item in matches:
        article = item["article"]
        published_at = article.published_at

        if priority and item["relevance_level"] != priority:
            continue
        if source_id is not None and article.source_id != source_id:
            continue
        published_date = published_at_wib_date(published_at)

        if date_from and (
            published_date is None or published_date < date_from
        ):
            continue
        if date_to and (
            published_date is None or published_date > date_to
        ):
            continue
        if search_term:
            searchable_text = " ".join((
                article.title or "",
                article.summary or "",
                article.content or "",
                " ".join(item.get("matched_keywords", [])),
            )).casefold()
            if search_term not in searchable_text:
                continue
        filtered.append(item)

    return filtered


@app.get(
    "/monitoring/topics/{topic_id}/results",
    response_class=HTMLResponse,
)
def monitoring_topic_results(
    topic_id: int,
    request: Request,
    priority: str = "",
    source_id: str = "",
    date_from: str = "",
    date_to: str = "",
    q: str = "",
    group_by: str = "",
    db: Session = Depends(get_db),
):
    topic = db.query(MonitoringTopic).filter_by(id=topic_id).first()
    if topic is None:
        return RedirectResponse(
            url="/monitoring/topics?error=Topik tidak ditemukan",
            status_code=303,
        )

    if priority not in {"", "high", "medium", "review"}:
        raise HTTPException(status_code=400, detail="Filter prioritas tidak valid")
    if group_by not in {"", "media", "priority"}:
        raise HTTPException(status_code=400, detail="Pengelompokan tidak valid")

    parsed_date_from = parsed_date_to = None
    try:
        if date_from.strip():
            parsed_date_from = date.fromisoformat(date_from)
        if date_to.strip():
            parsed_date_to = date.fromisoformat(date_to)
    except ValueError:
        raise HTTPException(status_code=400, detail="Format tanggal filter tidak valid")

    if parsed_date_from and parsed_date_to and parsed_date_from > parsed_date_to:
        raise HTTPException(status_code=400, detail="Tanggal awal tidak boleh melebihi tanggal akhir")

    allowed_source_ids = {source.id for source in topic.sources}
    selected_source_id = None
    if source_id.strip():
        try:
            selected_source_id = int(source_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="ID media tidak valid")
        if selected_source_id not in allowed_source_ids:
            raise HTTPException(status_code=400, detail="Media bukan bagian dari topik ini")

    all_matches = match_articles_for_topic(db, topic)
    filtered_matches = filter_monitoring_matches(
        all_matches,
        priority=priority,
        source_id=selected_source_id,
        date_from=parsed_date_from,
        date_to=parsed_date_to,
        search_term=q,
    )
    search_term = q.strip().casefold()

    priority_counts = {
        level: sum(1 for item in all_matches if item["relevance_level"] == level)
        for level in ("high", "medium", "review")
    }

    grouped_matches = []
    if group_by == "media":
        groups = {}
        for item in filtered_matches:
            label = item["source"].name if item.get("source") else "Media tidak diketahui"
            groups.setdefault(label, []).append(item)
        grouped_matches = [{"label": label, "matches": items} for label, items in groups.items()]
    elif group_by == "priority":
        labels = {
            "high": "Prioritas tinggi",
            "medium": "Prioritas sedang",
            "review": "Perlu ditinjau",
        }
        groups = {level: [] for level in ("high", "medium", "review")}
        for item in filtered_matches:
            groups[item["relevance_level"]].append(item)
        grouped_matches = [
            {"label": labels[level], "matches": groups[level]}
            for level in ("high", "medium", "review") if groups[level]
        ]

    return templates.TemplateResponse(
        request=request,
        name="monitoring_results.html",
        context={
            "topic": topic,
            "matches": filtered_matches,
            "match_count": len(filtered_matches),
            "total_match_count": len(all_matches),
            "is_active": topic.is_active,
            "filters": {
                "priority": priority,
                "source_id": selected_source_id,
                "date_from": date_from,
                "date_to": date_to,
                "q": q,
                "group_by": group_by,
            },
            "priority_counts": priority_counts,
            "grouped_matches": grouped_matches,
            "has_filters": bool(priority or selected_source_id is not None or date_from or date_to or search_term),
        },
    )


@app.get("/health")
async def health_check():
    return {
        "status": "running",
        "application": "GPR Media Intelligence",
        "version": "0.2.0"
    }
