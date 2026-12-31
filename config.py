import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _session_secret():
    configured = os.environ.get("SECRET_KEY")
    if configured:
        return configured
    key_file = BASE_DIR / "instance" / "secret_key"
    key_file.parent.mkdir(parents=True, exist_ok=True)
    if key_file.exists():
        saved = key_file.read_text(encoding="utf-8").strip()
        if saved:
            return saved
    key = secrets.token_urlsafe(48)
    key_file.write_text(key, encoding="utf-8")
    return key


def _database_url():
    url = os.environ.get(
        "DATABASE_URL", f"sqlite:///{(BASE_DIR / 'database' / 'arena.db').as_posix()}"
    )
    # Some hosts (Render/Heroku) still hand out legacy postgres:// URLs.
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


class Config:
    SECRET_KEY = _session_secret()
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_PLAYERS = int(os.environ.get("MAX_PLAYERS", "50"))
    DEFAULT_GROUP_SIZE = int(os.environ.get("DEFAULT_GROUP_SIZE", "5"))
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 8
    TEST_ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
    TEST_ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
    RACE_WORD_COUNT = 40
    ADVANCE_PER_STAGE = int(os.environ.get("ADVANCE_PER_STAGE", "10"))
    CORRECT_POINTS = 10
    INCORRECT_PENALTY = 5
    # Coding MCQ checkpoints are part of the race by default (opt out with ENABLE_RACE_MCQS=0).
    ENABLE_RACE_MCQS = os.environ.get("ENABLE_RACE_MCQS", "1") not in {"0", "false", "False", "no"}
    MCQ_CORRECT_POINTS = int(os.environ.get("MCQ_CORRECT_POINTS", "25"))
    MCQ_WRONG_PENALTY = int(os.environ.get("MCQ_WRONG_PENALTY", "15"))
    MAX_CONTENT_LENGTH = 1024 * 1024
