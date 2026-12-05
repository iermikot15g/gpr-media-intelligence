
import hashlib
import json
import logging
import re
import time

from datetime import datetime, date, time as datetime_time, timedelta, timezone
from urllib.parse import (
    urljoin,
    urlparse,
    urlunparse,
    parse_qsl,
    urlencode,
)
from urllib.robotparser import RobotFileParser

import feedparser
import httpx
import trafilatura

from dateutil import parser as date_parser
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app.models import MediaSource, NewsArticle, CollectionRun
from app.source_validation import (
    _extract_homepage_article_urls,
    safe_get as validation_safe_get,
    validate_public_url,
)

from bs4 import BeautifulSoup


logger = logging.getLogger(__name__)

USER_AGENT = "GPRMediaIntelligence/1.0"
REQUEST_TIMEOUT = 20
REQUEST_DELAY = 1

MAX_ARTICLES_PER_SOURCE = 5
MAX_CANDIDATES_PER_SOURCE = 50

# Batas pengaman keras untuk konfigurasi operasional.
MAX_CONFIGURED_ARTICLES_PER_SOURCE = 50
MAX_CONFIGURED_CANDIDATES_PER_SOURCE = 500


# ==========================================================
# URL DAN IDENTITAS ARTIKEL
# ==========================================================

def normalize_url(url):
    """Membersihkan URL untuk mengurangi duplikasi."""

    parsed = urlparse(url)

    ignored_params = {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "fbclid",
        "gclid",
    }

    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query)
        if key.lower() not in ignored_params
    ]

    return urlunparse((
        parsed.scheme.lower(),
        parsed.netloc.lower(),
        parsed.path.rstrip("/") or "/",
        "",
        urlencode(query),
        "",
    ))


def generate_content_hash(content):
    """
    Menghasilkan SHA-256 dari konten yang dinormalisasi.

    Normalisasi hanya untuk identitas konten.
    Isi artikel asli tetap disimpan tanpa perubahan.
    """

    normalized_content = re.sub(r"\s+", " ", content).strip()

    return hashlib.sha256(
        normalized_content.encode("utf-8")
    ).hexdigest()


def find_existing_content(db, source_id, content_hash):
    """Mencari konten identik hanya dalam sumber media yang sama."""

    return db.query(NewsArticle).filter(
        NewsArticle.source_id == source_id,
        NewsArticle.content_hash == content_hash,
    ).first()


def is_canonical_url_integrity_error(exc):
    """Mengidentifikasi konflik unique index source_id + canonical_url."""

    error_message = str(exc.orig).lower()

    return (
        "ix_news_articles_source_canonical_url" in error_message
        or (
            "news_articles.source_id" in error_message
            and "news_articles.canonical_url" in error_message
            and (
                "unique constraint" in error_message
                or "duplicate key" in error_message
            )
        )
    )


def is_content_hash_integrity_error(exc):
    """Mengidentifikasi konflik unique index source_id + content_hash."""

    error_message = str(exc.orig).lower()

    return (
        "ix_news_articles_source_content_hash" in error_message
        or (
            "news_articles.source_id" in error_message
            and "news_articles.content_hash" in error_message
            and (
                "unique constraint" in error_message
                or "duplicate key" in error_message
            )
        )
    )


# ==========================================================
# TANGGAL
# ==========================================================

def parse_date(value):
    """
    Mengubah tanggal dari website menjadi datetime UTC tanpa timezone.

    Catatan:
    Konversi ini dipertahankan sesuai implementasi sebelumnya.
    Penyelarasan semantik timezone dan tanggal lokal akan ditangani
    pada tahap NC3, bukan pada perubahan NC1 ini.
    """

    if not value:
        return None

    try:
        result = date_parser.parse(str(value))

        if result.tzinfo:
            result = result.astimezone(timezone.utc).replace(tzinfo=None)

        return result

    except (ValueError, TypeError, OverflowError):
        return None


def is_date_in_range(value, date_from, date_to):
    """
    Memeriksa tanggal terhadap rentang CollectionRun.

    Tidak mengubah timezone atau menafsirkan ulang tanggal.
    Jika tipe tanggal tidak kompatibel, hasil dianggap tidak diketahui.
    """

    if value is None:
        return False

    try:
        return date_from <= value <= date_to
    except (TypeError, ValueError):
        return False


def is_same_domain(url, base_url):
    return (
        urlparse(url).netloc.lower()
        == urlparse(base_url).netloc.lower()
    )


# ==========================================================
# KONFIGURASI SUMBER
# ==========================================================

def _source_validation_config(source):
    """Membaca validation_config tanpa mempercayai JSON yang malformed."""

    raw = getattr(source, "validation_config", None)

    if not raw:
        return {}

    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
        return value if isinstance(value, dict) else {}

    except (TypeError, ValueError, json.JSONDecodeError):
        return {}


def _source_operational_config(source):
    """Membaca operational_config tanpa mempercayai JSON yang malformed."""

    raw = getattr(source, "operational_config", None)

    if not raw:
        return {}

    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
        return value if isinstance(value, dict) else {}

    except (TypeError, ValueError, json.JSONDecodeError):
        return {}


def _positive_int_config(value, default, maximum):
    """
    Membaca konfigurasi integer positif dengan batas maksimum.

    Boolean ditolak karena bool merupakan subclass dari int.
    """

    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or value <= 0
    ):
        return default

    return min(value, maximum)


