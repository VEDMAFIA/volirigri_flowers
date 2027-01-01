from pathlib import Path

from flask import Blueprint, current_app, jsonify, render_template, request, session
from werkzeug.exceptions import HTTPException

from .auth import (
    LoginRateLimiter, change_admin_password, client_ip, csrf_token, guard_admin_api,
    login_ok, verify_password,
)
from .db import (
    bump_content_version, content_version, get_db, list_varieties, public_settings,
    set_setting, utc_now, variety_to_dict,
)
from .images import (
    ALLOWED_EXTENSIONS, ImageValidationError, delete_photo_files, delete_variety_dir, save_photo,
)
from .utils import unique_slug, validate_messenger_url, validate_variety_payload

bp = Blueprint("admin", __name__)

MESSENGER_FIELDS = (
    ("telegram_url", "Telegram", "telegram"),
    ("whatsapp_url", "WhatsApp", "whatsapp"),
    ("instagram_url", "Instagram", "instagram"),
    ("max_url", "MAX", "max"),
)


@bp.before_request
def _before_admin():
    return guard_admin_api()


@bp.app_errorhandler(HTTPException)
def _http_error(error: HTTPException):
    if request.path.startswith("/api/"):
        return jsonify({"error": error.description or "Ошибка запроса"}), error.code
    return error


@bp.get("/admin")
def page():
    return render_template("admin.html", page_title="Админ-панель")


@bp.get("/api/admin/session")
def api_session():
    if session.get("admin_authenticated"):
        return jsonify({"authenticated": True, "csrf": csrf_token(), "login": current_app.config["ADMIN_LOGIN"]})
    return jsonify({"authenticated": False})


@bp.post("/api/admin/login")
def api_login():
    limiter: LoginRateLimiter = current_app.extensions["login_limiter"]
    retry = limiter.retry_after(client_ip())
    if retry:
        response = jsonify({"error": f"Слишком много неудачных попыток. Повторите через {retry} сек."})
        response.status_code = 429
        response.headers["Retry-After"] = str(retry)
        return response

    data = request.get_json(silent=True) or {}
    login = data.get("login", "")
    password = data.get("password", "")
    if not isinstance(login, str) or not isinstance(password, str) or len(login) > 200 or len(password) > 512:
        limiter.record_failure(client_ip())
        return jsonify({"error": "Неверный логин или пароль"}), 401

    db = get_db()
    if not login_ok(db, login, password):
        limiter.record_failure(client_ip())
        retry = limiter.retry_after(client_ip())
        message = f"Неверный логин или пароль. Блокировка на {retry} сек." if retry else "Неверный логин или пароль"
        return jsonify({"error": message}), 401

    limiter.reset(client_ip())
    session.clear()
    session["admin_authenticated"] = True
    session["admin_login"] = login
    session.permanent = True
    token = csrf_token()
    return jsonify({"ok": True, "authenticated": True, "csrf": token, "login": login})


@bp.post("/api/admin/logout")
def api_logout():
    session.clear()
    return jsonify({"ok": True})


@bp.get("/api/admin/varieties")
def api_varieties():
    db = get_db()
    return jsonify({"version": content_version(db), "varieties": list_varieties(db, with_photos=False)})


def _get_variety_or_none(db, variety_id: int):
    return db.execute("SELECT * FROM varieties WHERE id = ?", (variety_id,)).fetchone()


@bp.get("/api/admin/varieties/<int:variety_id>")
def api_variety_get(variety_id: int):
    db = get_db()
    row = _get_variety_or_none(db, variety_id)
    if row is None:
        return jsonify({"error": "Сорт не найден"}), 404
    return jsonify({"version": content_version(db), "variety": variety_to_dict(db, row, with_photos=True)})


@bp.post("/api/admin/varieties")
def api_variety_create():
    data = request.get_json(silent=True) or {}
    try:
        name, description, in_stock, catalog_number = validate_variety_payload(data)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    db = get_db()
    now = utc_now()
    with db:
        slug = unique_slug(db, name)
        cur = db.execute(
            "INSERT INTO varieties(slug, name, description, in_stock, catalog_number, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (slug, name, description, int(in_stock), catalog_number, now, now),
        )
        version = bump_content_version(db)
    row = _get_variety_or_none(db, cur.lastrowid)
    return jsonify({"ok": True, "version": version, "variety": variety_to_dict(db, row, with_photos=True)}), 201


