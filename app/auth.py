import hmac
import secrets
import threading
import time
from functools import wraps

from flask import current_app, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from .db import connect, get_db, get_setting, set_setting

_DUMMY_HASH = generate_password_hash("временная-проверка-для-выравнивания-времени")


class LoginRateLimiter:
    """Ограничивает перебор пароля по IP в памяти процесса."""

    def __init__(self):
        self._lock = threading.Lock()
        self._attempts: dict[str, list[float]] = {}
        self._blocked: dict[str, float] = {}

    def retry_after(self, ip: str) -> int:
        now = time.time()
        with self._lock:
            blocked_until = self._blocked.get(ip, 0)
            return max(0, int(blocked_until - now) + 1) if blocked_until > now else 0

    def record_failure(self, ip: str) -> None:
        now = time.time()
        with self._lock:
            history = [t for t in self._attempts.get(ip, []) if now - t < 900]
            history.append(now)
            self._attempts[ip] = history
            recent = [t for t in history if now - t < 300]
            if len(history) >= 10:
                self._blocked[ip] = now + 900
            elif len(recent) >= 5:
                self._blocked[ip] = now + 60

    def reset(self, ip: str) -> None:
        with self._lock:
            self._attempts.pop(ip, None)
            self._blocked.pop(ip, None)

    def clear_all(self) -> None:
        with self._lock:
            self._attempts.clear()
            self._blocked.clear()


def client_ip() -> str:
    return request.remote_addr or "unknown"


def check_origin() -> None:
    origin = request.headers.get("Origin")
    if origin:
        expected = request.host_url.rstrip("/")
        if origin.rstrip("/") != expected:
            abort_forbidden("Запрос с другого сайта отклонён")
    if request.headers.get("Sec-Fetch-Site") == "cross-site":
        abort_forbidden("Межсайтовый запрос отклонён")


def abort_forbidden(message: str):
    from werkzeug.exceptions import Forbidden
    exc = Forbidden(description=message)
    raise exc


def verify_password(conn, password: str) -> bool:
    stored_hash = get_setting(conn, "admin_password_hash", "")
    if stored_hash:
        return check_password_hash(stored_hash, password)
    expected = current_app.config["ADMIN_PASSWORD"]
    if len(password) > 512:
        return False
    return hmac.compare_digest(password.encode("utf-8"), expected.encode("utf-8"))


def admin_session_active() -> bool:
    return bool(session.get("admin_authenticated"))


def csrf_token() -> str:
    token = session.get("_csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf"] = token
    return token


def guard_admin_api():
    """before_request для админ-API: сессия, Origin и CSRF."""
    endpoint = request.endpoint or ""
    if endpoint in {"admin.page", "admin.api_session"}:
        return None
    if endpoint == "admin.api_login":
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            check_origin()
        return None

    if not admin_session_active():
        return jsonify({"error": "Требуется вход в админ-панель"}), 401

    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_origin()
        sent = request.headers.get("X-CSRF-Token", "")
        if not sent or not hmac.compare_digest(sent, csrf_token()):
            return jsonify({"error": "Сессия формы устарела. Обновите страницу админки и повторите действие."}), 403
    return None


def admin_page_context() -> dict:
    return {"csrf_token": csrf_token()}


def change_admin_password(current_password: str, new_password: str) -> None:
    if len(new_password) < 10 or len(new_password) > 256:
        raise ValueError("Новый пароль должен содержать от 10 до 256 символов")
    db = get_db()
    if not verify_password(db, current_password):
        raise ValueError("Текущий пароль указан неверно")
    set_setting(db, "admin_password_hash", generate_password_hash(new_password))
    db.commit()


def admin_login_name() -> str:
    return current_app.config["ADMIN_LOGIN"]


def login_ok(conn, login: str, password: str) -> bool:
    expected_login = current_app.config["ADMIN_LOGIN"]
    # Всегда выполняем хеширование/сравнение, чтобы не раскрывать существование логина по времени ответа.
    password_matches = verify_password(conn, password[:513])
    login_matches = hmac.compare_digest(login.encode("utf-8"), expected_login.encode("utf-8"))
    if not (login_matches and password_matches):
        check_password_hash(_DUMMY_HASH, "dummy")
        return False
    return True


def public_origin_allowed_external(url: str) -> bool:
    # Внешние переходы мессенджеров открываются с rel="noopener noreferrer".
    return url.startswith(("https://", "http://"))
