"""
database.py — Dual-mode database layer for DaalCheck.
Uses Supabase Postgres (via Supabase REST Data API over HTTPS) when SUPABASE_URL
and SUPABASE_SECRET_KEY are configured in .env, and falls back to local SQLite otherwise.
"""

import json
import os
import re
import sqlite3
from datetime import date, datetime, timedelta

import httpx

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_IS_SERVERLESS = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
DEFAULT_DB_PATH = (
    "/tmp/daalcheck.db" if _IS_SERVERLESS else os.path.join(BASE_DIR, "daalcheck.db")
)
ENV_PATH = os.path.join(BASE_DIR, ".env")
STORAGE_BUCKET = os.environ.get("SUPABASE_STORAGE_BUCKET", "batch-images")
_BUCKET_READY = False


def _load_dotenv_file():
    """Read key=value pairs from .env into os.environ if not already set."""
    if not os.path.isfile(ENV_PATH):
        return
    with open(ENV_PATH, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


_load_dotenv_file()


def _supabase_config():
    """Return (url, secret_key) if Supabase is configured, else (None, None)."""
    url = (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/")
    key = (
        os.environ.get("SUPABASE_SECRET_KEY")
        or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
        or ""
    ).strip()
    if url and key and not key.startswith("YOUR_"):
        return url, key
    return None, None


def get_backend_name():
    """Return active database backend name ('supabase' or 'sqlite')."""
    url, key = _supabase_config()
    return "supabase" if (url and key) else "sqlite"


def _supabase_headers(key, extra=None):
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    if extra:
        headers.update(extra)
    return headers


def _normalize_batch_row(row):
    """Normalize a row from either SQLite or Supabase into one consistent dict shape."""
    if row is None:
        return None
    item = dict(row)
    if isinstance(item.get("counts"), str):
        item["counts"] = json.loads(item["counts"]) if item["counts"] else {}
    elif item.get("counts") is None:
        item["counts"] = {}

    if isinstance(item.get("boxes"), str):
        item["boxes"] = json.loads(item["boxes"]) if item["boxes"] else []
    elif item.get("boxes") is None:
        item["boxes"] = []

    if isinstance(item.get("classifier_scores"), str):
        item["classifier_scores"] = (
            json.loads(item["classifier_scores"]) if item["classifier_scores"] else {}
        )
    elif item.get("classifier_scores") is None:
        item["classifier_scores"] = {}

    item["score"] = int(item["score"])
    item["total"] = int(item["total"])
    item["width"] = int(item["width"])
    item["height"] = int(item["height"])
    item["defect_pct"] = max(0, 100 - item["score"])
    return item


# ---------------------------------------------------------------------------
# SQLite helpers (local fallback and unit testing)
# ---------------------------------------------------------------------------

def get_connection(db_path=None):
    """Open a SQLite connection with dictionary-like row access."""
    path = db_path or DEFAULT_DB_PATH
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path=None):
    """Ensure local SQLite table exists (no-op when using Supabase except local fallback)."""
    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                supplier TEXT NOT NULL,
                batch_number TEXT NOT NULL,
                weight REAL,
                inspection_date TEXT NOT NULL,
                score INTEGER NOT NULL,
                grade TEXT NOT NULL,
                total INTEGER NOT NULL,
                counts TEXT NOT NULL,
                boxes TEXT NOT NULL,
                classifier_scores TEXT NOT NULL DEFAULT '{}',
                image_path TEXT NOT NULL,
                width INTEGER NOT NULL,
                height INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        try:
            conn.execute(
                "ALTER TABLE batches ADD COLUMN classifier_scores TEXT NOT NULL DEFAULT '{}'"
            )
        except sqlite3.OperationalError:
            pass
        conn.commit()


def _period_cutoff(period):
    today = date.today()
    if period == "30d":
        return (today - timedelta(days=30)).isoformat()
    if period == "90d":
        return (today - timedelta(days=90)).isoformat()
    if period == "year":
        return f"{today.year}-01-01"
    return None


def _build_filter_sql(search="", grade="all", supplier="all", period="all"):
    clauses = []
    params = []

    if search and search.strip():
        term = f"%{search.strip()}%"
        clauses.append("(batch_number LIKE ? OR supplier LIKE ?)")
        params.extend([term, term])

    if grade and grade != "all":
        clauses.append("grade = ?")
        params.append(grade)

    if supplier and supplier != "all":
        clauses.append("supplier = ?")
        params.append(supplier)

    cutoff = _period_cutoff(period)
    if cutoff:
        clauses.append("inspection_date >= ?")
        params.append(cutoff)

    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where_sql, params


# ---------------------------------------------------------------------------
# Supabase PostgREST helpers
# ---------------------------------------------------------------------------

def _sb_filter_params(search="", grade="all", supplier="all", period="all"):
    params = []
    if grade and grade != "all":
        params.append(("grade", f"eq.{grade}"))
    if supplier and supplier != "all":
        params.append(("supplier", f"eq.{supplier}"))
    cutoff = _period_cutoff(period)
    if cutoff:
        params.append(("inspection_date", f"gte.{cutoff}"))
    if search and search.strip():
        # Strip characters that break PostgREST or() syntax
        cleaned = re.sub(r"[(),*]", " ", search.strip()).strip()
        if cleaned:
            params.append(("or", f"(batch_number.ilike.*{cleaned}*,supplier.ilike.*{cleaned}*)"))
    return params


def _parse_content_range_total(header_val, fallback_len):
    if not header_val or "/" not in header_val:
        return fallback_len
    total_str = header_val.split("/", 1)[1].strip()
    if total_str == "*":
        return fallback_len
    try:
        return int(total_str)
    except ValueError:
        return fallback_len


# ---------------------------------------------------------------------------
# Public CRUD & Analytics API (auto-routes to Supabase or SQLite)
# ---------------------------------------------------------------------------

def insert_batch(data, db_path=None):
    """Insert a new inspection batch and return its auto-generated id."""
    url, key = _supabase_config()
    if url and key and db_path is None:
        payload = {
            "supplier": data["supplier"],
            "batch_number": data["batch_number"],
            "weight": data.get("weight"),
            "inspection_date": data["inspection_date"],
            "score": int(data["score"]),
            "grade": data["grade"],
            "total": int(data["total"]),
            "counts": data["counts"],
            "boxes": data["boxes"],
            "classifier_scores": data.get("classifier_scores") or {},
            "image_path": data["image_path"],
            "width": int(data["width"]),
            "height": int(data["height"]),
        }
        resp = httpx.post(
            f"{url}/rest/v1/batches",
            headers=_supabase_headers(key, {"Prefer": "return=representation"}),
            json=payload,
            timeout=15.0,
        )
        resp.raise_for_status()
        rows = resp.json()
        return int(rows[0]["id"])

    created_at = datetime.now().isoformat(timespec="seconds")
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO batches (
                supplier, batch_number, weight, inspection_date,
                score, grade, total, counts, boxes, classifier_scores,
                image_path, width, height, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["supplier"],
                data["batch_number"],
                data.get("weight"),
                data["inspection_date"],
                int(data["score"]),
                data["grade"],
                int(data["total"]),
                json.dumps(data["counts"]),
                json.dumps(data["boxes"]),
                json.dumps(data.get("classifier_scores") or {}),
                data["image_path"],
                int(data["width"]),
                int(data["height"]),
                created_at,
            ),
        )
        conn.commit()
        return cursor.lastrowid


