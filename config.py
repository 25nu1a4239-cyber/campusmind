import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY")
    _database_url = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'database' / 'campusmind.db'}")
    if _database_url.startswith("sqlite:///") and not _database_url.startswith("sqlite:////"):
        _database_path = BASE_DIR / _database_url.removeprefix("sqlite:///")
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{_database_path.as_posix()}"
    else:
        SQLALCHEMY_DATABASE_URI = _database_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"connect_args": {"timeout": 30}} if SQLALCHEMY_DATABASE_URI.startswith("sqlite:") else {}
    DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() in {"1", "true", "yes", "on"}
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "false").lower() in {"1", "true", "yes", "on"}
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    LLM_API_KEY = os.getenv("LLM_API_KEY", "")
    LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")
    LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024
    SMS_MODE = os.getenv("SMS_MODE", "demo").lower()
    SMS_PROVIDER = os.getenv("SMS_PROVIDER", "msg91").lower()
    SMS_API_KEY = os.getenv("SMS_API_KEY", "")
    SMS_SENDER_ID = os.getenv("SMS_SENDER_ID", "")

    @classmethod
    def resolve_database_url(cls, database_url):
        if database_url.startswith("sqlite:///") and not database_url.startswith("sqlite:////"):
            database_path = BASE_DIR / database_url.removeprefix("sqlite:///")
            return f"sqlite:///{database_path.as_posix()}"
        return database_url
