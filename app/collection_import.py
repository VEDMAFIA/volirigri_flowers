"""Безопасное наполнение каталога по сверенному манифесту подписей с фотографий."""

import hashlib
import json
from pathlib import Path

from PIL import Image, ImageOps

from .db import bump_content_version, set_setting, utc_now
from .images import delete_photo_files, delete_variety_dir, save_photo
from .utils import unique_slug

MANIFEST_PATH = Path(__file__).resolve().with_name("collection_manifest.json")
SEED_STATE_PATH = Path(__file__).resolve().with_name("initial_seed_state.json")


def load_manifest() -> list[dict]:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


class ImageFingerprint:
    """Хеш структуры кадра + маленький RGB-отпечаток для проверки визуальных дублей."""

    def __init__(self, path: Path):
        self.md5 = hashlib.md5(path.read_bytes()).hexdigest()
        with Image.open(path) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGB")
            small = im.resize((96, 96), Image.Resampling.LANCZOS)
            self.thumb = small.tobytes()
            gray = small.convert("L").resize((9, 8), Image.Resampling.LANCZOS).tobytes()
        bits = 0
        for y in range(8):
            for x in range(8):
                bits = (bits << 1) | (1 if gray[y * 9 + x] > gray[y * 9 + x + 1] else 0)
        self.hash = bits

    def same_as(self, other: "ImageFingerprint", max_hash_distance: int, max_mad: float) -> bool:
        if self.md5 == other.md5:
            return True
        if (self.hash ^ other.hash).bit_count() > max_hash_distance:
            return False
        mad = sum(abs(a - b) for a, b in zip(self.thumb, other.thumb)) / len(self.thumb)
        return mad < max_mad


def _unique_source_files(files: list[str], source_dir: Path, cache: dict[str, ImageFingerprint]) -> list[str]:
    result: list[str] = []
    fps: list[ImageFingerprint] = []
    for filename in files:
        path = source_dir / filename
        if not path.is_file():
            continue
        key = str(path.resolve())
        fp = cache.get(key)
        if fp is None:
            fp = cache[key] = ImageFingerprint(path)
        # Пропускаем побайтовые и пересохранённые копии одного кадра, но не разные ракурсы.
        if any(fp.same_as(prev, max_hash_distance=1, max_mad=2.5) for prev in fps):
            continue
        fps.append(fp)
        result.append(filename)
    return result


def _initial_stock_map() -> dict[str, bool]:
    if not SEED_STATE_PATH.is_file():
        return {}
    data = json.loads(SEED_STATE_PATH.read_text(encoding="utf-8"))
    return {str(k): bool(v) for k, v in data.get("in_stock_by_key", {}).items()}