def get_batch(batch_id, db_path=None):
    """Fetch a single batch by id, or return None if not found."""
    url, key = _supabase_config()
    if url and key and db_path is None:
        resp = httpx.get(
            f"{url}/rest/v1/batches",
            headers=_supabase_headers(key),
            params=[("id", f"eq.{int(batch_id)}"), ("select", "*")],
            timeout=15.0,
        )
        resp.raise_for_status()
        rows = resp.json()
        return _normalize_batch_row(rows[0]) if rows else None

    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM batches WHERE id = ?", (batch_id,)).fetchone()
        return _normalize_batch_row(row)


def list_suppliers(db_path=None):
    """Return sorted distinct supplier names saved in the database."""
    url, key = _supabase_config()
    if url and key and db_path is None:
        resp = httpx.get(
            f"{url}/rest/v1/batches",
            headers=_supabase_headers(key),
            params=[("select", "supplier"), ("supplier", "neq.")],
            timeout=15.0,
        )
        resp.raise_for_status()
        names = {r["supplier"] for r in resp.json() if r.get("supplier")}
        return sorted(names)

    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT DISTINCT supplier FROM batches WHERE supplier != '' ORDER BY supplier ASC"
        ).fetchall()
        return [r["supplier"] for r in rows]


def list_batches(
    search="",
    grade="all",
    supplier="all",
    period="all",
    page=1,
    per_page=10,
    db_path=None,
):
    """Return a paginated list of batches matching the given filters."""
    page = max(1, int(page))
    per_page = max(1, min(100, int(per_page)))
    offset = (page - 1) * per_page

    url, key = _supabase_config()
    if url and key and db_path is None:
        params = [
            ("select", "*"),
            ("order", "inspection_date.desc,id.desc"),
            ("limit", str(per_page)),
            ("offset", str(offset)),
        ] + _sb_filter_params(search, grade, supplier, period)

        resp = httpx.get(
            f"{url}/rest/v1/batches",
            headers=_supabase_headers(key, {"Prefer": "count=exact"}),
            params=params,
            timeout=15.0,
        )
        resp.raise_for_status()
        items = [_normalize_batch_row(r) for r in resp.json()]
        total = _parse_content_range_total(resp.headers.get("content-range"), len(items))
        total_pages = max(1, (total + per_page - 1) // per_page)
        return {
            "items": items,
            "total": total,
            "page": page,
            "per_page": per_page,
            "total_pages": total_pages,
            "suppliers": list_suppliers(),
        }

    where_sql, params = _build_filter_sql(search, grade, supplier, period)
    with get_connection(db_path) as conn:
        total_row = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM batches {where_sql}",
            params,
        ).fetchone()
        total = int(total_row["cnt"]) if total_row else 0

        rows = conn.execute(
            f"""
            SELECT * FROM batches
            {where_sql}
            ORDER BY inspection_date DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            params + [per_page, offset],
        ).fetchall()

    items = [_normalize_batch_row(r) for r in rows]
    total_pages = max(1, (total + per_page - 1) // per_page)
    return {
        "items": items,
        "total": total,
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
        "suppliers": list_suppliers(db_path=db_path),
    }


def list_all_filtered_batches(
    search="",
    grade="all",
    supplier="all",
    period="all",
    db_path=None,
):
    """Return all matching batches (unpaginated) for CSV export."""
    url, key = _supabase_config()
    if url and key and db_path is None:
        params = [
            ("select", "*"),
            ("order", "inspection_date.desc,id.desc"),
        ] + _sb_filter_params(search, grade, supplier, period)
        resp = httpx.get(
            f"{url}/rest/v1/batches",
            headers=_supabase_headers(key),
            params=params,
            timeout=15.0,
        )
        resp.raise_for_status()
        return [_normalize_batch_row(r) for r in resp.json()]

    where_sql, params = _build_filter_sql(search, grade, supplier, period)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM batches
            {where_sql}
            ORDER BY inspection_date DESC, id DESC
            """,
            params,
        ).fetchall()
    return [_normalize_batch_row(r) for r in rows]