@bp.put("/api/admin/varieties/<int:variety_id>")
def api_variety_update(variety_id: int):
    db = get_db()
    row = _get_variety_or_none(db, variety_id)
    if row is None:
        return jsonify({"error": "Сорт не найден"}), 404
    current = {
        "name": row["name"], "description": row["description"],
        "in_stock": bool(row["in_stock"]), "catalog_number": row["catalog_number"],
    }
    data = request.get_json(silent=True) or {}
    try:
        name, description, in_stock, catalog_number = validate_variety_payload(data, current)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    with db:
        db.execute(
            "UPDATE varieties SET name = ?, description = ?, in_stock = ?, catalog_number = ?, updated_at = ? WHERE id = ?",
            (name, description, int(in_stock), catalog_number, utc_now(), variety_id),
        )
        version = bump_content_version(db)
    row = _get_variety_or_none(db, variety_id)
    return jsonify({"ok": True, "version": version, "variety": variety_to_dict(db, row, with_photos=True)})


@bp.patch("/api/admin/varieties/<int:variety_id>/availability")
def api_variety_availability(variety_id: int):
    data = request.get_json(silent=True) or {}
    in_stock = data.get("in_stock")
    if not isinstance(in_stock, bool):
        return jsonify({"error": "Передайте значение in_stock: true или false"}), 400
    db = get_db()
    row = _get_variety_or_none(db, variety_id)
    if row is None:
        return jsonify({"error": "Сорт не найден"}), 404
    with db:
        db.execute("UPDATE varieties SET in_stock = ?, updated_at = ? WHERE id = ?", (int(in_stock), utc_now(), variety_id))
        version = bump_content_version(db)
    return jsonify({"ok": True, "in_stock": in_stock, "version": version})


@bp.delete("/api/admin/varieties/<int:variety_id>")
def api_variety_delete(variety_id: int):
    db = get_db()
    row = _get_variety_or_none(db, variety_id)
    if row is None:
        return jsonify({"error": "Сорт не найден"}), 404
    with db:
        db.execute("DELETE FROM varieties WHERE id = ?", (variety_id,))
        version = bump_content_version(db)
    delete_variety_dir(variety_id, Path(current_app.config["UPLOAD_DIR"]))
    return jsonify({"ok": True, "version": version})


@bp.post("/api/admin/varieties/<int:variety_id>/photos")
def api_photos_upload(variety_id: int):
    db = get_db()
    row = _get_variety_or_none(db, variety_id)
    if row is None:
        return jsonify({"error": "Сорт не найден"}), 404

    files = [f for f in request.files.getlist("photos") if f and f.filename]
    max_batch = current_app.config["MAX_BATCH_PHOTOS"]
    if not files:
        return jsonify({"error": "Выберите хотя бы одно фото"}), 400
    if len(files) > max_batch:
        return jsonify({"error": f"За один раз можно загрузить не больше {max_batch} фото"}), 400

    upload_root = Path(current_app.config["UPLOAD_DIR"])
    prepared = []
    try:
        for file in files:
            original_name = Path(file.filename).name
            ext = Path(original_name).suffix.lower()
            if ext not in ALLOWED_EXTENSIONS:
                raise ImageValidationError(f"{original_name}: поддерживаются JPG, PNG, WEBP, HEIC и AVIF")
            payload = file.read()
            if len(payload) > current_app.config["MAX_SINGLE_PHOTO_BYTES"]:
                raise ImageValidationError(f"{original_name}: файл больше 20 МБ")
            try:
                info = save_photo(payload, variety_id, upload_root, original_name=original_name, is_bytes=True)
            except ImageValidationError as exc:
                raise ImageValidationError(f"{original_name}: {exc}") from exc
            prepared.append(info)
    except ImageValidationError as exc:
        for info in prepared:
            delete_photo_files(info, upload_root)
        return jsonify({"error": str(exc)}), 400
    except Exception:
        for info in prepared:
            delete_photo_files(info, upload_root)
        raise

    try:
        with db:
            max_pos = db.execute(
                "SELECT COALESCE(MAX(position), -1) AS m FROM photos WHERE variety_id = ?", (variety_id,)
            ).fetchone()["m"]
            now = utc_now()
            for offset, info in enumerate(prepared, start=1):
                db.execute(
                    "INSERT INTO photos(id, variety_id, large_path, card_path, thumb_path, width, height, position, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (info["id"], variety_id, info["large_path"], info["card_path"], info["thumb_path"],
                     info["width"], info["height"], max_pos + offset, now),
                )
            db.execute("UPDATE varieties SET updated_at = ? WHERE id = ?", (now, variety_id))
            version = bump_content_version(db)
    except Exception:
        for info in prepared:
            delete_photo_files(info, upload_root)
        raise

    row = _get_variety_or_none(db, variety_id)
    return jsonify({"ok": True, "version": version, "variety": variety_to_dict(db, row, with_photos=True)}), 201


