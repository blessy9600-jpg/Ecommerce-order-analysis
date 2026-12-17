"""Application configuration.

All secrets (database password, Gemini API key, secret key) are read from
environment variables / the .env file. Nothing sensitive is hard-coded.
"""
import os
import secrets
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _secret_key() -> str:
    """Use SECRET_KEY from .env, otherwise create one once and keep it in instance/."""
    key = os.getenv("SECRET_KEY", "").strip()
    if key:
        return key
    path = BASE_DIR / "instance" / "secret.key"
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        return path.read_text().strip()
    key = secrets.token_hex(32)
    path.write_text(key)
    return key


class Config:
    APP_NAME = "OrderPulse"
    APP_VERSION = "1.0.0"

    SECRET_KEY = _secret_key()
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)

    # ---- Database -------------------------------------------------------
    # "mysql" is the real target. "sqlite" is only an optional zero-setup test mode.
    DB_BACKEND = os.getenv("DB_BACKEND", "mysql").strip().lower()
    MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
    MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
    MYSQL_USER = os.getenv("MYSQL_USER", "root")
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
    MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "ecommerce_analysis")
    SQLITE_PATH = os.getenv("SQLITE_PATH", str(BASE_DIR / "instance" / "ecommerce_test.db"))

    # ---- Gemini (optional) ---------------------------------------------
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()

    # ---- Uploads --------------------------------------------------------
    UPLOAD_FOLDER = str(BASE_DIR / "static" / "uploads" / "products")
    MAX_CONTENT_LENGTH = 4 * 1024 * 1024  # 4 MB request limit
    ALLOWED_IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "webp"}
    MAX_IMAGE_BYTES = 2 * 1024 * 1024

    # ---- Business rules -------------------------------------------------
    CURRENCY = "₹"
    DEFAULT_SHIPPING_DAYS = 5
    FREQUENT_MIN_ORDERS = 4          # a customer with >= this many orders is "frequent"
    TIER_PLATINUM = 100000           # lifetime spend thresholds (INR) for loyalty tiers
    TIER_GOLD = 50000
    TIER_SILVER = 20000
    CHURN_RISK_DAYS = 90             # no order for this many days => at risk
    DELAY_WARNING_DAYS = 1           # warn when delivery is due within this many days