def _source_collection_limits(operational_config):
    """Mengambil batas pengumpulan dari konfigurasi operasional sumber."""

    operational_config = (
        operational_config
        if isinstance(operational_config, dict)
        else {}
    )

    sitemap_limit = operational_config.get("sitemap_candidate_limit")

    # Sumber umum tidak memiliki batas sitemap khusus.
    # Batas keseluruhan kandidat tetap diterapkan kemudian.
    if (
        not isinstance(sitemap_limit, int)
        or isinstance(sitemap_limit, bool)
        or sitemap_limit <= 0
    ):
        sitemap_limit = None
    else:
        sitemap_limit = min(
            sitemap_limit,
            MAX_CONFIGURED_CANDIDATES_PER_SOURCE,
        )

    return {
        "max_candidates": _positive_int_config(
            operational_config.get("max_candidates_per_source"),
            MAX_CANDIDATES_PER_SOURCE,
            MAX_CONFIGURED_CANDIDATES_PER_SOURCE,
        ),
        "max_articles": _positive_int_config(
            operational_config.get("max_articles_per_source"),
            MAX_ARTICLES_PER_SOURCE,
            MAX_CONFIGURED_ARTICLES_PER_SOURCE,
        ),
        "sitemap_candidates": sitemap_limit,
    }

# ==========================================================
# FILTER URL NON-ARTIKEL
# ==========================================================

def is_non_article_url(url, operational_config=None):
    """
    Memeriksa URL non-artikel menggunakan aturan umum
    dan konfigurasi operasional sumber media.
    """

    parsed = urlparse(url)
    path = parsed.path.lower().rstrip("/")

    if not path:
        return True

    # Aturan umum untuk seluruh sumber.
    excluded_prefixes = (
        "/tag/",
        "/category/",
        "/author/",
        "/page/",
        "/search/",
    )

    if any(path.startswith(prefix) for prefix in excluded_prefixes):
        return True

    config = (
        operational_config
        if isinstance(operational_config, dict)
        else {}
    )

    article_path_prefixes = config.get("article_path_prefixes", [])
    excluded_paths = config.get("excluded_paths", [])
    excluded_path_prefixes = config.get("excluded_path_prefixes", [])

    if not isinstance(article_path_prefixes, list):
        article_path_prefixes = []

    if not isinstance(excluded_paths, list):
        excluded_paths = []

    if not isinstance(excluded_path_prefixes, list):
        excluded_path_prefixes = []

    # Jika ada allowlist path artikel, URL di luar allowlist ditolak.
    if article_path_prefixes:
        allowed = any(
            isinstance(prefix, str)
            and prefix.startswith("/")
            and (
                path == prefix.lower().rstrip("/")
                or path.startswith(prefix.lower().rstrip("/") + "/")
            )
            for prefix in article_path_prefixes
        )

        if not allowed:
            return True

    # Path yang dikecualikan secara tepat.
    if any(
        isinstance(item, str)
        and path == item.lower().rstrip("/")
        for item in excluded_paths
    ):
        return True

    # Prefix yang dikecualikan, termasuk subpath-nya.
    if any(
        isinstance(prefix, str)
        and prefix.startswith("/")
        and (
            path == prefix.lower().rstrip("/")
            or path.startswith(prefix.lower().rstrip("/") + "/")
        )
        for prefix in excluded_path_prefixes
    ):
        return True

    # URL pencarian berdasarkan parameter query.
    query_keys = {
        key.lower()
        for key, _ in parse_qsl(parsed.query)
    }

    if query_keys.intersection({"s", "search"}):
        return True

    return False


# ==========================================================
# ROBOTS.TXT
# ==========================================================

def get_robots_parser(client, base_url):
    """Membaca robots.txt melalui pemeriksaan URL dan redirect yang aman."""

    robots_url = urljoin(base_url, "/robots.txt")
    parser = RobotFileParser()
    parser.set_url(robots_url)

    try:
        host = urlparse(base_url).hostname
        response = validation_safe_get(client, robots_url, host)

        if response.status_code == 200:
            parser.parse(response.text.splitlines())
        else:
            # Fail closed jika robots.txt tidak tersedia.
            parser.parse([
                "User-agent: *",
                "Disallow: /",
            ])

    except (httpx.HTTPError, ValueError):
        parser.parse([
            "User-agent: *",
            "Disallow: /",
        ])

    return parser


# ==========================================================
# SITEMAP DISCOVERY
# ==========================================================

def discover_sitemaps(client, base_url, robots):
    """Mencari alamat sitemap melalui robots.txt dan lokasi standar."""

    candidates = []

    for line in robots.site_maps() or []:
        candidates.append(line)

    candidates.extend([
        urljoin(base_url, "/sitemap.xml"),
        urljoin(base_url, "/sitemap_index.xml"),
    ])

    return list(dict.fromkeys(candidates))


def collect_sitemap_urls(
    client,
    sitemap_url,
    base_url,
    robots,
    depth=0,
    max_urls=None,
    operational_config=None,
):
    """Membaca sitemap/index dengan validasi host, DNS publik, dan redirect."""

    if depth > 2:
        return []

    if max_urls is not None and max_urls <= 0:
        return []

    if not robots.can_fetch(USER_AGENT, sitemap_url):
        return []

    try:
        host = urlparse(base_url).hostname

        response = validation_safe_get(
            client,
            sitemap_url,
            host,
        )
        response.raise_for_status()

    except (httpx.HTTPError, ValueError):
        return []

    soup = BeautifulSoup(response.content, "xml")
    results = []

    # Sitemap index.
    for sitemap in soup.find_all("sitemap"):
        loc = sitemap.find("loc")

        if not loc or not loc.text:
            continue

        remaining = (
            None
            if max_urls is None
            else max_urls - len(results)
        )

        if remaining is not None and remaining <= 0:
            break

        results.extend(
            collect_sitemap_urls(
                client,
                loc.text.strip(),
                base_url,
                robots,
                depth + 1,
                max_urls=remaining,
                operational_config=operational_config,
            )
        )

    # Sitemap biasa.
    for item in soup.find_all("url"):
        loc = item.find("loc")

        if not loc or not loc.text:
            continue

        article_url = loc.text.strip()

        if not is_same_domain(article_url, base_url):
            continue

        if is_non_article_url(article_url, operational_config):
            continue

        lastmod = item.find("lastmod")

        results.append({
            "url": article_url,
            "title": None,
            "date": parse_date(lastmod.text) if lastmod else None,
            "date_source": "sitemap_lastmod",
        })

        if max_urls is not None and len(results) >= max_urls:
            break

    return results