@bp.put("/api/admin/varieties/<int:variety_id>/photos/order")
def api_photos_order(variety_id: int):
    data = request.get_json(silent=True) or {}
    photo_ids = data.get("photo_ids")
    if not isinstance(photo_ids, list) or not all(isinstance(x, str) for x in photo_ids):
        return jsonify({"error": "Передайте список photo_ids"}), 400

    db = get_db()
    row = _get_variety_or_none(db, variety_id)
    if row is None:
        return jsonify({"error": "Сорт не найден"}), 404
    existing_ids = [r["id"] for r in db.execute("SELECT id FROM photos WHERE variety_id = ?", (variety_id,)).fetchall()]
    if len(photo_ids) != len(existing_ids) or set(photo_ids) != set(existing_ids):
        return jsonify({"error": "Список фотографий изменился. Обновите данные и повторите."}), 409

    with db:
        for pos, photo_id in enumerate(photo_ids):
            db.execute("UPDATE photos SET position = ? WHERE id = ? AND variety_id = ?", (pos, photo_id, variety_id))
        db.execute("UPDATE varieties SET updated_at = ? WHERE id = ?", (utc_now(), variety_id))
        version = bump_content_version(db)
    row = _get_variety_or_none(db, variety_id)
    return jsonify({"ok": True, "version": version, "variety": variety_to_dict(db, row, with_photos=True)})


@bp.delete("/api/admin/photos/<photo_id>")
def api_photo_delete(photo_id: str):
    db = get_db()
    photo = db.execute("SELECT * FROM photos WHERE id = ?", (photo_id,)).fetchone()
    if photo is None:
        return jsonify({"error": "Фото не найдено"}), 404
    variety_id = photo["variety_id"]
    upload_root = Path(current_app.config["UPLOAD_DIR"])

    with db:
        db.execute("DELETE FROM photos WHERE id = ?", (photo_id,))
        remaining = db.execute(
            "SELECT id FROM photos WHERE variety_id = ? ORDER BY position ASC, created_at ASC", (variety_id,)
        ).fetchall()
        for pos, r in enumerate(remaining):
            db.execute("UPDATE photos SET position = ? WHERE id = ?", (pos, r["id"]))
        db.execute("UPDATE varieties SET updated_at = ? WHERE id = ?", (utc_now(), variety_id))
        version = bump_content_version(db)

    delete_photo_files(photo, upload_root)
    row = _get_variety_or_none(db, variety_id)
    return jsonify({"ok": True, "version": version, "variety": variety_to_dict(db, row, with_photos=True)})


@bp.get("/api/admin/settings")
def api_settings_get():
    db = get_db()
    return jsonify({"settings": public_settings(db), "login": current_app.config["ADMIN_LOGIN"]})


@bp.put("/api/admin/settings")
def api_settings_update():
    db = get_db()
    current = public_settings(db)
    data = request.get_json(silent=True) or {}
    site_name = data.get("site_name", current["site_name"])
    if not isinstance(site_name, str) or not site_name.strip() or len(site_name.strip()) > 100:
        return jsonify({"error": "Название сайта должно содержать от 1 до 100 символов"}), 400

    clean = {"site_name": site_name.strip()}
    try:
        for key, label, platform in MESSENGER_FIELDS:
            clean[key] = validate_messenger_url(data.get(key, current[key]), label, platform)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    with db:
        for key, value in clean.items():
            set_setting(db, key, value)
        version = bump_content_version(db)
    return jsonify({"ok": True, "version": version, "settings": public_settings(db)})


@bp.post("/api/admin/password")
def api_password_change():
    data = request.get_json(silent=True) or {}
    current_password = data.get("current_password", "")
    new_password = data.get("new_password", "")
    if not isinstance(current_password, str) or not isinstance(new_password, str):
        return jsonify({"error": "Заполните оба поля пароля"}), 400
    try:
        change_admin_password(current_password, new_password)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"ok": True})
