import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _bool_env(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _path_env(name: str, default: str) -> Path:
    value = Path(os.getenv(name, default)).expanduser()
    return value if value.is_absolute() else BASE_DIR / value


def _secret_key(data_dir: Path) -> str:
    env_key = os.getenv("SECRET_KEY", "").strip()
    if env_key:
        return env_key
    data_dir.mkdir(parents=True, exist_ok=True)
    key_file = data_dir / "secret_key"
    if key_file.exists():
        return key_file.read_text(encoding="utf-8").strip()
    key = secrets.token_hex(32)
    key_file.write_text(key, encoding="utf-8")
    try:
        key_file.chmod(0o600)
    except OSError:
        pass
    return key


def build_config() -> dict:
    data_dir = _path_env("DATA_DIR", "data")
    upload_dir = _path_env("UPLOAD_DIR", "uploads")
    return {
        "DATA_DIR": data_dir,
        "UPLOAD_DIR": upload_dir,
        "DATABASE": Path(os.getenv("DATABASE_PATH", str(data_dir / "catalog.sqlite3"))),
        "SOURCE_PHOTOS_DIR": _path_env("SOURCE_PHOTOS_DIR", "Фото цветов"),
        "SEED_DEMO": _bool_env("SEED_DEMO", True),
        "SECRET_KEY": _secret_key(data_dir),
        "ADMIN_LOGIN": os.getenv("ADMIN_LOGIN", "admin"),
        "ADMIN_PASSWORD": os.getenv("ADMIN_PASSWORD", "Pelargonium2026!"),
        "PERMANENT_SESSION_LIFETIME": 7 * 24 * 60 * 60,
        "SESSION_COOKIE_NAME": "pelargonium_admin",
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": _bool_env("SESSION_COOKIE_SECURE", False),
        "MAX_CONTENT_LENGTH": 80 * 1024 * 1024,
        "MAX_SINGLE_PHOTO_BYTES": 20 * 1024 * 1024,
        "MAX_BATCH_PHOTOS": 15,
        "TRUST_PROXY": _bool_env("TRUST_PROXY", False),
    }
