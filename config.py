"""Application configuration. Every secret comes from the environment."""
import os
from datetime import timedelta

from dotenv import load_dotenv
from sqlalchemy.engine import URL

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _flag(name):
    return os.getenv(name, "0").strip().lower() in {"1", "true", "yes", "on"}


def database_url():
    explicit = os.getenv("DATABASE_URL")
    if explicit:
        return explicit
    return URL.create(
        "mysql+pymysql",
        username=os.getenv("DB_USER", "savebite"),
        password=os.getenv("DB_PASSWORD") or None,
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT") or 3306),
        database=os.getenv("DB_NAME", "savebite"),
        query={"charset": "utf8mb4"},
    ).render_as_string(hide_password=False)


def engine_options(url):
    if url.startswith("mysql"):
        # READ COMMITTED: reads made after waiting on a row lock see the latest
        # committed stock rather than a snapshot from the start of the request.
        return {"pool_pre_ping": True, "pool_recycle": 280,
                "isolation_level": "READ COMMITTED"}
    return {}


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = database_url()
    SQLALCHEMY_ENGINE_OPTIONS = engine_options(SQLALCHEMY_DATABASE_URI)

    BUSINESS_TIMEZONE = os.getenv("BUSINESS_TIMEZONE", "Asia/Kolkata")

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _flag("SESSION_COOKIE_SECURE")
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    WTF_CSRF_TIME_LIMIT = 4 * 60 * 60

    # One-click demo accounts. Only start.py turns this on, for local use.
    DEMO_LOGIN = _flag("DEMO_LOGIN")

    # Move the demo products' dates forward each day so the shop is never empty.
    DEMO_SHOP = _flag("DEMO_SHOP")

    MAX_CONTENT_LENGTH = 4 * 1024 * 1024
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")

    PRODUCTS_PER_PAGE = 12
    ROWS_PER_PAGE = 20
    LOGIN_MAX_FAILURES = 8
    LOGIN_WINDOW_SECONDS = 10 * 60


class TestConfig(Config):
    TESTING = True
    DEMO_LOGIN = False
    DEMO_SHOP = False
    SECRET_KEY = "test-only-key"
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = os.getenv("TEST_DATABASE_URL", "sqlite://")
    SQLALCHEMY_ENGINE_OPTIONS = engine_options(SQLALCHEMY_DATABASE_URI)