# ==========================================================
# RSS / ATOM DISCOVERY
# ==========================================================

def discover_rss_urls(client, base_url):
    """Mencari RSS melalui permintaan homepage yang tervalidasi."""

    candidates = [
        urljoin(base_url, "/feed"),
        urljoin(base_url, "/feed/"),
        urljoin(base_url, "/rss"),
        urljoin(base_url, "/rss.xml"),
        urljoin(base_url, "/feed.xml"),
        urljoin(base_url, "/atom.xml"),
    ]

    try:
        host = urlparse(base_url).hostname

        response = validation_safe_get(
            client,
            base_url,
            host,
        )
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        for link in soup.find_all("link", href=True):
            feed_type = link.get("type", "").lower()

            if "rss" in feed_type or "atom" in feed_type:
                candidates.append(
                    urljoin(base_url, link["href"])
                )

    except (httpx.HTTPError, ValueError):
        pass

    return list(dict.fromkeys(candidates))


def collect_rss_urls(client, feed_urls, base_url, robots):
    """Mengambil RSS/Atom setelah validasi URL dan redirect."""

    results = []

    for feed_url in feed_urls:
        if not robots.can_fetch(USER_AGENT, feed_url):
            continue

        try:
            host = urlparse(base_url).hostname

            response = validation_safe_get(
                client,
                feed_url,
                host,
            )
            response.raise_for_status()

            feed = feedparser.parse(response.content)

            if not feed.entries:
                continue

            for entry in feed.entries:
                article_url = entry.get("link")

                if not article_url:
                    continue

                article_url = urljoin(base_url, article_url)

                if not is_same_domain(article_url, base_url):
                    continue

                published = entry.get("published")
                updated = entry.get("updated")

                results.append({
                    "url": article_url,
                    "title": entry.get("title"),
                    "date": parse_date(published),
                    "updated_date": parse_date(updated),
                    "date_source": (
                        "rss_published"
                        if published
                        else "rss_updated"
                        if updated
                        else None
                    ),
                })

        except Exception as exc:
            logger.warning(
                "RSS gagal %s: %s",
                feed_url,
                exc,
            )

    return results


# ==========================================================
# HOMEPAGE DISCOVERY
# ==========================================================

def collect_homepage_urls(
    client,
    base_url,
    robots,
    max_urls=MAX_CANDIDATES_PER_SOURCE,
    operational_config=None,
):
    """
    Discover article links from homepage.

    Hanya URL same-host, public HTTP(S), dan diizinkan robots.txt
    yang dapat dikembalikan.
    """

    if max_urls <= 0:
        return []

    parsed = urlparse(base_url)
    host = parsed.hostname

    if not host:
        return []

    try:
        response = validation_safe_get(
            client,
            base_url,
            host,
        )
        response.raise_for_status()

    except Exception as exc:
        logger.warning(
            "Homepage discovery gagal %s: %s",
            base_url,
            exc,
        )
        return []

    discovered = _extract_homepage_article_urls(
        response.text,
        base_url,
        host,
        limit=max_urls,
    )

    results = []

    for article_url in discovered:
        try:
            validate_public_url(
                article_url,
                allowed_host=host,
                resolve_dns=False,
            )

            if not robots.can_fetch(USER_AGENT, article_url):
                continue

            if is_non_article_url(
                article_url,
                operational_config,
            ):
                continue

            results.append({
                "url": article_url,
                "title": None,
                "date": None,
                "date_source": "homepage",
            })

        except Exception as exc:
            logger.info(
                "URL homepage dilewati %s: %s",
                article_url,
                exc,
            )

        if len(results) >= max_urls:
            break

    return results


# ==========================================================
# PENGAMBILAN TANGGAL PUBLIKASI
# ==========================================================

def extract_published_date(html):
    """Mengambil tanggal publikasi eksplisit dari metadata halaman."""

    soup = BeautifulSoup(html, "html.parser")

    publication_keys = {
        "article:published_time",
        "og:published_time",
        "datepublished",
        "publishdate",
        "pubdate",
    }

    for tag in soup.find_all("meta"):
        key = (
            tag.get("property")
            or tag.get("name")
            or tag.get("itemprop")
            or ""
        ).strip().lower()

        if key in publication_keys:
            value = tag.get("content")

            if value:
                parsed = parse_date(value)

                if parsed:
                    return parsed

    # Elemen HTML dengan itemprop datePublished.
    for tag in soup.find_all(attrs={"itemprop": "datePublished"}):
        value = (
            tag.get("content")
            or tag.get("datetime")
            or tag.get_text(strip=True)
        )

        if value:
            parsed = parse_date(value)

            if parsed:
                return parsed

    # Metadata JSON-LD.
    def find_date_published(data):
        if isinstance(data, dict):
            value = data.get("datePublished")

            if value:
                parsed = parse_date(value)

                if parsed:
                    return parsed

            for child in data.values():
                result = find_date_published(child)

                if result:
                    return result

        elif isinstance(data, list):
            for child in data:
                result = find_date_published(child)

                if result:
                    return result

        return None

    for script in soup.find_all(
        "script",
        attrs={"type": "application/ld+json"},
    ):
        try:
            data = json.loads(
                script.string or script.get_text()
            )

            result = find_date_published(data)

            if result:
                return result

        except (json.JSONDecodeError, TypeError):
            continue

    return None