def _import_one_variety(conn, item: dict, upload_root: Path, source_dir: Path,
                        cache: dict[str, ImageFingerprint], fresh: bool,
                        initial_stock: dict[str, bool]) -> dict:
    added_photos: list[dict] = []
    removed_rows: list[dict] = []
    new_variety_ids: list[int] = []
    created = 0
    updated = 0
    touched_variety_id = None

    try:
        # Одна короткая транзакция на карточку: параллельная работа владельца не блокируется всем импортом.
        with conn:
            row = None
            if item.get("existing_slug"):
                row = conn.execute("SELECT * FROM varieties WHERE slug = ?", (item["existing_slug"],)).fetchone()
            if row is None:
                row = conn.execute(
                    "SELECT * FROM varieties WHERE name = ? AND catalog_number = ?",
                    (item["name"], item["catalog_number"]),
                ).fetchone()

            if row is None:
                now = utc_now()
                in_stock = int(initial_stock.get(item["key"], False if item["key"] == "australian-pink-rosebud" else True)) if fresh else 1
                cur = conn.execute(
                    "INSERT INTO varieties(slug, name, description, in_stock, catalog_number, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (unique_slug(conn, item["name"]), item["name"], item["description"], in_stock,
                     item["catalog_number"], now, now),
                )
                variety_id = cur.lastrowid
                new_variety_ids.append(variety_id)
                created = 1
            else:
                variety_id = row["id"]
                new_name = item["name"] if item.get("existing_slug") == "yuf-danaya" else row["name"]
                if row["catalog_number"] != item["catalog_number"] or row["name"] != new_name:
                    conn.execute(
                        "UPDATE varieties SET name = ?, catalog_number = ?, updated_at = ? WHERE id = ?",
                        (new_name, item["catalog_number"], utc_now(), variety_id),
                    )
                    updated = 1

            touched_variety_id = variety_id
            existing_rows = conn.execute(
                "SELECT * FROM photos WHERE variety_id = ? ORDER BY position ASC, created_at ASC",
                (variety_id,),
            ).fetchall()

            kept_rows: list = []
            kept_fps: list[ImageFingerprint] = []
            for photo_row in existing_rows:
                photo_path = upload_root / photo_row["large_path"]
                if not photo_path.is_file():
                    removed_rows.append(dict(photo_row))
                    continue
                fp_key = str(photo_path.resolve())
                fp = cache.get(fp_key)
                if fp is None:
                    fp = cache[fp_key] = ImageFingerprint(photo_path)
                if any(fp.same_as(prev, max_hash_distance=3, max_mad=6.0) for prev in kept_fps):
                    removed_rows.append(dict(photo_row))
                    continue
                kept_rows.append(photo_row)
                kept_fps.append(fp)

            for removed in removed_rows:
                conn.execute("DELETE FROM photos WHERE id = ?", (removed["id"],))

            unique_sources = _unique_source_files(item["files"], source_dir, cache)
            next_pos = max((r["position"] for r in kept_rows), default=-1) + 1
            for filename in unique_sources:
                source_path = source_dir / filename
                fp_key = str(source_path.resolve())
                fp = cache.get(fp_key)
                if fp is None:
                    fp = cache[fp_key] = ImageFingerprint(source_path)
                if any(fp.same_as(prev, max_hash_distance=3, max_mad=6.0) for prev in kept_fps):
                    continue
                info = save_photo(source_path, variety_id, upload_root)
                added_photos.append(info)
                conn.execute(
                    "INSERT INTO photos(id, variety_id, large_path, card_path, thumb_path, width, height, position, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (info["id"], variety_id, info["large_path"], info["card_path"], info["thumb_path"],
                     info["width"], info["height"], next_pos, utc_now()),
                )
                next_pos += 1
                kept_fps.append(fp)

            ordered = conn.execute(
                "SELECT id FROM photos WHERE variety_id = ? ORDER BY position ASC, created_at ASC",
                (variety_id,),
            ).fetchall()
            for pos, photo in enumerate(ordered):
                conn.execute("UPDATE photos SET position = ? WHERE id = ?", (pos, photo["id"]))

            changed = bool(created or updated or added_photos or removed_rows)
            if changed:
                conn.execute("UPDATE varieties SET updated_at = ? WHERE id = ?", (utc_now(), variety_id))
                bump_content_version(conn)
            set_setting(conn, "seed_completed", "1")
    except Exception:
        for info in added_photos:
            delete_photo_files(info, upload_root)
        for variety_id in new_variety_ids:
            delete_variety_dir(variety_id, upload_root)
        raise

    for row in removed_rows:
        delete_photo_files(row, upload_root)
    return {
        "created": created,
        "updated": updated,
        "added_photos": len(added_photos),
        "removed_photos": len(removed_rows),
        "touched": bool(created or updated or added_photos or removed_rows),
        "variety_id": touched_variety_id,
    }


def import_collection_into_db(conn, upload_root: Path, source_dir: Path, *, fresh: bool = False) -> dict:
    manifest = load_manifest()
    upload_root = Path(upload_root)
    source_dir = Path(source_dir)
    cache: dict[str, ImageFingerprint] = {}
    initial_stock = _initial_stock_map() if fresh else {}

    total_created = total_updated = total_added = total_removed = 0
    for item in manifest:
        result = _import_one_variety(conn, item, upload_root, source_dir, cache, fresh, initial_stock)
        total_created += result["created"]
        total_updated += result["updated"]
        total_added += result["added_photos"]
        total_removed += result["removed_photos"]

    total_varieties = conn.execute("SELECT COUNT(*) AS c FROM varieties").fetchone()["c"]
    total_photos = conn.execute("SELECT COUNT(*) AS c FROM photos").fetchone()["c"]
    return {
        "created_varieties": total_created,
        "updated_varieties": total_updated,
        "photos_added": total_added,
        "photos_removed_duplicates": total_removed,
        "total_varieties": total_varieties,
        "total_photos": total_photos,
    }