def _compute_stats_from_batches(batches, all_supplier_rows, suppliers_list):
    """Shared analytics calculation used identically by Supabase and SQLite backends."""
    total_batches = len(batches)
    if total_batches == 0:
        return {
            "total_batches": 0,
            "avg_score": None,
            "premium_count": 0,
            "standard_count": 0,
            "low_count": 0,
            "premium_pct": 0.0,
            "standard_pct": 0.0,
            "low_pct": 0.0,
            "adulteration": "Not tested",
            "trend": [],
            "suppliers": [],
            "top_defects": [],
            "repeat_alerts": [],
            "suppliers_list": suppliers_list,
        }

    avg_score = round(sum(b["score"] for b in batches) / total_batches, 1)
    premium_count = sum(1 for b in batches if b["grade"] == "Premium")
    standard_count = sum(1 for b in batches if b["grade"] == "Standard")
    low_count = sum(1 for b in batches if b["grade"] == "Low")

    premium_pct = round((premium_count / total_batches) * 100, 1)
    standard_pct = round((standard_count / total_batches) * 100, 1)
    low_pct = round((low_count / total_batches) * 100, 1)

    by_date = {}
    for b in batches:
        d = b["inspection_date"]
        by_date.setdefault(d, []).append(b["score"])

    trend = []
    for d in sorted(by_date.keys())[-10:]:
        scores = by_date[d]
        trend.append(
            {
                "date": d,
                "avg_score": round(sum(scores) / len(scores), 1),
                "count": len(scores),
            }
        )

    by_supplier = {}
    for b in batches:
        sup = b["supplier"] or "Unspecified"
        by_supplier.setdefault(sup, []).append(b)

    supplier_rows = []
    for sup, items in by_supplier.items():
        sup_avg_score = round(sum(i["score"] for i in items) / len(items), 1)
        sup_avg_defect = round(sum(i["defect_pct"] for i in items) / len(items), 1)
        high_defect_count = sum(1 for i in items if i["defect_pct"] > 20)
        supplier_rows.append(
            {
                "supplier": sup,
                "batch_count": len(items),
                "avg_score": sup_avg_score,
                "avg_defect_pct": sup_avg_defect,
                "repeat_issues": high_defect_count,
            }
        )
    supplier_rows.sort(key=lambda x: x["avg_score"], reverse=True)

    total_grains_all = sum(b["total"] for b in batches)
    defect_totals = {}
    for b in batches:
        for cls_name, cnt in b["counts"].items():
            if cls_name.strip().lower().startswith("good"):
                continue
            defect_totals[cls_name] = defect_totals.get(cls_name, 0) + int(cnt)

    top_defects = []
    if total_grains_all > 0:
        for cls_name, cnt in sorted(
            defect_totals.items(), key=lambda kv: kv[1], reverse=True
        ):
            if cnt > 0:
                top_defects.append(
                    {
                        "name": cls_name,
                        "count": cnt,
                        "pct": round((cnt / total_grains_all) * 100, 1),
                    }
                )

    # Repeat issue alert: trigger ONLY if a supplier's last 3 batches each have > 20% defects
    grouped_recent = {}
    for r in all_supplier_rows:
        sup = r["supplier"]
        if not sup or sup == "Unspecified":
            continue
        grouped_recent.setdefault(sup, [])
        if len(grouped_recent[sup]) < 3:
            grouped_recent[sup].append(r)

    repeat_alerts = []
    for sup, last_three in grouped_recent.items():
        if len(last_three) == 3 and all((100 - int(x["score"])) > 20 for x in last_three):
            defects = [100 - int(x["score"]) for x in last_three]
            repeat_alerts.append(
                {
                    "supplier": sup,
                    "batch_numbers": [x["batch_number"] for x in last_three],
                    "defects": defects,
                    "message": (
                        f"Last 3 batches ({', '.join(x['batch_number'] for x in last_three)}) "
                        f"each exceeded 20% defects ({', '.join(f'{d}%' for d in defects)})."
                    ),
                }
            )

    return {
        "total_batches": total_batches,
        "avg_score": avg_score,
        "premium_count": premium_count,
        "standard_count": standard_count,
        "low_count": low_count,
        "premium_pct": premium_pct,
        "standard_pct": standard_pct,
        "low_pct": low_pct,
        "adulteration": "Not tested",
        "trend": trend,
        "suppliers": supplier_rows,
        "top_defects": top_defects,
        "repeat_alerts": repeat_alerts,
        "suppliers_list": suppliers_list,
    }


