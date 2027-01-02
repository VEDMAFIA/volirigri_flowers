import sqlite3
from datetime import datetime, timezone

from flask import current_app, g, url_for

SCHEMA = """
CREATE TABLE IF NOT EXISTS varieties (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    in_stock INTEGER NOT NULL DEFAULT 1 CHECK (in_stock IN (0, 1)),
    catalog_number TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS photos (
    id TEXT PRIMARY KEY,
    variety_id INTEGER NOT NULL REFERENCES varieties(id) ON DELETE CASCADE,
    large_path TEXT NOT NULL,
    card_path TEXT NOT NULL,
    thumb_path TEXT NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_photos_variety_position ON photos(variety_id, position);
CREATE INDEX IF NOT EXISTS idx_varieties_name ON varieties(name COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DEFAULT_SETTINGS = {
    "site_name": "volirigri_flowers",
    "telegram_url": "https://t.me/ivolga2807",
    "whatsapp_url": "https://wa.me/79054751848",
    "instagram_url": "https://www.instagram.com/volirigri_flowers",
    "max_url": "https://max.ru/u/f9LHodD0cOJ0pltWjpQsnpIJ3C5Js5eu5yBKWy-vOmfiyMXvqL5_n6oMbPc",
    "content_version": "1",
    "admin_password_hash": "",
    "seed_completed": "0",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_error=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app) -> None:
    app.config["DATABASE"].parent.mkdir(parents=True, exist_ok=True)
    conn = connect(app.config["DATABASE"])
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(varieties)").fetchall()}
        if "catalog_number" not in columns:
            conn.execute("ALTER TABLE varieties ADD COLUMN catalog_number TEXT NOT NULL DEFAULT ''")
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value))
        conn.commit()
    finally:
        conn.close()


def get_setting(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)),
    )


def bump_content_version(conn: sqlite3.Connection) -> int:
    version = int(get_setting(conn, "content_version", "1")) + 1
    set_setting(conn, "content_version", str(version))
    return version


def public_settings(conn: sqlite3.Connection) -> dict:
    return {key: get_setting(conn, key, DEFAULT_SETTINGS[key]) for key in (
        "site_name", "telegram_url", "whatsapp_url", "instagram_url", "max_url"
    )}


def content_version(conn: sqlite3.Connection) -> int:
    return int(get_setting(conn, "content_version", "1"))


def photo_to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "large": url_for("public.uploaded_file", filename=row["large_path"]),
        "card": url_for("public.uploaded_file", filename=row["card_path"]),
        "thumb": url_for("public.uploaded_file", filename=row["thumb_path"]),
        "width": row["width"],
        "height": row["height"],
    }


def variety_to_dict(conn: sqlite3.Connection, row: sqlite3.Row, *, with_photos: bool = False) -> dict:
    if with_photos:
        photo_rows = conn.execute(
            "SELECT * FROM photos WHERE variety_id = ? ORDER BY position ASC, created_at ASC",
            (row["id"],),
        ).fetchall()
        photos = [photo_to_dict(p) for p in photo_rows]
        cover = photos[0] if photos else None
        photo_count = len(photos)
    else:
        cover_row = conn.execute(
            "SELECT * FROM photos WHERE variety_id = ? ORDER BY position ASC, created_at ASC LIMIT 1",
            (row["id"],),
        ).fetchone()
        cover = photo_to_dict(cover_row) if cover_row else None
        photo_count = conn.execute(
            "SELECT COUNT(*) AS c FROM photos WHERE variety_id = ?", (row["id"],)
        ).fetchone()["c"]
        photos = None

    catalog_number = row["catalog_number"] if "catalog_number" in row.keys() else ""
    show_number = bool(
        catalog_number
        and catalog_number != row["name"]
        and row["name"].strip("()") != catalog_number
    )
    result = {
        "id": row["id"],
        "name": row["name"],
        "slug": row["slug"],
        "description": row["description"],
        "in_stock": bool(row["in_stock"]),
        "catalog_number": catalog_number,
        "show_number": show_number,
        "cover": cover,
        "photo_count": photo_count,
        "updated_at": row["updated_at"],
        "url": url_for("public.variety_page", slug=row["slug"]),
    }
    if with_photos:
        result["photos"] = photos
    return result


def list_varieties(conn: sqlite3.Connection, *, q: str = "", only_in_stock: bool = False,
                   with_photos: bool = False, group_by: str = "name") -> list[dict]:
    clauses = []
    params = []
    if only_in_stock:
        clauses.append("in_stock = 1")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(f"SELECT * FROM varieties {where}", params).fetchall()
    needle = q.strip().lstrip("№").strip().casefold()
    compact_needle = needle.replace(" ", "")
    if needle:
        rows = [
            r for r in rows
            if needle in r["name"].casefold()
            or needle in (r["catalog_number"] if "catalog_number" in r.keys() else "").casefold()
            or (compact_needle and compact_needle in (r["catalog_number"] if "catalog_number" in r.keys() else "").replace(" ", "").casefold())
        ]
    rows.sort(key=lambda r: r["name"].casefold())
    result = [variety_to_dict(conn, r, with_photos=with_photos) for r in rows]
    if group_by == "number":
        from .utils import number_sort_key
        result.sort(key=lambda v: number_sort_key(v["catalog_number"]))
    return result