# ==========================================================
# EKSTRAKSI ARTIKEL
# ==========================================================

def extract_article(client, url, max_attempts=3):
    """Mengambil dan mengekstrak konten artikel dengan retry terbatas."""

    downloaded = None

    for attempt in range(1, max_attempts + 1):
        try:
            host = urlparse(url).hostname

            response = validation_safe_get(
                client,
                url,
                host,
            )
            response.raise_for_status()

            downloaded = response.text
            break

        except (httpx.TransportError, httpx.TimeoutException) as exc:
            if attempt >= max_attempts:
                logger.warning(
                    "GAGAL mengambil artikel setelah %s percobaan: %s | %s",
                    max_attempts,
                    url,
                    exc,
                )
                raise

            delay = 2 ** attempt

            logger.warning(
                "Koneksi gagal, mencoba ulang %s/%s dalam %s detik: %s | %s",
                attempt,
                max_attempts - 1,
                delay,
                url,
                exc,
            )

            time.sleep(delay)

    if downloaded is None:
        return None

    content = trafilatura.extract(
        downloaded,
        include_comments=False,
        include_tables=True,
        favor_precision=True,
    )

    metadata = trafilatura.extract_metadata(downloaded)

    if not content:
        return None

    return {
        "title": metadata.title if metadata else None,
        "content": content,
        "author": metadata.author if metadata else None,
        "published_at": extract_published_date(downloaded),
        "description": metadata.description if metadata else None,
    }


# ==========================================================
# PEMBANTU COLLECTOR
# ==========================================================

def _candidate_priority(item, date_from, date_to):
    """
    Prioritas kandidat:

    1. RSS published yang tanggalnya berada dalam rentang.
    2. Kandidat yang tanggal publikasinya belum diketahui.
    3. RSS published yang tanggalnya di luar rentang.
    4. Sitemap dan RSS updated tidak dianggap tanggal publikasi.

    Sitemap lastmod dan RSS updated hanya menjadi petunjuk pengurutan.
    """

    date_source = item.get("date_source")
    candidate_date = item.get("date")

    if date_source == "rss_published" and candidate_date is not None:
        if is_date_in_range(candidate_date, date_from, date_to):
            return 0

        return 2

    # Tanggal sitemap lastmod dan RSS updated bukan tanggal publikasi.
    if date_source in ("sitemap_lastmod", "rss_updated"):
        return 1

    return 1


def _candidate_sort_date(item):
    """Tanggal petunjuk untuk pengurutan, bukan validasi rentang."""

    return (
        item.get("date")
        or item.get("updated_date")
        or datetime.min
    )


def _merge_candidates(candidates):
    """Menggabungkan kandidat berdasarkan canonical URL saat ini."""

    unique_candidates = {}

    for item in candidates:
        article_url = item.get("url")

        if not article_url:
            continue

        normalized = normalize_url(article_url)

        if normalized not in unique_candidates:
            unique_candidates[normalized] = dict(item)
            continue

        existing_item = unique_candidates[normalized]

        # RSS published diprioritaskan sebagai petunjuk publikasi.
        if (
            item.get("date_source") == "rss_published"
            and item.get("date") is not None
        ):
            existing_item["date"] = item["date"]
            existing_item["date_source"] = "rss_published"

        # Sitemap lastmod hanya dipakai jika belum ada petunjuk tanggal.
        elif (
            existing_item.get("date") is None
            and item.get("date_source") == "sitemap_lastmod"
            and item.get("date") is not None
        ):
            existing_item["date"] = item["date"]
            existing_item["date_source"] = "sitemap_lastmod"

        # RSS updated disimpan terpisah.
        if item.get("updated_date"):
            existing_item["updated_date"] = item["updated_date"]

        if not existing_item.get("title") and item.get("title"):
            existing_item["title"] = item["title"]

    return list(unique_candidates.values())


def _article_extra_metadata():
    return json.dumps({
        "collector": "GPR Media Intelligence",
        "version": "1.0",
    })


def _record_collection_outcome(outcomes, category, amount=1):
    outcomes[category] = outcomes.get(category, 0) + amount


def _persist_failed_collection_run(
    run_id,
    error_message,
    primary_db=None,
):
    """
    Mencoba menandai CollectionRun sebagai failed menggunakan sesi baru.

    Jika factory sesi pada pengujian mengembalikan objek sesi yang sama,
    jangan melakukan rollback atau close di sini. Sesi utama akan
    ditangani oleh blok finally collect_articles().
    """

    recovery_db = None
    is_primary_session = False

    try:
        recovery_db = SessionLocal()
        is_primary_session = recovery_db is primary_db

        recovery_db.query(CollectionRun).filter(
            CollectionRun.id == run_id
        ).update(
            {
                "status": "failed",
                "error_message": str(error_message)[:2000],
                "finished_at": datetime.now(timezone.utc),
            },
            synchronize_session=False,
        )

        recovery_db.commit()
        return True

    except Exception:
        # Jika ini sesi baru, rollback transaksi pemulihan.
        # Jika ini sesi utama yang sama, jangan rollback kedua kalinya.
        if recovery_db is not None and not is_primary_session:
            try:
                recovery_db.rollback()
            except Exception:
                logger.exception(
                    "Rollback sesi pemulihan CollectionRun gagal."
                )

        logger.exception(
            "Gagal memulihkan status CollectionRun melalui sesi baru: %s",
            run_id,
        )
        return False

    finally:
        # Sesi utama ditutup oleh collect_articles().
        if recovery_db is not None and not is_primary_session:
            recovery_db.close()