def get_stats(supplier="all", period="30d", db_path=None):
    """Compute real dashboard KPIs, charts, supplier comparison, and repeat-issue alerts."""
    url, key = _supabase_config()
    if url and key and db_path is None:
        params = [
            ("select", "*"),
            ("order", "inspection_date.asc,id.asc"),
        ] + _sb_filter_params(supplier=supplier, period=period)
        resp = httpx.get(
            f"{url}/rest/v1/batches",
            headers=_supabase_headers(key),
            params=params,
            timeout=15.0,
        )
        resp.raise_for_status()
        batches = [_normalize_batch_row(r) for r in resp.json()]

        alert_params = [
            ("select", "supplier,batch_number,score,inspection_date,id"),
            ("order", "inspection_date.desc,id.desc"),
        ]
        if supplier and supplier != "all":
            alert_params.append(("supplier", f"eq.{supplier}"))
        alert_resp = httpx.get(
            f"{url}/rest/v1/batches",
            headers=_supabase_headers(key),
            params=alert_params,
            timeout=15.0,
        )
        alert_resp.raise_for_status()
        all_supplier_rows = alert_resp.json()
        return _compute_stats_from_batches(batches, all_supplier_rows, list_suppliers())

    where_sql, params = _build_filter_sql(
        search="", grade="all", supplier=supplier, period=period
    )
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT * FROM batches
            {where_sql}
            ORDER BY inspection_date ASC, id ASC
            """,
            params,
        ).fetchall()

        alert_where = "WHERE supplier = ?" if (supplier and supplier != "all") else ""
        alert_params = [supplier] if (supplier and supplier != "all") else []
        all_supplier_rows = conn.execute(
            f"""
            SELECT supplier, batch_number, score, inspection_date, id
            FROM batches
            {alert_where}
            ORDER BY inspection_date DESC, id DESC
            """,
            alert_params,
        ).fetchall()

    batches = [_normalize_batch_row(r) for r in rows]
    return _compute_stats_from_batches(
        batches,
        [dict(r) for r in all_supplier_rows],
        list_suppliers(db_path=db_path),
    )


# ---------------------------------------------------------------------------
# Supabase Storage helpers (persistent batch image storage across cold starts)
# ---------------------------------------------------------------------------

def _ensure_storage_bucket(url, key):
    """Create the Supabase Storage bucket once if it does not already exist."""
    global _BUCKET_READY
    if _BUCKET_READY:
        return True
    try:
        resp = httpx.post(
            f"{url}/storage/v1/bucket",
            headers=_supabase_headers(key),
            json={"id": STORAGE_BUCKET, "name": STORAGE_BUCKET, "public": True},
            timeout=10.0,
        )
        if resp.status_code in (200, 201, 409):
            _BUCKET_READY = True
            return True
    except Exception:
        return False
    return False


def upload_image_bytes(filename, data, content_type="image/jpeg"):
    """Upload batch image bytes to Supabase Storage when Supabase is configured."""
    url, key = _supabase_config()
    if not (url and key) or not filename or not data:
        return False
    safe_name = os.path.basename(filename)
    _ensure_storage_bucket(url, key)
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": content_type,
        "x-upsert": "true",
    }
    try:
        resp = httpx.post(
            f"{url}/storage/v1/object/{STORAGE_BUCKET}/{safe_name}",
            headers=headers,
            content=data,
            timeout=20.0,
        )
        return resp.status_code in (200, 201)
    except Exception:
        return False


def download_image_bytes(filename):
    """Fetch batch image bytes from Supabase Storage when missing from local disk."""
    url, key = _supabase_config()
    if not (url and key) or not filename:
        return None
    safe_name = os.path.basename(filename)
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
    }
    try:
        resp = httpx.get(
            f"{url}/storage/v1/object/{STORAGE_BUCKET}/{safe_name}",
            headers=headers,
            timeout=15.0,
        )
        if resp.status_code == 200:
            return resp.content
    except Exception:
        return None
    return None