def _validate_candidate_url(article_url, base_url):
    """Memvalidasi URL kandidat terhadap host sumber dan kebijakan URL publik."""

    if not article_url:
        return False

    allowed_host = urlparse(base_url).hostname

    if not allowed_host:
        return False

    validate_public_url(
        article_url,
        allowed_host=allowed_host,
        resolve_dns=False,
    )

    return is_same_domain(article_url, base_url)


# ==========================================================
# PROSES PENGUMPULAN UTAMA
# ==========================================================

def collect_articles(date_from, date_to, source_ids=None):
    """
    Mengumpulkan artikel dari sumber aktif yang dipilih.

    Ketentuan:
    - Batas artikel dan kandidat dapat dikonfigurasi per sumber.
    - Konfigurasi tetap tunduk pada batas pengaman aplikasi.
    - Sitemap, RSS, dan homepage dapat digabungkan.
    - RSS published menjadi petunjuk tanggal publikasi cadangan.
    - Sitemap lastmod dan RSS updated hanya untuk pengurutan.
    - Homepage discovery hanya berjalan jika didukung hasil validasi.
    - Kandidat dalam rentang tanggal diprioritaskan.
    - Retry dilakukan setelah seluruh sumber selesai diproses.
    - Deduplikasi canonical URL dan content hash tetap per sumber.
    """

    db = SessionLocal()
    run = None
    run_persisted = False
    run_id = None

    result = {
        "run_id": None,
        "status": "failed",
        "sources_checked": 0,
        "articles_found": 0,
        "articles_saved": 0,
        "duplicates_skipped": 0,
        "articles_failed": 0,
        "failure_details": [],
        "outcomes": {},
        "error_message": None,
    }

    saved_by_source = {}
    retry_queue = []
    failure_details = []
    outcomes = {}

    def record_failure(source_name, article_url, stage, reason):
        """Mencatat kegagalan pemrosesan artikel."""

        if run is not None:
            run.articles_failed += 1

        failure_details.append({
            "source": source_name or "Sumber tidak diketahui",
            "url": article_url or "-",
            "stage": stage,
            "reason": str(reason)[:1000],
        })

        _record_collection_outcome(
            outcomes,
            "processing_failures",
        )

    def record_skip(category):
        _record_collection_outcome(outcomes, category)

    try:
        # --------------------------------------------------
        # 1. Membuat CollectionRun
        # --------------------------------------------------

        run = CollectionRun(
            date_from=datetime.combine(
                date_from,
                datetime_time.min,
            ),
            date_to=datetime.combine(
                date_to,
                datetime_time.max,
            ),
            status="running",
        )

        db.add(run)
        db.commit()
        run_persisted = True
        db.refresh(run)

        run_id = run.id

        # --------------------------------------------------
        # 2. Memilih sumber aktif
        # --------------------------------------------------

        source_query = db.query(MediaSource).filter(
            MediaSource.is_active.is_(True)
        )

        if source_ids is not None:
            normalized_source_ids = list(
                dict.fromkeys(int(item) for item in source_ids)
            )

            if not normalized_source_ids:
                sources = []
            else:
                sources = source_query.filter(
                    MediaSource.id.in_(normalized_source_ids)
                ).all()
        else:
            sources = source_query.all()

        run.sources_checked = len(sources)

        saved_by_source = {
            source.id: 0
            for source in sources
        }

        # --------------------------------------------------
        # 3. Pemrosesan sumber
        # --------------------------------------------------

        with httpx.Client(
            timeout=REQUEST_TIMEOUT,
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": USER_AGENT},
        ) as client:

            for source in sources:
                base_url = source.base_url.rstrip("/") + "/"

                operational_config = _source_operational_config(source)
                validation_config = _source_validation_config(source)

                collection_limits = _source_collection_limits(
                    operational_config
                )

                max_candidates_per_source = (
                    collection_limits["max_candidates"]
                )
                max_articles_per_source = (
                    collection_limits["max_articles"]
                )
                sitemap_candidate_limit = (
                    collection_limits["sitemap_candidates"]
                )

                rss_enabled = operational_config.get(
                    "rss_enabled",
                    True,
                )

                if not isinstance(rss_enabled, bool):
                    rss_enabled = True

                try:
                    robots = get_robots_parser(
                        client,
                        base_url,
                    )

                    candidates = []

                    # --------------------------------------
                    # 3A. Sitemap discovery
                    # --------------------------------------

                    sitemap_urls = discover_sitemaps(
                        client,
                        base_url,
                        robots,
                    )

                    sitemap_candidates = []

                    for sitemap_url in sitemap_urls:
                        remaining = (
                            None
                            if sitemap_candidate_limit is None
                            else sitemap_candidate_limit - len(sitemap_candidates)
                        )

                        if remaining is not None and remaining <= 0:
                            break

                        discovered = collect_sitemap_urls(
                            client,
                            sitemap_url,
                            base_url,
                            robots,
                            max_urls=remaining,
                            operational_config=operational_config,
                        )

                        sitemap_candidates.extend(discovered)

                    candidates.extend(sitemap_candidates)

                    # --------------------------------------
                    # 3B. RSS discovery
                    # --------------------------------------

                    rss_candidates = []

                    if rss_enabled:
                        rss_urls = discover_rss_urls(
                            client,
                            base_url,
                        )

                        rss_candidates = collect_rss_urls(
                            client,
                            rss_urls,
                            base_url,
                            robots,
                        )

                        candidates.extend(rss_candidates)

                    # --------------------------------------
                    # 3C. Homepage discovery
                    # --------------------------------------

                    # Homepage bukan lagi fallback eksklusif.
                    # Jika hasil validasi mendukung homepage discovery,
                    # kandidat homepage digabungkan dengan sitemap/RSS.
                    discovery_methods = validation_config.get(
                        "discovery_methods",
                        [],
                    )

                    if not isinstance(discovery_methods, list):
                        discovery_methods = []

                    homepage_enabled = bool(
                        validation_config.get("homepage_discovery")
                        or "homepage" in discovery_methods
                    )

                    homepage_candidates = []

                    if homepage_enabled:
                        homepage_candidates = collect_homepage_urls(
                            client,
                            base_url,
                            robots,
                            max_urls=max_candidates_per_source,
                            operational_config=operational_config,
                        )

                        candidates.extend(homepage_candidates)

                    # --------------------------------------
                    # 3D. Menggabungkan kandidat
                    # --------------------------------------

                    candidates = _merge_candidates(candidates)

                    run.articles_found += len(candidates)

                    # --------------------------------------
                    # 3E. Validasi URL dan robots.txt
                    # --------------------------------------

                    valid_candidates = []

                    for item in candidates:
                        candidate_url = item.get("url")

                        if not candidate_url:
                            record_skip("empty_candidate_url")
                            continue

                        if is_non_article_url(
                            candidate_url,
                            operational_config,
                        ):
                            record_skip("non_article_url")
                            continue

                        try:
                            _validate_candidate_url(
                                candidate_url,
                                base_url,
                            )

                        except Exception as exc:
                            record_skip("unsafe_or_invalid_url")

                            logger.info(
                                "Kandidat URL ditolak: %s | %s",
                                candidate_url,
                                exc,
                            )
                            continue

                        if not robots.can_fetch(
                            USER_AGENT,
                            candidate_url,
                        ):
                            record_skip("robots_disallowed")
                            continue

                        valid_candidates.append(item)

                    # --------------------------------------
                    # 3F. Prioritas kandidat berdasarkan tanggal
                    # --------------------------------------

                    # Prioritas pertama: RSS published yang berada
                    # dalam rentang tanggal.
                    #
                    # Prioritas kedua: tanggal publikasi tidak diketahui,
                    # termasuk kandidat sitemap dan homepage.
                    #
                    # Prioritas ketiga: RSS published di luar rentang.
                    #
                    # Kandidat di luar rentang tetap dipertahankan karena
                    # tanggal metadata halaman dapat berbeda dari RSS.
                    valid_candidates.sort(
                        key=lambda item: (
                            _candidate_priority(
                                item,
                                run.date_from,
                                run.date_to,
                            ),
                            -_candidate_sort_date(item).timestamp()
                            if _candidate_sort_date(item) != datetime.min
                            else 0,
                        )
                    )

                    # --------------------------------------
                    # 3G. Memeriksa kandidat yang sudah tersimpan
                    # --------------------------------------

                    candidates_to_process = []
                    seen_candidate_urls = set()

                    for item in valid_candidates:
                        canonical_url = normalize_url(item["url"])

                        if canonical_url in seen_candidate_urls:
                            continue

                        seen_candidate_urls.add(canonical_url)

                        existing = db.query(NewsArticle).filter(
                            NewsArticle.source_id == source.id,
                            NewsArticle.canonical_url == canonical_url,
                        ).first()

                        if existing:
                            run.duplicates_skipped += 1
                            record_skip("canonical_url_duplicate")
                            continue

                        candidates_to_process.append(item)

                        if (
                            len(candidates_to_process)
                            >= max_candidates_per_source
                        ):
                            break

                    logger.info(
                        (
                            "SELEKSI sumber=%s | total=%s | valid=%s | "
                            "sitemap=%s | rss=%s | homepage=%s | "
                            "diproses=%s | batas=%s"
                        ),
                        source.name,
                        len(candidates),
                        len(valid_candidates),
                        len(sitemap_candidates),
                        len(rss_candidates),
                        len(homepage_candidates),
                        len(candidates_to_process),
                        max_candidates_per_source,
                    )

                    # --------------------------------------
                    # 3H. Memproses artikel
                    # --------------------------------------

                    for item in candidates_to_process:
                        if (
                            saved_by_source[source.id]
                            >= max_articles_per_source
                        ):
                            record_skip("article_quota_reached")
                            break

                        article_url = item["url"]
                        canonical_url = normalize_url(article_url)

                        try:
                            time.sleep(REQUEST_DELAY)

                            article = extract_article(
                                client,
                                article_url,
                            )

                            if not article:
                                record_failure(
                                    source.name,
                                    article_url,
                                    "Ekstraksi artikel",
                                    "Konten artikel tidak berhasil diekstrak.",
                                )
                                continue

                            # Metadata halaman tetap menjadi prioritas.
                            published_at = article.get("published_at")

                            # RSS published hanya sebagai cadangan.
                            if (
                                not published_at
                                and item.get("date_source") == "rss_published"
                            ):
                                published_at = item.get("date")

                            if not published_at:
                                record_skip("missing_publication_date")

                                record_failure(
                                    source.name,
                                    article_url,
                                    "Validasi tanggal",
                                    (
                                        "Tanggal publikasi tidak ditemukan "
                                        "pada halaman maupun RSS."
                                    ),
                                )
                                continue

                            if not is_date_in_range(
                                published_at,
                                run.date_from,
                                run.date_to,
                            ):
                                record_skip("out_of_date_range")

                                logger.info(
                                    (
                                        "Artikel dilewati: tanggal di luar "
                                        "rentang | tanggal=%s | url=%s"
                                    ),
                                    published_at,
                                    article_url,
                                )
                                continue

                            title = (
                                article.get("title")
                                or item.get("title")
                            )

                            if not title:
                                record_failure(
                                    source.name,
                                    article_url,
                                    "Validasi judul",
                                    "Judul artikel tidak ditemukan.",
                                )
                                continue

                            content = article.get("content")

                            if not content or not content.strip():
                                record_failure(
                                    source.name,
                                    article_url,
                                    "Validasi konten",
                                    (
                                        "Isi artikel kosong atau tidak "
                                        "berhasil diekstrak."
                                    ),
                                )
                                continue

                            content = content.strip()
                            content_hash = generate_content_hash(content)

                            existing_content = find_existing_content(
                                db,
                                source.id,
                                content_hash,
                            )

                            if existing_content:
                                run.duplicates_skipped += 1
                                record_skip("content_hash_duplicate")

                                logger.info(
                                    (
                                        "Konten identik sudah tersimpan "
                                        "| sumber=%s | url=%s"
                                    ),
                                    source.name,
                                    article_url,
                                )
                                continue

                            new_article = NewsArticle(
                                source_id=source.id,
                                url=article_url,
                                canonical_url=canonical_url,
                                title=title.strip(),
                                content=content,
                                summary=article.get("description"),
                                author=article.get("author"),
                                published_at=published_at,
                                content_hash=content_hash,
                                status="collected",
                                extra_metadata=_article_extra_metadata(),
                            )

                            db.add(new_article)
                            db.commit()

                            run.articles_saved += 1
                            saved_by_source[source.id] += 1

                        except (
                            httpx.TransportError,
                            httpx.TimeoutException,
                        ) as exc:
                            db.rollback()

                            retry_queue.append({
                                "source_id": source.id,
                                "article_url": article_url,
                                "canonical_url": canonical_url,
                                "item": item,
                            })

                            _record_collection_outcome(
                                outcomes,
                                "queued_for_retry",
                            )

                            logger.warning(
                                (
                                    "Artikel masuk antrean retry tertunda: "
                                    "%s | %s"
                                ),
                                article_url,
                                exc,
                            )

                        except IntegrityError as exc:
                            db.rollback()

                            if (
                                is_canonical_url_integrity_error(exc)
                                or is_content_hash_integrity_error(exc)
                            ):
                                run.duplicates_skipped += 1
                                record_skip("database_duplicate_conflict")

                                logger.info(
                                    (
                                        "Konflik deduplikasi saat penyimpanan "
                                        "| sumber=%s | url=%s"
                                    ),
                                    source.name,
                                    article_url,
                                )

                            else:
                                record_failure(
                                    source.name,
                                    article_url,
                                    "Integritas database",
                                    exc,
                                )

                                logger.exception(
                                    "IntegrityError saat menyimpan artikel %s",
                                    article_url,
                                )

                        except Exception as exc:
                            db.rollback()

                            record_failure(
                                source.name,
                                article_url,
                                "Pemrosesan artikel",
                                exc,
                            )

                            logger.exception(
                                "Gagal memproses artikel %s: %s",
                                article_url,
                                exc,
                            )

                except Exception as exc:
                    db.rollback()

                    record_failure(
                        source.name,
                        source.base_url,
                        "Pemrosesan sumber",
                        exc,
                    )

                    logger.exception(
                        "Gagal memproses sumber %s: %s",
                        source.name,
                        exc,
                    )

        # --------------------------------------------------
        # 4. Retry setelah seluruh sumber selesai diproses
        # --------------------------------------------------

        if retry_queue:
            logger.info(
                "Memulai retry tertunda untuk %s artikel",
                len(retry_queue),
            )

            time.sleep(10)

            with httpx.Client(
                timeout=REQUEST_TIMEOUT,
                follow_redirects=False,
                trust_env=False,
                headers={"User-Agent": USER_AGENT},
            ) as retry_client:

                for retry_item in retry_queue:
                    source = None

                    article_url = retry_item["article_url"]
                    canonical_url = retry_item["canonical_url"]
                    item = retry_item["item"]

                    try:
                        source = db.query(MediaSource).filter(
                            MediaSource.id == retry_item["source_id"]
                        ).first()

                        if not source:
                            record_failure(
                                f"ID sumber {retry_item['source_id']}",
                                article_url,
                                "Retry",
                                "Data sumber media tidak ditemukan.",
                            )
                            continue

                        operational_config = _source_operational_config(
                            source
                        )

                        collection_limits = _source_collection_limits(
                            operational_config
                        )

                        max_articles_per_source = (
                            collection_limits["max_articles"]
                        )

                        # Periksa ulang kuota sumber.
                        if (
                            saved_by_source.get(source.id, 0)
                            >= max_articles_per_source
                        ):
                            record_skip("retry_skipped_article_quota")
                            continue

                        base_url = source.base_url.rstrip("/") + "/"

                        # Validasi URL kembali sebelum retry.
                        try:
                            _validate_candidate_url(
                                article_url,
                                base_url,
                            )

                        except Exception as exc:
                            record_skip("retry_unsafe_or_invalid_url")

                            logger.warning(
                                "Retry ditolak karena URL tidak valid: %s | %s",
                                article_url,
                                exc,
                            )
                            continue

                        if is_non_article_url(
                            article_url,
                            operational_config,
                        ):
                            record_skip("retry_non_article_url")
                            continue

                        # Periksa robots.txt kembali.
                        robots = get_robots_parser(
                            retry_client,
                            base_url,
                        )

                        if not robots.can_fetch(
                            USER_AGENT,
                            article_url,
                        ):
                            record_skip("retry_robots_disallowed")
                            continue

                        # Periksa canonical URL kembali.
                        existing = db.query(NewsArticle).filter(
                            NewsArticle.source_id == source.id,
                            NewsArticle.canonical_url == canonical_url,
                        ).first()

                        if existing:
                            run.duplicates_skipped += 1
                            record_skip("retry_canonical_duplicate")
                            continue

                        time.sleep(REQUEST_DELAY)

                        article = extract_article(
                            retry_client,
                            article_url,
                            max_attempts=1,
                        )

                        if not article:
                            record_failure(
                                source.name,
                                article_url,
                                "Ekstraksi artikel saat retry",
                                "Konten artikel tidak berhasil diekstrak.",
                            )
                            continue

                        published_at = article.get("published_at")

                        if (
                            not published_at
                            and item.get("date_source") == "rss_published"
                        ):
                            published_at = item.get("date")

                        if not published_at:
                            record_skip("retry_missing_publication_date")

                            record_failure(
                                source.name,
                                article_url,
                                "Validasi tanggal saat retry",
                                (
                                    "Tanggal publikasi tidak ditemukan "
                                    "pada halaman maupun RSS."
                                ),
                            )
                            continue

                        if not is_date_in_range(
                            published_at,
                            run.date_from,
                            run.date_to,
                        ):
                            record_skip("retry_out_of_date_range")
                            continue

                        title = (
                            article.get("title")
                            or item.get("title")
                        )

                        if not title:
                            record_failure(
                                source.name,
                                article_url,
                                "Validasi judul saat retry",
                                "Judul artikel tidak ditemukan.",
                            )
                            continue

                        content = article.get("content")

                        if not content or not content.strip():
                            record_failure(
                                source.name,
                                article_url,
                                "Validasi konten saat retry",
                                (
                                    "Isi artikel kosong atau tidak "
                                    "berhasil diekstrak."
                                ),
                            )
                            continue

                        content = content.strip()
                        content_hash = generate_content_hash(content)

                        existing_content = find_existing_content(
                            db,
                            source.id,
                            content_hash,
                        )

                        if existing_content:
                            run.duplicates_skipped += 1
                            record_skip("retry_content_hash_duplicate")
                            continue

                        new_article = NewsArticle(
                            source_id=source.id,
                            url=article_url,
                            canonical_url=canonical_url,
                            title=title.strip(),
                            content=content,
                            summary=article.get("description"),
                            author=article.get("author"),
                            published_at=published_at,
                            content_hash=content_hash,
                            status="collected",
                            extra_metadata=_article_extra_metadata(),
                        )

                        db.add(new_article)
                        db.commit()

                        run.articles_saved += 1
                        saved_by_source[source.id] += 1

                        _record_collection_outcome(
                            outcomes,
                            "retry_saved",
                        )

                        logger.info(
                            "Retry berhasil menyimpan artikel: %s",
                            article_url,
                        )

                    except IntegrityError as exc:
                        db.rollback()

                        if (
                            is_canonical_url_integrity_error(exc)
                            or is_content_hash_integrity_error(exc)
                        ):
                            run.duplicates_skipped += 1
                            record_skip("retry_database_duplicate_conflict")

                        else:
                            record_failure(
                                (
                                    source.name
                                    if source
                                    else f"ID sumber {retry_item['source_id']}"
                                ),
                                article_url,
                                "Integritas database saat retry",
                                exc,
                            )

                            logger.exception(
                                "IntegrityError saat retry artikel %s",
                                article_url,
                            )

                    except Exception as exc:
                        db.rollback()

                        record_failure(
                            (
                                source.name
                                if source
                                else f"ID sumber {retry_item['source_id']}"
                            ),
                            article_url,
                            "Pemrosesan retry",
                            exc,
                        )

                        logger.exception(
                            "Retry tertunda gagal untuk %s: %s",
                            article_url,
                            exc,
                        )

        # --------------------------------------------------
        # 5. Menyelesaikan proses
        # --------------------------------------------------

        run.status = "completed"

    except Exception as exc:
        db.rollback()

        if run is not None and run_persisted:
            run.status = "failed"
            run.error_message = str(exc)[:2000]

        else:
            result["error_message"] = (
                f"Gagal membuat CollectionRun: {exc}"
            )
            run = None

        logger.exception("Proses pengumpulan gagal")

    # ------------------------------------------------------
    # 6. Menyimpan hasil akhir dan menutup database
    # ------------------------------------------------------

    finally:
        try:
            if run is not None:
                try:
                    run.finished_at = datetime.now(timezone.utc)

                    # Snapshot sebelum commit agar hasil tetap tersedia
                    # walaupun commit akhir mengalami kegagalan.
                    result = {
                        "run_id": run.id,
                        "status": run.status,
                        "sources_checked": run.sources_checked,
                        "articles_found": run.articles_found,
                        "articles_saved": run.articles_saved,
                        "duplicates_skipped": run.duplicates_skipped,
                        "articles_failed": run.articles_failed,
                        "failure_details": failure_details,
                        "outcomes": dict(outcomes),
                        "error_message": run.error_message,
                    }

                    db.commit()

                except Exception as exc:
                    db.rollback()

                    result["status"] = "failed"
                    result["error_message"] = (
                        "Gagal menyimpan hasil akhir CollectionRun: "
                        f"{exc}"
                    )

                    logger.exception(
                        "Gagal menyimpan hasil akhir CollectionRun"
                    )

                    # Pemulihan menggunakan sesi baru.
                    if run_id is not None:
                        recovered = _persist_failed_collection_run(
                            run_id,
                            result["error_message"],
                            primary_db=db,
                        )

                        result["recovery_attempted"] = True
                        result["recovery_succeeded"] = recovered

        finally:
            db.close()

    return result
